# E76 - 2027 Slice 2 Spec: Conductor-Aware Multi-View Delighting, SVBRDF Fusion, 13-Class 3D Material Segmentation, and Calibrated PBR Diagnostics (D1-D4)

**Type:** pre-registered build and benchmark specification (**PRE-REGISTERED BEFORE TOOL CODE**).
Per the [E75](E75-slice1-normals-tangents-bake-ktx2-report.md) commitment, this specification
is written and committed to `docs/experiments/` before any Slice 2 tool code
(`tools/intrinsic_svbrdf_fuse.py`, `tools/segment_3d_materials.py`, or `D1-D4` diagnostic
extensions in `tools/charter_preflight.py`) is authored or executed.

**Date:** 2026-12-25 | **Baseline commit:** `c22a26e` (`PR #43`) | **Package version:** `0.13.0`

---

## 1. Question and architectural scope

Slice 1 & 1.1 (`E75`, `c22a26e`) established high-to-low `Warp`/`Open3D` raycast baking
(`normal +Y`, `AO`, `curvature`, closed-only `thickness`), final-UV `TANGENT (VEC4)` export,
and dual `*_master.glb` / `*_ktx2.glb` packaging. However, projected and reconstructed
`baseColor` and `metallicRoughness` maps still carry two failure modes:

1. **Conductor-blind delighting and boundary halos (`A0` baseline):** `tools/albedo_delight.py`
   divides all texels by an isotropic Gaussian low-pass luminance field (`sigma_frac = 0.06`)
   and applies a global highlight knee (`0.82`). Across high-contrast albedo boundaries
   (dark coat lapels against pale skin, eyelashes against sclera, steel trim against cloth),
   isotropic Gaussian smoothing bleeds across edges and creates bright/dark halos; across
   metallic surfaces (gold trim, bronze scales, steel armor), treating bright conductor
   reflections as dielectric glare compresses and hue-shifts conductor `F0` chromaticity.
2. **Coarse material assignment without 13-class 3D domain awareness:** Downstream biophysical
   skin/eyes (Slice 3) and anisotropic fur/woven cloth/chitin presets (Slice 4) require every
   triangle on `mesh_low` to carry a deterministic, overrideable semantic material domain from
   a 13-class taxonomy -- separating `eye_cornea` from `eye_iris_sclera`, preserving distinct
   outer-garment vs inner-lining labels across thin double-walled cloth, and falling back to
   `unknown` when evidence is weak rather than routing dark surfaces into `chitin_iridescent`
   to evade luminance checks.

### Explicit out-of-scope boundaries for Slice 2

- **Slice 3 (next):** `KHR_materials_ior (1.40)` / `KHR_materials_specular` / `KHR_materials_clearcoat` /
  `KHR_materials_diffuse_transmission` skin shaders, Nyquist-clamped 478-landmark facial pores,
  and closed two-layer refractive `eye_cornea` + concave `eye_iris_sclera` geometry.
- **Slice 4 (later):** Connection-Laplacian anisotropic fur cards (`400-1,300` cards), metric
  fabric/chitin micro-presets, and UE `5.5` / Godot `4.7` `GLTFDocumentExtension` sRGB BC7 +
  `extras.facet_sss` engine hooks.
