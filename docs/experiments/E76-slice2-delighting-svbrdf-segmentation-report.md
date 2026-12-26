# E76 - 2027 Slice 2 Report: Conductor-Aware Multi-View Delighting, SVBRDF Fusion, 13-Class 3D Material Segmentation, and Calibrated PBR Diagnostics (D1-D4)

**Type:** post-execution empirical report against the pre-registered [E76 specification](E76-slice2-delighting-svbrdf-segmentation-spec.md) (`d0e16e7`).
Per repository discipline, `docs/experiments/E76-slice2-delighting-svbrdf-segmentation-spec.md` and
`PIPELINE_STACK.json` Slice 2 primary-source pins were committed at `d0e16e7` before authoring
`tools/intrinsic_svbrdf_fuse.py`, `tools/segment_3d_materials.py`, `D1-D4` extensions in
`tools/charter_preflight.py`, or `tests/test_t135_slice2_delighting_svbrdf_and_13class_segmentation.py`.

**Date:** 2026-12-26 | **Pre-registered spec commit:** `d0e16e7` | **Tool baseline commit:** `1f8a922` | **Package version:** `0.13.0`

---

## 1. Summary of instruments built

1. **`tools/intrinsic_svbrdf_fuse.py`** (`--preset {auto_2027,gentle_2027,aggressive_2027}`,
   `--backend {geometric_sh,external_aov,subprocess_cmd}`):
   - **Provisional conductor split (`m_c` in `[0, 1]` over `[0.30, 0.55]`):** Separates dielectric
     texels (`1 - m_c`, full shading-ratio division plus Shafer dichromatic specular hotspot
     inpainting from normalized neighborhood convolutions) from metallic conductor texels (`m_c`,
     preserving exact `F0` chromaticity `c / Y` and `p60` reflectance anchoring without highlight-knee
     roll-off).
   - **Physical O-Voxel pseudo-metallic de-biasing (`debias_ovoxel_pseudo_metallic`):** Neural 3D
     appearance heads (`TRELLIS.2` O-Voxel) frequently drive `metallic -> 0.61..1.00` alongside
     `roughness -> 0.74..0.996` on dark matte cloth, hide, stone, or chitin (`Y_lin < 0.10`),
     collapsing glTF diffuse reflectance `c_diff = baseColor * (1 - metallic)` toward zero. Unless
     an asset or material carries explicit conductor semantics, `debias_ovoxel_pseudo_metallic`
     attenuates high-metallic / ultra-rough / low-`F0` texels back to dielectric while sharpening
     true interior metallic domains around `0.425` (`gain = 24.0`, preserving `2 px` transition rims)
     and tempering `0.996` O-Voxel roughness saturation on genuine weathered conductors.
   - **Log-RGB `O(N)` 3-channel guided filter + unit-exponent inverse-variance ensemble:** Solves
     edge-stopped 4-neighbor plateau log-shading ratios `{S_k}` at three diffusion scales (`14`,
     `34`, `72` Jacobi iterations on a `<= 192 px` coarse grid), upsamples `log(S_k)` against
     `log(max(I_lin, 1e-4))` via an analytic `3x3` cofactor He et al. RGB guided filter, combines
     optional unit-exponent baked `AO / median(AO)` and external AOV shading plates (`Marigold-IID`,
     `SuperMatMV`, or Comfy Cloud `Tatami`), and weights delighting by pixelwise reliability
     `w_u = sigma_0^2 / (Var_w(S_k) + sigma_0^2)`.
