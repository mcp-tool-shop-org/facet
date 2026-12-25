# E74 - semantic_binding_v1, 478-point LiteRT FaceMesh V2, multi-asset adapters, Tier 1-3 FACS/oral rig, and JALI FACE_PMBANK_v1

**Type:** retrospective build and outside-channel audit report (**REPORTED, no spec**).
There is no pre-registered spec inside `docs/experiments/` before commit `ac7be21`, and
following the [E73](E73-treatment-0-8-1-report.md) precedent that fact is stated plainly
rather than backdated. The five-stage architecture originated from an external design brief
and two rounds of outside-channel mathematical/engineering critique (Round 1 prior to
`ac7be21`; Round 2 inspecting `ac7be21` line-by-line and identifying eight concrete
instrument, packaging, and evidence gaps). This report records the exact replay manifest,
SHA-256 input/output pins, what Round 2 caught and closed, and what remains explicitly
out of claim scope until judged by the Director at his own zoom.

**Date:** 2026-12-25 · **Branch:** `feat/semantic-binding-face-478` · **Package version:** `0.12.4`

---

## 1. Five-stage deliverable inventory

| Stage | Instrument(s) | Responsibility & Refusal Contract |
|---|---|---|
| **Stage 1** | `tools/semantic_binding.py`, `tools/face_landmarks_478.py`, `tools/hand_face_rig.py`, `tools/hero_face_detail.py`, `tools/rigid_armor_weights.py`, `tools/charter_preflight.py` | `semantic_binding_v1` (`points`, `curves`, `regions`, `frames`, `axes`, `controls`), glTF 2.0 `accessor.sparse` + implicit-zero `bufferView` decoding across all four readers (`sparse.count < 1` refuses with `exit 4`), order-independent `hero_face_detail <-> hand_face_rig` multi-primitive rigging, non-identity OBJ `f v/vt` UV bijection parser, and direct `ai-edge-litert` `face_landmarker.task` V2 478-landmark + 52-channel (51-HUND + `_neutral`) extractor with SHA-256 verification. |
| **Stage 2** | `tools/face_muscle_rig.py`, `tools/charter_preflight.py` (`Clauses F1-F6`) | Geodesic/harmonic anatomical facial muscle & skinning compiler (`jaw` curved-TMJ skin weights, `socket_eye_{l,r}` split eyeballs, welded neck seam lock, `<= 9 mm` Dual-Contouring inner/outer wall lockstep, `POSITION` + `NORMAL` morph deltas) and six refusing preflight clauses (`F1` eye pivot bounds, `F2` positive stomion parting & jaw weight, `F3` muscle independence vs negated smile, `F4` split head-neck seam lock, `F5` DC wall lockstep / honest `UNMEASURED` on single-wall, `F6` 3D Moller-Trumbore eyelid-vs-eyeball and lip-vs-teeth self-intersection refusal). |
| **Stage 3** | `tools/semantic_asset_adapters.py` | Non-human `semantic_binding_v1` adapters across four subject families: `monster` (8-eye arachnid + chelicerae pincer hinges, `human_stomion: not_applicable`), `robot_mechanism` (revolute yaw/pitch + prismatic recoil slider + 60 Hz glTF animation), `robot_armor` (rigid helmet visor + pauldron revolute hinges, `rigid_plate` policy), and `prop` (2H HEMA primary/secondary grasp sockets + crossguard plane + mounted palmar contact check), plus semantic-guided adaptive vertex clustering (`>= 2.2x` feature triangle retention over a non-zero uniform baseline at lower 3D surface RMS error). |
| **Stage 4** | `tools/face_muscle_rig.py` (`tier2_anatomical_32`, `tier3_arkit_60`, `--carve-oral-pocket`) | 32-target anatomical FACS + 4 quadratic correctives (`corr_jaw_close`, `corr_jaw_funnel`, `corr_jaw_smile_l`, `corr_jaw_smile_r`), 60-target ARKit compatibility superset, opt-in `--enforce-topology-admission` refusal on fused/non-separable lips, and watertight interior oral pocket carving (`upper_teeth_arch`, `lower_teeth_arch` weighted `1.0` to `jaw`, `tongue_base -> tongue_mid -> tongue_tip`) preserving `R_open == 0.0`. |
| **Stage 5** | `tools/face_mocap_bake.py` | Captured-performance ingestion (`--capture-video`, `--capture-frames-dir`, `--capture-json`, actor neutral baseline subtraction, asset-measured craniofacial `iod_m` / `rho_*` retargeting), 5-region 1-Euro filtering, glare-spike & silent-pause monocular compensators (opt-in `--enable-yaw-symmetry-rolloff` with synthesized-frame provenance counts), order-invariant Cohen-Massaro JALI co-articulation (`JA` x `LI`, bilabial `/p, b, m/` 3D deformed stomion seal), character neuromuscular profiles (`warden`, `drell`, `knight`), 60 Hz glTF 2.0 `animations[0]` baking (morph `weights` + curved-TMJ `jaw` `rotation`/`translation` + 2-DOF pitch/yaw/vergence `eye_{l,r}` `rotation`), and 1,200-byte SIMD-aligned `FACE_PMBANK_v1` (`FACEB01\x00`, IEEE CRC32). |

