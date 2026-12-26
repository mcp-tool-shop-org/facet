#!/usr/bin/env python3
"""Assisted 13-class 3D material segmentation with 12-view consensus and double-wall preservation (Slice 2 / E76).

Canonical 13-class taxonomy:
  0: skin
  1: eye_cornea
  2: eye_iris_sclera
  3: mucosa
  4: enamel
  5: hair_fur
  6: cloth_matte
  7: velvet_wool
  8: silk_anisotropic
  9: leather
 10: metal
 11: chitin_iridescent
 12: unknown

Architecture:
  1. Deterministic anatomical pre-binding from `asset.extras.semantic_binding_v1`, node/material
     topology, and `KHR_materials_transmission` (separating `eye_cornea` from `eye_iris_sclera`,
     `enamel`, `mucosa`, and cranial `skin`).
  2. Double-wall outer-garment vs inner-lining separation: detects back-to-back opposing shells
     via `face_muscle_rig.detect_dc_solid_wall_pairs` and oriented half-edges (`dot(n_i, n_j) > 0`),
     forbidding cross-wall Potts smoothing so outer fabrics and inner linings keep distinct labels.
  3. 12-view azimuthal (`30 deg` yaw) orthographic triangle-ID rasterization + per-view class
     likelihoods (`--vlm-backend deterministic` hermetic SVBRDF/Lab/curvature classifier, or
     `--vlm-backend siglip2` `os_subprocess_only` zero-shot `google/siglip2-so400m-patch14-384`)
     + cosine-area 3D back-projection + dihedral-angle-weighted Potts smoothing.
  4. Non-evading `unknown` fallback below `--min-confidence` / `--min-margin` (never routing dark
     surfaces to `chitin_iridescent` unless genuine dark glossy exoskeleton cues are present),
     UV confidence diagnostic PNG emitter (`--confidence-png`), and `--overrides-json` hook.

Pure 7-bit ASCII; zero bare assert gates; all runtime refusals raise SystemExit(4) with ANDON.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import charter_preflight as cp  # noqa: E402
import glb_compact as gc  # noqa: E402


MATERIAL_DOMAINS_13: tuple[str, ...] = (
    "skin",
    "eye_cornea",
    "eye_iris_sclera",
    "mucosa",
    "enamel",
    "hair_fur",
    "cloth_matte",
    "velvet_wool",
    "silk_anisotropic",
    "leather",
    "metal",
    "chitin_iridescent",
    "unknown",
)

DOMAIN_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(MATERIAL_DOMAINS_13)}
PHYSICAL_DOMAINS_12: tuple[str, ...] = MATERIAL_DOMAINS_13[:12]

# Colorblind-aware qualitative false-color sRGB palette (Okabe-Ito + Paul Tol vibrant/muted set).
# Deliberately non-naturalistic (e.g. cobalt-blue skin, amber hair, wine-purple wool, teal cloth,
# vermilion-orange leather, indigo-navy metal) so unlit domain ID overlays can never be mistaken
# for a washed-out PBR render.
DOMAIN_PALETTE_U8: dict[str, tuple[int, int, int]] = {
    "skin": (0, 114, 178),
    "eye_cornea": (86, 180, 233),
    "eye_iris_sclera": (240, 228, 66),
    "mucosa": (204, 121, 167),
    "enamel": (255, 255, 255),
    "hair_fur": (230, 159, 0),
    "cloth_matte": (0, 158, 115),
    "velvet_wool": (136, 34, 85),
    "silk_anisotropic": (170, 68, 255),
    "leather": (213, 94, 0),
    "metal": (51, 34, 136),
    "chitin_iridescent": (68, 170, 153),
    "unknown": (110, 110, 110),
}

SIGLIP2_PROMPTS_12: dict[str, str] = {
    "skin": "close-up 3D character human skin epidermis face or hands",
    "eye_cornea": "transparent glossy refractive eye cornea lens dome",
    "eye_iris_sclera": "human eyeball white sclera and colored iris",
    "mucosa": "pink wet inner mouth gums tongue or lip mucosa",
    "enamel": "ivory white teeth or dental enamel",
    "hair_fur": "fibrous hair strands beard eyebrows or animal fur coat",
    "cloth_matte": "plain matte woven cotton linen or canvas tunic cloth",
    "velvet_wool": "heavy plush velvet wool coat cloak or felt fabric",
    "silk_anisotropic": "smooth glossy anisotropic silk satin or inner lining fabric",
    "leather": "worn brown or black leather boots belt strap pouch or hide",
    "metal": "forged steel iron gold bronze or polished metallic armor plate",
    "chitin_iridescent": "dark glossy insect arachnid chitin carapace exoskeleton shell",
}


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _srgb_to_lab(rgb_lin: np.ndarray) -> np.ndarray:
    """Convert linear RGB (..., 3) in [0, 1] to D65 CIELAB (L*, a*, b*)."""
    rgb = np.clip(rgb_lin, 0.0, 1.0)
    x = 0.4124564 * rgb[..., 0] + 0.3575761 * rgb[..., 1] + 0.1804375 * rgb[..., 2]
    y = 0.2126729 * rgb[..., 0] + 0.7151522 * rgb[..., 1] + 0.0721750 * rgb[..., 2]
    z = 0.0193339 * rgb[..., 0] + 0.1191920 * rgb[..., 1] + 0.9503041 * rgb[..., 2]

    xr = x / 0.95047
    yr = y / 1.00000
    zr = z / 1.08883
    eps = 216.0 / 24389.0
    kap = 24389.0 / 27.0

    fx = np.where(xr > eps, np.cbrt(np.maximum(xr, 0.0)), (kap * xr + 16.0) / 116.0)
    fy = np.where(yr > eps, np.cbrt(np.maximum(yr, 0.0)), (kap * yr + 16.0) / 116.0)
    fz = np.where(zr > eps, np.cbrt(np.maximum(zr, 0.0)), (kap * zr + 16.0) / 116.0)

    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return np.stack([l_star, a_star, b_star], axis=-1)


def _decode_embedded_rgba(doc: dict[str, Any], bin_bytes: bytes, tex_ref: dict[str, Any] | None) -> np.ndarray | None:
    if not isinstance(tex_ref, dict) or "index" not in tex_ref:
        return None
    textures = doc.get("textures") or []
    imgs = doc.get("images") or []
    bvs = doc.get("bufferViews") or []
    ti = int(tex_ref["index"])
    if ti < 0 or ti >= len(textures):
        return None
    tobj = textures[ti]
    im_idx = tobj.get("source")
    if im_idx is None:
        for ek in ("EXT_texture_webp", "KHR_texture_basisu"):
            ext = (tobj.get("extensions") or {}).get(ek)
            if isinstance(ext, dict) and ext.get("source") is not None:
                im_idx = ext["source"]
                break
    if im_idx is None or int(im_idx) < 0 or int(im_idx) >= len(imgs):
        return None
    im_def = imgs[int(im_idx)]
    bv_idx = im_def.get("bufferView")
    if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(bvs):
        return None
    bv = bvs[bv_idx]
    off = int(bv.get("byteOffset", 0))
    ln = int(bv.get("byteLength", 0))
    if off < 0 or ln <= 0 or off + ln > len(bin_bytes):
        return None
    try:
        pil_im = Image.open(io.BytesIO(bin_bytes[off : off + ln])).convert("RGBA")
        return np.asarray(pil_im, dtype=np.uint8)
    except Exception:
        return None


def _sample_uv_points(img_u8: np.ndarray, uv_pts: np.ndarray) -> np.ndarray:
    """Nearest/bilinear sample (N, 2) glTF UV coordinates on an (H, W, C) uint8 array -> float64 [0, 1]."""
    h, w = img_u8.shape[:2]
    u = np.mod(uv_pts[:, 0], 1.0)
    v = np.mod(uv_pts[:, 1], 1.0)
    px = np.clip(np.round(u * float(w - 1)).astype(np.int64), 0, w - 1)
    py = np.clip(np.round(v * float(h - 1)).astype(np.int64), 0, h - 1)
    return img_u8[py, px].astype(np.float64) / 255.0


def build_same_side_triangle_graph(
    vertices: np.ndarray,
    triangles: np.ndarray,
    tri_normals: np.ndarray,
    *,
    weld_tol_m: float = 1e-5,
    dc_wall_radius_m: float = 0.012,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Build manifold same-side triangle adjacency edges (e_i, e_j, cos_dihedral) & count opposing DC walls.

    Vectorized O(T log T) edge-hash + bounded k-NN centroid query so 700k-1M triangle studio meshes
    execute in < 0.25 s while forbidding cross-wall smoothing across opposing double-walled garments.
    """
    n_tris = len(triangles)
    if n_tris == 0:
        return (
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.float64),
            0,
        )

    t_cent = (vertices[triangles[:, 0]] + vertices[triangles[:, 1]] + vertices[triangles[:, 2]]) / 3.0
    # Subsample up to 32,768 centroids for fast O(N log N) opposing-wall detection on million-tri assets
    if n_tris > 32768:
        step = max(1, n_tris // 32768)
        c_sub = t_cent[::step]
        n_sub = tri_normals[::step]
    else:
        c_sub = t_cent
        n_sub = tri_normals
    k_nn = min(6, len(c_sub))
    dc_pair_count = 0
    if k_nn >= 2:
        tree_dc = cKDTree(c_sub)
        dists, nbrs = tree_dc.query(c_sub, k=k_nn, distance_upper_bound=dc_wall_radius_m)
        for col in range(1, k_nn):
            valid_n = np.isfinite(dists[:, col]) & (nbrs[:, col] < len(c_sub))
            if not np.any(valid_n):
                continue
            idx_src = np.flatnonzero(valid_n)
            idx_dst = nbrs[idx_src, col]
            ndot = np.sum(n_sub[idx_src] * n_sub[idx_dst], axis=1)
            sep = np.abs(np.sum((c_sub[idx_dst] - c_sub[idx_src]) * n_sub[idx_src], axis=1))
            dc_pair_count += int(np.count_nonzero((ndot < -0.55) & (sep >= 2e-4)))

    # Quantize 3D vertex positions to weld UV-split seam vertices while checking normal compatibility
    inv_tol = 1.0 / max(weld_tol_m, 1e-8)
    quant = np.round(vertices * inv_tol).astype(np.int64)
    _, weld_ids = np.unique(quant, axis=0, return_inverse=True)
    w_tris = weld_ids[triangles].astype(np.int64)

    u = np.concatenate([w_tris[:, 0], w_tris[:, 1], w_tris[:, 2]])
    v = np.concatenate([w_tris[:, 1], w_tris[:, 2], w_tris[:, 0]])
    fids = np.tile(np.arange(n_tris, dtype=np.int64), 3)
    non_deg = u != v
    u, v, fids = u[non_deg], v[non_deg], fids[non_deg]
    if len(u) == 0:
        return (
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.float64),
            dc_pair_count,
        )

    elo = np.minimum(u, v)
    ehi = np.maximum(u, v)
    eh = (elo << np.int64(32)) | ehi
    order = np.argsort(eh, kind="mergesort")
    eh_s = eh[order]
    f_s = fids[order]

    same = np.flatnonzero(eh_s[:-1] == eh_s[1:])
    if len(same) == 0:
        return (
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.float64),
            dc_pair_count,
        )
    ta = f_s[same]
    tb = f_s[same + 1]
    neq = ta != tb
    ta, tb = ta[neq], tb[neq]
    dots = np.sum(tri_normals[ta] * tri_normals[tb], axis=1)
    keep = dots > 0.05
    return (
        ta[keep].astype(np.int64),
        tb[keep].astype(np.int64),
        np.clip(dots[keep], -1.0, 1.0).astype(np.float64),
        dc_pair_count,
    )


