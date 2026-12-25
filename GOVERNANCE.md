# Project Governance

This document defines the governance model, roles and responsibilities, origin
sign-off policy, maintainer continuity posture, and OpenSSF Best Practices /
OSPS Baseline Level 2 control mapping for `mcp-tool-shop-org/facet`.

## 1. Roles and Separation of Powers

`facet` enforces a three-role epistemic and engineering constitution documented
in [CLAUDE.md](CLAUDE.md):

| Role | Authority and Responsibilities | Hard Boundaries |
|---|---|---|
| **Director** (`mcp-tool-shop`) | Project owner, sole human release/certification authority, and visual judge of every 3D asset and sheet at full inspection zoom. | Does not self-grade technical experiment rulings by proxy metrics; approves public release tags and external registry/store submissions. |
| **Advisor / Orchestrator** | Authors pre-registered experiment specifications, evaluates empirical reports, folds rulings into the repository by annotating superseded claims *in place* beside falsifying measurements, and enforces CI / packaging / security gates. | Does not execute blind measurements after inspecting candidate outputs; never silently deletes overturned claims. |
| **Executor / Builder** | Runs tools in isolated worktrees, records quantitative predictions on disk before inspecting outputs, writes regression/invariant tests in the same commit as any `tools/` change, and halts unconditionally at every `ANDON:` gate. | No unilateral merge, release tag, shared-memory write, or unbudgeted GPU/cloud spend authority; barred from qualitative self-grading vocabulary. |

## 2. Maintainer Continuity and Bus Factor Disclosure

- **Current human maintainer count (`bus_factor`):** **`1`** (`mcp-tool-shop`,
  contact `64996768+mcp-tool-shop@users.noreply.github.com`).
- **Continuity mitigations in place:**
  1. Every technical decision, falsified hypothesis, and tool replacement is
     preserved in `docs/experiments/` (indexed into `docs/index/facet.db` with
     four-leg deterministic verification via `record-index`) and runnable
     counter-examples in `tools/superseded/`.
  2. Builds, dependencies, and releases are 100% automated and locked in Git
     (`uv.lock`, `package-lock.json`, `.github/workflows/ci.yml`,
     `.github/workflows/release.yml`) with OIDC Trusted Publishing (no
     long-lived personal tokens required to rebuild or verify).
  3. All code and documentation are MIT-licensed with an exclusively
     commercial-clean dependency chain, enabling immediate fork continuity.
- **Implication for OpenSSF Gold:** Because `bus_factor = 1`, OpenSSF Best
  Practices Gold criteria requiring `bus_factor >= 2` and `two_person_review`
  (`>= 50%` independent human reviewer sign-off) are transparently disclosed as
  unmet until a second human maintainer joins.

## 3. Developer Certificate of Origin (DCO) and Contribution Policy

