"""Blender DECIMATE (COLLAPSE) LOD1/LOD2 generator with monotonic & AABB gates.

Zero top-level bpy imports so hermetic checks run without Blender.

Usage inside Blender 5.2+:
  blender --background --python tools/_blender_lod.py -- \
    --glb input.glb --out-lod1 lod1.glb --out-lod2 lod2.glb \
    [--ratio-lod1 0.45] [--ratio-lod2 0.20] [--json-out receipt.json]

Pure ASCII; no bare assert statements for runtime gates.
"""

import argparse
import json
import os
import sys
from pathlib import Path

LOD1_MAX_RATIO = 0.50
LOD2_MAX_RATIO = 0.25
MAX_AABB_DRIFT_FRAC = 0.02


def check_lod_contract(lod0_tris, lod1_tris, lod2_tris, lod0_bounds, lod_bounds, label):
    """Enforce monotonic triangle budget and shared AABB alignment."""
    if lod0_tris <= 0:
        raise SystemExit("ANDON: LOD0 has zero triangles")
    lo0, hi0 = lod0_bounds
    ext0 = [hi0[i] - lo0[i] for i in range(3)]
    max_ext = max(ext0)
    if max_ext <= 0.0:
        raise SystemExit("ANDON: LOD0 has zero bounding box extent")

    if label == "LOD1":
        if lod1_tris > LOD1_MAX_RATIO * lod0_tris:
            raise SystemExit(
                "ANDON: LOD1 triangle count %d exceeds %.2f * LOD0 (%d)"
                % (lod1_tris, LOD1_MAX_RATIO, lod0_tris)
            )
    elif label == "LOD2":
        if lod2_tris > LOD2_MAX_RATIO * lod0_tris:
            raise SystemExit(
                "ANDON: LOD2 triangle count %d exceeds %.2f * LOD0 (%d)"
                % (lod2_tris, LOD2_MAX_RATIO, lod0_tris)
            )
        if lod2_tris >= lod1_tris:
            raise SystemExit(
                "ANDON: LOD2 triangle count %d is not strictly below LOD1 (%d)"
                % (lod2_tris, lod1_tris)
            )

    lo_c, hi_c = lod_bounds
    drift = max(
        max(abs(lo_c[i] - lo0[i]), abs(hi_c[i] - hi0[i])) for i in range(3)
    )
    drift_frac = drift / max_ext
    if drift_frac > MAX_AABB_DRIFT_FRAC:
        raise SystemExit(
            "ANDON: %s AABB drift %.4f exceeds %.4f tolerance"
            % (label, drift_frac, MAX_AABB_DRIFT_FRAC)
        )
    return round(drift_frac, 6)


