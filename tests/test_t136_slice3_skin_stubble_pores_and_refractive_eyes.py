"""T136 - Slice 3 (E77): 4-way follicular-stubble facial ablation, multi-extension translucent skin, UV-Jacobian Nyquist pores, and closed two-layer refractive eyes."""

from __future__ import annotations

import ast
import hashlib
import io
import json
import math
from pathlib import Path
import py_compile
import re
import subprocess
import sys

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import biophysical_skin_eyes as bse  # noqa: E402
import charter_preflight as cp  # noqa: E402
import face_muscle_rig as fmr  # noqa: E402
import glb_compact as gc  # noqa: E402
import intrinsic_svbrdf_fuse as isf  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402

BANNED_JUDGMENT_RE = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)


def _make_closed_box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Create a watertight closed orientable 2-manifold box (8 welded positions, 24 split-normal/UV verts, 12 tris)."""
    quads = [
        # +Z front
        ([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], [0.0, 0.0, 1.0]),
        # -Z back
        ([[x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0]], [0.0, 0.0, -1.0]),
        # +X right
        ([[x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1]], [1.0, 0.0, 0.0]),
        # -X left
        ([[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]], [-1.0, 0.0, 0.0]),
        # +Y top
        ([[x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0]], [0.0, 1.0, 0.0]),
        # -Y bottom
        ([[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], [0.0, -1.0, 0.0]),
    ]
    pos_l, nrm_l, uv_l, tri_l = [], [], [], []
    for qi, (pts, nvec) in enumerate(quads):
        base = len(pos_l)
        pos_l.extend(pts)
        nrm_l.extend([nvec] * 4)
        u0 = (qi % 3) * 0.30 + 0.05
        v0 = (qi // 3) * 0.45 + 0.05
        uv_l.extend([[u0, v0], [u0 + 0.25, v0], [u0 + 0.25, v0 + 0.38], [u0, v0 + 0.38]])
        tri_l.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])
    return (
        np.asarray(pos_l, dtype=np.float32),
        np.asarray(nrm_l, dtype=np.float32),
        np.asarray(uv_l, dtype=np.float32),
        np.asarray(tri_l, dtype=np.uint32),
    )


def _append_png_img(doc: dict, bin_b: bytearray, arr_u8: np.ndarray, name: str) -> int:
    buf = io.BytesIO()
    mode = "RGBA" if (arr_u8.ndim == 3 and arr_u8.shape[2] == 4) else "RGB"
    Image.fromarray(arr_u8, mode=mode).save(buf, format="PNG")
    payload = buf.getvalue()
    pad = (4 - (len(bin_b) % 4)) % 4
    if pad:
        bin_b.extend(b"\x00" * pad)
    off = len(bin_b)
    bin_b.extend(payload)
    bvs = doc.setdefault("bufferViews", [])
    bv_i = len(bvs)
    bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(payload)})
    imgs = doc.setdefault("images", [])
    im_i = len(imgs)
    imgs.append({"bufferView": bv_i, "mimeType": "image/png", "name": name})
    doc.setdefault("buffers", [{"byteLength": 0}])[0]["byteLength"] = len(bin_b)
    texs = doc.setdefault("textures", [])
    tx_i = len(texs)
    texs.append({"source": im_i})
    return tx_i


def test_t136_hygiene_ascii_no_bare_asserts_no_banned_words() -> None:
    targets = [
        TOOLS / "biophysical_skin_eyes.py",
        TOOLS / "intrinsic_svbrdf_fuse.py",
    ]
    for py_p in targets:
        raw = py_p.read_bytes()
        assert all(b < 128 for b in raw), f"non-ASCII byte in {py_p.name}"
        text = raw.decode("ascii")
        hits = BANNED_JUDGMENT_RE.findall(text)
        assert not hits, f"banned judgment word(s) {hits} in {py_p.name}"
        tree = ast.parse(text, filename=str(py_p))
        bare_asserts = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Assert)]
        assert not bare_asserts, f"bare assert statement(s) in {py_p.name} at lines {bare_asserts}"
        py_compile.compile(str(py_p), doraise=True)

    for doc_p in sorted((REPO / "docs" / "experiments").glob("E77*.md")):
        raw_d = doc_p.read_bytes()
        assert all(b < 128 for b in raw_d), f"non-ASCII byte in {doc_p.name}"
        hits_d = BANNED_JUDGMENT_RE.findall(raw_d.decode("ascii"))
        assert not hits_d, f"banned judgment word(s) {hits_d} in {doc_p.name}"


def test_t136_p1_four_way_follicular_stubble_vs_cast_shadow_ablation() -> None:
    """P1: 4-way benchmark testing flat-lit dark follicular stubble vs matched-luma cast shadow x AO."""
    h, w = 512, 512
    yy, xx = np.indices((h, w))

    # Base linear skin reflectance: warm fair-olive dermis (Y_lin ~ 0.24)
    base_skin_lin = np.empty((h, w, 3), dtype=np.float64)
    base_skin_lin[..., 0] = 0.340
    base_skin_lin[..., 1] = 0.215
    base_skin_lin[..., 2] = 0.148

    # Zone A (lower half y in [296, 476], x in [56, 456]): flat-lit (AO = 0.98) 5-o'clock beard stubble
    # Combines broad mandibular follicle melanin shade + realistic 1-4 px dark follicular hairs/pores
    zone_a = (yy >= 296) & (yy < 476) & (xx >= 56) & (xx < 456)
    cy_a, cx_a = 386.0, 256.0
    env_a = np.exp(-(((yy - cy_a) / 68.0) ** 2 + ((xx - cx_a) / 155.0) ** 2))
    rng = np.random.default_rng(202703)
    stipple_raw = rng.uniform(0.0, 1.0, size=(h, w))
    # Individual 1-3 px dark stubble hairs & follicle ostia
    hairs = ((stipple_raw > 0.72).astype(np.float64) * 0.52 + (stipple_raw > 0.88).astype(np.float64) * 0.28)
    hairs_sm = isf.uniform_filter(hairs, size=2, mode="nearest")
    stubble_mult = 1.0 - env_a * (0.28 + 0.48 * hairs_sm)

    gt_unlit_lin = base_skin_lin.copy()
    gt_unlit_lin[zone_a] = base_skin_lin[zone_a] * stubble_mult[zone_a, None]

    # Zone B (upper half y in [36, 216], x in [56, 456]): smooth cast shadow of matched mean darkening (~ -0.10 Y_lin)
    # where ground-truth unlit reflectance is flat bare skin (gt_unlit_lin == base_skin_lin)!
    zone_b = (yy >= 36) & (yy < 216) & (xx >= 56) & (xx < 456)
    cy_b, cx_b = 126.0, 256.0
    shadow_prof = np.exp(-(((yy - cy_b) / 64.0) ** 2 + ((xx - cx_b) / 150.0) ** 2))
    illum = np.ones((h, w), dtype=np.float64)
    illum -= 0.54 * shadow_prof * (yy < 248)

    ao_map = np.full((h, w), 0.98, dtype=np.float64)
    ao_map -= 0.50 * shadow_prof * (yy < 248)
    ao_map = np.clip(ao_map, 0.25, 1.0)

    lit_lin = np.clip(gt_unlit_lin * illum[..., None], 0.0, 1.0)
    # Add an achromatic specular oil glare hotspot on forehead (y ~ 72, x ~ 256)
    glare_spot = ((yy - 72) ** 2 + (xx - 256) ** 2) <= (14 ** 2)
    lit_lin[glare_spot] = [0.93, 0.92, 0.91]

    lit_u8 = np.clip(np.round(isf.linear_to_srgb(lit_lin) * 255.0), 0, 255).astype(np.uint8)
    foll_mask = np.clip(env_a * 1.25, 0.0, 1.0) * (yy >= 270)

    # Evaluate the 4 pre-registered facial ablation arms
    f0_u8, _, _, st_f0 = isf.delight_conductor_aware(
        lit_u8, ao_01=None, facial_follicle_guard=False, preset="auto_2027"
    )
    f1_u8, _, _, st_f1 = isf.delight_conductor_aware(
        lit_u8, ao_01=ao_map, facial_follicle_guard=False, preset="auto_2027"
    )
    f2_u8, _, _, st_f2 = isf.delight_conductor_aware(
        lit_u8, ao_01=ao_map, facial_follicle_guard=False, preset="gentle_2027"
    )
    f3_u8, _, _, st_f3 = isf.delight_conductor_aware(
        lit_u8, ao_01=ao_map, follicle_zone_01=foll_mask, facial_follicle_guard=True, preset="auto_2027"
    )

    y_gt = isf.compute_linear_luma(gt_unlit_lin)
    y_lit = isf.compute_linear_luma(lit_lin)
    gt_stubble_std = float(np.std(y_gt[zone_a]))
    in_shadow_rmse = float(np.sqrt(np.mean((y_lit[zone_b & (~glare_spot)] - y_gt[zone_b & (~glare_spot)]) ** 2)))

    def _grade(arm_u8: np.ndarray) -> tuple[float, float, int, float]:
        lin = isf.srgb_to_linear(arm_u8.astype(np.float64) / 255.0)
        y = isf.compute_linear_luma(lin)
        s = isf.compute_hsv_saturation(lin)
        ret_a = float(np.std(y[zone_a])) / max(gt_stubble_std, 1e-8)
        err_a = float(np.sqrt(np.mean((y[zone_a] - y_gt[zone_a]) ** 2))) / max(gt_stubble_std, 1e-8)
        zb_clean = zone_b & (~glare_spot)
        sh_rmse = float(np.sqrt(np.mean((y[zb_clean] - y_gt[zb_clean]) ** 2)))
        sh_red = 1.0 - (sh_rmse / max(in_shadow_rmse, 1e-8))
        err_b = sh_rmse / max(in_shadow_rmse, 1e-8)
        hotspots = int(np.count_nonzero((y > 0.85) & (s < 0.12)))
        return ret_a, sh_red, hotspots, 0.5 * (err_a + err_b)

    ret_f0, red_f0, hs_f0, pareto_f0 = _grade(f0_u8)
    ret_f1, red_f1, hs_f1, pareto_f1 = _grade(f1_u8)
    ret_f2, red_f2, hs_f2, pareto_f2 = _grade(f2_u8)
    ret_f3, red_f3, hs_f3, pareto_f3 = _grade(f3_u8)

    # Pre-registered P1 checks:
    # 1. F0 (E76 auto_2027 without AO) over-flattens flat-lit dark follicular stubble (< 55% contrast retained)
    assert ret_f0 < 0.55, f"expected F0 stubble retention < 0.55, got {ret_f0:.4f}"
    # 2. F1 (adding 3D AO prior alone) improves over F0 via uncertainty variance, yet remains below F3
    assert ret_f1 > ret_f0, f"expected AO prior F1 ({ret_f1:.4f}) > F0 ({ret_f0:.4f})"
    assert ret_f3 > ret_f1, f"expected F3 ({ret_f3:.4f}) > AO-only F1 ({ret_f1:.4f})"
    # 3. F3 retains >= 75% of flat-lit follicular stubble contrast while cutting cast shadow RMSE >= 35% and 0 glare
    assert ret_f3 >= 0.75, f"F3 follicular contrast retention {ret_f3:.4f} < 0.75"
    assert red_f3 >= 0.35, f"F3 cast-shadow RMSE reduction {red_f3:.4f} < 0.35"
    assert hs_f3 == 0, f"F3 left {hs_f3} dielectric glare hotspot texels"
    # 4. F3 beats F0, F1, and F2 (gentle_2027) on combined normalized Zone A + Zone B RMSE
    assert pareto_f3 < min(pareto_f0, pareto_f1, pareto_f2), (
        f"F3 combined RMSE {pareto_f3:.4f} did not beat F0={pareto_f0:.4f}, F1={pareto_f1:.4f}, F2={pareto_f2:.4f}"
    )
    assert st_f3["facial_follicle_guard"] is True


def test_t136_p2_closed_manifold_volume_gate_and_thin_tissue_transmittance(tmp_path: Path) -> None:
    """P2: Open skin omits KHR_materials_volume (open_primitive_boundary); closed skin attaches it and separates thin ear vs thick skull."""
    tex_bc = np.full((128, 128, 3), [172, 126, 104], dtype=np.uint8)

    # Case A: Open facial quad patch (open_boundary_edges == 4 -> closed_2_manifold == False)
    open_glb = tmp_path / "open_face_patch.glb"
    doc_o: dict = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "HeadSkin", "mesh": 0}],
        "meshes": [],
        "materials": [
            {
                "name": "M_Face",
                "alphaMode": "OPAQUE",
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.55},
            }
        ],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_o = bytearray()
    _append_png_img(doc_o, bin_o, tex_bc, "face_bc")
    p_quad = np.array([[-0.06, 1.60, 0.08], [0.06, 1.60, 0.08], [0.06, 1.75, 0.08], [-0.06, 1.75, 0.08]], dtype=np.float32)
    n_quad = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    u_quad = np.array([[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], dtype=np.float32)
    f_quad = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    doc_o["meshes"].append(
        {
            "name": "HeadSkin",
            "primitives": [
                {
                    "attributes": {
                        "POSITION": mkt.append_accessor_array(doc_o, bin_o, p_quad, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
                        "NORMAL": mkt.append_accessor_array(doc_o, bin_o, n_quad, "VEC3", mkt.COMP_FLOAT, target=34962),
                        "TEXCOORD_0": mkt.append_accessor_array(doc_o, bin_o, u_quad, "VEC2", mkt.COMP_FLOAT, target=34962),
                    },
                    "indices": mkt.append_accessor_array(doc_o, bin_o, f_quad, "SCALAR", mkt.COMP_UINT, target=34963),
                    "material": 0,
                    "mode": 4,
                }
            ],
        }
    )
    gc.write_glb_raw(open_glb, doc_o, bytes(bin_o))

    open_out = tmp_path / "open_face_out.glb"
    rep_open = bse.upgrade_glb_biophysical_skin_and_eyes(open_glb, open_out, upgrade_eyes=False)
    sm_open = rep_open["skin_materials"][0]
    assert sm_open["closed_2_manifold"] is False
    assert sm_open["volume_attached"] is False
    assert sm_open["volume_omitted_reason"] == "open_primitive_boundary"

    doc_oo, bin_oo = cp.read_glb(open_out)
    exts_used = set(doc_oo.get("extensionsUsed") or [])
    exts_req = set(doc_oo.get("extensionsRequired") or [])
    mat_o_exts = (doc_oo["materials"][0].get("extensions") or {})
    for req_e in ("KHR_materials_ior", "KHR_materials_specular", "KHR_materials_clearcoat", "KHR_materials_diffuse_transmission"):
        assert req_e in exts_used
        assert req_e in mat_o_exts
        assert req_e not in exts_req
    assert "KHR_materials_volume" not in mat_o_exts
    assert "KHR_materials_subsurface" not in mat_o_exts
    assert "KHR_materials_transmission" not in mat_o_exts
    assert mat_o_exts["KHR_materials_ior"]["ior"] == 1.40
    assert doc_oo["materials"][0]["extras"]["facet_sss"]["requires_engine_hook"] is True
    # Gate S3 structural check passes cleanly
    cp._check_slice1_2027_structural_gates(doc_oo, bin_oo, require_tangents=True, forbid_orphaned_bufferviews=True)

    # Case B: Closed 2-manifold skin solid combining a thick 70 mm cranium box + a thin 4 mm ear pinna box
    closed_glb = tmp_path / "closed_head_ear.glb"
    p_skull, n_skull, u_skull, f_skull = _make_closed_box(-0.06, 0.06, 1.55, 1.75, -0.035, 0.035)  # 70 mm Z thickness
    p_ear, n_ear, u_ear, f_ear = _make_closed_box(0.065, 0.085, 1.62, 1.69, -0.002, 0.002)  # 4 mm Z thickness!
    p_comb = np.vstack([p_skull, p_ear])
    n_comb = np.vstack([n_skull, n_ear])
    u_comb = np.vstack([u_skull * 0.5, u_ear * 0.5 + np.array([[0.5, 0.0]], dtype=np.float32)])
    f_comb = np.vstack([f_skull, f_ear + len(p_skull)]).astype(np.uint32)

    doc_c: dict = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "ClosedSkin", "mesh": 0}],
        "meshes": [],
        "materials": [
            {
                "name": "M_FaceSkinClosed",
                "alphaMode": "OPAQUE",
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.52},
            }
        ],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_c = bytearray()
    _append_png_img(doc_c, bin_c, tex_bc, "closed_skin_bc")
    doc_c["meshes"].append(
        {
            "name": "ClosedSkin",
            "primitives": [
                {
                    "attributes": {
                        "POSITION": mkt.append_accessor_array(doc_c, bin_c, p_comb, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
                        "NORMAL": mkt.append_accessor_array(doc_c, bin_c, n_comb, "VEC3", mkt.COMP_FLOAT, target=34962),
                        "TEXCOORD_0": mkt.append_accessor_array(doc_c, bin_c, u_comb, "VEC2", mkt.COMP_FLOAT, target=34962),
                    },
                    "indices": mkt.append_accessor_array(doc_c, bin_c, f_comb.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963),
                    "material": 0,
                    "mode": 4,
                }
            ],
        }
    )
    gc.write_glb_raw(closed_glb, doc_c, bytes(bin_c))

    closed_out = tmp_path / "closed_head_ear_out.glb"
    rep_closed = bse.upgrade_glb_biophysical_skin_and_eyes(closed_glb, closed_out, upgrade_eyes=False)
    sm_closed = rep_closed["skin_materials"][0]
    assert sm_closed["closed_2_manifold"] is True
    assert sm_closed["volume_attached"] is True
    assert sm_closed["volume_omitted_reason"] is None
    assert sm_closed["thin_to_thick_ratio"] >= 2.5, f"thin/thick ratio {sm_closed['thin_to_thick_ratio']} < 2.5"

    doc_co, bin_co = cp.read_glb(closed_out)
    assert "KHR_materials_volume" in (doc_co["materials"][0].get("extensions") or {})
    cp._check_slice1_2027_structural_gates(doc_co, bin_co, require_tangents=True, forbid_orphaned_bufferviews=True)


def test_t136_p3_uv_jacobian_nyquist_clamping_4x_fft_and_opengl_rnm_normals() -> None:
    """P3: 4x supersampled 2D FFT confirms <= 3.0% above-Nyquist energy when clamped vs > 25% unclamped; OpenGL +Y & RNM unit norms."""
    n_1x = 128
    super_k = 4
    n_4x = n_1x * super_k

    def _out_of_band_fft_fraction(d_tex_px_mm: float, zone_key: str, clamp: bool) -> float:
        # 4x supersampled metric grid: 1 super-pixel = 1 / (4 * d_tex) mm -> FFT covers [0, 2 * d_tex] cycles/mm
        yy, xx = np.indices((n_4x, n_4x))
        step_mm = 1.0 / (float(super_k) * float(d_tex_px_mm))
        x_mm = xx.astype(np.float64) * step_mm
        y_mm = yy.astype(np.float64) * step_mm
        d_arr = np.full((n_4x, n_4x), float(d_tex_px_mm), dtype=np.float64)
        zw = {
            "nose_cheek_pores": np.zeros((n_4x, n_4x), dtype=np.float64),
            "forehead_furrows": np.zeros((n_4x, n_4x), dtype=np.float64),
            "periorbital_langer": np.zeros((n_4x, n_4x), dtype=np.float64),
            "lip_sulci": np.zeros((n_4x, n_4x), dtype=np.float64),
            "hand_knuckles": np.zeros((n_4x, n_4x), dtype=np.float64),
        }
        zw[zone_key][:] = 1.0
        h_mm, _ = bse.evaluate_skin_micro_height_mm(x_mm, y_mm, d_arr, zw, clamp_nyquist=clamp)
        sig = h_mm - float(np.mean(h_mm))
        tot_var = float(np.sum(sig * sig))
        if tot_var <= 1e-18:
            return 0.0
        # Apply Hann window to prevent periodic box-edge spectral leakage
        win_1d = np.hanning(n_4x)
        win_2d = win_1d[:, None] * win_1d[None, :]
        spec = np.fft.fft2(sig * win_2d)
        power = np.abs(spec) ** 2
        fx = np.fft.fftfreq(n_4x, d=step_mm)[None, :]
        fy = np.fft.fftfreq(n_4x, d=step_mm)[:, None]
        f_rad = np.hypot(fx, fy)
        f_nyq = 0.5 * float(d_tex_px_mm)
        non_dc = f_rad > 1e-6
        oob = f_rad > f_nyq
        return float(np.sum(power[oob])) / max(float(np.sum(power[non_dc])), 1e-18)

    # 1. Coarse 1.0 px/mm hand chart (textbook 0.32 mm & 0.75 mm knuckle waves exceed 0.5 cycles/mm Nyquist)
    oob_hand_unclamped = _out_of_band_fft_fraction(1.0, "hand_knuckles", clamp=False)
    oob_hand_clamped = _out_of_band_fft_fraction(1.0, "hand_knuckles", clamp=True)
    assert oob_hand_unclamped > 0.25, f"expected unclamped 1.0 px/mm hand out-of-band power > 0.25, got {oob_hand_unclamped:.4f}"
    assert oob_hand_clamped <= 0.03, f"expected clamped 1.0 px/mm hand out-of-band power <= 0.03, got {oob_hand_clamped:.4f}"

    # 2. 5.0 px/mm periorbital eyelid chart (textbook 0.16 mm crease exceeds 2.5 cycles/mm Nyquist)
    oob_lid_unclamped = _out_of_band_fft_fraction(5.0, "periorbital_langer", clamp=False)
    oob_lid_clamped = _out_of_band_fft_fraction(5.0, "periorbital_langer", clamp=True)
    assert oob_lid_unclamped > 0.25, f"expected unclamped 5.0 px/mm eyelid out-of-band power > 0.25, got {oob_lid_unclamped:.4f}"
    assert oob_lid_clamped <= 0.03, f"expected clamped 5.0 px/mm eyelid out-of-band power <= 0.03, got {oob_lid_clamped:.4f}"

    # 3. 9.0 px/mm facial nose/cheek Worley pore chart
    oob_face_clamped = _out_of_band_fft_fraction(9.0, "nose_cheek_pores", clamp=True)
    assert oob_face_clamped <= 0.03, f"expected clamped 9.0 px/mm pore out-of-band power <= 0.03, got {oob_face_clamped:.4f}"

    # 4. Exact zero injection when feature period <= 2.05 / d_tex
    assert float(np.max(bse.nyquist_band_gain(0.16, np.array([5.0, 10.31])))) == 0.0
    assert float(np.max(bse.nyquist_band_gain(0.32, np.array([1.0, 5.50])))) == 0.0

    # 5. OpenGL +Y crater rim sign & RNM unit-length composition
    cy, cx = 32, 32
    gy, gx = np.indices((64, 64))
    crater_h = -0.04 * np.exp(-(((gx - cx) ** 2 + (gy - cy) ** 2) / (2.0 * 4.0 ** 2)))
    nrm_crater = bse.height_mm_to_opengl_normal(crater_h, np.full((64, 64), 8.0), slope_scale=2.0)
    nrm_u8 = bse.encode_normal_u8(nrm_crater)
    # Lower rim (iy > cy) tilts upward toward row 0 (+Y_OpenGL -> G > 128); upper rim (iy < cy) tilts downward (G < 128)
    assert int(nrm_u8[cy + 4, cx, 1]) > 132, f"lower crater rim G={nrm_u8[cy + 4, cx, 1]} failed OpenGL +Y (> 128)"
    assert int(nrm_u8[cy - 4, cx, 1]) < 124, f"upper crater rim G={nrm_u8[cy - 4, cx, 1]} failed OpenGL +Y (< 128)"
    assert int(nrm_u8[cy, cx - 4, 0]) > 132, f"left crater rim R={nrm_u8[cy, cx - 4, 0]} failed OpenGL +X (> 128)"
    assert int(nrm_u8[cy, cx + 4, 0]) < 124, f"right crater rim R={nrm_u8[cy, cx + 4, 0]} failed OpenGL +X (< 128)"

    macro = bse.decode_normal_u8(np.full((64, 64, 3), [142, 118, 245], dtype=np.uint8))
    composed = bse.compose_rnm_normals(macro, nrm_crater)
    norms = np.linalg.norm(composed, axis=-1)
    assert float(np.mean((norms >= 0.99) & (norms <= 1.01))) >= 0.999


def test_t136_p4_closed_two_layer_refractive_eyes_blink_f6_and_sha256_survival(tmp_path: Path) -> None:
    """P4: Closed 2-manifold cornea (IOR=1.376), catchlight scrubbing, Clause F6 blink clearance, SHA-256 survival, and -O refusals."""
    # Synthesize a procedural eye albedo with a bright painted catchlight blob (RGB = 252, 253, 255) inside the pupil/iris
    eye_png = fmr._generate_procedural_eye_png_bytes(size=256)
    eye_u8 = np.asarray(Image.open(io.BytesIO(eye_png)).convert("RGB"), dtype=np.uint8)
    scrubbed_u8, c_pre = bse.scrub_ocular_painted_catchlights(eye_u8)
    assert c_pre["painted_catchlight_texels_before"] > 0
    assert c_pre["painted_catchlight_texels_after"] == 0

    # Build a skinned head + body + 2 eyeballs + M_LacrimalFluid GLB exercising semantic_binding_v1, Clause F6 & SHA-256 survival
    doc: dict = {
        "asset": {
            "version": "2.0",
            "extras": {
                "semantic_binding_v1": {
                    "coordinates": {"front_axis": "+Z"},
                    "points": {
                        "eye_center_l": {"presence_state": "present", "position_m": [0.031, 1.73, 0.068]},
                        "eye_center_r": {"presence_state": "present", "position_m": [-0.031, 1.73, 0.068]},
                        "mp478_001": {"presence_state": "present", "position_m": [0.0, 1.70, 0.082]},
                        "mp478_002": {"presence_state": "present", "position_m": [0.0, 1.69, 0.076]},
                        "mp478_168": {"presence_state": "present", "position_m": [0.0, 1.74, 0.074]},
                        "mp478_013": {"presence_state": "present", "position_m": [0.0, 1.668, 0.074]},
                        "mp478_014": {"presence_state": "present", "position_m": [0.0, 1.662, 0.074]},
                    },
                    "curves": {
                        "brow_arch_l": {"point_ids": ["eye_center_l", "mp478_168"]},
                        "brow_arch_r": {"point_ids": ["eye_center_r", "mp478_168"]},
                    },
                }
            },
        },
        "scene": 0,
        "scenes": [{"nodes": [0, 5, 6, 7, 8, 9]}],
        "nodes": [
            {"name": "hips", "children": [1], "translation": [0.0, 0.90, 0.0]},
            {"name": "head", "children": [2, 3, 4], "translation": [0.0, 0.72, 0.0]},
            {"name": "jaw", "translation": [0.0, 0.05, 0.04]},
            {"name": "socket_eye_l", "translation": [0.031, 0.11, 0.055]},
            {"name": "socket_eye_r", "translation": [-0.031, 0.11, 0.055]},
            {"name": "HeadSkin", "mesh": 0, "skin": 0},
            {"name": "HeroBody", "mesh": 1, "skin": 0},
            {"name": "M_LacrimalFluid", "mesh": 2, "skin": 0},
            {"name": "eye_l", "mesh": 3, "skin": 0},
            {"name": "eye_r", "mesh": 4, "skin": 0},
        ],
        "skins": [{"joints": [0, 1, 2, 3, 4]}],
        "meshes": [],
        "materials": [],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_b = bytearray()

    worlds, _ = fmr.compute_node_world_matrices(doc)
    ibms = np.stack([np.linalg.inv(worlds[j]).T.reshape(16) for j in (0, 1, 2, 3, 4)], axis=0).astype(np.float32)
    doc["skins"][0]["inverseBindMatrices"] = mkt.append_accessor_array(doc, bin_b, ibms, "MAT4", mkt.COMP_FLOAT)

    skin_tx = _append_png_img(doc, bin_b, np.full((128, 128, 3), [175, 132, 110], dtype=np.uint8), "face_bc")
    eye_tx = _append_png_img(doc, bin_b, eye_u8, "eye_bc")

    doc["materials"] = [
        {
            "name": "M_Face",
            "alphaMode": "OPAQUE",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": skin_tx}, "metallicFactor": 0.0, "roughnessFactor": 0.55},
        },
        {
            "name": "M_HeroBodyOutfit",
            "alphaMode": "OPAQUE",
            "pbrMetallicRoughness": {"baseColorFactor": [0.3, 0.1, 0.1, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.75},
        },
        {
            "name": "M_LacrimalFluid",
            "alphaMode": "BLEND",
            "pbrMetallicRoughness": {"baseColorFactor": [0.08, 0.05, 0.05, 0.14], "metallicFactor": 0.0, "roughnessFactor": 0.02},
            "extensions": {"KHR_materials_clearcoat": {"clearcoatFactor": 1.0, "clearcoatRoughnessFactor": 0.02}},
        },
        {
            "name": "M_ScleraLeft",
            "alphaMode": "OPAQUE",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": eye_tx}, "metallicFactor": 0.0, "roughnessFactor": 0.25},
            "extensions": {"KHR_materials_clearcoat": {"clearcoatFactor": 1.0, "clearcoatRoughnessFactor": 0.03}},
        },
        {
            "name": "M_ScleraRight",
            "alphaMode": "OPAQUE",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": eye_tx}, "metallicFactor": 0.0, "roughnessFactor": 0.25},
            "extensions": {"KHR_materials_clearcoat": {"clearcoatFactor": 1.0, "clearcoatRoughnessFactor": 0.03}},
        },
    ]

    # Mesh 0: HeadSkin front sheet with 6 charter morph targets; eyelids sweep cleanly at Z = 0.073 m (+6 mm clear of R=12mm eye @ Z=0.055)
    gx, gy = np.meshgrid(np.linspace(-0.075, 0.075, 16), np.linspace(1.58, 1.82, 16))
    hp = np.stack([gx.ravel(), gy.ravel(), np.full(gx.size, 0.0735)], axis=-1).astype(np.float32)
    hn = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (len(hp), 1))
    hu = np.stack([(gx.ravel() + 0.075) / 0.15, 1.0 - (gy.ravel() - 1.58) / 0.24], axis=-1).astype(np.float32)
    htris = []
    for r in range(15):
        for c in range(15):
            a = r * 16 + c
            htris.extend([[a, a + 1, a + 17], [a, a + 17, a + 16]])
    hf = np.asarray(htris, dtype=np.uint32)
    hj = np.ones((len(hp), 4), dtype=np.uint16)
    hj[:, 1:] = 0
    hw = np.zeros((len(hp), 4), dtype=np.float32)
    lower_jaw = hp[:, 1] < 1.66
    hj[lower_jaw, 0] = 2
    hj[hp[:, 1] <= 1.59, 0] = 0
    hw[:, 0] = 1.0

    # Construct 6 valid morph targets (blink_l, blink_r, jaw_open, smile, frown, brow_up)
    t_names = list(fmr.TIER1_NAMES)
    h_targets = []
    for tn in t_names:
        d = np.zeros_like(hp)
        if tn == "blink_l":
            sel = (np.hypot(hp[:, 0] - 0.031, hp[:, 1] - 1.73) <= 0.020) & (hp[:, 1] >= 1.73)
            d[sel, 1] = -0.008
        elif tn == "blink_r":
            sel = (np.hypot(hp[:, 0] + 0.031, hp[:, 1] - 1.73) <= 0.020) & (hp[:, 1] >= 1.73)
            d[sel, 1] = -0.008
        elif tn == "jaw_open":
            d[lower_jaw & (hp[:, 1] > 1.60), 1] = -0.010
        elif tn == "smile":
            sel = (np.abs(hp[:, 1] - 1.67) < 0.025) & (np.abs(hp[:, 0]) > 0.015)
            d[sel, 0] = np.sign(hp[sel, 0]) * 0.006
            d[sel, 1] = 0.005
        elif tn == "frown":
            sel = (np.abs(hp[:, 1] - 1.65) < 0.025) & (np.abs(hp[:, 0]) < 0.025)
            d[sel, 1] = 0.003
            d[sel, 2] = 0.002
        elif tn == "brow_up":
            sel = hp[:, 1] > 1.76
            d[sel, 1] = 0.006
        # Lock bottom neck row strictly to 0
        d[hp[:, 1] <= 1.59] = 0.0
        h_targets.append({"POSITION": mkt.append_accessor_array(doc, bin_b, d, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)})

    doc["meshes"].append(
        {
            "name": "HeadSkin",
            "extras": {"targetNames": t_names},
            "primitives": [
                {
                    "attributes": {
                        "POSITION": mkt.append_accessor_array(doc, bin_b, hp, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
                        "NORMAL": mkt.append_accessor_array(doc, bin_b, hn, "VEC3", mkt.COMP_FLOAT, target=34962),
                        "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, hu, "VEC2", mkt.COMP_FLOAT, target=34962),
                        "JOINTS_0": mkt.append_accessor_array(doc, bin_b, hj, "VEC4", mkt.COMP_USHORT, target=34962),
                        "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, hw, "VEC4", mkt.COMP_FLOAT, target=34962),
                    },
                    "indices": mkt.append_accessor_array(doc, bin_b, hf.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963),
                    "material": 0,
                    "mode": 4,
                    "targets": h_targets,
                }
            ],
        }
    )

    # Mesh 1: HeroBody carrying custom _CLOTH_PIN and _WIND_WEIGHT attributes
    bp, bn, bu, bf = _make_closed_box(-0.18, 0.18, 0.0, 1.58, -0.10, 0.10)
    bj = np.zeros((len(bp), 4), dtype=np.uint16)
    bw = np.zeros((len(bp), 4), dtype=np.float32)
    bw[:, 0] = 1.0
    cloth_pin = np.linspace(0.0, 1.0, len(bp), dtype=np.float32)
    wind_wt = (1.0 - cloth_pin).astype(np.float32)
    pin_sha_pre = hashlib.sha256(cloth_pin.tobytes()).hexdigest()
    wind_sha_pre = hashlib.sha256(wind_wt.tobytes()).hexdigest()
    doc["meshes"].append(
        {
            "name": "HeroBody",
            "primitives": [
                {
                    "attributes": {
                        "POSITION": mkt.append_accessor_array(doc, bin_b, bp, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
                        "NORMAL": mkt.append_accessor_array(doc, bin_b, bn, "VEC3", mkt.COMP_FLOAT, target=34962),
                        "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, bu, "VEC2", mkt.COMP_FLOAT, target=34962),
                        "JOINTS_0": mkt.append_accessor_array(doc, bin_b, bj, "VEC4", mkt.COMP_USHORT, target=34962),
                        "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, bw, "VEC4", mkt.COMP_FLOAT, target=34962),
                        "_CLOTH_PIN": mkt.append_accessor_array(doc, bin_b, cloth_pin, "SCALAR", mkt.COMP_FLOAT, target=34962),
                        "_WIND_WEIGHT": mkt.append_accessor_array(doc, bin_b, wind_wt, "SCALAR", mkt.COMP_FLOAT, target=34962),
                    },
                    "indices": mkt.append_accessor_array(doc, bin_b, bf.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963),
                    "material": 1,
                    "mode": 4,
                }
            ],
        }
    )

    # Mesh 2: M_LacrimalFluid ribbon with morph targets
    lp = np.array([[0.021, 1.722, 0.068], [0.041, 1.722, 0.068], [0.041, 1.724, 0.069], [0.021, 1.724, 0.069]], dtype=np.float32)
    ln = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    lj = np.zeros((4, 4), dtype=np.uint16)
    lw = np.zeros((4, 4), dtype=np.float32)
    lw[:, 0] = 1.0
    l_delta = np.array([[0.0, -0.001, 0.0]] * 4, dtype=np.float32)
    lac_sha_pre = hashlib.sha256(l_delta.tobytes()).hexdigest()
    doc["meshes"].append(
        {
            "name": "M_LacrimalFluid",
            "extras": {"targetNames": ["blink_l"]},
            "primitives": [
                {
                    "attributes": {
                        "POSITION": mkt.append_accessor_array(doc, bin_b, lp, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
                        "NORMAL": mkt.append_accessor_array(doc, bin_b, ln, "VEC3", mkt.COMP_FLOAT, target=34962),
                        "JOINTS_0": mkt.append_accessor_array(doc, bin_b, lj, "VEC4", mkt.COMP_USHORT, target=34962),
                        "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, lw, "VEC4", mkt.COMP_FLOAT, target=34962),
                    },
                    "indices": mkt.append_accessor_array(doc, bin_b, np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32), "SCALAR", mkt.COMP_UINT, target=34963),
                    "material": 2,
                    "mode": 4,
                    "targets": [{"POSITION": mkt.append_accessor_array(doc, bin_b, l_delta, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)}],
                }
            ],
        }
    )

    # Meshes 3 & 4: Closed 12.0 mm eyeballs (eye_l_mesh, eye_r_mesh) skinned 100% to socket_eye_l (3) and socket_eye_r (4)
    for m_name, c_eye, j_slot, mat_id in (
        ("eye_l_mesh", [0.031, 1.73, 0.055], 3, 3),
        ("eye_r_mesh", [-0.031, 1.73, 0.055], 4, 4),
    ):
        ev, en, euv, et = fmr._generate_uv_sphere(c_eye, 0.012, 1.0, n_rings=16, n_segs=24)
        ej = np.zeros((len(ev), 4), dtype=np.uint16)
        ej[:, 0] = j_slot
        ew = np.zeros((len(ev), 4), dtype=np.float32)
        ew[:, 0] = 1.0
        doc["meshes"].append(
            {
                "name": m_name,
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": mkt.append_accessor_array(doc, bin_b, ev, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
                            "NORMAL": mkt.append_accessor_array(doc, bin_b, en, "VEC3", mkt.COMP_FLOAT, target=34962),
                            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, euv, "VEC2", mkt.COMP_FLOAT, target=34962),
                            "JOINTS_0": mkt.append_accessor_array(doc, bin_b, ej, "VEC4", mkt.COMP_USHORT, target=34962),
                            "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, ew, "VEC4", mkt.COMP_FLOAT, target=34962),
                        },
                        "indices": mkt.append_accessor_array(doc, bin_b, et.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963),
                        "material": mat_id,
                        "mode": 4,
                    }
                ],
            }
        )

    in_glb = tmp_path / "hero_eye_fixture.glb"
    out_glb = tmp_path / "hero_eye_upgraded.glb"
    receipt_json = tmp_path / "receipt.json"
    gc.write_glb_raw(in_glb, doc, bytes(bin_b))

    # Execute via real CLI subprocess under python -O
    proc = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "biophysical_skin_eyes.py"),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--json-out",
            str(receipt_json),
        ],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, f"CLI failed (exit {proc.returncode}): {proc.stderr}"
    rep = json.loads(receipt_json.read_text(encoding="ascii"))
    assert rep["eyes_upgraded"] == 2
    assert rep["protected_accessor_sha256_mismatches"] == 0

    for erep in rep["eyes"]:
        assert erep["cornea_closed_2_manifold"] is True
        assert erep["cornea_open_boundary_edges"] == 0
        assert erep["cornea_nonmanifold_edges"] == 0
        assert erep["anterior_chamber_depth_mm"] >= 2.2
        assert erep["enclosed_inner_vertices_winding"] == erep["inner_vertex_total"]
        assert erep["winding_enclosed_fraction"] == 1.0
        assert erep["winding_number_min"] >= 0.99
        assert erep["enclosed_inner_vertices_aabb_inset5pct"] >= 32
        assert erep["painted_catchlight_texels_after"] == 0
        assert erep["cornea_rest_intersections"] == 0
        assert erep["cornea_blink_intersections"] == 0
        assert erep["cornea_central_blink_intersections"] == 0

    doc_u, bin_u = cp.read_glb(out_glb)
    # Discriminator leg: a point inside the 5%-inset AABB corner of the spherical cornea but outside
    # the cornea surface passes an AABB check yet scores winding ~ 0.0 under real closed-mesh containment.
    cornea_mesh = next(m for m in doc_u["meshes"] if "cornea" in str(m.get("name", "")).lower())
    c_prim = cornea_mesh["primitives"][0]
    c_pos = cp.read_accessor(doc_u, bin_u, c_prim["attributes"]["POSITION"]).astype(np.float64)
    c_tris = cp._prim_faces(doc_u, bin_u, c_prim, len(c_pos))
    c_lo, c_hi = c_pos.min(axis=0), c_pos.max(axis=0)
    pad5 = 0.05 * (c_hi - c_lo)
    corner_in_aabb_out_of_sphere = (c_lo + 0.06 * (c_hi - c_lo))[None, :]
    assert np.all((corner_in_aabb_out_of_sphere[0] > c_lo + pad5) & (corner_in_aabb_out_of_sphere[0] < c_hi - pad5))
    w_out = bse.measure_closed_mesh_winding_containment(corner_in_aabb_out_of_sphere, c_pos, c_tris)
    assert w_out["enclosed_count"] == 0 and abs(float(w_out["winding_numbers"][0])) < 0.02
    # Inner sclera materials lost clearcoat; outer cornea materials carry IOR 1.376 + transmission + volume
    for mi_in in (3, 4):
        assert "KHR_materials_clearcoat" not in (doc_u["materials"][mi_in].get("extensions") or {})
    cornea_mats = [m for m in doc_u["materials"] if str(m.get("name", "")).startswith("M_Cornea")]
    assert len(cornea_mats) == 2
    for cm in cornea_mats:
        cex = cm["extensions"]
        assert math.isclose(float(cex["KHR_materials_ior"]["ior"]), 1.376, rel_tol=1e-5)
        assert float(cex["KHR_materials_transmission"]["transmissionFactor"]) >= 0.90
        assert float(cex["KHR_materials_volume"]["thicknessFactor"]) >= 0.0018

    # Cryptographic SHA-256 verification of HeroBody _CLOTH_PIN/_WIND_WEIGHT and M_LacrimalFluid morph delta
    hb_at = doc_u["meshes"][1]["primitives"][0]["attributes"]
    assert hashlib.sha256(mkt.read_accessor_array(doc_u, bin_u, hb_at["_CLOTH_PIN"]).tobytes()).hexdigest() == pin_sha_pre
    assert hashlib.sha256(mkt.read_accessor_array(doc_u, bin_u, hb_at["_WIND_WEIGHT"]).tobytes()).hexdigest() == wind_sha_pre
    lac_tgt = doc_u["meshes"][2]["primitives"][0]["targets"][0]["POSITION"]
    assert hashlib.sha256(mkt.read_accessor_array(doc_u, bin_u, lac_tgt).tobytes()).hexdigest() == lac_sha_pre

    # Run Charter Preflight structural + glass_transmissive + face_rig Clause F1-F6 checks!
    cp._check_slice1_2027_structural_gates(doc_u, bin_u, require_tangents=False, forbid_orphaned_bufferviews=True)
    pbr_res = cp._check_pbr_and_materials(doc_u, bin_u, material_profile="opaque,glass_transmissive")
    assert pbr_res["glass_interior_verts"] >= 64
    face_res = cp._check_face_rig(doc_u, bin_u)
    assert face_res["ok"] is True
    assert face_res["clause_f6_self_intersection"]["eyelid_vs_eyeball_rest"] == 0
    assert face_res["clause_f6_self_intersection"]["eyelid_vs_eyeball_blink"] == 0

    # Verify ANDON exit 4 refusals remain active under python -O
    for bad_args in (
        ["--glb", str(tmp_path / "missing.glb"), "--out", str(tmp_path / "x.glb")],
        ["--glb", str(in_glb)],
        ["--glb", str(in_glb), "--out", str(tmp_path / "x.glb"), "--skin-materials", "NoSuchMaterial"],
    ):
        p_bad = subprocess.run(
            [sys.executable, "-O", str(TOOLS / "biophysical_skin_eyes.py"), *bad_args],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
            check=False,
        )
        assert p_bad.returncode == 4, f"expected exit 4 for {bad_args}, got {p_bad.returncode}"
        assert "ANDON:" in p_bad.stderr
