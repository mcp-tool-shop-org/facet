#!/usr/bin/env python3
"""Domain-masked metric micro-surface presets, curvature weathering, and ratified glTF 2.0 material extensions (Slice 4 / E78).

Consumes `_MATERIAL_DOMAIN` (Slice 2 / E76 13-class segmentation) and per-triangle UV-Jacobian
texel density `px/mm` to synthesize Nyquist-clamped (`g_Nyq == 0` below `2.05 px/period`)
multi-scale metric micro-normals, linear-RGB curvature/AO/world-Y weathering, and per-texel
domain-isolated Khronos glTF 2.0 extensions (`extensionsUsed` only, never `extensionsRequired`):
  - `cloth_matte` & `velvet_wool`: `0.48 mm` fine tabby weave + `3.8-4.2 mm` macro twill ribs +
    `18.0 mm` velvet crush waves, unresolved-weave roughness folding, `KHR_materials_sheen`
    (packing `sheenRoughnessTexture` strictly in RGBA **Alpha `A`**), and `KHR_materials_specular`.
  - `silk_anisotropic`: fine satin twill + `KHR_materials_anisotropy` + `KHR_materials_sheen`.
  - `leather`: periodic Worley/Voronoi `F2 - F1` full-grain hide pebbles (`4.2 mm` + `1.3 mm`) +
    convex ridge burnishing and crevice darkening.
  - `metal`: Voronoi hammer peens (`14.0 mm`) + directional brush streaks (`4.0 mm`) + convex
    ridge polish & concave oxide tarnish (preserving conductor `F0`).
  - `chitin_iridescent`: polygonal exocuticle scute grooves (`5.2 mm` Voronoi `F2 - F1`) +
    `KHR_materials_iridescence` (`iridescenceIor = 1.56`, `160..420 nm`, `iridescenceTexture`
    in **Red `R`** masked strictly to `chitin_iridescent`, thickness in **Green `G`**).

Leaves `skin`, `eye_cornea`, `eye_iris_sclera`, `mucosa`, and `enamel` texels untouched so Slice 3
(`E77`) biophysical skin and two-layer refractive eyes survive bit-identically.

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

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import biophysical_skin_eyes as bse  # noqa: E402
import charter_preflight as cp  # noqa: E402
import compile_fur_groom as cfg  # noqa: E402
import glb_compact as gc  # noqa: E402
import intrinsic_svbrdf_fuse as isf  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402
import segment_3d_materials as s3m  # noqa: E402

DOM_SKIN = s3m.DOMAIN_TO_ID["skin"]
DOM_CORNEA = s3m.DOMAIN_TO_ID["eye_cornea"]
DOM_SCLERA = s3m.DOMAIN_TO_ID["eye_iris_sclera"]
DOM_MUCOSA = s3m.DOMAIN_TO_ID["mucosa"]
DOM_ENAMEL = s3m.DOMAIN_TO_ID["enamel"]
DOM_HAIR = s3m.DOMAIN_TO_ID["hair_fur"]
DOM_CLOTH = s3m.DOMAIN_TO_ID["cloth_matte"]
DOM_VELVET = s3m.DOMAIN_TO_ID["velvet_wool"]
DOM_SILK = s3m.DOMAIN_TO_ID["silk_anisotropic"]
DOM_LEATHER = s3m.DOMAIN_TO_ID["leather"]
DOM_METAL = s3m.DOMAIN_TO_ID["metal"]
DOM_CHITIN = s3m.DOMAIN_TO_ID["chitin_iridescent"]
DOM_UNKNOWN = s3m.DOMAIN_TO_ID["unknown"]

TARGET_SURFACE_DOMAINS: frozenset[int] = frozenset(
    {DOM_CLOTH, DOM_VELVET, DOM_SILK, DOM_LEATHER, DOM_METAL, DOM_CHITIN}
)
PROTECTED_BIOPHYSICAL_DOMAINS: frozenset[int] = frozenset(
    {DOM_SKIN, DOM_CORNEA, DOM_SCLERA, DOM_MUCOSA, DOM_ENAMEL}
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _worley_f2_minus_f1(x_mm: np.ndarray, y_mm: np.ndarray, pitch_mm: float, seed: int) -> np.ndarray:
    """Band-limited cellular Worley F2 - F1 pebble/scute ridge field in [0, 1]."""
    gx = x_mm / float(pitch_mm)
    gy = y_mm / float(pitch_mm)
    ix = np.floor(gx).astype(np.int64)
    iy = np.floor(gy).astype(np.int64)
    d1 = np.full(gx.shape, 99.0, dtype=np.float64)
    d2 = np.full(gx.shape, 99.0, dtype=np.float64)

    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cx = ix + dx
            cy = iy + dy
            h1 = ((cx * 73856093) ^ (cy * 19349663) ^ (seed * 83492791)) & 0xFFFFFFFF
            h2 = ((cx * 2654435761) ^ (cy * 40503) ^ (seed * 1234577)) & 0xFFFFFFFF
            jx = 0.16 + 0.68 * (h1.astype(np.float64) / 4294967295.0)
            jy = 0.16 + 0.68 * (h2.astype(np.float64) / 4294967295.0)
            ddx = (cx.astype(np.float64) + jx) - gx
            ddy = (cy.astype(np.float64) + jy) - gy
            dist = np.sqrt(ddx * ddx + ddy * ddy + 1e-6)
            swap = dist < d1
            d2 = np.where(swap, d1, np.minimum(d2, dist))
            d1 = np.where(swap, dist, d1)

    gap = np.clip((d2 - d1) / 0.36, 0.0, 1.0)
    # Smooth C1 polynomial crown profile (0 in inter-pebble groove, 1 on pebble/scute plateau)
    return gap * gap * (3.0 - 2.0 * gap)


def compute_welded_signed_curvature_and_height(
    pos_m: np.ndarray,
    tris: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute welded signed convexity K_convex in [-1, 1] (+1 ridge, -1 groove) and normalized height h_y in [0, 1]."""
    p = np.asarray(pos_m, dtype=np.float64)
    f = np.asarray(tris, dtype=np.int64)
    v_nrm, inv, eu, ev, n_w = cfg.compute_welded_normals_and_graph(p, f)

    w_pos = np.zeros((n_w, 3), dtype=np.float64)
    w_cnt = np.zeros((n_w, 1), dtype=np.float64)
    np.add.at(w_pos, inv, p)
    np.add.at(w_cnt, inv, 1.0)
    w_pos /= np.maximum(w_cnt, 1.0)

    w_nrm = np.zeros((n_w, 3), dtype=np.float64)
    np.add.at(w_nrm, inv, v_nrm)
    w_nrm /= np.maximum(np.linalg.norm(w_nrm, axis=1, keepdims=True), 1e-12)

    k_w = np.zeros((n_w,), dtype=np.float64)
    if len(eu) > 0:
        diff = w_pos[ev] - w_pos[eu]
        d_len = np.linalg.norm(diff, axis=1, keepdims=True)
        d_unit = np.where(d_len > 1e-8, diff / np.maximum(d_len, 1e-8), 0.0)
        # Neighbors behind tangent plane -> dot < 0 -> convex ridge (+K)
        proj = -np.sum(d_unit * w_nrm[eu], axis=1)
        deg = np.zeros((n_w,), dtype=np.float64)
        np.add.at(k_w, eu, proj)
        np.add.at(deg, eu, 1.0)
        k_w = np.where(deg > 0, k_w / np.maximum(deg, 1.0), 0.0)
        scale = max(float(np.percentile(np.abs(k_w), 95)), 1e-4)
        k_w = np.tanh(k_w / scale)

    y_min, y_max = float(np.min(p[:, 1])), float(np.max(p[:, 1]))
    h_y = np.clip((p[:, 1] - y_min) / max(y_max - y_min, 1e-5), 0.0, 1.0)
    return k_w[inv], h_y


