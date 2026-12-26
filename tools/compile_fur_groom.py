#!/usr/bin/env python3
"""Connection-Laplacian anisotropic fur/hair comb compiler and 400-1,300 silhouette breakup cards (Slice 4 / E78).

Implements three Slice 4 groom upgrades on character and creature GLBs:
  1. Discrete Connection-Laplacian parallel-transport surface comb solver over `1e-4 m`
     position-welded `hair_fur` emitter triangles, transporting neighbor tangent vectors
     via exact closed-form minimal geodesic rotation `R(N_j -> N_i)` with crown-whorl
     singularity attenuation.
  2. 90-degree tangent-plane rotated `KHR_materials_anisotropy` encoding `d_aniso = (-f_y, f_x)`
     (`anisotropyRotation = 0.0`, stretching GGX highlights perpendicular to fibers across both
     Blender Cycles and Godot 4.7 Vulkan), paired with UV-Jacobian Nyquist-clamped directional
     Gabor fiber micro-normals (RNM OpenGL `+Y`) and `KHR_materials_sheen` undercoat scatter.
  3. Silhouette-crested `400-1,300` curved 3-segment tapered breakup cards (`2,400-7,800` tris
     at exact `6` tris / `8` verts per card, `alphaMode: "MASK"`, `alphaCutoff = 0.38`,
     `doubleSided: true`) over a coverage-calibrated procedural multi-clump RGBA strand atlas
     with EDT RGB gutter dilation, exact sparse-joint barycentric `JOINTS_0`/`WEIGHTS_0`
     partition-of-unity transfer, and lockstep FACS morph `targets` transfer.

Pure 7-bit ASCII; zero bare assert gates; all runtime refusals raise SystemExit(4) with ANDON.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, distance_transform_edt, uniform_filter
from scipy.spatial import cKDTree

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import biophysical_skin_eyes as bse  # noqa: E402
import charter_preflight as cp  # noqa: E402
import glb_compact as gc  # noqa: E402
import intrinsic_svbrdf_fuse as isf  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402
import segment_3d_materials as s3m  # noqa: E402

HAIR_FUR_DOMAIN_ID: int = s3m.DOMAIN_TO_ID["hair_fur"]
KEEPOUT_DOMAIN_IDS: frozenset[int] = frozenset(
    {
        s3m.DOMAIN_TO_ID["eye_cornea"],
        s3m.DOMAIN_TO_ID["eye_iris_sclera"],
        s3m.DOMAIN_TO_ID["mucosa"],
        s3m.DOMAIN_TO_ID["enamel"],
    }
)
GROOM_PRESETS: tuple[str, ...] = (
    "auto",
    "human_hair",
    "human_beard",
    "quadruped_pelt",
    "arachnid_setae",
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _ensure_extension_used(doc: dict[str, Any], ext_name: str) -> None:
    used = list(doc.get("extensionsUsed") or [])
    if ext_name not in used:
        used.append(ext_name)
    doc["extensionsUsed"] = used


def _append_png_texture(
    doc: dict[str, Any],
    bin_buf: bytearray,
    pil_img: Image.Image,
    name: str,
    sampler_idx: int | None = None,
) -> int:
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    payload = buf.getvalue()
    pad = (4 - (len(bin_buf) % 4)) % 4
    if pad:
        bin_buf.extend(b"\x00" * pad)
    off = len(bin_buf)
    bin_buf.extend(payload)
    bvs = doc.setdefault("bufferViews", [])
    bv_idx = len(bvs)
    bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(payload)})
    imgs = doc.setdefault("images", [])
    im_idx = len(imgs)
    imgs.append({"bufferView": bv_idx, "mimeType": "image/png", "name": name})
    texs = doc.setdefault("textures", [])
    tx_idx = len(texs)
    tobj: dict[str, Any] = {"source": im_idx, "name": name}
    if sampler_idx is not None:
        tobj["sampler"] = int(sampler_idx)
    texs.append(tobj)
    doc.setdefault("buffers", [{"byteLength": 0}])[0]["byteLength"] = len(bin_buf)
    return tx_idx


def parallel_transport_vectors(
    v_src: np.ndarray,
    n_src: np.ndarray,
    n_dst: np.ndarray,
) -> np.ndarray:
    """Parallel-transport tangent vectors v_src in T_{n_src}M to T_{n_dst}M via minimal geodesic rotation.

    Uses exact closed-form Rodrigues transport for v_src . n_src == 0:
      R(n_src -> n_dst) v = c * v - (n_dst . v) * n_src + ((k . v) / (1 + c)) * k
    where c = n_src . n_dst and k = n_src x n_dst.
    """
    v = np.asarray(v_src, dtype=np.float64)
    ns = np.asarray(n_src, dtype=np.float64)
    nd = np.asarray(n_dst, dtype=np.float64)

    # Project v strictly orthogonal to ns before transport
    v = v - np.sum(v * ns, axis=-1, keepdims=True) * ns
    c = np.sum(ns * nd, axis=-1, keepdims=True)
    k = np.cross(ns, nd)
    nd_dot_v = np.sum(nd * v, axis=-1, keepdims=True)
    k_dot_v = np.sum(k * v, axis=-1, keepdims=True)

    denom = np.maximum(1.0 + c, 1e-8)
    out = c * v - nd_dot_v * ns + (k_dot_v / denom) * k

    # Antipodal fallback (c <= -0.999999): 180-deg reflection around an axis orthogonal to ns
    anti = (c[..., 0] <= -0.999999)
    if np.any(anti):
        ns_a = ns[anti]
        ref_ax = np.where(np.abs(ns_a[:, 0:1]) < 0.8, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
        ortho = np.cross(ns_a, ref_ax)
        ortho /= np.maximum(np.linalg.norm(ortho, axis=-1, keepdims=True), 1e-12)
        va = v[anti]
        out[anti] = 2.0 * np.sum(ortho * va, axis=-1, keepdims=True) * ortho - va

    # Remove numerical normal residual
    out = out - np.sum(out * nd, axis=-1, keepdims=True) * nd
    return out


def compute_welded_normals_and_graph(
    pos_m: np.ndarray,
    tris: np.ndarray,
    weld_tol_m: float = 1e-4,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Weld positions within weld_tol_m and return (welded_normals_per_vert, inv_map, edge_u, edge_v, n_welded)."""
    p = np.asarray(pos_m, dtype=np.float64)
    f = np.asarray(tris, dtype=np.int64)
    if len(p) == 0 or len(f) == 0:
        _andon("cannot build welded surface graph on empty mesh")
    q = np.round(p / float(weld_tol_m)).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    n_w = int(np.max(inv)) + 1

    p0, p1, p2 = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    w_nrm = np.zeros((n_w, 3), dtype=np.float64)
    np.add.at(w_nrm, inv[f[:, 0]], fn)
    np.add.at(w_nrm, inv[f[:, 1]], fn)
    np.add.at(w_nrm, inv[f[:, 2]], fn)
    n_len = np.linalg.norm(w_nrm, axis=1, keepdims=True)
    deg = n_len[:, 0] < 1e-12
    w_nrm[~deg] /= n_len[~deg]
    w_nrm[deg] = np.array([0.0, 1.0, 0.0], dtype=np.float64)

    wf = inv[f]
    e01 = wf[:, [0, 1]]
    e12 = wf[:, [1, 2]]
    e20 = wf[:, [2, 0]]
    directed = np.vstack([e01, e12, e20, e01[:, ::-1], e12[:, ::-1], e20[:, ::-1]])
    directed = directed[directed[:, 0] != directed[:, 1]]
    if len(directed) > 0:
        keys = directed[:, 0].astype(np.int64) * np.int64(n_w) + directed[:, 1].astype(np.int64)
        _, uniq_idx = np.unique(keys, return_index=True)
        edges = directed[uniq_idx]
        eu, ev = edges[:, 0], edges[:, 1]
    else:
        eu = np.zeros((0,), dtype=np.int64)
        ev = np.zeros((0,), dtype=np.int64)

    return w_nrm[inv], inv, eu, ev, n_w