2. **`tools/segment_3d_materials.py`** (13-class canonical taxonomy: `skin`, `eye_cornea`,
   `eye_iris_sclera`, `mucosa`, `enamel`, `hair_fur`, `cloth_matte`, `velvet_wool`,
   `silk_anisotropic`, `leather`, `metal`, `chitin_iridescent`, `unknown`):
   - **Anatomical pre-binding:** Consumes `asset.extras.semantic_binding_v1` (`478` FaceLandmarker V2
     points), mesh/material topology, and `KHR_materials_transmission` to lock `eye_cornea` (including
     tear-meniscus `lacrimal` layers), `eye_iris_sclera`, `enamel`, `mucosa`, and facial `skin`.
   - **Vectorized 12-view Z-buffer + double-wall isolation:** Rasterizes a 12-yaw (`30 deg`)
     orthographic triangle-ID ring (vectorized sub-pixel Z-buffer splatting + exact multi-pixel
     barycentric fill), fuses `--vlm-backend deterministic` CIELAB/SVBRDF log-odds (including dark
     velvet `C*_ab / max(L*, 10)` saturation) with optional `--vlm-backend siglip2` (`os_subprocess_only`
     offline `google/siglip2-so400m-patch14-384` zero-shot posteriors), builds a vectorized 64-bit
     edge-hash triangle graph that refuses edges with `dot(n_i, n_j) <= 0.05` across opposing
     double-walled garments, runs dihedral Potts relaxation, falls back to `unknown` below
     `--min-confidence` / `--min-margin` (never routing dark mystery patches into `chitin_iridescent`),
     honors `--overrides-json`, writes `_MATERIAL_DOMAIN` + `asset.extras.material_domains_v1`, and
     emits vectorized `1024x1024` UV confidence PNGs.
3. **Non-halting PBR diagnostics `D1-D4` (`tools/charter_preflight.py --report-pbr-diagnostics`):**
   - `D1`: Area/texel Pearson `r(AO, Y_lin)` on non-black dielectric domains (`median Y_lin >= 0.08`),
     reporting covariance numerator, standard-deviation denominators, median `Y_lin`, and count.
   - `D2`: Non-emissive dielectric specular hotspot inventory (`Y_lin > 0.85` and `S_hsv < 0.12`
     and `metallic < 0.15`), reporting hotspot texels, dielectric denominator, fraction, and max
     8-connected blob.
   - `D3`: Dielectric linear Rec.709 luminance quantiles (`p01`, `p50`, `p99`, `mean`) over
     `metallic < 0.15` after excluding unmapped `(0, 0, 0)` UV-gutter pixels on a `<= 1024x1024`
     zero-dilation UV triangle mask.
   - `D4`: 2-texel eroded interior metallic mid-band (`[0.15, 0.85]`) count, eroded denominator,
     area fraction, and largest connected mid-band component.
4. **Hermetic regression suite `tests/test_t135_slice2_delighting_svbrdf_and_13class_segmentation.py`:**
   - `5` hermetic tests (`2.83 s` normal interpreter, `2.81 s` under `python -O`), moving the
     repository collector from `1,619` total / `1,562` hermetic to `1,624` total / `1,567` hermetic.

---

## 2. Pre-registered prediction scorecard (`P1-P5`)

No pre-registered threshold or band in `d0e16e7` was retuned after execution. Every sub-clause is
scored directly against `e76_slice2_benchmark_receipt.json`:

