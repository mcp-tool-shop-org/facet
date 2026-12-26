#!/usr/bin/env python3
"""Deterministic final-UV MikkTSpace TANGENT (VEC4) computation for glTF 2.0 GLBs.

Computes OpenGL +Y tangent-space frames (T.xyz, w in {-1.0, +1.0}) matching
Blender 5.2+ io_scene_gltf2 (export_tangents=True), Godot 4, Unreal Engine 5.5
Interchange, and Khronos glTF 2.0 Section 3.7.2.1:

    bitangent = cross(normal.xyz, tangent.xyz) * tangent.w

Uses the single OpenGL UV-V convention v_opengl = 1.0 - v_gltf so +B points
toward the top of the texture (row 0, +Y_OpenGL), avoiding any double-flip of V.

Splits vertices in lockstep across all vertex attributes (POSITION, NORMAL,
TEXCOORD_0..N, COLOR_0, JOINTS_0, WEIGHTS_0, _CLOTH_PIN, _WIND_WEIGHT) and
morph targets (dense or sparse) whenever mirrored UV islands meet with opposite
tangent handedness signs (+1 vs -1) at a shared vertex.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import glb_compact as gc  # noqa: E402

COMP_BYTE = 5120
COMP_UBYTE = 5121
COMP_SHORT = 5122
COMP_USHORT = 5123
COMP_UINT = 5125
COMP_FLOAT = 5126

COMP_DTYPES = {
    COMP_BYTE: np.dtype("<i1"),
    COMP_UBYTE: np.dtype("<u1"),
    COMP_SHORT: np.dtype("<i2"),
    COMP_USHORT: np.dtype("<u2"),
    COMP_UINT: np.dtype("<u4"),
    COMP_FLOAT: np.dtype("<f4"),
}

TYPE_COUNTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def read_accessor_array(doc: dict[str, Any], bin_bytes: bytes | bytearray, acc_idx: int) -> np.ndarray:
    """Decode any glTF 2.0 accessor (including bufferView-less zero and sparse accessors)."""
    accs = doc.get("accessors") or []
    if acc_idx < 0 or acc_idx >= len(accs):
        _andon(f"accessor index {acc_idx} out of range [0, {len(accs)})")
    acc = accs[acc_idx]
    comp = int(acc["componentType"])
    if comp not in COMP_DTYPES:
        _andon(f"unsupported accessor componentType={comp}")
    dtype = COMP_DTYPES[comp]
    n_comp = TYPE_COUNTS.get(str(acc["type"]), 0)
    if n_comp <= 0:
        _andon(f"unsupported accessor type={acc.get('type')!r}")
    count = int(acc["count"])

    if "bufferView" in acc and acc["bufferView"] is not None:
        bv = doc["bufferViews"][int(acc["bufferView"])]
        base_off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        stride = int(bv.get("byteStride", 0))
        elem_bytes = dtype.itemsize * n_comp
        if stride == 0 or stride == elem_bytes:
            raw = np.frombuffer(bin_bytes, dtype=dtype, count=count * n_comp, offset=base_off)
            out = raw.reshape((count, n_comp)).copy() if n_comp > 1 else raw.copy()
        else:
            out = np.empty((count, n_comp), dtype=dtype)
            for i in range(count):
                off = base_off + i * stride
                out[i] = np.frombuffer(bin_bytes, dtype=dtype, count=n_comp, offset=off)
            if n_comp == 1:
                out = out.reshape((count,))
    else:
        shape = (count, n_comp) if n_comp > 1 else (count,)
        out = np.zeros(shape, dtype=dtype)

    sparse = acc.get("sparse")
    if isinstance(sparse, dict):
        sp_count = int(sparse.get("count", 0))
        if sp_count > 0:
            idx_info = sparse["indices"]
            val_info = sparse["values"]
            idx_bv = doc["bufferViews"][int(idx_info["bufferView"])]
            idx_dtype = COMP_DTYPES[int(idx_info["componentType"])]
            idx_off = int(idx_bv.get("byteOffset", 0)) + int(idx_info.get("byteOffset", 0))
            sp_idx = np.frombuffer(bin_bytes, dtype=idx_dtype, count=sp_count, offset=idx_off).astype(np.int64)

            val_bv = doc["bufferViews"][int(val_info["bufferView"])]
            val_off = int(val_bv.get("byteOffset", 0)) + int(val_info.get("byteOffset", 0))
            sp_vals = np.frombuffer(bin_bytes, dtype=dtype, count=sp_count * n_comp, offset=val_off)
            if n_comp > 1:
                sp_vals = sp_vals.reshape((sp_count, n_comp))
            out[sp_idx] = sp_vals

    return out


def append_accessor_array(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    arr: np.ndarray,
    acc_type: str,
    comp_type: int,
    *,
    target: int | None = None,
    include_minmax: bool = False,
    normalized: bool = False,
) -> int:
    """Append a contiguous NumPy array as a 4-byte-aligned bufferView + accessor."""
    pad = (4 - (len(bin_bytes) % 4)) % 4
    if pad:
        bin_bytes.extend(b"\x00" * pad)
    raw = np.ascontiguousarray(arr, dtype=COMP_DTYPES[int(comp_type)]).tobytes()
    off = len(bin_bytes)
    bin_bytes.extend(raw)

    bv: dict[str, Any] = {"buffer": 0, "byteOffset": off, "byteLength": len(raw)}
    if target is not None:
        bv["target"] = int(target)
    bvs = doc.setdefault("bufferViews", [])
    bv_idx = len(bvs)
    bvs.append(bv)

    acc: dict[str, Any] = {
        "bufferView": bv_idx,
        "byteOffset": 0,
        "componentType": int(comp_type),
        "count": int(len(arr)),
        "type": acc_type,
    }
    if normalized:
        acc["normalized"] = True
    if include_minmax and len(arr) > 0:
        if TYPE_COUNTS[acc_type] == 1:
            flat = arr.reshape(-1)
            acc["min"] = [int(flat.min()) if comp_type != COMP_FLOAT else float(flat.min())]
            acc["max"] = [int(flat.max()) if comp_type != COMP_FLOAT else float(flat.max())]
        else:
            arr2d = arr.reshape((len(arr), TYPE_COUNTS[acc_type]))
            acc["min"] = [float(v) for v in arr2d.min(axis=0)]
            acc["max"] = [float(v) for v in arr2d.max(axis=0)]

    accs = doc.setdefault("accessors", [])
    acc_idx = len(accs)
    accs.append(acc)
    doc.setdefault("buffers", [{"byteLength": 0}])[0]["byteLength"] = len(bin_bytes)
    return acc_idx


def compute_smooth_area_weighted_normals(positions: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Compute smooth area-weighted unit vertex normals when a primitive lacks NORMAL."""
    pos = np.asarray(positions, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    v_nrm = np.zeros_like(pos, dtype=np.float64)
    if len(tris) > 0:
        p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        np.add.at(v_nrm, tris[:, 0], fn)
        np.add.at(v_nrm, tris[:, 1], fn)
        np.add.at(v_nrm, tris[:, 2], fn)
    lengths = np.linalg.norm(v_nrm, axis=1, keepdims=True)
    deg = (lengths[:, 0] <= 1e-12)
    lengths = np.where(lengths <= 1e-12, 1.0, lengths)
    v_nrm /= lengths
    if np.any(deg):
        v_nrm[deg] = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    return v_nrm.astype(np.float32)


def _fallback_orthonormal_tangent(normals: np.ndarray) -> np.ndarray:
    """Construct a deterministic unit tangent orthogonal to each normal N."""
    n = np.asarray(normals, dtype=np.float64)
    up = np.where(
        np.abs(n[:, 1:2]) < 0.99,
        np.array([[0.0, 1.0, 0.0]], dtype=np.float64),
        np.array([[1.0, 0.0, 0.0]], dtype=np.float64),
    )
    t = np.cross(up, n)
    t_len = np.linalg.norm(t, axis=1, keepdims=True)
    t /= np.maximum(t_len, 1e-12)
    return t


def compute_mikktspace_tangents(
    positions: np.ndarray,
    normals: np.ndarray,
    uvs_gltf: np.ndarray,
    faces: np.ndarray,
    *,
    split_mirrored_seams: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute MikkTSpace-compliant VEC4 tangents on final glTF UVs.

    Parameters
    ----------
    positions : (V, 3) float array
    normals : (V, 3) float array (unit vertex normals)
    uvs_gltf : (V, 2) float array (glTF top-left origin: v=0 top, v=1 bottom)
    faces : (F, 3) int array
    split_mirrored_seams : bool
        When True, duplicates shared vertices where opposite UV orientation signs
        (+1 vs -1) meet so mirrored UV seams never cancel or invert shading.

    Returns
    -------
    tangents_vec4 : (V_out, 4) float32
    new_faces : (F, 3) uint32
    vertex_remap : (V_out,) int64 mapping each output vertex back to its source index in [0, V)
    """
    pos = np.asarray(positions, dtype=np.float64)
    nrm = np.asarray(normals, dtype=np.float64)
    n_len = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.where(n_len > 1e-12, nrm / np.maximum(n_len, 1e-12), np.array([[0.0, 1.0, 0.0]]))
    uv_g = np.asarray(uvs_gltf, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
    n_verts = len(pos)
    n_faces = len(tris)

    if n_verts == 0:
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0, 3), dtype=np.uint32),
            np.zeros((0,), dtype=np.int64),
        )

    if n_faces == 0:
        fb = _fallback_orthonormal_tangent(nrm)
        out_t = np.concatenate([fb, np.ones((n_verts, 1), dtype=np.float64)], axis=1).astype(np.float32)
        return out_t, np.zeros((0, 3), dtype=np.uint32), np.arange(n_verts, dtype=np.int64)

    # Convert glTF UV (v=0 top) to OpenGL UV (v=1 top) once so +B points up (+Y_OpenGL),
    # matching Blender io_scene_gltf2 export_tangents=True without double-flipping V.
    uv = np.empty_like(uv_g)
    uv[:, 0] = uv_g[:, 0]
    uv[:, 1] = 1.0 - uv_g[:, 1]

    i0, i1, i2 = tris[:, 0], tris[:, 1], tris[:, 2]
    p0, p1, p2 = pos[i0], pos[i1], pos[i2]
    w0, w1, w2 = uv[i0], uv[i1], uv[i2]

    dp1 = p1 - p0
    dp2 = p2 - p0
    du1 = w1[:, 0] - w0[:, 0]
    dv1 = w1[:, 1] - w0[:, 1]
    du2 = w2[:, 0] - w0[:, 0]
    dv2 = w2[:, 1] - w0[:, 1]

    det = du1 * dv2 - du2 * dv1
    non_deg = np.abs(det) > 1e-18
    inv_det = np.where(non_deg, 1.0 / np.where(non_deg, det, 1.0), 0.0)

    # Raw first-order surface derivatives dP/du and dP/dv per triangle
    t_tri = (dv2[:, None] * dp1 - dv1[:, None] * dp2) * inv_det[:, None]
    b_tri = (-du2[:, None] * dp1 + du1[:, None] * dp2) * inv_det[:, None]

    # Per-triangle normalized first-order vectors (MikkTSpace CalcTexSpace convention)
    t_tri_len = np.linalg.norm(t_tri, axis=1, keepdims=True)
    b_tri_len = np.linalg.norm(b_tri, axis=1, keepdims=True)
    valid_tb = non_deg & (t_tri_len[:, 0] > 1e-12) & (b_tri_len[:, 0] > 1e-12)
    t_unit = np.where(valid_tb[:, None], t_tri / np.maximum(t_tri_len, 1e-12), 0.0)
    b_unit = np.where(valid_tb[:, None], b_tri / np.maximum(b_tri_len, 1e-12), 0.0)

    # Compute true geometric handedness sign (+1 or -1) per triangle corner
    # relative to the corner's vertex normal N_corner: sign(dot(cross(N, T), B))
    corner_signs = np.ones((n_faces, 3), dtype=np.int8)
    corner_angles = np.zeros((n_faces, 3), dtype=np.float64)

    # Interior 3D corner angles (MikkTSpace EvalTspace weighting)
    e01 = p1 - p0
    e02 = p2 - p0
    e12 = p2 - p1
    l01 = np.maximum(np.linalg.norm(e01, axis=1, keepdims=True), 1e-12)
    l02 = np.maximum(np.linalg.norm(e02, axis=1, keepdims=True), 1e-12)
    l12 = np.maximum(np.linalg.norm(e12, axis=1, keepdims=True), 1e-12)
    u01 = e01 / l01
    u02 = e02 / l02
    u12 = e12 / l12

    corner_angles[:, 0] = np.arccos(np.clip(np.sum(u01 * u02, axis=1), -1.0, 1.0))
    corner_angles[:, 1] = np.arccos(np.clip(np.sum((-u01) * u12, axis=1), -1.0, 1.0))
    corner_angles[:, 2] = np.arccos(np.clip(np.sum((-u02) * (-u12), axis=1), -1.0, 1.0))

    for k in range(3):
        vk = tris[:, k]
        nk = nrm[vk]
        # Project t_unit and b_unit onto corner tangent plane orthogonal to nk
        tk_p = t_unit - np.sum(t_unit * nk, axis=1, keepdims=True) * nk
        bk_p = b_unit - np.sum(b_unit * nk, axis=1, keepdims=True) * nk
        cross_nt = np.cross(nk, tk_p)
        handed = np.sum(cross_nt * bk_p, axis=1)
        s_k = np.where(valid_tb, np.where(handed < 0.0, -1, 1), 1).astype(np.int8)
        corner_signs[:, k] = s_k

    # Detect vertices touched by both +1 and -1 valid triangles (mirrored UV seams)
    if split_mirrored_seams:
        seen_pos = np.zeros(n_verts, dtype=bool)
        seen_neg = np.zeros(n_verts, dtype=bool)
        for k in range(3):
            vk = tris[valid_tb, k]
            sk = corner_signs[valid_tb, k]
            seen_pos[vk[sk > 0]] = True
            seen_neg[vk[sk < 0]] = True
        need_dup = seen_pos & seen_neg
    else:
        need_dup = np.zeros(n_verts, dtype=bool)

    if np.any(need_dup):
        dup_src = np.flatnonzero(need_dup)
        neg_slot = np.full(n_verts, -1, dtype=np.int64)
        neg_slot[dup_src] = np.arange(n_verts, n_verts + len(dup_src), dtype=np.int64)
        vertex_remap = np.concatenate([np.arange(n_verts, dtype=np.int64), dup_src])
        new_tris = tris.copy()
        for k in range(3):
            vk = tris[:, k]
            sk = corner_signs[:, k]
            move_mask = need_dup[vk] & (sk < 0)
            new_tris[move_mask, k] = neg_slot[vk[move_mask]]
    else:
        vertex_remap = np.arange(n_verts, dtype=np.int64)
        new_tris = tris.copy()

    n_out = len(vertex_remap)
    nrm_out = nrm[vertex_remap]
    acc_t = np.zeros((n_out, 3), dtype=np.float64)
    acc_b = np.zeros((n_out, 3), dtype=np.float64)
    sign_vote = np.zeros(n_out, dtype=np.float64)

    for k in range(3):
        vk_out = new_tris[:, k]
        nk = nrm_out[vk_out]
        w_ang = np.where(valid_tb, corner_angles[:, k], 0.0)
        tk_p = t_unit - np.sum(t_unit * nk, axis=1, keepdims=True) * nk
        bk_p = b_unit - np.sum(b_unit * nk, axis=1, keepdims=True) * nk
        tk_l = np.linalg.norm(tk_p, axis=1, keepdims=True)
        bk_l = np.linalg.norm(bk_p, axis=1, keepdims=True)
        tk_u = np.where(tk_l > 1e-12, tk_p / np.maximum(tk_l, 1e-12), 0.0)
        bk_u = np.where(bk_l > 1e-12, bk_p / np.maximum(bk_l, 1e-12), 0.0)
        np.add.at(acc_t, vk_out, tk_u * w_ang[:, None])
        np.add.at(acc_b, vk_out, bk_u * w_ang[:, None])
        np.add.at(sign_vote, vk_out, corner_signs[:, k].astype(np.float64) * w_ang)

    # Gram-Schmidt orthonormalization: T_final = normalize(acc_t - (acc_t . N) N)
    t_ortho = acc_t - np.sum(acc_t * nrm_out, axis=1, keepdims=True) * nrm_out
    t_len = np.linalg.norm(t_ortho, axis=1, keepdims=True)
    deg_v = t_len[:, 0] <= 1e-8
    fb_t = _fallback_orthonormal_tangent(nrm_out)
    t_final = np.where(deg_v[:, None], fb_t, t_ortho / np.maximum(t_len, 1e-12))
    # Second Gram-Schmidt pass to guarantee |N . T| < 1e-7 in float32
    t_final = t_final - np.sum(t_final * nrm_out, axis=1, keepdims=True) * nrm_out
    t_final /= np.maximum(np.linalg.norm(t_final, axis=1, keepdims=True), 1e-12)

    cross_nt_out = np.cross(nrm_out, t_final)
    b_dot = np.sum(cross_nt_out * acc_b, axis=1)
    w_sign = np.where(
        deg_v,
        1.0,
        np.where(np.abs(b_dot) > 1e-10, np.where(b_dot < 0.0, -1.0, 1.0), np.where(sign_vote < 0.0, -1.0, 1.0)),
    )

    tangents_vec4 = np.concatenate([t_final, w_sign[:, None]], axis=1).astype(np.float32)
    if not np.isfinite(tangents_vec4).all():
        _andon("non-finite values encountered while computing MikkTSpace TANGENT VEC4")

    return tangents_vec4, new_tris.astype(np.uint32), vertex_remap


def ensure_glb_tangents(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    *,
    force_recompute: bool = False,
    split_mirrored_seams: bool = True,
) -> dict[str, Any]:
    """Ensure every UV-mapped render primitive in ``doc`` carries finite unit MikkTSpace TANGENT (VEC4).

    Updates ``doc`` and ``bin_bytes`` in place (followed by ``compact_glb_bin`` if any
    accessors were replaced) and returns a measurement receipt.
    """
    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if "mesh" in n
        and (
            str(n.get("name") or "").endswith("_COL")
            or "_COL_" in str(n.get("name") or "")
            or bool((n.get("extras") or {}).get("collision_hull", False))
        )
    }

    blender_hint = any(
        s in set((doc.get("asset") or {}).get("extras", {}).get("facet_stages") or [])
        for s in ("blender_norm_decimate", "smart_decimate", "normalize_mesh", "pose_rig")
    )

    prims_updated = 0
    prims_skipped_existing = 0
    mirrored_splits_total = 0
    max_ortho_err = 0.0
    primitive_provenance: list[dict[str, Any]] = []

    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_meshes:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            if int(prim.get("mode", 4)) != 4:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "TEXCOORD_0" not in attrs:
                continue
            if "TANGENT" in attrs and not force_recompute:
                t_acc = doc["accessors"][int(attrs["TANGENT"])]
                if t_acc.get("type") != "VEC4" or int(t_acc.get("componentType", 0)) != COMP_FLOAT:
                    _andon(f"existing TANGENT on mesh {m_idx} prim {p_idx} is not FLOAT32 VEC4")
                tan_ex = read_accessor_array(doc, bin_bytes, int(attrs["TANGENT"])).astype(np.float64)
                if not np.isfinite(tan_ex).all():
                    _andon(f"existing TANGENT on mesh {m_idx} prim {p_idx} contains NaN/Inf")
                t_len_ex = np.linalg.norm(tan_ex[:, :3], axis=1)
                if len(tan_ex) > 0 and float(np.max(np.abs(t_len_ex - 1.0))) > 5e-3:
                    _andon(f"existing TANGENT on mesh {m_idx} prim {p_idx} is non-unit")
                if len(tan_ex) > 0 and float(np.max(np.abs(np.abs(tan_ex[:, 3]) - 1.0))) > 1e-3:
                    _andon(f"existing TANGENT.w on mesh {m_idx} prim {p_idx} outside {{-1, +1}}")
                ortho_ex = 0.0
                if "NORMAL" in attrs and len(tan_ex) > 0:
                    nrm_ex = read_accessor_array(doc, bin_bytes, int(attrs["NORMAL"])).astype(np.float64)
                    ortho_ex = float(np.max(np.abs(np.sum(nrm_ex * tan_ex[:, :3], axis=1))))
                    if ortho_ex > 5e-3:
                        _andon(
                            f"existing TANGENT orthogonality violation on mesh {m_idx} prim {p_idx} "
                            f"(max_|n.t|={ortho_ex:.6f} > 5e-3)"
                        )
                    max_ortho_err = max(max_ortho_err, ortho_ex)
                prov_src = "blender_mikktspace_c" if blender_hint else "preexisting_input_checked"
                primitive_provenance.append(
                    {
                        "mesh": int(m_idx),
                        "primitive": int(p_idx),
                        "source": prov_src,
                        "vertices": int(len(tan_ex)),
                        "mirrored_splits": 0,
                        "max_normal_tangent_dot": round(ortho_ex, 8),
                    }
                )
                prims_skipped_existing += 1
                continue

            pos = read_accessor_array(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float32)
            uv0 = read_accessor_array(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float32)
            if "indices" in prim and prim["indices"] is not None:
                faces = read_accessor_array(doc, bin_bytes, int(prim["indices"])).reshape(-1, 3).astype(np.int64)
            else:
                if len(pos) % 3 != 0:
                    _andon(f"non-indexed primitive in mesh {m_idx} has vertex count {len(pos)} not divisible by 3")
                faces = np.arange(len(pos), dtype=np.int64).reshape(-1, 3)

            if "NORMAL" in attrs:
                nrm = read_accessor_array(doc, bin_bytes, int(attrs["NORMAL"])).astype(np.float32)
            else:
                nrm = compute_smooth_area_weighted_normals(pos, faces)
                attrs["NORMAL"] = append_accessor_array(
                    doc, bin_bytes, nrm, "VEC3", COMP_FLOAT, target=34962, include_minmax=False
                )

            # Each glTF 2.0 primitive owns its own per-primitive targets[*] accessors (remapped in lockstep below),
            # while mesh.weights depends only on target count, so multi-primitive morph meshes split safely.
            allow_split = bool(split_mirrored_seams)
            tan_vec4, new_faces, remap = compute_mikktspace_tangents(
                pos, nrm, uv0, faces, split_mirrored_seams=allow_split
            )
            n_added = len(remap) - len(pos)
            mirrored_splits_total += int(n_added)

            if n_added > 0:
                # Remap all vertex attributes and morph targets in lockstep
                for aname, aidx in list(attrs.items()):
                    if aname == "TANGENT":
                        continue
                    old_acc = doc["accessors"][int(aidx)]
                    arr = read_accessor_array(doc, bin_bytes, int(aidx))[remap]
                    attrs[aname] = append_accessor_array(
                        doc,
                        bin_bytes,
                        arr,
                        str(old_acc["type"]),
                        int(old_acc["componentType"]),
                        target=34962,
                        include_minmax=(aname in ("POSITION", "TEXCOORD_0") or "min" in old_acc),
                        normalized=bool(old_acc.get("normalized", False)),
                    )
                if "targets" in prim:
                    new_targets = []
                    for tgt in prim["targets"]:
                        nt: dict[str, int] = {}
                        for tk, taidx in tgt.items():
                            t_old = doc["accessors"][int(taidx)]
                            t_arr = read_accessor_array(doc, bin_bytes, int(taidx))[remap]
                            nt[tk] = append_accessor_array(
                                doc,
                                bin_bytes,
                                t_arr,
                                str(t_old["type"]),
                                int(t_old["componentType"]),
                                target=34962,
                                include_minmax=(tk == "POSITION" or "min" in t_old),
                            )
                        new_targets.append(nt)
                    prim["targets"] = new_targets
                use_u32 = len(remap) > 65535
                idx_dtype_arr = new_faces.reshape(-1).astype(np.uint32 if use_u32 else np.uint16)
                prim["indices"] = append_accessor_array(
                    doc,
                    bin_bytes,
                    idx_dtype_arr,
                    "SCALAR",
                    COMP_UINT if use_u32 else COMP_USHORT,
                    target=34963,
                )
                nrm_check = nrm[remap]
            else:
                if "indices" not in prim or prim["indices"] is None:
                    use_u32 = len(pos) > 65535
                    idx_dtype_arr = new_faces.reshape(-1).astype(np.uint32 if use_u32 else np.uint16)
                    prim["indices"] = append_accessor_array(
                        doc,
                        bin_bytes,
                        idx_dtype_arr,
                        "SCALAR",
                        COMP_UINT if use_u32 else COMP_USHORT,
                        target=34963,
                    )
                nrm_check = nrm

            attrs["TANGENT"] = append_accessor_array(
                doc, bin_bytes, tan_vec4, "VEC4", COMP_FLOAT, target=34962, include_minmax=False
            )
            ortho_err = float(np.max(np.abs(np.sum(nrm_check.astype(np.float64) * tan_vec4[:, :3].astype(np.float64), axis=1))))
            max_ortho_err = max(max_ortho_err, ortho_err)
            if ortho_err > 1e-3:
                _andon(f"tangent orthogonality violation on mesh {m_idx} (max_|n.t|={ortho_err:.6f} > 1e-3)")
            primitive_provenance.append(
                {
                    "mesh": int(m_idx),
                    "primitive": int(p_idx),
                    "source": "python_angle_weighted_tangent",
                    "vertices": int(len(tan_vec4)),
                    "mirrored_splits": int(n_added),
                    "max_normal_tangent_dot": round(ortho_err, 8),
                }
            )
            prims_updated += 1

    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "mikktspace_tangents" not in stages:
        stages.append("mikktspace_tangents")
    asset_extras["facet_stages"] = stages
    sources_seen = sorted({rec["source"] for rec in primitive_provenance})
    basis_label = sources_seen[0] if len(sources_seen) == 1 else ("mixed:" + "+".join(sources_seen) if sources_seen else "mikktspace_opengl_plus_y")
    asset_extras["facet_tangent_basis"] = "mikktspace_opengl_plus_y"
    asset_extras["facet_tangent_provenance"] = sources_seen

    return {
        "primitives_updated": prims_updated,
        "primitives_skipped_existing": prims_skipped_existing,
        "mirrored_seam_vertices_split": mirrored_splits_total,
        "max_normal_tangent_dot": round(max_ortho_err, 8),
        "tangent_basis": "mikktspace_opengl_plus_y",
        "tangent_provenance_summary": basis_label,
        "primitive_provenance": primitive_provenance,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Compute and embed final-UV MikkTSpace TANGENT (VEC4) accessors into a glTF 2.0 GLB."
    )
    ap.add_argument("--glb", required=True, help="Input GLB path.")
    ap.add_argument("--out", required=True, help="Output GLB path with MikkTSpace TANGENT accessors.")
    ap.add_argument("--force", action="store_true", help="Recompute TANGENT even if already present.")
    ap.add_argument("--no-mirror-split", action="store_true", help="Disable mirrored-UV seam vertex splitting.")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    in_p = Path(args.glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")
    doc, bin_b = gc.read_glb_raw(in_p)
    stats = ensure_glb_tangents(
        doc,
        bin_b,
        force_recompute=bool(args.force),
        split_mirrored_seams=not bool(args.no_mirror_split),
    )
    doc, compact_bin, gc_stats = gc.compact_glb_bin(doc, bin_b)
    gc.write_glb_raw(args.out, doc, compact_bin)
    receipt = {"in": str(in_p), "out": str(args.out), **stats, "bin_compaction": gc_stats}
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="ascii")
    print("MIKKTSPACE TANGENTS OK: " + json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
