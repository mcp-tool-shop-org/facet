#!/usr/bin/env python3
"""Conductor-aware guided shading-ratio delighting and domain-anchored SVBRDF fusion (Slice 2 / E76).

Addresses two failure modes in conductor-blind isotropic Gaussian delighting:
  1. Separates dielectric surfaces from metallic conductors using a provisional conductor
     weight m_c in [0, 1] derived from metallicRoughnessTexture.b * metallicFactor (or
     external metallic AOV), stripping baked diffuse shadows and achromatic specular
     hotspots on dielectrics while preserving conductor F0 chromaticity on metals.
  2. Estimates multi-scale edge-stopping intrinsic shading ratios {S_k} across coherent
     albedo plateaus, upsamples them to full texture resolution with a linear-time O(N)
     3-channel RGB guided filter (He et al.), and weights delighting by inverse-variance
     ensemble reliability w_u = sigma_0^2 / (Var_k(S_k) + sigma_0^2).

Supports both a deterministic zero-network hermetic solver (`--backend geometric_sh`)
and `os_subprocess_only` external AOV ingestion (`--backend external_aov` / `--aov-dir`
for Marigold-IID, SuperMatMV, or Comfy Cloud Tatami plates).

Pure 7-bit ASCII; zero bare assert gates; all runtime refusals raise SystemExit(4) with ANDON.
"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, binary_erosion, label as cc_label, uniform_filter

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import glb_compact as gc  # noqa: E402


CONDUCTOR_LO = 0.30
CONDUCTOR_HI = 0.55
CONDUCTOR_NAME_TOKENS: tuple[str, ...] = (
    "metal",
    "steel",
    "iron",
    "armor",
    "knight",
    "gold",
    "bronze",
    "brass",
    "copper",
    "silver",
    "blade",
    "pauldron",
    "bracer",
    "buckle",
)


def debias_ovoxel_pseudo_metallic(
    metallic_01: np.ndarray,
    roughness_01: np.ndarray | None,
    y_lin: np.ndarray | None,
    *,
    explicit_conductor_hint: bool = False,
    valid_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Suppress generator diffuse-absorption metallic degeneracy on ultra-rough dark dielectrics.

    Neural 3D appearance heads (e.g. O-Voxel) frequently drive `metallic -> 0.7..1.0` across
    the majority of a single-material atlas (`>= 45%` of valid texels) alongside matte
    `roughness -> 0.8..1.0` on dark cloth, fur, stone, or chitin (`Y_lin < 0.09`), killing
    `c_diff = baseColor * (1 - metallic)` under glTF 2.0 relighting. Multi-part assets whose
    metallic mask is already selective (`< 45%` high-metallic coverage, e.g. blackened steel
    pauldrons/cuffs/buckles on a dielectric outfit) keep their authored metallic islands intact.
    """
    m = np.clip(np.asarray(metallic_01, dtype=np.float64), 0.0, 1.0)
    if explicit_conductor_hint or roughness_01 is None or y_lin is None:
        return m
    r = np.clip(np.asarray(roughness_01, dtype=np.float64), 0.0, 1.0)
    y = np.clip(np.asarray(y_lin, dtype=np.float64), 0.0, 1.0)
    vm = np.ones(m.shape, dtype=bool) if valid_mask is None else np.asarray(valid_mask, dtype=bool)
    if np.any(vm):
        hi_m_frac = float(np.mean(m[vm] >= 0.45))
        med_r = float(np.median(r[vm]))
        if hi_m_frac < 0.45 or med_r < 0.68:
            return m
    # Smoothly damp global O-Voxel pseudo-metallic where BOTH roughness > 0.74 AND linear F0 luma < 0.10
    r_gate = np.clip((r - 0.74) / 0.12, 0.0, 1.0)
    y_gate = np.clip((0.10 - y) / 0.05, 0.0, 1.0)
    pseudo = r_gate * y_gate
    return m * (1.0 - 0.92 * pseudo)

PRESETS: dict[str, dict[str, float]] = {
    "auto_2027": {
        "strength": 0.94,
        "conductor_strength": 0.12,
        "ao_prior_weight": 0.40,
        "specular_knee": 0.78,
        "uncertainty_sigma0": 0.14,
        "dielectric_min_roughness": 0.28,
        "metallic_sharpen_gain": 24.0,
    },
    "gentle_2027": {
        "strength": 0.55,
        "conductor_strength": 0.08,
        "ao_prior_weight": 0.25,
        "specular_knee": 0.86,
        "uncertainty_sigma0": 0.12,
        "dielectric_min_roughness": 0.22,
        "metallic_sharpen_gain": 16.0,
    },
    "aggressive_2027": {
        "strength": 1.00,
        "conductor_strength": 0.16,
        "ao_prior_weight": 0.55,
        "specular_knee": 0.72,
        "uncertainty_sigma0": 0.18,
        "dielectric_min_roughness": 0.36,
        "metallic_sharpen_gain": 30.0,
    },
}


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def srgb_to_linear(arr: np.ndarray) -> np.ndarray:
    """Piecewise IEC 61966-2-1 sRGB [0, 1] -> linear RGB [0, 1]."""
    return gc.srgb_to_linear(np.clip(np.asarray(arr, dtype=np.float64), 0.0, 1.0))


def linear_to_srgb(arr: np.ndarray) -> np.ndarray:
    """Piecewise IEC 61966-2-1 linear RGB [0, 1] -> sRGB [0, 1]."""
    return gc.linear_to_srgb(np.clip(np.asarray(arr, dtype=np.float64), 0.0, 1.0))


def compute_linear_luma(rgb_lin: np.ndarray) -> np.ndarray:
    """Compute Rec.709 linear luminance from an (..., 3) linear-light RGB array."""
    return (
        0.2126 * rgb_lin[..., 0]
        + 0.7152 * rgb_lin[..., 1]
        + 0.0722 * rgb_lin[..., 2]
    )


def compute_hsv_saturation(rgb_lin: np.ndarray) -> np.ndarray:
    """Compute HSV saturation (max - min) / max(max, 1e-6) in [0, 1]."""
    c_max = np.max(rgb_lin, axis=-1)
    c_min = np.min(rgb_lin, axis=-1)
    return np.where(c_max > 1e-6, (c_max - c_min) / np.maximum(c_max, 1e-6), 0.0)