| ID | Pre-registered prediction (`d0e16e7`) | Measured outcome (`1f8a922`) | Status |
|---|---|---|---|
| **P1** | Gold conductor `Delta E_ab > 4.5 dE` on `A0` vs `<= 2.0 dE` on `A1`, and fixed-mask dielectric `Y_lin` std drop `>= 35%` on `A1`. | `A0` gold shift = **`22.1640 dE`** (`> 4.5`); `A1` gold shift = **`1.9434 dE`** (`<= 2.0`); fixed-mask dielectric `Y_lin` std dropped **`91.37%`** (`0.097072 -> 0.008375`, vs `A0` `0.058695`); `441` glare texels repaired (`p1_conductor_vs_dielectric_strip.png`). | **CONFIRMED** |
| **P2** | Fixed pre-intervention `AO` + fixed mask `|r(AO, Y_lin)|` reduced on `>= 5 of 7` assets; `>= 50%` `D2` hotspot cut on every asset with `>= 100` raw hotspots; `arachnid_8leg` median `Y_lin <= 0.12`. | `|r(AO, Y_lin)|` reduced on **`6 of 7`** assets (`bronze_wyrm` had only `66` non-conductor texels -> `r = null`); `arachnid_8leg` `A1` median `Y_lin` = **`0.007951`** (`<= 0.12`). Once unmapped `(0, 0, 0)` UV gutters were excluded, `0` corpus assets had `>= 100` raw `D2` hotspots (`warden_hero` had `30` raw -> `29` `A0` -> **`0` `A1`, `100.0%` cut**), making the `>= 100`-hotspot corpus sub-clause **vacuously satisfied** (tested non-vacuously on `P1` `441` hotspots and `T135` seeded-bad control). | **CONFIRMED** *(1 sub-clause vacuous on corpus; disclosed)* |
| **P3** | `1 px` step edge (`0.04` dark wool vs `0.36` fair skin under `0.65x -> 1.35x` gradient): `A0` Gaussian seam overshoot `> 0.045` vs `A1` guided filter `<= 0.012` within `8 px`. | `A0` Gaussian seam overshoot = **`0.09004`** linear luminance (`> 0.045`); `A1` log-RGB guided filter seam overshoot = **`0.00538`** (`<= 0.012`, `16.7x` reduction; `p3_step_edge_halo_strip.png`). | **CONFIRMED** |
| **P4** | `warden_hero` `>= 5` active physical classes with `< 15%` `unknown` area; `5 mm` double-wall coat outer/inner purity `>= 95.0%` after Potts smoothing. | `warden_hero` active physical classes = **`11`** (`cloth_matte`, `velvet_wool`, `hair_fur`, `metal`, `skin`, `leather`, `silk_anisotropic`, `mucosa`, `enamel`, `eye_iris_sclera`, `eye_cornea`); `unknown` area = **`1.933%`** deterministic / **`2.019%`** `SigLIP 2` (`99.733%` vertex agreement); `5 mm` double-wall (`256` DC pairs) outer `velvet_wool` = **`100.0%`** (`128/128`), inner `silk_anisotropic` = **`100.0%`** (`128/128`). | **CONFIRMED** |
| **P5** | Across all 3-HDRI Blender `5.2.0` Cycles `32-bit` OpenEXR renders, `0` `NaN`/`Inf` pixels and cross-HDRI figure chromaticity spread on `A1 <= A0`; visual quality reserved for the Director's eye. | Across all **`43`** `800x800` `32-bit` float OpenEXR renders (`27.52M` `RGBA32F` pixels), **`0` `NaN`** and **`0` `Inf`** pixels; cross-HDRI `(r, g)` RMS chromaticity spread is lower on `A1` than `A0` and `Raw` on all three 3-HDRI subjects (`warden_hero` `0.059661` vs `0.061908`, `mage_trellis2` `0.049712` vs `0.051181`, `drell_knight` `0.034239` vs `0.036715`). Photoreal `Raw | A0 | A1` sheet (`slice2_2027_3hdri_comparison_sheet.png`) is strictly separated from the unlit colorblind-safe Okabe-Ito/Tol false-color domain sheet (`slice2_2027_13class_false_color_domains_sheet.png`). | **CONFIRMED** *(numeric; visual acceptance is the Director's)* |

---

## 3. Defects caught during execution and kept in the record

Three empirical findings surfaced while running the instruments against the 7 real studio GLBs and
are recorded in place rather than smoothed over:

1. **Coarse `256x256` dilated UV-mask gutter bleed (`charter_preflight.py` / `intrinsic_svbrdf_fuse.py`):**
   An initial `256x256` UV chart mask dilated by `2` cells expanded UV island boundaries by up to
   `32` texels on `4096x4096` atlases (`arachnid_8leg`, `warden_hero`). Because unwritten atlas
   gutters carry `(R, G, B) = (0, 0, 0)` in both `baseColor` and `ORM` (`metallic = 0.0 < 0.15`),
   `diel_mask` initially admitted `1.02M-2.83M` black gutter pixels and reported `D3 p50 = 0.0`.
   Switching to a `<= 1024x1024` zero-dilation UV triangle rasterizer and excluding uninitialized
   zero-buffer texels `(max(baseColor) == 0) & (max(ORM) == 0)` eliminated the gutter contamination
   (`0f6236a`).
