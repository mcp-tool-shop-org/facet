# E79 - 2027 Slice 5 Spec: Selective Zero-Morph Runtime Retopology, 3D-Reprojected Multi-Extension Raycast Bake, Core Sparse Morphs, Under-25-MB KTX2 Packaging, and Live Godot 4.7 Vulkan Animated Multi-Morphology Dogfood

**Type:** pre-registered build and benchmark specification (**PRE-REGISTERED BEFORE TOOL CODE**).
Per `CLAUDE.md` and [E78 Section 7](E78-slice4-fur-anisotropy-microsurface-runtime-hooks-report.md),
this specification is written and committed to `docs/experiments/` on branch `feat/facet-2027-slice5`
as its own initial commit before any Slice 5 tool code (`tools/runtime_lod_pack.py` or opt-in KTX2
sRGB compensation in `tools/godot/facet_gltf_pbr_2027_extension.gd`) or test suite
(`tests/test_t138_slice5_runtime_lod_sparse_morphs_ktx2_and_animated_hooks.py`) is authored or executed.

**Date:** 2026-12-26 | **Baseline commit:** `cfc65c4` (`PR #47`, `E78`) | **Package version:** `0.13.0`

---

## 1. Question, empirical baseline byte inventories, and architectural scope

Slices 1.1 (`E75`, `c22a26e`), 2 (`E76`/`E76.1`, `98811dc`), 3 (`E77`, `1d55c3b`), and 4 (`E78`,
`cfc65c4`) constructed the uncompressed high-poly Facet 2027 PBR + extension master stack:
conductor-aware SVBRDF delighting, 13-class 3D material segmentation, closed-manifold-guarded skin
subsurface hooks, Nyquist-clamped facial pores, two-layer `799`-vertex closed refractive eyes,
parallel-transport $90^\circ$ `KHR_materials_anisotropy` fur/hair flow + `400--1,300` silhouette
breakup cards, domain-masked `KHR_materials_{sheen,iridescence}` micro-surface presets, and
`Godot 4.7` / `UE 5.5` post-import hooks.

However, as explicitly scoped out in `E75` Section 3.5, `E77` Section 3.5, and `E78` Section 1,
the Slice 4 uncompressed PNG master assets remain un-decimated high-poly archival masters that far
exceed the `< 25,000,000` byte (`< 25.0 MB`) runtime character budget on dense hero and monster
meshes. Direct pre-spec byte, primitive, morph, and UV-seam inspection of the four Slice 4
showcase assets (`warden_hero`, `arachnid_8leg`, `obsidian_jackal`, `drell_knight`) established
five empirical facts that govern Slice 5:

1. **Exact measured baseline byte & primitive breakdown of the four Slice 4 assets:**
   - `warden_hero_2027_slice4.glb` (`161,811,564 B` = `161.81 MB`):
     - `textures_bytes`: `92.08 MB` (`42` lossless PNG images, led by `IMG[31] M_HeroBodyOutfit_micro2027_orm`
       `4096x4096` `23.53 MB`, `IMG[30] M_HeroBodyOutfit_micro2027_bc` `4096x4096` `22.37 MB`,
       `IMG[7] bust_outfit_albedo_delit2027` `4096x4096` `17.62 MB`, `IMG[32] M_HeroBodyOutfit_micro2027_nrm`
       `4096x4096` `4.54 MB`, and `IMG[16..21] M_Face_skin2027_*` `2048x2048` `15.31 MB`);
     - `geometry_pos_nrm_tan_uv_idx_bytes` + `skin_joints_weights_ibm_bytes`: `43.94 MB + 13.33 MB = 57.27 MB`,
       **96.1% of which resides in exactly two zero-morph (`targets = 0`) skinned primitives**:
       `MESH[2.0] HeroBody` (`365,577` vertices, `208,644` unique 3D positions, `69.2%` UV-seam-split,
       `433,095` triangles) and `MESH[3.0] HeroHair` (`264,608` vertices, `125,000` unique 3D
       positions, `83.8%` UV-seam-split, `244,221` triangles);
     - **All 12 remaining meshes combined** (`HeadSkin` `14,425` verts / `27,840` tris across `3`
       primitives carrying `32` FACS targets; `M_CorneaLeft` and `M_CorneaRight` `799` verts /
       `1,536` tris each; `M_ScleraLeft` and `M_ScleraRight` `799` verts each; `M_GumsTongue`
       `3,368` verts; `M_Teeth` `5,362` verts; `M_EyeLashes` `1,368` verts; `M_LacrimalFluid`
       `408` verts; `M_EyeOcclusion` `304` verts; `CollarLiningSeal` `250` verts; and
       `GroomBreakupCards` `5,760` verts / `4,320` tris) total **only `33,587` vertices
       (`50,380` triangles, `~2.7 MB` geometry + skin)** -- meaning every facial, ocular, oral,
       and groom-card primitive can remain **100% untouched and `SHA-256` byte-identical**;
     - `morph_targets_bytes`: `11,213,520 B` (`11.21 MB` across `42` dense float32 `VEC3` morph
       target accessors, the vast majority of whose per-vertex deltas equal zero outside local
       brow, lid, cheek, or lip zones);
     - `animations_bytes`: `0.788 MB`.
   - `arachnid_8leg_2027_slice4.glb` (`103,813,540 B` = `103.81 MB`):
     - `geometry_0`: `702,322` vertices (`53.4%` UV-seam-split), `994,419` triangles, `targets = 0`,
       `30`-joint skin (`48.70 MB` geometry + `14.15 MB` skinning);
     - `GroomBreakupCards`: `4,320` vertices / `3,240` triangles (`540` cards, unskinned in Slice 4);
     - `textures_bytes`: `40.86 MB` (`3` `4096x4096` maps + `8` `<= 1024x1024` extension maps);
     - `animations_bytes`: `0.077 MB` (`arachnid_tetrapod_walk`).
   - `obsidian_jackal_2027_slice4.glb` (`20,842,400 B` = `20.84 MB`):
     - `geometry_0`: `143,104` vertices, `176,864` triangles (`9.97 MB` geometry, `skins = 0`);
     - `GroomBreakupCards`: `7,040` vertices / `5,280` triangles (`880` pelt cards);
     - `textures_bytes`: `10.87 MB`.
   - `drell_knight_2027_slice4.glb` (`9,639,308 B` = `9.64 MB`):
     - `geometry`: `23,999` triangles (`1.15 MB` geometry, `_CLOTH_PIN` + `_WIND_WEIGHT`, `skins = 0`);
     - `textures_bytes`: `8.48 MB` (`3` `2048x2048` + `1` `1024x1024`).
