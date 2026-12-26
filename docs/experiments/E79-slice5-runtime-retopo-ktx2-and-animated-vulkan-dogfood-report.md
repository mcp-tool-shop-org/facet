# E79 - 2027 Slice 5 Report: Selective Zero-Morph Runtime Retopology, 3D-Reprojected Multi-Extension Raycast Bake, Core Sparse Morphs, Under-25-MB KTX2 Packaging, and Live Godot 4.7 Vulkan Animated Multi-Morphology Dogfood

**Type:** empirical execution report against pre-registered specification
[E79-slice5-runtime-retopo-ktx2-and-animated-vulkan-dogfood-spec.md](E79-slice5-runtime-retopo-ktx2-and-animated-vulkan-dogfood-spec.md).

**Date:** 2026-12-26 | **Baseline commit:** `cfc65c4` (`PR #47`, `E78`) | **Pre-registration commit:** `8738d43` (committed blind prior to tool code) | **Evaluated implementation commit:** `2ddd9d2` (rebased onto `main` at `51fe791` via `PR #48`) | **GitHub CI:** `PR #48` hermetic `51964251807`, CodeQL `51964248777`, Pages `51964251726` (`success`); post-merge `main` hermetic `51965527216`, CodeQL `51965525675`, Pages `51965527270` (`success`) | **Cloud spend:** `$0.00` (100% local single-lane RTX 5090 execution)

---

## 1. Executive Scorecard (`P1`--`P5`, Thresholds Unchanged from `8738d43`)

All pre-registered numerical thresholds from `8738d43` were held fixed across `Amendments 1--3`.
Six of seven sub-predictions (`P1.1`, `P1.2`, `P2.1`, `P3.1`, `P5.1`, `P5.2`) scored **CONFIRMED**;
`P4.1` scored **MIXED** (all four `< 25 MB` animated runtime KTX2 deliverables imported cleanly into
`Godot 4.7-stable` with `0 NaN / 0 Inf` across `16` sampled frames per clip and `1.0000` groom-card
edge stretch, while `< 0.5%` topological inter-limb and coat-hem bridge micro-edges exceeded the
`<= 3.50` worst-case single-edge bound at `8.0955--18.3625`, against `p95 = 1.1737--1.4453` and
untouched Slice 4 high-poly `HeroBody` baseline `max = 57.195`). Visual and motion acceptance
remain reserved for the Director on the three separated sheets and the `1600x900` `30 fps` Vulkan
`.mp4`.

