# Props and rigs — what happens after the paint

The route's first five subjects ended at a textured mesh. A game needs more than that: a
figure has to be posed, and it has to hold things. This page covers the stage after paint
— and it opens with a negative result, because that is what the stage has produced so far.

---

## The subject that will not rig

A harbour guard was reconstructed to test posing and props. It reconstructs cleanly and
then **fails auto-rigging.** Four candidate causes were eliminated by measurement:

| candidate | how it was tested | outcome |
|---|---|---|
| untextured input | submitted a textured plate and an untextured one | **eliminated** — both fail |
| component count | compared against a subject that rigs, by shell count | **eliminated** |
| mesh topology | manifold edges, shells, watertightness | **eliminated** |
| the pose | a narrow A-pose and a wide one, measured arm-to-torso separation | **eliminated** |

**The discriminator is unidentified.** [`canon/BASE-FIGURE.md`](../../canon/BASE-FIGURE.md)
carries this table and declines to name a cause.

That refusal is the interesting part. This repo *did* name a cause — arm-to-torso
separation — and wrote it into canon. It was falsified inside the same hour: a true A-pose
failed at separation 0.5412 while a wider pose passed at 0.5483, so the variable moved the
wrong way. The canon document now carries the table and no cause, which is the honest state
rather than the most plausible survivor.

### What a rig that exists can take

Where a rig does exist, posing has a **measured ceiling rather than a fix**:

- roughly **20 degrees** of arm rotation stays clean
- roughly **110 degrees** shreds the shoulders

Rigid plate binding was built to repair that and does not. All three repairs were measured
and all three failed — rigid under 5% is indistinguishable from the original, rigid under
20% is worse, and eight smoothing passes still tear. The tool lives in `tools/superseded/`
where anyone can run it and watch it fail the same way.

`tools/pose_rig.py` aims named bones at **directions stated in the call** rather than at
guessed Euler axes, and bakes the deformed mesh through a duplicate-and-apply rather than
leaving it in a modifier stack. It filters to armature-skinned meshes, because an auto-rig
return can contain geometry that is not part of the figure at all.

---

## Reading what an auto-rigger gave back

`tools/verify/rig_report.py` opens the GLB container directly — JSON chunk, accessors,
`JOINTS_0` / `WEIGHTS_0`, skins — and reports three things:

1. **mesh identity** against the file that was submitted (`--against`)
2. **skeleton joints by name**, so a 23-joint biped is recognisable as one
3. **whether skinning is present at all**

`--require-same-shape` compares vertex and face **sets**, not counts. An earlier
`--require-same-mesh` compared counts and was brittle for the reason any count is: two
different meshes can agree on a number. The question "did the rigger return my mesh" is
order-invariant, so the check is too.

---

## A prop has a real size, and it is declared

**Every reconstruction this route makes comes back normalised to 1.002 on its longest
axis.** Measured on four unrelated assets — a body, an A-pose body and two shields — to
three decimals. So a prop mesh carries **no true scale at all**, and a heater shield loaded
as it arrives is 1.8 m tall: a door, not a shield.

The figure is correctly sized only by coincidence, because a human is what the unit box
happened to be fitted to.

The scene unit system, stated once rather than assumed: **1.0 unit = 1.8 m.**

```bash
# build a library prop at true size
python tools/prop_scale.py --glb raw.glb --out props/shield.glb \
    --name heater_shield --real-mm 758 --axis height --attach forearm_l

# check one
python tools/prop_scale.py --verify props/shield.glb
```

`--real-mm` is **authored**, not read off a normalised mesh. The size lands in a
`.prop.json` sidecar beside the GLB, and `--verify` checks the file against its own
declaration rather than trusting it.

**The refusal that matters:** a prop whose longest axis measures ~1.002 is an *unscaled
reconstruction wearing a prop's sidecar*, and `--verify` exits 2 while reporting the real
size in millimetres. That is the exact mistake the contract exists to prevent — a file that
looks like a prop, declares a sensible size, and is a door.

The predecessor to this contract was a `HEIGHT_FRAC = 0.42` in a compose script: a size
chosen by eye, per placement, with nothing recording what the object was supposed to *be*.

---

## A prop that touches is not a prop that is held

`tools/verify/prop_contact.py` measures the gap between a prop and the figure. It reports
two numbers, and the second one is the point:

- **minimum point-to-surface distance** — do these two surfaces meet anywhere
- **contact AREA** — how much of the prop is actually against the figure

A minimum of zero says two surfaces meet somewhere. One vertex meets somewhere. The asset
that prompted this tool had a minimum of **0.00072** and a contact patch of **97 points out
of 624,510** — it passed "touching" and was plainly not being gripped.

The floor is an **area**, not a count, because a count is a fraction of however many samples
the prop happened to get, and is therefore a property of tessellation rather than of
contact. The tool samples vertices *and* area-weighted surface points for that reason.

```bash
python tools/verify/prop_contact.py --glb posed.glb --prop shield \
    --tol 0.002 --min-area 0.0005 --json-out contact.json
```

Both thresholds are **flags rather than constants**, and both are set independently of the
result they judge. A gate whose threshold is buried in its source cannot be stated in a
report, and a threshold chosen after seeing the number it judges is not a threshold.

Defaults: `--tol 0.002` units, `--min-area 0.0005` units squared — about **16 cm squared**
on a 1.8 m figure.

---

## Base figures carry no props

Standing rule: a base figure is generated **arms to the side, holding nothing.** Props are
separate GLBs, stored at true size, attached afterwards.

The first reason written for this rule was wrong and the correction is kept in place beside
it in [`canon/BASE-FIGURE.md`](../../canon/BASE-FIGURE.md). The rule survived the correction because
it is right for a different reason than the one first given: a prop modelled into a figure
cannot be swapped, cannot be sized, and cannot be checked — all three of which the contracts
above exist to do.

---

## Clause 7 — five digits per hand

A six-fingered hand reached an accepted sheet **past four gates that could not see hands.**
The Director found it by looking.

Canon clause 7 exists because clause 2 caused it, and it is worth stating plainly: no metric
in this repo could separate a five-fingered hand from a six-fingered one, because every one
of them was measuring colour statistics, silhouette agreement or surface coverage. Hands are
now an acceptance item at the Director's zoom.

This is the same lesson the repo keeps re-learning in new clothes: **a measurable proxy is
not a conservative substitute for asking.**

---

## Local rigging, hero face/hands, and the 7 Charter Worlds lanes (v0.9.0–v0.11.1)

Releases `v0.9.0` through `v0.11.1` add local, `$0.00` cloud-spend rigging, seam-welded
mesh decimation, physical PBR packing, and 4-gate preflight across seven Charter Worlds
asset lanes (repaired and verified in `v0.11.1` on an RTX 5090 with Blender `5.3.1`,
`nvdiffrast` blocked, and an `8/8 PASS` blind `1024x1024` `1:1` visual audit):

- **`tools/blender_norm_decimate.py` (`v0.11.1`):** Normalizes scale to meters first,
  3D-welds split glTF UV seams (`1e-6 * bbox_diag`) before running Blender's UV/material-delimited
  `DECIMATE (COLLAPSE)`, clamps QEM quadric-singularity outlier vertices against the
  pre-decimation AABB, marks dihedral sharp edges, supports `--symmetrize-x` and UV2
  copy/pack, enforces a post-decimation 3D-welded open-edge ratio ANDON gate (`R_open`),
  and stamps `"blender_norm_decimate"` in `asset.extras.facet_stages` (dropping open-edge
  ratios from `0.15-0.29` in `v0.11.0`'s unwelded `open3d` QEM path to `0.000103` on
  `lane7`, `0.000417` on `lane8a`, and `0.005593` on `lane9`).
- **`tools/unirig_local.py` (local MIT `VAST-AI/UniRig`):** Runs in `unirig-env` with a
  Windows `bpy`-first DLL guard, `flash_attention_2 -> sdpa`, and a scoped checkpoint
  allowlist. Rigged armored Drell (`34`/`28`/`34` joints), textured `A1` (`28` joints),
  quadruped dragon (`27` joints), repaired zero-stalactite arachnid (`23` joints, `8/8`
  legs), and dark-fantasy frontier watch captain (`52` joints with all `30` phalanges).
