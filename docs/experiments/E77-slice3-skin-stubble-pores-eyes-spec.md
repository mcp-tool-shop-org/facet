# E77 - 2027 Slice 3 Spec: 4-Way Follicular-Stubble Facial Delighting Ablation, Multi-Extension Translucent Skin, UV-Jacobian Nyquist 478-Landmark Pores, and Closed Two-Layer Refractive Eyes

**Type:** pre-registered build and benchmark specification (**PRE-REGISTERED BEFORE TOOL CODE**).
Per `CLAUDE.md` and [E76.1 Section 8.3](E76-slice2-delighting-svbrdf-segmentation-report.md),
this specification is written and committed to `docs/experiments/` on branch
`feat/facet-2027-slice3` before any Slice 3 tool code (`tools/biophysical_skin_eyes.py`,
follicular-stubble extensions in `tools/intrinsic_svbrdf_fuse.py`, or corneal `Clause F6`
checks in `tools/charter_preflight.py`) is authored or executed.

**Date:** 2026-12-26 | **Baseline commit:** `98811dc` (`PR #45`, `E76.1`) | **Package version:** `0.13.0`

---

## 1. Question, empirical baseline measurements, and architectural scope

Slice 1.1 (`E75`, `c22a26e`) and Slice 2 (`E76`/`E76.1`, `98811dc`) established `Warp`/`Open3D`
high-to-low raycast baking, final-UV `TANGENT (VEC4)` export, dual `*_master.glb` / `*_ktx2.glb`
packaging, conductor-aware guided delighting (`intrinsic_svbrdf_fuse.py`), and 13-class 3D
material segmentation (`segment_3d_materials.py`). Direct pre-spec inspection of
`warden_hero_2027_master.glb` and Blender `5.2.0 LTS` (`hash fbe6228777e7`) surfaced five
concrete empirical facts that govern Slice 3's design:

1. **Un-ablated `M_Face` painted-stubble trade-off (`E76.1` Section 8.3):** On `warden_hero`,
   `M_Face` (`2048x2048`, `9,454` vertices, `18,460` triangles) carries a constant `AO = 1.0`
   channel (`face_orm_2k` R mean `255.0`, std `0.0`, no `occlusionTexture`). Under `E76`
   `auto_2027` (`strength = 0.94`), `M_Face` linear luminance `Y_std` dropped by `-65.8%`
   (`0.0491 -> 0.0168`), visibly softening painted 5-o'clock jaw/upper-lip beard stubble and
   dark brows. Whether supplying a 3D `AO` prior alone resolves this ambiguity or whether smooth
   intra-plateau log-RGB estimation (`3` RGB scales vs `1` `AO` vote) still treats gradual dark
   follicular pigment on convex skin as diffuse shadow is an **un-ablated hypothesis** that
   Slice 3 tests via a controlled 4-way ablation (`F0-F3`).
2. **Open vs closed 2-manifold topology on character skin (`Gate S3` constraint):** Measured via
   `bake_high_to_low_warp.check_closed_2_manifold`, `warden_hero` `M_Face` (`362` open boundary
   edges), `M_BackHead` (`280` open boundary edges; `76` open neck-seam edges on the welded
   `HeadSkin` union), `HeroBody` (`885` open edges), and `mage_trellis2` (`12` open edges) are
   all **open 2-manifolds** (`closed_2_manifold == False`). Because Khronos `KHR_materials_volume`
   models Beer-Lambert absorption (zero scattering) and requires a watertight closed 2-manifold
   boundary (enforced by `charter_preflight.py` `Gate S3`), `KHR_materials_volume` must be
   emitted **strictly when `closed_2_manifold == True`** and omitted cleanly with receipt
   `volume_omitted_reason: "open_primitive_boundary"` on open split skin primitives.
3. **Honest glTF 2.0 translucent-skin framing & Blender `5.2.0` stock-importer audit:** Core
   glTF 2.0 has no ratified multi-scattering BSSRDF or random-walk subsurface scattering model.
   Auditing Blender `5.2.0 LTS` `io_scene_gltf2` confirms native stock import support for
   `KHR_materials_ior`, `KHR_materials_specular`, `KHR_materials_clearcoat`,
   `KHR_materials_transmission`, `KHR_materials_volume`, `KHR_materials_anisotropy`, and
   `KHR_materials_sheen`, whereas `KHR_materials_diffuse_transmission` (Khronos Release
   Candidate; valid in `extensionsUsed`, forbidden in `extensionsRequired`) and custom
   `material.extras.facet_sss` require an explicit post-import shader hook in Blender Cycles
   (just as they do in Godot `4.7` / UE `5.5`). Slice 3 therefore frames its glTF skin output
   honestly as an **artist-calibrated multi-extension glTF 2.0 translucent-skin approximation**,
   forbids unratified Draft `KHR_materials_subsurface` and glass `KHR_materials_transmission` on
   skin, and reports **unmodified stock glTF 2.0 renders** separately from **explicitly labeled
   Cycles post-import SSS hook renders**.
