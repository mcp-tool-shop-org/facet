#!/usr/bin/env python3
"""Artist-calibrated glTF 2.0 translucent skin, UV-Jacobian Nyquist pores, and closed two-layer refractive eyes (Slice 3 / E77).

Implements three Slice 3 upgrades on character GLBs:
  1. Multi-extension glTF 2.0 translucent-skin profile (`KHR_materials_ior` 1.40,
     `KHR_materials_specular` pore-cavity micro-specular occlusion, `KHR_materials_clearcoat`
     478-landmark T-zone/vermilion sebaceous sheen, `KHR_materials_diffuse_transmission`
     3D raycast thin-tissue transmittance map in `extensionsUsed` only, documented
     `material.extras.facet_sss` engine-hook payload, and strict `Gate S3` closed-2-manifold
     gating on `KHR_materials_volume`). Never emits Draft `KHR_materials_subsurface` or
     glass `KHR_materials_transmission` on skin.
  2. Per-triangle 3D-to-UV Jacobian texel density (`px/mm`) and local Nyquist band-limiting
     (`g_Nyq == 0` wherever `T_feature <= 2.05 / px_per_mm`, smooth roll-in to `3.50 / px_per_mm`)
     across 478-landmark facial zones (nasal/malar Worley pores, forehead Gabor furrows,
     periorbital Langer micro-mesh, lip vermilion sulci, beard/hand creases), composed onto
     macro OpenGL `+Y` normals via Reoriented Normal Mapping (RNM).
  3. Closed two-layer refractive ocular upgrade (`IOR = 1.376`): recesses the anterior iris
     cap of `eye_iris_sclera` into a C1 quartic concave anterior chamber bowl, scrubs painted
     iris catchlights and removes inner `clearcoat`, and constructs a genus-0 closed orientable
     2-manifold outer `eye_cornea` dome (`R_c = 0.650 * R_e`, `KHR_materials_transmission` +
     `KHR_materials_ior` + `KHR_materials_volume`) with closed-blink `Clause F6` clearance
     enforcement and preserved rigid socket skinning.

Pure 7-bit ASCII; zero bare assert gates; all runtime refusals raise SystemExit(4) with ANDON.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, gaussian_filter, uniform_filter
from scipy.spatial import cKDTree

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import bake_high_to_low_warp as bhlw  # noqa: E402
import charter_preflight as cp  # noqa: E402
import face_muscle_rig as fmr  # noqa: E402
import glb_compact as gc  # noqa: E402
import intrinsic_svbrdf_fuse as isf  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402


SKIN_NAME_TOKENS: tuple[str, ...] = (
    "m_face",
    "m_backhead",
    "headskin",
    "hero_head_detail",
    "skin",
)
SKIN_EXCLUDE_TOKENS: tuple[str, ...] = (
    "mouth",
    "cavity",
    "oral",
    "teeth",
    "tooth",
    "enamel",
    "gums",
    "tongue",
    "sclera",
    "cornea",
    "eyeball",
    "lacrimal",
    "lash",
    "occlusion",
    "hair",
    "collar",
    "armor",
    "outfit",
    "cloth",
    "coat",
    "metal",
)

EYE_MESH_TOKENS: tuple[str, ...] = (
    "sclera",
    "eyeball",
    "eye_l_mesh",
    "eye_r_mesh",
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _smoothstep(edge0: np.ndarray | float, edge1: np.ndarray | float, x: np.ndarray) -> np.ndarray:
    denom = np.maximum(np.asarray(edge1, dtype=np.float64) - np.asarray(edge0, dtype=np.float64), 1e-9)
    t = np.clip((np.asarray(x, dtype=np.float64) - np.asarray(edge0, dtype=np.float64)) / denom, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _quintic_step(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    denom = max(float(edge1) - float(edge0), 1e-9)
    t = np.clip((np.asarray(x, dtype=np.float64) - float(edge0)) / denom, 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def nyquist_band_gain(period_mm: float, px_per_mm: np.ndarray) -> np.ndarray:
    """Compute local Nyquist attenuation gain in [0, 1] for feature period_mm at local px_per_mm.

    Returns identically 0.0 wherever period_mm <= 2.05 / px_per_mm (strictly above Nyquist
    2.00 / px_per_mm) and rolls smoothly to 1.0 at period_mm >= 3.50 / px_per_mm.
    """
    if period_mm <= 0.0:
        _andon(f"period_mm must be positive, got {period_mm}")
    d = np.maximum(np.asarray(px_per_mm, dtype=np.float64), 1e-5)
    t_lo = 2.05 / d
    t_hi = 3.50 / d
    gain = _smoothstep(t_lo, t_hi, np.full_like(d, float(period_mm)))
    return np.where(float(period_mm) <= t_lo, 0.0, gain)


def compute_triangle_px_per_mm(
    pos_m: np.ndarray,
    uv: np.ndarray,
    tris: np.ndarray,
    tex_h: int,
    tex_w: int,
) -> np.ndarray:
    """Compute per-triangle metric texel density (px/mm) from the 3D-to-UV Jacobian."""
    p = np.asarray(pos_m, dtype=np.float64)
    u = np.asarray(uv, dtype=np.float64)
    f = np.asarray(tris, dtype=np.int64)
    if len(f) == 0:
        return np.zeros((0,), dtype=np.float64)
    p0, p1, p2 = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
    area_3d_mm2 = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1) * 1e6

    u0, u1, u2 = u[f[:, 0]], u[f[:, 1]], u[f[:, 2]]
    du1x = (u1[:, 0] - u0[:, 0]) * float(tex_w)
    du1y = (u1[:, 1] - u0[:, 1]) * float(tex_h)
    du2x = (u2[:, 0] - u0[:, 0]) * float(tex_w)
    du2y = (u2[:, 1] - u0[:, 1]) * float(tex_h)
    area_2d_px2 = 0.5 * np.abs(du1x * du2y - du1y * du2x)

    valid = area_3d_mm2 > 1e-8
    out = np.zeros(len(f), dtype=np.float64)
    out[valid] = np.sqrt(np.maximum(area_2d_px2[valid], 0.0) / area_3d_mm2[valid])
    return out


def rasterize_uv_jacobian_px_per_mm(
    chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    tex_h: int,
    tex_w: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Rasterize per-triangle UV-Jacobian px/mm onto a (tex_h, tex_w) map + valid chart mask."""
    gh = min(int(tex_h), 512)
    gw = min(int(tex_w), 512)
    d_grid = np.zeros((gh, gw), dtype=np.float64)
    v_grid = np.zeros((gh, gw), dtype=bool)

    for pos_m, uv, tris in chunks:
        if len(tris) == 0:
            continue
        tri_d = compute_triangle_px_per_mm(pos_m, uv, tris, tex_h, tex_w)
        t_uv = uv[tris]
        tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
        t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
        tx = t_uv[:, :, 0] * float(gw - 1)
        ty = t_uv[:, :, 1] * float(gh - 1)
        min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
        max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
        min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
        max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))

        small = ((max_xa - min_xa) <= 1) & ((max_ya - min_ya) <= 1)
        if np.any(small):
            cx = np.clip(np.round(np.mean(tx[small], axis=1)).astype(np.int64), 0, gw - 1)
            cy = np.clip(np.round(np.mean(ty[small], axis=1)).astype(np.int64), 0, gh - 1)
            d_grid[cy, cx] = np.maximum(d_grid[cy, cx], tri_d[small])
            v_grid[cy, cx] = True

        for ti in np.flatnonzero(~small):
            d_val = float(tri_d[ti])
            if d_val <= 0.0:
                continue
            x0, x1, x2 = float(tx[ti, 0]), float(tx[ti, 1]), float(tx[ti, 2])
            y0, y1, y2 = float(ty[ti, 0]), float(ty[ti, 1]), float(ty[ti, 2])
            mx0, mx1 = int(min_xa[ti]), int(max_xa[ti])
            my0, my1 = int(min_ya[ti]), int(max_ya[ti])
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-8:
                continue
            xs = np.arange(mx0, mx1 + 1, dtype=np.float64)[None, :]
            ys = np.arange(my0, my1 + 1, dtype=np.float64)[:, None]
            b0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
            b1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
            b2 = 1.0 - b0 - b1
            inside = (b0 >= -1e-3) & (b1 >= -1e-3) & (b2 >= -1e-3)
            if np.any(inside):
                patch_d = d_grid[my0 : my1 + 1, mx0 : mx1 + 1]
                patch_v = v_grid[my0 : my1 + 1, mx0 : mx1 + 1]
                patch_d[inside] = np.where(patch_v[inside], 0.5 * (patch_d[inside] + d_val), d_val)
                patch_v[inside] = True

    if not np.any(v_grid):
        return np.full((tex_h, tex_w), 4.0, dtype=np.float64), np.ones((tex_h, tex_w), dtype=bool)

    # Smooth chart interior while keeping gutter outside dilated chart at 0
    w_f = v_grid.astype(np.float64)
    for _ in range(2):
        num = uniform_filter(d_grid * w_f, size=3, mode="nearest")
        den = np.maximum(uniform_filter(w_f, size=3, mode="nearest"), 1e-8)
        dil = binary_dilation(v_grid, iterations=1)
        d_grid = np.where(v_grid, d_grid, np.where(dil & (den > 1e-4), num / den, 0.0))
        v_grid = dil
        w_f = v_grid.astype(np.float64)

    num_s = uniform_filter(d_grid * w_f, size=5, mode="nearest")
    den_s = np.maximum(uniform_filter(w_f, size=5, mode="nearest"), 1e-8)
    d_smooth = np.where(v_grid, num_s / den_s, 0.0)

    if (gh, gw) != (tex_h, tex_w):
        d_up = isf._downsample_grid(d_smooth, tex_h, tex_w)
        v_up = np.asarray(
            Image.fromarray(v_grid.astype(np.uint8) * 255, mode="L").resize(
                (tex_w, tex_h), resample=Image.Resampling.NEAREST
            ),
            dtype=np.uint8,
        ) > 0
        return d_up, v_up
    return d_smooth, v_grid


def _worley_gaussian_pores(x_mm: np.ndarray, y_mm: np.ndarray, pitch_mm: float, seed: int) -> np.ndarray:
    """Band-limited cellular Gaussian-well pore depression field in [-1, 0]."""
    gx = x_mm / float(pitch_mm)
    gy = y_mm / float(pitch_mm)
    ix = np.floor(gx).astype(np.int64)
    iy = np.floor(gy).astype(np.int64)
    min_d2 = np.full(gx.shape, 9.0, dtype=np.float64)

    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cx = ix + dx
            cy = iy + dy
            # Deterministic integer hash jitter in [0.18, 0.82]^2 so neighboring pores never collide
            h1 = ((cx * 73856093) ^ (cy * 19349663) ^ (seed * 83492791)) & 0xFFFFFFFF
            h2 = ((cx * 2654435761) ^ (cy * 40503) ^ (seed * 1234577)) & 0xFFFFFFFF
            jx = 0.18 + 0.64 * (h1.astype(np.float64) / 4294967295.0)
            jy = 0.18 + 0.64 * (h2.astype(np.float64) / 4294967295.0)
            ddx = (cx.astype(np.float64) + jx) - gx
            ddy = (cy.astype(np.float64) + jy) - gy
            d2 = ddx * ddx + ddy * ddy
            min_d2 = np.minimum(min_d2, d2)

    # Smooth C-infinity Gaussian crater well (radius ~ 0.24 * pitch) suppressing high harmonics
    sigma2 = 0.24 * 0.24
    return -np.exp(-min_d2 / (2.0 * sigma2))


