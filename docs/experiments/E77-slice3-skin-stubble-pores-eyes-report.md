# E77 - 2027 Slice 3 Report: 4-Way Follicular-Stubble Facial Delighting Ablation, Multi-Extension Translucent Skin, UV-Jacobian Nyquist 478-Landmark Pores, and Closed Two-Layer Refractive Eyes

**Type:** experiment execution report against blind pre-registered specification
([E77-slice3-skin-stubble-pores-eyes-spec.md](E77-slice3-skin-stubble-pores-eyes-spec.md),
Sections 1-4 committed at `ce69c2e` on `feat/facet-2027-slice3` before authoring Slice 3 tool or
test code; Section 5 `Amendment 1` appended 2026-12-26 documenting mid-benchmark visual-audit
corrections and preserved rejected pre-amendment artifacts).

**Date:** 2026-12-26 | **Baseline commit:** `98811dc` (`PR #45`, `E76.1`) | **Pre-registration commit:** `ce69c2e` | **Package version:** `0.13.0`

---

## 1. Summary of instruments built and pre-registration discipline

1. **Pre-registration and amendment trail:**
   - Sections 1-4 of [E77-slice3-skin-stubble-pores-eyes-spec.md](E77-slice3-skin-stubble-pores-eyes-spec.md)
     were committed at `ce69c2e` prior to authoring `tools/biophysical_skin_eyes.py`, the 4-way
     follicular-pigment vs cast-shadow extensions in `tools/intrinsic_svbrdf_fuse.py`, the outer
     corneal `Clause F6` self-intersection checks in `tools/charter_preflight.py`, or the
     hermetic regression suite `tests/test_t136_slice3_skin_stubble_pores_and_refractive_eyes.py`.
   - Visual inspection of the initial Cycles render pass caught two physical defects not flagged
     by scalar geometry gates (a `4%` white Lambertian diffuse cataract veil from corneal
     `transmissionFactor = 0.96` and an open-boundary lip-seam light leak from volumetric
     `RANDOM_WALK` SSS on open `M_Face` in the optional Cycles hook). Both are recorded formally
     under **Amendment 1** (`Section 5` of the `E77` spec and `Section 3.3` below), with the
     rejected pre-amendment renders preserved by `SHA-256`.