4. **Measured UV-Jacobian texel density (`px/mm`) & sub-Nyquist aliasing risk:** Measured per
   triangle from the 3D-to-UV Jacobian on `warden_hero_2027_master.glb`:
   - `M_Face` (`2048x2048`): `p10 = 4.62 px/mm`, `p50 = 7.30 px/mm`, `p90 = 9.11 px/mm`
     (Nyquist period $T_{\text{Nyq}} = 2.0 / d_{\text{tex}} = 0.220\text{--}0.433\text{ mm}$);
   - `M_BackHead` (`1024x1024`, posterior cranium & posterior ear pinnae): `p50 = 2.77 px/mm`
     ($T_{\text{Nyq}} = 0.722\text{ mm}$);
   - `HeroBody` (`4096x4096`, including hands): `p10 = 0.95 px/mm`, `p50 = 0.99 px/mm`,
     `p90 = 1.15 px/mm` ($T_{\text{Nyq}} = 1.74\text{--}2.11\text{ mm}$).
   Stamping textbook `0.16 mm` eyelid creases onto `M_Face` or `0.32 mm` knuckle creases onto
   `HeroBody` hands without local Jacobian Nyquist clamping falls `1.7x-6.3x` below Nyquist and
   aliases into Moire interference. Every procedural micro-relief component must be locally
   attenuated to `0.0` where $T_{\text{feature}} \le 2.0 / d_{\text{tex}}(u, v)$ and rolled in
   smoothly across $[2.2 / d_{\text{tex}}, 3.5 / d_{\text{tex}}]$.
5. **Single-surface eyeballs vs closed two-layer refractive cornea & `Clause F6` blink envelope:**
   `warden_hero` `M_ScleraLeft` and `M_ScleraRight` are closed single-layer spheres (`V = 799`,
   `F = 1,536`, `closed_2_manifold == True`, median equatorial radius $R_e = 14.627\text{ mm}$,
   anterior pole protrusion $14.91\text{ mm}$, `eye_albedo_2k` `2048x2048` at `23.95 px/mm`)
   skinned `100%` to `eye_l` / `eye_r` and carrying `KHR_materials_clearcoat` directly on the
   opaque iris surface. Measured at full closed blink (`blink_l = 1.0, blink_r = 1.0`), the
   eyelid curtain sweeps `+6.86 mm` (left) and `+7.32 mm` (right) in front of the eyeball pole
   over the central `r <= 3.0 mm` optical zone (`0` central blink intersections for `r <= 4.5 mm`),
   providing ample anatomical room for a recessed concave iris chamber plus a closed watertight
   `IOR = 1.376` outer corneal-tear shell without inducing blink penetration.

### Explicit out-of-scope boundaries for Slice 3

- **Slice 4 (reserved for `E78`):** Connection-Laplacian `KHR_materials_anisotropy` fur/hair
  cards (`400-1,300` cards), metric woven-cloth / leather / iridescent-chitin micro-presets, and
  packaged Godot `4.7` `GLTFDocumentExtension` / UE `5.5` Interchange runtime plugins.

---

## 2. Reconciled mathematical & geometric specifications

### 2.1 4-way follicular-pigment vs cast-shadow facial delighter (`F0-F3`)

Given linear-light facial sRGB-decoded texture $\mathbf{I}_{\text{lin}}(u, v)$, 3D raycast
ambient occlusion $A_{\text{geo}}(u, v) \in [0.05, 1.0]$ baked on the welded cranial mesh, and
478-landmark `semantic_binding_v1` UV region weights:

- **Follicular anatomical prior $w_{\text{foll}}(u, v) \in [0, 1]$:** Smooth geodesic/UV field
  derived from `semantic_binding_v1` landmarks covering the mandibular/mental beard zone (below
  `cheek_squint` / zygomatic line and outside vermilion `lip_ring_1_outer`), upper-lip philtrum
  mustache band (`nose_bottom` to `lip_ring_1_outer`), superciliary brow arches (`brow_arch_l`,
  `brow_arch_r`), and palpebral lash rims (`eyelid_rim_l`, `eyelid_rim_r`). When no 478-landmark
  binding exists on an asset, $w_{\text{foll}}$ falls back cleanly to local multi-scale
  chromophore/tophat follicle detection alone.