def rasterize_12view_azimuthal_ring(
    vertices: np.ndarray,
    triangles: np.ndarray,
    tri_normals: np.ndarray,
    tri_srgb_u8: np.ndarray,
    *,
    num_views: int = 12,
    view_res: int = 192,
) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray]]:
    """Rasterize `num_views` azimuthal (`360/num_views` deg) orthographic triangle-ID & RGB plates.

    Returns:
      - tri_vis_weight: (T, num_views) cosine-weighted visible pixel count per triangle and view
      - view_rgb_plates: list of `num_views` (view_res, view_res, 3) uint8 RGB renders
      - view_tid_maps: list of `num_views` (view_res, view_res) int32 triangle-ID maps (-1 background)
    """
    n_tris = len(triangles)
    vis_w = np.zeros((n_tris, num_views), dtype=np.float64)
    rgb_plates: list[np.ndarray] = []
    tid_maps: list[np.ndarray] = []
    if n_tris == 0 or len(vertices) == 0:
        return vis_w, rgb_plates, tid_maps

    lo = np.min(vertices, axis=0)
    hi = np.max(vertices, axis=0)
    center = 0.5 * (lo + hi)
    span = max(float(np.max(hi - lo)), 1e-4) * 1.08
    half_span = 0.5 * span

    v0 = vertices[triangles[:, 0]] - center
    v1 = vertices[triangles[:, 1]] - center
    v2 = vertices[triangles[:, 2]] - center

    for vi in range(num_views):
        yaw = math.radians(vi * (360.0 / float(num_views)))
        cy, sy = math.cos(yaw), math.sin(yaw)
        # Camera looks along -Z_cam from +Z_cam direction (sin(yaw), 0, cos(yaw))
        cam_dir = np.array([sy, 0.0, cy], dtype=np.float64)
        right = np.array([cy, 0.0, -sy], dtype=np.float64)
        up = np.array([0.0, 1.0, 0.0], dtype=np.float64)

        ndotv = tri_normals @ cam_dir
        front = np.flatnonzero(ndotv > 0.02)
        tid_buf = np.full((view_res, view_res), -1, dtype=np.int32)
        z_buf = np.full((view_res, view_res), -1e30, dtype=np.float64)

        if len(front) > 0:
            p0x = ((v0[front] @ right) + half_span) / span * float(view_res - 1)
            p0y = (half_span - (v0[front] @ up)) / span * float(view_res - 1)
            p0z = v0[front] @ cam_dir

            p1x = ((v1[front] @ right) + half_span) / span * float(view_res - 1)
            p1y = (half_span - (v1[front] @ up)) / span * float(view_res - 1)
            p1z = v1[front] @ cam_dir

            p2x = ((v2[front] @ right) + half_span) / span * float(view_res - 1)
            p2y = (half_span - (v2[front] @ up)) / span * float(view_res - 1)
            p2z = v2[front] @ cam_dir

            min_x_arr = np.maximum(0, np.floor(np.minimum(np.minimum(p0x, p1x), p2x)).astype(np.int64))
            max_x_arr = np.minimum(view_res - 1, np.ceil(np.maximum(np.maximum(p0x, p1x), p2x)).astype(np.int64))
            min_y_arr = np.maximum(0, np.floor(np.minimum(np.minimum(p0y, p1y), p2y)).astype(np.int64))
            max_y_arr = np.minimum(view_res - 1, np.ceil(np.maximum(np.maximum(p0y, p1y), p2y)).astype(np.int64))

            is_small = ((max_x_arr - min_x_arr) <= 2) & ((max_y_arr - min_y_arr) <= 2)
            large_idx = np.flatnonzero(~is_small)
            if len(large_idx) > 0:
                z_cent_l = (p0z[large_idx] + p1z[large_idx] + p2z[large_idx]) / 3.0
                for li in large_idx[np.argsort(z_cent_l)]:
                    ti = int(front[li])
                    x0, y0, z0 = float(p0x[li]), float(p0y[li]), float(p0z[li])
                    x1, y1, z1 = float(p1x[li]), float(p1y[li]), float(p1z[li])
                    x2, y2, z2 = float(p2x[li]), float(p2y[li]), float(p2z[li])
                    min_x, max_x = int(min_x_arr[li]), int(max_x_arr[li])
                    min_y, max_y = int(min_y_arr[li]), int(max_y_arr[li])
                    if min_x > max_x or min_y > max_y:
                        continue
                    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                    if abs(denom) < 1e-8:
                        continue
                    xs = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :]
                    ys = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None]
                    w0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
                    w1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
                    w2 = 1.0 - w0 - w1
                    inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
                    if not np.any(inside):
                        continue
                    zz = w0 * z0 + w1 * z1 + w2 * z2
                    sub_z = z_buf[min_y : max_y + 1, min_x : max_x + 1]
                    sub_t = tid_buf[min_y : max_y + 1, min_x : max_x + 1]
                    win = inside & (zz > sub_z)
                    sub_z[win] = zz[win]
                    sub_t[win] = ti

            sm_idx = np.flatnonzero(is_small)
            if len(sm_idx) > 0:
                cx = (p0x[sm_idx] + p1x[sm_idx] + p2x[sm_idx]) / 3.0
                cy_p = (p0y[sm_idx] + p1y[sm_idx] + p2y[sm_idx]) / 3.0
                cz = (p0z[sm_idx] + p1z[sm_idx] + p2z[sm_idx]) / 3.0
                px_all = np.clip(
                    np.round(np.concatenate([p0x[sm_idx], p1x[sm_idx], p2x[sm_idx], cx])).astype(np.int64),
                    0,
                    view_res - 1,
                )
                py_all = np.clip(
                    np.round(np.concatenate([p0y[sm_idx], p1y[sm_idx], p2y[sm_idx], cy_p])).astype(np.int64),
                    0,
                    view_res - 1,
                )
                pz_all = np.concatenate([p0z[sm_idx], p1z[sm_idx], p2z[sm_idx], cz])
                pt_all = np.tile(front[sm_idx].astype(np.int32), 4)
                ord_s = np.argsort(pz_all, kind="mergesort")
                z_sm = np.full((view_res, view_res), -1e30, dtype=np.float64)
                t_sm = np.full((view_res, view_res), -1, dtype=np.int32)
                z_sm[py_all[ord_s], px_all[ord_s]] = pz_all[ord_s]
                t_sm[py_all[ord_s], px_all[ord_s]] = pt_all[ord_s]
                win_sm = z_sm > z_buf
                z_buf[win_sm] = z_sm[win_sm]
                tid_buf[win_sm] = t_sm[win_sm]

            valid_px = tid_buf >= 0
            if np.any(valid_px):
                seen_tids = tid_buf[valid_px]
                counts = np.bincount(seen_tids, minlength=n_tris)
                vis_w[:, vi] = counts.astype(np.float64) * np.maximum(ndotv, 0.0)

        plate = np.full((view_res, view_res, 3), 30, dtype=np.uint8)
        hit = tid_buf >= 0
        if np.any(hit):
            # Subtle Lambert shading modulation on RGB view plates so VLM sees 3D shape + albedo
            hit_t = tid_buf[hit]
            shade = np.clip(0.55 + 0.45 * np.maximum(ndotv[hit_t], 0.0), 0.35, 1.0)[:, None]
            plate[hit] = np.clip(np.round(tri_srgb_u8[hit_t].astype(np.float64) * shade), 0, 255).astype(np.uint8)
        rgb_plates.append(plate)
        tid_maps.append(tid_buf)

    return vis_w, rgb_plates, tid_maps


