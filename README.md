<p align="center">
  <a href="README.md">English</a> | <a href="README.ja.md">日本語</a> | <a href="README.zh.md">中文</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.pt-BR.md">Português (BR)</a>
</p>

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/brand/main/logos/facet/readme.png" alt="facet" width="400">
</p>

<p align="center">
  <a href="https://github.com/mcp-tool-shop-org/facet/actions/workflows/ci.yml"><img src="https://github.com/mcp-tool-shop-org/facet/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT License"></a>
  <a href="docs/experiments/"><img src="https://img.shields.io/badge/record-spec%20%E2%86%92%20report%20%E2%86%92%20ruling-8a6f3f" alt="The record"></a>
  <a href="https://mcp-tool-shop-org.github.io/facet/"><img src="https://img.shields.io/badge/landing%20page-live-2ea043" alt="Landing page"></a>
  <a href="https://m8ven.ai/mcp/mcp-tool-shop-org/facet?s=readme"><img src="https://m8ven.ai/badge/mcp/mcp-tool-shop-org/facet" alt="M8ven Score"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/mcp-tool-shop-org/facet"><img src="https://api.scorecard.dev/projects/github.com/mcp-tool-shop-org/facet/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://www.bestpractices.dev/projects/17748"><img src="https://www.bestpractices.dev/projects/17748/badge" alt="OpenSSF Best Practices"></a>
</p>

<p align="center">
  <strong>A styled 2D concept goes in. A textured 3D asset comes out.</strong><br>
  Local-first — your own GPU, with a metered cloud step where it will not fit<br>
  No non-commercial licence anywhere in the chain
</p>

---