def evaluate_skin_micro_height_mm(
    x_mm: np.ndarray,
    y_mm: np.ndarray,
    px_per_mm: np.ndarray,
    zone_weights: dict[str, np.ndarray] | None = None,
    *,
    clamp_nyquist: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate procedural multi-zone skin height field (mm) and pore-cavity mask [0, 1] on metric coordinates.

    Can be evaluated at 1x texture resolution or on a 4x supersampled metric grid to measure exact
    continuous Fourier energy above local Nyquist `f > 0.5 * px_per_mm` cycles/mm.
    """
    shape = x_mm.shape
    zw = zone_weights or {}
    w_pores = zw.get("nose_cheek_pores", np.full(shape, 0.55, dtype=np.float64))
    w_fore = zw.get("forehead_furrows", np.zeros(shape, dtype=np.float64))
    w_peri = zw.get("periorbital_langer", np.zeros(shape, dtype=np.float64))
    w_lips = zw.get("lip_sulci", np.zeros(shape, dtype=np.float64))
    w_hand = zw.get("hand_knuckles", np.zeros(shape, dtype=np.float64))

    def _g(period_mm: float) -> np.ndarray | float:
        return nyquist_band_gain(period_mm, px_per_mm) if clamp_nyquist else 1.0

    height_mm = np.zeros(shape, dtype=np.float64)
    cavity_01 = np.zeros(shape, dtype=np.float64)

    # 1. Nasal/malar sebaceous pores (fine 0.42 mm + meso 0.68 mm pore clusters)
    if np.any(w_pores > 1e-3):
        g_p1 = _g(0.42)
        g_p2 = _g(0.68)
        p1 = _worley_gaussian_pores(x_mm, y_mm, 0.42, seed=101)
        p2 = _worley_gaussian_pores(x_mm, y_mm, 0.68, seed=203)
        pore_h = 0.016 * g_p1 * p1 + 0.022 * g_p2 * p2
        height_mm += w_pores * pore_h
        cavity_01 = np.maximum(cavity_01, w_pores * np.clip(-(0.55 * g_p1 * p1 + 0.65 * g_p2 * p2), 0.0, 1.0))

    # 2. Forehead transverse Gabor expression micro-furrows (0.55 mm + 1.10 mm)
    if np.any(w_fore > 1e-3):
        g_f1 = _g(0.55)
        g_f2 = _g(1.10)
        warp = 0.08 * np.sin(2.0 * math.pi * x_mm / 3.80)
        f1 = -0.5 * (1.0 + np.cos(2.0 * math.pi * (y_mm + warp) / 0.55))
        f2 = -0.5 * (1.0 + np.cos(2.0 * math.pi * (y_mm - 0.6 * warp) / 1.10))
        height_mm += w_fore * (0.010 * g_f1 * f1 + 0.015 * g_f2 * f2)
        cavity_01 = np.maximum(cavity_01, w_fore * np.clip(-0.45 * (g_f1 * f1 + g_f2 * f2), 0.0, 1.0))

    # 3. Periorbital eyelid rhombic Langer lines (includes textbook 0.16 mm sub-Nyquist component + 0.58 mm meso)
    if np.any(w_peri > 1e-3):
        g_e0 = _g(0.16)
        g_e1 = _g(0.36)
        g_e2 = _g(0.58)
        u_a = 0.8660254 * x_mm + 0.5 * y_mm
        u_b = 0.8660254 * x_mm - 0.5 * y_mm
        e0 = 0.5 * (np.cos(2.0 * math.pi * u_a / 0.16) + np.cos(2.0 * math.pi * u_b / 0.16))
        e1 = 0.5 * (np.cos(2.0 * math.pi * u_a / 0.36) + np.cos(2.0 * math.pi * u_b / 0.36))
        e2 = 0.5 * (np.cos(2.0 * math.pi * u_a / 0.58) + np.cos(2.0 * math.pi * u_b / 0.58))
        height_mm += w_peri * (-0.011 * g_e0 * np.abs(e0) - 0.008 * g_e1 * e1 - 0.012 * g_e2 * e2)

    # 4. Lip vermilion vertical dry-mucosa sulci (0.52 mm + 0.95 mm)
    if np.any(w_lips > 1e-3):
        g_l1 = _g(0.52)
        g_l2 = _g(0.95)
        wob = 0.05 * np.sin(2.0 * math.pi * y_mm / 1.80)
        l1 = -0.5 * (1.0 + np.cos(2.0 * math.pi * (x_mm + wob) / 0.52))
        l2 = -0.5 * (1.0 + np.cos(2.0 * math.pi * (x_mm - wob) / 0.95))
        height_mm += w_lips * (0.013 * g_l1 * l1 + 0.018 * g_l2 * l2)
        cavity_01 = np.maximum(cavity_01, w_lips * np.clip(-0.5 * (g_l1 * l1 + g_l2 * l2), 0.0, 1.0))

    # 5. Dorsal hand / knuckle creases (includes textbook 0.32 mm sub-Nyquist component + 2.60 mm macro fold)
    if np.any(w_hand > 1e-3):
        g_h0 = _g(0.32)
        g_h1 = _g(0.75)
        g_h2 = _g(2.60)
        h0 = np.cos(2.0 * math.pi * y_mm / 0.32)
        h1 = np.cos(2.0 * math.pi * y_mm / 0.75)
        h2 = -0.5 * (1.0 + np.cos(2.0 * math.pi * y_mm / 2.60))
        height_mm += w_hand * (-0.014 * g_h0 * h0 - 0.010 * g_h1 * h1 + 0.024 * g_h2 * h2)

    return height_mm, np.clip(cavity_01, 0.0, 1.0)


def height_mm_to_opengl_normal(
    height_mm: np.ndarray,
    px_per_mm: np.ndarray,
    valid_mask: np.ndarray | None = None,
    *,
    slope_scale: float = 1.0,
    anti_alias_sigma_px: float = 0.62,
) -> np.ndarray:
    """Convert metric height_mm(iy, ix) into unit OpenGL +Y tangent-space normal vectors (H, W, 3).

    OpenGL +Y normal map convention (matching mikktspace_tangents.py v_opengl = 1 - v_gltf):
      +X points right (+ix), +Y points up (-iy, toward row 0), +Z points out of surface.
      For a recessed pore crater (height_mm < 0 at center):
        - Lower rim (iy > cy): dh/diy > 0 -> n_y = +dh/diy > 0 (G > 128, tilts upward +Y_OpenGL)
        - Upper rim (iy < cy): dh/diy < 0 -> n_y = +dh/diy < 0 (G < 128, tilts downward)
    """
    h_arr = np.asarray(height_mm, dtype=np.float64)
    if anti_alias_sigma_px > 0.0:
        h_arr = gaussian_filter(h_arr, sigma=float(anti_alias_sigma_px), mode="nearest")
    d = np.maximum(np.asarray(px_per_mm, dtype=np.float64), 1e-4)

    # Central differences in texels converted to dimensionless metric slope dh / dx_mm = (dh / dix) * (px / mm)
    dh_dix = np.zeros_like(h_arr)
    dh_diy = np.zeros_like(h_arr)
    dh_dix[:, 1:-1] = 0.5 * (h_arr[:, 2:] - h_arr[:, :-2])
    dh_dix[:, 0] = h_arr[:, 1] - h_arr[:, 0]
    dh_dix[:, -1] = h_arr[:, -1] - h_arr[:, -2]

    dh_diy[1:-1, :] = 0.5 * (h_arr[2:, :] - h_arr[:-2, :])
    dh_diy[0, :] = h_arr[1, :] - h_arr[0, :]
    dh_diy[-1, :] = h_arr[-1, :] - h_arr[-2, :]

    nx = -dh_dix * d * float(slope_scale)
    ny = +dh_diy * d * float(slope_scale)
    nz = np.ones_like(h_arr)

    if valid_mask is not None:
        vm = np.asarray(valid_mask, dtype=bool)
        nx = np.where(vm, nx, 0.0)
        ny = np.where(vm, ny, 0.0)

    nrm = np.stack([nx, ny, nz], axis=-1)
    n_len = np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-12)
    return nrm / n_len


def compose_rnm_normals(base_nrm: np.ndarray, detail_nrm: np.ndarray) -> np.ndarray:
    """Compose two unit tangent-space OpenGL +Y normal maps in [-1, 1]^3 via Reoriented Normal Mapping."""
    nb = np.asarray(base_nrm, dtype=np.float64)
    nd = np.asarray(detail_nrm, dtype=np.float64)
    nb = nb / np.maximum(np.linalg.norm(nb, axis=-1, keepdims=True), 1e-12)
    nd = nd / np.maximum(np.linalg.norm(nd, axis=-1, keepdims=True), 1e-12)

    tx = nb[..., 0]
    ty = nb[..., 1]
    tz = nb[..., 2] + 1.0
    ux = -nd[..., 0]
    uy = -nd[..., 1]
    uz = nd[..., 2]

    dot_tu = tx * ux + ty * uy + tz * uz
    tz_safe = np.maximum(tz, 1e-6)
    k = dot_tu / tz_safe
    rx = tx * k - ux
    ry = ty * k - uy
    rz = tz * k - uz
    out = np.stack([rx, ry, rz], axis=-1)
    out_len = np.maximum(np.linalg.norm(out, axis=-1, keepdims=True), 1e-12)
    return out / out_len


def encode_normal_u8(nrm_unit: np.ndarray) -> np.ndarray:
    """Encode unit tangent-space normals [-1, 1]^3 to uint8 RGB [0, 255] with flat (128, 128, 255)."""
    u = np.clip(np.round((np.asarray(nrm_unit, dtype=np.float64) * 0.5 + 0.5) * 255.0), 0.0, 255.0)
    return u.astype(np.uint8)


def decode_normal_u8(nrm_u8: np.ndarray) -> np.ndarray:
    """Decode uint8 RGB normal map to unit float64 tangent-space vectors [-1, 1]^3."""
    f = (np.asarray(nrm_u8, dtype=np.float64) / 255.0) * 2.0 - 1.0
    return f / np.maximum(np.linalg.norm(f, axis=-1, keepdims=True), 1e-12)


def build_478_skin_zone_maps_uv(
    doc: dict[str, Any],
    bin_bytes: bytes,
    mat_indices: set[int],
    tex_h: int,
    tex_w: int,
) -> dict[str, np.ndarray]:
    """Build 478-landmark UV zone weights (nose/cheek pores, forehead, periorbital, lips, sebum clearcoat)."""
    gh = min(int(tex_h), 512)
    gw = min(int(tex_w), 512)
    keys = ("nose_cheek_pores", "forehead_furrows", "periorbital_langer", "lip_sulci", "sebum_clearcoat")
    grids = {k: np.zeros((gh, gw), dtype=np.float64) for k in keys}

    bdoc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1")
    pts_tbl = (bdoc.get("points") or {}) if isinstance(bdoc, dict) else {}
    curves_tbl = (bdoc.get("curves") or {}) if isinstance(bdoc, dict) else {}

    def _pt(key: str) -> np.ndarray | None:
        rec = pts_tbl.get(key)
        if isinstance(rec, dict) and rec.get("presence_state") == "present" and rec.get("position_m") is not None:
            return np.asarray(rec["position_m"], dtype=np.float64)
        return None

    def _first_pt(*keys: str) -> np.ndarray | None:
        for k in keys:
            val = _pt(k)
            if val is not None:
                return val
        return None

    p_el = _first_pt("eye_center_l", "mp478_468")
    p_er = _first_pt("eye_center_r", "mp478_473")
    p_nose_tip = _first_pt("mp478_001", "mp478_004")
    p_subnasale = _first_pt("mp478_002")
    p_glabella = _first_pt("mp478_168", "mp478_009")
    p_up_lip = _first_pt("mp478_013")
    p_lo_lip = _first_pt("mp478_014")

    if p_el is None or p_er is None or p_subnasale is None or p_up_lip is None or p_lo_lip is None:
        # Uniform fallback when no 478-landmark binding is embedded
        return {
            "nose_cheek_pores": np.full((tex_h, tex_w), 0.55, dtype=np.float64),
            "forehead_furrows": np.zeros((tex_h, tex_w), dtype=np.float64),
            "periorbital_langer": np.zeros((tex_h, tex_w), dtype=np.float64),
            "lip_sulci": np.zeros((tex_h, tex_w), dtype=np.float64),
            "sebum_clearcoat": np.full((tex_h, tex_w), 0.35, dtype=np.float64),
        }

    iod = max(float(np.linalg.norm(p_el - p_er)), 0.030)
    x_mid = 0.5 * float(p_el[0] + p_er[0])
    y_eye = 0.5 * float(p_el[1] + p_er[1])
    y_nose = float(p_subnasale[1])
    y_stom = 0.5 * float(p_up_lip[1] + p_lo_lip[1])
    nose_c = p_nose_tip if p_nose_tip is not None else np.array([x_mid, y_nose + 0.12 * iod, p_subnasale[2]])
    glab_y = float(p_glabella[1]) if p_glabella is not None else (y_eye + 0.16 * iod)

    def _curve_pts(cid: str) -> np.ndarray:
        pids = (curves_tbl.get(cid) or {}).get("point_ids") or []
        arr = [p for p in (_pt(pid) for pid in pids) if p is not None]
        return np.stack(arr, axis=0) if arr else np.zeros((0, 3), dtype=np.float64)

    lid_pts_list = [a for a in (_curve_pts("eyelid_rim_l"), _curve_pts("eyelid_rim_r")) if len(a) > 0]
    lid_tree = cKDTree(np.vstack(lid_pts_list)) if lid_pts_list else None
    lip_outer = _curve_pts("lip_ring_1_outer")
    lip_rx = 0.40 * iod
    lip_ry = 0.16 * iod
    lip_yc = y_stom
    if len(lip_outer) >= 4:
        lip_rx = max(0.5 * float(np.max(lip_outer[:, 0]) - np.min(lip_outer[:, 0])), 0.12 * iod)
        lip_ry = max(0.5 * float(np.max(lip_outer[:, 1]) - np.min(lip_outer[:, 1])), 0.06 * iod)
        lip_yc = 0.5 * float(np.max(lip_outer[:, 1]) + np.min(lip_outer[:, 1]))

    any_prim = False
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            m_i = prim.get("material")
            if m_i is None or int(m_i) not in mat_indices:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "TEXCOORD_0" not in attrs:
                continue
            pos = cp.read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            uv = cp.read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
            tris = cp._prim_faces(doc, bin_bytes, prim, len(pos))
            if len(pos) == 0 or len(tris) == 0:
                continue
            any_prim = True

            dx = np.abs(pos[:, 0] - x_mid)
            d_nose = np.linalg.norm(pos - nose_c[None, :], axis=1)
            w_nose = np.clip(1.0 - (d_nose - 0.24 * iod) / (0.28 * iod), 0.0, 1.0)
            w_malar = (
                np.clip(1.0 - np.abs(pos[:, 1] - (y_nose + 0.22 * iod)) / (0.34 * iod), 0.0, 1.0)
                * np.clip(1.0 - (dx - 0.78 * iod) / (0.32 * iod), 0.0, 1.0)
            )
            v_pores = np.clip(np.maximum(w_nose, 0.78 * w_malar), 0.15, 1.0)

            v_fore = (
                _smoothstep(glab_y + 0.08 * iod, glab_y + 0.26 * iod, pos[:, 1])
                * np.clip(1.0 - (dx - 0.68 * iod) / (0.28 * iod), 0.0, 1.0)
            )

            if lid_tree is not None:
                d_lid, _ = lid_tree.query(pos, k=1)
                v_peri = np.clip(1.0 - (d_lid - 0.06 * iod) / (0.18 * iod), 0.0, 1.0)
            else:
                d_e = np.minimum(np.linalg.norm(pos - p_el[None, :], axis=1), np.linalg.norm(pos - p_er[None, :], axis=1))
                v_peri = np.clip(1.0 - (d_e - 0.16 * iod) / (0.20 * iod), 0.0, 1.0)

            r_lip = np.hypot((pos[:, 0] - x_mid) / lip_rx, (pos[:, 1] - lip_yc) / lip_ry)
            v_lips = np.clip(1.0 - (r_lip - 0.78) / 0.26, 0.0, 1.0)
            v_pores = v_pores * (1.0 - 0.85 * v_lips) * (1.0 - 0.65 * v_peri)

            # T-zone (nasal dorsum/tip + glabella/central forehead) + lip vermilion sebaceous sheen
            w_tzone_x = np.clip(1.0 - (dx - 0.26 * iod) / (0.28 * iod), 0.0, 1.0)
            w_tzone_y = _smoothstep(y_nose - 0.08 * iod, y_nose + 0.08 * iod, pos[:, 1])
            v_sebum = np.clip(0.22 + 0.68 * np.maximum(w_nose, w_tzone_x * w_tzone_y) + 0.78 * v_lips, 0.18, 1.0)

            v_pack = {
                "nose_cheek_pores": v_pores,
                "forehead_furrows": v_fore,
                "periorbital_langer": v_peri,
                "lip_sulci": v_lips,
                "sebum_clearcoat": v_sebum,
            }

            t_uv = uv[tris]
            tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
            t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
            tx = t_uv[:, :, 0] * float(gw - 1)
            ty = t_uv[:, :, 1] * float(gh - 1)
            min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
            max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
            min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
            max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))

            for ti in range(len(tris)):
                x0, x1, x2 = float(tx[ti, 0]), float(tx[ti, 1]), float(tx[ti, 2])
                y0, y1, y2 = float(ty[ti, 0]), float(ty[ti, 1]), float(ty[ti, 2])
                mx0, mx1 = int(min_xa[ti]), int(max_xa[ti])
                my0, my1 = int(min_ya[ti]), int(max_ya[ti])
                denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                if abs(denom) < 1e-8:
                    continue
                xs = np.arange(mx0, mx1 + 1, dtype=np.float64)[None, :]
                ys = np.arange(my0, my1 + 1, dtype=np.float64)[:, None]
                b0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
                b1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
                b2 = 1.0 - b0 - b1
                inside = (b0 >= -1e-3) & (b1 >= -1e-3) & (b2 >= -1e-3)
                if not np.any(inside):
                    continue
                f0, f1, f2 = int(tris[ti, 0]), int(tris[ti, 1]), int(tris[ti, 2])
                for zk, varr in v_pack.items():
                    if max(float(varr[f0]), float(varr[f1]), float(varr[f2])) <= 1e-3:
                        continue
                    val = np.clip(b0 * varr[f0] + b1 * varr[f1] + b2 * varr[f2], 0.0, 1.0)
                    patch = grids[zk][my0 : my1 + 1, mx0 : mx1 + 1]
                    patch[inside] = np.maximum(patch[inside], val[inside])

    if not any_prim:
        return {k: np.zeros((tex_h, tex_w), dtype=np.float64) for k in keys}

    out = {}
    for zk, g_arr in grids.items():
        sm = uniform_filter(g_arr, size=5, mode="nearest")
        out[zk] = isf._downsample_grid(sm, tex_h, tex_w) if (gh, gw) != (tex_h, tex_w) else sm
    return out


def compute_3d_thin_tissue_thickness_m(
    target_pos: np.ndarray,
    target_tris: np.ndarray,
    shell_pos: np.ndarray,
    shell_tris: np.ndarray,
    *,
    max_thickness_m: float = 0.120,
) -> np.ndarray:
    """Measure local 3D two-sided anti-normal tissue chord thickness (meters) on welded skin geometry.

    Uses welded opposing-normal surface queries across spatial neighborhood radii up to max_thickness_m
    so thin double-sided structures (2-10 mm ear pinnae, nostril alae, lip margins, finger webs)
    resolve accurate millimeter chord thickness without open-neck-boundary ray leaks.
    """
    vp = np.asarray(target_pos, dtype=np.float64)
    vt = np.asarray(target_tris, dtype=np.int64)
    sp = np.asarray(shell_pos, dtype=np.float64)
    st = np.asarray(shell_tris, dtype=np.int64)
    if len(vp) == 0 or len(st) == 0:
        return np.full(len(vp), float(max_thickness_m), dtype=np.float64)

    _, _, t_inv, t_wn = fmr._weld_3d_surface_points(vp, vt)
    vn = t_wn[t_inv]

    # Sample triangle centroids + vertices of the welded skin shell with outward normals
    s_tri_p0 = sp[st[:, 0]]
    s_tri_p1 = sp[st[:, 1]]
    s_tri_p2 = sp[st[:, 2]]
    s_cen = (s_tri_p0 + s_tri_p1 + s_tri_p2) / 3.0
    s_fn = np.cross(s_tri_p1 - s_tri_p0, s_tri_p2 - s_tri_p0)
    s_area = np.linalg.norm(s_fn, axis=1, keepdims=True)
    valid_t = (s_area[:, 0] > 1e-12)
    s_cen = s_cen[valid_t]
    s_nrm = s_fn[valid_t] / np.maximum(s_area[valid_t], 1e-12)
    if len(s_cen) == 0:
        return np.full(len(vp), float(max_thickness_m), dtype=np.float64)

    if len(s_cen) > 45000:
        step = max(1, len(s_cen) // 45000)
        s_cen = s_cen[::step]
        s_nrm = s_nrm[::step]

    tree = cKDTree(s_cen)
    k_q = min(48, len(s_cen))
    _, idxs = tree.query(vp - vn * 0.004, k=k_q)
    if k_q == 1:
        idxs = idxs[:, None]

    cand_p = s_cen[idxs]  # (V, K, 3)
    cand_n = s_nrm[idxs]  # (V, K, 3)
    dvec = cand_p - vp[:, None, :]
    dist = np.linalg.norm(dvec, axis=-1)
    dir_in = dvec / np.maximum(dist[..., None], 1e-9)

    # Opposing wall sits behind vp's outward normal (dir_in . (-vn) >= 0.42) with opposing normal (cand_n . vn <= -0.20)
    into_flesh = np.sum(dir_in * (-vn[:, None, :]), axis=-1)
    opp_nrm = np.sum(cand_n * vn[:, None, :], axis=-1)
    valid_hit = (dist >= 0.0008) & (dist <= float(max_thickness_m)) & (into_flesh >= 0.42) & (opp_nrm <= -0.20)
    # Effective normal-projected chord thickness
    chord_d = np.where(valid_hit, dist * np.maximum(into_flesh, 0.42), float(max_thickness_m))
    return np.min(chord_d, axis=1)


def thickness_m_to_transmittance_01(thickness_m: np.ndarray) -> np.ndarray:
    """Convert 3D tissue chord thickness (meters) to thin-tissue diffuse transmission weight [0, 1]."""
    d = np.maximum(np.asarray(thickness_m, dtype=np.float64) - 0.0015, 0.0)
    return np.clip(np.exp(-d / 0.011), 0.0, 1.0)


def _rasterize_vertex_scalar_uv(
    chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    tex_h: int,
    tex_w: int,
    *,
    default_val: float = 0.0,
) -> np.ndarray:
    """Rasterize per-vertex scalar values `(uv, tris, values)` onto a `(tex_h, tex_w)` map."""
    gh = min(int(tex_h), 512)
    gw = min(int(tex_w), 512)
    canvas = np.full((gh, gw), float(default_val), dtype=np.float64)
    painted = np.zeros((gh, gw), dtype=bool)

    for uv, tris, vals in chunks:
        if len(tris) == 0:
            continue
        t_uv = uv[tris]
        tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
        t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
        tx = t_uv[:, :, 0] * float(gw - 1)
        ty = t_uv[:, :, 1] * float(gh - 1)
        tv = vals[tris]
        min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
        max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
        min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
        max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))

        for ti in range(len(tris)):
            x0, x1, x2 = float(tx[ti, 0]), float(tx[ti, 1]), float(tx[ti, 2])
            y0, y1, y2 = float(ty[ti, 0]), float(ty[ti, 1]), float(ty[ti, 2])
            mx0, mx1 = int(min_xa[ti]), int(max_xa[ti])
            my0, my1 = int(min_ya[ti]), int(max_ya[ti])
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-8:
                continue
            xs = np.arange(mx0, mx1 + 1, dtype=np.float64)[None, :]
            ys = np.arange(my0, my1 + 1, dtype=np.float64)[:, None]
            b0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
            b1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
            b2 = 1.0 - b0 - b1
            inside = (b0 >= -1e-3) & (b1 >= -1e-3) & (b2 >= -1e-3)
            if np.any(inside):
                v_interp = b0 * tv[ti, 0] + b1 * tv[ti, 1] + b2 * tv[ti, 2]
                p_c = canvas[my0 : my1 + 1, mx0 : mx1 + 1]
                p_m = painted[my0 : my1 + 1, mx0 : mx1 + 1]
                p_c[inside] = np.where(p_m[inside], 0.5 * (p_c[inside] + v_interp[inside]), v_interp[inside])
                p_m[inside] = True

    if np.any(painted):
        w_f = painted.astype(np.float64)
        for _ in range(2):
            num = uniform_filter(canvas * w_f, size=3, mode="nearest")
            den = np.maximum(uniform_filter(w_f, size=3, mode="nearest"), 1e-8)
            dil = binary_dilation(painted, iterations=1)
            canvas = np.where(painted, canvas, np.where(dil & (den > 1e-4), num / den, default_val))
            painted = dil
            w_f = painted.astype(np.float64)
        canvas = np.where(
            painted,
            uniform_filter(canvas * w_f, size=5, mode="nearest") / np.maximum(uniform_filter(w_f, size=5, mode="nearest"), 1e-8),
            default_val,
        )

    return isf._downsample_grid(canvas, tex_h, tex_w) if (gh, gw) != (tex_h, tex_w) else canvas


def scrub_ocular_painted_catchlights(
    eye_rgb_u8: np.ndarray,
    *,
    iris_uv_radius: float = 0.085,
    luma_thresh: float = 0.72,
    sat_thresh: float = 0.14,
) -> tuple[np.ndarray, dict[str, int]]:
    """Detect and radially inpaint painted specular catchlight blobs inside the pupil/iris UV disc."""
    arr = np.asarray(eye_rgb_u8, dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[2] < 3:
        _andon(f"expected (H, W, >=3) uint8 eye albedo, got {arr.shape}")
    h, w = arr.shape[:2]
    rgb_lin = isf.srgb_to_linear(arr[..., :3].astype(np.float64) / 255.0)
    y_lin = isf.compute_linear_luma(rgb_lin)
    s_hsv = isf.compute_hsv_saturation(rgb_lin)

    yy, xx = np.indices((h, w))
    u_x = (xx + 0.5) / float(w) - 0.5
    u_y = (yy + 0.5) / float(h) - 0.5
    u_r = np.hypot(u_x, u_y)

    in_iris = u_r <= float(iris_uv_radius)
    catch_mask = in_iris & (y_lin > float(luma_thresh)) & (s_hsv < float(sat_thresh))
    before_cnt = int(np.count_nonzero(catch_mask))
    if before_cnt == 0:
        return arr.copy(), {"painted_catchlight_texels_before": 0, "painted_catchlight_texels_after": 0}

    dil_catch = binary_dilation(catch_mask, iterations=max(2, int(round(min(h, w) * 0.004)))) & in_iris
    out_lin = rgb_lin.copy()

    # Radial annulus median replacement so pupil stays dark and iris stroma keeps exact radial fiber ring color
    n_rings = 24
    r_edges = np.linspace(0.0, float(iris_uv_radius) * 1.02, n_rings + 1)
    for ri in range(n_rings):
        ring_sel = (u_r >= r_edges[ri]) & (u_r < r_edges[ri + 1])
        bad_ring = ring_sel & dil_catch
        if not np.any(bad_ring):
            continue
        clean_ring = ring_sel & (~dil_catch)
        if np.count_nonzero(clean_ring) >= 8:
            med_col = np.median(rgb_lin[clean_ring], axis=0)
        else:
            clean_iris = in_iris & (~dil_catch)
            med_col = np.median(rgb_lin[clean_iris], axis=0) if np.any(clean_iris) else np.array([0.08, 0.05, 0.03])
        out_lin[bad_ring] = med_col[None, :]

    out_rgb_u8 = np.clip(np.round(isf.linear_to_srgb(out_lin) * 255.0), 0.0, 255.0).astype(np.uint8)
    if arr.shape[2] == 4:
        out_u8 = np.dstack([out_rgb_u8, arr[..., 3]])
    else:
        out_u8 = out_rgb_u8

    y_after = isf.compute_linear_luma(isf.srgb_to_linear(out_u8[..., :3].astype(np.float64) / 255.0))
    s_after = isf.compute_hsv_saturation(isf.srgb_to_linear(out_u8[..., :3].astype(np.float64) / 255.0))
    after_cnt = int(np.count_nonzero(in_iris & (y_after > float(luma_thresh)) & (s_after < float(sat_thresh))))
    return out_u8, {
        "painted_catchlight_texels_before": before_cnt,
        "painted_catchlight_texels_after": after_cnt,
    }


def measure_closed_mesh_winding_containment(
    query_pos: np.ndarray,
    shell_pos: np.ndarray,
    shell_tris: np.ndarray,
    *,
    threshold: float = 0.5,
    chunk_size: int = 256,
) -> dict[str, Any]:
    """Measure exact 3D closed-2-manifold containment via Van Oosterom-Strackee solid-angle winding numbers.

    For an outward-oriented closed 2-manifold (shell_pos, shell_tris), the generalized winding number
    w(p) = (1 / 4*pi) * sum_f solid_angle(p, f) equals +1.0 strictly inside and 0.0 strictly outside,
    unlike an axis-aligned bounding box proxy.
    """
    pts = np.asarray(query_pos, dtype=np.float64)
    sp = np.asarray(shell_pos, dtype=np.float64)
    st = np.asarray(shell_tris, dtype=np.int64)
    n_q = int(len(pts))
    if n_q == 0 or len(st) == 0:
        return {
            "query_count": n_q,
            "enclosed_count": 0,
            "enclosed_fraction": 0.0,
            "winding_min": 0.0,
            "winding_median": 0.0,
            "winding_max": 0.0,
            "winding_numbers": np.zeros(n_q, dtype=np.float64),
        }

    t0 = sp[st[:, 0]]  # (F, 3)
    t1 = sp[st[:, 1]]
    t2 = sp[st[:, 2]]
    wind = np.zeros(n_q, dtype=np.float64)
    inv_2pi = 1.0 / (2.0 * math.pi)

    step = max(1, int(chunk_size))
    for i0 in range(0, n_q, step):
        p_sub = pts[i0 : i0 + step, None, :]  # (C, 1, 3)
        a = t0[None, :, :] - p_sub  # (C, F, 3)
        b = t1[None, :, :] - p_sub
        c = t2[None, :, :] - p_sub
        la = np.linalg.norm(a, axis=-1)
        lb = np.linalg.norm(b, axis=-1)
        lc = np.linalg.norm(c, axis=-1)
        # det(a, b, c) = a . (b x c)
        bxc_x = b[..., 1] * c[..., 2] - b[..., 2] * c[..., 1]
        bxc_y = b[..., 2] * c[..., 0] - b[..., 0] * c[..., 2]
        bxc_z = b[..., 0] * c[..., 1] - b[..., 1] * c[..., 0]
        det = a[..., 0] * bxc_x + a[..., 1] * bxc_y + a[..., 2] * bxc_z
        ab = np.sum(a * b, axis=-1)
        bc = np.sum(b * c, axis=-1)
        ca = np.sum(c * a, axis=-1)
        denom = la * lb * lc + ab * lc + bc * la + ca * lb
        # 2 * atan2(det, denom) / (4 * pi) == atan2(det, denom) / (2 * pi)
        wind[i0 : i0 + step] = np.sum(np.arctan2(det, denom), axis=1) * inv_2pi

    enc_mask = wind >= float(threshold)
    enc_cnt = int(np.count_nonzero(enc_mask))
    return {
        "query_count": n_q,
        "enclosed_count": enc_cnt,
        "enclosed_fraction": round(float(enc_cnt) / float(n_q), 6),
        "winding_min": round(float(np.min(wind)), 6),
        "winding_median": round(float(np.median(wind)), 6),
        "winding_max": round(float(np.max(wind)), 6),
        "winding_numbers": wind,
    }


def build_two_layer_ocular_geometry(
    sclera_pos: np.ndarray,
    sclera_tris: np.ndarray,
    *,
    front_z_sign: float = 1.0,
    lid_rest_pos: np.ndarray | None = None,
    lid_blink_pos: np.ndarray | None = None,
    lid_tris: np.ndarray | None = None,
) -> dict[str, Any]:
    """Deform inner iris cap into a C1 concave bowl and synthesize a closed 2-manifold outer corneal dome.

    All dimensions scale covariantly with measured scleral equatorial radius R_e:
      - Limbus half-chord:       r_L    = 0.4650 * R_e
      - Corneal curvature:       R_c    = 0.6500 * R_e
      - Spherical corneal sag:   dz_sag = R_c - sqrt(R_c^2 - r_L^2) = 0.195825 * R_e
      - Concave iris dish depth: d_dish = 0.0450 * R_e
      - Total anterior chamber:  d_AC   = dz_sag + d_dish = 0.240825 * R_e
    """
    v = np.asarray(sclera_pos, dtype=np.float64)
    tris = np.asarray(sclera_tris, dtype=np.int64)
    z_sign = 1.0 if float(front_z_sign) >= 0.0 else -1.0

    cen = 0.5 * (v.min(axis=0) + v.max(axis=0))
    rel = v - cen[None, :]
    r_3d = np.linalg.norm(rel, axis=1)
    # Equatorial radius from equatorial belt |z_rel| <= 0.45 * median_r
    med_r = float(np.median(r_3d))
    eq_mask = np.abs(rel[:, 2]) <= 0.45 * med_r
    r_e = float(np.median(r_3d[eq_mask])) if np.count_nonzero(eq_mask) >= 12 else med_r

    r_limbus = 0.4650 * r_e
    r_cornea = 0.6500 * r_e
    z_limbus_rel = math.sqrt(max(r_e * r_e - r_limbus * r_limbus, 1e-12))
    dz_sag = r_cornea - math.sqrt(max(r_cornea * r_cornea - r_limbus * r_limbus, 0.0))
    d_dish = 0.0450 * r_e

    r_xy = np.hypot(rel[:, 0], rel[:, 1])
    z_rel_front = rel[:, 2] * z_sign
    is_anterior = z_rel_front > 0.0

    # 1. Inner mesh: recess anterior corneal cap (r_xy <= r_limbus) into a C1 quartic concave iris floor
    inner_pos = v.copy()
    in_cap = is_anterior & (r_xy <= r_limbus)
    if np.any(in_cap):
        u_cap = np.clip(r_xy[in_cap] / max(r_limbus, 1e-8), 0.0, 1.0)
        quartic = (1.0 - u_cap * u_cap) ** 2
        # Target axial plane transitions smoothly from existing scleral surface at r == r_limbus to concave dish floor
        z_sph_at_r = np.sqrt(np.maximum(r_e * r_e - r_xy[in_cap] ** 2, 0.0))
        z_dish_target = z_limbus_rel - d_dish * quartic
        # Blend weight equals 1.0 across central iris/pupil and vanishes with zero slope at r == r_limbus
        w_join = 1.0 - _quintic_step(0.78, 1.0, u_cap)
        z_new_rel = (1.0 - w_join) * z_rel_front[in_cap] + w_join * np.minimum(z_sph_at_r, z_dish_target)
        inner_pos[in_cap, 2] = cen[2] + z_sign * z_new_rel

    # 2. Check pointwise closed-blink eyelid clearance z_lid(r_i) - z_dome(r_i) >= 0.45 mm over central optical zone
    initial_bulge_scale = 1.0
    min_central_lid_above_limbus_m: float | None = None
    if lid_blink_pos is not None and len(lid_blink_pos) > 0:
        lb_rel = np.asarray(lid_blink_pos, dtype=np.float64) - cen[None, :]
        lb_rxy = np.hypot(lb_rel[:, 0], lb_rel[:, 1])
        lb_zf = lb_rel[:, 2] * z_sign
        central_lid = (lb_rxy <= 0.31 * r_e) & (lb_zf > 0.25 * r_e)
        if np.any(central_lid):
            r_lid_c = lb_rxy[central_lid]
            z_lid_c = lb_zf[central_lid]
            min_central_lid_above_limbus_m = float(np.min(z_lid_c - z_limbus_rel))
            # Unscaled corneal height above limbus plane at each eyelid vertex's own radial distance r_i
            dome_rise_at_r = np.maximum(
                np.sqrt(np.maximum(r_cornea * r_cornea - np.minimum(r_lid_c, r_cornea * 0.999) ** 2, 0.0))
                - math.sqrt(max(r_cornea * r_cornea - r_limbus * r_limbus, 0.0)),
                0.0,
            )
            significant = dome_rise_at_r > 1e-4
            if np.any(significant):
                avail_rise = np.maximum(0.0002, (z_lid_c[significant] - 0.00045) - z_limbus_rel)
                initial_bulge_scale = float(np.clip(np.min(avail_rise / dome_rise_at_r[significant]), 0.15, 1.0))

    # 3. Outer closed 2-manifold corneal-tear shell (isomorphic to closed sclera mesh)
    def _build_cornea_shell(tear_offset_m: float, b_scale: float) -> np.ndarray:
        u_dir = rel / np.maximum(r_3d[:, None], 1e-12)
        # Base closed envelope strictly outside inner_pos by tear_offset_m along outward radial rays
        base_shell = inner_pos + u_dir * float(tear_offset_m)
        # Ensure base_shell never sits inward of original sclera outside the recessed cap
        outer_base = np.where((~in_cap)[:, None], v + u_dir * float(tear_offset_m), base_shell)

        cornea_pos = outer_base.copy()
        dome_zone = is_anterior & (r_xy <= 1.06 * r_limbus)
        if np.any(dome_zone):
            r_sub = r_xy[dome_zone]
            z_base_f = (outer_base[dome_zone, 2] - cen[2]) * z_sign
            dome_curve = np.sqrt(np.maximum(r_cornea * r_cornea - np.minimum(r_sub, r_cornea * 0.999) ** 2, 0.0)) - math.sqrt(
                max(r_cornea * r_cornea - r_limbus * r_limbus, 0.0)
            )
            z_dome_f = (z_limbus_rel + float(tear_offset_m)) + float(b_scale) * np.maximum(dome_curve, 0.0)
            w_dome = 1.0 - _quintic_step(0.84 * r_limbus, 1.06 * r_limbus, r_sub)
            z_final_f = (1.0 - w_dome) * z_base_f + w_dome * np.maximum(z_base_f, z_dome_f)
            cornea_pos[dome_zone, 2] = cen[2] + z_sign * z_final_f
        return cornea_pos

    applied_tear_off = 0.00006  # 60 um physiologic tear film
    applied_bscale = initial_bulge_scale
    cornea_pos = _build_cornea_shell(applied_tear_off, applied_bscale)

    # Verify Clause F6 blink-vs-rest invariant if eyelid triangles are provided
    cornea_rest_hits = 0
    cornea_blink_hits = 0
    central_blink_hits = 0
    if lid_rest_pos is not None and lid_blink_pos is not None and lid_tris is not None and len(lid_tris) > 0:
        for attempt_tear, attempt_bscale in (
            (0.00006, initial_bulge_scale),
            (0.00002, initial_bulge_scale),
            (0.00001, initial_bulge_scale * 0.90),
            (0.00001, initial_bulge_scale * 0.75),
        ):
            cand_c = _build_cornea_shell(attempt_tear, attempt_bscale)
            r_hits = fmr._triangles_intersect_pair_sets(lid_rest_pos, lid_tris, cand_c, tris)
            b_hits = fmr._triangles_intersect_pair_sets(lid_blink_pos, lid_tris, cand_c, tris)
            tc = cand_c[tris].mean(axis=1) - cen[None, :]
            c_mask = (np.hypot(tc[:, 0], tc[:, 1]) <= 0.31 * r_e) & (tc[:, 2] * z_sign > 0.0)
            cb_hits = fmr._triangles_intersect_pair_sets(lid_blink_pos, lid_tris, cand_c, tris[c_mask]) if np.any(c_mask) else 0
            cornea_pos = cand_c
            applied_tear_off = float(attempt_tear)
            applied_bscale = float(attempt_bscale)
            cornea_rest_hits = int(r_hits)
            cornea_blink_hits = int(b_hits)
            central_blink_hits = int(cb_hits)
            if cb_hits == 0 and b_hits <= r_hits:
                break

    inner_nrm = fmr._compute_vertex_normals(inner_pos, tris)
    cornea_nrm = fmr._compute_vertex_normals(cornea_pos, tris)

    topo_inner = bhlw.check_closed_2_manifold(inner_pos, tris, weld_tol=1e-5)
    topo_cornea = bhlw.check_closed_2_manifold(cornea_pos, tris, weld_tol=1e-5)
    if not topo_cornea["closed_2_manifold"]:
        _andon(f"synthesized eye_cornea failed closed 2-manifold gate: {topo_cornea}")

    # Measure actual anterior chamber depth from pupil center (r_xy <= 0.14 * R_e, anterior)
    pupil_sel = is_anterior & (r_xy <= 0.14 * r_e)
    if np.any(pupil_sel):
        z_pupil_floor = float(np.median((inner_pos[pupil_sel, 2] - cen[2]) * z_sign))
        z_cornea_apex = float(np.max((cornea_pos[pupil_sel, 2] - cen[2]) * z_sign))
    else:
        z_pupil_floor = z_limbus_rel - d_dish
        z_cornea_apex = z_limbus_rel + applied_bscale * dz_sag
    ac_depth_m = max(0.0, z_cornea_apex - z_pupil_floor)

    # Exact closed-2-manifold solid-angle winding containment alongside legacy 5%-inset AABB diagnostic
    wind_rep = measure_closed_mesh_winding_containment(inner_pos, cornea_pos, tris, threshold=0.5)
    c_lo = cornea_pos.min(axis=0)
    c_hi = cornea_pos.max(axis=0)
    pad = 0.05 * (c_hi - c_lo)
    enclosed_aabb_5pct = int(np.sum(np.all((inner_pos > (c_lo + pad)[None, :]) & (inner_pos < (c_hi - pad)[None, :]), axis=1)))

    return {
        "inner_pos": inner_pos.astype(np.float32),
        "inner_nrm": inner_nrm.astype(np.float32),
        "cornea_pos": cornea_pos.astype(np.float32),
        "cornea_nrm": cornea_nrm.astype(np.float32),
        "center_m": [round(float(x), 6) for x in cen],
        "equatorial_radius_mm": round(r_e * 1000.0, 4),
        "limbus_radius_mm": round(r_limbus * 1000.0, 4),
        "cornea_curvature_radius_mm": round(r_cornea * 1000.0, 4),
        "cornea_unclamped_sag_mm": round(dz_sag * 1000.0, 4),
        "cornea_initial_bulge_scale": round(initial_bulge_scale, 5),
        "cornea_applied_bulge_scale": round(applied_bscale, 5),
        "cornea_tear_offset_mm": round(applied_tear_off * 1000.0, 4),
        "min_central_blink_lid_above_limbus_mm": (
            None if min_central_lid_above_limbus_m is None else round(min_central_lid_above_limbus_m * 1000.0, 4)
        ),
        "cornea_sag_mm": round(dz_sag * applied_bscale * 1000.0, 4),
        "iris_dish_recess_mm": round(d_dish * 1000.0, 4),
        "anterior_chamber_depth_mm": round(ac_depth_m * 1000.0, 4),
        "inner_closed_2_manifold": bool(topo_inner["closed_2_manifold"]),
        "cornea_closed_2_manifold": bool(topo_cornea["closed_2_manifold"]),
        "cornea_open_boundary_edges": int(topo_cornea["open_boundary_edges"]),
        "cornea_nonmanifold_edges": int(topo_cornea["nonmanifold_edges"]),
        "inner_vertex_total": int(len(inner_pos)),
        "enclosed_inner_vertices": int(wind_rep["enclosed_count"]),
        "enclosed_inner_vertices_winding": int(wind_rep["enclosed_count"]),
        "winding_enclosed_fraction": float(wind_rep["enclosed_fraction"]),
        "winding_number_min": float(wind_rep["winding_min"]),
        "enclosed_inner_vertices_aabb_inset5pct": enclosed_aabb_5pct,
        "cornea_rest_intersections": cornea_rest_hits,
        "cornea_blink_intersections": cornea_blink_hits,
        "cornea_central_blink_intersections": central_blink_hits,
    }


def _compute_orthonormal_tangents(
    pos: np.ndarray,
    nrm: np.ndarray,
    uv: np.ndarray,
    tris: np.ndarray,
) -> np.ndarray:
    """Compute unit VEC4 MikkTSpace-compatible orthonormal tangents (T.xyz, w in {-1, +1}) without vertex splitting."""
    p = np.asarray(pos, dtype=np.float64)
    n = np.asarray(nrm, dtype=np.float64)
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    u = np.asarray(uv, dtype=np.float64)
    f = np.asarray(tris, dtype=np.int64)

    tan1 = np.zeros_like(p)
    tan2 = np.zeros_like(p)
    if len(f) > 0:
        p0, p1, p2 = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
        # v_opengl = 1.0 - v_gltf per mikktspace_tangents.py
        u0x, u0y = u[f[:, 0], 0], 1.0 - u[f[:, 0], 1]
        u1x, u1y = u[f[:, 1], 0], 1.0 - u[f[:, 1], 1]
        u2x, u2y = u[f[:, 2], 0], 1.0 - u[f[:, 2], 1]

        dp1 = p1 - p0
        dp2 = p2 - p0
        du1, dv1 = u1x - u0x, u1y - u0y
        du2, dv2 = u2x - u0x, u2y - u0y
        det = du1 * dv2 - du2 * dv1
        inv_det = np.where(np.abs(det) > 1e-12, 1.0 / np.where(np.abs(det) > 1e-12, det, 1.0), 0.0)
        sdir = (dv2[:, None] * dp1 - dv1[:, None] * dp2) * inv_det[:, None]
        tdir = (du1[:, None] * dp2 - du2[:, None] * dp1) * inv_det[:, None]
        for k in range(3):
            np.add.at(tan1, f[:, k], sdir)
            np.add.at(tan2, f[:, k], tdir)

    # Gram-Schmidt orthogonalize T against N
    t_ortho = tan1 - n * np.sum(n * tan1, axis=1, keepdims=True)
    t_len = np.linalg.norm(t_ortho, axis=1)
    deg = t_len < 1e-8
    if np.any(deg):
        up = np.where(np.abs(n[:, 1:2]) < 0.95, np.array([[0.0, 1.0, 0.0]]), np.array([[1.0, 0.0, 0.0]]))
        fb = np.cross(up, n)
        t_ortho[deg] = fb[deg]
        t_len = np.maximum(np.linalg.norm(t_ortho, axis=1), 1e-12)
    t_unit = t_ortho / t_len[:, None]
    w_sign = np.where(np.sum(np.cross(n, t_unit) * tan2, axis=1) < 0.0, -1.0, 1.0)
    return np.concatenate([t_unit, w_sign[:, None]], axis=1).astype(np.float32)


def _discover_skin_material_indices(
    doc: dict[str, Any],
    explicit_csv: str | None = None,
) -> list[int]:
    materials = doc.get("materials") or []
    if explicit_csv:
        wanted = {s.strip().lower() for s in explicit_csv.split(",") if s.strip()}
        found = [
            i
            for i, m in enumerate(materials)
            if str(m.get("name") or "").lower() in wanted or str(i) in wanted
        ]
        if not found:
            _andon(f"no materials matched --skin-materials {explicit_csv!r}")
        return found

    # 1. Check asset.extras.material_domains_v1 if segment_3d_materials ran with --split-primitives
    dom_ext = ((doc.get("asset") or {}).get("extras") or {}).get("material_domains_v1")
    dom_mats: set[int] = set()
    if isinstance(dom_ext, dict):
        for m_entry in dom_ext.get("meshes") or []:
            for p_entry in m_entry.get("primitives") or []:
                if p_entry.get("dominant_domain") == "skin" and float(p_entry.get("dominant_share", 0.0)) >= 0.70:
                    mi = int(m_entry.get("mesh_index", -1))
                    pi = int(p_entry.get("primitive_index", -1))
                    meshes = doc.get("meshes") or []
                    if 0 <= mi < len(meshes) and 0 <= pi < len(meshes[mi].get("primitives") or []):
                        mat_id = meshes[mi]["primitives"][pi].get("material")
                        if mat_id is not None:
                            dom_mats.add(int(mat_id))

    # 2. Match explicit facial/head skin material names while excluding outfit/hair/oral/ocular
    mat_to_mesh_names: dict[int, list[str]] = {}
    for m_obj in doc.get("meshes") or []:
        mn = str(m_obj.get("name") or "").lower()
        for pr in m_obj.get("primitives") or []:
            if pr.get("material") is not None:
                mat_to_mesh_names.setdefault(int(pr["material"]), []).append(mn)

    for mi, mat in enumerate(materials):
        mname = str(mat.get("name") or "").lower()
        joined = mname + " " + " ".join(mat_to_mesh_names.get(mi, []))
        if any(ex in mname for ex in SKIN_EXCLUDE_TOKENS):
            continue
        if any(tok in mname for tok in SKIN_NAME_TOKENS) or (
            "headskin" in joined and not any(ex in mname for ex in SKIN_EXCLUDE_TOKENS)
        ):
            dom_mats.add(mi)

    return sorted(dom_mats)


def _ensure_extension_used(doc: dict[str, Any], ext_name: str) -> None:
    used = list(doc.get("extensionsUsed") or [])
    if ext_name not in used:
        used.append(ext_name)
    doc["extensionsUsed"] = used


def _append_texture(doc: dict[str, Any], bin_buf: bytearray, pil_im: Image.Image, name: str, sampler: int | None = None) -> int:
    im_idx = isf._append_png_image(doc, bin_buf, pil_im, name)
    texs = doc.setdefault("textures", [])
    t_idx = len(texs)
    t_obj: dict[str, Any] = {"source": im_idx}
    if sampler is not None:
        t_obj["sampler"] = int(sampler)
    texs.append(t_obj)
    return t_idx


def upgrade_glb_biophysical_skin_and_eyes(
    in_glb: Path | str,
    out_glb: Path | str | None,
    *,
    skin_materials_csv: str | None = None,
    delight_face: bool = True,
    upgrade_eyes: bool = True,
    clamp_nyquist: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply Slice 3 translucent-skin extensions, Nyquist 478-landmark pores, and closed two-layer refractive eyes."""
    in_p = Path(in_glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")

    doc, orig_bin = gc.read_glb_raw(in_p)
    bin_buf = bytearray(orig_bin)
    materials = doc.setdefault("materials", [])
    meshes = doc.get("meshes") or []
    nodes = doc.get("nodes") or []
    textures = doc.setdefault("textures", [])

    bdoc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1")
    front_str = str(((bdoc or {}).get("coordinates") or {}).get("front_axis", "+Z"))
    front_z_sign = -1.0 if front_str.startswith("-") else 1.0

    # Snapshot SHA-256 of non-target attributes (HeadSkin POSITION + morphs, Lacrimal morphs, HeroBody cloth pins)
    def _accessor_sha256(acc_idx: int) -> str:
        arr = mkt.read_accessor_array(doc, bytes(bin_buf), int(acc_idx))
        return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()

    pre_hashes: dict[str, str] = {}
    for mi, m_obj in enumerate(meshes):
        mn = str(m_obj.get("name") or "")
        for pi, pr in enumerate(m_obj.get("primitives") or []):
            at = pr.get("attributes") or {}
            if mn in ("HeadSkin", "M_LacrimalFluid", "HeroBody"):
                for ak in ("POSITION", "_CLOTH_PIN", "_WIND_WEIGHT"):
                    if ak in at:
                        pre_hashes[f"mesh{mi}_prim{pi}_{ak}"] = _accessor_sha256(int(at[ak]))
                for ti, tgt in enumerate(pr.get("targets") or []):
                    if "POSITION" in tgt:
                        pre_hashes[f"mesh{mi}_prim{pi}_tgt{ti}_POSITION"] = _accessor_sha256(int(tgt["POSITION"]))

    skin_mat_indices = _discover_skin_material_indices(doc, skin_materials_csv)

    # Collect welded 3D skin shell triangles across all discovered skin primitives for 3D chord thickness
    skin_shell_pos_list: list[np.ndarray] = []
    skin_shell_tri_list: list[np.ndarray] = []
    v_off_shell = 0
    for m_obj in meshes:
        for pr in m_obj.get("primitives") or []:
            at = pr.get("attributes") or {}
            if pr.get("material") in skin_mat_indices and "POSITION" in at:
                p_s = cp.read_accessor(doc, orig_bin, int(at["POSITION"])).astype(np.float64)
                f_s = cp._prim_faces(doc, orig_bin, pr, len(p_s))
                if len(f_s) > 0:
                    skin_shell_pos_list.append(p_s)
                    skin_shell_tri_list.append(f_s + v_off_shell)
                    v_off_shell += len(p_s)

    shell_pos_all = np.vstack(skin_shell_pos_list) if skin_shell_pos_list else np.zeros((0, 3), dtype=np.float64)
    shell_tri_all = np.vstack(skin_shell_tri_list) if skin_shell_tri_list else np.zeros((0, 3), dtype=np.int64)

    skin_reports: list[dict[str, Any]] = []
    for mat_idx in skin_mat_indices:
        mat = materials[mat_idx]
        mat_name = str(mat.get("name") or f"skin_{mat_idx}")
        pbr = mat.setdefault("pbrMetallicRoughness", {})

        # Gather all primitives referencing mat_idx
        prim_chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        union_pos_list: list[np.ndarray] = []
        union_tri_list: list[np.ndarray] = []
        u_off = 0
        for m_obj in meshes:
            for pr in m_obj.get("primitives") or []:
                if pr.get("material") != mat_idx:
                    continue
                at = pr.get("attributes") or {}
                if "POSITION" not in at:
                    continue
                p_arr = cp.read_accessor(doc, orig_bin, int(at["POSITION"])).astype(np.float64)
                f_arr = cp._prim_faces(doc, orig_bin, pr, len(p_arr))
                if len(f_arr) > 0:
                    union_pos_list.append(p_arr)
                    union_tri_list.append(f_arr + u_off)
                    u_off += len(p_arr)
                if "TEXCOORD_0" in at and len(f_arr) > 0:
                    uv_arr = cp.read_accessor(doc, orig_bin, int(at["TEXCOORD_0"])).astype(np.float64)
                    prim_chunks.append((p_arr, uv_arr, f_arr))

        if not union_pos_list or not prim_chunks:
            continue

        topo = bhlw.check_closed_2_manifold(np.vstack(union_pos_list), np.vstack(union_tri_list), weld_tol=1e-5)
        is_closed_2m = bool(topo["closed_2_manifold"])

        # Decode or synthesize baseColorTexture
        bc_ref = pbr.get("baseColorTexture")
        bc_im_idx = isf._resolve_tex_image(doc, bc_ref)
        sampler_idx: int | None = None
        if isinstance(bc_ref, dict) and "index" in bc_ref:
            sampler_idx = textures[int(bc_ref["index"])].get("sampler")
        if bc_im_idx is not None:
            pil_bc, _ = isf._decode_glb_image(doc, orig_bin, bc_im_idx)
            rgb_u8 = np.asarray(pil_bc.convert("RGB"), dtype=np.uint8)
        else:
            bcf = pbr.get("baseColorFactor") or [0.76, 0.56, 0.46, 1.0]
            rgb_u8 = np.tile(
                np.clip(np.round(np.asarray(bcf[:3], dtype=np.float64) * 255.0), 0, 255).astype(np.uint8)[None, None, :],
                (512, 512, 1),
            )
        tex_h, tex_w = rgb_u8.shape[:2]

        # UV-Jacobian px/mm & valid UV chart mask
        px_per_mm, uv_valid = rasterize_uv_jacobian_px_per_mm(prim_chunks, tex_h, tex_w)
        non_black = np.max(rgb_u8, axis=-1) > 0
        if np.any(non_black):
            uv_valid = uv_valid & non_black
        valid_d = px_per_mm[uv_valid & (px_per_mm > 0.0)]
        med_px_mm = float(np.median(valid_d)) if valid_d.size > 0 else 4.0
        p10_px_mm = float(np.percentile(valid_d, 10.0)) if valid_d.size > 0 else med_px_mm
        p90_px_mm = float(np.percentile(valid_d, 90.0)) if valid_d.size > 0 else med_px_mm

        # Decode or bake 3D geometric AO
        mr_ref = pbr.get("metallicRoughnessTexture")
        mr_im_idx = isf._resolve_tex_image(doc, mr_ref)
        if mr_im_idx is not None:
            pil_mr, _ = isf._decode_glb_image(doc, orig_bin, mr_im_idx)
            orm_u8 = np.asarray(pil_mr.resize((tex_w, tex_h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.uint8)
        else:
            r_init = int(round(np.clip(float(pbr.get("roughnessFactor", 0.52)), 0.05, 1.0) * 255.0))
            orm_u8 = np.dstack(
                [
                    np.full((tex_h, tex_w), 255, dtype=np.uint8),
                    np.full((tex_h, tex_w), r_init, dtype=np.uint8),
                    np.zeros((tex_h, tex_w), dtype=np.uint8),
                ]
            )

        ao_01 = orm_u8[..., 0].astype(np.float64) / 255.0
        if float(np.std(ao_01[uv_valid])) < 1e-3:
            ao_baked = isf.compute_3d_horizon_ao_uv(doc, orig_bin, {mat_idx}, tex_h, tex_w)
            if ao_baked is not None:
                ao_01 = ao_baked

        # Step 1: Follicle- & AO-guarded facial delighting (F3 arm)
        delight_stats: dict[str, Any] | None = None
        if delight_face:
            foll_zone = isf.build_facial_follicle_zone_mask_uv(doc, orig_bin, {mat_idx}, tex_h, tex_w)
            rgb_u8, _, _, delight_stats = isf.delight_conductor_aware(
                rgb_u8,
                metallic_01=np.zeros((tex_h, tex_w), dtype=np.float64),
                ao_01=ao_01,
                valid_mask=uv_valid,
                follicle_zone_01=foll_zone,
                facial_follicle_guard=True,
                preset="auto_2027",
            )

        # Step 2: 3D thin-tissue chord thickness & diffuse-transmission map
        thick_chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        thin_weights_sample: list[np.ndarray] = []
        thick_weights_sample: list[np.ndarray] = []
        for p_c, uv_c, f_c in prim_chunks:
            d_m = compute_3d_thin_tissue_thickness_m(
                p_c,
                f_c,
                shell_pos_all if len(shell_pos_all) > 0 else p_c,
                shell_tri_all if len(shell_tri_all) > 0 else f_c,
            )
            t_w = thickness_m_to_transmittance_01(d_m)
            thick_chunks.append((uv_c, f_c, t_w))
            thin_sel = d_m <= 0.012
            thick_sel = d_m >= 0.040
            if np.any(thin_sel):
                thin_weights_sample.append(t_w[thin_sel])
            if np.any(thick_sel):
                thick_weights_sample.append(t_w[thick_sel])

        trans_01 = np.clip(_rasterize_vertex_scalar_uv(thick_chunks, tex_h, tex_w, default_val=0.04), 0.0, 1.0)
        thin_med = float(np.median(np.concatenate(thin_weights_sample))) if thin_weights_sample else float(np.percentile(trans_01[uv_valid], 95))
        thick_med = float(np.median(np.concatenate(thick_weights_sample))) if thick_weights_sample else float(np.percentile(trans_01[uv_valid], 20))

        # Step 3: UV-Jacobian Nyquist-clamped 478-landmark micro-relief & RNM normal composition
        zone_maps = build_478_skin_zone_maps_uv(doc, orig_bin, {mat_idx}, tex_h, tex_w)
        yy, xx = np.indices((tex_h, tex_w))
        d_ref = max(med_px_mm, 0.25)
        x_mm = xx.astype(np.float64) / d_ref
        y_mm = yy.astype(np.float64) / d_ref
        micro_h_mm, pore_cavity = evaluate_skin_micro_height_mm(
            x_mm,
            y_mm,
            px_per_mm,
            zone_maps,
            clamp_nyquist=clamp_nyquist,
        )
        micro_nrm = height_mm_to_opengl_normal(micro_h_mm, px_per_mm, valid_mask=uv_valid, slope_scale=1.0)

        nrm_ref = mat.get("normalTexture")
        nrm_im_idx = isf._resolve_tex_image(doc, nrm_ref)
        if nrm_im_idx is not None:
            pil_nrm, _ = isf._decode_glb_image(doc, orig_bin, nrm_im_idx)
            macro_nrm_u8 = np.asarray(pil_nrm.resize((tex_w, tex_h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.uint8)
            macro_nrm = decode_normal_u8(macro_nrm_u8)
        else:
            macro_nrm = np.dstack(
                [
                    np.zeros((tex_h, tex_w), dtype=np.float64),
                    np.zeros((tex_h, tex_w), dtype=np.float64),
                    np.ones((tex_h, tex_w), dtype=np.float64),
                ]
            )
        rnm_nrm = compose_rnm_normals(macro_nrm, micro_nrm)
        rnm_u8 = encode_normal_u8(rnm_nrm)

        # Subtle Nyquist-gated hemoglobin/melanin chromophore micro-variation (<= 1.6% linear delta)
        rgb_lin = isf.srgb_to_linear(rgb_u8.astype(np.float64) / 255.0)
        chrom_gain = nyquist_band_gain(0.85, px_per_mm) if clamp_nyquist else 1.0
        hemo_wave = np.sin(2.0 * math.pi * x_mm / 1.45) * np.cos(2.0 * math.pi * y_mm / 1.65)
        chrom_mod = chrom_gain * 0.014 * hemo_wave * zone_maps["nose_cheek_pores"]
        rgb_lin[..., 0] = np.clip(rgb_lin[..., 0] * (1.0 + chrom_mod), 0.0, 1.0)
        rgb_lin[..., 1] = np.clip(rgb_lin[..., 1] * (1.0 - 0.35 * chrom_mod), 0.0, 1.0)
        rgb_lin[..., 2] = np.clip(rgb_lin[..., 2] * (1.0 - 0.45 * chrom_mod), 0.0, 1.0)
        final_bc_u8 = np.where(
            uv_valid[..., None],
            np.clip(np.round(isf.linear_to_srgb(rgb_lin) * 255.0), 0, 255).astype(np.uint8),
            rgb_u8,
        )

        # Calibrated skin ORM: R = 3D AO * pore micro-AO, G = base roughness + pore cavity broadening, B = 0
        raw_rough = orm_u8[..., 1].astype(np.float64) / 255.0
        sebum = zone_maps["sebum_clearcoat"]
        target_rough = np.clip(0.54 - 0.14 * sebum + 0.07 * pore_cavity, 0.34, 0.68)
        blended_rough = np.where(uv_valid, 0.45 * np.clip(raw_rough, 0.30, 0.72) + 0.55 * target_rough, raw_rough)
        ao_combined = np.clip(ao_01 * (1.0 - 0.14 * pore_cavity), 0.12, 1.0)
        final_orm_u8 = np.dstack(
            [
                np.clip(np.round(ao_combined * 255.0), 0, 255).astype(np.uint8),
                np.clip(np.round(blended_rough * 255.0), 0, 255).astype(np.uint8),
                np.zeros((tex_h, tex_w), dtype=np.uint8),
            ]
        )

        # Specular micro-occlusion texture (RGBA: RGB=255 neutral dielectric Fresnel, A=cavity occlusion)
        spec_occ_a = np.clip(np.round((1.0 - 0.52 * pore_cavity) * 255.0), 96, 255).astype(np.uint8)
        spec_rgba_u8 = np.dstack([np.full((tex_h, tex_w, 3), 255, dtype=np.uint8), spec_occ_a])

        # Sebaceous clearcoat weight texture (RGB grayscale)
        cc_u8 = np.clip(np.round(sebum * 255.0), 0, 255).astype(np.uint8)
        cc_rgb_u8 = np.dstack([cc_u8, cc_u8, cc_u8])

        # Diffuse transmission texture (RGBA: RGB=warm blood tint, A=3D thin-tissue transmittance)
        dt_a = np.clip(np.round(trans_01 * 255.0), 0, 255).astype(np.uint8)
        dt_rgba_u8 = np.dstack(
            [
                np.full((tex_h, tex_w), 232, dtype=np.uint8),
                np.full((tex_h, tex_w), 72, dtype=np.uint8),
                np.full((tex_h, tex_w), 48, dtype=np.uint8),
                dt_a,
            ]
        )

        bc_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(final_bc_u8, mode="RGB"), f"{mat_name}_skin2027_bc", sampler_idx)
        orm_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(final_orm_u8, mode="RGB"), f"{mat_name}_skin2027_orm", sampler_idx)
        nrm_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(rnm_u8, mode="RGB"), f"{mat_name}_skin2027_nrm", sampler_idx)
        spec_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(spec_rgba_u8, mode="RGBA"), f"{mat_name}_skin2027_spec", sampler_idx)
        cc_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(cc_rgb_u8, mode="RGB"), f"{mat_name}_skin2027_clearcoat", sampler_idx)
        dt_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(dt_rgba_u8, mode="RGBA"), f"{mat_name}_skin2027_difftrans", sampler_idx)

        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["baseColorTexture"] = {"index": bc_tex_idx}
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 1.0
        pbr["metallicRoughnessTexture"] = {"index": orm_tex_idx}
        mat["occlusionTexture"] = {"index": orm_tex_idx, "strength": 1.0}
        mat["normalTexture"] = {"index": nrm_tex_idx, "scale": 1.0}

        exts = dict(mat.get("extensions") or {})
        # Forbidden on skin: Draft KHR_materials_subsurface and glass KHR_materials_transmission
        exts.pop("KHR_materials_subsurface", None)
        exts.pop("KHR_materials_transmission", None)

        exts["KHR_materials_ior"] = {"ior": 1.40}
        exts["KHR_materials_specular"] = {
            "specularFactor": 0.88,
            "specularColorFactor": [1.0, 1.0, 1.0],
            "specularTexture": {"index": spec_tex_idx},
        }
        exts["KHR_materials_clearcoat"] = {
            "clearcoatFactor": 0.24,
            "clearcoatTexture": {"index": cc_tex_idx},
            "clearcoatRoughnessFactor": 0.24,
        }
        exts["KHR_materials_diffuse_transmission"] = {
            "diffuseTransmissionFactor": 0.38,
            "diffuseTransmissionColorFactor": [0.88, 0.24, 0.15],
            "diffuseTransmissionTexture": {"index": dt_tex_idx},
        }

        for req_ext in (
            "KHR_materials_ior",
            "KHR_materials_specular",
            "KHR_materials_clearcoat",
            "KHR_materials_diffuse_transmission",
        ):
            _ensure_extension_used(doc, req_ext)

        # Gate S3 invariant: emit KHR_materials_volume iff target surface union is a closed 2-manifold
        if is_closed_2m:
            thick_g = np.clip(np.round((1.0 - trans_01) * 255.0), 8, 255).astype(np.uint8)
            vol_rgb = np.dstack([thick_g, thick_g, thick_g])
            vol_tex_idx = _append_texture(doc, bin_buf, Image.fromarray(vol_rgb, mode="RGB"), f"{mat_name}_skin2027_volthick", sampler_idx)
            exts["KHR_materials_volume"] = {
                "thicknessFactor": 0.018,
                "thicknessTexture": {"index": vol_tex_idx},
                "attenuationDistance": 0.008,
                "attenuationColor": [0.88, 0.28, 0.20],
            }
            _ensure_extension_used(doc, "KHR_materials_volume")
            vol_attached = True
            vol_reason = None
        else:
            exts.pop("KHR_materials_volume", None)
            vol_attached = False
            vol_reason = "open_primitive_boundary"

        mat["extensions"] = exts
        mat_extras = dict(mat.get("extras") or {})
        mat_extras["facet_sss"] = {
            "schema": "facet_sss_v1",
            "requires_engine_hook": True,
            "approximation_profile": "artist_calibrated_gltf2_translucent_skin",
            "subsurface_radius_mm": [3.67, 1.37, 0.68],
            "subsurface_scale_m": 0.001,
            "subsurface_weight": 0.35,
            "subsurface_ior": 1.40,
            "subsurface_anisotropy": 0.80,
            "closed_2_manifold": is_closed_2m,
            "volume_omitted_reason": vol_reason,
        }
        mat["extras"] = mat_extras

        # Ensure TANGENT (VEC4) exists on every upgraded skin primitive
        for m_obj in meshes:
            for pr in m_obj.get("primitives") or []:
                if pr.get("material") != mat_idx:
                    continue
                at = pr.get("attributes") or {}
                if "TANGENT" not in at and "POSITION" in at and "NORMAL" in at and "TEXCOORD_0" in at:
                    p_a = cp.read_accessor(doc, bytes(bin_buf), int(at["POSITION"]))
                    n_a = cp.read_accessor(doc, bytes(bin_buf), int(at["NORMAL"]))
                    u_a = cp.read_accessor(doc, bytes(bin_buf), int(at["TEXCOORD_0"]))
                    f_a = cp._prim_faces(doc, bytes(bin_buf), pr, len(p_a))
                    t_a = _compute_orthonormal_tangents(p_a, n_a, u_a, f_a)
                    at["TANGENT"] = mkt.append_accessor_array(doc, bin_buf, t_a, "VEC4", mkt.COMP_FLOAT, target=34962)

        skin_reports.append(
            {
                "material_index": mat_idx,
                "material_name": mat_name,
                "resolution": [int(tex_w), int(tex_h)],
                "closed_2_manifold": is_closed_2m,
                "open_boundary_edges": int(topo["open_boundary_edges"]),
                "volume_attached": vol_attached,
                "volume_omitted_reason": vol_reason,
                "px_per_mm_p10": round(p10_px_mm, 4),
                "px_per_mm_p50": round(med_px_mm, 4),
                "px_per_mm_p90": round(p90_px_mm, 4),
                "thin_tissue_transmittance_median": round(thin_med, 5),
                "thick_tissue_transmittance_median": round(thick_med, 5),
                "thin_to_thick_ratio": round(thin_med / max(thick_med, 1e-5), 4),
                "delighting": delight_stats,
            }
        )

    # Step 4: Closed Two-Layer Refractive Cornea (IOR = 1.376) + Concave Iris/Sclera Bowl
    eye_reports: list[dict[str, Any]] = []
    if upgrade_eyes:
        # Locate eyelid triangles + blink deltas on HeadSkin (if rigged) for Clause F6 clearance enforcement
        lid_rest_pos: np.ndarray | None = None
        lid_blink_pos: np.ndarray | None = None
        lid_tris: np.ndarray | None = None
        for m_obj in meshes:
            t_names = list((m_obj.get("extras") or {}).get("targetNames") or [])
            if "blink_l" in t_names and "blink_r" in t_names:
                bl_i = t_names.index("blink_l")
                br_i = t_names.index("blink_r")
                p_parts, b_parts, f_parts = [], [], []
                off_l = 0
                for pr in m_obj.get("primitives") or []:
                    at = pr.get("attributes") or {}
                    tgts = pr.get("targets") or []
                    if "POSITION" not in at or max(bl_i, br_i) >= len(tgts):
                        continue
                    mi_c = pr.get("material")
                    mn_c = str(materials[int(mi_c)].get("name") or "").lower() if mi_c is not None else ""
                    if any(tok in mn_c for tok in ("mouth", "cavity", "oral")):
                        continue
                    pv = cp.read_accessor(doc, bytes(bin_buf), int(at["POSITION"])).astype(np.float64)
                    fv = cp._prim_faces(doc, bytes(bin_buf), pr, len(pv))
                    dbl = cp.read_accessor(doc, bytes(bin_buf), int(tgts[bl_i]["POSITION"])).astype(np.float64)
                    dbr = cp.read_accessor(doc, bytes(bin_buf), int(tgts[br_i]["POSITION"])).astype(np.float64)
                    l_m = (np.linalg.norm(dbl, axis=1) > 1e-4) | (np.linalg.norm(dbr, axis=1) > 1e-4)
                    if np.any(l_m) and len(fv) > 0:
                        f_sel = fv[np.any(l_m[fv], axis=1)]
                        if len(f_sel) > 0:
                            p_parts.append(pv)
                            b_parts.append(pv + dbl + dbr)
                            f_parts.append(f_sel + off_l)
                            off_l += len(pv)
                if p_parts and f_parts:
                    lid_rest_pos = np.vstack(p_parts)
                    lid_blink_pos = np.vstack(b_parts)
                    lid_tris = np.vstack(f_parts)
                break

        # Find nodes referencing eyeball meshes
        eye_targets: list[tuple[int, int]] = []
        for ni, nd in enumerate(nodes):
            if "mesh" not in nd:
                continue
            mi = int(nd["mesh"])
            m_low = str(meshes[mi].get("name") or nd.get("name") or "").lower()
            if any(tok in m_low for tok in EYE_MESH_TOKENS) and "cornea" not in m_low:
                eye_targets.append((ni, mi))

        scrubbed_img_cache: dict[int, tuple[int, dict[str, int]]] = {}
        scenes = doc.get("scenes") or []
        active_scene = scenes[int(doc.get("scene", 0))] if scenes else None
        parent_of: dict[int, int] = {}
        for p_idx, p_nd in enumerate(nodes):
            for ch in p_nd.get("children") or []:
                parent_of[int(ch)] = p_idx

        for src_node_idx, eye_mesh_idx in eye_targets:
            eye_mesh = meshes[eye_mesh_idx]
            if not (eye_mesh.get("primitives") or []):
                continue
            e_prim = eye_mesh["primitives"][0]
            e_at = e_prim.get("attributes") or {}
            if "POSITION" not in e_at:
                continue
            e_pos = cp.read_accessor(doc, bytes(bin_buf), int(e_at["POSITION"])).astype(np.float64)
            e_tris = cp._prim_faces(doc, bytes(bin_buf), e_prim, len(e_pos))
            e_uv = (
                cp.read_accessor(doc, bytes(bin_buf), int(e_at["TEXCOORD_0"])).astype(np.float64)
                if "TEXCOORD_0" in e_at
                else np.full((len(e_pos), 2), 0.5, dtype=np.float64)
            )

            ocular = build_two_layer_ocular_geometry(
                e_pos,
                e_tris,
                front_z_sign=front_z_sign,
                lid_rest_pos=lid_rest_pos,
                lid_blink_pos=lid_blink_pos,
                lid_tris=lid_tris,
            )

            # Update inner iris/sclera primitive geometry & tangents in place
            e_at["POSITION"] = mkt.append_accessor_array(
                doc, bin_buf, ocular["inner_pos"], "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True
            )
            e_at["NORMAL"] = mkt.append_accessor_array(
                doc, bin_buf, ocular["inner_nrm"], "VEC3", mkt.COMP_FLOAT, target=34962
            )
            if "TEXCOORD_0" in e_at:
                inner_tan = _compute_orthonormal_tangents(ocular["inner_pos"], ocular["inner_nrm"], e_uv, e_tris)
                e_at["TANGENT"] = mkt.append_accessor_array(
                    doc, bin_buf, inner_tan, "VEC4", mkt.COMP_FLOAT, target=34962
                )

            # Upgrade inner iris/sclera material: strip painted catchlights & remove clearcoat
            catch_stats = {"painted_catchlight_texels_before": 0, "painted_catchlight_texels_after": 0}
            inner_mat_idx = e_prim.get("material")
            if inner_mat_idx is not None and 0 <= int(inner_mat_idx) < len(materials):
                imat = materials[int(inner_mat_idx)]
                ipbr = imat.setdefault("pbrMetallicRoughness", {})
                ibc_ref = ipbr.get("baseColorTexture")
                ibc_im = isf._resolve_tex_image(doc, ibc_ref)
                if ibc_im is not None:
                    if ibc_im not in scrubbed_img_cache:
                        pil_eye, _ = isf._decode_glb_image(doc, orig_bin, ibc_im)
                        eye_u8 = np.asarray(pil_eye.convert("RGB"), dtype=np.uint8)
                        scrub_u8, c_st = scrub_ocular_painted_catchlights(eye_u8)
                        s_tex = _append_texture(
                            doc,
                            bin_buf,
                            Image.fromarray(scrub_u8, mode="RGB"),
                            f"{imat.get('name', 'eye')}_iris_nocatch",
                            textures[int(ibc_ref["index"])].get("sampler") if isinstance(ibc_ref, dict) else None,
                        )
                        scrubbed_img_cache[ibc_im] = (s_tex, c_st)
                    s_tex_idx, catch_stats = scrubbed_img_cache[ibc_im]
                    ipbr["baseColorTexture"] = {"index": s_tex_idx}
                ipbr["metallicFactor"] = 0.0
                if "metallicRoughnessTexture" not in ipbr:
                    ipbr["roughnessFactor"] = 0.46
                iexts = dict(imat.get("extensions") or {})
                iexts.pop("KHR_materials_clearcoat", None)
                iexts["KHR_materials_ior"] = {"ior": 1.376}
                iexts["KHR_materials_specular"] = {"specularFactor": 0.22}
                imat["extensions"] = iexts
                _ensure_extension_used(doc, "KHR_materials_ior")
                _ensure_extension_used(doc, "KHR_materials_specular")

            # Create outer closed 2-manifold refractive cornea material + mesh + node
            src_name = str(eye_mesh.get("name") or nodes[src_node_idx].get("name") or f"eye_{eye_mesh_idx}")
            is_compiler_name = src_name.lower() in ("eye_l_mesh", "eye_r_mesh")
            if "left" in src_name.lower() or src_name.lower().endswith("_l") or "eye_l" in src_name.lower():
                cornea_mat_name = "M_CorneaLeft"
                cornea_mesh_name = "eye_cornea_l_mesh" if is_compiler_name else "M_CorneaLeft"
                cornea_node_name = "eye_cornea_l" if is_compiler_name else "M_CorneaLeft"
            else:
                cornea_mat_name = "M_CorneaRight"
                cornea_mesh_name = "eye_cornea_r_mesh" if is_compiler_name else "M_CorneaRight"
                cornea_node_name = "eye_cornea_r" if is_compiler_name else "M_CorneaRight"

            ac_depth_m = max(0.0018, float(ocular["anterior_chamber_depth_mm"]) * 1e-3)
            cornea_mat_idx = len(materials)
            materials.append(
                {
                    "name": cornea_mat_name,
                    "alphaMode": "OPAQUE",
                    "doubleSided": False,
                    "pbrMetallicRoughness": {
                        "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                        "metallicFactor": 0.0,
                        "roughnessFactor": 0.006,
                    },
                    "extensions": {
                        "KHR_materials_ior": {"ior": 1.376},
                        "KHR_materials_transmission": {"transmissionFactor": 1.0},
                        "KHR_materials_volume": {
                            "thicknessFactor": round(ac_depth_m, 5),
                            "attenuationDistance": 1.0,
                            "attenuationColor": [1.0, 1.0, 1.0],
                        },
                        "KHR_materials_specular": {
                            "specularFactor": 1.0,
                            "specularColorFactor": [1.0, 1.0, 1.0],
                        },
                    },
                }
            )
            for c_ext in (
                "KHR_materials_ior",
                "KHR_materials_transmission",
                "KHR_materials_volume",
                "KHR_materials_specular",
            ):
                _ensure_extension_used(doc, c_ext)

            c_pos_acc = mkt.append_accessor_array(
                doc, bin_buf, ocular["cornea_pos"], "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True
            )
            c_nrm_acc = mkt.append_accessor_array(
                doc, bin_buf, ocular["cornea_nrm"], "VEC3", mkt.COMP_FLOAT, target=34962
            )
            c_attrs: dict[str, int] = {
                "POSITION": c_pos_acc,
                "NORMAL": c_nrm_acc,
            }
            if "TEXCOORD_0" in e_at:
                c_attrs["TEXCOORD_0"] = int(e_at["TEXCOORD_0"])
                c_tan = _compute_orthonormal_tangents(ocular["cornea_pos"], ocular["cornea_nrm"], e_uv, e_tris)
                c_attrs["TANGENT"] = mkt.append_accessor_array(
                    doc, bin_buf, c_tan, "VEC4", mkt.COMP_FLOAT, target=34962
                )
            if "JOINTS_0" in e_at and "WEIGHTS_0" in e_at:
                c_attrs["JOINTS_0"] = int(e_at["JOINTS_0"])
                c_attrs["WEIGHTS_0"] = int(e_at["WEIGHTS_0"])

            c_prim: dict[str, Any] = {
                "attributes": c_attrs,
                "material": cornea_mat_idx,
                "mode": int(e_prim.get("mode", 4)),
            }
            if "indices" in e_prim:
                c_prim["indices"] = int(e_prim["indices"])
            else:
                idx_u32 = e_tris.reshape(-1).astype(np.uint32)
                c_prim["indices"] = mkt.append_accessor_array(
                    doc, bin_buf, idx_u32, "SCALAR", mkt.COMP_UINT, target=34963
                )

            cornea_mesh_idx = len(meshes)
            meshes.append({"name": cornea_mesh_name, "primitives": [c_prim]})

            src_nd = nodes[src_node_idx]
            cornea_node: dict[str, Any] = {"name": cornea_node_name, "mesh": cornea_mesh_idx}
            if "skin" in src_nd:
                cornea_node["skin"] = int(src_nd["skin"])
            for xf_k in ("translation", "rotation", "scale", "matrix"):
                if xf_k in src_nd:
                    cornea_node[xf_k] = json.loads(json.dumps(src_nd[xf_k]))
            cornea_node_idx = len(nodes)
            nodes.append(cornea_node)

            if src_node_idx in parent_of:
                p_nd_obj = nodes[parent_of[src_node_idx]]
                p_nd_obj.setdefault("children", []).append(cornea_node_idx)
            elif active_scene is not None:
                active_scene.setdefault("nodes", []).append(cornea_node_idx)

            ocular_json = {k: val for k, val in ocular.items() if not isinstance(val, np.ndarray)}
            eye_reports.append(
                {
                    "source_eye_mesh": src_name,
                    "cornea_mesh_name": cornea_mesh_name,
                    "cornea_material_name": cornea_mat_name,
                    **ocular_json,
                    **catch_stats,
                }
            )

    # Verify cryptographic SHA-256 survival of all non-target attributes and morph deltas
    post_hashes: dict[str, str] = {}
    mismatched_hashes: list[str] = []
    for mi, m_obj in enumerate(meshes):
        mn = str(m_obj.get("name") or "")
        for pi, pr in enumerate(m_obj.get("primitives") or []):
            at = pr.get("attributes") or {}
            if mn in ("HeadSkin", "M_LacrimalFluid", "HeroBody"):
                for ak in ("POSITION", "_CLOTH_PIN", "_WIND_WEIGHT"):
                    key = f"mesh{mi}_prim{pi}_{ak}"
                    if key in pre_hashes:
                        post_hashes[key] = _accessor_sha256(int(at[ak]))
                        if post_hashes[key] != pre_hashes[key]:
                            mismatched_hashes.append(key)
                for ti, tgt in enumerate(pr.get("targets") or []):
                    key = f"mesh{mi}_prim{pi}_tgt{ti}_POSITION"
                    if key in pre_hashes and "POSITION" in tgt:
                        post_hashes[key] = _accessor_sha256(int(tgt["POSITION"]))
                        if post_hashes[key] != pre_hashes[key]:
                            mismatched_hashes.append(key)
    if mismatched_hashes:
        _andon(f"Slice 3 modified protected non-target attribute/morph accessors: {mismatched_hashes[:5]}")

    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "biophysical_skin_eyes" not in stages:
        stages.append("biophysical_skin_eyes")
    asset_extras["facet_stages"] = stages

    compaction: dict[str, Any] | None = None
    if not dry_run:
        if out_glb is None:
            _andon("--out is required when --dry-run is not set")
        doc, bin_compact, compaction = gc.compact_glb_bin(doc, bytes(bin_buf))
        gc.write_glb_raw(Path(out_glb), doc, bin_compact)

    return {
        "tool": "biophysical_skin_eyes",
        "input": str(in_p),
        "output": None if dry_run or out_glb is None else str(out_glb),
        "dry_run": bool(dry_run),
        "clamp_nyquist": bool(clamp_nyquist),
        "extensions_used": list(doc.get("extensionsUsed") or []),
        "extensions_required": list(doc.get("extensionsRequired") or []),
        "skin_materials_upgraded": len(skin_reports),
        "eyes_upgraded": len(eye_reports),
        "protected_accessors_checked": len(pre_hashes),
        "protected_accessor_sha256_mismatches": len(mismatched_hashes),
        "bin_compaction": compaction,
        "skin_materials": skin_reports,
        "eyes": eye_reports,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Apply Slice 3 translucent-skin glTF 2.0 extensions, Nyquist 478-landmark pores, and closed two-layer refractive eyes."
    )
    ap.add_argument("--glb", required=True, type=Path, help="Input character GLB path.")
    ap.add_argument("--out", default=None, type=Path, help="Output upgraded GLB path.")
    ap.add_argument(
        "--skin-materials",
        default=None,
        help="Optional comma-separated skin material names or indices.",
    )
    ap.add_argument("--no-delight-face", action="store_true", help="Skip F3 follicle-guarded facial delighting.")
    ap.add_argument("--no-upgrade-eyes", action="store_true", help="Skip two-layer refractive cornea upgrade.")
    ap.add_argument(
        "--no-nyquist-clamp",
        action="store_true",
        help="Diagnostic ablation flag: disable UV-Jacobian Nyquist clamping on procedural micro-relief.",
    )
    ap.add_argument("--dry-run", action="store_true", help="Analyze without writing output GLB.")
    ap.add_argument("--json-out", default=None, type=Path, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    rep = upgrade_glb_biophysical_skin_and_eyes(
        args.glb,
        args.out,
        skin_materials_csv=args.skin_materials,
        delight_face=not bool(args.no_delight_face),
        upgrade_eyes=not bool(args.no_upgrade_eyes),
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