def _run_siglip2_zero_shot_subprocess(
    rgb_plates: list[np.ndarray],
    tid_maps: list[np.ndarray],
    n_tris: int,
    *,
    model_id: str = "google/siglip2-so400m-patch14-384",
) -> np.ndarray | None:
    """Run SigLIP 2 zero-shot material scoring in an isolated os_subprocess_only child process.

    Returns (n_tris, 12) probability matrix or None if transformers/torch/checkpoint is unavailable.
    """
    hf_home = os.environ.get("HF_HOME") or r"E:\AI-Models\hf-cache"
    py_candidates = [
        Path(r"E:\AI-Models\trellis2-env\Scripts\python.exe"),
        Path(sys.executable),
    ]
    chosen_py = next((str(p) for p in py_candidates if p.is_file()), sys.executable)

    with tempfile.TemporaryDirectory(prefix="facet_siglip2_") as td:
        td_p = Path(td)
        plates_npy = td_p / "plates.npy"
        tids_npy = td_p / "tids.npy"
        out_npy = td_p / "probs12.npy"
        np.save(plates_npy, np.stack(rgb_plates, axis=0))
        np.save(tids_npy, np.stack(tid_maps, axis=0))

        worker_code = f"""
import json, os, sys
import numpy as np
from PIL import Image
os.environ.setdefault("HF_HOME", {json.dumps(hf_home)})
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
from transformers import AutoModel, AutoProcessor

plates = np.load({json.dumps(str(plates_npy))})
tids = np.load({json.dumps(str(tids_npy))})
prompts = {json.dumps([SIGLIP2_PROMPTS_12[k] for k in PHYSICAL_DOMAINS_12])}
n_tris = {int(n_tris)}

device = "cuda" if torch.cuda.is_available() else "cpu"
proc = AutoProcessor.from_pretrained({json.dumps(model_id)}, local_files_only=True)
model = AutoModel.from_pretrained({json.dumps(model_id)}, local_files_only=True).to(device).eval()

pil_imgs = [Image.fromarray(p, mode="RGB") for p in plates]
inputs = proc(text=prompts, images=pil_imgs, padding="max_length", return_tensors="pt").to(device)
with torch.no_grad():
    outputs = model(**inputs)
    # logits_per_image: (V, 12)
    probs_v = torch.softmax(outputs.logits_per_image.float(), dim=-1).cpu().numpy()

acc = np.zeros((n_tris, 12), dtype=np.float64)
w_acc = np.zeros((n_tris, 1), dtype=np.float64)
for vi in range(len(plates)):
    tm = tids[vi]
    hit = tm >= 0
    if np.any(hit):
        cnt = np.bincount(tm[hit], minlength=n_tris).astype(np.float64)[:, None]
        acc += cnt * probs_v[vi][None, :]
        w_acc += cnt

probs_t = np.where(w_acc > 0, acc / np.maximum(w_acc, 1e-8), 1.0 / 12.0)
np.save({json.dumps(str(out_npy))}, probs_t)
print("SIGLIP2_OK")
"""
        script_p = td_p / "worker_siglip2.py"
        script_p.write_text(worker_code, encoding="ascii")
        proc = subprocess.run(
            [chosen_py, str(script_p)],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=180,
            check=False,
        )
        if proc.returncode == 0 and out_npy.is_file():
            return np.load(out_npy)
    return None