- **Multi-scale log-luminance follicular detail extraction:** Decompose $\ell = \log(\max(Y_{\text{lin}}, 10^{-4}))$
  into macro shading $\ell_{\text{macro}}$, meso-scale dark-follicle residual
  $\Delta\ell_{\text{foll}} = \min(0, \ell - \mathcal{G}_{\sigma_{\text{meso}}}(\ell))$ (capturing
  individual stubble pores, brow hairs, and fine follicular stipple at `1-6 px` scale), and
  `AO`-consistency gating: where $\bar{S}_{\text{rgb}}(u, v) < 1.0$ (darkening relative to skin
  plateau) coincides with high open-sky exposure $A_{\text{geo}}(u, v) \ge 0.86$ inside
  $w_{\text{foll}}(u, v) > 0$, macro shading division exponent is damped by
  $(1 - \gamma_f \, w_{\text{foll}} \, g_{\text{open}}(A_{\text{geo}}, \bar{S}_{\text{rgb}}))$ while
  preserving `100%` of Shafer dichromatic achromatic glare repair ($Y > \text{knee}, S_{\text{hsv}} < 0.16$)
  and `100%` of low-`AO` cavity/cast-shadow lifting.

### 2.2 Multi-extension glTF 2.0 translucent-skin profile

For every material domain classified or bound as `skin` (`M_Face`, `M_BackHead`, or segmented
skin primitives):

1. **`KHR_materials_ior`:** `{"ior": 1.40}` (stratum corneum / sebum mean $F_0 = 0.0278$, vs
   glTF default `1.50` / $F_0 = 0.040$).
2. **`KHR_materials_specular`:** `specularFactor = 0.88`, `specularColorFactor = [1.0, 1.0, 1.0]`
   (dielectric neutral Fresnel), and `specularTexture` encoding pore-cavity micro-specular
   occlusion in Alpha (`A = clip(1.0 - k_cav * pore_cavity, 0.35, 1.0)`) so deep pore craters do
   not sparkle like wet plastic at grazing angles.
3. **`KHR_materials_clearcoat`:** Dual-lobe sebaceous oil film driven by a 478-landmark T-zone &
   lip-vermilion sebum mask (`clearcoatFactor = 0.22`, `clearcoatTexture` peaking on nasal
   bridge/alae, forehead glabella, and vermilion; `clearcoatRoughnessFactor = 0.26`), intentionally
   omitting `clearcoatNormalTexture` (or binding macro geometry normal) so the thin liquid sebum
   film bridges fine micro-creases while base lobe roughness (`0.42-0.64`) scatters from the
   Nyquist-clamped pore normal map.
4. **`KHR_materials_diffuse_transmission`:** Listed in `extensionsUsed` only (**never**
   `extensionsRequired`), with `diffuseTransmissionFactor = 0.38`,
   `diffuseTransmissionColorFactor = [0.88, 0.24, 0.15]` (hemoglobin-dominated red/amber
   forward transmission), and `diffuseTransmissionTexture` encoding 3D thin-tissue transmittance
   $T_{\text{thin}} = \exp(-d_{3\text{D}} / \lambda_t)$ in Alpha (`A`), where $d_{3\text{D}}$ is
   the inward anti-normal two-sided 3D chord thickness on the welded cranial/body surface (peaking
   on `2-10 mm` ear pinnae, nostril alae, lips, and interdigital webs; decaying toward `0` on
   `> 35 mm` cranium/torso).
5. **Conditional `KHR_materials_volume` (`Gate S3` invariant):** Evaluated via
   `check_closed_2_manifold(union_pos, union_faces, weld_tol=1e-5)`. Emitted (`thicknessFactor`,
   `thicknessTexture`, `attenuationDistance = 0.008`, `attenuationColor = [0.88, 0.28, 0.20]`)
   **if and only if `closed_2_manifold == True`**; omitted with explicit receipt reason
   `"open_primitive_boundary"` whenever `closed_2_manifold == False`.
6. **Documented engine metadata (`material.extras.facet_sss`):** Records calibrated metric
   random-walk SSS parameters (`schema: "facet_sss_v1"`, `subsurface_radius_mm: [3.67, 1.37, 0.68]`,
   `subsurface_scale_m: 0.001`, `subsurface_weight: 0.35`, `subsurface_ior: 1.40`,
   `subsurface_anisotropy: 0.80`, `requires_engine_hook: true`).

