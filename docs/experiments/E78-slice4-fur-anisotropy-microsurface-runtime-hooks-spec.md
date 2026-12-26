# E78 - 2027 Slice 4 Spec: Connection-Laplacian Anisotropic Fur & Breakup Cards, Domain-Masked Metric Micro-Surface Presets, and Godot 4.7 / UE 5.5 Runtime Post-Import Hooks

**Type:** pre-registered build and benchmark specification (**PRE-REGISTERED BEFORE TOOL CODE**).
Per `CLAUDE.md` and [E77 Section 6.3](E77-slice3-skin-stubble-pores-eyes-report.md), this
specification is written and committed to `docs/experiments/` on branch `feat/facet-2027-slice4`
before any Slice 4 tool code (`tools/compile_fur_groom.py`, `tools/microsurface_presets.py`,
`tools/godot/facet_gltf_pbr_2027_extension.gd`, `tools/unreal/facet_interchange_2027_pipeline.py`,
or `KHR_materials_{sheen,anisotropy,iridescence}` checks in `tools/charter_preflight.py`) is
authored or executed.

**Date:** 2026-12-26 | **Baseline commit:** `1d55c3b` (`PR #46`, `E77`) | **Package version:** `0.13.0`

---

## 1. Question, empirical baseline measurements, and architectural scope

Slices 1.1 (`E75`, `c22a26e`), 2 (`E76`/`E76.1`, `98811dc`), and 3 (`E77`, `1d55c3b`) delivered
high-to-low `Warp`/`Open3D` raycast baking, final-UV `TANGENT (VEC4)` export, dual
`*_master.glb` / `*_ktx2.glb` packaging, conductor-aware guided delighting
(`intrinsic_svbrdf_fuse.py`), 13-class 3D material segmentation (`segment_3d_materials.py`),
`--facial-follicle-guard` beard-stubble preservation, closed-manifold-gated glTF 2.0 translucent
skin, UV-Jacobian Nyquist-clamped 478-landmark pores, and closed two-layer water-clear refractive
eyes (`biophysical_skin_eyes.py`).

Direct pre-spec empirical probing of the 7-asset studio corpus, Blender `5.2.6 LTS`
(`hash 7ff2de0bb2c1`), and local Godot `4.7-stable (official)` (`hash 5b4e0cb0fd27`) established
five concrete physical and runtime facts that govern Slice 4's design:

1. **Measured specular highlight axis of `KHR_materials_anisotropy` in Cycles and Godot `4.7`
   (`90 deg` fiber-to-anisotropy rotation requirement):**
   An empirical 1-sphere render test on both Blender `5.2.6 LTS` Cycles (`Principled BSDF` via
   `io_scene_gltf2/blender/imp/KHR_materials_anisotropy.py`) and Godot `4.7-stable` Vulkan
   (`StandardMaterial3D.anisotropy_flowmap`) with tangent vector $\mathbf{d} = (+1, 0)$
   (horizontal `+X`, `anisotropyStrength = 0.90`, `anisotropyRotation = 0.0`) produced
   horizontal wing linear luminance `0.012999` vs vertical wing `0.000021` in Cycles (`619x`)
   and `0.019608` vs `0.000000` in Godot `4.7` Vulkan -- confirming that **both renderers stretch
   the specular highlight band ALONG the encoded tangent-space direction `(dx, dy)`**.
   Because cylindrical hair, fur, beard, and setae fibers running along unit tangent vector
   $\mathbf{f} = (f_x, f_y)$ scatter Kajiya-Kay / Marschner "angel-ring" highlights
   **perpendicular** to the fiber axis, `anisotropyTexture` `(R, G)` must encode the
   **$90^\circ$-rotated tangent-plane vector** $\mathbf{d}_{\text{aniso}} = (-f_y, f_x)$
   (with `anisotropyRotation = 0.0`), while directional Gabor fiber micro-normal ridges align
   **along** $(f_x, f_y)$. Under this convention, copying `anisotropyTexture` `(R, G)` directly
   to Godot `4.7` `StandardMaterial3D.anisotropy_flowmap` yields identical perpendicular hair
   highlight bands in both engines without an axis flip.
2. **Measured UV-Jacobian texel densities (`px/mm`) across garment, hide, armor, pelt, and
   exoskeleton atlases (two-scale Nyquist constraint):**
   Measured per triangle via `biophysical_skin_eyes.compute_triangle_px_per_mm` across the
   segmented Slice 2/3 corpus:
   - `warden_hero` `HeroBody` (`4096x4096`, `433,095` tris; shared atlas spanning `cloth_matte`,
     `velvet_wool`, `leather`, `metal`, and `skin`): `p10 = 0.948`, `p50 = 0.992`, `p90 = 1.152 px/mm`
     (Nyquist period $T_{\text{Nyq}} = 2.0 / d_{\text{tex}} = 1.74\text{--}2.11\text{ mm}$);
   - `warden_hero` `HeroHair` (`4096x4096`, `244,221` tris, `98.28%` `hair_fur`): `p50 = 2.007 px/mm`
     ($T_{\text{Nyq}} = 0.997\text{ mm}$);
   - `arachnid_8leg` (`4096x4096`, `994,419` tris, `skinned = True`; `cloth_matte` `66.3%`,
     `chitin_iridescent` `16.0%`, `metal` `10.4%`, `hair_fur` `7.1%`): `p50 = 1.350 px/mm`
     ($T_{\text{Nyq}} = 1.481\text{ mm}$);
   - `mage_trellis2` (`2048x2048`, `27,996` tris): `p50 = 1.134 px/mm` ($T_{\text{Nyq}} = 1.764\text{ mm}$);
   - `obsidian_jackal` (`2048x2048`, `176,864` tris, `79.1%` `hair_fur`): `p50 = 0.882 px/mm`
     ($T_{\text{Nyq}} = 2.268\text{ mm}$);
   - `drell_knight` (`2048x2048`, `23,999` tris, `100%` `metal`, `_CLOTH_PIN` + `_WIND_WEIGHT`):
     `p50 = 0.748 px/mm` ($T_{\text{Nyq}} = 2.674\text{ mm}$);
   - `bronze_wyrm` (`2048x2048`, `168,739` tris, `99.9998%` `metal`): `p50 = 1.164 px/mm`;
   - `ash_gargoyle` (`2048x2048`, `174,345` tris): `p50 = 1.012 px/mm`.
   Stamping sub-millimeter `0.45 mm` linen threads directly onto `0.75--1.35 px/mm` full-body
   atlases lies `3.3x--5.9x` below Nyquist. Micro-surface presets must therefore pair
   Nyquist-clamped fine micro-threads ($T_{\text{fine}} = 0.48\text{ mm}$, active only on
   high-density `>= 4.3 px/mm` close-up charts) with physically resolved meso-scale structures
   ($3.8\text{ mm}$ yarn-bundle twill ribs, $18\text{ mm}$ velvet nap crush waves, $4.2\text{ mm}$
   Voronoi `F2 - F1` full-grain leather pebbles, $5.2\text{ mm}$ chitinous scute plates, and
   $14.0\text{ mm}$ forged-plate hammer peens), folding unresolved sub-Nyquist fiber variance
   into dielectric roughness and `KHR_materials_sheen`.