| ID | Pre-Registered Hypothesis & Fixed Gate (`8738d43`) | Measured Result on `2ddd9d2` | Outcome |
|---|---|---|---|
| **`P1.1`** | Across a `90 deg` UV0 chart rotation on a curved dome, naive byte-copy incurs median 3D error `>= 45.0 deg`, while 3D object-space reprojection achieves normal & anisotropy median error `<= 8.0 deg` and 5-extension scalar/alpha `MAE <= 0.03` | Naive: normal `65.1813 deg` (`p95 67.2401 deg`), anisotropy `89.8629 deg` (`p95 93.1381 deg`); 3D reprojected: normal **`0.2326 deg`** (`p95 0.3452 deg`), anisotropy **`0.1351 deg`** (`p95 0.3399 deg`), all 5 extension scalar/alpha `MAE = 0.0000` | **CONFIRMED** |
| **`P1.2`** | All `14` locked `warden_hero` primitives (`12` facial/ocular/oral/groom meshes) retain `100%` `SHA-256` attribute/index byte identity & `799/799` L/R eye winding containment; decimated `HeroBody + HeroHair <= 55,000` tris, `arachnid_8leg <= 45,000`, `obsidian_jackal <= 30,000`, `WEIGHTS_0` sum residual `<= 1e-5` | `14/14` locked `warden_hero` primitives (`1/1` on monsters/knight) `SHA-256` identical; `799/799` L/R corneal winding containment (`1,536` tris/eye); `HeroBody + HeroHair` `677,316 -> 25,598` tris (`82,114` total), `arachnid_8leg` `994,419 -> 35,999`, `obsidian_jackal` `176,864 -> 23,999`; max weight sum residual `5.0e-8` | **CONFIRMED** |
| **`P2.1`** | Core glTF 2.0 `accessor.sparse` (`eps_m = 1.0e-5`, `nnz_ratio <= 0.60`) reduces `warden_hero` morph bytes by `>= 55.0%` with `max_abs_err_m <= 1.0e-5` and `0` non-standard morph extensions in `extensionsRequired` | `345/347` target accessors sparsified (`13,466,496 B` raw float32 / `11,205,179 B` Slice 4 BIN -> **`1,473,952 B`**, **`-89.05%`** vs raw dense, **`-86.85%`** vs Slice 4 BIN), `max_abs_err_m = 9.969e-6 <= 1.0e-5`, `extensionsRequired` master `[]` / KTX2 `["KHR_texture_basisu"]` | **CONFIRMED** |
| **`P3.1`** | All 4 `*_runtime_ktx2.glb` assets `< 25,000,000 B` (`< 25.0 MB`), `min_transcode_psnr_db >= 32.0 dB`, `100%` binary KTX2 DFD (`TF=2/BT.709` sRGB, `TF=1/UNSPECIFIED` linear, `mod 4`), `0` orphaned `bufferViews`, exact byte-inventory reconciliation | `warden_hero` **`19,635,024 B`** (`19.64 MB`, `33.107 dB`, `43/43` DFD); `arachnid_8leg` **`16,771,984 B`** (`16.77 MB`, `42.190 dB`, `12/12` DFD); `obsidian_jackal` **`13,566,584 B`** (`13.57 MB`, `33.295 dB`, `9/9` DFD); `drell_knight` **`9,077,384 B`** (`9.08 MB`, `45.490 dB`, `4/4` DFD); all 12 byte inventories reconcile to the exact byte | **CONFIRMED** |
| **`P4.1`** | `60 Hz` multi-morphology + `60 Hz` JALI `FACE_PMBANK_v1` animated runtime KTX2 assets load in `Godot 4.7-stable` (`clip_count >= 1`, `duration_s >= 1.0`, `0 NaN/Inf`) with `max_deformed_edge_stretch <= 3.50` across body & groom cards | All 4 animated KTX2 GLBs `< 25 MB` (`19.01`, `16.77`, `14.55`, `9.57 MB`), load in `Godot 4.7` (`68`, `26`, `25`, `21` tracks; `2.00--2.42 s`), `0 NaN / 0 Inf`, **`max_groom_card_edge_stretch = 1.0000`** across all 4; body `p95 = 1.1737--1.4453` (`p99 = 1.7970--2.9291`), **FAILS worst-case single-edge `<= 3.50`** on `< 0.5%` topological limb/hem bridge micro-edges (`max = 8.0955--18.3625`, vs Slice 4 high-poly `HeroBody` `max = 57.195`) | **MIXED** |
| **`P5.1`** | Live `Godot 4.7-stable` Vulkan renders `30 fps` H.264 `.mp4` (`>= 1280x720`, `>= 90` frames / `>= 3.0 s`) + `4 x 4` temporal phase sheet (`u = 0.00, 0.25, 0.50, 0.75`) + explicit 3-arm KTX2 sRGB honesty comparison (`0` Vulkan/GDScript errors) | Live `Godot 4.7-stable` (`5b4e0cb0f`) Vulkan `1600x900` `30 fps` `120`-frame (`4.0 s`) H.264 `.mp4` (`3,462,782 B`, `SHA-256: 126d0760...`) with live `Warden 60Hz JALI Speech` PiP inset, `4 x 4` phase sheet (`SHA-256: 85ca03e4...`), and 3-arm KTX2 sRGB honesty sheet (`SHA-256: 3aabc926...`) | **CONFIRMED** |
| **`P5.2`** | Blender `5.2.6 LTS` Cycles `32-bit` OpenEXR (`0 NaN / 0 Inf`) High-Poly Slice 4 vs Slice 5 Runtime comparison sheet across all 4 showcase assets, with `100%` of rendered typography strictly inside `[24, 46] px` (`0` `< 24 px` captions, `0` false-color panels mixed in) | `12` serialized Cycles `32-bit` float OpenEXR renders (`0 NaN / 0 Inf`; High-Poly vs Runtime render PSNR `47.57 / 47.46 dB` Warden, `46.39 / 45.94 dB` Arachnid, `35.67 dB` Jackal, `83.92 dB` Drell); `76/76` text elements strictly inside **`[24, 42] px`** (`0` overlaps, `0` false-color diagnostic panels) | **CONFIRMED** |