### 2.3 UV-Jacobian Nyquist-clamped 478-landmark micro-relief & RNM composition

For each triangle $\tau$ with 3D vertices $(\mathbf{p}_0, \mathbf{p}_1, \mathbf{p}_2)$ in meters
and pixel-space UV coordinates $(\mathbf{q}_0, \mathbf{q}_1, \mathbf{q}_2)$ on a $W \times H$
texture:

$$d_{\text{tex}}(\tau) = \frac{1}{1000} \sqrt{\frac{\|(\mathbf{q}_1 - \mathbf{q}_0) \times (\mathbf{q}_2 - \mathbf{q}_0)\|}{\|(\mathbf{p}_1 - \mathbf{p}_0) \times (\mathbf{p}_2 - \mathbf{p}_0)\|}} \quad [\text{px/mm}]$$

Rasterized and $3\times 3$ Chart-interior smoothed to $d_{\text{tex}}(u, v)$, every procedural
spatial-period component of wavelength $T_z$ (mm) receives band-limiting gain:

$$g_{\text{Nyq}}(T_z, d_{\text{tex}}) = \text{smoothstep}\!\left(\frac{2.05}{d_{\text{tex}}},\; \frac{3.50}{d_{\text{tex}}},\; T_z\right)$$

which equals **identically `0.0`** for all $T_z \le 2.05 / d_{\text{tex}}$ (strictly above
$T_{\text{Nyq}} = 2.00 / d_{\text{tex}}$). Multi-scale zones include:
- **Nasal tip/alae & medial malar cheek:** Cellular Worley `F1` pore craters ($T_1 = 0.42\text{ mm}$,
  $T_2 = 0.68\text{ mm}$ meso-pore clusters so `7.3 px/mm` `M_Face` resolves crisp pores without
  aliasing);
- **Forehead / glabella:** Transverse horizontal Gabor expression micro-furrows ($T_1 = 0.55\text{ mm}$,
  $T_2 = 1.10\text{ mm}$);
- **Periorbital eyelids:** Fine rhombic Langer micro-mesh ($T_1 = 0.36\text{ mm}$ active only
  above `9 px/mm`, paired with $T_2 = 0.58\text{ mm}$ meso-creases);
- **Lip vermilion:** Vertical dry-mucosa sulci ($T_1 = 0.52\text{ mm}$, $T_2 = 0.95\text{ mm}$);
- **Beard/jaw & dorsal hands:** Follicular ostia / transverse knuckle creases ($T = 0.65\text{--}3.60\text{ mm}$,
  automatically clamped on `1.0 px/mm` `HeroBody` hands so only alias-free `>= 2.2 mm` macro
  knuckle folds survive).

Tangent-space micro-normals $\mathbf{n}_d \in [-1, 1]^3$ follow OpenGL `+Y` (`+X` right, `+Y` up
in image/V-up frame, `+Z` outward) and compose onto existing baked macro tangent normals
$\mathbf{n}_b$ via **Reoriented Normal Mapping (RNM)**:

$$\mathbf{t} = \mathbf{n}_b + (0, 0, 1), \qquad \mathbf{u} = (-n_{d,x}, -n_{d,y}, n_{d,z}), \qquad \mathbf{n}_{\text{RNM}} = \text{normalize}\!\left(\mathbf{t}\,\frac{\mathbf{t}\cdot\mathbf{u}}{t_z} - \mathbf{u}\right)$$

coupled with subtle hemoglobin/melanin chromophore micro-variation ($\le 1.8\%$ linear RGB
perturbation) and pore-cavity roughness thickening ($\Delta r \in [0.0, +0.08]$).

### 2.4 Reconciled two-layer refractive eye cross-section (`IOR = 1.376`)

All ocular dimensions scale covariantly with measured scleral equatorial radius $R_e$ so standard
human eyes ($R_e = 12.00\text{ mm}$) and `warden_hero`'s larger sculpted eyeballs
($R_e = 14.627\text{ mm}$) share identical optical proportions:

| Parameter | Dimensionless Formula | Standard Human ($R_e = 12.00\text{ mm}$) | `warden_hero` Measured ($R_e = 14.627\text{ mm}$) |
|---|---|---:|---:|
| Limbus half-chord $r_L$ | $0.4650 \, R_e$ | `5.580 mm` (`11.16 mm` dia) | `6.802 mm` (`13.60 mm` dia) |
| Limbus axial plane $z_L - z_c$ | $\sqrt{R_e^2 - r_L^2} = 0.88531 \, R_e$ | `10.624 mm` | `12.949 mm` |
| Anterior corneal curvature radius $R_c$ | $0.6500 \, R_e$ | `7.800 mm` | `9.508 mm` |
| Exact spherical corneal sag $\Delta z_{\text{sag}}$ | $R_c - \sqrt{R_c^2 - r_L^2} = 0.19583 \, R_e$ | `2.350 mm` | `2.864 mm` |
| Unclamped corneal apex $z_{\text{apex}} - z_c$ | $(z_L - z_c) + \Delta z_{\text{sag}} = 1.08114 \, R_e$ | `12.974 mm` (`+0.974 mm` bulge) | `15.814 mm` (`+0.858 mm` over `14.956 mm` pole) |
| Concave iris dish recess $d_{\text{dish}}$ | $0.0450 \, R_e$ | `0.540 mm` | `0.658 mm` |
| Total anterior chamber depth $d_{\text{AC}}$ | $\Delta z_{\text{sag}} + d_{\text{dish}} = 0.24083 \, R_e$ | **`2.890 mm`** | **`3.522 mm`** |
| Scleral tear-film shell offset $\delta_{\text{tear}}$ | $\theta > 1.08 \, \theta_L$ closed envelope | `0.060 mm` | `0.060 mm` |

- **Topological closure:** `eye_cornea` is generated as a single genus-0 closed orientable
  2-manifold (`open_boundary_edges == 0`, `nonmanifold_edges == 0`, `Euler chi == 2`) with $C^1$
  quintic limbus fairing between the $R_c$ corneal dome and the $R_e + \delta_{\text{tear}}$
  tear-film envelope, enclosing `100%` of the inner `eye_iris_sclera` vertices.
- **Closed-blink `Clause F6` clearance clamp:** Before writing `eye_cornea`, the solver checks
  closed-blink eyelid triangles (`blink_l = 1.0, blink_r = 1.0`) over the central optical zone
  ($r_{xy} \le 0.31 \, R_e$, `4.5 mm` on Warden) and smoothly clamps corneal bulge if needed to
  maintain `>= 0.35 mm` closed-blink lid clearance and `0` new blink-induced triangle
  intersections.

---

## 3. Experimental arms and deliverable instruments

### Facial delighting 4-way ablation arms (`P1`)
- **`F0` (`E76` `auto_2027` without `AO`):** Baseline Slice 2 guided delighting (`ao_01 = None`, `strength = 0.94`).
- **`F1` (`E76` `auto_2027` + 3D `AO` prior):** Same `auto_2027` solver supplied with raycast 3D cranial `AO` (`ao_prior_weight = 0.40`), isolating the `AO` hypothesis.
- **`F2` (`E76.1` `gentle_2027` scalar fallback):** Global conservative scalar strength (`strength = 0.55`).
- **`F3` (Slice 3 Follicle- & Geometry-Aware Facial Arm):** Raycast 3D `AO` + 478-landmark `w_foll` + multi-scale black-tophat follicular detail restoration & high-`AO` darkening disagreement gate (`--facial-follicle-guard`).

### Full-asset realism arms (`P2-P5`)
- **`Raw`:** Slice 1.1 (`E75`) `warden_hero_2027_master.glb` baseline.
- **`E76.1` (`A1`):** Slice 2 (`98811dc`) delighted + SVBRDF refined character baseline.
- **`Slice 3 (Stock glTF 2.0 Import)`:** `tools/biophysical_skin_eyes.py` applied to `warden_hero` (with `F3` facial delighting, multi-extension `skin` profile, UV-Jacobian Nyquist 478-landmark RNM pores, and closed two-layer `IOR = 1.376` refractive cornea + concave catchlight-scrubbed iris bowl), imported into Blender `5.2.0` Cycles with **zero post-import shader edits**.
- **`Slice 3 (+ Documented Cycles SSS Hook)`:** Identical Slice 3 GLB rendered with an **explicitly labeled** 25-line Cycles post-import hook reading `material.extras.facet_sss` and `KHR_materials_diffuse_transmission` into `Principled BSDF` Random-Walk Subsurface inputs.

---

## 4. Blind pre-registered predictions (`P1-P5`)

All five predictions below are committed blind before Slice 3 tool code or benchmark runs exist,
with fixed region denominators across arms:

- **P1 (4-Way Follicular-Pigment vs Cast-Shadow x `AO` Facial Ablation):**
  1. On a controlled synthetic ground-truth facial skin fixture (`512x512`, base linear luma
     $Y_{\text{lin}} = 0.24$) containing **Zone A** (flat-lit dark follicular beard stubble and
     brow hairs, $A_{\text{geo}} = 0.98$, known unlit follicular RMS contrast $\sigma_{\text{A}}^{\text{GT}}$)
     and **Zone B** (smooth directional/cavity cast shadow of matched mean darkening
     $\Delta Y_{\text{lin}} = -0.10$, unlit flat ground truth $\sigma_{\text{B}}^{\text{GT}} = 0$):
     - `F0` (`auto_2027`, no `AO`) will retain **`< 55%`** of Zone A unlit follicular RMS contrast;
     - `F1` (`auto_2027` + 3D `AO`) is measured directly against `F0` and `F3` to test whether
       `AO` alone resolves the ambiguity;
     - `F3` (`--facial-follicle-guard`) will retain **`>= 75%`** of Zone A unlit follicular RMS
       contrast while cutting Zone B cast-shadow linear-luminance RMS error against unlit ground
       truth by **`>= 35%`**, achieving lower combined normalized Zone A + Zone B RMSE than
       `F0`, `F1`, and `F2` (`gentle_2027`).
  2. On `warden_hero` `M_Face` across the fixed 478-landmark beard/mustache/brow follicle mask,
     `F3` will retain **`>= 75%`** of `Raw` local high-pass follicular RMS contrast (`F0`
     baseline `< 55%`) while maintaining **`0`** `D2` dielectric specular glare hotspots.
- **P2 (Closed-Manifold-Gated Multi-Extension Translucent Skin & 3D Thin-Tissue Thickness):**
  1. On `warden_hero` (`M_Face` `open_e = 362`, `M_BackHead` `open_e = 280`) and `mage_trellis2`
     (segmented `skin` domain), `biophysical_skin_eyes.py` will emit `KHR_materials_ior (1.40)`,
     `KHR_materials_specular`, `KHR_materials_clearcoat`, and `KHR_materials_diffuse_transmission`
     in `extensionsUsed` (**`0` entries added to `extensionsRequired`**, **`0` `KHR_materials_subsurface`**,
     **`0` `KHR_materials_transmission` on skin**) and **omit `KHR_materials_volume`** with
     receipt `volume_omitted_reason == "open_primitive_boundary"`, passing `charter_preflight`
     `Gate S3`.
  2. On a closed orientable 2-manifold skin fixture (`open_boundary_edges == 0`),
     `biophysical_skin_eyes.py` will attach `KHR_materials_volume` (`thicknessFactor > 0`) and
     pass `Gate S3`.
  3. On `warden_hero` `HeadSkin`, raycast 3D tissue-thickness baking will produce a median
     `diffuseTransmissionTexture` thin-tissue weight on ear-pinna / nostril-ala texels
     (`thickness <= 12 mm`) at least **`2.5x`** higher than on thick cranial-vault / cheek-core
     texels (`thickness >= 40 mm`).
- **P3 (UV-Jacobian Nyquist-Clamped 478-Landmark Micro-Normals & RNM Composition):**
  1. Across a 3-chart metric UV fixture spanning `9.0 px/mm` (facial nose/cheek), `5.0 px/mm`
     (periorbital eyelid), and `1.0 px/mm` (`HeroBody`-density hand), un-clamped micro-relief
     (`0.16 mm` eyelid creases, `0.32 mm` knuckle creases) injects **`> 25%`** out-of-band 2D
     FFT spectral energy above local Nyquist ($f > 0.5 \, d_{\text{tex}}$ cycles/mm) on
     sub-Nyquist charts, whereas the UV-Jacobian Nyquist-clamped synthesizer keeps out-of-band
     energy **`<= 3.0%`** on every chart (`0.0%` injected amplitude wherever
     $T_z \le 2.05 / d_{\text{tex}}$).
  2. Synthesized pore craters satisfy OpenGL `+Y` normal sign (`G > 128` on lower crater rims
     facing `+V_up`, `G < 128` on upper crater rims), and RNM composition onto `warden_hero`
     `M_Face` yields unit-length tangent normals ($\|\mathbf{n}\|_2 \in [0.99, 1.01]$ on
     `>= 99.9%` of valid texels) while passing `Gate S2` (`--require-tangents`).