[Watch a reconstructed character walk and sprint](https://mcp-tool-shop-org.github.io/facet/#crossing) · [Inspect the model handoff](https://mcp-tool-shop-org.github.io/facet/handbook/crossing/)

The style is applied **on the asset**, in texture space — not painted per view and
stitched together afterwards. Feed the route a form-exaggerated clay concept and it
returns a textured mesh whose color came from a styled reference of *that* mesh,
with everything the reference could not see filled by a masked inpainting brush and
a surface-aware dilation.

Named for both halves of the problem: the polygons, and the face they have to hold.

## Install

The route itself is a set of local scripts you invoke against paths you type — clone
the repo and read [getting started](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Two MCP servers and one CLI ship as packages** — the record index, so an assistant can
query the evidence trail instead of reading it, and the 3D measurement server (added in
v0.4.0 and unified across Python 3.11–3.14 in v0.9.0), so two assets measured months apart
go through one provenance-hashed code path.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
pip install "facet-mcp[face]"          # direct LiteRT 478-pt FaceMesh V2, Tier 1-3 FACS & JALI FACE_PMBANK_v1
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Headless Linux (Debian/Ubuntu) note:* `open3d 0.20.0` links runtime shared libraries not preinstalled on minimal containers — run `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` before `facet-measure`.

Add both stdio servers to your MCP client configuration (`claude_desktop_config.json`, `.mcp.json`, or IDE settings):

```json
{
  "mcpServers": {
    "facet-record": {
      "command": "npx",
      "args": ["-y", "@mcptoolshop/facet"],
      "env": { "FACET_INDEX_DB": "/path/to/facet/docs/index/facet.db" }
    },
    "facet-measure": {
      "command": "facet-measure"
    }
  }
}
```

`facet-mcp` is the stdio MCP server over the record (six tools, with the four-leg verify
as a refusing health surface), `facet-index` is the one-shot CLI (`build` / `verify` /
`q` / `claims`), and `facet-measure` (registered as a console script in v0.9.0) is the
stdio MCP server over the eight numeric 3D mesh and texture comparators. Run `facet-mcp`
or `facet-index` from inside a checkout, or pass `--db` / `$FACET_INDEX_DB`.

### `facet-mcp` — 6 decision-record MCP tools

Every parameter carries an explicit JSON Schema `description` (`T103`) and every tool
declares 4-hint `ToolAnnotations`:

| Tool | Parameters | Mutability & Behavior |
|---|---|---|
| `record_health` | *(none)* | Read-only. Returns certificate health (`SERVING`, `SERVING_STALE`, or `REFUSING`), per-leg four-leg status, and corpus staleness delta. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | Read-only. BM25-ranked SQLite FTS5 search across `"all"` or one of `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Refuses if unverified. |
| `record_get` | `table: str`, `key: str` | Read-only. Point lookup of a single indexed row by primary key or `id` returned from `record_query`. |
| `record_claims` | *(none)* | Read-only. Sweeps current-state prose claims across governed docs against indexed ground truth. |
| `record_verify` | *(none)* | Idempotent sidecar write (`<db>.cert.json`). Executes the four verification legs (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(none)* | Idempotent derived-DB rebuild (`docs/index/facet.db` + `<db>.cert.json`) from the markdown corpus, followed immediately by four-leg verification. |

### `facet-measure` — 8 numeric 3D measurement MCP tools (updated in v0.9.0)

`facet-measure` answers the **numeric half** of a comparison and never says whether output
is good. Every payload carries the server version, the instrument's own file hash and a
config hash, and `measure_report` **refuses** to compare across a mismatch — which is the
property the whole thing exists for.

Verified by running a **verb** rather than `--help` — a control mesh returns 786,432 faces
with a full identity envelope on a machine with no checkout on it.

| your Python | `pip install "facet-mcp[measure-full]"` gives you |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **all eight tools** — `open3d>=0.20.0` installs official `cp310–cp314` wheels from PyPI |
| **3.15+** (or `facet-mcp[measure]`) | four light tools (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`); the four Open3D raycast/UV tools exit **`4` REFUSED** naming `open3d` |

*⚑ Updated in place at v0.9.0 (2026-12-19): through v0.8.3 `open3d 0.19.0` published only
`cp38–cp312` wheels on PyPI, so Python 3.13 defaulted to 4-of-8 tools unless an Open3D
`main-devel` wheel URL was installed manually ([E31](docs/experiments/E31-ruling.md)).
Upstream `open3d 0.20.0` now ships `cp310–cp314` wheels on PyPI, moving the marker to
`python_version < '3.15'`. Note that the identity envelope still records the instrument
file hash rather than third-party library versions.*

| Tool | Extra Tier | Parameters | Wrapped Instrument & Measurement |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — vertex/face census, orthogonal silhouette areas, head-band polygon share, surface curvature. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — connected components, boundary/non-manifold edges, watertightness, Euler characteristic. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — byte, pixel, `.npy` array, or JSON equivalence check across files or state directories. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | In-process hash-guarded payload diff (`left` + `right`, zero external deps) or `verify/gate1_sheet.py` comparison PNG (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — Open3D raycast upper bound of valid UV texels reachable by a camera ring. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — front/back raycast view-ray thickness percentiles for `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — share of projected stage-1 paint landing on invalid/off-surface UV texels. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — `reference` / `brush` / `dilation` valid-texel attribution shares (+ per-component breakdown). |

*Through v0.3.1 the wheel held two `.py` files and none of the measurement instruments,
so an installed measurement server had nothing to invoke. Nobody noticed for four
releases because this repo IS the checkout: the tool worked where it was built and had
never been anywhere else.*

⚠ **`pip install facet-mcp` was broken in every released version through v0.3.0, and is
fixed in v0.3.1.** The wheel installs `facet_index` as a top-level module, so up to and
including v0.3.0 it resolved the record's location against `<venv>/Lib` — which holds
neither corpus nor index — and `build`, `claims`, and `q` without `--db` all failed.
**On v0.3.0 or earlier, use the `npx` binary above.**

From v0.3.1 the root is resolved by **testing for the record** rather than by assuming it:
run either command from inside a checkout and it finds it; run it from anywhere else and
it exits **`4` REFUSED**, naming both directories it tried and both markers it looked for.
`$FACET_INDEX_DB` is now read by both commands, and it selects which *index*, never which
*corpus*. Measured on a wheel built from `main` and installed into a clean venv —
[E24](docs/experiments/E24-ruling.md).

*This block has been corrected twice. It first read `pipx install facet-mcp # or the Python package directly`, until v0.3.0's read-back ran a **verb** instead of `--help`.
It then said the wheel "works only for `q` and `claims`" — **`claims` did not work
either**, which E24 found by running it. Both corrections are in
[known-defects.md](docs/known-defects.md) with their measurements.*

## Where it stands

**Four accepted assets, across four subject classes, at zero credits.** Each was ruled
by the Director at his own zoom — on the GLB, or on full-size sheets — not by a metric
clearing a threshold.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| subject | class | accepted | reference / brush / dilation |
|---|---|---|---|
| **Character (W3)** | humanoid | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | vehicle, thin rigging | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | beast, wing membranes | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | prop, near-2D, grey-on-grey | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Shares are of valid texels, and **they are not comparable across subjects** — a ship
hides most of itself from eye level and an animal hides half. Read each against its own
pre-registered reach ceiling, against which they land **86–93%**: the difference between
the rows is geometry, not regression. [Full numbers, with their denominators](docs/handbook/subjects.md).

**A fifth subject is mid-loop, and it is the first built reference-first
(2026-08-17 → 2026-08-19).** A1, "the archivist", was started from a reference carrying its
own embedded recipe rather than from a clay concept, and every stage since has been gated on
that: canon ratified at **16/16 surfaces** before a mesh existed, a mesh approved at the
Director's eye, a venue that reproduced the reference **pixel-identically three times**, an
accepted eight-view twin ring with a sha256 manifest, and two named contamination failures
each measured to a mechanism before anything was changed. The bake was approved
[2026-08-19](docs/experiments/E70-baked-look-report.md) — **on identity and the garment
set, and that is the whole scope of that approval.**

**Then the brush opened, and it writes into holes only.** Stroke one landed at yaw 90 on
2026-08-19: the invariance ANDON read **0.014 lv with a largest hot component of 0 px**
outside the figure across 472,318 px tested, and `commit` wrote **3,585 texels**, taking holes
**2,044,423 → 2,040,838** with the source atlas re-verified byte-identical afterwards. At
the Director's zoom the pale triangle at the vest collar-to-shoulder went plum and the seam
reads as one garment. It did not invent a face, turn the head, or paint a second vest.

**The methodological result matters more than the asset.** Across that whole arc the
ControlNet strength was never touched — every fix **removed a cause** rather than applying
force against one. Two of the failures were the advisor's own specification defects, caught by
executor seats and by an outside review channel before a credit was spent, and both are named
in the record with the measurement that overturned them.

**It is a pipeline, not a one-character generator.** Contradict the specification on
eight named elements and the prompt wins **8 of 8** — median ΔE 46.3 against 6.2 on five
held controls — while the figure stays the same man. Structure is held by the mesh and
control; named attributes ride the prompt.

**The projector question closed on 2026-08-16** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)).
The eight plates **compose**: rebuilt from the per-view bundle under
border × facing × visibility weights, the atlas renders cleared the Director's
acceptance bar for the first time on this route — twice, across two arcs — beside a
shipped atlas whose route had been destroying paint the plates agree on. The chain that did it is in `tools/`
(`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`,
`atlas_from_aovs`, `twin_mesh_warp`), built largely through an outside review channel
whose nominated calibration claims have held **twenty for twenty**, every one
verified here by running it before anything trusted the build.