3. **Shared-atlas multi-domain isolation & Khronos channel-packing traps:**
   On `warden_hero` (`M_HeroBodyOutfit`) and `arachnid_8leg` (`Material_0`), multiple physical
   domains share a single glTF material and 4K texture set. Attaching unmasked scalar extension
   factors would bleed velvet sheen onto steel pauldrons or bleed chitin iridescence onto matte
   tissue. Every emitted extension on a shared-atlas material must mask its per-texel weight map
   strictly by the rasterized `_MATERIAL_DOMAIN` UV mask (`sheenColorTexture` RGB = `0` outside
   cloth/velvet/silk; `sheenRoughnessTexture` stored in **RGBA Alpha `A`** per Khronos
   `KHR_materials_sheen`, never grayscale `R`/`G`; `anisotropyTexture` `B = 0` outside
   hair/silk/brushed-metal; `iridescenceTexture` **Red `R`** = `0` outside `chitin_iridescent`,
   with thickness in **Green `G`**).
4. **Measured stock `Blender 5.2.6 LTS` vs stock `Godot 4.7-stable` extension parser matrix:**
   - **Stock `Blender 5.2.6 LTS` (`io_scene_gltf2`):** Natively imports `KHR_materials_anisotropy`
     (`Anisotropic` + `Anisotropic Rotation` + tangent map), `KHR_materials_sheen` (`Sheen Weight`,
     `Sheen Roughness`, `Sheen Tint`), `KHR_materials_iridescence` (`Principled BSDF` `Thin Film
     Thickness` + `Thin Film IOR`), `KHR_materials_clearcoat`, `KHR_materials_ior`, and
     `KHR_materials_specular` with zero post-import scripting; only `KHR_materials_diffuse_transmission`
     and `material.extras.facet_sss` require an engine hook.
   - **Stock `Godot 4.7-stable` (`5b4e0cb0fd27` `GLTFDocument`):** Direct headless probe on
     `ext_probe.glb` returned `anisotropy_enabled = false`, `clearcoat_enabled = false`,
     `backlight_enabled = false`, `rim_enabled = false`, `subsurf_scatter_enabled = false`, and
     `metallic_specular = 0.5`, **while preserving `GLTFState.json["materials"]` and
     `mat.get_meta("extras")`**. Thus a packaged `GLTFDocumentExtension` / post-import applier in
     `tools/godot/facet_gltf_pbr_2027_extension.gd` can deterministically activate all supported
     `StandardMaterial3D` lobes (and optional Charlie/Airy `ShaderMaterial` for sheen +
     iridescence) directly from standard glTF 2.0 JSON + `GLTFState` textures.
5. **Honest workstation boundary for Unreal Engine `5.5` Interchange:**
   `Godot 4.7-stable` and `Blender 5.2.6 LTS` are installed and executed directly on this
   workstation, whereas `UnrealEditor-Cmd.exe` (`UE 5.5+`) is **not** installed locally. Slice 4
   therefore packages `tools/unreal/facet_interchange_2027_pipeline.py` with both a pure-Python
   GLB-to-Interchange material descriptor translator (`schema: "facet.unreal_interchange.v1"`,
   tested hermetically in `pytest`) and an `unreal.InterchangePythonPipelineBase` hook for UE
   5.5+ Editor Python environments, **making zero claim of live UE 5.5 binary execution on this
   workstation**.

### Explicit out-of-scope boundaries for Slice 4

- **Warden `< 25 MB` geometry/morph decimation & KTX2 runtime repack:** Remains a separate
  dedicated retopology experiment per `E75` Section 3.5 so Slice 4 isolates material, groom, and
  runtime-hook physics without conflating mesh decimation changes.
- **Parametric cranial skull replacement / vascular chromophore re-sculpting:** Scoped as a
  post-Slice-4 character-head generation experiment per the Slice 3 visual-ceiling review notes.

---

## 2. Reconciled mathematical & algorithmic specifications

### 2.1 Connection-Laplacian parallel-transport comb field & `400-1,300` breakup cards (`tools/compile_fur_groom.py`)