def rasterize_domain_and_weathering_uv(
    chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    tex_h: int,
    tex_w: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Rasterize (domain_id, K_convex, h_y, chart_valid) onto (tex_h, tex_w) with zero cross-domain interpolation.

    Each chunk is `(pos_m, uv, tris, tri_domain_id, v_curv, v_hy)`.
    """
    gh = min(int(tex_h), 1024)
    gw = min(int(tex_w), 1024)
    dom_grid = np.full((gh, gw), DOM_UNKNOWN, dtype=np.int64)
    curv_grid = np.zeros((gh, gw), dtype=np.float64)
    hy_grid = np.full((gh, gw), 0.5, dtype=np.float64)
    valid_grid = np.zeros((gh, gw), dtype=bool)

    for _pos_m, uv, tris, tri_dom, v_curv, v_hy in chunks:
        if len(tris) == 0:
            continue
        t_uv = uv[tris]
        tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
        t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
        tx = t_uv[:, :, 0] * float(gw - 1)
        ty = t_uv[:, :, 1] * float(gh - 1)

        tri_c = np.mean(v_curv[tris], axis=1)
        tri_h = np.mean(v_hy[tris], axis=1)

        min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
        max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
        min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
        max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))

        small = ((max_xa - min_xa) <= 1) & ((max_ya - min_ya) <= 1)
        if np.any(small):
            cx = np.clip(np.round(np.mean(tx[small], axis=1)).astype(np.int64), 0, gw - 1)
            cy = np.clip(np.round(np.mean(ty[small], axis=1)).astype(np.int64), 0, gh - 1)
            dom_grid[cy, cx] = tri_dom[small]
            curv_grid[cy, cx] = tri_c[small]
            hy_grid[cy, cx] = tri_h[small]
            valid_grid[cy, cx] = True

        for ti in np.flatnonzero(~small):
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
            ins = (b0 >= -1e-3) & (b1 >= -1e-3) & (b2 >= -1e-3)
            if np.any(ins):
                vi = tris[ti]
                cp_patch = b0 * v_curv[vi[0]] + b1 * v_curv[vi[1]] + b2 * v_curv[vi[2]]
                hp_patch = b0 * v_hy[vi[0]] + b1 * v_hy[vi[1]] + b2 * v_hy[vi[2]]
                dom_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = int(tri_dom[ti])
                curv_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = cp_patch[ins]
                hy_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = hp_patch[ins]
                valid_grid[my0 : my1 + 1, mx0 : mx1 + 1][ins] = True

    if (gh, gw) != (tex_h, tex_w):
        dom_up = np.asarray(
            Image.fromarray(dom_grid.astype(np.uint8), mode="L").resize((tex_w, tex_h), Image.Resampling.NEAREST),
            dtype=np.int64,
        )
        valid_up = (
            np.asarray(
                Image.fromarray(valid_grid.astype(np.uint8) * 255, mode="L").resize(
                    (tex_w, tex_h), Image.Resampling.NEAREST
                ),
                dtype=np.uint8,
            )
            > 0
        )
        curv_up = isf._downsample_grid(curv_grid, tex_h, tex_w)
        hy_up = isf._downsample_grid(hy_grid, tex_h, tex_w)
        return dom_up, curv_up, hy_up, valid_up
    return dom_grid, curv_grid, hy_grid, valid_grid


def evaluate_microsurface_height_mm(
    x_mm: np.ndarray,
    y_mm: np.ndarray,
    px_per_mm: np.ndarray,
    domain_id_map: np.ndarray,
    *,
    clamp_nyquist: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate multi-scale metric height field (mm), groove/cavity mask [0, 1], and unresolved-weave roughness bonus.

    Can be evaluated at 1x atlas resolution or on a 4x supersampled metric grid to verify 2D FFT
    spectral energy above local Nyquist `f > 0.5 * px_per_mm` cycles/mm.
    """
    dom = np.asarray(domain_id_map, dtype=np.int64)
    shape = x_mm.shape
    h_mm = np.zeros(shape, dtype=np.float64)
    cavity = np.zeros(shape, dtype=np.float64)
    rough_fold = np.zeros(shape, dtype=np.float64)

    def _g(period_mm: float) -> np.ndarray | float:
        return bse.nyquist_band_gain(period_mm, px_per_mm) if clamp_nyquist else 1.0

    # 1. cloth_matte: 0.48 mm fine 1/1 tabby weave + 3.80 mm macro yarn-bundle twill rib
    m_cloth = dom == DOM_CLOTH
    if np.any(m_cloth):
        g_fine = _g(0.48)
        g_macro = _g(3.80)
        tabby = 0.5 * (np.cos(2.0 * math.pi * x_mm / 0.48) + np.cos(2.0 * math.pi * y_mm / 0.48))
        rib = 0.5 * np.cos(2.0 * math.pi * (0.8 * x_mm + 0.6 * y_mm) / 3.80)
        c_h = 0.024 * g_fine * tabby + 0.052 * g_macro * rib
        h_mm = np.where(m_cloth, c_h, h_mm)
        cavity = np.where(m_cloth, np.clip(0.5 - 0.5 * (g_macro * rib), 0.0, 1.0) * 0.45, cavity)
        unres = 1.0 - (g_fine if isinstance(g_fine, np.ndarray) else float(g_fine))
        rough_fold = np.where(m_cloth, 0.035 * unres, rough_fold)

    # 2. velvet_wool: 4.20 mm lofty 2/2 twill + 18.0 mm nap crush wave
    m_velvet = dom == DOM_VELVET
    if np.any(m_velvet):
        g_twill = _g(4.20)
        g_crush = _g(18.0)
        twill = 0.5 * np.cos(2.0 * math.pi * (x_mm - y_mm) / 4.20)
        crush = 0.5 * np.sin(2.0 * math.pi * x_mm / 18.0) * np.cos(2.0 * math.pi * y_mm / 21.0)
        v_h = 0.046 * g_twill * twill + 0.075 * g_crush * crush
        h_mm = np.where(m_velvet, v_h, h_mm)
        cavity = np.where(m_velvet, np.clip(0.5 - 0.5 * (g_crush * crush), 0.0, 1.0) * 0.40, cavity)
        rough_fold = np.where(m_velvet, 0.025, rough_fold)

    # 3. silk_anisotropic: 0.42 mm fine satin + 3.20 mm ribbon wave
    m_silk = dom == DOM_SILK
    if np.any(m_silk):
        g_sf = _g(0.42)
        g_sm = _g(3.20)
        satin = 0.5 * np.cos(2.0 * math.pi * x_mm / 0.42)
        wave = 0.5 * np.cos(2.0 * math.pi * (x_mm + 0.5 * y_mm) / 3.20)
        h_mm = np.where(m_silk, 0.012 * g_sf * satin + 0.026 * g_sm * wave, h_mm)

    # 4. leather: periodic Worley F2 - F1 full-grain hide pebbles (4.20 mm + 1.30 mm pores)
    m_leather = dom == DOM_LEATHER
    if np.any(m_leather):
        g_peb = _g(4.20)
        g_por = _g(1.30)
        pebble = _worley_f2_minus_f1(x_mm, y_mm, 4.20, seed=401)
        pore = bse._worley_gaussian_pores(x_mm, y_mm, 1.30, seed=409)
        l_h = 0.085 * g_peb * (pebble - 0.5) + 0.025 * g_por * pore
        h_mm = np.where(m_leather, l_h, h_mm)
        cavity = np.where(m_leather, np.clip(1.0 - pebble, 0.0, 1.0) * g_peb, cavity)

    # 5. metal: 14.0 mm Voronoi hammer peen bowls + 4.00 mm brushed-steel directional streaks
    m_metal = dom == DOM_METAL
    if np.any(m_metal):
        g_peen = _g(14.0)
        g_brush = _g(4.00)
        peen = _worley_f2_minus_f1(x_mm, y_mm, 14.0, seed=503)
        brush = 0.5 * np.cos(2.0 * math.pi * y_mm / 4.00 + 0.35 * np.sin(2.0 * math.pi * x_mm / 16.0))
        mt_h = 0.065 * g_peen * (peen - 0.5) + 0.018 * g_brush * brush
        h_mm = np.where(m_metal, mt_h, h_mm)
        cavity = np.where(m_metal, np.clip(1.0 - peen, 0.0, 1.0) * 0.35 * g_peen, cavity)

    # 6. chitin_iridescent: 5.20 mm polygonal exocuticle scute grooves + 2.40 mm setal puncture pits
    m_chitin = dom == DOM_CHITIN
    if np.any(m_chitin):
        g_scute = _g(5.20)
        g_pit = _g(2.40)
        scute = _worley_f2_minus_f1(x_mm, y_mm, 5.20, seed=607)
        pit = bse._worley_gaussian_pores(x_mm, y_mm, 2.40, seed=613)
        ch_h = 0.072 * g_scute * (scute - 0.5) + 0.034 * g_pit * pit
        h_mm = np.where(m_chitin, ch_h, h_mm)
        cavity = np.where(m_chitin, np.clip(1.0 - scute, 0.0, 1.0) * g_scute, cavity)

    return h_mm, cavity, rough_fold


def apply_glb_microsurface_presets(
    in_glb: Path,
    out_glb: Path | None,
    *,
    weathering_strength: float = 0.65,
    clamp_nyquist: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply domain-masked metric micro-surface presets, curvature weathering, and glTF 2.0 extensions."""
    if not (0.0 <= weathering_strength <= 1.0):
        _andon(f"--weathering-strength must lie in [0, 1], got {weathering_strength}")

    in_p = Path(in_glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")

    doc, bin_bytes = gc.read_glb_raw(in_p)
    orig_bin = bytes(bin_bytes)
    bin_buf = bytearray(orig_bin)
    meshes = doc.get("meshes") or []
    materials = doc.setdefault("materials", [])
    textures = doc.get("textures") or []

    def _acc_sha256(acc_idx: int) -> str:
        arr = cp.read_accessor(doc, bytes(bin_buf), int(acc_idx))
        h = hashlib.sha256()
        h.update(np.ascontiguousarray(arr).tobytes())
        return h.hexdigest()

    # Snapshot all geometry, skinning, morph, and cloth-pin/wind accessors for SHA-256 invariance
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

    # Group primitives by material_index
    prims_by_mat: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    for mi, m_obj in enumerate(meshes):
        for pr in m_obj.get("primitives") or []:
            mat_i = pr.get("material")
            if mat_i is not None and 0 <= int(mat_i) < len(materials):
                prims_by_mat.setdefault(int(mat_i), []).append((mi, pr))

    mat_reports: list[dict[str, Any]] = []

    for mat_idx, m_prims in sorted(prims_by_mat.items()):
        mat = materials[mat_idx]
        mat_name = str(mat.get("name") or f"mat_{mat_idx}")
        mat_low = mat_name.lower()

        # Never overwrite dedicated skin, ocular, oral, or groom card materials
        if (mat.get("extras") or {}).get("facet_groom") or (mat.get("extras") or {}).get("facet_sss"):
            continue
        if any(
            tok in mat_low
            for tok in (
                "m_face",
                "m_backhead",
                "cornea",
                "sclera",
                "lacrimal",
                "eyelash",
                "eyeocclusion",
                "teeth",
                "gums",
                "mouth",
                "herohair",
                "groom",
            )
        ):
            continue

        # Gather geometry, UVs, and per-triangle domains across all primitives using this material
        uv_chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        dom_chunks: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
        all_tri_doms: list[np.ndarray] = []
        has_uv = False

        for mi, pr in m_prims:
            at = pr.get("attributes") or {}
            if "POSITION" not in at:
                continue
            pv = cp.read_accessor(doc, orig_bin, int(at["POSITION"])).astype(np.float64)
            fv = cp._prim_faces(doc, orig_bin, pr, len(pv))
            if len(fv) == 0:
                continue

            if "_MATERIAL_DOMAIN" in at:
                v_dom = cp.read_accessor(doc, orig_bin, int(at["_MATERIAL_DOMAIN"])).reshape(-1).astype(np.int64)
                # Majority domain per triangle (mode across 3 vertices)
                td0, td1, td2 = v_dom[fv[:, 0]], v_dom[fv[:, 1]], v_dom[fv[:, 2]]
                tri_dom = np.where((td0 == td1) | (td0 == td2), td0, np.where(td1 == td2, td1, td0))
            elif "collarlining" in mat_low or "silk" in mat_low:
                tri_dom = np.full((len(fv),), DOM_SILK, dtype=np.int64)
            elif any(k in mat_low for k in ("armor", "steel", "metal", "iron", "bronze")):
                tri_dom = np.full((len(fv),), DOM_METAL, dtype=np.int64)
            elif "leather" in mat_low:
                tri_dom = np.full((len(fv),), DOM_LEATHER, dtype=np.int64)
            elif "chitin" in mat_low:
                tri_dom = np.full((len(fv),), DOM_CHITIN, dtype=np.int64)
            elif "velvet" in mat_low or "wool" in mat_low:
                tri_dom = np.full((len(fv),), DOM_VELVET, dtype=np.int64)
            else:
                tri_dom = np.full((len(fv),), DOM_CLOTH, dtype=np.int64)

            all_tri_doms.append(tri_dom)
            if "TEXCOORD_0" in at:
                has_uv = True
                uv = cp.read_accessor(doc, orig_bin, int(at["TEXCOORD_0"])).astype(np.float64)
                v_curv, v_hy = compute_welded_signed_curvature_and_height(pv, fv)
                uv_chunks.append((pv, uv, fv))
                dom_chunks.append((pv, uv, fv, tri_dom, v_curv, v_hy))

        if not all_tri_doms:
            continue
        cat_doms = np.concatenate(all_tri_doms)
        target_tri_count = int(np.sum(np.isin(cat_doms, list(TARGET_SURFACE_DOMAINS))))
        if target_tri_count == 0:
            continue

        # Handle UV-less single-domain primitives (e.g. CollarLiningSeal) cleanly via scalar extensions
        exts = dict(mat.get("extensions") or {})
        if not has_uv:
            vals, cnts = np.unique(cat_doms, return_counts=True)
            dom_mode = int(vals[int(np.argmax(cnts))])
            pbr = mat.setdefault("pbrMetallicRoughness", {})
            if dom_mode in (DOM_SILK, DOM_VELVET, DOM_CLOTH):
                pbr["metallicFactor"] = 0.0
                pbr["roughnessFactor"] = 0.38 if dom_mode == DOM_SILK else (0.88 if dom_mode == DOM_VELVET else 0.82)
                exts["KHR_materials_sheen"] = {
                    "sheenColorFactor": [0.22, 0.20, 0.24] if dom_mode == DOM_SILK else [0.36, 0.16, 0.18],
                    "sheenRoughnessFactor": 0.36 if dom_mode == DOM_SILK else 0.56,
                }
                _ensure_used(doc, "KHR_materials_sheen")
            mat["extensions"] = exts
            mat_reports.append(
                {
                    "material_index": mat_idx,
                    "material_name": mat_name,
                    "uv_mapped": False,
                    "dominant_domain": s3m.MATERIAL_DOMAINS_13[dom_mode],
                    "target_triangles": target_tri_count,
                }
            )
            continue

        # Ensure MikkTSpace-compatible TANGENT (VEC4) exists on every UV-mapped primitive referencing this material
        for _mi, pr in m_prims:
            at = pr.setdefault("attributes", {})
            if "TANGENT" not in at and "POSITION" in at and "NORMAL" in at and "TEXCOORD_0" in at:
                p_a = cp.read_accessor(doc, bytes(bin_buf), int(at["POSITION"]))
                n_a = cp.read_accessor(doc, bytes(bin_buf), int(at["NORMAL"]))
                u_a = cp.read_accessor(doc, bytes(bin_buf), int(at["TEXCOORD_0"]))
                f_a = cp._prim_faces(doc, bytes(bin_buf), pr, len(p_a))
                t_a = bse._compute_orthonormal_tangents(p_a, n_a, u_a, f_a)
                at["TANGENT"] = mkt.append_accessor_array(doc, bin_buf, t_a, "VEC4", mkt.COMP_FLOAT, target=34962)

        pbr = mat.setdefault("pbrMetallicRoughness", {})
        bc_ref = pbr.get("baseColorTexture")
        bc_im = isf._resolve_tex_image(doc, bc_ref)
        sampler_idx = None
        if isinstance(bc_ref, dict) and 0 <= int(bc_ref.get("index", -1)) < len(textures):
            sampler_idx = textures[int(bc_ref["index"])].get("sampler")

        if bc_im is not None:
            pil_bc, _ = isf._decode_glb_image(doc, orig_bin, bc_im)
            tex_w, tex_h = pil_bc.size
            bc_rgba = pil_bc.mode == "RGBA"
            bc_arr = np.asarray(pil_bc.convert("RGBA" if bc_rgba else "RGB"), dtype=np.uint8)
            rgb_u8 = bc_arr[..., :3]
            alpha_ch = bc_arr[..., 3:4] if bc_rgba else None
        else:
            tex_w, tex_h = 1024, 1024
            bcf = pbr.get("baseColorFactor") or [0.4, 0.4, 0.4, 1.0]
            rgb_u8 = np.broadcast_to(
                np.clip(np.round(np.asarray(bcf[:3], dtype=np.float64) * 255.0), 0, 255).astype(np.uint8),
                (tex_h, tex_w, 3),
            ).copy()
            alpha_ch = None

        mr_ref = pbr.get("metallicRoughnessTexture")
        mr_im = isf._resolve_tex_image(doc, mr_ref)
        if mr_im is not None:
            pil_mr, _ = isf._decode_glb_image(doc, orig_bin, mr_im)
            orm_u8 = np.asarray(pil_mr.resize((tex_w, tex_h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.uint8)
        else:
            r_def = int(round(float(pbr.get("roughnessFactor", 0.75)) * 255.0))
            m_def = int(round(float(pbr.get("metallicFactor", 0.0)) * 255.0))
            orm_u8 = np.dstack(
                [
                    np.full((tex_h, tex_w), 255, dtype=np.uint8),
                    np.full((tex_h, tex_w), r_def, dtype=np.uint8),
                    np.full((tex_h, tex_w), m_def, dtype=np.uint8),
                ]
            )

        nrm_ref = mat.get("normalTexture")
        nrm_im = isf._resolve_tex_image(doc, nrm_ref)
        if nrm_im is not None:
            pil_nrm, _ = isf._decode_glb_image(doc, orig_bin, nrm_im)
            orig_nrm_u8 = np.asarray(pil_nrm.resize((tex_w, tex_h), Image.Resampling.BILINEAR).convert("RGB"), dtype=np.uint8)
            macro_nrm = bse.decode_normal_u8(orig_nrm_u8)
        else:
            orig_nrm_u8 = np.dstack(
                [
                    np.full((tex_h, tex_w), 128, dtype=np.uint8),
                    np.full((tex_h, tex_w), 128, dtype=np.uint8),
                    np.full((tex_h, tex_w), 255, dtype=np.uint8),
                ]
            )
            macro_nrm = np.dstack(
                [
                    np.zeros((tex_h, tex_w), dtype=np.float64),
                    np.zeros((tex_h, tex_w), dtype=np.float64),
                    np.ones((tex_h, tex_w), dtype=np.float64),
                ]
            )

        px_per_mm, uv_valid = bse.rasterize_uv_jacobian_px_per_mm(uv_chunks, tex_h, tex_w)
        dom_uv, curv_uv, hy_uv, dom_valid = rasterize_domain_and_weathering_uv(dom_chunks, tex_h, tex_w)
        active_uv = uv_valid & dom_valid & np.isin(dom_uv, list(TARGET_SURFACE_DOMAINS))

        med_d = float(np.median(px_per_mm[uv_valid])) if np.any(uv_valid) else 1.0
        d_ref = max(med_d, 0.25)
        yy, xx = np.indices((tex_h, tex_w))
        x_mm = xx.astype(np.float64) / d_ref
        y_mm = (float(tex_h - 1) - yy.astype(np.float64)) / d_ref

        h_mm, cavity_01, rough_fold = evaluate_microsurface_height_mm(
            x_mm, y_mm, px_per_mm, dom_uv, clamp_nyquist=clamp_nyquist
        )
        micro_nrm = bse.height_mm_to_opengl_normal(h_mm, np.maximum(px_per_mm, 0.25), valid_mask=active_uv, slope_scale=1.0)
        composed_nrm = bse.compose_rnm_normals(macro_nrm, micro_nrm)
        nrm_u8 = np.where(active_uv[..., None], bse.encode_normal_u8(composed_nrm), orig_nrm_u8)
        unit_norm_rate = float(
            np.mean(
                (np.linalg.norm(bse.decode_normal_u8(nrm_u8)[active_uv], axis=-1) >= 0.99)
                & (np.linalg.norm(bse.decode_normal_u8(nrm_u8)[active_uv], axis=-1) <= 1.01)
            )
        ) if np.any(active_uv) else 1.0

        # Linear-RGB curvature + AO + world-Y procedural weathering (strictly on TARGET_SURFACE_DOMAINS)
        rgb_lin = isf.srgb_to_linear(rgb_u8.astype(np.float64) / 255.0)
        ao_01 = orm_u8[..., 0].astype(np.float64) / 255.0
        rough_01 = orm_u8[..., 1].astype(np.float64) / 255.0
        metal_01 = orm_u8[..., 2].astype(np.float64) / 255.0

        w_str = float(weathering_strength)
        # Organic fBM breakup so wear never looks like uniform wireframe highlights
        fbm = 0.5 + 0.30 * np.sin(2.0 * math.pi * x_mm / 34.0) * np.cos(2.0 * math.pi * y_mm / 29.0) + 0.20 * np.cos(
            2.0 * math.pi * (x_mm + y_mm) / 17.0
        )
        edge_w = w_str * bse._smoothstep(0.22, 0.72, curv_uv) * fbm
        crev_w = w_str * bse._smoothstep(0.20, 0.75, 1.0 - ao_01) * (0.5 + 0.5 * bse._smoothstep(-0.12, -0.60, curv_uv))
        hem_dust = w_str * bse._smoothstep(0.24, 0.0, hy_uv) * (0.4 + 0.6 * fbm)

        new_rgb = rgb_lin.copy()
        new_rough = rough_01.copy()
        new_metal = metal_01.copy()
        new_ao = np.where(active_uv, np.clip(ao_01 * (1.0 - 0.12 * cavity_01), 0.08, 1.0), ao_01)

        m_cloth_v = active_uv & ((dom_uv == DOM_CLOTH) | (dom_uv == DOM_VELVET))
        if np.any(m_cloth_v):
            r_floor = np.where(dom_uv == DOM_VELVET, 0.82, 0.76)
            new_rough = np.where(m_cloth_v, np.clip(np.maximum(rough_01, r_floor) + rough_fold + 0.06 * hem_dust, 0.74, 0.96), new_rough)
            new_metal = np.where(m_cloth_v, 0.0, new_metal)
            dust_c = np.array([0.16, 0.14, 0.11], dtype=np.float64)[None, None, :]
            new_rgb = np.where(m_cloth_v[..., None], new_rgb * (1.0 - 0.16 * hem_dust[..., None]) + dust_c * (0.16 * hem_dust[..., None]), new_rgb)

        m_silk_v = active_uv & (dom_uv == DOM_SILK)
        if np.any(m_silk_v):
            new_rough = np.where(m_silk_v, np.clip(0.36 + 0.10 * cavity_01, 0.28, 0.48), new_rough)
            new_metal = np.where(m_silk_v, 0.0, new_metal)

        m_leath_v = active_uv & (dom_uv == DOM_LEATHER)
        if np.any(m_leath_v):
            l_r = np.clip(0.50 - 0.12 * edge_w + 0.14 * crev_w + 0.08 * cavity_01, 0.30, 0.92)
            new_rough = np.where(m_leath_v, 0.40 * rough_01 + 0.60 * l_r, new_rough)
            new_metal = np.where(m_leath_v, 0.0, new_metal)
            warm_lift = np.stack([1.0 + 0.14 * edge_w, 1.0 + 0.10 * edge_w, 1.0 + 0.03 * edge_w], axis=-1)
            crev_dark = (1.0 - 0.22 * crev_w)[..., None]
            new_rgb = np.where(m_leath_v[..., None], np.clip(new_rgb * warm_lift * crev_dark, 0.0, 1.0), new_rgb)

        m_metal_v = active_uv & (dom_uv == DOM_METAL)
        if np.any(m_metal_v):
            # Preserve conductor F0; polish exposed ridges while tarnishing deep oxide crevices
            pol_r = np.clip(rough_01 * (1.0 - 0.32 * edge_w) + 0.22 * crev_w, 0.18, 0.82)
            new_rough = np.where(m_metal_v, pol_r, new_rough)
            ox_drop = np.clip(1.0 - 0.35 * crev_w, 0.55, 1.0)
            new_metal = np.where(m_metal_v, np.clip(np.maximum(metal_01, 0.90) * ox_drop, 0.50, 1.0), new_metal)

        m_chitin_v = active_uv & (dom_uv == DOM_CHITIN)
        if np.any(m_chitin_v):
            # Keep dark carapace base albedo dark (median Y_lin <= 0.12) while giving smooth specular exocuticle gloss
            ch_r = np.clip(0.30 + 0.14 * cavity_01 + 0.10 * crev_w - 0.06 * edge_w, 0.20, 0.52)
            new_rough = np.where(m_chitin_v, ch_r, new_rough)
            new_metal = np.where(m_chitin_v, 0.0, new_metal)

        final_rgb_u8 = np.where(
            active_uv[..., None],
            np.clip(np.round(isf.linear_to_srgb(np.clip(new_rgb, 0.0, 1.0)) * 255.0), 0, 255).astype(np.uint8),
            rgb_u8,
        )
        computed_orm_u8 = np.dstack(
            [
                np.clip(np.round(new_ao * 255.0), 0, 255).astype(np.uint8),
                np.clip(np.round(new_rough * 255.0), 0, 255).astype(np.uint8),
                np.clip(np.round(new_metal * 255.0), 0, 255).astype(np.uint8),
            ]
        )
        final_orm_u8 = np.where(active_uv[..., None], computed_orm_u8, orm_u8)

        if alpha_ch is not None:
            bc_pil = Image.fromarray(np.dstack([final_rgb_u8, alpha_ch]), mode="RGBA")
        else:
            bc_pil = Image.fromarray(final_rgb_u8, mode="RGB")

        bc_tex = cfg._append_png_texture(doc, bin_buf, bc_pil, f"{mat_name}_micro2027_bc", sampler_idx)
        orm_tex = cfg._append_png_texture(doc, bin_buf, Image.fromarray(final_orm_u8, mode="RGB"), f"{mat_name}_micro2027_orm", sampler_idx)
        nrm_tex = cfg._append_png_texture(doc, bin_buf, Image.fromarray(nrm_u8, mode="RGB"), f"{mat_name}_micro2027_nrm", sampler_idx)

        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["baseColorTexture"] = {"index": bc_tex}
        pbr["metallicFactor"] = 1.0
        pbr["roughnessFactor"] = 1.0
        pbr["metallicRoughnessTexture"] = {"index": orm_tex}
        mat["occlusionTexture"] = {"index": orm_tex, "strength": 1.0}
        mat["normalTexture"] = {"index": nrm_tex, "scale": 1.0}

        # Emit per-texel domain-isolated KHR_materials_sheen (when cloth/velvet/silk >= 1% of valid texels)
        ext_h = min(tex_h, 1024)
        ext_w = min(tex_w, 1024)
        if (ext_h, ext_w) != (tex_h, tex_w):
            dom_ext = np.asarray(
                Image.fromarray(dom_uv.astype(np.uint8), mode="L").resize((ext_w, ext_h), Image.Resampling.NEAREST),
                dtype=np.int64,
            )
            val_ext = (
                np.asarray(
                    Image.fromarray(uv_valid.astype(np.uint8) * 255, mode="L").resize((ext_w, ext_h), Image.Resampling.NEAREST),
                    dtype=np.uint8,
                )
                > 0
            )
            rgb_ext_lin = isf.srgb_to_linear(
                np.asarray(Image.fromarray(final_rgb_u8, mode="RGB").resize((ext_w, ext_h), Image.Resampling.BILINEAR), dtype=np.uint8).astype(np.float64)
                / 255.0
            )
            curv_ext = isf._downsample_grid(curv_uv, ext_h, ext_w)
            ao_ext = isf._downsample_grid(new_ao, ext_h, ext_w)
            hy_ext = isf._downsample_grid(hy_uv, ext_h, ext_w)
        else:
            dom_ext, val_ext, rgb_ext_lin, curv_ext, ao_ext, hy_ext = dom_uv, uv_valid, np.clip(new_rgb, 0.0, 1.0), curv_uv, new_ao, hy_uv

        sheen_mask = val_ext & ((dom_ext == DOM_CLOTH) | (dom_ext == DOM_VELVET) | (dom_ext == DOM_SILK))
        sheen_stats: dict[str, Any] | None = None
        if int(np.sum(sheen_mask)) >= 64:
            # Strict per-texel zeroing outside cloth/velvet/silk so metal & skin texels receive 0.000000 sheen!
            sheen_lin = np.zeros((ext_h, ext_w, 3), dtype=np.float64)
            is_velv = val_ext & (dom_ext == DOM_VELVET)
            is_clth = val_ext & (dom_ext == DOM_CLOTH)
            is_slk = val_ext & (dom_ext == DOM_SILK)
            # Brighter dye-tinted retroreflection on velvet/wool, muted dry fiber lift on matte cloth
            velv_c = np.clip(rgb_ext_lin * 2.10 + 0.09, 0.08, 0.68)
            clth_c = np.clip(rgb_ext_lin * 0.95 + 0.05, 0.04, 0.34)
            slk_c = np.clip(rgb_ext_lin * 1.35 + 0.06, 0.06, 0.48)
            sheen_lin = np.where(is_velv[..., None], velv_c, sheen_lin)
            sheen_lin = np.where(is_clth[..., None], clth_c, sheen_lin)
            sheen_lin = np.where(is_slk[..., None], slk_c, sheen_lin)
            sheen_srgb_u8 = np.where(
                sheen_mask[..., None],
                np.clip(np.round(isf.linear_to_srgb(sheen_lin) * 255.0), 0, 255).astype(np.uint8),
                0,
            )

            # Khronos KHR_materials_sheen: sheenRoughnessTexture MUST reside in RGBA Alpha (A)!
            sh_rough_01 = np.full((ext_h, ext_w), 0.72, dtype=np.float64)
            sh_rough_01 = np.where(is_velv, np.clip(0.28 + 0.22 * (1.0 - ao_ext) + 0.14 * (1.0 - hy_ext), 0.20, 0.64), sh_rough_01)
            sh_rough_01 = np.where(is_clth, np.clip(0.56 + 0.24 * (1.0 - ao_ext) + 0.12 * (1.0 - hy_ext), 0.44, 0.90), sh_rough_01)
            sh_rough_01 = np.where(is_slk, np.clip(0.32 + 0.12 * (1.0 - ao_ext), 0.24, 0.50), sh_rough_01)
            sh_rough_a_u8 = np.clip(np.round(sh_rough_01 * 255.0), 16, 248).astype(np.uint8)
            sh_rough_rgba = np.dstack([np.full((ext_h, ext_w, 3), 255, dtype=np.uint8), sh_rough_a_u8])

            sh_col_tex = cfg._append_png_texture(
                doc, bin_buf, Image.fromarray(sheen_srgb_u8, mode="RGB"), f"{mat_name}_micro2027_sheen_col", sampler_idx
            )
            sh_rgh_tex = cfg._append_png_texture(
                doc, bin_buf, Image.fromarray(sh_rough_rgba, mode="RGBA"), f"{mat_name}_micro2027_sheen_rgh_a", sampler_idx
            )
            exts["KHR_materials_sheen"] = {
                "sheenColorFactor": [1.0, 1.0, 1.0],
                "sheenColorTexture": {"index": sh_col_tex},
                "sheenRoughnessFactor": 1.0,
                "sheenRoughnessTexture": {"index": sh_rgh_tex},
            }
            _ensure_used(doc, "KHR_materials_sheen")

            dec_sheen_lin = isf.srgb_to_linear(sheen_srgb_u8.astype(np.float64) / 255.0)
            m_met_skin = val_ext & ((dom_ext == DOM_METAL) | (dom_ext == DOM_SKIN))
            sheen_stats = {
                "velvet_sheen_linear_mean": round(float(np.mean(dec_sheen_lin[is_velv])), 6) if np.any(is_velv) else None,
                "cloth_sheen_linear_mean": round(float(np.mean(dec_sheen_lin[is_clth])), 6) if np.any(is_clth) else None,
                "metal_skin_sheen_linear_mean": round(float(np.mean(dec_sheen_lin[m_met_skin])), 6) if np.any(m_met_skin) else 0.0,
                "sheen_roughness_alpha_std": round(float(np.std(sh_rough_a_u8[sheen_mask].astype(np.float64) / 255.0)), 6),
            }

            # Suppress plastic specular glints on fabric while leaving non-target domains (skin, metal, etc.) at exact 255 (1.0 identity)
            spec_a = np.full((ext_h, ext_w), 255, dtype=np.uint8)
            spec_a = np.where(is_velv, 86, spec_a)   # 0.337255
            spec_a = np.where(is_clth, 112, spec_a)  # 0.439216
            spec_a = np.where(val_ext & (dom_ext == DOM_LEATHER), np.clip(np.round((0.76 * ao_ext) * 255.0), 96, 224).astype(np.uint8), spec_a)
            spec_rgba = np.dstack([np.full((ext_h, ext_w, 3), 255, dtype=np.uint8), spec_a])
            spec_tex = cfg._append_png_texture(
                doc, bin_buf, Image.fromarray(spec_rgba, mode="RGBA"), f"{mat_name}_micro2027_spec", sampler_idx
            )
            exts["KHR_materials_specular"] = {
                "specularFactor": 1.0,
                "specularColorFactor": [1.0, 1.0, 1.0],
                "specularTexture": {"index": spec_tex},
            }
            _ensure_used(doc, "KHR_materials_specular")
        else:
            dec_sheen_lin = np.zeros((ext_h, ext_w, 3), dtype=np.float64)
            spec_a = np.full((ext_h, ext_w), 255, dtype=np.uint8)

        # Emit KHR_materials_iridescence STRICTLY when genuine chitin_iridescent triangles exist (>= 64 texels)
        chitin_mask = val_ext & (dom_ext == DOM_CHITIN)
        irid_stats: dict[str, Any] | None = None
        if int(np.sum(chitin_mask)) >= 64:
            # Red (R) = iridescence weight (strictly 0 outside chitin_iridescent!), Green (G) = thin-film thickness [0, 1]
            irid_r = np.where(chitin_mask, np.clip(0.58 + 0.36 * bse._smoothstep(-0.2, 0.65, curv_ext), 0.35, 0.96), 0.0)
            irid_g = np.where(chitin_mask, np.clip(0.35 + 0.45 * ao_ext + 0.20 * curv_ext, 0.08, 0.95), 0.0)
            irid_u8 = np.dstack(
                [
                    np.clip(np.round(irid_r * 255.0), 0, 255).astype(np.uint8),
                    np.clip(np.round(irid_g * 255.0), 0, 255).astype(np.uint8),
                    np.zeros((ext_h, ext_w), dtype=np.uint8),
                ]
            )
            irid_tex = cfg._append_png_texture(
                doc, bin_buf, Image.fromarray(irid_u8, mode="RGB"), f"{mat_name}_micro2027_iridescence_rg", sampler_idx
            )
            exts["KHR_materials_iridescence"] = {
                "iridescenceFactor": 0.58,
                "iridescenceTexture": {"index": irid_tex},
                "iridescenceIor": 1.56,
                "iridescenceThicknessMinimum": 160.0,
                "iridescenceThicknessMaximum": 420.0,
                "iridescenceThicknessTexture": {"index": irid_tex},
            }
            _ensure_used(doc, "KHR_materials_iridescence")

            r_dec = irid_u8[..., 0].astype(np.float64) / 255.0
            non_chitin = val_ext & (~chitin_mask)
            ch_mean = float(np.mean(r_dec[chitin_mask]))
            non_mean = float(np.mean(r_dec[non_chitin])) if np.any(non_chitin) else 0.0
            irid_stats = {
                "chitin_iridescence_r_mean": round(ch_mean, 6),
                "non_chitin_iridescence_r_mean": round(non_mean, 6),
                "chitin_minus_other_delta": round(ch_mean - non_mean, 6),
            }
            eff_irid_map = 0.58 * r_dec
        else:
            eff_irid_map = np.zeros((ext_h, ext_w), dtype=np.float64)

        # Emit brushed-metal / silk KHR_materials_anisotropy if material does not already carry hair/fur anisotropy
        aniso_mask = val_ext & ((dom_ext == DOM_METAL) | (dom_ext == DOM_SILK))
        if int(np.sum(aniso_mask)) >= 64 and "KHR_materials_anisotropy" not in exts:
            # Brush grooves along horizontal/vertical -> 90-deg rotated GGX highlight direction
            an_b = np.where(aniso_mask, np.clip(np.round((0.45 + 0.35 * ao_ext) * 255.0), 0, 255).astype(np.uint8), 0)
            an_u8 = np.dstack(
                [
                    np.full((ext_h, ext_w), 255, dtype=np.uint8),
                    np.full((ext_h, tex_w if ext_w == tex_w else ext_w), 128, dtype=np.uint8),
                    an_b,
                ]
            )
            an_tex = cfg._append_png_texture(
                doc, bin_buf, Image.fromarray(an_u8, mode="RGB"), f"{mat_name}_micro2027_aniso", sampler_idx
            )
            exts["KHR_materials_anisotropy"] = {
                "anisotropyStrength": 0.56,
                "anisotropyRotation": 0.0,
                "anisotropyTexture": {"index": an_tex},
            }
            _ensure_used(doc, "KHR_materials_anisotropy")
            eff_aniso_map = 0.56 * (an_b.astype(np.float64) / 255.0)
        else:
            eff_aniso_map = np.zeros((ext_h, ext_w), dtype=np.float64)

        # Per-domain audit of base map preservation and effective extension values across active AND inactive/protected domains
        eff_spec_f = float((exts.get("KHR_materials_specular") or {}).get("specularFactor", 1.0))
        eff_spec_map = eff_spec_f * (spec_a.astype(np.float64) / 255.0) if "KHR_materials_specular" in exts else np.full((ext_h, ext_w), eff_spec_f, dtype=np.float64)
        per_domain_audit: dict[str, dict[str, Any]] = {}
        valid_full = uv_valid & dom_valid
        for d_id_raw in np.unique(dom_uv[valid_full]):
            d_id = int(d_id_raw)
            d_name = s3m.MATERIAL_DOMAINS_13[d_id]
            m_full = valid_full & (dom_uv == d_id)
            m_ext = val_ext & (dom_ext == d_id)
            bc_d = int(np.max(np.abs(final_rgb_u8[m_full].astype(np.int64) - rgb_u8[m_full].astype(np.int64)))) if np.any(m_full) else 0
            orm_d = int(np.max(np.abs(final_orm_u8[m_full].astype(np.int64) - orm_u8[m_full].astype(np.int64)))) if np.any(m_full) else 0
            nrm_d = int(np.max(np.abs(nrm_u8[m_full].astype(np.int64) - orig_nrm_u8[m_full].astype(np.int64)))) if np.any(m_full) else 0
            per_domain_audit[d_name] = {
                "texel_count": int(np.sum(m_full)),
                "base_color_max_u8_delta": bc_d,
                "orm_max_u8_delta": orm_d,
                "normal_max_u8_delta": nrm_d,
                "effective_sheen_linear_mean": round(float(np.mean(dec_sheen_lin[m_ext])), 6) if np.any(m_ext) else 0.0,
                "effective_specular_mean": round(float(np.mean(eff_spec_map[m_ext])), 6) if np.any(m_ext) else eff_spec_f,
                "effective_iridescence_mean": round(float(np.mean(eff_irid_map[m_ext])), 6) if np.any(m_ext) else 0.0,
                "effective_anisotropy_mean": round(float(np.mean(eff_aniso_map[m_ext])), 6) if np.any(m_ext) else 0.0,
            }

        mat["extensions"] = exts
        dom_counts = {
            s3m.MATERIAL_DOMAINS_13[int(d_id)]: int(cnt)
            for d_id, cnt in zip(*np.unique(cat_doms, return_counts=True), strict=True)
        }
        mat_reports.append(
            {
                "material_index": mat_idx,
                "material_name": mat_name,
                "uv_mapped": True,
                "resolution": [int(tex_w), int(tex_h)],
                "px_per_mm_p50": round(med_d, 4),
                "rnm_unit_norm_rate": round(unit_norm_rate, 6),
                "domain_triangle_counts": dom_counts,
                "sheen": sheen_stats,
                "iridescence": irid_stats,
                "per_domain_effective_extensions": per_domain_audit,
            }
        )

    # Cryptographic SHA-256 check across all geometry, skinning, morph, and cloth-pin/wind accessors
    mismatches: list[str] = []
    for key, (acc_i, expected_sha) in pre_hashes.items():
        if _acc_sha256(acc_i) != expected_sha:
            mismatches.append(key)
    if mismatches:
        _andon(f"microsurface_presets modified protected geometry/morph/cloth accessors: {mismatches[:5]}")

    asset_extras = doc.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "microsurface_presets" not in stages:
        stages.append("microsurface_presets")
    asset_extras["facet_stages"] = stages

    compaction: dict[str, Any] | None = None
    if not dry_run:
        if out_glb is None:
            _andon("--out is required unless --dry-run is set")
        doc, bin_compact, compaction = gc.compact_glb_bin(doc, bytes(bin_buf))
        gc.write_glb_raw(Path(out_glb), doc, bin_compact)

    return {
        "tool": "microsurface_presets",
        "input": str(in_p),
        "output": None if dry_run or out_glb is None else str(out_glb),
        "dry_run": bool(dry_run),
        "clamp_nyquist": bool(clamp_nyquist),
        "weathering_strength": round(float(weathering_strength), 4),
        "materials_upgraded": len(mat_reports),
        "materials": mat_reports,
        "extensions_used": list(doc.get("extensionsUsed") or []),
        "extensions_required": list(doc.get("extensionsRequired") or []),
        "protected_accessors_checked": len(pre_hashes),
        "protected_accessor_sha256_mismatches": len(mismatches),
        "bin_compaction": compaction,
    }


def _ensure_used(doc: dict[str, Any], ext_name: str) -> None:
    cfg._ensure_extension_used(doc, ext_name)


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Apply domain-masked metric micro-surface presets, curvature weathering, and glTF 2.0 extensions."
    )
    ap.add_argument("--glb", required=True, type=Path, help="Input segmented GLB path.")
    ap.add_argument("--out", default=None, type=Path, help="Output upgraded GLB path.")
    ap.add_argument("--weathering-strength", default=0.65, type=float, help="Curvature/AO/world-Y wear gain in [0, 1].")
    ap.add_argument("--no-nyquist-clamp", action="store_true", help="Disable UV-Jacobian Nyquist clamp (ablation).")
    ap.add_argument("--dry-run", action="store_true", help="Analyze without writing output GLB.")
    ap.add_argument("--json-out", default=None, type=Path, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    rep = apply_glb_microsurface_presets(
        args.glb,
        args.out,
        weathering_strength=args.weathering_strength,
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