2. **Why UV-seam-locked decimation fails and why 3D-welded quadric decimation + `xatlas` +
   3D-reprojected multi-extension raycast transfer is required:**
   Because `53.4%`--`83.8%` of vertices on `HeroBody`, `HeroHair`, and `arachnid_8leg` lie on UV
   chart boundaries from `35,000`-island Dual-Contouring `xatlas` unwraps, seam-preserving quadric
   decimation (`delimit={'UV'}`) stalls before reaching `10x--25x` reduction. Welding 3D positions
   (`1e-5 m`), running quadric decimation in 3D, unwrapping consolidated low-poly `xatlas` UV0
   (`island_margin = 0.002`), and computing final-UV `MikkTSpace` `TANGENT (VEC4)` solves the
   polygon budget cleanly -- **provided** tangent-space vector maps (`normalTexture` and
   `anisotropyTexture` `RG`) are **reprojected through 3D object space** rather than copied as raw
   `(R, G, B)` texels across rotated `xatlas` charts.
3. **Core glTF 2.0 `accessor.sparse` avoids non-standard `extensionsRequired` blockers:**
   Unlike `KHR_mesh_quantization` or `EXT_meshopt_compression` (which require `extensionsRequired`
   entries and drop or alter unquantized float32 attribute hashes), core glTF 2.0 Section 3.6.2.3
   `accessor.sparse` with omitted base `bufferView` and `byteOffset` is part of baseline glTF 2.0,
   requires **zero** extension declarations, and is already decoded natively by `tools/glb_compact.py`,
   `tools/mikktspace_tangents.py`, `tools/dual_glb_pack.py`, `tools/charter_preflight.py`,
   `Blender 5.2.6 LTS`, and `Godot 4.7-stable`.
4. **Stock `Godot 4.7-stable` KTX2 sRGB pre-linearization boundary (`E75`):**
   As measured in `E75`, stock `Godot 4.7-stable` (`modules/ktx`) pre-linearizes
   `KHR_DF_TRANSFER_SRGB` UASTC KTX2 textures into `8-bit` `FORMAT_RGBA8` (`256 -> 182` distinct
   code values), causing double-sRGB darkening when bound to `source_color` shader inputs.
   `FacetGltfPbr2027Extension` must keep `compensate_ktx2_srgb: bool = false` off by default, and
   when explicitly opted into for `Godot 4.7` KTX2 runtime scenes, apply inverse sRGB compensation
   to `KHR_texture_basisu` color textures across both `StandardMaterial3D` and promoted
   `ShaderMaterial` uniforms while labeling compensated renders explicitly alongside lossless
   `*_runtime_master.glb` (PNG) and stock uncompensated KTX2.
5. **End-to-end animated Vulkan dogfood (`Facet 2027` + `Armature v0.12.0`):**
   Static T-pose / rest-pose renders do not exercise skeletal skinning, `GroomBreakupCards`
   attachment under joint articulation, `accessor.sparse` facial blendshape playback, or animated
   `ShaderMaterial` / `StandardMaterial3D` shading in Vulkan. Slice 5 therefore pairs `< 25 MB`
   runtime packaging with live `60 Hz` multi-morphology + `60 Hz` JALI `FACE_PMBANK_v1` facial
   animation playback inside `Godot 4.7-stable` Vulkan (`30 fps` H.264 `.mp4` + temporal contact
   sheet + Cycles high-poly vs runtime comparison sheet).

---

## 2. Mathematical & algorithmic specification

### 2.1 Selective zero-morph 3D decimation, attribute transfer & 3D-reprojected multi-extension raycast bake (`tools/runtime_lod_pack.py`)

1. **Primitive selection & untouched-mesh cryptographic lock:**
   - Every primitive carrying `targets` (`len(prim.get("targets") or []) > 0`), every ocular /
     oral / lash / seal primitive (`M_Cornea*`, `M_Sclera*`, `M_Eye*`, `M_Lacrimal*`, `M_Teeth*`,
     `M_Gums*`, `CollarLiningSeal`), and every `GroomBreakupCards` mesh is marked **LOCKED** (`0`
     vertices decimated; decoded vertex attributes and index buffers preserved bit-identically).
   - Zero-morph surface primitives exceeding `max_prim_tris` (default `32,000` triangles, e.g.
     `HeroBody`, `HeroHair`, `arachnid_8leg` `geometry_0`, `obsidian_jackal` `geometry_0`) are
     selected for 3D-welded quadric decimation to per-primitive target budgets (`target_tris`).