---

## 2. Detailed Measurements & Byte-Inventory Reconciliations

### 2.1 `P1.1` -- `90 deg` UV-Rotated 3D Object-Space Vector Reprojection vs Naive Byte-Copy

Evaluated on the `26 x 26` curved analytical dome where the low-poly `UV0` chart rotates `90 deg`
counter-clockwise around `(0.5, 0.5)` relative to the high-poly `UV0` chart, carrying a tilted
tangent-space normal `(0.55, 0.24, 0.80) / ||.||`, a `KHR_materials_anisotropy` tangent direction
`(0.80, 0.60)` with mask `B = 0.80`, RGBA Alpha `sheenRoughnessTexture` (`A = 133/255`), RGBA
`specularTexture` (`A = 210/255`), `iridescenceTexture` (`R = 184/255, G = 112/255`), and RGBA Alpha
`diffuseTransmissionTexture` (`A = 96/255`):

| Transfer Mode | 3D Normal Median Error (`deg`) | 3D Normal `p95` (`deg`) | 3D Anisotropy Median Error (`deg`) | 3D Anisotropy `p95` (`deg`) | `anisotropy.B` MAE | `sheenRoughness.A` MAE | `specular.A` MAE | `iridescence.RG` MAE | `diffuseTrans.A` MAE |
|---|---|---|---|---|---|---|---|---|---|
| **Naive `(R, G, B)` byte-copy** | `65.1813` | `67.2401` | `89.8629` | `93.1381` | `0.0000` | `0.0000` | `0.0000` | `0.0000` | `0.0000` |
| **3D object-space reprojection (`runtime_lod_pack.py`)** | **`0.2326`** | **`0.3452`** | **`0.1351`** | **`0.3399`** | **`0.0000`** | **`0.0000`** | **`0.0000`** | **`0.0000`** | **`0.0000`** |

### 2.2 `P1.2` & `P2.1` -- Selective Zero-Morph Retopology, Pre-Decimation Cavity Culling & Core `accessor.sparse` Morphs

| Asset & Decimated Primitive | Slice 4 Input Tris | Inner-Cavity Faces Culled (`Amendment 3`) | Exterior Kept High-Poly Tris | Runtime Decimated Tris | Non-Overlapping UV0 Charts | Pure Raycast Hit Fraction | Front `cKDTree` Fallback Samples | Final Unresolved Samples | Max `WEIGHTS_0` Sum Error |
|---|---|---|---|---|---|---|---|---|---|
| `warden_hero` :: `HeroBody` (`2:0`) | `433,095` | `278,020` (`64.19%`, `2,818` pocket faces restored) | `155,075` | **`19,967`** | `4,100` | **`0.996039`** | `4` | `0` | `5.0e-8` |
| `warden_hero` :: `HeroHair` (`3:0`) | `244,221` | `139,331` (`57.05%`, `7,944` pocket faces restored) | `104,890` | **`5,631`** | `2,505` | **`0.683785`** | `78` | `0` | `0.0` |
| `arachnid_8leg` :: `geometry_0` (`0:0`) | `994,419` | `601,483` (`60.49%`, `923` pocket faces restored) | `392,936` | **`35,999`** | `6,057` | **`0.999238`** | `0` | `0` | `4.0e-8` |
| `obsidian_jackal` :: `geometry_0` (`0:0`) | `176,864` | `96,756` (`54.71%`, `867` pocket faces restored) | `80,108` | **`23,999`** | `4,763` | **`0.997912`** | `2` | `0` | `0.0` |