2. **Delivered instruments (`$0.00` local compute, pure ASCII, `-O` / `PYTHONOPTIMIZE=1` refusal survival):**
   - `tools/intrinsic_svbrdf_fuse.py`: added `compute_3d_horizon_ao_uv` (deterministic 16-azimuth
     3D cranial cavity/horizon `AO` bake for constant-`AO` facial atlases),
     `build_facial_follicle_zone_mask_uv` (478-landmark `semantic_binding_v1` beard, upper-lip
     mustache, superciliary brow, and palpebral lash prior excluding lip vermilion), and
     `--facial-follicle-guard` (`F3` arm separating dark follicular stipple on convex high-`AO`
     skin from diffuse cast shadow while retaining Shafer achromatic glare repair).
   - `tools/biophysical_skin_eyes.py` (registered in `pyproject.toml` `[tool.setuptools] py-modules`):
     - **Closed-manifold-gated glTF 2.0 translucent-skin profile (`P2`):** Emits
       `KHR_materials_ior` (`1.40`), `KHR_materials_specular` (pore-cavity micro-specular
       occlusion in Alpha), `KHR_materials_clearcoat` (478-landmark T-zone & lip-vermilion
       sebaceous sheen), `KHR_materials_diffuse_transmission` (`extensionsUsed` only, `0`
       entries in `extensionsRequired`, `0` `KHR_materials_subsurface`, `0`
       `KHR_materials_transmission` on skin; 3D anti-normal thin-tissue chord transmittance in
       Alpha), and documented `material.extras.facet_sss` (`schema: "facet_sss_v1"`). Attaches
       `KHR_materials_volume` strictly when `check_closed_2_manifold(...)["closed_2_manifold"] == True`
       (`Gate S3`), omitting it with `volume_omitted_reason: "open_primitive_boundary"` on
       open split facial/body patches.
     - **UV-Jacobian Nyquist-clamped 478-landmark micro-relief & RNM composition (`P3`):**
       Measures per-triangle metric texel density $d_{\text{tex}}$ (`px/mm`) from the 3D-to-UV
       Jacobian, band-limits every procedural spatial period via
       $g_{\text{Nyq}}(T_z, d_{\text{tex}}) = \text{smoothstep}(2.05 / d_{\text{tex}}, 3.50 / d_{\text{tex}}, T_z)$
       (`0.0` amplitude wherever $T_z \le 2.05 / d_{\text{tex}}$), synthesizes OpenGL `+Y`
       cellular Worley `F1` nasal/malar pores, transverse forehead Gabor furrows, rhombic
       periorbital Langer creases, vertical lip sulci, and dorsal knuckle folds, and composes
       onto baked macro normals via Reoriented Normal Mapping (RNM).
     - **Closed two-layer refractive cornea (`IOR = 1.376`) + concave iris bowl + exact solid-angle winding containment (`P4`):**
       Recesses the anterior corneal cap ($r_{xy} \le 0.4650 \, R_e$) of `eye_iris_sclera` into
       a $C^1$ quartic concave chamber floor, radially inpaints painted specular catchlights
       inside the iris/pupil UV disc, strips inner `KHR_materials_clearcoat`, synthesizes a
       watertight genus-0 closed orientable 2-manifold outer `eye_cornea` shell
       ($R_c = 0.6500 \, R_e$, water-clear `KHR_materials_transmission` `transmissionFactor = 1.0`,
       `KHR_materials_ior` `1.376`, `KHR_materials_volume` `attenuationDistance = 1.0`,
       `attenuationColor = [1.0, 1.0, 1.0]`, `roughnessFactor = 0.006`) enforcing pointwise
       closed-blink radial lid clearance, measures closed-mesh enclosure via exact Van
       Oosterom-Strackee solid-angle winding numbers (`measure_closed_mesh_winding_containment`)
       separately from the legacy `5%`-inset AABB proxy, compacts orphaned `bufferViews`, and
       checks `SHA-256` byte survival across all protected non-target attributes and morphs.
   - `tools/charter_preflight.py`: extended `Clause F6` (`--check-face-rig`) to audit both
     compiler (`eye_cornea_{l,r}_mesh`) and artist (`cornea`) outer corneal meshes alongside
     `sclera` / `eyeball` primitives at rest and full closed blink (`blink_l = blink_r = 1.0`).
   - `tests/test_t136_slice3_skin_stubble_pores_and_refractive_eyes.py`: `5` hermetic tests
     (including an AABB-corner outside-sphere can-fail discriminator for closed-mesh winding
     containment), bringing the suite from `1,624 -> 1,629` total collected and
     `1,567 -> 1,572` hermetic.

---

## 2. Pre-registered prediction scorecard (`P1-P5`)

