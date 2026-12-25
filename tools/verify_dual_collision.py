"""Dual-collision co-registration gate between Facet _COL and Charter Worlds room.collision.glb.

Compares a compiled Facet room.spec.json (and its placed modular _COL geometry)
against Charter Worlds' WalkGrid-derived room.collision.glb (cw_schema_version
"1.0": CW_Floor_Nav, CW_Wall_Collider, CW_Spawn, CW_Entry_*, CW_Portal_*), plus
two-room reciprocal transition continuity.

Pure Python + json + math + numpy + scipy.spatial.cKDTree; zero bare asserts,
pure ASCII. Refuses via raise SystemExit("ANDON: ...") so all gates remain
active under python -O.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import assemble_room as ar  # noqa: E402
import kit_prepare as kp  # noqa: E402

MAX_LANDMARK_DRIFT_M = 0.10
MAX_FLOOR_Y_DRIFT_M = 0.04
MAX_CROSS_ROOM_STEP_M = 0.30


def _node_local_mat4(node):
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
    t = np.asarray(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
    q = np.asarray(node.get("rotation", (0.0, 0.0, 0.0, 1.0)), dtype=np.float64)
    s = np.asarray(node.get("scale", (1.0, 1.0, 1.0)), dtype=np.float64)
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n > 1e-12:
        x, y, z, w = x / n, y / n, z / n, w / n
    else:
        x, y, z, w = 0.0, 0.0, 0.0, 1.0
    rot = np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rot * s[np.newaxis, :]
    m[:3, 3] = t
    return m


def _compute_world_mats(doc):
    nodes = doc.get("nodes") or []
    parents = {}
    for idx, nd in enumerate(nodes):
        for ch in nd.get("children") or []:
            parents[int(ch)] = idx
    out = [None] * len(nodes)

    def resolve(i):
        if out[i] is not None:
            return out[i]
        loc = _node_local_mat4(nodes[i])
        p = parents.get(i)
        out[i] = loc if p is None else (resolve(p) @ loc)
        return out[i]

    for idx in range(len(nodes)):
        resolve(idx)
    return out


def _sample_triangles(verts, faces, spacing_m=0.05, *, include_all_verts=True):
    """Deterministically sample surface points across triangle interiors."""
    pts = [verts] if include_all_verts else []
    for tri in faces:
        a, b, c = verts[tri[0]], verts[tri[1]], verts[tri[2]]
        lu = float(np.linalg.norm(b - a))
        lv = float(np.linalg.norm(c - a))
        nu = max(1, min(32, int(math.ceil(lu / float(spacing_m)))))
        nv = max(1, min(32, int(math.ceil(lv / float(spacing_m)))))
        us = np.linspace(0.0, 1.0, nu + 1)
        vs = np.linspace(0.0, 1.0, nv + 1)
        gu, gv = np.meshgrid(us, vs, indexing="ij")
        mask = (gu + gv) <= 1.0 + 1e-9
        u_f = gu[mask][:, None]
        v_f = gv[mask][:, None]
        pts.append(a[None, :] + u_f * (b - a)[None, :] + v_f * (c - a)[None, :])
    if not pts:
        return np.zeros((0, 3), dtype=np.float64)
    return np.vstack(pts)


def _default_readiness_states():
    return {
        "numeric_diagnostics": "passed",
        "captured_reconstruction": "not_evaluated",
        "visual_acceptance": "pending_human_review",
    }


def parse_cw_room_collision_glb(glb_path):
    """Parse Charter Worlds room.collision.glb nodes, markers, and nav/wall meshes."""
    doc, bin_bytes = kp.read_glb(glb_path)
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    worlds = _compute_world_mats(doc)

    root_extras = None
    floor_verts, floor_faces = None, None
    wall_verts, wall_faces = None, None
    markers = {}

    for idx, nd in enumerate(nodes):
        name = str(nd.get("name") or "")
        extras = nd.get("extras") or {}
        wmat = worlds[idx]
        if name.startswith("CW_Room_") or extras.get("cwKind") == "roomRoot":
            root_extras = extras
        elif name == "CW_Floor_Nav" and "mesh" in nd:
            m = meshes[int(nd["mesh"])]
            prim = m["primitives"][0]
            v = kp.read_accessor(doc, bin_bytes, int(prim["attributes"]["POSITION"])).astype(np.float64)
            f = kp._prim_faces(doc, bin_bytes, prim, len(v))
            floor_verts = ar._transform_points(v, wmat)
            floor_faces = f
        elif name == "CW_Wall_Collider" and "mesh" in nd:
            m = meshes[int(nd["mesh"])]
            prim = m["primitives"][0]
            v = kp.read_accessor(doc, bin_bytes, int(prim["attributes"]["POSITION"])).astype(np.float64)
            f = kp._prim_faces(doc, bin_bytes, prim, len(v))
            wall_verts = ar._transform_points(v, wmat)
            wall_faces = f
        elif name.startswith("CW_"):
            markers[name] = {
                "position": [float(wmat[0, 3]), float(wmat[1, 3]), float(wmat[2, 3])],
                "extras": extras,
            }

    if root_extras is None or root_extras.get("cwKind") != "roomRoot":
        raise SystemExit(
            f"ANDON: {glb_path} missing CW_Room_* root node with cwKind == 'roomRoot'"
        )
    schema_ver = root_extras.get("cw_schema_version")
    if schema_ver is not None and schema_ver != "1.0":
        raise SystemExit(
            f"ANDON: {glb_path} unsupported cw_schema_version {schema_ver!r} (expected '1.0')"
        )
    root_extras = dict(root_extras)
    root_extras.setdefault("cw_schema_version", "0.12-compat")
    if floor_verts is None or len(floor_faces) == 0:
        raise SystemExit(f"ANDON: {glb_path} missing non-empty CW_Floor_Nav mesh")
    if wall_verts is None or len(wall_faces) == 0:
        raise SystemExit(f"ANDON: {glb_path} missing non-empty CW_Wall_Collider mesh")

    return {
        "root_extras": root_extras,
        "floor_verts": floor_verts,
        "floor_faces": floor_faces,
        "wall_verts": wall_verts,
        "wall_faces": wall_faces,
        "markers": markers,
    }


def _collect_facet_world_wall_col_points(spec):
    pts = []
    for pl in spec["module_placements"]:
        role = str(pl.get("role") or "structure")
        if role in ("floor", "ceiling"):
            continue
        _rv, _rf, cv, cf, _boxes = ar._extract_module_render_and_col(pl["glb"])
        mat = ar._yaw_deg_matrix_rub(pl.get("yaw_deg", 0.0), pl["position_rub_m"])
        wcv = ar._transform_points(cv, mat)
        pts.append(_sample_triangles(wcv, cf, spacing_m=0.05))
    if not pts:
        raise SystemExit("ANDON: room spec contains zero wall/pillar _COL geometry")
    return np.vstack(pts)


def check_single_room_coregistration(
    spec_path,
    cw_collision_glb_path,
    *,
    max_wall_p90_m=MAX_LANDMARK_DRIFT_M,
    max_landmark_drift_m=MAX_LANDMARK_DRIFT_M,
    max_floor_y_drift_m=MAX_FLOOR_Y_DRIFT_M,
):
    """Compare Facet room.spec.json _COL geometry against Charter Worlds room.collision.glb."""
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    cw = parse_cw_room_collision_glb(cw_collision_glb_path)

    if cw["root_extras"].get("roomId") != spec["room_id"]:
        raise SystemExit(
            f"ANDON: roomId mismatch between spec ({spec['room_id']!r}) and "
            f"room.collision.glb ({cw['root_extras'].get('roomId')!r})"
        )

    fy = float(spec["floor_elevation_m"])
    cell_m = float(cw["root_extras"].get("cellSizeMeters", 0.10))
    if abs(cell_m - float(spec.get("walkgrid_cell_m", 0.10))) > 1e-3:
        raise SystemExit(
            f"ANDON: WalkGrid cellSizeMeters {cell_m:.4f} != spec {spec.get('walkgrid_cell_m', 0.10):.4f}"
        )

    # 1. Floor elevation co-registration
    floor_samples = _sample_triangles(cw["floor_verts"], cw["floor_faces"], spacing_m=0.10)
    floor_y_med = float(np.median(floor_samples[:, 1]))
    floor_y_p95_err = float(np.quantile(np.abs(floor_samples[:, 1] - fy), 0.95))
    if abs(floor_y_med - fy) > float(max_floor_y_drift_m) or floor_y_p95_err > float(max_floor_y_drift_m):
        raise SystemExit(
            f"ANDON: CW_Floor_Nav elevation drift exceeds {float(max_floor_y_drift_m):.3f} m "
            f"(spec_y={fy:.4f}, cw_median_y={floor_y_med:.4f}, p95_err={floor_y_p95_err:.4f})"
        )

    # 2. CW_Wall_Collider vs Facet interior _COL surface co-registration
    facet_wall_pts = _collect_facet_world_wall_col_points(spec)
    facet_tree = cKDTree(facet_wall_pts[:, [0, 2]])
    cw_wall_samples = _sample_triangles(cw["wall_verts"], cw["wall_faces"], spacing_m=0.08)
    # Filter CW_Wall_Collider samples inside room outer envelope (excluding open doorway threshold cutout border if outside)
    ilo = np.asarray(spec["interior_bounds_rub"]["min"], dtype=np.float64) - 0.55
    ihi = np.asarray(spec["interior_bounds_rub"]["max"], dtype=np.float64) + 0.55
    in_env = (
        (cw_wall_samples[:, 0] >= ilo[0])
        & (cw_wall_samples[:, 0] <= ihi[0])
        & (cw_wall_samples[:, 2] >= ilo[2])
        & (cw_wall_samples[:, 2] <= ihi[2])
    )
    cw_wall_env = cw_wall_samples[in_env]
    if len(cw_wall_env) == 0:
        raise SystemExit("ANDON: CW_Wall_Collider has zero vertices inside room envelope")
    dists_w, _ = facet_tree.query(cw_wall_env[:, [0, 2]], k=1)
    wall_p50 = float(np.median(dists_w))
    wall_p90 = float(np.quantile(dists_w, 0.90))
    if wall_p90 > float(max_wall_p90_m) + 1e-6:
        raise SystemExit(
            f"ANDON: CW_Wall_Collider vs Facet _COL p90 XZ drift {wall_p90:.4f} m > "
            f"tolerance {float(max_wall_p90_m):.4f} m"
        )

    floor_xz_tree = cKDTree(floor_samples[:, [0, 2]])
    wall_xz_tree = cKDTree(cw_wall_samples[:, [0, 2]])

    tri_v = cw["wall_verts"][cw["wall_faces"]]
    tri_ymin = np.min(tri_v[:, :, 1], axis=1)
    tri_ymax = np.max(tri_v[:, :, 1], axis=1)
    head_mask = (tri_ymax >= fy + 0.05) & (tri_ymin <= fy + ar.PLAYER_CAPSULE_HEIGHT_M)
    head_faces = cw["wall_faces"][head_mask]
    head_wall_samples = _sample_triangles(
        cw["wall_verts"], head_faces, spacing_m=0.04, include_all_verts=False
    )
    head_wall_xz_tree = cKDTree(head_wall_samples[:, [0, 2]]) if len(head_wall_samples) > 0 else None

    # 3. CW_Spawn marker co-registration + walkability
    if "CW_Spawn" not in cw["markers"]:
        raise SystemExit("ANDON: room.collision.glb missing CW_Spawn marker")
    cw_sp = np.asarray(cw["markers"]["CW_Spawn"]["position"], dtype=np.float64)
    sp_ref = np.asarray(spec["spawn_pose"]["position"], dtype=np.float64)
    sp_drift_xz = float(math.hypot(cw_sp[0] - sp_ref[0], cw_sp[2] - sp_ref[2]))
    sp_drift_y = abs(float(cw_sp[1]) - fy)
    if sp_drift_xz > float(max_landmark_drift_m) or sp_drift_y > float(max_floor_y_drift_m) + 0.05:
        raise SystemExit(
            f"ANDON: CW_Spawn drift (xz={sp_drift_xz:.4f} m, dy={sp_drift_y:.4f} m) exceeds tolerance"
        )
    sp_floor_d, _ = floor_xz_tree.query(cw_sp[[0, 2]], k=1)
    sp_wall_d, _ = wall_xz_tree.query(cw_sp[[0, 2]], k=1)
    if float(sp_floor_d) > 0.12 or float(sp_wall_d) < 0.22:
        raise SystemExit(
            f"ANDON: CW_Spawn not situated on clear walkable CW_Floor_Nav "
            f"(floor_dist={float(sp_floor_d):.4f} m, wall_dist={float(sp_wall_d):.4f} m)"
        )

    # 4. CW_Entry_* markers
    entry_reports = {}
    for from_room, ep in (spec.get("entry_poses") or {}).items():
        m_name = f"CW_Entry_{from_room}"
        if m_name not in cw["markers"]:
            raise SystemExit(f"ANDON: room.collision.glb missing expected {m_name} marker")
        cw_ep = np.asarray(cw["markers"][m_name]["position"], dtype=np.float64)
        ep_ref = np.asarray(ep["position"], dtype=np.float64)
        ep_xz = float(math.hypot(cw_ep[0] - ep_ref[0], cw_ep[2] - ep_ref[2]))
        if ep_xz > float(max_landmark_drift_m):
            raise SystemExit(
                f"ANDON: {m_name} XZ drift {ep_xz:.4f} m > {float(max_landmark_drift_m):.4f} m"
            )
        ep_fd, _ = floor_xz_tree.query(cw_ep[[0, 2]], k=1)
        ep_wd, _ = wall_xz_tree.query(cw_ep[[0, 2]], k=1)
        if float(ep_fd) > 0.12 or float(ep_wd) < 0.22:
            raise SystemExit(
                f"ANDON: {m_name} obstructed or off CW_Floor_Nav "
                f"(floor_dist={float(ep_fd):.4f} m, wall_dist={float(ep_wd):.4f} m)"
            )
        entry_reports[from_room] = {
            "xz_drift_m": round(ep_xz, 6),
            "wall_clearance_m": round(float(ep_wd), 6),
        }

    # 5. CW_Portal_* markers & walkable doorway approach pad
    portal_reports = {}
    for exit_id, pinfo in (spec.get("portals") or {}).items():
        m_name = f"CW_Portal_{exit_id}"
        if m_name not in cw["markers"]:
            raise SystemExit(f"ANDON: room.collision.glb missing expected {m_name} marker")
        m_rec = cw["markers"][m_name]
        cw_pp = np.asarray(m_rec["position"], dtype=np.float64)
        pp_ref = np.asarray(pinfo["position"], dtype=np.float64)
        pp_xz = float(math.hypot(cw_pp[0] - pp_ref[0], cw_pp[2] - pp_ref[2]))
        if pp_xz > float(max_landmark_drift_m):
            raise SystemExit(
                f"ANDON: {m_name} XZ drift {pp_xz:.4f} m > {float(max_landmark_drift_m):.4f} m"
            )
        # Verify the interior approach point sits on walkable CW_Floor_Nav and clears CW_Wall_Collider
        app_in = np.asarray(pinfo["approach_in_rub"], dtype=np.float64)
        ap_fd, _ = floor_xz_tree.query(app_in[[0, 2]], k=1)
        ap_wd, _ = wall_xz_tree.query(app_in[[0, 2]], k=1)
        if float(ap_fd) > 0.12 or float(ap_wd) < 0.22:
            raise SystemExit(
                f"ANDON: {m_name} interior approach pad not walkable "
                f"(floor_dist={float(ap_fd):.4f} m, wall_dist={float(ap_wd):.4f} m)"
            )
        # Also check doorway threshold floor and full walk-through capsule sweep against CW_Wall_Collider
        min_passage_clearance_m = None
        if pinfo.get("walk_through_enabled", True):
            dc_fd, _ = floor_xz_tree.query(cw_pp[[0, 2]], k=1)
            if float(dc_fd) > 0.15:
                raise SystemExit(
                    f"ANDON: {m_name} threshold missing walkable CW_Floor_Nav cells (dist={float(dc_fd):.4f} m)"
                )
            if head_wall_xz_tree is not None and "approach_out_rub" in pinfo:
                app_out = np.asarray(pinfo["approach_out_rub"], dtype=np.float64)
                ts = np.linspace(0.0, 1.0, 25)[:, None]
                sweep_xz = app_in[[0, 2]][None, :] * (1.0 - ts) + app_out[[0, 2]][None, :] * ts
                sw_dists, _ = head_wall_xz_tree.query(sweep_xz, k=1)
                min_passage_clearance_m = float(np.min(sw_dists))
                if min_passage_clearance_m < ar.PLAYER_CAPSULE_RADIUS_M - 1e-6:
                    raise SystemExit(
                        f"ANDON: CW_Wall_Collider blocks walk-through passage for {m_name} "
                        f"(min_headroom_clearance={min_passage_clearance_m:.4f} m < "
                        f"{ar.PLAYER_CAPSULE_RADIUS_M:.4f} m)"
                    )
        portal_reports[exit_id] = {
            "xz_drift_m": round(pp_xz, 6),
            "target_room_id": m_rec["extras"].get("targetRoomId"),
            "approach_wall_clearance_m": round(float(ap_wd), 6),
            "passage_min_wall_clearance_m": (
                round(min_passage_clearance_m, 6) if min_passage_clearance_m is not None else None
            ),
        }

    return {
        "room_id": spec["room_id"],
        "cw_schema_version": cw["root_extras"]["cw_schema_version"],
        "cell_size_m": round(cell_m, 4),
        "floor_elevation_spec_m": round(fy, 6),
        "floor_elevation_cw_median_m": round(floor_y_med, 6),
        "floor_elevation_p95_err_m": round(floor_y_p95_err, 6),
        "wall_xz_p50_drift_m": round(wall_p50, 6),
        "wall_xz_p90_drift_m": round(wall_p90, 6),
        "spawn_xz_drift_m": round(sp_drift_xz, 6),
        "entries": entry_reports,
        "portals": portal_reports,
        "readiness_states": _default_readiness_states(),
    }


def check_two_room_coregistration(
    spec_a_path,
    cw_col_a_path,
    spec_b_path,
    cw_col_b_path,
    *,
    max_wall_p90_m=MAX_LANDMARK_DRIFT_M,
    max_landmark_drift_m=MAX_LANDMARK_DRIFT_M,
):
    """Run single-room co-registration on both rooms plus bidirectional portal/entry graph checks."""
    rep_a = check_single_room_coregistration(
        spec_a_path,
        cw_col_a_path,
        max_wall_p90_m=max_wall_p90_m,
        max_landmark_drift_m=max_landmark_drift_m,
    )
    rep_b = check_single_room_coregistration(
        spec_b_path,
        cw_col_b_path,
        max_wall_p90_m=max_wall_p90_m,
        max_landmark_drift_m=max_landmark_drift_m,
    )

    spec_a = json.loads(Path(spec_a_path).read_text(encoding="utf-8"))
    spec_b = json.loads(Path(spec_b_path).read_text(encoding="utf-8"))
    id_a = spec_a["room_id"]
    id_b = spec_b["room_id"]

    shared_exits = sorted(set(spec_a["portals"].keys()) & set(spec_b["portals"].keys()))
    if not shared_exits:
        raise SystemExit(f"ANDON: rooms {id_a!r} and {id_b!r} share zero portal exit IDs")

    for ex in shared_exits:
        pa = np.asarray(spec_a["portals"][ex]["position"], dtype=np.float64)
        pb = np.asarray(spec_b["portals"][ex]["position"], dtype=np.float64)
        portal_shared_xz = float(math.hypot(pa[0] - pb[0], pa[2] - pb[2]))
        if portal_shared_xz > float(max_landmark_drift_m):
            raise SystemExit(
                f"ANDON: shared portal {ex!r} XZ coordinates diverge across rooms ({portal_shared_xz:.4f} m)"
            )
        if rep_a["portals"][ex]["target_room_id"] != id_b:
            raise SystemExit(
                f"ANDON: room {id_a!r} CW_Portal_{ex} targetRoomId != {id_b!r}"
            )
        if rep_b["portals"][ex]["target_room_id"] != id_a:
            raise SystemExit(
                f"ANDON: room {id_b!r} CW_Portal_{ex} targetRoomId != {id_a!r}"
            )

    if id_b not in rep_a["entries"] or id_a not in rep_b["entries"]:
        raise SystemExit("ANDON: missing reciprocal CW_Entry_* arrival markers across connected rooms")

    step_dy = abs(float(rep_a["floor_elevation_cw_median_m"]) - float(rep_b["floor_elevation_cw_median_m"]))
    if step_dy > MAX_CROSS_ROOM_STEP_M + 1e-4:
        raise SystemExit(
            f"ANDON: cross-room CW_Floor_Nav step {step_dy:.4f} m exceeds {MAX_CROSS_ROOM_STEP_M:.2f} m"
        )

    return {
        "ok": True,
        "shared_exits": shared_exits,
        "cross_room_floor_step_m": round(step_dy, 6),
        "readiness_states": _default_readiness_states(),
        "room_a": rep_a,
        "room_b": rep_b,
    }


def build_arg_parser():
    ap = argparse.ArgumentParser(
        description="Check dual-collision co-registration between Facet _COL and Charter Worlds room.collision.glb."
    )
    ap.add_argument("--spec-a", required=True, help="Room A room.spec.json path.")
    ap.add_argument("--cw-collision-a", required=True, help="Room A Charter Worlds room.collision.glb path.")
    ap.add_argument("--spec-b", default=None, help="Optional Room B room.spec.json path for two-room check.")
    ap.add_argument(
        "--cw-collision-b",
        default=None,
        help="Optional Room B Charter Worlds room.collision.glb path for two-room check.",
    )
    ap.add_argument("--max-wall-p90-m", type=float, default=MAX_LANDMARK_DRIFT_M)
    ap.add_argument("--max-landmark-drift-m", type=float, default=MAX_LANDMARK_DRIFT_M)
    ap.add_argument("--json-out", default=None, help="Optional JSON certificate output path.")
    return ap


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    if bool(args.spec_b) != bool(args.cw_collision_b):
        raise SystemExit("ANDON: --spec-b and --cw-collision-b must be provided together")

    if args.spec_b:
        rep = check_two_room_coregistration(
            args.spec_a,
            args.cw_collision_a,
            args.spec_b,
            args.cw_collision_b,
            max_wall_p90_m=args.max_wall_p90_m,
            max_landmark_drift_m=args.max_landmark_drift_m,
        )
        summary = (
            f"DUAL COLLISION COREGISTRATION OK: rooms={rep['room_a']['room_id']},{rep['room_b']['room_id']} "
            f"wall_p90=({rep['room_a']['wall_xz_p90_drift_m']:.4f}m,{rep['room_b']['wall_xz_p90_drift_m']:.4f}m)"
        )
    else:
        rep = check_single_room_coregistration(
            args.spec_a,
            args.cw_collision_a,
            max_wall_p90_m=args.max_wall_p90_m,
            max_landmark_drift_m=args.max_landmark_drift_m,
        )
        summary = (
            f"DUAL COLLISION COREGISTRATION OK: room={rep['room_id']} "
            f"wall_p90={rep['wall_xz_p90_drift_m']:.4f}m"
        )

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, indent=2) + "\n", encoding="ascii")

    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