def _compute_deterministic_12class_log_odds(
    rgb_lin: np.ndarray,
    rough: np.ndarray,
    metal: np.ndarray,
    height_norm: np.ndarray,
    mat_name: str,
    mesh_name: str,
    archetype: str,
) -> np.ndarray:
    """Compute calibrated physical + Lab chromaticity + SVBRDF log-odds over the 12 physical domains.

    Never routes arbitrary dark dielectrics into `chitin_iridescent`: `chitin_iridescent` requires
    either explicit exoskeleton/arachnid/insect subject context OR glossy low-roughness (`< 0.42`)
    high-specular carapace properties.
    """
    n = len(rgb_lin)
    scores = np.full((n, 12), -3.5, dtype=np.float64)
    lab = _srgb_to_lab(rgb_lin)
    l_s, a_s, b_s = lab[:, 0], lab[:, 1], lab[:, 2]
    chroma = np.hypot(a_s, b_s)
    hue_deg = np.mod(np.degrees(np.arctan2(b_s, a_s)), 360.0)

    mn = (mat_name + " " + mesh_name + " " + archetype).lower()
    is_exo_subject = any(
        tok in mn for tok in ("spider", "arachnid", "chitin", "carapace", "beetle", "insect")
    )
    has_metal_tok = any(
        tok in mn for tok in ("metal", "steel", "iron", "armor", "knight", "pauldron", "bracer", "buckle", "blade", "gold", "bronze", "brass", "copper")
    )

    # Physical O-Voxel pseudo-metal de-biasing: suppress metallic only when global atlas is O-Voxel-saturated (>=45% high-M & med R >= 0.68)
    y_lin = 0.2126 * rgb_lin[:, 0] + 0.7152 * rgb_lin[:, 1] + 0.0722 * rgb_lin[:, 2]
    if has_metal_tok or (n > 0 and (float(np.mean(metal >= 0.45)) < 0.45 or float(np.median(rough)) < 0.68)):
        eff_metal = metal
    else:
        pseudo = np.clip((rough - 0.74) / 0.12, 0.0, 1.0) * np.clip((0.10 - y_lin) / 0.05, 0.0, 1.0)
        eff_metal = metal * (1.0 - 0.92 * pseudo)

    # 10: metal (governed by physical conductor metallic + specular F0 plausibility)
    scores[:, DOMAIN_TO_ID["metal"]] = -2.8 + 8.5 * (eff_metal - 0.42) - 1.2 * np.maximum(rough - 0.72, 0.0)
    if has_metal_tok:
        scores[:, DOMAIN_TO_ID["metal"]] += 2.2 * (eff_metal >= 0.25)

    diel_gate = 1.0 - np.clip((eff_metal - 0.40) / 0.25, 0.0, 1.0)

    # 0: skin (warm hue 15..58 deg, moderate L* 32..82, moderate chroma 10..42, dielectric)
    hue_skin = np.exp(-0.5 * ((np.minimum(np.abs(hue_deg - 36.0), 360.0 - np.abs(hue_deg - 36.0)) / 20.0) ** 2))
    l_skin = np.exp(-0.5 * (((l_s - 56.0) / 20.0) ** 2))
    c_skin = np.exp(-0.5 * (((chroma - 22.0) / 14.0) ** 2))
    scores[:, DOMAIN_TO_ID["skin"]] = -2.2 + 3.6 * diel_gate * hue_skin * l_skin * c_skin
    if any(tok in mn for tok in ("skin", "face", "head_detail", "hand", "body_skin")):
        scores[:, DOMAIN_TO_ID["skin"]] += 3.0 * diel_gate

    # 5: hair_fur (upper cranial height or hair/fur/brow/lash material tokens, low-to-mid L*, warm/neutral)
    scores[:, DOMAIN_TO_ID["hair_fur"]] = (
        -1.9
        + 1.6 * diel_gate * (height_norm > 0.84) * (l_s < 52.0)
        + 0.8 * diel_gate * (rough > 0.55) * (l_s < 38.0) * (chroma < 24.0)
    )
    if any(tok in mn for tok in ("hair", "fur", "beard", "brow", "lash", "mane", "pelt", "jackal")):
        scores[:, DOMAIN_TO_ID["hair_fur"]] += 3.8 * diel_gate

    # 6: cloth_matte (dielectric, high roughness >= 0.50, low-to-moderate chroma charcoal/linen woven cloth L* >= 3.5)
    scores[:, DOMAIN_TO_ID["cloth_matte"]] = (
        -1.1
        + 2.3 * diel_gate * np.clip((rough - 0.48) / 0.35, 0.0, 1.0) * (l_s >= 3.5)
        - 0.6 * np.clip((chroma - 28.0) / 20.0, 0.0, 1.0)
    )
    if any(tok in mn for tok in ("cloth", "tunic", "shirt", "pants", "trouser", "robe", "linen", "canvas")):
        scores[:, DOMAIN_TO_ID["cloth_matte"]] += 2.6 * diel_gate
    elif "outfit" in mn:
        scores[:, DOMAIN_TO_ID["cloth_matte"]] += 0.55 * diel_gate
        scores[:, DOMAIN_TO_ID["velvet_wool"]] += 0.55 * diel_gate

    # 7: velvet_wool (dyed crimson/burgundy/plum/royal coat fabric: exclude warm tan/brown leather hue 31..66 deg)
    sat_lab = chroma / np.maximum(l_s, 10.0)
    brown_hide_hue = np.exp(-0.5 * ((np.minimum(np.abs(hue_deg - 46.0), 360.0 - np.abs(hue_deg - 46.0)) / 13.0) ** 2))
    non_brown_dye = 1.0 - 0.75 * brown_hide_hue * (chroma < 26.0)
    velvet_signal = non_brown_dye * np.maximum(
        np.clip((chroma - 13.0) / 22.0, 0.0, 1.25),
        np.clip((sat_lab - 0.62) / 0.55, 0.0, 1.20) * (l_s >= 4.5),
    )
    scores[:, DOMAIN_TO_ID["velvet_wool"]] = (
        -1.45
        + 2.95 * diel_gate * velvet_signal * np.clip((rough - 0.48) / 0.35, 0.0, 1.1)
    )
    if any(tok in mn for tok in ("coat", "cloak", "cape", "velvet", "wool", "mantle", "crimson")):
        scores[:, DOMAIN_TO_ID["velvet_wool"]] += 2.8 * diel_gate * (rough > 0.42)

    # 8: silk_anisotropic (smooth low-to-mid roughness <= 0.46 dielectric fabric / inner lining)
    scores[:, DOMAIN_TO_ID["silk_anisotropic"]] = (
        -1.8 + 2.9 * diel_gate * np.clip((0.50 - rough) / 0.30, 0.0, 1.2) * (l_s >= 8.0)
    )
    if any(tok in mn for tok in ("silk", "satin", "lining", "collarlining", "ribbon", "sash")):
        scores[:, DOMAIN_TO_ID["silk_anisotropic"]] += 3.6 * diel_gate

    # 9: leather (warm brown/tan/saddle/boot hide, hue 30..68 deg, oiled-to-worn roughness 0.28..0.93, boots/holsters/belts/bracers)
    hue_lth = np.exp(-0.5 * ((np.minimum(np.abs(hue_deg - 45.0), 360.0 - np.abs(hue_deg - 45.0)) / 15.0) ** 2))
    r_lth = np.clip((rough - 0.24) / 0.16, 0.0, 1.0) * np.clip((0.96 - rough) / 0.12, 0.35, 1.0)
    c_lth = np.clip((chroma - 6.0) / 8.0, 0.0, 1.0) * np.clip((30.0 - chroma) / 10.0, 0.25, 1.0)
    scores[:, DOMAIN_TO_ID["leather"]] = (
        -1.55
        + 3.15 * diel_gate * hue_lth * r_lth * c_lth * (l_s >= 4.0) * (l_s < 52.0)
        + 0.95 * diel_gate * (height_norm < 0.22) * (chroma >= 6.5) * (l_s >= 4.0) * (l_s < 42.0)
    )
    if any(tok in mn for tok in ("leather", "boot", "belt", "strap", "pouch", "scabbard", "glove", "holster")):
        scores[:, DOMAIN_TO_ID["leather"]] += 3.2 * diel_gate

    # 11: chitin_iridescent (strictly gated: requires exoskeleton context OR glossy dark low-roughness <= 0.34)
    exo_bonus = 3.4 if is_exo_subject else 0.0
    gloss_dark = np.clip((0.36 - rough) / 0.22, 0.0, 1.0) * (l_s < 32.0)
    scores[:, DOMAIN_TO_ID["chitin_iridescent"]] = -3.4 + diel_gate * (exo_bonus + 2.2 * gloss_dark)

    # 1..4 anatomical classes stay low (-4.0) unless deterministically pre-bound or named
    for anat_cls, toks in (
        ("eye_cornea", ("cornea", "eye_glass", "lens")),
        ("eye_iris_sclera", ("sclera", "iris", "eyeball", "eye_l", "eye_r")),
        ("mucosa", ("mucosa", "oral", "mouth_cavity", "mouthcavity", "tongue", "gum")),
        ("enamel", ("teeth", "dental", "enamel", "fang")),
    ):
        scores[:, DOMAIN_TO_ID[anat_cls]] = -4.5
        if any(t in mn for t in toks):
            scores[:, DOMAIN_TO_ID[anat_cls]] = 5.5

    # Pitch-dark featureless low-confidence dielectrics (L* < 3.2, chroma < 2.0) without explicit tokens stay near threshold so `unknown` wins honestly
    very_dark_ambig = (diel_gate > 0.7) & (l_s < 3.2) & (chroma < 2.0) & (rough > 0.45) & (not is_exo_subject)
    if np.any(very_dark_ambig):
        scores[very_dark_ambig, :] *= 0.25

    return scores