2. **3D-welded quadric decimation, `xatlas` UV0, MikkTSpace tangents & surface attribute transfer:**
   - Positions on selected high-poly primitive $\mathcal{M}_{\text{hi}}$ are welded within
     `1e-5 m` and decimated via `Open3D` `simplify_quadric_decimation` (`boundary_weight = 2.0`),
     removing degenerate and non-manifold triangles.
   - Consolidated low-poly `xatlas` UV0 (`margin` scaled to `>= 4 px` at target bake resolution) is
     generated on $\mathcal{M}_{\text{lo}}$, area-weighted smooth vertex normals are computed from
     3D-welded faces, and `mikktspace_tangents.compute_mikktspace_tangents` locks OpenGL `+Y`
     `TANGENT (VEC4)` frames $(\mathbf{T}_{\text{lo}}, \mathbf{B}_{\text{lo}}, \mathbf{N}_{\text{lo}})$
     with $\mathbf{B} = (\mathbf{N} \times \mathbf{T})\, T_w$.
   - Vertex-level attributes (`JOINTS_0`, `WEIGHTS_0`, `_CLOTH_PIN`, `_WIND_WEIGHT`,
     `_MATERIAL_DOMAIN`) transfer from $\mathcal{M}_{\text{hi}}$ onto each low-poly vertex via
     `cKDTree` nearest-surface / `k = 4` inverse-distance surface consensus on 3D positions:
     - Top-4 joint influences are accumulated across the `k = 4` nearest high-poly vertices, sorted
       descending, truncated to 4 slots, and normalized to exact partition of unity
       ($\sum_{s=0}^{3} w_s = 1.0$, residual $\le 10^{-6}$);
     - Continuous scalar attributes (`_CLOTH_PIN`, `_WIND_WEIGHT`) use inverse-distance weighted
       averaging clamped to `[0.0, 1.0]`; discrete `_MATERIAL_DOMAIN` uses majority vote (`uint8`).
3. **3D object-space reprojection of `normalTexture` and `anisotropyTexture` across rotated UV charts:**
   Using `bake_high_to_low_warp`'s `2x2` SSAA double-wall correspondence (`Warp` CUDA BVH or
   `Open3D` Embree fallback) mapping each covered low-poly UV texel $(u, v)$ with interpolated
   frame $(\mathbf{T}_{\text{lo}}, \mathbf{B}_{\text{lo}}, \mathbf{N}_{\text{lo}})$ to high-poly
   triangle $f_{\text{hi}}$ at barycentrics $(w_0, w_1, w_2)$ with high-poly UV $(u_{\text{hi}}, v_{\text{hi}})$
   and high-poly MikkTSpace frame $(\mathbf{T}_{\text{hi}}, \mathbf{B}_{\text{hi}}, \mathbf{N}_{\text{hi}})$:
   - **Normal map 3D reprojection:** If $\mathcal{M}_{\text{hi}}$ carries a `normalTexture`, its
     decoded tangent normal $\mathbf{n}_{\text{ts,hi}} = (2 c_R - 1,\, 2 c_G - 1,\, 2 c_B - 1)$
      lifts into 3D object space and projects onto the low-poly MikkTSpace basis:
     $$\mathbf{n}_{\text{obj}} = \text{normalize}\!\left(n_x \mathbf{T}_{\text{hi}} + n_y \mathbf{B}_{\text{hi}} + n_z \mathbf{N}_{\text{hi}}\right), \qquad \mathbf{n}_{\text{ts,lo}} = \text{normalize}\!\left(\mathbf{n}_{\text{obj}} \cdot \mathbf{T}_{\text{lo}},\, \mathbf{n}_{\text{obj}} \cdot \mathbf{B}_{\text{lo}},\, \max(\mathbf{n}_{\text{obj}} \cdot \mathbf{N}_{\text{lo}},\, 0.05)\right)$$
     (falling back to $\mathbf{n}_{\text{obj}} = \mathbf{N}_{\text{hi}}$ when no high-poly
     `normalTexture` exists).
   - **Anisotropy flow map 3D reprojection (`KHR_materials_anisotropy`):** Given high-poly
     `anisotropyTexture` sample $(a_R, a_G, a_B) \in [0, 1]^3$, the encoded $90^\circ$-rotated
     highlight tangent $\mathbf{d}_{\text{ts,hi}} = (2 a_R - 1,\, 2 a_G - 1)$ lifts into 3D object
     space, projects onto the low-poly tangent plane, and re-normalizes while preserving mask
     channel $B = a_B$:
     $$\mathbf{d}_{\text{obj}} = d_x \mathbf{T}_{\text{hi}} + d_y \mathbf{B}_{\text{hi}}, \qquad \tilde{\mathbf{d}}_{\text{lo}} = \left(\mathbf{d}_{\text{obj}} \cdot \mathbf{T}_{\text{lo}},\, \mathbf{d}_{\text{obj}} \cdot \mathbf{B}_{\text{lo}}\right), \qquad \mathbf{d}_{\text{ts,lo}} = \begin{cases} \tilde{\mathbf{d}}_{\text{lo}} / \|\tilde{\mathbf{d}}_{\text{lo}}\|_2 & \|\tilde{\mathbf{d}}_{\text{lo}}\|_2 > 10^{-4} \\ (1, 0) & \text{otherwise} \end{cases}$$
   - **Color & scalar extension texture transfer:**
     - sRGB color textures (`baseColorTexture`, `emissiveTexture`, `sheenColorTexture`,
       `specularColorTexture`, `diffuseTransmissionColorTexture`) filter in **IEC 61966-2-1 linear
       light** (`srgb_to_linear` -> bilinear + `2x2` SSAA -> `linear_to_srgb`), preserving alpha
       linearly;
     - Linear data textures (`metallicRoughnessTexture`, RGBA `sheenRoughnessTexture` with roughness
       in `A`, RGBA `specularTexture` with factor in `A`, `iridescenceTexture` `RG`, RGBA
       `diffuseTransmissionTexture` with factor in `A`) filter linearly across all active channels;
     - Uncovered UV gutter texels fill via lockstep non-wrapping Euclidean Distance Transform (EDT)
       nearest-valid-texel dilation so mip chains never bleed background values across seams.

### 2.2 Core glTF 2.0 `accessor.sparse` morph-target encoding (`sparsify_glb_morph_targets`)

