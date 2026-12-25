#!/usr/bin/env python3
"""General cross-asset surface correspondence and kinematic binding contract (semantic_binding_v1).

Separates four distinct concerns across humanoids, monsters, rigid armor/robots, and props:
  1. Canon: what anatomical or mechanical features exist on a subject class.
  2. Semantic binding (this module): where those features live on a specific triangle mesh.
  3. Rig compilation: how bound features deform or articulate (morphs, joints, hinges, sockets).
  4. Performance: how a character or mechanism moves over time.

Supports six first-class entity tables:
  - points:   named 3D landmarks bound to (mesh_index, primitive_index, triangle_index, barycentric_uvw)
  - curves:   ordered polylines or closed loops (lip rims, eyelid rims, visor seams, blade edges)
  - regions:  semantic triangle/vertex groups with deformation policy and retopo/texel weights
  - frames:   named SE(3) attachment, grip, contact, or optical frames
  - axes:     revolute, prismatic, or curved-TMJ hinge axes with kinematic limits and clearance
  - controls: named actuation channels mapping semantic drivers to morphs or joints

Pure Python + struct + json + hashlib + math (NumPy/Pillow imported lazily inside functions).
Zero bpy, zero trimesh, zero nvdiffrast. Pure ASCII; all runtime gates exit 4 with ANDON.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

SCHEMA_ID = "semantic_binding_v1"
SCHEMA_VERSION = "1.0.0"

PROVENANCE_VALUES = (
    "detected",
    "derived",
    "imported",
    "manual",
    "unresolved",
)

PRESENCE_STATES = (
    "present",
    "absent",
    "not_applicable",
    "unobserved",
    "unknown",
)

SUBJECT_FAMILIES = (
    "humanoid",
    "monster",
    "robot_armor",
    "robot_mechanism",
    "prop",
    "vehicle_architecture",
)

CURVE_ROLES = (
    "deformation_loop",
    "topology_barrier",
    "uv_seam_keepout",
    "rigid_panel_seam",
    "contact_contour",
)

DEFORMATION_POLICIES = (
    "soft_muscle",
    "rigid_plate",
    "static_prop",
    "hybrid_hinge",
)

AXIS_TYPES = (
    "revolute",
    "prismatic",
    "curved_tmj",
    "fixed_axis",
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    p = Path(path)
    if not p.is_file():
        _andon(f"file not found for sha256: {p}")
    h = hashlib.sha256()
    with p.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def new_semantic_binding(
    *,
    asset_sha256: str,
    subject_id: str,
    subject_family: str,
    archetype: str,
    adapter_id: str,
    adapter_model_sha256: str | None = None,
    front_axis: str = "+Z",
    up_axis: str = "+Y",
    left_axis: str = "+X",
    units: str = "meters",
) -> dict[str, Any]:
    """Create an empty, schema-compliant semantic_binding_v1 dictionary."""
    if len(asset_sha256) != 64 or any(c not in "0123456789abcdef" for c in asset_sha256.lower()):
        _andon(f"asset_sha256 must be a 64-hex digest, got {asset_sha256!r}")
    if subject_family not in SUBJECT_FAMILIES:
        _andon(f"unsupported subject_family={subject_family!r}; expected one of {SUBJECT_FAMILIES}")
    return {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "subject_id": str(subject_id),
        "subject_family": str(subject_family),
        "archetype": str(archetype),
        "asset_sha256": asset_sha256.lower(),
        "coordinates": {
            "units": str(units),
            "handedness": "right_handed",
            "left_axis": str(left_axis),
            "up_axis": str(up_axis),
            "front_axis": str(front_axis),
        },
        "adapter": {
            "id": str(adapter_id),
            "model_sha256": adapter_model_sha256.lower() if adapter_model_sha256 else None,
        },
        "cameras": [],
        "points": {},
        "curves": {},
        "regions": {},
        "frames": {},
        "axes": {},
        "controls": {},
    }


def closest_point_on_triangles(
    query_pts: Any,
    vertices: Any,
    triangles: Any,
) -> tuple[Any, Any, Any, Any]:
    """Project 3D query points (Q, 3) onto triangles (T, 3) over vertices (V, 3).

    Returns (tri_indices (Q,), barycentric_uvw (Q, 3), surface_pts (Q, 3), distances (Q,)).
    Uses exact vectorized Ericson closest-point-on-triangle projection over K nearest
    triangle centroids so thin shells and sharp creases bind cleanly.
    """
    import numpy as np
    from scipy.spatial import cKDTree

    q = np.asarray(query_pts, dtype=np.float64).reshape(-1, 3)
    v = np.asarray(vertices, dtype=np.float64).reshape(-1, 3)
    tris = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    if len(tris) == 0 or len(v) == 0:
        _andon("cannot bind semantic landmarks onto an empty triangle mesh")

    a_all = v[tris[:, 0]]
    b_all = v[tris[:, 1]]
    c_all = v[tris[:, 2]]
    centroids = (a_all + b_all + c_all) / 3.0
    k = min(48, len(tris))
    tree = cKDTree(centroids)
    _d_cent, cand_idx = tree.query(q, k=k)
    if k == 1:
        cand_idx = cand_idx[:, None]

    # Vectorized closest-point-on-triangle over (Q, K, 3)
    p = q[:, None, :]
    a = a_all[cand_idx]
    b = b_all[cand_idx]
    c = c_all[cand_idx]

    ab = b - a
    ac = c - a
    ap = p - a
    d1 = np.sum(ab * ap, axis=-1)
    d2 = np.sum(ac * ap, axis=-1)

    bp = p - b
    d3 = np.sum(ab * bp, axis=-1)
    d4 = np.sum(ac * bp, axis=-1)

    cp = p - c
    d5 = np.sum(ab * cp, axis=-1)
    d6 = np.sum(ac * cp, axis=-1)

    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4

    u = np.zeros_like(d1)
    bv = np.zeros_like(d1)
    w = np.zeros_like(d1)

    # Region A
    m_a = (d1 <= 0.0) & (d2 <= 0.0)
    u = np.where(m_a, 1.0, u)

    # Region B
    m_b = (~m_a) & (d3 >= 0.0) & (d4 <= d3)
    bv = np.where(m_b, 1.0, bv)
    done = m_a | m_b

    # Edge AB
    m_ab = (~done) & (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    denom_ab = np.where(np.abs(d1 - d3) > 1e-15, d1 - d3, 1.0)
    v_ab = np.clip(d1 / denom_ab, 0.0, 1.0)
    u = np.where(m_ab, 1.0 - v_ab, u)
    bv = np.where(m_ab, v_ab, bv)
    done = done | m_ab

    # Region C
    m_c = (~done) & (d6 >= 0.0) & (d5 <= d6)
    w = np.where(m_c, 1.0, w)
    done = done | m_c

    # Edge AC
    m_ac = (~done) & (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    denom_ac = np.where(np.abs(d2 - d6) > 1e-15, d2 - d6, 1.0)
    w_ac = np.clip(d2 / denom_ac, 0.0, 1.0)
    u = np.where(m_ac, 1.0 - w_ac, u)
    w = np.where(m_ac, w_ac, w)
    done = done | m_ac

    # Edge BC
    m_bc = (~done) & (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    denom_bc = (d4 - d3) + (d5 - d6)
    denom_bc = np.where(np.abs(denom_bc) > 1e-15, denom_bc, 1.0)
    w_bc = np.clip((d4 - d3) / denom_bc, 0.0, 1.0)
    bv = np.where(m_bc, 1.0 - w_bc, bv)
    w = np.where(m_bc, w_bc, w)
    done = done | m_bc

    # Interior ABC
    m_in = ~done
    denom_in = va + vb + vc
    denom_in = np.where(np.abs(denom_in) > 1e-15, denom_in, 1.0)
    v_in = np.clip(vb / denom_in, 0.0, 1.0)
    w_in = np.clip(vc / denom_in, 0.0, 1.0)
    u_in = np.clip(1.0 - v_in - w_in, 0.0, 1.0)
    s_in = np.maximum(u_in + v_in + w_in, 1e-15)
    u = np.where(m_in, u_in / s_in, u)
    bv = np.where(m_in, v_in / s_in, bv)
    w = np.where(m_in, w_in / s_in, w)

    closest = u[..., None] * a + bv[..., None] * b + w[..., None] * c
    dist2 = np.sum((closest - p) ** 2, axis=-1)
    best_local = np.argmin(dist2, axis=1)
    rows = np.arange(len(q))

    best_tri = cand_idx[rows, best_local].astype(np.int64)
    best_uvw = np.stack(
        [u[rows, best_local], bv[rows, best_local], w[rows, best_local]],
        axis=1,
    )
    # Normalize u+v+w = 1
    best_uvw = np.clip(best_uvw, 0.0, 1.0)
    best_uvw /= np.maximum(np.sum(best_uvw, axis=1, keepdims=True), 1e-12)
    best_pt = closest[rows, best_local]
    best_dist = np.sqrt(np.maximum(dist2[rows, best_local], 0.0))
    return best_tri, best_uvw, best_pt, best_dist


def bind_point_record(
    *,
    point_id: str,
    position_m: list[float] | tuple[float, float, float],
    vertices: Any,
    triangles: Any,
    mesh_index: int = 0,
    primitive_index: int = 0,
    provenance: str = "manual",
    presence_state: str = "present",
    confidence: float = 1.0,
    reprojection_residual_px: float | None = None,
    views_observed: list[str] | None = None,
    snap_to_surface: bool = False,
) -> dict[str, Any]:
    """Bind one named 3D landmark to its closest mesh triangle + barycentric coordinates."""
    import numpy as np

    if provenance not in PROVENANCE_VALUES:
        _andon(f"point {point_id!r} invalid provenance={provenance!r}")
    if presence_state not in PRESENCE_STATES:
        _andon(f"point {point_id!r} invalid presence_state={presence_state!r}")

    if presence_state != "present":
        return {
            "id": str(point_id),
            "presence_state": presence_state,
            "provenance": provenance,
            "confidence": round(float(confidence), 6),
            "position_m": None,
            "surface_binding": None,
            "reprojection_residual_px": None,
            "views_observed": list(views_observed or []),
        }

    pt = np.asarray(position_m, dtype=np.float64).reshape(3)
    if not np.all(np.isfinite(pt)):
        _andon(f"point {point_id!r} has non-finite position_m")
    tri_idx, uvw, surf_pt, dist = closest_point_on_triangles(pt[None, :], vertices, triangles)
    t_i = int(tri_idx[0])
    bary = [round(float(x), 8) for x in uvw[0]]
    # Compute signed normal offset so interior pivots (eye center, TMJ condyle) reconstruct cleanly
    v = np.asarray(vertices, dtype=np.float64)
    tri = np.asarray(triangles, dtype=np.int64)[t_i]
    n_vec = np.cross(v[tri[1]] - v[tri[0]], v[tri[2]] - v[tri[0]])
    n_norm = float(np.linalg.norm(n_vec))
    n_unit = (n_vec / n_norm) if n_norm > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
    offset_vec = pt - surf_pt[0]
    final_pos = surf_pt[0] if snap_to_surface else pt

    return {
        "id": str(point_id),
        "presence_state": "present",
        "provenance": provenance,
        "confidence": round(float(confidence), 6),
        "position_m": [round(float(x), 6) for x in final_pos],
        "surface_binding": {
            "mesh_index": int(mesh_index),
            "primitive_index": int(primitive_index),
            "triangle_index": t_i,
            "barycentric_uvw": bary,
            "surface_point_m": [round(float(x), 6) for x in surf_pt[0]],
            "offset_vector_m": [0.0, 0.0, 0.0] if snap_to_surface else [round(float(x), 6) for x in offset_vec],
            "normal_offset_m": 0.0 if snap_to_surface else round(float(np.dot(offset_vec, n_unit)), 6),
            "surface_distance_m": 0.0 if snap_to_surface else round(float(dist[0]), 6),
        },
        "reprojection_residual_px": None if reprojection_residual_px is None else round(float(reprojection_residual_px), 4),
        "views_observed": list(views_observed or []),
    }


def evaluate_bound_point(point_rec: dict[str, Any], vertices: Any, triangles: Any) -> Any:
    """Reconstruct a bound point's 3D coordinates on deformed or rest vertices."""
    import numpy as np

    if point_rec.get("presence_state") != "present":
        return None
    sb = point_rec.get("surface_binding")
    if not isinstance(sb, dict):
        pos = point_rec.get("position_m")
        return None if pos is None else np.asarray(pos, dtype=np.float64)
    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    t_i = int(sb["triangle_index"])
    if t_i < 0 or t_i >= len(tris):
        _andon(f"bound point {point_rec.get('id')!r} triangle_index={t_i} out of range")
    tri = tris[t_i]
    uvw = np.asarray(sb["barycentric_uvw"], dtype=np.float64)
    surf = uvw[0] * v[tri[0]] + uvw[1] * v[tri[1]] + uvw[2] * v[tri[2]]
    off = np.asarray(sb.get("offset_vector_m") or [0.0, 0.0, 0.0], dtype=np.float64)
    return surf + off


