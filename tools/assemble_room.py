"""Deterministic room assembler, pre-render clearance gate, and Blender capture driver.

Zero top-level bpy imports so pre-render clearance checks and RUB scene GLB
assembly run in pure Python, while headless Blender 5.2/5.3 (--blender-exe or
direct `blender -b -P tools/assemble_room.py -- ...`) executes full Cycles/EEVEE
room assembly, glTF round-trip export, and ~22 mm synthetic frame rendering.

Pure ASCII; zero bare assert statements.
"""

import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

PLAYER_CAPSULE_RADIUS_M = 0.22
PLAYER_CAPSULE_HEIGHT_M = 1.75
SPAWN_DISC_RADIUS_M = 0.55


def _load_np_and_kp():
    import numpy as np
    import kit_prepare as kp

    return np, kp


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _yaw_deg_matrix_rub(yaw_deg, pos_xyz):
    np, _kp = _load_np_and_kp()
    rad = math.radians(float(yaw_deg))
    c = math.cos(rad)
    s = math.sin(rad)
    m = np.eye(4, dtype=np.float64)
    # glTF +Y counter-clockwise rotation: x' = c*x + s*z, z' = -s*x + c*z
    m[0, 0] = c
    m[0, 2] = s
    m[2, 0] = -s
    m[2, 2] = c
    m[:3, 3] = np.asarray(pos_xyz, dtype=np.float64)
    return m


def _yaw_deg_quat_xyzw(yaw_deg):
    half = 0.5 * math.radians(float(yaw_deg))
    return [0.0, float(math.sin(half)), 0.0, float(math.cos(half))]


def _transform_points(pts, mat4):
    np, _kp = _load_np_and_kp()
    hom = np.concatenate([pts, np.ones((len(pts), 1), dtype=np.float64)], axis=1)
    return (hom @ mat4.T)[:, :3]


def _extract_module_render_and_col(glb_path):
    np, kp = _load_np_and_kp()
    doc, bin_bytes = kp.read_glb(glb_path)
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []

    r_verts, r_faces = [], []
    r_off = 0
    c_boxes = []
    c_verts, c_faces = [], []
    c_off = 0

    for node in nodes:
        if "mesh" not in node:
            continue
        m_idx = int(node["mesh"])
        if m_idx < 0 or m_idx >= len(meshes):
            continue
        is_col = kp._is_col_node(node)
        for prim in meshes[m_idx].get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = kp.read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            faces = kp._prim_faces(doc, bin_bytes, prim, len(pos))
            if is_col:
                c_verts.append(pos)
                c_faces.append(faces + c_off)
                c_off += len(pos)
                c_boxes.append((pos.min(axis=0), pos.max(axis=0)))
            else:
                r_verts.append(pos)
                r_faces.append(faces + r_off)
                r_off += len(pos)

    if not r_verts:
        raise SystemExit(f"ANDON: module {glb_path} has no render geometry")
    if not c_verts:
        raise SystemExit(f"ANDON: module {glb_path} has no _COL collision geometry")
    return (
        np.vstack(r_verts),
        np.vstack(r_faces),
        np.vstack(c_verts),
        np.vstack(c_faces),
        c_boxes,
    )


def _aabb_overlaps_vertical_cylinder(box_lo, box_hi, center_xz, radius_m, y_lo, y_hi):
    if float(box_hi[1]) <= float(y_lo) + 1e-5 or float(box_lo[1]) >= float(y_hi) - 1e-5:
        return False
    cx, cz = float(center_xz[0]), float(center_xz[1])
    nx = min(max(cx, float(box_lo[0])), float(box_hi[0]))
    nz = min(max(cz, float(box_lo[2])), float(box_hi[2]))
    d2 = (cx - nx) ** 2 + (cz - nz) ** 2
    return d2 < (float(radius_m) - 1e-4) ** 2


