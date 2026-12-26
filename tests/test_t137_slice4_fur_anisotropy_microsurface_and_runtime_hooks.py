"""T137 - Slice 4 (E78): Connection-Laplacian anisotropic fur/cards, domain-masked metric micro-presets, and Godot 4.7 / UE 5.5 runtime hooks."""

from __future__ import annotations

import ast
import io
import json
import math
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
UNREAL_TOOLS = TOOLS / "unreal"
for _p in (TOOLS, UNREAL_TOOLS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import charter_preflight as cp  # noqa: E402
import compile_fur_groom as cfg  # noqa: E402
import facet_interchange_2027_pipeline as ue_pipe  # noqa: E402
import glb_compact as gc  # noqa: E402
import microsurface_presets as msp  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402
import segment_3d_materials as s3m  # noqa: E402

BANNED_JUDGMENT_RE = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)


def _make_uv_sphere(
    radius_m: float = 0.12,
    n_lat: int = 24,
    n_lon: int = 40,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build a parameterized UV sphere with analytical normals and UVs."""
    pos_l, nrm_l, uv_l = [], [], []
    for i in range(n_lat + 1):
        v = float(i) / float(n_lat)
        phi = math.pi * v  # 0 at +Y north pole -> pi at -Y south pole
        sp, cp_v = math.sin(phi), math.cos(phi)
        for j in range(n_lon + 1):
            u = float(j) / float(n_lon)
            theta = 2.0 * math.pi * u
            nx = sp * math.cos(theta)
            ny = cp_v
            nz = sp * math.sin(theta)
            nrm_l.append([nx, ny, nz])
            pos_l.append([radius_m * nx, radius_m * ny, radius_m * nz])
            uv_l.append([u, v])

    tri_l = []
    stride = n_lon + 1
    for i in range(n_lat):
        for j in range(n_lon):
            a = i * stride + j
            b = a + 1
            c = (i + 1) * stride + j
            d = c + 1
            if i > 0:
                tri_l.append([a, c, b])
            if i < n_lat - 1:
                tri_l.append([b, c, d])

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
    texs.append({"source": im_i, "name": name})
    return tx_i


def test_t137_hygiene_ascii_no_bare_asserts_no_banned_words() -> None:
    py_targets = [
        TOOLS / "compile_fur_groom.py",
        TOOLS / "microsurface_presets.py",
        UNREAL_TOOLS / "facet_interchange_2027_pipeline.py",
    ]
    for py_p in py_targets:
        raw = py_p.read_bytes()
        assert all(b < 128 for b in raw), f"non-ASCII byte in {py_p.name}"
        text = raw.decode("ascii")
        hits = BANNED_JUDGMENT_RE.findall(text)
        assert not hits, f"banned judgment word(s) {hits} in {py_p.name}"
        tree = ast.parse(text, filename=str(py_p))
        bare_asserts = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Assert)]
        assert not bare_asserts, f"bare assert statement(s) in {py_p.name} at lines {bare_asserts}"
        py_compile.compile(str(py_p), doraise=True)

    gd_p = TOOLS / "godot" / "facet_gltf_pbr_2027_extension.gd"
    raw_gd = gd_p.read_bytes()
    assert all(b < 128 for b in raw_gd), f"non-ASCII byte in {gd_p.name}"
    hits_gd = BANNED_JUDGMENT_RE.findall(raw_gd.decode("ascii"))
    assert not hits_gd, f"banned judgment word(s) {hits_gd} in {gd_p.name}"

    for doc_p in sorted((REPO / "docs" / "experiments").glob("E78*.md")):
        raw_d = doc_p.read_bytes()
        assert all(b < 128 for b in raw_d), f"non-ASCII byte in {doc_p.name}"
        hits_d = BANNED_JUDGMENT_RE.findall(raw_d.decode("ascii"))
        assert not hits_d, f"banned judgment word(s) {hits_d} in {doc_p.name}"


def test_t137_p1_connection_laplacian_parallel_transport_vs_naive_and_90deg_encoding() -> None:
    """P1.1: Parallel transport retains >= 0.98 tangent norm on curved surfaces and rotates anisotropy 90 deg."""
    # Coarse 6-sided quarter-arc cylinder (15 deg normal step per edge) where naive R^3 averaging loses norm
    pos_l, tri_l, seed_l = [], [], []
    n_rings, n_arc = 6, 7
    for ri in range(n_rings):
        z = float(ri) * 0.04
        for ai in range(n_arc):
            ang = (0.5 * math.pi) * (float(ai) / float(n_arc - 1))
            nx, ny = math.cos(ang), math.sin(ang)
            pos_l.append([0.10 * nx, 0.10 * ny, z])
            # Meridian tangent running circumferentially along the curved arc: (-sin(ang), cos(ang), 0)
            seed_l.append([-ny, nx, 0.0])
    for ri in range(n_rings - 1):
        for ai in range(n_arc - 1):
            a = ri * n_arc + ai
            b = a + 1
            c = (ri + 1) * n_arc + ai
            d = c + 1
            tri_l.extend([[a, b, c], [b, d, c]])

    pos_a = np.asarray(pos_l, dtype=np.float64)
    tri_a = np.asarray(tri_l, dtype=np.int64)
    seed_a = np.asarray(seed_l, dtype=np.float64)

    pt_res = cfg.solve_connection_laplacian_comb_field(
        pos_a, tri_a, iterations=10, relax_weight=0.85, use_parallel_transport=True, seed_vectors=seed_a
    )
    naive_res = cfg.solve_connection_laplacian_comb_field(
        pos_a, tri_a, iterations=10, relax_weight=0.85, use_parallel_transport=False, seed_vectors=seed_a
    )

    assert pt_res["mean_pre_projection_norm"] >= 0.98
    assert pt_res["mean_pre_projection_norm"] > naive_res["mean_pre_projection_norm"]
    assert pt_res["max_normal_dot_residual"] <= 1e-6

    # Check 90-degree tangent-plane rotation on a flat +Z quad:
    # T = (+1, 0, 0), N = (0, 0, +1), w = +1 -> B = N x T = (0, +1, 0).
    # Vertical downward hair fiber f = (0, -1, 0) -> (f_x, f_y) = (0, -1).
    # 90-deg CCW d_aniso = (-f_y, f_x) = (+1, 0) -> R = 255, G = 128!
    q_pos = np.array([[0.0, 0.0, 0.0], [0.2, 0.0, 0.0], [0.2, 0.2, 0.0], [0.0, 0.2, 0.0]], dtype=np.float64)
    q_nrm = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (4, 1))
    q_tan = np.tile(np.array([[1.0, 0.0, 0.0, 1.0]], dtype=np.float64), (4, 1))
    q_uv = np.array([[0.1, 0.9], [0.9, 0.9], [0.9, 0.1], [0.1, 0.1]], dtype=np.float64)
    q_tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    q_comb = np.tile(np.array([[0.0, -1.0, 0.0]], dtype=np.float64), (4, 1))
    q_whorl = np.ones((4,), dtype=np.float64)

    aniso_u8, _fn, mask_uv = cfg.encode_90deg_anisotropy_and_fiber_normal_uv(
        q_pos, q_nrm, q_tan, q_uv, q_tris, q_comb, q_whorl, np.array([True, True]), 64, 64
    )
    assert np.any(mask_uv)
    mean_r = float(np.mean(aniso_u8[mask_uv, 0]))
    mean_g = float(np.mean(aniso_u8[mask_uv, 1]))
    mean_b = float(np.mean(aniso_u8[mask_uv, 2]))
    assert mean_r >= 250.0, f"expected horizontal +X d_aniso R ~ 255, got {mean_r}"
    assert 123.0 <= mean_g <= 133.0, f"expected d_aniso G ~ 128, got {mean_g}"
    assert mean_b >= 250.0


def test_t137_p1_groom_cards_400_to_1300_skinning_morph_lock_and_refusals(tmp_path: Path) -> None:
    """P1.2: 400-1,300 cards (exact 6 tris/card), metallic/keepout exclusion, LBS stretch <= 1.25, morph drift < 0.10 mm, and -O refusal."""
    pos, nrm, uv, tris = _make_uv_sphere(radius_m=0.11, n_lat=22, n_lon=36)
    n_v = len(pos)

    # Top hemisphere (y > 0.02): hair_fur (5); equatorial band (-0.02..0.02): metal (10); bottom (y < -0.02): eye_cornea keep-out (1)
    dom = np.full((n_v,), s3m.DOMAIN_TO_ID["hair_fur"], dtype=np.uint8)
    dom[(pos[:, 1] <= 0.02) & (pos[:, 1] >= -0.02)] = s3m.DOMAIN_TO_ID["metal"]
    dom[pos[:, 1] < -0.02] = s3m.DOMAIN_TO_ID["eye_cornea"]

    # 2-joint skinning + 2 FACS morph targets (blink_l, jaw_open) + _CLOTH_PIN
    joints = np.zeros((n_v, 4), dtype=np.uint16)
    joints[:, 0] = np.where(pos[:, 1] >= 0.0, 0, 1).astype(np.uint16)
    joints[:, 1] = np.where(pos[:, 1] >= 0.0, 1, 0).astype(np.uint16)
    weights = np.zeros((n_v, 4), dtype=np.float32)
    weights[:, 0] = 0.75
    weights[:, 1] = 0.25
    cloth_pin = np.linspace(0.0, 1.0, n_v, dtype=np.float32)

    morph_blink = np.zeros((n_v, 3), dtype=np.float32)
    morph_blink[:, 1] = -0.004
    # Non-uniform jaw-hinge rotation (~18 deg around X at y=0.05) so emitter triangle normals genuinely tilt
    ang_j = math.radians(18.0)
    cj, sj = math.cos(ang_j), math.sin(ang_j)
    dy_p = pos[:, 1] - 0.05
    dz_p = pos[:, 2]
    morph_jaw = np.zeros((n_v, 3), dtype=np.float32)
    morph_jaw[:, 1] = ((cj * dy_p - sj * dz_p) - dy_p).astype(np.float32)
    morph_jaw[:, 2] = ((sj * dy_p + cj * dz_p) - dz_p).astype(np.float32)

    doc: dict = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}], "scene": 0}
    bin_b = bytearray()

    bc_u8 = np.full((128, 128, 3), [72, 52, 38], dtype=np.uint8)
    # Mark equatorial V band [0.40..0.60] metallic=255 in ORM so metallic exclusion is also exercised via texture
    orm_u8 = np.dstack(
        [
            np.full((128, 128), 220, dtype=np.uint8),
            np.full((128, 128), 140, dtype=np.uint8),
            np.zeros((128, 128), dtype=np.uint8),
        ]
    )
    orm_u8[50:78, :, 2] = 240
    bc_tx = _append_png_img(doc, bin_b, bc_u8, "hair_bc")
    orm_tx = _append_png_img(doc, bin_b, orm_u8, "hair_orm")

    doc["materials"] = [
        {
            "name": "HeroHairPelt",
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": bc_tx},
                "metallicRoughnessTexture": {"index": orm_tx},
                "metallicFactor": 1.0,
                "roughnessFactor": 1.0,
            },
        }
    ]

    at = {
        "POSITION": mkt.append_accessor_array(doc, bin_b, pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        "NORMAL": mkt.append_accessor_array(doc, bin_b, nrm, "VEC3", mkt.COMP_FLOAT, target=34962),
        "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, uv, "VEC2", mkt.COMP_FLOAT, target=34962),
        "JOINTS_0": mkt.append_accessor_array(doc, bin_b, joints, "VEC4", mkt.COMP_USHORT, target=34962),
        "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, weights, "VEC4", mkt.COMP_FLOAT, target=34962),
        "_CLOTH_PIN": mkt.append_accessor_array(doc, bin_b, cloth_pin, "SCALAR", mkt.COMP_FLOAT, target=34962),
        "_MATERIAL_DOMAIN": mkt.append_accessor_array(doc, bin_b, dom, "SCALAR", mkt.COMP_UBYTE, target=34962),
    }
    idx_acc = mkt.append_accessor_array(doc, bin_b, tris.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963)
    tgts = [
        {"POSITION": mkt.append_accessor_array(doc, bin_b, morph_blink, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)},
        {"POSITION": mkt.append_accessor_array(doc, bin_b, morph_jaw, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)},
    ]
    doc["meshes"] = [
        {
            "name": "HeroHairHead",
            "primitives": [{"attributes": at, "indices": idx_acc, "material": 0, "targets": tgts}],
            "weights": [0.0, 0.0],
            "extras": {"targetNames": ["blink_l", "jaw_open"]},
        }
    ]
    ibm = np.repeat(np.eye(4, dtype=np.float32)[None, :, :], 2, axis=0).reshape(2, 16)
    ibm_acc = mkt.append_accessor_array(doc, bin_b, ibm, "MAT4", mkt.COMP_FLOAT)
    doc["nodes"] = [{"name": "HairNode", "mesh": 0, "skin": 0}, {"name": "J0"}, {"name": "J1"}]
    doc["skins"] = [{"joints": [1, 2], "inverseBindMatrices": ibm_acc}]

    in_glb = tmp_path / "groom_in.glb"
    out_glb = tmp_path / "groom_out.glb"
    gc.write_glb_raw(in_glb, doc, bytes(bin_b))

    rep = cfg.compile_glb_fur_groom(in_glb, out_glb, preset="human_hair", target_cards=480)
    assert rep["cards_emitted"] == 480
    assert rep["card_triangles_emitted"] == 480 * 6
    assert rep["metallic_roots_count"] == 0
    assert rep["keepout_roots_count"] == 0
    assert rep["skinned_cards"] is True
    assert rep["weight_sum_max_err"] <= 1e-5
    assert rep["lbs_45deg_max_edge_stretch"] <= 1.25
    assert rep["morph_targets_transferred"] == 2
    assert rep["max_morph_root_drift_mm"] < 0.10
    maud = rep["morph_deformation_audit"]
    assert maud is not None
    assert maud["max_tip_displacement_mm"] > 3.0
    assert maud["max_card_rotation_deg"] > 10.0
    assert 0.98 <= maud["min_single_morph_edge_stretch"] <= maud["max_single_morph_edge_stretch"] <= 1.02
    assert maud["max_skin_penetrating_tips_count"] == 0
    assert rep["protected_accessor_sha256_mismatches"] == 0
    assert rep["bin_compaction"]["orphaned_views_removed"] >= 0

    out_doc, out_bin = gc.read_glb_raw(out_glb)
    s1_rep = cp._check_slice1_2027_structural_gates(out_doc, out_bin, require_tangents=True, forbid_orphaned_bufferviews=True)
    assert s1_rep["orphaned_buffer_views"] == 0
    assert s1_rep["tangent_primitives_checked"] == 2

    # Refusal survival under python -O / PYTHONOPTIMIZE=1 when --target-cards < 400
    env = dict(os.environ)
    env["PYTHONOPTIMIZE"] = "1"
    bad_proc = subprocess.run(
        [sys.executable, "-O", str(TOOLS / "compile_fur_groom.py"), "--glb", str(in_glb), "--target-cards", "120", "--dry-run"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert bad_proc.returncode == 4
    assert "ANDON:" in bad_proc.stderr


def test_t137_p2_nyquist_4x_fft_and_shared_atlas_sheen_alpha_iridescence_gates(tmp_path: Path) -> None:
    """P2.1 & P2.2: 4x FFT Nyquist gate, shared-atlas per-texel isolation, RGBA sheenRoughness Alpha, and preflight refusals."""
    # 1. 4x supersampled 2D FFT spectral check on 1.0 px/mm vs 10.0 px/mm cloth_matte chart
    n_base = 128
    ss = 4
    n_ss = n_base * ss
    dom_cloth = np.full((n_ss, n_ss), msp.DOM_CLOTH, dtype=np.int64)

    def _oob_fft_fraction(d_px_mm: float, clamp: bool) -> float:
        step_mm = 1.0 / (d_px_mm * float(ss))
        yy, xx = np.indices((n_ss, n_ss))
        x_mm = xx.astype(np.float64) * step_mm
        y_mm = yy.astype(np.float64) * step_mm
        d_map = np.full((n_ss, n_ss), d_px_mm, dtype=np.float64)
        h_mm, _, _ = msp.evaluate_microsurface_height_mm(x_mm, y_mm, d_map, dom_cloth, clamp_nyquist=clamp)
        h_zero = h_mm - np.mean(h_mm)
        spec2 = np.abs(np.fft.fft2(h_zero)) ** 2
        fx = np.fft.fftfreq(n_ss, d=step_mm)
        fy = np.fft.fftfreq(n_ss, d=step_mm)
        f_max = np.maximum(np.abs(fx)[None, :], np.abs(fy)[:, None])
        f_nyq = 0.5 * d_px_mm
        tot = float(np.sum(spec2))
        if tot <= 1e-18:
            return 0.0
        return float(np.sum(spec2[f_max > f_nyq]) / tot)

    oob_1_unclamped = _oob_fft_fraction(1.0, clamp=False)
    oob_1_clamped = _oob_fft_fraction(1.0, clamp=True)
    oob_10_clamped = _oob_fft_fraction(10.0, clamp=True)
    assert oob_1_unclamped > 0.25, f"can-fail check: expected > 25% unclamped aliasing at 1.0 px/mm, got {oob_1_unclamped:.4f}"
    assert oob_1_clamped <= 0.03, f"expected <= 3% clamped OOB at 1.0 px/mm, got {oob_1_clamped:.6f}"
    assert oob_10_clamped <= 0.03, f"expected <= 3% clamped OOB at 10.0 px/mm, got {oob_10_clamped:.6f}"

    # 2. Shared-atlas multi-domain GLB with 4 quadrants: velvet_wool, metal, skin, chitin_iridescent
    quads_spec = [
        (0.05, 0.45, 0.05, 0.45, msp.DOM_VELVET, [120, 28, 36]),
        (0.55, 0.95, 0.05, 0.45, msp.DOM_METAL, [175, 180, 188]),
        (0.05, 0.45, 0.55, 0.95, msp.DOM_SKIN, [185, 142, 118]),
        (0.55, 0.95, 0.55, 0.95, msp.DOM_CHITIN, [26, 28, 30]),
    ]
    pos_l, nrm_l, uv_l, tri_l, dom_l = [], [], [], [], []
    bc_u8 = np.zeros((256, 256, 3), dtype=np.uint8)
    orm_u8 = np.dstack(
        [
            np.linspace(120, 250, 256, dtype=np.uint8)[None, :].repeat(256, axis=0),
            np.full((256, 256), 170, dtype=np.uint8),
            np.zeros((256, 256), dtype=np.uint8),
        ]
    )
    for qi, (u0, u1, v0, v1, d_id, col_rgb) in enumerate(quads_spec):
        base = len(pos_l)
        ox = float(qi) * 0.30
        # Add mild z-arch on mid-vertex so curvature/height vary across domain
        pts = [
            [ox + 0.0, 0.0, 0.0],
            [ox + 0.12, 0.0, 0.02],
            [ox + 0.24, 0.0, 0.0],
            [ox + 0.24, 0.24, 0.0],
            [ox + 0.12, 0.24, 0.02],
            [ox + 0.0, 0.24, 0.0],
        ]
        uvs = [
            [u0, v0],
            [0.5 * (u0 + u1), v0],
            [u1, v0],
            [u1, v1],
            [0.5 * (u0 + u1), v1],
            [u0, v1],
        ]
        pos_l.extend(pts)
        nrm_l.extend([[0.0, 0.0, 1.0]] * 6)
        uv_l.extend(uvs)
        dom_l.extend([d_id] * 6)
        tri_l.extend([[base, base + 1, base + 4], [base, base + 4, base + 5], [base + 1, base + 2, base + 3], [base + 1, base + 3, base + 4]])

        x0, x1 = int(u0 * 255), int(u1 * 255)
        y0, y1 = int(v0 * 255), int(v1 * 255)
        bc_u8[y0 : y1 + 1, x0 : x1 + 1] = col_rgb
        if d_id == msp.DOM_METAL:
            orm_u8[y0 : y1 + 1, x0 : x1 + 1, 2] = 245
            orm_u8[y0 : y1 + 1, x0 : x1 + 1, 1] = 85

    doc: dict = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}], "scene": 0}
    bin_b = bytearray()
    bc_tx = _append_png_img(doc, bin_b, bc_u8, "shared_bc")
    orm_tx = _append_png_img(doc, bin_b, orm_u8, "shared_orm")
    doc["materials"] = [
        {
            "name": "SharedBodyAtlas",
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": bc_tx},
                "metallicRoughnessTexture": {"index": orm_tx},
                "metallicFactor": 1.0,
                "roughnessFactor": 1.0,
            },
        }
    ]
    at = {
        "POSITION": mkt.append_accessor_array(doc, bin_b, np.asarray(pos_l, dtype=np.float32), "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        "NORMAL": mkt.append_accessor_array(doc, bin_b, np.asarray(nrm_l, dtype=np.float32), "VEC3", mkt.COMP_FLOAT, target=34962),
        "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, np.asarray(uv_l, dtype=np.float32), "VEC2", mkt.COMP_FLOAT, target=34962),
        "_MATERIAL_DOMAIN": mkt.append_accessor_array(doc, bin_b, np.asarray(dom_l, dtype=np.uint8), "SCALAR", mkt.COMP_UBYTE, target=34962),
    }
    idx_acc = mkt.append_accessor_array(doc, bin_b, np.asarray(tri_l, dtype=np.uint32).reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963)
    doc["meshes"] = [{"name": "SharedMesh", "primitives": [{"attributes": at, "indices": idx_acc, "material": 0}]}]
    doc["nodes"] = [{"name": "SharedNode", "mesh": 0}]

    in_glb = tmp_path / "shared_in.glb"
    out_glb = tmp_path / "shared_out.glb"
    gc.write_glb_raw(in_glb, doc, bytes(bin_b))

    rep = msp.apply_glb_microsurface_presets(in_glb, out_glb)
    assert rep["materials_upgraded"] == 1
    assert rep["extensions_required"] == []
    m0 = rep["materials"][0]
    assert m0["rnm_unit_norm_rate"] >= 0.999
    assert m0["sheen"]["velvet_sheen_linear_mean"] >= 0.08
    assert m0["sheen"]["metal_skin_sheen_linear_mean"] <= 0.002
    assert m0["sheen"]["sheen_roughness_alpha_std"] >= 0.01
    assert m0["iridescence"]["chitin_minus_other_delta"] >= 0.40
    pdom = m0["per_domain_effective_extensions"]
    assert pdom["skin"]["base_color_max_u8_delta"] == 0
    assert pdom["skin"]["orm_max_u8_delta"] == 0
    assert pdom["skin"]["normal_max_u8_delta"] == 0
    assert pdom["skin"]["effective_sheen_linear_mean"] == 0.0
    assert pdom["skin"]["effective_iridescence_mean"] == 0.0
    assert pdom["skin"]["effective_anisotropy_mean"] == 0.0
    assert pdom["skin"]["effective_specular_mean"] == 1.0
    assert pdom["metal"]["effective_sheen_linear_mean"] == 0.0
    assert pdom["metal"]["effective_iridescence_mean"] == 0.0
    assert pdom["metal"]["effective_specular_mean"] == 1.0
    assert pdom["velvet_wool"]["effective_specular_mean"] < 0.45

    out_doc, out_bin = gc.read_glb_raw(out_glb)
    ext_chk = cp.check_slice4_material_extensions(out_doc, out_bin)
    assert ext_chk["sheen"] == 1
    assert ext_chk["iridescence"] == 1

    # Can-fail refusal 1: RGB (no-Alpha) sheenRoughnessTexture must raise SystemExit (ANDON)
    bad_doc = json.loads(json.dumps(out_doc))
    bad_bin = bytearray(out_bin)
    rgb_only_tx = _append_png_img(bad_doc, bad_bin, np.full((16, 16, 3), 128, dtype=np.uint8), "bad_sheen_rgb")
    bad_doc["materials"][0]["extensions"]["KHR_materials_sheen"]["sheenRoughnessTexture"] = {"index": rgb_only_tx}
    with pytest.raises(SystemExit):
        cp.check_slice4_material_extensions(bad_doc, bytes(bad_bin))

    # Can-fail refusal 2: placing KHR_materials_sheen in extensionsRequired must raise SystemExit (ANDON)
    bad_req_doc = json.loads(json.dumps(out_doc))
    bad_req_doc["extensionsRequired"] = ["KHR_materials_sheen"]
    with pytest.raises(SystemExit):
        cp.check_slice4_material_extensions(bad_req_doc, out_bin)


def test_t137_p4_unreal_interchange_manifest_and_godot_extension_contract(tmp_path: Path) -> None:
    """P4.1 & P4.2: Hermetic UE 5.5 Interchange descriptor compiler + live Godot 4.7 extension check when installed."""
    # Build compact multi-material GLB carrying skin (facet_sss_v1), groom cards (MASK + anisotropy), velvet (sheen), chitin (iridescence), and cornea (transmission)
    doc: dict = {
        "asset": {"version": "2.0"},
        "extensionsUsed": [
            "KHR_materials_ior",
            "KHR_materials_specular",
            "KHR_materials_clearcoat",
            "KHR_materials_diffuse_transmission",
            "KHR_materials_anisotropy",
            "KHR_materials_sheen",
            "KHR_materials_iridescence",
            "KHR_materials_transmission",
        ],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    bin_b = bytearray()
    flow_tx = _append_png_img(doc, bin_b, np.full((16, 16, 3), [255, 128, 230], dtype=np.uint8), "flow_rg")
    partial_flow_arr = np.zeros((16, 16, 3), dtype=np.uint8)
    partial_flow_arr[:, :8] = [255, 128, 255]  # Left half B=1.0
    partial_flow_arr[:, 8:] = [255, 128, 0]    # Right half B=0.0
    partial_flow_tx = _append_png_img(doc, bin_b, partial_flow_arr, "flow_partial_b")
    sh_rgh_tx = _append_png_img(doc, bin_b, np.full((16, 16, 4), [255, 255, 255, 96], dtype=np.uint8), "sheen_rgh_a")
    ir_tx = _append_png_img(doc, bin_b, np.full((16, 16, 3), [220, 140, 0], dtype=np.uint8), "irid_rg")
    dt_thick_skull_tx = _append_png_img(doc, bin_b, np.full((16, 16, 4), [255, 255, 255, 5], dtype=np.uint8), "dt_alpha_5")

    doc["materials"] = [
        {
            "name": "M_Face",
            "pbrMetallicRoughness": {"baseColorFactor": [0.55, 0.38, 0.30, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.48},
            "extensions": {
                "KHR_materials_ior": {"ior": 1.40},
                "KHR_materials_specular": {"specularFactor": 1.0},
                "KHR_materials_clearcoat": {"clearcoatFactor": 0.24, "clearcoatRoughnessFactor": 0.24},
                "KHR_materials_diffuse_transmission": {
                    "diffuseTransmissionFactor": 0.38,
                    "diffuseTransmissionColorFactor": [0.88, 0.24, 0.15],
                    "diffuseTransmissionTexture": {"index": dt_thick_skull_tx},
                },
            },
            "extras": {
                "facet_sss": {
                    "schema": "facet_sss_v1",
                    "subsurface_radius_mm": [3.67, 1.37, 0.68],
                    "subsurface_scale_m": 0.001,
                    "subsurface_weight": 0.35,
                    "subsurface_anisotropy": 0.80,
                    "closed_2_manifold": False,
                }
            },
        },
        {
            "name": "M_GroomBreakupCards",
            "alphaMode": "MASK",
            "alphaCutoff": 0.38,
            "doubleSided": True,
            "pbrMetallicRoughness": {"baseColorFactor": [0.16, 0.11, 0.08, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.38},
            "extensions": {
                "KHR_materials_anisotropy": {"anisotropyStrength": 0.82, "anisotropyRotation": 0.0, "anisotropyTexture": {"index": flow_tx}},
                "KHR_materials_sheen": {"sheenColorFactor": [0.22, 0.16, 0.12], "sheenRoughnessFactor": 0.48},
            },
            "extras": {"facet_groom": True},
        },
        {
            "name": "M_VelvetCoat",
            "pbrMetallicRoughness": {"baseColorFactor": [0.28, 0.05, 0.08, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.88},
            "extensions": {
                "KHR_materials_sheen": {"sheenColorFactor": [0.52, 0.12, 0.16], "sheenRoughnessFactor": 0.34, "sheenRoughnessTexture": {"index": sh_rgh_tx}},
            },
        },
        {
            "name": "M_ChitinCarapace",
            "pbrMetallicRoughness": {"baseColorFactor": [0.03, 0.03, 0.04, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.30},
            "extensions": {
                "KHR_materials_iridescence": {
                    "iridescenceFactor": 0.58,
                    "iridescenceIor": 1.56,
                    "iridescenceThicknessMinimum": 160.0,
                    "iridescenceThicknessMaximum": 420.0,
                    "iridescenceTexture": {"index": ir_tx},
                }
            },
        },
        {
            "name": "M_CorneaLeft",
            "pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.006},
            "extensions": {
                "KHR_materials_ior": {"ior": 1.376},
                "KHR_materials_transmission": {"transmissionFactor": 1.0},
            },
        },
        {
            "name": "M_Face_E77_Spec088",
            "pbrMetallicRoughness": {"baseColorFactor": [0.55, 0.38, 0.30, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.48},
            "extensions": {
                "KHR_materials_ior": {"ior": 1.40},
                "KHR_materials_specular": {"specularFactor": 0.88},
            },
        },
        {
            "name": "M_SharedPartialAniso",
            "pbrMetallicRoughness": {"baseColorFactor": [0.18, 0.18, 0.20, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.32},
            "extensions": {
                "KHR_materials_anisotropy": {"anisotropyStrength": 0.85, "anisotropyRotation": 0.0, "anisotropyTexture": {"index": partial_flow_tx}},
            },
        },
    ]

    pos_q = np.array([[0.0, 0.0, 0.0], [0.2, 0.0, 0.0], [0.0, 0.2, 0.0]], dtype=np.float32)
    nrm_q = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    tan_q = np.array([[1.0, 0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0]], dtype=np.float32)
    uv_q = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    idx_q = np.array([0, 1, 2], dtype=np.uint16)

    p_acc = mkt.append_accessor_array(doc, bin_b, pos_q, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    n_acc = mkt.append_accessor_array(doc, bin_b, nrm_q, "VEC3", mkt.COMP_FLOAT, target=34962)
    t_acc = mkt.append_accessor_array(doc, bin_b, tan_q, "VEC4", mkt.COMP_FLOAT, target=34962)
    u_acc = mkt.append_accessor_array(doc, bin_b, uv_q, "VEC2", mkt.COMP_FLOAT, target=34962)
    i_acc = mkt.append_accessor_array(doc, bin_b, idx_q, "SCALAR", mkt.COMP_USHORT, target=34963)

    prims = [
        {"attributes": {"POSITION": p_acc, "NORMAL": n_acc, "TANGENT": t_acc, "TEXCOORD_0": u_acc}, "indices": i_acc, "material": mi}
        for mi in range(7)
    ]
    doc["meshes"] = [{"name": "RuntimeProbeMesh", "primitives": prims}]
    doc["nodes"] = [{"name": "RuntimeProbeNode", "mesh": 0}]

    probe_glb = tmp_path / "runtime_probe.glb"
    gc.write_glb_raw(probe_glb, doc, bytes(bin_b))

    manifest = ue_pipe.compile_unreal_interchange_manifest(probe_glb)
    assert manifest["schema"] == "facet.unreal_interchange.v1"
    assert manifest["live_unreal_editor_executed"] is False
    assert manifest["material_count"] == 7
    by_name = {m["material_name"]: m for m in manifest["materials"]}
    assert by_name["M_Face"]["ue_shading_model"] == "MSM_SubsurfaceProfile"
    assert by_name["M_Face"]["parameters"]["subsurface_profile"]["mean_free_path_mm"] == [3.67, 1.37, 0.68]
    assert abs(by_name["M_Face"]["parameters"]["ue_specular_input"] - 0.34722) < 1e-4
    assert abs(by_name["M_Face_E77_Spec088"]["parameters"]["ue_specular_input"] - 0.30556) < 1e-4
    assert by_name["M_GroomBreakupCards"]["ue_shading_model"] == "MSM_Hair"
    assert by_name["M_GroomBreakupCards"]["parameters"]["dither_temporal_aa"] is True
    assert by_name["M_VelvetCoat"]["ue_shading_model"] == "MSM_Cloth"
    assert "substrate_thin_film_iridescence" in by_name["M_ChitinCarapace"]["parameters"]
    assert by_name["M_CorneaLeft"]["ue_shading_model"] == "MSM_ThinTranslucent"

    # Resolve optional local Godot 4.7 console binary via environment (zero hardcoded user paths)
    godot_bin = shutil.which("godot")
    if godot_bin is None and os.environ.get("LOCALAPPDATA"):
        cand = (
            Path(os.environ["LOCALAPPDATA"])
            / "Microsoft"
            / "WinGet"
            / "Packages"
            / "GodotEngine.GodotEngine_Microsoft.Winget.Source_8wekyb3d8bbwe"
            / "Godot_v4.7-stable_win64_console.exe"
        )
        if cand.is_file():
            godot_bin = str(cand)

    if godot_bin is not None:
        gd_proj = tmp_path / "gd_proj"
        gd_proj.mkdir()
        (gd_proj / "project.godot").write_text(
            '[application]\nconfig/name="t137"\nconfig/features=PackedStringArray("4.7")\n', encoding="ascii"
        )
        shutil.copy2(probe_glb, gd_proj / "runtime_probe.glb")
        shutil.copy2(TOOLS / "godot" / "facet_gltf_pbr_2027_extension.gd", gd_proj / "facet_gltf_pbr_2027_extension.gd")
        (gd_proj / "check_ext.gd").write_text(
            """extends SceneTree
const ExtScript = preload("res://facet_gltf_pbr_2027_extension.gd")
func _init() -> void:
\tvar d0 := GLTFDocument.new()
\tvar s0 := GLTFState.new()
\td0.append_from_file("res://runtime_probe.glb", s0)
\tvar r0 := d0.generate_scene(s0)
\tvar mi0 := r0.find_children("*", "MeshInstance3D", true, false)[0] as MeshInstance3D
\tvar face0 := mi0.mesh.surface_get_material(0) as BaseMaterial3D
\tvar groom0 := mi0.mesh.surface_get_material(1) as BaseMaterial3D
\tvar cornea0 := mi0.mesh.surface_get_material(4) as BaseMaterial3D

\tvar d1 := GLTFDocument.new()
\tvar ext := ExtScript.new()
\tGLTFDocument.register_gltf_document_extension(ext, true)
\tvar s1 := GLTFState.new()
\td1.append_from_file("res://runtime_probe.glb", s1)
\tvar r1 := d1.generate_scene(s1)
\tGLTFDocument.unregister_gltf_document_extension(ext)
\tvar mi1 := r1.find_children("*", "MeshInstance3D", true, false)[0] as MeshInstance3D
\tvar face1 := mi1.mesh.surface_get_material(0) as BaseMaterial3D
\tvar groom1 := mi1.mesh.surface_get_material(1) as BaseMaterial3D
\tvar cornea1 := mi1.mesh.surface_get_material(4) as BaseMaterial3D
\tvar face_e77 := mi1.mesh.surface_get_material(5) as BaseMaterial3D
\tvar shared_partial := mi1.mesh.surface_get_material(6)
\tvar bl_r := face1.backlight_texture.get_image().get_pixel(0, 0).r if face1.backlight_texture != null else 1.0
\tvar out := {
\t\t"stock_sss": face0.subsurf_scatter_enabled,
\t\t"stock_aniso": groom0.anisotropy_enabled,
\t\t"stock_cornea_trans_mode": int(cornea0.transparency),
\t\t"hook_sss": face1.subsurf_scatter_enabled,
\t\t"hook_sss_skin": face1.subsurf_scatter_skin_mode,
\t\t"hook_sss_strength": face1.subsurf_scatter_strength,
\t\t"hook_clearcoat": face1.clearcoat_enabled,
\t\t"hook_backlight": face1.backlight_enabled,
\t\t"hook_backlight_tex_r": bl_r,
\t\t"hook_spec_ior_only": face1.metallic_specular,
\t\t"hook_spec_e77_088": face_e77.metallic_specular,
\t\t"hook_aniso": groom1.anisotropy_enabled,
\t\t"hook_flow_nonnull": groom1.anisotropy_flowmap != null,
\t\t"hook_cornea_trans_mode": int(cornea1.transparency),
\t\t"hook_cornea_alpha": cornea1.albedo_color.a,
\t\t"hook_cornea_clearcoat": cornea1.clearcoat_enabled,
\t\t"hook_partial_is_shader": shared_partial is ShaderMaterial,
\t\t"receipt": r1.get_meta("facet_2027_import_receipt") if r1.has_meta("facet_2027_import_receipt") else ExtScript.last_global_import_receipt,
\t}
\tprint("T137_GODOT:", JSON.stringify(out))
\tquit(0)
""",
            encoding="ascii",
        )
        gp = subprocess.run(
            [godot_bin, "--headless", "--path", str(gd_proj), "--script", "res://check_ext.gd"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert gp.returncode == 0, f"Godot headless extension test failed: {gp.stderr}"
        line = next(ln for ln in gp.stdout.splitlines() if "T137_GODOT:" in ln)
        gd_res = json.loads(line.split("T137_GODOT:", 1)[1].strip())
        assert gd_res["stock_sss"] is False
        assert gd_res["stock_aniso"] is False
        assert gd_res["stock_cornea_trans_mode"] == 0
        assert gd_res["hook_sss"] is True
        assert gd_res["hook_sss_skin"] is True
        assert 0.003 <= float(gd_res["hook_sss_strength"]) <= 0.04
        assert gd_res["hook_clearcoat"] is True
        assert gd_res["hook_backlight"] is True
        assert float(gd_res["hook_backlight_tex_r"]) <= 0.05
        assert abs(float(gd_res["hook_spec_ior_only"]) - 0.34722) < 1e-3
        assert abs(float(gd_res["hook_spec_e77_088"]) - 0.30556) < 1e-3
        assert gd_res["hook_aniso"] is True
        assert gd_res["hook_flow_nonnull"] is True
        assert gd_res["hook_cornea_trans_mode"] == 1
        assert float(gd_res["hook_cornea_alpha"]) <= 0.10
        assert gd_res["hook_cornea_clearcoat"] is True
        assert gd_res["hook_partial_is_shader"] is True
        assert int(gd_res["receipt"]["per_fragment_anisotropy_shaders_promoted"]) == 1
        assert int(gd_res["receipt"]["transparent_cornea_fallback_activated"]) == 1