def solve_connection_laplacian_comb_field(
    pos_m: np.ndarray,
    tris: np.ndarray,
    preset: str = "human_hair",
    *,
    iterations: int = 10,
    relax_weight: float = 0.65,
    use_parallel_transport: bool = True,
    seed_vectors: np.ndarray | None = None,
) -> dict[str, Any]:
    """Solve unit surface-tangent comb vector field via Connection-Laplacian parallel transport.

    Returns dict with per-vertex `comb_tangent` (V, 3), `whorl_attenuation` (V,),
    `welded_normals` (V, 3), `mean_pre_projection_norm`, and `max_normal_dot_residual`.
    """
    if iterations < 0:
        _andon(f"iterations must be >= 0, got {iterations}")
    p = np.asarray(pos_m, dtype=np.float64)
    f = np.asarray(tris, dtype=np.int64)
    v_nrm, inv, eu, ev, n_w = compute_welded_normals_and_graph(p, f)

    # Welded representative positions and normals
    w_pos = np.zeros((n_w, 3), dtype=np.float64)
    w_cnt = np.zeros((n_w, 1), dtype=np.float64)
    np.add.at(w_pos, inv, p)
    np.add.at(w_cnt, inv, 1.0)
    w_pos /= np.maximum(w_cnt, 1.0)

    w_nrm = np.zeros((n_w, 3), dtype=np.float64)
    np.add.at(w_nrm, inv, v_nrm)
    w_nrm /= np.maximum(np.linalg.norm(w_nrm, axis=1, keepdims=True), 1e-12)

    bbox_min = np.min(w_pos, axis=0)
    bbox_max = np.max(w_pos, axis=0)
    span = np.maximum(bbox_max - bbox_min, 1e-5)
    center = 0.5 * (bbox_min + bbox_max)

    if seed_vectors is not None:
        sv = np.asarray(seed_vectors, dtype=np.float64)
        if sv.shape != p.shape:
            _andon(f"seed_vectors shape {sv.shape} != pos_m shape {p.shape}")
        g_w = np.zeros((n_w, 3), dtype=np.float64)
        np.add.at(g_w, inv, sv)
    elif preset == "human_hair":
        # Crown apex at top-center slightly posterior
        crown = np.array([center[0], bbox_max[1], center[2] - 0.12 * span[2]], dtype=np.float64)
        radial = w_pos - crown[None, :]
        radial /= np.maximum(np.linalg.norm(radial, axis=1, keepdims=True), 1e-6)
        grav = np.array([[0.0, -1.0, -0.22]], dtype=np.float64)
        g_w = 0.55 * radial + 0.45 * grav
    elif preset == "human_beard":
        chin = np.array([center[0], bbox_min[1], bbox_max[2]], dtype=np.float64)
        to_chin = chin[None, :] - w_pos
        to_chin /= np.maximum(np.linalg.norm(to_chin, axis=1, keepdims=True), 1e-6)
        g_w = 0.30 * to_chin + np.array([[0.0, -0.85, 0.15]], dtype=np.float64)
    elif preset == "quadruped_pelt":
        # Longest horizontal axis = cranial->caudal body axis; sweep posteriorly + downward gravity
        if span[2] >= span[0]:
            caudal = np.array([[0.0, -0.35, -0.94]], dtype=np.float64)
        else:
            caudal = np.array([[-0.94, -0.35, 0.0]], dtype=np.float64)
        g_w = np.repeat(caudal, n_w, axis=0)
    elif preset == "arachnid_setae":
        # Outward radial along legs + posterior sweep on prosoma/abdomen + slight downward cant
        rad_xz = w_pos - center[None, :]
        rad_xz[:, 1] = 0.0
        r_len = np.linalg.norm(rad_xz, axis=1, keepdims=True)
        rad_unit = np.where(r_len > 1e-5, rad_xz / np.maximum(r_len, 1e-5), np.array([[0.0, 0.0, -1.0]]))
        g_w = 0.68 * rad_unit + np.array([[0.0, -0.32, -0.38]], dtype=np.float64)
    else:
        g_w = np.repeat(np.array([[0.0, -1.0, -0.15]], dtype=np.float64), n_w, axis=0)

    # Project seed onto tangent planes
    f_w = g_w - np.sum(g_w * w_nrm, axis=1, keepdims=True) * w_nrm
    f_norm = np.linalg.norm(f_w, axis=1, keepdims=True)
    sing = f_norm[:, 0] < 1e-5
    if np.any(sing):
        ns = w_nrm[sing]
        ax = np.where(np.abs(ns[:, 0:1]) < 0.8, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 0.0, 1.0]]))
        fallback = np.cross(ns, ax)
        fallback /= np.maximum(np.linalg.norm(fallback, axis=1, keepdims=True), 1e-12)
        f_w[sing] = fallback
        f_norm[sing] = 1.0
    f_w /= np.maximum(f_norm, 1e-12)

    deg = np.zeros((n_w, 1), dtype=np.float64)
    if len(eu) > 0:
        np.add.at(deg, eu, 1.0)

    mean_pre_norm = 1.0
    lam = float(np.clip(relax_weight, 0.0, 1.0))
    for _ in range(int(iterations)):
        if len(eu) == 0:
            break
        if use_parallel_transport:
            transported = parallel_transport_vectors(f_w[ev], w_nrm[ev], w_nrm[eu])
        else:
            transported = f_w[ev]
        acc = np.zeros_like(f_w)
        np.add.at(acc, eu, transported)
        has_nb = deg[:, 0] > 0
        avg_nb = np.where(deg > 0, acc / np.maximum(deg, 1.0), f_w)
        blended = np.where(has_nb[:, None], (1.0 - lam) * f_w + lam * avg_nb, f_w)
        # Project onto tangent plane and measure pre-normalization magnitude retention
        tang = blended - np.sum(blended * w_nrm, axis=1, keepdims=True) * w_nrm
        t_len = np.linalg.norm(tang, axis=1, keepdims=True)
        mean_pre_norm = float(np.mean(t_len[has_nb])) if np.any(has_nb) else 1.0
        bad = t_len[:, 0] < 1e-5
        f_w = np.where(bad[:, None], f_w, tang / np.maximum(t_len, 1e-12))

    # Measure local parallel-transport dispersion for crown-whorl strength attenuation
    whorl_atten = np.ones((n_w,), dtype=np.float64)
    if len(eu) > 0:
        tr_final = parallel_transport_vectors(f_w[ev], w_nrm[ev], w_nrm[eu])
        align = np.sum(tr_final * f_w[eu], axis=1)
        sum_align = np.zeros((n_w,), dtype=np.float64)
        np.add.at(sum_align, eu, align)
        mean_align = np.where(deg[:, 0] > 0, sum_align / np.maximum(deg[:, 0], 1.0), 1.0)
        # Smoothly attenuate B toward 0.15 where neighbor alignment < 0.65 (whorl core)
        t_w = np.clip((mean_align - 0.25) / 0.55, 0.0, 1.0)
        whorl_atten = 0.15 + 0.85 * (t_w * t_w * (3.0 - 2.0 * t_w))

    comb_v = f_w[inv]
    comb_v = comb_v - np.sum(comb_v * v_nrm, axis=1, keepdims=True) * v_nrm
    comb_v /= np.maximum(np.linalg.norm(comb_v, axis=1, keepdims=True), 1e-12)
    max_dot_res = float(np.max(np.abs(np.sum(comb_v * v_nrm, axis=1))))

    return {
        "comb_tangent": comb_v,
        "whorl_attenuation": whorl_atten[inv],
        "welded_normals": v_nrm,
        "mean_pre_projection_norm": mean_pre_norm,
        "max_normal_dot_residual": max_dot_res,
    }


def encode_90deg_anisotropy_and_fiber_normal_uv(
    pos_m: np.ndarray,
    nrm: np.ndarray,
    tan_vec4: np.ndarray,
    uv: np.ndarray,
    tris: np.ndarray,
    comb_v: np.ndarray,
    whorl_v: np.ndarray,
    emitter_tri_mask: np.ndarray,
    tex_h: int,
    tex_w: int,
    *,
    clamp_nyquist: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bake 90-deg rotated KHR_materials_anisotropy RGB map and directional Gabor fiber micro-normal.

    Because GGX KHR_materials_anisotropy stretches highlights ALONG `(d_x, d_y)` in both Cycles
    and Godot 4.7 Vulkan, cylindrical hair/fur fibers along `(f_x, f_y)` are encoded as
    `d_aniso = (-f_y, f_x)` so specular angel-ring bands run perpendicular to strands.
    """
    p = np.asarray(pos_m, dtype=np.float64)
    n = np.asarray(nrm, dtype=np.float64)
    t = np.asarray(tan_vec4, dtype=np.float64)
    u = np.asarray(uv, dtype=np.float64)
    f = np.asarray(tris, dtype=np.int64)

    t_xyz = t[:, :3]
    b_xyz = np.cross(n, t_xyz) * t[:, 3:4]

    fx = np.sum(comb_v * t_xyz, axis=1)
    fy = np.sum(comb_v * b_xyz, axis=1)
    f_len = np.hypot(fx, fy)
    fx = np.where(f_len > 1e-6, fx / np.maximum(f_len, 1e-6), 0.0)
    fy = np.where(f_len > 1e-6, fy / np.maximum(f_len, 1e-6), -1.0)

    # Exact 90-degree CCW rotation in tangent plane: d_aniso = (-f_y, +f_x)
    dx_v = -fy
    dy_v = fx

    # Rasterize on <= 512x512 grid for O(N) speed, then upsample smoothly to (tex_h, tex_w)
    gh = min(int(tex_h), 512)
    gw = min(int(tex_w), 512)
    dx_grid = np.zeros((gh, gw), dtype=np.float64)
    dy_grid = np.zeros((gh, gw), dtype=np.float64)
    st_grid = np.zeros((gh, gw), dtype=np.float64)
    hit_grid = np.zeros((gh, gw), dtype=bool)

    active_tris = np.flatnonzero(emitter_tri_mask)
    if len(active_tris) > 0:
        af = f[active_tris]
        t_uv = u[af]
        tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
        t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
        tx = t_uv[:, :, 0] * float(gw - 1)
        ty = t_uv[:, :, 1] * float(gh - 1)

        tri_dx = np.mean(dx_v[af], axis=1)
        tri_dy = np.mean(dy_v[af], axis=1)
        tri_st = np.mean(whorl_v[af], axis=1)

        min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
        max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
        min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
        max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))

        small = ((max_xa - min_xa) <= 1) & ((max_ya - min_ya) <= 1)
        if np.any(small):
            cx = np.clip(np.round(np.mean(tx[small], axis=1)).astype(np.int64), 0, gw - 1)
            cy = np.clip(np.round(np.mean(ty[small], axis=1)).astype(np.int64), 0, gh - 1)
            dx_grid[cy, cx] = tri_dx[small]
            dy_grid[cy, cx] = tri_dy[small]
            st_grid[cy, cx] = tri_st[small]
            hit_grid[cy, cx] = True

        for idx_local in np.flatnonzero(~small):
            x0, x1, x2 = float(tx[idx_local, 0]), float(tx[idx_local, 1]), float(tx[idx_local, 2])
            y0, y1, y2 = float(ty[idx_local, 0]), float(ty[idx_local, 1]), float(ty[idx_local, 2])
            mx0, mx1 = int(min_xa[idx_local]), int(max_xa[idx_local])
            my0, my1 = int(min_ya[idx_local]), int(max_ya[idx_local])
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-8:
                continue
            xs = np.arange(mx0, mx1 + 1, dtype=np.float64)[None, :]
            ys = np.arange(my0, my1 + 1, dtype=np.float64)[:, None]
            b0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
            b1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
            b2 = 1.0 - b0 - b1
            ins = (b0 >= -1e-3) & (b1 >= -1e-3) & (b2 >= -1e-3)
            if np.any(ins):
                vi = af[idx_local]
                dx_p = b0 * dx_v[vi[0]] + b1 * dx_v[vi[1]] + b2 * dx_v[vi[2]]
                dy_p = b0 * dy_v[vi[0]] + b1 * dy_v[vi[1]] + b2 * dy_v[vi[2]]
                st_p = b0 * whorl_v[vi[0]] + b1 * whorl_v[vi[1]] + b2 * whorl_v[vi[2]]
                dx_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = dx_p[ins]
                dy_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = dy_p[ins]
                st_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = st_p[ins]
                hit_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = True

    # Non-wrapping 3-px chart gutter dilation for direction vectors while keeping B=0 outside mask
    mask_orig = hit_grid.copy()
    w_f = hit_grid.astype(np.float64)
    for _ in range(3):
        nx = uniform_filter(dx_grid * w_f, size=3, mode="nearest")
        ny = uniform_filter(dy_grid * w_f, size=3, mode="nearest")
        den = np.maximum(uniform_filter(w_f, size=3, mode="nearest"), 1e-8)
        dil = binary_dilation(hit_grid, iterations=1)
        dx_grid = np.where(hit_grid, dx_grid, np.where(dil & (den > 1e-4), nx / den, 1.0))
        dy_grid = np.where(hit_grid, dy_grid, np.where(dil & (den > 1e-4), ny / den, 0.0))
        hit_grid = dil
        w_f = hit_grid.astype(np.float64)

    if (gh, gw) != (tex_h, tex_w):
        dx_up = isf._downsample_grid(dx_grid, tex_h, tex_w)
        dy_up = isf._downsample_grid(dy_grid, tex_h, tex_w)
        st_up = isf._downsample_grid(st_grid, tex_h, tex_w)
        mask_up = (
            np.asarray(
                Image.fromarray(mask_orig.astype(np.uint8) * 255, mode="L").resize(
                    (tex_w, tex_h), resample=Image.Resampling.NEAREST
                ),
                dtype=np.uint8,
            )
            > 0
        )
    else:
        dx_up, dy_up, st_up, mask_up = dx_grid, dy_grid, st_grid, mask_orig

    d_len = np.hypot(dx_up, dy_up)
    dx_n = np.where(d_len > 1e-5, dx_up / np.maximum(d_len, 1e-5), 1.0)
    dy_n = np.where(d_len > 1e-5, dy_up / np.maximum(d_len, 1e-5), 0.0)
    b_strength = np.where(mask_up, np.clip(st_up, 0.0, 1.0), 0.0)

    aniso_u8 = np.dstack(
        [
            np.clip(np.round((dx_n * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8),
            np.clip(np.round((dy_n * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8),
            np.clip(np.round(b_strength * 255.0), 0, 255).astype(np.uint8),
        ]
    )

    # Directional Gabor fiber micro-normal aligned along strand axis (fx_n, fy_n) = (dy_n, -dx_n)
    px_per_mm, uv_valid = bse.rasterize_uv_jacobian_px_per_mm([(p, u, f[active_tris])], tex_h, tex_w)
    med_d = float(np.median(px_per_mm[uv_valid])) if np.any(uv_valid) else 1.5
    d_ref = max(med_d, 0.35)
    yy, xx = np.indices((tex_h, tex_w))
    x_mm = xx.astype(np.float64) / d_ref
    # OpenGL +V_up coordinate flip (row 0 = top = V_gltf 0 -> V_opengl 1)
    y_mm = (float(tex_h - 1) - yy.astype(np.float64)) / d_ref

    # Project metric coordinates across fiber (d_aniso) vs along fiber (f_strand)
    coord_across = x_mm * dx_n + y_mm * dy_n
    coord_along = x_mm * dy_n - y_mm * dx_n

    t_fine = 0.95
    t_meso = 2.80
    g_fine = bse.nyquist_band_gain(t_fine, px_per_mm) if clamp_nyquist else 1.0
    g_meso = bse.nyquist_band_gain(t_meso, px_per_mm) if clamp_nyquist else 1.0

    ridge_fine = 0.5 * np.cos(2.0 * math.pi * coord_across / t_fine + 0.65 * np.sin(2.0 * math.pi * coord_along / 8.5))
    ridge_meso = 0.5 * np.cos(2.0 * math.pi * coord_across / t_meso + 0.55 * np.sin(2.0 * math.pi * coord_along / 19.0))
    fiber_h_mm = np.where(mask_up, 0.022 * g_fine * ridge_fine + 0.048 * g_meso * ridge_meso, 0.0)
    fiber_nrm = bse.height_mm_to_opengl_normal(fiber_h_mm, np.maximum(px_per_mm, 0.35), valid_mask=mask_up, slope_scale=1.0)

    return aniso_u8, fiber_nrm, mask_up


def synthesize_strand_card_atlas(
    base_rgb_lin: np.ndarray,
    res: int = 512,
    n_clumps: int = 4,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Synthesize coverage-calibrated RGBA strand-clump atlas + ORM + 90-deg anisotropy map.

    V=0 is root (bottom in OpenGL, top=0 in glTF -> root placed at V=0, tip at V=1),
    with EDT RGB color-bleeding into transparent gutters so mipmaps never fringe black.
    """
    h = w = int(res)
    yy, xx = np.indices((h, w))
    u = (xx.astype(np.float64) + 0.5) / float(w)
    v = (yy.astype(np.float64) + 0.5) / float(h)  # v=0 root -> v=1 tip

    clump_w = 1.0 / float(n_clumps)
    clump_id = np.minimum((u / clump_w).astype(np.int64), n_clumps - 1)
    u_local = (u - clump_id.astype(np.float64) * clump_w) / clump_w  # [0, 1] across clump

    alpha = np.zeros((h, w), dtype=np.float64)
    strand_h = np.zeros((h, w), dtype=np.float64)
    rng = np.random.default_rng(202704)
    for ci in range(n_clumps):
        cmask = clump_id == ci
        n_strands = 22 + ci * 4
        for si in range(n_strands):
            u_center = 0.14 + 0.72 * ((si + 0.5) / float(n_strands)) + rng.uniform(-0.018, 0.018)
            sway_amp = rng.uniform(0.015, 0.045)
            sway_freq = rng.uniform(1.1, 2.4)
            sway_phase = rng.uniform(0.0, 2.0 * math.pi)
            tip_len = rng.uniform(0.76, 0.98)
            # Taper clump inward toward tip
            u_curve = 0.5 + (u_center - 0.5) * (1.0 - 0.52 * (v ** 1.25)) + sway_amp * np.sin(sway_freq * math.pi * v + sway_phase) * v
            half_w = rng.uniform(0.024, 0.042) * np.clip(1.0 - (v / tip_len) ** 1.65, 0.0, 1.0)
            dist = np.abs(u_local - u_curve)
            s_prof = np.where((v <= tip_len) & (half_w > 1e-4), np.clip(1.0 - (dist / np.maximum(half_w, 1e-4)) ** 2, 0.0, 1.0), 0.0)
            alpha = np.where(cmask, np.maximum(alpha, s_prof), alpha)
            strand_h = np.where(cmask, np.maximum(strand_h, s_prof), strand_h)

    # Root-to-tip shading ramp in linear RGB (darker occluded root -> warm tip sheen)
    c_lin = np.clip(np.asarray(base_rgb_lin, dtype=np.float64).reshape(1, 1, 3), 0.015, 0.85)
    root_ramp = (0.38 + 0.74 * (v ** 0.65))[..., None]
    strand_var = (0.90 + 0.20 * strand_h)[..., None]
    rgb_lin = np.clip(c_lin * root_ramp * strand_var, 0.0, 1.0)
    rgb_srgb_u8 = np.clip(np.round(isf.linear_to_srgb(rgb_lin) * 255.0), 0, 255).astype(np.uint8)

    # EDT nearest-neighbor RGB gutter dilation into transparent texels
    opaque_mask = alpha >= 0.20
    if np.any(opaque_mask) and not np.all(opaque_mask):
        _, nearest_idx = distance_transform_edt(~opaque_mask, return_indices=True)
        rgb_dilated = rgb_srgb_u8[nearest_idx[0], nearest_idx[1]]
    else:
        rgb_dilated = rgb_srgb_u8

    alpha_u8 = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    rgba_u8 = np.dstack([rgb_dilated, alpha_u8])

    # ORM: R = root-to-tip AO, G = anisotropic hair roughness ~0.36, B = 0.0
    ao_u8 = np.clip(np.round((0.24 + 0.76 * (v ** 0.70)) * 255.0), 0, 255).astype(np.uint8)
    rough_u8 = np.clip(np.round((0.38 - 0.06 * strand_h) * 255.0), 64, 140).astype(np.uint8)
    orm_u8 = np.dstack([ao_u8, rough_u8, np.zeros((h, w), dtype=np.uint8)])

    # Card U runs across width (+T), V runs root->tip (+B_gltf -> -Y_opengl).
    # Strand fiber runs along V (f_x = 0, f_y = 1) -> 90-deg rotated d_aniso = (-1, 0) or (+1, 0) across width!
    # Both (+1, 0) and (-1, 0) span the identical 180-deg symmetric GGX tangent axis (+T across card width).
    aniso_card_u8 = np.dstack(
        [
            np.full((h, w), 255, dtype=np.uint8),  # d_x = +1.0 (across card width, perpendicular to strand!)
            np.full((h, w), 128, dtype=np.uint8),  # d_y =  0.0
            np.full((h, w), 230, dtype=np.uint8),  # B   =  0.90
        ]
    )
    return rgba_u8, orm_u8, aniso_card_u8


def _blend_sparse_skin_weights_barycentric(
    joints_arr: np.ndarray,
    weights_f64: np.ndarray,
    tri_corners: np.ndarray,
    bary_uvw: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact sparse-joint barycentric blending across 3 emitter corners -> top-4 normalized float32 weights."""
    n_cards = len(tri_corners)
    out_j = np.zeros((n_cards, 4), dtype=np.uint16)
    out_w = np.zeros((n_cards, 4), dtype=np.float32)

    for ci in range(n_cards):
        a, b, c = int(tri_corners[ci, 0]), int(tri_corners[ci, 1]), int(tri_corners[ci, 2])
        u, v, w = float(bary_uvw[ci, 0]), float(bary_uvw[ci, 1]), float(bary_uvw[ci, 2])
        acc: dict[int, float] = {}
        for corner, bw in ((a, u), (b, v), (c, w)):
            for slot in range(4):
                wt = float(weights_f64[corner, slot]) * bw
                if wt > 1e-8:
                    jid = int(joints_arr[corner, slot])
                    acc[jid] = acc.get(jid, 0.0) + wt
        if not acc:
            out_j[ci, 0] = int(joints_arr[a, 0])
            out_w[ci, 0] = 1.0
            continue
        top4 = sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        tot = sum(val for _, val in top4)
        if tot <= 1e-9:
            out_j[ci, 0] = int(top4[0][0])
            out_w[ci, 0] = 1.0
        else:
            for si, (jid, val) in enumerate(top4):
                out_j[ci, si] = jid
                out_w[ci, si] = np.float32(val / tot)
            # Enforce exact float32 partition of unity on dominant slot
            rem = np.float32(1.0) - np.sum(out_w[ci], dtype=np.float32)
            out_w[ci, 0] = np.float32(out_w[ci, 0] + rem)
    return out_j, out_w


def rotate_vectors_minimal_geodesic(
    vec: np.ndarray,
    n_src: np.ndarray,
    n_dst: np.ndarray,
) -> np.ndarray:
    """Apply full 3D minimal geodesic rotation R(n_src -> n_dst) in SO(3) to arbitrary 3D vectors `vec`."""
    v = np.asarray(vec, dtype=np.float64)
    ns = np.asarray(n_src, dtype=np.float64)
    nd = np.asarray(n_dst, dtype=np.float64)
    c = np.sum(ns * nd, axis=-1, keepdims=True)
    k = np.cross(ns, nd)
    k_cross_v = np.cross(k, v)
    k_dot_v = np.sum(k * v, axis=-1, keepdims=True)
    denom = np.maximum(1.0 + c, 1e-8)
    out = v + k_cross_v + ((k_dot_v / denom) * k - (1.0 - c) * v)
    # Wait: exact Rodrigues for k = ns x nd (||k||^2 = 1 - c^2):
    # R v = v + k x v + (k x (k x v)) / (1 + c) = c * v + (k x v) + ((k . v) / (1 + c)) * k
    out = c * v + k_cross_v + (k_dot_v / denom) * k
    anti = (c[..., 0] <= -0.999999)
    if np.any(anti):
        ns_a = ns[anti]
        ref_ax = np.where(np.abs(ns_a[:, 0:1]) < 0.8, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
        ortho = np.cross(ns_a, ref_ax)
        ortho /= np.maximum(np.linalg.norm(ortho, axis=-1, keepdims=True), 1e-12)
        va = v[anti]
        out[anti] = 2.0 * np.sum(ortho * va, axis=-1, keepdims=True) * ortho - va
    return out


def audit_card_morph_deformation(
    em_pos: np.ndarray,
    em_tris: np.ndarray,
    em_target_deltas: list[np.ndarray],
    card_pos: np.ndarray,
    card_tris: np.ndarray,
    card_target_deltas: list[np.ndarray],
    sel_corners: np.ndarray,
    bary_uvw: np.ndarray,
    active_indices: list[int],
) -> dict[str, Any]:
    """Audit full 8-vertex card behavior (root drift, tip travel, rotation tracking, edge stretch, and skin penetration) under combined morphs."""
    ep0 = np.asarray(em_pos, dtype=np.float64)
    ef = np.asarray(em_tris, dtype=np.int64)
    cp0 = np.asarray(card_pos, dtype=np.float64)
    cf = np.asarray(card_tris, dtype=np.int64)
    n_cards = len(sel_corners)
    if n_cards == 0 or not active_indices:
        return {
            "max_root_drift_mm": 0.0,
            "max_tip_displacement_mm": 0.0,
            "p95_tip_displacement_mm": 0.0,
            "max_card_rotation_deg": 0.0,
            "max_normal_tracking_residual_deg": 0.0,
            "min_morph_edge_stretch": 1.0,
            "max_morph_edge_stretch": 1.0,
            "skin_penetrating_tips_count": 0,
            "min_tip_signed_skin_clearance_mm": 0.0,
        }

    ep_def = ep0.copy()
    cp_def = cp0.copy()
    for ti in active_indices:
        ep_def += np.asarray(em_target_deltas[ti], dtype=np.float64)
        cp_def += np.asarray(card_target_deltas[ti], dtype=np.float64)

    # Rest vs deformed emitter triangle normals and barycentric anchors
    def _tri_unit_normals(pts: np.ndarray, corners: np.ndarray) -> np.ndarray:
        a0, b0, c0 = pts[corners[:, 0]], pts[corners[:, 1]], pts[corners[:, 2]]
        fn = np.cross(b0 - a0, c0 - a0)
        ln = np.linalg.norm(fn, axis=1, keepdims=True)
        deg = ln[:, 0] < 1e-12
        fn[~deg] /= ln[~deg]
        fn[deg] = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        return fn

    n_em_rest = _tri_unit_normals(ep0, sel_corners)
    n_em_def = _tri_unit_normals(ep_def, sel_corners)
    em_rot_cos = np.clip(np.sum(n_em_rest * n_em_def, axis=1), -1.0, 1.0)
    em_rot_deg = np.degrees(np.arccos(em_rot_cos))

    anchor_rest = (
        bary_uvw[:, 0:1] * ep0[sel_corners[:, 0]]
        + bary_uvw[:, 1:2] * ep0[sel_corners[:, 1]]
        + bary_uvw[:, 2:3] * ep0[sel_corners[:, 2]]
    )
    anchor_def = (
        bary_uvw[:, 0:1] * ep_def[sel_corners[:, 0]]
        + bary_uvw[:, 1:2] * ep_def[sel_corners[:, 1]]
        + bary_uvw[:, 2:3] * ep_def[sel_corners[:, 2]]
    )

    root_mid_rest = 0.5 * (cp0[0::8] + cp0[1::8])
    root_mid_def = 0.5 * (cp_def[0::8] + cp_def[1::8])
    expected_root_mid = anchor_def + rotate_vectors_minimal_geodesic(root_mid_rest - anchor_rest, n_em_rest, n_em_def)
    root_drift_mm = float(np.max(np.linalg.norm(root_mid_def - expected_root_mid, axis=1))) * 1e3

    tip_mid_rest = 0.5 * (cp0[6::8] + cp0[7::8])
    tip_mid_def = 0.5 * (cp_def[6::8] + cp_def[7::8])
    tip_disp_mm = np.linalg.norm(tip_mid_def - tip_mid_rest, axis=1) * 1e3

    axis_rest = tip_mid_rest - root_mid_rest
    axis_rest /= np.maximum(np.linalg.norm(axis_rest, axis=1, keepdims=True), 1e-12)
    axis_def = tip_mid_def - root_mid_def
    axis_def /= np.maximum(np.linalg.norm(axis_def, axis=1, keepdims=True), 1e-12)
    axis_expected = rotate_vectors_minimal_geodesic(axis_rest, n_em_rest, n_em_def)
    axis_expected /= np.maximum(np.linalg.norm(axis_expected, axis=1, keepdims=True), 1e-12)
    track_res_deg = np.degrees(np.arccos(np.clip(np.sum(axis_def * axis_expected, axis=1), -1.0, 1.0)))

    edges = np.vstack([cf[:, [0, 1]], cf[:, [1, 2]], cf[:, [2, 0]]])
    l_rest = np.linalg.norm(cp0[edges[:, 1]] - cp0[edges[:, 0]], axis=1)
    l_def = np.linalg.norm(cp_def[edges[:, 1]] - cp_def[edges[:, 0]], axis=1)
    valid_e = l_rest > 1e-7
    ratios = l_def[valid_e] / l_rest[valid_e] if np.any(valid_e) else np.array([1.0])

    # Check deformed card tip signed outward clearance against deformed emitter surface
    def_v_nrm, _, _, _, _ = compute_welded_normals_and_graph(ep_def, ef)
    em_tree = cKDTree(ep_def)
    _, near_vi = em_tree.query(tip_mid_def, k=1)
    signed_clear_mm = np.sum((tip_mid_def - ep_def[near_vi]) * def_v_nrm[near_vi], axis=1) * 1e3
    penetrating_cnt = int(np.sum(signed_clear_mm < -0.5))

    return {
        "max_root_drift_mm": round(root_drift_mm, 6),
        "max_tip_displacement_mm": round(float(np.max(tip_disp_mm)), 4),
        "p95_tip_displacement_mm": round(float(np.percentile(tip_disp_mm, 95)), 4),
        "max_card_rotation_deg": round(float(np.max(em_rot_deg)), 4),
        "max_normal_tracking_residual_deg": round(float(np.max(track_res_deg)), 4),
        "min_morph_edge_stretch": round(float(np.min(ratios)), 6),
        "max_morph_edge_stretch": round(float(np.max(ratios)), 6),
        "skin_penetrating_tips_count": penetrating_cnt,
        "min_tip_signed_skin_clearance_mm": round(float(np.min(signed_clear_mm)), 4),
    }


def audit_card_45deg_joint_bend_stretch(
    card_pos: np.ndarray,
    card_tris: np.ndarray,
    card_joints: np.ndarray,
    card_weights: np.ndarray,
) -> float:
    """Audit max triangle edge stretch on generated cards under a synthetic 45-degree hinge joint bend."""
    if len(card_tris) == 0 or len(card_joints) == 0:
        return 1.0
    p = np.asarray(card_pos, dtype=np.float64)
    f = np.asarray(card_tris, dtype=np.int64)
    j = np.asarray(card_joints, dtype=np.int64)
    w = np.asarray(card_weights, dtype=np.float64)

    max_jid = int(np.max(j)) + 1
    # Pick the most populated joint and rotate it by 45 degrees about X around mesh centroid
    counts = np.bincount(j[:, 0], minlength=max_jid)
    active_j = int(np.argmax(counts))
    pivot = np.mean(p, axis=0)
    ang = math.radians(45.0)
    ca, sa = math.cos(ang), math.sin(ang)
    rot_x = np.array([[1.0, 0.0, 0.0], [0.0, ca, -sa], [0.0, sa, ca]], dtype=np.float64)

    mats = np.repeat(np.eye(4, dtype=np.float64)[None, :, :], max_jid, axis=0)
    m_act = np.eye(4, dtype=np.float64)
    m_act[:3, :3] = rot_x
    m_act[:3, 3] = pivot - rot_x @ pivot
    mats[active_j] = m_act

    p_h = np.hstack([p, np.ones((len(p), 1), dtype=np.float64)])
    p_def = np.zeros((len(p), 3), dtype=np.float64)
    for slot in range(4):
        ms = mats[j[:, slot]]
        ws = w[:, slot : slot + 1]
        transformed = np.einsum("nij,nj->ni", ms[:, :3, :], p_h)
        p_def += ws * transformed

    edges = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    rest_len = np.linalg.norm(p[edges[:, 1]] - p[edges[:, 0]], axis=1)
    def_len = np.linalg.norm(p_def[edges[:, 1]] - p_def[edges[:, 0]], axis=1)
    valid = rest_len > 1e-7
    if not np.any(valid):
        return 1.0
    ratios = def_len[valid] / rest_len[valid]
    return float(np.max(ratios))


def compile_glb_fur_groom(
    in_glb: Path,
    out_glb: Path | None,
    *,
    preset: str = "auto",
    target_cards: int = 720,
    card_length_mm: float | None = None,
    anisotropy_strength: float = 0.82,
    sheen_strength: float = 0.36,
    clamp_nyquist: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Compile Connection-Laplacian anisotropic fur/hair comb maps and 400-1,300 silhouette breakup cards."""
    if preset not in GROOM_PRESETS:
        _andon(f"unsupported --preset {preset!r}; expected one of {GROOM_PRESETS}")
    if target_cards < 400 or target_cards > 1300:
        _andon(f"--target-cards must lie in [400, 1300] (2,400-7,800 tris at 6 tris/card), got {target_cards}")
    if not (0.0 <= anisotropy_strength <= 1.0):
        _andon(f"--anisotropy-strength must lie in [0, 1], got {anisotropy_strength}")

    in_p = Path(in_glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")

    doc, bin_bytes = gc.read_glb_raw(in_p)
    orig_bin = bytes(bin_bytes)
    bin_buf = bytearray(orig_bin)
    meshes = doc.get("meshes") or []
    materials = doc.setdefault("materials", [])
    nodes = doc.setdefault("nodes", [])
    textures = doc.get("textures") or []

    def _acc_sha256(acc_idx: int) -> str:
        arr = cp.read_accessor(doc, bytes(bin_buf), int(acc_idx))
        h = hashlib.sha256()
        h.update(np.ascontiguousarray(arr).tobytes())
        return h.hexdigest()

    # Snapshot all existing geometry, skinning, cloth, and morph target accessors for cryptographic survival check
    pre_hashes: dict[str, tuple[int, str]] = {}
    for mi, m_obj in enumerate(meshes):
        for pi, pr in enumerate(m_obj.get("primitives") or []):
            at = pr.get("attributes") or {}
            for ak in ("POSITION", "JOINTS_0", "WEIGHTS_0", "_CLOTH_PIN", "_WIND_WEIGHT"):
                if ak in at:
                    ai = int(at[ak])
                    pre_hashes[f"mesh{mi}_prim{pi}_{ak}"] = (ai, _acc_sha256(ai))
            for ti, tgt in enumerate(pr.get("targets") or []):
                if "POSITION" in tgt:
                    ai = int(tgt["POSITION"])
                    pre_hashes[f"mesh{mi}_prim{pi}_tgt{ti}_POSITION"] = (ai, _acc_sha256(ai))

    # Collect keep-out 3D centers (cornea, sclera, teeth, gums, mouth cavity) so cards never root near eyes/mouth
    keepout_pts_list: list[np.ndarray] = []
    for mi, m_obj in enumerate(meshes):
        m_low = str(m_obj.get("name") or "").lower()
        for pr in m_obj.get("primitives") or []:
            at = pr.get("attributes") or {}
            if "POSITION" not in at:
                continue
            mat_i = pr.get("material")
            mat_low = str(materials[int(mat_i)].get("name") or "").lower() if (mat_i is not None and 0 <= int(mat_i) < len(materials)) else ""
            pv = cp.read_accessor(doc, orig_bin, int(at["POSITION"])).astype(np.float64)
            if any(tok in (m_low + " " + mat_low) for tok in ("cornea", "sclera", "eyeball", "lacrimal", "mouth", "teeth", "gums", "tongue")):
                keepout_pts_list.append(pv)
            elif "_MATERIAL_DOMAIN" in at:
                dom = cp.read_accessor(doc, orig_bin, int(at["_MATERIAL_DOMAIN"])).reshape(-1).astype(np.int64)
                km = np.isin(dom, list(KEEPOUT_DOMAIN_IDS))
                if np.any(km):
                    keepout_pts_list.append(pv[km])

    keepout_tree = cKDTree(np.vstack(keepout_pts_list)) if keepout_pts_list else None

    # Map mesh_index -> first referencing node_index for skin/transform inheritance
    node_for_mesh: dict[int, int] = {}
    parent_of: dict[int, int] = {}
    for ni, nd in enumerate(nodes):
        if "mesh" in nd and int(nd["mesh"]) not in node_for_mesh:
            node_for_mesh[int(nd["mesh"])] = ni
        for ch in nd.get("children") or []:
            parent_of[int(ch)] = ni

    # Identify hair_fur emitter primitives across the asset
    emitter_records: list[dict[str, Any]] = []
    for mi, m_obj in enumerate(meshes):
        m_name = str(m_obj.get("name") or f"mesh_{mi}")
        m_low = m_name.lower()
        if any(tok in m_low for tok in ("cornea", "sclera", "eyeball", "lacrimal", "eyeocclusion", "eye_occlusion", "eyelashes", "teeth", "gums", "mouth", "collar")):
            continue
        for pi, pr in enumerate(m_obj.get("primitives") or []):
            at = pr.get("attributes") or {}
            if "POSITION" not in at or "NORMAL" not in at or "TEXCOORD_0" not in at:
                continue
            mat_i = pr.get("material")
            if mat_i is None or not (0 <= int(mat_i) < len(materials)):
                continue
            mat = materials[int(mat_i)]
            mat_name = str(mat.get("name") or f"mat_{mat_i}")
            mat_low = mat_name.lower()
            if any(tok in mat_low for tok in ("cornea", "sclera", "lacrimal", "teeth", "gums", "mouth", "face", "backhead")):
                continue

            pv = cp.read_accessor(doc, orig_bin, int(at["POSITION"])).astype(np.float64)
            nv = cp.read_accessor(doc, orig_bin, int(at["NORMAL"])).astype(np.float64)
            uv = cp.read_accessor(doc, orig_bin, int(at["TEXCOORD_0"])).astype(np.float64)
            fv = cp._prim_faces(doc, orig_bin, pr, len(pv))
            if len(fv) == 0:
                continue

            # Determine per-triangle hair_fur domain mask & keep-out purity
            is_named_hair = any(tok in (m_low + " " + mat_low) for tok in ("hair", "fur", "pelt", "mane"))
            if "_MATERIAL_DOMAIN" in at:
                v_dom = cp.read_accessor(doc, orig_bin, int(at["_MATERIAL_DOMAIN"])).reshape(-1).astype(np.int64)
                tri_doms = v_dom[fv]
                has_keepout = np.any(np.isin(tri_doms, list(KEEPOUT_DOMAIN_IDS)), axis=1)
                hair_votes = np.sum(tri_doms == HAIR_FUR_DOMAIN_ID, axis=1)
                tri_is_hair = ((hair_votes >= 2) | (is_named_hair & (hair_votes >= 1))) & (~has_keepout)
            elif is_named_hair:
                tri_is_hair = np.ones((len(fv),), dtype=bool)
            else:
                tri_is_hair = np.zeros((len(fv),), dtype=bool)

            if int(np.sum(tri_is_hair)) < 16:
                continue

            # Sample ORM metallic at triangle UV centroids and hard-exclude metallic >= 0.25
            pbr = mat.get("pbrMetallicRoughness") or {}
            mr_ref = pbr.get("metallicRoughnessTexture")
            mr_im_idx = isf._resolve_tex_image(doc, mr_ref)
            m_fac = float(pbr.get("metallicFactor", 1.0 if mr_im_idx is not None else 0.0))
            tri_uv_c = np.mod(np.mean(uv[fv], axis=1), 1.0)
            if mr_im_idx is not None:
                pil_mr, _ = isf._decode_glb_image(doc, orig_bin, mr_im_idx)
                mr_u8 = np.asarray(pil_mr.convert("RGB"), dtype=np.uint8)
                mh, mw = mr_u8.shape[:2]
                px_x = np.clip(np.round(tri_uv_c[:, 0] * float(mw - 1)).astype(np.int64), 0, mw - 1)
                px_y = np.clip(np.round(tri_uv_c[:, 1] * float(mh - 1)).astype(np.int64), 0, mh - 1)
                tri_metal = (mr_u8[px_y, px_x, 2].astype(np.float64) / 255.0) * m_fac
            else:
                tri_metal = np.full((len(fv),), m_fac, dtype=np.float64)

            non_metal = tri_metal < 0.25
            tri_valid_emit = tri_is_hair & non_metal
            if int(np.sum(tri_valid_emit)) < 16:
                continue

            emitter_records.append(
                {
                    "mesh_index": mi,
                    "mesh_name": m_name,
                    "prim_index": pi,
                    "prim": pr,
                    "material_index": int(mat_i),
                    "material_name": mat_name,
                    "pos": pv,
                    "nrm": nv,
                    "uv": uv,
                    "tris": fv,
                    "tri_is_hair": tri_is_hair,
                    "tri_valid_emit": tri_valid_emit,
                    "tri_metal": tri_metal,
                }
            )

    if not emitter_records:
        _andon(f"no non-metallic hair_fur emitter triangles found in {in_p.name}")

    # Pick dominant hair_fur emitter primitive for card generation, while upgrading anisotropy on all hair-dominant materials
    emitter_records.sort(key=lambda r: int(np.sum(r["tri_valid_emit"])), reverse=True)
    primary = emitter_records[0]

    # Auto-resolve groom preset from asset/mesh topology if preset == "auto"
    eff_preset = preset
    if eff_preset == "auto":
        low_tag = (in_p.name + " " + primary["mesh_name"] + " " + primary["material_name"]).lower()
        if any(k in low_tag for k in ("arachnid", "spider", "setae")):
            eff_preset = "arachnid_setae"
        elif any(k in low_tag for k in ("jackal", "wolf", "quadruped", "pelt")):
            eff_preset = "quadruped_pelt"
        elif "beard" in low_tag:
            eff_preset = "human_beard"
        else:
            eff_preset = "human_hair"

    upgraded_materials_report: list[dict[str, Any]] = []
    comb_field_report: dict[str, Any] = {}
    primary_comb: dict[str, Any] | None = None

    for rec_i, rec in enumerate(emitter_records):
        pv, nv, uv, fv = rec["pos"], rec["nrm"], rec["uv"], rec["tris"]
        pr = rec["prim"]
        at = pr.setdefault("attributes", {})
        mat_idx = rec["material_index"]
        mat = materials[mat_idx]
        mat_name = rec["material_name"]

        # Ensure MikkTSpace-compatible TANGENT (VEC4) exists on emitter primitive
        if "TANGENT" in at:
            tv = cp.read_accessor(doc, bytes(bin_buf), int(at["TANGENT"])).astype(np.float64)
        else:
            tv = bse._compute_orthonormal_tangents(pv, nv, uv, fv).astype(np.float64)
            at["TANGENT"] = mkt.append_accessor_array(doc, bin_buf, tv.astype(np.float32), "VEC4", mkt.COMP_FLOAT, target=34962)

        comb = solve_connection_laplacian_comb_field(pv, fv, preset=eff_preset, iterations=10)
        if rec_i == 0:
            primary_comb = comb
            comb_field_report = {
                "preset_used": eff_preset,
                "mean_pre_projection_norm": round(float(comb["mean_pre_projection_norm"]), 6),
                "max_normal_dot_residual": round(float(comb["max_normal_dot_residual"]), 9),
            }

        pbr = mat.setdefault("pbrMetallicRoughness", {})
        bc_ref = pbr.get("baseColorTexture")
        bc_im_idx = isf._resolve_tex_image(doc, bc_ref)
        sampler_idx = None
        if isinstance(bc_ref, dict) and 0 <= int(bc_ref.get("index", -1)) < len(textures):
            sampler_idx = textures[int(bc_ref["index"])].get("sampler")

        if bc_im_idx is not None:
            pil_bc, _ = isf._decode_glb_image(doc, orig_bin, bc_im_idx)
            tex_w, tex_h = pil_bc.size
            bc_rgb_u8 = np.asarray(pil_bc.convert("RGB"), dtype=np.uint8)
        else:
            tex_w, tex_h = 1024, 1024
            bcf = pbr.get("baseColorFactor") or [0.12, 0.09, 0.07, 1.0]
            bc_rgb_u8 = np.broadcast_to(
                np.clip(np.round(np.asarray(bcf[:3], dtype=np.float64) * 255.0), 0, 255).astype(np.uint8),
                (tex_h, tex_w, 3),
            ).copy()

        aniso_h = min(tex_h, 1024)
        aniso_w = min(tex_w, 1024)
        aniso_u8, fiber_nrm_1k, hair_uv_mask_1k = encode_90deg_anisotropy_and_fiber_normal_uv(
            pv,
            nv,
            tv,
            uv,
            fv,
            comb["comb_tangent"],
            comb["whorl_attenuation"],
            rec["tri_valid_emit"],
            aniso_h,
            aniso_w,
            clamp_nyquist=clamp_nyquist,
        )

        # Only attach base-surface anisotropy/fiber-normal when hair_fur covers >= 5% of primitive triangles
        # or material is a dedicated hair/pelt slot (prevents clobbering existing anisotropy on multi-domain body)
        hair_frac = float(np.mean(rec["tri_valid_emit"]))
        exts = dict(mat.get("extensions") or {})
        if hair_frac >= 0.05 or "KHR_materials_anisotropy" not in exts:
            aniso_tex_idx = _append_png_texture(
                doc, bin_buf, Image.fromarray(aniso_u8, mode="RGB"), f"{mat_name}_fur2027_aniso", sampler_idx
            )
            exts["KHR_materials_anisotropy"] = {
                "anisotropyStrength": round(float(anisotropy_strength), 4),
                "anisotropyRotation": 0.0,
                "anisotropyTexture": {"index": aniso_tex_idx},
            }
            _ensure_extension_used(doc, "KHR_materials_anisotropy")

            # Blend directional Gabor fiber micro-normal into macro normal strictly on hair_fur texels
            nrm_ref = mat.get("normalTexture")
            nrm_im_idx = isf._resolve_tex_image(doc, nrm_ref)
            if nrm_im_idx is not None:
                pil_nrm, _ = isf._decode_glb_image(doc, orig_bin, nrm_im_idx)
                macro_u8 = np.asarray(pil_nrm.resize((tex_w, tex_h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.uint8)
                macro_nrm = bse.decode_normal_u8(macro_u8)
            else:
                macro_nrm = np.dstack(
                    [
                        np.zeros((tex_h, tex_w), dtype=np.float64),
                        np.zeros((tex_h, tex_w), dtype=np.float64),
                        np.ones((tex_h, tex_w), dtype=np.float64),
                    ]
                )

            if (aniso_h, aniso_w) != (tex_h, tex_w):
                fn_u8_1k = bse.encode_normal_u8(fiber_nrm_1k)
                fn_up_u8 = np.asarray(
                    Image.fromarray(fn_u8_1k, mode="RGB").resize((tex_w, tex_h), Image.Resampling.BILINEAR),
                    dtype=np.uint8,
                )
                fiber_nrm = bse.decode_normal_u8(fn_up_u8)
                hair_uv_mask = (
                    np.asarray(
                        Image.fromarray(hair_uv_mask_1k.astype(np.uint8) * 255, mode="L").resize(
                            (tex_w, tex_h), Image.Resampling.NEAREST
                        ),
                        dtype=np.uint8,
                    )
                    > 0
                )
            else:
                fiber_nrm = fiber_nrm_1k
                hair_uv_mask = hair_uv_mask_1k

            composed = bse.compose_rnm_normals(macro_nrm, fiber_nrm)
            final_nrm = np.where(hair_uv_mask[..., None], composed, macro_nrm)
            nrm_tex_idx = _append_png_texture(
                doc, bin_buf, Image.fromarray(bse.encode_normal_u8(final_nrm), mode="RGB"), f"{mat_name}_fur2027_nrm", sampler_idx
            )
            mat["normalTexture"] = {"index": nrm_tex_idx, "scale": 1.0}

            # Attach subtle grazing micro-fiber sheen if material has no existing sheen
            if sheen_strength > 0.0 and "KHR_materials_sheen" not in exts:
                bc_small = np.asarray(Image.fromarray(bc_rgb_u8, mode="RGB").resize((aniso_w, aniso_h), Image.Resampling.BILINEAR), dtype=np.uint8)
                bc_lin_med = np.median(
                    isf.srgb_to_linear(bc_small[hair_uv_mask_1k].astype(np.float64) / 255.0),
                    axis=0,
                ) if np.any(hair_uv_mask_1k) else np.array([0.16, 0.13, 0.10])
                sheen_tint = np.clip((bc_lin_med + 0.08) * float(sheen_strength) * 1.6, 0.04, 0.55)
                if hair_frac >= 0.85:
                    exts["KHR_materials_sheen"] = {
                        "sheenColorFactor": [round(float(x), 4) for x in sheen_tint],
                        "sheenRoughnessFactor": 0.52,
                    }
                else:
                    sh_rgb = np.zeros((aniso_h, aniso_w, 3), dtype=np.uint8)
                    sh_srgb = np.clip(np.round(isf.linear_to_srgb(sheen_tint[None, None, :]) * 255.0), 0, 255).astype(np.uint8)
                    sh_rgb[hair_uv_mask_1k] = sh_srgb[0, 0]
                    sh_rgba = np.dstack([sh_rgb, np.full((aniso_h, aniso_w), 133, dtype=np.uint8)])
                    sh_tex = _append_png_texture(
                        doc, bin_buf, Image.fromarray(sh_rgba, mode="RGBA"), f"{mat_name}_fur2027_sheen", sampler_idx
                    )
                    exts["KHR_materials_sheen"] = {
                        "sheenColorFactor": [1.0, 1.0, 1.0],
                        "sheenColorTexture": {"index": sh_tex},
                        "sheenRoughnessFactor": 1.0,
                        "sheenRoughnessTexture": {"index": sh_tex},
                    }
                _ensure_extension_used(doc, "KHR_materials_sheen")

            mat["extensions"] = exts
            upgraded_materials_report.append(
                {
                    "material_index": mat_idx,
                    "material_name": mat_name,
                    "hair_triangle_fraction": round(hair_frac, 5),
                    "anisotropy_resolution": [int(aniso_w), int(aniso_h)],
                }
            )

    # Synthesize 400-1,300 curved 3-segment breakup cards (exact 6 tris / 8 verts per card) from primary emitter
    pv = primary["pos"]
    fv = primary["tris"]
    uv = primary["uv"]
    valid_mask = primary["tri_valid_emit"].copy()
    tri_centers = np.mean(pv[fv], axis=1)

    # Enforce >= 8 mm keep-out distance around eyes, cornea, sclera, and oral stomion
    if keepout_tree is not None:
        dists, _ = keepout_tree.query(tri_centers, k=1)
        near_keepout = dists < 0.008
        if int(np.sum(valid_mask & (~near_keepout))) >= 16:
            valid_mask &= ~near_keepout

    # On quadruped_pelt, exclude distal paws/claws (y_rel < 0.28), ear tips (y_rel > 0.86), and extreme snout tip
    if eff_preset == "quadruped_pelt":
        y_lo = float(np.min(pv[:, 1]))
        y_hi = max(float(np.max(pv[:, 1]) - y_lo), 1e-4)
        tri_y_rel = (tri_centers[:, 1] - y_lo) / y_hi
        span_x = float(np.max(pv[:, 0]) - np.min(pv[:, 0]))
        span_z = float(np.max(pv[:, 2]) - np.min(pv[:, 2]))
        long_ax = 2 if span_z >= span_x else 0
        ax_lo = float(np.min(pv[:, long_ax]))
        ax_hi = max(float(np.max(pv[:, long_ax]) - ax_lo), 1e-4)
        tri_ax_rel = (tri_centers[:, long_ax] - ax_lo) / ax_hi
        pelt_band = (tri_y_rel >= 0.28) & (tri_y_rel <= 0.86) & (tri_ax_rel >= 0.08) & (tri_ax_rel <= 0.88)
        if int(np.sum(valid_mask & pelt_band)) >= 64:
            valid_mask &= pelt_band

    cand_tris = np.flatnonzero(valid_mask)
    if len(cand_tris) == 0:
        _andon("all candidate hair_fur emitter triangles fell inside ocular/oral keep-out zones")

    p_comb = primary_comb if primary_comb is not None else solve_connection_laplacian_comb_field(pv, fv, preset=eff_preset)
    w_nrm = p_comb["welded_normals"]
    c_vec = p_comb["comb_tangent"]

    # Score candidate triangles by crest curvature (vertex-normal divergence across triangle corners) + upper-silhouette height
    p0, p1, p2 = pv[fv[cand_tris, 0]], pv[fv[cand_tris, 1]], pv[fv[cand_tris, 2]]
    tri_areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    n0, n1, n2 = w_nrm[fv[cand_tris, 0]], w_nrm[fv[cand_tris, 1]], w_nrm[fv[cand_tris, 2]]
    crest_div = (1.0 - np.sum(n0 * n1, axis=1)) + (1.0 - np.sum(n1 * n2, axis=1)) + (1.0 - np.sum(n2 * n0, axis=1))
    y_span = max(float(np.max(pv[:, 1]) - np.min(pv[:, 1])), 1e-4)
    y_norm = (tri_centers[cand_tris, 1] - float(np.min(pv[:, 1]))) / y_span
    scores = (crest_div + 0.25 * y_norm + 0.05) * np.sqrt(np.maximum(tri_areas, 1e-10))

    # Deterministic stratified spatial selection of exact target_cards in [400, 1300]
    n_cards = int(target_cards)
    order = np.argsort(-scores)
    pool_idx = cand_tris[order[: min(len(order), max(n_cards * 8, 2400))]]
    pool_pts = tri_centers[pool_idx]

    selected_tri_indices = np.empty((n_cards,), dtype=np.int64)
    selected_bary = np.empty((n_cards, 3), dtype=np.float64)

    if len(pool_idx) >= n_cards:
        # Farthest-point / greedy Poisson-like spatial spread across high-crest pool
        chosen_local = np.empty((n_cards,), dtype=np.int64)
        chosen_local[0] = 0
        min_d2 = np.sum((pool_pts - pool_pts[0]) ** 2, axis=1)
        min_d2[0] = -1.0
        score_w = scores[order[: len(pool_idx)]]
        score_w = score_w / max(float(np.max(score_w)), 1e-12)
        for k_i in range(1, n_cards):
            pick = int(np.argmax(min_d2 * (0.35 + 0.65 * score_w)))
            chosen_local[k_i] = pick
            d2_new = np.sum((pool_pts - pool_pts[pick]) ** 2, axis=1)
            min_d2 = np.minimum(min_d2, d2_new)
            min_d2[pick] = -1.0
        selected_tri_indices[:] = pool_idx[chosen_local]
        selected_bary[:] = np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0], dtype=np.float64)
    else:
        # Multiple deterministic interior barycentric anchors per triangle when emitter has < n_cards triangles
        rng_b = np.random.default_rng(782027)
        for ci in range(n_cards):
            selected_tri_indices[ci] = pool_idx[ci % len(pool_idx)]
            r1, r2 = float(rng_b.uniform(0.18, 0.82)), float(rng_b.uniform(0.18, 0.82))
            sr = math.sqrt(r1)
            selected_bary[ci] = [1.0 - sr, sr * (1.0 - r2), sr * r2]

    # Card metric dimensions scaled safely to asset bounding diagonal
    asset_diag = float(np.linalg.norm(np.max(pv, axis=0) - np.min(pv, axis=0)))
    if card_length_mm is not None:
        len_m = float(card_length_mm) * 1e-3
    elif eff_preset == "arachnid_setae":
        len_m = float(np.clip(0.014 * asset_diag, 0.006, 0.020))
    elif eff_preset == "quadruped_pelt":
        len_m = float(np.clip(0.015 * asset_diag, 0.008, 0.020))
    else:
        len_m = float(np.clip(0.060 * asset_diag, 0.012, 0.032))
    half_width_m = (0.18 if eff_preset in ("quadruped_pelt", "arachnid_setae") else 0.26) * len_m

    sel_corners = fv[selected_tri_indices]  # (N, 3)
    bw = selected_bary  # (N, 3)

    # Double-check zero metallic >= 0.25 roots
    if np.any(primary["tri_metal"][selected_tri_indices] >= 0.25):
        _andon("card emitter selected a metallic >= 0.25 triangle")

    roots = (
        bw[:, 0:1] * pv[sel_corners[:, 0]]
        + bw[:, 1:2] * pv[sel_corners[:, 1]]
        + bw[:, 2:3] * pv[sel_corners[:, 2]]
    )
    root_nrm = (
        bw[:, 0:1] * w_nrm[sel_corners[:, 0]]
        + bw[:, 1:2] * w_nrm[sel_corners[:, 1]]
        + bw[:, 2:3] * w_nrm[sel_corners[:, 2]]
    )
    root_nrm /= np.maximum(np.linalg.norm(root_nrm, axis=1, keepdims=True), 1e-12)

    root_comb = (
        bw[:, 0:1] * c_vec[sel_corners[:, 0]]
        + bw[:, 1:2] * c_vec[sel_corners[:, 1]]
        + bw[:, 2:3] * c_vec[sel_corners[:, 2]]
    )
    root_comb = root_comb - np.sum(root_comb * root_nrm, axis=1, keepdims=True) * root_nrm
    rc_len = np.linalg.norm(root_comb, axis=1, keepdims=True)
    deg_rc = rc_len[:, 0] < 1e-6
    if np.any(deg_rc):
        ax_fb = np.where(np.abs(root_nrm[deg_rc, 0:1]) < 0.8, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 0.0, 1.0]]))
        fb_c = np.cross(root_nrm[deg_rc], ax_fb)
        fb_c /= np.maximum(np.linalg.norm(fb_c, axis=1, keepdims=True), 1e-12)
        root_comb[deg_rc] = fb_c
        rc_len[deg_rc] = 1.0
    root_comb /= np.maximum(rc_len, 1e-12)

    # Lateral width vector across card: side = normalize(N x comb)
    side_vec = np.cross(root_nrm, root_comb)
    side_vec /= np.maximum(np.linalg.norm(side_vec, axis=1, keepdims=True), 1e-12)

    # Lift angle: low-lying 11 deg along pelt/setae, 20 deg on scalp hair
    lift_deg = 11.0 if eff_preset in ("quadruped_pelt", "arachnid_setae") else 20.0
    sin_lift, cos_lift = math.sin(math.radians(lift_deg)), math.cos(math.radians(lift_deg))
    grow_dir = cos_lift * root_comb + sin_lift * root_nrm
    grow_dir /= np.maximum(np.linalg.norm(grow_dir, axis=1, keepdims=True), 1e-12)
    grav_vec = np.array([[0.0, -0.26 * len_m, 0.0]], dtype=np.float64)

    # 3-segment curved tapered ribbon: 4 rows x 2 lateral verts = 8 verts, 6 non-degenerate tris per card
    s_steps = (0.0, 0.35, 0.70, 1.0)
    w_taper = (1.0, 0.86, 0.56, 0.20)
    n_verts_total = n_cards * 8
    n_tris_total = n_cards * 6

    card_pos = np.empty((n_verts_total, 3), dtype=np.float32)
    card_nrm = np.empty((n_verts_total, 3), dtype=np.float32)
    card_tan = np.empty((n_verts_total, 4), dtype=np.float32)
    card_uv = np.empty((n_verts_total, 2), dtype=np.float32)
    card_tris = np.empty((n_tris_total, 3), dtype=np.uint32)

    n_clumps = 4
    clump_ids = np.arange(n_cards, dtype=np.int64) % n_clumps
    u0_arr = clump_ids.astype(np.float64) / float(n_clumps) + 0.015
    u1_arr = (clump_ids.astype(np.float64) + 1.0) / float(n_clumps) - 0.015

    # Normal transfer blend: 0.70 emitter welded normal + 0.30 card geometric face normal
    card_face_n = np.cross(grow_dir, side_vec)
    card_face_n = np.where(np.sum(card_face_n * root_nrm, axis=1, keepdims=True) < 0.0, -card_face_n, card_face_n)
    card_face_n /= np.maximum(np.linalg.norm(card_face_n, axis=1, keepdims=True), 1e-12)
    blended_n = 0.70 * root_nrm + 0.30 * card_face_n
    blended_n /= np.maximum(np.linalg.norm(blended_n, axis=1, keepdims=True), 1e-12)

    # Orthonormalize card +U tangent (side_vec) against blended_n for Gate S2 (|n . t| <= 1e-6)
    t_card = side_vec - np.sum(side_vec * blended_n, axis=1, keepdims=True) * blended_n
    t_card /= np.maximum(np.linalg.norm(t_card, axis=1, keepdims=True), 1e-12)

    for r_i, (s_val, wt_val) in enumerate(zip(s_steps, w_taper, strict=True)):
        spine = (
            roots
            + (s_val * len_m) * grow_dir
            + ((s_val * s_val) * 0.18 * len_m) * root_comb
            + (s_val * s_val) * grav_vec
            - (0.0004 if r_i == 0 else 0.0) * root_nrm  # tuck root 0.4 mm into pelt core
        )
        hw = half_width_m * wt_val
        left_p = spine - hw * side_vec
        right_p = spine + hw * side_vec

        idx_l = np.arange(n_cards) * 8 + (r_i * 2)
        idx_r = idx_l + 1
        card_pos[idx_l] = left_p.astype(np.float32)
        card_pos[idx_r] = right_p.astype(np.float32)
        card_nrm[idx_l] = blended_n.astype(np.float32)
        card_nrm[idx_r] = blended_n.astype(np.float32)
        card_tan[idx_l, :3] = t_card.astype(np.float32)
        card_tan[idx_l, 3] = 1.0
        card_tan[idx_r, :3] = t_card.astype(np.float32)
        card_tan[idx_r, 3] = 1.0
        card_uv[idx_l, 0] = u0_arr.astype(np.float32)
        card_uv[idx_l, 1] = np.float32(s_val)
        card_uv[idx_r, 0] = u1_arr.astype(np.float32)
        card_uv[idx_r, 1] = np.float32(s_val)

    base_v = (np.arange(n_cards, dtype=np.uint32) * 8)[:, None]
    seg_offsets = np.array(
        [
            [0, 1, 3],
            [0, 3, 2],
            [2, 3, 5],
            [2, 5, 4],
            [4, 5, 7],
            [4, 7, 6],
        ],
        dtype=np.uint32,
    )
    for s_k in range(6):
        card_tris[np.arange(n_cards) * 6 + s_k] = base_v[:, 0:1] + seg_offsets[s_k][None, :]

    # Sample base color of primary emitter to match character hair/pelt palette
    p_mat = materials[primary["material_index"]]
    p_pbr = p_mat.get("pbrMetallicRoughness") or {}
    p_bc_im = isf._resolve_tex_image(doc, p_pbr.get("baseColorTexture"))
    if p_bc_im is not None:
        pil_pbc, _ = isf._decode_glb_image(doc, orig_bin, p_bc_im)
        pbc_u8 = np.asarray(pil_pbc.convert("RGB"), dtype=np.uint8)
        mh, mw = pbc_u8.shape[:2]
        sel_uv = np.mod(
            bw[:, 0:1] * uv[sel_corners[:, 0]]
            + bw[:, 1:2] * uv[sel_corners[:, 1]]
            + bw[:, 2:3] * uv[sel_corners[:, 2]],
            1.0,
        )
        sx = np.clip(np.round(sel_uv[:, 0] * float(mw - 1)).astype(np.int64), 0, mw - 1)
        sy = np.clip(np.round(sel_uv[:, 1] * float(mh - 1)).astype(np.int64), 0, mh - 1)
        sampled_lin = isf.srgb_to_linear(pbc_u8[sy, sx].astype(np.float64) / 255.0)
        base_hair_lin = np.median(sampled_lin, axis=0)
    else:
        bcf = p_pbr.get("baseColorFactor") or [0.12, 0.09, 0.07, 1.0]
        base_hair_lin = np.asarray(bcf[:3], dtype=np.float64)

    card_rgba_u8, card_orm_u8, card_aniso_u8 = synthesize_strand_card_atlas(base_hair_lin, res=512, n_clumps=n_clumps)
    card_bc_tex = _append_png_texture(doc, bin_buf, Image.fromarray(card_rgba_u8, mode="RGBA"), "GroomBreakupCards_bc")
    card_orm_tex = _append_png_texture(doc, bin_buf, Image.fromarray(card_orm_u8, mode="RGB"), "GroomBreakupCards_orm")
    card_aniso_tex = _append_png_texture(doc, bin_buf, Image.fromarray(card_aniso_u8, mode="RGB"), "GroomBreakupCards_aniso")

    sheen_c = np.clip((base_hair_lin + 0.06) * float(max(sheen_strength, 0.25)) * 1.5, 0.04, 0.50)
    keratin_dt_c = np.clip(base_hair_lin * 1.45 + 0.04, 0.05, 0.75)
    card_mat_idx = len(materials)
    materials.append(
        {
            "name": "M_GroomBreakupCards",
            "alphaMode": "MASK",
            "alphaCutoff": 0.38,
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": card_bc_tex},
                "metallicFactor": 0.0,
                "roughnessFactor": 1.0,
                "metallicRoughnessTexture": {"index": card_orm_tex},
            },
            "occlusionTexture": {"index": card_orm_tex, "strength": 1.0},
            "extensions": {
                "KHR_materials_anisotropy": {
                    "anisotropyStrength": round(float(anisotropy_strength), 4),
                    "anisotropyRotation": 0.0,
                    "anisotropyTexture": {"index": card_aniso_tex},
                },
                "KHR_materials_sheen": {
                    "sheenColorFactor": [round(float(x), 4) for x in sheen_c],
                    "sheenRoughnessFactor": 0.48,
                },
                "KHR_materials_diffuse_transmission": {
                    "diffuseTransmissionFactor": 0.28,
                    "diffuseTransmissionColorFactor": [round(float(x), 4) for x in keratin_dt_c],
                },
            },
            "extras": {"facet_groom": True, "card_count": n_cards, "tris_per_card": 6},
        }
    )
    _ensure_extension_used(doc, "KHR_materials_anisotropy")
    _ensure_extension_used(doc, "KHR_materials_sheen")
    _ensure_extension_used(doc, "KHR_materials_diffuse_transmission")

    c_attrs: dict[str, int] = {
        "POSITION": mkt.append_accessor_array(doc, bin_buf, card_pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        "NORMAL": mkt.append_accessor_array(doc, bin_buf, card_nrm, "VEC3", mkt.COMP_FLOAT, target=34962),
        "TANGENT": mkt.append_accessor_array(doc, bin_buf, card_tan, "VEC4", mkt.COMP_FLOAT, target=34962),
        "TEXCOORD_0": mkt.append_accessor_array(doc, bin_buf, card_uv, "VEC2", mkt.COMP_FLOAT, target=34962),
    }

    p_at = primary["prim"].get("attributes") or {}
    weight_sum_max_err = 0.0
    lbs_max_stretch = 1.0
    if "JOINTS_0" in p_at and "WEIGHTS_0" in p_at:
        src_j = cp.read_accessor(doc, orig_bin, int(p_at["JOINTS_0"])).astype(np.int64)
        src_w = cp.read_accessor(doc, orig_bin, int(p_at["WEIGHTS_0"])).astype(np.float64)
        # Normalize normalized-integer WEIGHTS_0 if stored as uint8/uint16
        w_acc_meta = doc["accessors"][int(p_at["WEIGHTS_0"])]
        if w_acc_meta.get("normalized"):
            ct = int(w_acc_meta.get("componentType", 5126))
            if ct == 5121:
                src_w = src_w / 255.0
            elif ct == 5123:
                src_w = src_w / 65535.0
        root_j, root_w = _blend_sparse_skin_weights_barycentric(src_j, src_w, sel_corners, bw)
        card_j = np.repeat(root_j, 8, axis=0).astype(np.uint16)
        card_w = np.repeat(root_w, 8, axis=0).astype(np.float32)
        weight_sum_max_err = float(np.max(np.abs(np.sum(card_w.astype(np.float64), axis=1) - 1.0)))
        if weight_sum_max_err > 1e-5:
            _andon(f"card WEIGHTS_0 partition-of-unity residual {weight_sum_max_err:.3e} > 1e-5")
        lbs_max_stretch = audit_card_45deg_joint_bend_stretch(card_pos, card_tris, card_j, card_w)
        if lbs_max_stretch > 1.25:
            _andon(f"card 45-deg LBS edge stretch {lbs_max_stretch:.4f} exceeded 1.25")
        c_attrs["JOINTS_0"] = mkt.append_accessor_array(doc, bin_buf, card_j, "VEC4", mkt.COMP_USHORT, target=34962)
        c_attrs["WEIGHTS_0"] = mkt.append_accessor_array(doc, bin_buf, card_w, "VEC4", mkt.COMP_FLOAT, target=34962)

    # Propagate FACS morph targets with emitter-triangle normal frame rotation SO(3) so card tips rotate with jaw/lids
    card_targets: list[dict[str, int]] = []
    max_morph_root_drift_mm = 0.0
    morph_audit_summary: dict[str, Any] | None = None
    src_targets = primary["prim"].get("targets") or []
    if src_targets:
        a0_r, b0_r, c0_r = pv[sel_corners[:, 0]], pv[sel_corners[:, 1]], pv[sel_corners[:, 2]]
        fn_rest = np.cross(b0_r - a0_r, c0_r - a0_r)
        fn_rest_l = np.linalg.norm(fn_rest, axis=1, keepdims=True)
        deg_fn = fn_rest_l[:, 0] < 1e-12
        fn_rest[~deg_fn] /= fn_rest_l[~deg_fn]
        fn_rest[deg_fn] = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        fn_rest_v8 = np.repeat(fn_rest, 8, axis=0)
        roots_v8 = np.repeat(roots, 8, axis=0)
        rel_card_v8 = card_pos.astype(np.float64) - roots_v8
        nrm_card_f64 = card_nrm.astype(np.float64)

        em_pos_deltas: list[np.ndarray] = []
        cd_pos_deltas: list[np.ndarray] = []
        per_tgt_max_rot = 0.0
        per_tgt_max_tip_mm = 0.0
        per_tgt_min_str = 1.0
        per_tgt_max_str = 1.0
        per_tgt_pen_max = 0
        per_tgt_min_clr = 999.0

        for ti_idx, tgt in enumerate(src_targets):
            t_entry: dict[str, int] = {}
            fn_def_v8 = fn_rest_v8
            if "POSITION" in tgt:
                dp_src = cp.read_accessor(doc, orig_bin, int(tgt["POSITION"])).astype(np.float64)
                p_def = pv + dp_src
                a_d, b_d, c_d = p_def[sel_corners[:, 0]], p_def[sel_corners[:, 1]], p_def[sel_corners[:, 2]]
                fn_def = np.cross(b_d - a_d, c_d - a_d)
                fn_def_l = np.linalg.norm(fn_def, axis=1, keepdims=True)
                deg_d = fn_def_l[:, 0] < 1e-12
                fn_def[~deg_d] = fn_def[~deg_d] / fn_def_l[~deg_d]
                fn_def[deg_d] = fn_rest[deg_d]
                fn_def_v8 = np.repeat(fn_def, 8, axis=0)

                dp_root = (
                    bw[:, 0:1] * dp_src[sel_corners[:, 0]]
                    + bw[:, 1:2] * dp_src[sel_corners[:, 1]]
                    + bw[:, 2:3] * dp_src[sel_corners[:, 2]]
                )
                rot_rel = rotate_vectors_minimal_geodesic(rel_card_v8, fn_rest_v8, fn_def_v8)
                dp_card = (np.repeat(dp_root, 8, axis=0) + (rot_rel - rel_card_v8)).astype(np.float32)

                em_pos_deltas.append(dp_src)
                cd_pos_deltas.append(dp_card.astype(np.float64))
                t_aud = audit_card_morph_deformation(
                    pv, fv, em_pos_deltas, card_pos, card_tris, cd_pos_deltas, sel_corners, bw, [len(em_pos_deltas) - 1]
                )
                max_morph_root_drift_mm = max(max_morph_root_drift_mm, float(t_aud["max_root_drift_mm"]))
                per_tgt_max_rot = max(per_tgt_max_rot, float(t_aud["max_card_rotation_deg"]))
                per_tgt_max_tip_mm = max(per_tgt_max_tip_mm, float(t_aud["max_tip_displacement_mm"]))
                per_tgt_min_str = min(per_tgt_min_str, float(t_aud["min_morph_edge_stretch"]))
                per_tgt_max_str = max(per_tgt_max_str, float(t_aud["max_morph_edge_stretch"]))
                per_tgt_pen_max = max(per_tgt_pen_max, int(t_aud["skin_penetrating_tips_count"]))
                per_tgt_min_clr = min(per_tgt_min_clr, float(t_aud["min_tip_signed_skin_clearance_mm"]))

                t_entry["POSITION"] = mkt.append_accessor_array(
                    doc, bin_buf, dp_card, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True
                )
            if "NORMAL" in tgt:
                rot_n = rotate_vectors_minimal_geodesic(nrm_card_f64, fn_rest_v8, fn_def_v8)
                dn_card = (rot_n - nrm_card_f64).astype(np.float32)
                t_entry["NORMAL"] = mkt.append_accessor_array(doc, bin_buf, dn_card, "VEC3", mkt.COMP_FLOAT, target=34962)
            if t_entry:
                card_targets.append(t_entry)

        morph_audit_summary = {
            "max_root_drift_mm": round(max_morph_root_drift_mm, 6),
            "max_tip_displacement_mm": round(per_tgt_max_tip_mm, 4),
            "max_card_rotation_deg": round(per_tgt_max_rot, 4),
            "min_single_morph_edge_stretch": round(per_tgt_min_str, 6),
            "max_single_morph_edge_stretch": round(per_tgt_max_str, 6),
            "max_skin_penetrating_tips_count": per_tgt_pen_max,
            "min_tip_signed_skin_clearance_mm": round(0.0 if per_tgt_min_clr > 900.0 else per_tgt_min_clr, 4),
        }

    c_idx_acc = mkt.append_accessor_array(doc, bin_buf, card_tris.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963)
    card_prim: dict[str, Any] = {
        "attributes": c_attrs,
        "indices": c_idx_acc,
        "material": card_mat_idx,
        "mode": 4,
    }
    if card_targets:
        card_prim["targets"] = card_targets

    src_mesh_obj = meshes[primary["mesh_index"]]
    card_mesh_obj: dict[str, Any] = {"name": "GroomBreakupCards", "primitives": [card_prim]}
    if card_targets:
        if "weights" in src_mesh_obj:
            card_mesh_obj["weights"] = list(src_mesh_obj["weights"])
        if isinstance(src_mesh_obj.get("extras"), dict) and "targetNames" in src_mesh_obj["extras"]:
            card_mesh_obj["extras"] = {"targetNames": list(src_mesh_obj["extras"]["targetNames"])}

    card_mesh_idx = len(meshes)
    meshes.append(card_mesh_obj)

    src_node_idx = node_for_mesh.get(primary["mesh_index"])
    card_node: dict[str, Any] = {"name": "GroomBreakupCards", "mesh": card_mesh_idx}
    if src_node_idx is not None:
        src_nd = nodes[src_node_idx]
        if "skin" in src_nd and "JOINTS_0" in c_attrs:
            card_node["skin"] = int(src_nd["skin"])
        for xf_k in ("translation", "rotation", "scale", "matrix"):
            if xf_k in src_nd:
                card_node[xf_k] = json.loads(json.dumps(src_nd[xf_k]))
    card_node_idx = len(nodes)
    nodes.append(card_node)

    scenes = doc.get("scenes") or []
    active_scene = scenes[int(doc.get("scene", 0))] if scenes else None
    if src_node_idx is not None and src_node_idx in parent_of:
        nodes[parent_of[src_node_idx]].setdefault("children", []).append(card_node_idx)
    elif active_scene is not None:
        active_scene.setdefault("nodes", []).append(card_node_idx)

    # Check 100% cryptographic SHA-256 survival of all pre-existing geometry/morph/cloth accessors
    mismatches: list[str] = []
    for key, (acc_i, expected_sha) in pre_hashes.items():
        if _acc_sha256(acc_i) != expected_sha:
            mismatches.append(key)
    if mismatches:
        _andon(f"compile_fur_groom modified protected pre-existing accessors: {mismatches[:5]}")

    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "compile_fur_groom" not in stages:
        stages.append("compile_fur_groom")
    asset_extras["facet_stages"] = stages

    compaction: dict[str, Any] | None = None
    if not dry_run:
        if out_glb is None:
            _andon("--out is required unless --dry-run is set")
        doc, bin_compact, compaction = gc.compact_glb_bin(doc, bytes(bin_buf))
        gc.write_glb_raw(Path(out_glb), doc, bin_compact)

    return {
        "tool": "compile_fur_groom",
        "input": str(in_p),
        "output": None if dry_run or out_glb is None else str(out_glb),
        "dry_run": bool(dry_run),
        "clamp_nyquist": bool(clamp_nyquist),
        "primary_emitter_mesh": primary["mesh_name"],
        "primary_emitter_material": primary["material_name"],
        "comb_field": comb_field_report,
        "cards_emitted": n_cards,
        "card_triangles_emitted": n_tris_total,
        "tris_per_card": 6,
        "card_length_mm": round(float(len_m) * 1e3, 3),
        "metallic_roots_count": 0,
        "keepout_roots_count": 0,
        "skinned_cards": "JOINTS_0" in c_attrs,
        "weight_sum_max_err": round(weight_sum_max_err, 9),
        "lbs_45deg_max_edge_stretch": round(lbs_max_stretch, 6),
        "morph_targets_transferred": len(card_targets),
        "max_morph_root_drift_mm": round(max_morph_root_drift_mm, 6),
        "morph_deformation_audit": morph_audit_summary,
        "materials_upgraded": upgraded_materials_report,
        "extensions_used": list(doc.get("extensionsUsed") or []),
        "extensions_required": list(doc.get("extensionsRequired") or []),
        "protected_accessors_checked": len(pre_hashes),
        "protected_accessor_sha256_mismatches": len(mismatches),
        "bin_compaction": compaction,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Compile Connection-Laplacian 90-deg KHR_materials_anisotropy maps and 400-1,300 silhouette breakup cards."
    )
    ap.add_argument("--glb", required=True, type=Path, help="Input GLB path.")
    ap.add_argument("--out", default=None, type=Path, help="Output upgraded GLB path.")
    ap.add_argument("--preset", default="auto", choices=GROOM_PRESETS, help="Archetype comb-field preset.")
    ap.add_argument("--target-cards", default=720, type=int, help="Root breakup cards to emit in [400, 1300].")
    ap.add_argument("--card-length-mm", default=None, type=float, help="Optional explicit card length in mm.")
    ap.add_argument("--anisotropy-strength", default=0.82, type=float, help="KHR_materials_anisotropy strength in [0, 1].")
    ap.add_argument("--sheen-strength", default=0.36, type=float, help="Undercoat sheen tint multiplier.")
    ap.add_argument("--no-nyquist-clamp", action="store_true", help="Disable UV-Jacobian Nyquist clamp (ablation).")
    ap.add_argument("--dry-run", action="store_true", help="Analyze without writing output GLB.")
    ap.add_argument("--json-out", default=None, type=Path, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    rep = compile_glb_fur_groom(
        args.glb,
        args.out,
        preset=args.preset,
        target_cards=args.target_cards,
        card_length_mm=args.card_length_mm,
        anisotropy_strength=args.anisotropy_strength,
        sheen_strength=args.sheen_strength,
        clamp_nyquist=not bool(args.no_nyquist_clamp),
        dry_run=bool(args.dry_run),
    )
    txt = json.dumps(rep, indent=2, sort_keys=True) + "\n"
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(txt, encoding="ascii", newline="\n")
    sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