---

## 2. Replay manifest & pinned SHA-256 inputs

All five stages run locally under `$0.00` compute spend, pure 7-bit ASCII source, zero `bpy` / `trimesh` / `nvdiffrast` imports, and `python -O` survival on every `ANDON` (`exit 4`).

- **External LiteRT model bundle (`FACET_FACE_LANDMARKER_TASK`):**
  - Path on rig: `E:/AI-Models/ICT-FaceKit/face_landmarker.task` (`3,758,596` bytes; never committed to git or wheel; attributed in root `NOTICE` under Apache-2.0)
  - SHA-256: `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`
- **Local closed-visor negative-control asset (`_drell_apose_proxy.glb`):**
  - Bytes: `4,817,084` · SHA-256: `019ba2775fec94fb1f17828d1712f70c9d36b679eaa93f1d58b1b2b07e9fcd58` (closed helmet visor: both MediaPipe Python SDK and `LiteRTFaceLandmarkerV2` detect `0` exposed human faces; multi-view registration falls back cleanly to head-proportion `derived` provenance rather than fabricating `"detected"` hits).
- **Hash-linked `warden_hero_v3` replay chain (`warden_hero_v3_replay_manifest.json`, SHA-256 `245745c3d4ccf36e99796d520ae3d7ff0b0f70a6f37dd2763cea257c43fa5110`):**
  - Source rigged GLB (`_test_origskin_v3.glb`, `131,524,192` B): `ed72f7442c455daf73f82610ce6f3aa4f7ff8c2412054798e36036588126aa53`
  - Frontal portrait fixture (`warden_hero_front_portrait.png`, `167,016` B): `0825f3882bbddd5ee565873e01dc8ab6384a6f383917aca0f51e522332b62fab`
  - Compiled Tier-2 32-morph rigged GLB (`warden_hero_tier2_rigged_v3.glb`, `133,352,304` B): `6577ef22284ee9d1999555827eb592fd4892c4e58bccfde32e86754b3b408d08`
  - Baked 60 Hz JALI facial animation GLB (`warden_hero_jali_60hz_v3.glb`, `133,376,824` B): `42924b338ad53c72dafd0369028497a79012abd39df58ec4226e117af0e8e5a5`
  - Packed 1,200-byte JALI facial bank (`warden_jali_v3.pmbank`, `1,200` B): `9a9e65795819d49fef27785943517f03815a474a20ae1d2351c7efc9c8b5ffc5`
  - 36-frame 2D portrait-sequence capture GLB (`warden_hero_v3_2dcapture_baked.glb`, `133,360,708` B): `ef9b9d6795b16cb9bf6d0bf7dfa01147da7d642d3ade7ead95fd835450e7f734`
  - 36-frame 2D portrait-sequence capture bank (`warden_hero_v3_2dcapture.pmbank`, `1,200` B): `1372fdf8cfb7cdda939e899c935c151f1af2c5e60856799b152f02933c14ef81`
  - Silent 60 Hz H.264 articulation video (`stage5_warden_jali_60hz_dialogue.mp4`, `158,996` B, no audio track): `4c71d978ccde6a84634169c82596a071368549d0292f293a11058661da5c71eb`
  - Reconciled optical Inter-Ocular Distance (`IOD`): `||eye_center_l - eye_center_r||_2 == ||socket_eye_l - socket_eye_r||_2 == 0.059034 m` (`59.034 mm`, `eye_center_l = [0.034589, 1.727661, 0.055574]`, `eye_center_r = [-0.024377, 1.727510, 0.058400]`; an earlier pre-rim-snap receipt had recorded `47.131 mm` from medial nose fallback before `r <= 10 px` open-socket rim snapping recovered `468/468` hits across all three views at `1.756 mm` median multi-view spread).

### Reproducible verification commands