- **P4 (Closed Two-Layer Refractive Cornea `IOR = 1.376` + Concave Iris Bowl + `Clause F6` Blink Clearance + Cryptographic Attribute Survival):**
  1. On `warden_hero`, `M_CorneaLeft` and `M_CorneaRight` will each satisfy
     `check_closed_2_manifold` (`closed_2_manifold == True`, `open_boundary_edges == 0`,
     `nonmanifold_edges == 0`), enclose **`100%`** (`799/799` per eye, `1,598 >= 32` total) of
     inner `eye_iris_sclera` vertices (passing `--material-profile opaque,alpha_cutout,glass_transmissive`
     and `Gate S3` `KHR_materials_volume`), and measure anterior chamber depth
     $d_{\text{AC}} \ge 2.2\text{ mm}$ above the recessed concave pupil center.
  2. Upgraded `M_ScleraLeft` / `M_ScleraRight` will carry **`0` `KHR_materials_clearcoat`
     extensions** and **`0` painted catchlight texels** ($Y_{\text{lin}} > 0.72 \land S_{\text{hsv}} < 0.14$
     inside the iris/pupil UV disc $u_r \le 0.08$).
  3. `--check-face-rig` (`Clauses F1-F6`, extended to audit `"cornea"` primitives alongside
     `"sclera"`/`"eyeball"`) will pass with **`0` central corneal blink intersections**
     ($r_{xy} \le 4.5\text{ mm}$ at `blink_l = blink_r = 1.0`), **`0` new morph-induced blink
     intersections** (`blink <= rest` on artist sockets; `0` rest and `0` blink on compiler-built
     eyes), and **exact `SHA-256` byte parity** on `HeadSkin` `POSITION` + all `32` FACS morph
     targets, `M_LacrimalFluid` `42` morph targets, and `HeroBody` `_CLOTH_PIN` / `_WIND_WEIGHT`
     accessors.
- **P5 (`2.5x` Facial & Ocular Multi-HDRI Blender `5.2.0` Cycles `32-bit` OpenEXR Benchmark):**
  1. Across all rendered panels (`Raw`, `E76.1`, `Slice 3 Stock glTF`, and `Slice 3 + Documented
     Cycles SSS Hook` across `5500K` Neutral Studio, `16:1` Grazing Sun `65 deg`, and `180 deg`
     Warm Backlit Rim, plus `60 deg` grazing ocular parallax and closed-blink `blink = 1.0`
     verification), `32-bit` float OpenEXR renders will contain **`0` `NaN`/`Inf` pixels**.
  2. On **unmodified stock glTF 2.0 import** under `5500K` Studio and `16:1` Grazing Sun, the
     physical `IOR = 1.376` refractive `eye_cornea` dome will produce a real HDRI specular
     catchlight over the eye ROI with peak linear luminance **`>= 2.5x`** median surrounding iris
     linear luminance (despite `0` painted catchlight texels in `eye_iris_sclera` albedo).
  3. Under `180 deg` Warm Backlit Rim, the explicitly labeled `Documented Cycles SSS Hook` arm
     will increase backlit ear-pinna linear red-to-blue chromatic ratio
     ($R_{\text{lin}} / \max(B_{\text{lin}}, 10^{-4})$) relative to unmodified stock glTF 2.0
     import; all public proof sheets will enforce `24-46 px` non-overlapping TrueType headers and
     strict PBR-vs-diagnostic separation, with visual acceptance reserved exclusively for the
     Director's eye.

---

## 5. Amendment 1 (2026-12-26) -- Mid-Benchmark Visual-Audit Physical Corrections

*(Appended after visual inspection of the initial Slice 3 Cycles render pass; Sections 1-4 above
stand unchanged as pre-registered at `ce69c2e`.)*

1. **Observed defects on the initial pre-amendment render pass:**
   - **Defect A (corneal milky cataract veil on stock glTF 2.0 import):** On the initial
     `warden_hero` Slice 3 render (`KHR_materials_transmission.transmissionFactor = 0.96`,
     `roughnessFactor = 0.015`, `KHR_materials_volume.attenuationDistance = 0.12`,
     `attenuationColor = [0.96, 0.99, 1.0]`), the dark brown irises appeared cloudy gray-olive
     across `5500K` Studio and `65 deg` Grazing Sun panels.
   - **Defect B (open-boundary lip-seam light-leak fringe in the optional Cycles SSS hook):**
     In the optional Cycles post-import SSS hook arm (`portrait_s3_sss_hook`), driving volumetric
     `Principled BSDF` `RANDOM_WALK` subsurface scattering (`Subsurface Scale = 0.0015`,
     `Subsurface Weight = 0.22 + 0.62 * thin_alpha`, up to `0.84` on thin lip margins) on
     `M_Face` (`closed_2_manifold == False`, `362` open boundary edges around the mouth, eye
     sockets, and scalp/neck seam) produced a pale waxy light-leak fringe along the upper-lip /
     mustache boundary.
