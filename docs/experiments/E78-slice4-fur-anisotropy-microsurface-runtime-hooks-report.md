# E78 - 2027 Slice 4 Report: Iterative Parallel-Transport Fur Anisotropy & 400-1,300 Breakup Cards, Domain-Masked Cloth/Leather/Metal/Chitin Micro-Presets, and Godot 4.7 / UE 5.5 Runtime Hooks

**Type:** experiment execution report against blind pre-registered specification
([E78-slice4-fur-anisotropy-microsurface-runtime-hooks-spec.md](E78-slice4-fur-anisotropy-microsurface-runtime-hooks-spec.md),
Sections 1-4 committed at `6910153` on `feat/facet-2027-slice4` before authoring Slice 4 tool or
test code; Section 5 `Amendment 1` and Section 6 `Amendment 2` appended 2026-12-26 documenting
mid-benchmark visual-audit repairs, outside-channel specification & instrumentation corrections,
and preserved pre-amendment artifacts).

**Date:** 2026-12-26 | **Baseline commit:** `1d55c3b` (`PR #46`, `E77`) | **Pre-registration commit:** `6910153` | **Package version:** `0.13.0`

---

## 1. Summary of instruments built and pre-registration discipline

1. **Pre-registration and two-stage amendment trail:**
   - Sections 1-4 of [E78-slice4-fur-anisotropy-microsurface-runtime-hooks-spec.md](E78-slice4-fur-anisotropy-microsurface-runtime-hooks-spec.md)
     were committed blind at `6910153` prior to authoring `tools/compile_fur_groom.py`,
     `tools/microsurface_presets.py`, `tools/godot/facet_gltf_pbr_2027_extension.gd`,
     `tools/unreal/facet_interchange_2027_pipeline.py`, the Slice 4 extension checks in
     `tools/charter_preflight.py`, or the regression suite
     `tests/test_t137_slice4_fur_anisotropy_microsurface_and_runtime_hooks.py`.
   - **Amendment 1 (`Section 5` of the `E78` spec):** Visual audit of the initial Godot `4.7`
     Vulkan and Cycles renders caught five physical/channel defects: unparsed opaque white
     `KHR_materials_transmission` corneas in Godot `4.7`, Khronos RGBA Alpha
     `diffuseTransmissionTexture` (`RGB = 255`) fed directly into Godot RGB `backlight_texture`
     (causing glowing orange thick-skull bleed), over-blurred `0.35` Godot `subsurf_scatter_strength`,
     unmasked `anisotropyTexture` channel `B` on shared Godot materials, and `obsidian_jackal`
     breakup cards rooted on distal paws/claws. All three rejected pre-Amendment-1 renders and
     their JSON receipts were archived with `SHA-256` hashes before fixing those defects.
   - **Amendment 2 (`Section 6` of the `E78` spec):** Pre-close outside-channel review of `E78`
     Sections 1-5 and the initial post-Amendment-1 receipt identified seven specification and
     instrumentation items corrected before closing this report:
     1. Separating pure `IOR = 1.40` (`specularFactor = 1.00 -> 0.347222`) from `warden_hero`
        `M_Face` (`ior = 1.40, specularFactor = 0.88` from `E77 -> 0.305556`) rather than claiming
        `0.347` passed on `warden_hero`;
     2. Withdrawing Amendment 1's "scene-meter blur radius" claim on Godot
        `BaseMaterial3D.subsurf_scatter_strength` and recording `subsurface_scale_m * 18.0`
        (`0.0063`) strictly as an empirical per-material strength calibration under default
        project settings;
     3. Replacing Amendment 1's scalar mean-`B` anisotropy approximation with true per-fragment
        spatial `ShaderMaterial` promotion (`ANISOTROPY = clamp(aniso_strength * af.b, 0.0, 1.0)`)
        and a 3-arm live Godot `4.7-stable` Vulkan rendered two-region `B = 1` vs `B = 0`
        highlight discriminator;
     4. Correcting Section 2.1's stale `"2-segment, 6 vertices, 6 triangles"` card wording in
        place to `3-segment, 8 vertices, 6 triangles` and upgrading morph propagation from
        root-only translation to 8-vertex emitter-normal minimal geodesic rotation
        $R(\mathbf{n}_t^{(0)} \to \mathbf{n}_t^{(m)})$ with full tip-displacement, rotation,
        edge-stretch, and deformed-skin clearance diagnostics (`audit_card_morph_deformation`);
     5. Fixing `microsurface_presets.py`'s shared-atlas `specularTexture` Alpha default from
        `224` (`0.8784`) to `255` (`1.000000` exact identity), preserving non-target normal and
        ORM texels byte-identically, and recording `per_domain_effective_extensions` across all
        present domains;
     6. Labeling Godot's `TRANSPARENCY_ALPHA` (`alpha = 0.04`) + `clearcoat = 1.0` path explicitly
        as **Godot transparent-cornea fallback with clearcoat highlight** (non-refractive); and
     7. Reporting `warden_hero`'s `180 deg` Backlit Rim `rim_minus_core` decrease unaltered as a
        **FALSIFIED** sub-clause (`P5.2` overall **MIXED**).