2. **`TRELLIS.2` O-Voxel diffuse-absorption metallic degeneracy on dark dielectrics:**
   Direct triangle-centroid sampling across the raw corpus exposed that `TRELLIS.2` O-Voxel exports
   `metallic p50 = 0.612` (`R_p50 = 0.867`) on `mage_trellis2`, `0.714` (`R_p50 = 0.745`) on
   `ash_gargoyle`, and `0.996` (`R_p50 = 0.937-0.984`) on `obsidian_jackal` and `arachnid_8leg` --
   abusing `metallic -> 1` to darken `c_diff = baseColor * (1 - metallic)` on surfaces with
   `Y_lin < 0.05` and matte roughness `> 0.74`. Under unmodified `D2/D3` (`metallic < 0.15`),
   `A0` (`pbr_calibrate.py`, gated at `metallic < 0.45`) left `1,296,948` and `1,513,095` `D4`
   mid-band metallic texels untouched on `mage_trellis2` and `ash_gargoyle`. Adding physical
   `debias_ovoxel_pseudo_metallic` in `A1` recovered `954,146` dielectric texels on `mage_trellis2`
   (`D4` mid-band `1,296,948 -> 80,372`, `-93.8%`), `248,089` on `ash_gargoyle` (`D4` `1,513,095 -> 111,512`,
   `-92.6%`), `1,684,674` on `obsidian_jackal`, and `9,666,606` on `arachnid_8leg`, while keeping
   `drell_knight` (`M_p50 = 0.941`, `R_p50 = 0.325`, `Y_p50 = 0.474`, `D4` `135,658 -> 0`) and
   `bronze_wyrm` (`99.9998%` `metal`, `D4 = 0`) on the conductor path.
3. **`O(T^2)` ball-tree query and `AO^0.40` ensemble-variance penalty (`3804b27`, `1f8a922`):**
   - `face_muscle_rig.detect_dc_solid_wall_pairs` (`query_ball_tree` at `12 mm`) scales quadratically
     when vertex spacing drops below `1 mm` (`726,440` triangles on `warden_hero`, `994,419` on
     `arachnid_8leg`). Replacing the ball-tree with a bounded `k=6` `cKDTree` centroid query,
     64-bit integer edge-hash sorting, and vectorized sub-pixel 12-view Z-buffer splatting brought
     726k-triangle `warden_hero` segmentation to `14.73 s` (`14.92 s` on 994k-triangle `arachnid_8leg`).
   - Raising `AO / median(AO)` to `ao_prior_weight = 0.40` *before* computing unweighted ensemble
     variance created artificial scale disagreement against unit-exponent shading ratios `{S_k}`,
     dropping `w_u` to `0.43` at strong shadow extremes; moving `ao_prior_weight` into the weighted
     ensemble mean/variance on unit-exponent `AO / median(AO)` restored `w_u >= 0.97` where `AO`
     agrees with `{S_k}` (`1f8a922`).

---

## 4. Seven-asset corpus measurements (`Raw` vs `A0` vs `A1`)

### 4.1 Fixed-denominator `P2` evaluation (pre-intervention `AO` and fixed evaluation mask)

| Asset (`archetype`) | Input `SHA-256` (prefix) | Fixed eval texels | `r(AO_pre, Y_lin)` `Raw` -> `A0` -> `A1` | `|r|` reduced (`A1 < Raw`) | Fixed `D2` hotspots `Raw` -> `A0` -> `A1` | Fixed median `Y_lin` `Raw` -> `A0` -> `A1` | `A1` runtime (s) |
|---|---|---:|---|---:|---|---:|---:|
| `warden_hero` (`hero_face_hands`) | `68019bc219e7` | `25,924,031` | `+0.012488 -> +0.018268 -> +0.003668` | **Yes** (`-70.6%`) | `30 -> 29 -> 0` (`-100.0%`) | `0.034988 -> 0.035368 -> 0.035515` | `150.02` |
| `drell_knight` (`biped_armored`) | `704b04b1c227` | `1,778,740` *(conductor)* | `+0.347106 -> +0.321582 -> +0.346104` | **Yes** (`-0.3%`, conductor preserved) | `0 -> 0 -> 0` | `0.433446 -> 0.433446 -> 0.433855` | `11.33` |
| `mage_trellis2` (`biped_cloth`) | `a30e6aef7708` | `929,754` | `+0.238232 -> +0.241868 -> +0.118611` | **Yes** (`-50.2%`) | `0 -> 0 -> 0` | `0.025445 -> 0.026650 -> 0.027618` | `13.66` |
| `arachnid_8leg` (`multi_limb_exotic:arachnid`) | `6f9b573a7329` | `9,712,223` | `+0.017489 -> +0.016975 -> +0.008765` | **Yes** (`-49.9%`) | `0 -> 0 -> 0` | `0.007912 -> 0.008063 -> 0.007951` | `71.32` |
| `obsidian_jackal` (`quadruped`) | `7cfeeb823014` | `1,710,392` | `+0.083101 -> +0.084848 -> +0.054632` | **Yes** (`-34.3%`) | `0 -> 0 -> 0` | `0.014398 -> 0.014774 -> 0.014398` | `17.08` |
| `bronze_wyrm` (`multi_limb_exotic:serpentine`) | `64a3cffec1ce` | `66` *(99.9998% metal)* | `null -> null -> null` | **No** *(pure metal control)* | `0 -> 0 -> 0` | `0.000000 -> 0.000000 -> 0.000000` | `14.38` |
| `ash_gargoyle` (`winged_beast`) | `d0e135b99795` | `249,716` | `+0.053875 -> -0.056489 -> +0.023580` | **Yes** (`-56.2%`) | `0 -> 0 -> 0` | `0.006800 -> 0.006833 -> 0.007146` | `15.91` |

