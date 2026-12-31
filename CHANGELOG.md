# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

**A note on what a version means here.** A version in this file is a claim about
**the state of the record**: which experiments are closed, which assets the Director
has accepted, and what the tools measurably do at that commit. Every entry below points
at the ruling that established it, so a reader can check the claim rather than trust it.

⚠ **Corrected 2026-08-19.** This paragraph read *"The tag carries it — there is no
manifest to bump."* That is false and was false when written: **four sites declare the
version** — `pyproject.toml`, `package.json`, `bin/facet.js` (which also pins the exact
tag) and `tools/record_mcp.py`'s `SERVER_VERSION` — and `release.yml` **gates the
release on all four matching the tag**, because drift ships an npm wrapper that 404s at
a user's `npx` rather than failing in CI. `tests/test_t27_packaging_shape.py` has been
testing that consistency the whole time (*updated at `v0.9.0`: `server.json` joined as the
fifth synchronized version site; see `SHIP_GATE.md` item D*). The sentence is kept here rather than deleted,
per this repo's corrections rule.

## [Unreleased]

## [0.14.1] - 2026-12-31

### From a textured model to a moving sprite

[Watch the fixed-camera crossing](https://mcp-tool-shop-org.github.io/facet/#crossing) and [read the asset handoff](https://mcp-tool-shop-org.github.io/facet/handbook/crossing/). A character reconstructed with Facet walks and accelerates into a sprint in a 192 px GLB bake.

The guide separates reconstruction, fitting, hand replacement, rigging and motion. It includes a geometry and UV preflight and explains how to check the model at gameplay scale.

This patch updates the showcase, handbook and package versions. The measurement tools, model weights and reconstruction behavior are unchanged.

## [0.14.0] - 2026-12-26

### Added
- **Facet 2027 Slice 1 & 1.1 (`E75`, `T134`) — Tangents, Closed-Manifold Guards, Warp/Embree Raycast Baking & Binary DFD KTX2 Packaging (`tools/mikktspace_tangents.py`, `tools/bake_high_to_low_warp.py`, `tools/dual_glb_pack.py`, `tools/glb_compact.py`, `tools/charter_preflight.py`)**: Adds OpenGL `+Y` Sobel polarity checks (`Gate S1`), final-UV `TANGENT (VEC4)` generation verified against Blender `5.2.0` reference-C `MikkTSpace` (`Gate S2`), full welded orientable 2-manifold checking guarding `KHR_materials_volume` (`Gate S3`), `bufferView` garbage collection + binary KTX2 DFD (`TF=2/BT.709` sRGB vs `TF=1/UNSPECIFIED` linear, `mod 4`) + linear-light mip-1 PSNR comparator + cryptographic `SHA-256` attribute/morph survival (`Gate S4`), IEC 61966-2-1 linear-light filtering (`Gate S5`), and NVIDIA Warp CUDA BVH / Open3D Embree `2x2` SSAA double-wall raycast baking ([#42](https://github.com/mcp-tool-shop-org/facet/pull/42), [#43](https://github.com/mcp-tool-shop-org/facet/pull/43)).
- **Facet 2027 Slice 2 (`E76` / `E76.1`, `T135`) — Conductor-Aware SVBRDF Delighting, 13-Class 3D Material Segmentation & PBR Diagnostics (`tools/intrinsic_svbrdf_fuse.py`, `tools/segment_3d_materials.py`, `tools/charter_preflight.py`)**: Adds conductor-aware log-RGB guided delighting (`1.943 dE` gold `F0` shift vs `22.164 dE` Gaussian; `16.7x` step-seam halo reduction), `O-Voxel` pseudo-metal de-biasing with `< 45%` selective steel cuff/pauldron guard, 13-class 3D material domain segmentation (`12`-view Z-buffer / `SigLIP 2` consensus, `5 mm` double-wall Potts isolation, unlit Okabe-Ito/Tol false-color domain visualization), and non-halting calibrated PBR diagnostics `D1`–`D4` ([#44](https://github.com/mcp-tool-shop-org/facet/pull/44), [#45](https://github.com/mcp-tool-shop-org/facet/pull/45)).
- **Facet 2027 Slice 3 (`E77`, `T136`) — Follicle-Guarded Biophysical Skin, Nyquist RNM Pores & Closed Two-Layer Refractive Eyes (`tools/biophysical_skin_eyes.py`, `tools/intrinsic_svbrdf_fuse.py`, `tools/charter_preflight.py`)**: Adds `--facial-follicle-guard` 4-way 478-landmark beard/stubble protection (`96.99%` `< 33 px` high-pass and `84.93%` full-zone std retained on `warden_hero` `M_Face`), closed-manifold-gated glTF 2.0 translucent-skin extensions (`KHR_materials_ior`, `KHR_materials_specular`, `KHR_materials_clearcoat`, `KHR_materials_diffuse_transmission` + optional `material.extras.facet_sss`), UV-Jacobian Nyquist-clamped RNM pore micro-normals (`0.00%` `4x` FFT out-of-band aliasing), and closed genus-0 water-clear (`transmissionFactor = 1.0`, `IOR = 1.376`) `799`-vertex / `1,536`-triangle two-layer refractive corneas (`799/799` exact solid-angle winding containment) ([#46](https://github.com/mcp-tool-shop-org/facet/pull/46)).
- **Facet 2027 Slice 4 (`E78`, `T137`) — Parallel-Transport Anisotropic Hair/Fur, Breakup Cards, Nyquist Micro-Surface Presets & Godot 4.7 / UE 5.5 Runtime Hooks (`tools/compile_fur_groom.py`, `tools/microsurface_presets.py`, `tools/godot/facet_gltf_pbr_2027_extension.gd`, `tools/unreal/facet_interchange_2027_pipeline.py`)**: Adds Connection-Laplacian parallel-transport `90 deg` `KHR_materials_anisotropy` comb solving, Gabor fiber RNM micro-normals, and `400`–`1,300` `3`-segment `8`-vertex silhouette breakup cards; domain-masked Nyquist cloth (`KHR_materials_sheen` RGBA Alpha roughness), leather, peened-metal, and iridescent-chitin (`KHR_materials_iridescence`) presets (`spec_a = 255` identity); and packaged `Godot 4.7` `FacetGltfPbr2027Extension` + hermetic Unreal Engine `5.5` `facet.unreal_interchange.v1` descriptors ([#47](https://github.com/mcp-tool-shop-org/facet/pull/47)).
- **Facet 2027 Slice 5 (`E79`, `T138`) — Selective Zero-Morph Runtime Retopology, 3D-Reprojected Multi-Extension Raycast Bake, Core `accessor.sparse` Morphs, `< 25 MB` KTX2 Packaging & Animated Vulkan Dogfood (`tools/runtime_lod_pack.py`, `tools/dual_glb_pack.py`, `tools/godot/facet_gltf_pbr_2027_extension.gd`)**: Adds pre-decimation Dual-Contouring inner-cavity/sub-layer culling (`filter_hidden_inner_shells`, `0.6341 -> 0.9960` `HeroBody` raycast hit fraction), non-overlapping isometric heightfield `UV0` chart unwrapping + shelf packing, `100%` `SHA-256` facial/ocular/oral/groom primitive locking, 3D object-space `normalTexture` (`0.2326 deg` vs `65.1813 deg` naive) and `anisotropyTexture` (`0.1351 deg` vs `89.8629 deg` naive) raycast reprojection across rotated charts, core glTF 2.0 `accessor.sparse` morph re-encoding (`13.47 MB -> 1.47 MB`, `-89.05%`, `max_abs_err_m = 9.969e-6`, `0` non-standard `extensionsRequired`), UASTC `q = 3/4` RDO step-down + multi-material atlas tiering bringing all four showcase assets under `< 25 MB` (`warden_hero` `161.81 -> 19.64 MB` at `47.57 dB` Cycles PSNR, `arachnid_8leg` `103.81 -> 16.77 MB` at `46.39 dB`, `obsidian_jackal` `20.84 -> 13.57 MB` at `35.67 dB`, `drell_knight` `9.64 -> 9.08 MB` at `83.92 dB`), `8`-vertex card-root skin attachment (`1.0000` groom-card stretch), and opt-in `Godot 4.7` `compensate_ktx2_srgb` ([#48](https://github.com/mcp-tool-shop-org/facet/pull/48)).
- **Packaging, 7-language localized READMEs & front-door count pins (`pyproject.toml`, `package.json`, `bin/facet.js`, `server.json`, `tools/record_mcp.py`, `README*.md`, `SHIP_GATE.md`, `site/`, `T27`, `T34`)**: Ships all ten Slice 1–5 Python modules (`glb_compact`, `mikktspace_tangents`, `bake_high_to_low_warp`, `dual_glb_pack`, `intrinsic_svbrdf_fuse`, `segment_3d_materials`, `biophysical_skin_eyes`, `compile_fur_groom`, `microsurface_presets`, `runtime_lod_pack`) in `facet-mcp` `py-modules`, regenerates all 7 localized READMEs with `--cache-clear`, and advances all five synchronized version declarations to `0.14.0` (`1639` total / `1582` hermetic tests, `79` indexed experiments).

## [0.13.0] - 2026-12-25

### Added
- **Aperture-preserving compound colliders, portal pass-through preflight & sub-millimeter LOD seam locking (`tools/kit_prepare.py`, `tools/charter_preflight.py`, `tools/_blender_lod.py`, `T132`)**: Extends `kit_prepare.py` with `--col-mode {convex,compound_boxes,preserve}` so doorway, archway, and window modules decompose into minimal 12-triangle jamb/sill/lintel `*_COL_*` boxes (`1 cm` 2D ray-occupancy projection) instead of a single convex hull that plugs openings shut. Adds `--check-portal-aperture` (`--min-portal-width-m`, `--min-portal-height-m`, `--player-capsule-radius-m`, `--walkgrid-cell-m`, `--require-walkgrid-parity`) to `charter_preflight.py` enforcing positive pass-through clearance, bilateral blocking jambs, and `0.10 m` `WalkGrid` integer-cell parity (catching `1.50 m` half-cell `12.5`-cell jambs in `4.00 m` spans while certifying `1.60 m` = `12+16+12` and `2.00 m` = `10+20+10` cell layouts). Adds `--border-lock-tol-m` (e.g. `0.0005` = `0.5 mm`) and `*_COL_*` recognition to `_blender_lod.py`, pinning the 8 outer AABB corners during collapse decimation and snapping outer envelope planes so `LOD1`/`LOD2` borders hold `< 0.5 mm` meter drift in Blender `5.3.0`.
- **Two-room parametric vertical slice compiler, headless Blender assembler & Charter Worlds dual-collision co-registration gate (`tools/room_compiler.py`, `tools/assemble_room.py`, `tools/verify_dual_collision.py`, `T132`)**: Adds `room_compiler.py` (`build-kit`, `compile-slice`) emitting bridged-loop watertight `architecture_kit` GLBs (matte limestone dielectric roughness `0.62..0.88` inside `[0.58, 0.92]`, `0.000000` `UV2` overlap, `0` `COLOR_0`), versioned `facet.room_spec.v1` manifests (supporting explicit connected-pair World Forge `ProjectBundle` `.wfproject.json` + bare `WorldProject` import with `.wfkit.json` `KitBundle` / disconnected-zone / unopted unidirectional or conditional connection refusals, source-ID-preserving safe filesystem slugs + symlink/root containment, an explicit `wf_import_ledger` for the fixed `4x4 m` two-room vertical-slice template, separate `readiness_states` distinguishing numeric diagnostics from captured reconstruction and human visual review, and explicit `Y = floor_elevation_m - 0.50` floor-slab placement so walkable tops land at `floor_elevation_m`), and 36-view translational `~22 mm` (`fx=fy=976.73` at `1600x900` on `36 mm` sensor) `RUB` `capture.json` + `RDF` COLMAP sparse models (`parallaxRatio = 0.7079 >> 0.03`, `collapseRatio = 1.0000 / 0.9963 >> 0.55`, `0` pose-health findings in live `charter-worlds`). Adds `assemble_room.py` enforcing pre-render `0.55 m` `CW_Spawn`/`CW_Entry_*` disc clearance and `25`-sample `0.22 m` capsule portal sweeps plus headless Blender `5.2`/`5.3` (`--python-exit-code 1`) room assembly and frame capture. Adds `verify_dual_collision.py` comparing placed Facet `*_COL*` geometry against live `charter-worlds` `room.collision.glb` (`CW_Floor_Nav`, `CW_Wall_Collider` headroom doorway sweep, `CW_Spawn`, `CW_Entry_*`, `CW_Portal_*`) within `<= 0.10 m` (`28.3–53.0 mm` measured `p90` wall drift across two connected rooms).
- **Packaging & front-door count pins (`pyproject.toml`, `README.md`, `SHIP_GATE.md`, `site/`, `docs/`, `T34`)**: Ships `kit_prepare`, `charter_preflight`, `room_compiler`, `assemble_room`, and `verify_dual_collision` in `facet-mcp` `py-modules` and updates all `T34` count pins to `1601` total / `1544` hermetic tests.

## [0.12.4] - 2026-12-25

### Added
- **Mesh-anchored `semantic_binding_v1` & direct `ai-edge-litert` 478-point FaceMesh V2 extractor (`tools/semantic_binding.py`, `tools/face_landmarks_478.py`, `PIPELINE_STACK.json`, `NOTICE`, `T128`, `E74`)**: Adds canonical `semantic_binding_v1` (`points`, `curves`, `regions`, `frames`, `axes`, `controls`), glTF 2.0 `accessor.sparse` + implicit-zero `bufferView` decoding across `hand_face_rig.py`, `hero_face_detail.py`, `rigid_armor_weights.py`, and `charter_preflight.py` (`exit 4` refusal on `sparse.count < 1`), order-independent multi-primitive rigging, non-identity OBJ `f v/vt` UV bijection verification, and a zero-`mediapipe`-runtime `LiteRTFaceLandmarkerV2` (`[face]` optional extra, `ai-edge-litert>=2.5.0`) with SHA-256 `face_landmarker.task` verification, exact 52-channel HUND blendshape submodel parity (`0.00000000` max delta across 4 portrait variants), open-socket rim snapping, and provenance-colored 3-view landmark registration.
- **Musculature-aware Tier 1–3 FACS/oral facial compiler & preflight Clauses `F1`–`F6` (`tools/face_muscle_rig.py`, `tools/charter_preflight.py`, `T129`, `E74`)**: Compiles `tier1_charter` (`6` morphs), `tier2_anatomical_32` (`32` morphs + `4` quadratic correctives), and `tier3_arkit_60` (`60` morphs) with `POSITION` + `NORMAL` morph deltas, curved-TMJ `jaw` skinning (preserving pre-authored jaw weights and propagating welded inner-lip deltas onto `M_MouthCavity`), palpebral-severed dense-rim blink closure, split procedural-iris `socket_eye_{l,r}` eyeballs, `<= 9 mm` Dual-Contouring inner/outer wall lockstep, opt-in `--carve-oral-pocket` (`R_open == 0.0`) and `--enforce-topology-admission`, and six refusing `--check-face-rig` clauses (`FACE_RIG:F1`–`F6`, with head-weighted `F1` bounds, `NOT_APPLICABLE_PRE_SPLIT` `F4` reporting when `seam_pair_count == 0`, `UNMEASURED` `F5` reporting on single-wall meshes, and 3D Moller-Trumbore self-intersection refusal in `F6`).
- **Four-family non-human `semantic_binding_v1` adapters & semantic adaptive retopo (`tools/semantic_asset_adapters.py`, `T130`, `E74`)**: Adds adapters and kinematic/mount proofs for `monster` (8-eye arachnid + chelicerae pincer hinges), `robot_mechanism` (revolute yaw/pitch + prismatic recoil slider + 60 Hz glTF animation), `robot_armor` (rigid visor + pauldron revolute hinges), and `prop` (2H HEMA longsword grasp sockets + mounted palmar grip contact), plus `semantic_adaptive_simplify` (`>= 2.2x` protected feature triangle retention over a non-zero uniform baseline at lower 3D surface RMS error).
- **Captured facial performance CLI, Cohen-Massaro JALI co-articulation & 1,200-byte `FACE_PMBANK_v1` (`tools/face_mocap_bake.py`, `T131`, `E74`)**: Ingests `--capture-video`, `--capture-frames-dir`, `--capture-json`, `--phonemes-json`, and `--demo-jali` with actor neutral baseline subtraction, asset-measured craniofacial proportion retargeting (`iod_m`, `rho_*`), 5-region 1-Euro filtering, glare/silent-pause compensators, simultaneous order-invariant JALI dominance blending, character neuromuscular profiles (`warden`, `drell`, `knight`), 60 Hz glTF 2.0 `animations` baking (verified in headless Blender `5.2.0 LTS` slotted actions), 3D deformed stomion & central lip-rim surface measurement (`measure_baked_glb_stomion_aperture_m`, `compute_3d_vcv_lip_path_ratio`), and SIMD-aligned IEEE CRC32 `FACE_PMBANK_v1` (`1,200 B`, `FACEB01\x00`).

### Fixed
- **Wheel module list, Apache-2.0 `NOTICE` & front-door collected-count phrasing (`pyproject.toml`, `README.md`, `site/src/site-config.ts`, `T34`)**: Added all five new modules to `[tool.setuptools] py-modules`, bundled root `NOTICE`, updated wording from `"passing at two seats' hands"` to `"collected across two tiers"` matching `T34`'s `--collect-only` contract, and updated all `T34` count pins to `1592` total / `1535` hermetic tests and `74` experiments.

## [0.12.3] - 2026-12-25

### Fixed
- **Immutable GitHub Release binary alignment (`bin/facet.js`, `package.json`, `pyproject.toml`, `server.json`, `tools/record_mcp.py`)**: `v0.12.2` published cleanly to PyPI, npm, and the Official MCP Registry, but creating a manual GitHub Release stub ahead of `release.yml` locked `tag_name: v0.12.2` under GitHub Immutable Releases (`HTTP 422: tag_name was used by an immutable release`), preventing `release.yml` from un-drafting the Cosign-signed `linux-x64` / `win-x64` launcher binaries. `v0.12.3` advances all five synchronized version declarations via pure tag-push release automation so `@mcptoolshop/facet@0.12.3` (`npx`), `facet-mcp==0.12.3`, the Official MCP Registry, and the immutable GitHub Release binary assets align 1:1.

## [0.12.2] - 2026-12-25

### Added
- **Committed Living Pipeline Stack manifest & live drift auditor (`PIPELINE_STACK.json`, `tools/pipeline_stack_audit.py`, `fuzz/fuzz_facet.py`, `T127`)**: Commits a portable root `PIPELINE_STACK.json` pinning 5 commercial-clean Hugging Face checkpoints (64-hex SHA-256 + 40-hex snapshot revisions), 1 quarantined non-commercial checkpoint (`briaai/RMBG-2.0`), 8 research repositories (`UniRig` and `GEM-X` isolated `os_subprocess_only`), 6 toolchains, and `FACET-DOGFOOD-01..07`. Extends `tools/pipeline_stack_audit.py` with `toolchains[]` validation, `--check-env` / `--strict-env` live environment drift detection, structured exit-4 JSON refusal output, Atheris fuzzing selector 5, and automatic CI auditing.
- **Upstream zero-clip rig deformation preflight (`tools/charter_preflight.py`, `tools/rigid_armor_weights.py`, `T127`)**: Adds `--check-rig-deformation` (`--max-pivot-dist`, `--max-dc-weight-diff`, `--max-lbs-stretch`) auditing world-space joint-pivot containment, back-to-back Dual-Contouring double-wall skin-weight agreement, metallic armor plate weight coherence, and synthetic 45-degree hinge-bend LBS triangle-edge stretch, plus automatic `"rigid_armor_weights"` stage stamping in `asset.extras.facet_stages`.
- **MCP diagnostic CLI flags & enriched registry metadata (`tools/measure_mcp.py`, `tools/record_mcp.py`, `server.json`, `T21`, `T127`)**: Adds `--version` and `--self-check [--json]` to both `facet-measure` and `facet-mcp` (confined strictly to CLI startup in `T21`), enriches `server.json` (`websiteUrl`, `runtimeHint`, `packageArguments`, `environmentVariables`), and adds ready-to-paste `mcpServers` configurations to `README.md`, `site/`, and `docs/handbook/`.
- **Wide `1200x630` social preview generator & site brand assets (`docs/brand/make_asset_sheet.py`, `site/public/favicon.svg`, `site/public/og-card.png`)**: Adds `--preset social` (`1200x630`), `--from-composite`, `--manifest-out`, and `--check-stale` to `make_asset_sheet.py`, plus custom SVG favicon, on-page 4-asset showcase, and full-frame `1200x630` Open Graph / Twitter card metadata.

### Fixed
- **Security, reliability & humanization hardening across 15 dogfood-swarm waves (`121` findings closed)**: Hardened `is_trusted_unirig_checkpoint` with `os.path.realpath` symlink containment, normalized relative paths via `os.path.abspath` at entry of all 8 `measure_mcp` tools, removed `eval()` from `diagnostics/e04_profile_check.py`, enforced `allow_nan=False` JSON outputs and atomic `.cert.json` sidecar writes, added cross-platform UI font resolution in `verify/lookdev_sheet.py`, added offline link-target verification in `docs/handbook/sync_to_site.py`, added `validate-dispatch` and `preflight-tag` workflow guards in `.github/workflows/release.yml`, cleared all `site/` npm advisories, and wired missing `_fixtures` pointers in `profiles/beast.json` and `profiles/prop.json`.
- **Suite counts & full treatment**: Updated `T34` count pins to 1573 total / 1516 hermetic tests across README, 7 localized READMEs, `SHIP_GATE.md`, Starlight handbook, landing page, and `docs/advisor-kickoff.md`.

## [0.12.1] - 2026-12-23

### Added
- **Commercial-clean `rembg` policy guard (`tools/reconstruct_mesh.py`, `FACET-DOGFOOD-01`, `T126`)**: Adds `--rembg-policy {pre_matted_only,birefnet_mit,upstream_default}` (default `pre_matted_only`) and `--birefnet-model` (`ZhengPeng7/BiRefNet`), `validate_pre_matted_rgba` refusal on un-matted RGB or uniform-255 alpha inputs, and `install_pre_matted_rembg_guard` / `_PreMattedAlphaGuard` monkeypatching `trellis2.pipelines.rembg.BiRefNet` before `Trellis2ImageTo3DPipeline.from_pretrained()` so `briaai/RMBG-2.0` (`CC-BY-NC-4.0`) weights never load (`"rembg_policy"` recorded in sidecar JSON).
- **Dominant welded-3D shell cleanup (`tools/mesh_clean.py`, `FACET-DOGFOOD-04`, `T126`)**: Adds `--keep-dominant-shell-only` (`keep_dominant_shell_only` in receipt) pruning 1-10% area disconnected back-projection ghost shells in Stage 1 while preserving `max_vert_frac`, `max_area_frac`, and `min_dominant_area_frac` `ANDON:` gates.
- **Signed DC-wall surface graph & Log-Sum-Exp geodesic skinning (`tools/rigid_armor_weights.py`, `FACET-DOGFOOD-05..07`, `T126`)**: Adds `build_dc_paired_surface_graph` (signed back-to-back normal solid-wall dual-contouring pairing across flesh with zero external air-gap bridges), `compute_lse_geodesic_skin_weights` (per-vertex Log-Sum-Exp geodesic softmax + Laplacian diffusion + UV-seam coincident-vertex welding -> exact `float32` partition of unity), `align_coronal_foot_z_origin`, `verify_joint_pivots_inside_surface` (`<= 0.14 m`), and `audit_lbs_triangle_edge_stretch`.
- **Living Pipeline Stack & license manifest validator (`tools/pipeline_stack_audit.py`, `T126`)**: Pure-stdlib auditor enforcing commercial-clean SPDX allowlists, exit-4 `ANDON:` refusals on unblocked non-commercial licenses or `in_process` `GPL`-lineage subtrees (`UniRig`, `SkinTokens`), 40-hex HF revision / git commit pins, 64-hex SHA-256 checkpoint pins, optional `--verify-disk` / `--verify-hashes`, and `--as-of` `re_audit_due` staleness warnings.

### Fixed
- **Slender-limb Clause 2B calibration (`tools/charter_preflight.py`, `FACET-DOGFOOD-03`, `T126`)**: Scales Gate 2B's XZ thin-wall probe against `min(h_y, l_max)` (`cell_h = max(0.015 * min(h_y, l_max), 1e-6)`) and aligns `max_curtain_ratio = 0.095` across `multi_limb_exotic`, `quadruped`, and `winged_beast`, preventing long tails or wingspans from false-triggering on slender single-shell digitigrade legs while still halting real fused ventral shadow-curtain walls.
- **Suite counts**: Updated `T34` count pins to 1563 total / 1506 hermetic tests across front-door surfaces.

## [0.12.0] - 2026-12-22

### Added
- **License-clean character backend registry (`tools/character_backends.py`, `T121`)**: Declarative commercial-license allowlist and fail-closed refusal matrix across local character 3D reconstruction stacks (`Pixal3D 1-view`, `TRELLIS.2-4B`, `MPFB2`, `Step1X-3D`), explicitly blocking non-commercial and transitive-NC dependencies (`nvdiffrast`, `briaai/RMBG-2.0`, `Seed3D/Puppeteer` / `PartField`).
- **Dielectric PBR roughness calibrator (`tools/pbr_calibrate.py`, `T122`)**: Calibrates neural `metallicRoughnessTexture` dielectric roughness percentiles into physical skin/leather/cloth ranges without flattening metallic armor trim.
- **Frequency-separated albedo delighter (`tools/albedo_delight.py`, `T123`)**: Attenuates baked studio shadows and directional highlights from single-view neural baseColor maps while preserving high-frequency facial and garment detail.
- **Rigid armor skin-weight compiler (`tools/rigid_armor_weights.py`, `T124`)**: Stabilizes glTF `JOINTS_0`/`WEIGHTS_0` across metallic pauldrons and rigid plate shells so rigid armor does not rubber-stretch under animation.
- **Blackwell `sm_120` `CuMesh` static preflight auditor (`tools/cumesh_preflight.py`, `T125`)**: Audits local `CuMesh` CUDA/Python trees (`--source-dir`) or installed `cumesh/remeshing.py` (`--remeshing-py`) for all five verified `sm_120` / Windows MSVC spike and VRAM defects (`PR_39_OOB_UDF_GUARD`, `PR_41_HOST_DEVICE_VEC3F`, `PR_44_INIT_CLEAR_CACHE`, `PR_45_REMESH_TEMP_RELEASE`, `PR_46_QUAD_SPLIT_NORMALS`), failing closed with `ANDON:` on unpatched builds.

### Fixed
- **Operator-identity docstring scrub (`tests/test_t28_frozen_runtime.py`, `tests/test_t61_frozen_instrument_invocation.py`)**: Replaced two workstation-specific temp paths in test docstrings with `%LOCALAPPDATA%\Temp\...` (`identity-scan.py`: `RESULT CLEAN`).
- **Suite counts & full treatment**: Updated `T34` count pins to 1545 total / 1488 hermetic tests across README, 7 localized READMEs, `SHIP_GATE.md`, Starlight handbook, landing page, and `docs/advisor-kickoff.md`.

## [0.11.1] - 2026-12-20

### Added
- **3D-welded Blender normalization and decimation (`tools/blender_norm_decimate.py`, `T121`)**: Meter-scale normalizes first, 3D-welds coincident UV-seam vertices (`1e-6 * bbox_diag`) prior to `DECIMATE (COLLAPSE)` (`delimit={'UV', 'MATERIAL'}` with `MATERIAL` fallback), guards against QEM quadric-singularity vertex explosions outside the pre-decimation AABB, marks dihedral sharp edges (`--sharp-angle-deg`), supports optional `--symmetrize-x` and affine-clamped `--lightmap-uv2`, enforces a post-decimation 3D-welded open-edge ratio ANDON gate, exports custom attributes (`export_attributes=True`), and stamps `"blender_norm_decimate"` in `asset.extras.facet_stages`.
- **Dedicated `1024x1024` hero head/eye detail and V-neck AO upgrader (`tools/hero_face_detail.py`, `T121`)**: Smooths downward chin-beard voxel-drip spikes in welded 3D lockstep, splits front-head triangles into a lockstep `hero_head_detail` primitive (`JOINTS_0`, `WEIGHTS_0`, and all 6 morph targets preserved) with Z-buffered front-depth occlusion filtering, composites eyelid-framed palpebral almond eyes (warm shaded sclera, dark limbus, radial iris stroma fibers, black pupil, catchlight, `0.14` corneal roughness), synthesizes directional beard/mustache hair-strand normals, and shades V-neck throat skin with 3D sub-beard/collar ambient occlusion.
- **Four physical & topological ANDON gates (`tools/charter_preflight.py`, `T121`)**: Added Gate 1 (3D-welded `R_open` and closed micro-hole density `R_micro` across `LOD0/1/2`), Gate 2 (vertical stalactite barcode `N_stalks` and ventral shadow-curtain area ratio), Gate 3 (`COLOR_0` tint-bleed refusal and `_WIND_WEIGHT` / `_CLOTH_PIN` checks), and Gate 4 (area-weighted triangle-UV `--surface-class {dielectric,metal,mixed}` metallic, roughness, albedo luma, crushed-AO, and untextured primitive refusal), plus multi-primitive morph target aggregation and `--require-stage`.

### Fixed
- **Welded LOD decimation & live vertex AABB (`tools/_blender_lod.py`, `T121`)**: Welds UV seams before `DECIMATE`, skips `*_COL` collision hulls, measures live evaluated vertex bounds instead of cached `obj.bound_box`, clamps QEM outlier vertices, and exports with `export_attributes=True` so `_WIND_WEIGHT` survives `LOD1`/`LOD2`.
- **Custom glTF wind & cloth attributes (`tools/kit_prepare.py`, `tools/ship_rig.py`, `T116`, `T118`, `T121`)**: Migrated foliage wind weights to `_WIND_WEIGHT` and sail cloth pins to `_CLOTH_PIN` (`SCALAR` `FLOAT`), eliminating Blender `COLOR_0` baseColor multiplication tint bleed.
- **Nautical coastal dipping-lug ship assembly (`tools/ship_rig.py`, `T118`, `T121`)**: Added `--rigging-mode {procedural,none}` and `--trim-stern-overhang`; upgraded `procedural` rigging with thwart-clear mast stepping, hull-matched stochastic 2D fBm oak spar grain with wrought-iron ferrule bands, parrel bead collar, gunwale chainplates & deadeyes, curved dark-oak stern rudder/tiller, 3-strand laid tarred-hemp rope normals, and an asymmetrical `23 deg` canted dipping-lug sail (`512x512` slub-flax weave, double-needle seam stitching, tarred bolt-rope hem, and oiled-leather corner tabling) routed clear of all shrouds.
- **Double-wall safe Embree AO & PBR surface sanitizer (`tools/reconstruct_mesh.py`, `tools/pbr_material_pack.py`, `T121`)**: Range-capped backface-ignoring Embree hemisphere AO (`0.25 + 0.75 * ao_raw`) so double-walled shells never crush to black, and added `sanitize_embedded_pbr` (`--surface-class`, `--min-albedo-luma`, physical `metal` `F0` cavity floor, and `--auto-normal`).
- **Lockstep morph/attribute compaction & arachnid midline hub expansion (`tools/mesh_clean.py`, `tools/rig_anatomy.py`, `T121`)**: `mesh_clean.py` compacts custom `_` attributes and morph-target `targets[*]` accessors in vertex lockstep and adds `--prune-floor-curtains` and `--max-debris-area-frac`; `rig_anatomy.py` recursively expands midline multi-child spine/abdomen hubs so 8-legged arachnids classify all 8 `leg_<0..3>_<l|r>` chains cleanly.
- **1:1 full-zoom lookdev inspection (`tools/verify/lookdev_sheet.py`, `T121`)**: Mid-light `#7D8086` neutral backdrop, Workbench cavity shading, and `--closeup-out` native `1024x1024` `1:1` close-up output.
- **Suite counts**: Updated `T34` count pins to 1520 total / 1463 hermetic tests across front-door surfaces.

## [0.11.0] - 2026-12-20

### Added
- **Modular kit, environment prop, and foliage preparation (`tools/kit_prepare.py`, `tools/_blender_lod.py`, `T115`, `T116`)**: Pure-Python grid snap (`0.5 m`), ground pivot alignment, `<stem>_COL` convex hull generation (`<= 256` tris), UV2 overlap check, `COLOR_0` wind weights, and Blender `DECIMATE` LOD1/LOD2 generator ([#28](https://github.com/mcp-tool-shop-org/facet/pull/28)).
- **Analytic glass and multi-material PBR packer (`tools/pbr_material_pack.py`, `T117`)**: `KHR_materials_transmission` analytic `quad`/`cylinder` glass insertion enclosing interior geometry (`>= 32` verts), packed ORM (`R=AO`, `G=roughness`, `B=metallic`) and tangent-space normal embedding, variance gating, and material profile checks (`opaque`, `alpha_cutout`, `glass_transmissive`, `emissive`) ([#28](https://github.com/mcp-tool-shop-org/facet/pull/28)).
- **Ship/vehicle assembly and rigging (`tools/ship_rig.py`, `T118`)**: Waterline alignment (`y = 0`), 6 required `socket_*` nodes, analytic mast/yardarm/catenary rigging ropes/billowing sail with `COLOR_0.r` cloth pin mask, and walkable multi-hull `_COL` generation ([#28](https://github.com/mcp-tool-shop-org/facet/pull/28)).
- **Hero face/hands and exotic creature subtypes (`tools/hand_face_rig.py`, `tools/rig_anatomy.py`, `T119`)**: 30-phalange hand checks (`standard` and `facet` naming), `jaw`/`socket_eye_l`/`socket_eye_r` nodes, 6 localized `FLOAT` `VEC3` morph targets (`blink_l`, `blink_r`, `jaw_open`, `smile`, `frown`, `brow_up`), opt-in `--repair-distal-tip-weights` distal 35% transfer keeping default gates strict, and `--exotic-subtype {serpentine,arachnid,multi_arm,floating}` ([#28](https://github.com/mcp-tool-shop-org/facet/pull/28)).
- **Reusable 3x2 lookdev sheet (`tools/verify/lookdev_sheet.py`, `T115`)**: Neutral studio HDRI EEVEE + Workbench inspection sheets with standalone host Pillow `--compose-manifest` ([#28](https://github.com/mcp-tool-shop-org/facet/pull/28)).
- **Two-axis 12-archetype preflight matrix (`tools/charter_preflight.py`, `T120`)**: Extends `--archetype` with `architecture_kit`, `environment_prop`, `foliage`, `vehicle_ship`, `multi_limb_exotic`, `hero_face_hands`, and `wearable_modular`, plus composable `--require-pbr`, `--material-profile`, and `--lod-tier lod0_2` gates ([#29](https://github.com/mcp-tool-shop-org/facet/pull/29)).

### Fixed
- **LOD helper flag alignment (`tools/kit_prepare.py`, `T116`)**: Aligned `invoke_blender_lod` flags (`--glb`, `--out-lod1`, `--out-lod2`) with `_blender_lod.py`.
- **Exotic sided joint regex (`tools/charter_preflight.py`, `T120`)**: Widened `LEG_CHAIN_RE` and `ARM_CHAIN_RE` to accept `rig_anatomy.py` indexed sided names (`leg_<idx>_<l|r>_<seg>`, `arm_<idx>_<l|r>_<seg>`, `arm_<upper|lower>_<l|r>_<seg>`).
- **Synthetic primitive UV0 (`tools/pbr_material_pack.py`, `tools/ship_rig.py`, `T117`, `T118`)**: Emitted `[0, 1]` `VEC2` `FLOAT` `TEXCOORD_0` on analytic glass (`quad`/`cylinder`) and ship rigging (`ship_mast`, `ship_rigging_ropes`, `ship_sail`), keeping `_COL` nodes position-only.
- **Collision hull filtering (`tools/verify/lookdev_sheet.py`, `T115`)**: Skipped `*_COL` and `*_COL_*` helper collision hulls during inspection renders.
- **Integer weight normalization (`tools/hand_face_rig.py`)**: Normalized `UNSIGNED_BYTE`/`UNSIGNED_SHORT` `WEIGHTS_0` inside `_head_vertex_mask`.

### Known Limits (Deferred to v0.11.1)
- `mesh_clean.py` Stage 2 flags vertical stalactites hanging from thin splayed arachnid limbs (caught safely by the default `max_vert_frac=0.04` ceiling; relaxed run removed 421 needles / 474,892 faces while ~15% floor spikes stayed on raw `lane10`).
- `unirig_local.py --require-same-shape` enforces strict vertex-count equality even when UniRig FBX-to-GLB export splits ~0.1%-1.0% of UV/normal seam vertices.
- Heavy `delimit={"UV"}` decimation on dense kit/prop meshes (`962k -> 28k`, `993k -> 80k`) can introduce minor micro-seam artifacts compared to full-resolution exports.

## [0.10.1] - 2026-12-20

### Fixed
- **Real 4-stage UniRig bootstrap (`tools/_unirig_bootstrap.py`, `tools/unirig_local.py`, `T114`)**: Replaces the missing `src.inference.runner.run_stage` call with the real four-stage `VAST-AI/UniRig` flow (`extract`, skeleton predict, skin predict, `merge`), adding a `bpy`-first DLL guard, `flash_attention_2` to `sdpa` patch, scoped checkpoint allowlist handling file-handle inputs, and `ARWriter` output hook.
- **License-clean Open3D Embree PBR+AO rasterizer (`tools/reconstruct_mesh.py`, `T114`)**: Replaces the unconditional `o_voxel` import chain with a two-layer `_LicenceTripwire` and `_NvdiffrastBlocker` guard, Apache-2.0 Open3D Embree `RaycastingScene` UV rasterization (`baseColorTexture`, `metallicRoughnessTexture`, 16-ray `occlusionTexture`, 4 px EDT dilation), `transformers 5.27+` `rotary_emb` alias, `flip_v=False` default, and CUDA cache release prior to baking.
- **Baked rest-pose export and raw-byte check (`tools/pose_rig.py`, `tools/_glb_pose_check.py`, `T113`, `T114`)**: Replaces silent rest-pose discarding under `--keep-rig` with `apply_armature_pose_as_rest` (DQS modifier apply, `pose.armature_apply`, re-attached `ARMATURE` modifier) plus a four-clause raw-byte GLB check wired directly into `--keep-rig` (including a `<= 2%` `cKDTree`/NumPy seam-split fallback).
- **Grip mode selection for hanging props (`tools/prop_mount.py`, `T113`)**: Adds `--grip-mode {crossguard,top_bail,center}` so lanterns and other base-heavy props hang upright without custom sidecar coordinates.
- **Creature anatomy naming and outer-wall needle cleanup (`tools/rig_anatomy.py`, `tools/mesh_clean.py`, `T112`)**: Resolves curved midline tails and sacral hubs in quadruped/winged-beast skeletons (`tail_*` and `hind_leg_*` instead of `pelvis_limb_0` / `tail_b*`), and adds a pure-Python GLB pruner removing floating micro-debris and canonical-axis outer-wall needles (default `--max-vert-frac 0.04`, `--min-dominant-area-frac 0.90`).
- **Suite counts**: Updated `T34` count pins to 1463 total / 1406 hermetic tests across front-door surfaces.

## [0.10.0] - 2026-12-19

### Added
- **Local MIT UniRig driver (`tools/unirig_local.py`, `T109`)**: Windows-safe local wrapper around MIT `VAST-AI/UniRig` with `bpy`-first DLL guard, `flash_attention_2` to `sdpa` fallback, scoped checkpoint allowlist, static bootstrap script, `--require-same-shape`, and `OCIO` strip ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24)).
- **Rig anatomy classification and renaming (`tools/rig_anatomy.py`, `T106`)**: Classifies `bone_0..bone_N` glTF 2.0 skeletons (`biped`, `quadruped`, `winged_beast`, `multi_limb`) and renames joints into `mixamo` or `armature` conventions without altering `BIN` bytes ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24)).
- **Dorsal wing bone and weight grafter (`tools/wing_rig_append.py`, `T110`)**: Pure-Python bilateral dorsal wing chain grafter (`wing_l_0..N`, `wing_r_0..N`) with C1 smoothstep weight blending ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24)).
- **Base-pose bridge-risk check and prop mount (`tools/base_pose_check.py`, `tools/prop_mount.py`, `T108`)**: X-slice hip/axilla gap diagnostics distinguishing `HIP_AND_AXILLA_BRIDGE_RISK`, `AXILLA_BRIDGE_RISK`, and `OPEN_T_OR_WIDE`, plus palm-socket prop mounting with negative-coordinate argv normalization ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24)).
- **Pre-handoff GLB gate (`tools/charter_preflight.py`, `T111`)**: Pure-Python glTF 2.0 gate checking geometry finiteness, scale bounds and `.prop.json` sidecars, optional `TEXCOORD_0` UVs, skinning/weight row sums (including normalized integer weights), generic `bone_N` refusal, and archetype anatomy/axilla clearance across `biped_cloth`, `biped_armored`, `quadruped`, `winged_beast`, and `prop` ([#25](https://github.com/mcp-tool-shop-org/facet/pull/25)).
- **Opt-in shoulder deformation and cross-view face seam flags (`tools/pose_rig.py`, `tools/project_twins.py`, `T106`, `T107`)**: Added `--rotate`, `--dqs`, `--clavicle-split`, `--knn-smooth` (with pure-NumPy 3D cell-list fallback), and `--keep-rig` to `pose_rig.py`; added `--harmonize-views`, `--harmonize-anchor`, `--seam-level surface3d`, `--seam-sigma-3d`, `--head-front-bias`, `--head-blend`, and `--blend-power` to `project_twins.py` (registered under `_per_invocation` in `profiles/*.json`, leaving default output unchanged) ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24)).

### Changed
- **Active-frontier BFS `--island-bounded` dilation (`tools/texpass_finalize.py`)**: Replaced repeated full-image flood passes with an active-frontier 4-neighbor BFS producing identical output (`max_diff == 0`) in ~21 s at 4096x4096 ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24)).
- **Release workflow CDN wait and `mcp_registry_only` dispatch (`.github/workflows/release.yml`)**: Polls PyPI and npm CDN visibility before `mcp-publisher` runs and adds `mcp_registry_only` dispatch input ([#23](https://github.com/mcp-tool-shop-org/facet/pull/23)).
- **Suite counts and docs**: Updated `T34` count pins to 1437 total / 1380 hermetic tests across front-door surfaces, `docs/index/facet.db`, `canon/BASE-FIGURE.md`, and `docs/known-defects.md` ([#24](https://github.com/mcp-tool-shop-org/facet/pull/24), [#25](https://github.com/mcp-tool-shop-org/facet/pull/25)).

## [0.9.0] - 2026-12-19

### Added
- **`open3d>=0.20.0` Python 3.11-3.14 unification + `facet-measure` console script**: Expanded `[measure-full]` from `python_version < '3.13'` to `open3d>=0.20.0; python_version < '3.15'` now that upstream Open3D publishes official `cp310-cp314` wheels on PyPI, unlocking all 8 `facet-measure` tools on Python 3.11-3.14, and added `facet-measure = "measure_mcp:main"` to `[project.scripts]` (`T59`, `T63`).
- **Per-field MCP JSON schema descriptions & complete 14-tool reference tables (`AUD-03`, `E19 Want 9`)**: Populated pure-ASCII `Field(description=...)` annotations across every parameter of all 6 `facet-mcp` tools and all 8 `facet-measure` tools (`tests/test_t103_mcp_field_descriptions.py`), and documented all 14 tools in `README.md` and the Starlight Handbook (`site/src/content/docs/handbook/reference.md`).
- **UV-island-bounded hole dilation (`DEF-01`) & per-island stroke seam levelling (`DEF-02`)**: Added `--island-bounded` to `tools/texpass_finalize.py` (restricting Phase 1 flood strictly within 4-connected valid UV islands without wrap-around before 16-step mip-gutter dilation) and opt-in `--seam-sigma <float>` to `tools/texpass_iter.py commit` (applying per-island regularized Gaussian Shepard boundary tonal-offset levelling strictly onto newly committed texels while keeping `0.000000` delta on already-styled texels) (`tests/test_t105_island_dilation_and_seam_levelling.py`).
- **OpenSSF Silver / OSPS Baseline-2 governance & Official MCP Registry manifest (`AUD-05`)**: Added `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), `GOVERNANCE.md` (3-role constitution, DCO sign-off policy, `bus_factor = 1` continuity disclosure, and 19-control OSPS Baseline-2 evidence map), `server.json` (`io.github.mcp-tool-shop-org/facet`) with OIDC `mcp-publisher` publication in `release.yml`, and a release-notes file check in `T27`.

### Fixed
- **Sandboxed `texpass_iter.py selftest` (`DEF-07`) & environment-gated active route paths (`AUD-04`)**: Isolated `selftest` inside a `tempfile.TemporaryDirectory()` copy so live `--state` trees remain 100% byte-identical, and moved hardcoded rig paths in `reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, and `texpass_loop.ps1` behind `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON`, and `$BLENDER` with fail-closed exit-4 `REFUSED` halts (`tests/test_t104_selftest_sandbox_and_env_paths.py`).
- **Governance & front-door documentation reconciliation (`AUD-01`, `AUD-02`, `AUD-07`)**: Reconciled `SHIP_GATE.md`, `SECURITY.md`, and `README.md` with committed `uv.lock` / `package-lock.json` manifests, `.github/dependabot.yml`, live 188-script / socket / path censuses, Node 24 CI runtime, and `@dogfood-lab/atlas@1.29.0`.

## [0.8.3] - 2026-12-08

### Security & CI
- Added OpenSSF Scorecard workflow (`scorecard.yml`), OpenSSF Best Practices passing badge, `CONTRIBUTING.md`, and Dependabot configuration ([#18](https://github.com/mcp-tool-shop-org/facet/pull/18), [#19](https://github.com/mcp-tool-shop-org/facet/pull/19), [#20](https://github.com/mcp-tool-shop-org/facet/pull/20)).
- Hardened supply chain with SHA-pinned GitHub Actions, frozen `uv.lock` and `package-lock.json` installs, keyless Cosign OIDC signing, build provenance attestations, and immutable draft-then-publish GitHub Releases ([#19](https://github.com/mcp-tool-shop-org/facet/pull/19)).
- Added Atheris fuzzing harness (`fuzz/fuzz_facet.py`) with regression corpus tests (`tests/test_fuzz_corpus.py`), `pip-audit` and `npm audit` CI checks, Atlas 1.28.0 pin, and CI `open3d` headless warning filter ([#17](https://github.com/mcp-tool-shop-org/facet/pull/17), [#19](https://github.com/mcp-tool-shop-org/facet/pull/19)).

## [0.8.2] — 2026-12-06

### Fixed
- Aligned `measure_mcp` and `record_mcp` `readOnlyHint` with behavior and declared explicit 4-hint `ToolAnnotations` across all MCP tools ([#14](https://github.com/mcp-tool-shop-org/facet/pull/14)).
- Added M8ven Live Score badge ([#13](https://github.com/mcp-tool-shop-org/facet/pull/13)), resolved `site/` dependency advisories ([#12](https://github.com/mcp-tool-shop-org/facet/pull/12)), pinned `pypa/gh-action-pypi-publish` to `v1.14.3` ([#10](https://github.com/mcp-tool-shop-org/facet/pull/10)), updated `devalue` >= 5.9.3, and adopted Atlas 1.26.0.

## [0.8.1] — 2026-09-22

**A figure gets a skeleton, a prop gets a size, and four measured instruments arrive to
say whether either one is true.** v0.8.0 closed on a painted subject. This release is
about what happens *after* paint: a character that has to be posed, and objects that have
to be held. Nothing here touches the texture route.

**The finding this release is built around is a negative one and it is still open.** A
second subject — a harbour guard for `ai-rpg-stage` — reconstructs cleanly and then fails
auto-rigging, and four candidate causes were ruled out by measurement rather than by
argument: untextured input, component count, mesh topology, and the pose itself. **The
discriminator is UNIDENTIFIED.** `canon/BASE-FIGURE.md` carries the table of what was
tried and declines to name a cause, because the one cause this repo did name — arm-to-torso
separation — was falsified inside the same hour by a true A-pose that failed at a *wider*
separation than a pose that passed.

### Added

- **The held-prop contact gate** — `tools/verify/prop_contact.py`. A prop that touches a
  figure at one vertex is not held. The gate reports a minimum point-to-surface distance
  **and a contact AREA**, because a count is a fraction of however many samples the prop
  happened to get. Defaults `--tol 0.002`, `--min-area 0.0005` units squared (about 16 cm
  squared on a 1.8 m figure), both flags rather than constants, and both set independently
  of the result they judge. The asset that prompted it had a minimum of 0.00072 and a
  contact patch of 97 points out of 624,510: it passed "touching" and was plainly not held.
- **The prop library size contract** — `tools/prop_scale.py` and `canon/PROP-LIBRARY.md`.
  Every reconstruction this route makes comes back normalised to **1.002 on its longest
  axis** — measured on four unrelated assets, to three decimals — so a prop mesh carries no
  true scale at all, and a heater shield loaded as-is is 1.8 m tall. A prop's real size is
  now declared once in millimetres, stored in a sidecar, and checked rather than trusted.
  Scene unit: **1.0 unit = 1.8 m**. The tool refuses an unscaled reconstruction wearing a
  prop's sidecar, which is the exact mistake the contract exists to prevent.
- **The rig readout** — `tools/verify/rig_report.py`. Reads a GLB container directly and
  reports what an auto-rigger returned: mesh identity against the submitted file, skeleton
  joints by name, and whether skinning is present. `--require-same-shape` compares vertex
  and face sets rather than counts, because an order-invariant question deserves an
  order-invariant check.
- **Posing by stated world direction** — `tools/pose_rig.py`. Aims named bones at directions
  written down in the call rather than at guessed Euler axes, and bakes the deformed mesh.
  Its measured ceiling is in the docs beside it: roughly 20 degrees of arm rotation stays
  clean and roughly 110 degrees shreds the shoulders.
- **`canon/BASE-FIGURE.md`** — base figures carry no props, arms to the side. The reason
  first written for this rule was wrong and the correction is kept in place beside it.
- **Canon clause 7 — five digits per hand.** It exists because clause 2 caused it: a
  six-fingered hand reached an accepted sheet past four gates that could not see hands.
  Hands are now an acceptance item at the Director's zoom.
- **29 tests** — T99 (film mode, 6 legs), T100 (contact gate, 5), T101 (rig readout, 12),
  T102 (prop size contract, 6). Each can-fail leg comes first in its file.

### Changed

- **`turn_render.py` films transparent by DEFAULT; `--opaque` is the escape.** The claim
  that an opaque render equals a transparent one composited over the background colour was
  tested and is **false**: the opaque background dithers over four values and the figure rim
  sits 4.34/255 away in linear space. T99 pins those numbers rather than the claim.
- **The environment law admits there are two interpreters.** `facet-env` (3.12.13) carries
  the CI pins; `trellis2-env` (3.10.11) carries the TRELLIS wheels. `.mcp.json` points both
  servers at `facet-env`.
- **Paths in the record are written portably** — `%USERPROFILE%` and `$HOME` rather than one
  machine's absolute paths.
- `canon/HELD-PROP.md` is scope-narrowed to what it actually governs.

### Fixed

- The hermetic test count was an arithmetic error, not a measurement. Four count surfaces
  that T34's own PINS table enumerates had been chased one CI cycle at a time instead of
  read off the table.
- T33's ANDON pin and T41's instrument census moved to the measured values:
  **45 SystemExit ANDONs across 21 files**, **105 diagnostics** and **12 verify** instruments.

### Superseded

- `tools/superseded/rigid_plate_weights.py` — rigid plate binding does not fix the shoulder
  tearing it was built for. All three repairs were measured and all three failed: rigid
  under 5% is indistinguishable from the original, rigid under 20% is worse, and eight
  smoothing passes still tear. Kept runnable, with the measurement, next to the code.

### What 0.8.1 does NOT assert

- That the rig question is answered. Four causes are eliminated; the discriminator is not
  known, and `canon/BASE-FIGURE.md` says so rather than picking the most plausible survivor.
- That the second subject is finished. Geometry, rig and props are measured; **the texture
  stage has not been run on it.**
- That a prop has been mounted. The contact gate exists and is tested on synthetic meshes
  with a known separation; no prop has been placed in a hand and accepted at the
  Director's eye.


## [0.8.0] — 2026-08-19

**A subject is built reference-first, and the brush takes its first stroke.** v0.7.0 made
the canon a database and put a fail-closed gate in front of the spend. This arc uses it:
A1 — "the archivist" — is the first subject whose canon was ratified **before a mesh
existed**, and the first to reach a committed brush stroke.

### Added

- **A1, the reference-first exemplar** (E57–E70). Canon ratified at **16/16 surfaces,
  10/10 profile hits**, from a reference carrying its own embedded recipe rather than from
  a clay concept. Mesh approved at the Director's eye; a venue that reproduced the reference
  **pixel-identically three times**; an accepted eight-view twin ring with a sha256 manifest.
  The bake was approved 2026-08-19 **on identity and the garment set — that is the whole
  scope of that approval**, and the record says so rather than letting a later reader widen it.
- **`scopes.strokes`, ratified** (E72). Eight stroke keys, each **reusing the already-ratified
  `scopes.views` entry at the same yaw** — a stroke camera at a yaw is the twin camera at that
  yaw, which is the mechanism that cleared the head crank, so no second visibility analysis was
  performed. Stroke order **derived** from a measured per-view brush canvas rather than
  inherited: W3's order assumes a two-pole asymmetry A1 does not have.
- **Stroke one, committed** (E72 Stage 1). One generation at `y+090_e+00`. The first-stroke
  invariance ANDON read **0.014 lv, largest hot component 0 px** outside the figure across
  472,318 px; `commit` wrote **3,585 texels**, holes **2,044,423 → 2,040,838**; the source
  atlas re-verified **byte-identical** to the approved bake's recorded hash. Both gates were run
  as separate calls with each exit code read individually, per the stroke-7 law.
- **`profiles/a1.json` populated from measurement** — `texpass_iter` / `texpass_brush` blocks
  and the `brush_prompts` / `palette` fixtures. The file's own note said those blocks stayed
  empty because the values "would be arriving by invention"; A1 has now been projected and
  baked, so they arrive by measurement, and the stale note was amended in the same change.

### Fixed

- **The suite had been red since E68 and two folds reported it green.** `--bg-withhold-scope`
  landed in `project_twins` without moving `test_t16_registry_sweep`'s pinned table — the
  tests-ride-the-commit law violated by the commits that added the flag. Classified
  `_per_invocation` in all four route profiles, with the sweep's own output as the evidence
  that the classification is right rather than convenient: **every profile returns to the exit
  code and undecided count it was already pinned at**, and only the flag total moves.

### Known defects — added, not fixed

- **Vertical peach banding across a painted face.** `project_twins` is winner-take-all, one
  camera per texel; the face is seen by the front view and two 45° quarters that **disagree on
  skin value by R 13.0 / G 13.9 / B 18.3**, so chart-ownership boundaries land as hard steps.
  **The brush cannot reach it** — `commit` writes holes only, styled texels are frozen. Two
  remedies named, neither taken.
- **`texpass_iter selftest` writes real texels into the state it gates.** The hard gate that
  protects a paid generation performs a real `commit()`, and left **9,489 texels permanently
  marked STYLED** in a shared state directory. Caught before the spend, disclosed before it
  could touch a number, and ruled: **`selftest` gets its own directory, and is not "fixed" by
  committing those texels.**

### Method

- **An ANDON that checks a source was NAMED is satisfied without the value ever ARRIVING.**
  `texpass_iter`'s emit gate refuses to guess a frame — but passing `--profile` silences it
  while supplying nothing, because the frame only arrives if that profile carries a block for
  *that tool*. The proxy fails **precisely when the guard is needed**. Recorded as law; the
  guard itself is deliberately **not** retuned.
- **Consult #23** (`docs/grok-consult-23-brief.md`). The outside channel found **two live
  specification defects in a spec a seat was executing**, one of them the advisor's own
  correction to the other. Its calibration chip held on all four parts — **twenty-three for
  twenty-three**. The round is recorded with the admission that the advisor had self-scored
  2/3 against this repo's own EXTERNAL_VERIFIER standard while never opening the external
  channel, which is that standard's own defect.


## [0.7.0] — 2026-08-17

**The gate closes fail-closed, a generation gets an identity, and a surface starts
becoming a set of faces.** v0.6.0 made the canon data and put a gate in front of the
spend. This release closes the three holes still in it: the gate was optional, a
generation could not be replayed, and a canon surface was still only a word.

### Added

- **Fail-closed at every authoring site** (t94). A tool that authors a spend and is given
  no canon **refuses**, and `--outdir` is never created. The v0.6.0 shape was
  `if args.canon:` — omit the flag and the gate did not run, silently, which the shipped
  `texpass_loop.ps1` driver did. The escape is **census-backed**:
  `--no-canon --subject GALLEON` proceeds and announces itself; `--no-canon --subject W3`
  is **refused**, because W3 has surfaces. Wired at `restylize_views`, `texpass_brush`,
  `brush_cloud_step` and `e12_pair_cloud_step`. `ig2mv_licensefree` and
  `e37_fire_repaints` were refused with reasons rather than wired.
- **The router reads both directions** (t92). A phrase naming something the canon does not
  contain is now refused, not just a missing one — and there was one in the live default,
  `gold necklace`, already measured as misnaming the gold belt medallion. Schema 2 declares
  the legal non-surface clauses; schema 1 files stay one-directional by design.
- **`tools/canon_worksheet.py`** (t93) — kind templates so a hole is a row, IDENTITY to
  inventory, joints as pairs to confirm, per-view scope slots, spatial bind, and the density
  readout that prints all three numbers (24 prompt surfaces / 25 required checks / 19 unique
  elements). **Structurally incapable of filling an occupant**, and tested for it.
- **`tools/gen_record.py`** (t96) — extends the existing sidecar rather than replacing it.
  Immutable `recipe_id` (NFC + CRLF→LF before hashing), movable `alias` outside the hash,
  declared producer, and the canon the gate allowed. Unreachable fields are recorded
  **absent with a reason** and validation refuses a string in those slots.
- **`tools/canon_bind.py`** (t97) — surface id to face set. 27 rows, every one empty,
  **0.00% of the figure bound**; `blade` and `grip` reach `proposal` with their boxes as
  seeds. `skirt` stays unmatched rather than silently mapped to `kilt`.

Suite **1319 → 1338** (1284 hermetic).

### Measured, and closed as negative

- **The target-view compositor does not fix the flat class** — it already existed and was
  already the default, and it *raises* the count at the named target (38 → 40) and sharply
  at two others (23 → 64, 36 → 110). Shape is ownership, colour is not.
- **Co-location survives from-scratch specification** — the gold forearm plate is absent
  from the sixteen-element arm, and the compound form had already been tried and split.
- **Element count cannot be separated from element identity** on the plates already paid
  for, structurally rather than statistically. One-sided bound: over 10 → 17 elements,
  count removed nothing present at 10.
- **No honest wrong-material check exists today.** The nearest detector fires at 39.90% on
  a pauldron that is correctly gold, above five of the seven regions the Director named.

### Corrected in place

- The front page claimed a target-view compositor was *"the scoped repair and costs
  nothing."* It goes the wrong way; corrected with the measurement beside it.
- **The asset accepted at Gate 1 and the asset later called far from perfect are the same
  file.** A seat assembling a labelled accept/reject set found both classes collapsing onto
  one tree and halted. Acceptance is a ruling at a date; defects are per-surface.
- A `DIRECTOR-VERIFIED` label on a set of region boxes is unsupported at source.
- Two advisor gate defects: a direction pair (fire-here / silent-there) that a worthless
  boundary detector passes — the fix is a **margin**, `min(named) - max(control) >=
  min_margin` — and a per-view direction count over a fixed image-space box where three of
  eight rows could not move.

### Known

The canon binds **0.00%** of the figure. Until a surface is a set of faces, *is this region
the wrong material* is not computable. Filling the face sets and scope lists is a human
walk; the worksheet only makes it cheap.

- **`canon_gate` is the router** (t92). Schema 2 adds `legal_clauses` and
  `scopes`. Cover is both directions; unlicensed residue refuses. Resolve is
  subject id over the census + `canon/`. `brush_cloud_step graph` now stands
  the gate before the workflow JSON exists. Worksheet is not this change-set.

## [0.6.0] — 2026-08-17

**The canon becomes data, and the gate stands in front of the money.** The identity
specification named seventeen elements; the workflow that generated the twins named
sixteen; the profile default a fresh run would use named six. Nothing connected them, so
four arcs spent themselves repairing composition downstream of paint that was wrong at
the source. The canon is now a surface-keyed database and `canon_gate` runs **inside**
`restylize_views` and `texpass_brush`, before the output directory exists.

### Added

- **`tools/canon_gate.py`** (t87, t91) — coverage, occupancy, the author-time prompt
  check, the cross-subject census, and a sidecar verifier. **SURFACE is the row**: an
  element list cannot show what is missing, and a nullable occupant makes a hole a row.
  Joints are first-class between two surfaces, because the missing specification at every
  failed region was the cut and never a fifth garment. Sleeveless is a bare occupant plus
  a forbidden word. Verification writes a sidecar so the canon cannot certify itself.
- **`canon/w3.surfaces.json`**, **`canon/longsword.surfaces.json`** — W3 at
  **24/24 occupancy, 24/24 ratified** by the Director on 2026-08-17.
- **`tools/evidence.py`** (t90) — the diagnostic layer. Seven arcs had each written their
  own sheet builder and three seats wrote a `surfid` decode in a single session. It also
  caught the eighth wrong classifier before it shipped: the atlas four-way is exhaustive
  over *valid*, `unmapped` lives *outside* valid, and treating `~valid` as unmapped is the
  packer gutter — millions of texels, not the 374 that were being looked for.
- **`tools/flat_trace.py`** (t89), **`tools/region_disagreement.py`** (t85),
  **`tools/boundary_repair.py`** (t86), **`tools/unmapped_readout.py`** (t88).

Suite **1182 → 1266** (1212 hermetic).

### Measured, and closed as negative

- **The flat coloured patches are not a fill artifact.** Orphan fill measures *below* its
  own base rate at them (0.27x), and the identical defect is present in a render built
  from an atlas that predates the repair blamed for it.
- **There is no geometry to snap a material boundary to** — one PBR material, 13,715 atlas
  islands against sixteen named materials, a palette blind to gold-against-leather. 354
  texels of 2.4 million.
- **The magenta is cosmetic** — 0.22% of the figure; a 46x atlas-side cut moved the
  on-screen count by six pixels.
- **The flats trace to a plate nobody had checked.** The render view's twin is clean; a
  different view owns 97 of 115 defect pixels at facing 0.68 against 0.60. The patch is a
  scatter artifact and the colour is a real cross-view disagreement on an already-named
  surface — so a twin regeneration is **not** justified by "the defect is in the twins".

### Corrected in place

- **Two of three Blender citations in CLAUDE.md were wrong**, resolved one call each at
  `/api/v1/`: #162226 is open rather than merged, and #119393 is a single defect rather
  than a catalogue. Load-bearing, because the merged fix cannot reach a UV in a gutter.
- **"The generation prompt names six elements"** welded two files into one false sentence.
  The workflow that made the twins named **sixteen of seventeen**; the six is the profile
  default, which is left broken on purpose as the specimen.
- **Four readings of the reference by the advisor were wrong** and the Director caught
  each: bare hands, asymmetric armour, a knee-plate fur trim, and N11 as mis-specified.
  All four came from treating a straight-on projection as a description while the back
  reference sat unopened. **Amendment 15 is undisturbed.**

### Known

The gate checks that the subject prompt contains the ratified canon phrases. It does not
check paraphrases, per-view stems, unratified drafts, subjects with no surfaces file, or
whether a named material landed on the right surface. Four subjects have an IDENTITY.md
and no surfaces JSON; those are left undone rather than generated without walking the
reference.

## [0.5.0] — 2026-08-16

**The plates compose, and the projector question closes.** One session ran five arcs
([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)),
two dispatched executor seats and three runner seats, and six build rounds through an
outside channel whose nominated calibration claims held **ten for ten** — every one
verified here by running it before anything trusted it. The rebuilt-atlas renders
cleared the Director's acceptance bar for the first time on this route — twice, across
two arcs — beside a shipped atlas whose route had been destroying paint the eight plates
agree on.

### Added

- **The S3 chain, seven tools** — `emit_view_aovs.py` (per-view G-buffers of the
  shipped state, anchored by pixel-exact reproduction of the recorded silhouettes,
  16/16 cameras at 0 px), `s3_composite.py` (the existence-proof compositor:
  view-dependent and view-independent stills, disagreement diagnostics, a flow hook),
  `flow_estimate.py` (dense LK with sparse per-component confidence and the aperture
  problem handled rather than hallucinated), `s3_run.py` (the bundle runner, flow A/B
  built in), `s3_sheet.py` + regions (native-pixel acceptance sheets with provenance
  as a panel), `atlas_from_aovs.py` (texel-driven atlas rebuild, owner/blend ×
  flow off/on), `twin_mesh_warp.py` (the per-tile correspondence instrument, validated
  on constructed truth before any real measurement). Tests t77–t84; the suite grew
  **1098 → 1182** (1135 hermetic) with the thirteen T34 count surfaces moved in the
  same commits.
- **The warp is measured** ([E45 report](docs/experiments/E45-warp-and-aov-report.md)):
  interior tile offsets exceed silhouette offsets on **8 of 8 views** (medians
  3.46–11.12 px vs 1.16–3.00), wrong-pairing controls separate 12.5×, and the twin
  ring is **eight flat cameras** — the el-55 pair are brush cameras, and no twin
  exists at elevation.
- **Flow-corrected compositing reduces cross-view disagreement on 18 of 18 measured
  rows** ([E46 report](docs/experiments/E46-s3-run-report.md)) — directionally
  uniform, magnitude a trim (1.4–3.2 px median at 16–27% coverage), the lever was the
  projection policy itself.

### Changed

- **`callieri_border.py` 1.0.0 → 1.0.1** — the inf−inf RuntimeWarnings at :209/:214
  silenced by masked subtraction, proven byte-identical across all four public
  surfaces on an inf-background fixture **and** a real frame, with the warning
  provocation demonstrated against the old form and the T76 pin untouched (t84).
- **`docs/index/conventions.json` `paid_for_by`** marched E4[0-4] → E4[0-9] as five
  arcs landed — the t24 andon fired three times in one day, each firing a designed
  leg doing its job, and the standing order it earned is written into the record: the
  arc bound and the instrument census re-run are the **last** corpus-touching steps
  of every fold.

### Known, named, and staged

- The fill-pass **polygon class** (the Director's one open ruling on the
  accepted-grade sheets), **never-seen surface** (4.65–5.57% of valid texels,
  needs a policy), and the **canon build-out** he named as the crux — all carried
  with their evidence in the [E49 dispatch record](docs/experiments/E49-finish-and-cap-kickoff.md)
  and on the front page.

## [0.4.0] — 2026-08-09

**The measurement server ships.** Four releases put a record index in the wheel and left
the eight measurement tools behind — invisible because this repo *is* the checkout, so the
tool worked where it was built and had never been anywhere else. `pip install
facet-mcp[measure]` now runs a measurement from a clean venv, and the four tools that need
a dependency PyPI cannot deliver refuse with the reason instead of looking broken. Three
arcs close with it: [E29](docs/experiments/E29-ruling.md) (the clay hop measured, both
paths kept at the Director's ruling), [E30](docs/experiments/E30-ruling.md) (the polish
arc's anchors, and the halt that caught a route tool changed under an accepted asset), and
[E31](docs/experiments/E31-ruling.md) (this).

### Added

- **T34 gained a fourth leg, pinning the EXPERIMENT count**
  ([E28](docs/experiments/E28-instrument-census-kickoff.md) task 0). Legs 0–3 pin the
  test count; this one pins a second live-moving quantity on the same front door,
  against the status table in `docs/experiments/README.md` rather than a constant. It
  fired on **two real stale sites** on the tree it was written against —
  `site/src/site-config.ts` read *"Twenty"* and `docs/advisor-kickoff.md` read *27*,
  against a status table holding **28 rows** — which is the E26 gate-2 can-fail proof
  discharged on a live tree rather than a synthetic one. Its notation boundary is
  declared and itself under a test: digits and English cardinals 0–99 are read, other
  languages' number words are **declined rather than mis-read**, and the seven generated
  translations are outside it for the reason leg 3 already carries.

- **`tools/instrument_census.py` — the census of `tools/diagnostics/`, measured rather
  than curated** ([E28](docs/experiments/E28-instrument-census-kickoff.md) task 1, at the
  Director's ruling on [the spec](docs/specs/measurement-mcp-spec.md)'s open question 1).
  Six mechanical axes plus one labelled judgment over all **99** files — the spec estimated
  its own denominator at "~80". Outputs `docs/instrument-census.md` and
  `docs/instrument-census.json` so the next arc diffs rather than re-reads; the population
  is under a test (T41). **The headline measurement: 93 of 99 carry a flag surface and only
  6 have a `__main__` guard** — the directory's house style is a straight-line module-level
  script, which is why axis F declines to probe 88 of them rather than executing arc
  scripts against recorded trees. Axis G is a **proposal**, not a boundary: that is the
  advisor's to rule and the Director's to adjust.

  ⚑ **Axis D excludes the documents that describe the census, and a fired gate is why.**
  The census's own output tabulates all 99 filenames and its report names the files it
  found, so both sit inside the corpus the axis reads — leaving them in makes every file
  "cited" (**76 → 99**). `test_t41_axis_d_is_idempotent_across_runs` fired on a closing
  suite run and caught it; the headline is unmoved at 76 and the contaminated read rides
  beside it as `cited_raw`. **Four self-references were found in one arc, three of them by
  a check that fired rather than by reading.**

- **The measurement server serves all eight of the spec's tools**
  ([E28](docs/experiments/E28-instrument-census-kickoff.md) tasks 2a/2b/2c, after the
  census halt was ruled). The `e14_topology` tie crash is repaired under a discharged
  proof — a guard dead on every input the old code returned on, shown identical by a
  10,000-triple randomized sweep, a two-way-tie sweep, tool-conformance runs, and a
  byte-level comparison of both trees on all seventeen recorded subjects (stdout and JSON
  byte-identical, seventeen of seventeen). Three wraps land with anchors reproducing
  recorded digits at the served surface — E14's longsword topology, E12's dragon curve and
  its off-surface row — and the eighth tool, `anchor_compare`, is **compare-only by
  Ruling 10's honesty decomposition**: the tool compares, the caller replays. Its fixture
  is the pair this repo owed itself twice — a pixel-identical, byte-different PNG pair —
  and the false-halt class that produced two live halts now separates in one payload.
  `facet-measure` 0.1.0 → 0.3.0 across the two surface moves; `NOT_WRAPPED` has no live
  site.

- **⚑ THE MEASUREMENT SERVER SHIPS.** `pip install facet-mcp[measure]` now installs
  `facet-measure` and the instruments it invokes, and runs a measurement from a clean venv
  with no checkout anywhere near it ([E31](docs/experiments/E31-ruling.md) Ruling 6, at the
  Director's word). Verified the way [E24](docs/experiments/E24-ruling.md) taught — by
  running a **verb**, never `--help`: `mesh_stats` on a control mesh returns 786,432 faces
  with a full identity envelope whose instrument sha256 matches the one this rig produces.

  **Two extras.** `[measure]` is the tier that resolves on **every** Python this package
  claims — `mesh_stats`, `mesh_topology`, `measure_report`, `anchor_check`, which includes
  **both anchor tools**. `[measure-full]` adds the four geometry instruments, and what it
  delivers depends on the interpreter: **all eight on 3.11/3.12**, four on 3.13, because
  `open3d` 0.19.0 is the latest *release* and publishes cp38–cp312 wheels with **no
  sdist**. The requirement carries **`python_version < "3.13"`** so the install succeeds
  there without it and the four refuse with exit 4, rather than the whole install dying on
  a resolver error.

  ⚑ **Corrected before release, at the Director's question.** The first cut of this shipped
  **no** full extra at all, on the reading that one *"cannot be declared"*. That conflated
  two things: the only open3d that exists **for 3.13** is a direct-URL devel wheel and
  genuinely cannot be declared — but open3d itself is an ordinary PyPI package on
  cp38–cp312, and E31 measured the full tier at **0 of 8 failing** on py3.12. What fails on
  3.13 is *resolution*, not *declaration*. **All eight on 3.13 is one documented command**,
  because Open3D publishes current cp313 wheels on a rolling devel channel and a direct URL
  is legal on a command line — see the README. *This route's own open3d-dependent numbers
  were measured against that devel build.*

  ⚠ **`facet-measure`'s version stays independent of this package's.** It versions a
  payload surface, not a distribution; the two numbers coinciding at 0.4.0 is a
  coincidence and they are not locked.

- **The polish arc's entry gates** ([E30](docs/experiments/E30-ruling.md)) — eight per-profile
  anchors as permanent tests (T50–T57), three at the **byte** tier and the rest at the value
  tier, no sha256 literal in any of them. ⛔ **The halt is the most valuable thing the arc
  produced:** W3's projection no longer reproduces — styled **1,718,750** against a recorded
  **1,653,659** — because `project_twins`' erosion was rebuilt. *A route tool changed under
  an accepted asset and nothing noticed until an anchor was built for it*, which is exactly
  the condition the Director's clause exists to detect, found on its first outing.

- **The clay hop measured against the concept it came from** ([E29](docs/experiments/E29-ruling.md)).
  One arm, one variable: the clay mesh returns **9 shells against 82** and **1,461
  non-manifold edges against 4,201** — 73× and 152× a run-noise floor the arc had to measure
  first. ⚖ **The Director ruled both paths KEPT**: *"they both are great… keep them both as
  options."* Stage 0 is a per-subject choice, not a replacement.

- **A reconstruction noise floor, which nothing in this record had** (E29 Ruling 5). Three
  runs of one input at one seed are **bit-identical through `pipe.run()`, hole-filling and
  remeshing** and diverge inside decimation: faces **±0.27%**, shells **±1**, non-manifold
  edges **±18**. Every prior single-run mesh comparison here therefore carries an
  *unmeasured* floor — which overturns nothing, and does mean re-litigating one requires
  measuring its floor rather than asserting it was small.

### Changed

- **The hollow finding's reach is NARROWED, and the character class is ruled UNMEASURED**
  ([E29](docs/experiments/E29-ruling.md) Ruling 4). [E14 Ruling 3](docs/experiments/E14-ruling.md)
  reads *"every reconstruction this route has made is a hollow double-walled shell"*; read
  verbatim, its evidence base is three longswords, a dragon and a galleon — **prop, beast and
  vehicle, no character** — and the character is this route's founding class. `mesh_topology`'s
  nested-wall leg **declines to compute** on all five character meshes tested, including two
  recorded ones. ⚠ **That is not a finding that characters are solid**: an inner wall shredded
  into sub-1% pieces produces the same signature while still being hollow. The finding stands
  unchanged for the classes it was measured on; E14's closed text is untouched and the
  narrowing lands in `CLAUDE.md`, where the standing constraint lives. Every consumer-facing
  clause is unaffected — a volumetric predicate still meets a shell.

- **A recorded inference about which attention backend ran is corrected in place**
  (E29 Ruling 3). [E04's Gate 0 report](docs/experiments/E04-gate0-report.md) concluded
  *"what ran is what the log says"* from a `[SPARSE] … Attention backend: flash_attn` line,
  and E12 carried it forward. Measured: that banner printed on **all six runs of a session in
  which `flash_attn` is not installed, cannot be imported, and which ran to completion.** It
  is a **declared preference emitted at import, not a record of execution.** Kept with its
  correction beside it rather than deleted. And `ATTN_BACKEND=sdpa` **alone** reconstructs —
  `SPARSE_ATTN_BACKEND` is inert on this route while riding in every recorded invocation.

### Fixed

- **The experiment count on two public surfaces**, corrected in place with the
  measurement that overturned it — **28 status-table rows**, agreeing with what
  `record_health` reports. Third instance of this drift in 24 hours, second inside a fix —
  [E27's ruling](docs/experiments/E27-ruling.md) corrected the front door to
  *"twenty-six"* and undercounted by one while doing it.

- **`pip install facet-mcp` gave a record server and NO measurement server, and nothing
  had ever noticed** ([E31](docs/experiments/E31-ruling.md), Rulings 1–6). The wheel held
  **two `.py` files**; the eight served tools invoke instruments as *subprocesses*, so an
  install had nothing to invoke. Six tiers were measured, each an actual wheel in its own
  clean venv with every tool called through the server's own dispatch: today's wheel
  **8 of 8 failing**, and with the instruments and the light dependency tier, **0 of 8**.
  The wheel goes **58,401 B / 2 entries → 509,413 B / 118**. Invisible for four releases
  because this repo *is* the checkout — the tool worked where it was built and had never
  been anywhere else.

- **`measure_mcp`'s resolver, which was [E24](docs/experiments/E24-ruling.md)'s defect
  verbatim in a file written after E24 fixed it elsewhere** — `REPO = dirname(HERE)`,
  which in a wheel resolves to `<venv>/Lib`. The repair is the distinction E24 never drew:
  **`REPO` answers *where is the corpus*** (the two-marker property test, returning `None`
  rather than guessing) and **`tool_path` answers *where is the instrument*** (resolved
  beside the module — one expression correct in a checkout and an install, because record
  markers key on a corpus that cannot ship while instruments are code that does). The
  identity envelope now hashes through `tool_path` too: two path expressions for one file
  is how a payload comes to certify an instrument that did not run.

- **A missing dependency reported as a runtime failure**, which made a four-of-eight
  install look like a broken tool. `MISSING_DEPENDENCY` is now **exit 4 REFUSED** — the
  environment failing to answer is the tool working and telling you not to proceed — and
  the refusal names the instrument, the module and what to install. Every part of that
  sentence was already at the call site and nothing composed it.

- **The measurement server was reachable by no session at all.** `.mcp.json` declared one
  server; `tools/measure_mcp.py` was in neither it nor the workspace config
  ([E29](docs/experiments/E29-ruling.md) Ruling 7). Registered **with a test** rather than
  a line: T58 starts the declared arguments as a subprocess, speaks stdio, and asserts the
  payload's instrument sha256 equals the file on disk.

## [0.3.1] — 2026-08-09

**The install that could not find the record.** Every released version through v0.3.0
shipped a wheel whose `facet-index` and `facet-mcp` could not locate the corpus they
exist to serve. The patch is that fix, plus the arc that closed the deletable-gate
class and the arc that put the front door's own counts under a test.

### Fixed

- **`pip install facet-mcp` resolves the record's root by TESTING FOR IT**
  ([E24](docs/experiments/E24-ruling.md)). The wheel installs `facet_index` as a
  top-level module, so up to and including v0.3.0 the root was resolved against
  `<venv>/Lib` — which holds neither corpus nor index — and `build`, `claims`, and `q`
  without `--db` all failed. The root is now found by testing candidates for the
  record's own markers; from inside a checkout both commands find it, and from anywhere
  else they exit **`4` REFUSED**, naming both directories tried and both markers looked
  for. Measured on a wheel built from `main` into a clean venv.

  **How four green releases shipped it:** every check exercised `--help`, which needs no
  record. `release.yml`'s wheel step said *verify the wheel runs from a clean venv* and
  ran the one surface that could not fail. It now runs a **verb**.

- **`$FACET_INDEX_DB` is read by both commands**, and it selects which *index* — never
  which *corpus*.

- **CI was skipping the artifacts tier rather than running it** ([E24 Ruling 3](docs/experiments/E24-ruling.md)) —
  the defect's own shape, in the tier that would have caught it.

### Changed

- **The deletable-gate class closes.** [E25](docs/experiments/E25-ruling.md) converted
  the last **133** ANDON sites across **43** files — the measurement instruments — from
  `assert` to `raise`, after [E22](docs/experiments/E22-gates-report.md)'s 88 and
  [E23](docs/experiments/E23-route-gates-report.md)'s 57 in v0.3.0. **278 converted in
  total.** Exactly **one** bare ANDON `assert` remains anywhere under `tools/`:
  `superseded/texpass_thin_mask.py`, which is permanently out of scope because those
  tools are kept so anyone can run them and watch them fail the same way.

  These 133 are **not** in the published wheel — it ships `facet_index` and
  `record_mcp` only — so this is an internal change, and the patch bump is not
  concealing a published behaviour change.

- **28 ANDONs that already `raise SystemExit`** across 12 files are unchanged and
  pinned. `SystemExit` is not deletable by `-O`, so none of them carried the defect,
  and normalising a type nobody ruled is not a pure move.

### Added

- **The front door's counts are under a test** ([E26](docs/experiments/E26-ruling.md)).
  `T34` collects both tiers live and fails CI on any watched surface stating a stale
  one. It caught a real drift on its first run that no coordination rule had seen. The
  matcher is **phrase-shaped, not proximity-shaped** — a ±90-character window returned
  45 hits of which six were not test counts at all — and the translations are covered by
  a digits leg instead, a declared boundary rather than an oversight.

- **`T28`, `T31`, `T33`, `T34`.** The remaining-gate count and the surviving
  `superseded/` site are pinned **by name**, so a future sweep cannot tidy either away
  without editing the test on purpose.

  *No suite total is quoted here on purpose.* It is a live-moving number, and a released
  CHANGELOG entry is one of the two regions `T34` deliberately does not sweep — so a
  total written here would be the one kind of count nothing can catch when it goes stale.
  `pytest --collect-only` at the tag is the answer, and it is step 1 of the release
  sequence for exactly this reason.

## [0.3.0] — 2026-08-08

**The gates stop being deletable.** Two arcs, one theme: `assert` is a statement the
interpreter is licensed to remove, and this repo had been using it for checks that decide
whether an irreversible step proceeds. **145 of them now `raise`** — [E22](docs/experiments/E22-gates-report.md)'s
88 in the write-head, the index and the published server, and [E23](docs/experiments/E23-route-gates-report.md)'s
57 in the route tools that produced four accepted assets. A minor bump because a
published command's exit surface changes: a fired gate and a failing `verify` leg both
leave as **`4 = REFUSED`**.

**A gate is never a bare `assert`.** [E22](docs/experiments/E22-gates-report.md)
converted the **88 ruled ANDON gate sites** in five write-path tools plus the two
published console scripts from `assert` to `raise AssertionError`, because `assert`
is a statement the interpreter is licensed to delete: `python -O` and
`PYTHONOPTIMIZE=1` removed them silently and execution continued past them. Measured
before the repair, on the pinned interpreter: the gate never spoke, the write
proceeded, the process exited `0`. That is strictly worse than the shell chain
[E08 Amendment 32] was written for — the chain at least let the ANDON print.

Every conversion is a **pure move**, and that is proved rather than asserted: the AST
of each of the seven files is identical to the negation rule applied to the same file
at the prior commit, over the whole module, and their comment tokens are unchanged.
The three named anchors reproduce — T7's byte-identical atlas replay (its sidecar json
too), the twin-projection anchor, and T26's three fired ANDONs. **No conversion was
reverted.**

**Exit code `4 = REFUSED` lands**, carrying [E21 Ruling 4]: a failing `verify` leg and
a fired ANDON both leave it, off the `1` they shared with a mistyped flag. `verify`'s
value is also the certificate's `verify_exit_code`, and `record_mcp.parse_verify` keys
on `rc != 0` rather than `rc == 1` — verified before the value moved — so the health
state machine is indifferent to which non-zero it is. The test fixture that carried
this as a hardcoded `1` now reads the tool's own constant.

**T30 rides the commit** — 27 cases, 14 functions — asserting that each converted gate
refuses under a normal interpreter **and** under `-O` **and** under
`PYTHONOPTIMIZE=1`, that the write-path gates leave nothing behind when they fire, and
that the `-O` legs are not vacuous (proved on a throwaway script, never on a facet
gate). **No test asserts that `PYTHONOPTIMIZE=1` disables a gate**; that would anchor
the defect. Suite 248 → 275.

**What this does NOT do, measured and reported rather than implied:** E22 converted
the 88 sites its scope ruled. A census taken at the same time found **278 of the 294
asserts in `tools/` carry the ANDON token**, not the 87 the dispatch inherited — so
**191 ANDON-carrying gates across 56 files are still bare asserts**, and **175 of them
sit before a write in their own scope**. Those are a finding for the advisor, not a
scope extension taken by an executor.

*⚑ This line read "192 … outside the five named tools" and was corrected at
[E22 Ruling 4](docs/experiments/E22-ruling.md). 192 counts `facet_index.py:343`, which
was in scope and was converted; the count of gates that are **still asserts** is 191
across 56 files (278 − 87). The slip is the same shape as the one this arc caught in
its own dispatch — a subtotal read as a total — and it landed in the number that scopes
the next arc.*

*⚑ **The 191 is now 134**, by [E23](docs/experiments/E23-route-gates-report.md) below.
E22's statement was accurate when written and is left standing.*

**The route's 57 gates follow, on twelve files no test had ever executed.**
[E23](docs/experiments/E23-route-gates-report.md) converted the **57 ANDON gate sites
in the twelve `tools/` top-level scripts** that produced the four accepted assets —
[E22 Ruling 4](docs/experiments/E22-ruling.md)'s route split — leaving **134** ANDON
asserts elsewhere (132 in `diagnostics/`, 1 in `verify/`, and `superseded/`'s one,
which is **never** converted because those tools are kept so they fail the same way).
The enumeration was re-measured before the work rather than inherited, and every
per-file cell of the dispatch's table reproduced.

**Pure move again, and this time the AST proof carried the whole load.** E22 had T7's
byte-identity replay and T26's fired ANDONs underneath it; **zero of these twelve files
were reached by any test**, so the only verifier was whole-file AST equality against
the negation rule applied at the prior commit — **12 of 12 identical, 0 comment tokens
changed, 57/57 per-site, no file reverted.**

**T31 rides the commit — 95 cases, 8 functions.** All twelve still compile; the ten
non-Blender tools reach argparse and write nothing under a normal interpreter, `-O` and
`PYTHONOPTIMIZE=1`; no ANDON gate in the twelve is an `assert`, by AST, with a can-fail
leg; and the **sixteen gates reachable on synthetic input refuse in all three modes**,
each matched against its own message rather than on a bare non-zero exit. The two
Blender scripts (`bake_hero_prep`, `bake_hero_pack`, 19 sites) get compile and AST only
— they `import bpy`, and that reason is itself asserted rather than left as prose.
Suite 275 → 370.

**Reported, not acted on:** `brush_cloud_step:204` cannot fire — `:353` tests the same
precondition harder and stands in front of it on the only path that calls `preflight`,
measured across every block shape. `silhouette_masks` and `restylize_views` create
their empty output directory *before* their gate fires. `bake_hero_prep` already
carried one ANDON that raised, which reconciles E22 Ruling 5's repo-wide
`AssertionError 88` as 87 conversions plus that site. And three of the twelve carry
`SystemExit` ANDONs alongside `AssertionError` ones (`brush_cloud_step` 4,
`e13_harmonize` 3, `restylize_views` 3) — [E22 Ruling 5](docs/experiments/E22-ruling.md)
ruled those stay, so the collision is recorded and not resolved.

**CI now installs `opencv-python-headless`, and the reason is the arc's own premise.**
The first push went red: `tools/restylize_views.py` imports `cv2` at module level, CI's
pinned test install had never carried it, and **no test in this repo's history had ever
invoked one of these twelve tools** — so the gap could not surface until T31 existed.
Module-level imports were measured across all twelve before repairing (`cv2` is the only
real gap; `mathutils` belongs to the Blender pair nothing here runs), and `cv2` joins
`REQUIRED_CHILD_MODULES` so a missing module refuses loudly instead of producing the
partial-green misreading E17 Ruling 2 closed. **This is a test-install pin only —
`pyproject.toml` is untouched and the published package still depends on `mcp>=2.0.0`
alone.** [E23 Ruling 2](docs/experiments/E23-ruling.md) ratified repairing rather than
narrowing a test, and drew the boundary: a gate measuring the *result* halts, a gate
measuring the environment's ability to *run* the measurement may be repaired when the
repair adds capability rather than removing coverage.

## [0.2.0] — 2026-08-08

**The operator contract of the two installed commands.** A behaviour change to a
published CLI, so it takes a minor bump. Scope was ruled to what facet actually
installs — `facet-index` and `facet-mcp` — and no other tool in `tools/` is touched.
The full evidence is [E21](docs/experiments/E21-cli-contract-report.md).

### Changed

- **Exit codes now mean what `SHIP_GATE.md` says they mean.** Measured before the
  change, through a subprocess, on twenty rows across both commands: a user error
  exited **2** (argparse's convention) and a runtime error exited **1** (CPython's
  default for an uncaught traceback). **The surface was inverted at both ends, not
  one** — the gate line had named only the argparse half. Now: `0` ok, `1` user
  error, `2` runtime error.
- **`3` is declared and deliberately unused.** No verb of either command has a
  partial-completion path. `verify` reporting three passing legs and one failing one
  has *completed*, and reports a measured outcome. A code is not populated by
  inventing a path for it to describe.

### Added

- **No raw traceback reaches an operator without `--debug`.** An unexpected exception
  now leaves as a structured failure naming its cause and the next step; `--debug`
  restores the traceback and changes nothing else. Proven rather than asserted: same
  exit code with and without, and the artifact a `build` writes is byte-identical
  across the pair.
- **`--debug` is confined by test, not by intention.** E08 Amendment 32 rules that a
  gate carries no skip flag, so the new flag is checked against that: an AST walk
  pins that the identifier is read only in the two functions that decide what gets
  *printed* after a failure has already been decided, and a fired gate still refuses
  with `--debug` set. T21's closed flag allowlist — the guard that exists to make a
  new flag expensive — widened by exactly one, in writing, with the condition
  attached.
- **T29, 30 tests**, every code asserted through a subprocess (a console script's
  exit status is a property of a *process*; `main()` returning 2 is a different
  claim), and every code paired with a can-fail leg that must produce a *different*
  number.

### Unchanged, and unchanged on purpose

Two outcome classes keep the codes they had, because what they *deserve* is a
ruling and not an executor's pick: **a failing `verify` leg** (its return value is
also the `verify_exit_code` field of the schema-versioned certificate that
`record_health` serves — moving it moves a persisted artifact, not just a shell's
`$?`) and **a fired ANDON**. Both are reported for the advisor with their options and
consequences. `claims` stays `0` whatever it finds, which was already ruled at
E15 Ruling 9b.

### Not done, and named rather than quietly dropped

**Logging levels are not shipped.** The dispatch reserved the silent/normal/verbose
boundary for the advisor to rule *before* it ships, and the census that ruling needs
is now measured: of `verify`'s 35 print sites, **zero are progress chatter** — they
are separators, leg headers, measurements and verdicts — and `record_mcp` parses
`verify`'s stdout to build the certificate, so a quiet `verify` would break it. That
is not a philosophical objection to suppressing output; it is a live dependency.

## [0.1.1] — 2026-08-08

**Fixes a defect that only exists in the artifact a user receives.**

`0.1.0`'s binary told operators the wrong thing about their own machine. Inside a
PyInstaller onefile, `__file__` lives in a temp extraction directory, so the server
resolved its default index against that — printing
`db: %USERPROFILE%\...\Temp\docs/index/facet.db`, a path that cannot exist — and every
refusal hint said *"run `python tools/facet_index.py build`"*, a command with no
`tools/` directory to run it in and possibly no Python at all.

- **The index default now resolves against the working directory when frozen**, which
  is the honest default: an operator runs `facet` from inside the checkout whose
  record they want served. An explicit `--db` or `$FACET_INDEX_DB` still wins.
- **The refusal hint follows the runtime** — `facet-index build --db <path>` (or the
  env var) in a binary, the source command in a checkout. Every refusal in this repo
  names the next step; the next step has to be one the reader can actually take.

**How it was found, because that is the transferable part.** Not by CI, which was
green; not by the wheel test, which passed; not by the console scripts, which ran.
Every one of those exercises the *source checkout*, where `REPO` is the repo and the
advice is correct. It was found by installing the published package and reading what
it printed. **A green pipeline verifies the thing it built, not the thing a user
receives** — T28 now exercises the frozen branch directly rather than trusting that a
source-tree run implies a binary run.

Also corrected, twice, and the second correction is the useful one: `npx
@mcptoolshop/facet` was reported as broken on Windows, then explained away as registry
propagation. **Both were wrong.** `npx` works from any ordinary directory, on both
versions, exit 0.

It fails in exactly one place — **inside facet's own checkout** — because the repo root
now declares `"bin": {"facet": …}` for the wrapper it publishes. npm resolves the
command against the local project first, that project has no `node_modules`, and the
shell reports `'facet' is not recognized`. A self-reference artifact of testing a
published package from inside the repo that publishes it. No user encounters it.

**The diagnosis took three attempts because the comparison was invalid.** The runs that
worked were from a temp directory and the runs that failed were from the checkout — the
version changed *and* the working directory changed, and the result was read as
version-specific. This repo's own law, committed again: *"one variable" is a property of
the dependency graph, not of the parameter you edited.* The Director found it with a
one-word question after two confident wrong explanations.

**218 tests, 218 passing** — 210 hermetic + 8 artifacts, counted at this commit. The
five new ones are T28, and they exercise the frozen branch directly rather than
inferring it from a source-tree run. *(The v0.1.0 entry below keeps 213/205 — that is
what that release actually shipped, and a blanket count update very nearly rewrote it.
A released version's record states what it was, not what came after.)*

## [0.1.0] — 2026-08-08

Cut at the close of the E19 treatment, at the Director's word. There is no manifest to
bump, so this version exists as a git tag and this heading and nothing else.

**Why 0.1.0 and not 1.0.0.** The Director set the number. It is the honest one: the
extraction gate is open, three testability seams are dispatched and untaken, and the
repo's own highest-value question (P5 — `fit_background` at frame-edge figures) has
never been looked at. A 1.0.0 would assert a stability this route has not earned yet.
What the four accepted assets earn is a *first* release, not a stable one.

### ⚑ Corrected 2026-08-08 at the v0.2.0 seat — these three entries were filed under `[Unreleased]`

They shipped here, in this release, and sat under `[Unreleased]` through **two tags**
before anyone read the section against the tag below it. **The measurement:**
`git show v0.1.0:CHANGELOG.md` puts the `[Unreleased]` heading at line 14 and
`[0.1.0]` at line 40 — so the block was already misfiled *at the moment the tag was
cut*, and this entry's own opening line says the release was "cut at the close of the
E19 treatment," which is exactly the work the block describes. Moved rather than
rewritten; nothing in the wording below is changed. They are restored here because a
released version states what it shipped, and this one was understating itself while a
front-door document told readers a live landing page was unreleased.

- **Presentation surface** (E19 treatment): a landing page, a six-page Starlight
  handbook rendered from the canonical `docs/handbook/`, the clay wordmark logo,
  `SECURITY.md` with a measured threat model, `SHIP_GATE.md`, `SCORECARD.md`, and
  this file.
- **A repo-knowledge entry** — thesis, architecture, conventions, environment traps,
  drift risks and three mapped relationships.
- **The README is a front door, not a changelog** (at the Director's word). It went
  from 867 lines to 208 by **relocating** — never deleting — the chronological arc
  narrative to [docs/arc-history.md](docs/arc-history.md), the durable findings and
  hard-won rules to [docs/findings.md](docs/findings.md), the tool status tables to
  [docs/tools.md](docs/tools.md), and the defect list to
  [docs/known-defects.md](docs/known-defects.md).

  **Nothing measured was lost, and that is audited rather than asserted:** every
  non-blank line of the old README was diffed against the union of its new homes.
  Three lines differ, and all three are the marketing tagline, deliberately rewritten.
  All six ⚠ annotations survive. Corrections stay in place beside the measurements
  that overturned them, exactly as before — they just live one click deeper.

### What v0.1.0 asserts

**Four accepted assets across four subject classes, at zero credits.**

- **W3, the character** — accepted 2026-08-04 at the Director's own zoom
  ([E08 Amendment 35](docs/experiments/E08-ruling-gate0.md)). Mix 68.8% reference /
  4.2% brush / 27.0% dilation against the rejected asset's 28.4 / 37.7 / 33.9.
- **The galleon** — accepted 2026-08-05 ([E04-ruling.md](docs/experiments/E04-ruling.md),
  29 rulings). The first non-character subject; every subject value drawn from
  `profiles/ship.json` and `canon/GALLEON-IDENTITY.md`.
- **The dragon** — accepted 2026-08-07 ([E12-ruling.md](docs/experiments/E12-ruling.md),
  Rulings 1–30). Designation to acceptance in three days; 87.49% of the surface a
  viewer can see is the accepted pair's own paint.
- **The longsword** — accepted 2026-08-08 ([E14-ruling.md](docs/experiments/E14-ruling.md),
  Rulings 1–35). The first portrait-framed subject; the drifted gem returned to
  garnet by arithmetic rather than regeneration.

**The record is instrumented.**

- `tools/facet_index.py` — SQLite+FTS5 over the whole record, verified on four legs
  (byte-identical determinism across interpreters, counts against independent greps,
  zero dangling pointers, a seeded question gate)
  ([E15-ruling.md](docs/experiments/E15-ruling.md)).
- **213 tests, 213 passing at two seats' hands** — 205 hermetic + 8 artifacts — plus the
  repo's first CI workflow, paths-gated and pinned
  (the harness at [E17 Ruling 5](docs/experiments/E17-ruling.md), which closed that arc
  at 32; [E18](docs/experiments/E18-ruling.md) rode 60 more in on the commits that built
  the record-index MCP; [E20](docs/experiments/E20-ruling.md) is adding the unit tier).
  Counted at this commit rather than inherited: `pytest --collect-only` over the
  committed `tests/` returns 213, and 205 with `-m "not artifacts"`. **The lineage is
  27 → 32 → 92 → 202 → 213 in a single day** — E20 closed and was ruled, then the
  extraction's own T27 added eleven more. Re-counted at the tagging commit before the
  tag was cut, per [E19 Ruling 7](docs/experiments/E19-ruling.md); that gate fired five
  times and caught a stale number on every one of them.
- The claims sweep (`facet_index.py claims`) reads **0 STALE** against the record.

**Four dense assets are in the training dataset**, 114 records across five ingests
([E11-ruling.md](docs/experiments/E11-ruling.md),
[E14 Ruling 34](docs/experiments/E14-ruling.md)).

### What v0.1.0 does NOT assert

- That the texture stage is finished. The blade band, the unlevelled stroke seams and
  the cross-island dilation bleed are named, measured and open — see **Known defects,
  named** in the README, which the treatment left standing word for word.
- That any claim in this repo is safe to inherit unchecked. Six inherited claims were
  falsified in the founding session alone; the corrections are kept in place beside
  the measurements that overturned them, which is the point.
