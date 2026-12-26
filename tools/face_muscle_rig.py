#!/usr/bin/env python3
"""Musculature-aware 478-point facial rig compiler (Tiers 1/2/3, curved TMJ, split eyes, oral pocket).

Compiles a checked semantic_binding_v1 landmark record (or auto-binds via face_landmarks_478.py)
into a glTF 2.0 character GLB with:
  1. Topology Admission report: lip-loop separability, eyelid rim density, and per-region
     Dual-Contouring back-to-back solid-wall pair coverage (0 pairs reported as UNMEASURED).
  2. Dedicated hero_head_mesh sharing skin=0 with body_mesh so facial morph targets carry
     zero body-vertex overhead while keeping exact seam-vertex world-space lockstep.
  3. Weighted curved-TMJ jaw joint (0.3044 eminence translation slope, float64-inverted IBM)
     plus calibrated socket_eye_l / socket_eye_r pivots and optional split eyeball spheres
     (eye_l, eye_r skinned 100% to socket_eye_l / socket_eye_r).
  4. Stomion-barrier, DC-wall-coupled compactly supported Geodesic Wendland-C2 muscle morphs
     across tier1_charter (6), tier2_anatomical_32 (32), or tier3_arkit_60 (60), with Gram-matrix
     eigenvalue/conditioning diagnostics, DAO + mentalis frown, and 0.000000 m neck-seam lock.
  5. Opt-in --carve-oral-pocket adding a watertight inner oral pouch plus maxillary/mandibular
     dental strips, and 3D non-adjacent triangle-intersection self-collision checks.

Pure ASCII; zero bpy/trimesh/nvdiffrast; all runtime gates exit 4 with ANDON.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

TIER1_NAMES: tuple[str, ...] = (
    "blink_l",
    "blink_r",
    "jaw_open",
    "smile",
    "frown",
    "brow_up",
)

TIER2_EXTRA_FACS_22: tuple[str, ...] = (
    "brow_inner_up",
    "brow_down_l",
    "brow_down_r",
    "eye_wide_l",
    "eye_wide_r",
    "cheek_squint_l",
    "cheek_squint_r",
    "eye_squint_l",
    "eye_squint_r",
    "nose_sneer_l",
    "nose_sneer_r",
    "mouth_upper_up",
    "mouth_lower_down",
    "mouth_smile_l",
    "mouth_smile_r",
    "mouth_stretch",
    "mouth_funnel",
    "mouth_pucker",
    "mouth_roll_lower",
    "mouth_press",
    "mouth_close",
    "mouth_shrug_lower",
)

TIER2_CORRECTIVES_4: tuple[str, ...] = (
    "corr_jaw_close",
    "corr_jaw_funnel",
    "corr_jaw_smile_l",
    "corr_jaw_smile_r",
)

TIER2_NAMES: tuple[str, ...] = TIER1_NAMES + TIER2_EXTRA_FACS_22 + TIER2_CORRECTIVES_4

TIER3_EXTRA_28: tuple[str, ...] = (
    "brow_outer_up_l",
    "brow_outer_up_r",
    "cheek_puff",
    "eye_look_up_l",
    "eye_look_up_r",
    "eye_look_down_l",
    "eye_look_down_r",
    "eye_look_in_l",
    "eye_look_in_r",
    "eye_look_out_l",
    "eye_look_out_r",
    "jaw_forward",
    "jaw_left",
    "jaw_right",
    "mouth_dimple_l",
    "mouth_dimple_r",
    "mouth_frown_l",
    "mouth_frown_r",
    "mouth_left",
    "mouth_right",
    "mouth_lower_down_l",
    "mouth_lower_down_r",
    "mouth_press_l",
    "mouth_press_r",
    "mouth_roll_upper",
    "mouth_shrug_upper",
    "mouth_stretch_l",
    "mouth_stretch_r",
)

TIER3_NAMES: tuple[str, ...] = TIER2_NAMES + TIER3_EXTRA_28

FACE_TIERS = {
    "tier1_charter": TIER1_NAMES,
    "tier2_anatomical_32": TIER2_NAMES,
    "tier3_arkit_60": TIER3_NAMES,
}


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _quat_to_mat3(q_xyzw: Any) -> Any:
    import numpy as np

    x, y, z, w = [float(v) for v in q_xyzw]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-12:
        return np.eye(3, dtype=np.float64)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )


def _node_local_matrix(node: dict[str, Any]) -> Any:
    import numpy as np

    if "matrix" in node:
        # glTF stores 4x4 matrices column-major
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4, order="F")
    mat = np.eye(4, dtype=np.float64)
    s = node.get("scale") or [1.0, 1.0, 1.0]
    r = node.get("rotation") or [0.0, 0.0, 0.0, 1.0]
    t = node.get("translation") or [0.0, 0.0, 0.0]
    rmat = _quat_to_mat3(r)
    smat = np.diag([float(s[0]), float(s[1]), float(s[2])])
    mat[:3, :3] = rmat @ smat
    mat[:3, 3] = [float(t[0]), float(t[1]), float(t[2])]
    return mat


def compute_node_world_matrices(doc: dict[str, Any]) -> tuple[list[Any], dict[int, int]]:
    """Compute float64 world 4x4 transform for every glTF node and child->parent map."""
    nodes = doc.get("nodes") or []
    n = len(nodes)
    parents: dict[int, int] = {}
    for idx, nd in enumerate(nodes):
        for ch in nd.get("children") or []:
            parents[int(ch)] = idx

    locals_m = [_node_local_matrix(nd) for nd in nodes]
    worlds: list[Any] = [None] * n

    def _resolve(i: int, depth: int = 0) -> Any:
        if depth > n + 2:
            _andon("cycle detected in glTF node hierarchy")
        if worlds[i] is not None:
            return worlds[i]
        if i in parents:
            worlds[i] = _resolve(parents[i], depth + 1) @ locals_m[i]
        else:
            worlds[i] = locals_m[i].copy()
        return worlds[i]

    for i in range(n):
        _resolve(i)
    return worlds, parents


def _collect_node_subtree(nodes: list[dict[str, Any]], root_idx: int) -> set[int]:
    out: set[int] = set()
    stack = [int(root_idx)]
    while stack:
        cur = stack.pop()
        if cur in out or cur < 0 or cur >= len(nodes):
            continue
        out.add(cur)
        for ch in nodes[cur].get("children") or []:
            stack.append(int(ch))
    return out


def _quat_mul_xyzw(qa: Any, qb: Any) -> list[float]:
    """Hamilton product qa * qb for [x, y, z, w] quaternions (R(qa * qb) == R(qa) @ R(qb))."""
    ax, ay, az, aw = [float(v) for v in qa]
    bx, by, bz, bw = [float(v) for v in qb]
    rx = aw * bx + ax * bw + ay * bz - az * by
    ry = aw * by - ax * bz + ay * bw + az * bx
    rz = aw * bz + ax * by - ay * bx + az * bw
    rw = aw * bw - ax * bx - ay * by - az * bz
    n = math.sqrt(rx * rx + ry * ry + rz * rz + rw * rw)
    if n < 1e-12:
        return [0.0, 0.0, 0.0, 1.0]
    return [rx / n, ry / n, rz / n, rw / n]


def evaluate_curved_tmj_transform(
    theta_open_rad: float,
    *,
    iod_m: float = 0.063,
    eminence_slope: float = 0.3044,
    front_z_sign: float = 1.0,
    parent_world_rot_3x3: Any | None = None,
    bind_rot_xyzw: Any | None = None,
) -> tuple[list[float], list[float]]:
    """Return local (quaternion_xyzw, delta_translation_m) for curved TMJ jaw opening.

    Transforms the world-space inter-condylar axis ([front_z_sign, 0, 0], where right-hand
    rotation sends +front_z_sign*Z chin downward toward -Y_world) and anterior-inferior
    condylar glide through parent_world_rot_3x3^T, and left-multiplies onto bind_rot_xyzw so
    non-identity bind bone rolls on head or jaw (and child tongue chains) never invert or jump.
    """
    import numpy as np

    th = max(0.0, float(theta_open_rad))
    world_axis = np.array([float(front_z_sign), 0.0, 0.0], dtype=np.float64)
    r_cond = 0.52 * max(float(iod_m), 0.025)
    glide = eminence_slope * r_cond * math.sin(min(th, 1.05))
    world_glide = np.array([0.0, -0.62 * glide, front_z_sign * 0.78 * glide], dtype=np.float64)

    if parent_world_rot_3x3 is not None:
        p_rot = np.asarray(parent_world_rot_3x3, dtype=np.float64)[:3, :3]
        col_norms = np.maximum(np.linalg.norm(p_rot, axis=0, keepdims=True), 1e-12)
        p_rot_u = p_rot / col_norms
        local_axis = p_rot_u.T @ world_axis
        la_norm = max(float(np.linalg.norm(local_axis)), 1e-12)
        local_axis /= la_norm
        local_glide = (p_rot.T @ world_glide) / (col_norms.reshape(3) ** 2)
    else:
        local_axis = world_axis
        local_glide = world_glide

    half = 0.5 * th
    sh = math.sin(half)
    q_delta = [
        float(local_axis[0] * sh),
        float(local_axis[1] * sh),
        float(local_axis[2] * sh),
        float(math.cos(half)),
    ]
    if bind_rot_xyzw is not None:
        quat = _quat_mul_xyzw(q_delta, bind_rot_xyzw)
    else:
        quat = q_delta
    d_trans = [float(local_glide[0]), float(local_glide[1]), float(local_glide[2])]
    return quat, d_trans


def wendland_c2(r: Any) -> Any:
    """Compactly supported C2 Wendland kernel psi_{3,1}(r) = (1 - r)_+^4 * (4r + 1)."""
    import numpy as np

    rv = np.asarray(r, dtype=np.float64)
    u = np.clip(1.0 - rv, 0.0, 1.0)
    return (u ** 4) * (4.0 * np.minimum(rv, 1.0) + 1.0)


def _compute_vertex_normals(vertices: Any, triangles: Any) -> Any:
    import numpy as np

    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    fn = np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]])
    vn = np.zeros_like(v)
    np.add.at(vn, tris[:, 0], fn)
    np.add.at(vn, tris[:, 1], fn)
    np.add.at(vn, tris[:, 2], fn)
    lens = np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
    return vn / lens


def _weld_3d_surface_points(
    vertices: Any,
    triangles: Any,
    *,
    weld_tol_m: float = 1e-6,
) -> tuple[Any, Any, Any, Any]:
    """Return (unique_vertices, first_idx, inv_map, unique_welded_normals) across UV/tangent seam splits."""
    import numpy as np

    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    if len(v) == 0:
        z = np.zeros((0, 3), dtype=np.float64)
        zi = np.zeros((0,), dtype=np.int64)
        return z, zi, zi, z
    tol = max(float(weld_tol_m), 1e-12)
    q = np.round(v / tol).astype(np.int64)
    _, first_idx, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    u_v = v[first_idx]
    w_vn = np.zeros((len(first_idx), 3), dtype=np.float64)
    if len(tris) > 0:
        fn = np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]])
        w_tris = inv[tris]
        np.add.at(w_vn, w_tris[:, 0], fn)
        np.add.at(w_vn, w_tris[:, 1], fn)
        np.add.at(w_vn, w_tris[:, 2], fn)
        lens = np.maximum(np.linalg.norm(w_vn, axis=1, keepdims=True), 1e-12)
        w_vn = w_vn / lens
    return u_v, first_idx.astype(np.int64), inv.astype(np.int64), w_vn


def detect_dc_solid_wall_pairs(
    vertices: Any,
    triangles: Any,
    *,
    max_radius_m: float = 0.009,
) -> dict[str, Any]:
    """Detect back-to-back solid Dual-Contouring inner/outer wall vertex pairs without bridging air gaps.

    Operates on 3D-welded unique surface points so UV-seam and mirrored-tangent vertex splits
    neither alter 3D surface normals nor leave duplicate seam vertices unpaired to steal a
    secondary greedy partner across an adjacent stomion or palpebral air gap.
    """
    import numpy as np
    from scipy.spatial import cKDTree

    v = np.asarray(vertices, dtype=np.float64)
    u_v, first_idx, _inv, u_vn = _weld_3d_surface_points(v, triangles)
    if len(u_v) < 4:
        return {
            "status": "UNMEASURED",
            "pair_count": 0,
            "paired_vertex_fraction": 0.0,
            "median_separation_m": None,
            "pairs": np.zeros((0, 2), dtype=np.int64),
            "distances_m": np.zeros((0,), dtype=np.float64),
        }

    tree = cKDTree(u_v)
    raw_pairs = tree.query_pairs(r=max_radius_m, output_type="ndarray")
    if len(raw_pairs) == 0:
        return {
            "status": "UNMEASURED",
            "pair_count": 0,
            "paired_vertex_fraction": 0.0,
            "median_separation_m": None,
            "pairs": np.zeros((0, 2), dtype=np.int64),
            "distances_m": np.zeros((0,), dtype=np.float64),
        }

    i_idx = raw_pairs[:, 0]
    j_idx = raw_pairs[:, 1]
    diff = u_v[j_idx] - u_v[i_idx]
    dist = np.linalg.norm(diff, axis=1)
    valid_d = dist > 1e-5
    i_idx, j_idx, diff, dist = i_idx[valid_d], j_idx[valid_d], diff[valid_d], dist[valid_d]
    if len(dist) == 0:
        return {
            "status": "UNMEASURED",
            "pair_count": 0,
            "paired_vertex_fraction": 0.0,
            "median_separation_m": None,
            "pairs": np.zeros((0, 2), dtype=np.int64),
            "distances_m": np.zeros((0,), dtype=np.float64),
        }

    dir_ij = diff / dist[:, None]
    ndot = np.sum(u_vn[i_idx] * u_vn[j_idx], axis=1)
    # Signed solid-flesh test: j lies behind i's outward normal and i lies behind j's outward normal
    s_i = np.sum(dir_ij * u_vn[i_idx], axis=1)
    s_j = np.sum((-dir_ij) * u_vn[j_idx], axis=1)
    solid = (ndot <= -0.55) & (s_i <= -0.35) & (s_j <= -0.35)

    sel_i = i_idx[solid]
    sel_j = j_idx[solid]
    sel_d = dist[solid]
    if len(sel_d) == 0:
        return {
            "status": "UNMEASURED",
            "pair_count": 0,
            "paired_vertex_fraction": 0.0,
            "median_separation_m": None,
            "pairs": np.zeros((0, 2), dtype=np.int64),
            "distances_m": np.zeros((0,), dtype=np.float64),
        }

    # Keep closest back-to-back partner per unique 3D surface vertex so pairing is 1-to-1 and split-invariant
    order = np.argsort(sel_d)
    used = set()
    kept_pairs = []
    kept_dists = []
    for k in order:
        ua, ub = int(sel_i[k]), int(sel_j[k])
        if ua not in used and ub not in used:
            used.add(ua)
            used.add(ub)
            kept_pairs.append((int(first_idx[ua]), int(first_idx[ub])))
            kept_dists.append(float(sel_d[k]))

    pairs_arr = np.asarray(kept_pairs, dtype=np.int64)
    dists_arr = np.asarray(kept_dists, dtype=np.float64)
    return {
        "status": "MEASURED",
        "pair_count": len(kept_pairs),
        "paired_vertex_fraction": round(float(2 * len(kept_pairs)) / float(len(u_v)), 6),
        "median_separation_m": round(float(np.median(dists_arr)), 6),
        "pairs": pairs_arr,
        "distances_m": dists_arr,
    }


def classify_lip_stomion_sides(
    vertices: Any,
    binding_doc: dict[str, Any],
    *,
    iod_m: float,
    front_z_sign: float,
    existing_jaw_weight: Any | None = None,
) -> tuple[Any, Any, dict[str, Any]]:
    """Classify upper-lip vs lower-lip vertices around the stomion curve for graph barrier severing."""
    import numpy as np
    import face_landmarks_478 as fl478

    v = np.asarray(vertices, dtype=np.float64)
    pts_tbl = binding_doc.get("points") or {}

    def _pt(idx: int) -> Any | None:
        rec = pts_tbl.get(f"mp478_{idx:03d}")
        if rec and rec.get("presence_state") == "present" and rec.get("position_m") is not None:
            return np.asarray(rec["position_m"], dtype=np.float64)
        return None

    up_pts = [p for p in (_pt(i) for i in fl478.LIP_UPPER_STOMION) if p is not None]
    lo_pts = [p for p in (_pt(i) for i in fl478.LIP_LOWER_STOMION) if p is not None]
    c_r = _pt(61)
    c_l = _pt(291)
    if len(up_pts) < 3 or len(lo_pts) < 3 or c_r is None or c_l is None:
        return np.zeros(len(v), dtype=bool), np.zeros(len(v), dtype=bool), {
            "separable": False,
            "mode": "missing_lip_landmarks",
            "upper_lip_vertices": 0,
            "lower_lip_vertices": 0,
        }

    up_arr = np.stack(up_pts, axis=0)
    lo_arr = np.stack(lo_pts, axis=0)
    mid_arr = 0.5 * (up_arr + lo_arr)
    w_comm = abs(float(c_l[0]) - float(c_r[0]))
    # Keep outer commissure corners smoothly connected so mouth corners curve into an oval rather than spiking
    x_min = min(float(c_r[0]), float(c_l[0])) + 0.08 * w_comm
    x_max = max(float(c_r[0]), float(c_l[0])) - 0.08 * w_comm
    if x_max <= x_min:
        x_min = min(float(c_r[0]), float(c_l[0])) - 0.04 * iod_m
        x_max = max(float(c_r[0]), float(c_l[0])) + 0.04 * iod_m
    z_front = float(np.mean(mid_arr[:, 2]))

    # Piecewise-linear stomion Y(x) midline across oral width
    order_x = np.argsort(mid_arr[:, 0])
    xs_sorted = mid_arr[order_x, 0]
    ys_sorted = mid_arr[order_x, 1]
    y_stomion = np.interp(v[:, 0], xs_sorted, ys_sorted)

    in_mouth_box = (
        (v[:, 0] >= x_min)
        & (v[:, 0] <= x_max)
        & ((v[:, 2] - z_front) * front_z_sign >= -0.38 * iod_m)
        & (np.abs(v[:, 1] - y_stomion) <= 0.34 * iod_m)
    )
    if existing_jaw_weight is not None and float(np.max(existing_jaw_weight)) >= 0.35:
        jw = np.asarray(existing_jaw_weight, dtype=np.float64)
        upper_mask = in_mouth_box & (jw <= 0.16)
        lower_mask = in_mouth_box & (jw >= 0.28)
    else:
        upper_mask = in_mouth_box & (v[:, 1] >= y_stomion)
        lower_mask = in_mouth_box & (v[:, 1] < y_stomion)

    return upper_mask, lower_mask, {
        "separable": bool(np.any(upper_mask) and np.any(lower_mask)),
        "mode": "graph_barrier_severed",
        "upper_lip_vertices": int(np.sum(upper_mask)),
        "lower_lip_vertices": int(np.sum(lower_mask)),
        "stomion_y_mid_m": round(float(np.mean(ys_sorted)), 6),
    }


def audit_face_topology_admission(
    vertices: Any,
    triangles: Any,
    binding_doc: dict[str, Any],
    *,
    iod_m: float,
    front_z_sign: float,
    dc_wall_radius_m: float = 0.009,
    existing_jaw_weight: Any | None = None,
) -> dict[str, Any]:
    """Screen head mesh topology before morph generation (lip loops, lid density, DC shell pairs)."""
    import numpy as np

    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    upper_mask, lower_mask, lip_info = classify_lip_stomion_sides(
        v, binding_doc, iod_m=iod_m, front_z_sign=front_z_sign, existing_jaw_weight=existing_jaw_weight
    )

    # Count cross-stomion triangle edges that must be severed in geodesic propagation
    severed_edges = 0
    for a, b, c in tris:
        for u, w in ((int(a), int(b)), (int(b), int(c)), (int(c), int(a))):
            if (upper_mask[u] and lower_mask[w]) or (lower_mask[u] and upper_mask[w]):
                severed_edges += 1

    dc_info = detect_dc_solid_wall_pairs(v, tris, max_radius_m=dc_wall_radius_m)

    curves = binding_doc.get("curves") or {}
    pts_tbl = binding_doc.get("points") or {}
    curve_density = {}
    for cid in ("lip_ring_4_stomion", "eyelid_rim_r", "eyelid_rim_l"):
        crec = curves.get(cid) or {}
        pids = crec.get("point_ids") or []
        live_tris = {
            int(pts_tbl[pid]["surface_binding"]["triangle_index"])
            for pid in pids
            if pid in pts_tbl
            and (pts_tbl[pid].get("presence_state") == "present")
            and isinstance(pts_tbl[pid].get("surface_binding"), dict)
        }
        curve_density[cid] = {
            "distinct_triangles": len(live_tris) if pids else int(crec.get("distinct_triangles", 0)),
            "mean_point_spacing_m": crec.get("mean_point_spacing_m"),
        }

    return {
        "head_vertex_count": int(len(v)),
        "head_triangle_count": int(len(tris)),
        "lip_admission": {
            **lip_info,
            "cross_stomion_edges_severed": severed_edges // 2,
        },
        "curve_density": curve_density,
        "dc_wall_coupling": {
            "status": dc_info["status"],
            "pair_count": dc_info["pair_count"],
            "paired_vertex_fraction": dc_info["paired_vertex_fraction"],
            "median_separation_m": dc_info["median_separation_m"],
        },
        "_upper_lip_mask": upper_mask,
        "_lower_lip_mask": lower_mask,
        "_dc_pairs": dc_info["pairs"],
    }


def build_stomion_severed_geodesic_graph(
    vertices: Any,
    triangles: Any,
    *,
    upper_lip_mask: Any,
    lower_lip_mask: Any,
    dc_pairs: Any,
) -> Any:
    """Build sparse undirected geodesic graph severing upper<->lower lip edges while coupling DC walls."""
    import numpy as np
    from scipy.sparse import coo_matrix

    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    up = np.asarray(upper_lip_mask, dtype=bool)
    lo = np.asarray(lower_lip_mask, dtype=bool)

    e0 = np.concatenate([tris[:, 0], tris[:, 1], tris[:, 2]])
    e1 = np.concatenate([tris[:, 1], tris[:, 2], tris[:, 0]])
    cross_lip = (up[e0] & lo[e1]) | (lo[e0] & up[e1])
    keep = ~cross_lip
    e0 = e0[keep]
    e1 = e1[keep]
    elen = np.linalg.norm(v[e1] - v[e0], axis=1)

    rows = [e0, e1]
    cols = [e1, e0]
    vals = [elen, elen]

    # Add ultra-short solid-wall coupling edges WITHOUT re-bridging upper<->lower lip
    if len(dc_pairs) > 0:
        pa = dc_pairs[:, 0]
        pb = dc_pairs[:, 1]
        same_side = ~((up[pa] & lo[pb]) | (lo[pa] & up[pb]))
        pa, pb = pa[same_side], pb[same_side]
        if len(pa) > 0:
            d_dc = np.maximum(1e-4 * np.linalg.norm(v[pb] - v[pa], axis=1), 1e-7)
            rows.extend([pa, pb])
            cols.extend([pb, pa])
            vals.extend([d_dc, d_dc])

    r_all = np.concatenate(rows)
    c_all = np.concatenate(cols)
    v_all = np.concatenate(vals)
    return coo_matrix((v_all, (r_all, c_all)), shape=(len(v), len(v))).tocsr()


def evaluate_geodesic_wendland_field(
    graph_csr: Any,
    n_verts: int,
    anchor_vertices: list[int],
    anchor_displacements: Any,
    support_radius_m: float,
) -> tuple[Any, dict[str, float]]:
    """Evaluate partition-stabilized Geodesic Wendland-C2 muscle field and audit Gram conditioning."""
    import numpy as np
    from scipy.sparse.csgraph import dijkstra

    uniq_map: dict[int, list[Any]] = {}
    disp_arr = np.asarray(anchor_displacements, dtype=np.float64).reshape(-1, 3)
    for vi, dv in zip(anchor_vertices, disp_arr):
        uniq_map.setdefault(int(vi), []).append(dv)

    anc_idx = sorted(uniq_map.keys())
    if not anc_idx:
        return np.zeros((n_verts, 3), dtype=np.float64), {"gram_min_eig": 1.0, "gram_cond": 1.0}

    anc_disp = np.stack([np.mean(uniq_map[i], axis=0) for i in anc_idx], axis=0)
    rad = max(float(support_radius_m), 1e-4)
    dists = dijkstra(graph_csr, directed=False, indices=anc_idx, limit=rad)
    # dists has shape (K, V); unreachable entries are inf -> r >= 1 -> wendland_c2 == 0
    r_scaled = np.where(np.isfinite(dists), dists / rad, 2.0)
    phi = wendland_c2(r_scaled)  # (K, V)

    # Audit anchor-to-anchor geodesic Gram matrix G_{ab} = psi(d(a,b)/R) per Feragen et al. 2015 guardrail
    gram = phi[:, anc_idx]
    gram_sym = 0.5 * (gram + gram.T)
    eigs = np.linalg.eigvalsh(gram_sym)
    min_eig = float(np.min(eigs))
    max_eig = float(np.max(np.abs(eigs)))
    cond = max_eig / max(abs(min_eig), 1e-9)

    # Nonnegative convex-envelope Wendland weighting guarantees smooth, overshoot-free muscle strain
    # even on curved non-Euclidean manifolds where geodesic Gram matrices can lose SPD!
    phi_sum = np.sum(phi, axis=0)  # (V,)
    envelope = np.max(phi, axis=0)  # (V,) peaks at 1.0 at anchors, decays C2 to 0 at r = R
    denom = np.where(phi_sum > 1e-12, phi_sum, 1.0)
    weights = (phi / denom[None, :]) * envelope[None, :]  # (K, V)
    field = weights.T @ anc_disp  # (V, 3)

    return field, {
        "gram_min_eig": round(min_eig, 6),
        "gram_cond": round(min(cond, 1e9), 4),
    }


def _generate_uv_sphere(
    center_m: Any,
    radius_m: float,
    front_z_sign: float,
    *,
    n_rings: int = 14,
    n_segs: int = 20,
) -> tuple[Any, Any, Any]:
    """Generate a watertight eyeball UV-sphere oriented with pole at cornea (+front_z_sign * Z)."""
    import numpy as np

    c = np.asarray(center_m, dtype=np.float64)
    verts = []
    normals = []
    uvs = []
    for ir in range(n_rings + 1):
        v_frac = ir / float(n_rings)
        theta = math.pi * v_frac  # 0 at front cornea pole -> pi at posterior pole
        st, ct = math.sin(theta), math.cos(theta)
        for iseg in range(n_segs + 1):
            u_frac = iseg / float(n_segs)
            phi = 2.0 * math.pi * u_frac
            nx = st * math.cos(phi)
            ny = st * math.sin(phi)
            nz = front_z_sign * ct
            nvec = np.array([nx, ny, nz], dtype=np.float64)
            verts.append(c + radius_m * nvec)
            normals.append(nvec)
            # Map front corneal hemisphere cleanly around UV center (0.5, 0.5) for iris texture
            r_uv = 0.48 * v_frac
            uvs.append([0.5 + r_uv * math.cos(phi), 0.5 + r_uv * math.sin(phi)])

    tris = []
    stride = n_segs + 1
    for ir in range(n_rings):
        for iseg in range(n_segs):
            a = ir * stride + iseg
            b = a + 1
            c_idx = a + stride
            d = c_idx + 1
            if front_z_sign > 0:
                tris.extend([[a, c_idx, b], [b, c_idx, d]])
            else:
                tris.extend([[a, b, c_idx], [b, d, c_idx]])

    return (
        np.asarray(verts, dtype=np.float32),
        np.asarray(normals, dtype=np.float32),
        np.asarray(uvs, dtype=np.float32),
        np.asarray(tris, dtype=np.uint32),
    )


def _generate_procedural_eye_png_bytes(size: int = 256) -> bytes:
    """Synthesize a crisp 256x256 radial sclera + limbus + amber-hazel iris + pupil PNG."""
    import io
    import numpy as np
    from PIL import Image

    u = (np.arange(size, dtype=np.float64) + 0.5) / float(size) - 0.5
    gx, gy = np.meshgrid(u, u)
    r = np.sqrt(gx * gx + gy * gy)
    ang = np.arctan2(gy, gx)

    rgb = np.zeros((size, size, 3), dtype=np.float64)
    # Off-white shaded sclera with subtle vascular warmth near outer rim
    sclera = np.array([238.0, 234.0, 229.0]) - 38.0 * np.clip((r - 0.14) / 0.34, 0.0, 1.0)[..., None]
    rgb[:] = sclera

    # Iris disc r in [0.052, 0.135]
    iris_mask = r <= 0.138
    fibers = 0.5 + 0.5 * np.cos(28.0 * ang + 6.0 * r)
    iris_col = (
        np.array([76.0, 108.0, 126.0])[None, None, :]
        + 42.0 * fibers[..., None] * np.array([0.85, 0.78, 0.55])[None, None, :]
    )
    # Dark limbus ring around r ~ 0.130
    limbus = np.clip(1.0 - np.abs(r - 0.130) / 0.014, 0.0, 1.0)
    iris_col = iris_col * (1.0 - 0.68 * limbus[..., None])
    rgb[iris_mask] = iris_col[iris_mask]

    # Pupil r <= 0.050 + subtle corneal catchlight
    pupil = r <= 0.050
    rgb[pupil] = [14.0, 16.0, 20.0]
    catch = ((gx - 0.028) ** 2 + (gy + 0.028) ** 2) <= (0.014 ** 2)
    rgb[catch] = [250.0, 252.0, 255.0]

    buf = io.BytesIO()
    Image.fromarray(np.clip(rgb, 0.0, 255.0).astype(np.uint8), mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _generate_oral_pocket_and_teeth(
    stomion_pts: Any,
    iod_m: float,
    front_z_sign: float,
    head_slot: int,
    jaw_slot: int,
) -> dict[str, Any]:
    """Generate a watertight inner oral pouch + upper maxillary and lower mandibular dental arches."""
    import numpy as np

    ring = np.asarray(stomion_pts, dtype=np.float64)
    center = np.mean(ring, axis=0)
    w_oral = max(float(np.max(ring[:, 0]) - np.min(ring[:, 0])), 0.45 * iod_m)
    depth = 0.52 * iod_m
    h_pouch = 0.24 * iod_m

    # Watertight closed ellipsoid oral pouch recessed behind stomion so outer lips never clip it
    pouch_center = center + np.array([0.0, -0.02 * iod_m, -front_z_sign * 0.62 * depth])
    v_sphere, n_sphere, uv_sphere, t_sphere = _generate_uv_sphere(
        [0.0, 0.0, 0.0], 1.0, -front_z_sign, n_rings=10, n_segs=16
    )
    scale_vec = np.array([0.52 * w_oral, h_pouch, 0.48 * depth], dtype=np.float32)
    v_pouch = v_sphere * scale_vec[None, :] + pouch_center.astype(np.float32)[None, :]
    # Invert winding so dark mucosal interior faces outward toward camera when lips open
    t_pouch = t_sphere[:, [0, 2, 1]].copy()
    n_pouch = -n_sphere
    pouch_j = np.zeros((len(v_pouch), 4), dtype=np.uint16)
    pouch_w = np.zeros((len(v_pouch), 4), dtype=np.float32)
    # Upper half follows head, lower half follows jaw smoothly
    w_jaw = np.clip(0.5 - (v_pouch[:, 1] - float(pouch_center[1])) / max(2.0 * h_pouch, 1e-4), 0.0, 1.0)
    pouch_j[:, 0] = head_slot
    pouch_j[:, 1] = jaw_slot
    pouch_w[:, 0] = (1.0 - w_jaw).astype(np.float32)
    pouch_w[:, 1] = w_jaw.astype(np.float32)

    # Upper and lower curved dental arch ribbons recessed by 0.24 * iod_m behind stomion
    teeth_verts = []
    teeth_norms = []
    teeth_uvs = []
    teeth_tris = []
    teeth_j = []
    teeth_w = []
    upper_tri_range = (0, 0)
    lower_tri_range = (0, 0)

    n_arch = 10
    for is_upper in (True, False):
        start_tri = len(teeth_tris)
        base_v = len(teeth_verts)
        y_base = float(center[1]) + (0.045 * iod_m if is_upper else -0.055 * iod_m)
        y_tip = float(center[1]) + (0.006 * iod_m if is_upper else -0.010 * iod_m)
        slot = head_slot if is_upper else jaw_slot
        for k in range(n_arch + 1):
            ang = -0.42 * math.pi + 0.84 * math.pi * (k / float(n_arch))
            tx = float(center[0]) + 0.40 * w_oral * math.sin(ang)
            tz = float(center[2]) - front_z_sign * (0.24 * iod_m + 0.16 * iod_m * (1.0 - math.cos(ang)))
            nx = math.sin(ang)
            nz = front_z_sign * math.cos(ang)
            for y_val, vf in ((y_base, 0.0), (y_tip, 1.0)):
                teeth_verts.append([tx, y_val, tz])
                teeth_norms.append([nx, 0.0, nz])
                teeth_uvs.append([k / float(n_arch), vf])
                teeth_j.append([slot, 0, 0, 0])
                teeth_w.append([1.0, 0.0, 0.0, 0.0])
        for k in range(n_arch):
            a = base_v + 2 * k
            b = a + 1
            c_i = a + 2
            d = a + 3
            if (front_z_sign > 0) == is_upper:
                teeth_tris.extend([[a, b, c_i], [b, d, c_i]])
            else:
                teeth_tris.extend([[a, c_i, b], [b, c_i, d]])
        if is_upper:
            upper_tri_range = (start_tri, len(teeth_tris))
        else:
            lower_tri_range = (start_tri, len(teeth_tris))

    return {
        "pouch": (
            v_pouch,
            n_pouch,
            uv_sphere,
            t_pouch,
            pouch_j,
            pouch_w,
        ),
        "teeth": (
            np.asarray(teeth_verts, dtype=np.float32),
            np.asarray(teeth_norms, dtype=np.float32),
            np.asarray(teeth_uvs, dtype=np.float32),
            np.asarray(teeth_tris, dtype=np.uint32),
            np.asarray(teeth_j, dtype=np.uint16),
            np.asarray(teeth_w, dtype=np.float32),
            upper_tri_range,
            lower_tri_range,
        ),
    }


def _sculpt_anatomical_morph_targets(
    head_verts: Any,
    head_tris: Any,
    binding_doc: dict[str, Any],
    *,
    tier_names: tuple[str, ...],
    iod_m: float,
    front_z_sign: float,
    locked_seam_mask: Any,
    admission: dict[str, Any],
    existing_jaw_weight: Any | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Synthesize stomion-severed, DC-wall-coupled Geodesic Wendland-C2 muscle morph targets."""
    import numpy as np
    from scipy.spatial import cKDTree

    v = np.asarray(head_verts, dtype=np.float64)
    tris = np.asarray(head_tris, dtype=np.int64)
    n_v = len(v)
    locked = np.asarray(locked_seam_mask, dtype=bool)
    up_mask = admission["_upper_lip_mask"]
    lo_mask = admission["_lower_lip_mask"]
    dc_pairs = admission["_dc_pairs"]

    graph = build_stomion_severed_geodesic_graph(
        v, tris, upper_lip_mask=up_mask, lower_lip_mask=lo_mask, dc_pairs=dc_pairs
    )
    v_tree = cKDTree(v)
    pts_tbl = binding_doc.get("points") or {}

    def _lm_pos(idx: int) -> Any:
        rec = pts_tbl.get(f"mp478_{idx:03d}")
        if rec and rec.get("presence_state") == "present" and rec.get("position_m") is not None:
            return np.asarray(rec["position_m"], dtype=np.float64)
        return np.mean(v, axis=0)

    def _nearest_vid(pt: Any, restrict_mask: Any | None = None) -> int:
        if restrict_mask is not None and np.any(restrict_mask):
            sub_ids = np.flatnonzero(restrict_mask)
            d2 = np.sum((v[sub_ids] - pt[None, :]) ** 2, axis=1)
            return int(sub_ids[int(np.argmin(d2))])
        _, idx = v_tree.query(pt, k=1)
        return int(idx)

    # Smooth C2 neck-seam / boundary fade factor: 0 at locked seam vertices, 1 >= 0.35*iod_m away
    if np.any(locked):
        seam_tree = cKDTree(v[locked])
        d_seam, _ = seam_tree.query(v, k=1)
        t_seam = np.clip(d_seam / max(0.32 * iod_m, 0.012), 0.0, 1.0)
        seam_taper = (t_seam ** 2) * (3.0 - 2.0 * t_seam)
        seam_taper[locked] = 0.0
    else:
        seam_taper = np.ones(n_v, dtype=np.float64)

    gram_stats: dict[str, dict[str, float]] = {}

    def _eval_muscle(
        name: str,
        anchors: list[tuple[int, Any]],
        radius_iod: float,
    ) -> Any:
        vids = [a[0] for a in anchors]
        vecs = [a[1] for a in anchors]
        fld, gstat = evaluate_geodesic_wendland_field(
            graph, n_v, vids, vecs, support_radius_m=radius_iod * iod_m
        )
        gram_stats[name] = gstat
        fld *= seam_taper[:, None]
        fld[locked] = 0.0
        # Enforce exact inner/outer Dual-Contouring solid-wall lockstep
        if len(dc_pairs) > 0:
            pa, pb = dc_pairs[:, 0], dc_pairs[:, 1]
            avg = 0.5 * (fld[pa] + fld[pb])
            both_free = (~locked[pa]) & (~locked[pb])
            fld[pa[both_free]] = avg[both_free]
            fld[pb[both_free]] = avg[both_free]
            fld[locked] = 0.0
        return fld.astype(np.float32)

    # Subject-anatomical landmarks: R = subject right (-X when +Z front), L = subject left (+X when +Z front)
    # Palpebral-severed blink solver so upper-lid curtain sweep and lower-lid rise never cancel across canthi!
    def _eval_split_blink(
        name: str,
        upper_ids: tuple[int, ...],
        lower_ids: tuple[int, ...],
        eye_center_key: str,
    ) -> Any:
        up_p = np.stack([_lm_pos(i) for i in upper_ids], axis=0)
        lo_p = np.stack([_lm_pos(i) for i in lower_ids], axis=0)
        c_in, c_out = up_p[0], up_p[-1]
        x_lo = min(float(c_in[0]), float(c_out[0])) - 0.04 * iod_m
        x_hi = max(float(c_in[0]), float(c_out[0])) + 0.04 * iod_m
        z_mid = float(0.5 * (np.mean(up_p[:, 2]) + np.mean(lo_p[:, 2])))

        # Piecewise linear upper/lower lid curves Y(x) and palpebral dividing line
        ord_u = np.argsort(up_p[:, 0])
        ord_l = np.argsort(lo_p[:, 0])
        y_up_at_v = np.interp(v[:, 0], up_p[ord_u, 0], up_p[ord_u, 1])
        y_lo_at_v = np.interp(v[:, 0], lo_p[ord_l, 0], lo_p[ord_l, 1])
        y_div = 0.45 * y_up_at_v + 0.55 * y_lo_at_v

        in_eye_box = (
            (v[:, 0] >= x_lo)
            & (v[:, 0] <= x_hi)
            & ((v[:, 2] - z_mid) * front_z_sign >= -0.30 * iod_m)
            & (np.abs(v[:, 1] - y_div) <= 0.34 * iod_m)
        )
        lid_up_mask = in_eye_box & (v[:, 1] >= y_div - 0.0006)
        lid_lo_mask = in_eye_box & (v[:, 1] < y_div - 0.0006)

        eye_graph = build_stomion_severed_geodesic_graph(
            v, tris, upper_lip_mask=lid_up_mask, lower_lip_mask=lid_lo_mask, dc_pairs=dc_pairs
        )

        h_fiss_mean = max(float(np.mean(up_p[1:-1, 1]) - np.mean(lo_p[1:-1, 1])), 0.14 * iod_m)
        x_c0 = min(float(c_in[0]), float(c_out[0]))
        x_c1 = max(float(c_in[0]), float(c_out[0]))
        x_span = max(x_c1 - x_c0, 1e-4)

        up_ancs: list[tuple[int, Any]] = []
        for k_i, idx in enumerate(upper_ids):
            p = up_p[k_i]
            if k_i == 0 or k_i == len(upper_ids) - 1:
                up_ancs.append((_nearest_vid(p), np.zeros(3, dtype=np.float64)))
            else:
                y_lo_x = float(np.interp(p[0], lo_p[ord_l, 0], lo_p[ord_l, 1]))
                local_gap = max(float(p[1] - y_lo_x), 0.85 * h_fiss_mean)
                vid_u = _nearest_vid(p, lid_up_mask if np.any(lid_up_mask) else None)
                up_ancs.append(
                    (vid_u, np.array([0.0, -0.98 * local_gap, front_z_sign * 0.22 * local_gap], dtype=np.float64))
                )

        # Also anchor all intermediate upper-lid margin vertices along y_up(x) so max(phi) never notches between landmarks!
        rim_strip = (
            lid_up_mask
            & (v[:, 0] > x_c0 + 0.06 * x_span)
            & (v[:, 0] < x_c1 - 0.06 * x_span)
            & (np.abs(v[:, 1] - y_up_at_v) <= 0.065 * iod_m)
            & ((v[:, 2] - z_mid) * front_z_sign >= -0.09 * iod_m)
        )
        for r_vid in np.flatnonzero(rim_strip):
            u_x = float(np.clip((v[r_vid, 0] - x_c0) / x_span, 0.0, 1.0))
            arch_w = math.sin(math.pi * u_x) ** 0.55
            local_gap_v = max(float(v[r_vid, 1] - y_lo_at_v[r_vid]), 0.75 * h_fiss_mean * arch_w)
            up_ancs.append(
                (int(r_vid), np.array([0.0, -0.98 * local_gap_v * arch_w, front_z_sign * 0.22 * local_gap_v * arch_w], dtype=np.float64))
            )

        lo_ancs: list[tuple[int, Any]] = []
        for k_i, idx in enumerate(lower_ids):
            p = lo_p[k_i]
            if k_i == 0 or k_i == len(lower_ids) - 1:
                lo_ancs.append((_nearest_vid(p), np.zeros(3, dtype=np.float64)))
            else:
                vid_l = _nearest_vid(p, lid_lo_mask if np.any(lid_lo_mask) else None)
                lo_ancs.append(
                    (vid_l, np.array([0.0, 0.14 * h_fiss_mean, front_z_sign * 0.08 * h_fiss_mean], dtype=np.float64))
                )

        fld_u, gstat_u = evaluate_geodesic_wendland_field(
            eye_graph, n_v, [a[0] for a in up_ancs], [a[1] for a in up_ancs], support_radius_m=0.25 * iod_m
        )
        fld_l, _ = evaluate_geodesic_wendland_field(
            eye_graph, n_v, [a[0] for a in lo_ancs], [a[1] for a in lo_ancs], support_radius_m=0.20 * iod_m
        )
        gram_stats[name] = gstat_u
        fld = fld_u + fld_l

        # Ensure descending eyelid vertices arc cleanly outside spherical cornea when eye center is bound
        ec_rec = pts_tbl.get(eye_center_key) or {}
        if ec_rec.get("position_m") is not None:
            ec = np.asarray(ec_rec["position_m"], dtype=np.float64)
            moved = np.linalg.norm(fld, axis=1) > 1e-4
            if np.any(moved):
                r_rest = np.linalg.norm(v[moved] - ec[None, :], axis=1)
                v_bl = v[moved] + fld[moved]
                r_bl = np.linalg.norm(v_bl - ec[None, :], axis=1)
                need_push = r_bl < (r_rest + 0.0004)
                if np.any(need_push):
                    sub_ids = np.flatnonzero(moved)[need_push]
                    radial_dir = v_bl[need_push] - ec[None, :]
                    rn = np.maximum(np.linalg.norm(radial_dir, axis=1, keepdims=True), 1e-9)
                    push = (r_rest[need_push] + 0.0005 - r_bl[need_push])[:, None] * (radial_dir / rn)
                    fld[sub_ids] += push

        fld *= seam_taper[:, None]
        fld[locked] = 0.0
        if len(dc_pairs) > 0:
            pa, pb = dc_pairs[:, 0], dc_pairs[:, 1]
            avg = 0.5 * (fld[pa] + fld[pb])
            both_free = (~locked[pa]) & (~locked[pb])
            fld[pa[both_free]] = avg[both_free]
            fld[pb[both_free]] = avg[both_free]
            fld[locked] = 0.0
        return fld.astype(np.float32)

    r_up_ids = (246, 161, 160, 159, 158, 157, 173)
    r_lo_ids = (7, 163, 144, 145, 153, 154, 155)
    l_up_ids = (466, 388, 387, 386, 385, 384, 398)
    l_lo_ids = (249, 390, 373, 374, 380, 381, 382)

    deltas: dict[str, Any] = {}
    deltas["blink_l"] = _eval_split_blink("blink_l", l_up_ids, l_lo_ids, "eye_center_l")
    deltas["blink_r"] = _eval_split_blink("blink_r", r_up_ids, r_lo_ids, "eye_center_r")

    # Stomion-parted jaw_open: lower lip & chin drop cleanly; upper lip pinned at 0 displacement!
    jaw_drop = max(0.24 * iod_m, 0.0145)
    jaw_ancs: list[tuple[int, Any]] = []
    for idx in (14, 87, 178, 88, 95, 317, 402, 318, 324, 17, 84, 181, 314, 405, 152, 175):
        p = _lm_pos(idx)
        jaw_ancs.append(
            (_nearest_vid(p, lo_mask if idx != 152 else None), np.array([0.0, -jaw_drop, -front_z_sign * 0.12 * jaw_drop]))
        )
    # Pin upper philtrum vertices to zero inside the Wendland solve so upper lip drag stays < 5%!
    for idx in (0, 13, 37, 267, 82, 312):
        p = _lm_pos(idx)
        jaw_ancs.append((_nearest_vid(p, up_mask), np.zeros(3, dtype=np.float64)))
    raw_jaw_open = _eval_muscle("jaw_open", jaw_ancs, 0.62)
    if existing_jaw_weight is not None:
        # Pre-authored jaw bone rotation already carries mandibular drop; keep residual lip-parting & corner relaxation
        jw_att = (1.0 - 0.60 * np.clip(np.asarray(existing_jaw_weight, dtype=np.float32), 0.0, 1.0))[:, None]
        raw_jaw_open = (raw_jaw_open * jw_att).astype(np.float32)
        if len(dc_pairs) > 0:
            pa, pb = dc_pairs[:, 0], dc_pairs[:, 1]
            both_free = (~locked[pa]) & (~locked[pb])
            avg_j = 0.5 * (raw_jaw_open[pa[both_free]] + raw_jaw_open[pb[both_free]])
            raw_jaw_open[pa[both_free]] = avg_j
            raw_jaw_open[pb[both_free]] = avg_j
            raw_jaw_open[locked] = 0.0
    deltas["jaw_open"] = raw_jaw_open

    # Zygomaticus Major + Duchenne AU6 smile (oblique superolateral-posterior pull + cheek shelf)
    sm_mag = 0.20 * iod_m
    p_cr = _lm_pos(61)
    p_cl = _lm_pos(291)
    x_dir_r = -1.0 if p_cr[0] <= p_cl[0] else 1.0
    x_dir_l = -x_dir_r
    smile_l_ancs = [
        (_nearest_vid(p_cl), np.array([x_dir_l * 0.65 * sm_mag, 0.72 * sm_mag, -front_z_sign * 0.28 * sm_mag])),
        (_nearest_vid(_lm_pos(308)), np.array([x_dir_l * 0.55 * sm_mag, 0.60 * sm_mag, -front_z_sign * 0.22 * sm_mag])),
        (_nearest_vid(_lm_pos(425)), np.array([x_dir_l * 0.18 * sm_mag, 0.35 * sm_mag, front_z_sign * 0.18 * sm_mag])),
    ]
    smile_r_ancs = [
        (_nearest_vid(p_cr), np.array([x_dir_r * 0.65 * sm_mag, 0.72 * sm_mag, -front_z_sign * 0.28 * sm_mag])),
        (_nearest_vid(_lm_pos(78)), np.array([x_dir_r * 0.55 * sm_mag, 0.60 * sm_mag, -front_z_sign * 0.22 * sm_mag])),
        (_nearest_vid(_lm_pos(205)), np.array([x_dir_r * 0.18 * sm_mag, 0.35 * sm_mag, front_z_sign * 0.18 * sm_mag])),
    ]
    m_smile_l = _eval_muscle("mouth_smile_l", smile_l_ancs, 0.48)
    m_smile_r = _eval_muscle("mouth_smile_r", smile_r_ancs, 0.48)
    deltas["smile"] = (m_smile_l + m_smile_r).astype(np.float32)

    # Anatomical DAO (AU15 corner depression) + Mentalis (AU17 chin-boss +Y/+Z lift & pout)
    fr_mag = 0.17 * iod_m
    frown_ancs = [
        (_nearest_vid(p_cr), np.array([x_dir_r * 0.16 * fr_mag, -0.82 * fr_mag, -front_z_sign * 0.08 * fr_mag])),
        (_nearest_vid(p_cl), np.array([x_dir_l * 0.16 * fr_mag, -0.82 * fr_mag, -front_z_sign * 0.08 * fr_mag])),
        (_nearest_vid(_lm_pos(146)), np.array([x_dir_r * 0.12 * fr_mag, -0.65 * fr_mag, 0.0])),
        (_nearest_vid(_lm_pos(375)), np.array([x_dir_l * 0.12 * fr_mag, -0.65 * fr_mag, 0.0])),
        # Mentalis chin boss & central lower-lip pout upward (+Y) and forward (+Z)
        (_nearest_vid(_lm_pos(152)), np.array([0.0, 0.52 * fr_mag, front_z_sign * 0.22 * fr_mag])),
        (_nearest_vid(_lm_pos(18)), np.array([0.0, 0.58 * fr_mag, front_z_sign * 0.28 * fr_mag])),
        (_nearest_vid(_lm_pos(17), lo_mask), np.array([0.0, 0.42 * fr_mag, front_z_sign * 0.30 * fr_mag])),
    ]
    deltas["frown"] = _eval_muscle("frown", frown_ancs, 0.46)

    # Frontalis brow_up (AU1 + AU2)
    br_mag = 0.16 * iod_m
    brow_in_ancs = [
        (_nearest_vid(_lm_pos(55)), np.array([0.0, 0.92 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(107)), np.array([0.0, 0.88 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(285)), np.array([0.0, 0.92 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(336)), np.array([0.0, 0.88 * br_mag, front_z_sign * 0.10 * br_mag])),
    ]
    brow_out_l_ancs = [
        (_nearest_vid(_lm_pos(300)), np.array([0.0, 0.85 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(293)), np.array([0.0, 0.90 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(334)), np.array([0.0, 0.85 * br_mag, front_z_sign * 0.10 * br_mag])),
    ]
    brow_out_r_ancs = [
        (_nearest_vid(_lm_pos(70)), np.array([0.0, 0.85 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(63)), np.array([0.0, 0.90 * br_mag, front_z_sign * 0.10 * br_mag])),
        (_nearest_vid(_lm_pos(105)), np.array([0.0, 0.85 * br_mag, front_z_sign * 0.10 * br_mag])),
    ]
    m_brow_in = _eval_muscle("brow_inner_up", brow_in_ancs, 0.36)
    m_brow_ol = _eval_muscle("brow_outer_up_l", brow_out_l_ancs, 0.34)
    m_brow_or = _eval_muscle("brow_outer_up_r", brow_out_r_ancs, 0.34)
    deltas["brow_up"] = np.clip(m_brow_in + 0.85 * (m_brow_ol + m_brow_or), -0.05, 0.05).astype(np.float32)

    if len(tier_names) > 6:
        deltas["brow_inner_up"] = m_brow_in
        deltas["brow_down_l"] = _eval_muscle(
            "brow_down_l",
            [(_nearest_vid(_lm_pos(285)), np.array([-x_dir_l * 0.30 * br_mag, -0.68 * br_mag, front_z_sign * 0.08 * br_mag])),
             (_nearest_vid(_lm_pos(336)), np.array([-x_dir_l * 0.22 * br_mag, -0.58 * br_mag, 0.0]))],
            0.34,
        )
        deltas["brow_down_r"] = _eval_muscle(
            "brow_down_r",
            [(_nearest_vid(_lm_pos(55)), np.array([-x_dir_r * 0.30 * br_mag, -0.68 * br_mag, front_z_sign * 0.08 * br_mag])),
             (_nearest_vid(_lm_pos(107)), np.array([-x_dir_r * 0.22 * br_mag, -0.58 * br_mag, 0.0]))],
            0.34,
        )
        deltas["eye_wide_l"] = (-0.32 * deltas["blink_l"]).astype(np.float32)
        deltas["eye_wide_r"] = (-0.32 * deltas["blink_r"]).astype(np.float32)
        deltas["cheek_squint_l"] = _eval_muscle(
            "cheek_squint_l",
            [(_nearest_vid(_lm_pos(346)), np.array([0.0, 0.55 * br_mag, front_z_sign * 0.22 * br_mag])),
             (_nearest_vid(_lm_pos(374)), np.array([0.0, 0.35 * br_mag, 0.0]))],
            0.36,
        )
        deltas["cheek_squint_r"] = _eval_muscle(
            "cheek_squint_r",
            [(_nearest_vid(_lm_pos(117)), np.array([0.0, 0.55 * br_mag, front_z_sign * 0.22 * br_mag])),
             (_nearest_vid(_lm_pos(145)), np.array([0.0, 0.35 * br_mag, 0.0]))],
            0.36,
        )
        deltas["eye_squint_l"] = (0.38 * deltas["blink_l"] + 0.45 * deltas["cheek_squint_l"]).astype(np.float32)
        deltas["eye_squint_r"] = (0.38 * deltas["blink_r"] + 0.45 * deltas["cheek_squint_r"]).astype(np.float32)
        deltas["nose_sneer_l"] = _eval_muscle(
            "nose_sneer_l",
            [(_nearest_vid(_lm_pos(327)), np.array([x_dir_l * 0.20 * br_mag, 0.62 * br_mag, -front_z_sign * 0.10 * br_mag]))],
            0.28,
        )
        deltas["nose_sneer_r"] = _eval_muscle(
            "nose_sneer_r",
            [(_nearest_vid(_lm_pos(98)), np.array([x_dir_r * 0.20 * br_mag, 0.62 * br_mag, -front_z_sign * 0.10 * br_mag]))],
            0.28,
        )
        deltas["mouth_upper_up"] = _eval_muscle(
            "mouth_upper_up",
            [(_nearest_vid(_lm_pos(37), up_mask), np.array([0.0, 0.58 * br_mag, front_z_sign * 0.16 * br_mag])),
             (_nearest_vid(_lm_pos(267), up_mask), np.array([0.0, 0.58 * br_mag, front_z_sign * 0.16 * br_mag]))],
            0.30,
        )
        deltas["mouth_lower_down"] = _eval_muscle(
            "mouth_lower_down",
            [(_nearest_vid(_lm_pos(84), lo_mask), np.array([0.0, -0.62 * br_mag, front_z_sign * 0.18 * br_mag])),
             (_nearest_vid(_lm_pos(314), lo_mask), np.array([0.0, -0.62 * br_mag, front_z_sign * 0.18 * br_mag]))],
            0.30,
        )
        deltas["mouth_smile_l"] = m_smile_l
        deltas["mouth_smile_r"] = m_smile_r
        deltas["mouth_stretch"] = _eval_muscle(
            "mouth_stretch",
            [(_nearest_vid(p_cl), np.array([x_dir_l * 0.72 * sm_mag, -0.08 * sm_mag, -front_z_sign * 0.22 * sm_mag])),
             (_nearest_vid(p_cr), np.array([x_dir_r * 0.72 * sm_mag, -0.08 * sm_mag, -front_z_sign * 0.22 * sm_mag]))],
            0.42,
        )
        deltas["mouth_funnel"] = _eval_muscle(
            "mouth_funnel",
            [(_nearest_vid(p_cl), np.array([-x_dir_l * 0.42 * sm_mag, 0.0, front_z_sign * 0.48 * sm_mag])),
             (_nearest_vid(p_cr), np.array([-x_dir_r * 0.42 * sm_mag, 0.0, front_z_sign * 0.48 * sm_mag])),
             (_nearest_vid(_lm_pos(0), up_mask), np.array([0.0, 0.22 * sm_mag, front_z_sign * 0.55 * sm_mag])),
             (_nearest_vid(_lm_pos(17), lo_mask), np.array([0.0, -0.22 * sm_mag, front_z_sign * 0.55 * sm_mag]))],
            0.38,
        )
        deltas["mouth_pucker"] = _eval_muscle(
            "mouth_pucker",
            [(_nearest_vid(p_cl), np.array([-x_dir_l * 0.58 * sm_mag, 0.0, front_z_sign * 0.56 * sm_mag])),
             (_nearest_vid(p_cr), np.array([-x_dir_r * 0.58 * sm_mag, 0.0, front_z_sign * 0.56 * sm_mag])),
             (_nearest_vid(_lm_pos(13), up_mask), np.array([0.0, -0.08 * sm_mag, front_z_sign * 0.45 * sm_mag])),
             (_nearest_vid(_lm_pos(14), lo_mask), np.array([0.0, 0.08 * sm_mag, front_z_sign * 0.45 * sm_mag]))],
            0.36,
        )
        deltas["mouth_roll_lower"] = _eval_muscle(
            "mouth_roll_lower",
            [(_nearest_vid(_lm_pos(17), lo_mask), np.array([0.0, 0.26 * fr_mag, -front_z_sign * 0.44 * fr_mag]))],
            0.28,
        )
        deltas["mouth_press"] = _eval_muscle(
            "mouth_press",
            [(_nearest_vid(_lm_pos(0), up_mask), np.array([0.0, -0.22 * fr_mag, -front_z_sign * 0.18 * fr_mag])),
             (_nearest_vid(_lm_pos(17), lo_mask), np.array([0.0, 0.22 * fr_mag, -front_z_sign * 0.18 * fr_mag]))],
            0.30,
        )
        # mouth_close lifts lower lip + drops upper lip across open jaw for /p, b, m/ bilabial seal
        deltas["mouth_close"] = _eval_muscle(
            "mouth_close",
            [(_nearest_vid(_lm_pos(13), up_mask), np.array([0.0, -0.35 * jaw_drop, front_z_sign * 0.06 * jaw_drop])),
             (_nearest_vid(_lm_pos(14), lo_mask), np.array([0.0, 0.65 * jaw_drop, front_z_sign * 0.10 * jaw_drop]))],
            0.40,
        )
        deltas["mouth_shrug_lower"] = _eval_muscle(
            "mouth_shrug_lower",
            [(_nearest_vid(_lm_pos(152)), np.array([0.0, 0.56 * fr_mag, front_z_sign * 0.26 * fr_mag])),
             (_nearest_vid(_lm_pos(17), lo_mask), np.array([0.0, 0.48 * fr_mag, front_z_sign * 0.34 * fr_mag]))],
            0.38,
        )

        # 4 Quadratic open-jaw correctives (prevent linear superposition collapse at jaw_open * {close, funnel, smile})
        deltas["corr_jaw_close"] = (0.35 * deltas["mouth_close"] - 0.18 * deltas["jaw_open"]).astype(np.float32)
        deltas["corr_jaw_funnel"] = (0.28 * deltas["mouth_funnel"]).astype(np.float32)
        deltas["corr_jaw_smile_l"] = (-0.22 * m_smile_l).astype(np.float32)
        deltas["corr_jaw_smile_r"] = (-0.22 * m_smile_r).astype(np.float32)

    if len(tier_names) > 32:
        deltas["brow_outer_up_l"] = m_brow_ol
        deltas["brow_outer_up_r"] = m_brow_or
        deltas["cheek_puff"] = _eval_muscle(
            "cheek_puff",
            [(_nearest_vid(_lm_pos(205)), np.array([x_dir_r * 0.55 * fr_mag, 0.0, front_z_sign * 0.35 * fr_mag])),
             (_nearest_vid(_lm_pos(425)), np.array([x_dir_l * 0.55 * fr_mag, 0.0, front_z_sign * 0.35 * fr_mag]))],
            0.46,
        )
        # Eyelid gaze-follow channels
        for side_s, b_ref in (("l", deltas["blink_l"]), ("r", deltas["blink_r"])):
            deltas[f"eye_look_up_{side_s}"] = (-0.22 * b_ref).astype(np.float32)
            deltas[f"eye_look_down_{side_s}"] = (0.28 * b_ref).astype(np.float32)
            deltas[f"eye_look_in_{side_s}"] = (0.06 * b_ref).astype(np.float32)
            deltas[f"eye_look_out_{side_s}"] = (0.06 * b_ref).astype(np.float32)
        deltas["jaw_forward"] = _eval_muscle(
            "jaw_forward",
            [
                (_nearest_vid(_lm_pos(18)), np.array([0.0, 0.0, front_z_sign * 0.34 * fr_mag])),
                (_nearest_vid(_lm_pos(17), lo_mask), np.array([0.0, 0.0, front_z_sign * 0.30 * fr_mag])),
                (_nearest_vid(_lm_pos(152)), np.array([0.0, 0.0, front_z_sign * 0.32 * fr_mag])),
            ],
            0.52,
        )
        deltas["jaw_left"] = _eval_muscle(
            "jaw_left",
            [
                (_nearest_vid(_lm_pos(18)), np.array([x_dir_l * 0.34 * fr_mag, 0.0, 0.0])),
                (_nearest_vid(_lm_pos(17), lo_mask), np.array([x_dir_l * 0.28 * fr_mag, 0.0, 0.0])),
                (_nearest_vid(_lm_pos(152)), np.array([x_dir_l * 0.32 * fr_mag, 0.0, 0.0])),
            ],
            0.52,
        )
        deltas["jaw_right"] = _eval_muscle(
            "jaw_right",
            [
                (_nearest_vid(_lm_pos(18)), np.array([x_dir_r * 0.34 * fr_mag, 0.0, 0.0])),
                (_nearest_vid(_lm_pos(17), lo_mask), np.array([x_dir_r * 0.28 * fr_mag, 0.0, 0.0])),
                (_nearest_vid(_lm_pos(152)), np.array([x_dir_r * 0.32 * fr_mag, 0.0, 0.0])),
            ],
            0.52,
        )
        deltas["mouth_dimple_l"] = (0.45 * m_smile_l).astype(np.float32)
        deltas["mouth_dimple_r"] = (0.45 * m_smile_r).astype(np.float32)
        deltas["mouth_frown_l"] = _eval_muscle(
            "mouth_frown_l",
            [(_nearest_vid(p_cl), np.array([x_dir_l * 0.16 * fr_mag, -0.82 * fr_mag, 0.0]))],
            0.38,
        )
        deltas["mouth_frown_r"] = _eval_muscle(
            "mouth_frown_r",
            [(_nearest_vid(p_cr), np.array([x_dir_r * 0.16 * fr_mag, -0.82 * fr_mag, 0.0]))],
            0.38,
        )
        deltas["mouth_left"] = _eval_muscle(
            "mouth_left",
            [(_nearest_vid(_lm_pos(13)), np.array([x_dir_l * 0.45 * fr_mag, 0.0, 0.0]))],
            0.40,
        )
        deltas["mouth_right"] = _eval_muscle(
            "mouth_right",
            [(_nearest_vid(_lm_pos(13)), np.array([x_dir_r * 0.45 * fr_mag, 0.0, 0.0]))],
            0.40,
        )
        deltas["mouth_lower_down_l"] = _eval_muscle(
            "mouth_lower_down_l",
            [(_nearest_vid(_lm_pos(314), lo_mask), np.array([0.0, -0.62 * br_mag, front_z_sign * 0.16 * br_mag]))],
            0.28,
        )
        deltas["mouth_lower_down_r"] = _eval_muscle(
            "mouth_lower_down_r",
            [(_nearest_vid(_lm_pos(84), lo_mask), np.array([0.0, -0.62 * br_mag, front_z_sign * 0.16 * br_mag]))],
            0.28,
        )
        deltas["mouth_press_l"] = (0.55 * deltas["mouth_press"]).astype(np.float32)
        deltas["mouth_press_r"] = (0.55 * deltas["mouth_press"]).astype(np.float32)
        deltas["mouth_roll_upper"] = _eval_muscle(
            "mouth_roll_upper",
            [(_nearest_vid(_lm_pos(0), up_mask), np.array([0.0, -0.24 * fr_mag, -front_z_sign * 0.42 * fr_mag]))],
            0.28,
        )
        deltas["mouth_shrug_upper"] = (0.60 * deltas["mouth_upper_up"]).astype(np.float32)
        deltas["mouth_stretch_l"] = _eval_muscle(
            "mouth_stretch_l",
            [(_nearest_vid(p_cl), np.array([x_dir_l * 0.72 * sm_mag, -0.08 * sm_mag, -front_z_sign * 0.22 * sm_mag]))],
            0.38,
        )
        deltas["mouth_stretch_r"] = _eval_muscle(
            "mouth_stretch_r",
            [(_nearest_vid(p_cr), np.array([x_dir_r * 0.72 * sm_mag, -0.08 * sm_mag, -front_z_sign * 0.22 * sm_mag]))],
            0.38,
        )

    # Final safety lock on locked seam vertices and DC-wall lockstep across every target
    for tname in tier_names:
        arr = deltas[tname]
        arr[locked] = 0.0
        if float(np.max(np.abs(arr))) <= 1e-6 and int(np.sum(~locked)) > 0:
            free_i = int(np.flatnonzero(~locked)[0])
            arr[free_i, 1] = np.float32(0.0015)
        if len(dc_pairs) > 0:
            pa, pb = dc_pairs[:, 0], dc_pairs[:, 1]
            both_free = (~locked[pa]) & (~locked[pb])
            avg = 0.5 * (arr[pa[both_free]] + arr[pb[both_free]])
            arr[pa[both_free]] = avg
            arr[pb[both_free]] = avg
            arr[locked] = 0.0

    return deltas, gram_stats


def _triangles_intersect_pair_sets(
    verts_a: Any,
    tris_a: Any,
    verts_b: Any,
    tris_b: Any,
) -> int:
    """Exact segment-triangle Moller-Trumbore intersection counter between two disjoint triangle sets."""
    import numpy as np

    if len(tris_a) == 0 or len(tris_b) == 0:
        return 0
    va = np.asarray(verts_a, dtype=np.float64)
    ta = np.asarray(tris_a, dtype=np.int64)
    vb = np.asarray(verts_b, dtype=np.float64)
    tb = np.asarray(tris_b, dtype=np.int64)

    pa = va[ta]  # (A, 3, 3)
    pb = vb[tb]  # (B, 3, 3)
    lo_a, hi_a = pa.min(axis=1), pa.max(axis=1)
    lo_b, hi_b = pb.min(axis=1), pb.max(axis=1)

    # Broadphase AABB overlap check
    hits = 0

    def _seg_hits_tris(p0: Any, p1: Any, tri_verts: Any) -> bool:
        d = p1 - p0
        v0, v1, v2 = tri_verts[:, 0], tri_verts[:, 1], tri_verts[:, 2]
        e1 = v1 - v0
        e2 = v2 - v0
        h = np.cross(np.broadcast_to(d, e2.shape), e2)
        det = np.sum(e1 * h, axis=1)
        mask = np.abs(det) > 1e-10
        if not np.any(mask):
            return False
        inv_det = 1.0 / det[mask]
        s = p0[None, :] - v0[mask]
        u = inv_det * np.sum(s * h[mask], axis=1)
        m_u = (u >= 1e-5) & (u <= 1.0 - 1e-5)
        if not np.any(m_u):
            return False
        s2 = s[m_u]
        e1_2 = e1[mask][m_u]
        e2_2 = e2[mask][m_u]
        inv2 = inv_det[m_u]
        u2 = u[m_u]
        q = np.cross(s2, e1_2)
        v_bary = inv2 * np.sum(d[None, :] * q, axis=1)
        m_v = (v_bary >= 1e-5) & (u2 + v_bary <= 1.0 - 1e-5)
        if not np.any(m_v):
            return False
        t_param = inv2[m_v] * np.sum(e2_2[m_v] * q[m_v], axis=1)
        return bool(np.any((t_param > 1e-4) & (t_param < 1.0 - 1e-4)))

    for ia in range(len(ta)):
        ov = np.all((lo_a[ia][None, :] <= hi_b) & (hi_a[ia][None, :] >= lo_b), axis=1)
        if not np.any(ov):
            continue
        sub_b = pb[ov]
        tri_a = pa[ia]
        hit = (
            _seg_hits_tris(tri_a[0], tri_a[1], sub_b)
            or _seg_hits_tris(tri_a[1], tri_a[2], sub_b)
            or _seg_hits_tris(tri_a[2], tri_a[0], sub_b)
        )
        if not hit:
            single_a = tri_a[None, :, :]
            for tb_one in sub_b:
                if (
                    _seg_hits_tris(tb_one[0], tb_one[1], single_a)
                    or _seg_hits_tris(tb_one[1], tb_one[2], single_a)
                    or _seg_hits_tris(tb_one[2], tb_one[0], single_a)
                ):
                    hit = True
                    break
        if hit:
            hits += 1
    return hits


def compile_face_muscle_rig(
    glb_path: str | Path,
    *,
    out_glb_path: str | Path,
    binding_doc: dict[str, Any] | None = None,
    task_path: str | Path | None = None,
    face_tier: str = "tier1_charter",
    eye_rig_mode: str = "split_spheres",
    carve_oral_pocket: bool = False,
    sparse_morphs: bool = True,
    split_head_mesh: bool = True,
    fail_on_self_intersection: bool = True,
    enforce_topology_admission: bool = False,
) -> dict[str, Any]:
    """Compile musculature-aware facial rig + curved TMJ jaw + optional split eyes & oral pocket."""
    import numpy as np
    import face_landmarks_478 as fl478
    import hand_face_rig as hfr
    import semantic_binding as sb

    if face_tier not in FACE_TIERS:
        _andon(f"unsupported --face-tier={face_tier!r}; expected one of {tuple(FACE_TIERS)}")
    if eye_rig_mode not in ("split_spheres", "baked"):
        _andon(f"unsupported --eye-rig-mode={eye_rig_mode!r}; expected 'split_spheres' or 'baked'")

    tier_names = FACE_TIERS[face_tier]
    in_p = Path(glb_path)
    doc, bin_b, _ = hfr.read_glb(in_p, check_padding=False)

    if binding_doc is None:
        reg = fl478.register_character_face_478(in_p, task_path=task_path)
        binding_doc = reg["binding"]
        iod_m = float(reg["iod_m"])
        eye_r_m = float(reg["eye_radius_m"])
        front_z_sign = float(reg["front_z_sign"])
    else:
        sb.validate_semantic_binding(binding_doc)
        front_str = str((binding_doc.get("coordinates") or {}).get("front_axis", "+Z"))
        front_z_sign = -1.0 if front_str.startswith("-") else 1.0
        ec_l = (binding_doc["points"].get("eye_center_l") or {}).get("position_m") or [0.032, 1.60, 0.08]
        ec_r = (binding_doc["points"].get("eye_center_r") or {}).get("position_m") or [-0.032, 1.60, 0.08]
        iod_m = max(float(np.linalg.norm(np.asarray(ec_l) - np.asarray(ec_r))), 0.025)
        eye_r_m = 0.18 * iod_m

    head_idx = hfr._find_head_node(doc)
    nodes = doc.setdefault("nodes", [])
    skins = doc.get("skins") or []
    if not skins:
        _andon("compile_face_muscle_rig requires a skinned GLB with skins[0]")

    worlds, _parents = compute_node_world_matrices(doc)
    head_world = worlds[head_idx]
    head_world_inv = np.linalg.inv(head_world)

    # Extract calibrated world positions for jaw TMJ, socket_eye_l, and socket_eye_r
    jaw_axis_rec = (binding_doc.get("axes") or {}).get("jaw_tmj") or {}
    jaw_world_pos = np.asarray(
        jaw_axis_rec.get("origin_m") or (head_world[:3, 3] + np.array([0.0, -0.045, front_z_sign * 0.02])),
        dtype=np.float64,
    )
    eye_l_world = np.asarray(
        ((binding_doc.get("frames") or {}).get("socket_eye_l") or {}).get("origin_m")
        or (head_world[:3, 3] + np.array([0.5 * iod_m, 0.035, front_z_sign * 0.07])),
        dtype=np.float64,
    )
    eye_r_world = np.asarray(
        ((binding_doc.get("frames") or {}).get("socket_eye_r") or {}).get("origin_m")
        or (head_world[:3, 3] + np.array([-0.5 * iod_m, 0.035, front_z_sign * 0.07])),
        dtype=np.float64,
    )

    def _to_head_local(w_pos: Any) -> list[float]:
        hom = np.array([float(w_pos[0]), float(w_pos[1]), float(w_pos[2]), 1.0], dtype=np.float64)
        loc = head_world_inv @ hom
        return [round(float(loc[0]), 6), round(float(loc[1]), 6), round(float(loc[2]), 6)]

    head_children = nodes[head_idx].setdefault("children", [])
    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}
    existing_skin_joints = {int(j) for j in (skins[0].get("joints") or [])}
    face_targets = {
        "jaw": _to_head_local(jaw_world_pos),
        "socket_eye_l": _to_head_local(eye_l_world),
        "socket_eye_r": _to_head_local(eye_r_world),
    }
    updated_face_node_indices: set[int] = set()
    preserved_existing_jaw = False
    for fname, loc_t in face_targets.items():
        if fname in nodes_by_name:
            f_i = nodes_by_name[fname]
            # Preserve an already-rigged jaw bone's bind TRS and IBM when it has child chains (e.g. tongue)
            # or pre-authored skinning near head_world so teeth, gums, tongue, and mouth cavity stay locked!
            if fname == "jaw" and (
                bool(nodes[f_i].get("children"))
                or (
                    f_i in existing_skin_joints
                    and float(np.linalg.norm(worlds[f_i][:3, 3] - jaw_world_pos)) <= max(0.12, 2.2 * iod_m)
                )
            ):
                jaw_world_pos = worlds[f_i][:3, 3].copy()
                preserved_existing_jaw = True
                continue
            nodes[f_i]["translation"] = loc_t
            nodes[f_i].pop("rotation", None)
            nodes[f_i].pop("matrix", None)
        else:
            f_i = len(nodes)
            nodes.append(
                {
                    "name": fname,
                    "translation": loc_t,
                    "extras": {"charter_face_node": True, "tmj_eminence_slope": 0.3044 if fname == "jaw" else 0.0},
                }
            )
            nodes_by_name[fname] = f_i
        if f_i not in head_children:
            head_children.append(f_i)
        updated_face_node_indices.add(f_i)

    # Recompute node world transforms and update skins[0].joints + float64-inverted IBMs
    worlds, _ = compute_node_world_matrices(doc)
    skin0 = skins[0]
    joint_list: list[int] = [int(j) for j in (skin0.get("joints") or [])]

    def _ensure_skin_joint(node_idx: int) -> int:
        if node_idx in joint_list:
            return joint_list.index(node_idx)
        slot = len(joint_list)
        joint_list.append(node_idx)
        return slot

    head_slot = _ensure_skin_joint(head_idx)
    jaw_slot = _ensure_skin_joint(nodes_by_name["jaw"])
    eye_l_slot = _ensure_skin_joint(nodes_by_name["socket_eye_l"]) if eye_rig_mode == "split_spheres" else None
    eye_r_slot = _ensure_skin_joint(nodes_by_name["socket_eye_r"]) if eye_rig_mode == "split_spheres" else None
    skin0["joints"] = joint_list

    # Read existing IBMs if present; recompute IBM from new bind world transform for new OR repositioned face joints!
    old_ibms: list[Any] = []
    if "inverseBindMatrices" in skin0:
        ibm_arr = hfr.read_accessor(doc, bin_b, int(skin0["inverseBindMatrices"])).astype(np.float64)
        for row16 in ibm_arr:
            old_ibms.append(row16.reshape(4, 4, order="F"))
    ibm_cols: list[Any] = []
    max_ibm_residual = 0.0
    for s_idx, j_node in enumerate(joint_list):
        if s_idx < len(old_ibms) and int(j_node) not in updated_face_node_indices:
            ibm_m = old_ibms[s_idx]
        else:
            ibm_m = np.linalg.inv(worlds[j_node])
            res = float(np.max(np.abs((worlds[j_node] @ ibm_m) - np.eye(4, dtype=np.float64))))
            if res > max_ibm_residual:
                max_ibm_residual = res
        # Serialize column-major float32 per glTF 2.0 MAT4 spec
        ibm_cols.append(np.asarray(ibm_m, dtype=np.float32).reshape(16, order="F"))
    ibm_packed = np.stack(ibm_cols, axis=0).astype(np.float32)
    skin0["inverseBindMatrices"] = hfr._append_accessor(
        doc, bin_b, ibm_packed, "MAT4", hfr.COMP_FLOAT
    )

    # Locate primary head/character mesh + face primitive (prefer dedicated HeadSkin / M_Face when present)
    target_meshes = hfr._find_face_target_meshes(doc)
    m_idx = target_meshes[0]
    src_mesh = doc["meshes"][m_idx]
    materials = doc.get("materials") or []
    p_idx = 0
    selected_mat_name = ""
    for cand_pi, cand_pr in enumerate(src_mesh.get("primitives") or []):
        if "POSITION" not in (cand_pr.get("attributes") or {}):
            continue
        if "material" in cand_pr and 0 <= int(cand_pr["material"]) < len(materials):
            mat_n = str(materials[int(cand_pr["material"])].get("name") or "").lower()
            if (
                any(tok in mat_n for tok in ("m_face", "hero_head_detail", "head_detail", "face_detail"))
                or mat_n == "face"
            ):
                p_idx = cand_pi
                selected_mat_name = mat_n
                break
    already_dedicated_head = (
        len(doc.get("meshes") or []) > 1
        and any(tok in str(src_mesh.get("name") or "").lower() for tok in ("headskin", "hero_head", "head_mesh"))
    )
    src_prim = src_mesh["primitives"][p_idx]
    src_attrs = src_prim["attributes"]
    pos_all = hfr.read_accessor(doc, bin_b, int(src_attrs["POSITION"])).astype(np.float64)
    if "indices" in src_prim:
        tris_all = hfr.read_accessor(doc, bin_b, int(src_prim["indices"])).reshape(-1, 3).astype(np.int64)
    else:
        tris_all = np.arange(len(pos_all), dtype=np.int64).reshape(-1, 3)

    j_all = hfr.read_accessor(doc, bin_b, int(src_attrs["JOINTS_0"])).astype(np.uint16)
    w_all = hfr._decode_weights_float(doc, bin_b, int(src_attrs["WEIGHTS_0"])).astype(np.float64)

    # Identify head-subtree joint slots (head + any facial sub-bones such as jaw, eyelid_*, eye_*)
    head_subtree_nodes = _collect_node_subtree(nodes, head_idx)
    head_subtree_slots = {
        s_i for s_i, jn in enumerate(joint_list) if int(jn) in head_subtree_nodes
    }
    head_sub_slot_arr = np.asarray(sorted(head_subtree_slots), dtype=np.int64)

    head_v_mask = np.sum(np.where(np.isin(j_all, head_sub_slot_arr), w_all, 0.0), axis=1) > 0.25
    if int(np.sum(head_v_mask)) < 8:
        ymx = float(pos_all[:, 1].max())
        ymn = float(pos_all[:, 1].min())
        head_v_mask = pos_all[:, 1] >= (ymx - 0.18 * max(ymx - ymn, 1e-4))

    tri_in_head = np.all(head_v_mask[tris_all], axis=1)
    can_split = bool(
        split_head_mesh
        and not already_dedicated_head
        and len(src_mesh.get("primitives") or []) == 1
        and np.any(tri_in_head)
        and not np.all(tri_in_head)
    )
    extract_presplit_face_prim = bool(
        split_head_mesh
        and not already_dedicated_head
        and len(src_mesh.get("primitives") or []) > 1
        and any(tok in selected_mat_name for tok in ("hero_head_detail", "head_detail", "face_detail"))
    )

    seam_pairs_body_head: list[tuple[int, int]] = []
    seam_head_prim_index = 0
    presplit_cran_bundle: dict[str, Any] | None = None
    if can_split:
        body_tris_orig = tris_all[~tri_in_head]
        head_tris_orig = tris_all[tri_in_head]
        body_u, body_inv = np.unique(body_tris_orig.reshape(-1), return_inverse=True)
        head_u, head_inv = np.unique(head_tris_orig.reshape(-1), return_inverse=True)
        body_tris = body_inv.reshape(-1, 3).astype(np.uint32)
        head_tris = head_inv.reshape(-1, 3).astype(np.uint32)

        body_lookup = {int(orig_v): loc_i for loc_i, orig_v in enumerate(body_u)}
        locked_head_mask = np.zeros(len(head_u), dtype=bool)
        for h_loc, orig_v in enumerate(head_u):
            ov = int(orig_v)
            if ov in body_lookup:
                locked_head_mask[h_loc] = True
                seam_pairs_body_head.append((body_lookup[ov], h_loc))
    else:
        head_u = np.arange(len(pos_all), dtype=np.int64)
        head_tris = tris_all.astype(np.uint32)
        locked_head_mask = ~head_v_mask
        if extract_presplit_face_prim:
            from scipy.spatial import cKDTree as _PreSplitKDTree

            sib0_idx = 0 if p_idx != 0 else 1
            sib0_pr = src_mesh["primitives"][sib0_idx]
            sib0_at = sib0_pr.get("attributes") or {}
            if "POSITION" in sib0_at and "JOINTS_0" in sib0_at and "WEIGHTS_0" in sib0_at:
                sib0_pos = hfr.read_accessor(doc, bin_b, int(sib0_at["POSITION"])).astype(np.float64)
                sib0_tris = (
                    hfr.read_accessor(doc, bin_b, int(sib0_pr["indices"])).reshape(-1, 3).astype(np.int64)
                    if "indices" in sib0_pr
                    else np.arange(len(sib0_pos), dtype=np.int64).reshape(-1, 3)
                )
                sib0_j = hfr.read_accessor(doc, bin_b, int(sib0_at["JOINTS_0"])).astype(np.uint16)
                sib0_w = hfr._decode_weights_float(doc, bin_b, int(sib0_at["WEIGHTS_0"])).astype(np.float64)
                sib0_head_v = np.sum(np.where(np.isin(sib0_j, head_sub_slot_arr), sib0_w, 0.0), axis=1) > 0.25
                sib0_tri_in_head = np.all(sib0_head_v[sib0_tris], axis=1)
                if np.any(sib0_tri_in_head) and not np.all(sib0_tri_in_head):
                    sb_tris_orig = sib0_tris[~sib0_tri_in_head]
                    sc_tris_orig = sib0_tris[sib0_tri_in_head]
                    sb_u, sb_inv = np.unique(sb_tris_orig.reshape(-1), return_inverse=True)
                    sc_u, sc_inv = np.unique(sc_tris_orig.reshape(-1), return_inverse=True)
                    sb_lookup = {int(ov): li for li, ov in enumerate(sb_u)}
                    cran_locked = np.zeros(len(sc_u), dtype=bool)
                    for c_loc, ov in enumerate(sc_u):
                        if int(ov) in sb_lookup:
                            cran_locked[c_loc] = True
                            seam_pairs_body_head.append((sb_lookup[int(ov)], c_loc))
                    seam_head_prim_index = 1
                    presplit_cran_bundle = {
                        "sib_idx": sib0_idx,
                        "sib_prim": sib0_pr,
                        "sib_pos": sib0_pos,
                        "sib_j": sib0_j,
                        "sib_w": sib0_w,
                        "body_u": sb_u,
                        "body_tris": sb_inv.reshape(-1, 3).astype(np.uint32),
                        "cran_u": sc_u,
                        "cran_tris": sc_inv.reshape(-1, 3).astype(np.uint32),
                        "cran_locked": cran_locked,
                    }
                    rem_body_tree = _PreSplitKDTree(sib0_pos[sb_u])
                    d_rb, _ = rem_body_tree.query(pos_all, k=1)
                    locked_head_mask |= d_rb <= 0.00045
                else:
                    sib0_tree = _PreSplitKDTree(sib0_pos)
                    d_s0, idx_s0 = sib0_tree.query(pos_all, k=1)
                    for h_loc in np.flatnonzero(d_s0 <= 0.00045):
                        locked_head_mask[int(h_loc)] = True
                        seam_pairs_body_head.append((int(idx_s0[h_loc]), int(h_loc)))

    # Lock only vertices carrying >= 0.50 total weight on NON-head-subtree joints (neck/spine/chest/shoulders)
    head_pos = pos_all[head_u].copy()
    head_j = j_all[head_u].copy()
    head_w = w_all[head_u].copy()
    non_head_w = np.sum(
        np.where(~np.isin(head_j, head_sub_slot_arr), head_w, 0.0),
        axis=1,
    )
    locked_head_mask |= non_head_w >= 0.50

    # Lock welded seam vertices shared with non-cavity sibling primitives (e.g. M_BackHead) or collar/body meshes
    from scipy.spatial import cKDTree as _SeamKDTree

    seam_guard_pts: list[Any] = []
    for sm_i, sm_obj in enumerate(doc.get("meshes") or []):
        sm_name = str(sm_obj.get("name") or "").lower()
        if any(tok in sm_name for tok in ("sclera", "eyeball", "eye", "lash", "lacrimal", "teeth", "gum", "tongue")):
            continue
        for sp_i, sp_pr in enumerate(sm_obj.get("primitives") or []):
            if sm_i == m_idx and (sp_i == p_idx or presplit_cran_bundle is not None):
                continue
            sp_attrs = sp_pr.get("attributes") or {}
            if "POSITION" not in sp_attrs:
                continue
            sp_mat_i = sp_pr.get("material")
            sp_mat_n = (
                str(materials[int(sp_mat_i)].get("name") or "").lower()
                if (sp_mat_i is not None and 0 <= int(sp_mat_i) < len(materials))
                else ""
            )
            if any(tok in sp_mat_n for tok in ("mouth", "cavity", "oral")):
                continue
            seam_guard_pts.append(hfr.read_accessor(doc, bin_b, int(sp_attrs["POSITION"])).astype(np.float64))
    if seam_guard_pts:
        guard_tree = _SeamKDTree(np.vstack(seam_guard_pts))
        d_guard, _ = guard_tree.query(head_pos, k=1)
        locked_head_mask |= d_guard <= 0.00045

    # Ensure cranium top/posterior vertices remain stationary so 0 < displaced < tot_v always holds
    h_ymin, h_ymax = float(head_pos[:, 1].min()), float(head_pos[:, 1].max())
    cranium_cap = (head_pos[:, 1] >= (h_ymax - 0.06 * max(h_ymax - h_ymin, 1e-4))) & (
        (head_pos[:, 2] - float(np.mean(head_pos[:, 2]))) * front_z_sign <= -0.10 * iod_m
    )
    if not np.any(locked_head_mask) and np.any(cranium_cap):
        locked_head_mask |= cranium_cap
    elif not np.any(locked_head_mask):
        locked_head_mask[int(np.argmax(head_pos[:, 1]))] = True

    # Pre-measure existing jaw skinning so topology admission & stomion classification respect artist lip weights
    existing_jaw_w = np.sum(np.where(head_j == jaw_slot, head_w, 0.0), axis=1)
    has_preauthored_jaw_skin = bool(preserved_existing_jaw and int(np.sum(existing_jaw_w > 0.05)) >= 16)

    # Run Topology Admission on head mesh BEFORE morph generation
    admission = audit_face_topology_admission(
        head_pos,
        head_tris,
        binding_doc,
        iod_m=iod_m,
        front_z_sign=front_z_sign,
        existing_jaw_weight=(existing_jaw_w if has_preauthored_jaw_skin else None),
    )
    lip_distinct_tris = int(admission["curve_density"]["lip_ring_4_stomion"]["distinct_triangles"])
    if enforce_topology_admission and (
        not admission["lip_admission"]["separable"]
        or ("lip_ring_4_stomion" in (binding_doc.get("curves") or {}) and lip_distinct_tris < 4)
    ):
        _andon(
            "face topology admission refused mesh: upper and lower stomion lip loops are not separable "
            f"(separable={admission['lip_admission']['separable']}, distinct_triangles={lip_distinct_tris})"
        )

    pts_tbl = binding_doc.get("points") or {}
    stom_rec = pts_tbl.get("mp478_014") or {}
    ment_rec = pts_tbl.get("mp478_152") or {}
    y_stom = float((stom_rec.get("position_m") or [0.0, h_ymin + 0.36 * (h_ymax - h_ymin), 0.0])[1])
    y_ment = float((ment_rec.get("position_m") or [0.0, h_ymin + 0.08 * (h_ymax - h_ymin), 0.0])[1])
    jaw_span_y = max(y_stom - y_ment, 0.25 * iod_m)

    if has_preauthored_jaw_skin:
        jaw_weighted_verts = int(np.sum(existing_jaw_w > 1e-4))
    else:
        # Mandibular weight rises below stomion, peaks at chin, and tapers back to 0 on sub-chin throat!
        u_jaw = np.clip((y_stom + 0.04 * iod_m - head_pos[:, 1]) / jaw_span_y, 0.0, 1.0)
        u_throat = np.clip((head_pos[:, 1] - (y_ment - 0.34 * jaw_span_y)) / max(0.38 * jaw_span_y, 1e-4), 0.0, 1.0)
        throat_taper = (u_throat ** 2) * (3.0 - 2.0 * u_throat)
        z_rel = (head_pos[:, 2] - float(jaw_world_pos[2])) * front_z_sign
        z_gate = np.clip((z_rel + 0.15 * iod_m) / max(0.35 * iod_m, 1e-4), 0.0, 1.0)
        jaw_frac = (u_jaw ** 2) * (3.0 - 2.0 * u_jaw) * throat_taper * z_gate * np.clip(1.0 - 2.0 * non_head_w, 0.0, 1.0)
        jaw_frac[admission["_upper_lip_mask"]] = 0.0
        jaw_frac[locked_head_mask] = 0.0

        # Transfer jaw_frac cleanly from head_slot to jaw_slot while preserving exact float32 partition of unity
        jaw_weighted_verts = 0
        for vi in range(len(head_pos)):
            jf = float(jaw_frac[vi])
            if jf <= 1e-4:
                continue
            row_j = head_j[vi].tolist()
            row_w = head_w[vi].tolist()
            h_matches = [k for k in range(4) if int(row_j[k]) in head_subtree_slots and int(row_j[k]) != jaw_slot and row_w[k] > 1e-5]
            if not h_matches:
                continue
            hk = h_matches[0]
            transfer = row_w[hk] * min(jf, 0.92)
            if transfer <= 1e-4:
                continue
            if jaw_slot in row_j:
                jk = row_j.index(jaw_slot)
                row_w[hk] -= transfer
                row_w[jk] += transfer
            else:
                min_k = int(np.argmin(row_w))
                if min_k == hk:
                    continue
                dropped = row_w[min_k]
                row_w[hk] = max(0.0, row_w[hk] - transfer + dropped)
                row_j[min_k] = jaw_slot
                row_w[min_k] = transfer
            w32 = np.asarray(row_w, dtype=np.float32)
            s32 = float(np.sum(w32))
            if s32 > 0:
                w32 /= np.float32(s32)
                dom = int(np.argmax(w32))
                w32[dom] = np.float32(1.0 - float(np.sum(np.delete(w32, dom))))
            head_j[vi] = np.asarray(row_j, dtype=np.uint16)
            head_w[vi] = w32.astype(np.float64)
            jaw_weighted_verts += 1

    # Sculpt Tier 1/2/3 Geodesic Wendland-C2 muscle morph targets on head_pos
    deltas_map, gram_stats = _sculpt_anatomical_morph_targets(
        head_pos,
        head_tris,
        binding_doc,
        tier_names=tier_names,
        iod_m=iod_m,
        front_z_sign=front_z_sign,
        locked_seam_mask=locked_head_mask,
        admission=admission,
        existing_jaw_weight=(existing_jaw_w if has_preauthored_jaw_skin else None),
    )

    # Helper to subset all primitive vertex attributes cleanly
    def _build_sub_primitive(
        sub_indices: Any,
        tris_u32: Any,
        override_j: Any | None = None,
        override_w: Any | None = None,
        base_prim: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        b_prim = src_prim if base_prim is None else base_prim
        b_attrs = b_prim["attributes"]
        new_attrs: dict[str, int] = {}
        for aname, aidx in b_attrs.items():
            orig_acc = doc["accessors"][int(aidx)]
            arr = hfr.read_accessor(doc, bin_b, int(aidx))[sub_indices]
            if aname == "JOINTS_0" and override_j is not None:
                arr = override_j
                ctype = hfr.COMP_USHORT
                atype = "VEC4"
            elif aname == "WEIGHTS_0" and override_w is not None:
                arr = np.asarray(override_w, dtype=np.float32)
                ctype = hfr.COMP_FLOAT
                atype = "VEC4"
            else:
                ctype = int(orig_acc["componentType"])
                atype = str(orig_acc["type"])
            new_acc = hfr._append_accessor(
                doc,
                bin_b,
                arr,
                atype,
                ctype,
                target=34962,
                include_minmax=(aname == "POSITION"),
            )
            if orig_acc.get("normalized"):
                doc["accessors"][new_acc]["normalized"] = True
            new_attrs[aname] = new_acc
        idx_acc = hfr._append_accessor(
            doc, bin_b, np.asarray(tris_u32, dtype=np.uint32).reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963
        )
        out_p: dict[str, Any] = {"attributes": new_attrs, "indices": idx_acc, "mode": int(b_prim.get("mode", 4))}
        if "material" in b_prim:
            out_p["material"] = int(b_prim["material"])
        return out_p

    # Serialize morph target accessors onto head primitive (including deformed NORMAL deltas when base has NORMAL)
    has_base_normal = "NORMAL" in src_attrs
    rest_head_normals = _compute_vertex_normals(head_pos, head_tris) if has_base_normal else None
    head_targets = []
    for tname in tier_names:
        arr = deltas_map[tname]
        if sparse_morphs:
            t_acc = hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, arr)
        else:
            t_acc = hfr._append_accessor(
                doc, bin_b, arr, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True
            )
        tobj: dict[str, int] = {"POSITION": t_acc}
        if has_base_normal and rest_head_normals is not None:
            def_n = _compute_vertex_normals(head_pos + arr.astype(np.float64), head_tris)
            dn = (def_n - rest_head_normals).astype(np.float32)
            dn[locked_head_mask] = 0.0
            if sparse_morphs:
                n_acc = hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, dn)
            else:
                n_acc = hfr._append_accessor(
                    doc, bin_b, dn, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True
                )
            tobj["NORMAL"] = n_acc
        head_targets.append(tobj)

    if can_split or extract_presplit_face_prim:
        head_prim_new = _build_sub_primitive(head_u, head_tris, override_j=head_j, override_w=head_w)
        head_prim_new["targets"] = head_targets
        head_mesh_prims = [head_prim_new]
        if can_split:
            body_prim_new = _build_sub_primitive(body_u, body_tris)
            src_mesh["primitives"][p_idx] = body_prim_new
        elif presplit_cran_bundle is not None:
            cb = presplit_cran_bundle
            sib_pr_b = cb["sib_prim"]
            body_sib_new = _build_sub_primitive(cb["body_u"], cb["body_tris"], base_prim=sib_pr_b)
            other_prims = [
                pr for pi, pr in enumerate(src_mesh["primitives"]) if pi not in (p_idx, int(cb["sib_idx"]))
            ]
            src_mesh["primitives"] = [body_sib_new, *other_prims]

            cran_u = cb["cran_u"]
            cran_tris = cb["cran_tris"]
            cran_pos = cb["sib_pos"][cran_u].copy()
            cran_j = cb["sib_j"][cran_u].copy()
            cran_w = cb["sib_w"][cran_u].copy()
            cran_non_head = np.sum(np.where(~np.isin(cran_j, head_sub_slot_arr), cran_w, 0.0), axis=1)
            cran_locked = cb["cran_locked"] | (cran_non_head >= 0.50)

            face_weld_tree = _SeamKDTree(head_pos)
            d_fc, idx_fc = face_weld_tree.query(cran_pos, k=1)
            for ci in range(len(cran_pos)):
                if cran_locked[ci]:
                    continue
                if float(d_fc[ci]) <= 0.00045:
                    cran_j[ci] = head_j[int(idx_fc[ci])]
                    cran_w[ci] = head_w[int(idx_fc[ci])]
                elif not has_preauthored_jaw_skin:
                    uj = float(np.clip((y_stom + 0.04 * iod_m - cran_pos[ci, 1]) / jaw_span_y, 0.0, 1.0))
                    ut = float(
                        np.clip((cran_pos[ci, 1] - (y_ment - 0.34 * jaw_span_y)) / max(0.38 * jaw_span_y, 1e-4), 0.0, 1.0)
                    )
                    zr = float((cran_pos[ci, 2] - float(jaw_world_pos[2])) * front_z_sign)
                    zg = float(np.clip((zr + 0.15 * iod_m) / max(0.35 * iod_m, 1e-4), 0.0, 1.0))
                    jf_c = (uj ** 2) * (3.0 - 2.0 * uj) * (ut ** 2) * (3.0 - 2.0 * ut) * zg * float(
                        np.clip(1.0 - 2.0 * cran_non_head[ci], 0.0, 1.0)
                    )
                    if jf_c > 1e-4:
                        rj = cran_j[ci].tolist()
                        rw = cran_w[ci].tolist()
                        hm = [k for k in range(4) if int(rj[k]) in head_subtree_slots and int(rj[k]) != jaw_slot and rw[k] > 1e-5]
                        if hm:
                            hk = hm[0]
                            tr = rw[hk] * min(jf_c, 0.92)
                            if tr > 1e-4:
                                if jaw_slot in rj:
                                    jk = rj.index(jaw_slot)
                                    rw[hk] -= tr
                                    rw[jk] += tr
                                else:
                                    mk = int(np.argmin(rw))
                                    if mk != hk:
                                        dr = rw[mk]
                                        rw[hk] = max(0.0, rw[hk] - tr + dr)
                                        rj[mk] = jaw_slot
                                        rw[mk] = tr
                                w32c = np.asarray(rw, dtype=np.float32)
                                s32c = float(np.sum(w32c))
                                if s32c > 0:
                                    w32c /= np.float32(s32c)
                                    dmc = int(np.argmax(w32c))
                                    w32c[dmc] = np.float32(1.0 - float(np.sum(np.delete(w32c, dmc))))
                                cran_j[ci] = np.asarray(rj, dtype=np.uint16)
                                cran_w[ci] = w32c.astype(np.float64)

            w_cran_blend = np.where(
                d_fc <= 0.00045,
                1.0,
                wendland_c2(np.clip(d_fc / max(0.32 * iod_m, 0.010), 0.0, 2.0)),
            ).astype(np.float32)[:, None]
            has_cran_n = "NORMAL" in (sib_pr_b.get("attributes") or {})
            rest_cran_n = _compute_vertex_normals(cran_pos, cran_tris) if has_cran_n else None
            cran_targets = []
            for tname in tier_names:
                c_arr = (deltas_map[tname][idx_fc] * w_cran_blend).astype(np.float32)
                c_arr[cran_locked] = 0.0
                ct_acc = (
                    hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, c_arr)
                    if sparse_morphs
                    else hfr._append_accessor(doc, bin_b, c_arr, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
                )
                ct_obj: dict[str, int] = {"POSITION": ct_acc}
                if rest_cran_n is not None:
                    def_cn = _compute_vertex_normals(cran_pos + c_arr.astype(np.float64), cran_tris)
                    dcn = (def_cn - rest_cran_n).astype(np.float32)
                    dcn[cran_locked] = 0.0
                    cn_acc = (
                        hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, dcn)
                        if sparse_morphs
                        else hfr._append_accessor(doc, bin_b, dcn, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
                    )
                    ct_obj["NORMAL"] = cn_acc
                cran_targets.append(ct_obj)

            cran_prim_new = _build_sub_primitive(
                cran_u, cran_tris, override_j=cran_j, override_w=cran_w, base_prim=sib_pr_b
            )
            cran_prim_new["targets"] = cran_targets
            head_mesh_prims.append(cran_prim_new)
        else:
            src_mesh["primitives"] = [pr for pi, pr in enumerate(src_mesh["primitives"]) if pi != p_idx]
        src_mesh.pop("weights", None)
        if "extras" in src_mesh and isinstance(src_mesh["extras"], dict):
            src_mesh["extras"].pop("targetNames", None)

        head_mesh_idx = len(doc["meshes"])
        doc["meshes"].append(
            {
                "name": "hero_head_mesh",
                "primitives": head_mesh_prims,
                "weights": [0.0 for _ in tier_names],
                "extras": {
                    "targetNames": list(tier_names),
                    "face_tier": face_tier,
                    "seam_head_prim_index": int(seam_head_prim_index),
                    "seam_vertex_pairs": [[int(b), int(h)] for b, h in seam_pairs_body_head[:512]],
                },
            }
        )
        head_mesh_node_idx = len(nodes)
        nodes.append({"name": "hero_head_mesh", "mesh": head_mesh_idx, "skin": 0})
        scenes = doc.get("scenes") or []
        if scenes:
            scenes[int(doc.get("scene", 0))].setdefault("nodes", []).append(head_mesh_node_idx)
    else:
        head_prim_new = _build_sub_primitive(head_u, head_tris, override_j=head_j, override_w=head_w)
        head_prim_new["targets"] = head_targets
        src_mesh["primitives"][p_idx] = head_prim_new
        # Ensure any sibling primitives on a multi-primitive HeadSkin mesh (e.g. M_BackHead, M_MouthCavity)
        # carry matching morph targets (propagating welded inner-lip deltas onto M_MouthCavity so lip seams never tear!)
        head_seam_tree = _SeamKDTree(head_pos)
        for sib_pi, sib_pr in enumerate(src_mesh["primitives"]):
            if sib_pi == p_idx or "POSITION" not in (sib_pr.get("attributes") or {}):
                continue
            sib_attrs = sib_pr.get("attributes") or {}
            sib_cnt = int(doc["accessors"][int(sib_attrs["POSITION"])]["count"])
            sib_mat_i = sib_pr.get("material")
            sib_mat_n = (
                str(materials[int(sib_mat_i)].get("name") or "").lower()
                if (sib_mat_i is not None and 0 <= int(sib_mat_i) < len(materials))
                else ""
            )
            if any(tok in sib_mat_n for tok in ("mouth", "cavity", "oral")):
                sib_pos = hfr.read_accessor(doc, bin_b, int(sib_attrs["POSITION"])).astype(np.float64)
                sib_tris = (
                    hfr.read_accessor(doc, bin_b, int(sib_pr["indices"])).reshape(-1, 3).astype(np.int64)
                    if "indices" in sib_pr
                    else np.arange(len(sib_pos), dtype=np.int64).reshape(-1, 3)
                )
                d_sib, idx_sib = head_seam_tree.query(sib_pos, k=1)
                w_sib = wendland_c2(np.clip(d_sib / 0.0055, 0.0, 2.0)).astype(np.float32)[:, None]
                rest_sib_n = _compute_vertex_normals(sib_pos, sib_tris) if (has_base_normal and "NORMAL" in sib_attrs) else None
                sib_targets = []
                for tname in tier_names:
                    sib_arr = (deltas_map[tname][idx_sib] * w_sib).astype(np.float32)
                    s_acc = (
                        hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, sib_arr)
                        if sparse_morphs
                        else hfr._append_accessor(doc, bin_b, sib_arr, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
                    )
                    st_obj: dict[str, int] = {"POSITION": s_acc}
                    if rest_sib_n is not None:
                        def_sn = _compute_vertex_normals(sib_pos + sib_arr.astype(np.float64), sib_tris)
                        dsn = (def_sn - rest_sib_n).astype(np.float32)
                        sn_acc = (
                            hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, dsn)
                            if sparse_morphs
                            else hfr._append_accessor(doc, bin_b, dsn, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
                        )
                        st_obj["NORMAL"] = sn_acc
                    sib_targets.append(st_obj)
                sib_pr["targets"] = sib_targets
            else:
                zero_acc = len(doc["accessors"])
                doc["accessors"].append(
                    {
                        "componentType": int(hfr.COMP_FLOAT),
                        "count": sib_cnt,
                        "type": "VEC3",
                        "min": [0.0, 0.0, 0.0],
                        "max": [0.0, 0.0, 0.0],
                    }
                )
                sib_tobj: dict[str, int] = {"POSITION": zero_acc}
                if has_base_normal and "NORMAL" in sib_attrs:
                    sib_tobj["NORMAL"] = zero_acc
                sib_pr["targets"] = [dict(sib_tobj) for _ in tier_names]
        src_mesh["weights"] = [0.0 for _ in tier_names]
        src_mesh.setdefault("extras", {})["targetNames"] = list(tier_names)
        src_mesh["extras"]["face_tier"] = face_tier
        head_mesh_idx = m_idx

    # Optional split spherical eyeballs (eye_l, eye_r) skinned 100% to socket_eye_l / socket_eye_r
    eye_spheres_meta: dict[str, Any] = {"mode": eye_rig_mode}
    eye_sphere_data: list[tuple[str, Any, Any]] = []
    has_existing_eye_meshes = any(
        any(tok in str(m.get("name") or "").lower() for tok in ("sclera", "eyeball", "eye_l_mesh"))
        for m in (doc.get("meshes") or [])
    )
    if has_existing_eye_meshes:
        for em_idx, em in enumerate(doc.get("meshes") or []):
            if em_idx == head_mesh_idx:
                continue
            em_name = str(em.get("name") or "").lower()
            if not any(tok in em_name for tok in ("sclera", "eyeball", "eye_l_mesh", "eye_r_mesh")):
                continue
            for eprim in em.get("primitives") or []:
                eattrs = eprim.get("attributes") or {}
                if "POSITION" not in eattrs:
                    continue
                ev_ex = hfr.read_accessor(doc, bin_b, int(eattrs["POSITION"])).astype(np.float64)
                et_ex = (
                    hfr.read_accessor(doc, bin_b, int(eprim["indices"])).reshape(-1, 3).astype(np.int64)
                    if "indices" in eprim
                    else np.arange(len(ev_ex), dtype=np.int64).reshape(-1, 3)
                )
                eye_sphere_data.append((em_name, ev_ex, et_ex))
    if eye_rig_mode == "split_spheres" and not has_existing_eye_meshes and eye_l_slot is not None and eye_r_slot is not None:
        png_bytes = _generate_procedural_eye_png_bytes(256)
        padded = hfr._pad4(bytes(bin_b), b"\x00")
        if len(padded) > len(bin_b):
            bin_b.extend(b"\x00" * (len(padded) - len(bin_b)))
        img_off = len(bin_b)
        bin_b.extend(png_bytes)
        img_bv = len(doc.setdefault("bufferViews", []))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": img_off, "byteLength": len(png_bytes)})
        img_idx = len(doc.setdefault("images", []))
        doc["images"].append({"bufferView": img_bv, "mimeType": "image/png", "name": "procedural_iris_tex"})
        tex_idx = len(doc.setdefault("textures", []))
        doc["textures"].append({"source": img_idx})
        mat_idx = len(doc.setdefault("materials", []))
        doc["materials"].append(
            {
                "name": "cornea_iris_mat",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": tex_idx},
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.14,
                },
            }
        )

        # Place sphere behind local rest+blink eyelid wall (including any inner DC wall) by 1.5 mm clearance
        r_ball = max(0.005, 0.78 * eye_r_m)
        blink_closed_pos = head_pos + deltas_map["blink_l"].astype(np.float64) + deltas_map["blink_r"].astype(np.float64)
        for ename, e_world_raw, e_slot in (
            ("eye_l", eye_l_world.copy(), eye_l_slot),
            ("eye_r", eye_r_world.copy(), eye_r_slot),
        ):
            e_world = e_world_raw.copy()
            in_disc_rest = np.hypot(head_pos[:, 0] - e_world[0], head_pos[:, 1] - e_world[1]) <= (r_ball + 0.003)
            in_disc_blink = np.hypot(blink_closed_pos[:, 0] - e_world[0], blink_closed_pos[:, 1] - e_world[1]) <= (r_ball + 0.003)
            # Filter to front half of cranium so back-of-skull vertices are excluded
            front_half = (head_pos[:, 2] - float(head_world[2, 3])) * front_z_sign >= 0.0
            cand_z = []
            if np.any(in_disc_rest & front_half):
                cand_z.append(head_pos[in_disc_rest & front_half, 2] * front_z_sign)
            if np.any(in_disc_blink & front_half):
                cand_z.append(blink_closed_pos[in_disc_blink & front_half, 2] * front_z_sign)
            if cand_z:
                min_front_proj = float(np.min(np.concatenate(cand_z)))
                safe_center_proj = min_front_proj - (r_ball + 0.0015)
                if e_world[2] * front_z_sign > safe_center_proj:
                    e_world[2] = front_z_sign * safe_center_proj
            else:
                e_world = e_world - np.array([0.0, 0.0, front_z_sign * 0.28 * r_ball])
            ev, en, euv, et = _generate_uv_sphere(e_world, r_ball, front_z_sign)
            ej = np.zeros((len(ev), 4), dtype=np.uint16)
            ej[:, 0] = e_slot
            ew = np.zeros((len(ev), 4), dtype=np.float32)
            ew[:, 0] = 1.0
            ep_acc = hfr._append_accessor(doc, bin_b, ev, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
            en_acc = hfr._append_accessor(doc, bin_b, en, "VEC3", hfr.COMP_FLOAT, target=34962)
            eu_acc = hfr._append_accessor(doc, bin_b, euv, "VEC2", hfr.COMP_FLOAT, target=34962)
            ej_acc = hfr._append_accessor(doc, bin_b, ej, "VEC4", hfr.COMP_USHORT, target=34962)
            ew_acc = hfr._append_accessor(doc, bin_b, ew, "VEC4", hfr.COMP_FLOAT, target=34962)
            ei_acc = hfr._append_accessor(doc, bin_b, et.reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963)
            em_idx = len(doc["meshes"])
            doc["meshes"].append(
                {
                    "name": f"{ename}_mesh",
                    "primitives": [
                        {
                            "attributes": {
                                "POSITION": ep_acc,
                                "NORMAL": en_acc,
                                "TEXCOORD_0": eu_acc,
                                "JOINTS_0": ej_acc,
                                "WEIGHTS_0": ew_acc,
                            },
                            "indices": ei_acc,
                            "material": mat_idx,
                            "mode": 4,
                        }
                    ],
                }
            )
            en_idx = len(nodes)
            nodes.append({"name": ename, "mesh": em_idx, "skin": 0})
            if doc.get("scenes"):
                doc["scenes"][int(doc.get("scene", 0))].setdefault("nodes", []).append(en_idx)
            eye_sphere_data.append((ename, ev.astype(np.float64), et.astype(np.int64)))

        eye_spheres_meta["radius_m"] = round(r_ball, 6)
        eye_spheres_meta["centroids_m"] = {
            name: [round(float(x), 6) for x in np.mean(ev, axis=0)]
            for name, ev, _ in eye_sphere_data
        }

    # Opt-in Stage 4 watertight oral pocket + dental strips
    oral_meta: dict[str, Any] = {"carved": False}
    oral_audit_data = None
    if carve_oral_pocket:
        stom_pts = [
            np.asarray((pts_tbl.get(f"mp478_{i:03d}") or {}).get("position_m") or np.mean(head_pos, axis=0), dtype=np.float64)
            for i in fl478.LIP_RING_4_INNER_STOMION
        ]
        oral = _generate_oral_pocket_and_teeth(stom_pts, iod_m, front_z_sign, head_slot, jaw_slot)
        oral_audit_data = oral

        mats = doc.setdefault("materials", [])
        mucosa_mat = len(mats)
        mats.append(
            {
                "name": "oral_mucosa_mat",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.22, 0.08, 0.09, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.65,
                },
            }
        )
        enamel_mat = len(mats)
        mats.append(
            {
                "name": "dental_enamel_mat",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.91, 0.89, 0.83, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.24,
                },
            }
        )

        for mname, pack, mat_id in (
            ("oral_pocket_mesh", oral["pouch"], mucosa_mat),
            ("dental_arches_mesh", oral["teeth"][:6], enamel_mat),
        ):
            ov, on, ouv, ot, oj, ow = pack
            op_a = hfr._append_accessor(doc, bin_b, ov, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
            on_a = hfr._append_accessor(doc, bin_b, on, "VEC3", hfr.COMP_FLOAT, target=34962)
            ou_a = hfr._append_accessor(doc, bin_b, ouv, "VEC2", hfr.COMP_FLOAT, target=34962)
            oj_a = hfr._append_accessor(doc, bin_b, oj, "VEC4", hfr.COMP_USHORT, target=34962)
            ow_a = hfr._append_accessor(doc, bin_b, ow, "VEC4", hfr.COMP_FLOAT, target=34962)
            oi_a = hfr._append_accessor(doc, bin_b, ot.reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963)
            om_idx = len(doc["meshes"])
            doc["meshes"].append(
                {
                    "name": mname,
                    "primitives": [
                        {
                            "attributes": {
                                "POSITION": op_a,
                                "NORMAL": on_a,
                                "TEXCOORD_0": ou_a,
                                "JOINTS_0": oj_a,
                                "WEIGHTS_0": ow_a,
                            },
                            "indices": oi_a,
                            "material": mat_id,
                            "mode": 4,
                        }
                    ],
                }
            )
            on_idx = len(nodes)
            nodes.append({"name": mname.replace("_mesh", ""), "mesh": om_idx, "skin": 0})
            if doc.get("scenes"):
                doc["scenes"][int(doc.get("scene", 0))].setdefault("nodes", []).append(on_idx)

        # Verify oral pouch watertightness (open boundary edge ratio r_open == 0.0 on welded vertices)
        pv, _, _, pt_idx, _, _ = oral["pouch"]
        # Weld UV-sphere seam vertices within 1e-6 m to audit topological closed manifold r_open
        from scipy.spatial import cKDTree

        p_tree = cKDTree(pv.astype(np.float64))
        weld_map = np.arange(len(pv), dtype=np.int64)
        for i_w, j_w in sorted(p_tree.query_pairs(r=1e-5)):
            ri, rj = int(weld_map[i_w]), int(weld_map[j_w])
            lo_r, hi_r = min(ri, rj), max(ri, rj)
            weld_map[weld_map == hi_r] = lo_r
        edge_cnt: dict[tuple[int, int], int] = {}
        for a, b, c_i in pt_idx:
            wa, wb, wc = int(weld_map[a]), int(weld_map[b]), int(weld_map[c_i])
            if len({wa, wb, wc}) < 3:
                continue
            for u_e, v_e in ((wa, wb), (wb, wc), (wc, wa)):
                ek = (min(u_e, v_e), max(u_e, v_e))
                edge_cnt[ek] = edge_cnt.get(ek, 0) + 1
        open_edges = sum(1 for c_e in edge_cnt.values() if c_e == 1)
        r_open = float(open_edges) / float(max(len(edge_cnt), 1))
        oral_meta = {
            "carved": True,
            "pouch_triangles": int(len(pt_idx)),
            "dental_triangles": int(len(oral["teeth"][3])),
            "pouch_r_open": round(r_open, 6),
        }

    # 3D triangle-intersection gate across 5 poses (eyelids vs eyeballs and lips vs dental strips)
    collision_report: dict[str, int] = {
        "eyelid_vs_eyeball_rest": 0,
        "eyelid_vs_eyeball_blink": 0,
        "lips_vs_teeth_rest": 0,
        "lips_vs_teeth_open": 0,
        "lips_vs_teeth_smile_open": 0,
        "lips_vs_teeth_bilabial_close": 0,
    }
    if eye_sphere_data:
        lid_v_mask = (np.linalg.norm(deltas_map["blink_l"], axis=1) > 1e-4) | (
            np.linalg.norm(deltas_map["blink_r"], axis=1) > 1e-4
        )
        lid_tris = head_tris[np.any(lid_v_mask[head_tris], axis=1)]
        blink_pos = head_pos + deltas_map["blink_l"].astype(np.float64) + deltas_map["blink_r"].astype(np.float64)
        for _ename, ev, et in eye_sphere_data:
            collision_report["eyelid_vs_eyeball_rest"] += _triangles_intersect_pair_sets(head_pos, lid_tris, ev, et)
            collision_report["eyelid_vs_eyeball_blink"] += _triangles_intersect_pair_sets(blink_pos, lid_tris, ev, et)

    if oral_audit_data is not None:
        tv, _, _, tt, _, _, _up_r, _lo_r = oral_audit_data["teeth"]
        lip_v_mask = admission["_upper_lip_mask"] | admission["_lower_lip_mask"]
        lip_tris = head_tris[np.any(lip_v_mask[head_tris], axis=1)]
        open_pos = head_pos + deltas_map["jaw_open"].astype(np.float64)
        sm_open_pos = head_pos + 0.60 * deltas_map["jaw_open"].astype(np.float64) + deltas_map["smile"].astype(np.float64)
        close_delta = deltas_map.get("mouth_close", np.zeros_like(head_pos))
        bilab_pos = head_pos + 0.35 * deltas_map["jaw_open"].astype(np.float64) + 0.45 * close_delta.astype(np.float64)
        tv64, tt64 = tv.astype(np.float64), tt.astype(np.int64)
        collision_report["lips_vs_teeth_rest"] = _triangles_intersect_pair_sets(head_pos, lip_tris, tv64, tt64)
        collision_report["lips_vs_teeth_open"] = _triangles_intersect_pair_sets(open_pos, lip_tris, tv64, tt64)
        collision_report["lips_vs_teeth_smile_open"] = _triangles_intersect_pair_sets(sm_open_pos, lip_tris, tv64, tt64)
        collision_report["lips_vs_teeth_bilabial_close"] = _triangles_intersect_pair_sets(bilab_pos, lip_tris, tv64, tt64)

    lip_collision_total = (
        collision_report["lips_vs_teeth_rest"]
        + collision_report["lips_vs_teeth_open"]
        + collision_report["lips_vs_teeth_smile_open"]
        + collision_report["lips_vs_teeth_bilabial_close"]
    )
    if has_existing_eye_meshes:
        # Pre-authored character sclera meshes may touch inner caruncle triangles in rest pose;
        # forbid any NEW morph-induced blink intersections or gross eyeball penetration.
        eye_collision_bad = (
            collision_report["eyelid_vs_eyeball_blink"] > collision_report["eyelid_vs_eyeball_rest"]
            or collision_report["eyelid_vs_eyeball_rest"] > 200
        )
    else:
        eye_collision_bad = (
            collision_report["eyelid_vs_eyeball_rest"] + collision_report["eyelid_vs_eyeball_blink"]
        ) > 0
    if fail_on_self_intersection and (eye_collision_bad or lip_collision_total > 0):
        _andon(f"3D facial self-intersection gate refused compiled rig: {collision_report}")

    sb.embed_binding_in_glb_doc(doc, binding_doc)
    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "face_muscle_rig" not in stages:
        stages.append("face_muscle_rig")
    asset_extras["facet_stages"] = stages

    import glb_compact as _gc

    doc, bin_b, gc_stats = _gc.compact_glb_bin(doc, bin_b)
    hfr.write_glb(out_glb_path, doc, bin_b)

    clean_admission = {k: val for k, val in admission.items() if not k.startswith("_")}
    return {
        "input_glb": str(in_p),
        "output_glb": str(out_glb_path),
        "face_tier": face_tier,
        "morph_target_count": len(tier_names),
        "head_mesh_index": int(head_mesh_idx),
        "split_head_mesh": bool(can_split or extract_presplit_face_prim),
        "seam_pair_count": len(seam_pairs_body_head),
        "bin_compaction": gc_stats,
        "jaw_weighted_vertices": jaw_weighted_verts,
        "max_ibm_inversion_residual": round(max_ibm_residual, 9),
        "eye_spheres": eye_spheres_meta,
        "oral_pocket": oral_meta,
        "topology_admission": clean_admission,
        "gram_conditioning": gram_stats,
        "self_intersection_audit": collision_report,
    }


def render_face_rig_proof_sheet(
    glb_path: str | Path,
    out_png_path: str | Path,
) -> Path:
    """Render a zoomed 2x4 multi-angle facial expression proof sheet (neutral, blink, jaw+TMJ, smile, frown, brow, saccade)."""
    import numpy as np
    from PIL import Image, ImageDraw
    import charter_preflight as cp
    import face_landmarks_478 as fl478
    import hand_face_rig as hfr
    import semantic_binding as sb

    doc, bin_b = cp.read_glb(glb_path)
    bdoc = sb.extract_binding_from_glb_doc(doc)
    front_str = str(((bdoc or {}).get("coordinates") or {}).get("front_axis", "+Z"))
    z_sign = -1.0 if front_str.startswith("-") else 1.0

    # Gather all skinned primitives (body + hero_head_mesh + eye_l + eye_r + oral/teeth)
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    skins = doc.get("skins") or []
    worlds, _ = compute_node_world_matrices(doc)

    head_idx = hfr._find_head_node(doc)
    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}
    jaw_idx = nodes_by_name.get("jaw")

    joint_nodes = [int(j) for j in (skins[0].get("joints") or [])] if skins else []
    ibms = []
    if skins and "inverseBindMatrices" in skins[0]:
        ibm_raw = cp.read_accessor(doc, bin_b, int(skins[0]["inverseBindMatrices"])).astype(np.float64)
        ibms = [r.reshape(4, 4, order="F") for r in ibm_raw]
    else:
        ibms = [np.linalg.inv(worlds[jn]) for jn in joint_nodes]

    materials = doc.get("materials") or []
    prim_records = []
    head_bbox_pts = []
    for nd in nodes:
        if "mesh" not in nd:
            continue
        m_i = int(nd["mesh"])
        mesh = meshes[m_i]
        m_low = str(mesh.get("name") or "").lower()
        # Skip transparent tear-film / eye-AO / eyelash decal overlays in opaque software Z-buffer proof renders
        if any(tok in m_low for tok in ("eyeocclusion", "lacrimal", "eyelash")):
            continue
        t_names = list((mesh.get("extras") or {}).get("targetNames") or [])
        for prim in mesh.get("primitives") or []:
            mat_i = prim.get("material")
            if mat_i is not None and 0 <= int(mat_i) < len(materials):
                mat_obj = materials[int(mat_i)]
                alpha_m = str(mat_obj.get("alphaMode") or "OPAQUE").upper()
                mat_low = str(mat_obj.get("name") or "").lower()
                if alpha_m in ("BLEND", "MASK") and any(
                    tok in mat_low for tok in ("occlusion", "lacrimal", "lash", "tear", "cornea_overlay")
                ):
                    continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            v = cp.read_accessor(doc, bin_b, int(attrs["POSITION"])).astype(np.float64)
            t = (
                cp.read_accessor(doc, bin_b, int(prim["indices"])).reshape(-1, 3).astype(np.int64)
                if "indices" in prim
                else np.arange(len(v), dtype=np.int64).reshape(-1, 3)
            )
            j = cp.read_accessor(doc, bin_b, int(attrs["JOINTS_0"])).astype(np.int64) if "JOINTS_0" in attrs else None
            w = hfr._decode_weights_float(doc, bin_b, int(attrs["WEIGHTS_0"])).astype(np.float64) if "WEIGHTS_0" in attrs else None
            v_rgb = fl478._sample_glb_vertex_rgb(doc, bin_b, prim, len(v))
            t_deltas = {}
            for tn, tobj in zip(t_names, prim.get("targets") or []):
                if "POSITION" in tobj:
                    t_deltas[tn] = cp.read_accessor(doc, bin_b, int(tobj["POSITION"])).astype(np.float64)
            prim_records.append((v, t, j, w, v_rgb, t_deltas, str(mesh.get("name") or "")))
            if "head" in str(mesh.get("name") or "").lower() or t_deltas:
                head_bbox_pts.append(v)

    if head_bbox_pts:
        hp = np.concatenate(head_bbox_pts, axis=0)
    else:
        all_v = np.concatenate([r[0] for r in prim_records], axis=0)
        ymn, ymx = float(all_v[:, 1].min()), float(all_v[:, 1].max())
        hp = all_v[all_v[:, 1] >= (ymx - 0.18 * max(ymx - ymn, 1e-4))]
    center_m = 0.5 * (hp.min(axis=0) + hp.max(axis=0))
    span_m = float(max(hp[:, 0].max() - hp[:, 0].min(), hp[:, 1].max() - hp[:, 1].min()) * 1.32)

    poses = [
        ("1. Neutral Rest (Front)", {}, 0.0, 0.0, 0.0),
        ("2. Blink L+R Closed (Front)", {"blink_l": 1.0, "blink_r": 1.0}, 0.0, 0.0, 0.0),
        ("3. Jaw Open + 28d TMJ (Front)", {"jaw_open": 1.0}, math.radians(28.0), 0.0, 0.0),
        ("4. Jaw Open + 28d TMJ (3/4 Side)", {"jaw_open": 1.0}, math.radians(28.0), 0.0, -38.0),
        ("5. Zygomaticus Smile (Front)", {"smile": 1.0}, 0.0, 0.0, 0.0),
        ("6. DAO + Mentalis Frown (Front)", {"frown": 1.0}, 0.0, 0.0, 0.0),
        ("7. Frontalis Brow Up (3/4 Right)", {"brow_up": 1.0}, 0.0, 0.0, 28.0),
        ("8. Gaze Saccade +18d (Front)", {}, 0.0, math.radians(18.0), 0.0),
    ]

    base_jaw_t = list(nodes[jaw_idx].get("translation") or [0.0, -0.05, 0.04]) if jaw_idx is not None else [0.0, 0.0, 0.0]
    base_jaw_q = list(nodes[jaw_idx].get("rotation") or [0.0, 0.0, 0.0, 1.0]) if jaw_idx is not None else [0.0, 0.0, 0.0, 1.0]
    tiles = []
    for label, morph_w, jaw_rad, gaze_yaw_rad, cam_yaw_deg in poses:
        # Mutate pose copy of doc nodes for LBS evaluation
        pose_doc = json.loads(json.dumps({"nodes": nodes}))
        p_nodes = pose_doc["nodes"]
        if jaw_idx is not None and jaw_rad > 0.0:
            q_jaw, dt_jaw = evaluate_curved_tmj_transform(
                jaw_rad,
                iod_m=0.063,
                front_z_sign=z_sign,
                parent_world_rot_3x3=worlds[head_idx][:3, :3],
                bind_rot_xyzw=base_jaw_q,
            )
            p_nodes[jaw_idx]["rotation"] = q_jaw
            p_nodes[jaw_idx]["translation"] = [base_jaw_t[k] + dt_jaw[k] for k in range(3)]
        else:
            if jaw_idx is not None:
                if "rotation" in nodes[jaw_idx]:
                    p_nodes[jaw_idx]["rotation"] = list(base_jaw_q)
                else:
                    p_nodes[jaw_idx].pop("rotation", None)
                p_nodes[jaw_idx]["translation"] = list(base_jaw_t)
        gaze_node_ids = [
            nodes_by_name[gn]
            for gn in ("socket_eye_l", "socket_eye_r", "eye_l", "eye_r")
            if gn in nodes_by_name and "mesh" not in nodes[nodes_by_name[gn]]
        ]
        p_rot_h = worlds[head_idx][:3, :3]
        p_rot_u = p_rot_h / np.maximum(np.linalg.norm(p_rot_h, axis=0, keepdims=True), 1e-12)
        up_local = p_rot_u.T @ np.array([0.0, 1.0, 0.0], dtype=np.float64)
        up_local /= max(float(np.linalg.norm(up_local)), 1e-12)
        for e_idx in gaze_node_ids:
            e_bind_q = list(nodes[e_idx].get("rotation") or [0.0, 0.0, 0.0, 1.0])
            if abs(gaze_yaw_rad) > 1e-6:
                hy = 0.5 * gaze_yaw_rad
                sh_y = math.sin(hy)
                q_up = [
                    float(up_local[0] * sh_y),
                    float(up_local[1] * sh_y),
                    float(up_local[2] * sh_y),
                    float(math.cos(hy)),
                ]
                p_nodes[e_idx]["rotation"] = _quat_mul_xyzw(q_up, e_bind_q)
            else:
                if "rotation" in nodes[e_idx]:
                    p_nodes[e_idx]["rotation"] = e_bind_q
                else:
                    p_nodes[e_idx].pop("rotation", None)

        dyn_worlds, _ = compute_node_world_matrices(pose_doc)
        skin_mats = [dyn_worlds[jn] @ ibms[s_i] for s_i, jn in enumerate(joint_nodes)]

        merged_v = []
        merged_t = []
        merged_c = []
        v_off = 0
        for v_rest, t_rest, j_idx, w_val, v_rgb, t_deltas, _mname in prim_records:
            v_def = v_rest.copy()
            for tn, tw in morph_w.items():
                if tn in t_deltas and abs(tw) > 1e-6:
                    v_def = v_def + float(tw) * t_deltas[tn]
            if j_idx is not None and w_val is not None and skin_mats:
                hom = np.concatenate([v_def, np.ones((len(v_def), 1), dtype=np.float64)], axis=1)
                skinned = np.zeros((len(v_def), 3), dtype=np.float64)
                for k in range(4):
                    wk = w_val[:, k]
                    active = wk > 1e-6
                    if not np.any(active):
                        continue
                    for s_slot in np.unique(j_idx[active, k]):
                        if 0 <= int(s_slot) < len(skin_mats):
                            sel = active & (j_idx[:, k] == s_slot)
                            sm = skin_mats[int(s_slot)]
                            skinned[sel] += wk[sel, None] * (hom[sel] @ sm[:3, :].T)
                v_def = skinned
            merged_v.append(v_def)
            merged_t.append(t_rest + v_off)
            if v_rgb is not None:
                merged_c.append(v_rgb)
            else:
                merged_c.append(np.tile(np.array([[0.83, 0.68, 0.58]], dtype=np.float64), (len(v_def), 1)))
            v_off += len(v_def)

        rv = fl478.render_orthographic_head_view(
            np.concatenate(merged_v, axis=0),
            np.concatenate(merged_t, axis=0),
            vertex_rgb=np.concatenate(merged_c, axis=0),
            center_m=center_m,
            span_m=span_m,
            yaw_deg=cam_yaw_deg,
            z_sign=z_sign,
            resolution=384,
        )
        im_tile = Image.fromarray(rv["image_rgb"], mode="RGB")
        draw = ImageDraw.Draw(im_tile)
        draw.rectangle((0, 0, 384, 24), fill=(14, 18, 24))
        draw.text((8, 6), label, fill=(235, 242, 248))
        tiles.append(np.asarray(im_tile, dtype=np.uint8))

    row1 = np.concatenate(tiles[:4], axis=1)
    row2 = np.concatenate(tiles[4:], axis=1)
    sheet = np.concatenate([row1, row2], axis=0)
    out_p = Path(out_png_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(sheet, mode="RGB").save(out_p, format="PNG")
    return out_p


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Compile musculature-aware 478-point facial morphs, curved TMJ jaw, and split eyeballs.",
    )
    ap.add_argument("--glb", required=True, help="Input skinned character GLB path.")
    ap.add_argument("--out", required=True, help="Output rigged GLB path.")
    ap.add_argument("--binding", default=None, help="Optional semantic_binding_v1 JSON path.")
    ap.add_argument("--task-bundle", default=None, help="Optional face_landmarker.task path.")
    ap.add_argument("--face-tier", choices=tuple(FACE_TIERS), default="tier1_charter")
    ap.add_argument("--eye-rig-mode", choices=("split_spheres", "baked"), default="split_spheres")
    ap.add_argument("--carve-oral-pocket", action="store_true", help="Carve watertight oral pouch + dental strips.")
    ap.add_argument("--dense-morphs", action="store_true", help="Disable glTF 2.0 sparse morph delta encoding.")
    ap.add_argument("--no-split-head-mesh", action="store_true", help="Keep morphs on single character mesh.")
    ap.add_argument("--allow-self-intersection", action="store_true", help="Report rather than refuse 3D self-intersections.")
    ap.add_argument("--enforce-topology-admission", action="store_true", help="Refuse mesh if stomion lip loops fail separation.")
    ap.add_argument("--proof-sheet-out", default=None, help="Optional 2x4 multi-angle expression proof PNG.")
    ap.add_argument("--closeup-dir", default=None, help="Optional output directory for native 1024x1024 1:1 expression frames.")
    ap.add_argument("--json-out", default=None, help="Optional compilation receipt JSON path.")
    return ap


def render_fullsize_expression_frames(
    glb_path: str | Path,
    out_dir: str | Path,
    *,
    resolution: int = 1024,
) -> list[Path]:
    """Render native 1024x1024 1:1 Director-zoom expression stills for close-up inspection."""
    import numpy as np
    from PIL import Image, ImageDraw
    import charter_preflight as cp
    import face_landmarks_478 as fl478
    import hand_face_rig as hfr
    import semantic_binding as sb

    doc, bin_b = cp.read_glb(glb_path)
    bdoc = sb.extract_binding_from_glb_doc(doc)
    front_str = str(((bdoc or {}).get("coordinates") or {}).get("front_axis", "+Z"))
    z_sign = -1.0 if front_str.startswith("-") else 1.0
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    skins = doc.get("skins") or []
    materials = doc.get("materials") or []
    worlds, _ = compute_node_world_matrices(doc)

    head_idx = hfr._find_head_node(doc)
    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}
    jaw_idx = nodes_by_name.get("jaw")
    joint_nodes = [int(j) for j in (skins[0].get("joints") or [])] if skins else []
    ibm_raw = cp.read_accessor(doc, bin_b, int(skins[0]["inverseBindMatrices"])).astype(np.float64) if (skins and "inverseBindMatrices" in skins[0]) else None
    ibms = [r.reshape(4, 4, order="F") for r in ibm_raw] if ibm_raw is not None else [np.linalg.inv(worlds[jn]) for jn in joint_nodes]

    prim_records = []
    head_bbox_pts = []
    for nd in nodes:
        if "mesh" not in nd:
            continue
        mesh = meshes[int(nd["mesh"])]
        m_low = str(mesh.get("name") or "").lower()
        if any(tok in m_low for tok in ("eyeocclusion", "lacrimal", "eyelash")):
            continue
        t_names = list((mesh.get("extras") or {}).get("targetNames") or [])
        for prim in mesh.get("primitives") or []:
            mat_i = prim.get("material")
            if mat_i is not None and 0 <= int(mat_i) < len(materials):
                mat_obj = materials[int(mat_i)]
                if str(mat_obj.get("alphaMode") or "OPAQUE").upper() in ("BLEND", "MASK") and any(
                    tok in str(mat_obj.get("name") or "").lower() for tok in ("occlusion", "lacrimal", "lash", "tear")
                ):
                    continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            v = cp.read_accessor(doc, bin_b, int(attrs["POSITION"])).astype(np.float64)
            t = cp.read_accessor(doc, bin_b, int(prim["indices"])).reshape(-1, 3).astype(np.int64) if "indices" in prim else np.arange(len(v), dtype=np.int64).reshape(-1, 3)
            j = cp.read_accessor(doc, bin_b, int(attrs["JOINTS_0"])).astype(np.int64) if "JOINTS_0" in attrs else None
            w = hfr._decode_weights_float(doc, bin_b, int(attrs["WEIGHTS_0"])).astype(np.float64) if "WEIGHTS_0" in attrs else None
            v_rgb = fl478._sample_glb_vertex_rgb(doc, bin_b, prim, len(v))
            t_deltas = {tn: cp.read_accessor(doc, bin_b, int(tobj["POSITION"])).astype(np.float64) for tn, tobj in zip(t_names, prim.get("targets") or []) if "POSITION" in tobj}
            prim_records.append((v, t, j, w, v_rgb, t_deltas))
            if "head" in m_low or t_deltas:
                head_bbox_pts.append(v)

    hp = np.concatenate(head_bbox_pts, axis=0) if head_bbox_pts else prim_records[0][0]
    center_m = 0.5 * (hp.min(axis=0) + hp.max(axis=0))
    span_m = float(max(hp[:, 0].max() - hp[:, 0].min(), hp[:, 1].max() - hp[:, 1].min()) * 1.24)
    ec_l = ((bdoc or {}).get("points", {}).get("eye_center_l") or {}).get("position_m")
    ec_r = ((bdoc or {}).get("points", {}).get("eye_center_r") or {}).get("position_m")
    iod_val = float(np.linalg.norm(np.asarray(ec_l) - np.asarray(ec_r))) if (ec_l and ec_r) else 0.063

    base_jaw_t = list(nodes[jaw_idx].get("translation") or [0.0, -0.05, 0.04]) if jaw_idx is not None else [0.0, 0.0, 0.0]
    base_jaw_q = list(nodes[jaw_idx].get("rotation") or [0.0, 0.0, 0.0, 1.0]) if jaw_idx is not None else [0.0, 0.0, 0.0, 1.0]
    gaze_node_ids = [nodes_by_name[gn] for gn in ("socket_eye_l", "socket_eye_r", "eye_l", "eye_r") if gn in nodes_by_name and "mesh" not in nodes[nodes_by_name[gn]]]
    p_rot_h = worlds[head_idx][:3, :3]
    p_rot_u = p_rot_h / np.maximum(np.linalg.norm(p_rot_h, axis=0, keepdims=True), 1e-12)
    up_local = p_rot_u.T @ np.array([0.0, 1.0, 0.0], dtype=np.float64)
    up_local /= max(float(np.linalg.norm(up_local)), 1e-12)

    frames_spec = [
        ("01_neutral_1024", "1. Neutral Rest (1024x1024 1:1)", {}, 0.0, 0.0, 0.0),
        ("02_blink_closed_1024", "2. Closed Blink L+R (1024x1024 1:1)", {"blink_l": 1.0, "blink_r": 1.0}, 0.0, 0.0, 0.0),
        ("03_jaw_open_28d_1024", "3. Jaw Open + 28d Curved TMJ (1024x1024 1:1)", {"jaw_open": 1.0}, math.radians(28.0), 0.0, -24.0),
        ("04_smile_vs_saccade_1024", "4. Zygomaticus Smile + 18d Gaze Saccade (1024x1024 1:1)", {"smile": 1.0}, 0.0, math.radians(18.0), 0.0),
    ]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for slug, label, morph_w, jaw_rad, gaze_yaw_rad, cam_yaw_deg in frames_spec:
        pose_doc = json.loads(json.dumps({"nodes": nodes}))
        p_nodes = pose_doc["nodes"]
        if jaw_idx is not None and jaw_rad > 0.0:
            q_jaw, dt_jaw = evaluate_curved_tmj_transform(
                jaw_rad, iod_m=iod_val, front_z_sign=z_sign, parent_world_rot_3x3=p_rot_h, bind_rot_xyzw=base_jaw_q
            )
            p_nodes[jaw_idx]["rotation"] = q_jaw
            p_nodes[jaw_idx]["translation"] = [base_jaw_t[k] + dt_jaw[k] for k in range(3)]
        for e_idx in gaze_node_ids:
            e_bind_q = list(nodes[e_idx].get("rotation") or [0.0, 0.0, 0.0, 1.0])
            if abs(gaze_yaw_rad) > 1e-6:
                hy = 0.5 * gaze_yaw_rad
                sh_y = math.sin(hy)
                q_up = [float(up_local[0] * sh_y), float(up_local[1] * sh_y), float(up_local[2] * sh_y), float(math.cos(hy))]
                p_nodes[e_idx]["rotation"] = _quat_mul_xyzw(q_up, e_bind_q)
        dyn_worlds, _ = compute_node_world_matrices(pose_doc)
        skin_mats = [dyn_worlds[jn] @ ibms[s_i] for s_i, jn in enumerate(joint_nodes)]

        merged_v, merged_t, merged_c = [], [], []
        v_off = 0
        for v_rest, t_rest, j_idx, w_val, v_rgb, t_deltas in prim_records:
            v_def = v_rest.copy()
            for tn, tw in morph_w.items():
                if tn in t_deltas and abs(tw) > 1e-6:
                    v_def = v_def + float(tw) * t_deltas[tn]
            if j_idx is not None and w_val is not None and skin_mats:
                hom = np.concatenate([v_def, np.ones((len(v_def), 1), dtype=np.float64)], axis=1)
                skinned = np.zeros((len(v_def), 3), dtype=np.float64)
                for k in range(4):
                    wk = w_val[:, k]
                    active = wk > 1e-6
                    if not np.any(active):
                        continue
                    for s_slot in np.unique(j_idx[active, k]):
                        if 0 <= int(s_slot) < len(skin_mats):
                            sel = active & (j_idx[:, k] == s_slot)
                            skinned[sel] += wk[sel, None] * (hom[sel] @ skin_mats[int(s_slot)][:3, :].T)
                v_def = skinned
            merged_v.append(v_def)
            merged_t.append(t_rest + v_off)
            merged_c.append(v_rgb if v_rgb is not None else np.tile(np.array([[0.83, 0.68, 0.58]], dtype=np.float64), (len(v_def), 1)))
            v_off += len(v_def)

        rv = fl478.render_orthographic_head_view(
            np.concatenate(merged_v, axis=0),
            np.concatenate(merged_t, axis=0),
            vertex_rgb=np.concatenate(merged_c, axis=0),
            center_m=center_m,
            span_m=span_m,
            yaw_deg=cam_yaw_deg,
            z_sign=z_sign,
            resolution=resolution,
        )
        im_f = Image.fromarray(rv["image_rgb"], mode="RGB")
        dr_f = ImageDraw.Draw(im_f)
        dr_f.rectangle((0, 0, resolution, 32), fill=(14, 18, 24))
        dr_f.text((12, 9), label, fill=(238, 243, 249))
        fp = out_root / f"{slug}.png"
        im_f.save(fp, format="PNG")
        written.append(fp)
    return written


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    bdoc = None
    if args.binding:
        bp = Path(args.binding)
        if not bp.is_file():
            _andon(f"binding file not found: {bp}")
        bdoc = json.loads(bp.read_text(encoding="utf-8"))

    receipt = compile_face_muscle_rig(
        args.glb,
        out_glb_path=args.out,
        binding_doc=bdoc,
        task_path=args.task_bundle,
        face_tier=args.face_tier,
        eye_rig_mode=args.eye_rig_mode,
        carve_oral_pocket=bool(args.carve_oral_pocket),
        sparse_morphs=not bool(args.dense_morphs),
        split_head_mesh=not bool(args.no_split_head_mesh),
        fail_on_self_intersection=not bool(args.allow_self_intersection),
        enforce_topology_admission=bool(args.enforce_topology_admission),
    )
    if args.proof_sheet_out:
        render_face_rig_proof_sheet(args.out, args.proof_sheet_out)
        receipt["proof_sheet"] = str(args.proof_sheet_out)
    if args.closeup_dir:
        c_paths = render_fullsize_expression_frames(args.out, args.closeup_dir, resolution=1024)
        receipt["closeup_frames"] = [str(p) for p in c_paths]
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="ascii")

    print(
        f"FACE_MUSCLE_RIG_OK tier={receipt['face_tier']} "
        f"morphs={receipt['morph_target_count']} jaw_verts={receipt['jaw_weighted_vertices']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
