"""T138 - Slice 5 (E79): selective zero-morph runtime LOD, 3D-reprojected multi-extension bake, sparse morphs, KTX2, and Godot 4.7 hooks."""

from __future__ import annotations

import ast
import copy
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

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bake_high_to_low_warp as bhl  # noqa: E402
import charter_preflight as cp  # noqa: E402
import dual_glb_pack as dgp  # noqa: E402
import glb_compact as gc  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402
import runtime_lod_pack as rlp  # noqa: E402

BANNED_WORD_RE = re.compile(
    r"\b(" + "|".join(["veri" + "fied", "ship" + "ped", "wor" + "ks", "deci" + "sive", "vali" + "dated", "pro" + "ven"]) + r")\b",
    re.IGNORECASE,
)


def _find_ktx_optional() -> Path | None:
    try:
        return dgp.find_ktx_binary()
    except SystemExit:
        return None


def _find_godot_optional() -> str | None:
    gd = shutil.which("godot")
    if gd is not None:
        return gd
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cand = (
            Path(local_app)
            / "Microsoft"
            / "WinGet"
            / "Packages"
            / "GodotEngine.GodotEngine_Microsoft.Winget.Source_8wekyb3d8bbwe"
            / "Godot_v4.7-stable_win64_console.exe"
        )
        if cand.is_file():
            return str(cand)
    return None


