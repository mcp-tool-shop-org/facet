"""Pose a Tripo/Mixamo rig by aligning named bones to stated world directions.

No guessed Euler axes. For each bone the script measures its CURRENT world direction
(tail - head), computes the rotation that takes it to a STATED target direction, and
applies that rotation in pose space. The axis convention of the incoming skeleton therefore
never has to be known or assumed - which is the whole reason the first four prop placements
failed, in a different guise.

  blender -b -P pose_rig.py -- --glb rigged.glb --out posed.glb [--report]
                              [--set mixamorig:LeftArm=0.35,-0.90,-0.25]
                              [--rotate mixamorig:LeftArm=0,0,1,45]
                              [--dqs] [--clavicle-split 0.35]
                              [--knn-smooth 2 --knn-k 24 --knn-sigma 0.010 --knn-radius 0.018]
                              [--keep-rig]
"""
import argparse
import math
import sys

import numpy as np


def _query_knn_numpy_brute(unique_pts, k_eff, r2):
    """Exact chunked brute-force kNN for small point sets or huge radii."""
    n = unique_pts.shape[0]
    dists = np.full((n, k_eff), np.inf, dtype=np.float64)
    idxs = np.zeros((n, k_eff), dtype=np.int64)
    chunk = 256
    for start in range(0, n, chunk):
        end = min(start + chunk, n)
        diff = unique_pts[start:end, None, :] - unique_pts[None, :, :]
        d2 = np.sum(diff * diff, axis=2)
        if k_eff < n:
            part = np.argpartition(d2, k_eff - 1, axis=1)[:, :k_eff]
            row_d2 = np.take_along_axis(d2, part, axis=1)
            order = np.argsort(row_d2, axis=1)
            top_idx = np.take_along_axis(part, order, axis=1)
            top_d2 = np.take_along_axis(row_d2, order, axis=1)
        else:
            order = np.argsort(d2, axis=1)
            top_idx = order[:, :k_eff]
            top_d2 = np.take_along_axis(d2, top_idx, axis=1)
        top_d = np.sqrt(np.maximum(top_d2, 0.0))
        dists[start:end] = np.where(top_d2 <= r2, top_d, np.inf)
        idxs[start:end] = top_idx
    return dists, idxs


def _query_knn_numpy(unique_pts, k, radius):
    """Pure-NumPy exact 3D cell-list kNN fallback when scipy.spatial.cKDTree is absent."""
    n = unique_pts.shape[0]
    if n == 0:
        return np.empty((0, 0), dtype=np.float64), np.empty((0, 0), dtype=np.int64)
    k_eff = max(1, min(int(k), n))
    rad = float(radius)
    r2 = rad * rad
    if n <= 512 or rad <= 1e-9:
        return _query_knn_numpy_brute(unique_pts, k_eff, r2)

    pmin = unique_pts.min(axis=0)
    coords = np.floor((unique_pts - pmin) / rad).astype(np.int64)
    stride = int(coords.max()) + 4
    if stride <= 4 or stride > 100000:
        return _query_knn_numpy_brute(unique_pts, k_eff, r2)

    # Offset by +1 so (-1, 0, +1) neighbor keys never underflow cell boundaries
    c0 = coords[:, 0] + 1
    c1 = coords[:, 1] + 1
    c2 = coords[:, 2] + 1
    keys = (c0 * stride + c1) * stride + c2

    order = np.argsort(keys, kind="mergesort")
    s_keys = keys[order]
    s_pts = unique_pts[order]

    u_keys, u_starts, u_counts = np.unique(s_keys, return_index=True, return_counts=True)
    u_ends = u_starts + u_counts
    num_cells = u_keys.shape[0]

    offsets_1d = np.array([
        (dx * stride + dy) * stride + dz
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        for dz in (-1, 0, 1)
    ], dtype=np.int64)
    nbr_keys = u_keys[:, None] + offsets_1d[None, :]
    pos = np.searchsorted(u_keys, nbr_keys)
    pos_clamped = np.minimum(pos, num_cells - 1)
    hit = (pos < num_cells) & (u_keys[pos_clamped] == nbr_keys)

    dists = np.full((n, k_eff), np.inf, dtype=np.float64)
    idxs = np.zeros((n, k_eff), dtype=np.int64)

    for ci in range(num_cells):
        q_start = int(u_starts[ci])
        q_end = int(u_ends[ci])
        q_orig = order[q_start:q_end]
        q_pts = s_pts[q_start:q_end]

        nbr_cells = pos_clamped[ci, hit[ci]]
        if nbr_cells.size == 1:
            ns = int(u_starts[nbr_cells[0]])
            ne = int(u_ends[nbr_cells[0]])
            cand_pts = s_pts[ns:ne]
            cand_orig = order[ns:ne]
        else:
            cand_pts = np.concatenate([s_pts[int(u_starts[nc]):int(u_ends[nc])] for nc in nbr_cells], axis=0)
            cand_orig = np.concatenate([order[int(u_starts[nc]):int(u_ends[nc])] for nc in nbr_cells], axis=0)

        m_cand = cand_pts.shape[0]
        k_loc = min(k_eff, m_cand)
        diff = q_pts[:, None, :] - cand_pts[None, :, :]
        d2 = np.sum(diff * diff, axis=2)
        if k_loc < m_cand:
            part = np.argpartition(d2, k_loc - 1, axis=1)[:, :k_loc]
            row_d2 = np.take_along_axis(d2, part, axis=1)
            loc_ord = np.argsort(row_d2, axis=1)
            top_loc = np.take_along_axis(part, loc_ord, axis=1)
            top_d2 = np.take_along_axis(row_d2, loc_ord, axis=1)
        else:
            loc_ord = np.argsort(d2, axis=1)
            top_loc = loc_ord[:, :k_loc]
            top_d2 = np.take_along_axis(d2, top_loc, axis=1)

        top_d = np.sqrt(np.maximum(top_d2, 0.0))
        valid_mask = top_d2 <= r2
        dists[q_orig, :k_loc] = np.where(valid_mask, top_d, np.inf)
        idxs[q_orig, :k_loc] = cand_orig[top_loc]

    return dists, idxs


def knn_smooth_weights(positions, weights, passes=1, k=24, sigma=0.010, radius=0.018):
    """Weld coincident vertices (1e-4), smooth bone weights via Gaussian kNN, keep top-4.

    Uses scipy.spatial.cKDTree when installed and falls back to chunked pure NumPy
    otherwise. Returns float64 array of shape (N, G) with each row normalized to sum 1
    (rows that were originally all-zero remain zero).
    """
    pts = np.asarray(positions, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64).copy()
    n, g = w.shape
    if n == 0 or g == 0 or passes <= 0:
        return w

    quant = np.round(pts * 10000.0).astype(np.int64)
    _uniq_q, first_idx, inv_idx = np.unique(quant, axis=0, return_index=True, return_inverse=True)
    uniq_pts = pts[first_idx]
    m = uniq_pts.shape[0]

    # Average weights across welded coincident vertices
    uw = np.zeros((m, g), dtype=np.float64)
    counts = np.zeros(m, dtype=np.float64)
    np.add.at(uw, inv_idx, w)
    np.add.at(counts, inv_idx, 1.0)
    uw /= np.maximum(counts[:, None], 1.0)

    k_eff = max(1, min(int(k), m))
    try:
        from scipy.spatial import cKDTree
        tree = cKDTree(uniq_pts)
        dists, idxs = tree.query(uniq_pts, k=k_eff, distance_upper_bound=float(radius))
        if k_eff == 1:
            dists = dists[:, None]
            idxs = idxs[:, None]
    except ImportError:
        dists, idxs = _query_knn_numpy(uniq_pts, k_eff, float(radius))

    sig2 = max(float(sigma) * float(sigma), 1e-18)
    valid = np.isfinite(dists) & (idxs < m) & (dists <= float(radius))
    kern = np.where(valid, np.exp(-0.5 * (np.where(valid, dists, 0.0) ** 2) / sig2), 0.0)
    denom = np.sum(kern, axis=1, keepdims=True)
    safe_idx = np.where(valid, idxs, 0)

    for _ in range(int(passes)):
        nbr_w = uw[safe_idx]
        smoothed = np.sum(nbr_w * kern[:, :, None], axis=1)
        has_nbr = denom[:, 0] > 1e-18
        uw[has_nbr] = smoothed[has_nbr] / denom[has_nbr]

    # Re-expand to original vertex count, clamp to top-4 influences, re-normalize
    out = uw[inv_idx]
    if g > 4:
        keep_idx = np.argpartition(out, g - 4, axis=1)[:, -4:]
        mask = np.zeros_like(out, dtype=bool)
        rows = np.arange(n)[:, None]
        mask[rows, keep_idx] = True
        out = np.where(mask, out, 0.0)
    out = np.maximum(out, 0.0)
    row_sums = np.sum(out, axis=1, keepdims=True)
    nonzero = row_sums[:, 0] > 1e-12
    out[nonzero] /= row_sums[nonzero]
    return out


