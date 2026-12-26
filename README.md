# Gents Offline Studio

**A local building of AI workers. Put a task in chat, watch evidence move through
rooms, and keep the answer on your own computer.** A source distribution adapted
from the original Gents workbench and the DeskDive experiment.

[![Support Gents](https://img.shields.io/badge/Support-GitHub%20Sponsors-c89b54)](https://github.com/sponsors/Monzingo89)

![Real Gents Mac lab with Open WebUI and local evidence](docs/building-tested-mac.png)

*Actual original Mac prototype screenshot: synthetic speech input, local routing
and real, independently checked Calculator display. It includes optional lab
capabilities (8B vision and Whisper) beyond the minimal portable package.
The portable baseline deliberately disables dictation and desktop tools.*

## Start in three steps

1. **Prepare while online once.** Install Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/)
   and a compatible [llama.cpp server](https://github.com/ggml-org/llama.cpp/releases)
   for your OS/architecture (tested Mac binary build 11669, commit 620d2225c).
   Put llama-server on PATH (or pass `--llama /path/to/llama-server`). Install
   Git for source checkout; run setup from the extracted folder. Setup downloads
   only the selected pinned model pack and real Open WebUI 0.14.3.
2. **Disconnect Wi-Fi, Ethernet, tethering, VPNs, network adapters.** Run:
3. **Open** http://127.0.0.1:18790/ and write your task. Ctrl-C stops services.

| OS | Online setup | Offline run |
|---|---|---|
| Mac | `python3 portable.py setup --online-setup` | `python3 portable.py run --disconnected` |
| Windows PowerShell | `py -3.12 portable.py setup --online-setup` | `py -3.12 portable.py run --disconnected` |
| Linux | `python3 portable.py setup --online-setup` | `python3 portable.py run --disconnected` |

The three Start-Gents scripts are equivalent launchers. Source ZIPs contain
the project code and local assets, **not native signed installers**, model
weights, private data, or dependencies. They are prepared once online;
simply cloning is not enough to use a new machine offline. The Windows and
Linux packages use CPU inference initially and have not been runtime-tested.
Linux requires the standard `iproute2` tools. Windows requires PowerShell
and the Python launcher. Windows / Linux require all non-loopback adapters
down; the launcher refuses when it detects active interfaces. This is not
a per-process network sandbox on those OSes.

### Minimal model pack

The basic package uses one pinned Qwen3-VL 4B Q4_K_M GGUF (~2.3 GiB)
for routing, planning, worker and review. No projector or 8B download in
basic mode. Start with sufficient free disk/RAM for the base model and
its dependencies (recommended 16 GiB RAM, more for 8B). Setup validates
each SHA-256 from the public manifest; repeated checks reuse files.
For an already downloaded copy, `--reuse-models --model-dir PATH` avoids
a duplicate download after checking exact hashes. Setup records the platform
dependency freeze in ignored local runtime; no cloud model or key fallback.

## Rooms and offline safety

The CEO routes direct tasks, the library plans and researches from model
knowledge only, engineering executes *text reasoning*, testing reviews
one possible revision, the basement houses scoped tools, and the training
room reflects a real owner-started adaptation. Review is model judgment, not
a promise of accuracy. No arbitrary model-provided shell commands, web
search, remote tools, automatic uploads, or general desktop automation.

Mac processes use a deny-external-network sandbox, tested with an external
socket denial probe. The user must disconnect physically to make the whole
machine offline. Windows/Linux interface checks are fail-closed at start
and while the loop runs; they are not equivalent to OS-level egress
sandboxing. Browser and unrelated programs are independent. Never expose
Open WebUI or the router to a LAN: single-user localhost only. Open WebUI
has no public auth in this isolated configuration. No model selection
downloads at runtime. Stop if a required local process or port fails.

### Optional Mac DeskDive

Only Apple Silicon Mac users should explore the optional `mac-calculator`
profile. Online setup downloads the additional pinned 8B + projector and
builds DeskDive v0.4.2 from its pinned public commit at source with Cargo
and Swift tooling. Then `portable.py run --disconnected --calculator` enables
the one-time, 90-second Calculator authorization. **Only the original lab's
specific 460×816 calibrated Basic Calculator arrangement was verified**; the
portable adapter remains experimental and must stop if its checks fail.
Other platforms keep all native GUI actions disabled. No arbitrary app control.

![Original lab Calculator result 56](docs/calculator-tested-mac.jpg)

*Original personal Mac lab: actual native Calculator showed 7×8 = 56,
verified separately by OCR. Not a Windows/Linux or all-app guarantee.*

### Optional supervised improvement

On Apple Silicon only, while online:
```sh
python3 training.py setup --online-setup
```
After disconnecting:
```sh
python3 training.py run --disconnected
```
The independent Qwen2.5 0.5B MLX QLoRA **routing-classifier** fixture uses
original labeled tasks and distinct validation/holdout splits. Max five
candidates, stop on regression or plateau, preserve best measured validation
candidate, evaluate the held-out split after selection, no automatic promotion.
The original lab improved tiny-model validation 6/18 to 11/18; the second
candidate regressed to 8/18 and stopped. Its active 4B router was stronger,
so nothing was promoted. It is not a vision model fine-tune, not generic
task accuracy, and not a Windows/Linux training implementation. Future
Torch/LoRA training needs a separate tested backend, independent data and
new held-out results. No private labels or weights are in this repository.

## Attribution

Original Gents room/sprite artwork and engine/UI snapshot from the Gents
workbench offline lab, MIT (see LICENSE). The optional native tool integrates
[DeskDive v0.4.2](https://github.com/lymvista/DeskDive/tree/d05fa9a9a4c071d33da37b86f848d7123b40ce1e)
(MIT OR Apache-2.0), downloaded independently, not vendored. This is an
independent Gents project, not an official release of either upstream.
Uses genuine [Open WebUI](https://github.com/open-webui/open-webui) independently
installed using its upstream terms; preserve its branding and license.
Model files fetched only from the pinned official Qwen GGUF repositories
and the MLX community conversion in the manifests; follow their respective
license terms and model cards. No model binaries redistributed.

If useful, [support continued work on GitHub Sponsors](https://github.com/sponsors/Monzingo89).

## Download source bundles

The [release assets](https://github.com/Monzingo89/gents-deskdive-offline/releases/latest)
offer source/setup ZIPs for Mac, Windows and Linux. Each has the same local
engine and assets plus its platform launcher. Extract locally; use the
setup/run steps above, not a system installer. The Mac portable smoke ran
actual inference and Open WebUI with sandbox denial (not a physical air gap).
The other packages are source-verified only; don't assume equivalent runtime
or training support.

### Dependency updates

Dependabot checks the independent Open WebUI and Apple Silicon trainer manifests weekly. Online setup reads those same manifests; it still stores a platform-specific freeze locally, and offline execution never installs updates. The older Mac freeze is evidence, not an installer for other platforms. Review updates and re-test offline before packaging a new release.

### Security status and local checks

Run `python -m unittest -v tests` for the dependency-free safety checks.
These checks do not certify the full installed model, Open WebUI, native
Calculator or trainer runtime. See the [December 26 dependency audit](docs/dependency-audit-2026-12-26.md):
the historical Mac environment has unresolved critical/high **transitive**
advisories despite the direct dependency alert list being empty. Keep the
current runtime isolated and avoid untrusted files or data. A new release
requires a separately resolved and audited runtime, followed by actual
offline inference and platform-specific tests.