All contributions (human or supervised builder) are licensed under the
[MIT License](LICENSE) and follow the [Developer Certificate of Origin v1.1](https://developercertificate.org/).
Contributors certify origin by adding a `Signed-off-by:` trailer (`git commit -s`)
matching their Git author identity and passing all automated checks documented in
[CONTRIBUTING.md](CONTRIBUTING.md).

## 4. Architectural Documentation Map (`documentation_architecture`)

| Surface | Location | Scope |
|---|---|---|
| **Published packages (`facet-mcp`, `@mcptoolshop/facet`)** | `pyproject.toml`, `package.json`, `bin/facet.js`, `server.json`, `tools/facet_index.py`, `tools/record_mcp.py`, `tools/measure_mcp.py` | Dual-registry MCP servers (`facet-mcp` 6 tools, `facet-measure` 8 tools), `facet-index` CLI, and SHA-256-verified npm binary launcher. |
| **3D asset production bench (local research pipeline)** | `tools/`, `profiles/`, `canon/`, `docs/handbook/`, `docs/tools.md`, `docs/known-defects.md` | Clay-first TRELLIS.2 reconstruction, Open3D raycast conditioning, mesh-owned twins, lossless UV brush loop, AOV composition, and canon spend gates. |
| **Committed architecture map** | `atlas/` (verified in CI via `@dogfood-lab/atlas@1.29.0 check`) | Machine-verified module boundaries and dependency graph across the repository. |
| **Empirical decision record** | `docs/experiments/`, `docs/index/conventions.json`, `docs/index/facet.db` | Numbered experiment specs, reports, rulings, and four-leg-verified SQLite+FTS5 index. |

## 5. OpenSSF Silver & OSPS Baseline Level 2 (`v2026.08.28`) Evidence Map

Reference evidence for [`bestpractices.dev/projects/17748`](https://www.bestpractices.dev/projects/17748):

| Control Family | Criteria Covered | Repository Evidence |
|---|---|---|
| **Access Control (`OSPS-AC`)** | MFA on GitHub/npm/PyPI, OIDC Trusted Publishing (`id-token: write`), least-privilege workflow `permissions: contents: read`, `persist-credentials: false`. | `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/workflows/scorecard.yml` |
| **Build & Release (`OSPS-BR`)** | SHA-pinned GitHub Actions, frozen `uv.lock` + `package-lock.json` (`[OSPS-BR-05.01]`), keyless Sigstore Cosign signatures (`*.sigstore.json`), GitHub build provenance attestations (`actions/attest-build-provenance`), PyPI/npm OIDC provenance, immutable draft-then-publish releases (`[OSPS-BR-06.01]`). | `.github/workflows/release.yml`, `uv.lock`, `package-lock.json`, `tests/test_t27_packaging_shape.py` |
| **Documentation (`OSPS-DO`)** | User/operator install guide, complete 14-tool MCP parameter reference, architectural overview, support lifecycle (`main` rolling), known defects ledger. | `README.md`, `site/src/content/docs/handbook/reference.md`, `docs/known-defects.md`, `SHIP_GATE.md` |
| **Governance (`OSPS-GV`)** | 3-role constitution, Contributor Covenant 2.1 Code of Conduct, contribution + DCO guide, transparent `bus_factor = 1` disclosure. | `GOVERNANCE.md`, `CLAUDE.md`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md` |
| **Legal (`OSPS-LE`)** | MIT License on repository and packages; strict commercial-clean third-party policy with runtime `nvdiffrast` tripwire. | `LICENSE`, `pyproject.toml`, `package.json`, `README.md` (**Licence position**) |
| **Quality (`OSPS-QA`)** | Strict-warning hermetic CI test suite (`pytest -W error -W "ignore:Open3D was built with CUDA support:ImportWarning" -m "not artifacts"`), inverse-guard (`can-fail`) assertions, `ruff` lint, Atlas architecture check, clean-venv wheel functional smoke tests. | `.github/workflows/ci.yml`, `pytest.ini`, `tests/` |
| **Security Assessment (`OSPS-SA`)** | Measured threat model (data touched/untouched, zero network egress in `facet-mcp`, loopback ComfyUI defaults, `$FACET_MODELS`/`$FACET_ASSETS` fail-closed gates), CodeQL SAST, Atheris CPU fuzzing + corpus replay. | `SECURITY.md`, `.github/workflows/codeql.yml`, `fuzz/fuzz_facet.py`, `tests/test_fuzz_corpus.py` |
| **Vulnerability Management (`OSPS-VM`)** | Private GitHub Security Advisories + maintainer email (`48h` ack / `7d` triage / `30d` fix target) (`[OSPS-VM-01.01]`, `[OSPS-VM-03.01]`), CI `pip-audit -s osv` + `npm audit --omit=dev`, `.github/dependabot.yml` across 4 ecosystems. | `SECURITY.md`, `.github/dependabot.yml`, `.github/workflows/ci.yml` |