- **Diagnostics `D1-D4` are strictly non-halting diagnostics in Slice 2:** Per `CLAUDE.md`
  (*"A diagnostic and a gate are different objects"* and *"When no calibrated threshold exists,
  suspend rather than invent one -- report the numerator and denominator separately, and let
  the Director's eye rule"*), `D1-D4` report numerators, denominators, and domain populations
  without firing `exit 4` on aesthetic thresholds.

---

## 2. Primary-source resource enumeration (`PIPELINE_STACK.json` pins)

All external repositories and Hugging Face checkpoints were resolved directly against primary
GitHub and Hugging Face APIs prior to writing this spec (catching and correcting an inherited
external-doc typo where the SuperMat GitHub repository lives at `hyj542682306/SuperMat` rather
than `oyiya/SuperMat`, while its weights live on Hugging Face at `oyiya/SuperMat`):

| Component ID | Upstream Repository / Hub ID | 40-Hex Commit / Revision | Code / Weights SPDX | Local Cache / Subprocess Isolation |
|---|---|---|---|---|
| `marigold_repo` | `https://github.com/prs-eth/Marigold` | `2bfbdeae5d10a50b71f1ba20c865d46e480f6010` | `Apache-2.0` | `os_subprocess_only` |
| `marigold_iid_lighting_v1_1` | `prs-eth/marigold-iid-lighting-v1-1` | `08c3930bb641abf786ba44ce92547507ebefbc16` (`unet/diffusion_pytorch_model.fp16.bin` `a42c8be9162156dda165e1573a9b5ecaf5b65080ee5f3e834ae53871ea0a1ce4`) | `Apache-2.0` / `OpenRAIL++` | `os_subprocess_only` (local or Comfy Cloud `MarigoldV2PostProcess`) |
| `marigold_iid_appearance_v1_1` | `prs-eth/marigold-iid-appearance-v1-1` | `e7280a0a0fc5a0df0b36050882b3d8b77da22fd9` (`unet/diffusion_pytorch_model.fp16.bin` `dcc12337003d89bfb838dea857b4234de80fd8d33e21b8270bfdd6d92b424a34`) | `Apache-2.0` / `OpenRAIL++` | `os_subprocess_only` |
| `supermat_repo` | `https://github.com/hyj542682306/SuperMat` | `4fe25bc6cb8cb7a3ed81ce74512f760dd33f80f4` | `MIT` | `os_subprocess_only` |
| `supermat_weights` | `oyiya/SuperMat` | `91ffb8edaf259a1e5bbcbcd53b702ad44d70b709` (`supermat_mv.pth` `fa700419d159dd50cb8e7dd67549f5a141a70451f41133f5524af93535ce1d82`, `uv_refine_bc.pth` `9f633f68d7a398b11fcb6953688d3b135bd06b7b16481454c2fa29e1667c123e`, `uv_refine_rm.pth` `485b14e30031275b2247e0923252dd3acf6beb2590cc43b23e76e86494c554cc`) | `MIT` / `MIT` | `os_subprocess_only` |
| `siglip2_so400m_384` | `google/siglip2-so400m-patch14-384` | `e8e487298228002f3d8a82e0cd5c8ea9c567f57f` (`model.safetensors` `9f4f4a49f908ef0c979bce8ff5a5c0e88882dc6c5dc4304387cbbd152558e2c2`) | `Apache-2.0` / `Apache-2.0` | `os_subprocess_only` (**cached locally** in `$FACET_MODELS/hf-cache`) |
| `florence2_large` | `florence-community/Florence-2-large` | `4271c66b88cdbc05735372ec13b2360108de5317` (`model.safetensors` `7715423d6549bf1e71188bdd84f4ac960cc0597886af24a5ef7b66f128660685`) | `MIT` / `MIT` | `os_subprocess_only` (**cached locally** in `$FACET_MODELS/hf-cache`) |
| `sam2_repo` & `sam2_1_hiera_large` | `https://github.com/facebookresearch/sam2` / `facebook/sam2.1-hiera-large` | `2b90b9f5ceec907a1c18123530e92e794ad901a4` / `665f8e2ad61cf5f53d65644ff27c8ee525124610` (`model.safetensors` `dc407dce21301fd94abb395c5099b4f2c455fdc8a8f261ac3d0ea6d4cd197230`) | `Apache-2.0` / `Apache-2.0` | `os_subprocess_only` |
| `geosam2_repo` | `https://github.com/VAST-AI-Research/GeoSAM2` | `b5de23c60ab487d407b623d394a1614f9714761c` | `Apache-2.0` | `os_subprocess_only` |

### Enumerated 3-HDRI CC0 lighting corpus

Checked against Blender `5.2.0`'s primary `datafiles/studiolights/world/license.txt` (`CC0-1.0`,
Greg Zaal / Poly Haven) and local `$FACET_MODELS/hdri/`:
1. **HDRI 1 (`5500K` Neutral Studio):** `studio_kontrast_04_4k.exr` (`CC0-1.0`) / Blender `studio.exr` (`studio_small_01`, `0 deg` yaw).
2. **HDRI 2 (`16:1` Grazing Sun):** Blender `sunrise.exr` (`spruit_sunrise`, `CC0-1.0`, `65 deg` grazing azimuth).
3. **HDRI 3 (`180 deg` Warm Backlit Rim):** Blender `sunset.exr` (`venice_sunset`, `CC0-1.0`, rotated `180 deg` behind subject).

---

## 3. Experimental arms and deliverable instruments

### Arm `A0` (Baseline `v0.13.0` control)
- `tools/albedo_delight.py --preset auto_character` (`sigma_frac = 0.06`, `strength = 0.65`,
  `highlight_knee = 0.82`) followed by `tools/pbr_calibrate.py --preset auto_character`
  (`min_roughness = 0.52`, `gamma = 0.85`).

