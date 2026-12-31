---
title: Tool reference
description: What each tool does, the evidence for it, and the ones kept precisely because they failed.
sidebar:
  order: 5
---

Nothing below is marked working unless it produced an artifact a human looked at. The
failures are in the repo too, with their reason, because a claim sitting next to
runnable code can be checked in minutes instead of trusted.

The authoritative version of this page, with the full evidence column, is
[docs/tools.md](https://github.com/mcp-tool-shop-org/facet/blob/main/docs/tools.md).

## Published MCP servers & CLI

Installed via `pip install "facet-mcp[measure-full]"` (exposing `facet-mcp`, `facet-index`,
and `facet-measure`) or zero-Python `npx @mcptoolshop/facet`. Every MCP tool declares
explicit 4-hint `ToolAnnotations` and per-field JSON Schema `description` strings (`T103`).

### Decision-record server

Six read/build/verify tools served by `facet-mcp` (`tools/record_mcp.py`):

| Tool | Parameters | What it does |
|---|---|---|
| `record_health` | *(none)* | read-only certificate check (`SERVING` / `SERVING_STALE` / `REFUSING`), four-leg status, and corpus staleness delta |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | BM25-ranked SQLite FTS5 search across `"all"` or any of the 8 tables (`experiments`, `rulings`, `handoffs`, `claims`, `laws`, `phenomena`, `profile_decisions`, `artifacts`) |
| `record_get` | `table: str`, `key: str` | read-only point lookup of one indexed row by primary key or `id` |
| `record_claims` | *(none)* | read-only sweep of current-state prose claims against indexed counts and rulings |
| `record_verify` | *(none)* | runs the four verification legs (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`) and writes `<db>.cert.json` |
| `record_build` | *(none)* | rebuilds `docs/index/facet.db` from the markdown corpus, verifies all four legs, and writes `<db>.cert.json` |

### Numeric 3D measurement server

Eight comparators served by `facet-measure` (`tools/measure_mcp.py`). All 8 resolve from
PyPI on **Python 3.11–3.14** via `pip install "facet-mcp[measure-full]"` (`open3d>=0.20.0`).
On Python 3.15+ or under `facet-mcp[measure]`, the 4 `[measure]` tools run and the 4
`[measure-full]` Open3D tools exit `4 = REFUSED` naming `open3d`.

| Tool | Tier | Parameters | Wrapped instrument & measurement |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — vertex/face counts, orthogonal silhouette areas, head-band density, curvature |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — connected components, boundary/non-manifold edges, watertightness, Euler characteristic |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — byte, pixel, `.npy`, or JSON equivalence across files or state directories |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | hash-guarded payload diff (`left` + `right`, no subprocess required) or `verify/gate1_sheet.py` comparison PNG (`sheet`) |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — Open3D raycast upper bound of valid UV texels reachable by a camera ring |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — front/back raycast view-ray thickness percentiles for `--thin-extent` |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — share of projected stage-1 paint landing on invalid/off-surface UV texels |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — `reference` / `brush` / `dilation` valid-texel attribution shares (+ component breakdown) |

## The route

| Tool | What it does |
|---|---|
| `render_geomaps.py` | position/normal conditioning maps via open3d raycasting — replaces nvdiffrast (non-commercial) at <1/255 MAE on all six views |
| `ig2mv_licensefree.py` | six consistent views of one character in one pass, ~24 s on an RTX 5090 |
| `sr_views.py` | view-space upscale — spandrel (MIT) + RealESRGAN anime6B (BSD-3), deterministic by construction |
| `smart_decimate.py` | allocates polygon budget by face rect and carries UVs through the cut — **welds before decimating**, which is the whole fix |
| `cull_unseen.py` | classifies faces by exterior visibility so the atlas can skip them; gated on first-hit **depth**, never on silhouette |
| `restylize_views.py` | generates a mesh's own twins — builds the control image, saves the exact figure mask beside each twin |
| `project_twins.py` | projects the styled twins onto the atlas and emits a hole map; trust mask ∧ exact silhouette, with a registration halt at IoU < 0.80 |
| `texpass_iter.py` | the emit/commit/selftest write-head for progressive texture fill — styled texels are byte-identical across a commit, holes strictly shrink, `selftest` runs in a sandboxed scratch copy (`v0.9.0`), and opt-in `--seam-sigma` levels per-island stroke boundary offsets |
| `texpass_brush.py` | drives local ComfyUI for the masked inpainting stroke, ~45 s per stroke |
| `texpass_finalize.py` | residual hole fill — `--surface-aware` 3D nearest-painted cKDTree lookup or `--island-bounded` non-wrapping valid-island flood + 16-step mip-gutter dilation (`v0.9.0`) |
| `bake_hero_{prep,fuse,pack}.py` | multi-view baker — depth-tested visibility, per-texel ownership, seam levelling |
| `e11_export_turnaround.py` | the dense-turnaround export: flat renders, exact silhouettes, class maps and owner slices as a sha-linked tree |
| `facet_index.py` | the record's own index — `build` / `verify` / `q` / `claims` |

## The composition chain

Built across `E45–E49` (2026-08-16) to close the projector question — the eight plates
compose, and the rebuilt atlas renders cleared the Director's acceptance bar for the
first time on this route. Five of the seven tools were built by an outside review channel
(nominated calibration claims held **twenty-one for twenty-one**, each verified here by
running it before anything trusted the build).

| Tool | What it does |
|---|---|
| `emit_view_aovs.py` | per-view G-buffers of a recorded state (depth, world pos/normal, surface id, callieri weights) — anchored by pixel-exact reproduction of the recorded silhouettes, 16/16 cameras at 0 px |
| `callieri_border.py` | border weight, depth-edge mask, mixed-depth reject, facing weight — v1.0.1, warning-silenced, byte-identity proven |
| `s3_composite.py` | the existence-proof compositor: view-dependent and view-independent stills, per-pixel disagreement, coverage, a flow hook |
| `flow_estimate.py` | dense LK twin-to-mesh flow with sparse per-component confidence — the aperture problem is refused, not hallucinated |
| `s3_run.py` | runs the compositor over a bundle, all targets, flow A/B via `--flow-dir` |
| `s3_sheet.py` | native-pixel acceptance sheets — provenance as a panel, MISSING made explicit, crop geometry gated |
| `twin_mesh_warp.py` | per-tile twin↔mesh correspondence, silhouette and interior legs, validated on injected shifts before any real measurement |
| `atlas_from_aovs.py` | texel-driven atlas rebuild from a bundle — owner/blend modes, flow off/on, sentinel-honest coverage |

## The canon gate

Introduced 2026-08-17 after an identity spec named seventeen elements, the workflow named
sixteen, and the profile default named six — leaving four arcs repairing composition
downstream of paint that was wrong at the source.

**SURFACE is the row.** An element list cannot show you what is missing — the
leather-wrapped grip was absent from a seventeen-row list and no reading of that list
ever revealed it. A surface list with a nullable occupant makes the hole a row.

| Tool | What it does |
|---|---|
| `canon_gate.py` | the **router**: resolve a subject to its canon, cover a prompt in both directions, carry a scope, census every subject, verify via a sidecar. Runs **inside** every tool that authors a generation, before the output directory is created |
| `canon_worksheet.py` | the **authoring half**: kind templates so a hole is a row, IDENTITY → inventory, joints as pairs to confirm, per-view scope slots, spatial bind, and the density readout. Structurally cannot fill an occupant |
| `canon/<subject>.surfaces.json` | the database: surfaces with occupants, joints as first-class rows between two surfaces, blocked additions recorded rather than installed |
| `evidence.py` | the diagnostic layer — provenance classification, the acceptance sheet, and the numbers with their denominators and space declared |
| `flat_trace.py` | render pixel → atlas texel → contributing view → that view's twin |

```bash
python tools/canon_gate.py census
python tools/canon_gate.py check --subject W3 --prompt "..."
python tools/canon_gate.py check --canon canon/w3.surfaces.json --prompt "..." --scope subject
```

### Fail-closed, and why the escape is census-backed

A tool that authors a spend and is given no canon **refuses** rather than proceeding
quietly. The previous shape was `if args.canon:` — so omitting a flag walked past the gate
in silence, and the shipped PowerShell driver did exactly that.

```bash
# no canon and no escape -> ANDON, and --outdir is never created
python tools/restylize_views.py --emit-only --inputs IN --outdir OUT --prompt "..."

# the escape names a subject the census knows has an IDENTITY and no surfaces
python tools/restylize_views.py ... --no-canon --subject GALLEON   # proceeds, announces
python tools/restylize_views.py ... --no-canon --subject W3        # REFUSED: W3 has surfaces
```

Requiring a census subject is what stops the escape becoming a checkbox: wearing it means a
deliberate edit of the census, and you cannot invent a subject that has no IDENTITY.

### Both directions

Checking that the prompt **contains** the canon finds a thin prompt. Checking that
everything in the prompt **is** canon finds a phrase naming something the subject does not
have. Schema 2 declares the legal non-surface clauses (style, framing) so the reverse check
does not fire on `plain grey background`; schema 1 files stay one-directional by design, so
adding the reverse could not make an older subject start refusing its own style words.

**What it does not cover, stated rather than left to be discovered:** paraphrases and
synonyms — semantic matching would put a model inside a gate — per-view stems until a view
scope is declared, unratified drafts, subjects with no surfaces file, or whether a named
material landed on the right surface. Scope slots exist with empty surface lists: filling
them is a human walk, same as filling occupants. Four subjects have an IDENTITY.md and no
surfaces JSON — left undone rather than generated without walking the reference.

## Verification

`turn_render.py` and `head_render.py` are the cameras; `head_crop.py` builds comparison
sheets at zoom; `mesh_stats.py` measures any mesh identically so two meshes made months
apart by different tools stay comparable; `gate0_sheet.py` and `gate1_sheet.py` build
the designation and acceptance sheets at full size, concept beside geometry, **ranking
nothing** — the Director ranks.

`gate_mesh.py` is character-only and its head/shoulder logic is meaningless on other
subjects. Both non-character profiles carry `mesh_gate: none` for exactly that reason.

`turn_render.py` films **transparent by default**; `--opaque` is the escape. The claim
that an opaque render equals a transparent one composited over the background colour was
tested and is false — the opaque background dithers over four values and the figure rim
sits 4.34/255 away in linear space — so the two are different images and the flag says
which one you asked for.

### After the paint — the rig and the prop

Two gates cover the stage a textured mesh is not the end of. Both are covered in full on
[Props and rigs](../props-and-rigs/); the short form:

| Tool | Question | Refusal |
|---|---|---|
| `verify/rig_report.py` | did the auto-rigger return my mesh, with a skeleton and skinning | `--require-same-shape` compares vertex and face **sets**, not counts |
| `verify/prop_contact.py` | is this prop **held**, or merely touching | reports a minimum distance **and a contact area** — a kiss at one vertex is refused |
| `prop_scale.py` | is this prop its real size | a mesh still normalised to ~1.002 on its longest axis is an unscaled reconstruction wearing a prop's sidecar, and exits 2 |

Scene unit for every prop in the library: **1.0 unit = 1.8 m**, declared once rather than
assumed per placement.

### The UNAVAILABLE convention

A measurement row separates two questions that a single "measured" verdict would
conflate: *is there anything here to measure* (spatial) and *what does it show* (the
finding). Three states, not two — `UNAVAILABLE` / `AVAILABLE+present` /
`AVAILABLE+occluded` — because collapsing the last two hides the defect the instrument
exists to find inside a withhold count. Full convention, the worked example (E61's
sleeve-occlusion readout), and a minimal row schema:
[docs/measurement-conventions.md](https://github.com/mcp-tool-shop-org/facet/blob/main/docs/measurement-conventions.md).

## Charter Worlds & 2027 PBR toolkit

Local `$0.00` cloud-spend instruments shipped across `v0.10.0–v0.14.0` for seam-welded
mesh decimation, geometry cleanup, MIT auto-rigging, modular kits, rigged ships, 1024px
hero faces/hands, transmissive PBR, two-room slices, and `<25 MB` KTX2 runtime packaging.
All eight repaired `v0.11.1` GLBs passed `charter_preflight.py` Gates 1–4 plus a blind
`1024x1024` `1:1` visual audit (`8/8 PASS`) on an RTX 5090 with Blender `5.3.1`.

### Geometry & Kit Prep

| Tool | What it does |
|---|---|
| `blender_norm_decimate.py` | meter-scale normalize -> 3D-weld UV seams -> UV/material-delimited QEM decimate with quadric-singularity outlier clamp, dihedral sharp-edge marking, optional `--symmetrize-x` / UV2, and open-edge ratio ANDON gate |
| `mesh_clean.py` | prunes detached debris, slivers, ventral floor-curtain stalactites, and optional `--keep-dominant-shell-only` ghost shells while compacting custom `_` attributes and morph targets in vertex lockstep |
| `kit_prepare.py` | prepares `architecture_kit`, `environment_prop`, and `foliage` (ground pivot, `0.5 m` grid snap, UV2 non-overlap, `--col-mode {convex,compound_boxes,preserve}` aperture-preserving `_COL` boxes, custom `_WIND_WEIGHT` attribute with zero `COLOR_0` tint bleed, LODs) |
| `_blender_lod.py` | headless Blender seam-welded LOD1/LOD2 generator (`--glb`, `--out-lod1`, `--out-lod2`, `--border-lock-tol-m`) with 8-corner AABB border locking, live vertex-AABB drift, & QEM outlier guards |
| `room_compiler.py` | deterministic bridged-loop parametric `architecture_kit` builder (`build-kit`) and two-room `facet.room_spec.v1` + 36-view translational `~22 mm` `RUB` `capture.json` / `RDF` COLMAP sparse compiler (`compile-slice`, optional `.wfproject.json` import) |
| `assemble_room.py` | pure-Python pre-render `0.55 m` spawn/entry disc & `0.22 m` capsule portal-sweep verifier (`Y = floor_elevation_m - 0.50` floor offset check) + headless Blender `5.2`/`5.3` (`--python-exit-code 1`) room assembler and frame capture driver |
| `reconstruct_mesh.py` | local image-to-3D driver enforcing `--rembg-policy` (`pre_matted_only` default, `birefnet_mit`, or `upstream_default`) so non-commercial `RMBG-2.0` weights never load |

### Rigging & Anatomy

| Tool | What it does |
|---|---|
| `unirig_local.py` | runs local MIT `VAST-AI/UniRig` (`bpy`-first Windows DLL guard, `sdpa`, scoped checkpoint allowlist) |
| `rig_anatomy.py` | detects and renames skeletons across 7 archetypes (`biped`, `quadruped`, `winged`, `arachnid`, `serpentine`, `multi_arm`, `tentacled`), recursively expanding midline hubs (`8/8` arachnid leg chains) with `BIN` bytes untouched |
| `base_pose_check.py` | measures horizontal X-slice axilla/pauldron clearance above `h = 0.70` before auto-rigging |
| `prop_mount.py` | mounts `prop_scale.py`-calibrated props into hand sockets and checks clearance |
| `ship_rig.py` | waterline alignment, optional stern overhang trim + curved oak tiller, `6` `socket_*` flags, hull-matched weathered oak mast/yardarm, gunwale deadeyes/chainplates, 3-strand hemp stays, canted dipping-lug sail (`_CLOTH_PIN`, `0` `COLOR_0`), and walkable compound `_COL` |
| `hand_face_rig.py` | checks `30` phalanges, opt-in `--repair-distal-tip-weights`, adds `jaw`/`socket_eye_{l,r}`, and builds `6` localized morph targets |
| `hero_face_detail.py` | splits front-visible head triangles into a dedicated `1024x1024` `hero_head_detail` primitive (`JOINTS_0`/`WEIGHTS_0`/`6` morphs preserved) with palpebral eyelid-clipped irises/pupils/catchlights, directional beard hair-strand normals, and V-neck AO |
| `rigid_armor_weights.py` | stabilizes glTF `JOINTS_0`/`WEIGHTS_0` across rigid armor shells and builds signed DC-wall surface graphs + Log-Sum-Exp geodesic skinning (`v0.12.1`) to prevent soft-tissue stretching under articulation |

### Charter Preflight & Contracts

| Tool | What it does |
|---|---|
| `charter_preflight.py` | enforces the 2-axis archetype + modifier contract plus Gates 1–4 (`R_open` & `R_micro`, `N_stalks` & ventral shadow curtains, `COLOR_0` refusal + `_WIND_WEIGHT`/`_CLOTH_PIN`, area-weighted `--surface-class` PBR + `--require-stage`), `--check-face-rig` (`F1`–`F6`), and `--check-portal-aperture` (`--require-walkgrid-parity`) |
| `verify/lookdev_sheet.py` | renders `3x2` neutral-HDRI PBR lookdev sheets and native `1024x1024` `--closeup-out` `1:1` panels with `*_COL` collision hulls hidden |
| `character_backends.py` | commercial-license backend registry (`Pixal3D`, `TRELLIS.2`, `MPFB2`, `Step1X-3D`) with fail-closed refusal of non-commercial/transitive-NC stacks |
| `cumesh_preflight.py` | static Blackwell `sm_120` / Windows MSVC auditor verifying all five `CuMesh` spike and VRAM fixes (`PR #39/#41/#44/#45/#46`) with `ANDON:` refusal |
| `pipeline_stack_audit.py` | pure-stdlib SPDX license, subprocess-isolation, 40-hex commit, and 64-hex SHA-256 checkpoint auditor for `PIPELINE_STACK.json` |
| `verify_dual_collision.py` | single-room and two-room co-registration gate comparing placed Facet `*_COL*` geometry against `charter-worlds` `room.collision.glb` (`CW_Floor_Nav`, `CW_Wall_Collider`, `CW_Spawn`, `CW_Entry_*`, `CW_Portal_*` within `<= 0.10 m`) |

```bash
python tools/charter_preflight.py --glb final/lane11_hero_face_hands.glb --archetype hero_face_hands --require-uv
```

### 2027 PBR & KTX2 Runtime

| Tool | What it does |
|---|---|
| `pbr_material_pack.py` | sanitizes embedded PBR by `--surface-class {dielectric,metal,mixed}` (double-wall safe AO + oiled-steel `F0` cavity floor), embeds ORM + Sobel normal maps, and adds transmissive glass primitives with `[0,1]` `TEXCOORD_0` |
| `pbr_calibrate.py` | calibrates neural `metallicRoughnessTexture` dielectric roughness percentiles into physical skin/leather/cloth ranges while preserving metal trim |
| `albedo_delight.py` | frequency-separated albedo delighter attenuating baked shading and glare without blurring fine facial or garment detail |
| `intrinsic_svbrdf_fuse.py` | conductor-aware log-RGB guided delighting, `O-Voxel` pseudo-metallic de-biasing, `<45%` selective cuff guard, and `--facial-follicle-guard` 478-landmark beard/stubble protection (`E76`/`E77`) |
| `segment_3d_materials.py` | 13-class 3D material domain segmenter with 12-view Z-buffer / `SigLIP 2` consensus, double-wall Potts isolation, and unlit Okabe-Ito/Tol false-color visualization (`E76`/`E76.1`) |
| `biophysical_skin_eyes.py` | closed-manifold-gated multi-extension glTF 2.0 translucent skin (`KHR_materials_ior`, `KHR_materials_specular`, `KHR_materials_clearcoat`, `KHR_materials_diffuse_transmission`), UV-Jacobian Nyquist 478-landmark RNM pores, and closed two-layer refractive cornea (`IOR = 1.376`) + concave iris bowl (`E77`) |
| `compile_fur_groom.py` | Connection-Laplacian parallel-transport `90 deg` `KHR_materials_anisotropy` hair/fur comb solver, Gabor fiber RNM micro-normals, and `400-1,300` silhouette-crested breakup cards (`E78`) |
| `microsurface_presets.py` | domain-masked UV-Jacobian Nyquist woven-cloth, velvet, leather, forged-metal, and iridescent-chitin micro-normal presets, curvature/AO weathering, and RGBA Alpha `KHR_materials_sheen` / `KHR_materials_iridescence` emission (`E78`) |
| `godot/facet_gltf_pbr_2027_extension.gd` / `unreal/facet_interchange_2027_pipeline.py` | packaged Godot `4.7+` `GLTFDocumentExtension` runtime post-import hook (including opt-in `compensate_ktx2_srgb`) and hermetic Unreal Engine `5.5+` `facet.unreal_interchange.v1` shading-model descriptor compiler (`E78`/`E79`) |
| `runtime_lod_pack.py` | selective zero-morph runtime retopology (pre-decimation inner-cavity culling + non-overlapping heightfield UV0 charts + `SHA-256` facial/ocular/groom lock), 3D object-space multi-extension normal & anisotropy raycast reprojection, core glTF 2.0 `accessor.sparse` morph compression, and `<25 MB` UASTC+Zstd KTX2 packaging (`E79`) |

## Superseded tools

<div class="fa-callout-historical">
  <strong>Historical failure log — do not wire into active pipelines.</strong> <code>tools/superseded/</code> is not an archive; it is the mechanism that stops a falsified approach quietly becoming doctrine again. Anyone can run these scripts and watch them fail the same way, with the measured reason beside them.
</div>

| Tool | Why it is there |
|---|---|
| `bake_multiview_glb.py` | averages views instead of assigning ownership — and averaging disagreement **is** ghosting. The documented cause of smeared faces, not a tuning miss |
| `retopo_bake.py` | failed twice: the selected-to-active ray bake returned black, and re-UVing a decimated mesh produced 119,776 islands whose packing margins collapsed every island to a sliver |
| `tint_prime.py` | statistical colour priming, falsified three ways. Height bands have no horizontal awareness, so arm-versus-torso assignment changes per view. Structural, not tunable — **do not retry** |
| `project_prime.py`, `facing_atlas.py`, and three others | earlier projection experiments, superseded by `project_twins.py` and the texture-space loop |
| `rigid_plate_weights.py` | rigid plate binding does not fix the shoulder tearing it was built for. All three repairs were measured and all three failed — rigid under 5% is indistinguishable from the original, rigid under 20% is worse, and eight smoothing passes still tear |

## The two commands worth memorising

```bash
uv run --frozen --all-extras python tools/facet_index.py q "<anything>"   # ask the record
uv run --frozen --all-extras pytest -m "not artifacts"                    # the 1584 hermetic tests CI runs
```
