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

**Date:** 2026-12-25 · **Branch:** `feat/semantic-binding-face-478` · **Package version:** `0.12.3` (pre-tag feature branch)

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
- **Local closed-visor negative-control asset:**
  - `E:/AI/facet/_drell_apose_proxy.glb` (closed helmet visor: both MediaPipe Python SDK and `LiteRTFaceLandmarkerV2` detect `0` exposed human faces; multi-view registration falls back cleanly to head-proportion `derived` provenance rather than fabricating `"detected"` hits).
- **Local real humanoid hero test asset (rig-local, untracked):**
  - Warden Hero rigged GLB (`warden_c03_v12.glb`, `51,288` vertices, existing `jaw` + `tongue_*` + split eye primitives + double-wall coat/head shells) and frontal portrait render (`warden_hero_front_portrait.png`).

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

## 4. Explicit claim boundaries (what is and is not claimed)

- **Synthetic oral-pocket topology diagnostic vs real Warden Hero rig:** Stage 4's `stage4_synthetic_oral_pocket_proof_sheet.png` is explicitly a **synthetic double-wall ellipsoid diagnostic** demonstrating watertight oral cavity carving (`R_open == 0.0`) on raw unsplit closed-shell reconstructions. The real Warden Hero asset already carries pre-split jaw/teeth/tongue geometry, which Stage 2/5 preserve (`jaw` IBM & child `tongue_*` hierarchy intact) and drive at 60 Hz.
- **No production character acceptance is claimed prior to the Director's eye:** Metrics (`Clauses F1-F6`, 52-channel SDK parity, 3D stomion millimeter aperture, `FACE_PMBANK_v1` round-trip error) are refusing engineering gates and diagnostics. Visual acceptance of Warden Hero's facial expressions and 60 Hz speech performance belongs solely to the Director on the `1024x1024` stills, animated 60 Hz MP4, and GLB.