def add_curve_record(
    binding_doc: dict[str, Any],
    *,
    curve_id: str,
    point_ids: list[str],
    closed: bool,
    role: str,
    provenance: str = "derived",
) -> dict[str, Any]:
    """Register an ordered semantic curve/loop referencing bound points and measure chord density."""
    import numpy as np

    if role not in CURVE_ROLES:
        _andon(f"curve {curve_id!r} unsupported role={role!r}; expected one of {CURVE_ROLES}")
    if provenance not in PROVENANCE_VALUES:
        _andon(f"curve {curve_id!r} invalid provenance={provenance!r}")
    pts_table = binding_doc.get("points") or {}
    coords = []
    tris_touched = set()
    for pid in point_ids:
        if pid not in pts_table:
            _andon(f"curve {curve_id!r} references missing point {pid!r}")
        prec = pts_table[pid]
        if prec.get("presence_state") == "present" and prec.get("position_m") is not None:
            coords.append(np.asarray(prec["position_m"], dtype=np.float64))
            sb = prec.get("surface_binding")
            if isinstance(sb, dict):
                tris_touched.add(int(sb["triangle_index"]))

    chord_len = 0.0
    mean_step = 0.0
    if len(coords) >= 2:
        segs = [float(np.linalg.norm(coords[i + 1] - coords[i])) for i in range(len(coords) - 1)]
        if closed and len(coords) >= 3:
            segs.append(float(np.linalg.norm(coords[0] - coords[-1])))
        chord_len = float(sum(segs))
        mean_step = chord_len / max(len(segs), 1)

    rec = {
        "id": str(curve_id),
        "point_ids": [str(p) for p in point_ids],
        "closed": bool(closed),
        "role": role,
        "provenance": provenance,
        "active_point_count": len(coords),
        "distinct_triangles": len(tris_touched),
        "arc_length_m": round(chord_len, 6),
        "mean_point_spacing_m": round(mean_step, 6),
    }
    binding_doc.setdefault("curves", {})[str(curve_id)] = rec
    return rec


