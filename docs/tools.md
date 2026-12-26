# Status of every tool

*Measured, not asserted. Nothing here is marked working unless it produced an
artifact a human looked at. Moved off the [README](../README.md) by the E19
treatment; the content is unchanged.*

## Quick task routing

| task / question | top-level entry point(s) | section |
|---|---|---|
| Query, build, or verify the decision-record index and MCP server | `tools/facet_index.py`, `tools/record_mcp.py` | [Record, MCP, canon, and census tools](#record-mcp-canon-and-census-tools) |
| Run numeric 3D mesh/texture comparators or seed-explicit reconstruction | `tools/measure_mcp.py`, `tools/reconstruct_mesh.py` | [Record, MCP, canon, and census tools](#record-mcp-canon-and-census-tools) |
| Gate surface-keyed canon fixtures or inspect instrument coverage | `tools/canon_gate.py`, `tools/instrument_census.py` | [Record, MCP, canon, and census tools](#record-mcp-canon-and-census-tools) |
| Auto-rig, rename skeletons, pose, append wings, or lock rigid armor | `tools/unirig_local.py`, `tools/rig_anatomy.py`, `tools/pose_rig.py`, `tools/wing_rig_append.py`, `tools/rigid_armor_weights.py` | [Local rigging, decimation, preflight, and PBR toolchain (`v0.9.0`–`v0.12.1`)](#local-rigging-decimation-preflight-and-pbr-toolchain-v090v0121) |
| Pack, calibrate, or delight GLB PBR textures | `tools/pbr_material_pack.py`, `tools/pbr_calibrate.py`, `tools/albedo_delight.py` | [Local rigging, decimation, preflight, and PBR toolchain (`v0.9.0`–`v0.12.1`)](#local-rigging-decimation-preflight-and-pbr-toolchain-v090v0121) |
| Run preflight, backend taint guard, CuMesh safety, or stack audits | `tools/charter_preflight.py`, `tools/character_backends.py`, `tools/cumesh_preflight.py`, `tools/pipeline_stack_audit.py` | [Local rigging, decimation, preflight, and PBR toolchain (`v0.9.0`–`v0.12.1`)](#local-rigging-decimation-preflight-and-pbr-toolchain-v090v0121) |

---

<!-- Moved out of README.md by the E19 treatment, 2026-08-08, at the Director's
     word ("the readme reads more like a changelog"). NOT rewritten: every line
     below is byte-identical to the README it left, corrections and ⚠ annotations
     intact. The README now links here. -->

## Status of every tool — measured, not asserted

Nothing here is marked working unless it produced an artifact a human looked at. The
failures are in the repo too, with the reason, because a claim sitting next to
runnable code can be checked in minutes instead of trusted.

Claims that turned out to be wrong are corrected **in place, with the measurement that
overturned them**, rather than quietly deleted — see the `smart_decimate.py` entry below
for a worked example. The evidence trail lives in
[docs/experiments](experiments): a spec is written before the work, a report after,
and conclusions come last.

### `tools/` — works, load-bearing

| tool | what it does | evidence |
|---|---|---|
| `render_geomaps.py` | position/normal conditioning maps via open3d raycasting | replaces nvdiffrast (non-commercial) at <1/255 MAE on all 6 views |
| `ig2mv_licensefree.py` | six consistent views of one character in one pass | 24 s on an RTX 5090; nvdiffrast's module name is occupied by a tripwire stub that raises if any code path touches it |
| `sr_views.py` | view-space upscale — spandrel (MIT) + RealESRGAN anime6B (BSD-3) | deterministic by construction; ×2 for views, ×4 for face crops |
| `project_twins.py` | projects the styled twins onto the atlas, emits a hole map | N-view since `c469b36`; trust mask ∧ exact silhouette by default (E08 A27) with a registration halt at IoU < 0.80; eight cameras land 68.8% of valid / 92.9% of reachable, anchors pixel-identical back through A2 |
| `texpass_iter.py` | emit/commit write-head for progressive texture fill | selftest: styled texels byte-identical (delta 0.000000), holes strictly shrink |
| `texpass_brush.py` | drives local ComfyUI — Qwen + style LoRA + inpainting ControlNet | ~45 s per stroke |
| `texpass_finalize.py` | dilation fill for residual holes | closed 868k texels with zero mean fallback |
| `texpass_loop.ps1` | the whole loop: reset, eight strokes, finalize, render | ~8 min per character, unattended |
| `bake_hero_{prep,fuse,pack}.py` | multi-view baker — depth-tested visibility, per-texel ownership, seam levelling | kills through-projection: a raised sword no longer bakes onto the chest behind it |
| `resample_atlas.py` | nearest-surface texture transfer between topologies | replaces Blender's ray bake, which returned a black atlas when rays were cast from a seam-split mesh |
| `restylize_views.py` | generates a mesh's own twins — builds the control image, saves the exact figure mask beside each twin | silhouette IoU **0.290 → 0.777**; per-view prompts take face detections on the rear view 1 → 0 |
| `cull_unseen.py` | classifies faces by exterior visibility so the atlas can skip them | 47.6% of faces unseen by 46 cameras; interpolation down **68%**; gated on first-hit **depth**, not silhouette |
| `diagnostics/texel_provenance.py` | replays the commit chain offline to tell you, per texel, whether colour came from a twin, a specific stroke, or dilation | reproduces live commit counts to the texel; settled the blotch question without a GPU. ⚠ *Corrected 2026-08-05: the replay predates E08 A32 and over-claims +358 commits on the galleon (the missing `fm_e & hit` intersect — [report](experiments/E10-offsurface-consumers-report.md)); the A32-faithful replay is `diagnostics/e10_claim_replay.py`; fix queued for the tool's next use* |
| `e11_export_turnaround.py` | dense-turnaround export — emit-orchestrated flat renders + exact silhouettes + born-indexed class maps + owner slices, per camera, as a sha-linked self-contained tree | export proven a pure function; beam channels byte-anchored to the record; both subjects' trees validate through the sdlab lane 28/28 and 26/26 ([E11-report.md](experiments/E11-report.md)) |
| `e11_manifest.py` | the lane-contract manifest for an export tree | validated by the lane's own codebase on both subjects; the lane's palette gate reproduced the staged manifest's blob digits from fresh renders |
| `reconstruct_mesh.py` | image-to-3D through TRELLIS.2 **at a chosen seed** — the recorded call path with `seed=` added, plus a sidecar recording every parameter | added at E37: `pipe.run` has always taken `seed: int = 42` and neither runner on this rig passed it, so every recorded reconstruction here ran at 42 by default and seed variation was unaskable. Anchored at `--anchor clay`, which reproduces E29's recorded raw counts **2,208,416 v / 4,430,096 f exactly** (E29 Ruling 5: the raw stage is bit-identical, `to_glb` is not). Its seed gate refuses by introspection before the model loads, because a signature that accepted and ignored a seed would return N identical meshes under N names. T71 |

### `tools/` — unblocked, fix measured

**`smart_decimate.py`** allocates polygon budget by face rect and carries UVs through
the cut, so the existing atlas keeps working with no re-UV and no re-bake. Mechanically
sound and verified: 287k → 150k with UV span intact.

Decimating tore holes and left lace instead of redistributing density. **The cause was
mislabelled in this file until it was measured, and the correction matters more than the
tool.** An earlier version blamed reconstruction — "roughly 8,600 disconnected shells" —
a number inherited from a session record and never checked. Measured in
[E01](experiments/E01-facial-structure-ceiling.md):

| mesh | connected components |
|---|---|
| raw reconstruction (`warrior/mesh.glb`) | **1** |
| four fresh reconstructions | **40–191** (92–98% of faces in one shell) |
| `hero_bake/prep_uv.glb`, `texpass/warrior_texpass.glb` | **285,654** |

Reconstruction returns a connected surface. **Our own UV unwrap and glTF export splits a
vertex at every UV seam**, which with per-triangle islands explodes the mesh into one
shell per face — and decimation was handed that. Collapse decimation merges neighbours;
per-triangle shells have none.

**The fix is local and cheap: weld before decimating** — merge-by-distance now runs
before the decimate modifier, because Blender stores UVs per-loop rather than per-vertex.
Measured on `warrior_texpass.glb`, both arms at `--target 150000` with identical
protection settings, the second reproducing the historical shredded output exactly:

| run | verts in | shells in | faces out | shells out | legs |
|---|---|---|---|---|---|
| `--no-weld` (old behaviour) | 858,562 | 285,654 | 150,000 | **149,528** | shredded to lace |
| welded (default) | 858,562 → 137,607 | 285,654 → **1** | 149,996 | **1** | intact |

The atlas survives the weld: every one of the 287,230 surviving faces kept its exact UVs,
and a textured flat render of the welded 150k mesh differs from the 287k source by a mean
of **0.47/255**. Four zero-area triangles (0.0014%) collapse in the merge — a triangle
whose corners were the same point had no area to lose. The run asserts both facts and
halts if either fails, and `--no-weld` reproduces the old behaviour for comparison.

### `tools/superseded/` — kept because the failure is the lesson

| tool | why it's here |
|---|---|
| `bake_multiview_glb.py` | Averages views instead of assigning ownership. Averaging disagreement **is** ghosting — this is the documented cause of smeared faces, not a tuning miss. Superseded by the ownership baker. |
| `retopo_bake.py` | Retopo → re-UV → bake. Failed twice: the selected-to-active ray bake returned black, and re-UVing a decimated mesh produced 119,776 islands whose packing margins collapsed every island to a sliver — 0.4% atlas coverage. |
| `tint_prime.py` | Statistical colour priming, falsified three ways. Height bands have no horizontal awareness, so arm-versus-torso assignment changes per view. Structural, not tunable — do not retry. |
| `project_prime.py`, `prime_bake_glb.py`, `project_multiview.py`, `facing_atlas.py`, `weight_glb.py` | Earlier projection experiments, superseded by `project_twins.py` + the texture-space loop. |

### `tools/verify/` — how anything gets judged

`head_render.py` and `turn_render.py` are the verification cameras;
`head_crop.py` builds comparison sheets at zoom; `gate_mesh.py` is a mesh QA gate
(character-only — its head/shoulder logic is meaningless on other subjects);
`mesh_stats.py` measures any mesh identically — shell count, face-rect polygon
density, and curvature variance inside the face rect — so two meshes made months
apart by different tools are still comparable. `gate0_sheet.py` and `gate1_sheet.py`
build the designation and acceptance sheets (full size, concept beside geometry,
ranking nothing). The E12 arc added per-subject instruments under `tools/diagnostics/`
— frame derivation asking every rendered yaw (`e12_frame.py`), head-region evidence
with the box drawn back onto every view (`e12_head_evidence.py`), non-manifold-edge
location (`e12_nonmanifold.py`), the thin-extent cost curve (`e12_thin_curve.py`),
elevated-camera coverage (`e12_elevated.py`), the subject-flagged off-surface
classifier validated against the ship's ruled number before first use
(`e12_offsurface.py`), and a two-class argparse help linter that gates rather than
informs (`e12_help_format_scan.py` — literal `%` and non-cp1252 glyphs; it found six
sites where a hand-search knew four, one of which could not crash at all).

---

## Added since E19 (index, MCP servers, canon, census, and `v0.9.0`–`v0.12.1` toolchain)

The sections above preserve the original E19 README snapshot verbatim. The tools below
were added afterward; see [handbook/props-and-rigs.md](handbook/props-and-rigs.md) for
the full stage-after-paint and Charter Worlds lane documentation.

### Record, MCP, canon, and census tools

| tool | what it does |
|---|---|
| `facet_index.py` | facet's thin adapter over `record-index`, driven by `docs/index/conventions.json`; builds and verifies the SQLite+FTS5 record index and runs the report-only `claims` sweep |
| `record_mcp.py` | stdio MCP server exposing the verified record index (`record_query`, `record_get`, `record_build`, `record_verify`, `record_health`, `record_claims`); refuses to serve if certificate verification fails or is missing |
| `measure_mcp.py` | stdio MCP server wrapping facet's mesh/texture measurement instruments as subprocesses under the pinned interpreter without re-implementing them |
| `canon_gate.py` | surface-keyed canon database gate (`canon/*.surfaces.json`): treats each surface as a row with nullable occupants so missing or out-of-scope elements fail explicitly |
| `instrument_census.py` | committed, re-runnable census of `tools/diagnostics/` across mechanical axes (A–F) and judgment axis G |

### Local rigging, decimation, preflight, and PBR toolchain (`v0.9.0`–`v0.12.1`)

| tool | what it does |
|---|---|
| `blender_norm_decimate.py` | scale normalization, 3D UV-seam welding, UV/material-delimited Blender collapse decimation, AABB outlier clamping, and post-decimation open-edge (`R_open`) ANDON gate |
| `unirig_local.py` | local MIT `VAST-AI/UniRig` auto-rigging wrapper with Windows `bpy`-first DLL guard, `sdpa` attention override, and scoped checkpoint allowlist |
| `rig_anatomy.py` | archetype skeleton detection and canonical renaming (biped, quadruped, winged quadruped, arachnid, serpentine, multi-arm, tentacled) |
| `pose_rig.py` | bone-direction posing with dual-quaternion skinning (`--dqs`), clavicle split, and welded-position Gaussian kNN weight smoothing |
| `mesh_clean.py` | removes detached debris, slivers, and ventral floor-curtain stalactites while compacting custom attributes and morph targets in vertex lockstep |
| `prop_scale.py` / `prop_mount.py` | declares and verifies real-world prop scale (`.prop.json` sidecar) and mounts calibrated props onto hand sockets |
| `hand_face_rig.py` / `hero_face_detail.py` | validates 30 phalanges, appends jaw/eye sockets and 6 facial morph targets, and splits front-visible head triangles into a dedicated `1024x1024` detail primitive |
| `kit_prepare.py` / `_blender_lod.py` | prepares kit/prop/foliage assets (ground pivots, grid snap, UV2 checks, `--col-mode {convex,compound_boxes,preserve}` aperture-preserving `_COL` boxes, `_WIND_WEIGHT` attributes) and seam-welded `LOD0/1/2` decimation chains (`--border-lock-tol-m` sub-millimeter border locking) |
| `ship_rig.py` | waterline alignment, rudder/tiller fit, rig sockets, tarred-hemp stays, canted dipping-lug sail (`_CLOTH_PIN`), and walkable compound `_COL` hulls |
| `pbr_material_pack.py` | sanitizes embedded PBR textures by `--surface-class {dielectric,metal,mixed}`, enforces physical dielectric/steel floors, packs `4096x4096` ORM + normal maps, and handles transmissive glass primitives |
| `charter_preflight.py` / `verify/lookdev_sheet.py` | enforces the 2-axis archetype + modifier preflight gates (`R_open`, `R_micro`, `N_stalks`, `_WIND_WEIGHT`/`_CLOTH_PIN`, PBR `--surface-class`, `--require-stage`, `--check-face-rig` `F1`–`F6`, `--check-portal-aperture` + `--require-walkgrid-parity`) and renders neutral-HDRI lookdev + `1:1` inspection sheets |
| `wing_rig_append.py` | pure-Python glTF 2.0 wing bone-chain appender (`wing_l_0..K-1`, `wing_r_0..K-1` under the chest joint) with `C1` smoothstep weight blending while keeping `POSITION` and `TEXCOORD_0` bytes untouched |
| `character_backends.py` | pure-stdlib registry, taint guard, and clean-config emitter for cleared character 3D backends (`pixal3d`, `pixal3d_mv`, etc.); raises `SystemExit("ANDON: ...")` on refusals |
| `pbr_calibrate.py` | pure-Python + NumPy/Pillow dielectric roughness calibrator for glTF 2.0 `metallicRoughnessTexture` maps with presets (`auto_character`, `skin_hair_matte`, `leather_armor`, `metal_preserve`) |
| `albedo_delight.py` | frequency-separated linear-light albedo delighting for GLB `baseColor` textures; rewrites only targeted image bufferViews so geometry, skins, morph targets, and UVs stay byte-identical |
| `rigid_armor_weights.py` | metallic island skin-weight locking (`JOINTS_0` / `WEIGHTS_0`) across connected metallic mesh islands sampled from `metallicRoughnessTexture` or `metallicFactor` so rigid plates never stretch during animation |
| `cumesh_preflight.py` | pure-stdlib static preflight auditor checking CuMesh source checkouts or `cumesh/remeshing.py` for the 5 Blackwell `sm_120` / MSVC safety fixes (`PR_39`–`PR_46`) |
| `pipeline_stack_audit.py` | pure-stdlib auditor for Living Pipeline Stack JSON manifests enforcing commercial-clean SPDX allowlist, GPL subprocess isolation, 40-char commit/revision pins, 64-char SHA-256 digests, and `re_audit_due` staleness checks (exits 4 with `ANDON:` on refusal) |
| `semantic_binding.py` / `face_landmarks_478.py` / `face_muscle_rig.py` / `semantic_asset_adapters.py` / `face_mocap_bake.py` | mesh-anchored `semantic_binding_v1`, direct `ai-edge-litert` 478-point + 52-channel HUND FaceMesh V2 extractor, Tier 1–3 FACS/oral facial compiler, 4 non-human semantic adapters, and 60 Hz JALI co-articulation + `1,200 B` `FACE_PMBANK_v1` (`v0.12.4`) |
| `room_compiler.py` / `assemble_room.py` / `verify_dual_collision.py` | deterministic bridged-loop parametric `architecture_kit` builder, two-room `facet.room_spec.v1` + 36-view translational `~22 mm` `RUB` `capture.json` / `RDF` COLMAP sparse compiler, headless Blender `5.2`/`5.3` room assembler & clearance verifier (`Y = floor_elevation_m - 0.50` floor offset), and `charter-worlds` `room.collision.glb` co-registration gate (`v0.13.0`) |
| `bake_high_to_low_warp.py` / `mikktspace_tangents.py` / `glb_compact.py` / `ktx2_package.py` | `Warp` CUDA / `Open3D` Embree double-wall high-to-low raycast baker, final-UV `TANGENT (VEC4)` exporter (`MikkTSpace`), `bufferView` compaction + `SHA-256` attribute survival, and `KHR_texture_basisu` `UASTC + Zstd` / `ETC1S` KTX2 packager (`E75`) |
| `intrinsic_svbrdf_fuse.py` / `segment_3d_materials.py` | conductor-aware log-RGB guided delighting + `O-Voxel` pseudo-metallic de-biasing + `--facial-follicle-guard` 478-landmark stubble protection, and 13-class 3D material domain segmenter with 12-view Z-buffer / `SigLIP 2` consensus (`E76`/`E76.1`/`E77`) |
| `biophysical_skin_eyes.py` | closed-manifold-gated multi-extension glTF 2.0 translucent skin (`KHR_materials_ior`, `KHR_materials_specular`, `KHR_materials_clearcoat`, `KHR_materials_diffuse_transmission`), UV-Jacobian Nyquist 478-landmark RNM pores, and closed two-layer refractive cornea (`IOR = 1.376`) + concave iris bowl (`E77`) |
| `compile_fur_groom.py` / `microsurface_presets.py` | Connection-Laplacian parallel-transport `90 deg` `KHR_materials_anisotropy` hair/fur comb solver + `400-1,300` silhouette breakup cards, and domain-masked UV-Jacobian Nyquist woven-cloth / leather / metal / iridescent-chitin micro-normal presets + curvature weathering (`E78`) |
| `godot/facet_gltf_pbr_2027_extension.gd` / `unreal/facet_interchange_2027_pipeline.py` | packaged Godot `4.7+` `GLTFDocumentExtension` post-import runtime hook (`anisotropy`, `clearcoat`, `transmission`, Alpha-extracted `backlight`, millimeter `facet_sss_v1` skin, `sheen`/`iridescence` rim or Charlie+Airy `ShaderMaterial`) and hermetic UE `5.5+` `facet.unreal_interchange.v1` descriptor compiler (`E78`) |