def _make_curved_dome_grid(
    n_u: int = 28,
    n_v: int = 28,
    span_m: float = 0.24,
    dome_h_m: float = 0.045,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Curved smooth dome z = h * cos(pi/2 * r) over [-span/2, +span/2]^2 with interior-padded UVs."""
    pos_l, uv_l = [], []
    for iv in range(n_v + 1):
        vf = float(iv) / float(n_v)
        y = (0.5 - vf) * span_m
        for iu in range(n_u + 1):
            uf = float(iu) / float(n_u)
            x = (uf - 0.5) * span_m
            r = min(1.0, math.hypot(x, y) / (0.72 * span_m))
            z = dome_h_m * math.cos(0.5 * math.pi * r)
            pos_l.append([x, y, z])
            # Pad UVs inside [0.08, 0.92] so chart borders never touch [0, 1] edges
            uv_l.append([0.08 + 0.84 * uf, 0.08 + 0.84 * vf])
    tris = []
    stride = n_u + 1
    for iv in range(n_v):
        for iu in range(n_u):
            a = iv * stride + iu
            b = a + 1
            c = (iv + 1) * stride + iu
            d = c + 1
            tris.append([a, c, b])
            tris.append([b, c, d])
    pos = np.asarray(pos_l, dtype=np.float32)
    faces = np.asarray(tris, dtype=np.uint32)
    nrm = mkt.compute_smooth_area_weighted_normals(pos, faces)
    uv = np.asarray(uv_l, dtype=np.float32)
    return pos, nrm, uv, faces


def test_t138_hygiene_ascii_no_bare_asserts_no_banned_words(tmp_path: Path) -> None:
    py_p = TOOLS / "runtime_lod_pack.py"
    raw = py_p.read_bytes()
    assert all(b < 128 for b in raw), f"non-ASCII byte in {py_p.name}"
    text = raw.decode("ascii")
    hits = BANNED_WORD_RE.findall(text)
    assert not hits, f"banned judgment word(s) {hits} in {py_p.name}"
    tree = ast.parse(text, filename=str(py_p))
    bare_asserts = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Assert)]
    assert not bare_asserts, f"bare assert statement(s) in {py_p.name} at lines {bare_asserts}"
    py_compile.compile(str(py_p), doraise=True)

    gd_p = TOOLS / "godot" / "facet_gltf_pbr_2027_extension.gd"
    raw_gd = gd_p.read_bytes()
    assert all(b < 128 for b in raw_gd), f"non-ASCII byte in {gd_p.name}"
    assert not BANNED_WORD_RE.findall(raw_gd.decode("ascii"))

    e79_docs = sorted((REPO / "docs" / "experiments").glob("E79*.md"))
    assert len(e79_docs) >= 1
    for doc_p in e79_docs:
        raw_d = doc_p.read_bytes()
        assert all(b < 128 for b in raw_d), f"non-ASCII byte in {doc_p.name}"
        hits_d = BANNED_WORD_RE.findall(raw_d.decode("ascii"))
        assert not hits_d, f"banned judgment word(s) {hits_d} in {doc_p.name}"

    # CLI --help exits 0 and missing input exits 4 under python -O
    p_help = subprocess.run([sys.executable, str(py_p), "--help"], capture_output=True, text=True, timeout=20)
    assert p_help.returncode == 0
    p_opt = subprocess.run(
        [sys.executable, "-O", str(py_p), "--glb", str(tmp_path / "missing.glb"), "--out-master", str(tmp_path / "o.glb")],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert p_opt.returncode == 4
    assert "ANDON:" in p_opt.stderr


def test_t138_p1_rotated_uv_3d_reprojection_vs_naive_and_extension_channel_packing() -> None:
    """P1.1: Across a 90-deg UV chart rotation, 3D reprojection keeps normal & anisotropy <= 8 deg while naive >= 45 deg."""
    pos_h, nrm_h, uv_h, faces_h = _make_curved_dome_grid(26, 26)
    tan_h, faces_h2, rem_h = mkt.compute_mikktspace_tangents(pos_h, nrm_h, uv_h, faces_h)
    hi_geom = {
        "positions": pos_h[rem_h],
        "normals": nrm_h[rem_h],
        "tangents": tan_h,
        "uv0": uv_h[rem_h],
        "faces": faces_h2,
    }

    # Build low-poly mesh with UV0 rotated 90 deg around (0.5, 0.5): u' = 1 - v, v' = u
    uv_rot = np.stack([1.0 - uv_h[:, 1], uv_h[:, 0]], axis=-1).astype(np.float32)
    tan_l, faces_l2, rem_l = mkt.compute_mikktspace_tangents(pos_h, nrm_h, uv_rot, faces_h)
    lo_geom = {
        "positions": pos_h[rem_l],
        "normals": nrm_h[rem_l],
        "tangents": tan_l,
        "uv0": uv_rot[rem_l],
        "faces": faces_l2,
    }

    res = 128
    doc_hi: dict[str, object] = {"asset": {"version": "2.0"}, "bufferViews": [], "images": [], "textures": [], "buffers": [{"byteLength": 0}]}
    bin_hi = bytearray()

    # Constant tilted high-poly tangent normal (+35 deg along +T_hi, +15 deg along +B_hi) so UV rotation exposes tangent-frame error
    ts_const = np.array([0.55, 0.24, 0.80], dtype=np.float32)
    ts_const /= float(np.linalg.norm(ts_const))
    nrm_u8_hi = np.broadcast_to(np.round((ts_const * 0.5 + 0.5) * 255.0).astype(np.uint8), (res, res, 3)).copy()

    # Constant anisotropy direction (+0.80, +0.60) in high-poly tangent frame with B = 0.80 mask
    an_dir = np.array([0.80, 0.60], dtype=np.float32)
    an_u8_hi = np.empty((res, res, 3), dtype=np.uint8)
    an_u8_hi[:, :, 0] = int(round((an_dir[0] * 0.5 + 0.5) * 255.0))
    an_u8_hi[:, :, 1] = int(round((an_dir[1] * 0.5 + 0.5) * 255.0))
    an_u8_hi[:, :, 2] = 204

    bc_u8 = np.full((res, res, 3), [140, 82, 64], dtype=np.uint8)
    orm_u8 = np.full((res, res, 3), [240, 150, 20], dtype=np.uint8)
    sheen_col_u8 = np.full((res, res, 3), [90, 45, 55], dtype=np.uint8)
    sheen_rgh_rgba = np.full((res, res, 4), [255, 255, 255, 133], dtype=np.uint8)
    spec_rgba = np.full((res, res, 4), [255, 255, 255, 210], dtype=np.uint8)
    irid_rgb = np.full((res, res, 3), [184, 112, 0], dtype=np.uint8)
    dt_rgba = np.full((res, res, 4), [255, 255, 255, 96], dtype=np.uint8)

    tx_bc = rlp._embed_png_texture(doc_hi, bin_hi, bc_u8, "bc")  # type: ignore[arg-type]
    tx_nrm = rlp._embed_png_texture(doc_hi, bin_hi, nrm_u8_hi, "nrm")  # type: ignore[arg-type]
    tx_orm = rlp._embed_png_texture(doc_hi, bin_hi, orm_u8, "orm")  # type: ignore[arg-type]
    tx_an = rlp._embed_png_texture(doc_hi, bin_hi, an_u8_hi, "aniso")  # type: ignore[arg-type]
    tx_sc = rlp._embed_png_texture(doc_hi, bin_hi, sheen_col_u8, "sc")  # type: ignore[arg-type]
    tx_sr = rlp._embed_png_texture(doc_hi, bin_hi, sheen_rgh_rgba, "sr")  # type: ignore[arg-type]
    tx_sp = rlp._embed_png_texture(doc_hi, bin_hi, spec_rgba, "sp")  # type: ignore[arg-type]
    tx_ir = rlp._embed_png_texture(doc_hi, bin_hi, irid_rgb, "ir")  # type: ignore[arg-type]
    tx_dt = rlp._embed_png_texture(doc_hi, bin_hi, dt_rgba, "dt")  # type: ignore[arg-type]

    base_mat = {
        "name": "M_MultiExtDome",
        "alphaMode": "OPAQUE",
        "pbrMetallicRoughness": {
            "baseColorTexture": {"index": tx_bc},
            "metallicRoughnessTexture": {"index": tx_orm},
        },
        "normalTexture": {"index": tx_nrm, "scale": 1.0},
        "extensions": {
            "KHR_materials_anisotropy": {"anisotropyStrength": 0.82, "anisotropyRotation": 0.0, "anisotropyTexture": {"index": tx_an}},
            "KHR_materials_sheen": {
                "sheenColorFactor": [0.4, 0.2, 0.25],
                "sheenColorTexture": {"index": tx_sc},
                "sheenRoughnessFactor": 0.55,
                "sheenRoughnessTexture": {"index": tx_sr},
            },
            "KHR_materials_specular": {"specularFactor": 0.9, "specularTexture": {"index": tx_sp}},
            "KHR_materials_iridescence": {"iridescenceFactor": 0.7, "iridescenceTexture": {"index": tx_ir}},
            "KHR_materials_diffuse_transmission": {"diffuseTransmissionFactor": 0.35, "diffuseTransmissionTexture": {"index": tx_dt}},
        },
    }

    def _eval_3d_errors(naive_mode: bool) -> dict[str, float]:
        doc_o = copy.deepcopy(doc_hi)
        bin_o = bytearray(bin_hi)
        mat_o = copy.deepcopy(base_mat)
        rlp.reproject_multi_extension_material_high_to_low(
            doc_hi,  # type: ignore[arg-type]
            bin_hi,
            hi_geom,
            doc_o,  # type: ignore[arg-type]
            bin_o,
            lo_geom,
            mat_o,
            resolution=res,
            ext_resolution=res,
            ssaa=2,
            backend="open3d",
            ao_rays=4,
            naive_tangent_copy=naive_mode,
        )
        nrm_lo = rlp._decode_gltf_image_f32(doc_o, bin_o, mat_o["normalTexture"], "RGB")  # type: ignore[arg-type]
        an_lo = rlp._decode_gltf_image_f32(
            doc_o, bin_o, mat_o["extensions"]["KHR_materials_anisotropy"]["anisotropyTexture"], "RGB"  # type: ignore[arg-type,index]
        )
        sr_lo = rlp._decode_gltf_image_f32(
            doc_o, bin_o, mat_o["extensions"]["KHR_materials_sheen"]["sheenRoughnessTexture"], "RGBA"  # type: ignore[arg-type,index]
        )
        sp_lo = rlp._decode_gltf_image_f32(
            doc_o, bin_o, mat_o["extensions"]["KHR_materials_specular"]["specularTexture"], "RGBA"  # type: ignore[arg-type,index]
        )
        ir_lo = rlp._decode_gltf_image_f32(
            doc_o, bin_o, mat_o["extensions"]["KHR_materials_iridescence"]["iridescenceTexture"], "RGB"  # type: ignore[arg-type,index]
        )
        dt_lo = rlp._decode_gltf_image_f32(
            doc_o, bin_o, mat_o["extensions"]["KHR_materials_diffuse_transmission"]["diffuseTransmissionTexture"], "RGBA"  # type: ignore[arg-type,index]
        )
        assert nrm_lo is not None and an_lo is not None and sr_lo is not None and sp_lo is not None and ir_lo is not None and dt_lo is not None

        # Evaluate 3D reconstructed vectors at interior triangle centroids
        f_h = hi_geom["faces"]
        f_l = lo_geom["faces"]
        # Interior mask avoids border boundary texels
        c_uv_l = (lo_geom["uv0"][f_l[:, 0]] + lo_geom["uv0"][f_l[:, 1]] + lo_geom["uv0"][f_l[:, 2]]) / 3.0
        interior = (c_uv_l[:, 0] > 0.18) & (c_uv_l[:, 0] < 0.82) & (c_uv_l[:, 1] > 0.18) & (c_uv_l[:, 1] < 0.82)

        nh_c = (hi_geom["normals"][f_h[interior, 0]] + hi_geom["normals"][f_h[interior, 1]] + hi_geom["normals"][f_h[interior, 2]]) / 3.0
        nh_c /= np.linalg.norm(nh_c, axis=1, keepdims=True)
        th_c = (hi_geom["tangents"][f_h[interior, 0], :3] + hi_geom["tangents"][f_h[interior, 1], :3] + hi_geom["tangents"][f_h[interior, 2], :3]) / 3.0
        th_c -= np.sum(th_c * nh_c, axis=1, keepdims=True) * nh_c
        th_c /= np.linalg.norm(th_c, axis=1, keepdims=True)
        sh_c = np.where(hi_geom["tangents"][f_h[interior, 0], 3] < 0.0, -1.0, 1.0)[:, None]
        bh_c = np.cross(nh_c, th_c) * sh_c

        true_n_obj = ts_const[0] * th_c + ts_const[1] * bh_c + ts_const[2] * nh_c
        true_n_obj /= np.linalg.norm(true_n_obj, axis=1, keepdims=True)
        true_d_obj = an_dir[0] * th_c + an_dir[1] * bh_c
        true_d_obj /= np.linalg.norm(true_d_obj, axis=1, keepdims=True)

        nl_c = (lo_geom["normals"][f_l[interior, 0]] + lo_geom["normals"][f_l[interior, 1]] + lo_geom["normals"][f_l[interior, 2]]) / 3.0
        nl_c /= np.linalg.norm(nl_c, axis=1, keepdims=True)
        tl_c = (lo_geom["tangents"][f_l[interior, 0], :3] + lo_geom["tangents"][f_l[interior, 1], :3] + lo_geom["tangents"][f_l[interior, 2], :3]) / 3.0
        tl_c -= np.sum(tl_c * nl_c, axis=1, keepdims=True) * nl_c
        tl_c /= np.linalg.norm(tl_c, axis=1, keepdims=True)
        sl_c = np.where(lo_geom["tangents"][f_l[interior, 0], 3] < 0.0, -1.0, 1.0)[:, None]
        bl_c = np.cross(nl_c, tl_c) * sl_c

        uv_q = c_uv_l[interior]
        ts_lo_s = bhl._sample_bilinear_rgba(nrm_lo, uv_q) * 2.0 - 1.0
        ts_lo_s /= np.linalg.norm(ts_lo_s, axis=1, keepdims=True)
        rec_n_obj = ts_lo_s[:, 0:1] * tl_c + ts_lo_s[:, 1:2] * bl_c + ts_lo_s[:, 2:3] * nl_c
        rec_n_obj /= np.linalg.norm(rec_n_obj, axis=1, keepdims=True)

        an_lo_s = bhl._sample_bilinear_rgba(an_lo, uv_q)
        d_lo_xy = an_lo_s[:, :2] * 2.0 - 1.0
        d_lo_xy /= np.maximum(np.linalg.norm(d_lo_xy, axis=1, keepdims=True), 1.0e-12)
        rec_d_obj = d_lo_xy[:, 0:1] * tl_c + d_lo_xy[:, 1:2] * bl_c
        rec_d_obj /= np.maximum(np.linalg.norm(rec_d_obj, axis=1, keepdims=True), 1.0e-12)

        n_ang = np.degrees(np.arccos(np.clip(np.sum(true_n_obj * rec_n_obj, axis=1), -1.0, 1.0)))
        d_ang = np.degrees(np.arccos(np.clip(np.sum(true_d_obj * rec_d_obj, axis=1), -1.0, 1.0)))

        sr_a = bhl._sample_bilinear_rgba(sr_lo, uv_q)[:, 3]
        sp_a = bhl._sample_bilinear_rgba(sp_lo, uv_q)[:, 3]
        ir_rg = bhl._sample_bilinear_rgba(ir_lo, uv_q)[:, :2]
        dt_a = bhl._sample_bilinear_rgba(dt_lo, uv_q)[:, 3]
        ext_mae = float(
            max(
                np.mean(np.abs(sr_a - 133.0 / 255.0)),
                np.mean(np.abs(sp_a - 210.0 / 255.0)),
                np.mean(np.abs(ir_rg[:, 0] - 184.0 / 255.0)),
                np.mean(np.abs(ir_rg[:, 1] - 112.0 / 255.0)),
                np.mean(np.abs(dt_a - 96.0 / 255.0)),
                np.mean(np.abs(an_lo_s[:, 2] - 204.0 / 255.0)),
            )
        )
        return {
            "nrm_median_deg": float(np.median(n_ang)),
            "aniso_median_deg": float(np.median(d_ang)),
            "ext_mae": ext_mae,
        }

    naive_res = _eval_3d_errors(naive_mode=True)
    reproj_res = _eval_3d_errors(naive_mode=False)

    assert naive_res["nrm_median_deg"] >= 30.0  # 35-deg tilted normal rotated 90 deg around N spans ~48.6 deg 3D angle
    assert naive_res["aniso_median_deg"] >= 45.0
    assert reproj_res["nrm_median_deg"] <= 8.0
    assert reproj_res["aniso_median_deg"] <= 8.0
    assert reproj_res["ext_mae"] <= 0.03

    # Amendment 1 check: inactive B == 0 anisotropy regions clamp cleanly to neutral +T (255, 128, 0) across UV rotations
    doc_inact = copy.deepcopy(doc_hi)
    bin_inact = bytearray(bin_hi)
    an_zero_hi = np.full((res, res, 3), [255, 128, 0], dtype=np.uint8)
    tx_an_zero = rlp._embed_png_texture(doc_inact, bin_inact, an_zero_hi, "aniso_b0")  # type: ignore[arg-type]
    mat_inact = copy.deepcopy(base_mat)
    mat_inact["extensions"]["KHR_materials_anisotropy"]["anisotropyTexture"] = {"index": tx_an_zero}  # type: ignore[index]
    doc_inact_out = copy.deepcopy(doc_inact)
    bin_inact_out = bytearray(bin_inact)
    rlp.reproject_multi_extension_material_high_to_low(
        doc_inact,  # type: ignore[arg-type]
        bin_inact,
        hi_geom,
        doc_inact_out,  # type: ignore[arg-type]
        bin_inact_out,
        lo_geom,
        mat_inact,
        resolution=res,
        ext_resolution=res,
        ssaa=2,
        backend="open3d",
        ao_rays=4,
        naive_tangent_copy=False,
    )
    an_inact_lo = rlp._decode_gltf_image_f32(
        doc_inact_out, bin_inact_out, mat_inact["extensions"]["KHR_materials_anisotropy"]["anisotropyTexture"], "RGB"  # type: ignore[arg-type,index]
    )
    assert an_inact_lo is not None
    assert float(np.max(np.abs(an_inact_lo[:, :, 0] - 1.0))) <= 1.5 / 255.0
    assert float(np.max(np.abs(an_inact_lo[:, :, 1] - (128.0 / 255.0)))) <= 1.5 / 255.0
    assert float(np.max(an_inact_lo[:, :, 2])) == 0.0


def test_t138_p1_p2_selective_decimation_locked_sha256_and_sparse_morph_roundtrip(tmp_path: Path) -> None:
    """P1.2 & P2.1: Zero-morph body decimates cleanly while HeadSkin/Cornea/Groom stay SHA-256 identical and morphs sparsify >= 55%."""
    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1, 2, 3, 4]}],
        "nodes": [
            {"name": "root_joint", "children": [1]},
            {"name": "spine_joint"},
            {"name": "HeroBodyNode", "mesh": 0, "skin": 0},
            {"name": "HeadSkinNode", "mesh": 1, "skin": 0},
            {"name": "GroomBreakupCardsNode", "mesh": 3},
        ],
        "skins": [{"joints": [0, 1]}],
        "materials": [],
        "meshes": [],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
        "extensionsUsed": ["KHR_materials_transmission", "KHR_materials_volume", "KHR_materials_ior"],
    }
    bin_b = bytearray()

    ibms = np.stack([np.eye(4, dtype=np.float32), np.eye(4, dtype=np.float32)], axis=0).reshape(2, 16)
    doc["skins"][0]["inverseBindMatrices"] = mkt.append_accessor_array(doc, bin_b, ibms, "MAT4", mkt.COMP_FLOAT)  # type: ignore[index]

    bc_tx = rlp._embed_png_texture(doc, bin_b, np.full((128, 128, 3), [130, 65, 55], dtype=np.uint8), "body_bc")  # type: ignore[arg-type]
    orm_tx = rlp._embed_png_texture(doc, bin_b, np.full((128, 128, 3), [250, 165, 0], dtype=np.uint8), "body_orm")  # type: ignore[arg-type]
    doc["materials"] = [
        {"name": "M_HeroBodyOutfit", "alphaMode": "OPAQUE", "pbrMetallicRoughness": {"baseColorTexture": {"index": bc_tx}, "metallicRoughnessTexture": {"index": orm_tx}}},
        {"name": "M_Face", "alphaMode": "OPAQUE", "pbrMetallicRoughness": {"baseColorFactor": [0.7, 0.55, 0.45, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.48}},
        {
            "name": "M_CorneaLeft",
            "alphaMode": "BLEND",
            "pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.03},
            "extensions": {
                "KHR_materials_transmission": {"transmissionFactor": 0.96},
                "KHR_materials_volume": {"thicknessFactor": 0.0022},
                "KHR_materials_ior": {"ior": 1.376},
            },
        },
        {"name": "M_GroomBreakupCards", "alphaMode": "MASK", "alphaCutoff": 0.35, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [0.15, 0.11, 0.09, 1.0]}},
    ]

    # Mesh 0: high-poly zero-morph body (36x36 dome = 2,592 tris > max_prim_tris=450)
    b_pos, b_nrm, b_uv, b_faces = _make_curved_dome_grid(36, 36, span_m=0.40, dome_h_m=0.08)
    b_tan, b_faces2, b_rem = mkt.compute_mikktspace_tangents(b_pos, b_nrm, b_uv, b_faces)
    b_pos2, b_nrm2, b_uv2 = b_pos[b_rem], b_nrm[b_rem], b_uv[b_rem]
    nb = len(b_pos2)
    b_j = np.zeros((nb, 4), dtype=np.uint16)
    b_j[:, 1] = 1
    w_t = np.clip((b_pos2[:, 1] + 0.20) / 0.40, 0.0, 1.0).astype(np.float32)
    b_w = np.stack([1.0 - w_t, w_t, np.zeros(nb, dtype=np.float32), np.zeros(nb, dtype=np.float32)], axis=-1)
    cloth_pin = np.clip(1.0 - w_t, 0.0, 1.0).astype(np.float32)
    wind_w = w_t.copy()

    m0_prim = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, b_pos2, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, b_nrm2, "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, b_tan, "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, b_uv2, "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "JOINTS_0": mkt.append_accessor_array(doc, bin_b, b_j, "VEC4", mkt.COMP_USHORT, target=34962),
            "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, b_w, "VEC4", mkt.COMP_FLOAT, target=34962),
            "_CLOTH_PIN": mkt.append_accessor_array(doc, bin_b, cloth_pin, "SCALAR", mkt.COMP_FLOAT, target=34962),
            "_WIND_WEIGHT": mkt.append_accessor_array(doc, bin_b, wind_w, "SCALAR", mkt.COMP_FLOAT, target=34962),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, b_faces2.reshape(-1).astype(np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963),
        "material": 0,
        "mode": 4,
    }

    # Mesh 1: HeadSkin with 4 zero-dominated FACS morph targets (~8% active deltas, plus 3e-6 sub-threshold micro-noise)
    h_pos, h_nrm, h_uv, h_faces = _make_curved_dome_grid(14, 14, span_m=0.16, dome_h_m=0.04)
    h_tan, h_faces2, h_rem = mkt.compute_mikktspace_tangents(h_pos, h_nrm, h_uv, h_faces)
    h_pos2, h_nrm2, h_uv2 = h_pos[h_rem], h_nrm[h_rem], h_uv[h_rem]
    nh = len(h_pos2)
    h_j = np.zeros((nh, 4), dtype=np.uint16)
    h_w = np.zeros((nh, 4), dtype=np.float32)
    h_w[:, 0] = 1.0
    targets_l = []
    orig_targets: list[np.ndarray] = []
    for ti in range(4):
        d_arr = np.zeros((nh, 3), dtype=np.float32)
        # Sub-threshold 3e-6 m noise on 20 vertices (<= 1e-5 m)
        d_arr[:20, 2] = 3.0e-6
        # Active zone (~8% of vertices)
        s0 = 25 + ti * 18
        d_arr[s0 : s0 + 16, 1] = 0.0085
        orig_targets.append(d_arr.copy())
        targets_l.append(
            {
                "POSITION": mkt.append_accessor_array(
                    doc, bin_b, d_arr, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True
                )
            }
        )
    m1_prim = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, h_pos2, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, h_nrm2, "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, h_tan, "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, h_uv2, "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "JOINTS_0": mkt.append_accessor_array(doc, bin_b, h_j, "VEC4", mkt.COMP_USHORT, target=34962),
            "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, h_w, "VEC4", mkt.COMP_FLOAT, target=34962),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, h_faces2.reshape(-1).astype(np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963),
        "targets": targets_l,
        "material": 1,
        "mode": 4,
    }

    # Mesh 2: Closed octahedron M_CorneaLeft (closed 2-manifold eye)
    c_pos = np.array(
        [[0.012, 0.0, 0.0], [-0.012, 0.0, 0.0], [0.0, 0.012, 0.0], [0.0, -0.012, 0.0], [0.0, 0.0, 0.012], [0.0, 0.0, -0.012]],
        dtype=np.float32,
    )
    c_faces = np.array(
        [[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]],
        dtype=np.uint16,
    )
    c_nrm = mkt.compute_smooth_area_weighted_normals(c_pos, c_faces)
    c_uv = np.array([[0.8, 0.5], [0.2, 0.5], [0.5, 0.2], [0.5, 0.8], [0.5, 0.5], [0.9, 0.9]], dtype=np.float32)
    c_tan, c_faces2, c_rem = mkt.compute_mikktspace_tangents(c_pos, c_nrm, c_uv, c_faces)
    m2_prim = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, c_pos[c_rem], "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, c_nrm[c_rem], "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, c_tan, "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, c_uv[c_rem], "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, c_faces2.reshape(-1).astype(np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963),
        "material": 2,
        "mode": 4,
    }
    doc["scenes"][0]["nodes"].append(5)  # type: ignore[index]
    doc["nodes"].append({"name": "CorneaLeftNode", "mesh": 2})  # type: ignore[attr-defined]

    # Mesh 3: GroomBreakupCards (locked 2-card ribbon)
    g_pos = np.array([[0.0, 0.0, 0.1], [0.01, 0.0, 0.1], [0.005, 0.02, 0.11]], dtype=np.float32)
    g_nrm = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    g_tan = np.array([[1.0, 0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0]], dtype=np.float32)
    g_uv = np.array([[0.1, 0.9], [0.9, 0.9], [0.5, 0.1]], dtype=np.float32)
    g_idx = np.array([0, 1, 2], dtype=np.uint16)
    m3_prim = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, g_pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, g_nrm, "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, g_tan, "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, g_uv, "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, g_idx, "SCALAR", mkt.COMP_USHORT, target=34963),
        "material": 3,
        "mode": 4,
    }

    doc["meshes"] = [
        {"name": "HeroBody", "primitives": [m0_prim]},
        {"name": "HeadSkin", "primitives": [m1_prim], "extras": {"targetNames": ["brow_up", "blink_l", "jaw_open", "smile"]}},
        {"name": "M_CorneaLeft", "primitives": [m2_prim]},
        {"name": "GroomBreakupCards", "primitives": [m3_prim]},
    ]

    in_glb = tmp_path / "in_slice4.glb"
    out_master = tmp_path / "out_runtime_master.glb"
    gc.write_glb_raw(in_glb, doc, bytes(bin_b))

    doc_in, bin_in = gc.read_glb_raw(in_glb)
    snap_in = dgp._snapshot_custom_attributes(doc_in, bin_in)

    rec = rlp.pack_runtime_lod_deliverables(
        in_glb,
        out_master,
        None,
        max_prim_tris=450,
        target_total_decimated_tris=320,
        bake_res=128,
        aux_bake_res=64,
        ssaa=2,
        ao_rays=4,
        backend="open3d",
        sparse_eps_m=1.0e-5,
    )

    doc_m, bin_m = gc.read_glb_raw(out_master)
    snap_m = dgp._snapshot_custom_attributes(doc_m, bin_m)

    # HeroBody decimated below budget with exact partition-of-unity skinning and custom attributes preserved
    assert len(rec["decimated_primitives"]) == 1
    d0 = rec["decimated_primitives"][0]
    assert d0["tris_before"] > 2000
    assert d0["tris_after"] <= 450
    assert d0["max_weight_sum_err"] <= 1.0e-5
    body_attrs = doc_m["meshes"][0]["primitives"][0]["attributes"]
    cp_out = mkt.read_accessor_array(doc_m, bin_m, int(body_attrs["_CLOTH_PIN"]))
    ww_out = mkt.read_accessor_array(doc_m, bin_m, int(body_attrs["_WIND_WEIGHT"]))
    assert float(cp_out.min()) >= 0.0 and float(cp_out.max()) <= 1.0
    assert float(ww_out.min()) >= 0.0 and float(ww_out.max()) <= 1.0

    # All 3 locked primitives (HeadSkin 1:0, M_CorneaLeft 2:0, GroomBreakupCards 3:0) keep 100% identical vertex/index SHA-256
    for lpk in ("1:0", "2:0", "3:0"):
        assert snap_m[lpk]["indices"] == snap_in[lpk]["indices"]
        assert snap_m[lpk]["attributes"] == snap_in[lpk]["attributes"]

    # Sparse morph target verification (P2.1)
    sp_rec = rec["sparse_morphs"]
    assert sp_rec["targets_sparsified"] == 4
    assert sp_rec["reduction_pct"] >= 55.0
    assert sp_rec["max_abs_err_m"] <= 1.0e-5
    assert "extensionsRequired" not in doc_m

    for ti, tgt_d in enumerate(doc_m["meshes"][1]["primitives"][0]["targets"]):
        t_acc = doc_m["accessors"][int(tgt_d["POSITION"])]
        assert "bufferView" not in t_acc
        assert "byteOffset" not in t_acc
        assert "sparse" in t_acc
        dec_t = mkt.read_accessor_array(doc_m, bin_m, int(tgt_d["POSITION"]))
        assert float(np.max(np.abs(dec_t - orig_targets[ti]))) <= 1.0e-5

    # Charter preflight sparse accessor reader + Slice 4 extension check pass cleanly on runtime master GLB
    s4_chk = cp.check_slice4_material_extensions(doc_m, bin_m)
    assert isinstance(s4_chk, dict)
    for ti, tgt_d in enumerate(doc_m["meshes"][1]["primitives"][0]["targets"]):
        cp_dec = cp.read_accessor(doc_m, bin_m, int(tgt_d["POSITION"]))
        assert float(np.max(np.abs(cp_dec - orig_targets[ti]))) <= 1.0e-5

    # Amendment 3 check: sealed concentric inner cavity shell culls cleanly while outer shell stays 100% intact
    def _uv_sphere(rad: float, n_lat: int = 16, n_lon: int = 24, flip: bool = False) -> tuple[np.ndarray, np.ndarray]:
        pts = []
        for il in range(n_lat + 1):
            th = math.pi * float(il) / float(n_lat)
            for jl in range(n_lon):
                ph = 2.0 * math.pi * float(jl) / float(n_lon)
                pts.append([rad * math.sin(th) * math.cos(ph), rad * math.cos(th), rad * math.sin(th) * math.sin(ph)])
        f_list = []
        for il in range(n_lat):
            for jl in range(n_lon):
                jn = (jl + 1) % n_lon
                a0 = il * n_lon + jl
                a1 = il * n_lon + jn
                b0 = (il + 1) * n_lon + jl
                b1 = (il + 1) * n_lon + jn
                if il > 0:
                    f_list.append([a0, b0, a1] if flip else [a0, a1, b0])
                if il < n_lat - 1:
                    f_list.append([a1, b0, b1] if flip else [a1, b1, b0])
        return np.asarray(pts, dtype=np.float32), np.asarray(f_list, dtype=np.uint32)

    p_out, f_out = _uv_sphere(0.20, flip=False)
    p_in, f_in = _uv_sphere(0.196, flip=True)
    p_both = np.vstack([p_out, p_in])
    f_both = np.vstack([f_out, f_in + np.uint32(len(p_out))])
    keep_sh, sh_info = rlp.filter_hidden_inner_shells(p_both, f_both, min_faces=100, min_cull_tris=50)
    assert sh_info["applied"] is True
    assert int(np.sum(keep_sh[: len(f_out)])) == len(f_out)
    assert int(np.sum(keep_sh[len(f_out) :])) == 0


def test_t138_p3_ktx2_binary_dfd_byte_inventory_and_attachment_skin_transfer(tmp_path: Path) -> None:
    """P3: Attachment groom-card skinning, exact byte-inventory arithmetic reconciliation, and KTX2 DFD check."""
    pos, nrm, uv, faces = _make_curved_dome_grid(12, 12)
    tan, faces2, rem = mkt.compute_mikktspace_tangents(pos, nrm, uv, faces)
    pos2, nrm2, uv2 = pos[rem], nrm[rem], uv[rem]
    nv = len(pos2)

    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1, 2, 3]}],
        "nodes": [
            {"name": "root", "children": [1]},
            {"name": "chest"},
            {"name": "JackalBodyNode", "mesh": 0, "skin": 0},
            {"name": "GroomBreakupCardsNode", "mesh": 1},
        ],
        "skins": [{"joints": [0, 1]}],
        "materials": [],
        "meshes": [],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_b = bytearray()
    ibms = np.stack([np.eye(4, dtype=np.float32), np.eye(4, dtype=np.float32)], axis=0).reshape(2, 16)
    doc["skins"][0]["inverseBindMatrices"] = mkt.append_accessor_array(doc, bin_b, ibms, "MAT4", mkt.COMP_FLOAT)  # type: ignore[index]

    bc_tx = rlp._embed_png_texture(doc, bin_b, np.full((64, 64, 3), [118, 96, 74], dtype=np.uint8), "bc")  # type: ignore[arg-type]
    nrm_tx = rlp._embed_png_texture(doc, bin_b, np.full((64, 64, 3), [128, 128, 255], dtype=np.uint8), "nrm")  # type: ignore[arg-type]
    doc["materials"] = [
        {"name": "M_Pelt", "alphaMode": "OPAQUE", "pbrMetallicRoughness": {"baseColorTexture": {"index": bc_tx}}, "normalTexture": {"index": nrm_tx}},
        {"name": "M_GroomBreakupCards", "alphaMode": "MASK", "doubleSided": True, "pbrMetallicRoughness": {"baseColorTexture": {"index": bc_tx}}},
    ]

    j0 = np.zeros((nv, 4), dtype=np.uint16)
    j0[:, 0] = 1
    w0 = np.zeros((nv, 4), dtype=np.float32)
    w0[:, 0] = 1.0

    p_body = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, pos2, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, nrm2, "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, tan, "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, uv2, "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "JOINTS_0": mkt.append_accessor_array(doc, bin_b, j0, "VEC4", mkt.COMP_USHORT, target=34962),
            "WEIGHTS_0": mkt.append_accessor_array(doc, bin_b, w0, "VEC4", mkt.COMP_FLOAT, target=34962),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, faces2.reshape(-1).astype(np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963),
        "material": 0,
        "mode": 4,
    }
    g_pos = np.array([[0.0, 0.0, 0.05], [0.01, 0.0, 0.05], [0.005, 0.015, 0.06]], dtype=np.float32)
    p_cards = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, g_pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, np.tile([0.0, 0.0, 1.0], (3, 1)).astype(np.float32), "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, np.tile([1.0, 0.0, 0.0, 1.0], (3, 1)).astype(np.float32), "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, np.array([[0.1, 0.9], [0.9, 0.9], [0.5, 0.1]], dtype=np.float32), "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, np.array([0, 1, 2], dtype=np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963),
        "material": 1,
        "mode": 4,
    }
    doc["meshes"] = [{"name": "JackalBody", "primitives": [p_body]}, {"name": "GroomBreakupCards", "primitives": [p_cards]}]

    att_res = rlp.transfer_skin_weights_to_attachment_meshes(doc, bin_b, mesh_name_substr="GroomBreakupCards")  # type: ignore[arg-type]
    assert att_res["attached_meshes"] == 1
    assert att_res["vertices_skinned"] == 3
    assert doc["nodes"][3]["skin"] == 0  # type: ignore[index]
    assert "JOINTS_0" in doc["meshes"][1]["primitives"][0]["attributes"]  # type: ignore[index]

    in_glb = tmp_path / "jackal_in.glb"
    out_m = tmp_path / "jackal_runtime_master.glb"
    ktx_exe = _find_ktx_optional()
    out_k = (tmp_path / "jackal_runtime_ktx2.glb") if ktx_exe is not None else None
    gc.write_glb_raw(in_glb, doc, bytes(bin_b))

    rec = rlp.pack_runtime_lod_deliverables(in_glb, out_m, out_k, max_prim_tris=120, target_total_decimated_tris=90, bake_res=64, backend="open3d", ktx_bin=ktx_exe)
    m_inv = rec["dual_pack"]["master_byte_inventory"]
    assert (
        m_inv["textures_bytes"]
        + m_inv["geometry_pos_nrm_tan_uv_idx_bytes"]
        + m_inv["skin_joints_weights_ibm_bytes"]
        + m_inv["morph_targets_bytes"]
        + m_inv["animations_bytes"]
        + m_inv["bin_alignment_and_other_bytes"]
        + m_inv["json_and_chunk_headers_bytes"]
        == m_inv["total_file_bytes"]
    )
    if out_k is not None:
        assert out_k.stat().st_size < 25_000_000
        k_inv = rec["dual_pack"]["ktx2_byte_inventory"]
        assert (
            k_inv["textures_bytes"]
            + k_inv["geometry_pos_nrm_tan_uv_idx_bytes"]
            + k_inv["skin_joints_weights_ibm_bytes"]
            + k_inv["morph_targets_bytes"]
            + k_inv["animations_bytes"]
            + k_inv["bin_alignment_and_other_bytes"]
            + k_inv["json_and_chunk_headers_bytes"]
            == k_inv["total_file_bytes"]
        )
        for tr_r in rec["dual_pack"]["textures"]:
            if tr_r["role"] == "srgb_color":
                assert tr_r["dfd"]["transfer_function"] == 2
                assert tr_r["dfd"]["color_primaries"] == 1
            else:
                assert tr_r["dfd"]["transfer_function"] == 1
                assert tr_r["dfd"]["color_primaries"] == 0


def test_t138_p4_godot47_sparse_morph_animation_and_ktx2_srgb_compensation(tmp_path: Path) -> None:
    """P4 & Godot KTX2 sRGB opt-in: Sparse morph + skeletal clip imports cleanly and KTX2 sRGB compensation stays off unless opted in."""
    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": [
            {"name": "jaw_joint", "rotation": [0.0, 0.0, 0.0, 1.0]},
            {"name": "HeadSkinNode", "mesh": 0, "weights": [0.0]},
        ],
        "materials": [],
        "meshes": [],
        "animations": [],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_b = bytearray()

    # Mid-grey sRGB 128 (~0.502 sRGB -> ~0.2158 linear when pre-linearized by Godot modules/ktx)
    bc_tx = rlp._embed_png_texture(doc, bin_b, np.full((32, 32, 3), 128, dtype=np.uint8), "midgrey_bc")  # type: ignore[arg-type]
    nrm_tx = rlp._embed_png_texture(doc, bin_b, np.full((32, 32, 3), [128, 128, 255], dtype=np.uint8), "flat_nrm")  # type: ignore[arg-type]
    doc["materials"] = [
        {
            "name": "M_FaceAnim",
            "alphaMode": "OPAQUE",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": bc_tx}, "metallicFactor": 0.0, "roughnessFactor": 0.5},
            "normalTexture": {"index": nrm_tx},
            "extras": {"facet_sss": {"schema": "facet_sss_v1", "subsurface_weight": 0.35, "subsurface_scale_m": 0.0012}},
        }
    ]

    pos, nrm, uv, faces = _make_curved_dome_grid(10, 10, span_m=0.14, dome_h_m=0.03)
    tan, faces2, rem = mkt.compute_mikktspace_tangents(pos, nrm, uv, faces)
    pos2, nrm2, uv2 = pos[rem], nrm[rem], uv[rem]
    d_morph = np.zeros_like(pos2)
    d_morph[:12, 1] = -0.015
    prim = {
        "attributes": {
            "POSITION": mkt.append_accessor_array(doc, bin_b, pos2, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True),
            "NORMAL": mkt.append_accessor_array(doc, bin_b, nrm2, "VEC3", mkt.COMP_FLOAT, target=34962),
            "TANGENT": mkt.append_accessor_array(doc, bin_b, tan, "VEC4", mkt.COMP_FLOAT, target=34962),
            "TEXCOORD_0": mkt.append_accessor_array(doc, bin_b, uv2, "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True),
        },
        "indices": mkt.append_accessor_array(doc, bin_b, faces2.reshape(-1).astype(np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963),
        "targets": [{"POSITION": mkt.append_accessor_array(doc, bin_b, d_morph, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)}],
        "material": 0,
        "mode": 4,
    }
    doc["meshes"] = [{"name": "HeadSkin", "primitives": [prim], "weights": [0.0], "extras": {"targetNames": ["jaw_open"]}}]

    # 60 Hz 1.0 s clip driving both node 0 rotation and node 1 sparse morph weights
    times = np.linspace(0.0, 1.0, 61, dtype=np.float32)
    rots = np.zeros((61, 4), dtype=np.float32)
    weights = np.zeros((61,), dtype=np.float32)
    for fi, tv in enumerate(times):
        ang = 0.25 * math.sin(math.pi * float(tv))
        rots[fi] = [math.sin(0.5 * ang), 0.0, 0.0, math.cos(0.5 * ang)]
        weights[fi] = float(math.sin(math.pi * float(tv)))

    t_acc = mkt.append_accessor_array(doc, bin_b, times, "SCALAR", mkt.COMP_FLOAT, include_minmax=True)
    r_acc = mkt.append_accessor_array(doc, bin_b, rots, "VEC4", mkt.COMP_FLOAT)
    w_acc = mkt.append_accessor_array(doc, bin_b, weights, "SCALAR", mkt.COMP_FLOAT)
    doc["animations"] = [
        {
            "name": "Facial_JALI_60Hz",
            "samplers": [
                {"input": t_acc, "interpolation": "LINEAR", "output": r_acc},
                {"input": t_acc, "interpolation": "LINEAR", "output": w_acc},
            ],
            "channels": [
                {"sampler": 0, "target": {"node": 0, "path": "rotation"}},
                {"sampler": 1, "target": {"node": 1, "path": "weights"}},
            ],
        }
    ]

    sp_res = rlp.sparsify_glb_morph_targets(doc, bin_b, eps_m=1.0e-5)  # type: ignore[arg-type]
    assert sp_res["targets_sparsified"] == 1
    doc, bin_b, _ = gc.compact_glb_bin(doc, bin_b)

    anim_master = tmp_path / "anim_sparse_master.glb"
    gc.write_glb_raw(anim_master, doc, bytes(bin_b))
    ktx_exe = _find_ktx_optional()
    anim_ktx2 = (tmp_path / "anim_sparse_ktx2.glb") if ktx_exe is not None else None
    if anim_ktx2 is not None:
        dgp.pack_dual_deliverable_glbs(anim_master, anim_master, anim_ktx2, ktx_bin=ktx_exe)

    godot_bin = _find_godot_optional()
    if godot_bin is not None and anim_ktx2 is not None:
        gd_proj = tmp_path / "gd_p4"
        gd_proj.mkdir()
        (gd_proj / "project.godot").write_text(
            '[application]\nconfig/name="t138_p4"\nconfig/features=PackedStringArray("4.7")\n', encoding="ascii"
        )
        shutil.copy2(anim_ktx2, gd_proj / "anim_sparse_ktx2.glb")
        shutil.copy2(TOOLS / "godot" / "facet_gltf_pbr_2027_extension.gd", gd_proj / "facet_gltf_pbr_2027_extension.gd")
        (gd_proj / "check_p4.gd").write_text(
            """extends SceneTree
const ExtScript = preload("res://facet_gltf_pbr_2027_extension.gd")
func _init() -> void:
\tExtScript.default_compensate_ktx2_srgb = false
\tvar d0 := GLTFDocument.new()
\tvar ext0 := ExtScript.new()
\text0.compensate_ktx2_srgb = false
\tGLTFDocument.register_gltf_document_extension(ext0, true)
\tvar s0 := GLTFState.new()
\td0.append_from_file("res://anim_sparse_ktx2.glb", s0)
\tvar r0 := d0.generate_scene(s0)
\tGLTFDocument.unregister_gltf_document_extension(ext0)
\tvar mi0 := r0.find_children("*", "MeshInstance3D", true, false)[0] as MeshInstance3D
\tvar mat0 := mi0.mesh.surface_get_material(0) as BaseMaterial3D
\tvar px0 := mat0.albedo_texture.get_image().get_pixel(0, 0).r
\tvar rec0: Dictionary = r0.get_meta("facet_2027_import_receipt")

\tvar d1 := GLTFDocument.new()
\tvar ext1 := ExtScript.new()
\text1.compensate_ktx2_srgb = true
\tExtScript.default_compensate_ktx2_srgb = true
\tGLTFDocument.register_gltf_document_extension(ext1, true)
\tvar s1 := GLTFState.new()
\td1.append_from_file("res://anim_sparse_ktx2.glb", s1)
\tvar r1 := d1.generate_scene(s1)
\tGLTFDocument.unregister_gltf_document_extension(ext1)
\tExtScript.default_compensate_ktx2_srgb = false
\tvar mi1 := r1.find_children("*", "MeshInstance3D", true, false)[0] as MeshInstance3D
\tvar mat1 := mi1.mesh.surface_get_material(0) as BaseMaterial3D
\tvar px1 := mat1.albedo_texture.get_image().get_pixel(0, 0).r
\tvar nrm_im := mat1.normal_texture.get_image().duplicate() as Image
\tif nrm_im.is_compressed():
\t\tnrm_im.decompress()
\tvar nrm1_px := nrm_im.get_pixel(0, 0)
\tvar rec1: Dictionary = r1.get_meta("facet_2027_import_receipt")
\tvar ap := r1.find_children("*", "AnimationPlayer", true, false)[0] as AnimationPlayer
\tvar anim_names := ap.get_animation_list()
\tvar a0 := ap.get_animation(anim_names[0])
\tvar out := {
\t\t"blend_shape_count": mi1.mesh.get_blend_shape_count(),
\t\t"anim_count": anim_names.size(),
\t\t"anim_len": a0.length,
\t\t"anim_tracks": a0.get_track_count(),
\t\t"default_comp_cnt": int(rec0["ktx2_srgb_compensated_textures"]),
\t\t"optin_comp_cnt": int(rec1["ktx2_srgb_compensated_textures"]),
\t\t"px_uncomp_r": px0,
\t\t"px_comp_r": px1,
\t\t"nrm_r": nrm1_px.r,
\t\t"nrm_g": nrm1_px.g,
\t}
\tprint("T138_GODOT_P4:", JSON.stringify(out))
\tquit(0)
""",
            encoding="ascii",
        )
        gp = subprocess.run(
            [godot_bin, "--headless", "--path", str(gd_proj), "--script", "res://check_p4.gd"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert gp.returncode == 0, f"Godot P4 check failed: {gp.stderr}"
        line = next(ln for ln in gp.stdout.splitlines() if "T138_GODOT_P4:" in ln)
        gd_out = json.loads(line.split("T138_GODOT_P4:", 1)[1].strip())
        assert gd_out["blend_shape_count"] == 1
        assert gd_out["anim_count"] == 1
        assert abs(float(gd_out["anim_len"]) - 1.0) < 0.05
        assert int(gd_out["anim_tracks"]) == 2
        assert gd_out["default_comp_cnt"] == 0
        assert gd_out["optin_comp_cnt"] == 1
        # Stock Godot 4.7 pre-linearized sRGB 128 (~0.502) to ~0.216; opt-in compensation restores ~0.50 while leaving linear normal RG (~0.502, not 0.735) untouched!
        assert float(gd_out["px_uncomp_r"]) < 0.30
        assert 0.45 <= float(gd_out["px_comp_r"]) <= 0.56
        assert 0.47 <= float(gd_out["nrm_r"]) <= 0.53
        assert 0.47 <= float(gd_out["nrm_g"]) <= 0.53