2. **Delivered instruments (`$0.00` local compute, pure 7-bit ASCII, `-O` / `PYTHONOPTIMIZE=1` refusal survival):**
   - `tools/compile_fur_groom.py` (registered in `pyproject.toml` `[tool.setuptools] py-modules`):
     - **Iterative degree-normalized parallel-transport comb-field relaxation & $90^\circ$ `KHR_materials_anisotropy` bake (`P1.1`):**
       Seeds archetype-specific surface-tangent comb directions (`human_hair`, `human_beard`,
       `quadruped_pelt`, `arachnid_setae`) on welded emitter vertices and relaxes across
       1-ring neighbor edges via minimal geodesic parallel transport
       $R(\mathbf{N}_j \to \mathbf{N}_i)$ with explicit degree-normalization weight
       $w_{ij} = 1 / \max(|\mathcal{N}(i)|, 1)$:
       $$\mathbf{f}_i^{(t+1)} = \mathcal{P}_{T_i}\!\left((1 - \lambda)\mathbf{f}_i^{(t)} + \lambda \sum_{j \in \mathcal{N}(i)} w_{ij}\, R(\mathbf{N}_j \to \mathbf{N}_i)\,\mathbf{f}_j^{(t)}\right)$$
       followed by unit normalization. Projects $\mathbf{f}$ into $(\mathbf{T}, \mathbf{B})$
       tangent space and rotates $+90^\circ$ ($\mathbf{d}_{\text{aniso}} = (-f_y, f_x)$ in `RG`,
       domain mask in `B`) so Khronos `KHR_materials_anisotropy` stretches specular Kajiya-Kay
       highlights perpendicular to the hair shaft while holding `B = 0` outside `hair_fur`.
     - **Deterministic `400-1,300` `3`-segment (`8`-vertex, `6`-triangle) silhouette breakup cards (`P1.2`):**
       Selects curvature- and grazing-weighted `hair_fur` roots via farthest-point stratified
       sampling (`0` roots on `metallic >= 0.25` or ocular/oral/dental keepouts; dorsal/neck/haunch
       band restriction on quadrupeds), emits procedural `ALPHA_MASK` (`alphaCutoff = 0.38`,
       `doubleSided = true`) multi-strand ribbons with `KHR_materials_anisotropy`,
       `KHR_materials_sheen`, and `KHR_materials_diffuse_transmission`, transfers barycentric
       `JOINTS_0`/`WEIGHTS_0` skinning plus geodesic-rotated `POSITION`/`NORMAL` morph deltas,
       audits 45-degree LBS bend stretch and 8-vertex morph deformation, compacts orphaned
       `bufferViews`, and checks `SHA-256` survival of all pre-existing accessors.
   - `tools/microsurface_presets.py` (registered in `pyproject.toml` `[tool.setuptools] py-modules`):
     - Synthesizes UV-Jacobian Nyquist-clamped metric relief and domain-masked Khronos extensions
       across shared atlases for `cloth_matte` (`3.8 mm` twill rib + `0.48 mm` plain weave,
       `KHR_materials_sheen` with roughness in RGBA Alpha `A`), `velvet_wool` (`1.6 mm` nap,
       retroreflective Charlie sheen, lowered GGX `specularTexture` Alpha `0.337`), `leather`
       (`1.25 mm` Voronoi grain + ridge wear), `metal` (`14.0 mm` hammer peens + anisotropic
       brush strokes), and `chitin_iridescent` (`0.65 mm` hexagonal scutes +
       `KHR_materials_iridescence` dielectric thin-film `IOR = 1.56`, `160-420 nm`), while
       keeping `spec_a = 255` (`1.000000`) and `0` `uint8` base/ORM/normal deltas on `skin`,
       `hair_fur`, and `unknown` texels.
   - `tools/charter_preflight.py`: added `check_slice4_material_extensions` enforcing
     `extensionsRequired` exclusion of appearance-only extensions, 4-channel RGBA
     `sheenRoughnessTexture` compliance, and unit `TANGENT (VEC4)` coverage on all
     `KHR_materials_anisotropy` primitives.
   - `tools/godot/facet_gltf_pbr_2027_extension.gd`: packaged `@tool` `GLTFDocumentExtension`
     mapping `KHR_materials_anisotropy` (homogeneous `StandardMaterial3D` or per-fragment
     `B`-masked spatial `ShaderMaterial`), `KHR_materials_clearcoat`, non-refractive
     **Godot transparent-cornea fallback with clearcoat highlight**, `KHR_materials_ior` +
     `KHR_materials_specular` ($F_0 s_{\text{spec}} / 0.08$), Alpha-extracted
     `KHR_materials_diffuse_transmission` `backlight_texture`, empirically calibrated
     `material.extras.facet_sss` skin subsurface strength, and domain-masked `sheen`/`iridescence`.
   - `tools/unreal/facet_interchange_2027_pipeline.py`: pure-Python `facet.unreal_interchange.v1`
     manifest compiler and optional UE `5.5+` Editor `FacetInterchange2027Pipeline` hook.
   - `tests/test_t137_slice4_fur_anisotropy_microsurface_and_runtime_hooks.py`: `5` hermetic tests
     bringing the repository test suite from `1,629 -> 1,634` collected (`1,572 -> 1,577`
     hermetic, `57` deselected `artifacts`).

---

## 2. Pre-registered prediction scorecard (`P1-P5`)

