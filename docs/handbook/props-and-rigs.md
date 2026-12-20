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

## Local rigging, hero face/hands, and the 7 Charter Worlds lanes (v0.9.0–v0.11.0)

Releases `v0.9.0` through `v0.11.0` add local, `$0.00` cloud-spend rigging, mesh
preparation, PBR packing, and 2-axis preflight across seven Charter Worlds asset lanes
(exercised in Gate B7 on an RTX 5090 with Blender `5.2.6 LTS` and `nvdiffrast` blocked):

- **`tools/unirig_local.py` (local MIT `VAST-AI/UniRig`):** Runs in `unirig-env` with a
  Windows `bpy`-first DLL guard, `flash_attention_2 -> sdpa`, and a scoped checkpoint
  allowlist. Rigged armored Drell (`34`/`28`/`34` joints), textured `A1` (`28` joints),
  quadruped dragon (`27` joints), exotic arachnid (`39` joints), and hero captain
  (`52` joints with all `30` phalanges).
- **`tools/rig_anatomy.py`:** Detects and renames skeletons across seven archetypes —
  biped, quadruped, winged quadruped, `arachnid`, `serpentine`, `multi_arm`, and
  `tentacled` — without modifying GLB `BIN` bytes.
- **`tools/pose_rig.py` (`--dqs --clavicle-split 0.25 --knn-smooth 2`):** Dual-quaternion
  skinning with a `25%/75%` clavicle split and 3D welded-position Gaussian kNN weight
  smoothing cut `>4x` stretched spike edges by `84.5%` (`1,888 -> 292`) and `p99.9`
  stretch from `6.499x` to `3.272x` on the `-110 deg` `drell_wide` benchmark.
- **`tools/mesh_clean.py`:** Prunes detached debris, slivers, and vertical stalactite
  needles under explicit fraction bounds (refusing loudly when a mesh exceeds defaults).
- **`tools/prop_mount.py`:** Attaches `prop_scale.py`-calibrated props into hand sockets
  (measured `1,150 mm` longsword `min=0.00000`, `87.3 cm^2` contact; `340 mm` lantern
  `0.0004 mm` contact).
- **`tools/hand_face_rig.py`:** Checks all `30` phalanges (`finger_{l,r}_{thumb..pinky}_{0..2}`),
  appends `jaw`, `socket_eye_l`, and `socket_eye_r`, and synthesizes `6` localized morph
  targets (`blink_l`, `blink_r`, `jaw_open`, `smile`, `frown`, `brow_up`). Opt-in
  `--repair-distal-tip-weights` transfers the outermost vertices of a middle phalange to
  an unweighted leaf tip (recovering `151` vertices on `finger_l_ring_2` in Gate B7 to
  reach `30/30` weighted) while keeping default gates strict.
- **`tools/kit_prepare.py` & `tools/verify/_blender_lod.py`:** Prepares
  `architecture_kit`, `environment_prop`, and `foliage` assets with ground pivots,
  `0.5 m` grid snap, UV2 lightmap non-overlap checks, `_COL` collision hulls, `COLOR_0`
  wind weights, and Blender `LOD0/1/2` decimation chains.
- **`tools/ship_rig.py`:** Aligns bare hull meshes to a declared waterline, stamps `6`
  `socket_*` flags (`buoyancy_pivot`, `mast_step_0`, `helm`, `lantern_bow`, `cargo_0`,
  `rider_0`), generates analytic mast/yardarm/catenary ropes/billowing sail with
  `TEXCOORD_0`, and builds `5` `_COL` hulls.
- **`tools/pbr_material_pack.py`:** Embeds real `4096x4096` ORM + Sobel normal textures
  and optional transmissive glass primitives (`quad`/`cylinder` with `[0,1]`
  `TEXCOORD_0`), checked for interior enclosed vertices (`95,450` on the full-res
  Gate B7 lantern) and non-constant ORM variance.
- **`tools/charter_preflight.py` & `tools/verify/lookdev_sheet.py`:** Enforces a 2-axis
  archetype + modifier contract with `--require-uv` (8/8 Gate B7 GLBs passed) and
  renders `3x2` neutral-HDRI PBR lookdev sheets while hiding `*_COL` collision hulls.

---

## What this stage does NOT claim

- **No textured posed hero holding a mounted prop has closed a Director zoom ruling.**
  `tools/prop_mount.py` mounted a calibrated `1,150 mm` longsword (`min=0.00000`,
  `87.3 cm^2`) and `340 mm` lantern (`0.0004 mm` contact), and Gate B7 produced a
  `rigid_socket` barbute helmet (`cavity_intrusion: 0.0`) plus a transmissive lantern;
  Director acceptance on a textured posed hero remains the next bar.
- **The cloud auto-rigger discriminator remains open.** Four causes are eliminated on
  the cloud rigger (`canon/BASE-FIGURE.md`); local MIT `VAST-AI/UniRig` bypassed that
  block on armored Drell, `A1`, dragon, arachnid, and hero captain.
- **Deferred to `v0.11.1`:** TRELLIS.2 vertical stalactite curtains under thin splayed
  arachnid limbs (`mesh_clean.py` pruned `421` needles / `474,892` faces, leaving ~15%
  floor spikes; a relaxed `50`-joint re-rig grouped `27` joints under the spine hub, so
  Gate B7 kept the `39`-joint / `12`-chain rig), strict `--require-same-shape` vertex
  equality rejections on ~0.1-1.0% UV/normal seam splits, and UV-delimited decimation
  micro-seams on dense kits/props (full-res `--target-tris 0` avoids them on
  `lane12a`/`lane12b`).