1. **Discrete Connection-Laplacian parallel-transport solver:**
   On the `1e-4 m` position-welded surface graph of `hair_fur` emitter triangles with welded unit
   vertex normals $\mathbf{N}_i$, each emitter vertex $i$ is initialized with an archetype seed
   tangent vector $\mathbf{f}_i^{(0)} = \text{normalize}(\mathbf{g}_i - (\mathbf{g}_i \cdot \mathbf{N}_i)\mathbf{N}_i)$:
   - `human_hair`: radial divergence from cranial crown apex blended with downward gravity $-\hat{\mathbf{y}}$ and posterior sweep $-\hat{\mathbf{z}}$;
   - `human_beard`: downward mandibular sweep $-\hat{\mathbf{y}}$ converging gently toward mental symphysis;
   - `quadruped_pelt`: cranial-to-caudal body axis + proximal-to-distal limb axis blended `0.30` with $-\hat{\mathbf{y}}$;
   - `arachnid_setae`: posterior sweep away from anterior ocular keep-out curve + proximal-to-distal outward leg cant.
   Across $K = 10$ iterations, neighbor tangent vectors $\mathbf{f}_j^{(k)}$ are parallel-transported
   from $T_j\mathcal{M}$ into $T_i\mathcal{M}$ via the minimal geodesic rotation
   $R(\mathbf{N}_j \to \mathbf{N}_i)$ before cotangent/uniform-Laplacian blending
   *(Amendment 2 clarification: implemented as iterative degree-normalized parallel-transport
   relaxation with uniform weights $w_{ij} = 1 / \max(|\mathcal{N}(i)|, 1)$, not a global sparse
   linear eigensolve)*:
   $$\tilde{\mathbf{f}}_i = (1 - \lambda)\,\mathbf{f}_i^{(k)} + \lambda \sum_{j \in \mathcal{N}(i)} w_{ij}\, R(\mathbf{N}_j \to \mathbf{N}_i)\,\mathbf{f}_j^{(k)}, \qquad \mathbf{f}_i^{(k+1)} = \frac{\tilde{\mathbf{f}}_i - (\tilde{\mathbf{f}}_i \cdot \mathbf{N}_i)\mathbf{N}_i}{\max(\|\tilde{\mathbf{f}}_i - (\tilde{\mathbf{f}}_i \cdot \mathbf{N}_i)\mathbf{N}_i\|, 10^{-8})}$$
   Near crown-whorl singularities ($\|\tilde{\mathbf{f}}_i\| < 10^{-2}$ or local geodesic transport
   dispersion $> 0.65$), anisotropy strength channel $B$ attenuates smoothly toward `0.15` over a
   `15 mm` radius.
2. **$90^\circ$-rotated `KHR_materials_anisotropy` map + directional Gabor fiber RNM micro-normals:**
   For each triangle with MikkTSpace frame $(\mathbf{T}, \mathbf{B}, \mathbf{N})$ where
   $\mathbf{B} = (\mathbf{N} \times \mathbf{T})\, T_w$:
   - Fiber tangent coordinates: $f_x = \mathbf{f} \cdot \mathbf{T}$, $f_y = \mathbf{f} \cdot \mathbf{B}$, normalized to unit 2D length;
   - **$90^\circ$-rotated GGX anisotropy vector:** $\mathbf{d}_{\text{aniso}} = (-f_y, f_x)$, encoded linearly as `R = clip(round((d_x * 0.5 + 0.5) * 255), 0, 255)`, `G = clip(round((d_y * 0.5 + 0.5) * 255), 0, 255)`, `B = clip(round(mask * whorl_atten * 255), 0, 255)` with `anisotropyStrength = 0.82`, `anisotropyRotation = 0.0`;
   - **Directional Gabor fiber micro-normal:** Band-limited cross-fiber cosine ridges
     ($T_{\perp} = \max(0.85\text{ mm}, 2.40 / d_{\text{tex}})$ across $\mathbf{d}_{\text{aniso}}$,
     modulated along $(f_x, f_y)$ at $8\times$ longitudinal coherence length) converted to OpenGL
     `+Y` tangent normals and blended via RNM onto existing macro normals strictly inside masked
     `hair_fur` texels, paired with `KHR_materials_sheen` (`sheenRoughnessFactor = 0.52`).
3. **Silhouette-crested `400-1,300` breakup cards (`2,400-7,800` tris at `6` tris/card):**
   - Candidate triangles are filtered to `hair_fur` domain with `metallic < 0.25` and zero
     overlap with `eye_cornea`, `eye_iris_sclera`, `mucosa`, `enamel`, `rigid_plate`, or `6 mm`
     oral-stomion keep-out margins.
   - Poisson-disk / Farthest-Point crest sampling selects $N_{\text{cards}} \in [400, 1300]$
     anchors weighted by dihedral ridge score $(1 - \mathbf{n}_a \cdot \mathbf{n}_b) + 0.5\,|K_{\text{convex}}|$.
   - Each card emits a 2-segment curved tapered ribbon (`6` vertices, `6` triangles; total added
     triangles $6 N_{\text{cards}} \in [2400, 7800]$) *[Corrected in Amendment 2: 3-segment curved
     tapered ribbon with `8` vertices and `6` triangles per card; total added triangles
     $6 N_{\text{cards}} \in [2400, 7800]$ unchanged]* extruded from emitter triangle $(a, b, c)$
     at barycentric root $(u, v, w)$ along $\mathbf{f}_{\text{root}} \cos\theta_{\text{lift}} + \mathbf{N}_{\text{root}} \sin\theta_{\text{lift}}$
     with quadratic gravity droop, blended normals $0.70\,\mathbf{N}_{\text{root}} + 0.30\,\mathbf{N}_{\text{card}}$,
     explicit unit `TANGENT (VEC4)` aligned to card $(U, V)$, and `alphaMode: "MASK"`
     (`alphaCutoff = 0.38`, `doubleSided: true`) over a `512x512` coverage-calibrated multi-clump
     RGBA strand atlas with EDT RGB gutter dilation.
   - **Exact barycentric skin & morph transfer:** Sparse-joint weight accumulation across corners
     $(a, b, c)$ preserves exact float32 / normalized integer partition of unity
     (`sum(WEIGHTS_0) == 1.0`), and when emitted onto a morph-bearing head mesh, all morph
     `targets` (`POSITION` and `NORMAL`) interpolate barycentrically from $(a, b, c)$ so cards
     track `blink` and `jaw_open` with `< 0.10 mm` root drift.