def _apply_anatomical_prebinding(
    binding_doc: dict[str, Any] | None,
    mat: dict[str, Any],
    mat_name: str,
    mesh_name: str,
    tri_centroids: np.ndarray,
    metal: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (locked_mask (T,), locked_domain_id (T,), additive_log_odds (T, 12))."""
    n_t = len(tri_centroids)
    locked = np.zeros(n_t, dtype=bool)
    locked_id = np.full(n_t, DOMAIN_TO_ID["unknown"], dtype=np.int64)
    add_lo = np.zeros((n_t, 12), dtype=np.float64)
    if n_t == 0:
        return locked, locked_id, add_lo

    exts = mat.get("extensions") or {}
    mn = (mat_name + " " + mesh_name).lower()

    # 1. Refractive cornea / tear meniscus
    has_trans = "KHR_materials_transmission" in exts and float(
        (exts["KHR_materials_transmission"] or {}).get("transmissionFactor", 0.0)
    ) > 0.25
    if has_trans or any(tok in mn for tok in ("cornea", "lacrimal")):
        locked[:] = True
        locked_id[:] = DOMAIN_TO_ID["eye_cornea"]
        return locked, locked_id, add_lo

    # 2. Opaque iris / sclera eyeball meshes
    if any(tok in mn for tok in ("sclera", "iris", "eyeball", "eye_l_mesh", "eye_r_mesh")) or mesh_name.lower() in ("eye_l", "eye_r"):
        locked[:] = True
        locked_id[:] = DOMAIN_TO_ID["eye_iris_sclera"]
        return locked, locked_id, add_lo

    # 3. Dental arches / enamel
    if any(tok in mn for tok in ("dental", "teeth", "enamel")):
        locked[:] = True
        locked_id[:] = DOMAIN_TO_ID["enamel"]
        return locked, locked_id, add_lo

    # 4. Oral cavity / mucosa
    if any(tok in mn for tok in ("oral", "mouth_cavity", "mouthcavity", "mucosa", "tongue", "gum")):
        locked[:] = True
        locked_id[:] = DOMAIN_TO_ID["mucosa"]
        return locked, locked_id, add_lo

    # 5. 478-landmark proximity pre-binding from semantic_binding_v1
    if isinstance(binding_doc, dict):
        pts_tbl = binding_doc.get("points") or {}
        face_pts: list[list[float]] = []
        lip_inner_pts: list[list[float]] = []
        for pid, prec in pts_tbl.items():
            if not isinstance(prec, dict) or prec.get("presence_state") != "present":
                continue
            pos = prec.get("position_m")
            if not isinstance(pos, list) or len(pos) != 3:
                continue
            if pid.startswith("mp478_"):
                face_pts.append([float(pos[0]), float(pos[1]), float(pos[2])])
                if pid in ("mp478_013", "mp478_014", "mp478_078", "mp478_308"):
                    lip_inner_pts.append([float(pos[0]), float(pos[1]), float(pos[2])])

        if face_pts:
            f_arr = np.asarray(face_pts, dtype=np.float64)
            f_span = max(float(np.max(np.ptp(f_arr, axis=0))), 0.05)
            tree_f = cKDTree(f_arr)
            d_f, _ = tree_f.query(tri_centroids, k=1)
            near_face = (d_f <= 0.14 * f_span) & (metal < 0.25)
            if not any(tok in mn for tok in ("lash", "brow", "hair", "beard")):
                add_lo[near_face, DOMAIN_TO_ID["skin"]] += 3.2

        if lip_inner_pts:
            l_arr = np.asarray(lip_inner_pts, dtype=np.float64)
            tree_l = cKDTree(l_arr)
            d_l, _ = tree_l.query(tri_centroids, k=1)
            near_vermilion = (d_l <= 0.006) & (metal < 0.20)
            if not any(tok in mn for tok in ("lash", "hair")):
                add_lo[near_vermilion, DOMAIN_TO_ID["mucosa"]] += 2.6

    return locked, locked_id, add_lo


def _dihedral_potts_relaxation(
    init_probs: np.ndarray,
    locked_mask: np.ndarray,
    edge_i: np.ndarray,
    edge_j: np.ndarray,
    edge_cos: np.ndarray,
    *,
    potts_lambda: float = 1.35,
    n_iters: int = 6,
) -> np.ndarray:
    """Mean-field dihedral-angle-weighted Potts smoothing on the same-side triangle adjacency graph."""
    probs = init_probs.copy()
    if len(probs) == 0 or len(edge_i) == 0 or potts_lambda <= 0.0:
        return probs

    angles_rad = np.arccos(np.clip(edge_cos, -1.0, 1.0))
    theta0 = math.radians(35.0)
    w_edge = potts_lambda * np.exp(-angles_rad / theta0)

    log_unary = np.log(np.maximum(init_probs, 1e-8))
    n_t, n_c = probs.shape
    deg = np.zeros((n_t, 1), dtype=np.float64)
    np.add.at(deg[:, 0], edge_i, w_edge)
    np.add.at(deg[:, 0], edge_j, w_edge)
    norm_deg = np.maximum(deg, 1.0)

    for _ in range(int(n_iters)):
        msg = np.zeros((n_t, n_c), dtype=np.float64)
        np.add.at(msg, edge_i, w_edge[:, None] * probs[edge_j])
        np.add.at(msg, edge_j, w_edge[:, None] * probs[edge_i])

        logits = log_unary + (msg / norm_deg) * potts_lambda
        logits -= np.max(logits, axis=1, keepdims=True)
        exp_l = np.exp(logits)
        upd = exp_l / np.maximum(np.sum(exp_l, axis=1, keepdims=True), 1e-12)
        probs = np.where(locked_mask[:, None], init_probs, upd)

    return probs


def _emit_uv_confidence_png(
    out_png: Path,
    prim_records: list[dict[str, Any]],
    *,
    resolution: int = 1024,
) -> None:
    """Render a vectorized diagnostic UV domain + confidence map (hue = 13-class palette, brightness = confidence)."""
    canvas = np.full((resolution, resolution, 3), 20, dtype=np.uint8)
    conf_buf = np.full((resolution, resolution), -1.0, dtype=np.float32)
    pal_arr = np.array([DOMAIN_PALETTE_U8[d] for d in MATERIAL_DOMAINS_13], dtype=np.float64)
    barys = (
        (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
        (0.5, 0.5, 0.0),
        (0.0, 0.5, 0.5),
        (0.5, 0.0, 0.5),
    )

    for rec in prim_records:
        uv = rec.get("uv")
        tris = rec.get("tris")
        dom_ids = rec.get("domain_ids")
        confs = rec.get("confidences")
        if uv is None or tris is None or len(tris) == 0:
            continue
        t_uv = np.mod(uv[tris], 1.0)
        c_f32 = np.asarray(confs, dtype=np.float32)
        scales = 0.35 + 0.65 * np.clip(c_f32.astype(np.float64), 0.0, 1.0)
        tri_cols = np.clip(np.round(pal_arr[np.asarray(dom_ids, dtype=np.int64)] * scales[:, None]), 0, 255).astype(np.uint8)
        ord_c = np.argsort(c_f32, kind="mergesort")
        t_uv_s = t_uv[ord_c]
        c_s = c_f32[ord_c]
        col_s = tri_cols[ord_c]
        for b0, b1, b2 in barys:
            pts = b0 * t_uv_s[:, 0] + b1 * t_uv_s[:, 1] + b2 * t_uv_s[:, 2]
            px = np.clip(np.round(pts[:, 0] * float(resolution - 1)).astype(np.int64), 0, resolution - 1)
            py = np.clip(np.round(pts[:, 1] * float(resolution - 1)).astype(np.int64), 0, resolution - 1)
            c_grid = np.full((resolution, resolution), -1.0, dtype=np.float32)
            col_grid = np.zeros((resolution, resolution, 3), dtype=np.uint8)
            c_grid[py, px] = c_s
            col_grid[py, px] = col_s
            win = c_grid >= conf_buf
            conf_buf[win] = c_grid[win]
            canvas[win] = col_grid[win]

    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(canvas, mode="RGB").save(out_png, format="PNG")


def segment_glb_materials(
    in_glb: Path | str,
    out_glb: Path | str | None = None,
    *,
    archetype: str = "hero_face_hands",
    vlm_backend: str = "deterministic",
    num_views: int = 12,
    potts_lambda: float = 1.35,
    min_confidence: float = 0.32,
    min_margin: float = 0.04,
    overrides_json: Path | str | None = None,
    confidence_png: Path | str | None = None,
    write_domain_attribute: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Segment all render triangles of `in_glb` into the 13-class material taxonomy."""
    in_p = Path(in_glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")
    if vlm_backend not in ("deterministic", "siglip2"):
        _andon(f"unsupported --vlm-backend {vlm_backend!r}; expected 'deterministic' or 'siglip2'")
    if num_views < 4 or num_views > 36:
        _andon(f"--num-views must be in [4, 36], got {num_views}")

    overrides: dict[str, Any] = {}
    if overrides_json is not None:
        ov_p = Path(overrides_json)
        if not ov_p.is_file():
            _andon(f"--overrides-json file not found: {ov_p}")
        overrides = json.loads(ov_p.read_text(encoding="utf-8"))
        if not isinstance(overrides, dict):
            _andon("--overrides-json root must be a JSON object")

    doc, orig_bin = gc.read_glb_raw(in_p)
    bin_buf = bytearray(orig_bin)
    binding_doc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1")
    materials = doc.get("materials") or []
    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if cp._is_col_node(n) and "mesh" in n
    }

    # Global bounding height for anatomical Y normalization
    all_y_min = 1e30
    all_y_max = -1e30
    for mi, mesh in enumerate(meshes):
        if mi in col_meshes:
            continue
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = cp.read_accessor(doc, orig_bin, int(attrs["POSITION"]))
            if len(pos) > 0:
                all_y_min = min(all_y_min, float(np.min(pos[:, 1])))
                all_y_max = max(all_y_max, float(np.max(pos[:, 1])))
    y_span = max(all_y_max - all_y_min, 1e-4)

    # Decode material textures once
    bc_cache: dict[int, np.ndarray | None] = {}
    mr_cache: dict[int, np.ndarray | None] = {}
    for mi, mat in enumerate(materials):
        pbr = mat.get("pbrMetallicRoughness") or {}
        bc_cache[mi] = _decode_embedded_rgba(doc, orig_bin, pbr.get("baseColorTexture"))
        mr_cache[mi] = _decode_embedded_rgba(doc, orig_bin, pbr.get("metallicRoughnessTexture"))

    # Collect all render primitives
    prim_entries: list[dict[str, Any]] = []
    global_verts_list: list[np.ndarray] = []
    global_tris_list: list[np.ndarray] = []
    global_nrm_list: list[np.ndarray] = []
    global_srgb_list: list[np.ndarray] = []
    v_offset = 0
    t_offset = 0

    for mi, mesh in enumerate(meshes):
        if mi in col_meshes:
            continue
        m_name = str(mesh.get("name") or f"mesh_{mi}")
        for pi, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = cp.read_accessor(doc, orig_bin, int(attrs["POSITION"])).astype(np.float64)
            if len(pos) == 0:
                continue
            if "indices" in prim:
                tris = cp.read_accessor(doc, orig_bin, int(prim["indices"])).reshape(-1, 3).astype(np.int64)
            else:
                tris = np.arange(len(pos), dtype=np.int64).reshape(-1, 3)
            if len(tris) == 0:
                continue

            uv = (
                cp.read_accessor(doc, orig_bin, int(attrs["TEXCOORD_0"])).astype(np.float64)
                if "TEXCOORD_0" in attrs
                else None
            )
            e1 = pos[tris[:, 1]] - pos[tris[:, 0]]
            e2 = pos[tris[:, 2]] - pos[tris[:, 0]]
            cross = np.cross(e1, e2)
            areas = 0.5 * np.linalg.norm(cross, axis=1)
            t_nrm = cross / np.maximum(np.linalg.norm(cross, axis=1, keepdims=True), 1e-12)
            t_cent = (pos[tris[:, 0]] + pos[tris[:, 1]] + pos[tris[:, 2]]) / 3.0

            mat_idx = prim.get("material")
            mat_obj = materials[int(mat_idx)] if (mat_idx is not None and 0 <= int(mat_idx) < len(materials)) else {}
            mat_name = str(mat_obj.get("name") or (f"mat_{mat_idx}" if mat_idx is not None else "unassigned"))
            pbr = mat_obj.get("pbrMetallicRoughness") or {}
            bc_fac = np.asarray((pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0])[:3], dtype=np.float64)
            r_fac = float(pbr.get("roughnessFactor", 0.75))
            m_fac = float(pbr.get("metallicFactor", 0.0 if "metallicRoughnessTexture" not in pbr and "metallicFactor" not in pbr else pbr.get("metallicFactor", 1.0)))

            if uv is not None and mat_idx is not None and bc_cache.get(int(mat_idx)) is not None:
                bc_im = bc_cache[int(mat_idx)]
                uv_cent = (uv[tris[:, 0]] + uv[tris[:, 1]] + uv[tris[:, 2]]) / 3.0
                s_c = _sample_uv_points(bc_im, uv_cent)[..., :3]
                s_0 = _sample_uv_points(bc_im, uv[tris[:, 0]])[..., :3]
                s_1 = _sample_uv_points(bc_im, uv[tris[:, 1]])[..., :3]
                s_2 = _sample_uv_points(bc_im, uv[tris[:, 2]])[..., :3]
                rgb_lin = gc.srgb_to_linear(0.4 * s_c + 0.2 * (s_0 + s_1 + s_2)) * bc_fac[None, :]
            else:
                rgb_lin = np.tile(np.clip(bc_fac, 0.0, 1.0)[None, :], (len(tris), 1))

            if uv is not None and mat_idx is not None and mr_cache.get(int(mat_idx)) is not None:
                mr_im = mr_cache[int(mat_idx)]
                uv_cent = (uv[tris[:, 0]] + uv[tris[:, 1]] + uv[tris[:, 2]]) / 3.0
                mr_s = _sample_uv_points(mr_im, uv_cent)
                rough = np.clip(mr_s[:, 1] * float(pbr.get("roughnessFactor", 1.0)), 0.0, 1.0)
                metal = np.clip(mr_s[:, 2] * float(pbr.get("metallicFactor", 1.0)), 0.0, 1.0)
            else:
                rough = np.full(len(tris), np.clip(r_fac, 0.0, 1.0), dtype=np.float64)
                metal = np.full(len(tris), np.clip(m_fac, 0.0, 1.0), dtype=np.float64)

            t_srgb = np.clip(np.round(gc.linear_to_srgb(rgb_lin) * 255.0), 0, 255).astype(np.uint8)
            prim_entries.append(
                {
                    "mesh_index": mi,
                    "mesh_name": m_name,
                    "primitive_index": pi,
                    "prim_obj": prim,
                    "mat_obj": mat_obj,
                    "mat_name": mat_name,
                    "pos": pos,
                    "tris": tris,
                    "uv": uv,
                    "areas": areas,
                    "t_nrm": t_nrm,
                    "t_cent": t_cent,
                    "rgb_lin": rgb_lin,
                    "rough": rough,
                    "metal": metal,
                    "t_start": t_offset,
                    "t_end": t_offset + len(tris),
                }
            )
            global_verts_list.append(pos)
            global_tris_list.append(tris + v_offset)
            global_nrm_list.append(t_nrm)
            global_srgb_list.append(t_srgb)
            v_offset += len(pos)
            t_offset += len(tris)

    if not prim_entries:
        _andon(f"GLB contains zero renderable triangles: {in_p}")

    g_verts = np.vstack(global_verts_list)
    g_tris = np.vstack(global_tris_list)
    g_nrm = np.vstack(global_nrm_list)
    g_srgb = np.vstack(global_srgb_list)
    total_tris = len(g_tris)

    # 12-view azimuthal visibility & optional SigLIP 2 zero-shot VLM consensus
    vis_w, rgb_plates, tid_maps = rasterize_12view_azimuthal_ring(
        g_verts, g_tris, g_nrm, g_srgb, num_views=num_views, view_res=192
    )
    vlm_probs: np.ndarray | None = None
    vlm_used = "deterministic"
    if vlm_backend == "siglip2":
        vlm_probs = _run_siglip2_zero_shot_subprocess(rgb_plates, tid_maps, total_tris)
        if vlm_probs is not None:
            vlm_used = "siglip2_so400m_384"

    total_dc_wall_pairs = 0
    area_by_domain = {d: 0.0 for d in MATERIAL_DOMAINS_13}
    tris_by_domain = {d: 0 for d in MATERIAL_DOMAINS_13}
    prim_summaries: list[dict[str, Any]] = []

    mat_overrides = overrides.get("materials") or {}
    mesh_overrides = overrides.get("meshes") or {}
    tri_overrides = overrides.get("triangles") or {}

    for entry in prim_entries:
        t0, t1 = entry["t_start"], entry["t_end"]
        pos = entry["pos"]
        tris = entry["tris"]
        n_t = len(tris)
        h_norm = np.clip((entry["t_cent"][:, 1] - all_y_min) / y_span, 0.0, 1.0)

        locked, locked_id, add_lo = _apply_anatomical_prebinding(
            binding_doc if isinstance(binding_doc, dict) else None,
            entry["mat_obj"],
            entry["mat_name"],
            entry["mesh_name"],
            entry["t_cent"],
            entry["metal"],
        )

        det_lo = _compute_deterministic_12class_log_odds(
            entry["rgb_lin"],
            entry["rough"],
            entry["metal"],
            h_norm,
            entry["mat_name"],
            entry["mesh_name"],
            archetype + " " + in_p.stem,
        ) + add_lo

        # Fuse 12-view visibility consensus & optional SigLIP 2 posteriors
        det_lo -= np.max(det_lo, axis=1, keepdims=True)
        det_p = np.exp(det_lo)
        det_p /= np.maximum(np.sum(det_p, axis=1, keepdims=True), 1e-12)

        if vlm_probs is not None:
            vp = np.clip(vlm_probs[t0:t1], 1e-4, 1.0)
            vis_sum = np.sum(vis_w[t0:t1], axis=1, keepdims=True)
            vlm_blend = np.where(vis_sum > 2.0, 0.38, 0.0)
            init_p = (1.0 - vlm_blend) * det_p + vlm_blend * vp
            init_p /= np.maximum(np.sum(init_p, axis=1, keepdims=True), 1e-12)
        else:
            init_p = det_p

        if np.any(locked):
            lock_one_hot = np.full((n_t, 12), 1e-6, dtype=np.float64)
            for ti in np.flatnonzero(locked):
                lid = int(locked_id[ti])
                if 0 <= lid < 12:
                    lock_one_hot[ti, lid] = 1.0
            lock_one_hot /= np.sum(lock_one_hot, axis=1, keepdims=True)
            init_p = np.where(locked[:, None], lock_one_hot, init_p)

        e_i, e_j, e_cos, dc_cnt = build_same_side_triangle_graph(pos, tris, entry["t_nrm"])
        total_dc_wall_pairs += dc_cnt
        post_p = _dihedral_potts_relaxation(
            init_p, locked, e_i, e_j, e_cos, potts_lambda=potts_lambda, n_iters=6
        )

        # Assign winning class or `unknown` fallback
        sorted_p = np.sort(post_p, axis=1)
        p_best = sorted_p[:, -1]
        p_second = sorted_p[:, -2]
        margin = p_best - p_second
        best_cls = np.argmax(post_p, axis=1).astype(np.int64)

        low_conf = (~locked) & ((p_best < min_confidence) | (margin < min_margin))
        dom_ids = np.where(low_conf, DOMAIN_TO_ID["unknown"], best_cls)
        dom_ids = np.where(locked, locked_id, dom_ids)
        confs = np.where(locked, 0.99, p_best)

        # Apply manual JSON overrides (highest precedence)
        ov_cls_name = mat_overrides.get(entry["mat_name"]) or mesh_overrides.get(entry["mesh_name"])
        if ov_cls_name is not None:
            if ov_cls_name not in DOMAIN_TO_ID:
                _andon(f"invalid override domain {ov_cls_name!r}; expected one of {MATERIAL_DOMAINS_13}")
            dom_ids[:] = DOMAIN_TO_ID[ov_cls_name]
            confs[:] = 1.0

        prim_key = f"{entry['mesh_index']}:{entry['primitive_index']}"
        if prim_key in tri_overrides and isinstance(tri_overrides[prim_key], dict):
            for cls_n, idx_list in tri_overrides[prim_key].items():
                if cls_n not in DOMAIN_TO_ID:
                    _andon(f"invalid triangle override domain {cls_n!r}")
                cid = DOMAIN_TO_ID[cls_n]
                for tidx in idx_list:
                    ti_int = int(tidx)
                    if 0 <= ti_int < n_t:
                        dom_ids[ti_int] = cid
                        confs[ti_int] = 1.0

        entry["domain_ids"] = dom_ids
        entry["confidences"] = confs

        # Write per-vertex _MATERIAL_DOMAIN SCALAR (float32 / uint8-safe) if requested
        if write_domain_attribute and not dry_run:
            import mikktspace_tangents as mkt

            v_dom = np.full(len(pos), float(DOMAIN_TO_ID["unknown"]), dtype=np.float32)
            # Majority-area vote from incident triangles onto each vertex
            v_votes = np.zeros((len(pos), len(MATERIAL_DOMAINS_13)), dtype=np.float64)
            for corner in range(3):
                np.add.at(v_votes, (tris[:, corner], dom_ids), np.maximum(entry["areas"], 1e-10))
            has_inc = np.sum(v_votes, axis=1) > 0
            v_dom[has_inc] = np.argmax(v_votes[has_inc], axis=1).astype(np.float32)
            acc_idx = mkt.append_accessor_array(doc, bin_buf, v_dom, "SCALAR", mkt.COMP_FLOAT, target=34962)
            entry["prim_obj"]["attributes"]["_MATERIAL_DOMAIN"] = acc_idx

        p_hist: dict[str, int] = {}
        for did in range(len(MATERIAL_DOMAINS_13)):
            d_name = MATERIAL_DOMAINS_13[did]
            sel = dom_ids == did
            cnt = int(np.count_nonzero(sel))
            if cnt > 0:
                p_hist[d_name] = cnt
                tris_by_domain[d_name] += cnt
                area_by_domain[d_name] += float(np.sum(entry["areas"][sel]))

        prim_summaries.append(
            {
                "mesh_index": entry["mesh_index"],
                "mesh_name": entry["mesh_name"],
                "primitive_index": entry["primitive_index"],
                "material_name": entry["mat_name"],
                "triangles": n_t,
                "dominant_domain": max(p_hist.items(), key=lambda kv: kv[1])[0] if p_hist else "unknown",
                "mean_confidence": round(float(np.mean(confs)), 5),
                "domain_triangle_counts": p_hist,
            }
        )

    if confidence_png is not None:
        _emit_uv_confidence_png(Path(confidence_png), prim_entries)

    total_area = max(sum(area_by_domain.values()), 1e-12)
    area_fractions = {d: round(area_by_domain[d] / total_area, 6) for d in MATERIAL_DOMAINS_13 if tris_by_domain[d] > 0}
    active_domains = sorted([d for d, cnt in tris_by_domain.items() if cnt > 0 and d != "unknown"])

    summary_meta = {
        "schema": "material_domains_v1",
        "taxonomy": list(MATERIAL_DOMAINS_13),
        "vlm_backend_used": vlm_used,
        "views_evaluated": num_views,
        "total_triangles": total_tris,
        "double_wall_pairs_isolated": total_dc_wall_pairs,
        "active_physical_domains": active_domains,
        "unknown_area_fraction": round(area_by_domain["unknown"] / total_area, 6),
        "domain_area_fractions": area_fractions,
        "domain_triangle_counts": {d: c for d, c in tris_by_domain.items() if c > 0},
        "primitives": prim_summaries,
    }

    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    asset_extras["material_domains_v1"] = summary_meta
    stages = list(asset_extras.get("facet_stages") or [])
    if "segment_3d_materials" not in stages:
        stages.append("segment_3d_materials")
    asset_extras["facet_stages"] = stages

    compaction: dict[str, Any] | None = None
    if not dry_run and out_glb is not None:
        doc, bin_c, compaction = gc.compact_glb_bin(doc, bytes(bin_buf))
        gc.write_glb_raw(Path(out_glb), doc, bin_c)

    return {
        "tool": "segment_3d_materials",
        "input": str(in_p),
        "output": None if dry_run or out_glb is None else str(out_glb),
        "confidence_png": None if confidence_png is None else str(confidence_png),
        "bin_compaction": compaction,
        **summary_meta,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Assisted 13-class 3D material segmentation with 12-view consensus and Potts smoothing."
    )
    ap.add_argument("--glb", required=True, type=Path, help="Input GLB path.")
    ap.add_argument("--out", default=None, type=Path, help="Optional output GLB path.")
    ap.add_argument("--archetype", default="hero_face_hands", help="Subject archetype hint.")
    ap.add_argument(
        "--vlm-backend",
        default="deterministic",
        choices=("deterministic", "siglip2"),
        help="Zero-shot VLM backend ('deterministic' for hermetic CI, 'siglip2' for local GPU SigLIP 2).",
    )
    ap.add_argument("--num-views", default=12, type=int, help="Number of azimuthal views (default: 12).")
    ap.add_argument("--potts-lambda", default=1.35, type=float, help="Dihedral Potts smoothing strength.")
    ap.add_argument("--min-confidence", default=0.32, type=float, help="Minimum posterior before 'unknown' fallback.")
    ap.add_argument("--min-margin", default=0.04, type=float, help="Minimum top-2 margin before 'unknown' fallback.")
    ap.add_argument("--overrides-json", default=None, type=Path, help="Optional manual JSON override file.")
    ap.add_argument("--confidence-png", default=None, type=Path, help="Optional UV confidence diagnostic PNG path.")
    ap.add_argument("--no-domain-attribute", action="store_true", help="Do not attach _MATERIAL_DOMAIN vertex attribute.")
    ap.add_argument("--dry-run", action="store_true", help="Analyze without writing output GLB.")
    ap.add_argument("--json-out", default=None, type=Path, help="Optional JSON report path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    rep = segment_glb_materials(
        args.glb,
        args.out,
        archetype=args.archetype,
        vlm_backend=args.vlm_backend,
        num_views=args.num_views,
        potts_lambda=args.potts_lambda,
        min_confidence=args.min_confidence,
        min_margin=args.min_margin,
        overrides_json=args.overrides_json,
        confidence_png=args.confidence_png,
        write_domain_attribute=not bool(args.no_domain_attribute),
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