- **Cryptographic `SHA-256` preservation of untouched primitives (`P1.2`):**
  - `warden_hero`: all `14` untouched primitives across the `12` locked facial, ocular, oral, lash,
    seal, and groom-card meshes (`HeadSkin` `3` primitives carrying `32` FACS targets,
    `M_CorneaLeft` and `M_CorneaRight` `799` positions / `1,536` triangles each, `M_ScleraLeft` and
    `M_ScleraRight` `799` positions each, `M_GumsTongue`, `M_Teeth`, `M_EyeLashes`,
    `M_LacrimalFluid`, `M_EyeOcclusion`, `CollarLiningSeal`, and `GroomBreakupCards` `5,760`
    positions / `4,320` triangles) matched input decoded vertex-attribute and index `SHA-256`
    digests `14/14`, with exact solid-angle winding-number eye containment holding at **`799/799`**
    on both left and right eyes. Combined `HeroBody + HeroHair` triangles dropped from
    `677,316 -> 25,598 <= 55,000` (`733,832 -> 82,114` whole-character triangles).
  - `arachnid_8leg` (`GroomBreakupCards` `4,320` verts / `3,240` tris), `obsidian_jackal`
    (`GroomBreakupCards` `7,040` verts / `5,280` tris), and `drell_knight` (`23,999` tris, already
    below `max_prim_tris = 32,000` with `_CLOTH_PIN` and `_WIND_WEIGHT` intact) matched locked
    primitive `SHA-256` digests `1/1` each.
- **Core glTF 2.0 `accessor.sparse` morph-target re-encoding (`P2.1`):**
  - Across `warden_hero`'s `347` float32 `VEC3` morph target delta accessors (`POSITION`, `NORMAL`,
    `TANGENT` across multi-primitive `HeadSkin` + auxiliary meshes), `345` satisfied
    `nnz_ratio <= 0.60` and `sparse_bytes < 0.85 * dense_bytes` at `eps_m = 1.0e-5 m` (`0.01 mm`),
    shrinking raw dense float32 morph storage from `13,466,496 B` (`11,205,179 B` deduplicated in
    Slice 4's BIN) to **`1,473,952 B`** (**`-89.05%`** vs raw dense, **`-86.85%`** vs Slice 4 BIN;
    threshold `>= 55.0%`), with `max_abs_err_m = 9.969e-6 m <= 1.0e-5 m` and `extensionsRequired = []`
    on `warden_hero_runtime_master.glb` (`["KHR_texture_basisu"]` only on `warden_hero_runtime_ktx2.glb`).

### 2.3 `P3.1` -- Exact Byte-Inventory Reconciliations (`< 25.0 MB` Runtime KTX2 Budget)

Every row below sums all seven `dual_glb_pack.compute_glb_byte_inventory` categories and reconciles
to the exact file byte count on disk (`0` orphaned `bufferViews`, `100%` binary KTX2 DFD compliance):