def add_region_record(
    binding_doc: dict[str, Any],
    *,
    region_id: str,
    mesh_index: int,
    primitive_index: int,
    triangle_indices: list[int],
    deformation_policy: str = "soft_muscle",
    density_weight: float = 1.0,
    texel_priority: float = 1.0,
    provenance: str = "derived",
) -> dict[str, Any]:
    if deformation_policy not in DEFORMATION_POLICIES:
        _andon(f"region {region_id!r} invalid deformation_policy={deformation_policy!r}")
    if provenance not in PROVENANCE_VALUES:
        _andon(f"region {region_id!r} invalid provenance={provenance!r}")
    if density_weight <= 0.0 or texel_priority <= 0.0:
        _andon(f"region {region_id!r} weights must be positive")
    clean_tris = sorted({int(t) for t in triangle_indices if int(t) >= 0})
    rec = {
        "id": str(region_id),
        "mesh_index": int(mesh_index),
        "primitive_index": int(primitive_index),
        "triangle_count": len(clean_tris),
        "triangle_indices": clean_tris,
        "deformation_policy": deformation_policy,
        "density_weight": round(float(density_weight), 4),
        "texel_priority": round(float(texel_priority), 4),
        "provenance": provenance,
    }
    binding_doc.setdefault("regions", {})[str(region_id)] = rec
    return rec


