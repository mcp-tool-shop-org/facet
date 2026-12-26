#!/usr/bin/env python3
"""High-to-low raycast PBR baker using NVIDIA Warp CUDA BVH with Open3D Embree CPU fallback.

Implements Steps 6-8 of the Facet 2027 dependency DAG:
  Step 6 (optional --unwrap-xatlas): final low-poly xatlas UV0 layout with mip-safe padding.
  Step 7: final MikkTSpace TANGENT (VEC4) lock on mesh_low (OpenGL +Y, single V flip).
  Step 8: high-to-low raycast baking from mesh_high onto mesh_low:
    - OpenGL +Y MikkTSpace tangent-space normalTexture (2x2 SSAA + 1-LSB TPDF dither)
    - High-poly multi-ray ambient occlusion (packed into ORM R) + world/tangent bent_normal
    - Cotangent-Laplacian discrete signed mean curvature / cavity map
    - Closed-manifold-guarded inward-cone thickness map (never sets KHR_materials_volume on open shells)
    - Optional bilinear PBR baseColor + roughness/metallic transfer from mesh_high
    - Lockstep non-wrapping Euclidean-distance-transform (EDT) UV chart gutter dilation
    - Reachable bufferView BIN compaction (0 orphaned bufferViews)

Double-wall Dual-Contouring (TRELLIS.2 / O-Voxel) protection:
  Every correspondence ray tests BOTH the high-poly triangle geometric normal N_geo
  and the 3D-welded smooth vertex normal N_shade against the low-poly welded cage normal
  N_cage, marching past up to 4 inverted inner-wall backfaces before accepting a hit.
"""

from __future__ import annotations

import argparse
import io
import json
import math
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage, sparse
from scipy.spatial import cKDTree

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import glb_compact as gc  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402

# Optional NVIDIA Warp module; loaded on demand so CPU-only environments run cleanly.
_WP_MOD: Any = None
_WP_KERNELS_READY = False
_WP_CORR_KERNEL: Any = None
_WP_AO_THICK_KERNEL: Any = None


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _try_init_warp(require_cuda: bool = False) -> Any:
    """Initialize NVIDIA Warp if installed and return module (or None when unavailable)."""
    global _WP_MOD, _WP_KERNELS_READY, _WP_CORR_KERNEL, _WP_AO_THICK_KERNEL
    if _WP_MOD is not None:
        return _WP_MOD
    try:
        import warp as wp  # type: ignore[import-not-found]

        wp.config.quiet = True
        wp.init()
        has_cuda = wp.is_cuda_available()
        if require_cuda and not has_cuda:
            _andon("--backend warp requested, but no CUDA device is available in Warp")
        if not has_cuda:
            return None
        _WP_MOD = wp
        _register_warp_kernels(wp)
        _WP_KERNELS_READY = True
        return wp
    except ImportError:
        if require_cuda:
            _andon("--backend warp requested, but warp-lang is not installed")
        return None


def _register_warp_kernels(wp: Any) -> None:
    """Register GPU BVH multi-hop double-wall correspondence and AO/thickness kernels."""
    global _WP_CORR_KERNEL, _WP_AO_THICK_KERNEL
    if _WP_KERNELS_READY:
        return

    @wp.kernel
    def _corr_double_wall_kernel(
        mesh_id: wp.uint64,
        high_faces: wp.array(dtype=wp.vec3i),
        high_geo_nrm: wp.array(dtype=wp.vec3),
        high_shade_nrm: wp.array(dtype=wp.vec3),
        low_pos: wp.array(dtype=wp.vec3),
        cage_nrm: wp.array(dtype=wp.vec3),
        cage_dist: wp.array(dtype=float),
        cos_geo_min: float,
        cos_shade_min: float,
        hop_eps: float,
        out_face: wp.array(dtype=int),
        out_src: wp.array(dtype=int),
        out_w0: wp.array(dtype=float),
        out_w1: wp.array(dtype=float),
        out_w2: wp.array(dtype=float),
    ):
        tid = wp.tid()
        p_l = low_pos[tid]
        n_c = cage_nrm[tid]
        d_c = cage_dist[tid]

        # Pass 1: Inward march from P_low + d_c * N_cage along -N_cage (up to 4 hops past DC inner walls)
        orig = p_l + n_c * d_c
        rd = wp.vec3(-n_c[0], -n_c[1], -n_c[2])
        rem = 2.0 * d_c
        best_f = int(-1)
        best_src = int(0)
        bw0 = float(0.0)
        bw1 = float(0.0)
        bw2 = float(0.0)

        for _hop in range(4):
            if rem <= hop_eps:
                break
            q = wp.mesh_query_ray(mesh_id, orig, rd, rem)
            if not q.result:
                break
            f_i = q.face
            # Warp barycentrics: P = q.u * V0 + q.v * V1 + (1 - q.u - q.v) * V2
            w0 = q.u
            w1 = q.v
            w2 = 1.0 - w0 - w1
            ng = high_geo_nrm[f_i]
            tri = high_faces[f_i]
            ns = wp.normalize(
                high_shade_nrm[tri[0]] * w0 + high_shade_nrm[tri[1]] * w1 + high_shade_nrm[tri[2]] * w2
            )
            if wp.dot(ng, n_c) >= cos_geo_min and wp.dot(ns, n_c) >= cos_shade_min:
                best_f = f_i
                best_src = int(1)
                bw0 = w0
                bw1 = w1
                bw2 = w2
                break
            step = q.t + hop_eps
            orig = orig + rd * step
            rem = rem - step

        # Pass 2: Short outward probe from P_low - 0.25 * d_c * N_cage along +N_cage
        if best_f < 0:
            orig2 = p_l - n_c * (0.25 * d_c)
            rd2 = n_c
            rem2 = 1.25 * d_c
            for _hop2 in range(3):
                if rem2 <= hop_eps:
                    break
                q2 = wp.mesh_query_ray(mesh_id, orig2, rd2, rem2)
                if not q2.result:
                    break
                f2 = q2.face
                w0_2 = q2.u
                w1_2 = q2.v
                w2_2 = 1.0 - w0_2 - w1_2
                ng2 = high_geo_nrm[f2]
                tri2 = high_faces[f2]
                ns2 = wp.normalize(
                    high_shade_nrm[tri2[0]] * w0_2 + high_shade_nrm[tri2[1]] * w1_2 + high_shade_nrm[tri2[2]] * w2_2
                )
                if wp.dot(ng2, n_c) >= cos_geo_min and wp.dot(ns2, n_c) >= cos_shade_min:
                    best_f = f2
                    best_src = int(2)
                    bw0 = w0_2
                    bw1 = w1_2
                    bw2 = w2_2
                    break
                step2 = q2.t + hop_eps
                orig2 = orig2 + rd2 * step2
                rem2 = rem2 - step2

        out_face[tid] = best_f
        out_src[tid] = best_src
        out_w0[tid] = bw0
        out_w1[tid] = bw1
        out_w2[tid] = bw2

    @wp.kernel
    def _ao_bent_thick_kernel(
        mesh_id: wp.uint64,
        high_geo_nrm: wp.array(dtype=wp.vec3),
        hit_pos: wp.array(dtype=wp.vec3),
        hit_nrm: wp.array(dtype=wp.vec3),
        tex_jitter: wp.array(dtype=float),
        hemi_dirs: wp.array(dtype=wp.vec3),
        n_ao_rays: int,
        ao_rmax: float,
        ao_bias: float,
        dc_min_shell: float,
        cone_dirs: wp.array(dtype=wp.vec3),
        n_thick_rays: int,
        thick_tmax: float,
        compute_thick: int,
        out_ao: wp.array(dtype=float),
        out_bent: wp.array(dtype=wp.vec3),
        out_thick: wp.array(dtype=float),
        out_thick_unresolved: wp.array(dtype=int),
    ):
        tid = wp.tid()
        p = hit_pos[tid]
        n = hit_nrm[tid]
        phi = tex_jitter[tid]
        cp = wp.cos(phi)
        sp = wp.sin(phi)

        # Build tangent frame around N_high
        up = wp.vec3(0.0, 1.0, 0.0)
        if wp.abs(n[1]) > 0.99:
            up = wp.vec3(1.0, 0.0, 0.0)
        t_ax = wp.normalize(wp.cross(up, n))
        b_ax = wp.cross(n, t_ax)

        ao_orig = p + n * ao_bias
        occ_sum = float(0.0)
        bent_acc = wp.vec3(0.0, 0.0, 0.0)

        for ri in range(n_ao_rays):
            ld = hemi_dirs[ri]
            rx = ld[0] * cp - ld[1] * sp
            ry = ld[0] * sp + ld[1] * cp
            rz = ld[2]
            wdir = wp.normalize(t_ax * rx + b_ax * ry + n * rz)

            q = wp.mesh_query_ray(mesh_id, ao_orig, wdir, ao_rmax)
            occluded = float(0.0)
            if q.result:
                ng = high_geo_nrm[q.face]
                # Reject hollow DC inner-wall backface hits (dot(ray_dir, ng) > 0)
                if wp.dot(wdir, ng) <= 0.0:
                    ratio = q.t / ao_rmax
                    occluded = wp.max(0.0, 1.0 - ratio * ratio)
                elif q.t < dc_min_shell:
                    # Punch once past ultra-near inner DC shell
                    q_next = wp.mesh_query_ray(
                        mesh_id, ao_orig + wdir * (q.t + ao_bias), wdir, ao_rmax - q.t - ao_bias
                    )
                    if q_next.result and wp.dot(wdir, high_geo_nrm[q_next.face]) <= 0.0:
                        t_tot = q.t + ao_bias + q_next.t
                        ratio2 = t_tot / ao_rmax
                        occluded = wp.max(0.0, 1.0 - ratio2 * ratio2)
            occ_sum = occ_sum + occluded
            bent_acc = bent_acc + wdir * (1.0 - occluded)

        if n_ao_rays > 0:
            out_ao[tid] = wp.clamp(1.0 - occ_sum / float(n_ao_rays), 0.0, 1.0)
            bl = wp.length(bent_acc)
            if bl > 1.0e-6:
                out_bent[tid] = bent_acc / bl
            else:
                out_bent[tid] = n
        else:
            out_ao[tid] = 1.0
            out_bent[tid] = n

        if compute_thick != 0 and n_thick_rays > 0:
            in_n = wp.vec3(-n[0], -n[1], -n[2])
            in_orig = p + in_n * (2.0 * ao_bias)
            dist_sum = float(0.0)
            hit_cnt = int(0)
            unres = int(0)
            for ti in range(n_thick_rays):
                cd = cone_dirs[ti]
                cx = cd[0] * cp - cd[1] * sp
                cy = cd[0] * sp + cd[1] * cp
                cz = cd[2]
                idir = wp.normalize(t_ax * cx + b_ax * cy + in_n * cz)
                cur_o = in_orig
                rem_t = thick_tmax
                acc_t = float(0.0)
                resolved = int(0)
                for _thop in range(3):
                    if rem_t <= ao_bias:
                        break
                    qt = wp.mesh_query_ray(mesh_id, cur_o, idir, rem_t)
                    if not qt.result:
                        break
                    t_here = acc_t + qt.t
                    ng_t = high_geo_nrm[qt.face]
                    # Valid closed-solid exit hits a backface (dot(idir, ng_t) > 0) beyond DC echo shell
                    if wp.dot(idir, ng_t) > 0.0 and t_here >= dc_min_shell:
                        dist_sum = dist_sum + wp.min(t_here, thick_tmax)
                        hit_cnt = hit_cnt + 1
                        resolved = 1
                        break
                    step_t = qt.t + 2.0 * ao_bias
                    cur_o = cur_o + idir * step_t
                    acc_t = acc_t + step_t
                    rem_t = rem_t - step_t
                if resolved == 0:
                    unres = unres + 1
            out_thick_unresolved[tid] = unres
            if hit_cnt > 0:
                out_thick[tid] = wp.clamp((dist_sum / float(hit_cnt)) / thick_tmax, 0.0, 1.0)
            else:
                out_thick[tid] = 1.0
        else:
            out_thick[tid] = 1.0
            out_thick_unresolved[tid] = 0

    _WP_CORR_KERNEL = _corr_double_wall_kernel
    _WP_AO_THICK_KERNEL = _ao_bent_thick_kernel


