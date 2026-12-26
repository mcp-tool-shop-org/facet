# E75 - 2027 Slice 1 & 1.1: OpenGL +Y normals, final-UV tangents, double-wall Warp/Open3D baker, KTX2 DFD dual-GLB packer, and outside-channel Round 2 & Round 3 hardening

**Type:** retrospective build and outside-channel hardening report (**REPORTED, no spec**).
Following the [E73](E73-treatment-0-8-1-report.md) and [E74](E74-semantic-face-478-report.md)
precedent, there was no pre-registered experiment spec under `docs/experiments/` before
Slice 1 landed on `main` at commit `b546e87`
([PR #42](https://github.com/mcp-tool-shop-org/facet/pull/42), post-merge CI
[run 51884775235](https://github.com/mcp-tool-shop-org/facet/actions/runs/51884775235)),
and that omission is stated plainly rather than backdated. Future slices starting with
Slice 2 (`E76`) pre-register their `docs/experiments/E*-spec.md` before writing tool code.

**Provenance boundary:** Commit `b546e87` (`PR #42`) holds the initial Slice 1 landing only.
All Slice 1.1 Round 2 and Round 3 hardening instruments, tests (`tests/test_t134_slice1_hardening_manifold_ktx2_dfd_mikkt.py`),
the experimental Godot 4 post-import compensation helper (`tools/godot/facet_ktx2_srgb_post_import.gd`),
and this `E75` report were authored after `b546e87` on branch `feat/facet-2027-slice1-hardening`
(`PR #43`) and carry their own CI run on `PR #43` (PR `#42`'s CI run `51884775235` does not
cover the Slice 1.1 changes).

**Date:** 2026-12-25 | **Initial Slice 1 baseline:** `b546e87` (`PR #42`) | **Slice 1.1 branch:** `feat/facet-2027-slice1-hardening` (`PR #43`) | **Package version:** `0.13.0`

---

## 1. Slice 1 & Slice 1.1 instrument inventory

| Gate / Stage | Repository Path(s) | Responsibility & Refusal Contract (`exit 4`, `-O` safe) |
|---|---|---|
| **Gate S1: OpenGL `+Y` Normal Polarity** | `tools/hero_face_detail.py`, `tools/pbr_material_pack.py`, `tools/room_compiler.py`, `tools/ship_rig.py` | Replaced DirectX `-Y` Sobel green-channel negation (`ny = -gy`) with glTF 2.0 OpenGL `+Y` (`ny = +gy * strength`) across all four procedural normal emitters. Synthetic top-lit Blender `5.2.0` Cycles ramp/dome check (`tests/test_t133_slice1_2027_normals_tangents_bake_ktx2.py`) moves upper-slope RGB from `[128, 103, 252]` (crater) to `[128, 151, 252]` (dome). |
| **Gate S2: Final-UV `TANGENT (VEC4)` & Provenance** | `tools/mikktspace_tangents.py`, `tools/normalize_mesh.py`, `tools/charter_preflight.py`, 8 Blender export call-sites | Enabled `export_tangents=True` across Blender exporters, added `TANGENT.xyz` rotation in `normalize_mesh.py`, built pure-Python `tools/mikktspace_tangents.py` (`v_opengl = 1.0 - v_gltf`, lockstep attribute and morph-target mirrored-UV seam vertex splitting across single- and multi-primitive meshes), checks pre-existing tangents for finiteness/unit-length/`w in {-1, +1}`/`|n . t| <= 5e-3`, and records per-primitive `primitive_provenance` (`blender_mikktspace_c`, `preexisting_input_checked`, or `python_angle_weighted_tangent`). |
| **Gate S3: Closed Orientable 2-Manifold `KHR_materials_volume`** | `tools/bake_high_to_low_warp.py`, `tools/charter_preflight.py` | Evaluates the 3D-welded union of primitives sharing each `KHR_materials_volume` (`thicknessFactor > 0`) material via `check_closed_2_manifold()`, refusing open boundary edges (`count == 1`), `>2`-face non-manifold T-junction edges, non-manifold/bowtie vertices (vertex-link BFS fan count `> 1`), duplicate faces, and reversed-winding orientation conflicts. |
| **Gate S4: Reachable `bufferView` GC, Binary KTX2 DFD & SHA-256 Survival** | `tools/glb_compact.py`, `tools/dual_glb_pack.py`, `tools/charter_preflight.py` | Prunes unreachable `accessors`/`textures`/`images`/`bufferViews` and strips illegal `byteOffset` keys on `bufferView`-less sparse morph accessors (`0` orphaned `bufferViews`); packs lossless PNG `*_master.glb` alongside UASTC+RDO+Zstd-18 (`--uastc-rdo-m`) `*_ktx2.glb` with explicit `--assign-primaries bt709` (`srgb_color`) vs `--assign-primaries none` (`linear_normal`, `linear_data`), multiple-of-4 padding (or `--strict-ktx2-dimensions` refusal), binary KTX2 header + DFD checks (`check_ktx2_basisu_dfd`), `IEC 61966-2-1` linear-light `srgb_color` mip-1 PSNR comparator, `KHR_texture_basisu` in both `extensionsUsed` and `extensionsRequired`, and cryptographic `SHA-256` + metadata equality across all vertex attributes, index buffers, and morph targets. |
| **Gate S5: `IEC 61966-2-1` Linear Light & Finite EXR Renders** | `tools/glb_compact.py`, `tools/bake_high_to_low_warp.py`, `tools/pbr_material_pack.py`, `tools/charter_preflight.py`, `tools/hero_face_detail.py` | Applies piecewise `IEC 61966-2-1` `srgb_to_linear` (`0.04045` / `0.0031308` knee) before Rec.709 luminance calculations, high-to-low bilinear `baseColor` resampling, and `srgb_color` mip-1 reference downsampling (`0.5` linear black/white midpoint encodes to `188/255` sRGB rather than gamma-darkened `128/255`), and scans 32-bit float Cycles OpenEXR outputs for `0` `NaN`/`Inf` pixels. |
| **High-Poly Tap, `cubvh` MIT Pin, Double-Wall Baker & Experimental Godot sRGB Helper** | `tools/reconstruct_mesh.py`, `PIPELINE_STACK.json`, `tools/bake_high_to_low_warp.py`, `tools/face_muscle_rig.py`, `tools/godot/facet_ktx2_srgb_post_import.gd` | Adds `--save-highpoly` + smooth vertex-normal AO to `reconstruct_mesh.py`; pins pure-MIT `ashawkey/cubvh` PR `#34` (`da26f94bd27720a44951e66b75ae0ce93ebd4cc2`); runs 4-hop inward + 3-hop outward dual geometric/shading-normal raycasting on `NVIDIA Warp 1.20.1` CUDA BVH (`sm_120`) and `Open3D 0.20.0` Embree CPU with zero-backface fallback and 5-way hit accounting; welds 3D unique surface points inside `detect_dc_solid_wall_pairs` so UV/tangent seam splits leave `FACE_RIG:F5` invariant; and supplies an opt-in experimental Godot 4 post-import sRGB helper with documented 8-bit dark-level quantization limits. |

---

## 2. Outside-channel Round 2 & Round 3 findings closed in Slice 1.1 (`T134`)

1. **Baker nearest-triangle fallback could select a backface & hid negative `ndotl` behind `nz` clamp (`tools/bake_high_to_low_warp.py`):**
   - `_resolve_front_facing_fallback` initializes `best_col = -1` under `cand_dots > 0.0` so `all <= 0` candidates remain `hit_face = -1` (writing neutral OpenGL `+Y` normal `(0, 0, 1)`, neutral AO `1.0`, curvature `0.5`, thickness `1.0`); CPU Pass 2 matches GPU Pass 2's 3-hop outward rejection loop; and per-material receipts record `direct_inward_hits`, `outward_probe_hits`, `front_fallback_samples`, `all_backfacing_rejected_samples`, `unresolved_samples`, and pre-clamp signed `dot(N_high, N_low)`.
2. **Gate S3 checked `open_edges == 0` rather than full closed orientable 2-manifoldness (`tools/bake_high_to_low_warp.py`, `tools/charter_preflight.py`):**
   - `check_closed_2_manifold()` checks directed half-edges `(u -> v)` and undirected edge multiplicities plus vertex-link BFS triangle fans across the 3D-welded union of primitives sharing each `KHR_materials_volume` (`thicknessFactor > 0`) material, refusing open boundary edges, `>2`-face T-junction fins, bowtie vertices, duplicate faces, and reversed winding (`exit 4` under normal Python and `python -O`).
3. **KTX2 color primaries, multiple-of-4 dimensions, role-specific quality metrics, linear-light mip-1 comparator, and byte inventory (`tools/dual_glb_pack.py`, `tools/charter_preflight.py`):**
   - `encode_png_to_ktx2_uastc` passes `--assign-primaries bt709` (`srgb_color`) or `--assign-primaries none` (`linear_normal`, `linear_data`) plus `--uastc-rdo-m`, pads non-divisible textures to multiples of 4 (or refuses under `--strict-ktx2-dimensions`), checks the binary KTX2 header + 44-byte DFD block in both `dual_glb_pack.py` and Gate S4, computes `srgb_color` mip-1 PSNR against an `IEC 61966-2-1` linear-light 2x2 downsample (`mip1_transcode_psnr_db`) alongside the legacy gamma-box reading (`mip1_gamma_box_psnr_db`), and emits `compute_glb_byte_inventory()`.
4. **MikkTSpace differential equivalence, pre-existing tangent check, multi-primitive morph seam split, & `FACE_RIG:F5` seam-split invariance (`tools/mikktspace_tangents.py`, `tools/face_muscle_rig.py`):**
   - Checks pre-existing tangents (`exit 4` on `NaN`/`Inf`, non-unit length, invalid `w`, or `|n . t| > 5e-3`), records `primitive_provenance`, enables lockstep mirrored-UV seam splitting on multi-primitive morph-target meshes, compares against headless Blender `5.2.0`'s C `mikktspace.c` (`100.0%` `TANGENT.w` sign agreement; UV-sphere `mean 0.3019 deg`, `p99 0.5606 deg`; icosphere `mean 0.1623 deg`, `p99 0.6673 deg`), and welds 3D unique surface points inside `detect_dc_solid_wall_pairs` (`tools/face_muscle_rig.py`) so UV/tangent seam splits keep `FACE_RIG:F5` at `max_dc_morph_diff_m = 0.0` on Warden Hero.
5. **Cryptographic `SHA-256` attribute/morph survival (`tools/dual_glb_pack.py`):**
   - Replaces `sum_f64` with `SHA-256` digests over decoded little-endian accessor bytes plus `(accessor_type, component_type, normalized, count, shape, dtype)` across all vertex attributes, index buffers, and morph targets.
6. **Godot `4.7.stable` (`5b4e0cb0f`) upstream source trace, 256-level `uint8` sRGB round-trip quantization audit, and Stock-vs-Compensated disposition (`tools/godot/facet_ktx2_srgb_post_import.gd`):**
   - **Primary-source upstream citation (`godotengine/godot@5b4e0cb0f`, `modules/ktx/texture_loader_ktx.cpp`):**
     - Lines `291-330`: When `ktxTexture2_GetOETF_e(ktx_texture2) == KHR_DF_TRANSFER_SRGB`, `modules/ktx` skips `KTX_TTF_BC7_RGBA` (`// TODO srgb native support`) and falls back to uncompressed `VK_FORMAT_R8G8B8A8_SRGB`. Linear UASTC maps (`OETF == LINEAR`: `normal`, `ORM`) take `KTX_TTF_BC7_RGBA` (`Image::FORMAT_BPTC_RGBA = 22`, `8 bpp`).
     - Lines `362-364`: `case VK_FORMAT_R8G8B8A8_SRGB: format = Image::FORMAT_RGBA8; srgb = true;` (`32 bpp`, `0%` GPU memory savings on sRGB albedo maps -> `50.0%` actual savings across a 3-map set).
     - Lines `539-553`: Copies all `mipmaps` levels into `Image::FORMAT_RGBA8`, then executes `if (srgb) { img->srgb_to_linear(); }` in-place into **8-bit `uint8` channels** across the base image and mip chain. Downstream `GLTFDocument` assigns that `ImageTexture` to `StandardMaterial3D.albedo_texture` (`source_color`), where Vulkan hardware applies `sRGB -> linear` a **second** time (rendering Mage torso center luma at `4/255` vs Master PNG `25/255`, and Warden cheek luma at `98/255` vs `211/255`).
   - **Known-answer 256-level (`0..255`) round-trip audit (`64x64` 4x4-per-value UASTC ramp GLB loaded in `Godot 4.7.stable.official.5b4e0cb0f`):**
     - `ktx extract` UASTC decoded vs input `0..255`: **`max_err = 0/255`, `MAE = 0.0000`, `256 / 256` distinct levels preserved** (the KTX2 UASTC file itself carries zero dark-level loss).
     - Stock uncompensated Godot `4.7` (`stock_r8`): `max_err = 74/255`, `MAE = 48.7148/255`, **`182 / 256` distinct 8-bit levels** (`32` dark input codes `0..31` collapse inside `modules/ktx` `img->srgb_to_linear()` into just **`4` 8-bit buckets `[0, 1, 2, 3]`**, with `0..12 -> 0` and `13..21 -> 1`).
     - Post-import `clear_mipmaps() -> linear_to_srgb() -> generate_mipmaps()` compensation (`tools/godot/facet_ktx2_srgb_post_import.gd`): restores midtones and highlights `[32..255]` to **`MAE = 1.3080/255` (`max_err = 5/255`)** and regenerates sRGB mip levels (`6` mips), lifting Mage torso center luma `4 -> 22` (vs Master PNG `25`), **but cannot recover the irreversible `256 -> 182` 8-bit quantization collapse already performed inside `modules/ktx`** (`0..12 -> 0`, `13..21 -> 12`, `max_err = 12/255` at input `12`, `4 / 32` distinct levels in `0..31`).
   - **Disposition:** Godot `4.7` KTX2 sRGB diffuse ingestion is explicitly marked **compensated / experimental** (using `tools/godot/facet_ktx2_srgb_post_import.gd`, never described as stock native import); stock uncompensated failure renders are retained side-by-side with compensated renders; and `*_master.glb` (lossless PNG) remains the zero-quantization Godot `4.7` path until upstream `modules/ktx` implements direct `VK_FORMAT_BC7_SRGB_BLOCK` transcoding.

---

## 3. Measured asset receipts, outlier & PSNR breakdown, and `<25 MB` byte budget

### 3.1 Real-asset bake, pack, DFD, and transcode quality table

*Reconciliations against earlier draft readings:*
1. **Drell PSNR (`39.8 dB -> 46.38 dB`):** The initial `b546e87` draft quoted `39.8 dB` from an intermediate unaligned-UV Drell test before 1:1 coordinate alignment and single-threaded `--uastc-rdo-m` were pinned (`48.81 dB` albedo, `47.40 dB` normal, `46.38 dB` ORM).
2. **Mage file size & triangle count (`21.65 / 18.30 MB, 27,998 tris -> 10.27 / 10.69 MB, 27,996 tris`):** In the initial `b546e87` run, `mage_trellis2` retained its uncompacted `4096x4096` source PBR image buffers alongside `27,998` raw decimated triangles; running `bake_high_to_low(..., resolution=2048, ssaa=2, unwrap_xatlas=True)` dropped `2` zero-area degenerate triangles during `xatlas` parameterization (`27,998 -> 27,996` tris) and replaced + garbage-collected the `4096x4096` source buffers in favor of a single `2048x2048` 3-map set (`10.27 MB` Master PNG / `10.69 MB` UASTC+Zstd KTX2, where smooth baked normal/ORM PNGs compress slightly smaller under DEFLATE than fixed-8-bpp UASTC+Zstd).
3. **Warden morph target terminology (`32` `HeadSkin` FACS targets / `42` total morph accessors):** Warden Hero's `HeadSkin` mesh carries **`32` named Tier-2 FACS and jaw-corrective morph targets** (`28` FACS shapes `blink_l..mouth_shrug_lower` + `4` corrective shapes `corr_jaw_close`, `corr_jaw_funnel`, `corr_jaw_smile_l`, `corr_jaw_smile_r`), while secondary facial/attachment primitives contribute `10` companion morph target accessors for **`42` total morph-target accessors across `7` morph-bearing meshes**.

| Asset | Geometry (`high -> low`) | `*_master.glb` (SHA-256 prefix) | `*_ktx2.glb` (SHA-256 prefix) | Baker 5-Way Hit Provenance (`SSAA 2x2`) | Base-Mip / Linear-Box Mip-1 Min PSNR | Role-Specific KTX2 Error (`Normal deg p99` / `ORM MAE` / `Albedo dE p95`) | Estimated Texture-Memory Reduction (`RGBA8 -> 8 bpp w/ 4/3 mip model`) |
|---|---|---|---|---|---|---|---|
| **Drell Armored Knight** | `200,000 -> 23,999` tris (`17.67 s` Warp CUDA) | `8.72 MB` (`704b04b1c227`, `0` validator errs) | `8.52 MB` (`aa978abec376`, `0` validator errs, `3/3` DFD OK) | `6,952,189` direct + `22` probe (`97.51%`), `177,374` front-fb (`2.49%`), `21` all-bf rejected/unresolved; pre-clamp `ndotl` min `-0.2975`, `480` `< 0` | `46.38 dB` / `41.14 dB` | `2.89 deg` (`mean 0.40 deg`, `uv=[0.169, 0.551]`) / `0.0024` / `0.93 dE` | `75.0%` estimated (`67.11 -> 16.78 MB`; stock Godot `4.7`: `50.0%`) |
| **TRELLIS.2 1024-Cascade Mage** | `966,229 -> 27,996` tris (`26.95 s` Warp CUDA, 2K `xatlas`) | `10.27 MB` (`a30e6aef7708`, `0` validator errs) | `10.69 MB` (`2021cec61701`, `0` validator errs, `3/3` DFD OK) | `6,848,042` direct + `73` probe (`99.41%`), `40,329` front-fb (`0.59%`), `231` all-bf rejected/unresolved; pre-clamp `ndotl` min `-0.9232`, `2,513` `< 0` | `44.07 dB` / `38.61 dB` (`35.42 dB` vs gamma box) | `4.65 deg` (`mean 0.58 deg`, `uv=[0.334, 0.316]`) / `0.0033` / `1.56 dE` | `75.0%` estimated (`67.11 -> 16.78 MB`; stock Godot `4.7`: `50.0%`) |
| **Warden Hero** (undecimated rigged source) | `79` bones, `42` total morph targets (`32` `HeadSkin` FACS) | `147.80 MB` (`68019bc219e7`, `0` validator errs, `F1-F6` OK) | `120.41 MB` (`f155620e94bc`, `0` validator errs, `20/20` DFD OK) | *(pre-textured hero rig; normal `-Y -> +Y` green flip + tangent computation + dual pack)* | `36.96 dB` / `34.61 dB` (`Image_1-Image_2`; `lash_alpha_1k` is `42.74 dB` linear-box vs `23.02 dB` gamma-box) | `3.64 deg` (`face_normal_2k`) / `0.0079` (`Image_1-Image_2`) / `3.58 dE` (`Image_0`) | `75.0%` estimated (`459.98 -> 114.99 MB`) |

### 3.2 Investigation of Warden Hero's four worst-case KTX2 texture outliers

Rather than treating KTX2 compliance as a blanket visual pass, all four worst-case texture metrics on Warden Hero were isolated to exact texture roles, dimensions, mip levels, and `1:1` worst-UV pixel regions:

| Texture Name (`image_index`) | Role & Resolution | Base-Mip PSNR (Raw RGBA / Alpha-Premult) | Mip-1 PSNR (`IEC` Linear Box / Legacy Gamma Box / Alpha-Premult) | Role-Specific Worst Metric & UV | Root-Cause Finding |
|---|---|---|---|---|---|
| **`lash_alpha_1k` (`7`)** | `srgb_color`, `1024x1024` (`93.40%` `alpha == 0`) | `50.01 dB` / `50.50 dB` | **`42.74 dB`** / `23.02 dB` / **`42.79 dB`** (`alpha-only 36.89 dB`) | Visible lash tip `xy=(452, 355)`, `uv=[0.4414, 0.3467]` | **Comparator bug resolved, not UASTC failure:** `23.02 dB` came from comparing `ktx create`'s linear-light sRGB mip-1 against a gamma-encoded `PIL.BOX` downsample (`188` vs `128` sRGB on high-contrast lash borders). Against `IEC 61966-2-1` linear-light 2x2 downsampling, `lash_alpha_1k` mip-1 measures **`42.74 dB`** (`tools/dual_glb_pack.py` fixed). |
| **`face_normal_2k` (`0`)** | `linear_normal`, `2048x2048` | `44.49 dB` / `45.74 dB` | `44.66 dB` / `43.10 dB` / `44.66 dB` | `mean 0.92 deg`, `p95 2.27 deg`, `p99 3.64 deg`, `max 13.98 deg` at `uv=[0.5427, 0.6833]` | High-frequency procedural pore/stubble micro-relief (`uastc-rdo-l = 0.5`); `13.98 deg` max spike sits on a 1-texel philtrum/lip-crease step, while `95%` of texels stay `<= 2.27 deg`. |
| **`Image_1-Image_2` (`4`)** | `linear_data` (body ORM), `4096x4096` | `36.96 dB` / `38.21 dB` | `35.91 dB` / `34.61 dB` / `35.91 dB` | `MAE 0.0079` (`~2.0 / 255`), worst `xy=(3494, 3845)`, `uv=[0.8530, 0.9387]` | Multi-channel uncorrelated AO (`R`) + roughness (`G`) + metallic (`B`) coat/buckle seam transitions in single 4x4 UASTC blocks (`uastc-rdo-l = 0.75`). |
| **`Image_0` (`5`)** | `srgb_color` (body diffuse + `13.43%` `alpha == 0` gutter), `4096x4096` | `43.84 dB` / `45.62 dB` | `34.73 dB` / `26.39 dB` / `35.16 dB` | `CIE76 dE p95 = 3.58` at `xy=(576, 2688)`, `uv=[0.1406, 0.6562]` | Dark weathered coat hem / belt-strap grime speckles where CIE76 `L*` compression amplifies 2-3 LSB dark RGB RDO steps into `~3.5 dE`. |

### 3.3 Figure-only vs full-frame Render PSNR (`32-bit` float Linear OpenEXR vs Display AgX sRGB)

Because `84-86%` of full-body `800x800` frames (`640,000` px) is uniform studio backdrop, full-frame PSNR inflates render similarity by `+7.9 to +8.5 dB` (`+3.5 dB` on Warden's `44.47%` bust close-up). Both populations and both color spaces (`32-bit` float scene-linear OpenEXR at nominal `peak = 1.0` + linear RMSE, and display-referred `8-bit` AgX sRGB) are reported separately:

| Cycles Comparison Pair (`800x800`) | Figure Pixel Count (`Figure %`) | Display AgX sRGB **Figure-Only** PSNR (`MAE / 255`) | Display AgX sRGB Full-Frame PSNR (`MAE / 255`) | `32-bit` Linear EXR **Figure-Only** RMSE (`PSNR@1.0`) | `32-bit` Linear EXR Full-Frame RMSE (`PSNR@1.0`) |
|---|---:|---:|---:|---:|---:|
| **`drell_master` vs `drell_ktx2`** (UASTC loss) | `90,543` (`14.15%`) | **`42.14 dB`** (`1.064`) | `50.58 dB` (`0.154`) | **`0.05556`** (`25.11 dB` -- specular steel highlights `> 1.0` HDR) | `0.02090` (`33.60 dB`) |
| **`mage_master` vs `mage_ktx2`** (UASTC loss) | `101,390` (`15.84%`) | **`49.28 dB`** (`0.482`) | `57.17 dB` (`0.079`) | **`0.00325`** (`49.75 dB`) | `0.00130` (`57.75 dB`) |
| **`warden_facs_master` vs `warden_facs_ktx2`** (UASTC loss) | `284,579` (`44.47%`) | **`53.27 dB`** (`0.267`) | `56.75 dB` (`0.120`) | **`0.00126`** (`57.96 dB`) | `0.00084` (`61.48 dB`) |
| **`drell_ref_hi` (`200k`) vs `drell_master` (`24k`)** (silhouette + procedural steel vs flat ref) | `91,263` (`14.26%`) | **`24.16 dB`** (`10.114`) | `32.47 dB` (`1.502`) | **`0.52234`** (`5.64 dB`) | `0.19725` (`14.10 dB`) |
| **`mage_ref_hi` (`966k` 4K) vs `mage_master` (`28k` 2K)** (34x decimation + 2K rebake) | `103,163` (`16.12%`) | **`21.30 dB`** (`12.623`) | `29.21 dB` (`2.068`) | **`0.07899`** (`22.05 dB`) | `0.03172` (`29.97 dB`) |

*Note:* High-poly-to-low-poly fidelity (`200k -> 24k` and `966k -> 28k`) changes silhouette boundary pixels and material shading (`21.30-24.16 dB` figure-only), so it is strictly a **Director visual review question** on full-size close-ups rather than a PSNR threshold.

### 3.4 Warp CUDA (`sm_120`) vs Open3D `0.20.0` Embree CPU parity & `cubvh` `da26f94b` context

- **Per-channel CPU/GPU baker parity (`drell_knight`, `200,000 -> 23,999` tris, `1024x1024`, `SSAA 2x2`, `421,244` valid texels, `1,623,905` active supersamples):**
  - Hit population parity: **exact integer match** between `Warp 1.20.1` CUDA (`4.61 s`) and `Open3D 0.20.0` Embree CPU (`12.41 s`) across all 5 buckets (`1,583,449` direct inward, `6` outward 3-hop probe, `40,443` front fallback, `7` all-backfacing rejected, `7` unresolved).
  - Tangent normal angular difference: `mean 0.00000 deg`, `p95 0.00000 deg`, `p99 0.00000 deg`, `max 0.36065 deg` (1-LSB uint8 rounding boundary).
  - Ambient Occlusion (`32` rays) absolute difference: `mean 0.000037`, `p99 0.000000`; Curvature: `mean 0.000000`, `max 0.003922` (`1 / 255`); Thickness (skipped on `open_boundary_edges = 3`): `0.000000`.
- **`ashawkey/cubvh` PR `#34` (`da26f94bd27720a44951e66b75ae0ce93ebd4cc2`) Blackwell `sm_120` benchmark:** `cuBVH.unsigned_distance(pts, return_uvw=True)` over `500,000` uniform random 3D query points in `[-1, 1]^3` against a `40,000`-triangle UV-sphere after `1` warm-up launch (`torch.cuda.synchronize()`): **`13.87 ms`** (`0` `NaN`/`Inf`, `max_abs_err = 1.19e-7`).

### 3.5 Explicit `<25 MB` target miss on Warden Hero and costed reduction budget (separate future experiment)

While decimated `24k` and `28k` deliverables (`drell_knight_2027_ktx2.glb` at `8.52 MB` and `mage_trellis2_2027_ktx2.glb` at `10.69 MB`) land under `<25 MB`, **`warden_hero_2027_ktx2.glb` measures `120.41 MB` (`120,410,720` bytes) and misses `<25 MB` by `95.41 MB`.** Because body/hair decimation and morph re-sparsification alter character silhouette and facial deformation, reducing Warden below `<25 MB` is scoped as a **separate future experiment** (gated on `FACE_RIG:F1-F6` and Director visual acceptance) with the following pre-costed byte budget:

| GLB Byte Category (`compute_glb_byte_inventory`) | Current `warden_hero_2027_master.glb` | Current `warden_hero_2027_ktx2.glb` | Planned Intervention Lever (Future Warden Retopo Experiment) | Predicted Post-Intervention `*_ktx2.glb` | Predicted Delta |
|---|---:|---:|---|---:|---:|
| **Embedded Textures (`20` maps)** | `79.27 MB` | `51.88 MB` | Cap secondary `4096x4096` body/coat/hair UASTC maps to `2048x2048` while keeping `2048x2048` `HeadSkin` | `~14.40 MB` | `-37.48 MB` |
| **Geometry (`656,619` verts undecimated)** | `42.89 MB` | `42.89 MB` | Decimate `HeroBody` (`365k` v) + `HeroHair` (`264k` v) to `~35k` verts (`45k` tris) + Warp bake; keep `14.4k`-vert `HeadSkin` intact | `~2.65 MB` | `-40.24 MB` |
| **Skinning (`JOINTS_0`/`WEIGHTS_0`/`IBM`)** | `13.19 MB` | `13.19 MB` | Proportional to vertex reduction (`656.6k -> ~49.5k` total vertices across body + intact `HeadSkin`) | `~0.99 MB` | `-12.20 MB` |
| **Morph Targets (`42` total; `32` `HeadSkin` FACS)** | `11.21 MB` | `11.21 MB` | Re-encode post-seam-split zero-dominated `POSITION`/`NORMAL` morph deltas as `accessor.sparse` (`nnz <= 28%`) | `~3.05 MB` | `-8.16 MB` |
| **Animations + JSON + Alignment** | `1.24 MB` | `1.24 MB` | Unchanged (`79`-bone rig + JSON headers) | `~1.24 MB` | `0.00 MB` |
| **Total Deliverable Size** | **`147.80 MB`** | **`120.41 MB`** | **Combined removal needed: `>= 95.41 MB` (predicted removal: `~98.08 MB`)** | **`~22.33 MB`** | **`-98.08 MB`** |

---

## 4. Reproducible commands and explicit claim boundaries

```bash
# 1. Hermetic CI tier (1,562 hermetic / 1,619 total collected)
python -m pytest -W error -m "not artifacts" -q

# 2. Slice 1 & Slice 1.1 normal/tangent/manifold/KTX2-DFD/SHA-256 suites under -O
python -O -m pytest -W error -W "ignore::pytest.PytestConfigWarning" \
  tests/test_t133_slice1_2027_normals_tangents_bake_ktx2.py \
  tests/test_t134_slice1_hardening_manifold_ktx2_dfd_mikkt.py -q

# 3. Four-leg record index check & count sweep
python tools/instrument_census.py --committed
python -c "import sys; sys.path.insert(0, 'tools'); import record_mcp; print(record_mcp.record_build())"
python -m pytest -W error tests/test_t34_front_door_counts.py tests/test_t127_wave14_features.py -q
```

### Explicit disposition & claim boundaries

- **Visual acceptance vs structural/numerical evidence:** `Drell` (`8.52 MB`) and `Mage` (`10.69 MB`) satisfy structural gates (`S1-S5`, `0` `gltf-validator` errors, binary KTX2 DFD conformance, finite `32-bit` EXR pixels); visual acceptance of `high -> low` relief and PBR quality remains exclusively the Director's judgment on full-resolution renders and `2.5x` close-ups.
- **Warden Hero (`120.41 MB`):** Establishes multi-primitive morph-target seam-split survival (`FACE_RIG:F1-F6`, `F5 = 0.0 m`) and resolves the `lash_alpha_1k` mip-1 comparator bug (`42.74 dB` linear-box vs `23.02 dB` gamma-box), while the `<25 MB` runtime budget remains open for the separate costed Warden retopology experiment in Section 3.5.
- **Godot `4.7.stable` KTX2 sRGB path:** Treated strictly as **compensated / experimental** via `tools/godot/facet_ktx2_srgb_post_import.gd` (with irreversible `256 -> 182` 8-bit dark-bucket quantization inside upstream `modules/ktx/texture_loader_ktx.cpp:553`); use `*_master.glb` (lossless PNG) in Godot `4.7` whenever unquantized `0..15` shadow gradation is required.
- **`1536^3` TRELLIS.2 timing & Slices 2-4 realism:** `1536_cascade` wall-clock/VRAM profiling, multi-view delighting/SVBRDF/13-class segmentation (Slice 2, `E76`), biophysical skin/eyes (Slice 3), and anisotropic fur/fabric/engine hooks (Slice 4) remain open.