def add_frame_record(
    binding_doc: dict[str, Any],
    *,
    frame_id: str,
    origin_m: list[float],
    quaternion_xyzw: list[float] = (0.0, 0.0, 0.0, 1.0),
    parent_node: str | None = None,
    role: str = "socket",
    provenance: str = "derived",
) -> dict[str, Any]:
    if provenance not in PROVENANCE_VALUES:
        _andon(f"frame {frame_id!r} invalid provenance={provenance!r}")
    q = [float(x) for x in quaternion_xyzw]
    if len(q) != 4 or not all(math.isfinite(x) for x in q):
        _andon(f"frame {frame_id!r} quaternion_xyzw must have 4 finite floats")
    qn = math.sqrt(sum(x * x for x in q))
    if qn < 1e-8:
        _andon(f"frame {frame_id!r} zero-norm quaternion")
    q_unit = [round(x / qn, 8) for x in q]
    orig = [round(float(x), 6) for x in origin_m]
    if len(orig) != 3 or not all(math.isfinite(x) for x in orig):
        _andon(f"frame {frame_id!r} origin_m must have 3 finite floats")
    rec = {
        "id": str(frame_id),
        "origin_m": orig,
        "quaternion_xyzw": q_unit,
        "parent_node": parent_node,
        "role": str(role),
        "provenance": provenance,
    }
    binding_doc.setdefault("frames", {})[str(frame_id)] = rec
    return rec


def add_axis_record(
    binding_doc: dict[str, Any],
    *,
    axis_id: str,
    origin_m: list[float],
    direction: list[float],
    axis_type: str = "revolute",
    min_limit: float = 0.0,
    max_limit: float = 0.0,
    eminence_slope: float = 0.0,
    clearance_radius_m: float = 0.0,
    parent_node: str | None = None,
    child_node: str | None = None,
    provenance: str = "derived",
) -> dict[str, Any]:
    if axis_type not in AXIS_TYPES:
        _andon(f"axis {axis_id!r} invalid axis_type={axis_type!r}")
    if provenance not in PROVENANCE_VALUES:
        _andon(f"axis {axis_id!r} invalid provenance={provenance!r}")
    d = [float(x) for x in direction]
    if len(d) != 3 or not all(math.isfinite(x) for x in d):
        _andon(f"axis {axis_id!r} direction must have 3 finite floats")
    dn = math.sqrt(sum(x * x for x in d))
    if dn < 1e-8:
        _andon(f"axis {axis_id!r} zero-length direction vector")
    d_unit = [round(x / dn, 8) for x in d]
    orig = [round(float(x), 6) for x in origin_m]
    if min_limit > max_limit:
        _andon(f"axis {axis_id!r} min_limit={min_limit} > max_limit={max_limit}")
    rec = {
        "id": str(axis_id),
        "axis_type": axis_type,
        "origin_m": orig,
        "direction_unit": d_unit,
        "limits": {
            "min": round(float(min_limit), 6),
            "max": round(float(max_limit), 6),
            "eminence_slope": round(float(eminence_slope), 6),
        },
        "clearance_radius_m": round(float(clearance_radius_m), 6),
        "parent_node": parent_node,
        "child_node": child_node,
        "provenance": provenance,
    }
    binding_doc.setdefault("axes", {})[str(axis_id)] = rec
    return rec


def add_control_record(
    binding_doc: dict[str, Any],
    *,
    control_id: str,
    kind: str,
    target_ref: str,
    min_value: float = 0.0,
    max_value: float = 1.0,
    antagonists: list[str] | None = None,
    provenance: str = "derived",
) -> dict[str, Any]:
    if provenance not in PROVENANCE_VALUES:
        _andon(f"control {control_id!r} invalid provenance={provenance!r}")
    if min_value > max_value:
        _andon(f"control {control_id!r} min_value > max_value")
    rec = {
        "id": str(control_id),
        "kind": str(kind),
        "target_ref": str(target_ref),
        "range": [round(float(min_value), 6), round(float(max_value), 6)],
        "antagonists": [str(a) for a in (antagonists or [])],
        "provenance": provenance,
    }
    binding_doc.setdefault("controls", {})[str(control_id)] = rec
    return rec