**The canon is data, and it gates the spend (2026-08-17).** The identity specification
named seventeen elements; the workflow that generated the twins named sixteen; the
profile default a fresh run would use named six. Nothing connected them, so four arcs
repaired composition downstream of paint that was wrong at the source. The canon is now a
database keyed on **surface** — an element list cannot show you what is missing, and a
nullable occupant makes a hole a row — and `canon_gate` runs **inside** the tools that
author a generation, before the output directory exists. A generation whose prompt does
not cover the ratified canon is refused and nothing is written.

**It is a router, and it is fail-closed.** It resolves a subject to its canon file, covers
a prompt in **both** directions, and carries a scope. **A tool that authors a spend and is
given no canon does not proceed quietly — it refuses.** The escape for a subject that
genuinely has none is census-backed and cannot be worn by a subject that does:
`--no-canon --subject GALLEON` proceeds and announces itself; `--no-canon --subject W3` is
**refused**, because W3 has surfaces. That closes the checkbox by construction rather than
by convention, and it matters because the previous shape — `if args.canon:` — let the
shipped PowerShell driver walk past the gate in silence.

**The second direction is the one that catches a real defect.** Checking that the prompt
*contains* the canon finds a thin prompt. Checking that everything in the prompt *is* canon
finds a phrase naming something the character does not have — and there was one sitting in
the live default: **`gold necklace`**, which this repo had already measured as misnaming
the gold belt medallion, *"and the element survives by accident."* A covering prompt with
that phrase appended now returns `missing: 0` and refuses anyway, naming the clause.

```
canon_gate 1.0.0  census  (occupancy is not ratification)
subject      named   occupancy   ratified   prof_hit surfaces
W3              19       24/24      24/24       5/19 canon/w3.surfaces.json
GALLEON         13           -          -      11/13 NONE
DRAGON          11           -          -      10/11 NONE
LONGSWORD        5         5/5        5/5        4/5 canon/longsword.surfaces.json
E10-LAYER        1           -          -          - NONE
LOGO             0           -          -          - NONE
A1              10       16/16      16/16      10/10 canon/a1.surfaces.json
```

`prof_hit 5/19` is a **specimen left deliberately broken**: it is the live default a run
would actually use, so the first `--profile character.json` is supposed to halt. Repairing
the string would delete the evidence.

**And there is a worksheet, because the four subjects with no canon are not going to walk
themselves.** It emits every surface a subject's *kind* implies — so a hole is a row before
anyone has named it — turns an IDENTITY.md into an inventory, carries joints as pairs to
confirm, and reserves per-view scope slots. It is **structurally incapable of filling an
occupant**, and that is the property it is tested for: a poison phrase arriving with a
surface already assigned is not written. Generating canon is a human walking a reference;
the worksheet only makes the walk cheap and complete.

**The gate's boundary, stated rather than left to be discovered.** It checks the ratified
canon phrases in both directions, at a scope. It does **not** check paraphrases or
synonyms — semantic matching would put a model inside a gate, which this repo refuses on
principle — nor per-view stems until a view scope is declared, nor whether a named material
landed on the *right* surface. Scope slots exist and their surface lists are empty: filling
them is a human walk, same as filling occupants. Four subjects have an IDENTITY.md and no
surfaces JSON — left undone rather than generated without walking the reference.