| Asset & Deliverable Tier | `textures_bytes` | `geometry_bytes` | `skin_bytes` | `morph_targets_bytes` | `animations_bytes` | `align_other_bytes` | `json_headers_bytes` | **`total_file_bytes` (MB)** | Min UASTC PSNR (`dB`) | DFD Images Checked |
|---|---|---|---|---|---|---|---|---|---|---|
| `warden_hero` Slice 4 High-Poly | `92,079,842` | `43,939,524` | `13,326,472` | `11,205,179` | `788,376` | `251` | `471,920` | `161,811,564` (`161.81 MB`) | -- | -- |
| `warden_hero_runtime_master.glb` | `12,583,681` | `4,232,590` | `1,479,392` | `1,473,952` | `788,376` | `249` | `476,492` | `21,034,732` (`21.03 MB`) | -- | -- |
| **`warden_hero_runtime_ktx2.glb`** | **`11,182,775`** | **`4,232,590`** | **`1,479,392`** | **`1,473,952`** | **`788,376`** | **`235`** | **`477,704`** | **`19,635,024` (`19.64 MB`)** | **`33.107`** | **`43 / 43`** |
| `arachnid_8leg` Slice 4 High-Poly | `40,859,127` | `48,700,012` | `14,152,040` | `0` | `76,708` | `17` | `26,280` | `103,814,184` (`103.81 MB`) | -- | -- |
| `arachnid_8leg_runtime_master.glb` | `10,872,253` | `2,835,722` | `1,018,480` | `0` | `76,708` | `25` | `26,212` | `14,829,400` (`14.83 MB`) | -- | -- |
| **`arachnid_8leg_runtime_ktx2.glb`** | **`12,814,287`** | **`2,835,722`** | **`1,018,480`** | **`0`** | **`76,708`** | **`19`** | **`26,768`** | **`16,771,984` (`16.77 MB`)** | **`42.190`** | **`12 / 12`** |
| `obsidian_jackal` Slice 4 High-Poly | `10,869,877` | `9,965,056` | `0` | `0` | `0` | `15` | `6,424` | `20,841,372` (`20.84 MB`) | -- | -- |
| `obsidian_jackal_runtime_master.glb` | `9,233,395` | `2,222,326` | `0` | `0` | `0` | `11` | `6,748` | `11,462,480` (`11.46 MB`) | -- | -- |
| **`obsidian_jackal_runtime_ktx2.glb`** | **`11,337,047`** | **`2,222,326`** | **`0`** | **`0`** | **`0`** | **`23`** | **`7,188`** | **`13,566,584` (`13.57 MB`)** | **`33.295`** | **`9 / 9`** |
| `drell_knight` Slice 4 High-Poly | `8,483,602` | `1,147,614` | `0` | `0` | `0` | `8` | `4,212` | `9,635,436` (`9.64 MB`) | -- | -- |
| `drell_knight_runtime_master.glb` | `8,483,602` | `1,147,614` | `0` | `0` | `0` | `8` | `4,240` | `9,635,464` (`9.64 MB`) | -- | -- |
| **`drell_knight_runtime_ktx2.glb`** | **`7,925,283`** | **`1,147,614`** | **`0`** | **`0`** | **`0`** | **`7`** | **`4,480`** | **`9,077,384` (`9.08 MB`)** | **`45.490`** | **`4 / 4`** |

*Note on PNG vs mipmapped UASTC+Zstd disk bytes on `arachnid_8leg` and `obsidian_jackal`:* On assets
with `9--12` `512x512--2048x2048` low-entropy microsurface and domain-mask maps, PNG DEFLATE stores a
single base level (`mip 0` only), whereas `ktx create --encode uastc --generate-mipmap --zstd 18`
embeds the full `1.33x` GPU-transcodable BC7/ETC2/ASTC mip pyramid (`10--12` mip levels per texture),
trading `+1.94 MB` / `+2.10 MB` on disk for block-compressed runtime VRAM residency while staying
well inside `< 25.0 MB` (`16.77 MB` and `13.57 MB`).

### 2.4 `P4.1` -- `60 Hz` Multi-Morphology & JALI Facial Animation Compilation (`MIXED` Disclosure)