```bash
# 1. Hermetic CI tier (runs on any machine without rig-local assets or face_landmarker.task)
python -m pytest -m "not artifacts" -q

# 2. Optimizer survival gate on all four stage test suites (T128-T131)
python -O -m pytest -W ignore \
  tests/test_t128_semantic_binding_and_478.py \
  tests/test_t129_face_muscle_rig_and_oral_pocket.py \
  tests/test_t130_multi_asset_semantic_meshing.py \
  tests/test_t131_face_mocap_jali_and_pmbank.py -q

# 3. Pipeline license/hash stack audit & committed instrument census
python tools/pipeline_stack_audit.py --manifest PIPELINE_STACK.json --verify-hashes
python tools/instrument_census.py --committed
```

---

## 3. Outside-channel Round 2 findings closed in place

Round 2 inspected commit `ac7be21` directly against source and caught eight gaps between the first pass and a merge-ready delivery. Per the corrections rule, every defect caught by that audit is recorded here alongside the code and test change that closed it:

1. **Missing numbered experiment record:** `ac7be21` touched 34 files without a `docs/experiments/E74-*.md` entry. Closed honestly via this retrospective report (`REPORTED, no spec`), updating `docs/experiments/README.md`, `docs/index/conventions.json` (`E7[0-4]`), and all `T34` front-door pins.
2. **51-HUND blendshape parity unasserted & uncolored 3-view provenance:** `T128` compared 478 XY landmarks against `mediapipe` SDK (`0.039%..0.106%` mean drift across frontal, mirrored, non-square `800x560`, and `14 deg` rotated variants) without asserting parity on the 52-channel `FaceBlendshapes` MLP output, and `register_character_face_478` colored all landmarks cyan regardless of `detected` vs `derived` provenance. Closed: `T128` now asserts both exact 52-channel HUND submodel parity (`max_abs_diff == 0.00000000 < 1e-6` given identical 146 XY points across all four variants, verifying aspect-ratio unskewing and subset indexing) and end-to-end BlazeFace-to-HUND parity (`mean_abs_diff <= 0.01023 < 0.015`, `max_abs_diff <= 0.1471 < 0.16`), `render_sdk_conformance_sheet` emits a 3-panel `SDK Reference | Direct LiteRT | Residual & 51-HUND Delta` sheet, open-aperture rim snapping recovers `468/468` multi-view hits on split-eye meshes, and 3-view registration overlays color `[Cyan] Detected >=2v`, `[Blue] Detected 1v`, `[Amber] Derived Fallback`, and `[Pink] Manual` alongside `per_view_hit_counts` and `med_spread_mm`.
3. **Stage 5 CLI lacked real captured-performance inputs:** `face_mocap_bake.py`'s `main()` previously exposed only the synthetic JALI demo track. Closed: `face_mocap_bake.py` now ingests `--capture-video`, `--capture-frames-dir`, `--capture-json`, `--phonemes-json`, and `--neutral-frames` (performing actor neutral baseline subtraction + target craniofacial ratio scaling), tested end-to-end through `subprocess.run([sys.executable, "-O", ...])` in `T131`.
4. **Proxy naming (`effective_lip_aperture` and Pearson `r` vs path-length ratio):** `effective_lip_aperture` was a `jaw_open - mouth_close` scalar proxy rather than deformed 3D mesh lip separation, and `R_pw` computed Pearson correlation `r` rather than piecewise trajectory path-length ratio. Closed: renamed the scalar channel to `track_aperture_proxy`, added `measure_baked_glb_stomion_aperture_m(animated_glb)` measuring actual deformed 3D world-space millimeter separation between upper (`mp478_013`) and lower (`mp478_014`) stomion vertices across baked glTF frames, renamed Pearson correlation to `compute_trajectory_pearson_r`, and added true `compute_piecewise_lip_path_ratio` (`arc_len / chord_len > 1.15`).
5. **Non-refusing collision audit, missing `NORMAL` morph deltas, and untested `tier3_arkit_60`:** 3D Moller-Trumbore self-intersection counts were recorded without halting, morph targets emitted `"POSITION"` deltas without `"NORMAL"` deltas, and `tier3_arkit_60` had no test. Closed: `compile_face_muscle_rig` now emits `"NORMAL"` morph deltas whenever the base primitive carries `"NORMAL"`, defaults `fail_on_self_intersection=True` across five expression poses (`rest`, `blink`, `open`, `smile_open`, `bilabial_close`), adds opt-in `enforce_topology_admission=True`, wires **Clause `F6` (`FACE_RIG:F6`)** into `charter_preflight.py --check-face-rig`, and exercises `tier3_arkit_60` (`60` morph targets) + negative-control `F6` refusals (`exit 4`) in `T129`.
6. **Hardcoded `0.063 m` `iod_m`, placeholder `cal10`, missing `corr_jaw_smile_{l,r}`, unused `gaze_pitch_rad`, and Simultaneous Dominance order dependence:** Closed in `face_mocap_bake.py` and `T131`: `extract_craniofacial_metrics(binding_doc)` measures asset-specific `(iod_m, rho_mouth, rho_lower, rho_jaw, r_eye_m, d_cornea_m, r_mand_m)` for both curved-TMJ jaw translation and `FACE_PMBANK_v1` `cal10`; `populate_quadratic_correctives` populates all four quadratic correctives; `bake_gltf_facial_animation` composes vertical `gaze_pitch_rad` with horizontal yaw/vergence; JALI blending uses simultaneous order-invariant Cohen-Massaro dominance (`sum(D_k * T_k) / sum(D_k)`); and `T131` checks worst-event `max_abs_err` on `FACE_PMBANK_v1` round-trip.
7. **Static-only Stage 3 non-human adapter proof & retopo threshold mismatch:** Reconciled `semantic_adaptive_simplify` across docstring, metrics, and `T130` to `>= 2.2x` protected feature triangle retention over a strictly non-zero uniform baseline (`uni_feat_kept >= 4`) plus lower 3D `feature_surface_rms_mm`; added `bind_robot_mechanism` (`subject_family="robot_mechanism"`, revolute yaw/pitch + prismatic recoil slider); added `exercise_multi_asset_articulation_and_mount` + 4-panel action sheet proving articulated arachnid fang opening (`0` prosoma collisions), 60 Hz animated robot revolute+prismatic travel within limits, rigid armor visor/pauldron hinge rotation (`1.0000x` rigid edge ratio), and sub-millimeter mounted HEMA longsword palmar grip contact; and fixed arachnid framing and staggered label layout.
8. **Wheel packaging (`py-modules`), Apache-2.0 `NOTICE`, and full-size Director-zoom visual proofs:** Added all five new modules (`semantic_binding`, `face_landmarks_478`, `face_muscle_rig`, `semantic_asset_adapters`, `face_mocap_bake`) to `[tool.setuptools] py-modules` in `pyproject.toml` so `pip install "facet-mcp[face]"` ships them in the wheel; added root `NOTICE` (`license-files = ["LICENSE", "NOTICE"]`) attributing Google AI Edge MediaPipe and LiteRT under Apache-2.0; and rendered native `1024x1024` 1:1 Warden Hero expression frames alongside an encoded 60 Hz animated dialogue video for Director inspection.