def _fibonacci_hemisphere_dirs(n_rays: int, min_cos_theta: float = 0.05) -> np.ndarray:
    """Generate cosine-weighted Fibonacci directions in local +Z cone [min_cos_theta, 1]."""
    if n_rays <= 0:
        return np.zeros((0, 3), dtype=np.float32)
    idx = np.arange(n_rays, dtype=np.float64) + 0.5
    phi = 2.0 * math.pi * idx / ((1.0 + math.sqrt(5.0)) * 0.5)
    # Cosine-weighted z in [min_cos_theta, 1.0]
    u = idx / float(n_rays)
    z2 = (min_cos_theta ** 2) + (1.0 - min_cos_theta ** 2) * (1.0 - u)
    cz = np.sqrt(np.clip(z2, 0.0, 1.0))
    sr = np.sqrt(np.maximum(0.0, 1.0 - cz * cz))
    dirs = np.stack([sr * np.cos(phi), sr * np.sin(phi), cz], axis=-1)
    return dirs.astype(np.float32)


def _weld_vertices_3d(positions: np.ndarray, tol: float) -> tuple[np.ndarray, np.ndarray]:
    """Group coincident 3D vertices within ``tol`` and return (unique_centroids, inverse_map)."""
    pos = np.asarray(positions, dtype=np.float64)
    if len(pos) == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.int64)
    q = np.round(pos / max(float(tol), 1e-12)).astype(np.int64)
    _, first_idx, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return pos[first_idx], inv.astype(np.int64)