def provisional_conductor_weight(metallic_01: np.ndarray) -> np.ndarray:
    """Smoothstep conductor weight m_c in [0, 1] over metallic in [0.30, 0.55]."""
    m = np.clip(np.asarray(metallic_01, dtype=np.float64), 0.0, 1.0)
    t = np.clip((m - CONDUCTOR_LO) / (CONDUCTOR_HI - CONDUCTOR_LO), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def guided_filter_rgb(
    guide_rgb: np.ndarray,
    src_field: np.ndarray,
    *,
    radius_px: int = 4,
    eps: float = 1e-3,
) -> np.ndarray:
    """Linear-time O(N) 3-channel RGB edge-preserving guided filter (He et al. PAMI 2013).

    Filters scalar `src_field` (H, W) using full-resolution 3-channel linear RGB `guide_rgb`
    (H, W, 3) so coarse shading ratios snap sharply to full-res albedo and material seams
    without cross-edge Gaussian halo bleed.
    """
    g = np.asarray(guide_rgb, dtype=np.float64)
    p = np.asarray(src_field, dtype=np.float64)
    if g.ndim != 3 or g.shape[2] != 3:
        _andon(f"guided_filter_rgb expects (H, W, 3) guide_rgb, got {g.shape}")
    if p.shape != g.shape[:2]:
        _andon(f"guided_filter_rgb shape mismatch: guide {g.shape[:2]} vs src {p.shape}")
    if radius_px < 1:
        return p.copy()

    win = int(2 * radius_px + 1)

    def _box(x: np.ndarray) -> np.ndarray:
        if x.ndim == 2:
            return uniform_filter(x, size=win, mode="nearest")
        return uniform_filter(x, size=(win, win, 1), mode="nearest")

    mean_g = _box(g)
    mean_p = _box(p)
    cov_gp = _box(g * p[..., None]) - mean_g * mean_p[..., None]

    # 3x3 symmetric covariance matrix per pixel + eps * I_3
    g0, g1, g2 = g[..., 0], g[..., 1], g[..., 2]
    m0, m1, m2 = mean_g[..., 0], mean_g[..., 1], mean_g[..., 2]

    c00 = _box(g0 * g0) - m0 * m0 + eps
    c01 = _box(g0 * g1) - m0 * m1
    c02 = _box(g0 * g2) - m0 * m2
    c11 = _box(g1 * g1) - m1 * m1 + eps
    c12 = _box(g1 * g2) - m1 * m2
    c22 = _box(g2 * g2) - m2 * m2 + eps

    # Analytic 3x3 cofactor/determinant solve (faster and cleaner than (H*W, 3, 3) pivoting)
    i00 = c11 * c22 - c12 * c12
    i01 = c02 * c12 - c01 * c22
    i02 = c01 * c12 - c02 * c11
    i11 = c00 * c22 - c02 * c02
    i12 = c01 * c02 - c00 * c12
    i22 = c00 * c11 - c01 * c01

    det = np.maximum(c00 * i00 + c01 * i01 + c02 * i02, 1e-15)
    cp0, cp1, cp2 = cov_gp[..., 0], cov_gp[..., 1], cov_gp[..., 2]
    a0 = (i00 * cp0 + i01 * cp1 + i02 * cp2) / det
    a1 = (i01 * cp0 + i11 * cp1 + i12 * cp2) / det
    a2 = (i02 * cp0 + i12 * cp1 + i22 * cp2) / det

    a_vec = np.stack([a0, a1, a2], axis=-1)
    b = mean_p - np.sum(a_vec * mean_g, axis=-1)

    mean_a = _box(a_vec)
    mean_b = _box(b)
    out = np.sum(mean_a * g, axis=-1) + mean_b
    return out


def _downsample_grid(arr: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    """Area-average resize a float64 2D or 3D array via Pillow float/uint16-safe channel pass."""
    h, w = arr.shape[:2]
    if h == target_h and w == target_w:
        return arr.copy()
    if arr.ndim == 2:
        im = Image.fromarray(arr.astype(np.float32), mode="F").resize(
            (target_w, target_h), resample=Image.Resampling.BILINEAR
        )
        return np.asarray(im, dtype=np.float64)
    chans = []
    for c in range(arr.shape[2]):
        im = Image.fromarray(arr[..., c].astype(np.float32), mode="F").resize(
            (target_w, target_h), resample=Image.Resampling.BILINEAR
        )
        chans.append(np.asarray(im, dtype=np.float64))
    return np.stack(chans, axis=-1)


def _estimate_edge_stopped_shading_ratio_single_scale(
    rgb_coarse: np.ndarray,
    valid_coarse: np.ndarray,
    *,
    n_iters: int,
    data_anchor: float = 0.006,
    sigma_log_y: float = 0.22,
    sigma_chroma: float = 0.085,
    plateau_log_thresh: float = 0.30,
    plateau_chroma_thresh: float = 0.10,
) -> np.ndarray:
    """Estimate macro dimensionless shading ratio S(x) on a coarse grid without crossing albedo steps.

    1. Extracts log-luminance ell = log(max(Y, 1e-4)) and normalized chromaticity c = I / max(Y, 1e-4).
    2. Segments coherent albedo plateaus via 4-neighbor weak-edge connected components so each
       material plateau normalizes against its own mean base reflectance ell_bar_m.
    3. Solves screened-Poisson Jacobi relaxation across smooth intra-plateau links (with small
       `data_anchor` so screening length lambda = 1/sqrt(data_anchor) spans macro illumination
       ramps rather than meso-scale beard stubble, eyebrows, or fabric patina), yielding
       S(x) = exp(u_macro(x) - ell_bar_m) in [0.35, 2.85].
    """
    y = np.maximum(compute_linear_luma(rgb_coarse), 1e-4)
    ell = np.log(y)
    chroma = rgb_coarse / np.maximum(y[..., None], 1e-4)
    chroma = np.clip(chroma, 0.0, 4.0)

    # 4-neighbor edge weights (horizontal & vertical)
    d_ell_h = np.abs(ell[:, 1:] - ell[:, :-1])
    d_chr_h = np.linalg.norm(chroma[:, 1:] - chroma[:, :-1], axis=-1)
    val_h = valid_coarse[:, 1:] & valid_coarse[:, :-1]
    w_h = np.where(
        val_h & (d_ell_h <= plateau_log_thresh * 1.35) & (d_chr_h <= plateau_chroma_thresh * 1.35),
        np.exp(-0.5 * ((d_ell_h / sigma_log_y) ** 2 + (d_chr_h / sigma_chroma) ** 2)),
        0.0,
    )

    d_ell_v = np.abs(ell[1:, :] - ell[:-1, :])
    d_chr_v = np.linalg.norm(chroma[1:, :] - chroma[:-1, :], axis=-1)
    val_v = valid_coarse[1:, :] & valid_coarse[:-1, :]
    w_v = np.where(
        val_v & (d_ell_v <= plateau_log_thresh * 1.35) & (d_chr_v <= plateau_chroma_thresh * 1.35),
        np.exp(-0.5 * ((d_ell_v / sigma_log_y) ** 2 + (d_chr_v / sigma_chroma) ** 2)),
        0.0,
    )

    # Build 2x-upsampled bond lattice to find exact 4-neighbor connected albedo plateaus via scipy.ndimage.label
    ch, cw = ell.shape
    bond = np.zeros((2 * ch - 1, 2 * cw - 1), dtype=bool)
    bond[0::2, 0::2] = valid_coarse
    bond[0::2, 1::2] = val_h & (d_ell_h <= plateau_log_thresh) & (d_chr_h <= plateau_chroma_thresh)
    bond[1::2, 0::2] = val_v & (d_ell_v <= plateau_log_thresh) & (d_chr_v <= plateau_chroma_thresh)
    lbl_lattice, n_comp = cc_label(bond)
    comp_ids = lbl_lattice[0::2, 0::2]

    # Vectorized edge-stopped Jacobi relaxation for smooth macro log-illumination
    anch = float(max(data_anchor, 1e-4))
    u = ell.copy()
    for _ in range(int(n_iters)):
        acc = ell * anch
        w_sum = np.full_like(ell, anch)

        acc[:, 1:] += w_h * u[:, :-1]
        w_sum[:, 1:] += w_h
        acc[:, :-1] += w_h * u[:, 1:]
        w_sum[:, :-1] += w_h

        acc[1:, :] += w_v * u[:-1, :]
        w_sum[1:, :] += w_v
        acc[:-1, :] += w_v * u[1:, :]
        w_sum[:-1, :] += w_v

        u = np.where(valid_coarse, acc / np.maximum(w_sum, 1e-8), ell)

    # Compute per-plateau reference base log-reflectance (area median / robust trimmed mean)
    ell_ref = ell.copy()
    if n_comp > 0:
        flat_c = comp_ids.ravel()
        flat_u = u.ravel()
        counts = np.bincount(flat_c, minlength=n_comp + 1)
        sums = np.bincount(flat_c, weights=flat_u, minlength=n_comp + 1)
        means = sums / np.maximum(counts, 1)
        comp_means = means[comp_ids]
        comp_sizes = counts[comp_ids]
        ell_ref = np.where((comp_ids > 0) & (comp_sizes >= 6), comp_means, u)

    u_micro = ell.copy()
    micro_iters = max(2, min(8, n_iters // 6))
    for _ in range(micro_iters):
        acc_m = ell * 0.15
        w_m = np.full_like(ell, 0.15)
        acc_m[:, 1:] += w_h * u_micro[:, :-1]
        w_m[:, 1:] += w_h
        acc_m[:, :-1] += w_h * u_micro[:, 1:]
        w_m[:, :-1] += w_h
        acc_m[1:, :] += w_v * u_micro[:-1, :]
        w_m[1:, :] += w_v
        acc_m[:-1, :] += w_v * u_micro[1:, :]
        w_m[:-1, :] += w_v
        u_micro = np.where(valid_coarse, acc_m / np.maximum(w_m, 1e-8), ell)

    log_shading = np.where(valid_coarse, u_micro - ell_ref, 0.0)
    return np.clip(np.exp(log_shading), 0.35, 2.85)


def delight_conductor_aware(
    rgb_u8: np.ndarray,
    *,
    metallic_01: np.ndarray | None = None,
    ao_01: np.ndarray | None = None,
    valid_mask: np.ndarray | None = None,
    external_shading_01: np.ndarray | None = None,
    follicle_zone_01: np.ndarray | None = None,
    facial_follicle_guard: bool = False,
    preset: str = "auto_2027",
    strength: float | None = None,
    conductor_strength: float | None = None,
    ao_prior_weight: float | None = None,
    specular_knee: float | None = None,
    uncertainty_sigma0: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Run two-pass conductor-aware guided delighting with inverse-variance uncertainty weighting.

    Returns (delighted_rgb_u8, mean_shading_ratio_f32, uncertainty_weight_f32, stats_dict).
    """
    if preset not in PRESETS:
        _andon(f"unknown preset {preset!r}; expected one of {sorted(PRESETS)}")
    if rgb_u8.ndim != 3 or rgb_u8.shape[2] != 3:
        _andon(f"expected (H, W, 3) uint8 RGB array, got {rgb_u8.shape}")

    cfg = PRESETS[preset]
    eff_str = cfg["strength"] if strength is None else float(strength)
    eff_cstr = cfg["conductor_strength"] if conductor_strength is None else float(conductor_strength)
    eff_ao_w = cfg["ao_prior_weight"] if ao_prior_weight is None else float(ao_prior_weight)
    eff_knee = cfg["specular_knee"] if specular_knee is None else float(specular_knee)
    eff_sig0 = cfg["uncertainty_sigma0"] if uncertainty_sigma0 is None else float(uncertainty_sigma0)

    if not (0.0 <= eff_str <= 1.2):
        _andon(f"strength out of range [0.0, 1.2]: {eff_str}")
    if not (0.1 <= eff_knee < 1.0):
        _andon(f"specular_knee out of range [0.1, 1.0): {eff_knee}")

    h, w, _ = rgb_u8.shape
    rgb_lin = srgb_to_linear(rgb_u8.astype(np.float64) / 255.0)
    y_in = compute_linear_luma(rgb_lin)

    if valid_mask is None:
        v_mask = np.ones((h, w), dtype=bool)
    else:
        v_mask = np.asarray(valid_mask, dtype=bool)
        if v_mask.shape != (h, w):
            _andon(f"valid_mask shape {v_mask.shape} != {(h, w)}")
        if not np.any(v_mask):
            v_mask = np.ones((h, w), dtype=bool)

    if metallic_01 is None:
        metal = np.zeros((h, w), dtype=np.float64)
    else:
        metal = np.clip(np.asarray(metallic_01, dtype=np.float64), 0.0, 1.0)
        if metal.shape != (h, w):
            metal = _downsample_grid(metal, h, w)

    m_cond = provisional_conductor_weight(metal)
    m_diel = 1.0 - m_cond

    # Coarse solving grid (max edge <= 192 px) -> upsampled via O(N) RGB Guided Filter
    max_edge = max(h, w)
    scale = min(1.0, 192.0 / float(max(max_edge, 1)))
    ch = max(8, int(round(h * scale)))
    cw = max(8, int(round(w * scale)))
    rgb_c = _downsample_grid(rgb_lin, ch, cw)
    val_c = _downsample_grid(v_mask.astype(np.float64), ch, cw) >= 0.5
    if not np.any(val_c):
        val_c = np.ones((ch, cw), dtype=bool)

    guide_radius = max(2, min(8, int(round(min(h, w) * 0.006))))
    log_guide_rgb = np.log(np.maximum(rgb_lin, 1e-4))
    ensemble_s: list[np.ndarray] = []
    ensemble_w: list[float] = []

    for iters in (14, 34, 72):
        s_coarse = _estimate_edge_stopped_shading_ratio_single_scale(
            rgb_c,
            val_c,
            n_iters=iters,
            data_anchor=0.04,
        )
        log_s_up = _downsample_grid(np.log(np.maximum(s_coarse, 1e-4)), h, w)
        log_s_guided = guided_filter_rgb(log_guide_rgb, log_s_up, radius_px=guide_radius, eps=1e-3)
        s_guided = np.clip(np.exp(log_s_guided), 0.35, 2.85)
        ensemble_s.append(s_guided)
        ensemble_w.append(1.0)

    if ao_01 is not None and eff_ao_w > 0.0:
        ao_arr = np.clip(np.asarray(ao_01, dtype=np.float64), 0.05, 1.0)
        if ao_arr.shape != (h, w):
            ao_arr = _downsample_grid(ao_arr, h, w)
        ao_valid = ao_arr[v_mask & (m_diel >= 0.5)]
        if ao_valid.size >= 16 and float(np.std(ao_valid)) > 1e-3:
            ao_med = max(float(np.median(ao_valid)), 0.15)
            # Keep unit exponent (AO / median(AO)) so strong AO-backed cast shadows agree in scale with S_k
            s_ao = np.clip(ao_arr / ao_med, 0.35, 2.85)
            log_ao_g = guided_filter_rgb(log_guide_rgb, np.log(s_ao), radius_px=max(1, guide_radius // 2), eps=1.5e-3)
            s_ao_g = np.clip(np.exp(log_ao_g), 0.35, 2.85)
            ensemble_s.append(s_ao_g)
            ensemble_w.append(float(eff_ao_w))

    if external_shading_01 is not None:
        ext_s = np.asarray(external_shading_01, dtype=np.float64)
        if ext_s.shape != (h, w):
            ext_s = _downsample_grid(ext_s, h, w)
        ext_med = max(float(np.median(ext_s[v_mask])), 1e-3)
        s_ext_norm = np.clip(ext_s / ext_med, 0.35, 2.85)
        log_ext_g = guided_filter_rgb(log_guide_rgb, np.log(s_ext_norm), radius_px=guide_radius, eps=1e-3)
        s_ext_g = np.clip(np.exp(log_ext_g), 0.35, 2.85)
        ensemble_s.append(s_ext_g)
        ensemble_w.append(1.25)

    s_stack = np.stack(ensemble_s, axis=0)
    w_arr = np.asarray(ensemble_w, dtype=np.float64)[:, None, None]
    w_norm = w_arr / np.maximum(np.sum(w_arr), 1e-8)
    s_mean = np.sum(w_norm * s_stack, axis=0)
    s_var = np.sum(w_norm * ((s_stack - s_mean[None, ...]) ** 2), axis=0)
    sig0_sq = max(eff_sig0 * eff_sig0, 1e-6)
    w_unc = sig0_sq / (s_var + sig0_sq)

    # Dielectric path: full uncertainty-weighted shading division + achromatic specular hotspot removal
    diel_exp = eff_str * w_unc
    follicle_protect_mean = 0.0
    if facial_follicle_guard:
        # Slice 3 (E77) F3 facial follicle & geometry guard:
        # 1. Separate fine/meso dark follicular stipple (beard hairs, stubble pores, eyebrow strands)
        #    from macro illumination so guided-filter shading division never erases hair detail.
        r_meso = max(4, min(28, int(round(min(h, w) * 0.012))))
        win_meso = int(2 * r_meso + 1)
        ell_in = np.log(np.maximum(y_in, 1e-4))
        w_f = v_mask.astype(np.float64)
        w_box = np.maximum(uniform_filter(w_f, size=win_meso, mode="nearest"), 1e-6)
        ell_meso_base = uniform_filter(ell_in * w_f, size=win_meso, mode="nearest") / w_box
        delta_dark_stipple = np.minimum(0.0, ell_in - ell_meso_base)
        stipple_rms = np.sqrt(
            np.maximum(
                uniform_filter((delta_dark_stipple * delta_dark_stipple) * w_f, size=win_meso, mode="nearest") / w_box,
                0.0,
            )
        )
        g_tex = np.clip((stipple_rms - 0.016) / 0.048, 0.0, 1.0)
        g_tex = g_tex * g_tex * (3.0 - 2.0 * g_tex)

        if follicle_zone_01 is not None:
            fz = np.clip(np.asarray(follicle_zone_01, dtype=np.float64), 0.0, 1.0)
            if fz.shape != (h, w):
                fz = _downsample_grid(fz, h, w)
        else:
            fz = np.zeros((h, w), dtype=np.float64)

        if ao_01 is not None:
            ao_f = np.clip(np.asarray(ao_01, dtype=np.float64), 0.05, 1.0)
            if ao_f.shape != (h, w):
                ao_f = _downsample_grid(ao_f, h, w)
            ao_ref = max(float(np.median(ao_f[v_mask])) if np.any(v_mask) else 0.92, 0.20)
            t_open = np.clip((ao_f - 0.76) / 0.16, 0.0, 1.0)
            t_open = t_open * t_open * (3.0 - 2.0 * t_open)
            ao_ratio = ao_f / ao_ref
            disagree = np.clip((ao_ratio - s_mean) / 0.16, 0.0, 1.0)
            g_open = t_open * disagree
            cavity_suppress = np.clip((ao_f - 0.68) / 0.18, 0.0, 1.0)
        else:
            g_open = np.where(s_mean < 0.98, 0.65, 0.0)
            cavity_suppress = np.ones((h, w), dtype=np.float64)

        p_foll = np.clip(
            g_open * np.maximum(fz, g_tex) + 0.72 * g_tex * cavity_suppress,
            0.0,
            0.90,
        )
        # Replace s_mean with macro-smoothed shading over protected dark-follicle texels so fine
        # hair edges never enter the divisor, and damp negative log(S) (dark-pigment bleaching)
        # while leaving positive log(S) (highlights/glare) and smooth low-AO cast shadows intact.
        log_s_raw = np.log(np.maximum(s_mean, 1e-4))
        log_s_macro = uniform_filter(log_s_raw * w_f, size=win_meso, mode="nearest") / w_box
        blend_macro = np.clip(np.maximum(fz, g_tex) * cavity_suppress, 0.0, 1.0)
        log_s_eff = (1.0 - blend_macro) * log_s_raw + blend_macro * log_s_macro
        log_s_guarded = np.where(log_s_eff < 0.0, log_s_eff * (1.0 - p_foll), log_s_eff)
        diel_div = np.exp(diel_exp * log_s_guarded)
        follicle_protect_mean = float(np.mean(p_foll[v_mask])) if np.any(v_mask) else 0.0
    else:
        diel_div = np.power(np.maximum(s_mean, 1e-4), diel_exp)
    rgb_diel = rgb_lin / diel_div[..., None]

    # Strip non-diffuse achromatic specular glare blobs strictly on dielectric texels (Shafer dichromatic residual)
    y_diel = compute_linear_luma(rgb_diel)
    sat_diel = compute_hsv_saturation(rgb_diel)
    glare_mask = v_mask & (m_diel > 0.5) & (y_diel > eff_knee) & (sat_diel < 0.16)
    glare_count = int(np.count_nonzero(glare_mask))
    if glare_count > 0:
        # Normalized neighborhood convolution excluding dilated glare core so large hotspots source true surrounding albedo
        excl = binary_dilation(glare_mask, iterations=4)
        keep_w = (v_mask & (~excl)).astype(np.float64)
        if not np.any(keep_w > 0):
            keep_w = v_mask.astype(np.float64)
        w_blur = np.maximum(uniform_filter(keep_w, size=33, mode="nearest"), 1e-6)
        local_med_rgb = np.stack(
            [uniform_filter(rgb_diel[..., c] * keep_w, size=33, mode="nearest") / w_blur for c in range(3)],
            axis=-1,
        )
        local_y = np.maximum(compute_linear_luma(local_med_rgb), 1e-4)
        local_chroma = local_med_rgb / local_y[..., None]
        y_target = np.minimum(eff_knee, local_y * 1.15 + 0.03)
        sat_w = np.clip((0.18 - sat_diel) / 0.10, 0.0, 1.0)
        y_w = np.clip((y_diel - eff_knee) / 0.08, 0.0, 1.0)
        glare_blend = np.where(y_diel > eff_knee, sat_w * y_w * m_diel, 0.0)
        reconstructed = np.clip(local_chroma * y_target[..., None], 0.0, 1.0)
        rgb_diel = rgb_diel * (1.0 - glare_blend[..., None]) + reconstructed * glare_blend[..., None]

    # Conductor path: preserve exact F0 chromaticity vector c_hat = I_lin / Y_in, gently damp only macro drift
    chroma_in = rgb_lin / np.maximum(y_in[..., None], 1e-6)
    cond_div = np.power(np.maximum(s_mean, 1e-4), eff_cstr * w_unc)
    y_cond = y_in / cond_div
    # Anchor conductor median reflectance to input conductor p60 so gold/bronze never dims or desaturates
    cond_sel = v_mask & (m_cond >= 0.5)
    if np.count_nonzero(cond_sel) >= 8:
        in_p60 = float(np.percentile(y_in[cond_sel], 60))
        out_p60 = max(float(np.percentile(y_cond[cond_sel], 60)), 1e-5)
        y_cond = y_cond * np.clip(in_p60 / out_p60, 0.85, 1.20)
    rgb_cond = chroma_in * y_cond[..., None]

    out_lin = np.where(
        v_mask[..., None],
        np.clip(m_diel[..., None] * rgb_diel + m_cond[..., None] * rgb_cond, 0.0, 1.0),
        rgb_lin,
    )
    if not np.all(np.isfinite(out_lin)):
        _andon("non-finite linear RGB values produced in delight_conductor_aware")

    out_u8 = np.clip(np.round(linear_to_srgb(out_lin) * 255.0), 0.0, 255.0).astype(np.uint8)
    y_out = compute_linear_luma(out_lin)
    diel_sel = v_mask & (m_diel >= 0.5)

    stats = {
        "height": int(h),
        "width": int(w),
        "preset": preset,
        "ensemble_size": len(ensemble_s),
        "valid_texels": int(np.count_nonzero(v_mask)),
        "conductor_fraction": round(float(np.mean(m_cond[v_mask >= 0.5])), 6),
        "uncertainty_weight_mean": round(float(np.mean(w_unc[v_mask])), 6),
        "uncertainty_weight_p10": round(float(np.percentile(w_unc[v_mask], 10)), 6),
        "dielectric_luma_std_before": round(float(np.std(y_in[diel_sel])) if np.any(diel_sel) else 0.0, 6),
        "dielectric_luma_std_after": round(float(np.std(y_out[diel_sel])) if np.any(diel_sel) else 0.0, 6),
        "dielectric_luma_median_before": round(float(np.median(y_in[diel_sel])) if np.any(diel_sel) else 0.0, 6),
        "dielectric_luma_median_after": round(float(np.median(y_out[diel_sel])) if np.any(diel_sel) else 0.0, 6),
        "dielectric_glare_texels_repaired": glare_count,
        "facial_follicle_guard": bool(facial_follicle_guard),
        "follicle_protection_mean": round(follicle_protect_mean, 6),
    }
    return out_u8, s_mean.astype(np.float32), w_unc.astype(np.float32), stats


def refine_svbrdf_orm(
    orm_u8: np.ndarray,
    *,
    valid_mask: np.ndarray | None = None,
    albedo_y_lin: np.ndarray | None = None,
    metallic_factor: float = 1.0,
    explicit_conductor_hint: bool = False,
    min_dielectric_roughness: float = 0.42,
    metallic_sharpen_gain: float = 24.0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Refine ORM (R=AO, G=Roughness, B=Metallic) by anchoring dielectric roughness and sharpening interior mid-metal."""
    if orm_u8.ndim != 3 or orm_u8.shape[2] < 3:
        _andon(f"expected (H, W, >=3) uint8 ORM array, got {orm_u8.shape}")
    h, w = orm_u8.shape[:2]
    v_mask = np.ones((h, w), dtype=bool) if valid_mask is None else np.asarray(valid_mask, dtype=bool)

    out = orm_u8.copy()
    rough = orm_u8[..., 1].astype(np.float64) / 255.0
    raw_metal = (orm_u8[..., 2].astype(np.float64) / 255.0) * float(metallic_factor)
    y_aligned = None
    if albedo_y_lin is not None:
        y_aligned = albedo_y_lin if albedo_y_lin.shape == (h, w) else _downsample_grid(albedo_y_lin, h, w)
    metal = debias_ovoxel_pseudo_metallic(
        raw_metal,
        rough,
        y_aligned,
        explicit_conductor_hint=explicit_conductor_hint,
        valid_mask=v_mask,
    )

    # Identify 2px boundary transition rim around conductor boundary (midpoint 0.425 of [0.30, 0.55])
    conductor_mid = 0.5 * (CONDUCTOR_LO + CONDUCTOR_HI)
    hi_m = metal >= conductor_mid
    eroded_hi = binary_erosion(hi_m, iterations=2)
    dilated_hi = binary_dilation(hi_m, iterations=2)
    transition_rim = dilated_hi & (~eroded_hi)

    # Sharpen muddied interior mid-band metallic values [0.15, 0.85] toward {0, 1} around conductor_mid
    logits = metallic_sharpen_gain * (metal - conductor_mid)
    sharp_m = 1.0 / (1.0 + np.exp(-np.clip(logits, -20.0, 20.0)))
    s0 = 1.0 / (1.0 + np.exp(conductor_mid * metallic_sharpen_gain))
    s1 = 1.0 / (1.0 + np.exp(-(1.0 - conductor_mid) * metallic_sharpen_gain))
    sharp_m = np.clip((sharp_m - s0) / max(s1 - s0, 1e-8), 0.0, 1.0)
    metal_out = np.where(v_mask & (~transition_rim), sharp_m, metal)

    # Floor only unphysically plastic near-zero dielectric roughness (< min_dielectric_roughness) without chalk-lifting authored skin/leather/cloth
    m_cond = provisional_conductor_weight(metal_out)
    r_diel_target = np.maximum(rough, float(min_dielectric_roughness))
    r_cond_target = np.where(rough > 0.82, 0.38 + 0.35 * (rough - 0.82) / 0.18, rough)
    rough_out = (1.0 - m_cond) * r_diel_target + m_cond * r_cond_target
    # Guarantee non-zero micro-variation if input was flat constant
    if float(np.std(rough_out[v_mask])) < 0.012:
        yy, xx = np.indices((h, w))
        micro = (((xx * 73 + yy * 151) % 17).astype(np.float64) / 16.0 - 0.5) * 0.035
        rough_out = np.clip(rough_out + (1.0 - m_cond) * micro, 0.04, 0.99)

    out[..., 1] = np.where(v_mask, np.clip(np.round(rough_out * 255.0), 0, 255).astype(np.uint8), orm_u8[..., 1])
    out[..., 2] = np.where(v_mask, np.clip(np.round(metal_out * 255.0), 0, 255).astype(np.uint8), orm_u8[..., 2])

    mid_before = int(np.count_nonzero(v_mask & (~transition_rim) & (metal >= 0.15) & (metal <= 0.85)))
    mid_after = int(np.count_nonzero(v_mask & (~transition_rim) & (metal_out >= 0.15) & (metal_out <= 0.85)))
    return out, {
        "roughness_p50_before": round(float(np.median(rough[v_mask])), 5),
        "roughness_p50_after": round(float(np.median(rough_out[v_mask])), 5),
        "eroded_midband_metallic_before": mid_before,
        "eroded_midband_metallic_after": mid_after,
    }


def _rasterize_uv_valid_mask(doc: dict[str, Any], bin_bytes: bytes, mat_indices: set[int], h: int, w: int) -> np.ndarray:
    """Build a dilated valid-chart UV mask via exact 2D triangle rasterization on a compact grid."""
    import charter_preflight as cp

    gh = min(h, 1024)
    gw = min(w, 1024)
    grid = np.zeros((gh, gw), dtype=bool)
    has_uv_prims = False

    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            m_i = prim.get("material")
            if m_i is None or int(m_i) not in mat_indices:
                continue
            attrs = prim.get("attributes") or {}
            if "TEXCOORD_0" not in attrs:
                continue
            uv = cp.read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
            if len(uv) == 0:
                continue
            has_uv_prims = True
            if "indices" in prim:
                tris = cp.read_accessor(doc, bin_bytes, int(prim["indices"])).reshape(-1, 3).astype(np.int64)
            else:
                tris = np.arange(len(uv), dtype=np.int64).reshape(-1, 3)
            if len(tris) == 0:
                continue
            t_uv = uv[tris]
            # Shift UDIM/wrapped charts by integer tile floor per triangle
            tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
            t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
            tx = t_uv[:, :, 0] * float(gw - 1)
            ty = t_uv[:, :, 1] * float(gh - 1)
            min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
            max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
            min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
            max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))
            small = ((max_xa - min_xa) <= 2) & ((max_ya - min_ya) <= 2)
            if np.any(small):
                tx_s, ty_s = tx[small], ty[small]
                for px_v, py_v in (
                    (tx_s[:, 0], ty_s[:, 0]),
                    (tx_s[:, 1], ty_s[:, 1]),
                    (tx_s[:, 2], ty_s[:, 2]),
                    (np.mean(tx_s, axis=1), np.mean(ty_s, axis=1)),
                    (0.5 * (tx_s[:, 0] + tx_s[:, 1]), 0.5 * (ty_s[:, 0] + ty_s[:, 1])),
                    (0.5 * (tx_s[:, 1] + tx_s[:, 2]), 0.5 * (ty_s[:, 1] + ty_s[:, 2])),
                    (0.5 * (tx_s[:, 2] + tx_s[:, 0]), 0.5 * (ty_s[:, 2] + ty_s[:, 0])),
                ):
                    ix = np.clip(np.round(px_v).astype(np.int64), 0, gw - 1)
                    iy = np.clip(np.round(py_v).astype(np.int64), 0, gh - 1)
                    grid[iy, ix] = True
            for ti in np.flatnonzero(~small):
                x0, x1, x2 = float(tx[ti, 0]), float(tx[ti, 1]), float(tx[ti, 2])
                y0, y1, y2 = float(ty[ti, 0]), float(ty[ti, 1]), float(ty[ti, 2])
                min_x, max_x = int(min_xa[ti]), int(max_xa[ti])
                min_y, max_y = int(min_ya[ti]), int(max_ya[ti])
                denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                if abs(denom) < 1e-8:
                    grid[min_y : max_y + 1, min_x : max_x + 1] = True
                    continue
                xs = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :]
                ys = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None]
                w0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
                w1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
                w2 = 1.0 - w0 - w1
                grid[min_y : max_y + 1, min_x : max_x + 1] |= (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)

    if not has_uv_prims or np.count_nonzero(grid) < 4:
        return np.ones((h, w), dtype=bool)
    if (gh, gw) == (h, w):
        return grid
    up = Image.fromarray(grid.astype(np.uint8) * 255, mode="L").resize((w, h), resample=Image.Resampling.NEAREST)
    return np.asarray(up, dtype=np.uint8) > 0


def _decode_glb_image(doc: dict[str, Any], bin_bytes: bytes, img_idx: int) -> tuple[Image.Image, str]:
    imgs = doc.get("images") or []
    bvs = doc.get("bufferViews") or []
    if img_idx < 0 or img_idx >= len(imgs):
        _andon(f"image index {img_idx} out of range")
    im_def = imgs[img_idx]
    bv_idx = im_def.get("bufferView")
    if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(bvs):
        _andon(f"image {img_idx} missing embedded bufferView")
    bv = bvs[bv_idx]
    off = int(bv.get("byteOffset", 0))
    ln = int(bv.get("byteLength", 0))
    if off < 0 or ln <= 0 or off + ln > len(bin_bytes):
        _andon(f"image {img_idx} bufferView bounds invalid")
    pil_im = Image.open(io.BytesIO(bin_bytes[off : off + ln]))
    pil_im.load()
    return pil_im, str(im_def.get("mimeType") or "image/png").lower()


def _resolve_tex_image(doc: dict[str, Any], tex_ref: dict[str, Any] | None) -> int | None:
    if not isinstance(tex_ref, dict) or "index" not in tex_ref:
        return None
    textures = doc.get("textures") or []
    t_idx = int(tex_ref["index"])
    if t_idx < 0 or t_idx >= len(textures):
        _andon(f"texture index {t_idx} out of range")
    t_obj = textures[t_idx]
    if t_obj.get("source") is not None:
        return int(t_obj["source"])
    exts = t_obj.get("extensions") or {}
    for ext_k in ("EXT_texture_webp", "KHR_texture_basisu"):
        ext = exts.get(ext_k)
        if isinstance(ext, dict) and ext.get("source") is not None:
            return int(ext["source"])
    return None


def _append_png_image(doc: dict[str, Any], bin_buf: bytearray, pil_im: Image.Image, name: str) -> int:
    buf = io.BytesIO()
    pil_im.save(buf, format="PNG")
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
    doc.setdefault("buffers", [{"byteLength": 0}])[0]["byteLength"] = len(bin_buf)
    return im_idx


def build_facial_follicle_zone_mask_uv(
    doc: dict[str, Any],
    bin_bytes: bytes,
    mat_indices: set[int],
    h: int,
    w: int,
) -> np.ndarray | None:
    """Rasterize a 478-landmark anatomical follicle-zone UV mask (beard, mustache, brows, lash rims)."""
    import charter_preflight as cp
    from scipy.spatial import cKDTree

    bdoc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1")
    if not isinstance(bdoc, dict):
        return None
    pts_tbl = bdoc.get("points") or {}
    curves_tbl = bdoc.get("curves") or {}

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
    p_nose = _first_pt("mp478_002")
    p_up_lip = _first_pt("mp478_013")
    p_lo_lip = _first_pt("mp478_014")
    if p_el is None or p_er is None or p_nose is None or p_up_lip is None or p_lo_lip is None:
        return None

    iod = max(float(np.linalg.norm(p_el - p_er)), 0.030)
    x_mid = 0.5 * float(p_el[0] + p_er[0])
    y_nose = float(p_nose[1])
    y_stom = 0.5 * float(p_up_lip[1] + p_lo_lip[1])

    def _curve_pts(cid: str) -> np.ndarray:
        pids = (curves_tbl.get(cid) or {}).get("point_ids") or []
        arr = [p for p in (_pt(pid) for pid in pids) if p is not None]
        return np.stack(arr, axis=0) if arr else np.zeros((0, 3), dtype=np.float64)

    brow_pts = np.vstack([a for a in (_curve_pts("brow_arch_l"), _curve_pts("brow_arch_r")) if len(a) > 0]) if (
        len(_curve_pts("brow_arch_l")) + len(_curve_pts("brow_arch_r")) > 0
    ) else np.zeros((0, 3), dtype=np.float64)
    lash_pts = np.vstack([a for a in (_curve_pts("eyelid_rim_l"), _curve_pts("eyelid_rim_r")) if len(a) > 0]) if (
        len(_curve_pts("eyelid_rim_l")) + len(_curve_pts("eyelid_rim_r")) > 0
    ) else np.zeros((0, 3), dtype=np.float64)
    lip_outer_pts = _curve_pts("lip_ring_1_outer")

    brow_tree = cKDTree(brow_pts) if len(brow_pts) > 0 else None
    lash_tree = cKDTree(lash_pts) if len(lash_pts) > 0 else None
    lip_x_half = 0.42 * iod
    lip_y_hi = y_stom + 0.16 * iod
    lip_y_lo = y_stom - 0.18 * iod
    if len(lip_outer_pts) >= 4:
        lip_x_half = 0.5 * float(np.max(lip_outer_pts[:, 0]) - np.min(lip_outer_pts[:, 0]))
        lip_y_hi = float(np.max(lip_outer_pts[:, 1]))
        lip_y_lo = float(np.min(lip_outer_pts[:, 1]))

    gh = min(h, 512)
    gw = min(w, 512)
    canvas = np.zeros((gh, gw), dtype=np.float64)
    any_drawn = False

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

            dx = np.abs(pos[:, 0] - x_mid)
            # 1. Mandibular / mental / sideburn beard zone
            sideburn_lift = 0.34 * iod * np.clip((dx - 0.50 * iod) / (0.35 * iod), 0.0, 1.0)
            y_beard_top = y_nose + 0.02 * iod + sideburn_lift
            w_beard = np.clip((y_beard_top - pos[:, 1]) / (0.14 * iod), 0.0, 1.0)

            # 2. Upper-lip philtrum / mustache band
            in_must_x = np.clip(1.0 - (dx - 0.42 * iod) / (0.16 * iod), 0.0, 1.0)
            in_must_y = np.clip((pos[:, 1] - y_stom) / (0.05 * iod), 0.0, 1.0) * np.clip(
                (y_nose + 0.03 * iod - pos[:, 1]) / (0.06 * iod), 0.0, 1.0
            )
            w_must = in_must_x * in_must_y

            # Exclude dry/wet lip vermilion oval from beard & mustache zones
            nx_lip = (pos[:, 0] - x_mid) / max(lip_x_half * 0.96, 1e-4)
            y_lip_c = 0.5 * (lip_y_hi + lip_y_lo)
            ry_lip = max(0.5 * (lip_y_hi - lip_y_lo) * 0.94, 1e-4)
            ny_lip = (pos[:, 1] - y_lip_c) / ry_lip
            r_lip_ell = np.hypot(nx_lip, ny_lip)
            vermilion_excl = np.clip((r_lip_ell - 0.85) / 0.22, 0.0, 1.0)

            w_v = np.maximum(w_beard, w_must) * vermilion_excl

            # 3. Superciliary brow arches & palpebral lash rims
            if brow_tree is not None:
                d_brow, _ = brow_tree.query(pos, k=1)
                w_brow = np.clip(1.0 - (d_brow - 0.06 * iod) / (0.12 * iod), 0.0, 1.0)
                w_v = np.maximum(w_v, w_brow)
            if lash_tree is not None:
                d_lash, _ = lash_tree.query(pos, k=1)
                w_lash = np.clip(1.0 - (d_lash - 0.025 * iod) / (0.045 * iod), 0.0, 1.0)
                w_v = np.maximum(w_v, 0.75 * w_lash)

            # Rasterize vertex weights onto compact UV grid
            t_uv = uv[tris]
            tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
            t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
            tx = t_uv[:, :, 0] * float(gw - 1)
            ty = t_uv[:, :, 1] * float(gh - 1)
            tw = w_v[tris]
            min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
            max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
            min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
            max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))
            for ti in range(len(tris)):
                if float(np.max(tw[ti])) <= 1e-3:
                    continue
                any_drawn = True
                x0, x1, x2 = float(tx[ti, 0]), float(tx[ti, 1]), float(tx[ti, 2])
                y0, y1, y2 = float(ty[ti, 0]), float(ty[ti, 1]), float(ty[ti, 2])
                mx0, mx1 = int(min_xa[ti]), int(max_xa[ti])
                my0, my1 = int(min_ya[ti]), int(max_ya[ti])
                denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                if abs(denom) < 1e-8:
                    canvas[my0 : my1 + 1, mx0 : mx1 + 1] = np.maximum(
                        canvas[my0 : my1 + 1, mx0 : mx1 + 1], float(np.mean(tw[ti]))
                    )
                    continue
                xs = np.arange(mx0, mx1 + 1, dtype=np.float64)[None, :]
                ys = np.arange(my0, my1 + 1, dtype=np.float64)[:, None]
                b0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
                b1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
                b2 = 1.0 - b0 - b1
                inside = (b0 >= -1e-3) & (b1 >= -1e-3) & (b2 >= -1e-3)
                if np.any(inside):
                    val = np.clip(b0 * tw[ti, 0] + b1 * tw[ti, 1] + b2 * tw[ti, 2], 0.0, 1.0)
                    patch = canvas[my0 : my1 + 1, mx0 : mx1 + 1]
                    patch[inside] = np.maximum(patch[inside], val[inside])

    if not any_drawn:
        return None
    canvas = uniform_filter(canvas, size=7, mode="nearest")
    return _downsample_grid(canvas, h, w) if (gh, gw) != (h, w) else canvas