def validate_semantic_binding(
    binding_doc: dict[str, Any],
    *,
    mesh_triangle_counts: dict[tuple[int, int], int] | None = None,
) -> dict[str, Any]:
    """Validate a semantic_binding_v1 dictionary; exits 4 with ANDON on schema breach."""
    if not isinstance(binding_doc, dict):
        _andon("semantic binding root must be a JSON object")
    if binding_doc.get("schema") != SCHEMA_ID:
        _andon(f"expected schema={SCHEMA_ID!r}, got {binding_doc.get('schema')!r}")
    if binding_doc.get("subject_family") not in SUBJECT_FAMILIES:
        _andon(f"invalid subject_family={binding_doc.get('subject_family')!r}")
    sha = str(binding_doc.get("asset_sha256", ""))
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        _andon(f"invalid 64-hex asset_sha256={sha!r}")

    points = binding_doc.get("points")
    curves = binding_doc.get("curves")
    regions = binding_doc.get("regions")
    frames = binding_doc.get("frames")
    axes = binding_doc.get("axes")
    controls = binding_doc.get("controls")
    for name, tbl in (
        ("points", points),
        ("curves", curves),
        ("regions", regions),
        ("frames", frames),
        ("axes", axes),
        ("controls", controls),
    ):
        if not isinstance(tbl, dict):
            _andon(f"semantic binding table {name!r} must be a JSON object")

    present_pts = 0
    for pid, prec in points.items():
        if not isinstance(prec, dict):
            _andon(f"point {pid!r} must be an object")
        prov = prec.get("provenance")
        state = prec.get("presence_state")
        if prov not in PROVENANCE_VALUES:
            _andon(f"point {pid!r} invalid provenance={prov!r}")
        if state not in PRESENCE_STATES:
            _andon(f"point {pid!r} invalid presence_state={state!r}")
        if state == "present":
            present_pts += 1
            pos = prec.get("position_m")
            if not isinstance(pos, list) or len(pos) != 3 or not all(math.isfinite(float(x)) for x in pos):
                _andon(f"present point {pid!r} missing valid 3D position_m")
            sb = prec.get("surface_binding")
            if not isinstance(sb, dict):
                _andon(f"present point {pid!r} missing surface_binding")
            uvw = sb.get("barycentric_uvw")
            if not isinstance(uvw, list) or len(uvw) != 3:
                _andon(f"point {pid!r} barycentric_uvw must have 3 floats")
            u, v, w = (float(uvw[0]), float(uvw[1]), float(uvw[2]))
            if min(u, v, w) < -1e-5 or abs((u + v + w) - 1.0) > 1e-4:
                _andon(f"point {pid!r} invalid barycentric_uvw={uvw!r}")
            t_idx = int(sb.get("triangle_index", -1))
            m_key = (int(sb.get("mesh_index", -1)), int(sb.get("primitive_index", -1)))
            if t_idx < 0:
                _andon(f"point {pid!r} negative triangle_index={t_idx}")
            if mesh_triangle_counts is not None:
                if m_key not in mesh_triangle_counts or t_idx >= mesh_triangle_counts[m_key]:
                    _andon(f"point {pid!r} triangle_index={t_idx} out of bounds for {m_key}")

    for cid, crec in curves.items():
        if crec.get("role") not in CURVE_ROLES:
            _andon(f"curve {cid!r} invalid role={crec.get('role')!r}")
        for pid in crec.get("point_ids") or []:
            if pid not in points:
                _andon(f"curve {cid!r} references undefined point {pid!r}")

    for rid, rrec in regions.items():
        if rrec.get("deformation_policy") not in DEFORMATION_POLICIES:
            _andon(f"region {rid!r} invalid deformation_policy")
        if mesh_triangle_counts is not None:
            m_key = (int(rrec.get("mesh_index", -1)), int(rrec.get("primitive_index", -1)))
            if m_key not in mesh_triangle_counts:
                _andon(f"region {rid!r} references missing primitive {m_key}")
            max_t = mesh_triangle_counts[m_key]
            if any(int(t) < 0 or int(t) >= max_t for t in (rrec.get("triangle_indices") or [])):
                _andon(f"region {rid!r} contains out-of-range triangle index")

    for fid, frec in frames.items():
        q = frec.get("quaternion_xyzw") or []
        if len(q) != 4 or abs(math.sqrt(sum(float(x) ** 2 for x in q)) - 1.0) > 1e-3:
            _andon(f"frame {fid!r} quaternion_xyzw is not unit-normalized")

    for aid, arec in axes.items():
        if arec.get("axis_type") not in AXIS_TYPES:
            _andon(f"axis {aid!r} invalid axis_type={arec.get('axis_type')!r}")
        d = arec.get("direction_unit") or []
        if len(d) != 3 or abs(math.sqrt(sum(float(x) ** 2 for x in d)) - 1.0) > 1e-3:
            _andon(f"axis {aid!r} direction_unit is not unit-normalized")
        lim = arec.get("limits") or {}
        if float(lim.get("min", 0.0)) > float(lim.get("max", 0.0)):
            _andon(f"axis {aid!r} limits min > max")

    return {
        "ok": True,
        "schema": SCHEMA_ID,
        "subject_id": binding_doc.get("subject_id"),
        "subject_family": binding_doc.get("subject_family"),
        "points_total": len(points),
        "points_present": present_pts,
        "curves_total": len(curves),
        "regions_total": len(regions),
        "frames_total": len(frames),
        "axes_total": len(axes),
        "controls_total": len(controls),
    }


def embed_binding_in_glb_doc(glb_doc: dict[str, Any], binding_doc: dict[str, Any]) -> None:
    """Attach a checked semantic_binding_v1 summary/record into glTF asset.extras."""
    validate_semantic_binding(binding_doc)
    asset = glb_doc.setdefault("asset", {"version": "2.0"})
    extras = asset.setdefault("extras", {})
    extras[SCHEMA_ID] = binding_doc
    stages = list(extras.get("facet_stages") or [])
    if SCHEMA_ID not in stages:
        stages.append(SCHEMA_ID)
    extras["facet_stages"] = stages


def extract_binding_from_glb_doc(glb_doc: dict[str, Any]) -> dict[str, Any] | None:
    extras = (glb_doc.get("asset") or {}).get("extras") or {}
    rec = extras.get(SCHEMA_ID)
    if rec is None:
        return None
    validate_semantic_binding(rec)
    return rec