def _is_clavicle_bone(parent_pb):
    """Return True if parent_pb looks like a lateral shoulder/clavicle bone."""
    if parent_pb is None or parent_pb.parent is None:
        return False
    low = parent_pb.name.lower()
    return ("clavicle" in low) or ("shoulder" in low)


def parse_args(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--report", action="store_true", help="print the armature and write nothing")
    ap.add_argument("--set", action="append", default=[],
                    help="bone=x,y,z  target world direction for that bone (Blender frame)")
    ap.add_argument("--rotate", action="append", default=[],
                    help="bone=ax,ay,az,deg  world-axis rotation in degrees about bone head")
    ap.add_argument("--dqs", action="store_true",
                    help="enable preserve-volume dual-quaternion skinning on ARMATURE modifiers")
    ap.add_argument("--clavicle-split", type=float, default=0.0,
                    help="fraction in (0, 1) of upper-arm rotation delegated to parent clavicle")
    ap.add_argument("--knn-smooth", type=int, default=0,
                    help="number of Gaussian kNN skin-weight smoothing passes before posing")
    ap.add_argument("--knn-k", type=int, default=24,
                    help="nearest-neighbor count for --knn-smooth")
    ap.add_argument("--knn-sigma", type=float, default=0.010,
                    help="Gaussian sigma in model units for --knn-smooth")
    ap.add_argument("--knn-radius", type=float, default=0.018,
                    help="search radius in model units for --knn-smooth")
    ap.add_argument("--keep-rig", action="store_true",
                    help="export posed rigged GLB with armature and skinning intact")
    return ap.parse_args(argv)


def _apply_world_rotation(arm, pb, rot_mat4):
    """Apply a 4x4 world rotation matrix to pb about its current world head."""
    from mathutils import Matrix
    m_w = arm.matrix_world @ pb.matrix
    head_w = arm.matrix_world @ pb.head
    t_mat = Matrix.Translation(head_w) @ rot_mat4 @ Matrix.Translation(-head_w)
    pb.matrix = arm.matrix_world.inverted() @ (t_mat @ m_w)


def _smooth_mesh_weights(obj, passes, k, sigma, radius):
    """Smooth vertex-group skin weights on a Blender mesh object in place."""
    if obj.get("facet_groom") or "groom" in str(obj.name).lower():
        return
    for mat_slot in getattr(obj.data, "materials", ()) or ():
        if mat_slot is not None and (
            mat_slot.get("facet_groom")
            or getattr(mat_slot, "blend_method", "OPAQUE") in ("CLIP", "HASHED", "BLEND")
        ):
            return
    n = len(obj.data.vertices)
    groups = list(obj.vertex_groups)
    g = len(groups)
    if n == 0 or g == 0 or passes <= 0:
        return
    local_flat = np.empty(n * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", local_flat)
    local_pts = local_flat.reshape((n, 3)).astype(np.float64)
    mw = np.array(obj.matrix_world, dtype=np.float64)
    positions = local_pts @ mw[:3, :3].T + mw[:3, 3]

    weights = np.zeros((n, g), dtype=np.float64)
    for i, v in enumerate(obj.data.vertices):
        for elem in v.groups:
            gi = elem.group
            if 0 <= gi < g:
                weights[i, gi] = float(elem.weight)

    smoothed = knn_smooth_weights(positions, weights, passes=passes, k=k,
                                  sigma=sigma, radius=radius)

    all_verts = list(range(n))
    for gi, vg in enumerate(groups):
        vg.remove(all_verts)
        col = smoothed[:, gi]
        nz = np.flatnonzero(col > 1e-6)
        for vi in nz.tolist():
            vg.add([vi], float(col[vi]), "REPLACE")


def main():
    import bpy
    from mathutils import Vector, Matrix

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parse_args(argv)

    if args.clavicle_split < 0.0 or args.clavicle_split >= 1.0:
        raise SystemExit("ANDON: --clavicle-split must be in [0.0, 1.0), got %.4f"
                         % args.clavicle_split)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=args.glb)
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise SystemExit("ANDON: expected exactly one armature, got %d" % len(arms))
    arm = arms[0]
    bpy.context.view_layer.objects.active = arm

    if args.report:
        bpy.ops.object.mode_set(mode="POSE")
        print("armature %r  bones %d  world matrix scale %s"
              % (arm.name, len(arm.pose.bones), [round(v, 5) for v in arm.matrix_world.to_scale()]))
        for pb in sorted(arm.pose.bones, key=lambda b: -(arm.matrix_world @ b.head).z):
            h = arm.matrix_world @ pb.head
            t = arm.matrix_world @ pb.tail
            d = (t - h)
            L = d.length
            u = d.normalized() if L > 1e-9 else Vector((0, 0, 0))
            print("  %-28s head %7.4f %7.4f %7.4f   dir %6.3f %6.3f %6.3f   len %.4f  parent %s"
                  % (pb.name, h.x, h.y, h.z, u.x, u.y, u.z, L,
                     pb.parent.name if pb.parent else "-"))
        raise SystemExit(0)

    if not args.out:
        raise SystemExit("ANDON: --out is required unless --report")

    src = [o for o in bpy.context.scene.objects
           if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
    skipped = [o.name for o in bpy.context.scene.objects
               if o.type == "MESH" and o not in src]
    if skipped:
        print("  skipping %d unskinned mesh(es): %s" % (len(skipped), ", ".join(skipped)))
    if not src:
        raise SystemExit("ANDON: no ARMATURE-skinned mesh to bake")

    if args.dqs:
        for o in src:
            for m in o.modifiers:
                if m.type == "ARMATURE":
                    m.use_deform_preserve_volume = True

    if args.knn_smooth > 0:
        for o in src:
            _smooth_mesh_weights(o, args.knn_smooth, args.knn_k, args.knn_sigma, args.knn_radius)
        print("  knn-smoothed weights: passes=%d k=%d sigma=%.4f radius=%.4f"
              % (args.knn_smooth, args.knn_k, args.knn_sigma, args.knn_radius))

    bpy.ops.object.mode_set(mode="POSE")
    by_name = {pb.name: pb for pb in arm.pose.bones}
    requested_targets = []
    max_angle_deg = 0.0
    for spec in args.set:
        name, _, vec = spec.partition("=")
        if name not in by_name:
            raise SystemExit("ANDON: no bone %r in this armature (have %d)" % (name, len(by_name)))
        target = Vector([float(v) for v in vec.split(",")]).normalized()
        pb = by_name[name]
        cur = (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
        rot_q = cur.rotation_difference(target)
        requested_targets.append(name)
        max_angle_deg = max(max_angle_deg, abs(rot_q.angle * 57.2957795))
        if 0.0 < args.clavicle_split < 1.0 and _is_clavicle_bone(pb.parent):
            clav_rot = rot_q.copy()
            clav_rot.angle = rot_q.angle * args.clavicle_split
            _apply_world_rotation(arm, pb.parent, clav_rot.to_matrix().to_4x4())
            bpy.context.view_layer.update()
            cur = (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
            rot_q = cur.rotation_difference(target)
        _apply_world_rotation(arm, pb, rot_q.to_matrix().to_4x4())
        bpy.context.view_layer.update()
        got = (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
        err = got.angle(target) * 57.2957795
        print("  %-28s -> %6.3f %6.3f %6.3f   (asked %6.3f %6.3f %6.3f, error %.3f deg)"
              % (name, got.x, got.y, got.z, target.x, target.y, target.z, err))
        if err > 1.0:
            raise SystemExit("ANDON: %s did not reach its target direction (%.3f deg off). "
                             "A constrained or inherited bone cannot be aimed this way."
                             % (name, err))

    for spec in args.rotate:
        name, _, params = spec.partition("=")
        if name not in by_name:
            raise SystemExit("ANDON: no bone %r in this armature (have %d)" % (name, len(by_name)))
        parts = [float(v) for v in params.split(",")]
        if len(parts) != 4:
            raise SystemExit("ANDON: --rotate expects BONE=AX,AY,AZ,DEG, got %r" % spec)
        axis = Vector(parts[:3]).normalized()
        rad = math.radians(parts[3])
        requested_targets.append(name)
        max_angle_deg = max(max_angle_deg, abs(parts[3]))
        pb = by_name[name]
        if 0.0 < args.clavicle_split < 1.0 and _is_clavicle_bone(pb.parent):
            clav_mat = Matrix.Rotation(rad * args.clavicle_split, 4, axis)
            _apply_world_rotation(arm, pb.parent, clav_mat)
            bpy.context.view_layer.update()
            rem_mat = Matrix.Rotation(rad * (1.0 - args.clavicle_split), 4, axis)
            _apply_world_rotation(arm, pb, rem_mat)
        else:
            rot_mat = Matrix.Rotation(rad, 4, axis)
            _apply_world_rotation(arm, pb, rot_mat)
        bpy.context.view_layer.update()
        print("  %-28s rotate %.2f deg about (%.3f, %.3f, %.3f)"
              % (name, parts[3], axis.x, axis.y, axis.z))

    bpy.ops.object.mode_set(mode="OBJECT")

    if args.keep_rig:
        # Apply pose as the new rest pose (DQS-deformed mesh + rebound IBMs) so
        # Blender, Three.js, Godot, and UE5 all load the posed state with G * IBM = I.
        for o in src:
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            if o.data.shape_keys and len(o.data.shape_keys.key_blocks) > 0:
                deps = bpy.context.evaluated_depsgraph_get()
                ev_obj = o.evaluated_get(deps)
                ev_mesh = ev_obj.to_mesh()
                coords = [0.0] * (len(ev_mesh.vertices) * 3)
                ev_mesh.vertices.foreach_get("co", coords)
                o.data.shape_keys.key_blocks[0].data.foreach_set("co", coords)
                ev_obj.to_mesh_clear()
            for m in list(o.modifiers):
                if m.type == "ARMATURE":
                    bpy.ops.object.modifier_apply(modifier=m.name)

        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="POSE")
        bpy.ops.pose.armature_apply(selected=False)
        bpy.ops.object.mode_set(mode="OBJECT")

        for o in src:
            mod = o.modifiers.new(name="Armature", type="ARMATURE")
            mod.object = arm
            mod.use_deform_preserve_volume = bool(args.dqs)

        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        for o in src:
            o.select_set(True)
        bpy.context.view_layer.objects.active = arm
        _rig_kw = {"filepath": args.out, "export_format": "GLB", "use_selection": True, "export_animations": False}
        if "export_tangents" in bpy.ops.export_scene.gltf.get_rna_type().properties and any(
            len(o.data.uv_layers) > 0 and all(len(p.vertices) <= 4 for p in o.data.polygons) for o in src
        ):
            _rig_kw["export_tangents"] = True
        bpy.ops.export_scene.gltf(**_rig_kw)
        import os
        tools_dir = os.path.dirname(os.path.abspath(__file__))
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import _glb_pose_check
        check_res = _glb_pose_check.check_posed_rig_glb(
            args.glb,
            args.out,
            requested_targets=requested_targets or None,
            max_angle_deg=max_angle_deg,
        )
        print(
            "WROTE %s (rig preserved as rest pose; ibm_err=%.3e max_disp=%s)"
            % (args.out, check_res["max_ibm_identity_err"], check_res["max_vertex_disp"])
        )
        return

    before = sum(len(o.data.vertices) for o in src)
    baked = []
    for o in src:
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.duplicate()
        dup = bpy.context.view_layer.objects.active
        for m in list(dup.modifiers):
            bpy.ops.object.modifier_apply(modifier=m.name)
        dup.parent = None
        baked.append(dup)

    import mathutils
    lo = mathutils.Vector((1e9, 1e9, 1e9))
    hi = mathutils.Vector((-1e9, -1e9, -1e9))
    after = 0
    for o in baked:
        after += len(o.data.vertices)
        for v in o.data.vertices:
            w = o.matrix_world @ v.co
            lo = mathutils.Vector((min(lo[i], w[i]) for i in range(3)))
            hi = mathutils.Vector((max(hi[i], w[i]) for i in range(3)))
    size = [hi[i] - lo[i] for i in range(3)]
    print("BAKED %d vertices (input had %d)  bbox %s .. %s  size %s"
          % (after, before, [round(v, 4) for v in lo], [round(v, 4) for v in hi],
             [round(v, 4) for v in size]))

    if after != before:
        raise SystemExit("ANDON: bake changed the vertex count, %d -> %d. Posing deforms a mesh, "
                         "it does not add to it." % (before, after))
    if max(size) > 1.25 or max(size) < 0.75:
        raise SystemExit("ANDON: baked figure is %.4f on its longest axis. A posed reconstruction "
                         "should stay near 1.0; this is a transform applied twice."
                         % max(size))

    bpy.ops.object.select_all(action="DESELECT")
    for o in baked:
        o.select_set(True)
    bpy.context.view_layer.objects.active = baked[0]
    _bake_kw = {"filepath": args.out, "export_format": "GLB", "use_selection": True, "export_animations": False}
    if "export_tangents" in bpy.ops.export_scene.gltf.get_rna_type().properties and any(
        len(o.data.uv_layers) > 0 and all(len(p.vertices) <= 4 for p in o.data.polygons) for o in baked
    ):
        _bake_kw["export_tangents"] = True
    bpy.ops.export_scene.gltf(**_bake_kw)
    print("WROTE %s" % args.out)


if __name__ == "__main__":
    main()
