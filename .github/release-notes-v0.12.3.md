## facet v0.12.3

### Highlights

- **Immutable GitHub Release & `npx` Binary Alignment (`@mcptoolshop/facet@0.12.3`, `facet-mcp==0.12.3`)**: Cuts a clean tag-driven immutable release so the Cosign-signed `facet-0.12.3-win-x64.exe` and `facet-0.12.3-linux-x64` standalone binaries, `checksums-0.12.3.txt`, PyPI `facet-mcp==0.12.3`, npm `@mcptoolshop/facet@0.12.3`, and Official MCP Registry `io.github.mcp-tool-shop-org/facet` (`0.12.3`) resolve 1:1 without GitHub Immutable Release tag conflicts.
- **Includes All `v0.12.2` Dogfood Swarm & Full-Treatment Additions (`121` findings fixed across 15 waves)**:
  - Portable `PIPELINE_STACK.json` + `tools/pipeline_stack_audit.py` (`toolchains[]`, `--check-env` / `--strict-env`, structured exit-4 JSON refusal, Atheris selector 5).
  - Upstream zero-clip rig deformation preflight (`tools/charter_preflight.py --check-rig-deformation`) and `"rigid_armor_weights"` `facet_stages` provenance.
  - `--version` and `--self-check [--json]` diagnostics on both `facet-measure` and `facet-mcp`.
  - Enriched `server.json`, offline handbook link-target verification, custom `favicon.svg`, and `1200x630` `og-card.png` social preview.