| Prediction | Pre-registered threshold (`ce69c2e`) | Measured `E77` result | Outcome |
|---|---|---|---|
| **P1.1** Synthetic 4-way stubble vs shadow x `AO` ablation (`512x512` known GT) | `F0 < 55%` Zone A retention; measure `F1` (`AO` only); `F3 >= 75%` Zone A retention, `>= 35%` Zone B shadow RMSE reduction, lowest combined RMSE | `F0`: Zone A **`40.00%`**, Zone B **`51.94%`** reduction, comb RMSE `0.71499`; `F1` (`+AO`): Zone A **`49.99%`**, Zone B **`54.84%`** reduction, comb RMSE `0.56502`; `F2` (`gentle_2027`): Zone A `66.73%`, Zone B `30.71%` reduction, comb RMSE `0.55375`; **`F3` (`--facial-follicle-guard`)**: Zone A **`81.59%`** (`>= 75%`), Zone B **`54.68%`** reduction (`>= 35%`), `0` glare (`613 -> 0`), comb RMSE **`0.38900`** (lowest of all 4) | **CONFIRMED** |
| **P1.2** `warden_hero` `M_Face` (`2,325,353` follicle-ROI texels) | `F3 >= 75%` `<33 px` high-pass follicular RMS vs `Raw`; `F0 < 55%` high-pass baseline assumption; `0` `D2` glare hotspots | `F3` retains **`96.99%`** (`0.008009 / 0.008258`, `>= 75%`) of `<33 px` high-pass RMS and **`84.93%`** (`0.041622 / 0.049009`) of full follicle-zone luminance std with **`0`** `D2` hotspots. However, `F0` measured **`85.47%`** on `<33 px` high-pass RMS (falsifying the `< 55%` fine-high-pass baseline prediction) while dropping to **`24.63%`** (`0.012070 / 0.049009`) on full-zone luminance std (`Section 3.1`) | **MIXED (`F3` PASS; `F0` fine-high-pass baseline assumption FALSIFIED at `85.47%` vs `< 55%`; bandwidth-split finding recorded)** |
| **P2.1** Open-manifold skin extension contract (`warden_hero` & `mage_trellis2`) | Emit `ior (1.40)`, `specular`, `clearcoat`, `diffuse_transmission` in `extensionsUsed` (`0` `extensionsRequired`, `0` `subsurface`, `0` `transmission` on skin); omit `volume` with `"open_primitive_boundary"`; pass `Gate S3` | `warden_hero` `M_Face` (`open_e = 362`), `M_BackHead` (`open_e = 280`), and `mage_trellis2` `M_FaceMageSkin` (`open_e = 157`): `volume_attached = False`, `volume_omitted_reason = "open_primitive_boundary"`, `extensionsRequired = []`, `Gate S3` & `Gate S4` (`0` orphaned `bufferViews`) **PASSED** | **CONFIRMED** |
| **P2.2** Closed 2-manifold skin fixture (`open_e == 0`) | Attach `KHR_materials_volume` (`thicknessFactor > 0`) and pass `Gate S3` | Closed welded `HeadSkin` sphere/ear fixture (`T136`, `open_boundary_edges = 0`): `volume_attached = True`, `thicknessFactor = 0.018`, `Gate S3` **PASSED** | **CONFIRMED** |
| **P2.3** `warden_hero` `HeadSkin` 3D thin-tissue vs thick-skull transmittance | Median `diffuseTransmissionTexture` weight on `<= 12 mm` thin ears/alae `>= 2.5x` `>= 40 mm` cranial vault | Absolute medians: `M_Face` thin **`0.93518`** vs thick **`0.00002`** (`+0.93516` delta); `M_BackHead` thin **`0.76516`** vs thick **`0.00002`** (`+0.76514` delta); `mage_trellis2` **`0.61963`** vs **`0.00002`**. Pre-registered ratios (`44,609.9x` / `36,499.4x` >= `2.5x`) are dominated by the `2e-5` exponential tail denominator (`Section 3.4`) | **CONFIRMED (absolute medians reported primary; near-zero-denominator ratio noted as unstable diagnostic)** |
| **P3.1** 3-chart `4x` supersampled 2D FFT Nyquist spectral gate (`1.0`, `5.0`, `9.0 px/mm`) | Unclamped out-of-band energy `> 25%` on sub-Nyquist charts; clamped `<= 3.0%` on all 3 charts (`0.0%` for $T_z \le 2.05 / d_{\text{tex}}$) | `1.0 px/mm` hand: unclamped **`67.27%`** (`> 25%`) -> clamped **`0.0000%`** (`<= 3%`); `5.0 px/mm` eyelid: unclamped **`42.05%`** (`> 25%`) -> clamped **`0.0000%`** (`<= 3%`); `9.0 px/mm` nose/cheek pores: **`0.0942%`** (`<= 3%`) | **CONFIRMED** |
| **P3.2** OpenGL `+Y` crater normal polarity & `warden_hero` `M_Face` RNM unit length | `G > 128` on lower `+V_up` crater rim, `G < 128` on upper rim; `>= 99.9%` valid texels in $[0.99, 1.01]$ norm; pass `Gate S2` | Crater rim OpenGL `+Y` polarity checked in `T136`; `warden_hero` `M_Face` (`2048x2048`) decoded RNM unit-norm rate **`100.000%`** (`>= 99.9%`), `14/14` primitives pass `Gate S2` (`--require-tangents`) | **CONFIRMED** |
| **P4.1** Closed 2-manifold `M_CorneaLeft`/`Right`, closed-mesh containment, and anterior chamber depth | `closed_2_manifold == True`, `open_e == 0`, `nonmanifold_e == 0`; `100%` (`799/799` per eye) closed-mesh enclosure (`glass_transmissive` `>= 32`); $d_{\text{AC}} \ge 2.2\text{ mm}$ | Both corneas: `closed_2_manifold = True`, `open_e = 0`, `nonmanifold_e = 0`; exact Van Oosterom-Strackee solid-angle winding containment **`799/799` (`100.0%`, `min w = 1.000000`)** on both eyes (vs legacy `5%`-inset AABB proxy `620` L / `618` R; preflight `glass_interior_verts = 2,404 >= 32`); $d_{\text{AC}} = \mathbf{2.6740\text{ mm}}$ (left) and $\mathbf{3.2308\text{ mm}}$ (right, both `>= 2.2 mm`; asymmetry mechanism in `Section 3.2`) | **CONFIRMED** |
| **P4.2** Inner `M_ScleraLeft`/`Right` clearcoat removal & catchlight scrubbing | `0` `KHR_materials_clearcoat` on inner sclera; `0` painted catchlight texels ($Y_{\text{lin}} > 0.72 \land S_{\text{hsv}} < 0.14$ in $u_r \le 0.085$) | `KHR_materials_clearcoat` removed on both inner sclera materials (`0` remaining); `0` painted catchlight texels after radial annulus scrubbing (`T136` synthetic seeded `> 25 -> 0`; `warden_hero` `0 -> 0`) | **CONFIRMED** |
| **P4.3** Extended `--check-face-rig` (`Clauses F1-F6` with `"cornea"`) + `145` accessor `SHA-256` survival | `0` central corneal blink hits ($r_{xy} \le 4.5\text{ mm}$), `blink <= rest` peripheral socket contacts, `F1-F6` `ok == True`, `0` `SHA-256` mismatches | Central corneal blink hits: **`0` left, `0` right**; residual peripheral socket contacts **`37` left / `38` right at full blink vs `47` left / `48` right at rest** (`blink <= rest`; compiler-built `T136` fixture `0` rest and `0` blink; preflight `F1-F6` `ok = True`); **`145/145`** protected accessors/morphs `SHA-256` byte-identical (`0` mismatches) | **CONFIRMED (central corneal blink clearance; peripheral socket contacts reported explicitly)** |
| **P5.1** `24` Blender `5.2.0` Cycles `32-bit` OpenEXR renders across 3 CC0 HDRIs | `0` `NaN` and `0` `Inf` pixels across all OpenEXR renders | **`0` `NaN`** and **`0` `Inf`** pixels across all `24` `800x800` `32-bit` float OpenEXR renders (`19` primary + `3` seed-noise + `2` preserved pre-amendment renders) | **CONFIRMED** |
| **P5.2** Unmodified stock glTF 2.0 corneal HDRI catchlight contrast *(post-Amendment 1)* | Peak-to-median linear luminance ratio `>= 2.5x` over eye ROI under `5500K` Studio and `16:1` Grazing Sun | Unmodified stock glTF 2.0 import (`transmissionFactor = 1.0`): `2.5x` Portrait **`14.29x`** (`5500K`) & **`12.13x`** (`65 deg` Sun); `135 mm` Ocular Macro **`14.66x`** (`5500K`, vs `7.67x` pre-Amendment 1) & **`32.01x`** (`65 deg` Sun) | **CONFIRMED (under Amendment 1)** |
| **P5.3** Backlit ear-pinna R/B chromatic ratio (`180 deg` Rim) & render-noise floor *(post-Amendment 1)* | Documented Cycles SSS Hook increases backlit ear-pinna linear $R/B$ vs stock glTF; `24-46 px` non-overlapping headers; strict PBR-vs-diagnostic separation | `180 deg` Backlit Rim ear-pinna median linear $R/B$ (`9,788` ear ROI px): `Stock glTF` **`2.0651`** (fixed-seed delta `0.000000`; `3`-seed std `0.002264`, max-min span `0.0049`) -> `Documented Cycles SSS Hook` **`2.1309`** (`+0.0658`, `+3.19%`, `29.1x` seed std; directional multi-component hook observation); `4` separated sheets; visual acceptance awaits Director | **CONFIRMED (directional observation above measured noise floor; visual acceptance awaits Director)** |

