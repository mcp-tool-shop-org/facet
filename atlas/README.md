# facet: how it works

Mapped at 2026-12-26 from commit c440138 by Atlas 1.29.0.

## What this is

11 parts, mostly Python (371 files), CSS (2), GDScript (2), JavaScript (2), TypeScript (2), Astro (1), PowerShell (1) and shell (1). Work enters through 8 doors; the busiest is ci, which reaches 4 parts. It publishes to npm and PyPI. It deploys a site to GitHub Pages. People run facet, facet-index, facet-mcp and facet-measure.

## What changed since 2026-12-26 (55a4631)

- ci now also checks tools/biophysical_skin_eyes.py, tools/compile_fur_groom.py, tools/microsurface_presets.py and 1 more.
- PIPELINE_STACK.json is now also read by docs/experiments/E77-slice3-skin-stubble-pores-eyes-report.md and docs/experiments/E78-slice4-fur-anisotropy-microsurface-runtime-hooks-report.md.
- docs/experiments/E77-slice3-skin-stubble-pores-eyes-report.md is now read by docs/index/facet.db.cert.json.
- docs/experiments/E77-slice3-skin-stubble-pores-eyes-spec.md is now read by docs/index/facet.db.cert.json.
- And 2 more new writers and readers of places.
- 11 files added and 24 changed content, across 5 parts.

## What comes in

1. **ci.** On a pull request; on a push to main touching 20 paths; or by hand. Runs docs/handbook/sync_to_site.py, tests/test_t27_packaging_shape.py, tools/pipeline_stack_audit.py and 139 more; checks docs/, fuzz/, tools/_blender_lod.py and 227 more.
2. **Release.** When a tag matching `v*` is pushed; or by hand. Checks server.json. On a tag push, it also builds tools/record_mcp.py; checks tools/diagnostics/ and tools/verify/.
3. **Deploy site to GitHub Pages.** On a pull request touching 2 paths; on a push to main touching 2 paths; or by hand. Runs site/astro.config.mjs and site/src/.
4. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`41 9 * * 5`), Friday at 09:41 UTC; or by hand. Runs no file this map can see.
5. **facet** (a command people run). Runs bin/facet.js.
6. **facet-index** (a command people run). Runs tools/facet_index.py.
7. **facet-mcp** (a command people run). Runs tools/record_mcp.py.
8. **facet-measure** (a command people run). Runs tools/measure_mcp.py.

## What happens through ci

1. The workflow runs docs/handbook/sync_to_site.py in docs, tests/test_t27_packaging_shape.py and tests/ in tests, and tools/pipeline_stack_audit.py in tools; it checks docs/ in docs, fuzz/ in fuzz, and 228 files in tools.
2. It writes to site/src/content/docs/handbook/.

## Who reads the results

- **site/src/content/docs/handbook/** is read by site/astro.config.mjs, and by 1 test.

## The other doors

**Release** checks server.json, checks tools/diagnostics/ and tools/verify/ on a tag push, and publishes to npm and PyPI, creates a GitHub release, and builds tools/record_mcp.py into binaries for Linux and Windows and uploads them to the release, on a tag push.

**Deploy site to GitHub Pages** runs site/astro.config.mjs and site/src/, and deploys the site on a push to main or by hand.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**facet** (a command people run) runs bin/facet.js.

**facet-index** (a command people run) runs tools/facet_index.py.

**facet-mcp** (a command people run) runs tools/record_mcp.py.

**facet-measure** (a command people run) runs tools/measure_mcp.py.

## What breaks what

- **tools** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 5 doors.

## What tends to change together

- **tools/intrinsic_svbrdf_fuse.py** and **tools/segment_3d_materials.py** changed together in 5 of 6 commits, inside the tools part.
- **tests/test_t41_instrument_census.py** and **tools/instrument_census.py** changed together in 9 of 11 commits, and the tests part imports the tools part.
- **bin/facet.js** and **tools/record_mcp.py** changed together in 23 of 31 commits, though neither part imports the other.
- **tools/kit_prepare.py** and **tools/ship_rig.py** changed together in 4 of 6 commits, inside the tools part.
- **tests/test_t41_instrument_census.py** and **tests/test_t62_recorded_invocation_form.py** changed together in 7 of 12 commits, inside the tests part.

Confidence is low: fewer than 25 source files reach 10 revisions in the window.

Window: 180 days; a pair counts from 3 shared commits, since 13 source files reach 10 revisions; the floor rises to 10 when 25 do.

## What no test touches

- **bin** is imported by no test.

## Written but never read

- **docs/brand/four-accepted-assets.png** is written by docs/brand/make_asset_sheet.py and read by nothing else in this repository.
- **docs/experiments/E04-brush-prompts.json** is written by tools/diagnostics/e04_make_brush_prompts.py and read by nothing else in this repository.
- **docs/experiments/E14-brush-prompts.json** is written by tools/diagnostics/e14_make_brush_prompts.py and read by nothing else in this repository.

## Helpers that look duplicated

No two parts export a helper that looks alike.

## Generated, never hand-edited

- **docs/brand/four-accepted-assets.png** is written by docs/brand/make_asset_sheet.py when run from the repository root, and committed.
- **docs/experiments/E04-brush-prompts.json** is written by tools/diagnostics/e04_make_brush_prompts.py.
- **docs/experiments/E14-brush-prompts.json** is written by tools/diagnostics/e14_make_brush_prompts.py when run from the repository root, and committed.
- **site/src/content/docs/handbook/** is written by docs/handbook/sync_to_site.py.

## Hand-authored

People write .claude/, .github/, canon/, profiles/ and the repository root; 107 writes with paths built at run time may land here.

## Where to start

tools/record_mcp.py → tools/facet_index.py

Read those in order to follow one run of facet-mcp end to end. This path follows facet-mcp (a command people run) from its entry, since ci runs only tests, scripts that import no code here and checks.

## What this map cannot see

- 11 imports could not be resolved: `tests/conftest.py` imports a path built at run time; `tests/test_fuzz_corpus.py` imports `fuzz_facet`, which is no module on its import path and no declared dependency; `tests/test_t103_mcp_field_descriptions.py` imports a path built at run time; and 8 more.
- 107 writes and 54 reads use paths built at run time and are not named here.
- 1 write goes to places this repository does not track, so it is not listed as generated.
- 541 writes and 193 reads go to a path their caller passes, not to this repository.
- 6 writes and 12 reads go to the directory the command is run in or a path their caller passes, not to this repository.
- 11 reads go to the directory the command is run in (docs/ and tools/), not to this repository.
- Statistics confidence is low: fewer than 25 source files reach 10 revisions in the window.

Regenerate with `npx --yes @dogfood-lab/atlas map`.
