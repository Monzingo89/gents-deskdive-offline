# Dependency risk snapshot · 2026-12-26

This is an advisory inventory, **not a security certification**. The portable
repository intentionally runs only on an isolated computer with localhost
services, no cloud fallback, no network-facing Open WebUI, and no untrusted
documents, checkpoints, data stores or extensions. Do not expose the current
runtime to a LAN or use it as a public service. Localhost and sandboxing limit
network exposure but do not remove vulnerabilities in dependencies.

## Scope and findings

- GitHub Dependabot's alert list returned no entries. Security updates and
  secret scanning/push protection were enabled. The existing grouped
  Transformers update PR (#1) had no status checks.
- Independently queried the public PyPI advisory database through the
  [OSV batch API](https://google.github.io/osv.dev/post-v1-querybatch/)
  for 227 distinct package/version pins: the checked-in original Mac
  Open WebUI freeze plus the direct trainer manifest. OSV returned advisory
  matches for 11 versions. The actual installed Mac Open WebUI runtime
  matched the included freeze and the eleven flagged versions.
- GitHub's advisory records report the severity and fixed versions below.
  These are dependency-version matches, not proof that the vulnerable
  functionality is reachable through the narrow local Gents routes.

| Package in Mac freeze | Highest reported severity | GitHub advisory records | Reported patched version |
| --- | --- | --- | --- |
| chromadb 1.5.9 | Critical | [36p7](https://github.com/advisories/GHSA-36p7-vc44-83pf), [f4j7](https://github.com/advisories/GHSA-f4j7-r4q5-qw2c), [2wm9](https://github.com/advisories/GHSA-2wm9-hf6c-p5cr), [xph7](https://github.com/advisories/GHSA-xph7-9rjv-w5fr) | None listed |
| orjson 3.13.0 | Critical | [x24x](https://github.com/advisories/GHSA-x24x-6cph-g679), [8w9h](https://github.com/advisories/GHSA-8w9h-qcf8-jg86), [gxwc](https://github.com/advisories/GHSA-gxwc-9pfr-x84p), [xx49](https://github.com/advisories/GHSA-xx49-6mph-j9xm) | None listed |
| cryptography 48.0.1 | High | [g6cj](https://github.com/advisories/GHSA-g6cj-pr64-35w5), [jwv3](https://github.com/advisories/GHSA-jwv3-5hgf-82ww), [m2h6](https://github.com/advisories/GHSA-m2h6-j472-rp4c) | 49.0.0 / 50.0.0 |
| fsspec 2025.3.0 | High | [27vj](https://github.com/advisories/GHSA-27vj-qcqg-25rc) | 2026.6.0 |
| pyarrow 20.0.0 | High | [rgxp](https://github.com/advisories/GHSA-rgxp-2hwp-jwgg) | 23.0.1 |
| pypdf 6.21.4 | High | [vxwm](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w) | 7.2.0 |
| transformers 5.5.4 | High | [p9cj](https://github.com/advisories/GHSA-p9cj-vqc4-6qf6), [x9r9](https://github.com/advisories/GHSA-x9r9-c232-4q39), [xrqw](https://github.com/advisories/GHSA-xrqw-3rrv-vx5w) | 5.10.0 / 5.25.0; one advisory has no patch listed |
| accelerate 1.13.0 | Medium | [4j2p](https://github.com/advisories/GHSA-4j2p-28q2-5m79) | None listed |
| anthropic 0.86.0 | Medium | [q5f5](https://github.com/advisories/GHSA-q5f5-3gjm-7mfm), [w828](https://github.com/advisories/GHSA-w828-4qhx-vxx3) | 0.87.0 |
| datasets 4.0.0 | Medium | [379c](https://github.com/advisories/GHSA-379c-qx7v-6h59) | 5.0.1 |
| pillow 13.0.0 | Medium | [rr9w](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) | None listed |

Open WebUI 0.14.3 pins several affected transitive versions directly in
its distribution metadata, including ChromaDB, cryptography, pyarrow,
pypdf, accelerate, datasets, Pillow, Transformers and anthropic. Do not force incompatible
versions into the working offline environment. Its historical freeze is
evidence, not a cross-platform install lock.

## Release gate and maintenance

1. Keep this known environment isolated for synthetic/local regression only.
2. Resolve the critical/high advisories by testing an upstream Open WebUI
   release with compatible dependency versions, or by making a deliberately
   smaller local chat frontend a separate, tested optional runtime.
3. Re-resolve and audit **all** transitive dependencies in an isolated venv,
   on the actual target platform. Some advisory records above have no
   patched version listed; ordinary version bumps cannot establish safety.
4. Run the standard-library unit checks, test actual local inference and
   Open WebUI health, verify denial of external sockets and native tool
   safeguards, and verify platform bundles before release.
5. Do not auto-merge a runtime dependency PR merely because a syntax/unit
   job is green. Those checks do not install or exercise the new dependency
   runtime. The native Calculator and optional voice/trainer paths need
   their own hardware-appropriate validation.

No dependencies, model weights, or original release packages were changed by
this audit. No release or external deployment was performed.