For every float32 `VEC3` morph target accessor (`POSITION`, `NORMAL`, `TANGENT` deltas) with vertex
count $V \ge 64$:
1. Compute per-vertex Euclidean norm $\|\boldsymbol{\delta}_i\|_2$. Select active indices
   $I = \{i \in [0, V) : \|\boldsymbol{\delta}_i\|_2 > \epsilon_{\text{morph}}\}$ with default
   $\epsilon_{\text{morph}} = 1.0 \times 10^{-5}\text{ m}$ (`0.01 mm`).
2. Compare dense byte cost $12 V$ against sparse byte cost $K (12 + s_{\text{idx}})$, where
   $K = |I|$ and $s_{\text{idx}} = 2$ (`UNSIGNED_SHORT`, `5123`) if $V \le 65535$ else $4$
   (`UNSIGNED_INT`, `5125`).
3. Whenever $K / V \le 0.60$ and $K (12 + s_{\text{idx}}) < 0.85 \cdot (12 V)$:
   - Append 4-byte-aligned `indices` and `values` `bufferView`s (with `min` / `max` recomputed on
     the thresholded array where zeroed sub-`0.01 mm` entries become exact `0.0`);
   - Emit a core glTF 2.0 zero-initialized sparse accessor (`"sparse": {"count": K, "indices": ..., "values": ...}`),
     omitting `"bufferView"` and `"byteOffset"` on the base accessor per glTF 2.0 JSON Schema.

### 2.3 Role-aware atlas budget & KTX2 UASTC + Zstd packaging

1. Unreferenced images, textures, accessors, and `bufferView`s left behind after replacing
   high-poly body/hair maps or shared-material cleanup are pruned via
   `glb_compact.compact_glb_bin(prune_unused=True)`.
2. Role-aware resolution capping (`downsample_glb_textures_role_aware`) enforces configurable maximum
   dimensions (`max_primary_res = 2048` on primary body/face `baseColor`/`normal`/`ORM` maps,
   `max_extension_res = 1024` on secondary extension maps, preserving `width % 4 == 0` and
   `height % 4 == 0`, using IEC 61966-2-1 linear-light box/Lanczos downsampling on sRGB color maps
   and unit-renormalization on normal maps).
3. `dual_glb_pack.pack_dual_deliverable_glbs` emits paired `*_runtime_master.glb` (lossless PNG)
   and `*_runtime_ktx2.glb` (Khronos `ktx create --encode uastc --uastc-rdo --uastc-rdo-m --zstd 18 --generate-mipmap`)
   with binary DFD checks (`TF=2/BT.709` on sRGB maps; `TF=1/UNSPECIFIED` on linear maps) and
   SHA-256 decoded attribute + sparse-morph survival checks.

### 2.4 Multi-morphology & `60 Hz` facial animation compilation + Godot `4.7` Vulkan showcase

1. **Runtime skeletal & facial compilation (`Armature v0.12.0` + `face_mocap_bake.py`):**
   - `warden_hero`: replace legacy test clips with `60 Hz` `sprint86_pose_compiler` `patrol_walk`
     skeletal locomotion + `60 Hz` `face_mocap_bake.py` JALI speech/blink (`FACE_PMBANK_v1`,
     `1,200 B`, `profile="warden"`) driving the `32` sparse FACS morph targets on `HeadSkin` and
     head/jaw/eye joints simultaneously;
   - `obsidian_jackal`: compile `25`-joint quadruped geodesic skeleton (`multimorph_mocap.compile_multimorph_rig(..., "quadruped")`),
     transfer nearest-surface `JOINTS_0`/`WEIGHTS_0` onto `GroomBreakupCards` so all `880` pelt
     cards deform coherently with the body, and bake `60 Hz` `quadruped_trot` (`QUADRUPED_PMBANK_v1`,
     `1,280 B`);
   - `arachnid_8leg`: transfer nearest-surface `JOINTS_0`/`WEIGHTS_0` from the `30`-joint arachnid
     body onto `GroomBreakupCards` (`540` setae cards) and drive `60 Hz` `arachnid_tetrapod_walk`
     (`ARACHNID_PMBANK_v1`, `1,052 B`);
   - `drell_knight`: compile `armature` humanoid skeleton + `60 Hz` `heavy_plate_march` clip while
     retaining `_CLOTH_PIN` and `_WIND_WEIGHT` custom vertex attributes.
2. **Godot `4.7` opt-in KTX2 sRGB compensation (`FacetGltfPbr2027Extension.compensate_ktx2_srgb`):**
   - Default `compensate_ktx2_srgb = false` preserves stock texture loading.
   - When `compensate_ktx2_srgb = true` and `gltf_json` binds an sRGB texture role
     (`baseColorTexture`, `emissiveTexture`, `sheenColorTexture`, `specularColorTexture`,
     `diffuseTransmissionColorTexture`) through `KHR_texture_basisu` whose imported Godot `Image`
     was uncompressed/pre-linearized into `FORMAT_RGB8` / `FORMAT_RGBA8`, apply exact IEC 61966-2-1
     `linear_to_srgb` LUT re-encoding once per `image_index` (cached across materials), update both
     `StandardMaterial3D` (`albedo_texture`, `emission_texture`, `rim_texture`) and promoted
     `ShaderMaterial` uniforms (`tex_albedo`, `tex_sheen_col`), and record
     `ktx2_srgb_compensated_textures` in `last_import_receipt`.

---

## 3. Five falsifiable pre-registered predictions (`P1`--`P5`)