### 2.2 Domain-masked metric micro-surface presets & weathering (`tools/microsurface_presets.py`)

Consuming `_MATERIAL_DOMAIN` (from `segment_3d_materials.py`), welded signed vertex curvature
$K_{\text{convex}} \in [-1, 1]$, baked `AO`, normalized world height $h_y \in [0, 1]$, and
per-triangle UV-Jacobian density $d_{\text{tex}}(u, v)$ (`px/mm`) with Nyquist gain
$g_{\text{Nyq}}(T_z, d_{\text{tex}}) = \text{smoothstep}(2.05 / d_{\text{tex}}, 3.50 / d_{\text{tex}}, T_z)$:

| Physical Domain | Nyquist-Guarded Metric Relief ($T_z$ in mm) | Linear-RGB / ORM Weathering & Roughness Bounds | Emitted glTF 2.0 Extensions (`extensionsUsed` only; per-texel masked on shared atlases) |
|---|---|---|---|
| `cloth_matte` | $T_{\text{fine}} = 0.48\text{ mm}$ `1/1` tabby + $T_{\text{macro}} = 3.8\text{ mm}$ yarn-bundle rib | Roughness `[0.76, 0.92]` (`+0.03` unresolved-weave roughness fold where $g_{\text{Nyq}}(0.48) = 0$); low-$h_y$ dust/hem muting | `KHR_materials_sheen` (`sheenRoughnessFactor = 0.62`, `sheenRoughnessTexture` **Alpha `A`**) + `KHR_materials_specular` (`0.42`) |
| `velvet_wool` | $T_{\text{macro}} = 4.2\text{ mm}$ lofty `2/2` twill + $T_{\text{crush}} = 18.0\text{ mm}$ nap crush wave | Roughness `[0.82, 0.95]`; grazing dye-tinted retroreflection | `KHR_materials_sheen` (dye-tinted `sheenColorTexture` masked to cloth/velvet/silk, `sheenRoughnessFactor = 0.34`, Alpha `A`) + `KHR_materials_specular` (`0.32`) |
| `silk_anisotropic` | $T_{\text{fine}} = 0.42\text{ mm}$ + $T_{\text{macro}} = 3.2\text{ mm}$ satin twill | Roughness `[0.30, 0.46]` | `KHR_materials_anisotropy` (`0.55`, $90^\circ$ warp/weft RG + domain-masked `B`) + `KHR_materials_sheen` (`0.36`) |
| `leather` | Periodic Worley `F2 - F1` hide pebbles ($T_{\text{macro}} = 4.2\text{ mm}$, $T_{\text{pore}} = 1.3\text{ mm}$) | Convex ridge burnish (`roughness -0.12`, floor `0.30`, warm `1.12x` linear lift) + crevice darkening (`roughness +0.14`, cap `0.92`) | `KHR_materials_specular` (`0.72`, `Alpha` cavity specular occlusion) |
| `metal` | Voronoi hammer peens ($T = 14.0\text{ mm}$) + directional brush streaks ($T = 4.0\text{ mm}$) | Conductor `F0` preserved; convex ridge polish (`roughness -> [0.18, 0.28]`, `metallic >= 0.90`), concave oxide tarnish | `KHR_materials_anisotropy` (`0.58`, $90^\circ$ brush RG + `B` masked to `metal` when non-conflicting) |
| `chitin_iridescent` | Polygonal exocuticle scute grooves ($T = 5.2\text{ mm}$ Voronoi `F2 - F1` + setal pits) | Dark exocuticle base albedo preserved (`median Y_lin <= 0.12`), smooth specular carapace (`roughness [0.22, 0.44]`) | **`KHR_materials_iridescence`** (`iridescenceFactor = 0.55`, `iridescenceIor = 1.56`, `160..420 nm`, `iridescenceTexture` **Red `R`** masked strictly to `chitin_iridescent`, thickness in **Green `G`**) |

*Skin and ocular preservation rule:* `skin`, `eye_cornea`, `eye_iris_sclera`, `mucosa`, and
`enamel` texels receive **zero** overwrite from `microsurface_presets.py`, preserving Slice 3
(`E77`) biophysical skin, Nyquist pores, and two-layer refractive eyes bit-identically.

### 2.3 Godot `4.7` `GLTFDocumentExtension` & Unreal `5.5` Interchange descriptor hook

1. **`tools/godot/facet_gltf_pbr_2027_extension.gd` (`class_name FacetGltfPbr2027Extension extends GLTFDocumentExtension`):**
   - Hooks `_import_post(state: GLTFState, root: Node) -> Error` AND exposes static
     `apply_facet_2027_materials(scene_root: Node, gltf_json: Dictionary, gltf_textures: Array, options: Dictionary = {}) -> Dictionary`
     so both editor time (`GLTFDocument.register_gltf_document_extension`) and runtime scripts
     can invoke it deterministically.
   - Maps:
     - `KHR_materials_anisotropy` -> `StandardMaterial3D.anisotropy_enabled = true`,
       `anisotropy = clamp(anisotropyStrength, 0.0, 1.0)`, `anisotropy_flowmap = tex`;
     - `KHR_materials_clearcoat` -> `clearcoat_enabled = true`, `clearcoat`, `clearcoat_roughness`,
       `clearcoat_texture`;
     - `KHR_materials_ior` / `KHR_materials_specular` -> dielectric Fresnel
       $F_0 = \left(\frac{n - 1}{n + 1}\right)^2 s_{\text{spec}}$, `metallic_specular = clamp(F_0 / 0.08, 0.0, 1.0)`;
     - `KHR_materials_diffuse_transmission` -> `backlight_enabled = true`, `backlight`,
       `backlight_texture`;
     - `extras.facet_sss` (`schema == "facet_sss_v1"`) -> `subsurf_scatter_enabled = true`,
       `subsurf_scatter_skin_mode = true`, `subsurf_scatter_strength = clamp(subsurface_weight, 0.0, 1.0)`;
     - `KHR_materials_sheen` / `KHR_materials_iridescence` -> `rim_enabled = true` (`rim`,
       `rim_tint`) on `StandardMaterial3D` by default, plus optional `promote_sheen_iridescence_shader = true`
       mode generating a lightweight Godot 4 spatial `ShaderMaterial` implementing Charlie sheen
       (`sheenRoughnessTexture.a`) and thin-film Airy interference (`iridescenceTexture.r`,
       `iridescenceThicknessTexture.g`) while preserving `StandardMaterial3D` skinning/morphs on
       all other surfaces.