**How many elements a prompt can carry is measured, and it does not reach the canon.** The
literature prices each added prompt element at a cost to whether elements appear at all, over
a range far below ours, so an Opus seat asked whether the plates already paid for could
settle it. **They cannot, and the reason is structural** — no element in the corpus holds its
phrase constant while the count around it varies *and* is capable of being absent. What they
do give is a one-sided bound, from five prompts at one camera with byte-identical control,
mask and seed: over an element ladder of **10 → 17**, count removed **nothing** that was
present at 10, while an identity flip at *zero* count change moved the full calibration
interval. **W3's canon asks for 19, and the corpus never reaches it**
([E55](docs/experiments/E55-density-vs-identity-report.md)). The studio prints the three
numbers that get collapsed — 24 prompt surfaces, 25 required checks, 19 unique elements —
so a coverage count is never quoted against an element-count measurement.

**A sixth subject went in to answer a different question, and returned a negative result
(2026-09-22).** A harbour guard for `ai-rpg-stage` was reconstructed to test what happens
*after* paint — posing and props — and it reconstructs cleanly and then **fails
auto-rigging.** Four candidate causes were eliminated by measurement rather than by
argument: untextured input, component count, mesh topology, and the pose. **The
discriminator is unidentified**, and [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) carries
the table of what was tried while declining to name a cause — because the one cause this
repo did name, arm-to-torso separation, was falsified inside the same hour by a true A-pose
that failed at a *wider* separation than a pose that passed.

**What came out of it is a size contract and two gates.** Every reconstruction this route
makes comes back normalised to **1.002 on its longest axis** — measured on four unrelated
assets, to three decimals — so a prop mesh carries no true scale at all and a heater shield
loaded as-is is a 1.8 m door. A prop's real size is now declared once in millimetres, stored
beside the file and checked rather than trusted (`tools/prop_scale.py`, scene unit **1.0 =
1.8 m**). A prop that *touches* a figure at one vertex is not held, so the contact gate
reports a minimum distance **and a contact area** (`tools/verify/prop_contact.py`) — the
asset that prompted it touched at 0.00072 across 97 points out of 624,510 and was plainly
not being gripped. And an auto-rig's return is now read rather than assumed:
`tools/verify/rig_report.py` names the joints, compares the mesh as a *set* rather than a
count, and says whether skinning is there at all.

**A six-fingered hand reached an accepted sheet past four gates that could not see hands.**
The Director found it by looking. Canon clause 7 — five digits per hand — exists because
clause 2 caused it, and hands are now an acceptance item at his zoom rather than a thing
the metrics were quietly silent about.

## The route

```
  styled 2D concept ╌╌► clay prep ╌╌╮   ← CANDIDATE hop, walked once. Not a route
                                    ╎     stage. Everything below it is the route.
                                    ▼
form-exaggerated clay concept ──► image-to-3D ──► weld ──► density allocation
                                                             │
                    cull what no camera can see ◄────────────┘
                                 │
                                 ▼
       twins, generated from THIS mesh ──► project ──► brush the holes ──► fill
```

Stage by stage, with the reasoning for each: **[the handbook](docs/handbook/index.md)**.

**The dashed hop is new and is deliberately not solid.** The route's first box has always
read *clay concept*, and until now nothing here made one — every clay arrived by hand and
was hashed on the way in. A concept→clay tool now exists and its first pair has been walked
at full size: pose, wrist wraps, belt medallion and torn hem all carried; the mane mass did
not; colour leak measured at whole-frame **C\* p99.9 = 13.15** with a seamless achromatic
background. **What that pair cannot show is whether the mesh comes back better**, which is
the only question that promotes it, so it stays a candidate with its evidence recorded:
**[concept prep](docs/concept-prep.md)**.

## What makes it work

Six findings, each of which cost an experiment and each of which generalises beyond the
subject that produced it. [The long form, with the measurements](docs/findings.md).

- **Form first, style second.** Reconstructors read surface noise as geometry. A clean
  sculpt-like clay with deliberately exaggerated planes comes back with better topology
  than a stylized sprite does; the styled twin is generated alongside and becomes the
  colour reference.
- **Frame the face, get a face.** A bust crop puts **3.1–4.5×** more polygons on the
  head, and the difference is structural — separated eyelids, a brow furrow, modelled
  nostril cavities — not sharper blur.
- **Twins belong to a mesh, not a character.** Reuse a twin across meshes and coverage
  collapses **62% → 22.7%**, because the arms project into empty space beside the model.
  Generate twins from the mesh you are about to texture, every time.
- **Identity belongs to the prompt.** A canon element not named in the prompt is arriving
  by accident and will leave the same way — measured when gold knee plates turned out to
  be reaching the image only through noise in a broken ControlNet.
- **Ask geometry, not a threshold.** Replacing a keyed mask with the exact raycast
  silhouette moved reference coverage **28.4% → 39.1%** of valid texels — strictly
  additive, no diffusion, no GPU. Corner-median keying has now failed **four** times here
  and is retired — a painted gradient, a grey-on-grey clay render, a diffusion model's lit
  studio backdrop, and a diffusion reference whose own corners span L\* 48.1–81.1. ⚠ The
  shape still ships in one consumer, `tools/verify/gate_mesh.py`, which samples a single
  corner: named here rather than quietly carried.