### `P1` -- 3D-reprojected multi-extension raycast bake & untouched facial/ocular/groom lock
- **`P1.1` (Rotated-UV 3D normal & anisotropy reprojection discriminator):**
  On a curved analytical multi-extension fixture where the low-poly UV0 chart is rotated `90 deg`
  relative to the high-poly UV0 chart, naive byte-copy transfer of `normalTexture` and
  `anisotropyTexture` incurs **`median 3D object-space angular error >= 45.0 deg`**, whereas
  `runtime_lod_pack.py`'s 3D object-space reprojection achieves **`median 3D normal angular error <= 8.0 deg`**
  and **`median 3D anisotropy highlight-axis angular error <= 8.0 deg`**, while preserving RGBA
  Alpha `sheenRoughnessTexture`, RGBA `specularTexture`, `iridescenceTexture` `(R, G)`, and RGBA
  Alpha `diffuseTransmissionTexture` within `MAE <= 0.03`.
- **`P1.2` (Selective zero-morph decimation & `SHA-256` facial/ocular/groom preservation):**
  On `warden_hero`, all `12` facial, ocular, oral, and groom-card meshes (`HeadSkin`,
  `M_CorneaLeft`, `M_CorneaRight`, `M_ScleraLeft`, `M_ScleraRight`, `M_GumsTongue`, `M_Teeth`,
  `M_EyeLashes`, `M_LacrimalFluid`, `M_EyeOcclusion`, `CollarLiningSeal`, `GroomBreakupCards`)
  retain **`100%` `SHA-256` decoded vertex-attribute and index byte identity** (`FACE_RIG:F5 == 0.0 m`
  and `799/799` winding-number eye containment intact), while `HeroBody + HeroHair` decimate from
  `677,316 -> <= 55,000` combined triangles, `arachnid_8leg` `geometry_0` decimates from
  `994,419 -> <= 45,000` triangles (`GroomBreakupCards` untouched), and `obsidian_jackal`
  `geometry_0` decimates from `176,864 -> <= 30,000` triangles (`GroomBreakupCards` untouched), with
  `WEIGHTS_0` partition-of-unity residual `<= 1.0e-5` and `0` `charter_preflight` `Gate S2/S3/S4`
  failures.

### `P2` -- Core glTF 2.0 `accessor.sparse` morph-target re-encoding
- **`P2.1`:** Re-encoding zero-dominated morph target delta accessors (`||delta||_2 <= 1.0e-5 m`
  and `nnz_ratio <= 0.60`) as core glTF 2.0 `accessor.sparse` reduces `warden_hero`
  `morph_targets_bytes` (`11,213,520 B`) by **`>= 55.0%`** (`<= 5,046,084 B`) with
  **`max_abs_err_m <= 1.0e-5` (`0.01 mm`)** across all `42` morph target accessors and **`0`**
  non-standard geometry or morph extensions added to `extensionsRequired`.

### `P3` -- `< 25 MB` runtime KTX2 byte budget, binary DFD compliance & byte-inventory reconciliation
- **`P3.1`:** Across all four showcase assets (`warden_hero`, `arachnid_8leg`, `obsidian_jackal`,
  `drell_knight`), `*_runtime_ktx2.glb` measures **`< 25,000,000` bytes (`< 25.0 MB`)** on disk,
  with `min_transcode_psnr_db >= 32.0 dB`, `100%` binary KTX2 DFD compliance (`TF=2, Primaries=1`
  on sRGB maps; `TF=1, Primaries=0` on linear maps; `width % 4 == 0`, `height % 4 == 0`), `0`
  orphaned `bufferViews`, and exact arithmetic reconciliation of `compute_glb_byte_inventory`
  categories to `total_file_bytes`. Any asset exceeding `25,000,000` bytes fails `P3.1` and is
  reported without retuning the budget threshold.

### `P4` -- Multi-morphology & `60 Hz` facial animation compilation across runtime assets
- **`P4.1`:** Compiling `60 Hz` `LINEAR` skeletal and facial animations onto the `< 25 MB` runtime
  assets (`warden_hero` skeletal `patrol_walk` + `60 Hz` JALI `FACE_PMBANK_v1` `1,200 B` facial
  clip; `obsidian_jackal` `25`-joint quadruped rig + `QUADRUPED_PMBANK_v1` `1,280 B`
  `quadruped_trot` with skinned `GroomBreakupCards`; `arachnid_8leg` `30`-joint
  `arachnid_tetrapod_walk` with skinned `GroomBreakupCards`; `drell_knight` humanoid rig +
  `heavy_plate_march`) loads cleanly in `Godot 4.7-stable` with valid `AnimationPlayer` clips
  (`clip_count >= 1`, `duration_s >= 1.0`), `0` `NaN`/`Inf` deformed vertices across sampled frames,
  and `max_deformed_edge_stretch <= 3.50` across body and groom-card primitives.

### `P5` -- Live `Godot 4.7-stable` Vulkan animated showcase MP4 & Cycles high-poly vs runtime comparison
- **`P5.1` (Live Vulkan animated 4-character game-scene showcase):**
  Live `Godot 4.7-stable` Vulkan renders a `30 fps` H.264 `.mp4` (`>= 1280x720`, `>= 90` frames /
  `>= 3.0 s`) + a `4 x 4` temporal phase contact sheet (`u = 0.00, 0.25, 0.50, 0.75`) driving all
  four animated runtime characters simultaneously under `FacetGltfPbr2027Extension` (`0` Vulkan or
  GDScript compile errors; compensated KTX2 sRGB mode vs lossless PNG runtime master explicitly
  labeled).
- **`P5.2` (Cycles 32-bit OpenEXR high-poly vs runtime comparison & strict `[24, 46] px` typography):**
  Blender `5.2.6 LTS` Cycles (`32-bit` float OpenEXR, `0 NaN / 0 Inf`) renders a side-by-side
  photoreal PBR comparison sheet contrasting Slice 4 High-Poly Master (`161.81 MB` / `103.81 MB`)
  against Slice 5 `< 25 MB` Runtime Master & KTX2 across all four showcase assets, with **100% of
  rendered text elements** (banner titles, banner sub-headers, panel titles, AND secondary card
  subtitles) strictly inside **`[24, 46] px`** (`0` `< 24 px` captions, `0` text overlaps, and `0`
  false-color diagnostic panels mixed into photoreal PBR sheets).