2. **`tools/unreal/facet_interchange_2027_pipeline.py`:**
   - Pure-Python CLI + library (`compile_unreal_interchange_manifest(glb_path) -> dict`) emitting
     `schema: "facet.unreal_interchange.v1"` per-material shading-model & Substrate slab bindings
     (`MSM_SubsurfaceProfile` with `mean_free_path_mm = [3.67, 1.37, 0.68]` for `facet_sss_v1`
     skin, `MSM_Cloth` for `KHR_materials_sheen`, `MSM_Hair` / Masked `DitherTemporalAA` +
     `Anisotropy` for breakup fur/hair cards, `MSM_ClearCoat` / ThinTranslucent for two-layer
     eyes, and ThinFilm coat for `KHR_materials_iridescence`), paired with an `import unreal`
     `FacetInterchange2027Pipeline` class gated behind `if unreal is not None:` for UE 5.5+
     Editor Python sessions.

---

## 3. Experimental arms and deliverable instruments

- **Baseline Arm (`E76.1` / `E77`):** `warden_hero_2027_slice3.glb` (for `warden_hero`, holding
  Slice 3 skin/pores/two-layer eyes fixed) and Slice 2 `*_a1_seg_det.glb` (for `obsidian_jackal`,
  `arachnid_8leg`, `mage_trellis2`, `drell_knight`, `ash_gargoyle`, and `bronze_wyrm`).
- **Slice 4 Arm (`Stock glTF 2.0 Import`):** `microsurface_presets.py` + `compile_fur_groom.py`
  applied to the corpus, imported into Blender `5.2.6 LTS` Cycles (`bpy.ops.import_scene.gltf`)
  with **zero post-import shader edits** (exercising native glTF 2.0 `anisotropy`, `sheen`,
  `iridescence`, `clearcoat`, `ior`, `specular`, `transmission`, `volume`, and `MASK` cards).
- **Godot `4.7-stable` Stock vs Hooked Runtime Arms:**
  - `Godot 4.7 Stock Unmodified`: `GLTFDocument.append_from_file` with **no** extension registered;
  - `Godot 4.7 + FacetGltfPbr2027Extension`: identical GLB imported with
    `FacetGltfPbr2027Extension` registered and documented explicitly as a post-import extension
    path (never labeled out-of-the-box stock Godot behavior).

---

## 4. Blind pre-registered predictions (`P1-P5`)

All five predictions below are committed blind at this spec commit before authoring Slice 4 tool
or test code:

- **P1 (Connection-Laplacian Parallel-Transport Comb Field, $90^\circ$ Highlight Orientation & `400-1,300` Card Deformation Safety):**
  1. On a curved 3D cylindrical/cranial emitter fixture (`90 deg` surface normal sweep) seeded
     with meridian tangent flow, `10` Connection-Laplacian parallel-transport iterations retain
     mean pre-projection vector norm **`>= 0.98`** across curved neighbors (outperforming naive
     $\mathbb{R}^3$ Euclidean averaging) with maximum tangency residual
     $\max_i |\mathbf{f}_i \cdot \mathbf{N}_i| \le 10^{-6}$. On a front-lit Blender `5.2.6 LTS`
     Cycles anisotropic sphere/pelt test with vertical strand comb $\mathbf{f} = (0, -1)$,
     $90^\circ$-rotated `anisotropyTexture` $\mathbf{d}_{\text{aniso}} = (-f_y, f_x)$ yields a
     horizontal perpendicular highlight wing exceeding the vertical longitudinal wing by
     **`>= +0.008` linear luminance and `>= 10.0x` wing ratio** (whereas unrotated $(f_x, f_y)$
     inverts below `0.20x`).
  2. Across `warden_hero` (hair/brow/beard groom), `obsidian_jackal` (quadruped pelt groom), and
     `arachnid_8leg` (prosoma/leg setae groom), `compile_fur_groom.py` emits
     **`400 <= N_cards <= 1,300` root cards (`2,400 <= N_tris <= 7,800` triangles at exact `6`
     tris/card)** per groomed asset, **`0`** cards rooted on `metallic >= 0.25`, `eye_cornea`,
     `eye_iris_sclera`, `mucosa`, or `enamel` triangles, exact `WEIGHTS_0` partition of unity
     (`max |sum(w) - 1.0| <= 1e-5` on skinned assets), 45-degree LBS joint-bend
     `max_edge_stretch <= 1.25`, **`< 0.10 mm`** card-root-to-emitter drift on `warden_hero`
     under `blink_l = blink_r = 1.0` and `jaw_open = 1.0`, **`0` orphaned `bufferViews`**, and
     **`100%` `SHA-256` byte survival** on all unmodified skin, eye, morph, `_CLOTH_PIN`, and
     `_WIND_WEIGHT` accessors.