---

## 4. Outside-channel Round 3 evidence consolidation closed in place

A third review pass inspected commit `a8ff505` against the rendered sheets and JSON receipts and identified six narrow evidence-consolidation items, all closed before cutting `v0.12.4`:

1. **Clause `F4` zero-pair honesty & head-weighted `F1` envelope (`tools/charter_preflight.py`, `T129`):** When `seam_pair_count == 0` (such as pre-split `HeadSkin` on Warden Hero), `clause_f4_seam_lock` previously reported `"max_seam_world_gap_m": 0.0`, conflating an unsplit mesh with a measured `0.0 m` split-seam gap. `Clause F4` now emits `"seam_world_gap_status": "NOT_APPLICABLE_PRE_SPLIT"` with `"max_seam_world_gap_m": null` whenever `seam_pair_count == 0` (while still enforcing `"max_seam_morph_delta_m": 0.0` across `"neck_locked_vertex_count": 230` locked collar/back-head vertices), and `"MEASURED"` with numeric `max_seam_world_gap_m <= 1e-5` when a body/head split seam is present. `Clause F1` also isolates head/jaw/eye-weighted vertices when measuring head bounds on unsplit full-body meshes (`T129` exercises both split and unsplit cases).
2. **3D Euclidean & central lip-rim surface separation + closed-loop path-ratio refusal (`tools/face_mocap_bake.py`, `T131`):** `measure_baked_glb_stomion_aperture_m` now returns `"aperture_y_m"`, `"aperture_euclidean_m"`, `"min_central_rim_distance_m"` / `"mean_central_rim_distance_m"` across the central vermilion stomion arc (`mp478` `81,82,13,312,311` vs `178,87,14,317,402`), and `"lip_contour_4pt_m"`. On `warden_hero_jali_60hz_v3.glb`, landmark `dy` moves from `7.843 mm` (rest) to `36.797 mm` (`/AA/`, `41.439 mm` Euclidean) and returns to `4.234 mm` / `4.185 mm` (`6.503 mm` / `6.463 mm` minimum central 3D lip-rim surface clearance) during the two `/PBM/` intervals — recorded accurately as millimeter proximity rather than zero-gap skin contact. Both `compute_piecewise_lip_path_ratio` and `compute_3d_vcv_lip_path_ratio` refuse closed/near-closed rest-to-rest loops (`chord < 0.20 * peak_span`, `exit 4`) rather than dividing total arc length by residual endpoint noise; across the non-closed `/AA/ -> /PBM/ -> /IY/` V-C-V transition (frames `16..46`), deformed 3D lip-contour arc length is `63.132 mm` over a `23.206 mm` 3D chord (`path_ratio_3d = 2.7205`, track ratio `2.3673`), while `FACE_PMBANK_v1` `jaw_open` round-trip measures `r = 0.990543`, `max_abs_err = 0.09086`, and `rms_err = 0.02849`.
3. **End-to-end 2D image-sequence capture evaluation (`--capture-frames-dir`) & silent-MP4 disclosure:** Evaluated a 36-frame `512x512` 2D portrait PNG sequence (10 calm neutral frames + blink + jaw-open + smile under `+-1.5 deg` head-yaw and `+-1.5%` exposure jitter) end-to-end through `python -O tools/face_mocap_bake.py --capture-frames-dir ... --task-bundle face_landmarker.task --neutral-frames 10` (`FACE_MOCAP_BAKE_OK mode=capture profile=warden frames=36 channels=5`, frame-0 neutral-subtracted `jaw_open = 0.0394`, captured blink peak `0.4260`, captured `jaw_open` peak `0.2588`, deformed 3D stomion `dy` `7.927 -> 9.726 mm`), alongside an 8-frame `--capture-frames-dir` subprocess leg in `T131`. `stage5_warden_jali_60hz_dialogue.mp4` is explicitly disclosed as a **silent 60 Hz visual articulation demo** (`mp4_audio_status: silent_visual_articulation_demo_no_audio_track`), not an audio-synced actor recording.
4. **Target-engine glTF 2.0 import & evaluation in headless Blender `5.2.0 LTS`:** Imported `warden_hero_jali_60hz_v3.glb` in `blender.exe -b --factory-startup` at 60 fps (`glTF import finished in 2.17s`): Blender `5.2.0 LTS` creates `HeadSkin.001` (`14,331` vertices, `33` shape keys = `Basis` + `32` Tier-2 FACS morphs), `CharterHeroRig` (`79` bones), and slotted action `FacialDialogue_60Hz` (`OBJECT` slot `OBCharterHeroRig` + `KEY` slot `KEHeadSkin.001`), evaluating `jaw_open = 0.72871` + curved-TMJ `jaw` translation `[0.0, +2.936 mm, -0.229 mm]` at frame `17` (`/AA/`), `mouth_close = 0.32385` + `corr_jaw_close = 0.02817` at frame `32` (`/PBM/`), `blink_l = blink_r = 0.92337` at frame `64` (`t = 1.05 s`), and animated `eye_l` gaze quaternions across all evaluated frames.
5. **Front-door collected-count phrasing (`README.md`, `site/src/site-config.ts`, `T34`):** Replaced `"1592 passing at two seats' hands"` with `"1592 collected across two tiers"` (and updated `T34`'s two pin anchors) so front-door prose matches `T34`'s `--collect-only` truth (`1,530 passed, 5 skipped` in the `1,535`-test hermetic tier).

---

## 5. Explicit claim boundaries (what is and is not claimed)

- **Synthetic oral-pocket topology diagnostic vs real Warden Hero rig:** Stage 4's `stage4_synthetic_oral_pocket_proof_sheet.png` is explicitly a **synthetic double-wall ellipsoid diagnostic** demonstrating watertight oral cavity carving (`R_open == 0.0`) on raw unsplit closed-shell reconstructions. The real Warden Hero asset already carries pre-split jaw/teeth/tongue geometry, which Stage 2/5 preserve (`jaw` IBM & child `tongue_*` hierarchy intact) and drive at 60 Hz.
- **No production character acceptance is claimed prior to the Director's eye:** Metrics (`Clauses F1-F6`, 52-channel SDK parity, 3D stomion millimeter aperture, `FACE_PMBANK_v1` round-trip error) are refusing engineering gates and diagnostics. Visual acceptance of Warden Hero's facial expressions and 60 Hz speech performance belongs solely to the Director on the `1024x1024` stills, animated 60 Hz MP4, and GLB.