---

## 3. Detailed empirical findings, blink/asymmetry mechanics, and Amendment 1 record

### 3.1 Answering `E76.1` Section 8.3 and `P1.2`'s bandwidth split (`<33 px` high-pass vs meso-scale beard envelope)

`E76.1` Section 8.3 asked whether `E76`'s facial beard-stubble softening on `warden_hero` was
caused solely by `face_orm_2k` carrying a constant `AO = 1.0` (`R = 255`, `std = 0.0`) or
whether smooth log-RGB shading estimation (`3` RGB guide scales vs `1` `AO` vote in
`delight_conductor_aware`) still mistakes painted follicular pigment on convex open-sky skin
for diffuse shadow even when a 3D geometric `AO` prior is supplied.

| Arm | Configuration | Synthetic Zone A Stubble Retention (GT = `100%`) | Synthetic Zone B Shadow RMSE Reduction | Synthetic Combined Norm RMSE | Warden `M_Face` `<33 px` High-Pass RMS Retention | Warden `M_Face` Full Follicle-Zone Std Retention | Warden `D2` Hotspots |
|---|---|---:|---:|---:|---:|---:|---:|
| `Lit / Raw` | Undelighted input (`613` synthetic glare px) | `100.07%` | `0.00%` | `0.51578` | `100.00%` (`0.008258`) | `100.00%` (`0.049009`) | `0` |
| `F0` | `E76` `auto_2027` (`strength = 0.94`, `ao = None`) | `40.00%` | `51.94%` | `0.71499` | `85.47%` (`0.007058`) | `24.63%` (`0.012070`) | `0` |
| `F1` | `E76` `auto_2027` + 3D raycast `AO` prior | `49.99%` | `54.84%` | `0.56502` | `92.49%` (`0.007638`) | `77.21%` (`0.037842`) | `0` |
| `F2` | `E76.1` `gentle_2027` (`strength = 0.55`) + 3D `AO` | `66.73%` | `30.71%` | `0.55375` | `94.63%` (`0.007815`) | `84.87%` (`0.041593`) | `0` |
| **`F3`** | **Slice 3 `--facial-follicle-guard` (3D `AO` + 478-pt `w_foll` + stipple exclusion)** | **`81.59%`** | **`54.68%`** | **`0.38900`** | **`96.99%` (`0.008009`)** | **`84.93%` (`0.041622`)** | **`0`** |

