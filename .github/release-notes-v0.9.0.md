## facet v0.9.0

### Highlights

- **Full 8/8 `facet-measure` support on Python 3.11-3.14 (`open3d>=0.20.0`) + `facet-measure` CLI entrypoint**: Upgraded `measure-full` to `open3d>=0.20.0; python_version < '3.15'` now that upstream Open3D publishes official `cp310-cp314` wheels on PyPI, and registered `facet-measure = "measure_mcp:main"` alongside `facet-mcp` and `facet-index`.
- **100% Per-Field MCP JSON Schema Descriptions & Reference Tables (`AUD-03`, `E19 Want 9`)**: Populated pure-ASCII `Field(description=...)` annotations across every parameter of all 6 `facet-mcp` tools and all 8 `facet-measure` tools (pinned hermetically in `T103`), and added complete parameter/tier reference tables to `README.md` and the Starlight Handbook (`reference.md`).
- **3D Pipeline State Safety, Island-Bounded UV Dilation, & Per-Island Stroke Seam Levelling (`DEF-07`, `DEF-01`, `DEF-02`)**:
  - `tools/texpass_iter.py selftest` now executes inside an isolated temporary directory, leaving live `--state` trees 100% byte-identical (`T104`).
  - `tools/texpass_finalize.py --island-bounded` confines Phase 1 hole flood strictly within valid 4-connected UV islands without wrap-around before 16-step mip-gutter dilation, eliminating cross-island gutter bleed (`T105`).
  - `tools/texpass_iter.py commit --seam-sigma <float>` applies per-island regularized Gaussian Shepard boundary tonal-offset levelling strictly onto newly committed texels while preserving `0.000000` delta on already-styled texels (`T105`).
- **Environment-Gated Active Route Paths (`AUD-04`)**: Consolidated hardcoded rig paths in `reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, and `texpass_loop.ps1` behind `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON`, and `$BLENDER`, failing closed with exit `4 = REFUSED` when required resources are unset or missing (`T104`).
- **Governance, Official MCP Registry (`server.json`), & Front-Door Reconciliation (`AUD-01`, `AUD-02`, `AUD-05`, `AUD-07`)**: Added `CODE_OF_CONDUCT.md`, `GOVERNANCE.md` (including the 19-control OSPS Baseline-2 & OpenSSF Silver evidence map), and `server.json` (`io.github.mcp-tool-shop-org/facet`), upgraded CI to Node 24 and `@dogfood-lab/atlas@1.29.0`, and reconciled `SHIP_GATE.md`, `SECURITY.md`, and localized READMEs.
