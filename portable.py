"""Online preparation and a distinct offline-only local supervisor."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import URLError

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "offline-desktop"
RUNTIME = ROOT / "runtime"
PACK = json.loads((ROOT / "model-pack.json").read_text())
DESKDIVE_REV = "d05fa9a9a4c071d33da37b86f848d7123b40ce1e"
OPENWEBUI_REQUIREMENTS = ROOT / "dependencies/openwebui/requirements.txt"
OPENWEBUI = next(line.split("==", 1)[1].strip() for line in OPENWEBUI_REQUIREMENTS.read_text().splitlines() if line.startswith("open-webui=="))
HTTP = build_opener(ProxyHandler({}))


class NoRedirect(HTTPRedirectHandler):
    """Local services must never send a client to a different destination."""

    def redirect_request(self, *args, **kwargs):
        return None


LOCAL_HTTP = build_opener(ProxyHandler({}), NoRedirect())


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def find_exe(name):
    value = shutil.which(name)
    if not value:
        raise SystemExit(f"Install {name} before setup; see README.")
    return str(Path(value).resolve())


def model_items(profile):
    if profile not in ("basic", "mac-calculator"):
        raise SystemExit(f"Unsupported model profile: {profile!r}")
    return PACK["basic"] + (PACK["mac-calculator"] if profile == "mac-calculator" else [])


def verify_models(directory, profile):
    items = model_items(profile)
    for item in items:
        path = directory / item["file"]
        if not path.is_file() or digest(path) != item["sha256"]:
            raise SystemExit("Missing or mismatched model: " + path.name + ". Run online setup.")
    return items


def fetch_models(directory, profile):
    items = model_items(profile)
    directory.mkdir(parents=True, exist_ok=True)
    for item in items:
        target = directory / item["file"]
        if target.exists():
            if digest(target) != item["sha256"]:
                raise SystemExit(f"Existing model mismatch: {target.name}; will not overwrite")
            continue
        url = f"https://huggingface.co/{item['repo']}/resolve/{item['revision']}/{item['file']}"
        temporary = target.with_suffix(target.suffix + ".partial")
        if temporary.exists():
            raise SystemExit(f"Partial exists: {temporary.name}; review manually")
        print("Downloading the selected pinned model:", target.name, flush=True)
        with HTTP.open(url, timeout=60) as response, temporary.open("xb") as dest:
            shutil.copyfileobj(response, dest, length=1024 * 1024)
        if digest(temporary) != item["sha256"]:
            raise SystemExit("Model checksum mismatch; partial left for review, not activated.")
        temporary.replace(target)


def require_profile_platform(profile):
    if profile == "mac-calculator" and (
        platform.system() != "Darwin" or platform.machine() != "arm64"
    ):
        raise SystemExit("The calibrated Calculator adapter is Apple Silicon macOS-only.")


def prepare(args):
    if not args.online_setup:
        raise SystemExit("Setup requires --online-setup; it may download large public assets.")
    require_profile_platform(args.profile)
    model_dir = Path(args.model_dir).expanduser().resolve()
    if args.reuse_models:
        verify_models(model_dir, args.profile)
    else:
        fetch_models(model_dir, args.profile)
    uv = find_exe("uv")
    llama = Path(args.llama).expanduser().resolve() if args.llama else Path(find_exe("llama-server"))
    subprocess.run([str(llama), "--version"], check=True)
    venv = ROOT / ".venv-openwebui"
    if args.openwebui:
        entry = Path(args.openwebui).expanduser().resolve()
        python = entry.parent / ("python.exe" if os.name == "nt" else "python")
    else:
        subprocess.run([uv, "venv", "--python", "3.12", str(venv)], check=True)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        # The Mac tested freeze is documented; other platforms resolve their wheels online.
        subprocess.run([uv, "pip", "install", "--python", str(python),
                        "-r", str(OPENWEBUI_REQUIREMENTS)], check=True)
        entry = python.parent / ("open-webui.exe" if os.name == "nt" else "open-webui")
    result = subprocess.check_output([str(python), "-c",
        "import importlib.metadata;print(importlib.metadata.version('open-webui'))"], text=True)
    if result.strip() != OPENWEBUI or not entry.is_file():
        raise SystemExit("Open WebUI version/launcher mismatch.")
    RUNTIME.mkdir(exist_ok=True)
    freeze = subprocess.check_output([uv, "pip", "freeze", "--python", str(python)], text=True)
    (RUNTIME / "openwebui-platform-freeze.txt").write_text(freeze)
    config = {"profile": args.profile, "model_dir": str(model_dir), "llama": str(llama),
              "openwebui": str(entry), "python": str(python)}
    if args.profile == "mac-calculator":
        # Only explicit, locally calibrated Mac owners should opt into this.
        repo = ROOT / "vendor" / "DeskDive"
        if not repo.exists():
            repo.parent.mkdir(exist_ok=True)
            subprocess.run(["git", "clone", "--branch", "v0.4.2",
                "https://github.com/lymvista/DeskDive.git", str(repo)], check=True)
        commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        if commit != DESKDIVE_REV:
            raise SystemExit("DeskDive source revision mismatch. No update automatically performed.")
        subprocess.run(["cargo", "build", "--locked", "--release"], cwd=repo, check=True)
        (LAB / "runtime").mkdir(exist_ok=True)
        subprocess.run(["swiftc", "-O", str(LAB / "calculator_scope.swift"),
            "-o", str(LAB / "runtime/calculator-scope")], check=True)
        config["deskdive"] = str(repo / "target/release/deskdive")
    (RUNTIME / "setup.json").write_text(json.dumps(config, indent=2) + "\n")
    print("Prepared only the selected pack. Disconnect all network interfaces before run.")


def guard(args):
    if not args.disconnected and not args.mac_sandbox_test:
        raise SystemExit("Disconnect network/tethering and pass --disconnected to acknowledge.")
    osname = platform.system()
    if osname == "Darwin":
        if not Path("/usr/bin/sandbox-exec").is_file():
            raise SystemExit("Required Mac network sandbox unavailable; refuse to run.")
        return ["/usr/bin/sandbox-exec", "-p",
            '(version 1)(allow default)(deny network*)(allow network-inbound (local ip "localhost:*"))(allow network-outbound (remote ip "localhost:*"))(allow network-bind (local ip "localhost:*"))']
    if args.mac_sandbox_test:
        raise SystemExit("Mac sandbox smoke is only supported on macOS.")
    if osname == "Windows":
        # This is an interface check, not an OS process firewall. Fail closed.
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "$ErrorActionPreference='Stop'; @(Get-NetAdapter | Where-Object Status -eq Up).Count"]
        active = int(subprocess.check_output(command, text=True, timeout=20).strip())
    elif osname == "Linux":
        links = json.loads(subprocess.check_output(["ip", "-j", "link", "show"], text=True, timeout=10))
        active = sum(x["ifname"] != "lo" and "UP" in x.get("flags", []) for x in links)
    else:
        raise SystemExit("Unsupported OS")
    if active:
        raise SystemExit("Non-loopback adapters still up. Disable them yourself and retry; no changes made.")
    return []


def clean_env(session):
    # Avoid inherited cloud/API credentials, proxy routing, and private home state.
    env = {"HOME": str(session / "home"), "USERPROFILE": str(session / "home"),
           "PATH": os.environ.get("PATH", ""), "TMPDIR": str(session), "TEMP": str(session),
           "TMP": str(session), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
           "NO_PROXY": "127.0.0.1,localhost", "OLLAMA_NO_CLOUD": "1",
           "GENTS_RUNTIME": str(session), "GENTS_PORTABLE": "1"}
    if os.name == "nt":
        for key in ("SYSTEMROOT", "WINDIR", "COMSPEC"):
            if key in os.environ:
                env[key] = os.environ[key]
        env["APPDATA"] = env["LOCALAPPDATA"] = str(session / "home")
    return env


class LocalServices:
    """Own only the processes launched for this session; fail closed on exit."""

    def __init__(self, session, prefix, env):
        self.session = session
        self.prefix = prefix
        self.env = env
        self.children = []

    def start(self, name, cmd, extra=None):
        with (self.session / f"{name}.log").open("wb") as log:
            child = subprocess.Popen(
                self.prefix + cmd,
                env={**self.env, **(extra or {})},
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=self.session,
            )
        self.children.append((name, child))

    def ensure_alive(self):
        for name, child in self.children:
            status = child.poll()
            if status is not None:
                raise RuntimeError(f"Local service {name} exited ({status}); see private logs")

    def ready(self, port):
        for _ in range(120):
            self.ensure_alive()
            try:
                with LOCAL_HTTP.open(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                    if response.status == 200:
                        return
            except (URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(1)
        raise RuntimeError(f"Local port {port} not ready")

    def stop(self):
        for _, child in reversed(self.children):
            if child.poll() is None:
                try:
                    child.terminate()
                except ProcessLookupError:
                    pass
        for _, child in self.children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def load_setup():
    try:
        settings = json.loads((RUNTIME / "setup.json").read_text())
        if not isinstance(settings, dict):
            raise ValueError("object expected")
        model_items(settings["profile"])
        require_profile_platform(settings["profile"])
        for key in ("model_dir", "llama", "openwebui", "python"):
            if not isinstance(settings[key], str) or not Path(settings[key]).is_absolute():
                raise ValueError(f"invalid {key} path")
        if not Path(settings["model_dir"]).is_dir():
            raise ValueError("missing model directory")
        for key in ("llama", "openwebui", "python"):
            if not Path(settings[key]).is_file():
                raise ValueError(f"missing local {key} executable")
        if settings["profile"] == "mac-calculator":
            if (not isinstance(settings.get("deskdive"), str)
                or not Path(settings["deskdive"]).is_absolute()
                or not Path(settings["deskdive"]).is_file()):
                raise ValueError("missing local DeskDive executable")
    except (ValueError, TypeError, KeyError, OSError) as e:
        raise SystemExit("Invalid or missing local setup. Run online setup explicitly; no downloads performed.") from e
    return settings


def offline(args):
    prefix = guard(args)
    settings = load_setup()
    profile = settings["profile"]
    models = Path(settings["model_dir"])
    verify_models(models, profile)
    if args.mac_sandbox_test and args.calculator:
        raise SystemExit("Synthetic Mac smoke cannot enable desktop actions.")
    if args.calculator and (platform.system() != "Darwin" or platform.machine() != "arm64" or profile != "mac-calculator"):
        raise SystemExit("Calculator native adapter is disabled for this platform/profile.")
    session = Path(tempfile.mkdtemp(prefix="session-", dir=RUNTIME))
    (session / "home").mkdir()
    env = clean_env(session)
    if args.calculator:
        env.update(GENTS_ENABLE_CALCULATOR="1", GENTS_DESKDIVE=settings["deskdive"])
    if prefix:
        subprocess.run(prefix + [sys.executable, "-c",
            "import socket,errno; s=socket.socket(); s.settimeout(1)\ntry: s.connect(('192.0.2.1',443))\nexcept OSError as e: assert e.errno in (errno.EPERM,errno.EACCES),e\nelse: raise SystemExit('External connection unexpectedly allowed')"], env=env, check=True)
    ports = [18790, 18792, 18795] + ([18794] if profile == "mac-calculator" else [])
    for port in ports:
        with socket.socket() as s:
            try: s.bind(("127.0.0.1", port))
            except OSError: raise SystemExit(f"Port {port} busy; refusing unknown listener")
    services = LocalServices(session, prefix, env)
    def llama(size, port, vision=False):
        cmd = [settings["llama"], "-m", str(models / f"Qwen3VL-{size}B-Instruct-Q4_K_M.gguf"),
               "--alias", f"qwen3-vl-{size}b-instruct", "--host", "127.0.0.1", "--port", str(port),
               "--ctx-size", "4096", "--n-gpu-layers", "99" if platform.system() == "Darwin" else "0",
               "--parallel", "1", "--jinja", "--no-webui", "--no-webui-mcp-proxy"]
        if vision: cmd.extend(["--mmproj", str(models / f"mmproj-Qwen3VL-{size}B-Instruct-F16.gguf")])
        services.start(f"model-{size}", cmd)
    try:
        llama(4, 18795)
        if profile == "mac-calculator":
            llama(8, 18794, True)
            env["GENTS_PORTABLE_VISION"] = "1"
        services.start("engine", [sys.executable, str(LAB / "engine.py")])
        for port in ports:
            if port != 18792: services.ready(port)
        webui_env = {"DATA_DIR": str(RUNTIME / "openwebui-data"), "WEBUI_AUTH": "False",
            "OFFLINE_MODE": "True", "ENABLE_PERSISTENT_CONFIG": "False", "ENABLE_OLLAMA_API": "False",
            "ENABLE_OPENAI_API": "True", "OPENAI_API_BASE_URL": "http://127.0.0.1:18790/v1",
            "OPENAI_API_BASE_URLS": "http://127.0.0.1:18790/v1", "OPENAI_API_KEYS": "",
            "OPENAI_API_CONFIGS": '{"0":{"auth_type":"none","model_ids":["gents-local"]}}',
            "DEFAULT_MODELS": "gents-local", "CORS_ALLOW_ORIGIN": "http://127.0.0.1:18792",
            "ENABLE_SIGNUP": "False", "ENABLE_API_KEYS": "False", "ENABLE_WEB_SEARCH": "False",
            "ENABLE_CODE_EXECUTION": "False", "ENABLE_CODE_INTERPRETER": "False",
            "ENABLE_IMAGE_GENERATION": "False", "ENABLE_AUTOMATIONS": "False", "ENABLE_RUNTIMES": "False",
            "ENABLE_COMMUNITY_SHARING": "False", "ENABLE_TITLE_GENERATION": "False",
            "ENABLE_TAGS_GENERATION": "False", "ENABLE_FOLLOW_UP_GENERATION": "False",
            "ENABLE_AUTOCOMPLETE_GENERATION": "False", "ENABLE_DIRECT_CONNECTIONS": "False",
            "ENABLE_VERSION_UPDATE_CHECK": "False", "EMBEDDING_ENGINE": "openai",
            "EMBEDDING_MODEL": "disabled", "EMBEDDING_MODEL_AUTO_UPDATE": "False",
            "RAG_OPENAI_API_BASE_URL": "http://127.0.0.1:18790/v1",
            "WHISPER_MODEL_AUTO_UPDATE": "False", "USE_SLIM_DOCKER": "True",
            "AUDIO_STT_ENGINE": "openai", "AUDIO_STT_OPENAI_API_BASE_URL": "http://127.0.0.1:18796/v1",
            "AUDIO_STT_MODEL": "whisper-1", "AUDIO_TTS_ENGINE": ""}
        services.start("openwebui", [settings["openwebui"], "serve", "--host", "127.0.0.1", "--port", "18792"], webui_env)
        services.ready(18792)
        print("READY http://127.0.0.1:18790/ (localhost only)", flush=True)
        if args.mac_sandbox_test:
            request = Request("http://127.0.0.1:18790/v1/chat/completions",
                data=json.dumps({"model":"gents-local","messages":[{"role":"user",
                    "content":"simple: Reply exactly GENTS_PORTABLE_OK"}],"stream":False}).encode(),
                headers={"Content-Type":"application/json"})
            with LOCAL_HTTP.open(request, timeout=150) as response:
                result = json.load(response)["choices"][0]["message"]["content"]
            if result.strip() != "GENTS_PORTABLE_OK": raise RuntimeError("Synthetic smoke not exact")
            print("Verified synthetic local answer and real Open WebUI health.")
        else:
            while True:
                services.ensure_alive()
                if not prefix: guard(args)  # detect adapters turned back on
                time.sleep(2)
    finally:
        services.stop()
        print("Stopped child services. Private logs:", session)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="command", required=True)
    setup = s.add_parser("setup"); setup.add_argument("--online-setup", action="store_true")
    setup.add_argument("--model-dir", default=str(ROOT / "models")); setup.add_argument("--reuse-models", action="store_true")
    setup.add_argument("--profile", choices=list(PACK), default="basic")
    setup.add_argument("--llama"); setup.add_argument("--openwebui")
    run = s.add_parser("run"); run.add_argument("--disconnected", action="store_true"); run.add_argument("--calculator", action="store_true")
    run.add_argument("--mac-sandbox-test", action="store_true", help="synthetic smoke only; no desktop control")
    args = p.parse_args()
    try:
        prepare(args) if args.command == "setup" else offline(args)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