def assemble_and_check_room(spec_path, out_scene_glb=None, out_receipt_json=None):
    """Assemble room placements in RUB, run pre-render _COL clearance gates, and emit scene GLB."""
    np, kp = _load_np_and_kp()
    sp = Path(spec_path)
    if not sp.is_file():
        raise SystemExit(f"ANDON: room spec not found at {sp}")
    spec = json.loads(sp.read_text(encoding="utf-8"))
    if spec.get("schema_version") != "facet.room_spec.v1":
        raise SystemExit(f"ANDON: unexpected room spec schema {spec.get('schema_version')!r}")

    fy = float(spec["floor_elevation_m"])
    placements = list(spec.get("module_placements") or [])
    if not placements:
        raise SystemExit("ANDON: room.spec.json contains zero module_placements")

    mod_cache = {}
    world_col_boxes = []
    floor_top_ys = []

    scene_doc = {
        "asset": {
            "version": "2.0",
            "generator": "facet assemble_room.py",
            "extras": {"room_id": spec["room_id"], "coord_system": "rub"},
        },
        "scene": 0,
        "scenes": [{"name": f"FacetRoom_{spec['room_id']}", "nodes": []}],
        "nodes": [],
        "meshes": [],
    }
    scene_bin = bytearray()

    for pl in placements:
        glb_p = Path(pl["glb"])
        if not glb_p.is_file():
            raise SystemExit(f"ANDON: placed module GLB missing: {glb_p}")
        actual_sha = _sha256_file(glb_p)
        if pl.get("sha256") and actual_sha != pl["sha256"]:
            raise SystemExit(
                f"ANDON: SHA-256 mismatch on {glb_p} (expected {pl['sha256']}, got {actual_sha})"
            )
        key = str(glb_p.resolve())
        if key not in mod_cache:
            mod_cache[key] = _extract_module_render_and_col(glb_p)
        rv, rf, cv, cf, local_boxes = mod_cache[key]

        mat = _yaw_deg_matrix_rub(pl.get("yaw_deg", 0.0), pl["position_rub_m"])
        role = str(pl.get("role") or "structure")

        for b_lo, b_hi in local_boxes:
            corners = np.array(
                [
                    [b_lo[0], b_lo[1], b_lo[2]],
                    [b_hi[0], b_lo[1], b_lo[2]],
                    [b_hi[0], b_hi[1], b_lo[2]],
                    [b_lo[0], b_hi[1], b_lo[2]],
                    [b_lo[0], b_lo[1], b_hi[2]],
                    [b_hi[0], b_lo[1], b_hi[2]],
                    [b_hi[0], b_hi[1], b_hi[2]],
                    [b_lo[0], b_hi[1], b_hi[2]],
                ],
                dtype=np.float64,
            )
            wc = _transform_points(corners, mat)
            w_lo = wc.min(axis=0)
            w_hi = wc.max(axis=0)
            world_col_boxes.append((pl["instance_id"], role, w_lo, w_hi))
            if role == "floor":
                floor_top_ys.append(float(w_hi[1]))

        if out_scene_glb is not None:
            wrv = _transform_points(rv, mat).astype(np.float32)
            wcv = _transform_points(cv, mat).astype(np.float32)
            p_acc = kp._append_accessor(
                scene_doc, scene_bin, wrv, "VEC3", kp.COMP_FLOAT, target=34962, include_minmax=True
            )
            i_acc = kp._append_accessor(
                scene_doc,
                scene_bin,
                rf.astype(np.uint32).reshape(-1),
                "SCALAR",
                kp.COMP_UINT,
                target=34963,
                include_minmax=False,
            )
            rm_idx = len(scene_doc["meshes"])
            scene_doc["meshes"].append(
                {
                    "name": pl["instance_id"],
                    "primitives": [{"attributes": {"POSITION": p_acc}, "indices": i_acc, "mode": 4}],
                }
            )
            rn_idx = len(scene_doc["nodes"])
            scene_doc["nodes"].append(
                {"name": pl["instance_id"], "mesh": rm_idx, "extras": {"role": role}}
            )
            scene_doc["scenes"][0]["nodes"].append(rn_idx)

            cp_acc = kp._append_accessor(
                scene_doc, scene_bin, wcv, "VEC3", kp.COMP_FLOAT, target=34962, include_minmax=True
            )
            ci_acc = kp._append_accessor(
                scene_doc,
                scene_bin,
                cf.astype(np.uint32).reshape(-1),
                "SCALAR",
                kp.COMP_UINT,
                target=34963,
                include_minmax=False,
            )
            cm_idx = len(scene_doc["meshes"])
            col_name = f"{pl['instance_id']}_COL"
            scene_doc["meshes"].append(
                {
                    "name": col_name,
                    "primitives": [{"attributes": {"POSITION": cp_acc}, "indices": ci_acc, "mode": 4}],
                }
            )
            cn_idx = len(scene_doc["nodes"])
            scene_doc["nodes"].append(
                {
                    "name": col_name,
                    "mesh": cm_idx,
                    "extras": {"collision_hull": True, "role": role},
                }
            )
            scene_doc["scenes"][0]["nodes"].append(cn_idx)

    # Gate 1: Floor walkable top elevation == floor_elevation_m
    if not floor_top_ys:
        raise SystemExit("ANDON: room spec placed zero floor modules")
    max_floor_err = max(abs(y - fy) for y in floor_top_ys)
    if max_floor_err > 1e-4:
        raise SystemExit(
            f"ANDON: placed Floor_Slab walkable top Y drifted from floor_elevation_m={fy:.4f} "
            f"(max_err={max_floor_err:.6f} m); place 0.50 m floor slabs at Y = floor_elevation_m - 0.50"
        )

    non_floor_boxes = [
        (iid, r, blo, bhi)
        for (iid, r, blo, bhi) in world_col_boxes
        if r not in ("floor", "ceiling")
    ]

    # Gate 2: CW_Spawn 0.55 m clearance disc
    sp_pose = spec["spawn_pose"]
    sp_pos = sp_pose["position"]
    sp_rad = float(sp_pose.get("clearance_radius_m", SPAWN_DISC_RADIUS_M))
    for iid, _r, blo, bhi in non_floor_boxes:
        if _aabb_overlaps_vertical_cylinder(blo, bhi, [sp_pos[0], sp_pos[2]], sp_rad, fy + 0.05, fy + 1.80):
            raise SystemExit(
                f"ANDON: CW_Spawn at {sp_pos} collides with placed _COL hull {iid!r} inside {sp_rad:.2f} m disc"
            )

    # Gate 3: CW_Entry_* 0.55 m clearance disc
    for from_room, ep in (spec.get("entry_poses") or {}).items():
        ep_pos = ep["position"]
        ep_rad = float(ep.get("clearance_radius_m", SPAWN_DISC_RADIUS_M))
        for iid, _r, blo, bhi in non_floor_boxes:
            if _aabb_overlaps_vertical_cylinder(blo, bhi, [ep_pos[0], ep_pos[2]], ep_rad, fy + 0.05, fy + 1.80):
                raise SystemExit(
                    f"ANDON: CW_Entry_{from_room} at {ep_pos} collides with _COL hull {iid!r} inside {ep_rad:.2f} m disc"
                )

    # Gate 4: Swept 0.22 m player capsule straight through every CW_Portal_* doorway threshold
    portal_checks = {}
    for exit_id, pinfo in (spec.get("portals") or {}).items():
        a_in = np.asarray(pinfo["approach_in_rub"], dtype=np.float64)
        a_out = np.asarray(pinfo["approach_out_rub"], dtype=np.float64)
        for t in np.linspace(0.0, 1.0, 25):
            pt = (1.0 - float(t)) * a_in + float(t) * a_out
            for iid, _r, blo, bhi in non_floor_boxes:
                if _aabb_overlaps_vertical_cylinder(
                    blo,
                    bhi,
                    [pt[0], pt[2]],
                    PLAYER_CAPSULE_RADIUS_M,
                    fy + 0.05,
                    fy + PLAYER_CAPSULE_HEIGHT_M,
                ):
                    raise SystemExit(
                        f"ANDON: portal {exit_id!r} pass-through blocked at t={t:.2f} ({pt.tolist()}) by {iid!r}"
                    )
        portal_checks[exit_id] = {
            "capsule_sweep_samples": 25,
            "capsule_radius_m": PLAYER_CAPSULE_RADIUS_M,
            "pass_through_clear": True,
        }

    if out_scene_glb is not None:
        kp.write_glb(out_scene_glb, scene_doc, scene_bin)

    receipt = {
        "room_id": spec["room_id"],
        "floor_elevation_m": fy,
        "floor_top_max_err_m": round(max_floor_err, 8),
        "module_count": len(placements),
        "world_col_box_count": len(world_col_boxes),
        "spawn_disc_clear": True,
        "entry_discs_clear": True,
        "portals": portal_checks,
        "out_scene_glb": None if out_scene_glb is None else str(out_scene_glb),
    }
    if out_receipt_json is not None:
        rp = Path(out_receipt_json)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")
    return receipt