- **`tools/rig_anatomy.py`:** Detects and renames skeletons across seven archetypes —
  biped, quadruped, winged quadruped, `arachnid`, `serpentine`, `multi_arm`, and
  `tentacled` — recursively expanding midline spine/abdomen hubs (`8/8`
  `leg_<0..3>_<l|r>` chains in `v0.11.1`) without modifying GLB `BIN` bytes.
- **`tools/pose_rig.py` (`--dqs --clavicle-split 0.25 --knn-smooth 2`):** Dual-quaternion
  skinning with a `25%/75%` clavicle split and 3D welded-position Gaussian kNN weight
  smoothing cut `>4x` stretched spike edges by `84.5%` (`1,888 -> 292`) and `p99.9`
  stretch from `6.499x` to `3.272x` on the `-110 deg` `drell_wide` benchmark.
- **`tools/mesh_clean.py`:** Prunes detached debris, slivers, and ventral floor-curtain
  stalactites (`--prune-floor-curtains`, `--max-debris-area-frac`) while compacting custom
  `_` attributes and morph-target `targets[*]` accessors in vertex lockstep (`n_stalks = 0`
  on `lane10` and `lane11`).
- **`tools/prop_mount.py`:** Attaches `prop_scale.py`-calibrated props into hand sockets
  (measured `1,150 mm` longsword `min=0.00000`, `87.3 cm^2` contact; `340 mm` lantern
  `0.0004 mm` contact).
- **`tools/hand_face_rig.py` & `tools/hero_face_detail.py` (`v0.11.1`):** Checks all `30`
  phalanges (`finger_{l,r}_{thumb..pinky}_{0..2}`), appends `jaw` and `socket_eye_{l,r}`,
  synthesizes `6` localized morph targets (`blink_l`, `blink_r`, `jaw_open`, `smile`,
  `frown`, `brow_up`), and splits front-visible head triangles into a dedicated `1024x1024`
  `hero_head_detail` primitive (`JOINTS_0`, `WEIGHTS_0`, and all `6` morph targets
  preserved) with palpebral eyelid-clipped irises/pupils/catchlights, directional beard
  hair-strand normals, and V-neck throat AO.
- **`tools/kit_prepare.py` & `tools/_blender_lod.py`:** Prepares `architecture_kit`,
  `environment_prop`, and `foliage` assets with ground pivots, `0.5 m` grid snap, UV2
  lightmap non-overlap checks, `_COL` collision hulls, custom `SCALAR` `FLOAT`
  `_WIND_WEIGHT` foliage wind attributes (`0` `COLOR_0` tint bleed), and seam-welded
  Blender `LOD0/1/2` decimation chains with live vertex-AABB drift guards (`0.000148` on
  `lane7`, `0.00504` on `lane8b`).
- **`tools/ship_rig.py` (`v0.11.1`):** Aligns bare hull meshes to a declared waterline,
  optionally trims overhanging sternpost artifacts and fits a curved dark-oak stern
  rudder/tiller (`--trim-stern-overhang`), stamps `6` `socket_*` flags, builds hull-matched
  weathered oak mast/yardarm with iron ferrules, wooden parrel beads, gunwale
  chainplates/deadeyes, 3-strand laid tarred-hemp stays, an asymmetrical `23 deg` canted
  dipping-lug sail (`_CLOTH_PIN`, `0` `COLOR_0`), and walkable compound `_COL` hulls.
- **`tools/pbr_material_pack.py` (`v0.11.1`):** Sanitizes embedded `TRELLIS.2` PBR textures
  by `--surface-class {dielectric,metal,mixed}` (clamping dielectric stone/wood/cloth/chitin
  metallic to `0.0`, lifting double-walled cavity AO to `[0.25, 1.0]`, and enforcing a
  physical `F0 >= 0.22` reflectance floor on oiled forged steel), embeds `4096x4096` ORM +
  Sobel normal textures, and adds transmissive glass primitives (`95,450` enclosed brass
  burner vertices on `lane12a`).
- **`tools/charter_preflight.py` & `tools/verify/lookdev_sheet.py` (`v0.11.1`):** Enforces
  the 2-axis archetype + modifier contract plus hard Gates 1–4 (`R_open` & `R_micro`
  boundary-loop topology, `N_stalks` & ventral shadow-curtain rejection, `COLOR_0` refusal
  in favor of `_WIND_WEIGHT`/`_CLOTH_PIN`, and area-weighted triangle-UV `--surface-class`
  PBR + `--require-stage` provenance), and renders `3x2` neutral-HDRI PBR lookdev sheets
  alongside native `1024x1024` `--closeup-out` `1:1` inspection panels.