- **Cull what no camera can see, from the atlas and never the mesh.** 49% of atlas texels
  are invisible from outside; excluding those faces cut interpolation **68%**. Excluding
  rather than deleting makes the failure impossible instead of merely detectable.

## What is not solved

Named and measured, on the front page rather than in a footnote. [All of them, located in code](docs/known-defects.md).

- **Some visible surface maps to atlas space that no bake ever writes**, and renders as the
  image's untouched default black. Blender's baker uses texel-centre sampling, so a triangle
  overlapping no texel centre is left empty — its own developers
  [named the mechanism and merged a fix](https://projects.blender.org/blender/blender/pulls/161752)
  two weeks after the build every number here was measured on. It is a property of the route,
  not of one subject: measured on one asset, **unmeasured on the other four**.
- **The blade band takes 0.00% of stage-1 reference** on all eight cameras — steel on a
  grey backdrop sits exactly on the key's own threshold. The union rescues 55.72%.
- **Stroke seams are not levelled by default (opt-in `--seam-sigma` added in v0.9.0).** On
  the recorded historical runs, a provenance boundary steps **5.5×** ordinary texture
  variation; the region the Director named steps **9.5×**. ⚑ **Updated at v0.9.0:**
  `texpass_iter.py commit --seam-sigma <float>` now provides per-island regularized
  Gaussian Shepard boundary tonal-offset levelling onto newly committed texels (keeping
  `0.000000` delta on already-styled texels and cutting synthetic boundary steps by `>75%`
  in `T105`, while `selftest` now runs in an isolated temporary directory so live `--state`
  trees stay byte-identical in `T104`); default commits remain unlevelled for historical
  replay parity until ruled on a live subject sheet.
- **Default atlas-flood dilation bleeds between unrelated islands (`--island-bounded` and
  `--surface-aware` available).** Under the legacy default flood, 74.9% of dilated texels
  take their colour from another island, from a median 0.177 away on a figure 1.0 tall. ⚠
  **That share is in atlas texels and is not a claim about what a camera sees**: dilation
  is 26.95% of the written atlas and **4.95% of rendered figure pixels**, a ratio of 0.18×.
  Paint lives in big charts, holes live in small ones, so a dilated texel is cheap in screen
  space. ⚑ **Updated at v0.9.0:** `texpass_finalize.py --island-bounded` restricts Phase 1
  atlas flood strictly to `valid & ~grown` without wrap-around before 16-step mip-gutter
  dilation (eliminating cross-gutter bleed in `T105` alongside `--surface-aware` 3D
  nearest-neighbour fill).
- **⚑ The defect that decides acceptance is carried by the PAINT, not by any fill** — regions
  wearing another material's colour, which no speckle statistic can see. Measured three ways by
  three sessions in three spaces: **91.05% `reference`-carried at 0.99× enrichment**, dead on
  base rate; the same class in cloth green **68.46% `reference`**; and on a thin blade the
  surface's own painted texels **18.77%** contaminated against its dilation fill's **5.55%**.
  The fill sources correctly from its nearest painted neighbour — and that neighbour is already
  wrong. The blend itself is an undocumented two-band split
  (`M + gaussian_blur_σ16(B − M)`) that measures **worst of four** alternatives on the same
  points.
- **⚑ A painted face comes out banded, and it is the ownership finding above arriving on
  an accepted asset.** A1's twin face is one continuous wash; the bake is cut into vertical
  strips of different peach. `project_twins` is **winner-take-all** — one camera wins each
  texel outright by facing weight, ownership rather than averaging — and the face is seen by
  the front view and the two 45° quarters, which **disagree on skin value by R 13.0 / G 13.9
  / B 18.3** across the accepted ring. Wherever two UV charts on the face are owned by
  different cameras the disagreement lands as a hard step, so **the bands are island
  boundaries, not dirt** — and not the grey hole class either. **The brush structurally
  cannot fix it**: `commit` writes into hole texels only and styled texels are frozen. Two
  remedies are named and neither is taken — let the front view own the whole head band, or a
  seam-blend **allowed to rewrite styled skin**, which no stage in this route may currently do.
  The weighted average is already accumulated in the tool and the blended atlas already exists
  on disk; nobody has put it in front of the Director. **This was present on the sheet the bake
  was approved from**, and the approval covered identity and the garment set — an open defect
  on an accepted artifact is not a contradiction, but the record must not read an approval as
  covering a property nobody graded.
- **The views are never independent, which bounds every blending fix.** For each defect blob,
  **100% of faces with two or more contributing cameras have all of them inside a 90° span**
  (median 45°), and 21% of defect faces are seen by one camera only. Adjacent views under
  near-identical control fail together, so photogrammetry's published multi-view gains do not
  transfer here at face value.
- **Every reconstruction on this route is a hollow double-walled shell**, walls ~two
  voxels. No volumetric predicate is valid on one.
- **The plates disagree at unnamed material boundaries, and the canon is the crux**
  (2026-08-16). Interior twin-to-mesh warp measured **3.5–11.1 px median** across all
  eight views against silhouette medians of 1.2–3.0; every residue region the Director
  circled — sleeve cut, hand, boot-top — is a material joint the generation prompt
  never named. ⚠ **CORRECTED 2026-08-17, and the correction sharpens the finding.** This
  read "the recorded prompt carries six elements" — measured, that welds two different
  files together. The workflow that generated the twins names **16 of 17**, missing only
  the grip; the *brush profile default* names six. Both true, and the sentence made one
  false claim out of them. What holds, and matters more: grip, gauntlet, greave and hand
  appear **zero** times in the 16-phrase prompt — because **no element for them exists in
  the canon at all**. A complete prompt still cannot name a hand that was never specified.
  ✅ **CLOSED 2026-08-17** — the surface list is walked, filled and **24/24 ratified**, and
  the gate now refuses a prompt that does not cover it.
- **4.65–5.57% of valid texels are surface no flat-ring camera can see** — they fail
  the depth gate in every view, no projection route can paint them, and the shipped
  pipeline papered them with the island-blind flood that made the dark marks. They
  need a policy (neutral material, brush, or accept), not a fix
  ([E49 report](docs/experiments/E49-finish-and-cap-report.md)).
- **Flat coloured polygons on the accepted-grade sheets** — the Director's one open class.
  ⚠ **The fill-pass hypothesis is FALSIFIED (2026-08-17).** Orphan fill measures *below*
  its own base rate at the defect (0.27x), the patches sit 90–99% on ordinary painted
  texels, and the identical defect is present in a render built from an atlas that
  predates the repair blamed for it. Traced instead to its source: the render view's own
  twin is clean there, and a **different** view owns 97 of 115 defect pixels at facing
  0.68 against 0.60. The angular patch is a **scatter artifact** and the colour is a real
  cross-view disagreement on a surface that is already named — so a twin regeneration is
  not justified by "the defect is in the twins".
  ⚠ **And the repair this page proposed is FALSIFIED too (2026-08-17).** It read *"a
  compositor preferring the target view is the scoped repair and costs nothing."* The
  compositor already existed and was already the default; measured against the flat
  classifier on stills from one recorded run, target-first **raises** the count at the
  named target (38 → 40) and raises it sharply at two others (23 → 64, 36 → 110), growing
  *more* connected as it does. The mechanism: **shape is ownership, colour is not.** The
  olive is view 6's own paint of a surface view 6 is painting correctly, so at target 6 —
  where target-first means *prefer view 6* — the policy maximises exactly the paint the
  defect is made of. **An ownership policy cannot repair a cross-view colour disagreement
  on a correctly-attributed surface**, which retires the family rather than one arm of it
  ([E52](docs/experiments/E52-target-first-flats-ruling.md)). What is left is a paint
  question and it costs a generation. *Superseded text, kept per the corrections rule:
  "orphan islands the size of single triangles, flat-filled from boundary-adjacent twin
  samples taken with the uneroded silhouette."*

- **A reconstruction that will not auto-rig, with no known discriminator.** One of the six
  subjects reconstructs cleanly and fails auto-rigging. Untextured input, component count,
  mesh topology and the pose are each eliminated by measurement — and the cause this repo
  *did* name was falsified in the same hour, so the table stands without one. Posing a rig
  that does exist has a measured ceiling rather than a fix: roughly 20 degrees of arm
  rotation stays clean, roughly 110 shreds the shoulders, and rigid plate binding
  [does not repair it](docs/tools.md) — all three attempted repairs were measured and all
  three failed.
- **No prop has been mounted and accepted.** The size contract and the contact gate exist
  and are tested against synthetic meshes at a known separation. Nothing has yet been placed
  in a hand and ruled on at the Director's zoom, and until that happens the gate is an
  instrument with no scalp on a real asset.

## How this repo is run

The discipline is as much the product as the pipeline is, and it exists for a reason: an
earlier arc ran ten sessions that each judged their own output and wrote conclusions the
next session read as established fact. Nothing in that loop was checkable.

- **Spec before the work, report after, ruling last** — and the session that designs an
  experiment never grades its own results. Seventy-nine experiments are in
  [the record](docs/experiments/).
- **Corrections land in place, beside the measurement that overturned them**, never as
  quiet deletions. Six inherited claims were falsified in the founding session alone, and
  all six are still readable next to what replaced them.
- **Failures stay in the repo with their reason.** [`tools/superseded/`](docs/tools.md)
  is not an archive — anyone can run those tools and watch them fail the same way.
- **A negative result is a full success**, reported and closed rather than tuned toward a
  number.
- **Tests ride the commit that touches the code** — 1641 collected across two tiers, with
  paths-gated CI on the 1584 hermetic ones.
- **The record is queryable.** A SQLite + FTS5 index over the whole trail, verified on
  four legs. It found a ruling count the prose had wrong at three sites, by counting the
  record itself.

## Where everything is

| Document | What it covers |
|---|---|
| **[The handbook](docs/handbook/index.md)** | the guide — the route stage by stage, the subjects, the profile system |
| **[Props and rigs](docs/handbook/props-and-rigs.md)** | the stage after paint: the subject that will not auto-rig, and the two contracts that make a prop a prop |
| **[Concept prep](docs/concept-prep.md)** | the candidate clay hop: its Gate 0 walk, its placement, and the licence item it opens |
| **[The record](docs/experiments/)** | seventy-nine experiments: spec, report, ruling, and every prediction stated before the measurement |
| **[What the route learned](docs/findings.md)** | the durable findings and the hard-won rules, in full |
| **[Status of every tool](docs/tools.md)** | what works, what is superseded, and the evidence for each |
| **[Known defects](docs/known-defects.md)** | everything not solved, measured and located in code |
| **[The arc, as it happened](docs/arc-history.md)** | the chronological history, corrections intact |
| **[CLAUDE.md](CLAUDE.md)** | how to work here — the roles, the rules, and what each one cost |

## Licence position

Every stage runs local and commercially clean: Pixal3D (MIT), TRELLIS.2 (MIT),
VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (open), open3d (Apache-2.0),
ai-edge-litert / MediaPipe FaceLandmarker V2 (Apache-2.0), spandrel (MIT),
RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. In v0.12.0–v0.14.0,
`tools/character_backends.py` enforces this commercial-license matrix mechanically,
paired with `tools/pbr_calibrate.py` (dielectric roughness calibration),
`tools/albedo_delight.py` (frequency-separated delighting),
`tools/rigid_armor_weights.py` (rigid plate & signed DC-wall geodesic skinning),
`tools/semantic_binding.py` + `tools/face_landmarks_478.py` + `tools/face_muscle_rig.py` +
`tools/semantic_asset_adapters.py` + `tools/face_mocap_bake.py` (`semantic_binding_v1`,
478-point FaceMesh V2, Tier 1–3 FACS/oral rig, and 1,200-byte JALI `FACE_PMBANK_v1`),
`tools/room_compiler.py` + `tools/assemble_room.py` + `tools/verify_dual_collision.py`
(aperture-preserving `architecture_kit` compound colliders, integer-cell `WalkGrid` portal
parity, sub-millimeter `--border-lock-tol-m` LOD seams, `~22 mm` translational capture rings,
and `charter-worlds` `room.collision.glb` co-registration),
`tools/mikktspace_tangents.py` + `tools/bake_high_to_low_warp.py` + `tools/dual_glb_pack.py` +
`tools/intrinsic_svbrdf_fuse.py` + `tools/segment_3d_materials.py` +
`tools/biophysical_skin_eyes.py` + `tools/compile_fur_groom.py` +
`tools/microsurface_presets.py` + `tools/runtime_lod_pack.py` +
`tools/godot/facet_gltf_pbr_2027_extension.gd` +
`tools/unreal/facet_interchange_2027_pipeline.py` (Facet 2027 PBR Slices 1–5: C-parity
`MikkTSpace` tangents, conductor-aware SVBRDF delighting, 13-class 3D material segmentation,
follicle-guarded translucent skin + Nyquist RNM pores + closed two-layer `IOR = 1.376`
refractive eyes, parallel-transport `90 deg` `KHR_materials_anisotropy` fur/cards +
sheen/iridescence micro-surfaces, `Godot 4.7` / `UE 5.5` runtime hooks, and `< 25 MB`
3D-reprojected multi-extension `accessor.sparse` + UASTC+Zstd KTX2 packaging),
and `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh` spike/VRAM static preflight).