- **P2 (Domain-Masked Metric Micro-Presets, `4x` FFT Nyquist Gate & Khronos Extension Channel Compliance):**
  1. On a dual-density metric UV fixture (`1.0 px/mm` full-body chart vs `10.0 px/mm` close-up
     chart), unclamped `0.48 mm` plain-weave normal synthesis injects **`> 25%`** out-of-band
     `4x` supersampled 2D FFT spectral energy above local Nyquist on the `1.0 px/mm` chart,
     whereas `microsurface_presets.py` holds out-of-band energy **`<= 3.0%`** on both charts
     (`0.0%` injected amplitude from the `0.48 mm` component on the `1.0 px/mm` chart while
     resolving the `3.8 mm` macro rib band) and keeps `>= 99.9%` of valid RNM tangent normals
     within $[0.99, 1.01]$ unit norm with OpenGL `+Y` polarity (`Gate S1` & `Gate S2` PASS).
  2. On shared-atlas multi-domain assets (`warden_hero` `HeroBody` and `arachnid_8leg`),
     `sheenColorTexture` linear RGB mean on `metal` and `skin` texels is **`<= 0.002`** while
     active `velvet_wool` texels measure **`>= 0.08`**, `sheenRoughnessTexture` encodes
     roughness in **RGBA Alpha (`A`)** (`std(A) >= 0.01` over active cloth/velvet texels),
     `iridescenceTexture` (**Red `R`**) mean on `arachnid_8leg` `chitin_iridescent` texels
     exceeds non-chitin texels by **`>= +0.40` absolute `[0, 1]` delta** (`0`
     `KHR_materials_iridescence` emitted on assets with `0` `chitin_iridescent` / tempered-metal
     triangles), and **`0`** appearance extensions are added to `extensionsRequired`.
- **P3 (Six-Archetype Studio Corpus Dogfood & Extended `charter_preflight` Gates `S1-S5`):**
  - Across all **6 studio archetypes** (`warden_hero` `hero_face_hands`, `drell_knight`
    `biped_armored`, `mage_trellis2` `biped_cloth`, `obsidian_jackal` `quadruped`,
    `arachnid_8leg` `multi_limb_exotic:arachnid`, `ash_gargoyle` `winged_beast`, plus
    `bronze_wyrm` pure-metal control = `7` corpus GLBs), the Slice 4 upgrade completes at
    `$0.00` local compute with **`0` `charter_preflight` `Gate S2/S3/S4` failures** (`100%`
    finite unit `TANGENT (VEC4)` on all normal-mapped and `KHR_materials_anisotropy` primitives,
    `0` `KHR_materials_volume` open-manifold violations, `0` orphaned `bufferViews`, and `100%`
    `_CLOTH_PIN` / `_WIND_WEIGHT` `SHA-256` survival on `warden_hero` and `drell_knight`).
- **P4 (Live `Godot 4.7-stable` `GLTFDocumentExtension` Verification & Hermetic UE `5.5` Interchange Manifest):**
  1. In live **`Godot 4.7-stable` (`5b4e0cb0fd27`)**, stock unmodified `GLTFDocument` import of
     `warden_hero` Slice 4 activates **`0`** of `{anisotropy_enabled, clearcoat_enabled,
     backlight_enabled, subsurf_scatter_enabled}`, whereas registering
     `tools/godot/facet_gltf_pbr_2027_extension.gd` activates **`100%`** of authored extension
     mappings (`anisotropy_enabled == true` with valid `anisotropy_flowmap` on `HeroHair` + groom
     cards, `clearcoat_enabled == true` + `subsurf_scatter_enabled == true` +
     `subsurf_scatter_skin_mode == true` + `backlight_enabled == true` on `M_Face`/`M_BackHead`,
     calibrated `metallic_specular = 0.347` for `IOR = 1.40` skin, and `rim_enabled` / optional
     Charlie+Airy `ShaderMaterial` on `sheen` / `iridescence`), preserves all **`79` skeleton
     bones** and **`32` `HeadSkin` blend shapes**, and renders finite Vulkan `SubViewport`
     frames (`0` GDScript/shader errors) presented side-by-side with stock unmodified Godot `4.7`.
  2. `tools/unreal/facet_interchange_2027_pipeline.py` compiles deterministic
     `facet.unreal_interchange.v1` descriptors mapping `warden_hero` and `arachnid_8leg` Slice 4
     materials onto `MSM_SubsurfaceProfile` (`MFP = [3.67, 1.37, 0.68] mm`), `MSM_Cloth`,
     `MSM_Hair`, `MSM_ClearCoat`, and Thin-Film Chitin (`0` schema errors; live UE 5.5 Editor
     binary execution explicitly not claimed on this workstation).
- **P5 (`3`-HDRI Blender `5.2.6 LTS` Cycles `32-bit` OpenEXR Benchmark & Grazing Rim / Iridescence Audit):**
  1. Across all Slice 4 `800x800` `32-bit` float OpenEXR Cycles renders (`warden_hero`,
     `obsidian_jackal`, `arachnid_8leg`, `mage_trellis2`, and `drell_knight` across `5500K`
     Neutral Studio, `16:1` Grazing Sun `65 deg`, and `180 deg` Backlit Rim, comparing
     `Slice 2/3 Baseline` vs `Slice 4 Unmodified Stock glTF 2.0`), **`0` `NaN`** and **`0` `Inf`**
     pixels occur.
  2. On **unmodified stock glTF 2.0 import** under `180 deg` Backlit Rim (`cycles_seed = 0`,
     evaluated against a measured 3-seed `0, 1, 2` Monte Carlo noise floor), Slice 4 increases
     grazing silhouette-rim linear luminance (`rim_minus_core` over figure rim pixels) on
     `warden_hero` (`velvet_wool` coat + anisotropic hair/groom) and `obsidian_jackal`
     (`hair_fur` pelt + breakup cards) above `3x` seed noise relative to their `E76.1`/`E77`
     baselines, and increases grazing carapace linear chroma (`max(R,G,B) - min(R,G,B)`) on
     `arachnid_8leg` (`KHR_materials_iridescence`) above `3x` seed noise relative to `E76.1`
     while keeping face-on (`5500K` Studio) `arachnid_8leg` median linear luminance **`<= 0.12`**.
  3. Public proof sheets isolate **Unmodified Stock glTF 2.0 Cycles PBR**, **Stock vs Hooked
     Godot `4.7` Vulkan**, and **False-Color Comb-Field / Micro-Normal Diagnostics** onto
     separate sheets with `24-46 px` non-overlapping headers; visual realism acceptance remains
     exclusively with the Director.

