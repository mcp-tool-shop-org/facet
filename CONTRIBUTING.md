# Contributing to facet

Thank you for your interest in contributing to `facet`. Before making changes,
please read [CLAUDE.md](CLAUDE.md) for the repository's measurement discipline,
gate rules, and experiment workflow.

## Development Setup

`facet` uses [uv](https://docs.astral.sh/uv/) with a committed `uv.lock` for
deterministic Python 3.12 environments (Python 3.11 through 3.14 support the
full 8-tool `open3d>=0.20.0` measurement suite from PyPI):

```bash
git clone https://github.com/mcp-tool-shop-org/facet.git
cd facet
# On minimal headless Ubuntu/Debian containers, open3d 0.20.0 links these shared libs:
#   sudo apt-get update && sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1
uv sync --frozen --python 3.12 --all-extras --dev
```

For the Astro/Starlight documentation site under `site/` (Node.js 22+):

```bash
cd site
npm ci
npm run build
```

## Linting and Static Checks

Run Ruff across the codebase before opening a pull request:

```bash
uv run --frozen ruff check .
```

If you add, rename, or remove tracked directories or files, update and verify
the committed Atlas repository map:

```bash
npx --yes @dogfood-lab/atlas@1.29.0 map
npx --yes @dogfood-lab/atlas@1.29.0 check
```

All tracked text files use LF line endings (`.gitattributes`), and tool/CLI
output must remain pure ASCII so it runs identically on `cp1252` and `utf-8`
consoles.

## Running the Test Suite

The test suite has two tiers:

- **Hermetic tier (runs anywhere and in CI):** exercises the index, MCP
  servers, schema/canon validators, fuzz corpus, and synthetic mesh fixtures
  with warnings treated as errors per `pytest.ini` (which keeps the CUDA
  Open3D `ImportWarning` suppressed):

  ```bash
  uv run --frozen pytest -m "not artifacts"
  ```

  If you are editing docs or corpus files while the suite is running, add
  `and not fold` (`-m "not artifacts and not fold"`) so live-corpus index
  checks do not race your edits.

- **Artifacts tier (local recorded trees only):** replays recorded runs under
  `FACET_ASSETS` and skips automatically with an explicit reason when those
  trees are absent.

Every code change to `tools/` must carry corresponding regression or invariant
coverage in the same commit. Note that `tests/test_t34_front_door_counts.py`
pins the collected test item counts across the repository's documentation
surfaces, and `tools/record_mcp.py` certifies the derived SQLite+FTS5 record
index (`docs/index/facet.db` + `docs/index/facet.db.cert.json`).

## Fuzzing

An Atheris fuzz target lives at `fuzz/fuzz_facet.py` and exercises `facet`'s
CPU-only schema, profile, CLI scope, and verification-transcript parsers. Its
seed and edge-case corpus runs deterministically under `pytest` via
`tests/test_fuzz_corpus.py`.

## Pull Request Workflow

1. Create a feature or fix branch from `main`.
2. Keep changes focused and ensure all gates (`ANDON:` raises, never bare
   `assert`) remain intact under `-O` and `PYTHONOPTIMIZE=1`.
3. Verify `uv run --frozen ruff check .`, `npx --yes @dogfood-lab/atlas@1.29.0 check`,
   and `uv run --frozen pytest -m "not artifacts"` pass cleanly.
4. Sign off commits under the [Developer Certificate of Origin (DCO)](https://developercertificate.org/)
   (`git commit -s` -> `Signed-off-by:`), follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
   and [GOVERNANCE.md](GOVERNANCE.md), and open a pull request against `main`
   describing what was measured and why.

For security vulnerabilities, please do **not** open a public issue; follow the
private disclosure instructions in [SECURITY.md](SECURITY.md).