---

## 4. Compensators, stopping rules, and scientific discipline

1. **Read-only baseline protection:** Slice 4 input GLBs in scratch storage are opened strictly
   read-only (`SHA-256` recorded before and after `E79`); all runtime masters, KTX2 deliverables,
   `.pmbank` binaries, OpenEXR frames, MP4 video, and PNG sheets write to an isolated `slice5`
   output directory.
2. **Pre-registration integrity:** Thresholds in `P1`--`P5` are locked in this initial commit prior
   to writing tool or benchmark code. Any mid-run physical discovery or corrective change must be
   appended as a dated `Amendment` preserving original baseline measurements alongside corrective
   re-runs, and any failed or mixed clause must be scored `FALSIFIED` or `MIXED` without editing
   the pre-registered threshold.
3. **Single-lane GPU discipline:** All `Warp` CUDA bakes, Cycles `32-bit` OpenEXR renders, and
   `Godot 4.7` Vulkan captures execute sequentially (`1` GPU process at a time on RTX 5090).
4. **Director visual & motion ruling:** Passing numerical gates `P1`--`P5` establishes technical
   delivery only; visual fidelity of the `< 25 MB` runtime assets and motion quality of the animated
   Vulkan showcase remain strictly reserved for the Director's inspection of the `.mp4` and
   full-resolution comparison sheets.

---

## 5. Amendment 1 (2026-12-26) -- High-poly anisotropy gutter de-contamination, UASTC RDO step-down & multi-material atlas tiering

### 5.1 Initial Gate S5 ANDON & 43-texture byte-inventory observations on `warden_hero`

During initial execution against commit `1ab0aae`, `P1.1` and `warden_hero` high-to-low retopology,
`xatlas` UV0 unwrap, multi-extension raycast reprojection, and `accessor.sparse` morph re-encoding
(`11,213,520 B -> 1,473,952 B`, `-86.86%`) completed cleanly, surfacing three diagnostic findings on
`warden_hero` (`16` materials, `43` embedded textures):

1. **`M_HeroBodyOutfit_lod_aniso` (`image 35`, `31.75 dB < 32.00 dB`):**
   Over `96%` of `M_HeroBodyOutfit` carries Khronos anisotropy strength mask `B == 0` (non-anisotropic
   coat, leather, and steel), where `(R, G)` carries zero shading weight (`anisotropyStrength * B == 0`).
   Projecting neutral `(1.0, 0.0)` into randomly rotated `xatlas` low-poly UV charts painted `[0, 255]`
   `(R, G)` steps across `B == 0` seams, scoring `31.75 dB` under `linear_data` RDO (`--uastc-rdo-l 0.75`).
2. **`M_HeroHair_lod_aniso` (`image 42`, `29.83 dB < 32.00 dB` before gutter de-contamination -> `34.88 dB` after):**
   In Slice 4 (`E78`), `M_HeroHair`'s high-poly `anisotropyTexture` (`img 37`) left `75.75%` empty
   UV gutter at `(255, 128, 0)` (`B = 0`). Raycast hits near high-poly UV seams bilinearly blended
   active hair texels (`B = 255`) with empty `B = 0` gutter, injecting `B`-channel seam noise
   (`MSE = 80.3`, `grad = 52.08`). Also, `boundary_weight = 2.0` on `HeroHair`'s `34,020` open
   strand edges stalled quadric decimation at `22,081` triangles (`41,134` UV-split vertices).
3. **Uncalibrated 43-texture `warden_hero` KTX2 byte total (`42,535,384 B` / `42.54 MB`):**
   Once all `43` textures passed Gate S5 (`min_transcode_psnr_db = 34.88 dB`), uniform
   `2048` primary / `1024` extension caps across `43` mipmapped UASTC+Zstd textures totaled
   `30,907,397 B` of textures (`18.51 MB` across six `2048x2048` maps + `12.40 MB` across thirty-four
   `1024x1024` oral/ocular/backhead/hair/extension maps) plus `11.63 MB` of geometry, skin, sparse
   morphs, and JSON (`42.54 MB > 25.00 MB`).

### 5.2 Corrective implementation (all pre-registered thresholds unchanged)

1. **High-poly `anisotropyTexture` UV gutter de-contamination & `B == 0` neutral clamp (`tools/runtime_lod_pack.py`):**
   Active `B > 0` `(R, G)` tangent directions in `src_an` dilate `8 px` into `B == 0` neighbors prior
   to bilinear sampling; on predominantly hair/fur-pelt materials (`"hair"` or `>= 40%` of valid
   surface ray hits landing on active `B > 0` texels, covering `M_HeroHair` at `58.5%` and
   `obsidian_jackal` pelt body at `~52%`, which scored `31.74 dB` on `2f21b47` before normalizing
   inner Dual-Contouring wall / UV gutter `B == 0` seam oscillation -> `34.65 dB`), `src_an` channel
   `B` normalizes to its active exterior-strand median plateau; on sparse multi-domain outfits
   (`M_HeroBodyOutfit` `3.8%`, `arachnid_8leg` `< 10%`), inactive `B <= 1.5 / 255.0` texels clamp
   cleanly to neutral `+T` `(255, 128, 0)`.
2. **Deterministic UASTC RDO step-down (`tools/dual_glb_pack.py`):**
   If a dense multi-chart directional or microsurface atlas scores `< 32.5 dB` under default RDO
   smoothing, `encode_png_to_ktx2_uastc` re-encodes that image without RDO at `--uastc-quality 3`
   (and `--uastc-quality 4` exhaustive search if still `< 32.5 dB`) under `--zstd 18`
   (`uastc_rdo_stepdown = true`).
