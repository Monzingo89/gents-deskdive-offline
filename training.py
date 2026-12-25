"""Optional supervised Mac MLX routing adaptation; never auto-promotes."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "offline-desktop"
DATA = LAB / "local-data"
PACK = json.loads((ROOT / "training-pack.json").read_text())
MODEL = DATA / "models/route-0.5b"
PY = ROOT / ".venv-trainer/bin/python"


def verify():
    for item in PACK["files"]:
        path = MODEL / item["file"]
        if not path.is_file():
            raise SystemExit("Missing training model file: " + path.name)
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != item["sha256"]:
                raise SystemExit("Training model hash does not match: " + path.name)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["setup", "run"])
    p.add_argument("--online-setup", action="store_true")
    p.add_argument("--disconnected", action="store_true")
    a = p.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit("MLX training is Apple Silicon macOS-only. No Windows/Linux training backend is claimed.")
    if a.command == "setup":
        if not a.online_setup:
            raise SystemExit("Model preparation is online only; pass --online-setup.")
        subprocess.run(["uv","venv","--python","3.12",str(ROOT/".venv-trainer")],check=True)
        subprocess.run(["uv","pip","install","--python",str(PY),"-r",str(ROOT/"dependencies/trainer/requirements.txt")],check=True)
        MODEL.mkdir(parents=True,exist_ok=True)
        subprocess.run([str(PY),"-c","from huggingface_hub import snapshot_download;import sys,json; p=json.load(open(sys.argv[1])); snapshot_download(repo_id=p['repo'],revision=p['revision'],allow_patterns=[f['file'] for f in p['files']],local_dir=sys.argv[2],token=False)",str(ROOT/"training-pack.json"),str(MODEL)],check=True)
        verify()
        if not (DATA / "route-labels-v1").exists():
            subprocess.run([sys.executable,str(LAB/"route-data.py")],check=True)
        return
    if not a.disconnected:
        raise SystemExit("Disconnect equipment first and pass --disconnected.")
    verify()
    # Retain original frozen-holdout, max-5 candidate, regression and no-auto-promotion loop.
    profile='(version 1)(allow default)(deny network*)'
    home=ROOT/"runtime/training-home";home.mkdir(parents=True,exist_ok=True)
    subprocess.run(["/usr/bin/env","-i","HOME="+str(home),"PATH=/opt/homebrew/bin:/usr/bin:/bin",
                    "HF_HUB_OFFLINE=1","TRANSFORMERS_OFFLINE=1","/usr/bin/sandbox-exec","-p",profile,
                    str(PY),str(LAB/"train_loop.py")],check=True)


if __name__ == "__main__":
    main()