def _run_blender_room_capture(args):
    import bpy
    from mathutils import Matrix, Vector

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    # RUB (+X right, +Y up, +Z back) -> Blender (+X right, +Y forward = -Z_rub, +Z up = +Y_rub)
    for pl in spec["module_placements"]:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(Path(pl["glb"]).resolve()))
        imported = [o for o in bpy.data.objects if o not in before]
        px, py, pz = [float(v) for v in pl["position_rub_m"]]
        yaw_rad = math.radians(float(pl.get("yaw_deg", 0.0)))

        root_empty = bpy.data.objects.new(f"inst_{pl['instance_id']}", None)
        scene.collection.objects.link(root_empty)
        for obj in imported:
            if obj.parent is None:
                obj.parent = root_empty
            name_s = str(obj.name or "")
            if (
                name_s.endswith("_COL")
                or "_COL_" in name_s
                or "_COL." in name_s
                or bool(obj.get("collision_hull", False))
            ):
                obj.hide_render = True

        root_empty.location = Vector((px, -pz, py))
        root_empty.rotation_mode = "XYZ"
        root_empty.rotation_euler = (0.0, 0.0, yaw_rad)

    bpy.context.view_layer.update()

    if args.blender_out_glb:
        out_g = Path(args.blender_out_glb).resolve()
        out_g.parent.mkdir(parents=True, exist_ok=True)
        _room_kw = {
            "filepath": str(out_g),
            "export_format": "GLB",
            "export_animations": False,
        }
        _scene_meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        if "export_tangents" in bpy.ops.export_scene.gltf.get_rna_type().properties and any(
            len(o.data.uv_layers) > 0 for o in _scene_meshes
        ) and all(
            all(len(p.vertices) <= 4 for p in o.data.polygons) for o in _scene_meshes if len(o.data.uv_layers) > 0
        ):
            _room_kw["export_tangents"] = True
        bpy.ops.export_scene.gltf(**_room_kw)

    if args.render_dir:
        rdir = Path(args.render_dir).resolve()
        rdir.mkdir(parents=True, exist_ok=True)

        # Balanced interior diffuse point lights so Cycles/EEVEE has uniform bounce without harsh glare
        lo = spec["interior_bounds_rub"]["min"]
        hi = spec["interior_bounds_rub"]["max"]
        cx_m = 0.5 * (float(lo[0]) + float(hi[0]))
        cz_m = 0.5 * (float(lo[2]) + float(hi[2]))
        fy = float(spec["floor_elevation_m"])
        for l_idx, (lx, lz) in enumerate(
            ((cx_m - 0.9, cz_m - 0.9), (cx_m + 0.9, cz_m - 0.9), (cx_m - 0.9, cz_m + 0.9), (cx_m + 0.9, cz_m + 0.9))
        ):
            ldata = bpy.data.lights.new(name=f"RoomFill_{l_idx}", type="POINT")
            ldata.energy = 65.0
            ldata.shadow_soft_size = 0.65
            lobj = bpy.data.objects.new(name=f"RoomFill_{l_idx}", object_data=ldata)
            scene.collection.objects.link(lobj)
            lobj.location = Vector((lx, -lz, fy + 2.05))

        intr = spec["capture_trajectory"]["camera_intrinsics"]
        cam_data = bpy.data.cameras.new(name="CaptureCam")
        cam_data.sensor_fit = "HORIZONTAL"
        cam_data.sensor_width = float(intr["sensor_width_mm"])
        cam_data.lens = float(intr["focal_mm"])
        cam_obj = bpy.data.objects.new("CaptureCam", cam_data)
        scene.collection.objects.link(cam_obj)
        scene.camera = cam_obj

        avail_engines = {
            it.identifier for it in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items
        }
        req_engine = str(args.engine)
        if req_engine == "EEVEE":
            req_engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in avail_engines else "BLENDER_EEVEE"
        scene.render.engine = req_engine if req_engine in avail_engines else "CYCLES"
        if scene.render.engine == "CYCLES":
            scene.cycles.samples = int(args.samples)
            scene.cycles.device = "CPU" if args.cycles_cpu else "GPU"

        scale_pct = max(10, min(100, int(args.res_percent)))
        scene.render.resolution_x = int(intr["width"])
        scene.render.resolution_y = int(intr["height"])
        scene.render.resolution_percentage = scale_pct
        scene.render.image_settings.file_format = "PNG"

        # Basis conversion RUB -> Blender world: P_bl = B * P_rub where B = [[1,0,0],[0,0,-1],[0,1,0]]
        # Camera local axes in Blender match RUB (+X right, +Y up, -Z view)!
        b_mat = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))
        poses = spec["capture_trajectory"]["capture_json"]["poses"]
        limit = len(poses) if args.max_frames <= 0 else min(len(poses), int(args.max_frames))
        for pose in poses[:limit]:
            c = pose["c2w"]
            c2w_3 = Matrix(
                (
                    (float(c[0]), float(c[1]), float(c[2])),
                    (float(c[4]), float(c[5]), float(c[6])),
                    (float(c[8]), float(c[9]), float(c[10])),
                )
            )
            r_bl = b_mat @ c2w_3
            t_bl = b_mat @ Vector((float(c[3]), float(c[7]), float(c[11])))
            m4 = Matrix(
                (
                    (r_bl[0][0], r_bl[0][1], r_bl[0][2], t_bl[0]),
                    (r_bl[1][0], r_bl[1][1], r_bl[1][2], t_bl[1]),
                    (r_bl[2][0], r_bl[2][1], r_bl[2][2], t_bl[2]),
                    (0.0, 0.0, 0.0, 1.0),
                )
            )
            cam_obj.matrix_world = m4
            bpy.context.view_layer.update()
            scene.render.filepath = str(rdir / pose["name"])
            bpy.ops.render.render(write_still=True)