3. **Open-strand hair decimation & `20+`-image multi-material runtime tiering (`tools/runtime_lod_pack.py`):**
   Multi-primitive hair submeshes cap share at `22%` of `target_total_decimated_tris` with
   `boundary_weight = 0.25`. On dense multi-material assets (`len(images) >= 20`), focal `M_Face`
   `baseColorTexture` retains full `max_primary_res` (`2048x2048` -- keeping `M_Face` `normalTexture`
   at `2048x2048` left `warden_hero` at `27.35 MB` on `bd5607a` due to `3.70 MB` of 2K normal blocks),
   while `M_Face` `normalTexture`/`ORM`, primary body `baseColor`/`normal`/`ORM`, `anisotropyTexture`,
   and `>= 10,000`-triangle tangent normal maps (`M_HeroHair_lod_nrm`, `35.38 dB` at `1024x1024` vs
   `30.29 dB` at `512x512`) cap at `1024x1024`, and auxiliary oral, ocular, backhead, solid-hair
   `baseColor`/`ORM`, and secondary scalar extension maps cap at `512x512`. Also ensures
   `_resize_u8_role` returns writable `uint8` arrays before post-resize direction renormalization.
4. **Unchanged pre-registered thresholds:**
   Both `min_transcode_psnr_db >= 32.0 dB` (Gate S5) and `< 25,000,000` bytes (`P3.1`) remain
   strictly unchanged.

---

## 6. Amendment 2 (2026-12-26) -- Visual-audit double-wall coat ray-miss recovery, 8-vertex groom-card root skin lock & PiP framing

### 6.1 Full-resolution visual audit findings on `b4bf4bb`

On commit `b4bf4bb`, all four showcase deliverables completed `< 25 MB` KTX2 packaging (`warden_hero`
`23.79 MB` / `33.43 dB`, `arachnid_8leg` `18.74 MB` / `36.03 dB`, `obsidian_jackal` `15.58 MB` /
`33.19 dB`, `drell_knight` `9.08 MB` / `45.49 dB`), `P4` `60 Hz` multi-morphology + JALI compilation,
live `Godot 4.7` Vulkan `.mp4` capture, and `12` Cycles `32-bit` OpenEXR renders (`0 NaN/Inf`). Direct
visual inspection of the proof sheets and `.mp4` frames identified three defects before presentation:

1. **`HeroBody` double-wall coat raycast misses (`25,741` unresolved sub-texels, `0.63408` ray hit fraction):**
   Decimating `warden_hero` `HeroBody` (`433,095 -> 20,066` triangles) across its `3-5 mm` Dual-Contouring
   double-walled trenchcoat caused `36.6%` of finite-cage inward/outward rays to start behind the outer
   coat wall, strike the back-facing inner wall, reject as backfacing, and fall back to neutral
   `(0.214041, 0.214041, 0.214041)` (`sRGB 128`) grey triangles across the burgundy coat and shirt.
   Both pre-Amendment-2 rejected renders are preserved in the evidence bundle with SHA-256 digests:
   - `rejected_pre_amend2_cycles_warden_s5_rt_5500k.png` (`12d3722564d4af928370d10f4bf1d2ee36fab9fef6939e591b3fb591b0c657f3`)
   - `rejected_pre_amend2_godot47_warden_optin_comp.png` (`b61a1f625769f55021816ae89dbc5391f18260bb7e8be7babe7058850f26fa4b`)
2. **Per-vertex vs card-root skinning on `obsidian_jackal` `GroomBreakupCards` (`13.2975` card edge stretch) & opposite-wall limb weight transfer:**
   Transferring `JOINTS_0`/`WEIGHTS_0` independently onto each vertex of an `8`-vertex `3`-segment
   groom card near hip/shoulder joints allowed card tips and roots to bind to different limb segments
   (`max_groom_card_edge_stretch = 13.2975`), while Euclidean-only `k = 4` `cKDTree` body weight
   transfer ignored vertex normal orientation across narrow inter-limb gaps (note: untouched Slice 4
   high-poly `HeroBody` itself carries `p95 = 1.119`, `p99 = 2.722`, `max = 57.195` edge stretch across
   `< 0.5%` topological coat-hem bridge triangles).
3. **Showcase PiP camera elevation & studio key/rim exposure:**
   In the `1600x900` Vulkan `.mp4`, the `360x360` PiP inset targeted `0.83 * height` (neck/chin),
   cropping Warden's upper eyes, and `2.15 / 2.35` directional light energy over-exposed flat
   `0.356`-roughness hair cards.

### 6.2 Corrective implementation (all pre-registered thresholds unchanged)

1. **Front-facing `cKDTree` barycentric ray-miss recovery (`tools/runtime_lod_pack.py`):**
   Unresolved ray samples (`~res_m`) query `k = 24` nearest high-poly triangle centroids, selecting
   the nearest front-facing outer-wall triangle (`dot(n_hi, n_lo) > 0.05` within `0.08 * l_max`) and
   projecting onto its plane for clamped barycentrics `(w0, w1, w2)`. Pure raycast hits
   (`direct_or_probe_hit_fraction`, `unresolved_ray_samples`), fallback recoveries
   (`front_kdtree_fallback_samples`), and final `unresolved_samples` are reported separately.
2. **Normal-gated 3D weight transfer & `8`-vertex groom-card root lock (`tools/runtime_lod_pack.py`):**
   `transfer_vertex_attributes_3d` gates `k = 12` candidate weights by normal agreement when normals
   are supplied, and `transfer_skin_weights_to_attachment_meshes` binds all `8` vertices of each
   `GroomBreakupCards` ribbon to its root midpoint (`max_groom_card_edge_stretch -> 1.0000`). Pre-registered
   `P4.1` `max_deformed_edge_stretch <= 3.50` remains unchanged; any residual topological coat/joint
   bridge micro-edges exceeding `3.50` are scored `MIXED` with `p95`/`p99`/`p99.9` and Slice 4
   high-poly baseline stretch disclosed alongside.