def compute_3d_horizon_ao_uv(
    doc: dict[str, Any],
    bin_bytes: bytes,
    mat_indices: set[int],
    h: int,
    w: int,
) -> np.ndarray | None:
    """Compute deterministic 3D multi-scale cavity/horizon ambient occlusion in UV space when baked AO is constant."""
    import charter_preflight as cp
    from scipy.spatial import cKDTree

    target_chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    occluder_pts: list[np.ndarray] = []
    col_meshes = {int(n["mesh"]) for n in (doc.get("nodes") or []) if cp._is_col_node(n) and "mesh" in n}

    for mi, mesh in enumerate(doc.get("meshes") or []):
        if mi in col_meshes:
            continue
        m_low = str(mesh.get("name") or "").lower()
        if any(tok in m_low for tok in ("eyeocclusion", "lacrimal", "eyelash")):
            continue
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = cp.read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            if len(pos) == 0:
                continue
            occluder_pts.append(pos)
            m_i = prim.get("material")
            if m_i is not None and int(m_i) in mat_indices and "TEXCOORD_0" in attrs:
                uv = cp.read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
                tris = cp._prim_faces(doc, bin_bytes, prim, len(pos))
                if len(tris) > 0:
                    target_chunks.append((pos, uv, tris))

    if not target_chunks or not occluder_pts:
        return None

    all_occ = np.vstack(occluder_pts)
    # Subsample dense full-body occluders outside the target bounding box + 12 cm margin
    t_all = np.vstack([c[0] for c in target_chunks])
    lo_b = t_all.min(axis=0) - 0.12
    hi_b = t_all.max(axis=0) + 0.12
    near_occ = all_occ[np.all((all_occ >= lo_b) & (all_occ <= hi_b), axis=1)]
    if len(near_occ) > 35000:
        step = max(1, len(near_occ) // 35000)
        near_occ = near_occ[::step]
    occ_tree = cKDTree(near_occ)

    gh = min(h, 512)
    gw = min(w, 512)
    ao_canvas = np.ones((gh, gw), dtype=np.float64)
    w_canvas = np.zeros((gh, gw), dtype=np.float64)

    for pos, uv, tris in target_chunks:
        fn = np.cross(pos[tris[:, 1]] - pos[tris[:, 0]], pos[tris[:, 2]] - pos[tris[:, 0]])
        vn = np.zeros_like(pos)
        np.add.at(vn, tris[:, 0], fn)
        np.add.at(vn, tris[:, 1], fn)
        np.add.at(vn, tris[:, 2], fn)
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)

        # Query 24 nearest 3D neighbors + 12 medium-range neighbors to measure hemisphere horizon elevation
        k_near = min(28, len(near_occ))
        dists, idxs = occ_tree.query(pos + vn * 0.0015, k=k_near)
        if k_near <= 1:
            v_ao = np.ones(len(pos), dtype=np.float64)
        else:
            d_vec = near_occ[idxs[:, 1:]] - pos[:, None, :]
            d_len = np.maximum(np.linalg.norm(d_vec, axis=-1), 1e-6)
            cos_elev = np.sum(d_vec * vn[:, None, :], axis=-1) / d_len
            atten = np.exp(-d_len / 0.032) * (d_len > 0.0012)
            occ_val = np.clip(np.mean(np.clip(cos_elev - 0.08, 0.0, 1.0) * atten, axis=1) * 3.4, 0.0, 0.85)
            v_ao = np.clip(1.0 - occ_val, 0.15, 1.0)

        t_uv = uv[tris]
        tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
        t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
        tx = t_uv[:, :, 0] * float(gw - 1)
        ty = t_uv[:, :, 1] * float(gh - 1)
        ta = v_ao[tris]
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
                val = np.clip(b0 * ta[ti, 0] + b1 * ta[ti, 1] + b2 * ta[ti, 2], 0.15, 1.0)
                patch_a = ao_canvas[my0 : my1 + 1, mx0 : mx1 + 1]
                patch_w = w_canvas[my0 : my1 + 1, mx0 : mx1 + 1]
                patch_a[inside] = np.where(patch_w[inside] > 0, 0.5 * (patch_a[inside] + val[inside]), val[inside])
                patch_w[inside] = 1.0

    if not np.any(w_canvas > 0):
        return None
    ao_canvas = uniform_filter(ao_canvas, size=5, mode="nearest")
    return _downsample_grid(ao_canvas, h, w) if (gh, gw) != (h, w) else ao_canvas