### Arm `A1` (Slice 2 instruments)
1. **`tools/intrinsic_svbrdf_fuse.py`** (pure-Python + NumPy + SciPy + Pillow default hermetic
   solver, plus `os_subprocess_only` adapters for `marigold_iid`, `supermat`, and
   `comfy_tatami` pre-computed / cloud AOV plates):
   - **Provisional conductor mask $m_c \in [0, 1]$:** Smoothstep over `metallic` in `[0.30, 0.55]`
     from embedded `metallicRoughnessTexture.b * metallicFactor` (or input metallic AOV),
     splitting texels into a **dielectric path** ($1 - m_c$: removes cast diffuse shading $S$
     and achromatic specular residual $R$) and a **conductor path** ($m_c$: preserves metal
     `F0` chromaticity vector $\mathbf{c} / Y$ and normalizes only macro-illumination exposure
     drift without highlight-knee desaturation).
   - **Edge-preserving $O(N)$ guided filter:** Linear-time He et al. RGB/luma box-filter
     guided upsampling ($\epsilon_g$ regularization, radius proportional to chart/image scale)
     against full-resolution linear RGB guide $\mathbf{I}_{\text{lin}}$, replacing isotropic
     Gaussian blur so shading ratios never bleed across dark-to-light albedo steps.
   - **Inverse-variance ensemble uncertainty weighting:** Multi-scale / multi-view intrinsic
     estimates $\{S_k\}_{k=1}^K$ fuse via pixelwise variance $\sigma_{\text{ens}}^2(x) = \text{Var}_k(S_k(x))$
     and reliability weight $w_u(x) = \sigma_0^2 / (\sigma_{\text{ens}}^2(x) + \sigma_0^2)$
     rather than fixed scalar blend weights, attenuating delighting automatically where
     intrinsic ambiguity is high.
   - **Domain-anchored SVBRDF fusion:** Anchors roughness (`G`) and metallic (`B`) per material
     domain to 3D `metallicRoughnessTexture` medians while sharpening eroded metallic transitions
     away from muddied `[0.15, 0.85]` mid-band plateaus.
2. **`tools/segment_3d_materials.py`** across the **13-class canonical taxonomy**:
   `skin`, `eye_cornea`, `eye_iris_sclera`, `mucosa`, `enamel`, `hair_fur`, `cloth_matte`,
   `velvet_wool`, `silk_anisotropic`, `leather`, `metal`, `chitin_iridescent`, `unknown`.
   - **Deterministic anatomical pre-binding:** Consumes `asset.extras.semantic_binding_v1` (478
     facial landmarks, oral-pocket / eyeball mesh topology, and material names) to bind
     `eye_cornea`, `eye_iris_sclera`, `mucosa`, `enamel`, and cranial `skin` deterministically
     before statistical voting.
   - **Distinct outer-garment vs inner-lining double-wall preservation:** Evaluates signed
     surface normals and `detect_dc_solid_wall_pairs` (`tools/face_muscle_rig.py`) so opposing
     walls of a double-walled garment are excluded from cross-wall smoothing and can carry
     distinct outer vs inner classes (e.g. `velvet_wool` exterior vs `silk_anisotropic` lining).
   - **12-view azimuthal consensus + 3D dihedral Potts smoothing:** Renders a 12-yaw (`30 deg`
     spacing) orthographic triangle-ID ring, evaluates per-view class posteriors (`--vlm-backend
     deterministic` Bayesian Lab/SVBRDF/curvature prototypes for hermetic CI, or `--vlm-backend
     siglip2` subprocess zero-shot `google/siglip2-so400m-patch14-384` embeddings on local GPU),
     accumulates cosine-and-area-weighted 3D triangle posteriors, runs dihedral-angle-weighted
     Potts relaxation on the manifold triangle adjacency graph, assigns `unknown` wherever max
     posterior or top-2 margin falls below `--min-confidence`, emits a UV confidence diagnostic
     PNG, writes `asset.extras.material_domains_v1` (plus optional `--split-primitives`), and
     honors `--overrides-json` deterministic manual overrides.
3. **Calibrated PBR Diagnostics `D1-D4` (`tools/charter_preflight.py --report-pbr-diagnostics`):**
   - **`D1 (P1-A)` AO-albedo linear-luminance correlation:** Area-weighted Pearson $r(\text{AO}, Y_{\text{lin}})$
     per non-black domain (median $Y_{\text{lin}} \ge 0.08$), reporting $r$, covariance numerator,
     standard-deviation denominators, median $Y_{\text{lin}}$, and valid texel count separately.
   - **`D2 (P1-B)` Dielectric specular hotspot blob inventory:** Total hotspot texels, valid
     dielectric denominator texels, area fraction, and largest 8-connected blob size where
     $Y_{\text{lin}} > 0.85 \land S_{\text{hsv}} < 0.12 \land \text{metallic} < 0.15$ on
     non-emissive materials.
   - **`D3 (P2-A)` Dielectric linear Rec.709 luminance quantiles:** Area-weighted `p01`, `p50`,
     `p99` over valid dielectric texels (`metallic < 0.15`), reported per domain and globally.
   - **`D4 (P2-B)` Eroded metallic bimodality mid-band inventory:** After 2-texel morphological
     erosion of metallic/dielectric transition boundaries, counts interior texels falling in
     the non-physical mid-band $\text{metallic} \in [0.15, 0.85]$, reporting mid-band count,
     eroded interior denominator count, and largest connected mid-band component.