Deliberately excluded, with the reason: **nvdiffrast** (non-commercial — enforced here
by a structural tripwire, not by attestation), **Hunyuan3D-Paint** (licence void in the
EU, UK and South Korea), **MVPaint** and **TEXGen** (no licence at all), and
**UltraSharp / SUPIR / StableSR** (non-commercial upscalers).

**The claim's boundary, stated rather than left to be discovered.** It describes the
**recorded route** — the stages in the diagram above, from image-to-3D onward. The
candidate clay-prep hop upstream of it currently runs on a closed cloud API whose terms
this repo **has not verified**, so no licence claim here covers an asset made from one of
its clays. That is an open item with a named path to closing it: the licence-correct local
model is **Qwen-Image-Edit (Apache-2.0)**, and **FLUX.1-Kontext [dev] is excluded on the
same grounds as nvdiffrast** — non-commercial weights. Both checked against the studio's
model catalogue rather than recalled; the reasoning is in
[concept prep](docs/concept-prep.md).

## Trust and threat model

facet runs entirely on your own machine — every tool is a script you invoke against
paths you type, so the useful question is not *what permissions does this app request*
but *what do these scripts do to your machine*. Answered by measurement, with every
sweep re-runnable; the full policy is in [SECURITY.md](SECURITY.md):