2. **Mechanism hypotheses (tested via isolated `320x320` Cycles single-variable ablations):**
   - **Hypothesis A:** In `Principled BSDF` and glTF 2.0 `KHR_materials_transmission`,
     `(1.0 - transmissionFactor)` blends `4%` opaque white (`baseColorFactor = [1, 1, 1]`)
     Lambertian diffuse reflection directly over the dark iris (`linear luma ~ 0.026`), doubling
     dark-iris luminance with achromatic haze, compounded by `1 / 0.12 = 8.33 m^-1` volume
     absorption density. Real human cornea transmits `~100%` of non-Fresnel light across its
     `0.55 mm` thickness (`2.7-3.2 mm` aqueous chamber), deriving surface reflection purely from
     dielectric Fresnel (`IOR = 1.376`, $F_0 = 0.025$).
   - **Hypothesis B:** Volumetric `RANDOM_WALK` SSS traces internal 3D paths assuming a closed
     bounding volume; on open-boundary facial patches (`M_Face`), random-walk rays exit through
     open lip-border edges without re-entering tissue, leaking unattenuated scatter across the
     upper-lip boundary (the same open-manifold failure class that motivates `Gate S3` for
     `KHR_materials_volume`).
3. **Changed parameters and code paths:**
   - `tools/biophysical_skin_eyes.py` (outer `M_CorneaLeft` / `M_CorneaRight` material): changed
     `transmissionFactor` from `0.96` -> `1.0`, `roughnessFactor` from `0.015` -> `0.006`,
     `attenuationDistance` from `0.12` -> `1.0`, and `attenuationColor` from `[0.96, 0.99, 1.0]`
     -> `[1.0, 1.0, 1.0]`. (Remains inside pre-registered `transmissionFactor >= 0.94`.)
   - `tools/biophysical_skin_eyes.py` (`measure_closed_mesh_winding_containment`): added exact
     Van Oosterom-Strackee solid-angle generalized winding-number containment (`w >= 0.5`)
     alongside the legacy `5%`-inset AABB proxy so `P4.1` ocular enclosure is measured by actual
     closed-mesh containment rather than a bounding-box inset.
   - `blender_render_e77.py` (optional post-import Cycles SSS test hook): gated subsurface method
     on `extras.facet_sss.closed_2_manifold` (`BURLEY` normalized surface diffusion at
     `Scale = 0.0008, Weight = 0.16` when `closed_2_manifold == False`; `RANDOM_WALK_SKIN` only
     when `closed_2_manifold == True`) paired with a `ShaderNodeBsdfTranslucent` forward lobe
     (`Fac = 0.24 * diffuseTransmissionAlpha`) implementing `KHR_materials_diffuse_transmission`,
     and switched `eye_world_samples` / `ear_world_samples` projection to armature-evaluated
     `depsgraph` meshes.
4. **Rerun scope & preserved rejected artifacts:**
   - Rebuilt `warden_hero_2027_slice3.glb` and `warden_hero_slice3_standalone.glb` and reran the
     `Slice 3 (Stock glTF 2.0 Import)` and `Slice 3 (+ Documented Cycles SSS Hook)` Cycles OpenEXR
     arms, plus `3` varied Cycles Monte Carlo seeds (`seed = 0, 1, 2`) and `1` repeated `seed = 0`
     pass on `180 deg` Backlit Rim to establish a render-noise floor for `P5.3`.
   - Both rejected pre-amendment defects (`cycles_800_rejected_pre_amend1_cornea_trans096_cataract__hdri1_studio_5500k.png`
     and `cycles_800_rejected_pre_amend1_open_lip_randomwalk_fringe__hdri1_studio_5500k.png`)
     are preserved in the benchmark evidence directory with `SHA-256` digests in the `E77` report.
5. **Predictions and measurements affected:**
   - `P1`, `P2`, `P3`, and `P4` topological / blink / `SHA-256` attribute-survival gates are
     unaffected in threshold; `P4.1` gains exact closed-mesh winding containment (`799/799` per
     eye) separated from the `5%`-inset AABB count (`620` L / `618` R).
   - `P5.2` (stock glTF corneal catchlight ratio) and `P5.3` (backlit ear-pinna linear $R/B$ under
     the Cycles SSS hook) reflect the post-Amendment-1 renders and armature-evaluated ROI masks,
     with `P5.3` interpreted strictly against its measured Monte Carlo seed-noise floor as a
     directional multi-component hook observation.