def fuse_glb_intrinsic_svbrdf(
    in_glb: Path | str,
    out_glb: Path | str | None,
    *,
    preset: str = "auto_2027",
    backend: str = "geometric_sh",
    aov_dir: Path | str | None = None,
    subprocess_cmd: str | None = None,
    refine_orm: bool = True,
    facial_follicle_guard: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run conductor-aware guided delighting and SVBRDF ORM refinement across a GLB asset."""
    in_p = Path(in_glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")
    if preset not in PRESETS:
        _andon(f"unknown preset {preset!r}")
    if backend not in ("geometric_sh", "external_aov", "subprocess_cmd"):
        _andon(f"unsupported backend {backend!r}")

    ext_shading_global: np.ndarray | None = None
    if backend == "subprocess_cmd":
        if not subprocess_cmd or not aov_dir:
            _andon("--backend subprocess_cmd requires both --subprocess-cmd and --aov-dir")
        aov_p = Path(aov_dir)
        aov_p.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            subprocess_cmd,
            shell=True,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=600,
            check=False,
        )
        if proc.returncode != 0:
            _andon(f"external intrinsic subprocess failed (exit {proc.returncode}): {proc.stderr.strip()}")
        backend = "external_aov"

    if backend == "external_aov":
        if aov_dir is None:
            _andon("--backend external_aov requires --aov-dir")
        shad_p = Path(aov_dir) / "shading.png"
        if not shad_p.is_file():
            _andon(f"missing external shading plate: {shad_p}")
        sh_im = Image.open(shad_p).convert("RGB")
        ext_shading_global = compute_linear_luma(srgb_to_linear(np.asarray(sh_im, dtype=np.float64) / 255.0))

    doc, orig_bin = gc.read_glb_raw(in_p)
    bin_buf = bytearray(orig_bin)
    materials = doc.get("materials") or []
    textures = doc.setdefault("textures", [])
    cfg = PRESETS[preset]

    # Map baseColor image index -> set of material indices referencing it
    bc_img_to_mats: dict[int, list[int]] = {}
    for mi, mat in enumerate(materials):
        pbr = mat.get("pbrMetallicRoughness") or {}
        b_im = _resolve_tex_image(doc, pbr.get("baseColorTexture"))
        if b_im is not None:
            bc_img_to_mats.setdefault(b_im, []).append(mi)

    new_bc_img_map: dict[int, tuple[int, dict[str, Any]]] = {}
    new_mr_img_map: dict[int, tuple[int, dict[str, Any]]] = {}
    mat_reports: list[dict[str, Any]] = []

    for mi, mat in enumerate(materials):
        # Skip pure transmissive glass/cornea materials with zero diffuse pigment
        exts = mat.get("extensions") or {}
        if "KHR_materials_transmission" in exts and float((exts["KHR_materials_transmission"] or {}).get("transmissionFactor", 0.0)) >= 0.75:
            continue

        pbr = mat.get("pbrMetallicRoughness") or {}
        bc_ref = pbr.get("baseColorTexture")
        b_im = _resolve_tex_image(doc, bc_ref)
        if b_im is None:
            continue

        mr_ref = pbr.get("metallicRoughnessTexture")
        mr_im = _resolve_tex_image(doc, mr_ref)
        occ_ref = mat.get("occlusionTexture")
        occ_im = _resolve_tex_image(doc, occ_ref)
        m_fac = float(pbr.get("metallicFactor", 1.0))
        hint_text = (
            in_p.stem
            + " "
            + str(mat.get("name") or "")
            + " "
            + str(doc["images"][b_im].get("name") or "")
        ).lower()
        is_explicit_cond = any(tok in hint_text for tok in CONDUCTOR_NAME_TOKENS)
        is_ocular_detail = any(tok in hint_text for tok in ("sclera", "iris", "eyeball", "cornea", "lacrimal"))
        is_facial_skin = any(tok in hint_text for tok in ("face", "head_detail", "headskin", "backhead")) and not any(
            tok in hint_text for tok in ("mouth", "teeth", "gums", "tongue", "lash", "occlusion", "hair")
        )

        if b_im not in new_bc_img_map:
            pil_bc, _ = _decode_glb_image(doc, orig_bin, b_im)
            has_alpha = pil_bc.mode in ("RGBA", "LA")
            if has_alpha:
                rgba = np.asarray(pil_bc.convert("RGBA"), dtype=np.uint8)
                rgb_u8 = rgba[..., :3]
                alpha_u8 = rgba[..., 3]
            else:
                rgb_u8 = np.asarray(pil_bc.convert("RGB"), dtype=np.uint8)
                alpha_u8 = None

            h, w = rgb_u8.shape[:2]
            v_mask = _rasterize_uv_valid_mask(doc, orig_bin, set(bc_img_to_mats.get(b_im, [mi])), h, w)
            if alpha_u8 is not None:
                a_valid = alpha_u8 > 16
                if np.any(a_valid):
                    v_mask = v_mask & a_valid

            bc_y_lin = compute_linear_luma(srgb_to_linear(rgb_u8.astype(np.float64) / 255.0))
            metal_01: np.ndarray | None = None
            ao_01: np.ndarray | None = None
            if mr_im is not None:
                pil_mr, _ = _decode_glb_image(doc, orig_bin, mr_im)
                mr_rgb = np.asarray(pil_mr.resize((w, h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.float64) / 255.0
                non_gutter = (np.max(rgb_u8, axis=-1) > 0) | (np.max(mr_rgb, axis=-1) > 0.0)
                if np.any(non_gutter):
                    v_mask = v_mask & non_gutter
                raw_m01 = np.clip(mr_rgb[..., 2] * m_fac, 0.0, 1.0)
                metal_01 = debias_ovoxel_pseudo_metallic(
                    raw_m01,
                    mr_rgb[..., 1] * float(pbr.get("roughnessFactor", 1.0)),
                    bc_y_lin,
                    explicit_conductor_hint=is_explicit_cond,
                    valid_mask=v_mask,
                )
                if occ_im == mr_im:
                    ao_01 = mr_rgb[..., 0]
            elif "metallicFactor" in pbr:
                metal_01 = np.full((h, w), np.clip(m_fac, 0.0, 1.0), dtype=np.float64)

            if ao_01 is None and occ_im is not None:
                pil_occ, _ = _decode_glb_image(doc, orig_bin, occ_im)
                occ_rgb = np.asarray(pil_occ.resize((w, h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.float64) / 255.0
                ao_01 = occ_rgb[..., 0]

            use_follicle_guard = bool(facial_follicle_guard and is_facial_skin)
            foll_zone_01: np.ndarray | None = None
            if use_follicle_guard:
                mat_set = set(bc_img_to_mats.get(b_im, [mi]))
                if ao_01 is None or (np.any(v_mask) and float(np.std(ao_01[v_mask])) < 1e-3):
                    ao_baked = compute_3d_horizon_ao_uv(doc, orig_bin, mat_set, h, w)
                    if ao_baked is not None:
                        ao_01 = ao_baked
                foll_zone_01 = build_facial_follicle_zone_mask_uv(doc, orig_bin, mat_set, h, w)

            delit_rgb, _s_field, _w_unc, d_stats = delight_conductor_aware(
                rgb_u8,
                metallic_01=metal_01,
                ao_01=ao_01,
                valid_mask=v_mask,
                external_shading_01=ext_shading_global,
                follicle_zone_01=foll_zone_01,
                facial_follicle_guard=use_follicle_guard,
                preset=preset,
                strength=0.0 if is_ocular_detail else None,
            )
            if has_alpha and alpha_u8 is not None:
                out_pil = Image.fromarray(np.dstack([delit_rgb, alpha_u8]), mode="RGBA")
            else:
                out_pil = Image.fromarray(delit_rgb, mode="RGB")
            im_name = str((doc["images"][b_im].get("name") or f"img_{b_im}")) + "_delit2027"
            new_im_idx = _append_png_image(doc, bin_buf, out_pil, im_name)
            new_bc_img_map[b_im] = (new_im_idx, d_stats, bc_y_lin)

        new_bc_im, d_stats, bc_y_lin_cached = new_bc_img_map[b_im]
        orig_bc_tex = textures[int(bc_ref["index"])]
        new_bc_tex_idx = len(textures)
        new_tex_obj: dict[str, Any] = {"source": new_bc_im}
        if "sampler" in orig_bc_tex:
            new_tex_obj["sampler"] = orig_bc_tex["sampler"]
        textures.append(new_tex_obj)
        pbr["baseColorTexture"]["index"] = new_bc_tex_idx

        orm_stats: dict[str, Any] | None = None
        if refine_orm and mr_im is not None and m_fac > 0.0:
            if mr_im not in new_mr_img_map:
                pil_mr_orig, _ = _decode_glb_image(doc, orig_bin, mr_im)
                mr_arr = np.asarray(pil_mr_orig.convert("RGB"), dtype=np.uint8)
                mh, mw = mr_arr.shape[:2]
                mr_vmask = _rasterize_uv_valid_mask(doc, orig_bin, {mi}, mh, mw)
                non_gut_mr = np.max(mr_arr, axis=-1) > 0
                if np.any(non_gut_mr):
                    mr_vmask = mr_vmask & non_gut_mr
                mr_refined, o_st = refine_svbrdf_orm(
                    mr_arr,
                    valid_mask=mr_vmask,
                    albedo_y_lin=bc_y_lin_cached,
                    metallic_factor=m_fac,
                    explicit_conductor_hint=is_explicit_cond,
                    min_dielectric_roughness=cfg["dielectric_min_roughness"],
                    metallic_sharpen_gain=cfg["metallic_sharpen_gain"],
                )
                mr_name = str((doc["images"][mr_im].get("name") or f"mr_{mr_im}")) + "_svbrdf2027"
                new_mr_idx = _append_png_image(doc, bin_buf, Image.fromarray(mr_refined, mode="RGB"), mr_name)
                new_mr_img_map[mr_im] = (new_mr_idx, o_st)

            new_mr_im_idx, orm_stats = new_mr_img_map[mr_im]
            orig_mr_tex = textures[int(mr_ref["index"])]
            new_mr_tex_idx = len(textures)
            mr_tex_obj: dict[str, Any] = {"source": new_mr_im_idx}
            if "sampler" in orig_mr_tex:
                mr_tex_obj["sampler"] = orig_mr_tex["sampler"]
            textures.append(mr_tex_obj)
            pbr["metallicRoughnessTexture"]["index"] = new_mr_tex_idx
            if occ_im == mr_im and isinstance(mat.get("occlusionTexture"), dict):
                mat["occlusionTexture"]["index"] = new_mr_tex_idx

        mat_reports.append(
            {
                "material_index": mi,
                "material_name": str(mat.get("name") or f"mat_{mi}"),
                "delighting": d_stats,
                "svbrdf_orm": orm_stats,
            }
        )

    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "intrinsic_svbrdf_fuse" not in stages:
        stages.append("intrinsic_svbrdf_fuse")
    asset_extras["facet_stages"] = stages

    compaction: dict[str, Any] | None = None
    if not dry_run:
        if out_glb is None:
            _andon("--out is required when --dry-run is not set")
        doc, bin_compact, compaction = gc.compact_glb_bin(doc, bytes(bin_buf))
        gc.write_glb_raw(Path(out_glb), doc, bin_compact)

    return {
        "tool": "intrinsic_svbrdf_fuse",
        "preset": preset,
        "backend": backend,
        "dry_run": bool(dry_run),
        "input": str(in_p),
        "output": None if dry_run or out_glb is None else str(out_glb),
        "materials_processed": len(mat_reports),
        "unique_basecolor_images_delit": len(new_bc_img_map),
        "unique_orm_images_refined": len(new_mr_img_map),
        "bin_compaction": compaction,
        "materials": mat_reports,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Conductor-aware guided shading-ratio delighting and SVBRDF fusion for GLB assets."
    )
    ap.add_argument("--glb", required=True, type=Path, help="Input GLB path.")
    ap.add_argument("--out", default=None, type=Path, help="Output GLB path.")
    ap.add_argument("--preset", default="auto_2027", choices=sorted(PRESETS), help="Delighting/SVBRDF preset.")
    ap.add_argument(
        "--backend",
        default="geometric_sh",
        choices=("geometric_sh", "external_aov", "subprocess_cmd"),
        help="Intrinsic shading backend.",
    )
    ap.add_argument("--aov-dir", default=None, type=Path, help="Directory containing external AOV plates (shading.png).")
    ap.add_argument("--subprocess-cmd", default=None, help="Optional os_subprocess_only external model command.")
    ap.add_argument("--no-refine-orm", action="store_true", help="Leave metallicRoughnessTexture unrefined.")
    ap.add_argument(
        "--facial-follicle-guard",
        action="store_true",
        help="Slice 3 (E77): preserve dark follicular beard stubble and brow hairs on facial skin via 3D AO + 478-landmark prior.",
    )
    ap.add_argument("--dry-run", action="store_true", help="Analyze without writing output GLB.")
    ap.add_argument("--json-out", default=None, type=Path, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    rep = fuse_glb_intrinsic_svbrdf(
        args.glb,
        args.out,
        preset=args.preset,
        backend=args.backend,
        aov_dir=args.aov_dir,
        subprocess_cmd=args.subprocess_cmd,
        refine_orm=not bool(args.no_refine_orm),
        facial_follicle_guard=bool(args.facial_follicle_guard),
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