---

## 4. Enumerated 7-asset benchmark corpus

1. `warden_hero_2027_master.glb` (`hero_face_hands`, 13 materials, 20 textures, 478-pt `semantic_binding_v1`)
2. `drell_knight_2027_master.glb` (`biped_armored`, `23,999` tris, 2K baked `Warp` PBR)
3. `mage_trellis2_2027_master.glb` (`biped_cloth`, `27,996` tris, 2K `TRELLIS.2` O-Voxel PBR)
4. `arachnid_8leg_sprint86_multiclip.glb` (`multi_limb_exotic:arachnid`, dark chitin exoskeleton)
5. `obsidian_jackal_v1_clean.glb` (`quadruped`, dark obsidian hide and claws)
6. `bronze_wyrm_v1_clean.glb` (`multi_limb_exotic:serpentine`, metallic bronze conductor scales)
7. `ash_gargoyle_v1_clean.glb` (`winged_beast`, matte mineral/stone hide)

---

## 5. Blind pre-registered predictions (`P1-P5`)

All five predictions below are written blind before Slice 2 tool code or benchmark runs exist,
with denominators fixed across arms so no intervention can game its own metric:

- **P1 (Conductor `F0` chromaticity retention vs dielectric shadow removal):** On a synthetic
  lit test fixture pairing shadowed dielectric cloth ($Y_{\text{lin}} = 0.22 \pm 0.11$ shadow/glare)
  with gold conductor trim ($F_0 = (1.00, 0.77, 0.34)$ linear, metallic $= 0.95$, bright
  reflection peak $0.96$), `A0` (`albedo_delight.py`) will shift gold conductor `CIE76 Delta E_ab`
  relative to ground-truth unlit `F0` by **`> 4.5 dE`**, whereas `A1` (`intrinsic_svbrdf_fuse.py`)
  will hold conductor `Delta E_ab <= 2.0 dE` while cutting dielectric linear-luminance standard
  deviation across the fixed dielectric texel mask by **`>= 35%`**.
- **P2 (Fixed-denominator `D1` & `D2` movement across the 7-asset studio corpus, zero dark-chitin
  evasion):** Evaluated against each asset's **pre-intervention** baked `AO` map and fixed valid
  dielectric texel mask, `A1` will reduce $|r(\text{AO}, Y_{\text{lin}})|$ relative to `Raw` on
  at least **`5 of 7`** corpus assets, cut `D2` dielectric hotspot texel count by **`>= 50%`**
  on every asset with `>= 100` raw hotspot texels, and keep `arachnid_8leg` median linear
  luminance `<= 0.12` (confirming dark exoskeletons are neither artificially brightened nor
  relabeled to dodge a luminance check).
- **P3 (Edge-preserving guided filter vs `A0` Gaussian boundary halo):** Across a synthetic
  1-texel step edge between dark wool ($Y_{\text{lin}} = 0.04$) and fair skin ($Y_{\text{lin}} = 0.36$)
  under a smooth low-frequency illumination gradient ($0.65\times \to 1.35\times$), `A0`'s
  isotropic Gaussian ratio produces a step-edge halo overshoot **`> 0.045`** linear luminance
  units within `8 px` of the seam, whereas `A1`'s guided filter holds step-edge overshoot
  **`<= 0.012`** linear luminance units.
- **P4 (13-class anatomical pre-binding, double-wall lining separation, and `SigLIP 2` consensus):**
  On `warden_hero_2027_master.glb`, `segment_3d_materials.py` will identify **`>= 5`** distinct
  non-empty classes (including `skin`, `eye_iris_sclera`, `enamel`/`mucosa`, `cloth_matte`/`velvet_wool`,
  `leather`, and `metal`) with **`< 15%`** `unknown` triangle area; and on a `5 mm` back-to-back
  double-wall garment fixture (outer crimson wool vs inner charcoal silk lining), per-side class
  purity will remain **`>= 95.0%`** after dihedral Potts smoothing.
- **P5 (3-HDRI Blender `5.2.0` Cycles relight integrity):** Across all rendered `Raw | A0 | A1`
  turntable panels under the 3 CC0 HDRIs (`5500K` Studio, `16:1` Grazing Sun, `180 deg` Warm
  Backlit Rim), `32-bit` float OpenEXR renders will contain **`0` `NaN`/`Inf` pixels**, and
  cross-HDRI normalized diffuse-albedo chromaticity spread on `A1` will not exceed `A0` while
  avoiding conductor blowout/desaturation; visual quality judgment is reserved exclusively for
  the Director's eye on the full-size contact sheet.