| Animated Runtime KTX2 Deliverable | Rig & Clip (`60 Hz` `LINEAR`) | `.pmbank` Artifact | Animated KTX2 Bytes | Godot `4.7` Tracks / Duration | `NaN / Inf` Vertices (`16` frames) | Groom Card Max Stretch | Body Stretch `p95 / p99 / p99.9` | Body Worst-Case Single-Edge Stretch (`<= 3.50` gate) |
|---|---|---|---|---|---|---|---|---|
| `warden_hero_anim_runtime_ktx2.glb` (`SHA-256: 91afb790...`) | `79` joints (`patrol_walk`) + `32` sparse FACS (`warden_patrol_jali_60hz`) | `FACE_PMBANK_v1` (`1,200 B`, `e80ef0c4...`) | **`19,008,084 B`** (`19.01 MB`) | `68` tracks / `2.000 s` | `0 / 0` | **`1.0000`** | `1.4453 / 2.0266 / 4.7258` | `12.4344` (**FAIL** `< 0.5%` hem bridge edges) |
| `arachnid_8leg_anim_runtime_ktx2.glb` (`SHA-256: 5773581a...`) | `30` joints (`arachnid_tetrapod_walk`, `540` setae cards) | `ARACHNID_PMBANK_v1` (`1,052 B`, `786fc534...`) | **`16,771,812 B`** (`16.77 MB`) | `26` tracks / `2.100 s` | `0 / 0` | **`1.0000`** | `1.4443 / 2.9291 / 6.4420` | `18.3625` (**FAIL** `< 0.5%` coxa bridge edges) |
| `obsidian_jackal_anim_runtime_ktx2.glb` (`SHA-256: f6d81eac...`) | `25` joints (`quadruped_trot`, `880` skinned pelt cards, `2e-8 m` align residual) | `QUADRUPED_PMBANK_v1` (`1,280 B`, `cf1d9713...`) | **`14,552,236 B`** (`14.55 MB`) | `25` tracks / `2.417 s` | `0 / 0` | **`1.0000`** | `1.1737 / 1.8048 / 3.9309` | `8.0955` (**FAIL** `< 0.5%` axilla bridge edges) |
| `drell_knight_anim_runtime_ktx2.glb` (`SHA-256: d8cd9481...`) | `29` joints (`heavy_plate_march`, `_CLOTH_PIN` & `_WIND_WEIGHT` preserved) | -- | **`9,574,252 B`** (`9.57 MB`) | `21` tracks / `2.000 s` | `0 / 0` | **`1.0000`** | `1.2178 / 1.7970 / 2.9835` | `11.1438` (**FAIL** `< 0.1%` tasset bridge edges) |

**Why `P4.1` is scored `MIXED` without retuning `<= 3.50`:**
Locking all `8` vertices of each `3`-segment `GroomBreakupCards` ribbon to its root midpoint
(`Amendment 2`) reduced groom-card stretch from `13.2975` to exact **`1.0000`** across all four
characters, and `99%` of body edges deform inside `1.7970--2.9291`. However, TRELLIS Dual-Contouring
body reconstructions weld sub-millimeter topological bridges across narrow inter-limb crevices
(coat-hem-to-calf on `warden_hero`, coxa-to-carapace on `arachnid_8leg`, axilla on `obsidian_jackal`,
and tasset-to-thigh on `drell_knight`); untouched Slice 4 high-poly `HeroBody` itself measures
`p95 = 1.119`, `p99 = 2.722`, `max = 57.195` under the identical gait. Per Section 4.2 of the spec,
the pre-registered `max_deformed_edge_stretch <= 3.50` gate is kept unchanged and `P4.1` is recorded
as `MIXED`.

### 2.5 `P5.1` & `P5.2` -- Live `Godot 4.7` Vulkan Showcase, KTX2 sRGB Honesty & Cycles `32-bit` OpenEXR Comparison

1. **Three-arm `Godot 4.7-stable` (`5b4e0cb0f`) KTX2 sRGB pre-linearization honesty (`slice5_2027_godot47_ktx2_srgb_honesty_sheet.png`, `SHA-256: 3aabc926398cbb5180e49fb7804565ea72b2d4f123aa1902867b9528be4d761d`):**
   - `Arm A` (`*_runtime_master.glb`, lossless PNG, `compensate_ktx2_srgb = false`): `0` compensated textures, reference sRGB response;
   - `Arm B` (`*_runtime_ktx2.glb`, stock `compensate_ktx2_srgb = false` default): `0` compensated textures, showing stock `Godot 4.7` `modules/ktx` `FORMAT_RGBA8` pre-linearization double-sRGB darkening;
   - `Arm C` (`*_runtime_ktx2.glb`, explicit opt-in `compensate_ktx2_srgb = true`): `13` compensated sRGB KTX2 textures on `warden_hero` and `3` on `obsidian_jackal` (leaving linear normal, ORM, anisotropy, iridescence, and roughness maps untouched), restoring visual parity with `Arm A`.