| Prediction | Pre-registered threshold (`6910153`) | Measured `E78` result | Outcome |
|---|---|---|---|
| **P1.1** Curved `90 deg` comb parallel transport & Cycles `90 deg` anisotropic sphere | Mean pre-projection norm `>= 0.98` (> naive $\mathbb{R}^3$); $\max |\mathbf{f}_i \cdot \mathbf{N}_i| \le 10^{-6}$; Cycles `90 deg` sphere `horiz - vert >= +0.008` and `horiz/vert >= 10.0x` (unrotated `< 0.20x`) | Curved `90 deg` cylinder: parallel-transport pre-norm **`1.000000`** (`>= 0.98`, vs naive $\mathbb{R}^3$ **`0.987394`**), max normal dot **`0.0`**. Cycles glTF sphere (`baseColor = [0.06, 0.04, 0.03]`): `90 deg` rotated gives `horiz = 0.079345`, `vert = 0.036010`, **`horiz - vert = +0.043335`** (`>= +0.008` PASS), ratio **`2.2034x`**; unrotated gives `horiz = 0.035994`, `vert = 0.078734`, **`horiz - vert = -0.042741`** (exact axis inversion), ratio **`0.4572x`**. Isotropic Lambertian diffuse floor (`~0.036`) bounds total diffuse+specular ratio below `10.0x` / above `0.20x` (`Section 3.1`) | **MIXED (parallel transport, tangency, `+0.043335` delta & sign inversion CONFIRMED; `2.2034x` vs `>= 10.0x` diffuse+specular ratio FALSIFIED)** |
| **P1.2** `400-1,300` `3`-segment `8`-vertex breakup cards, skinning, morph drift & `SHA-256` survival | `400 <= N_cards <= 1,300` (`2,400-7,800` tris at `6` tris/card); `0` metallic/keepout roots; weight err `<= 1e-5`; 45-deg LBS stretch `<= 1.25`; `< 0.10 mm` morph root drift; `0` orphaned views; `100%` `SHA-256` survival | `warden_hero` `HeroHair`: **`720` cards (`4,320` tris)**; `obsidian_jackal`: **`880` cards (`5,280` tris)**; `arachnid_8leg`: **`540` cards (`3,240` tris)**. `0` metallic/keepout roots on all 3; max weight sum err **`3.1e-8`** (`<= 1e-5`); 45-deg LBS stretch **`1.000000`** (`<= 1.25`); `HeadSkin` 32-FACS subproof root drift **`0.000000 mm`** (`< 0.10 mm`, edge stretch `1.000000`, with `37-40/420` synthetic unmasked chin/eyelid tip contacts disclosed in `Section 3.1`); `0` orphaned `bufferViews`; `302/302` protected accessor `SHA-256` matches | **CONFIRMED (with synthetic `HeadSkin` unmasked chin/eyelid tip-clearance boundary disclosed)** |
| **P2.1** Dual-density `4x` FFT Nyquist normal gate (`1.0` vs `10.0 px/mm`) & RNM unit norm | Unclamped `1.0 px/mm` `> 25%` OOB FFT energy; clamped `<= 3.0%` on both `1.0` and `10.0 px/mm`; `>= 99.9%` RNM normals in `[0.99, 1.01]` | `1.0 px/mm` (`0.48 mm` plain weave + `3.8 mm` twill rib): unclamped **`30.12%`** (`> 25%` can-fail fires) -> clamped **`0.14%`** (`0.001351 <= 3.0%`). `10.0 px/mm`: clamped **`0.28%`** (`0.002805 <= 3.0%`). RNM unit-norm rate **`100.0%`** (`1.000000`) across all `7` corpus assets (`Gate S1/S2` green) | **CONFIRMED** |
| **P2.2** Shared-atlas per-domain extension isolation & RGBA Alpha sheen roughness | `metal`/`skin` sheen mean `<= 0.002`; `velvet_wool` sheen `>= 0.08`; RGBA `sheenRoughnessTexture` `std(A) >= 0.01`; `arachnid_8leg` chitin minus non-chitin iridescence `>= +0.40`; `0` appearance extensions in `extensionsRequired` | `warden_hero` `M_HeroBodyOutfit`: `metal`/`skin` sheen **`0.000000`** (`<= 0.002`), `velvet_wool` sheen **`0.161082`** (`>= 0.08`), `std(A)` **`0.147459`** (`>= 0.01`), `skin` & `unknown` `effective_specular_mean = 1.000000` with **`0`** `uint8` base/ORM/normal deltas (`Section 3.2`). `arachnid_8leg`: chitin iridescence `R` **`0.641985`** vs non-chitin **`0.000000`** (delta **`+0.641985 >= +0.40`**), `0` iridescence on non-chitin assets, `extensionsRequired == []` on `7/7` GLBs | **CONFIRMED** |
| **P3** Six-archetype (`7`-GLB) studio corpus upgrade & `charter_preflight` gates | All `7` corpus GLBs across `6` archetypes pass `Gate S2/S3/S4`, `0` orphaned `bufferViews`, `100%` `_CLOTH_PIN`/`_WIND_WEIGHT` `SHA-256` survival at `$0.00` | All **`7/7`** corpus GLBs (`warden_hero`, `obsidian_jackal`, `arachnid_8leg`, `mage_trellis2`, `drell_knight`, `ash_gargoyle`, `bronze_wyrm`) pass `charter_preflight` (`23` tangent primitives checked, `0` `Gate S3` volume errors, `0` orphaned `bufferViews`, `4/4` `_CLOTH_PIN`/`_WIND_WEIGHT` accessors `SHA-256`-identical on `warden_hero` and `drell_knight`, `$0.00` local compute) | **CONFIRMED** |
| **P4.1** Live `Godot 4.7-stable` (`5b4e0cb0f`) Vulkan stock vs `FacetGltfPbr2027Extension` | Stock activates `0` extensions; extension activates authored mappings, `M_Face` `metallic_specular = 0.347`, preserves `79` bones & `32` `HeadSkin` blend shapes, `0` Vulkan errors | Stock Godot `4.7`: **`0`** extensions active on all 3 showcase GLBs (`m_face_metallic_specular = 0.50`). Hooked extension: activates `anisotropy=3` (`2` per-fragment `B`-masked `ShaderMaterial`s), `sss=2` (`strength = 0.0063`), `clearcoat=7`, `cornea_fallback=2`, `backlight=3`, `rim=3`, `79` bones & `42` max blend shapes (`32` on `HeadSkin`) intact; 3-arm Vulkan two-region `B = 1 | B = 0` fixture isolates `B = 1` (`+0.134642` / `1.5241x`) from `B = 0` (`+0.005322` / `1.0205x`). On `warden_hero` `M_Face`, `metallic_specular` measures **`0.305556`** because `E77` authored `ior = 1.40` **and** `specularFactor = 0.88` ($0.347222 \times 0.88 = 0.305556$), while the separate `IOR = 1.40, specularFactor = 1.00` fixture measures **`0.347222`** (`Section 3.4`) | **MIXED (all runtime hooks, 2-region `B`-mask Vulkan isolation & `79b/42m` preservation CONFIRMED; `0.347` `P4.1` literal omitted `E77`'s `0.88` `specularFactor`, yielding `0.305556` on `warden_hero` vs `0.347222` on `IOR`-only fixture)** |
| **P4.2** Hermetic UE `5.5` Interchange descriptor compiler (`facet.unreal_interchange.v1`) | Deterministic `MSM_SubsurfaceProfile` (`[3.67, 1.37, 0.68] mm`), `MSM_Cloth`, `MSM_Hair`, `MSM_ClearCoat`, Thin-Film Chitin; `live_unreal_editor_executed: false` | `warden_hero` (`16` materials: `MSM_SubsurfaceProfile: 2`, `MSM_ThinTranslucent: 2`, `MSM_Hair: 1`, `MSM_Cloth: 3`, `MSM_ClearCoat: 3`, `MSM_DefaultLit: 5`) and `arachnid_8leg` (`2` materials: `MSM_Cloth: 1` with `substrate_thin_film_iridescence`, `MSM_Hair: 1`) compile with `0` schema errors and `live_unreal_editor_executed: false` | **CONFIRMED** |
| **P5.1** `31` Blender `5.2.6 LTS` Cycles `32-bit` OpenEXR renders across `3` CC0 HDRIs | `0 NaN` and `0 Inf` pixels across all renders under unmodified stock `bpy.ops.import_scene.gltf` | **`31 / 31`** `800x800` `32-bit` linear OpenEXR renders complete with **`0` `NaN`** and **`0` `Inf`** pixels under unmodified stock Blender `5.2.6 LTS` glTF 2.0 import | **CONFIRMED** |
| **P5.2** `180 deg` Backlit Rim contrast (`warden_hero`, `obsidian_jackal`) & `arachnid_8leg` iridescence chroma | Increase `rim_minus_core` above 3-seed noise floor on `warden_hero` & `obsidian_jackal`; increase `arachnid_8leg` `28 px` grazing chroma while holding `5500K` median `Y_lin <= 0.12` | **`obsidian_jackal`**: `+0.004445 -> +0.005643` (**`+0.001198`**, `19.3x` 3-seed `std = 0.000062`) **CONFIRMED**. **`arachnid_8leg`**: grazing chroma `0.022994 -> 0.029033` (**`+0.006039`**, `123.2x` 3-seed `std = 0.000049`), `5500K` median `Y_lin = 0.057722 <= 0.12` **CONFIRMED**. **`warden_hero`**: `180 deg` `rim_minus_core` decreased `+0.043105 -> +0.041290` (**`-0.001815`**, 3-seed `std = 0.000019`; fixed-mask `-0.001279`), whereas `5500K` Studio (`+0.033603 -> +0.034261`) and `65 deg` Sun (`+0.016294 -> +0.017019`) increased (`Section 3.5`) | **MIXED (`obsidian_jackal` & `arachnid_8leg` CONFIRMED; `warden_hero` `180 deg` Backlit Rim sub-clause FALSIFIED at `-0.001815`)** |
| **P5.3** Three separated public proof & diagnostic sheets (`24-46 px` non-overlapping headers, Director gate) | Separate stock Cycles PBR sheet, Godot `4.7` stock-vs-hooked runtime sheet, and unlit false-color diagnostic sheet with `24-46 px` non-overlapping headers; reserve visual acceptance for Director | All 3 sheets isolate stock Cycles PBR, Godot `4.7` stock-vs-hooked, and unlit false-color diagnostics (`0` false-color panels mixed into PBR rows, `0` overlapping text lines). Sheet banner titles (`40-44 px`), banner sub-headers (`24-26 px`), and primary panel header titles (`27-31 px`) all sit within `24-46 px`, whereas the secondary per-panel metric subtitles rendered inside the `108 px` card header bars use `23 px` on Sheets 1-2 (`800 px` panels) and `20 px` on Sheet 3 (`512 px` diagnostic tiles), falling `1-4 px` below `24 px` when header-bar subtitles are included (`Section 4`). Visual realism acceptance remains reserved exclusively for the Director | **MIXED (`3`-sheet separation, non-overlap & `24-44 px` banner/panel header titles CONFIRMED; `20-23 px` secondary card header-bar subtitles `< 24 px` FALSIFIED; visual verdict reserved for Director)** |

---

## 3. Detailed experimental measurements and amendment analyses

### 3.1 `P1`: Iterative degree-normalized parallel-transport comb field, $90^\circ$ diffuse-floor ratio finding, and 8-vertex morph deformation audit

1. **Parallel transport vs naive $\mathbb{R}^3$ averaging on curved geometry (`P1.1a`):**
   - On a `42`-vertex `90 deg` cylindrical quadrant (`6` axial rings x `7` arc samples) seeded with
     exact meridian unit tangents, `10` iterations of degree-normalized parallel-transport
     relaxation ($w_{ij} = 1 / \max(|\mathcal{N}(i)|, 1)$, $\lambda = 0.85$) preserve mean
     pre-projection vector norm at **`1.000000`** with maximum normal-dot residual **`0.0`**,
     whereas naive $\mathbb{R}^3$ Euclidean neighbor averaging loses energy across curvature
     (`mean_pre_projection_norm = 0.987394`).
2. **Cycles `90 deg` vs `0 deg` glTF 2.0 sphere test and diffuse-floor ratio finding (`P1.1b`):**
   - Two `128x128` `32-bit` OpenEXR glTF 2.0 spheres (`baseColorFactor = [0.06, 0.04, 0.03, 1.0]`,
     `roughnessFactor = 0.28`, `anisotropyStrength = 0.90`, standard glTF `+Y` vertical meridian
     comb $\mathbf{f} = (0, -1)$ facing `+Z` / Blender `-Y` camera) were imported via stock
     `bpy.ops.import_scene.gltf` and rendered in Blender `5.2.6 LTS` Cycles:
     - **Arm A (`rot90_perpendicular`, $\mathbf{d}_{\text{aniso}} = (+1, 0)$, RGB `[255, 128, 255]`):**
       `horiz_wing_luma = 0.079345`, `vert_wing_luma = 0.036010`,
       **`horiz_minus_vert = +0.043335`** (`5.4x` above the `>= +0.008` linear luminance threshold),
       `horiz_to_vert_ratio = 2.2034x`.
     - **Arm B (`unrotated_parallel`, $\mathbf{d}_{\text{aniso}} = (0, -1)$, RGB `[128, 0, 255]`):**
       `horiz_wing_luma = 0.035994`, `vert_wing_luma = 0.078734`,
       **`horiz_minus_vert = -0.042741`** (exact axis inversion), `horiz_to_vert_ratio = 0.4572x`.
   - **Why `2.2034x` missed the pre-registered `>= 10.0x` ratio threshold:** `P1.1` specified a
     `>= 10.0x` specular-lobe ratio without subtracting the dielectric sphere's isotropic
     Lambertian diffuse reflectance (`baseColorFactor = [0.06, 0.04, 0.03]` produces `~0.035`
     diffuse luminance in both horizontal and vertical wing windows, bounding
     $(L_{\text{spec,h}} + 0.035) / (L_{\text{spec,v}} + 0.035)$ at `2.2034x` even when
     $L_{\text{spec,h}} / \max(L_{\text{spec,v}}, 10^{-3}) > 40\times$). Per `CLAUDE.md`, neither
     the fixture albedo nor the `10.0x` pre-registered threshold was retuned.
3. **Breakup card topology, LBS joint bend, and 8-vertex `HeadSkin` FACS morph audit (`P1.2`):**
   - On the `3` groomed corpus assets, `compile_fur_groom.py` emitted:
     - `warden_hero` (`HeroHair` emitter, `human_hair` preset): **`720` cards** (`4,320` triangles,
       `23.526 mm` length, `skinned_cards = true`, `weight_sum_max_err = 0.0`,
       `lbs_45deg_max_edge_stretch = 1.000000`, `0` metallic/keepout roots, `298/298` pre-existing
       accessors `SHA-256`-identical).
     - `obsidian_jackal` (`geometry_0` emitter, `quadruped_pelt` preset, dorsal/neck/haunch band):
       **`880` cards** (`5,280` triangles, `20.000 mm` length, `0` metallic/keepout roots).
     - `arachnid_8leg` (`geometry_0` emitter, `arachnid_setae` preset): **`540` cards** (`3,240`
       triangles, `20.000 mm` length, `skinned_cards = true`, `weight_sum_max_err = 3.1e-8`,
       `lbs_45deg_max_edge_stretch = 1.000000`, `0` metallic/keepout roots).
   - **Full 8-vertex `HeadSkin` 32-FACS morph stress subproof (`Amendment 2` item 4):** Because
     `warden_hero`'s `HeroHair` mesh carries skeletal skinning (`0` morph targets) while facial
     FACS blend shapes (`32` targets) reside on `HeadSkin`, a dedicated `420`-card `human_beard`
     stress fixture was compiled directly onto `HeadSkin` using a simple vertical height slab
     (`y_rel < 0.34` or `0.62 < y_rel < 0.72`) and evaluated across all `8` vertices per card:
     - **Root drift & rigid card stretch:** `max_barycentric_morph_root_drift_mm = 0.000000 mm`
       (`< 0.10 mm` threshold), `min_edge_stretch = max_edge_stretch = 1.000000` across all `32`
       individual morphs as well as combined `blink_l + blink_r = 1.0` and `jaw_open = 1.0`.
     - **Tip rotation & displacement:** `blink_l + blink_r = 1.0` rotates eyelid-adjacent emitter
       normals and displaces card tips up to `15.2507 mm`; `jaw_open = 1.0` displaces jaw card
       tips up to `18.8629 mm` (`44.7429 mm` and `99.8818 deg` maximum across all `32` single
       FACS targets).
     - **Disclosed synthetic tip-clearance finding:** `audit_card_morph_deformation` flagged
       `37 / 420` (`blink_l + blink_r = 1.0`), `39 / 420` (`jaw_open = 1.0`), and `40 / 420`
       (all `32` targets) card tips with negative signed skin clearance (`min = -20.4404 mm`).
       Inspection showed that the synthetic `y_rel` slab seeded `23 mm` rigid cards onto the
       submental under-chin/throat crease and movable upper-eyelid margin without an anatomical
       follicle mask (`build_facial_follicle_zone_mask_uv`) or multi-segment collision bending.
       On the actual `warden_hero_2027_slice4.glb` master, `compile_fur_groom.py` emits cards
       strictly on `HeroHair` (`scalp`), while facial stubble remains surface-textured via `E77`
       Arm `F3`. Future facial-beard card emission on morphing `HeadSkin` meshes should gate card
       roots against `478`-landmark eyelid/vermilion/submental keepouts and rest/posed signed tip
       clearance.

---

### 3.2 `P2`: `4x` FFT Nyquist clamping and shared-atlas per-domain effective extension audit

1. **Dual-density `4x` supersampled 2D FFT Nyquist check (`P2.1`):**
   - Evaluating `cloth_matte` (`3.8 mm` macro twill rib + `0.48 mm` plain-weave tabby) on a
     `128x128` chart (`512x512` `4x` spatial supersample):
     - At `1.0 px/mm` (`Nyquist = 0.50 cycles/mm`, minimum resolvable period `2.0 mm`): unclamped
       evaluation injects **`30.1161%`** (`> 25%`) out-of-band spectral energy above Nyquist;
       `microsurface_presets.py` (`clamp_nyquist = True`) suppresses the `0.48 mm` tabby
       component identically to `0.0` while preserving the `3.8 mm` twill rib, reducing
       out-of-band energy to **`0.1351%`** (`<= 3.0%`).
     - At `10.0 px/mm` (`Nyquist = 5.0 cycles/mm`, minimum period `0.20 mm`): both bands sit
       well inside Nyquist, measuring **`0.2805%`** (`<= 3.0%`) out-of-band energy.
2. **Shared-atlas per-domain effective extension audit (`P2.2` & `Amendment 2` item 5):**
   - Restoring `spec_a` default from `224` (`0.8784`) to **`255` (`1.000000`)** and locking
     non-target `orig_nrm_u8` / `orm_u8` texels eliminated unintended specular attenuation on
     shared-atlas `skin`, `metal`, `hair_fur`, and `unknown` domains:

| Shared material | Domain | Triangles | Rasterized texels | Max `u8` delta (`Base / ORM / Normal`) | Effective `sheen` (lin RGB mean) | Effective `specular` mean | Effective `iridescence` mean | Effective `anisotropy` mean |
|---|---|---:|---:|---|---:|---:|---:|---:|
| `warden_hero` `M_HeroBodyOutfit` (`4096x4096`) | `skin` | `25,450` | `357,152` | **`0 / 0 / 0`** | **`0.000000`** | **`1.000000`** | **`0.000000`** | **`0.000000`** |
| `warden_hero` `M_HeroBodyOutfit` (`4096x4096`) | `unknown` | `8,132` | `88,848` | **`0 / 0 / 0`** | **`0.000000`** | **`1.000000`** | **`0.000000`** | **`0.000000`** |
| `warden_hero` `M_HeroBodyOutfit` (`4096x4096`) | `metal` | `37,879` | `644,416` | `0 / 230 / 121` | **`0.000000`** | **`1.000000`** | **`0.000000`** | `0.367744` |
| `warden_hero` `M_HeroBodyOutfit` (`4096x4096`) | `leather` | `4,568` | `122,096` | `7 / 255 / 64` | **`0.000000`** | `0.534358` | **`0.000000`** | **`0.000000`** |
| `warden_hero` `M_HeroBodyOutfit` (`4096x4096`) | `cloth_matte` | `258,269` | `5,328,096` | `29 / 255 / 117` | `0.071824` | `0.439216` | **`0.000000`** | **`0.000000`** |
| `warden_hero` `M_HeroBodyOutfit` (`4096x4096`) | `velvet_wool` | `98,797` | `2,079,200` | `29 / 255 / 51` | **`0.161082`** | `0.337255` | **`0.000000`** | **`0.000000`** |
| `arachnid_8leg` `Material_0` (`4096x4096`) | `chitin_iridescent` | `158,046` | `1,459,200` | `0 / 255 / 11` | **`0.000000`** | **`1.000000`** | **`0.372352`** (`R = 0.641985`) | **`0.000000`** |
| `arachnid_8leg` `Material_0` (`4096x4096`) | `cloth_matte` | `666,671` | `5,973,872` | `35 / 255 / 8` | `0.087891` | `0.439216` | **`0.000000`** | **`0.000000`** |
| `arachnid_8leg` `Material_0` (`4096x4096`) | `metal` | `96,254` | `821,904` | `0 / 230 / 9` | **`0.000000`** | **`1.000000`** | **`0.000000`** | `0.384057` |
| `arachnid_8leg` `Material_0` (`4096x4096`) | `hair_fur` (pre-groom) | `72,881` | `672,192` | **`0 / 0 / 0`** | **`0.000000`** | **`1.000000`** | **`0.000000`** | **`0.000000`** |
| `arachnid_8leg` `Material_0` (`4096x4096`) | `unknown` | `567` | `3,344` | **`0 / 0 / 0`** | **`0.000000`** | **`1.000000`** | **`0.000000`** | **`0.000000`** |

---

### 3.3 `P3`: Seven-asset studio corpus inventory (`6` archetypes) and byte-budget scope

| Asset | Studio archetype | Input `SHA-256` (prefix) | Output GLB (`*_2027_slice4.glb`) | Output bytes | Output `SHA-256` | Cards (`Tris`) | Orphaned `bufferViews` | Protected `SHA-256` mismatches |
|---|---|---|---|---:|---|---:|---:|---:|
| `warden_hero` | `hero_face_hands` | `866951b246ee71e5` | `warden_hero_2027_slice4.glb` | `161,811,564` | `6c5135950c6fb5ecb5f9c805abee091bebe7a4dcbc77a03152efb89a3e14670f` | `720` (`4,320`) | `0` | `0 / 298` (`2/2` cloth/wind) |
| `obsidian_jackal` | `quadruped` | `ce34749e53723161` | `obsidian_jackal_2027_slice4.glb` | `20,841,372` | `a5f3b129f952cf29823b8746aa5b34cf6ed6ebdcb276685dfe4e700a729444bc` | `880` (`5,280`) | `0` | `0 / 1` |
| `arachnid_8leg` | `multi_limb_exotic:arachnid` | `b8586408d8b1e7cf` | `arachnid_8leg_2027_slice4.glb` | `103,814,184` | `187be116ba2f73f8b50b80210100bd100314870007de689a4ff7ee6d5ead76a0` | `540` (`3,240`) | `0` | `0 / 3` |
| `mage_trellis2` | `biped_cloth` | `94f8bd4ddf92c5db` | `mage_trellis2_2027_slice4.glb` | `11,685,404` | `84b695fc5dfa0b3c1349db0380f19797f0a319e0de20e5bc9c11c1d9ed32e8af` | `0` (`0`) | `0` | `0 / 1` |
| `drell_knight` | `biped_armored` | `0988d6033580cd0b` | `drell_knight_2027_slice4.glb` | `9,635,436` | `b61eea75d9506ca8010d10a8c14498863aed649502880a2efd5ba0335b3dfadb` | `0` (`0`) | `0` | `0 / 3` (`2/2` cloth/wind) |
| `ash_gargoyle` | `winged_beast` | `ddb7804793dda18f` | `ash_gargoyle_2027_slice4.glb` | `19,481,360` | `a846bca02d5fdd4baf8eea412feb706013605eb591d7d0c246cf5057f5b501a4` | `0` (`0`) | `0` | `0 / 1` |
| `bronze_wyrm` | `multi_limb_exotic:serpentine` | `89b60ce10337658f` | `bronze_wyrm_2027_slice4.glb` | `18,803,156` | `d31c12664ec9e27d35ff9466b4ae0a522c8e1a55cd5c7d467817846b93a4288d` | `0` (`0`) | `0` | `0 / 1` |

- **Uncompressed master byte-budget boundary:** `warden_hero_2027_slice4.glb` (`161,811,564` bytes
  = `154.32 MiB` / `161.81 MB`) and `arachnid_8leg_2027_slice4.glb` (`103,814,184` bytes =
  `99.00 MiB` / `103.81 MB`) are high-poly uncompressed PNG master GLBs carrying `4096x4096`
  extension maps (`sheenColor`, `sheenRoughness`, `specular`, `anisotropy`, `iridescence`).
  Meeting the `< 25 MB` runtime shipping budget remains gated on the dedicated low-poly retopology
  + KTX2 `ETC1S`/`UASTC` compression stage costed in `E75` and is explicitly out of scope for
  `E78`.

---

### 3.4 `P4`: Live `Godot 4.7-stable` Vulkan runtime hooks, 3-arm two-region `B = 1 | B = 0` rendered discriminator, and UE `5.5` manifests

1. **Three-arm live Godot `4.7-stable` (`5b4e0cb0fd27`) Vulkan two-region `B = 1 | B = 0` shared-material discriminator (`Amendment 2` item 3):**
   - A single-mesh, single-primitive, single-material GLB (`M_TwoRegionSharedAniso`,
     `anisotropyStrength = 0.90`, `roughnessFactor = 0.28`, `64x32` `anisotropyTexture` with
     `[255, 128, 255]` `B = 1.0` on left half `u < 0.5` and `[255, 128, 0]` `B = 0.0` on right
     half `u >= 0.5`) containing two side-by-side UV spheres (`x = -1.35` mapped to `B = 1.0`,
     `x = +1.35` mapped to `B = 0.0`) was rendered in `512x256` orthographic Vulkan under twin
     symmetric front `SpotLight3D` cones:

| Godot `4.7-stable` Vulkan arm | `Surface 0` class | Left sphere (`B = 1.0`) `horiz - vert` (`horiz/vert`) | Right sphere (`B = 0.0`) `horiz - vert` (`horiz/vert`) | Rendered PNG `SHA-256` |
|---|---|---|---|---|
| `stock_godot47` (unmodified `GLTFDocument`) | `StandardMaterial3D` | `+0.005222` (`1.0201x` isotropic) | `+0.005232` (`1.0201x` isotropic) | `cea025ae91f0c48098820a252bdc6f20140d47a72ef48b5556b3ff461c2f5041` |
| `scalar_mean_b_standard_mat` (rejected Amendment 1 scalar mean-`B`) | `StandardMaterial3D` | `+0.021551` (`1.0835x` diluted) | **`+0.021563` (`1.0836x` leaked onto `B = 0`)** | `6a1f5b584466b845cd0912e8f81e77fb782ac8d5e6bea3167fa66531abf513d6` |
| **`per_fragment_b_shader_mat` (`FacetGltfPbr2027Extension`)** | **`ShaderMaterial`** | **`+0.134642` (`1.5241x` horizontal ribbon)** | **`+0.005322` (`1.0205x` isotropic parity)** | `031ba18cca1ef3e1c2d7bedecfa8d616738444f21567076ae2c1728cbc8969f6` |

2. **Separate `IOR`-only vs `E77` `specularFactor = 0.88` calibration (`Amendment 2` item 1):**
   - Under `FacetGltfPbr2027Extension`'s dielectric Fresnel formula
     `metallic_specular = ((ior - 1)/(ior + 1))^2 * specularFactor / 0.08`:
     - Pure `IOR = 1.40, specularFactor = 1.00` fixture (`M_Skin_IOR140_Spec100`): **`0.347222`**;
     - `E77` `IOR = 1.40, specularFactor = 0.88` fixture (`M_Skin_IOR140_E77Spec088`) and
       `warden_hero` `M_Face`: **`0.305556`** (`11/36`).
3. **Preserved pre-Amendment-1 Godot `4.7` Vulkan defect renders & non-refractive cornea scoping (`Amendment 1` & `Amendment 2` items 2, 6):**
   - `godot47_800_rejected_pre_amend1_warden_orange_backlight_white_cornea.png`
     (`SHA-256: f23f302f93cb029931d5dfa7fbf555c109bd7e5bae7b0e6387459f0bc51b2591`): exhibits opaque
     white corneas (stock Godot ignores `KHR_materials_transmission`), glowing orange thick-skull
     bleed (Khronos Alpha `diffuseTransmissionTexture` has `RGB = 255`), and over-blurred `0.35`
     `subsurf_scatter_strength`.
   - `godot47_800_rejected_pre_amend1_jackal_unmasked_aniso_b_channel.png`
     (`SHA-256: c4b78e242cc15817315f9ed41a53be44f4767c7676a936e1aad378f4d0740825`): exhibits
     unmasked `StandardMaterial3D` `anisotropy_flowmap` (`B = 0` ignored).
   - In the final `FacetGltfPbr2027Extension`, corneal `KHR_materials_transmission` maps to
     **Godot transparent-cornea fallback with clearcoat highlight** (`TRANSPARENCY_ALPHA`,
     `alpha = 0.04`, `clearcoat = 1.0`, non-refractive), `diffuseTransmissionTexture` Alpha is
     extracted into RGB `backlight_texture` (`thick-skull R = 0.0196 <= 0.05`), and
     `subsurf_scatter_strength = 0.0063` is recorded strictly as an empirical per-material
     strength calibration.

---

### 3.5 `P5`: Cycles `32-bit` OpenEXR `3`-HDRI benchmark, pre- vs post-amendment comparison, and `warden_hero` `180 deg` negative finding

| Asset & metric | Baseline (`E76.1` / `E77`) | Pre-Amendment-1 Slice 4 | Post-Amendment-1 (`spec_a = 224`) | Final Post-Amendment-2 (`spec_a = 255`) | Delta vs baseline | 3-seed `std` (`seeds 0, 1, 2`) | Sub-clause outcome |
|---|---:|---:|---:|---:|---:|---:|---|
| `warden_hero` `180 deg` Backlit Rim `rim_minus_core` | `+0.043105` | `+0.041069` | `+0.041069` | **`+0.041290`** | **`-0.001815`** (fixed-mask `-0.001279`) | `0.000019` (`seed 0` rep `0.000000`) | **FALSIFIED** |
| `warden_hero` `5500K` Studio `rim_minus_core` (diagnostic) | `+0.033603` | `+0.034931` | `+0.034931` | **`+0.034261`** | `+0.000658` (fixed-mask `+0.001602`) | n/a | diagnostic lift |
| `warden_hero` `65 deg` Grazing Sun `rim_minus_core` (diagnostic) | `+0.016294` | `+0.017870` | `+0.017870` | **`+0.017019`** | `+0.000725` (fixed-mask `+0.001765`) | n/a | diagnostic lift |
| `obsidian_jackal` `180 deg` Backlit Rim `rim_minus_core` | `+0.004445` | `+0.005617` | `+0.005643` | **`+0.005643`** | **`+0.001198`** (`19.3x` seed std) | `0.000062` | **CONFIRMED** |
| `arachnid_8leg` `180 deg` `28 px` grazing iridescence chroma | `0.022994` | `0.028886` | `0.028886` | **`0.029033`** | **`+0.006039`** (`123.2x` seed std) | `0.000049` | **CONFIRMED** |
| `arachnid_8leg` `5500K` Studio median linear luminance | `0.044796` | `0.057774` | `0.057774` | **`0.057722`** | `+0.012926` (`<= 0.12` cap) | n/a | **CONFIRMED** |

- **Physical explanation of `warden_hero`'s `180 deg` Backlit Rim negative delta (`-0.001815`):**
  In `E77`, `warden_hero`'s burgundy coat (`M_HeroBodyOutfit` `velvet_wool` + `cloth_matte`)
  carried mid-roughness dielectric GGX specular (`specular = 1.0`), which produces strong forward
  Schlick-Fresnel specular reflection at `180 deg` grazing backlighting. Upgrading `velvet_wool`
  to `[0.82, 0.95]` roughness and `specularTexture` Alpha `0.337` (`cloth_matte` `0.439`) with
  retroreflective Charlie `KHR_materials_sheen` increases rim-minus-core contrast under frontal
  and `65 deg` side-key illumination (`+0.000658` / `+0.001602` fixed-mask at `5500K`; `+0.000725` /
  `+0.001765` fixed-mask at `65 deg`), where retroreflective Charlie backscatter returns toward
  the camera, while reducing pure `180 deg` forward-grazing GGX glare by `-0.001815`. Both the
  pre-Amendment-1 rejected quadruped render
  (`cycles_800_rejected_pre_amend1_jackal_paw_cards__hdri2_grazing_sun_16to1.png`,
  `SHA-256: a03ef75eaa96be16aa51300b5ed5633695ef7788560c8d75bc2d471d10983e5b`) and the
  negative `warden_hero` `180 deg` sub-clause are preserved unaltered.

---

## 4. Public proof sheets, test suite receipts, and CI provenance boundary

1. **Three strictly separated public sheets (`0` false-color panels mixed into PBR comparisons; header-title vs card-subtitle typography breakdown):**
   - **Typography population measurement against pre-registered `24-46 px` header clause (`P5.3`):**
     - Sheet top banner titles: `44 px` (Sheet 1), `42 px` (Sheet 2), `40 px` (Sheet 3) -> **`40-44 px`** (`in [24, 46] px`);
     - Sheet top banner sub-headers: `26 px` (Sheet 1), `25 px` (Sheet 2), `24 px` (Sheet 3) -> **`24-26 px`** (`in [24, 46] px`);
     - Primary panel header titles (`title_px`): `31 px` across all `22` panels on Sheets 1-2 (`800 px` panel width) and `27 px` across all `4` tiles on Sheet 3 (`512 px` tile width) -> **`27-31 px`** (`in [24, 46] px`);
     - Secondary per-panel metric subtitles (`sub_px`, drawn as the second line inside `make_titled_card`'s `108 px` header bar): **`23 px`** on Sheets 1-2 and **`20 px`** on Sheet 3's `512 px` tiles. Because those secondary metric subtitles sit inside the `108 px` card header bar rather than a separate footer caption outside the header block, `P5.3` is scored **`MIXED`** (`3`-sheet separation, `0` overlapping lines, and `24-44 px` banner/panel header titles `CONFIRMED`; `20-23 px` secondary header-bar subtitles `< 24 px` `FALSIFIED`, without altering the pre-registered `24-46 px` range).
   - `slice4_2027_3hdri_pbr_comparison_sheet.png`
     (`SHA-256: f762cc348cfd07bc9918da143bd7df09f992702ec19a0f3b59d36c174269421c`): `4 x 4` pure
     photoreal stock Blender `5.2.6 LTS` Cycles AgX comparison across `warden_hero`,
     `obsidian_jackal`, `arachnid_8leg`, `mage_trellis2`, and `drell_knight`.
   - `slice4_2027_godot47_runtime_hook_sheet.png`
     (`SHA-256: 1fefb6b8dd861def0ffd76c771236eea9b6565c6e2426fdf4799f399e39f2d2a`): `3 x 2`
     Godot `4.7-stable` Vulkan comparison separating Row 1 (`Stock Unmodified GLTFDocument`) from
     Row 2 (`+FacetGltfPbr2027Extension`, labeled explicitly as a documented post-import hook with
     non-refractive `cornea_fb=2` and per-fragment `sh_aniso=1` `ShaderMaterial` counts).
   - `slice4_2027_comb_nyquist_iridescence_diagnostic_sheet.png`
     (`SHA-256: 0ab46f89de54c236f81837514d10e016e8eed7eb7e9b826139f245deb46c27ae`): unlit amber
     `TECHNICAL DIAGNOSTICS - FALSE COLOR MAPS - NOT FINAL PBR` banner (`90 deg` `RG+B` anisotropy
     atlas, `1.0 px/mm` unclamped `30.1%` OOB vs Nyquist-clamped `0.14%` OOB `4x` nearest-zoom
     normal tiles, and `arachnid_8leg` `RG` iridescence mask).
2. **Local hermetic test suite & GitHub Actions CI status at commit time:**
   - Local `T137` (`tests/test_t137_slice4_fur_anisotropy_microsurface_and_runtime_hooks.py`):
     `5 passed` under `-W error` and `PYTHONOPTIMIZE=1` (`-O`).
   - Full local hermetic suite (`pytest -W error -m "not artifacts"`): **`1,572 passed, 5 skipped, 57 deselected`** (`1,634` total collected; `0` warnings/errors), `ruff check .` clean, `pipeline_stack_audit.py --manifest PIPELINE_STACK.json` clean, `record_mcp` `SERVING` over `78` experiments (`STALE: 0`), `shipcheck` `100%`.
   - **GitHub Actions CI status at commit time:** **`NOT YET RUN (pending PR #47 push)`**. Real
     GitHub Actions run identifiers belong on the `PR #47` receipt comment and post-merge summary
     once executed, never as pre-push placeholders.
3. **Visual judgment boundary:**
   - Passing scalar gates and rendering clean stock/hooked sheets does not constitute visual
     realism acceptance; final visual judgment on the three Slice 4 sheets remains exclusively
     with the Director.
