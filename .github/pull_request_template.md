## Summary

Describe what changed and why. Note any measured before/after behavior and whether failures return exit `4` (`REFUSED`) or `ANDON:` diagnostics cleanly.

## Contributor Checklist

- [ ] Hermetic pytest passes locally: `uv run --frozen pytest -W error -m "not artifacts"`
- [ ] Ruff passes: `uv run --frozen ruff check .`
- [ ] Changes under `tools/` use 7-bit ASCII and LF line endings (no CRLF or non-ASCII bytes)
- [ ] Gates use explicit `ANDON:` raises / refusals rather than bare `assert` (safe under `-O` / `PYTHONOPTIMIZE=1`)
- [ ] If `docs/handbook/` was edited, synced site pages without hand-editing generated files: `python docs/handbook/sync_to_site.py --check`
- [ ] If tracked files or directories were added, renamed, or removed, ran `npx --yes @dogfood-lab/atlas@1.29.0 check`
- [ ] If this PR prepares a release tag, verified five-site version parity (`pyproject.toml`, `package.json`, `bin/facet.js`, `tools/record_mcp.py`, `server.json`) plus non-empty `.github/release-notes-vX.Y.Z.md`
- [ ] Commits are signed off for DCO (`git commit -s`)

## Notes on Environment

- Python interpreter used (note split setup: CI/MCP vs TRELLIS reconstruction):
- Venue (local CPU/GPU, cloud GPU, CI only):
- Any `artifacts`-tier tests run or skipped:
