"""Blender 5.2+ meter-scale normalizer and 3D-welded UV-preserving decimator.

Zero top-level bpy imports so hermetic unit checks run without Blender.
Follows the smart_decimate weld-first contract:
  1. Apply orientation, meter-scale normalization, and ground/origin alignment first.
  2. Weld coincident 3D UV-seam vertices at dist = max(1e-6, 1e-5 * bbox_diag)
     while preserving per-corner BMLoop UV coordinates.
  3. Run DECIMATE (COLLAPSE) with delimit={'UV', 'MATERIAL'}; only fall back to
     delimit={'MATERIAL'} from the welded snapshot if micro-charts stall above
     1.25 * target_tris.
  4. Apply smooth shading with dihedral sharp edges (--sharp-angle-deg) so flat
     architectural blocks and hull planks avoid pillow-shading.
  5. Check 3D-welded open-edge ratio before export and pass export_attributes=True
     so custom _WIND_WEIGHT and _CLOTH_PIN attributes survive export.

Pure ASCII; no bare assert statements for runtime gates.
"""

import argparse
import json
import math
import os
import struct
import sys
from pathlib import Path

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def stamp_facet_stage(glb_path, stage_name):
    """Record stage_name in glTF asset.extras.facet_stages without touching BIN."""
    p = Path(glb_path)
    raw = p.read_bytes()
    if len(raw) < 20:
        raise SystemExit("ANDON: truncated GLB during stage stamp: %s" % p)
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        raise SystemExit("ANDON: invalid GLB header during stage stamp: %s" % p)
    end = min(total_len, len(raw))
    off = 12
    doc = None
    bin_chunk = b""
    while off + 8 <= end:
        clen, ctype = struct.unpack_from("<II", raw, off)
        off += 8
        payload = raw[off : off + clen]
        off += clen
        if ctype == CHUNK_JSON:
            doc = json.loads(payload.decode("utf-8"))
        elif ctype == CHUNK_BIN:
            bin_chunk = payload
    if not isinstance(doc, dict):
        raise SystemExit("ANDON: missing JSON chunk during stage stamp: %s" % p)
    asset = doc.setdefault("asset", {"version": "2.0"})
    extras = asset.setdefault("extras", {})
    stages = list(extras.get("facet_stages") or [])
    if stage_name not in stages:
        stages.append(stage_name)
    extras["facet_stages"] = stages
    padded_bin = _pad4(bytes(bin_chunk), b"\x00")
    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(padded_bin)
    j_bytes = _pad4(
        json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"),
        b" ",
    )
    out = (
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, 12 + 8 + len(j_bytes) + 8 + len(padded_bin))
        + struct.pack("<II", len(j_bytes), CHUNK_JSON)
        + j_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )
    p.write_bytes(out)
    return stages


def parse_box_size(spec):
    parts = [x.strip() for x in str(spec).split(",")]
    if len(parts) != 3:
        raise SystemExit("ANDON: --box-size expects X,Y,Z (3 positive floats), got %r" % (spec,))
    try:
        vals = [float(x) for x in parts]
    except ValueError as exc:
        raise SystemExit("ANDON: non-numeric --box-size %r: %s" % (spec, exc)) from exc
    if any(not math.isfinite(v) or v <= 0.0 for v in vals):
        raise SystemExit("ANDON: --box-size values must be positive finite floats: %r" % (vals,))
    return vals[0], vals[1], vals[2]