### 4.2 Unmodified per-GLB `D1-D4` diagnostics (`charter_preflight.py --report-pbr-diagnostics`)

Reporting unmodified `D2` dielectric denominator (`metallic < 0.15`) and `D4` eroded mid-band
metallic (`[0.15, 0.85]`) counts directly exposes how `A1` resolves `O-Voxel` metallic pollution
that `A0` leaves untouched:

| Asset | `D2` dielectric texels (`Raw` / `A0` / `A1`) | `D2` hotspots (`Raw` / `A0` / `A1`) | `D3` `p50` linear luma (`A1`) | `D4` eroded mid-band `[0.15, 0.85]` texels (`Raw` / `A0` / `A1`) |
|---|---|---|---|---|
| `warden_hero` | `25,077,648` / `25,077,648` / `25,248,209` | `30` / `29` / **`0`** | `0.035514` (`p99 = 0.429915`) | `603,006` / `603,006` / **`115,660`** (`-80.8%`) |
| `drell_knight` | `0` / `0` / `0` *(100% forged steel)* | `0` / `0` / `0` | `null` *(conductor)* | `135,658` / `135,658` / **`0`** (`-100.0%`) |
| `mage_trellis2` | `876` / `876` / **`954,146`** | `0` / `0` / `0` | `0.028176` (`p99 = 0.073253`) | `1,296,948` (`91.9%`) / `1,296,948` / **`80,372`** (`6.0%`, `-93.8%`) |
| `arachnid_8leg` | `307,501` / `307,501` / **`9,666,606`** | `0` / `0` / `0` | `0.007912` (`p99 = 0.512365`) | `218,123` / `218,123` / **`70,953`** (`-67.5%`) |
| `obsidian_jackal` | `719` / `719` / **`1,684,674`** | `0` / `0` / `0` | `0.014138` (`p99 = 0.058792`) | `0` *(raw M=0.996)* / `0` / `17,410` (`1.2%` rim) |
| `bronze_wyrm` | `66` / `66` / `66` *(conductor scales)* | `0` / `0` / `0` | `0.000000` *(conductor)* | `0` / `0` / **`0`** |
| `ash_gargoyle` | `231` / `231` / **`248,089`** | `0` / `0` / `0` | `0.007146` (`p99 = 0.020113`) | `1,513,095` (`100.0%`) / `1,513,095` / **`111,512`** (`9.1%`, `-92.6%`) |

---

## 5. 13-class 3D material segmentation (`deterministic` vs local GPU `SigLIP 2`)

