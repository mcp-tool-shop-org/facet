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
import math
import os
import sys
from pathlib import Path

LOD1_MAX_RATIO = 0.50
LOD2_MAX_RATIO = 0.25
MAX_AABB_DRIFT_FRAC = 0.02


def check_lod_contract(
    lod0_tris,
    lod1_tris,
    lod2_tris,
    lod0_bounds,
    lod_bounds,
    label,
    border_lock_tol_m=None,
):
    """Enforce monotonic triangle budget, shared AABB alignment, and optional meter border lock."""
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
    if border_lock_tol_m is not None and drift > float(border_lock_tol_m):
        raise SystemExit(
            "ANDON: %s outer-border meter drift %.6f m exceeds %.6f m tolerance"
            % (label, drift, float(border_lock_tol_m))
        )
    return round(drift_frac, 6)


def _is_col_object(obj):
    name = str(obj.name or "")
    return (
        name.endswith("_COL")
        or "_COL_" in name
        or "_COL." in name
        or bool(obj.get("collision_hull", False))
        or bool(obj.get("is_collider", False))
    )


def _generate_lods_blender(args):
    import bmesh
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
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        total_tris = 0
        lo = Vector((1e9, 1e9, 1e9))
        hi = Vector((-1e9, -1e9, -1e9))
        render_meshes = [o for o in meshes if not _is_col_object(o)]
        target_meshes = render_meshes if render_meshes else meshes
        for obj in target_meshes:
            ev = obj.evaluated_get(deps)
            mesh = ev.to_mesh()
            mesh.calc_loop_triangles()
            total_tris += len(mesh.loop_triangles)
            if len(mesh.vertices) > 0:
                mw = obj.matrix_world
                for v in mesh.vertices:
                    wc = mw @ v.co
                    if wc.x < lo.x:
                        lo.x = wc.x
                    if wc.y < lo.y:
                        lo.y = wc.y
                    if wc.z < lo.z:
                        lo.z = wc.z
                    if wc.x > hi.x:
                        hi.x = wc.x
                    if wc.y > hi.y:
                        hi.y = wc.y
                    if wc.z > hi.z:
                        hi.z = wc.z
            else:
                for corner in obj.bound_box:
                    wc = obj.matrix_world @ Vector(corner)
                    lo.x = min(lo.x, wc.x)
                    lo.y = min(lo.y, wc.y)
                    lo.z = min(lo.z, wc.z)
                    hi.x = max(hi.x, wc.x)
                    hi.y = max(hi.y, wc.y)
                    hi.z = max(hi.z, wc.z)
            ev.to_mesh_clear()
        return total_tris, ([lo.x, lo.y, lo.z], [hi.x, hi.y, hi.z])

    def weld_mesh_seams(obj, weld_dist, sharp_deg=45.0, split_nonmanifold=False):
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
        if split_nonmanifold:
            t_junc = [e for e in bm.edges if len(e.link_faces) > 2]
            if t_junc:
                bmesh.ops.split_edges(bm, edges=t_junc)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bm.normal_update()
        sharp_rad = math.radians(sharp_deg)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            lf = e.link_faces
            if len(lf) == 1:
                e.smooth = False
            elif len(lf) == 2 and lf[0].normal.length > 1e-8 and lf[1].normal.length > 1e-8:
                e.smooth = lf[0].normal.angle(lf[1].normal, 0.0) <= sharp_rad
            else:
                e.smooth = True
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.validate(clean_customdata=False)
        obj.data.update()

    def decimate_and_export(ratio, max_ratio, out_path):
        meshes = load_clean(args.glb)
        if not meshes:
            raise SystemExit("ANDON: no mesh objects found in %s" % args.glb)
        _t0, (lo_l, hi_l) = measure(meshes)
        diag = math.sqrt(sum((hi_l[i] - lo_l[i]) ** 2 for i in range(3)))
        weld_dist = max(1e-7, 1e-6 * max(diag, 1e-4))
        render_meshes = [o for o in meshes if not _is_col_object(o)]
        target_meshes = render_meshes if render_meshes else meshes

        is_foliage_ds = any(
            bool(m and getattr(m, "use_backface_culling", True) is False)
            for o in target_meshes
            for m in o.data.materials
        )
        for obj in target_meshes:
            weld_mesh_seams(obj, weld_dist, split_nonmanifold=is_foliage_ds)

        def _pin_outer_border_vgroup(obj_t):
            if args.border_lock_tol_m is None:
                return None
            vg_name = "_FACET_SEAM_BORDER"
            old_vg = obj_t.vertex_groups.get(vg_name)
            if old_vg is not None:
                obj_t.vertex_groups.remove(old_vg)
            tol_b = max(1e-5, float(args.border_lock_tol_m))
            mw_t = obj_t.matrix_world
            border_ids = []
            for v in obj_t.data.vertices:
                wc = mw_t @ v.co
                planes_hit = (
                    (1 if (abs(wc.x - lo_l[0]) <= tol_b or abs(wc.x - hi_l[0]) <= tol_b) else 0)
                    + (1 if (abs(wc.y - lo_l[1]) <= tol_b or abs(wc.y - hi_l[1]) <= tol_b) else 0)
                    + (1 if (abs(wc.z - lo_l[2]) <= tol_b or abs(wc.z - hi_l[2]) <= tol_b) else 0)
                )
                # Pin the 8 outer AABB corner vertices (planes_hit >= 3) so outer bounds never
                # shrink while subdivided edge/face vertices remain free to reach LOD2 (<= 25%).
                if planes_hit >= 3:
                    border_ids.append(v.index)
            if not border_ids or len(border_ids) >= len(obj_t.data.vertices):
                return None
            vg = obj_t.vertex_groups.new(name=vg_name)
            vg.add(border_ids, 1.0, "REPLACE")
            return vg_name

        def _clear_outer_border_vgroup(obj_t):
            vg = obj_t.vertex_groups.get("_FACET_SEAM_BORDER")
            if vg is not None:
                obj_t.vertex_groups.remove(vg)

        snapshots = [o.data.copy() for o in target_meshes]
        for obj in target_meshes:
            vg_name = _pin_outer_border_vgroup(obj)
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
            if vg_name is not None:
                mod.vertex_group = vg_name
                mod.invert_vertex_group = True
            bpy.ops.object.modifier_apply(modifier=mod.name)
            _clear_outer_border_vgroup(obj)

        tris_try1, _b1 = measure(meshes)
        if _t0 > 0 and tris_try1 > max_ratio * _t0:
            adj_ratio = max(0.01, float(ratio) * ((0.90 * max_ratio * float(_t0)) / float(tris_try1)))
            for obj, snap in zip(target_meshes, snapshots):
                old_data = obj.data
                obj.data = snap.copy()
                bpy.data.meshes.remove(old_data)
                vg_name = _pin_outer_border_vgroup(obj)
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                bpy.context.view_layer.objects.active = obj
                mod = obj.modifiers.new(name="LODDecimateFallback", type="DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.ratio = float(adj_ratio)
                if hasattr(mod, "use_collapse_triangulate"):
                    mod.use_collapse_triangulate = True
                if hasattr(mod, "delimit"):
                    mod.delimit = {"MATERIAL"}
                if vg_name is not None:
                    mod.vertex_group = vg_name
                    mod.invert_vertex_group = True
                bpy.ops.object.modifier_apply(modifier=mod.name)
                _clear_outer_border_vgroup(obj)
        for snap in snapshots:
            bpy.data.meshes.remove(snap)

        # If Blender's single-pass collapse queue plateaued slightly above max_ratio * _t0,
        # apply one incremental welded collapse pass to reach the target budget cleanly.
        tris_cur, _b2 = measure(meshes)
        if _t0 > 0 and tris_cur > max_ratio * _t0:
            step2_ratio = max(0.05, min(0.92, (0.88 * max_ratio * float(_t0)) / float(tris_cur)))
            for obj in target_meshes:
                weld_mesh_seams(obj, weld_dist, split_nonmanifold=is_foliage_ds)
                vg_name = _pin_outer_border_vgroup(obj)
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                bpy.context.view_layer.objects.active = obj
                mod2 = obj.modifiers.new(name="LODDecimateStep2", type="DECIMATE")
                mod2.decimate_type = "COLLAPSE"
                mod2.ratio = float(step2_ratio)
                if hasattr(mod2, "use_collapse_triangulate"):
                    mod2.use_collapse_triangulate = True
                if hasattr(mod2, "delimit"):
                    mod2.delimit = {"MATERIAL"}
                if vg_name is not None:
                    mod2.vertex_group = vg_name
                    mod2.invert_vertex_group = True
                bpy.ops.object.modifier_apply(modifier=mod2.name)
                _clear_outer_border_vgroup(obj)

        # Foliage / multi-cluster plateau fallback: if thousands of minimal 4-face leaf clusters
        # still exceed max_ratio * _t0 after 2 collapse passes, thin the smallest interior micro-islands
        # while locking AABB-extremum islands so trunk, crown silhouette, and AABB stay intact.
        tris_post2, (lo_p2, hi_p2) = measure(meshes)
        if _t0 > 0 and tris_post2 > max_ratio * _t0:
            budget_tris = int(0.92 * max_ratio * float(_t0))
            need_drop = tris_post2 - budget_tris
            for obj in target_meshes:
                if need_drop <= 0:
                    break
                bm = bmesh.new()
                bm.from_mesh(obj.data)
                bmesh.ops.triangulate(bm, faces=bm.faces)
                bm.faces.ensure_lookup_table()
                bm_lo = Vector((1e9, 1e9, 1e9))
                bm_hi = Vector((-1e9, -1e9, -1e9))
                mw = obj.matrix_world
                for v in bm.verts:
                    wc_raw = mw @ v.co
                    wc = Vector((
                        min(max(wc_raw.x, lo_l[0]), hi_l[0]),
                        min(max(wc_raw.y, lo_l[1]), hi_l[1]),
                        min(max(wc_raw.z, lo_l[2]), hi_l[2]),
                    ))
                    if wc.x < bm_lo.x:
                        bm_lo.x = wc.x
                    if wc.y < bm_lo.y:
                        bm_lo.y = wc.y
                    if wc.z < bm_lo.z:
                        bm_lo.z = wc.z
                    if wc.x > bm_hi.x:
                        bm_hi.x = wc.x
                    if wc.y > bm_hi.y:
                        bm_hi.y = wc.y
                    if wc.z > bm_hi.z:
                        bm_hi.z = wc.z
                visited = set()
                comps = []
                eps_ext = 2e-3 * max(diag, 1e-4)
                for f in bm.faces:
                    if f.index in visited:
                        continue
                    stack = [f]
                    visited.add(f.index)
                    c_faces = []
                    c_area = 0.0
                    touches_aabb = False
                    while stack:
                        cf = stack.pop()
                        c_faces.append(cf)
                        c_area += cf.calc_area()
                        if not touches_aabb:
                            for v in cf.verts:
                                wc = mw @ v.co
                                if (
                                    abs(wc.x - bm_lo.x) <= eps_ext
                                    or abs(wc.x - bm_hi.x) <= eps_ext
                                    or abs(wc.y - bm_lo.y) <= eps_ext
                                    or abs(wc.y - bm_hi.y) <= eps_ext
                                    or abs(wc.z - bm_lo.z) <= eps_ext
                                    or abs(wc.z - bm_hi.z) <= eps_ext
                                ):
                                    touches_aabb = True
                                    break
                        for e in cf.edges:
                            for nf in e.link_faces:
                                if nf.index not in visited:
                                    visited.add(nf.index)
                                    stack.append(nf)
                    comps.append((touches_aabb, c_area, c_faces))
                if len(comps) > 1:
                    # Sort non-extremum smallest islands first; never drop main trunk/canopy or AABB anchors.
                    comps.sort(key=lambda item: (1 if item[0] else 0, item[1]))
                    to_del = []
                    for touches_ext, _area, c_faces in comps[:-1]:
                        if touches_ext or need_drop <= 0:
                            continue
                        to_del.extend(c_faces)
                        need_drop -= len(c_faces)
                    if to_del:
                        bmesh.ops.delete(bm, geom=to_del, context="FACES")
                        loose_v = [v for v in bm.verts if len(v.link_faces) == 0]
                        if loose_v:
                            bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
                bm.to_mesh(obj.data)
                bm.free()
                obj.data.update()

        eps_qem = 0.005 * max(diag, 1e-4)
        if args.border_lock_tol_m is not None:
            eps_qem = min(eps_qem, 0.25 * float(args.border_lock_tol_m))

        def _in_lod0_aabb(wc):
            return (
                (lo_l[0] - eps_qem) <= wc.x <= (hi_l[0] + eps_qem)
                and (lo_l[1] - eps_qem) <= wc.y <= (hi_l[1] + eps_qem)
                and (lo_l[2] - eps_qem) <= wc.z <= (hi_l[2] + eps_qem)
            )

        sharp_rad = math.radians(45.0)
        snap_band = (
            max(0.005 * max(diag, 1e-4), 4.0 * float(args.border_lock_tol_m))
            if args.border_lock_tol_m is not None
            else 0.0
        )
        for obj in target_meshes:
            mw = obj.matrix_world
            mwi = mw.inverted_safe()
            bm = bmesh.new()
            bm.from_mesh(obj.data)
            qem_del_verts = []
            for v in bm.verts:
                wc = mw @ v.co
                if args.border_lock_tol_m is not None:
                    cx = lo_l[0] if abs(wc.x - lo_l[0]) <= snap_band else (hi_l[0] if abs(wc.x - hi_l[0]) <= snap_band else wc.x)
                    cy = lo_l[1] if abs(wc.y - lo_l[1]) <= snap_band else (hi_l[1] if abs(wc.y - hi_l[1]) <= snap_band else wc.y)
                    cz = lo_l[2] if abs(wc.z - lo_l[2]) <= snap_band else (hi_l[2] if abs(wc.z - hi_l[2]) <= snap_band else wc.z)
                    if cx != wc.x or cy != wc.y or cz != wc.z:
                        wc = Vector((cx, cy, cz))
                        v.co = mwi @ wc
                if not _in_lod0_aabb(wc):
                    if len(v.link_faces) <= 2:
                        qem_del_verts.append(v)
                    else:
                        nb_in = [
                            ov.co
                            for e in v.link_edges
                            for ov in e.verts
                            if ov is not v and _in_lod0_aabb(mw @ ov.co)
                        ]
                        if nb_in:
                            acc = Vector((0.0, 0.0, 0.0))
                            for c in nb_in:
                                acc += c
                            v.co = acc / float(len(nb_in))
                        else:
                            clamped = Vector((
                                min(max(wc.x, lo_l[0]), hi_l[0]),
                                min(max(wc.y, lo_l[1]), hi_l[1]),
                                min(max(wc.z, lo_l[2]), hi_l[2]),
                            ))
                            v.co = mwi @ clamped
            if qem_del_verts:
                bmesh.ops.delete(bm, geom=qem_del_verts, context="VERTS")
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
            if is_foliage_ds:
                t_junc2 = [e for e in bm.edges if len(e.link_faces) > 2]
                if t_junc2:
                    bmesh.ops.split_edges(bm, edges=t_junc2)
            bnd_edges = [e for e in bm.edges if e.is_boundary]
            if bnd_edges and len(bnd_edges) <= 500:
                bmesh.ops.holes_fill(bm, edges=bnd_edges, sides=6)
            bmesh.ops.triangulate(bm, faces=bm.faces)
            bm.normal_update()
            for f in bm.faces:
                f.smooth = True
            for e in bm.edges:
                lf = e.link_faces
                if len(lf) == 1:
                    e.smooth = False
                elif len(lf) == 2 and lf[0].normal.length > 1e-8 and lf[1].normal.length > 1e-8:
                    e.smooth = lf[0].normal.angle(lf[1].normal, 0.0) <= sharp_rad
                else:
                    e.smooth = True
            bm.to_mesh(obj.data)
            bm.free()
            obj.data.update()

        tris, bounds = measure(meshes)
        Path(out_path).resolve().parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in meshes:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        export_kwargs = {
            "filepath": str(Path(out_path).resolve()),
            "export_format": "GLB",
            "use_selection": True,
            "export_animations": False,
        }
        gltf_props = bpy.ops.export_scene.gltf.get_rna_type().properties
        if "export_attributes" in gltf_props:
            export_kwargs["export_attributes"] = True
        if "export_tangents" in gltf_props and any(
            len(o.data.uv_layers) > 0 and all(len(p.vertices) <= 4 for p in o.data.polygons) for o in meshes
        ):
            export_kwargs["export_tangents"] = True
        bpy.ops.export_scene.gltf(**export_kwargs)
        return tris, bounds

    lod0_meshes = load_clean(args.glb)
    if not lod0_meshes:
        raise SystemExit("ANDON: no mesh objects found in %s" % args.glb)
    lod0_tris, lod0_bounds = measure(lod0_meshes)

    lod1_tris, lod1_bounds = decimate_and_export(args.ratio_lod1, LOD1_MAX_RATIO, args.out_lod1)
    lod1_drift = check_lod_contract(
        lod0_tris,
        lod1_tris,
        0,
        lod0_bounds,
        lod1_bounds,
        "LOD1",
        border_lock_tol_m=args.border_lock_tol_m,
    )

    lod2_tris, lod2_bounds = decimate_and_export(args.ratio_lod2, LOD2_MAX_RATIO, args.out_lod2)
    lod2_drift = check_lod_contract(
        lod0_tris,
        lod1_tris,
        lod2_tris,
        lod0_bounds,
        lod2_bounds,
        "LOD2",
        border_lock_tol_m=args.border_lock_tol_m,
    )

    lo0, hi0 = lod0_bounds
    lod1_m_drift = max(
        max(abs(lod1_bounds[0][i] - lo0[i]), abs(lod1_bounds[1][i] - hi0[i])) for i in range(3)
    )
    lod2_m_drift = max(
        max(abs(lod2_bounds[0][i] - lo0[i]), abs(lod2_bounds[1][i] - hi0[i])) for i in range(3)
    )

    receipt = {
        "glb": str(args.glb),
        "lod0_tris": lod0_tris,
        "lod1_tris": lod1_tris,
        "lod2_tris": lod2_tris,
        "lod1_ratio_actual": round(float(lod1_tris) / float(lod0_tris), 6),
        "lod2_ratio_actual": round(float(lod2_tris) / float(lod0_tris), 6),
        "lod1_aabb_drift": lod1_drift,
        "lod2_aabb_drift": lod2_drift,
        "lod1_meter_drift_m": round(float(lod1_m_drift), 6),
        "lod2_meter_drift_m": round(float(lod2_m_drift), 6),
        "border_lock_tol_m": None if args.border_lock_tol_m is None else float(args.border_lock_tol_m),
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
    ap.add_argument(
        "--border-lock-tol-m",
        type=float,
        default=None,
        help="Optional outer-envelope border meter drift tolerance (e.g. 0.0005 for 0.5 mm).",
    )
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
    if args.border_lock_tol_m is not None and float(args.border_lock_tol_m) <= 0.0:
        raise SystemExit("ANDON: --border-lock-tol-m must be positive")
    _generate_lods_blender(args)


if __name__ == "__main__":
    main()