---

## 5. Amendment 1 (mid-benchmark visual-audit corrections, 2026-12-26)

Visual inspection of the initial `Godot 4.7-stable` Vulkan (`P4.1`) and `Blender 5.2.6 LTS` Cycles
(`P5`) renders exposed four engine-shader and groom-placement defects that passed scalar structural
gates (`Gates S1-S5` and `0 NaN/Inf`). Following `E77` Amendment 1 discipline, the rejected
pre-amendment renders are preserved by `SHA-256` in the evidence bundle and pre-amendment `P5.2`
measurements are retained alongside the post-amendment rerun:

1. **Stock vs Hooked `Godot 4.7` `KHR_materials_transmission` cornea opacity (`M_CorneaLeft` / `M_CorneaRight`):**
   Stock `Godot 4.7-stable` `GLTFDocument` ignores `KHR_materials_transmission`, importing water-clear
   `transmissionFactor = 1.0` corneas (`baseColorFactor = [1, 1, 1, 1]`) as opaque white spheres
   (`TRANSPARENCY_DISABLED`). `FacetGltfPbr2027Extension` now maps `KHR_materials_transmission`
   (`transmissionFactor >= 0.25`) to `TRANSPARENCY_ALPHA` (`albedo_color.a = clamp(1.0 - 0.96 * T, 0.03, 1.0)`)
   with `clearcoat_enabled = true` (`clearcoat = 1.0`, `clearcoat_roughness = roughness`), revealing
   the concave iris while keeping specular corneal catchlights crisp (stock `Godot 4.7` remains
   unmodified so the comparison honestly records stock `GLTFDocument` behavior).
2. **`KHR_materials_diffuse_transmission` RGBA Alpha-to-RGB extraction & `facet_sss_v1` meter-kernel scaling in `Godot 4.7`:**
   Per Khronos `KHR_materials_diffuse_transmission`, `diffuseTransmissionTexture` packs thin-tissue
   weight (`0.00002` thick skull, `0.93518` thin ear) in **RGBA Alpha (`A`)** with `RGB = [255, 255, 255]`,
   whereas Godot `StandardMaterial3D.backlight_texture` samples **`RGB`** and ignores `A`, causing
   `80 mm` thick facial skull regions to glow orange under rear rim lighting. In addition, Godot
   Forward+ `subsurf_scatter_strength` is parameterized in scene-meter blur radius rather than `[0, 1]`
   mix weight (`0.35` blurred facial beard detail across `0.35 m`). `FacetGltfPbr2027Extension` now
   extracts channel `A` (multiplied by optional `diffuseTransmissionColorTexture` RGB) into a dedicated
   RGB `ImageTexture` for `backlight_texture` and scales `subsurf_scatter_strength` by
   `subsurface_scale_m * 18.0` (`[0.004, 0.035]`).
   - Preserved rejected pre-amendment render:
     `godot47_800_rejected_pre_amend1_warden_orange_backlight_white_cornea.png`
     (`SHA-256: f23f302f93cb029931d5dfa7fbf555c109bd7e5bae7b0e6387459f0bc51b2591`).
3. **Godot `StandardMaterial3D.anisotropy_flowmap` channel-`B` mask weighting & double-sided `MASK` card clamp:**
   Godot `StandardMaterial3D.anisotropy_flowmap` samples `(R, G)` and ignores Khronos channel `B`
   (per-texel anisotropy strength mask), applying scalar `anisotropy` across `B = 0` non-hair regions
   on shared atlases and blowing out unflipped back-faces of `doubleSided` `MASK` cards.
   `FacetGltfPbr2027Extension` now weights `StandardMaterial3D.anisotropy` by the sampled mean `B`
   coverage of `anisotropyTexture` and caps `doubleSided` `MASK` card `StandardMaterial3D.anisotropy`
   at `0.28`.
   - Preserved rejected pre-amendment render:
     `godot47_800_rejected_pre_amend1_jackal_unmasked_aniso_b_channel.png`
     (`SHA-256: c4b78e242cc15817315f9ed41a53be44f4767c7676a936e1aad378f4d0740825`).
4. **Anatomical `quadruped_pelt` paw/muzzle keep-out & keratin card `KHR_materials_diffuse_transmission` (`tools/compile_fur_groom.py`):**
   On `obsidian_jackal`, unconstrained `y_norm` card placement rooted `36 mm` cards on distal claws/paws
   (`y_norm < 0.28`, protruding below the floor plane) and snout tips, while `0` diffuse transmission on
   `M_GroomBreakupCards` caused `180 deg` backlit cards to present unlit dark front silhouettes.
   `compile_fur_groom.py` now restricts `quadruped_pelt` card roots to dorsal/neck/haunch/tail bands
   (`0.28 <= y_norm <= 0.86`, excluding extreme anterior muzzle tip), refines quadruped tuft proportions
   (`len_m = clip(0.015 * diag, 0.008, 0.020)`, `half_width = 0.18 * len_m`, `11 deg` lift), and attaches
   `KHR_materials_diffuse_transmission` (`diffuseTransmissionFactor = 0.28`) to `M_GroomBreakupCards`.
   Pre-registered `P1-P5` thresholds remain unchanged, and pre-amendment `P5.2` Cycles measurements are
   preserved side-by-side in the `E78` report.
   - Preserved rejected pre-amendment render:
     `cycles_800_rejected_pre_amend1_jackal_paw_cards__hdri2_grazing_sun_16to1.png`
     (`SHA-256: a03ef75eaa96be16aa51300b5ed5633695ef7788560c8d75bc2d471d10983e5b`).