| Asset | Triangles | Isolated DC wall pairs | Active physical classes (deterministic) | Area distribution (top domains) | `unknown` area | `SigLIP 2` (`so400m-384`) vertex agreement | Det / `SigLIP 2` time (s) |
|---|---:|---:|---|---|---:|---:|---:|
| `warden_hero` | `726,440` | `105,959` | **`11`**: `cloth_matte`, `velvet_wool`, `hair_fur`, `metal`, `skin`, `leather`, `silk_anisotropic`, `mucosa`, `enamel`, `eye_iris_sclera`, `eye_cornea` | `cloth_matte 55.44%`, `velvet_wool 21.60%`, `hair_fur 6.80%`, `metal 6.42%`, `skin 5.43%`, `leather 1.25%`, `silk_anisotropic 0.46%`, `mucosa 0.44%`, `enamel 0.16%`, `eye_iris_sclera 0.055%`, `eye_cornea 0.002%` | **`1.933%`** (`2.019%` `SigLIP 2`) | **`99.733%`** | `14.51` / `26.40` |
| `drell_knight` | `23,999` | `60` | **`1`**: `metal` | `metal 100.00%` | **`0.000%`** | **`100.000%`** | `1.53` / `12.51` |
| `mage_trellis2` | `27,996` | `7,162` | **`2`** det / **`3`** `SigLIP 2` (`+skin 0.87%`) | `cloth_matte 65.82%` (`64.99%` `SigLIP 2`), `metal 33.93%` (`33.42%` `SigLIP 2`), `skin 0.0% -> 0.87%` (`SigLIP 2`) | **`0.258%`** (`0.721%` `SigLIP 2`) | **`99.341%`** | `1.91` / `12.65` |
| `arachnid_8leg` | `994,419` | `72,405` | **`4`**: `cloth_matte`, `chitin_iridescent`, `metal`, `hair_fur` | `cloth_matte 66.31%`, `chitin_iridescent 15.96%`, `metal 10.35%`, `hair_fur 7.15%` | **`0.233%`** (`0.245%` `SigLIP 2`) | **`99.982%`** | `14.02` / `25.82` |
| `obsidian_jackal` | `176,864` | `72,472` | **`2`**: `hair_fur`, `metal` | `hair_fur 80.46%`, `metal 19.08%` | **`0.454%`** | *(not run)* | `5.91` / `--` |
| `bronze_wyrm` | `168,739` | `74,336` | **`1`**: `metal` | `metal 100.00%` | **`0.0002%`** | *(not run)* | `3.41` / `--` |
| `ash_gargoyle` | `174,345` | `86,548` | **`4`**: `metal`, `cloth_matte`, `velvet_wool`, `hair_fur` | `metal 66.28%`, `cloth_matte 32.69%` | **`1.021%`** | *(not run)* | `3.89` / `--` |

*Taxonomy boundary noted for Slice 3/4:* Single-material neural creature meshes without mineral/matte-carapace
subclasses (`arachnid_8leg` matte abdomen segments at `R = 0.98`, `ash_gargoyle` matte stone/iron wing hide)
map non-glossy matte dielectric regions to `cloth_matte` (`67.27%` and `32.69%`) while routing lower-roughness
carapace plates to `chitin_iridescent` (`16.33%`) and high-`F0` crests to `metal`. On single-atlas `mage_trellis2`,
`SigLIP 2` 12-view voting additionally separates `1.31%` facial/hand `skin` triangles from the shared `baked_mat_0`
atlas without 478-point facial landmarks.

---

## 6. Three-HDRI Blender `5.2.0` Cycles relit turntable suite (`P5`)

All `43` panels (`800x800`, `48` OptiX samples + denoising, `32-bit` float Linear OpenEXR + AgX PNG)
rendered cleanly across the 3 CC0 HDRIs (`studio_kontrast_04_4k.exr` `5500K` Neutral Studio at `0 deg`,
Blender `sunrise.exr` `16:1` Grazing Sun at `65 deg`, and Blender `sunset.exr` Warm Backlit Rim at `180 deg`):

- **OpenEXR numerical integrity:** `0` `NaN` pixels and `0` `Inf` pixels across `43 x 640,000 = 27,520,000`
  `RGBA32F` pixels (`e76_slice2_benchmark_receipt.json`).
- **Cross-HDRI figure `(r, g)` chromaticity RMS spread (`32-bit` Linear OpenEXR, figure-only `alpha > 0.5`):**
  - `drell_knight` (`90,543` figure px): `Raw 0.036710` | `A0 0.036715` | **`A1 0.034239`**
  - `mage_trellis2` (`101,390` figure px): `Raw 0.051196` | `A0 0.051181` | **`A1 0.049712`**
  - `warden_hero` (`296,460` figure px): `Raw 0.062040` | `A0 0.061908` | **`A1 0.059661`**