### Added in v0.12.0–v0.12.1

See [docs/tools.md](../tools.md) for the full inventory and task-routing table (including
`tools/wing_rig_append.py`). Additions cross-linked to this stage:

- **`tools/character_backends.py`:** Pure-stdlib registry, taint guard, and clean-config
  emitter for cleared character 3D backends (`pixal3d`, `pixal3d_mv`, and siblings);
  refuses disallowed entries via `SystemExit("ANDON: ...")`.
- **`tools/reconstruct_mesh.py`:** Seed-explicit image-to-3D wrapper over `TRELLIS.2`
  with parameter sidecars and a signature introspection gate.
- **`tools/pbr_calibrate.py`:** Dielectric roughness calibrator for glTF 2.0
  `metallicRoughnessTexture` maps (`auto_character`, `skin_hair_matte`, `leather_armor`,
  `metal_preserve`).
- **`tools/albedo_delight.py`:** Frequency-separated linear-light albedo delighting for
  GLB `baseColor` textures; rewrites only targeted image bufferViews so geometry, skins,
  morph targets, and UVs stay byte-identical.
- **`tools/rigid_armor_weights.py`:** Locks `JOINTS_0` / `WEIGHTS_0` across connected
  metallic islands sampled from `metallicRoughnessTexture` or `metallicFactor` so rigid
  armor plates do not stretch under pose deformation.
- **`tools/cumesh_preflight.py`:** Pure-stdlib static preflight auditor checking CuMesh
  source checkouts or `remeshing.py` for the five Blackwell `sm_120` / MSVC safety fixes
  (`PR_39`–`PR_46`).
- **`tools/pipeline_stack_audit.py`:** Pure-stdlib auditor for Living Pipeline Stack
  JSON manifests enforcing commercial-clean SPDX allowlists, GPL subprocess isolation,
  40-char commit pins, 64-char SHA-256 digests, and `re_audit_due` staleness (exits `4`
  with `ANDON:` on refusal).
- **`tools/charter_preflight.py --check-rig-deformation`:** Rig-deformation preflight
  check complementing Gates 1–4.

---

## What this stage does NOT claim

- **No textured posed hero holding a mounted prop has closed a Director zoom ruling.**
  `tools/prop_mount.py` mounted a calibrated `1,150 mm` longsword (`min=0.00000`,
  `87.3 cm^2`) and `340 mm` lantern (`0.0004 mm` contact), and `v0.11.1` produced a
  `rigid_socket` oiled-steel barbute helmet (`metallic_median: 0.847`,
  `cavity_intrusion: 0.0`), a transmissive lantern (`95,450` interior vertices), and a
  `1024x1024`-head `52`-joint dark-fantasy frontier watch captain; Director acceptance on a
  textured posed hero holding a mounted prop in Blender remains the next bar.
- **The cloud auto-rigger discriminator remains open.** Four causes are eliminated on
  the cloud rigger (`canon/BASE-FIGURE.md`); local MIT `VAST-AI/UniRig` bypassed that
  block on armored Drell, `A1`, dragon, arachnid, and frontier watch captain.
- **Closed in `v0.11.1` (previously deferred at `v0.11.0`):** TRELLIS.2 ventral stalactite
  curtains under arachnid limbs (`n_stalks = 0` via hairless/shadowless chitin source plate
  + `mesh_clean.py --prune-floor-curtains`, with `rig_anatomy.py` recursive midline-hub
  expansion yielding `8/8` `leg_<0..3>_<l|r>` chains), unwelded `open3d` QEM Swiss-cheese
  tearing (`R_open` dropped from `0.15-0.29` to `0.000103-0.005593` via
  `blender_norm_decimate.py`), `COLOR_0` tint bleed (`_WIND_WEIGHT` and `_CLOTH_PIN`),
  metallic stone/wood/chitin hallucinations (`--surface-class dielectric`), and `220x150`
  baked blank-sclera hero eyes (`hero_face_detail.py` `1024x1024` head primitive).
  `--require-same-shape` remains strict by design when UV/normal seam splits alter vertex
  count.