def _generate_lods_blender(args):
    import bpy
    from mathutils import Vector

    def load_clean(glb_path):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=glb_path)
        for obj in list(bpy.context.scene.objects):
            if obj.name.startswith("Icosphere") or obj.name.startswith("glTF_not_exported"):
                bpy.data.objects.remove(obj, do_unlink=True)
        return [o for o in bpy.context.scene.objects if o.type == "MESH"]

    def measure(meshes):
        deps = bpy.context.evaluated_depsgraph_get()
        total_tris = 0
        lo = Vector((1e9, 1e9, 1e9))
        hi = Vector((-1e9, -1e9, -1e9))
        for obj in meshes:
            ev = obj.evaluated_get(deps)
            mesh = ev.to_mesh()
            mesh.calc_loop_triangles()
            total_tris += len(mesh.loop_triangles)
            ev.to_mesh_clear()
            for corner in obj.bound_box:
                wc = obj.matrix_world @ Vector(corner)
                lo.x = min(lo.x, wc.x)
                lo.y = min(lo.y, wc.y)
                lo.z = min(lo.z, wc.z)
                hi.x = max(hi.x, wc.x)
                hi.y = max(hi.y, wc.y)
                hi.z = max(hi.z, wc.z)
        return total_tris, ([lo.x, lo.y, lo.z], [hi.x, hi.y, hi.z])

    def decimate_and_export(ratio, out_path):
        meshes = load_clean(args.glb)
        if not meshes:
            raise SystemExit("ANDON: no mesh objects found in %s" % args.glb)
        for obj in meshes:
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            mod = obj.modifiers.new(name="LODDecimate", type="DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = float(ratio)
            if hasattr(mod, "use_collapse_triangulate"):
                mod.use_collapse_triangulate = True
            if hasattr(mod, "delimit"):
                mod.delimit = {"UV", "MATERIAL"}
            bpy.ops.object.modifier_apply(modifier=mod.name)
        tris, bounds = measure(meshes)
        Path(out_path).resolve().parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in meshes:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.export_scene.gltf(
            filepath=str(Path(out_path).resolve()),
            export_format="GLB",
            use_selection=True,
            export_animations=False,
        )
        return tris, bounds

    lod0_meshes = load_clean(args.glb)
    if not lod0_meshes:
        raise SystemExit("ANDON: no mesh objects found in %s" % args.glb)
    lod0_tris, lod0_bounds = measure(lod0_meshes)

    lod1_tris, lod1_bounds = decimate_and_export(args.ratio_lod1, args.out_lod1)
    lod1_drift = check_lod_contract(lod0_tris, lod1_tris, 0, lod0_bounds, lod1_bounds, "LOD1")

    lod2_tris, lod2_bounds = decimate_and_export(args.ratio_lod2, args.out_lod2)
    lod2_drift = check_lod_contract(lod0_tris, lod1_tris, lod2_tris, lod0_bounds, lod2_bounds, "LOD2")

    receipt = {
        "glb": str(args.glb),
        "lod0_tris": lod0_tris,
        "lod1_tris": lod1_tris,
        "lod2_tris": lod2_tris,
        "lod1_ratio_actual": round(float(lod1_tris) / float(lod0_tris), 6),
        "lod2_ratio_actual": round(float(lod2_tris) / float(lod0_tris), 6),
        "lod1_aabb_drift": lod1_drift,
        "lod2_aabb_drift": lod2_drift,
        "out_lod1": str(args.out_lod1),
        "out_lod2": str(args.out_lod2),
    }
    if args.json_out:
        Path(args.json_out).resolve().parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(
        "BLENDER LOD OK: LOD0=%d LOD1=%d (%.3f) LOD2=%d (%.3f) drift=(%.5f, %.5f)"
        % (
            lod0_tris,
            lod1_tris,
            receipt["lod1_ratio_actual"],
            lod2_tris,
            receipt["lod2_ratio_actual"],
            lod1_drift,
            lod2_drift,
        )
    )


def build_argparser():
    ap = argparse.ArgumentParser(description="Generate LOD1/LOD2 GLBs via Blender DECIMATE.")
    ap.add_argument("--glb", required=True)
    ap.add_argument("--out-lod1", required=True)
    ap.add_argument("--out-lod2", required=True)
    ap.add_argument("--ratio-lod1", type=float, default=0.45)
    ap.add_argument("--ratio-lod2", type=float, default=0.20)
    ap.add_argument("--json-out", default=None)
    return ap


def main(argv=None):
    raw = list(sys.argv if argv is None else argv)
    if argv is None:
        raw = raw[raw.index("--") + 1 :] if "--" in raw else raw[1:]
    args = build_argparser().parse_args(raw)
    if not os.path.isfile(args.glb):
        raise SystemExit("ANDON: missing --glb file at %s" % args.glb)
    if not (0.01 < args.ratio_lod1 <= LOD1_MAX_RATIO):
        raise SystemExit("ANDON: --ratio-lod1 %.3f outside (0.01, %.2f]" % (args.ratio_lod1, LOD1_MAX_RATIO))
    if not (0.01 < args.ratio_lod2 <= LOD2_MAX_RATIO) or args.ratio_lod2 >= args.ratio_lod1:
        raise SystemExit(
            "ANDON: --ratio-lod2 %.3f must be in (0.01, %.2f] and < --ratio-lod1 %.3f"
            % (args.ratio_lod2, LOD2_MAX_RATIO, args.ratio_lod1)
        )
    _generate_lods_blender(args)


if __name__ == "__main__":
    main()