def import_manual_sites(
    *,
    glb_path: Path | str,
    sites_payload: dict[str, Any],
    subject_id: str,
    subject_family: str,
    archetype: str,
    default_provenance: str = "manual",
) -> dict[str, Any]:
    """Import manual or template landmark sites onto a GLB while preserving true provenance."""
    import numpy as np
    import charter_preflight as cp

    if default_provenance not in ("manual", "imported"):
        _andon(f"manual/imported adapter requires provenance 'manual' or 'imported', got {default_provenance!r}")
    p = Path(glb_path)
    digest = sha256_file(p)
    doc, bin_b = cp.read_glb(p)
    prims = cp._collect_primitives(doc, include_col=False)
    m_idx, p_idx, attrs = prims[0]
    verts = cp.read_accessor(doc, bin_b, int(attrs["POSITION"])).astype(np.float64)
    prim_obj = doc["meshes"][m_idx]["primitives"][p_idx]
    if "indices" in prim_obj:
        tris = cp.read_accessor(doc, bin_b, int(prim_obj["indices"])).reshape(-1, 3).astype(np.int64)
    else:
        tris = np.arange(len(verts), dtype=np.int64).reshape(-1, 3)

    bdoc = new_semantic_binding(
        asset_sha256=digest,
        subject_id=subject_id,
        subject_family=subject_family,
        archetype=archetype,
        adapter_id="manual_sites_v1",
    )

    raw_pts = sites_payload.get("points") or {}
    for pid, pinfo in raw_pts.items():
        if isinstance(pinfo, list):
            bdoc["points"][pid] = bind_point_record(
                point_id=pid,
                position_m=pinfo,
                vertices=verts,
                triangles=tris,
                mesh_index=m_idx,
                primitive_index=p_idx,
                provenance=default_provenance,
                snap_to_surface=bool(sites_payload.get("snap_to_surface", False)),
            )
        elif isinstance(pinfo, dict):
            prov = str(pinfo.get("provenance") or default_provenance)
            if prov not in ("manual", "imported", "derived", "unresolved"):
                prov = default_provenance
            state = str(pinfo.get("presence_state") or "present")
            bdoc["points"][pid] = bind_point_record(
                point_id=pid,
                position_m=pinfo.get("position_m") or [0.0, 0.0, 0.0],
                vertices=verts,
                triangles=tris,
                mesh_index=int(pinfo.get("mesh_index", m_idx)),
                primitive_index=int(pinfo.get("primitive_index", p_idx)),
                provenance=prov,
                presence_state=state,
                confidence=float(pinfo.get("confidence", 1.0)),
                snap_to_surface=bool(pinfo.get("snap_to_surface", False)),
            )

    for cid, cinfo in (sites_payload.get("curves") or {}).items():
        add_curve_record(
            bdoc,
            curve_id=cid,
            point_ids=list(cinfo["point_ids"]),
            closed=bool(cinfo.get("closed", False)),
            role=str(cinfo.get("role", "deformation_loop")),
            provenance=str(cinfo.get("provenance", default_provenance)),
        )

    for fid, finfo in (sites_payload.get("frames") or {}).items():
        add_frame_record(
            bdoc,
            frame_id=fid,
            origin_m=list(finfo["origin_m"]),
            quaternion_xyzw=list(finfo.get("quaternion_xyzw", [0.0, 0.0, 0.0, 1.0])),
            parent_node=finfo.get("parent_node"),
            role=str(finfo.get("role", "socket")),
            provenance=str(finfo.get("provenance", default_provenance)),
        )

    for aid, ainfo in (sites_payload.get("axes") or {}).items():
        add_axis_record(
            bdoc,
            axis_id=aid,
            origin_m=list(ainfo["origin_m"]),
            direction=list(ainfo["direction"]),
            axis_type=str(ainfo.get("axis_type", "revolute")),
            min_limit=float(ainfo.get("min_limit", 0.0)),
            max_limit=float(ainfo.get("max_limit", 0.0)),
            eminence_slope=float(ainfo.get("eminence_slope", 0.0)),
            clearance_radius_m=float(ainfo.get("clearance_radius_m", 0.0)),
            parent_node=ainfo.get("parent_node"),
            child_node=ainfo.get("child_node"),
            provenance=str(ainfo.get("provenance", default_provenance)),
        )

    for ctrl_id, ctrl_info in (sites_payload.get("controls") or {}).items():
        add_control_record(
            bdoc,
            control_id=ctrl_id,
            kind=str(ctrl_info["kind"]),
            target_ref=str(ctrl_info["target_ref"]),
            min_value=float(ctrl_info.get("min_value", 0.0)),
            max_value=float(ctrl_info.get("max_value", 1.0)),
            antagonists=list(ctrl_info.get("antagonists") or []),
            provenance=str(ctrl_info.get("provenance", default_provenance)),
        )

    validate_semantic_binding(bdoc, mesh_triangle_counts={(m_idx, p_idx): int(len(tris))})
    return bdoc