def _run_blender_pipeline(args):
    import bmesh
    import bpy
    from mathutils import Euler, Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(Path(args.glb).resolve()))
    for obj in list(bpy.context.scene.objects):
        if obj.name.startswith("Icosphere") or obj.name.startswith("glTF_not_exported"):
            bpy.data.objects.remove(obj, do_unlink=True)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise SystemExit("ANDON: no mesh objects found in %s" % args.glb)

    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Clean loose vertices/edges first so bounding box reflects real surface geometry.
    for o in meshes:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        loose_e = [e for e in bm.edges if len(e.link_faces) == 0]
        if loose_e:
            bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
        loose_v = [v for v in bm.verts if len(v.link_faces) == 0]
        if loose_v:
            bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
        bm.to_mesh(o.data)
        bm.free()
        o.data.update()

    def bbox():
        lo = Vector((1e9, 1e9, 1e9))
        hi = Vector((-1e9, -1e9, -1e9))
        for o in meshes:
            for v in o.data.vertices:
                wc = o.matrix_world @ v.co
                lo.x, lo.y, lo.z = min(lo.x, wc.x), min(lo.y, wc.y), min(lo.z, wc.z)
                hi.x, hi.y, hi.z = max(hi.x, wc.x), max(hi.y, wc.y), max(hi.z, wc.z)
        return lo, hi

    def tri_count():
        deps = bpy.context.evaluated_depsgraph_get()
        n = 0
        for o in meshes:
            ev = o.evaluated_get(deps)
            m = ev.to_mesh()
            m.calc_loop_triangles()
            n += len(m.loop_triangles)
            ev.to_mesh_clear()
        return n

    # Step 1: Orientation, meter-scale normalization, and ground/origin alignment FIRST.
    lo, hi = bbox()
    if args.align_long_axis == "z":
        dx, dy = hi.x - lo.x, hi.y - lo.y
        if dx > dy:
            for o in meshes:
                o.rotation_euler = Euler((0.0, 0.0, math.pi * 0.5), "XYZ")
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            lo, hi = bbox()
    elif args.align_long_axis == "x":
        dx, dy = hi.x - lo.x, hi.y - lo.y
        if dy > dx:
            for o in meshes:
                o.rotation_euler = Euler((0.0, 0.0, math.pi * 0.5), "XYZ")
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            lo, hi = bbox()

    size = hi - lo
    sx = sy = sz = 1.0
    if args.box_size:
        gx, gy, gz = parse_box_size(args.box_size)
        # Blender world axes for imported glTF Y-up: X = glTF X, Y = -glTF Z, Z = glTF Y.
        sx = gx / max(size.x, 1e-6)
        sz = gy / max(size.z, 1e-6)
        sy = gz / max(size.y, 1e-6)
    elif args.target_height > 0.0:
        u = float(args.target_height) / max(size.z, 1e-6)
        sx = sy = sz = u
    elif args.target_length > 0.0:
        major = max(size.x, size.y, 1e-6)
        u = float(args.target_length) / major
        sx = sy = sz = u

    for o in meshes:
        o.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    lo, hi = bbox()

    tx = ty = tz = 0.0
    if args.center_xyz:
        c = (lo + hi) * 0.5
        tx, ty, tz = -c.x, -c.y, -c.z
    else:
        if args.center_xz:
            tx = -0.5 * (lo.x + hi.x)
            ty = -0.5 * (lo.y + hi.y)
        if args.min_z_zero:
            ty = -hi.y
        if args.ground_y0:
            tz = -lo.z

    for o in meshes:
        o.location = (tx, ty, tz)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if args.symmetrize_x != "none":
        sym_dir = "NEGATIVE_X" if args.symmetrize_x == "neg_to_pos" else "POSITIVE_X"
        for o in meshes:
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.mesh.symmetrize(direction=sym_dir, threshold=1e-4)
            bpy.ops.object.mode_set(mode="OBJECT")
            o.data.update()
    lo, hi = bbox()
    bbox_diag = max(float((hi - lo).length), 1e-4)
    weld_dist = max(1e-7, 1e-6 * bbox_diag)

    tris_before = tri_count()
    verts_pre_weld = 0
    verts_post_weld = 0
    faces_pre_weld = 0
    faces_post_weld = 0

    # Step 2: 3D-weld coincident UV-seam vertices BEFORE any decimation.
    for o in meshes:
        had_uv = len(o.data.uv_layers) > 0
        bm = bmesh.new()
        bm.from_mesh(o.data)
        verts_pre_weld += len(bm.verts)
        faces_pre_weld += len(bm.faces)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
        if args.double_sided:
            t_junc = [e for e in bm.edges if len(e.link_faces) > 2]
            if t_junc:
                bmesh.ops.split_edges(bm, edges=t_junc)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        verts_post_weld += len(bm.verts)
        faces_post_weld += len(bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        o.data.validate(clean_customdata=False)
        o.data.update()
        if had_uv and len(o.data.uv_layers) == 0:
            raise SystemExit("ANDON: UV layer dropped during 3D seam weld on %s" % o.name)

    if faces_pre_weld > 0:
        loss_frac = float(max(0, faces_pre_weld - faces_post_weld)) / float(faces_pre_weld)
        max_weld_loss = 0.030 if args.double_sided else 0.005
        if loss_frac > max_weld_loss:
            raise SystemExit(
                "ANDON: 3D seam weld collapsed %.4f of faces (> %.4f limit)"
                % (loss_frac, max_weld_loss)
            )

    tris_welded = tri_count()
    delimit_used = "NONE"

    # Step 3: Welded DECIMATE (COLLAPSE) with delimit={'UV', 'MATERIAL'} first,
    # falling back to delimit={'MATERIAL'} only if fragmented micro-charts stall > 1.25x target.
    if args.target_tris > 0 and tris_welded > args.target_tris:
        ratio = max(0.01, min(1.0, float(args.target_tris) / float(tris_welded)))
        snapshots = [o.data.copy() for o in meshes]
        delimit_used = "UV_MATERIAL"
        for o in meshes:
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            mod = o.modifiers.new(name="WeldedDecimate", type="DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = ratio
            if hasattr(mod, "use_collapse_triangulate"):
                mod.use_collapse_triangulate = True
            if hasattr(mod, "delimit"):
                mod.delimit = {"UV", "MATERIAL"}
            bpy.ops.object.modifier_apply(modifier=mod.name)

        tris_try1 = tri_count()
        if tris_try1 > int(1.25 * args.target_tris):
            delimit_used = "MATERIAL_FALLBACK"
            for o, snap in zip(meshes, snapshots):
                old_data = o.data
                o.data = snap.copy()
                bpy.data.meshes.remove(old_data)
                bpy.ops.object.select_all(action="DESELECT")
                o.select_set(True)
                bpy.context.view_layer.objects.active = o
                mod = o.modifiers.new(name="WeldedDecimateFallback", type="DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.ratio = ratio
                if hasattr(mod, "use_collapse_triangulate"):
                    mod.use_collapse_triangulate = True
                if hasattr(mod, "delimit"):
                    mod.delimit = {"MATERIAL"}
                bpy.ops.object.modifier_apply(modifier=mod.name)
        for snap in snapshots:
            bpy.data.meshes.remove(snap)

        tris_step1 = tri_count()
        if tris_step1 > int(1.25 * args.target_tris):
            delimit_used = "MATERIAL_TWO_STEP"
            step2_ratio = max(0.05, min(0.92, float(args.target_tris) / float(tris_step1)))
            for o in meshes:
                bm = bmesh.new()
                bm.from_mesh(o.data)
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
                bm.to_mesh(o.data)
                bm.free()
                o.data.update()
                bpy.ops.object.select_all(action="DESELECT")
                o.select_set(True)
                bpy.context.view_layer.objects.active = o
                mod2 = o.modifiers.new(name="WeldedDecimateStep2", type="DECIMATE")
                mod2.decimate_type = "COLLAPSE"
                mod2.ratio = float(step2_ratio)
                if hasattr(mod2, "use_collapse_triangulate"):
                    mod2.use_collapse_triangulate = True
                if hasattr(mod2, "delimit"):
                    mod2.delimit = {"MATERIAL"}
                bpy.ops.object.modifier_apply(modifier=mod2.name)

    # Step 4: Guard against Blender QEM quadric-singularity vertex explosions outside pre-decimation AABB,
    # clean loose geometry, apply dihedral sharp edges + smooth shading, and measure open edges.
    eps_qem = 0.005 * bbox_diag

    def _in_pre_aabb(wc):
        return (
            (lo.x - eps_qem) <= wc.x <= (hi.x + eps_qem)
            and (lo.y - eps_qem) <= wc.y <= (hi.y + eps_qem)
            and (lo.z - eps_qem) <= wc.z <= (hi.z + eps_qem)
        )

    sharp_rad = math.radians(float(args.sharp_angle_deg)) if args.sharp_angle_deg > 0.0 else None
    open_edges_total = 0
    faces_total = 0
    for o in meshes:
        mw = o.matrix_world
        mwi = mw.inverted_safe()
        bm = bmesh.new()
        bm.from_mesh(o.data)
        qem_del_verts = []
        for v in bm.verts:
            wc = mw @ v.co
            if not _in_pre_aabb(wc):
                if len(v.link_faces) <= 2:
                    qem_del_verts.append(v)
                else:
                    nb_in = [
                        ov.co
                        for e in v.link_edges
                        for ov in e.verts
                        if ov is not v and _in_pre_aabb(mw @ ov.co)
                    ]
                    if nb_in:
                        acc = Vector((0.0, 0.0, 0.0))
                        for c in nb_in:
                            acc += c
                        v.co = acc / float(len(nb_in))
                    else:
                        clamped = Vector((
                            min(max(wc.x, lo.x), hi.x),
                            min(max(wc.y, lo.y), hi.y),
                            min(max(wc.z, lo.z), hi.z),
                        ))
                        v.co = mwi @ clamped
        if qem_del_verts:
            bmesh.ops.delete(bm, geom=qem_del_verts, context="VERTS")
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
        bnd_edges = [e for e in bm.edges if e.is_boundary]
        if bnd_edges and not args.double_sided and len(bnd_edges) <= 500:
            bmesh.ops.holes_fill(bm, edges=bnd_edges, sides=6)
        loose_e = [e for e in bm.edges if len(e.link_faces) == 0]
        if loose_e:
            bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
        loose_v = [v for v in bm.verts if len(v.link_faces) == 0]
        if loose_v:
            bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bm.normal_update()
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            lf = e.link_faces
            if len(lf) == 1:
                open_edges_total += 1
                e.smooth = False
            elif len(lf) == 2 and sharp_rad is not None:
                n0 = lf[0].normal
                n1 = lf[1].normal
                if n0.length > 1e-8 and n1.length > 1e-8:
                    ang = n0.angle(n1, 0.0)
                    e.smooth = ang <= sharp_rad
                else:
                    e.smooth = True
            else:
                e.smooth = True
        faces_total += len(bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        o.data.update()

    open_edge_ratio = float(open_edges_total) / float(max(faces_total, 1))
    if open_edge_ratio > float(args.max_open_edge_ratio):
        raise SystemExit(
            "ANDON: post-decimation 3D-welded open-edge ratio %.4f exceeds %.4f limit "
            "(open_edges=%d, tris=%d)"
            % (open_edge_ratio, float(args.max_open_edge_ratio), open_edges_total, faces_total)
        )

    # Re-snap exact ground/box bounds if decimation shifted extremum vertices slightly.
    lo_p, hi_p = bbox()
    fix_tx = fix_ty = fix_tz = 0.0
    if args.box_size:
        gx, gy, gz = parse_box_size(args.box_size)
        sz_p = hi_p - lo_p
        for o in meshes:
            o.scale = (
                gx / max(sz_p.x, 1e-6),
                gz / max(sz_p.y, 1e-6),
                gy / max(sz_p.z, 1e-6),
            )
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        lo_p, hi_p = bbox()
    elif args.target_height > 0.0:
        sz_p = hi_p - lo_p
        u_p = float(args.target_height) / max(sz_p.z, 1e-6)
        if abs(u_p - 1.0) > 1e-5:
            for o in meshes:
                o.scale = (u_p, u_p, u_p)
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            lo_p, hi_p = bbox()
    if args.center_xyz:
        cp = (lo_p + hi_p) * 0.5
        fix_tx, fix_ty, fix_tz = -cp.x, -cp.y, -cp.z
    else:
        if args.center_xz:
            fix_tx = -0.5 * (lo_p.x + hi_p.x)
            fix_ty = -0.5 * (lo_p.y + hi_p.y)
        if args.min_z_zero:
            fix_ty = -hi_p.y
        if args.ground_y0:
            fix_tz = -lo_p.z
    if abs(fix_tx) > 1e-9 or abs(fix_ty) > 1e-9 or abs(fix_tz) > 1e-9:
        for o in meshes:
            o.location = (fix_tx, fix_ty, fix_tz)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    if args.lightmap_uv2:
        for o in meshes:
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            uvs = o.data.uv_layers
            if len(uvs) == 0:
                uvs.new(name="UVMap")
            uv0_layer = uvs[0]
            uv2 = uvs.get("UVMap2") or uvs.new(name="UVMap2")
            if args.symmetrize_x != "none" and len(uv0_layer.data) == len(uv2.data):
                verts_l = o.data.vertices
                for poly in o.data.polygons:
                    cx = sum(verts_l[vi].co.x for vi in poly.vertices) / float(max(len(poly.vertices), 1))
                    u_off = 0.004 if cx < 0.0 else 0.506
                    for li in poly.loop_indices:
                        u0 = min(max(float(uv0_layer.data[li].uv.x), 0.0), 1.0)
                        v0 = min(max(float(uv0_layer.data[li].uv.y), 0.0), 1.0)
                        uv2.data[li].uv.x = u_off + 0.490 * u0
                        uv2.data[li].uv.y = 0.004 + 0.992 * v0
            else:
                uv2.active = True
                uv2.active_render = False
                bpy.ops.object.mode_set(mode="EDIT")
                bpy.ops.mesh.select_all(action="SELECT")
                bpy.ops.uv.lightmap_pack(
                    PREF_CONTEXT="ALL_FACES",
                    PREF_PACK_IN_ONE=True,
                    PREF_NEW_UVLAYER=False,
                    PREF_BOX_DIV=24,
                    PREF_MARGIN_DIV=0.25,
                )
                bpy.ops.object.mode_set(mode="OBJECT")
                if len(uv2.data) > 0:
                    umin = min(d.uv.x for d in uv2.data)
                    umax = max(d.uv.x for d in uv2.data)
                    vmin = min(d.uv.y for d in uv2.data)
                    vmax = max(d.uv.y for d in uv2.data)
                    if umin < 0.002 or umax > 0.998 or vmin < 0.002 or vmax > 0.998:
                        su = max(umax - umin, 1e-6)
                        sv = max(vmax - vmin, 1e-6)
                        for d in uv2.data:
                            d.uv.x = 0.004 + 0.992 * ((d.uv.x - umin) / su)
                            d.uv.y = 0.004 + 0.992 * ((d.uv.y - vmin) / sv)
            uvs[0].active = True
            uvs[0].active_render = True

    if args.double_sided:
        for mat in bpy.data.materials:
            mat.use_backface_culling = False

    lo_f, hi_f = bbox()
    tris_after = tri_count()
    out_p = Path(args.out).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    export_kwargs = {
        "filepath": str(out_p),
        "export_format": "GLB",
        "use_selection": True,
        "export_animations": False,
        "export_texcoords": True,
        "export_normals": True,
        "export_materials": "EXPORT",
    }
    gltf_props = bpy.ops.export_scene.gltf.get_rna_type().properties
    if "export_attributes" in gltf_props:
        export_kwargs["export_attributes"] = True
    if "export_tangents" in gltf_props and any(
        len(o.data.uv_layers) > 0 and all(len(p.vertices) <= 4 for p in o.data.polygons) for o in meshes
    ):
        export_kwargs["export_tangents"] = True
    bpy.ops.export_scene.gltf(**export_kwargs)
    stages = stamp_facet_stage(out_p, "blender_norm_decimate")

    info = {
        "in": str(args.glb),
        "out": str(out_p),
        "tris_before": int(tris_before),
        "tris_welded": int(tris_welded),
        "tris_after": int(tris_after),
        "verts_pre_weld": int(verts_pre_weld),
        "verts_post_weld": int(verts_post_weld),
        "delimit_used": delimit_used,
        "open_edges_welded": int(open_edges_total),
        "open_edge_ratio": round(open_edge_ratio, 6),
        "sharp_angle_deg": float(args.sharp_angle_deg),
        "gltf_extents": [
            round(hi_f.x - lo_f.x, 6),
            round(hi_f.z - lo_f.z, 6),
            round(hi_f.y - lo_f.y, 6),
        ],
        "facet_stages": stages,
    }
    if args.json_out:
        Path(args.json_out).resolve().parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(info, indent=2) + "\n", encoding="ascii")
    print("BLENDER NORM DECIMATE OK: " + json.dumps(info))


def build_argparser():
    ap = argparse.ArgumentParser(
        description="Meter-scale normalize and 3D-weld decimate a GLB in Blender 5.2+."
    )
    ap.add_argument("--glb", required=True, help="Input master GLB path.")
    ap.add_argument("--out", required=True, help="Output normalized/decimated GLB path.")
    ap.add_argument("--target-tris", type=int, default=0, help="Target triangle count (0 = skip decimation).")
    ap.add_argument("--box-size", default=None, help="Exact glTF X,Y,Z extents in meters (e.g. 2.0,2.5,0.5).")
    ap.add_argument("--target-height", type=float, default=0.0, help="Uniform scale to glTF Y height in meters.")
    ap.add_argument("--target-length", type=float, default=0.0, help="Uniform scale to horizontal major length.")
    ap.add_argument("--align-long-axis", choices=("none", "z", "x"), default="none")
    ap.add_argument("--center-xz", action="store_true")
    ap.add_argument("--min-z-zero", action="store_true")
    ap.add_argument("--ground-y0", action="store_true")
    ap.add_argument("--center-xyz", action="store_true")
    ap.add_argument("--double-sided", action="store_true")
    ap.add_argument("--lightmap-uv2", action="store_true")
    ap.add_argument(
        "--symmetrize-x",
        choices=("none", "neg_to_pos", "pos_to_neg"),
        default="none",
        help="Optional bilateral X symmetry heal across X=0 for symmetric architectural kits.",
    )
    ap.add_argument(
        "--sharp-angle-deg",
        type=float,
        default=45.0,
        help="Dihedral sharp-edge threshold in degrees before smooth shading (0 = full smooth).",
    )
    ap.add_argument(
        "--max-open-edge-ratio",
        type=float,
        default=0.06,
        help="Max allowed 3D-welded open_edges / tris ratio after decimation (default: 0.06).",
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
    if args.box_size is not None:
        parse_box_size(args.box_size)
    if args.max_open_edge_ratio < 0.0:
        raise SystemExit("ANDON: --max-open-edge-ratio must be >= 0.0")
    _run_blender_pipeline(args)


if __name__ == "__main__":
    main()