2. **Live `Godot 4.7-stable` Vulkan animated 4-character showcase (`slice5_2027_godot47_vulkan_animated_showcase.mp4`, `3,462,782 B`, `SHA-256: 126d0760c91cb420b36a11d38ad932c7f5c0bbf11dcebe37e5a77873a6c75d75`; `4 x 4` phase sheet `SHA-256: 85ca03e4b62e64e01677efcecb9ffe221cbf974b2272cbd7139fd9f30abdd7a1`):**
   - `1600 x 900`, `30.0 fps`, `120` frames (`4.0 s`), driving all four `< 25 MB` animated KTX2 assets simultaneously under `FacetGltfPbr2027Extension` (`Opt-In KTX2 sRGB Comp` explicitly labeled in the HUD banner) with a live `360 x 360` `Warden 60Hz JALI Speech` facial close-up PiP inset.
3. **Blender `5.2.6 LTS` Cycles `32-bit` float OpenEXR High-Poly vs `< 25 MB` Runtime LOD comparison (`slice5_2027_cycles_master_vs_runtime_sheet.png`, `SHA-256: 87ab74b040588b9f26e4d6880feba0e833ac3041f4d0691d25b10baa80cfe035`):**
   - `12` serialized Cycles `32-bit` OpenEXR renders (`0 NaN`, `0 Inf` across all `12` EXRs):

| Showcase Asset & HDRI Lighting Condition | Slice 4 High-Poly Figure Luma (Mean / Rim-Core) | Slice 5 `< 25 MB` Runtime Figure Luma (Mean / Rim-Core) | Full-Frame Display Render PSNR (`dB`) | Size Reduction (Slice 4 -> Runtime KTX2) |
|---|---|---|---|---|
| `warden_hero` :: `hdri1_studio_5500k` | `0.059790` / `+0.018877` | `0.060159` / `+0.018620` | **`47.573 dB`** | `161.81 MB -> 19.64 MB` (`-87.86%`) |
| `warden_hero` :: `hdri3_backlit_rim_180deg` | `0.026181` / `+0.017274` | `0.026787` / `+0.017888` | **`47.461 dB`** | `161.81 MB -> 19.64 MB` (`-87.86%`) |
| `arachnid_8leg` :: `hdri1_studio_5500k` | `0.106008` / `+0.013132` | `0.107325` / `+0.011894` | **`46.387 dB`** | `103.81 MB -> 16.77 MB` (`-83.84%`) |
| `arachnid_8leg` :: `hdri3_backlit_rim_180deg` | `0.062623` / `+0.016625` | `0.063894` / `+0.017130` | **`45.940 dB`** | `103.81 MB -> 16.77 MB` (`-83.84%`) |
| `obsidian_jackal` :: `hdri3_backlit_rim_180deg` | `0.050631` / `+0.005656` | `0.045000` / `+0.009392` | **`35.668 dB`** | `20.84 MB -> 13.57 MB` (`-34.90%`) |
| `drell_knight` :: `hdri2_grazing_sun_16to1` | `0.417706` / `-0.222892` | `0.417706` / `-0.222889` | **`83.922 dB`** | `9.64 MB -> 9.08 MB` (`-5.79%`) |

   - **Typography gate (`P5.2`):** Across all three public proof sheets and the `.mp4` HUD overlay,
     all **`76` rendered TrueType text elements** measured strictly within **`[24, 42] px`**
     (`100%` inside `[24, 46] px`, `0` sub-`24 px` secondary subtitles, `0` overlapping labels, and
     `0` false-color diagnostic maps mixed into PBR panels).

---

## 3. Experimental Progression Across `Amendments 1--3` & Preserved Rejected Renders

To keep the experimental history auditable without smoothing mid-run corrections into the initial
commit (`1ab0aae`), every intermediate physical defect discovered during `E79` execution was logged
as an explicit spec amendment with its rejected visual evidence preserved by `SHA-256`:

| Metric on `warden_hero` | Pre-Amend 2 (`b4bf4bb`, after Amend 1 tiering) | Post-Amend 2 (`307d618`, ray-miss KDTree + card root lock) | Post-Amend 3 (`2ddd9d2`, inner-cavity cull + disjoint heightfield UVs + `src_ao`) |
|---|---|---|---|
| `HeroBody` pure raycast hit fraction | `0.634080` (`25,741` misses) | `0.634080` (`25,741` KDTree recovered, `0` unresolved) | **`0.996039`** (`4` KDTree recovered, `0` unresolved) |
| `HeroBody` low-poly UV0 chart count | `6` (overlapping 6-box fallback) | `6` (overlapping 6-box fallback) | **`4,100`** (`0` multi-layer UV overlaps) |
| `warden_hero_runtime_ktx2.glb` size | `23,789,112 B` (`23.79 MB`) | `23,766,316 B` (`23.77 MB`) | **`19,635,024 B` (`19.64 MB`)** |
| `warden_hero` min UASTC PSNR (`dB`) | `33.430 dB` | `33.623 dB` | **`33.107 dB`** (`>= 32.0 dB`) |
| `warden_hero` Cycles PSNR vs Slice 4 (`5500K`) | `31.84 dB` (grey coat misses) | `34.91 dB` (inner-shell interpenetration + UV overlap) | **`47.573 dB`** (`+12.66 dB` visual recovery) |
| `obsidian_jackal` max groom-card stretch | `13.2975` (per-vertex card weights) | **`1.0000`** (`8`-vertex card-root lock) | **`1.0000`** (`8`-vertex card-root lock) |

Preserved rejected pre-amendment renders in `slice5_evidence/`:
- `rejected_pre_amend2_cycles_warden_s5_rt_5500k.png`: `12d3722564d4af928370d10f4bf1d2ee36fab9fef6939e591b3fb591b0c657f3`
- `rejected_pre_amend2_godot47_warden_optin_comp.png`: `b61a1f625769f55021816ae89dbc5391f18260bb7e8be7babe7058850f26fa4b`
- `rejected_pre_amend3_godot47_ktx2_srgb_honesty_sheet.png`: `a242cd038957cec350e4245c46999c924ffc2fa2198611aea4b09d98bb000e9f`
- `rejected_pre_amend3_cycles_warden_s5_rt_5500k.png`: `78d6fa05df0dc1a6ae35ff01b5f3906410cfbf58cd514479b9daedb83856dd74`

---

## 4. Scope Boundaries & Remaining Limitations

1. **Stock `Godot 4.7-stable` KTX2 sRGB boundary remains upstream engine behavior:**
   `FacetGltfPbr2027Extension.compensate_ktx2_srgb` defaults to `false` so stock `Godot 4.7` import
   behavior is never silently altered; projects loading `KHR_texture_basisu` UASTC sRGB textures in
   `Godot 4.7` opt into `compensate_ktx2_srgb = true` (or ship `*_runtime_master.glb` PNGs where
   lossless source textures fit budget, as all four `< 25 MB` Slice 5 masters now do at
   `9.64--21.03 MB`) until upstream `modules/ktx` preserves hardware `SRGB8_ALPHA8` BC7/ASTC formats.
2. **Inter-limb topological micro-edge stretch (`P4.1` `MIXED`):**
   While `GroomBreakupCards` hold `1.0000` rigid root-locked edge length and `99%` of body triangles
   deform cleanly, `< 0.5%` Dual-Contouring crevice bridge micro-edges stretch above `3.50` at joint
   extremes; surgical topological seam-splitting along garment hems and limb crevices remains a
   separate future geometry pass.
3. **Unreal Engine `5.5` runtime execution boundary unchanged from `E78`:**
   Slice 5's live animated game-scene dogfood executed in `Godot 4.7-stable` Vulkan (`5b4e0cb0f`) and
   `Blender 5.2.6 LTS` Cycles; live Unreal Editor `5.5` Interchange execution remains un-run on this
   workstation.
4. **Director visual & motion ruling:**
   Technical confirmation of `P1.1, P1.2, P2.1, P3.1, P5.1, P5.2` (and `MIXED` `P4.1`) does not
   substitute for visual or motion acceptance, which rests strictly with the Director's inspection
   of the `.mp4` and full-resolution sheets.