def compute_semantic_triangle_weights(
    binding_doc: dict[str, Any],
    vertices: Any,
    triangles: Any,
    *,
    mesh_index: int = 0,
    primitive_index: int = 0,
    curve_band_m: float = 0.012,
    curve_boost: float = 4.0,
) -> Any:
    """Compute per-triangle retopology importance weights >= 1.0 from bound regions and curves.

    Triangles inside high-priority semantic regions or within curve_band_m of deformation /
    hinge curves receive elevated density weights so decimation preserves functional edge loops.
    """
    import numpy as np
    from scipy.spatial import cKDTree

    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    weights = np.ones(len(tris), dtype=np.float64)

    for rrec in (binding_doc.get("regions") or {}).values():
        if int(rrec.get("mesh_index", -1)) == mesh_index and int(rrec.get("primitive_index", -1)) == primitive_index:
            w = float(rrec.get("density_weight", 1.0))
            t_idx = [int(t) for t in (rrec.get("triangle_indices") or []) if 0 <= int(t) < len(tris)]
            if t_idx:
                weights[t_idx] = np.maximum(weights[t_idx], w)

    curve_pts = []
    pts_tbl = binding_doc.get("points") or {}
    for crec in (binding_doc.get("curves") or {}).values():
        if crec.get("role") in ("deformation_loop", "topology_barrier", "rigid_panel_seam", "uv_seam_keepout", "contact_contour"):
            for pid in crec.get("point_ids") or []:
                prec = pts_tbl.get(pid) or {}
                if prec.get("presence_state") == "present" and prec.get("position_m") is not None:
                    curve_pts.append(prec["position_m"])

    if curve_pts and len(tris) > 0:
        centroids = (v[tris[:, 0]] + v[tris[:, 1]] + v[tris[:, 2]]) / 3.0
        tree = cKDTree(np.asarray(curve_pts, dtype=np.float64))
        dists, _ = tree.query(centroids, k=1)
        band = np.clip(1.0 - dists / max(curve_band_m, 1e-6), 0.0, 1.0)
        boost = 1.0 + (curve_boost - 1.0) * (band ** 2) * (3.0 - 2.0 * band)
        weights = np.maximum(weights, boost)

    return weights


def audit_uv_seam_keepout(
    vertices: Any,
    triangles: Any,
    uvs: Any,
    binding_doc: dict[str, Any],
    *,
    keepout_radius_m: float = 0.004,
) -> dict[str, Any]:
    """Detect UV seam edges that cut within keepout_radius_m of protected uv_seam_keepout curves."""
    import numpy as np
    from scipy.spatial import cKDTree

    v = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    uv = np.asarray(uvs, dtype=np.float64)
    if len(uv) != len(v):
        _andon(f"UV length {len(uv)} != vertex count {len(v)}")

    # Weld 3D positions within 1e-5 m to detect split-vertex UV seams
    pos_tree = cKDTree(v)
    pairs = pos_tree.query_pairs(r=1e-5)
    seam_vert_mask = np.zeros(len(v), dtype=bool)
    for i, j in pairs:
        if float(np.linalg.norm(uv[i] - uv[j])) > 1e-4:
            seam_vert_mask[i] = True
            seam_vert_mask[j] = True

    # Also detect boundary edges on open UV islands
    edge_counts: dict[tuple[int, int], int] = {}
    for a, b, c in tris:
        for e0, e1 in ((int(a), int(b)), (int(b), int(c)), (int(c), int(a))):
            key = (min(e0, e1), max(e0, e1))
            edge_counts[key] = edge_counts.get(key, 0) + 1
    for (e0, e1), cnt in edge_counts.items():
        if cnt == 1:
            seam_vert_mask[e0] = True
            seam_vert_mask[e1] = True

    seam_pts = v[seam_vert_mask]
    pts_tbl = binding_doc.get("points") or {}
    violations = {}
    total_violations = 0
    for cid, crec in (binding_doc.get("curves") or {}).items():
        if crec.get("role") not in ("uv_seam_keepout", "deformation_loop"):
            continue
        c_pts = [
            pts_tbl[pid]["position_m"]
            for pid in (crec.get("point_ids") or [])
            if (pts_tbl.get(pid) or {}).get("presence_state") == "present"
            and (pts_tbl.get(pid) or {}).get("position_m") is not None
        ]
        if not c_pts or len(seam_pts) == 0:
            violations[cid] = {"seam_vertices_in_keepout": 0, "min_distance_m": None}
            continue
        c_tree = cKDTree(np.asarray(c_pts, dtype=np.float64))
        d, _ = c_tree.query(seam_pts, k=1)
        hits = int(np.sum(d < keepout_radius_m))
        total_violations += hits
        violations[cid] = {
            "seam_vertices_in_keepout": hits,
            "min_distance_m": round(float(np.min(d)), 6),
        }

    return {
        "keepout_radius_m": keepout_radius_m,
        "seam_vertex_count": int(np.sum(seam_vert_mask)),
        "total_keepout_hits": total_violations,
        "curves": violations,
    }