def build_arg_parser():
    ap = argparse.ArgumentParser(
        description="Deterministically assemble modular room.spec.json, check _COL clearances, and render capture views."
    )
    ap.add_argument("--spec", required=True, help="Input room.spec.json path.")
    ap.add_argument("--out-scene-glb", default=None, help="Output pure-Python RUB assembled room GLB.")
    ap.add_argument("--blender-out-glb", default=None, help="Output Blender-assembled RUB room GLB.")
    ap.add_argument("--render-dir", default=None, help="Optional output directory for synthetic PNG frames.")
    ap.add_argument("--blender-exe", default=None, help="Optional Blender 5.2/5.3 executable to invoke headlessly.")
    ap.add_argument("--engine", default="EEVEE", choices=("CYCLES", "EEVEE", "BLENDER_WORKBENCH"))
    ap.add_argument("--samples", type=int, default=32, help="Cycles samples per pixel (default: 32; demo uses 128).")
    ap.add_argument("--cycles-cpu", action="store_true", help="Force CPU device when engine is CYCLES.")
    ap.add_argument("--res-percent", type=int, default=100, help="Render resolution percentage (10..100).")
    ap.add_argument("--max-frames", type=int, default=0, help="Render first N frames (0 = all 36).")
    ap.add_argument("--blender-worker-only", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json-out", default=None, help="Output assembly & clearance receipt JSON.")
    return ap


def main(argv=None):
    raw = list(sys.argv if argv is None else argv)
    try:
        import bpy as _bpy_probe

        in_blender = getattr(_bpy_probe, "context", None) is not None
    except ImportError:
        in_blender = False
    if argv is None:
        raw = raw[raw.index("--") + 1 :] if "--" in raw else raw[1:]
    args = build_arg_parser().parse_args(raw)

    if in_blender and args.blender_worker_only:
        _run_blender_room_capture(args)
        print("ASSEMBLE ROOM BLENDER WORKER OK")
        return 0

    receipt = assemble_and_check_room(
        args.spec,
        out_scene_glb=args.out_scene_glb,
        out_receipt_json=args.json_out,
    )

    if in_blender:
        _run_blender_room_capture(args)
    elif args.blender_exe:
        cmd = [
            str(args.blender_exe),
            "--background",
            "--python-exit-code",
            "1",
            "--python",
            str(Path(__file__).resolve()),
            "--",
            "--blender-worker-only",
            "--spec",
            str(args.spec),
            "--engine",
            str(args.engine),
            "--samples",
            str(args.samples),
            "--res-percent",
            str(args.res_percent),
            "--max-frames",
            str(args.max_frames),
        ]
        if args.cycles_cpu:
            cmd.append("--cycles-cpu")
        if args.blender_out_glb:
            cmd.extend(["--blender-out-glb", str(args.blender_out_glb)])
        if args.render_dir:
            cmd.extend(["--render-dir", str(args.render_dir)])
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if proc.returncode != 0:
            raise SystemExit(
                f"ANDON: Blender room assembly failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
            )

    print(
        f"ASSEMBLE ROOM OK: room={receipt['room_id']} modules={receipt['module_count']} "
        f"floor_err={receipt['floor_top_max_err_m']:.6f}m"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