- **Visual presentation & painted-stubble disclosure (`E76.1` polish):**
  - Mixing a lit pastel domain-ID render directly into a photoreal `Raw | A0 | A1` row looks like a
    gamma-washed-out PBR render at overview zoom. The photoreal PBR sheet
    (`slice2_2027_3hdri_comparison_sheet.png`, `SHA-256: 625f36cd5e62a36ea082b9b56c2e0e5b2c0c27f76ce9338704a46883795dbc16`)
    is now strictly separated from the standalone unlit (`Emission 1.0`, `Closest` LUT, `Standard`
    view transform) colorblind-safe Okabe-Ito/Tol false-color domain sheet
    (`slice2_2027_13class_false_color_domains_sheet.png`, `SHA-256: c3c920eb80dda99591356dae3d5a6313d9eb5abee9c2538c581c6438764e9401`)
    with non-overlapping TrueType headers and a 13-class swatch legend.
  - On `warden_hero` `M_Face` (which lacks an `occlusionTexture` `AO` prior), `auto_2027` (`strength = 0.94`)
    softens painted 5-o'clock beard stubble (`Y_std: 0.0491 -> 0.0168`) while selective-metal guarding
    (`mean(M >= 0.45) < 0.45`) preserves blackened steel bracer cuffs/pauldrons and `dielectric_min_roughness = 0.28`
    avoids chalk-lifting dark wool and leather. Separating follicular/stubble pigment from skin shading
    belongs in **Slice 3 (`E77`)** alongside 478-landmark skin zones.
- **Packaged standalone evidence artifacts (off-git evidence bundle, `SHA-256` pinned):**
  - `slice2_2027_3hdri_comparison_sheet.png` (`2416x3820`, `SHA-256: 625f36cd5e62a36ea082b9b56c2e0e5b2c0c27f76ce9338704a46883795dbc16`)
  - `slice2_2027_13class_false_color_domains_sheet.png` (`1608x2602`, `SHA-256: c3c920eb80dda99591356dae3d5a6313d9eb5abee9c2538c581c6438764e9401`)
  - `e76_slice2_benchmark_receipt.json` (full per-asset, per-panel SHA-256 + `D1-D4` + `P1-P5` JSON receipt)
  - `p1_conductor_vs_dielectric_strip.png`, `p3_step_edge_halo_strip.png`
  - `closeup_2p5x_warden_hero_raw_vs_a0_vs_a1.png`, `closeup_2p5x_mage_trellis2_raw_vs_a0_vs_a1.png`, `closeup_2p5x_drell_knight_raw_vs_a0_vs_a1.png`
  - `uv_conf_13class_<asset>.png` (all `7` deterministic + `4` `SigLIP 2` `1024x1024` UV confidence maps)
  - `43` standalone `800x800` `cycles_800_<asset>_<arm>__<hdri>.png` panels.

---

## 7. Next boundary -> Slice 3 (`E77`, pre-register before tool code)

With `asset.extras.material_domains_v1` and `_MATERIAL_DOMAIN` now binding `skin`, `eye_cornea`,
`eye_iris_sclera`, `mucosa`, and `enamel` deterministically across `mesh_low` (and `A1` stripping
baked dielectric shadows/hotspots while preserving conductor `F0`), **Slice 3 (`E77`)** is ready
to pre-register:
1. Multi-extension glTF 2.0 biophysical skin (`KHR_materials_ior = 1.40`, `KHR_materials_specular`,
   sebaceous dual-lobe `KHR_materials_clearcoat`, thin-ear/nostril `KHR_materials_diffuse_transmission`
   gated strictly on closed-manifold `thickness` from `E75`, and `extras.facet_sss` engine profile).
2. Nyquist-clamped 478-landmark-zoned micro-normal pores (forehead/nose/cheek/lips/eyelids) +
   hemoglobin/melanin chromophore micro-variation without disturbing delit macro chromaticity.
3. Closed two-layer refractive `eye_cornea` (`IOR 1.376`) over concave `eye_iris_sclera` + tear-line
   meniscus (`M_LacrimalFluid`), judged side-by-side at `2.5x` facial close-up by the Director's eye.