def compute_welded_smooth_normals(positions: np.ndarray, faces: np.ndarray, weld_tol: float) -> tuple[np.ndarray, np.ndarray]:
    """Return (face_geo_normals (F,3), welded_smooth_vertex_normals (V,3))."""
    pos = np.asarray(positions, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    raw_fn = np.cross(p1 - p0, p2 - p0)
    fn_len = np.linalg.norm(raw_fn, axis=1, keepdims=True)
    geo_nrm = np.where(fn_len > 1e-15, raw_fn / np.maximum(fn_len, 1e-15), np.array([[0.0, 1.0, 0.0]]))

    unique_pts, inv = _weld_vertices_3d(pos, weld_tol)
    welded_acc = np.zeros((len(unique_pts), 3), dtype=np.float64)
    w_tris = inv[tris]
    np.add.at(welded_acc, w_tris[:, 0], raw_fn)
    np.add.at(welded_acc, w_tris[:, 1], raw_fn)
    np.add.at(welded_acc, w_tris[:, 2], raw_fn)
    w_len = np.linalg.norm(welded_acc, axis=1, keepdims=True)
    welded_nrm = np.where(w_len > 1e-15, welded_acc / np.maximum(w_len, 1e-15), np.array([[0.0, 1.0, 0.0]]))
    return geo_nrm.astype(np.float32), welded_nrm[inv].astype(np.float32)


def compute_cotangent_signed_curvature(
    positions: np.ndarray,
    faces: np.ndarray,
    smooth_normals: np.ndarray,
    weld_tol: float,
    l_max: float,
) -> np.ndarray:
    """Compute discrete cotangent-Laplacian signed mean curvature normalized to [0, 1] (0.5 = flat)."""
    pos = np.asarray(positions, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    if len(pos) == 0 or len(tris) == 0:
        return np.full((len(pos),), 0.5, dtype=np.float32)

    u_pts, inv = _weld_vertices_3d(pos, weld_tol)
    n_u = len(u_pts)
    w_tris = inv[tris]
    i0, i1, i2 = w_tris[:, 0], w_tris[:, 1], w_tris[:, 2]
    p0, p1, p2 = u_pts[i0], u_pts[i1], u_pts[i2]

    e0 = p2 - p1
    e1 = p0 - p2
    e2 = p1 - p0
    dbl_area = np.maximum(np.linalg.norm(np.cross(e2, -e1), axis=1), 1e-14)

    # cot(angle at v0) = dot(p1-p0, p2-p0) / (2 * area)
    cot0 = np.clip(np.sum(e2 * (-e1), axis=1) / dbl_area, 0.0, 25.0)
    cot1 = np.clip(np.sum((-e2) * e0, axis=1) / dbl_area, 0.0, 25.0)
    cot2 = np.clip(np.sum(e1 * (-e0), axis=1) / dbl_area, 0.0, 25.0)

    rows = np.concatenate([i1, i2, i2, i0, i0, i1])
    cols = np.concatenate([i2, i1, i0, i2, i1, i0])
    vals = 0.5 * np.concatenate([cot0, cot0, cot1, cot1, cot2, cot2])
    w_mat = sparse.coo_matrix((vals, (rows, cols)), shape=(n_u, n_u)).tocsr()
    deg = np.asarray(w_mat.sum(axis=1)).reshape(-1)

    v_area = np.zeros(n_u, dtype=np.float64)
    tri_third = (0.5 * dbl_area) / 3.0
    np.add.at(v_area, i0, tri_third)
    np.add.at(v_area, i1, tri_third)
    np.add.at(v_area, i2, tri_third)
    v_area = np.maximum(v_area, 1e-12)

    # Mean curvature vector K_i = (deg_i * V_i - W * V)_i / (2 * A_i)
    lap_v = deg[:, None] * u_pts - w_mat.dot(u_pts)
    k_vec = lap_v / (2.0 * v_area[:, None])

    # Accumulate welded smooth normal
    u_nrm = np.zeros((n_u, 3), dtype=np.float64)
    np.add.at(u_nrm, inv, smooth_normals.astype(np.float64))
    u_nrm /= np.maximum(np.linalg.norm(u_nrm, axis=1, keepdims=True), 1e-12)

    h_micro = np.sum(k_vec * u_nrm, axis=1)
    # 1-pass neighbor average for multi-scale macro ridge/valley blend
    inv_deg = np.where(deg > 1e-12, 1.0 / np.maximum(deg, 1e-12), 0.0)
    h_macro = w_mat.dot(h_micro) * inv_deg
    h_blend = 0.65 * h_micro + 0.35 * h_macro

    # Dimensionless scale relative to mesh extent L_max; 0.5 = flat, >0.5 = convex ridge, <0.5 = concave cavity
    scaled = np.tanh(0.018 * h_blend * max(float(l_max), 1e-4))
    curv_01 = (0.5 + 0.5 * scaled)[inv]
    return np.clip(curv_01, 0.0, 1.0).astype(np.float32)


def check_closed_2_manifold(positions: np.ndarray, faces: np.ndarray, weld_tol: float) -> dict[str, Any]:
    """Check full closed orientable 2-manifold topology on 3D-welded triangles.

    Rejects:
      - boundary edges (incident face count == 1)
      - non-manifold edges (incident face count > 2, e.g. T-junction / 3-fin seams)
      - orientation conflicts (adjacent faces sharing an undirected edge with identical half-edge direction)
      - duplicate faces (two triangles spanning the exact same welded vertex triple)
      - non-manifold / pinch / bowtie vertices (vertex link splits into >= 2 disconnected face fans)
    """
    _, inv = _weld_vertices_3d(positions, weld_tol)
    raw_tris = inv[np.asarray(faces, dtype=np.int64)].reshape(-1, 3)
    deg_mask = (raw_tris[:, 0] == raw_tris[:, 1]) | (raw_tris[:, 1] == raw_tris[:, 2]) | (raw_tris[:, 2] == raw_tris[:, 0])
    degenerate_faces = int(np.sum(deg_mask))
    valid_tris = raw_tris[~deg_mask]
    n_valid = len(valid_tris)
    if n_valid == 0:
        return {
            "closed_2_manifold": False,
            "valid_faces": 0,
            "degenerate_faces": degenerate_faces,
            "duplicate_faces": 0,
            "open_boundary_edges": 0,
            "nonmanifold_edges": 0,
            "orientation_conflict_edges": 0,
            "nonmanifold_vertices": 0,
        }

    sorted_triples = np.sort(valid_tris, axis=1)
    _, tri_counts = np.unique(sorted_triples, axis=0, return_counts=True)
    duplicate_faces = int(np.sum(tri_counts[tri_counts > 1] - 1))

    undir_counts: dict[tuple[int, int], int] = {}
    dir_counts: dict[tuple[int, int], int] = {}
    v_to_faces: dict[int, list[int]] = {}
    for fi, (a, b, c) in enumerate(valid_tris.tolist()):
        v_to_faces.setdefault(a, []).append(fi)
        v_to_faces.setdefault(b, []).append(fi)
        v_to_faces.setdefault(c, []).append(fi)
        for u, v in ((a, b), (b, c), (c, a)):
            dir_counts[(u, v)] = dir_counts.get((u, v), 0) + 1
            ek = (u, v) if u < v else (v, u)
            undir_counts[ek] = undir_counts.get(ek, 0) + 1

    open_edges = 0
    nonmanifold_edges = 0
    orient_conflicts = 0
    for (u, v), cnt in undir_counts.items():
        if cnt == 1:
            open_edges += 1
        elif cnt > 2:
            nonmanifold_edges += 1
        else:
            if dir_counts.get((u, v), 0) != 1 or dir_counts.get((v, u), 0) != 1:
                orient_conflicts += 1

    # Vertex-link single-fan check: around every welded vertex w, incident faces connected
    # via edges incident to w must form exactly 1 connected component (catches bowtie/pinch vertices).
    nonmanifold_vertices = 0
    for w, flist in v_to_faces.items():
        if len(flist) <= 1:
            continue
        spoke_owner: dict[int, list[int]] = {}
        for local_i, fi in enumerate(flist):
            ta, tb, tc = int(valid_tris[fi, 0]), int(valid_tris[fi, 1]), int(valid_tris[fi, 2])
            for ov in (ta, tb, tc):
                if ov != w:
                    spoke_owner.setdefault(ov, []).append(local_i)
        seen = [False] * len(flist)
        adj: list[list[int]] = [[] for _ in range(len(flist))]
        for owners in spoke_owner.values():
            for idx_a in range(len(owners)):
                for idx_b in range(idx_a + 1, len(owners)):
                    la, lb = owners[idx_a], owners[idx_b]
                    adj[la].append(lb)
                    adj[lb].append(la)
        comps = 0
        for start_i in range(len(flist)):
            if seen[start_i]:
                continue
            comps += 1
            if comps > 1:
                break
            stack = [start_i]
            seen[start_i] = True
            while stack:
                cur = stack.pop()
                for nxt in adj[cur]:
                    if not seen[nxt]:
                        seen[nxt] = True
                        stack.append(nxt)
        if comps > 1:
            nonmanifold_vertices += 1

    is_closed = (
        n_valid >= 4
        and duplicate_faces == 0
        and open_edges == 0
        and nonmanifold_edges == 0
        and orient_conflicts == 0
        and nonmanifold_vertices == 0
    )
    return {
        "closed_2_manifold": bool(is_closed),
        "valid_faces": int(n_valid),
        "degenerate_faces": int(degenerate_faces),
        "duplicate_faces": int(duplicate_faces),
        "open_boundary_edges": int(open_edges),
        "nonmanifold_edges": int(nonmanifold_edges),
        "orientation_conflict_edges": int(orient_conflicts),
        "nonmanifold_vertices": int(nonmanifold_vertices),
    }


def is_watertight_closed_manifold(positions: np.ndarray, faces: np.ndarray, weld_tol: float) -> tuple[bool, int]:
    """Check whether welded triangles form a closed orientable 2-manifold."""
    info = check_closed_2_manifold(positions, faces, weld_tol)
    return bool(info["closed_2_manifold"]), int(info["open_boundary_edges"])


def dilate_uv_gutter_edt(arr: np.ndarray, valid_mask: np.ndarray, max_dist_px: int) -> np.ndarray:
    """Non-wrapping Euclidean-distance-transform gutter padding in lockstep across channels."""
    if max_dist_px <= 0 or not np.any(valid_mask) or np.all(valid_mask):
        return arr.copy()
    invalid = ~valid_mask
    dist, nearest_idx = ndimage.distance_transform_edt(invalid, return_indices=True)
    fill = invalid & (dist <= float(max_dist_px))
    out = arr.copy()
    src_r = nearest_idx[0][fill]
    src_c = nearest_idx[1][fill]
    out[fill] = arr[src_r, src_c]
    return out


def rasterize_lowpoly_uv_samples(
    positions: np.ndarray,
    normals: np.ndarray,
    tangents_vec4: np.ndarray,
    cage_normals: np.ndarray,
    uvs_gltf: np.ndarray,
    faces: np.ndarray,
    resolution: int,
    ssaa: int = 2,
) -> dict[str, Any]:
    """Vectorized UV triangle rasterizer producing smooth interpolated low-poly frames.

    Respects glTF top-left UV convention (u = col / W, v = row / H) without wrapping.
    """
    res = int(resolution)
    sub = int(ssaa)
    grid_res = res * sub

    pos = np.asarray(positions, dtype=np.float32)
    nrm = np.asarray(normals, dtype=np.float32)
    tan = np.asarray(tangents_vec4, dtype=np.float32)
    cnrm = np.asarray(cage_normals, dtype=np.float32)
    uv = np.asarray(uvs_gltf, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)

    tri_id_buf = np.full((grid_res, grid_res), -1, dtype=np.int32)
    bary_w1_buf = np.zeros((grid_res, grid_res), dtype=np.float32)
    bary_w2_buf = np.zeros((grid_res, grid_res), dtype=np.float32)

    uv0 = uv[tris[:, 0]]
    uv1 = uv[tris[:, 1]]
    uv2 = uv[tris[:, 2]]

    px0 = uv0[:, 0] * grid_res
    py0 = uv0[:, 1] * grid_res
    px1 = uv1[:, 0] * grid_res
    py1 = uv1[:, 1] * grid_res
    px2 = uv2[:, 0] * grid_res
    py2 = uv2[:, 1] * grid_res

    denom = (py1 - py2) * (px0 - px2) + (px2 - px1) * (py0 - py2)
    c0_all = np.maximum(0, np.floor(np.minimum(np.minimum(px0, px1), px2)).astype(np.int64))
    c1_all = np.minimum(grid_res - 1, np.ceil(np.maximum(np.maximum(px0, px1), px2)).astype(np.int64))
    r0_all = np.maximum(0, np.floor(np.minimum(np.minimum(py0, py1), py2)).astype(np.int64))
    r1_all = np.minimum(grid_res - 1, np.ceil(np.maximum(np.maximum(py0, py1), py2)).astype(np.int64))

    eps = -1e-5
    for fi in range(len(tris)):
        d = float(denom[fi])
        if abs(d) <= 1e-12:
            continue
        c0, c1 = int(c0_all[fi]), int(c1_all[fi])
        r0, r1 = int(r0_all[fi]), int(r1_all[fi])
        if c1 < c0 or r1 < r0:
            continue
        xs = np.arange(c0, c1 + 1, dtype=np.float64) + 0.5
        ys = np.arange(r0, r1 + 1, dtype=np.float64) + 0.5
        gx, gy = np.meshgrid(xs, ys)
        inv_d = 1.0 / d
        w0 = ((py1[fi] - py2[fi]) * (gx - px2[fi]) + (px2[fi] - px1[fi]) * (gy - py2[fi])) * inv_d
        w1 = ((py2[fi] - py0[fi]) * (gx - px2[fi]) + (px0[fi] - px2[fi]) * (gy - py2[fi])) * inv_d
        w2 = 1.0 - w0 - w1
        inside = (w0 >= eps) & (w1 >= eps) & (w2 >= eps)
        if not np.any(inside):
            continue
        sub_tri = tri_id_buf[r0 : r1 + 1, c0 : c1 + 1]
        sub_w1 = bary_w1_buf[r0 : r1 + 1, c0 : c1 + 1]
        sub_w2 = bary_w2_buf[r0 : r1 + 1, c0 : c1 + 1]
        sub_tri[inside] = fi
        sub_w1[inside] = np.clip(w1[inside], 0.0, 1.0).astype(np.float32)
        sub_w2[inside] = np.clip(w2[inside], 0.0, 1.0).astype(np.float32)

    valid_sub = tri_id_buf >= 0
    rows_s, cols_s = np.nonzero(valid_sub)
    f_ids = tri_id_buf[rows_s, cols_s]
    w1_s = bary_w1_buf[rows_s, cols_s]
    w2_s = bary_w2_buf[rows_s, cols_s]
    w0_s = np.clip(1.0 - w1_s - w2_s, 0.0, 1.0)

    v0_i = tris[f_ids, 0]
    v1_i = tris[f_ids, 1]
    v2_i = tris[f_ids, 2]

    p_low = w0_s[:, None] * pos[v0_i] + w1_s[:, None] * pos[v1_i] + w2_s[:, None] * pos[v2_i]
    n_low = w0_s[:, None] * nrm[v0_i] + w1_s[:, None] * nrm[v1_i] + w2_s[:, None] * nrm[v2_i]
    n_low /= np.maximum(np.linalg.norm(n_low, axis=1, keepdims=True), 1e-12)

    t_low = w0_s[:, None] * tan[v0_i, :3] + w1_s[:, None] * tan[v1_i, :3] + w2_s[:, None] * tan[v2_i, :3]
    # Per-sample Gram-Schmidt orthonormalization per glTF 2.0 Section 3.7.2.1
    t_low = t_low - np.sum(t_low * n_low, axis=1, keepdims=True) * n_low
    t_len = np.linalg.norm(t_low, axis=1, keepdims=True)
    fb_t = mkt._fallback_orthonormal_tangent(n_low).astype(np.float32)
    t_low = np.where(t_len > 1e-8, t_low / np.maximum(t_len, 1e-12), fb_t)

    s_vote = w0_s * tan[v0_i, 3] + w1_s * tan[v1_i, 3] + w2_s * tan[v2_i, 3]
    s_low = np.where(s_vote < 0.0, -1.0, 1.0).astype(np.float32)
    b_low = np.cross(n_low, t_low) * s_low[:, None]

    n_cage = w0_s[:, None] * cnrm[v0_i] + w1_s[:, None] * cnrm[v1_i] + w2_s[:, None] * cnrm[v2_i]
    n_cage /= np.maximum(np.linalg.norm(n_cage, axis=1, keepdims=True), 1e-12)

    return {
        "grid_res": grid_res,
        "res": res,
        "ssaa": sub,
        "valid_sub": valid_sub,
        "rows_s": rows_s,
        "cols_s": cols_s,
        "p_low": p_low.astype(np.float32),
        "n_low": n_low.astype(np.float32),
        "t_low": t_low.astype(np.float32),
        "b_low": b_low.astype(np.float32),
        "n_cage": n_cage.astype(np.float32),
    }


def _compute_adaptive_cage_distances_open3d(
    low_scene: Any,
    low_geo_nrm: np.ndarray,
    p_low: np.ndarray,
    n_cage: np.ndarray,
    base_cage_dist: float,
    eps: float,
) -> np.ndarray:
    """Clamp outward cage offset to 45% of distance to any opposing front-facing low-poly surface."""
    import open3d as o3d

    n_pts = len(p_low)
    out_d = np.full(n_pts, float(base_cage_dist), dtype=np.float32)
    if n_pts == 0:
        return out_d
    chunk = 250000
    for s in range(0, n_pts, chunk):
        e = min(n_pts, s + chunk)
        orig = p_low[s:e] + n_cage[s:e] * eps
        rays = np.concatenate([orig, n_cage[s:e]], axis=-1).astype(np.float32)
        ans = low_scene.cast_rays(o3d.core.Tensor(rays, dtype=o3d.core.Dtype.Float32))
        t_hit = ans["t_hit"].numpy()
        p_id = ans["primitive_ids"].numpy()
        hit_ok = np.isfinite(t_hit) & (t_hit < 2.2 * base_cage_dist) & (p_id != low_scene.INVALID_ID)
        if np.any(hit_ok):
            idx_local = np.flatnonzero(hit_ok)
            hit_gn = low_geo_nrm[p_id[idx_local].astype(np.int64)]
            # Opposing surface faces against +n_cage (dot < -0.15)
            opposing = np.sum(hit_gn * n_cage[s:e][idx_local], axis=1) < -0.15
            if np.any(opposing):
                opp_idx = idx_local[opposing]
                clamped = np.maximum(eps * 4.0, 0.45 * t_hit[opp_idx])
                out_d[s + opp_idx] = np.minimum(out_d[s + opp_idx], clamped.astype(np.float32))
    return out_d


def _correspondence_and_ao_open3d(
    high_pos: np.ndarray,
    high_faces: np.ndarray,
    high_geo_nrm: np.ndarray,
    high_shade_nrm: np.ndarray,
    p_low: np.ndarray,
    n_cage: np.ndarray,
    cage_dist_arr: np.ndarray,
    rows_s: np.ndarray,
    cols_s: np.ndarray,
    l_max: float,
    ao_rays: int,
    thick_rays: int,
    thick_max_frac: float,
    compute_thick: bool,
) -> dict[str, Any]:
    """CPU Open3D Embree double-wall correspondence + AO/bent-normal/thickness solver."""
    import open3d as o3d

    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(
        o3d.core.Tensor(high_pos.astype(np.float32), dtype=o3d.core.Dtype.Float32),
        o3d.core.Tensor(high_faces.astype(np.uint32), dtype=o3d.core.Dtype.UInt32),
    )

    n_pts = len(p_low)
    cos_geo_min = float(math.cos(math.radians(80.0)))
    cos_shade_min = float(math.cos(math.radians(85.0)))
    hop_eps = max(float(l_max) * 2e-4, 1e-5)

    hit_face = np.full(n_pts, -1, dtype=np.int32)
    hit_src = np.zeros(n_pts, dtype=np.int8)
    hit_w0 = np.zeros(n_pts, dtype=np.float32)
    hit_w1 = np.zeros(n_pts, dtype=np.float32)
    hit_w2 = np.zeros(n_pts, dtype=np.float32)

    # Pass 1: Inward multi-hop march (up to 4 hops past inverted inner DC walls)
    active = np.arange(n_pts, dtype=np.int64)
    cur_orig = p_low + n_cage * cage_dist_arr[:, None]
    cur_dir = -n_cage
    cur_rem = 2.0 * cage_dist_arr.copy()

    for _hop in range(4):
        if len(active) == 0:
            break
        rays = np.concatenate([cur_orig[active], cur_dir[active]], axis=-1).astype(np.float32)
        ans = scene.cast_rays(o3d.core.Tensor(rays, dtype=o3d.core.Dtype.Float32))
        t_h = ans["t_hit"].numpy()
        f_h = ans["primitive_ids"].numpy()
        uv_h = ans["primitive_uvs"].numpy()

        within = np.isfinite(t_h) & (f_h != scene.INVALID_ID) & (t_h <= cur_rem[active])
        if not np.any(within):
            break

        sub_idx = np.flatnonzero(within)
        g_idx = active[sub_idx]
        f_sub = f_h[sub_idx].astype(np.int64)
        # Open3D barycentrics: P = (1 - u - v)*V0 + u*V1 + v*V2
        w1 = uv_h[sub_idx, 0]
        w2 = uv_h[sub_idx, 1]
        w0 = 1.0 - w1 - w2

        ng = high_geo_nrm[f_sub]
        tri_v = high_faces[f_sub]
        ns = (
            w0[:, None] * high_shade_nrm[tri_v[:, 0]]
            + w1[:, None] * high_shade_nrm[tri_v[:, 1]]
            + w2[:, None] * high_shade_nrm[tri_v[:, 2]]
        )
        ns /= np.maximum(np.linalg.norm(ns, axis=1, keepdims=True), 1e-12)

        nc_g = n_cage[g_idx]
        front_ok = (np.sum(ng * nc_g, axis=1) >= cos_geo_min) & (np.sum(ns * nc_g, axis=1) >= cos_shade_min)

        acc_g = g_idx[front_ok]
        if len(acc_g) > 0:
            hit_face[acc_g] = f_sub[front_ok].astype(np.int32)
            hit_src[acc_g] = 1
            hit_w0[acc_g] = w0[front_ok]
            hit_w1[acc_g] = w1[front_ok]
            hit_w2[acc_g] = w2[front_ok]

        rej_mask = ~front_ok
        rej_g = g_idx[rej_mask]
        if len(rej_g) == 0:
            break
        step = t_h[sub_idx][rej_mask] + hop_eps
        cur_orig[rej_g] = cur_orig[rej_g] + cur_dir[rej_g] * step[:, None]
        cur_rem[rej_g] = cur_rem[rej_g] - step
        active = rej_g[cur_rem[rej_g] > hop_eps]

    # Pass 2: Short outward 3-hop probe on misses (structurally identical to Warp GPU Pass 2)
    act2 = np.flatnonzero(hit_face < 0)
    if len(act2) > 0:
        cur_o2 = p_low.copy()
        cur_o2[act2] = p_low[act2] - n_cage[act2] * (0.25 * cage_dist_arr[act2, None])
        cur_r2 = 1.25 * cage_dist_arr.copy()
        for _hop2 in range(3):
            if len(act2) == 0:
                break
            rays2 = np.concatenate([cur_o2[act2], n_cage[act2]], axis=-1).astype(np.float32)
            ans2 = scene.cast_rays(o3d.core.Tensor(rays2, dtype=o3d.core.Dtype.Float32))
            t2 = ans2["t_hit"].numpy()
            f2 = ans2["primitive_ids"].numpy()
            uv2 = ans2["primitive_uvs"].numpy()
            ok2 = np.isfinite(t2) & (f2 != scene.INVALID_ID) & (t2 <= cur_r2[act2])
            if not np.any(ok2):
                break
            s2 = np.flatnonzero(ok2)
            g2 = act2[s2]
            fs2 = f2[s2].astype(np.int64)
            w1_2 = uv2[s2, 0]
            w2_2 = uv2[s2, 1]
            w0_2 = 1.0 - w1_2 - w2_2
            ng2 = high_geo_nrm[fs2]
            tv2 = high_faces[fs2]
            ns2 = (
                w0_2[:, None] * high_shade_nrm[tv2[:, 0]]
                + w1_2[:, None] * high_shade_nrm[tv2[:, 1]]
                + w2_2[:, None] * high_shade_nrm[tv2[:, 2]]
            )
            ns2 /= np.maximum(np.linalg.norm(ns2, axis=1, keepdims=True), 1e-12)
            fok2 = (np.sum(ng2 * n_cage[g2], axis=1) >= cos_geo_min) & (
                np.sum(ns2 * n_cage[g2], axis=1) >= cos_shade_min
            )
            ag2 = g2[fok2]
            if len(ag2) > 0:
                hit_face[ag2] = fs2[fok2].astype(np.int32)
                hit_src[ag2] = 2
                hit_w0[ag2] = w0_2[fok2]
                hit_w1[ag2] = w1_2[fok2]
                hit_w2[ag2] = w2_2[fok2]
            rej2 = ~fok2
            rg2 = g2[rej2]
            if len(rg2) == 0:
                break
            step2 = t2[s2][rej2] + hop_eps
            cur_o2[rg2] = cur_o2[rg2] + n_cage[rg2] * step2[:, None]
            cur_r2[rg2] = cur_r2[rg2] - step2
            act2 = rg2[cur_r2[rg2] > hop_eps]

    # Front-facing closest-triangle centroid KDTree fallback for grazing texels (never selects a backface!)
    pre_fb_misses = int(np.sum(hit_face < 0))
    backface_rejected = 0
    if pre_fb_misses > 0:
        hit_face, hit_src, hit_w0, hit_w1, hit_w2, backface_rejected = _resolve_front_facing_fallback(
            high_pos, high_faces, high_geo_nrm, high_shade_nrm, p_low, n_cage, hit_face, hit_src, hit_w0, hit_w1, hit_w2
        )

    resolved_mask = hit_face >= 0
    p_high = p_low.copy().astype(np.float32)
    n_high = n_cage.copy().astype(np.float32)
    if np.any(resolved_mask):
        tri_m = high_faces[hit_face[resolved_mask]]
        rw0 = hit_w0[resolved_mask, None]
        rw1 = hit_w1[resolved_mask, None]
        rw2 = hit_w2[resolved_mask, None]
        p_high[resolved_mask] = (
            rw0 * high_pos[tri_m[:, 0]] + rw1 * high_pos[tri_m[:, 1]] + rw2 * high_pos[tri_m[:, 2]]
        ).astype(np.float32)
        nh_r = (
            rw0 * high_shade_nrm[tri_m[:, 0]] + rw1 * high_shade_nrm[tri_m[:, 1]] + rw2 * high_shade_nrm[tri_m[:, 2]]
        ).astype(np.float32)
        nh_r /= np.maximum(np.linalg.norm(nh_r, axis=1, keepdims=True), 1e-12)
        n_high[resolved_mask] = nh_r

    # Low-discrepancy R2 per-texel azimuth jitter
    jitter = (2.0 * math.pi * np.mod(0.75487766 * rows_s + 0.56984029 * cols_s, 1.0)).astype(np.float32)
    cp = np.cos(jitter)
    sp = np.sin(jitter)

    up = np.where(
        np.abs(n_high[:, 1:2]) <= 0.99,
        np.array([[0.0, 1.0, 0.0]], dtype=np.float32),
        np.array([[1.0, 0.0, 0.0]], dtype=np.float32),
    )
    t_ax = np.cross(up, n_high)
    t_ax /= np.maximum(np.linalg.norm(t_ax, axis=1, keepdims=True), 1e-12)
    b_ax = np.cross(n_high, t_ax)

    ao_bias = max(float(l_max) * 5e-4, 1e-4)
    dc_min_shell = float(l_max) * 0.0035
    ao_rmax = float(l_max) * 0.12

    ao_out = np.ones(n_pts, dtype=np.float32)
    bent_out = n_high.copy()
    if ao_rays > 0 and n_pts > 0:
        hemi = _fibonacci_hemisphere_dirs(ao_rays, min_cos_theta=0.06)
        ao_orig = p_high + n_high * ao_bias
        occ_acc = np.zeros(n_pts, dtype=np.float32)
        bent_acc = np.zeros((n_pts, 3), dtype=np.float32)
        chunk = max(1, 1500000 // max(ao_rays, 1))
        for s in range(0, n_pts, chunk):
            e = min(n_pts, s + chunk)
            m_n = e - s
            # Vectorize across rays for chunk [s:e]
            rx = hemi[:, 0][None, :] * cp[s:e, None] - hemi[:, 1][None, :] * sp[s:e, None]
            ry = hemi[:, 0][None, :] * sp[s:e, None] + hemi[:, 1][None, :] * cp[s:e, None]
            rz = np.broadcast_to(hemi[:, 2][None, :], (m_n, ao_rays))
            wdirs = (
                t_ax[s:e, None, :] * rx[:, :, None]
                + b_ax[s:e, None, :] * ry[:, :, None]
                + n_high[s:e, None, :] * rz[:, :, None]
            )
            wdirs /= np.maximum(np.linalg.norm(wdirs, axis=-1, keepdims=True), 1e-12)
            orig_rep = np.broadcast_to(ao_orig[s:e, None, :], (m_n, ao_rays, 3))
            rays_b = np.concatenate([orig_rep, wdirs], axis=-1).reshape(-1, 6).astype(np.float32)
            ans_ao = scene.cast_rays(o3d.core.Tensor(rays_b, dtype=o3d.core.Dtype.Float32))
            th = ans_ao["t_hit"].numpy().reshape(m_n, ao_rays)
            fh = ans_ao["primitive_ids"].numpy().reshape(m_n, ao_rays)

            hit_m = np.isfinite(th) & (fh != scene.INVALID_ID) & (th <= ao_rmax)
            occ_r = np.zeros((m_n, ao_rays), dtype=np.float32)
            if np.any(hit_m):
                hi_r, hi_k = np.nonzero(hit_m)
                ng_ao = high_geo_nrm[fh[hi_r, hi_k].astype(np.int64)]
                front_hit = np.sum(wdirs[hi_r, hi_k] * ng_ao, axis=1) <= 0.0
                fh_r = hi_r[front_hit]
                fh_k = hi_k[front_hit]
                rat = th[fh_r, fh_k] / ao_rmax
                occ_r[fh_r, fh_k] = np.maximum(0.0, 1.0 - rat * rat)
            occ_acc[s:e] = np.mean(occ_r, axis=1)
            bent_acc[s:e] = np.sum(wdirs * (1.0 - occ_r[:, :, None]), axis=1)
        ao_out = np.clip(1.0 - occ_acc, 0.0, 1.0)
        bl = np.linalg.norm(bent_acc, axis=1, keepdims=True)
        bent_out = np.where(bl > 1e-6, bent_acc / np.maximum(bl, 1e-12), n_high)

    thick_out = np.ones(n_pts, dtype=np.float32)
    thick_unresolved = np.zeros(n_pts, dtype=np.int32)
    if compute_thick and thick_rays > 0 and n_pts > 0:
        cone = _fibonacci_hemisphere_dirs(thick_rays, min_cos_theta=0.50)
        thick_tmax = max(float(l_max) * float(thick_max_frac), 1e-3)
        in_n = -n_high
        in_orig = p_high + in_n * (2.0 * ao_bias)
        dist_sum = np.zeros(n_pts, dtype=np.float32)
        hit_cnt = np.zeros(n_pts, dtype=np.int32)
        for ri in range(thick_rays):
            cd = cone[ri]
            cx = cd[0] * cp - cd[1] * sp
            cy = cd[0] * sp + cd[1] * cp
            idir = t_ax * cx[:, None] + b_ax * cy[:, None] + in_n * cd[2]
            idir /= np.maximum(np.linalg.norm(idir, axis=1, keepdims=True), 1e-12)
            cur_o = in_orig.copy()
            rem_t = np.full(n_pts, thick_tmax, dtype=np.float32)
            acc_t = np.zeros(n_pts, dtype=np.float32)
            act_t = np.arange(n_pts, dtype=np.int64)
            for _th in range(3):
                if len(act_t) == 0:
                    break
                r_t = np.concatenate([cur_o[act_t], idir[act_t]], axis=-1).astype(np.float32)
                ans_t = scene.cast_rays(o3d.core.Tensor(r_t, dtype=o3d.core.Dtype.Float32))
                tt = ans_t["t_hit"].numpy()
                ft = ans_t["primitive_ids"].numpy()
                ok_t = np.isfinite(tt) & (ft != scene.INVALID_ID) & (tt <= rem_t[act_t])
                if not np.any(ok_t):
                    thick_unresolved[act_t] += 1
                    break
                miss_local = act_t[~ok_t]
                if len(miss_local) > 0:
                    thick_unresolved[miss_local] += 1
                sub_t = np.flatnonzero(ok_t)
                g_t = act_t[sub_t]
                t_here = acc_t[g_t] + tt[sub_t]
                ng_t = high_geo_nrm[ft[sub_t].astype(np.int64)]
                exit_ok = (np.sum(idir[g_t] * ng_t, axis=1) > 0.0) & (t_here >= dc_min_shell)
                res_g = g_t[exit_ok]
                if len(res_g) > 0:
                    dist_sum[res_g] += np.minimum(t_here[exit_ok], thick_tmax)
                    hit_cnt[res_g] += 1
                cont_g = g_t[~exit_ok]
                if len(cont_g) == 0:
                    break
                step_t = tt[sub_t][~exit_ok] + 2.0 * ao_bias
                cur_o[cont_g] += idir[cont_g] * step_t[:, None]
                acc_t[cont_g] += step_t
                rem_t[cont_g] -= step_t
                expired = cont_g[rem_t[cont_g] <= ao_bias]
                if len(expired) > 0:
                    thick_unresolved[expired] += 1
                act_t = cont_g[rem_t[cont_g] > ao_bias]
            else:
                if len(act_t) > 0:
                    thick_unresolved[act_t] += 1
        thick_out = np.where(hit_cnt > 0, np.clip((dist_sum / np.maximum(hit_cnt, 1)) / thick_tmax, 0.0, 1.0), 1.0)

    unres_mask = hit_face < 0
    if np.any(unres_mask):
        ao_out[unres_mask] = 1.0
        bent_out[unres_mask] = n_cage[unres_mask]
        thick_out[unres_mask] = 1.0

    direct_inward = int(np.sum(hit_src == 1))
    outward_probe = int(np.sum(hit_src == 2))
    front_fb = int(np.sum(hit_src == 3))
    unresolved_cnt = int(np.sum(unres_mask))

    return {
        "backend_used": "open3d_embree",
        "hit_face": hit_face,
        "hit_source": hit_src,
        "hit_w0": hit_w0,
        "hit_w1": hit_w1,
        "hit_w2": hit_w2,
        "p_high": p_high,
        "n_high": n_high,
        "ao": ao_out,
        "bent_world": bent_out,
        "thickness": thick_out,
        "thickness_unresolved_rays": int(np.sum(thick_unresolved)),
        "direct_inward_hits": direct_inward,
        "outward_probe_hits": outward_probe,
        "front_fallback_texels": front_fb,
        "all_backfacing_rejected_texels": int(backface_rejected),
        "unresolved_texels": unresolved_cnt,
        "fallback_texels": front_fb,
    }


def _resolve_front_facing_fallback(
    high_pos: np.ndarray,
    high_faces: np.ndarray,
    high_geo_nrm: np.ndarray,
    high_shade_nrm: np.ndarray,
    p_low: np.ndarray,
    n_cage: np.ndarray,
    hit_face: np.ndarray,
    hit_src: np.ndarray,
    hit_w0: np.ndarray,
    hit_w1: np.ndarray,
    hit_w2: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Snap unresolved grazing texels ONLY to front-facing high-poly triangles; leave all-backfacing unresolved (-1)."""
    miss = np.flatnonzero(hit_face < 0)
    if len(miss) == 0:
        return hit_face, hit_src, hit_w0, hit_w1, hit_w2, 0
    tri_cent = (high_pos[high_faces[:, 0]] + high_pos[high_faces[:, 1]] + high_pos[high_faces[:, 2]]) / 3.0
    tree = cKDTree(tri_cent)
    k_nn = min(16, len(tri_cent))
    _, nn_idx = tree.query(p_low[miss], k=k_nn)
    if k_nn == 1:
        nn_idx = nn_idx[:, None]
    cand_gn = high_geo_nrm[nn_idx]
    cand_tris = high_faces[nn_idx]
    cand_sn = (
        high_shade_nrm[cand_tris[..., 0]] + high_shade_nrm[cand_tris[..., 1]] + high_shade_nrm[cand_tris[..., 2]]
    )
    cand_sn /= np.maximum(np.linalg.norm(cand_sn, axis=-1, keepdims=True), 1e-12)
    dots_geo = np.sum(cand_gn * n_cage[miss, None, :], axis=-1)
    dots_shd = np.sum(cand_sn * n_cage[miss, None, :], axis=-1)

    # Strictly require BOTH geometric and smooth high-poly normals to be front-facing (dot > 0);
    # NEVER select a back-facing triangle when all k_nn candidates have dot <= 0!
    front_m = (dots_geo > 0.0) & (dots_shd > 0.0)
    has_any_front = np.any(front_m, axis=1)
    backface_rejected = int(np.sum(~has_any_front))
    if not np.any(has_any_front):
        return hit_face, hit_src, hit_w0, hit_w1, hit_w2, backface_rejected

    valid_sub = np.flatnonzero(has_any_front)
    miss_valid = miss[valid_sub]
    first_front = np.argmax(front_m[valid_sub], axis=1)
    chosen_f = nn_idx[valid_sub, first_front].astype(np.int32)

    a = high_pos[high_faces[chosen_f, 0]]
    b = high_pos[high_faces[chosen_f, 1]]
    c = high_pos[high_faces[chosen_f, 2]]
    v0 = b - a
    v1 = c - a
    v2 = p_low[miss_valid] - a
    d00 = np.sum(v0 * v0, axis=1)
    d01 = np.sum(v0 * v1, axis=1)
    d11 = np.sum(v1 * v1, axis=1)
    d20 = np.sum(v2 * v0, axis=1)
    d21 = np.sum(v2 * v1, axis=1)
    den = d00 * d11 - d01 * d01
    safe = np.abs(den) > 1e-16
    inv_den = np.where(safe, 1.0 / np.where(safe, den, 1.0), 0.0)
    bw1 = np.clip((d11 * d20 - d01 * d21) * inv_den, 0.0, 1.0)
    bw2 = np.clip((d00 * d21 - d01 * d20) * inv_den, 0.0, 1.0)
    s_12 = bw1 + bw2
    over = s_12 > 1.0
    bw1 = np.where(over, bw1 / np.maximum(s_12, 1e-12), bw1)
    bw2 = np.where(over, bw2 / np.maximum(s_12, 1e-12), bw2)
    bw0 = np.clip(1.0 - bw1 - bw2, 0.0, 1.0)

    hit_face[miss_valid] = chosen_f
    hit_src[miss_valid] = 3
    hit_w0[miss_valid] = bw0.astype(np.float32)
    hit_w1[miss_valid] = bw1.astype(np.float32)
    hit_w2[miss_valid] = bw2.astype(np.float32)
    return hit_face, hit_src, hit_w0, hit_w1, hit_w2, backface_rejected


def _correspondence_and_ao_warp(
    wp: Any,
    high_pos: np.ndarray,
    high_faces: np.ndarray,
    high_geo_nrm: np.ndarray,
    high_shade_nrm: np.ndarray,
    p_low: np.ndarray,
    n_cage: np.ndarray,
    cage_dist_arr: np.ndarray,
    rows_s: np.ndarray,
    cols_s: np.ndarray,
    l_max: float,
    ao_rays: int,
    thick_rays: int,
    thick_max_frac: float,
    compute_thick: bool,
) -> dict[str, Any]:
    """GPU NVIDIA Warp CUDA BVH double-wall correspondence + AO/bent-normal/thickness solver."""
    dev = "cuda:0"
    n_pts = len(p_low)
    cos_geo_min = float(math.cos(math.radians(80.0)))
    cos_shade_min = float(math.cos(math.radians(85.0)))
    hop_eps = max(float(l_max) * 2e-4, 1e-5)

    wp_pts = wp.array(np.ascontiguousarray(high_pos, dtype=np.float32), dtype=wp.vec3, device=dev)
    wp_idx = wp.array(np.ascontiguousarray(high_faces.reshape(-1), dtype=np.int32), dtype=int, device=dev)
    wp_faces_v3 = wp.array(np.ascontiguousarray(high_faces, dtype=np.int32), dtype=wp.vec3i, device=dev)
    wp_gn = wp.array(np.ascontiguousarray(high_geo_nrm, dtype=np.float32), dtype=wp.vec3, device=dev)
    wp_sn = wp.array(np.ascontiguousarray(high_shade_nrm, dtype=np.float32), dtype=wp.vec3, device=dev)
    bvh_mesh = wp.Mesh(points=wp_pts, indices=wp_idx)

    out_face_wp = wp.full(n_pts, -1, dtype=int, device=dev)
    out_src_wp = wp.zeros(n_pts, dtype=int, device=dev)
    out_w0_wp = wp.zeros(n_pts, dtype=float, device=dev)
    out_w1_wp = wp.zeros(n_pts, dtype=float, device=dev)
    out_w2_wp = wp.zeros(n_pts, dtype=float, device=dev)

    if n_pts > 0:
        wp.launch(
            _WP_CORR_KERNEL,
            dim=n_pts,
            inputs=[
                bvh_mesh.id,
                wp_faces_v3,
                wp_gn,
                wp_sn,
                wp.array(np.ascontiguousarray(p_low, dtype=np.float32), dtype=wp.vec3, device=dev),
                wp.array(np.ascontiguousarray(n_cage, dtype=np.float32), dtype=wp.vec3, device=dev),
                wp.array(np.ascontiguousarray(cage_dist_arr, dtype=np.float32), dtype=float, device=dev),
                cos_geo_min,
                cos_shade_min,
                hop_eps,
                out_face_wp,
                out_src_wp,
                out_w0_wp,
                out_w1_wp,
                out_w2_wp,
            ],
            device=dev,
        )

    hit_face = out_face_wp.numpy().astype(np.int32)
    hit_src = out_src_wp.numpy().astype(np.int8)
    hit_w0 = out_w0_wp.numpy().astype(np.float32)
    hit_w1 = out_w1_wp.numpy().astype(np.float32)
    hit_w2 = out_w2_wp.numpy().astype(np.float32)

    pre_fb_misses = int(np.sum(hit_face < 0))
    backface_rejected = 0
    if pre_fb_misses > 0:
        hit_face, hit_src, hit_w0, hit_w1, hit_w2, backface_rejected = _resolve_front_facing_fallback(
            high_pos, high_faces, high_geo_nrm, high_shade_nrm, p_low, n_cage, hit_face, hit_src, hit_w0, hit_w1, hit_w2
        )

    resolved_mask = hit_face >= 0
    p_high = p_low.copy().astype(np.float32)
    n_high = n_cage.copy().astype(np.float32)
    if np.any(resolved_mask):
        tri_m = high_faces[hit_face[resolved_mask]]
        rw0 = hit_w0[resolved_mask, None]
        rw1 = hit_w1[resolved_mask, None]
        rw2 = hit_w2[resolved_mask, None]
        p_high[resolved_mask] = (
            rw0 * high_pos[tri_m[:, 0]] + rw1 * high_pos[tri_m[:, 1]] + rw2 * high_pos[tri_m[:, 2]]
        ).astype(np.float32)
        nh_r = (
            rw0 * high_shade_nrm[tri_m[:, 0]] + rw1 * high_shade_nrm[tri_m[:, 1]] + rw2 * high_shade_nrm[tri_m[:, 2]]
        ).astype(np.float32)
        nh_r /= np.maximum(np.linalg.norm(nh_r, axis=1, keepdims=True), 1e-12)
        n_high[resolved_mask] = nh_r

    jitter = (2.0 * math.pi * np.mod(0.75487766 * rows_s + 0.56984029 * cols_s, 1.0)).astype(np.float32)
    hemi = _fibonacci_hemisphere_dirs(max(ao_rays, 1), min_cos_theta=0.06)
    cone = _fibonacci_hemisphere_dirs(max(thick_rays, 1), min_cos_theta=0.50)

    ao_bias = max(float(l_max) * 5e-4, 1e-4)
    dc_min_shell = float(l_max) * 0.0035
    ao_rmax = float(l_max) * 0.12
    thick_tmax = max(float(l_max) * float(thick_max_frac), 1e-3)

    out_ao_wp = wp.ones(n_pts, dtype=float, device=dev)
    out_bent_wp = wp.zeros(n_pts, dtype=wp.vec3, device=dev)
    out_th_wp = wp.ones(n_pts, dtype=float, device=dev)
    out_unres_wp = wp.zeros(n_pts, dtype=int, device=dev)

    if n_pts > 0:
        wp.launch(
            _WP_AO_THICK_KERNEL,
            dim=n_pts,
            inputs=[
                bvh_mesh.id,
                wp_gn,
                wp.array(np.ascontiguousarray(p_high, dtype=np.float32), dtype=wp.vec3, device=dev),
                wp.array(np.ascontiguousarray(n_high, dtype=np.float32), dtype=wp.vec3, device=dev),
                wp.array(np.ascontiguousarray(jitter, dtype=np.float32), dtype=float, device=dev),
                wp.array(np.ascontiguousarray(hemi, dtype=np.float32), dtype=wp.vec3, device=dev),
                int(ao_rays),
                float(ao_rmax),
                float(ao_bias),
                float(dc_min_shell),
                wp.array(np.ascontiguousarray(cone, dtype=np.float32), dtype=wp.vec3, device=dev),
                int(thick_rays),
                float(thick_tmax),
                1 if compute_thick else 0,
                out_ao_wp,
                out_bent_wp,
                out_th_wp,
                out_unres_wp,
            ],
            device=dev,
        )
        wp.synchronize_device(dev)

    ao_np = out_ao_wp.numpy().astype(np.float32)
    bent_np = out_bent_wp.numpy().astype(np.float32) if n_pts > 0 else np.zeros((0, 3), dtype=np.float32)
    th_np = out_th_wp.numpy().astype(np.float32)
    unres_mask = hit_face < 0
    if np.any(unres_mask):
        ao_np[unres_mask] = 1.0
        bent_np[unres_mask] = n_cage[unres_mask]
        th_np[unres_mask] = 1.0

    direct_inward = int(np.sum(hit_src == 1))
    outward_probe = int(np.sum(hit_src == 2))
    front_fb = int(np.sum(hit_src == 3))
    unresolved_cnt = int(np.sum(unres_mask))

    return {
        "backend_used": "warp_cuda",
        "hit_face": hit_face,
        "hit_source": hit_src,
        "hit_w0": hit_w0,
        "hit_w1": hit_w1,
        "hit_w2": hit_w2,
        "p_high": p_high,
        "n_high": n_high,
        "ao": ao_np,
        "bent_world": bent_np,
        "thickness": th_np,
        "thickness_unresolved_rays": int(np.sum(out_unres_wp.numpy())),
        "direct_inward_hits": direct_inward,
        "outward_probe_hits": outward_probe,
        "front_fallback_texels": front_fb,
        "all_backfacing_rejected_texels": int(backface_rejected),
        "unresolved_texels": unresolved_cnt,
        "fallback_texels": front_fb,
    }


def _downsample_ssaa_masked(
    sub_vals: np.ndarray,
    rows_s: np.ndarray,
    cols_s: np.ndarray,
    res: int,
    ssaa: int,
    neutral: tuple[float, ...],
    normalize_vec3: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Box-filter valid SSAA sub-samples onto the final (res, res, C) atlas."""
    n_ch = sub_vals.shape[1] if sub_vals.ndim == 2 else 1
    vals2d = sub_vals.reshape(-1, n_ch).astype(np.float32)
    grid_res = res * ssaa
    acc = np.zeros((grid_res, grid_res, n_ch), dtype=np.float32)
    cnt = np.zeros((grid_res, grid_res), dtype=np.float32)
    acc[rows_s, cols_s] = vals2d
    cnt[rows_s, cols_s] = 1.0

    if ssaa > 1:
        acc_ds = acc.reshape(res, ssaa, res, ssaa, n_ch).sum(axis=(1, 3))
        cnt_ds = cnt.reshape(res, ssaa, res, ssaa).sum(axis=(1, 3))
    else:
        acc_ds = acc
        cnt_ds = cnt

    valid = cnt_ds > 0.0
    out = np.empty((res, res, n_ch), dtype=np.float32)
    for ci in range(n_ch):
        out[:, :, ci] = float(neutral[ci])
    if np.any(valid):
        out[valid] = acc_ds[valid] / cnt_ds[valid, None]
        if normalize_vec3 and n_ch == 3:
            nl = np.linalg.norm(out[valid], axis=1, keepdims=True)
            out[valid] = out[valid] / np.maximum(nl, 1e-12)
    if sub_vals.ndim == 1:
        return out[:, :, 0], valid
    return out, valid


def _quantize_normal_u8_dithered(n_xyz: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Encode unit tangent-space normal [-1, 1]^3 -> uint8 RGB with 1-LSB TPDF dither on valid texels."""
    h, w, _ = n_xyz.shape
    rr, cc = np.mgrid[0:h, 0:w].astype(np.float32)
    # Deterministic interleaved gradient noise (Jorge Jimenez 2014) triangular TPDF in [-0.5, +0.5] LSB
    ign1 = np.mod(52.9829189 * np.mod(0.06711056 * cc + 0.00583715 * rr, 1.0), 1.0)
    ign2 = np.mod(52.9829189 * np.mod(0.06711056 * (cc + 17.0) + 0.00583715 * (rr + 31.0), 1.0), 1.0)
    tpdf = (ign1 - ign2)[..., None] * 0.5
    raw_255 = (n_xyz * 0.5 + 0.5) * 255.0
    dithered = np.where(valid_mask[..., None], raw_255 + tpdf, raw_255)
    out = np.round(np.clip(dithered, 0.0, 255.0)).astype(np.uint8)
    out[~valid_mask] = np.array([128, 128, 255], dtype=np.uint8)
    return out


def _encode_png_u8(arr_u8: np.ndarray) -> bytes:
    mode = "L" if arr_u8.ndim == 2 else ("RGBA" if arr_u8.shape[2] == 4 else "RGB")
    buf = io.BytesIO()
    Image.fromarray(arr_u8, mode=mode).save(buf, format="PNG")
    return buf.getvalue()


def _sample_bilinear_rgba(img_f32: np.ndarray, uv_gltf: np.ndarray) -> np.ndarray:
    """Bilinearly sample an (H, W, C) float32 texture at glTF UVs (u, v) in [0, 1]."""
    h, w, _ = img_f32.shape
    u = np.mod(uv_gltf[:, 0], 1.0) * float(w) - 0.5
    v = np.mod(uv_gltf[:, 1], 1.0) * float(h) - 0.5
    x0 = np.clip(np.floor(u).astype(np.int64), 0, w - 1)
    y0 = np.clip(np.floor(v).astype(np.int64), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    fx = np.clip(u - x0, 0.0, 1.0).astype(np.float32)[:, None]
    fy = np.clip(v - y0, 0.0, 1.0).astype(np.float32)[:, None]
    c00 = img_f32[y0, x0]
    c10 = img_f32[y0, x1]
    c01 = img_f32[y1, x0]
    c11 = img_f32[y1, x1]
    top = c00 * (1.0 - fx) + c10 * fx
    bot = c01 * (1.0 - fx) + c11 * fx
    return top * (1.0 - fy) + bot * fy


def _extract_highpoly_geometry_and_pbr(high_path: str | Path) -> dict[str, Any]:
    """Load mesh_high (GLB or PLY/OBJ via trimesh fallback) with optional UV + PBR textures."""
    hp = Path(high_path)
    if not hp.is_file():
        _andon(f"highpoly mesh not found: {hp}")

    if hp.suffix.lower() == ".glb":
        doc, bin_b = gc.read_glb_raw(hp)
        pos_list = []
        face_list = []
        uv_list = []
        has_all_uv = True
        v_off = 0
        albedo_img = None
        orm_img = None

        mats = doc.get("materials") or []
        textures = doc.get("textures") or []
        images = doc.get("images") or []
        bvs = doc.get("bufferViews") or []

        def _decode_mat_tex(tex_info: dict[str, Any] | None, mode: str = "RGB") -> np.ndarray | None:
            if not isinstance(tex_info, dict):
                return None
            ti = int(tex_info.get("index", -1))
            if not (0 <= ti < len(textures)):
                return None
            tx_obj = textures[ti]
            si_raw = tx_obj.get("source")
            if si_raw is None:
                tx_exts = tx_obj.get("extensions") or {}
                for ext_k in ("EXT_texture_webp", "KHR_texture_basisu"):
                    ext_d = tx_exts.get(ext_k)
                    if isinstance(ext_d, dict) and ext_d.get("source") is not None:
                        si_raw = ext_d.get("source")
                        break
            si = int(si_raw) if si_raw is not None else -1
            if not (0 <= si < len(images)) or images[si].get("bufferView") is None:
                return None
            bv = bvs[int(images[si]["bufferView"])]
            off = int(bv.get("byteOffset", 0))
            ln = int(bv["byteLength"])
            with Image.open(io.BytesIO(bytes(bin_b[off : off + ln]))) as im:
                return np.asarray(im.convert(mode), dtype=np.float32) / 255.0

        for m_idx, mesh in enumerate(doc.get("meshes") or []):
            for prim in mesh.get("primitives") or []:
                if int(prim.get("mode", 4)) != 4:
                    continue
                attrs = prim.get("attributes") or {}
                if "POSITION" not in attrs:
                    continue
                p_arr = mkt.read_accessor_array(doc, bin_b, int(attrs["POSITION"])).astype(np.float32)
                if "indices" in prim and prim["indices"] is not None:
                    f_arr = mkt.read_accessor_array(doc, bin_b, int(prim["indices"])).reshape(-1, 3).astype(np.int64)
                else:
                    f_arr = np.arange(len(p_arr), dtype=np.int64).reshape(-1, 3)
                pos_list.append(p_arr)
                face_list.append(f_arr + v_off)
                if "TEXCOORD_0" in attrs:
                    uv_list.append(mkt.read_accessor_array(doc, bin_b, int(attrs["TEXCOORD_0"])).astype(np.float32))
                else:
                    has_all_uv = False
                v_off += len(p_arr)

                mat_i = prim.get("material")
                if mat_i is not None and 0 <= int(mat_i) < len(mats):
                    pbr = mats[int(mat_i)].get("pbrMetallicRoughness") or {}
                    if albedo_img is None:
                        albedo_img = _decode_mat_tex(pbr.get("baseColorTexture"), "RGBA")
                    if orm_img is None:
                        orm_img = _decode_mat_tex(pbr.get("metallicRoughnessTexture"), "RGB")

        if not pos_list:
            _andon(f"highpoly GLB {hp} contains zero triangle primitives")
        return {
            "positions": np.vstack(pos_list),
            "faces": np.vstack(face_list),
            "uv0": np.vstack(uv_list) if (has_all_uv and uv_list) else None,
            "albedo_rgba": albedo_img,
            "orm_rgb": orm_img,
        }

    import trimesh

    loaded = trimesh.load(str(hp), force="mesh", process=False)
    return {
        "positions": np.asarray(loaded.vertices, dtype=np.float32),
        "faces": np.asarray(loaded.faces, dtype=np.int64),
        "uv0": None,
        "albedo_rgba": None,
        "orm_rgb": None,
    }


def unwrap_glb_primitives_xatlas(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    *,
    resolution: int = 2048,
    padding_px: int | None = None,
) -> dict[str, Any]:
    """Step 6 helper: unwrap render primitives onto clean low-poly xatlas UV0 charts with mip-safe gutters."""
    try:
        import xatlas  # type: ignore[import-not-found]
    except ImportError as exc:
        _andon(f"--unwrap-xatlas requires xatlas package: {exc}")

    pad = int(padding_px) if padding_px is not None else (16 if resolution >= 4096 else (12 if resolution >= 2048 else 8))
    prims_unwrapped = 0
    total_charts = 0

    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            if int(prim.get("mode", 4)) != 4:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = mkt.read_accessor_array(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float32)
            if "indices" in prim and prim["indices"] is not None:
                faces = mkt.read_accessor_array(doc, bin_bytes, int(prim["indices"])).reshape(-1, 3).astype(np.uint32)
            else:
                faces = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)

            # 3D-weld UV-split seam vertices first so xatlas builds coherent manifold charts rather than
            # shattering along legacy per-triangle UV seams
            ext_p = float(np.max(pos.max(axis=0) - pos.min(axis=0))) if len(pos) > 0 else 1.0
            wtol = max(1e-7, 1e-6 * ext_p)
            q_pos = np.round((pos.astype(np.float64) - pos.min(axis=0)) / wtol).astype(np.int64)
            _, first_idx, w_inv = np.unique(q_pos, axis=0, return_index=True, return_inverse=True)
            w_pos = pos[first_idx]
            w_faces = w_inv[faces].astype(np.uint32)
            # Drop any degenerate collapsed triangles after 3D weld
            non_deg_f = (w_faces[:, 0] != w_faces[:, 1]) & (w_faces[:, 1] != w_faces[:, 2]) & (w_faces[:, 2] != w_faces[:, 0])
            w_faces = w_faces[non_deg_f]
            w_nrm = mkt.compute_smooth_area_weighted_normals(w_pos, w_faces)

            atlas = xatlas.Atlas()
            atlas.add_mesh(w_pos, w_faces, normals=w_nrm)
            c_opts = xatlas.ChartOptions()
            p_opts = xatlas.PackOptions()
            p_opts.resolution = int(resolution)
            p_opts.padding = int(pad)
            p_opts.bilinear = True
            p_opts.blockAlign = True
            atlas.generate(c_opts, p_opts)
            vmapping, new_indices, new_uvs = atlas[0]
            remap = first_idx[np.asarray(vmapping, dtype=np.int64)].astype(np.int64)
            # Recompute smooth welded normals on the welded mesh so low-poly normal baking has zero facet creases
            smooth_remapped_nrm = w_nrm[np.asarray(vmapping, dtype=np.int64)].astype(np.float32)
            # xatlas emits [0, 1] UVs; convert v to glTF top-left convention
            uv_gltf = np.asarray(new_uvs, dtype=np.float32).copy()
            uv_gltf[:, 1] = 1.0 - uv_gltf[:, 1]
            total_charts += int(atlas.chart_count)

            # Remap all attributes + morph targets in lockstep and clear any stale pre-UV TANGENT
            attrs.pop("TANGENT", None)
            for aname, aidx in list(attrs.items()):
                if aname == "TEXCOORD_0":
                    continue
                old_acc = doc["accessors"][int(aidx)]
                if aname == "NORMAL":
                    arr = smooth_remapped_nrm
                else:
                    arr = mkt.read_accessor_array(doc, bin_bytes, int(aidx))[remap]
                attrs[aname] = mkt.append_accessor_array(
                    doc,
                    bin_bytes,
                    arr,
                    str(old_acc["type"]),
                    int(old_acc["componentType"]),
                    target=34962,
                    include_minmax=(aname == "POSITION" or "min" in old_acc),
                    normalized=bool(old_acc.get("normalized", False)),
                )
            attrs["TEXCOORD_0"] = mkt.append_accessor_array(
                doc, bin_bytes, uv_gltf, "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True
            )
            if "targets" in prim:
                new_targets = []
                for tgt in prim["targets"]:
                    nt: dict[str, int] = {}
                    for tk, taidx in tgt.items():
                        t_old = doc["accessors"][int(taidx)]
                        t_arr = mkt.read_accessor_array(doc, bin_bytes, int(taidx))[remap]
                        nt[tk] = mkt.append_accessor_array(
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
            idx_arr = np.asarray(new_indices, dtype=np.uint32 if use_u32 else np.uint16).reshape(-1)
            prim["indices"] = mkt.append_accessor_array(
                doc,
                bin_bytes,
                idx_arr,
                "SCALAR",
                mkt.COMP_UINT if use_u32 else mkt.COMP_USHORT,
                target=34963,
            )
            prims_unwrapped += 1

    return {"primitives_unwrapped": prims_unwrapped, "total_charts": total_charts, "padding_px": pad}


def bake_high_to_low(
    highpoly_path: str | Path,
    lowpoly_glb_path: str | Path,
    out_glb_path: str | Path,
    *,
    maps_dir: str | Path | None = None,
    resolution: int = 2048,
    ssaa: int = 2,
    backend: str = "auto",
    cage_frac: float = 0.015,
    ao_rays: int = 32,
    thickness_rays: int = 16,
    thickness_max_frac: float = 0.08,
    gutter_px: int | None = None,
    transfer_pbr: bool = False,
    unwrap_xatlas: bool = False,
) -> dict[str, Any]:
    """Execute Steps 6-8 high-to-low raycast baking and embed OpenGL +Y PBR maps into ``out_glb_path``."""
    t0 = time.perf_counter()
    res = int(resolution)
    if res < 64 or res > 8192:
        _andon(f"--res {res} outside [64, 8192]")
    if ssaa not in (1, 2, 4):
        _andon(f"--ssaa {ssaa} must be 1, 2, or 4")
    if backend not in ("auto", "warp", "open3d"):
        _andon(f"unsupported --backend {backend!r} (expected auto, warp, or open3d)")

    eff_gutter = int(gutter_px) if gutter_px is not None else (16 if res >= 4096 else (12 if res >= 2048 else 8))

    wp_mod = None
    if backend in ("auto", "warp"):
        wp_mod = _try_init_warp(require_cuda=(backend == "warp"))

    hp = _extract_highpoly_geometry_and_pbr(highpoly_path)
    high_pos = hp["positions"]
    high_faces = hp["faces"]
    hi_lo = high_pos.min(axis=0)
    hi_hi = high_pos.max(axis=0)
    l_max = float(np.max(hi_hi - hi_lo))
    if l_max <= 1e-7:
        _andon("degenerate highpoly mesh with near-zero bounding box extent")

    weld_tol = max(1e-7, 1e-6 * l_max)
    high_geo_nrm, high_shade_nrm = compute_welded_smooth_normals(high_pos, high_faces, weld_tol)
    high_curv_v = compute_cotangent_signed_curvature(high_pos, high_faces, high_shade_nrm, weld_tol, l_max)

    doc_low, bin_low = gc.read_glb_raw(lowpoly_glb_path)

    # Step 6 (optional): final UV layout BEFORE Step 7 MikkTSpace tangent lock
    unwrap_info = None
    if unwrap_xatlas:
        unwrap_info = unwrap_glb_primitives_xatlas(doc_low, bin_low, resolution=res, padding_px=eff_gutter)

    # Step 7: lock MikkTSpace TANGENT (VEC4) on final UV0
    tangent_info = mkt.ensure_glb_tangents(doc_low, bin_low, force_recompute=bool(unwrap_xatlas))

    meshes = doc_low.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc_low.get("nodes") or [])
        if "mesh" in n
        and (
            str(n.get("name") or "").endswith("_COL")
            or "_COL_" in str(n.get("name") or "")
            or bool((n.get("extras") or {}).get("collision_hull", False))
        )
    }

    # Group render primitives by material index so each material slot gets its own baked maps
    mat_groups: dict[int, list[tuple[int, int, dict[str, Any]]]] = {}
    mats = doc_low.setdefault("materials", [])
    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_meshes:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            if int(prim.get("mode", 4)) != 4:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            if "TEXCOORD_0" not in attrs or "TANGENT" not in attrs:
                _andon(f"mesh {m_idx} prim {p_idx} lacks final TEXCOORD_0 or TANGENT required before Step 8 baking")
            if "material" not in prim or prim["material"] is None:
                mat_id = len(mats)
                mats.append(
                    {
                        "name": f"baked_mat_{mat_id}",
                        "alphaMode": "OPAQUE",
                        "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 1.0},
                    }
                )
                prim["material"] = mat_id
            else:
                mat_id = int(prim["material"])
            mat_groups.setdefault(mat_id, []).append((m_idx, p_idx, prim))

    if not mat_groups:
        _andon(f"lowpoly GLB {lowpoly_glb_path} has zero renderable UV+TANGENT primitives")

    import open3d as o3d

    # Build full low-poly scene once for anti-crosstalk opposing-wall cage clamping
    all_low_p = []
    all_low_f = []
    low_v_off = 0
    for grp in mat_groups.values():
        for _mi, _pi, pr in grp:
            at = pr["attributes"]
            pv = mkt.read_accessor_array(doc_low, bin_low, int(at["POSITION"])).astype(np.float32)
            fv = mkt.read_accessor_array(doc_low, bin_low, int(pr["indices"])).reshape(-1, 3).astype(np.int64)
            all_low_p.append(pv)
            all_low_f.append(fv + low_v_off)
            low_v_off += len(pv)
    full_low_pos = np.vstack(all_low_p)
    full_low_faces = np.vstack(all_low_f)
    full_low_geo_nrm, _ = compute_welded_smooth_normals(full_low_pos, full_low_faces, weld_tol)
    low_scene = o3d.t.geometry.RaycastingScene()
    low_scene.add_triangles(
        o3d.core.Tensor(full_low_pos, dtype=o3d.core.Dtype.Float32),
        o3d.core.Tensor(full_low_faces.astype(np.uint32), dtype=o3d.core.Dtype.UInt32),
    )

    out_maps_dir = Path(maps_dir) if maps_dir is not None else None
    if out_maps_dir is not None:
        out_maps_dir.mkdir(parents=True, exist_ok=True)

    images = doc_low.setdefault("images", [])
    textures = doc_low.setdefault("textures", [])
    bvs = doc_low.setdefault("bufferViews", [])

    def _embed_png(arr_u8: np.ndarray, name: str) -> int:
        raw_png = _encode_png_u8(arr_u8)
        pad = (4 - (len(bin_low) % 4)) % 4
        if pad:
            bin_low.extend(b"\x00" * pad)
        off = len(bin_low)
        bin_low.extend(raw_png)
        bv_i = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_png)})
        im_i = len(images)
        images.append({"bufferView": bv_i, "mimeType": "image/png", "name": name})
        tx_i = len(textures)
        textures.append({"source": im_i, "name": name})
        return tx_i

    def _decode_existing_mat_orm(mat_obj: dict[str, Any]) -> np.ndarray | None:
        pbr_d = mat_obj.get("pbrMetallicRoughness") or {}
        t_inf = pbr_d.get("metallicRoughnessTexture")
        if not isinstance(t_inf, dict):
            return None
        ti = int(t_inf.get("index", -1))
        if not (0 <= ti < len(textures)):
            return None
        si = int(textures[ti].get("source", -1))
        if not (0 <= si < len(images)) or images[si].get("bufferView") is None:
            return None
        bv = bvs[int(images[si]["bufferView"])]
        blob = bytes(bin_low[int(bv.get("byteOffset", 0)) : int(bv.get("byteOffset", 0)) + int(bv["byteLength"])])
        with Image.open(io.BytesIO(blob)) as im:
            im_rgb = im.convert("RGB")
            if im_rgb.size != (res, res):
                im_rgb = im_rgb.resize((res, res), Image.Resampling.BILINEAR)
            return np.asarray(im_rgb, dtype=np.float32) / 255.0

    material_receipts: list[dict[str, Any]] = []
    backend_used_final = "open3d_embree"

    for mat_id, grp in sorted(mat_groups.items()):
        g_pos = []
        g_nrm = []
        g_tan = []
        g_uv = []
        g_faces = []
        g_off = 0
        for _mi, _pi, pr in grp:
            at = pr["attributes"]
            pv = mkt.read_accessor_array(doc_low, bin_low, int(at["POSITION"])).astype(np.float32)
            nv = mkt.read_accessor_array(doc_low, bin_low, int(at["NORMAL"])).astype(np.float32)
            tv = mkt.read_accessor_array(doc_low, bin_low, int(at["TANGENT"])).astype(np.float32)
            uv = mkt.read_accessor_array(doc_low, bin_low, int(at["TEXCOORD_0"])).astype(np.float32)
            fv = mkt.read_accessor_array(doc_low, bin_low, int(pr["indices"])).reshape(-1, 3).astype(np.int64)
            g_pos.append(pv)
            g_nrm.append(nv)
            g_tan.append(tv)
            g_uv.append(uv)
            g_faces.append(fv + g_off)
            g_off += len(pv)

        m_pos = np.vstack(g_pos)
        m_nrm = np.vstack(g_nrm)
        m_tan = np.vstack(g_tan)
        m_uv = np.vstack(g_uv)
        m_faces = np.vstack(g_faces)

        _, m_cage_nrm = compute_welded_smooth_normals(m_pos, m_faces, weld_tol)
        manifold_info = check_closed_2_manifold(m_pos, m_faces, weld_tol)
        closed_manifold = bool(manifold_info["closed_2_manifold"])
        open_edges = int(manifold_info["open_boundary_edges"])

        rast = rasterize_lowpoly_uv_samples(
            m_pos, m_nrm, m_tan, m_cage_nrm, m_uv, m_faces, resolution=res, ssaa=ssaa
        )
        p_low_s = rast["p_low"]
        n_low_s = rast["n_low"]
        t_low_s = rast["t_low"]
        b_low_s = rast["b_low"]
        n_cage_s = rast["n_cage"]
        rows_s = rast["rows_s"]
        cols_s = rast["cols_s"]

        base_cage = max(float(cage_frac) * l_max, 4.0 * weld_tol)
        cage_d = _compute_adaptive_cage_distances_open3d(
            low_scene, full_low_geo_nrm, p_low_s, n_cage_s, base_cage, max(l_max * 2e-4, 1e-5)
        )

        # Compute thickness only on closed manifolds (Gate S3 closed-volume contract)
        do_thick = bool(closed_manifold and thickness_rays > 0)

        if wp_mod is not None:
            solved = _correspondence_and_ao_warp(
                wp_mod,
                high_pos,
                high_faces,
                high_geo_nrm,
                high_shade_nrm,
                p_low_s,
                n_cage_s,
                cage_d,
                rows_s,
                cols_s,
                l_max,
                ao_rays,
                thickness_rays,
                thickness_max_frac,
                do_thick,
            )
        else:
            solved = _correspondence_and_ao_open3d(
                high_pos,
                high_faces,
                high_geo_nrm,
                high_shade_nrm,
                p_low_s,
                n_cage_s,
                cage_d,
                rows_s,
                cols_s,
                l_max,
                ao_rays,
                thickness_rays,
                thickness_max_frac,
                do_thick,
            )
        backend_used_final = str(solved["backend_used"])

        n_high_s = solved["n_high"]
        hit_f = solved["hit_face"]
        res_m = hit_f >= 0
        hw0, hw1, hw2 = solved["hit_w0"], solved["hit_w1"], solved["hit_w2"]

        # Record signed dot(N_high, N_low) BEFORE tangent-Z clamping so any back-facing residuals are observable
        raw_ndotl = np.sum(n_high_s * n_low_s, axis=1)
        res_ndotl = raw_ndotl[res_m] if np.any(res_m) else np.array([1.0], dtype=np.float32)
        pre_clamp_ndotl_min = float(np.min(res_ndotl))
        pre_clamp_ndotl_p01 = float(np.percentile(res_ndotl, 1.0))
        pre_clamp_neg_ndotl_cnt = int(np.sum(res_ndotl < 0.0))

        # Project N_high into low-poly OpenGL +Y MikkTSpace frame (T_low, B_low, N_low)
        nx = np.sum(n_high_s * t_low_s, axis=1)
        ny = np.sum(n_high_s * b_low_s, axis=1)
        nz = np.maximum(raw_ndotl, 1e-4)
        nt_sub = np.stack([nx, ny, nz], axis=-1)
        nt_sub /= np.maximum(np.linalg.norm(nt_sub, axis=1, keepdims=True), 1e-12)
        if np.any(~res_m):
            nt_sub[~res_m] = np.array([0.0, 0.0, 1.0], dtype=np.float32)

        # Project world bent normal into tangent space too
        bw = solved["bent_world"]
        bnx = np.sum(bw * t_low_s, axis=1)
        bny = np.sum(bw * b_low_s, axis=1)
        bnz = np.maximum(np.sum(bw * n_low_s, axis=1), 1e-4)
        bt_sub = np.stack([bnx, bny, bnz], axis=-1)
        bt_sub /= np.maximum(np.linalg.norm(bt_sub, axis=1, keepdims=True), 1e-12)
        if np.any(~res_m):
            bt_sub[~res_m] = np.array([0.0, 0.0, 1.0], dtype=np.float32)

        # Interpolate high-poly cotangent curvature at matched triangle barycentrics (0.5 neutral on unresolved)
        safe_hit_f = np.where(res_m, hit_f, 0)
        htri = high_faces[safe_hit_f]
        curv_sub = np.where(
            res_m,
            hw0 * high_curv_v[htri[:, 0]] + hw1 * high_curv_v[htri[:, 1]] + hw2 * high_curv_v[htri[:, 2]],
            0.5,
        ).astype(np.float32)

        nrm_f32, valid_tex = _downsample_ssaa_masked(
            nt_sub, rows_s, cols_s, res, ssaa, (0.0, 0.0, 1.0), normalize_vec3=True
        )
        bent_f32, _ = _downsample_ssaa_masked(
            bt_sub, rows_s, cols_s, res, ssaa, (0.0, 0.0, 1.0), normalize_vec3=True
        )
        ao_f32, _ = _downsample_ssaa_masked(solved["ao"], rows_s, cols_s, res, ssaa, (1.0,))
        curv_f32, _ = _downsample_ssaa_masked(curv_sub, rows_s, cols_s, res, ssaa, (0.5,))
        thick_f32, _ = _downsample_ssaa_masked(solved["thickness"], rows_s, cols_s, res, ssaa, (1.0,))

        nrm_u8 = dilate_uv_gutter_edt(_quantize_normal_u8_dithered(nrm_f32, valid_tex), valid_tex, eff_gutter)
        bent_u8 = dilate_uv_gutter_edt(_quantize_normal_u8_dithered(bent_f32, valid_tex), valid_tex, eff_gutter)
        curv_u8 = dilate_uv_gutter_edt(
            np.round(np.clip(curv_f32, 0.0, 1.0) * 255.0).astype(np.uint8), valid_tex, eff_gutter
        )
        thick_u8 = dilate_uv_gutter_edt(
            np.round(np.clip(thick_f32, 0.0, 1.0) * 255.0).astype(np.uint8), valid_tex, eff_gutter
        )

        mat_obj = mats[mat_id]
        mat_name = str(mat_obj.get("name") or f"mat_{mat_id}")
        pbr_d = mat_obj.setdefault("pbrMetallicRoughness", {})

        # Optional high-poly albedo (linear-light bilinear + SSAA) + roughness/metallic transfer
        transferred_albedo = False
        high_uv0 = hp["uv0"]
        if transfer_pbr and high_uv0 is not None and hp["albedo_rgba"] is not None:
            uv_hit = hw0[:, None] * high_uv0[htri[:, 0]] + hw1[:, None] * high_uv0[htri[:, 1]] + hw2[:, None] * high_uv0[htri[:, 2]]
            alb_lin_tex = hp["albedo_rgba"].copy()
            alb_lin_tex[..., :3] = gc.srgb_to_linear(alb_lin_tex[..., :3]).astype(np.float32)
            alb_sub_lin = _sample_bilinear_rgba(alb_lin_tex, uv_hit)
            if np.any(~res_m):
                alb_sub_lin[~res_m] = np.array([0.214041, 0.214041, 0.214041, 1.0], dtype=np.float32)
            alb_ds_lin, _ = _downsample_ssaa_masked(alb_sub_lin, rows_s, cols_s, res, ssaa, (0.214041, 0.214041, 0.214041, 1.0))
            alb_srgb = gc.linear_to_srgb(np.clip(alb_ds_lin[:, :, :3], 0.0, 1.0)).astype(np.float32)
            alb_u8 = dilate_uv_gutter_edt(
                np.round(np.clip(alb_srgb, 0.0, 1.0) * 255.0).astype(np.uint8), valid_tex, eff_gutter
            )
            alb_tx = _embed_png(alb_u8, f"{mat_name}_albedo")
            pbr_d["baseColorTexture"] = {"index": alb_tx}
            transferred_albedo = True
            if out_maps_dir is not None:
                (out_maps_dir / f"{mat_name}_albedo.png").write_bytes(_encode_png_u8(alb_u8))

        if transfer_pbr and high_uv0 is not None and hp["orm_rgb"] is not None:
            uv_hit = hw0[:, None] * high_uv0[htri[:, 0]] + hw1[:, None] * high_uv0[htri[:, 1]] + hw2[:, None] * high_uv0[htri[:, 2]]
            orm_sub = _sample_bilinear_rgba(hp["orm_rgb"], uv_hit)
            if np.any(~res_m):
                orm_sub[~res_m] = np.array([1.0, 0.78, 0.0], dtype=np.float32)
            orm_ds, _ = _downsample_ssaa_masked(orm_sub, rows_s, cols_s, res, ssaa, (1.0, 0.78, 0.0))
            rough_f32 = orm_ds[:, :, 1]
            metal_f32 = orm_ds[:, :, 2]
        else:
            existing_orm = _decode_existing_mat_orm(mat_obj)
            if existing_orm is not None:
                rough_f32 = existing_orm[:, :, 1].copy()
                metal_f32 = existing_orm[:, :, 2].copy()
            else:
                r_base = float(pbr_d.get("roughnessFactor", 0.72))
                m_base = float(pbr_d.get("metallicFactor", 0.0))
                # Modulate constant roughness with baked geometric cavity + AO occlusion so crevices roughen realistically
                cavity = np.clip((0.5 - curv_f32) * 3.0, -0.5, 0.5)
                rough_f32 = np.clip(r_base + 0.22 * cavity + 0.14 * (1.0 - ao_f32), 0.08, 0.98)
                metal_f32 = np.full((res, res), m_base, dtype=np.float32)

        orm_raw = np.stack([ao_f32, rough_f32, metal_f32], axis=-1)
        orm_u8 = dilate_uv_gutter_edt(
            np.round(np.clip(orm_raw, 0.0, 1.0) * 255.0).astype(np.uint8), valid_tex, eff_gutter
        )

        orm_tx = _embed_png(orm_u8, f"{mat_name}_orm")
        nrm_tx = _embed_png(nrm_u8, f"{mat_name}_normal_opengl")
        pbr_d["metallicRoughnessTexture"] = {"index": orm_tx}
        pbr_d.setdefault("roughnessFactor", 1.0)
        if float(np.max(metal_f32)) > 0.01:
            pbr_d["metallicFactor"] = 1.0
        mat_obj["occlusionTexture"] = {"index": orm_tx, "strength": 1.0}
        mat_obj["normalTexture"] = {"index": nrm_tx, "scale": 1.0}

        # Record engine-hook curvature/bent-normal/thickness metadata without polluting stock glTF volume on open shells
        mat_extras = mat_obj.setdefault("extras", {})
        mat_extras["facet_2027_bake"] = {
            "normal_convention": "opengl_plus_y",
            "tangent_basis": "mikktspace",
            "closed_manifold": bool(closed_manifold),
            "open_boundary_edges": int(open_edges),
            "thickness_baked": bool(do_thick),
        }

        if out_maps_dir is not None:
            (out_maps_dir / f"{mat_name}_normal.png").write_bytes(_encode_png_u8(nrm_u8))
            (out_maps_dir / f"{mat_name}_orm.png").write_bytes(_encode_png_u8(orm_u8))
            (out_maps_dir / f"{mat_name}_bent_normal.png").write_bytes(_encode_png_u8(bent_u8))
            (out_maps_dir / f"{mat_name}_curvature.png").write_bytes(_encode_png_u8(curv_u8))
            if do_thick:
                (out_maps_dir / f"{mat_name}_thickness.png").write_bytes(_encode_png_u8(thick_u8))

        n_samples = max(len(p_low_s), 1)
        cos_ang = np.clip(nrm_f32[valid_tex, 2], -1.0, 1.0) if np.any(valid_tex) else np.array([1.0], dtype=np.float32)
        ang_deg = np.degrees(np.arccos(cos_ang))

        direct_hits = int(solved["direct_inward_hits"])
        probe_hits = int(solved["outward_probe_hits"])
        front_fb_hits = int(solved["front_fallback_texels"])
        backface_rej_hits = int(solved["all_backfacing_rejected_texels"])
        unres_hits = int(solved["unresolved_texels"])

        material_receipts.append(
            {
                "material_index": int(mat_id),
                "material_name": mat_name,
                "valid_texels": int(np.sum(valid_tex)),
                "coverage_fraction": round(float(np.mean(valid_tex)), 6),
                "ssaa_samples": int(len(p_low_s)),
                "direct_inward_hits": direct_hits,
                "outward_probe_hits": probe_hits,
                "direct_or_probe_hit_fraction": round(float(direct_hits + probe_hits) / float(n_samples), 6),
                "front_fallback_samples": front_fb_hits,
                "all_backfacing_rejected_samples": backface_rej_hits,
                "unresolved_samples": unres_hits,
                "fallback_samples": front_fb_hits,
                "fallback_fraction": round(float(front_fb_hits) / float(n_samples), 6),
                "pre_clamp_ndotl_min": round(pre_clamp_ndotl_min, 6),
                "pre_clamp_ndotl_p01": round(pre_clamp_ndotl_p01, 6),
                "pre_clamp_negative_ndotl_samples": pre_clamp_neg_ndotl_cnt,
                "normal_tilt_p50_deg": round(float(np.percentile(ang_deg, 50.0)), 4),
                "normal_tilt_p95_deg": round(float(np.percentile(ang_deg, 95.0)), 4),
                "ao_median": round(float(np.median(ao_f32[valid_tex])) if np.any(valid_tex) else 1.0, 5),
                "ao_p10": round(float(np.percentile(ao_f32[valid_tex], 10.0)) if np.any(valid_tex) else 1.0, 5),
                "curvature_p10": round(float(np.percentile(curv_f32[valid_tex], 10.0)) if np.any(valid_tex) else 0.5, 5),
                "curvature_p90": round(float(np.percentile(curv_f32[valid_tex], 90.0)) if np.any(valid_tex) else 0.5, 5),
                "closed_manifold": bool(closed_manifold),
                "manifold_topology": manifold_info,
                "open_boundary_edges": int(open_edges),
                "thickness_baked": bool(do_thick),
                "thickness_p10": round(float(np.percentile(thick_f32[valid_tex], 10.0)) if (do_thick and np.any(valid_tex)) else 1.0, 5),
                "thickness_unresolved_rays": int(solved["thickness_unresolved_rays"]),
                "transferred_albedo": bool(transferred_albedo),
            }
        )

    asset_extras = doc_low.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "bake_high_to_low_warp" not in stages:
        stages.append("bake_high_to_low_warp")
    asset_extras["facet_stages"] = stages

    doc_low, compact_bin, gc_stats = gc.compact_glb_bin(doc_low, bin_low)
    gc.write_glb_raw(out_glb_path, doc_low, compact_bin)
    elapsed_s = time.perf_counter() - t0

    return {
        "highpoly": str(highpoly_path),
        "lowpoly_in": str(lowpoly_glb_path),
        "out_glb": str(out_glb_path),
        "backend_used": backend_used_final,
        "resolution": res,
        "ssaa": ssaa,
        "gutter_px": eff_gutter,
        "highpoly_verts": int(len(high_pos)),
        "highpoly_tris": int(len(high_faces)),
        "lowpoly_verts": int(len(full_low_pos)),
        "lowpoly_tris": int(len(full_low_faces)),
        "xatlas_unwrap": unwrap_info,
        "mikktspace_tangents": tangent_info,
        "materials": material_receipts,
        "bin_compaction": gc_stats,
        "elapsed_seconds": round(elapsed_s, 4),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="High-to-low raycast PBR baker (NVIDIA Warp CUDA BVH + Open3D Embree CPU fallback)."
    )
    ap.add_argument("--highpoly", required=True, help="High-poly source mesh path (.glb/.ply/.obj).")
    ap.add_argument("--lowpoly", required=True, help="Low-poly game mesh GLB path.")
    ap.add_argument("--out", required=True, help="Output baked GLB path.")
    ap.add_argument("--maps-dir", default=None, help="Optional directory to export standalone PNG maps.")
    ap.add_argument("--res", type=int, default=2048, help="Baked texture resolution (default: 2048).")
    ap.add_argument("--ssaa", type=int, default=2, choices=(1, 2, 4), help="UV sub-pixel supersampling (default: 2).")
    ap.add_argument(
        "--backend",
        default="auto",
        choices=("auto", "warp", "open3d"),
        help="Raycast BVH backend: auto (Warp CUDA if available, else Open3D Embree), warp, or open3d.",
    )
    ap.add_argument("--cage-frac", type=float, default=0.015, help="Max cage ray offset fraction of L_max.")
    ap.add_argument("--ao-rays", type=int, default=32, help="Hemisphere AO/bent-normal rays per sample (default: 32).")
    ap.add_argument("--thickness-rays", type=int, default=16, help="Inward cone thickness rays on closed volumes.")
    ap.add_argument("--thickness-max-frac", type=float, default=0.08, help="Max thickness ray distance fraction of L_max.")
    ap.add_argument("--gutter-px", type=int, default=None, help="Non-wrapping EDT UV gutter dilation in pixels.")
    ap.add_argument("--transfer-pbr", action="store_true", help="Transfer high-poly baseColor/ORM textures onto low-poly UV0.")
    ap.add_argument("--unwrap-xatlas", action="store_true", help="Unwrap low-poly UV0 with xatlas before locking MikkTSpace tangents.")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    receipt = bake_high_to_low(
        args.highpoly,
        args.lowpoly,
        args.out,
        maps_dir=args.maps_dir,
        resolution=args.res,
        ssaa=args.ssaa,
        backend=args.backend,
        cage_frac=args.cage_frac,
        ao_rays=args.ao_rays,
        thickness_rays=args.thickness_rays,
        thickness_max_frac=args.thickness_max_frac,
        gutter_px=args.gutter_px,
        transfer_pbr=bool(args.transfer_pbr),
        unwrap_xatlas=bool(args.unwrap_xatlas),
    )
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="ascii")
    print("BAKE HIGH TO LOW OK: " + json.dumps({"backend": receipt["backend_used"], "elapsed_s": receipt["elapsed_seconds"], "out": receipt["out_glb"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