- **Why `P1.2`'s `< 55%` `F0` fine-high-pass baseline guess failed, and what that reveals:**
  On `warden_hero` `M_Face` (`7.46 px/mm` median density, where `33 px` spans `~4.4 mm`),
  `E76`'s guided filter (`r = 20..128 px`) already preserves `85.47%` of sub-`4.4 mm` pore/hair
  micro-grain under `F0` (`>= 55%`, falsifying `P1.2`'s baseline assumption on that narrow band).
  The visible 5-o'clock beard bleaching observed in `E76` instead lives in the **meso/macro
  (`> 4.4 mm`) painted jaw and philtrum beard-tone envelope**, where `F0` collapses full
  follicle-zone luminance std from `0.049009` to `0.012070` (**`24.63%`**). Supplying 3D cranial
  horizon `AO` (`F1`) rescues full-zone std from `24.63%` to `77.21%` via high-`AO` ensemble
  uncertainty variance, while `--facial-follicle-guard` (`F3`) restores both full-zone tonal
  contrast (**`84.93%`**) and fine high-pass stipple (**`96.99%`**, synthetic GT **`81.59%`** vs
  `F1` **`49.99%`**) without sacrificing cast-shadow removal (**`54.68%`** vs `F2`'s `30.71%`).
  Proof Sheet 1 states both `HP-RMS` and `Zone-Std` explicitly on the `E76.1` and `Slice 3` cards.

### 3.2 Exact closed-mesh winding containment, blink scoping, and left/right chamber-depth asymmetry (`P4`)

1. **Exact solid-angle winding containment vs `5%`-inset AABB proxy:**
   `measure_closed_mesh_winding_containment` evaluates the exact Van Oosterom-Strackee solid-angle
   winding number $w(\mathbf{p}) = \frac{1}{4\pi} \sum_f \Omega_f(\mathbf{p})$ of every inner
   `M_Sclera` vertex against the closed outward-oriented `M_Cornea` triangle mesh (`1,536` tris).
   On both `M_CorneaLeft` and `M_CorneaRight`, **`799 / 799` (`100.0%`)** of inner vertices score
   $w(\mathbf{p}) \ge 0.999999$ (`winding_number_min = 1.0`). By contrast, the legacy `5%`-inset
   axis-aligned bounding-box check (`inner_pos > c_lo + 0.05 * span`) reports `620 / 799` (left)
   and `618 / 799` (right) because `~180` equatorial/polar vertices sit within `5%` of the AABB
   walls while still lying inside the `+0.060 mm` radial tear-film shell -- and conversely, `T136`
   demonstrates an AABB corner point outside the spherical cornea that passes the `5%`-inset AABB
   test yet scores $w(\mathbf{p}) \approx 0.0$ under winding containment. Both counts are emitted
   side-by-side in the JSON receipt (`enclosed_inner_vertices_winding` vs
   `enclosed_inner_vertices_aabb_inset5pct`).
2. **Central corneal blink clearance vs peripheral socket contact:**
   On `warden_hero`'s sculpted head, the eyelid socket rims tuck around the equatorial sclera at
   rest (`47` left / `48` right triangle-pair contacts at `blink = 0.0`). At full closed blink
   (`blink_l = blink_r = 1.0`), central optical-zone intersections ($r_{xy} \le 0.31 \, R_e$,
   `4.48 mm` radius over the protruding corneal dome) measure **`0` left and `0` right**, while
   total peripheral socket contacts drop from `47 -> 37` (left) and `48 -> 38` (right). This
   establishes **central corneal blink clearance and non-increasing peripheral socket contact**
   (`blink <= rest`), not zero peripheral socket contact overall.
3. **Why left and right anterior chamber depths differ (`2.6740 mm` L vs `3.2308 mm` R):**
   Both eyes share nearly identical equatorial radii (`14.4372 mm` L / `14.4403 mm` R), unclamped
   corneal sag (`2.8272 mm` L / `2.8278 mm` R), concave iris dish recess (`0.6497 mm` L /
   `0.6498 mm` R), and `0.0600 mm` tear-film offset. However, `warden_hero`'s sculpted `HeadSkin`
   mesh is craniofacially asymmetric (`clause_f1_pivot_proximity.eye_x_asymmetry_m = 16.586 mm`;
   left eye center `[+0.032717, 1.730043, 0.053700]` vs right `[-0.024410, 1.729764, 0.055360]`).
   At `blink = 1.0`, the closed left eyelid curtain sweeps to `1.9154 mm` minimum axial height
   above the left limbus plane (`min_central_blink_lid_above_limbus_mm`), whereas the right
   eyelid curtain clears the right limbus plane by `2.2224 mm`. Enforcing the pointwise `>= 0.45 mm`
   closed-blink radial lid-clearance guard clamps `cornea_applied_bulge_scale` to **`0.71492`** on
   the left eye (`cornea_sag_mm = 2.0212 mm`, $d_{\text{AC}} = \mathbf{2.6740\text{ mm}}$) and
   **`0.90021`** on the right eye (`cornea_sag_mm = 2.5456 mm`, $d_{\text{AC}} = \mathbf{3.2308\text{ mm}}$).
   Both depths are printed on Proof Sheet 2 (`Chamber L 2.67 / R 3.23mm`).

### 3.3 Amendment 1 audit record and preserved rejected pre-amendment panels

Per `E77` Specification Section 5 (`Amendment 1`), the two pre-amendment physical rendering
defects caught during visual sheet review are preserved rather than overwritten:

1. **Pre-Amendment-1 corneal `transmissionFactor = 0.96` diffuse cataract (`SHA-256` `920df1291287ea5a40054b2f4998eb546e52303633d7190ba1904c34909cae0c`):**
   `cycles_800_rejected_pre_amend1_cornea_trans096_cataract__hdri1_studio_5500k.png`. On the
   `135 mm` `5500K` studio macro (`9,709` eye ROI px), `4%` white Lambertian diffuse reflection
   from `1.0 - 0.96` elevated median eye linear luminance from `0.025962` to `0.051909` (`2.00x`
   brighter achromatic floor), halving corneal catchlight peak-to-median contrast from
   **`14.6639x`** down to `7.6710x`. Setting `transmissionFactor = 1.0`, `roughnessFactor = 0.006`,
   and `attenuationDistance = 1.0` (`[1, 1, 1]`) removed the cataract veil completely on stock
   glTF 2.0 import.
2. **Pre-Amendment-1 open-boundary `RANDOM_WALK` SSS upper-lip light-leak fringe (`SHA-256` `7048bfce2eb1f134e71dc1605305676126fb864e62fc3f982aae5f1e934e9ad6`):**
   `cycles_800_rejected_pre_amend1_open_lip_randomwalk_fringe__hdri1_studio_5500k.png`. Driving
   volumetric `RANDOM_WALK` SSS (`Weight = 0.78-0.84`, `Scale = 0.0015`) on open-manifold `M_Face`
   (`362` open boundary edges) leaked unattenuated scatter across the open upper-lip margin.
   Gating the optional Cycles hook on `extras.facet_sss.closed_2_manifold` (`BURLEY` surface
   diffusion `Scale = 0.0008, Weight = 0.16` on open meshes + `ShaderNodeBsdfTranslucent`
   `Fac = 0.24 * diffuseTransmissionAlpha`) removed the open-edge lip leak.

### 3.4 Metric stability notes (`P2.3` near-zero denominator & `P5.3` Monte Carlo noise floor)

1. **`P2.3` thin-vs-thick transmittance metric:** Because `thickness_m_to_transmittance_01` maps
   `>= 40 mm` cranial-vault chord thickness via $\exp(-(d - 0.0015) / 0.011)$ into the `2e-5`
   exponential tail (`thick_tissue_transmittance_median = 0.00002` across `M_Face`, `M_BackHead`,
   and `mage_trellis2`), the pre-registered thin-to-thick ratio (`44,609.9x`, `36,499.4x`,
   `29,557.4x`) is numerically dominated by the near-zero denominator. The physically meaningful
   quantities are the **absolute medians** (`0.93518`, `0.76516`, and `0.61963` on `<= 12 mm`
   thin ear/nostril tissue vs `0.00002` on `>= 40 mm` skull tissue; absolute separation `+0.62`
   to `+0.94` on $[0, 1]$). The pre-registered `>= 2.5x` threshold was not retuned; future
   thin-tissue experiments should pre-register an absolute median difference
   ($\text{median}_{\text{thin}} - \text{median}_{\text{thick}} \ge 0.40$).
2. **`P5.3` Cycles Monte Carlo render-noise floor (`180 deg` Backlit Rim ear-pinna linear $R/B$):**
   Evaluated over the fixed `9,788`-pixel armature-deformed lateral ear-pinna ROI at `64` Cycles
   samples + OptiX denoising:
   - **Fixed-seed repeatability (`cycles_seed = 0`, two independent Blender runs):**
     `2.0651` vs `2.0651` (`fixed_seed_abs_delta = 0.000000`).
   - **Varied-seed Monte Carlo variance (`cycles_seed = 0, 1, 2` on unmodified stock glTF):**
     `[2.0651, 2.0604, 2.0602]`, `std = 0.002264`, `max - min = 0.004900`.
   - **Hook vs stock shift (`cycles_seed = 0`):** `2.0651 -> 2.1309` (`+0.0658`, `+3.19%`,
     `29.1x` varied-seed `std` and `13.4x` max-min seed span). Because the Cycles hook activates
     both `BURLEY` surface diffusion and `Translucent BSDF` forward transmission together, this
     `+0.0658` shift is recorded strictly as a **directional multi-component hook observation**
     above render noise, not an isolated physical BSSRDF proof.

---

## 4. Stock glTF 2.0 vs documented engine SSS hook boundary

Every metric and proof-sheet column in `E77` separates:

1. **Unmodified Stock glTF 2.0 Import (`portrait_s3_stock`, `eyemacro_s3_stock`, `blink_f6_s3_stock`):**
   `warden_hero_2027_slice3.glb` (`SHA-256` `e62963693d45a09e994cc5a6e8dc70ea4092465255e6f33c10cf431091dbacd3`)
   imported via stock Blender `5.2.0 LTS` (`fbe6228777e7`) `bpy.ops.import_scene.gltf` with
   **zero post-import shader edits**.
2. **Documented Cycles Post-Import SSS Hook (`portrait_s3_sss_hook`):**
   Identical `warden_hero_2027_slice3.glb` rendered after applying the explicitly labeled
   post-import hook reading `material.extras.facet_sss` and
   `KHR_materials_diffuse_transmission` (which stock Blender `5.2.0` `io_scene_gltf2` does not
   parse natively).

---

## 5. Artifact inventory, input/output `SHA-256` digests, and byte-budget scope

- **Input baseline GLBs (`SHA-256`):**
  - `warden_hero_2027_master.glb` (`E75` Raw master): `68019bc219e75f94b7c804729eec8873d9ac1b7fec4a3b713e703330e9497f3d`
  - `warden_hero_a1.glb` (`E76.1` Slice 2 baseline): `8bc423d0b9620c398fb9682cbc55def8671c29a9c11d7e8d6c4c62b08d9c16ca`
  - `mage_trellis2_a1.glb` (`E76.1` Slice 2 Mage baseline): `d22828f5d9ff1f1f83cb192190a88bea01a13f2a2d4fc7b1173e3cd9f5b9a715`
- **Output Slice 3 master GLBs (`SHA-256` & explicit byte size):**
  - `warden_hero_2027_slice3.glb` (`E76.1` outfit held fixed + Slice 3 skin/pores/two-layer eyes):
    **`148,629,384` bytes** (`141.74 MiB` PNG-backed uncompressed master; `148,168,740`-byte `BIN`
    chunk after compacting `12` orphaned `bufferViews` / `12,901,064` reclaimed bytes; `145/145`
    protected accessors `SHA-256` intact). *(Correction: an earlier draft of this report cited
    `148,257,660` bytes due to a transcription error; the measured file on disk is `148,629,384`
    bytes with the unchanged `SHA-256` below.)*
    `e62963693d45a09e994cc5a6e8dc70ea4092465255e6f33c10cf431091dbacd3`
  - `warden_hero_slice3_standalone.glb` (`python -O tools/biophysical_skin_eyes.py` directly on
    Raw master, `151,828,592` bytes):
    `cda2c78444a0386a9f5fd9706740719f0b4013a1da012d36636ae8c65a1cbe95`
  - *Explicit byte-budget boundary:* `warden_hero_2027_slice3.glb` is an uncompressed PNG-backed
    master evaluation asset (adding `2K`/`1K` `specular`, `clearcoat`, and `diffuseTransmission`
    extension maps plus two `799`-vertex corneal meshes). **Slice 3 makes no KTX2 packaging or
    `< 25 MB` runtime file-size claim**; runtime `< 25 MB` delivery remains governed by `E75`
    Section 6's pre-costed `HeadSkin`/`HeroBody` retopology + `UASTC`/`ETC1S` KTX2 budget.
- **Public proof sheets & diagnostic strips (`SHA-256`):**
  - `slice3_2027_3hdri_facial_comparison_sheet.png` (`3` CC0 HDRIs x `4` Arms `2.5x` Facial Close-Up, `0` false-color panels): `0e3e342a098a9f719fb0fe1b907208d5307365af731564fbbc1c99020bf283f8`
  - `slice3_2027_ocular_macro_and_blink_sheet.png` (`135 mm` `46 deg` Ocular Parallax Macro + Central Corneal Blink Clearance, unmodified stock glTF 2.0): `546d2343b4185f777446caaca037f1f29ae9de1e0b65ff0a0be65885a8d02cee`
  - `p1_four_way_stubble_ablation_strip.png` (`P1` 4-Way Synthetic Ground-Truth Ablation): `10ff9ff6424e34b691731abee5c5d142d91b44fefc149f9890111a30c961889f`
  - `p3_nyquist_tangent_normal_diagnostic_strip.png` (`P3` False-Color Tangent-Normal Nyquist Clamping, `512x512` `2x` tiles): `2116dd15cf937f314ab0184b6eb6ae0a311b2aa813a8ff69a459e6b44eae5a08`
- **Preserved rejected pre-Amendment-1 panels (`SHA-256`):**
  - `cycles_800_rejected_pre_amend1_cornea_trans096_cataract__hdri1_studio_5500k.png`: `920df1291287ea5a40054b2f4998eb546e52303633d7190ba1904c34909cae0c`
  - `cycles_800_rejected_pre_amend1_open_lip_randomwalk_fringe__hdri1_studio_5500k.png`: `7048bfce2eb1f134e71dc1605305676126fb864e62fc3f982aae5f1e934e9ad6`

---

## 6. Local verification gates, provenance status, and Slice 4 (`E78`) handoff

1. **Local gate execution (recorded on `feat/facet-2027-slice3` prior to PR `#46` push):**
   - `python tools/pipeline_stack_audit.py --manifest PIPELINE_STACK.json` -> `PIPELINE_STACK_OK` (`0` warnings)
   - `uv run --frozen ruff check .` -> `All checks passed!`
   - `npx @mcptoolshop/shipcheck audit` -> `29/29` hard gates passed (`100%`)
   - `python tools/facet_index.py claims` -> `STALE: 0`
   - `record_mcp.record_build()` / `record_health()` -> `PASSED` / `SERVING` (`77` experiments)
   - Complete local hermetic `pytest` suite (`python -m pytest -W error -m "not artifacts"`):
     **`1567 passed, 5 skipped, 57 deselected in 616.10s (0:10:16)`** (`1,572` hermetic /
     `1,629` total collected across two tiers; `0` failures).
   - GitHub Actions CI (`hermetic` + `CodeQL` on `PR #46`): **`NOT YET RUN`** at the time this
     commit is authored (to be updated with real GitHub Actions run IDs once `PR #46` finishes;
     no placeholder run IDs are permitted).
2. **Director visual acceptance boundary:** Visual realism acceptance on the full-size `2.5x`
   facial and `135 mm` ocular macro proof sheets remains exclusively with the Director's eye,
   with physical interpretation kept narrower than the numerical gates above.
3. **Reserved for Slice 4 (`E78`):** Connection-Laplacian `KHR_materials_anisotropy` fur/hair
   cards, metric woven-cloth / leather / iridescent-chitin micro-normal presets, and packaged
   Godot `4.7` `GLTFDocumentExtension` / UE `5.5` Interchange runtime post-import hooks for
   `KHR_materials_diffuse_transmission` and `extras.facet_sss`.