- **Data touched:** meshes, textures, images and JSON on local disk, at paths you
  pass on the command line. Plus `docs/index/facet.db`, which is *derived* — it holds
  nothing that was not already a file in this repo, and `facet_index.py build`
  regenerates it from scratch.
- **Data NOT touched:** no credentials, ever. Nothing here reads, stores or transmits
  a token, key or password, and none is present in the tree — swept for
  provider-prefixed keys, GitHub PATs, Slack tokens, AWS key ids, private-key blocks,
  bearer tokens and inline `api_key`/`password` assignments, **zero matches**, no
  credential-shaped file tracked.
- **No telemetry.** None collected, none sent. There is no opt-out because there is
  nothing to opt out of.
- **Network egress:** across all 191 Python scripts under `tools/`, only two open a socket
  — `restylize_views.py` and `texpass_brush.py` — and both call a ComfyUI HTTP API at
  `--host`, **default `127.0.0.1:8188`** (`brush_cloud_step.py` and
  `e12_pair_cloud_step.py` author local workflow JSONs without opening sockets, and the
  published `facet-mcp` / `facet-measure` servers make zero network calls).
- **Permissions:** ordinary user. No elevation, no service install, no system-settings
  or registry writes.

Three sharp edges are disclosed rather than claimed away, because a security note that
only lists reassurances is not a threat model: **file operations are not sandboxed** in the
unpublished research scripts (a script writes wherever its arguments say); **historical
experiment scripts and transcripts record workstation paths** — active route entrypoints
(`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`,
`texpass_loop.ps1`) now resolve `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON`, and
`$BLENDER` and fail closed with exit `4` (`REFUSED`) when unset (`T104`), while 112
historical occurrences across 24 replay scripts under `tools/` retain `E:\AI\...`
provenance paths; and **unexpected failures surface as Python tracebacks in the unpublished
research scripts**, with no `--debug` gate. Deliberate halts are `ANDON:` messages carrying
the measurement that fired them. That is the research-instrument contract, and
[SHIP_GATE.md](SHIP_GATE.md) records exactly when it stops being good enough — which for
the three commands `facet-mcp` *installs* (`facet-index`, `facet-mcp`, `facet-measure`) it
did: they return `0` ok / `1` user error / `2` runtime error — and, since
[E22](docs/experiments/E22-ruling.md), **`4` REFUSED** for a fired gate or a failing
`verify` leg, refusing with a structured failure naming the next step rather than a
traceback ([E21](docs/experiments/E21-cli-contract-report.md)).