---

## 6. Amendment 2 (outside-channel specification & instrumentation audit, 2026-12-26)

Pre-close outside-channel review of `E78` Sections 1-5 and the initial post-Amendment-1 receipt
identified seven specification and instrumentation items corrected here in place before closing
the `E78` report (keeping all blind Section 4 `P1-P5` predictions unchanged):

1. **Separate `IOR`-only (`0.347222`) vs `E77` `specularFactor = 0.88` (`0.305556`) on Godot `M_Face` (`P4.1`):**
   `P4.1` cited `metallic_specular = 0.347` from `IOR = 1.40` alone ($((1.4 - 1)/(1.4 + 1))^2 / 0.08 = 0.347222$),
   whereas `warden_hero_2027_slice3.glb`'s `M_Face` carries `ior = 1.40` **and** `specularFactor = 0.88`
   from `E77`, yielding $0.347222 \times 0.88 = 0.305556$. `T137` now tests both fixtures separately,
   and the `E78` scorecard reports `warden_hero`'s `0.305556` honestly alongside the `0.347222`
   `IOR`-only fixture rather than claiming `0.347` passed on `warden_hero`.
2. **Correction of Amendment 1 item 2 (`subsurf_scatter_strength` empirical calibration vs engine property docs):**
   Godot `4.7` documents `BaseMaterial3D.subsurf_scatter_strength` as a per-material effect strength
   while global depth scale is governed by `subsurface_scattering_scale`. Amendment 1 item 2's
   characterization of `subsurf_scatter_strength` as a "scene-meter blur radius" is withdrawn in
   place: the `subsurface_scale_m * 18.0` (`0.0063`) multiplier is recorded strictly as an empirical
   per-material strength calibration under default project settings, backed by the preserved
   before/after renders.
3. **True per-fragment `anisotropyTexture.b` masking on shared Godot materials (replacing Amendment 1 item 3's scalar mean-`B` approximation):**
   Averaging `anisotropyTexture.b` into a single `StandardMaterial3D.anisotropy` scalar still applies
   non-zero anisotropy to `B = 0` domains and weakens `B = 1` domains. `FacetGltfPbr2027Extension`
   now detects heterogeneous `B`-masked `anisotropyTexture` maps (`_inspect_anisotropy_mask_b`) and
   promotes those surfaces on `MeshInstance3D` (including skinned meshes, as Godot 4 `shader_type spatial`
   retains built-in hardware skinning and blend shapes) to a spatial `ShaderMaterial` evaluating
   `ANISOTROPY = clamp(aniso_strength * tex_aniso.b, 0.0, 1.0)` per fragment, accompanied by
   headless `ShaderMaterial` promotion assertions in `T137` and a live Godot `4.7` Vulkan 3-arm
   rendered two-region `B = 1` vs `B = 0` highlight discriminator in the `E78` receipt.
4. **Card ribbon vertex/segment correction & full 8-vertex morph deformation audit (`compile_fur_groom.py`):**
   Section 2.1 item 3's stale `"2-segment, 6 vertices, 6 triangles"` text is corrected in place to
   `3-segment, 8 vertices, 6 triangles` ($6 N_{\text{cards}} \in [2400, 7800]$ unchanged). Morph
   target propagation now rotates each card's 8-vertex frame by the minimal geodesic rotation
   $R(\mathbf{n}_t^{(0)} \to \mathbf{n}_t^{(m)})$ of its emitter triangle normal rather than repeating
   root translation alone, and `audit_card_morph_deformation` measures tip displacement, card
   rotation, edge-length stretch, and deformed-skin signed outward tip clearance (`skin_penetrating_tips_count`)
   alongside root drift.
5. **Exact identity default (`spec_a = 255` -> `1.0`) & per-domain effective extension audit (`microsurface_presets.py`):**
   `microsurface_presets.py` previously initialized `specularTexture` Alpha to `224` (`0.8784`) on
   non-cloth/non-leather texels of shared atlases. It now initializes `spec_a = 255` (`1.000000`
   exact identity), preserves `orig_nrm_u8` and `orm_u8` byte-for-byte outside `TARGET_SURFACE_DOMAINS`,
   and emits `per_domain_effective_extensions` reporting per-domain base/ORM/normal max `uint8`
   deltas and effective `sheen`, `specular`, `iridescence`, and `anisotropy` values across all
   present domains (including `skin`, `metal`, and `unknown`).
6. **Godot cornea fallback terminology (`Godot transparent-cornea fallback with clearcoat highlight`):**
   Amendment 1 item 1's `TRANSPARENCY_ALPHA` (`alpha = 0.04`) + `clearcoat = 1.0` mapping is labeled
   explicitly as **Godot transparent-cornea fallback with clearcoat highlight** (non-refractive),
   distinguishing it from stock Blender Cycles' refractive `KHR_materials_transmission` path.
7. **Non-retuned reporting of `P5.2` Warden negative sub-clause:**
   `warden_hero`'s `180 deg` Backlit Rim `rim_minus_core` decrease (`+0.043105 -> +0.041069` /
   `-0.002036` pre-Amendment-2; `+0.043105 -> +0.041290` / `-0.001815` after `spec_a = 255`
   restoration) is reported unaltered as a **FALSIFIED** sub-clause (`P5.2` overall **MIXED**,
   alongside `obsidian_jackal` `+0.001198` and `arachnid_8leg` iridescence chroma `+0.006039`
   **CONFIRMED**).