3. **PiP full-head framing & studio exposure calibration (`run_e79_slice5_benchmark.py`):**
   Raises PiP target to `0.895 * height` (`fov = 26.0`, `"Warden 60Hz JALI Speech"`) and balances
   Godot directional studio lights (`1.45` key / `1.35` rim).

---

## 7. Amendment 3 (2026-12-26) -- Pre-decimation inner-cavity culling, non-overlapping heightfield UV chart packing & baked-AO preservation

### 7.1 Post-Amendment-2 visual, frontal-ray & UV-collision audit on `307d618`

Although `Amendment 2` eliminated `100%` of unresolved bake samples (`unresolved_samples == 0`,
`warden_hero_runtime_ktx2.glb` `23.77 MB` / `33.62 dB`), full-resolution inspection of the `307d618`
`Godot 4.7` KTX2 sRGB honesty sheet (`1A`/`1C`) and Cycles runtime render (`1B`) revealed chest/lapel
interpenetration holes and dark charcoal coat blotches on `warden_hero` `HeroBody`. Direct frontal bust
raycasting (`10,000` `-Z` camera rays), 32-direction hemisphere sky-visibility measurement, and UV
triangle-overlap lookup isolated three coupled geometric causes:

1. **Hollow double-walled Dual-Contouring inner cavity & thin sub-layer interpenetration (`back_gn = 0.2030` vs `0.0020`):**
   In Slice 4, `HeroBody` (`433,095` triangles) is a `3-5 mm` hollow TRELLIS Dual-Contouring shell in
   which `61.5%` of triangles (`56.8%` of surface area) have `0.00` exterior hemisphere sky visibility
   (sealed interior cavity walls facing inward), plus shirt/skin sub-layers buried `2-6 mm` beneath
   overlapping coat flaps (`t_fwd < 0.0085 * ext_p`, `< 16%` sky escape); `arachnid_8leg` (`57.18%`)
   and `obsidian_jackal` (`41.60%`) carry the same hidden interior Dual-Contouring shell. Under `20x`
   quadric decimation (`433,095 -> 20,066` triangles), `15-25 mm` inner-wall chords poked outward
   through convex `3-5 mm` outer coat surfaces, raising frontally visible backfacing triangles
   (`back_gn`) from `0.2%` to `20.3%`.
2. **Multi-layer `+Z` UV overlap in `_unwrap_box6_charts_fallback` when Python `xatlas` is absent:**
   In environments without the optional `xatlas` C++ extension (`.venv` and hermetic CI),
   `_unwrap_box6_charts_fallback` projected all triangles sharing a dominant signed box axis (`0..5`)
   into a single shared `[3 x 2]` cell, colliding front red-coat faces (`z = +0.1108`), underlying
   charcoal shirt faces (`z = +0.0783`), leather strap faces, and `+Z`-facing rear folds
   (`z = -0.1054`) onto identical `UV0` texels (`(0.4285, 0.6467)`).
3. **`ORM.R` double-darkening & `27 mm` (`cage_frac = 0.015`) strap/undershirt reach:**
   On Slice 4 masters that already carry `4096x4096` baked `ORM.R` ambient occlusion (`mean = 220.8`),
   `np.minimum(ao_f32, src_ao)` double-darkened `ORM.R` (`p95` diff `106` u8), while `cage_frac = 0.015`
   (`27.0 mm` on a `1.80 m` figure) intercepted overhanging straps `12-20 mm` in front of the coat.
   Both `307d618` pre-Amendment-3 renders are preserved in the evidence bundle with SHA-256 digests:
   - `rejected_pre_amend3_godot47_ktx2_srgb_honesty_sheet.png` (`a242cd038957cec350e4245c46999c924ffc2fa2198611aea4b09d98bb000e9f`)
   - `rejected_pre_amend3_cycles_warden_s5_rt_5500k.png` (`78d6fa05df0dc1a6ae35ff01b5f3906410cfbf58cd514479b9daedb83856dd74`)

### 7.2 Corrective implementation (`tools/runtime_lod_pack.py`)

1. **Hemisphere + `+gn` sub-layer visibility filter (`filter_hidden_inner_shells`):**
   Prior to quadric decimation, attribute transfer, and high-to-low raycast baking on dense primitives
   (`n_faces >= 25,000`), `filter_hidden_inner_shells` traces `32` Fibonacci hemisphere rays plus a
   direct `+gn` thickness ray per high-poly triangle, culling `0%`-sky interior cavity walls and thin
   sub-layers (`t_fwd < 0.0085 * ext_p` with `< 16%` sky escape) while restoring any disconnected
   unhit exterior pocket `< 120` triangles (`HeroBody` `433,095 -> 155,075` exterior faces,
   `bake_hit: 0.63408 -> 0.998344`, `fb: 5`).
2. **Non-overlapping isometric connected-heightfield UV0 chart unwrapper (`_unwrap_box6_charts_fallback`):**
   Partitions welded same-axis face fans via BFS with an integer 2D occupancy-grid collision split
   whenever a fold overlaps a non-adjacent triangle in the same chart, then binary-search shelf-packs
   all disjoint isometric meter-scale charts into `[0, 1]^2` with `gutter_px` mip-safe padding.
3. **High-poly `ORM.R` preservation & tight `cage_frac = 0.0035` (`6.3 mm`):**
   Preserves already-baked spatial `src_ao` (`std > 0.015`) without secondary `ao_f32` double-darkening
   (retaining `np.minimum(ao_f32, src_ao)` when `src_ao` is flat/unbaked) and tightens default
   `cage_frac` from `0.015` to `0.0035`. All pre-registered `P1`--`P5` thresholds remain unchanged.