**And the gates in those three commands are no longer deletable.** Every ANDON in what
facet installs `raise`s; a bare `assert` is a statement `python -O` removes silently,
and 87 of this repo's gates were removable by an environment variable until E22
converted them. Measured before and after on the same gate, in four interpreter modes.
**And since [E23](docs/experiments/E23-route-gates-report.md), neither are the gates on
the route that produced the four accepted assets** — its **57 sites across twelve
tools**, converted as a pure move on files no test had ever executed, each one now
refusing under `-O` and `PYTHONOPTIMIZE=1` as well as under a normal interpreter.
**And since [E25](docs/experiments/E25-ruling.md) the class is closed.** Its **133 sites
across 43 files** — the measurement instruments that produced the evidence for the four
accepted assets above — convert the same way, bringing the total that `raise` to **278**.
Exactly **one** bare ANDON `assert` remains anywhere under `tools/`:
`superseded/texpass_thin_mask.py`, which is **never** converted, because those tools are
kept so anyone can run them and watch them fail the same way. That remainder is pinned
**by name** in the test suite, so a future sweep cannot tidy it away without editing the
test on purpose.

**Support status:** this repo is developed in the open, at one rig, by one director
and a rotating pair of advisor and executor sessions. `main` is the only supported
state. There is no release channel, no backport policy, and no SLA — what there is
instead is the record: every claim sits next to the code that produces it, and
[docs/experiments](docs/experiments/) carries the spec, the report and the ruling for
each one.

## Requirements

Blender 5.x, Python 3.11+ with `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`,
`spandrel`, `torch`. A local ComfyUI install is needed only for the inpainting brush.
Developed against an RTX 5090; VRAM headroom matters more than raw speed.

**Environment architecture.** The suite, the served MCP tools (`facet-mcp` and
`facet-measure`, all 8 tools via `open3d>=0.20.0` across Python 3.11–3.14), and every
measurement run under a locked Python 3.11–3.14 environment (`uv.lock`). On workstations
running `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` CUDA extensions (such as Python
3.13 + `torch` CUDA `sm_120`), reconstruction runs in `$FACET_MODELS/trellis2-env` (or an
explicit `-Python` / `--trellis-repo` path).

CI runs the hermetic subset of the suite on **ubuntu-latest / Python 3.12** with
pinned installs (`.github/workflows/ci.yml`); the artifacts tier needs the recorded
trees under `E:\AI\training`, which are not in git, so CI deselects them by design.
Locally, `python -m pytest` runs all **1641** tests and `python -m pytest -m "not artifacts"`
runs the **1584** CI reproduces.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
