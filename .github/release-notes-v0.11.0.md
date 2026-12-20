# facet v0.11.0

Charter Worlds 7-lane asset toolkit, orthogonal two-axis preflight matrix, and Gate B7 real-asset fixes (zero cloud GPU spend, zero `nvdiffrast`).

## Added
- **Modular kit, environment prop, and foliage preparation (`tools/kit_prepare.py`, `tools/_blender_lod.py`, `T115`, `T116`)**: Pure-Python grid snap (`0.5 m`), ground pivot alignment, `<stem>_COL` convex hull generation (`<= 256` tris), UV2 overlap check, `COLOR_0` wind weights, and Blender `DECIMATE` LOD1/LOD2 generator.
- **Analytic glass and multi-material PBR packer (`tools/pbr_material_pack.py`, `T117`)**: `KHR_materials_transmission` analytic `quad`/`cylinder` glass insertion enclosing interior geometry (`>= 32` verts), packed ORM (`R=AO`, `G=roughness`, `B=metallic`) and tangent-space normal embedding, variance gating, and material profile checks (`opaque`, `alpha_cutout`, `glass_transmissive`, `emissive`).
- **Ship/vehicle assembly and rigging (`tools/ship_rig.py`, `T118`)**: Waterline alignment (`y = 0`), 6 required `socket_*` nodes, analytic mast/yardarm/catenary rigging ropes/billowing sail with `COLOR_0.r` cloth pin mask, and walkable multi-hull `_COL` generation.
- **Hero face/hands and exotic creature subtypes (`tools/hand_face_rig.py`, `tools/rig_anatomy.py`, `T119`)**: 30-phalange hand checks (`standard` and `facet` naming), `jaw`/`socket_eye_l`/`socket_eye_r` nodes, 6 localized `FLOAT` `VEC3` morph targets (`blink_l`, `blink_r`, `jaw_open`, `smile`, `frown`, `brow_up`), opt-in `--repair-distal-tip-weights` distal 35% transfer keeping default gates strict, and `--exotic-subtype {serpentine,arachnid,multi_arm,floating}`.
- **Reusable 3x2 lookdev sheet (`tools/verify/lookdev_sheet.py`, `T115`)**: Neutral studio HDRI EEVEE + Workbench inspection sheets with standalone host Pillow `--compose-manifest`.
- **Two-axis 12-archetype preflight matrix (`tools/charter_preflight.py`, `T120`)**: Extends `--archetype` with `architecture_kit`, `environment_prop`, `foliage`, `vehicle_ship`, `multi_limb_exotic`, `hero_face_hands`, and `wearable_modular`, plus composable `--require-pbr`, `--material-profile`, and `--lod-tier lod0_2` gates.

## Fixed
- Aligned `kit_prepare.py:invoke_blender_lod` flags (`--glb`, `--out-lod1`, `--out-lod2`) with `_blender_lod.py`.
- Widened `LEG_CHAIN_RE` and `ARM_CHAIN_RE` in `charter_preflight.py` to accept `rig_anatomy.py` indexed sided names (`leg_<idx>_<l|r>_<seg>`, `arm_<idx>_<l|r>_<seg>`, `arm_<upper|lower>_<l|r>_<seg>`).
- Emitted `[0, 1]` `VEC2` `FLOAT` `TEXCOORD_0` on synthetic visual primitives in `pbr_material_pack.py` (`insert_glass_primitive`) and `ship_rig.py` (`ship_mast`, `ship_rigging_ropes`, `ship_sail`), leaving `_COL` nodes position-only.
- Filtered `*_COL` and `*_COL_*` helper collision hulls in `tools/verify/lookdev_sheet.py` so inspection renders show visual geometry instead of collision bounds.
- Normalized integer `WEIGHTS_0` (`UNSIGNED_BYTE` / `UNSIGNED_SHORT`) inside `hand_face_rig.py:_head_vertex_mask`.

## Known Limits Deferred to v0.11.1
- `mesh_clean.py` Stage 2 flags vertical stalactites hanging from thin splayed arachnid limbs (caught safely by the default `max_vert_frac=0.04` ceiling; relaxed run removed 421 needles / 474,892 faces while ~15% floor spikes stayed on raw `lane10`).
- `unirig_local.py --require-same-shape` checks strict vertex-count equality even when UniRig FBX-to-GLB export splits ~0.1%-1.0% of UV/normal seam vertices.
- Close-up `delimit={"UV"}` decimation on dense kit/prop meshes (`962k -> 28k`, `993k -> 80k`) can introduce minor micro-seam artifacts compared to full-resolution exports.