def plan_semantic_inspection_cameras(binding_doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive deterministic inspection cameras directly from bound semantic landmarks/regions."""
    import numpy as np

    pts_tbl = binding_doc.get("points") or {}
    coords = [
        np.asarray(p["position_m"], dtype=np.float64)
        for p in pts_tbl.values()
        if p.get("presence_state") == "present" and p.get("position_m") is not None
    ]
    if not coords:
        for frec in (binding_doc.get("frames") or {}).values():
            coords.append(np.asarray(frec["origin_m"], dtype=np.float64))
    if not coords:
        for arec in (binding_doc.get("axes") or {}).values():
            coords.append(np.asarray(arec["origin_m"], dtype=np.float64))
    if not coords:
        _andon("cannot plan semantic inspection cameras with zero bound points/frames/axes")

    arr = np.stack(coords, axis=0)
    lo = arr.min(axis=0)
    hi = arr.max(axis=0)
    center = 0.5 * (lo + hi)
    span = float(max(np.max(hi - lo) * 1.45, 0.08))
    front_str = str((binding_doc.get("coordinates") or {}).get("front_axis", "+Z"))
    z_sign = -1.0 if front_str.startswith("-") else 1.0

    cams = []
    for name, yaw_deg in (("front", 0.0), ("three_quarter_l", -32.0), ("three_quarter_r", 32.0), ("profile_l", -75.0)):
        rad = math.radians(yaw_deg)
        dist = span * 2.2
        eye = [
            round(float(center[0] - math.sin(rad) * dist * z_sign), 6),
            round(float(center[1] + 0.04 * span), 6),
            round(float(center[2] + math.cos(rad) * dist * z_sign), 6),
        ]
        cams.append(
            {
                "id": f"semantic_{name}",
                "yaw_deg": yaw_deg,
                "target_m": [round(float(x), 6) for x in center],
                "eye_m": eye,
                "ortho_span_m": round(span, 6),
            }
        )
    return cams


def render_semantic_overlay_png(
    image_rgb: Any,
    points_px: dict[str, tuple[float, float]],
    curves: list[tuple[list[str], bool, tuple[int, int, int]]] | None,
    out_png: Path | str,
    *,
    title: str | None = None,
) -> Path:
    """Render a 2D semantic landmark and curve diagnostic overlay PNG."""
    import numpy as np
    from PIL import Image, ImageDraw

    arr = np.asarray(image_rgb, dtype=np.uint8)
    im = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(im)

    for pt_ids, closed, color in (curves or []):
        poly = [points_px[pid] for pid in pt_ids if pid in points_px]
        if len(poly) >= 2:
            if closed and len(poly) >= 3:
                poly = poly + [poly[0]]
            draw.line(poly, fill=color, width=2)

    for pid, (px, py) in points_px.items():
        r = 3 if ("iris" in pid or "grip" in pid or "hinge" in pid) else 2
        col = (255, 220, 64) if "iris" in pid else (40, 235, 190)
        draw.ellipse((px - r, py - r, px + r, py + r), fill=col)

    if title:
        draw.rectangle((0, 0, im.width, 22), fill=(16, 20, 26))
        draw.text((8, 5), str(title), fill=(235, 240, 245))

    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_p, format="PNG")
    return out_p


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Inspect, validate, or bind semantic_binding_v1 surface landmarks onto a GLB.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("check", help="Validate a semantic_binding_v1 JSON sidecar or embedded GLB binding.")
    p_val.add_argument("--binding", default=None, help="Path to semantic_binding_v1 JSON file.")
    p_val.add_argument("--glb", default=None, help="Optional GLB path for triangle-bound range checks.")

    p_imp = sub.add_parser("import-sites", help="Bind manual/template landmark sites JSON onto a GLB.")
    p_imp.add_argument("--glb", required=True, help="Input GLB path.")
    p_imp.add_argument("--sites", required=True, help="Input manual sites JSON path.")
    p_imp.add_argument("--subject-id", required=True, help="Subject identifier.")
    p_imp.add_argument("--subject-family", choices=SUBJECT_FAMILIES, required=True)
    p_imp.add_argument("--archetype", required=True, help="Charter archetype name.")
    p_imp.add_argument("--provenance", choices=("manual", "imported"), default="manual")
    p_imp.add_argument("--out-json", required=True, help="Output semantic_binding_v1 JSON path.")
    p_imp.add_argument("--out-glb", default=None, help="Optional output GLB embedding semantic_binding_v1.")
    return ap


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    import charter_preflight as cp
    import hand_face_rig as hfr

    args = build_arg_parser().parse_args(argv)
    if args.cmd == "check":
        tri_counts = None
        glb_doc = None
        if args.glb:
            glb_doc, bin_b = cp.read_glb(args.glb)
            tri_counts = {}
            for m_i, mesh in enumerate(glb_doc.get("meshes") or []):
                for p_i, prim in enumerate(mesh.get("primitives") or []):
                    attrs = prim.get("attributes") or {}
                    if "POSITION" not in attrs:
                        continue
                    if "indices" in prim:
                        idx_arr = cp.read_accessor(glb_doc, bin_b, int(prim["indices"]))
                        tri_counts[(m_i, p_i)] = int(idx_arr.size // 3)
                    else:
                        v_arr = cp.read_accessor(glb_doc, bin_b, int(attrs["POSITION"]))
                        tri_counts[(m_i, p_i)] = int(len(v_arr) // 3)
        if args.binding:
            bp = Path(args.binding)
            if not bp.is_file():
                _andon(f"binding JSON not found: {bp}")
            bdoc = json.loads(bp.read_text(encoding="utf-8"))
        elif glb_doc is not None:
            bdoc = extract_binding_from_glb_doc(glb_doc)
            if bdoc is None:
                _andon(f"GLB does not carry asset.extras.{SCHEMA_ID}")
        else:
            _andon("pass --binding and/or --glb to check")
        summary = validate_semantic_binding(bdoc, mesh_triangle_counts=tri_counts)
        print(json.dumps(summary, sort_keys=True))
        return 0

    if args.cmd == "import-sites":
        sp = Path(args.sites)
        if not sp.is_file():
            _andon(f"sites file not found: {sp}")
        payload = json.loads(sp.read_text(encoding="utf-8"))
        bdoc = import_manual_sites(
            glb_path=args.glb,
            sites_payload=payload,
            subject_id=args.subject_id,
            subject_family=args.subject_family,
            archetype=args.archetype,
            default_provenance=args.provenance,
        )
        out_j = Path(args.out_json)
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(bdoc, indent=2, sort_keys=True) + "\n", encoding="ascii")
        if args.out_glb:
            gdoc, gbin, _ = hfr.read_glb(args.glb, check_padding=False)
            embed_binding_in_glb_doc(gdoc, bdoc)
            hfr.write_glb(args.out_glb, gdoc, gbin)
        print(
            f"SEMANTIC_BINDING_OK subject={bdoc['subject_id']} "
            f"points={len(bdoc['points'])} curves={len(bdoc['curves'])} "
            f"frames={len(bdoc['frames'])} axes={len(bdoc['axes'])}"
        )
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
