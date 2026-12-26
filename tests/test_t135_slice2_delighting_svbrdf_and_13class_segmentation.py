"""T135 - Slice 2 (E76): Conductor-aware guided delighting, SVBRDF fusion, 13-class 3D material segmentation, and D1-D4 PBR diagnostics."""

from __future__ import annotations

import ast
import io
import json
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

import albedo_delight as ad  # noqa: E402
import charter_preflight as cp  # noqa: E402
import glb_compact as gc  # noqa: E402
import intrinsic_svbrdf_fuse as isf  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402
import segment_3d_materials as s3m  # noqa: E402


def _srgb_u8_to_cielab(rgb_u8: np.ndarray) -> np.ndarray:
    lin = gc.srgb_to_linear(rgb_u8.astype(np.float64) / 255.0)
    return s3m._srgb_to_lab(lin)


def _append_png(doc: dict, bin_b: bytearray, arr_u8: np.ndarray, name: str) -> int:
    buf = io.BytesIO()
    mode = "RGBA" if (arr_u8.ndim == 3 and arr_u8.shape[2] == 4) else "RGB"
    Image.fromarray(arr_u8, mode=mode).save(buf, format="PNG")
    raw = buf.getvalue()
    pad = (4 - (len(bin_b) % 4)) % 4
    if pad:
        bin_b.extend(b"\x00" * pad)
    off = len(bin_b)
    bin_b.extend(raw)
    bvs = doc.setdefault("bufferViews", [])
    bv_i = len(bvs)
    bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw)})
    imgs = doc.setdefault("images", [])
    im_i = len(imgs)
    imgs.append({"bufferView": bv_i, "mimeType": "image/png", "name": name})
    doc.setdefault("buffers", [{"byteLength": 0}])[0]["byteLength"] = len(bin_b)
    return im_i


def _build_textured_glb(
    out_path: Path,
    prims: list[dict],
    materials: list[dict],
    textures_u8: list[tuple[str, np.ndarray]],
    *,
    extras: dict | None = None,
) -> Path:
    doc: dict = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": []}],
        "nodes": [],
        "meshes": [],
        "materials": materials,
        "textures": [],
        "images": [],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    if extras:
        doc["asset"]["extras"] = extras
    bin_b = bytearray()

    for nm, arr in textures_u8:
        im_i = _append_png(doc, bin_b, arr, nm)
        doc["textures"].append({"source": im_i, "name": nm})

    for pi, pr in enumerate(prims):
        pos = np.asarray(pr["pos"], dtype=np.float32)
        faces = np.asarray(pr["faces"], dtype=np.uint32)
        pa = mkt.append_accessor_array(doc, bin_b, pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
        ia = mkt.append_accessor_array(doc, bin_b, faces.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963)
        attrs = {"POSITION": pa}
        if "nrm" in pr:
            na = mkt.append_accessor_array(doc, bin_b, np.asarray(pr["nrm"], dtype=np.float32), "VEC3", mkt.COMP_FLOAT, target=34962)
            attrs["NORMAL"] = na
        if "uv" in pr:
            ua = mkt.append_accessor_array(doc, bin_b, np.asarray(pr["uv"], dtype=np.float32), "VEC2", mkt.COMP_FLOAT, target=34962)
            attrs["TEXCOORD_0"] = ua
        mesh_idx = len(doc["meshes"])
        doc["meshes"].append(
            {
                "name": str(pr.get("mesh_name") or f"mesh_{pi}"),
                "primitives": [{"attributes": attrs, "indices": ia, "material": int(pr.get("material", 0)), "mode": 4}],
            }
        )
        node_idx = len(doc["nodes"])
        doc["nodes"].append({"name": str(pr.get("node_name") or f"node_{pi}"), "mesh": mesh_idx})
        doc["scenes"][0]["nodes"].append(node_idx)

    # Add grounded _COL box so environment_prop preflight passes
    col_v = np.array(
        [
            [-0.5, 0.0, -0.5],
            [0.5, 0.0, -0.5],
            [0.5, 1.0, -0.5],
            [-0.5, 1.0, -0.5],
            [-0.5, 0.0, 0.5],
            [0.5, 0.0, 0.5],
            [0.5, 1.0, 0.5],
            [-0.5, 1.0, 0.5],
        ],
        dtype=np.float32,
    )
    col_f = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.uint32,
    )
    cpa = mkt.append_accessor_array(doc, bin_b, col_v, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    cia = mkt.append_accessor_array(doc, bin_b, col_f.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963)
    cm_i = len(doc["meshes"])
    doc["meshes"].append({"name": "box_COL", "primitives": [{"attributes": {"POSITION": cpa}, "indices": cia, "mode": 4}]})
    cn_i = len(doc["nodes"])
    doc["nodes"].append({"name": "box_COL", "mesh": cm_i})
    doc["scenes"][0]["nodes"].append(cn_i)

    gc.write_glb_raw(out_path, doc, bytes(bin_b))
    return out_path


def test_t135_hygiene_ascii_no_bare_asserts_no_banned_words() -> None:
    word_re = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)
    for rel in (
        "tools/intrinsic_svbrdf_fuse.py",
        "tools/segment_3d_materials.py",
        "tools/charter_preflight.py",
    ):
        p = REPO / rel
        raw = p.read_bytes()
        assert all(b < 128 for b in raw), f"Non-ASCII byte in {rel}"
        txt = raw.decode("ascii")
        py_compile.compile(str(p), doraise=True)
        m = word_re.search(txt)
        assert m is None, f"Banned word {m.group(0)!r} in {rel}"
        tree = ast.parse(txt, filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                assert "ANDON" not in msg_src, f"Bare assert ANDON in {rel}"


def test_t135_p1_conductor_f0_preservation_vs_dielectric_shadow_and_glare_removal() -> None:
    """P1 test: A0 compresses/shifts gold conductor F0 (> 4.5 dE), while A1 keeps gold <= 2.0 dE and cuts dielectric shadow std >= 35%."""
    h, w = 128, 128
    yy, xx = np.indices((h, w), dtype=np.float64)

    # Top 96 rows: shadowed dielectric crimson cloth (base F0 = [0.28, 0.08, 0.09] linear)
    # Bottom 32 rows: polished gold conductor trim (true unlit F0 = [0.96, 0.74, 0.31] linear, metallic = 0.95)
    gt_lin = np.zeros((h, w, 3), dtype=np.float64)
    gt_lin[:96, :, :] = np.array([0.28, 0.08, 0.09])
    gt_lin[96:, :, :] = np.array([0.96, 0.74, 0.31])

    metal = np.zeros((h, w), dtype=np.float64)
    metal[96:, :] = 0.95

    # Smooth directional shadow + AO ramp across X (0.52 -> 1.48, median ~ 1.0)
    shade_x = 0.52 + 0.96 * (xx / float(w - 1))
    lit_lin = gt_lin.copy()
    lit_lin[:96, :, :] = np.clip(gt_lin[:96, :, :] * shade_x[:96, :, None], 0.0, 1.0)
    # Add an achromatic dielectric specular hotspot blob in the upper dielectric region
    hotspot = ((xx - 88.0) ** 2 + (yy - 44.0) ** 2) <= 36.0
    lit_lin[hotspot] = np.array([0.93, 0.92, 0.91])

    # Gold conductor carries bright directional gold reflection lobe (0.86..1.04x around F0)
    gold_lobe = 0.88 + 0.16 * np.sin(np.pi * xx / float(w - 1))
    lit_lin[96:, :, :] = np.clip(gt_lin[96:, :, :] * gold_lobe[96:, :, None], 0.0, 1.0)

    lit_u8 = np.clip(np.round(gc.linear_to_srgb(lit_lin) * 255.0), 0, 255).astype(np.uint8)
    gt_u8 = np.clip(np.round(gc.linear_to_srgb(gt_lin) * 255.0), 0, 255).astype(np.uint8)
    ao_01 = np.clip(shade_x / 1.48, 0.15, 1.0)

    # Arm A0: conductor-blind Gaussian delighter (highlight_knee=0.82 rolls off bright gold!)
    a0_u8, _, _ = ad.delight_rgb_array(lit_u8, sigma_frac=0.06, strength=0.65, highlight_knee=0.82)
    # Arm A1: Slice 2 conductor-aware guided delighter
    a1_u8, _s_m, _w_u, a1_stats = isf.delight_conductor_aware(
        lit_u8, metallic_01=metal, ao_01=ao_01, preset="auto_2027"
    )

    lab_gt_gold = _srgb_u8_to_cielab(gt_u8[100:124, 8:120])
    lab_a0_gold = _srgb_u8_to_cielab(a0_u8[100:124, 8:120])
    lab_a1_gold = _srgb_u8_to_cielab(a1_u8[100:124, 8:120])

    de_a0_gold = float(np.mean(np.linalg.norm(lab_a0_gold - lab_gt_gold, axis=-1)))
    de_a1_gold = float(np.mean(np.linalg.norm(lab_a1_gold - lab_gt_gold, axis=-1)))

    assert de_a0_gold > 4.5, f"Expected A0 conductor-blind gold shift > 4.5 dE, got {de_a0_gold:.3f}"
    assert de_a1_gold <= 2.0, f"Expected A1 conductor-aware gold shift <= 2.0 dE, got {de_a1_gold:.3f}"

    # Fixed-denominator dielectric shadow std drop >= 35% + glare repair
    diel_mask = np.zeros((h, w), dtype=bool)
    diel_mask[8:88, 8:120] = True
    y_before = isf.compute_linear_luma(gc.srgb_to_linear(lit_u8.astype(np.float64) / 255.0))
    y_a1 = isf.compute_linear_luma(gc.srgb_to_linear(a1_u8.astype(np.float64) / 255.0))
    std_drop_frac = 1.0 - (float(np.std(y_a1[diel_mask])) / float(np.std(y_before[diel_mask])))
    assert std_drop_frac >= 0.35, f"Expected >= 35% dielectric luma std drop, got {std_drop_frac:.3f}"
    assert a1_stats["dielectric_glare_texels_repaired"] > 0

    # E76.1 corrective arm checks:
    # 1. Selective blackened-steel cuff island (<45% high-M coverage) is preserved, whereas >=45% O-Voxel saturation is damped
    sel_m = np.zeros((32, 32), dtype=np.float64)
    sel_m[:8, :12] = 0.92  # 9.375% selective steel cuff island
    matte_r = np.full((32, 32), 0.86, dtype=np.float64)
    dark_y = np.full((32, 32), 0.022, dtype=np.float64)
    kept_sel = isf.debias_ovoxel_pseudo_metallic(sel_m, matte_r, dark_y, valid_mask=np.ones((32, 32), dtype=bool))
    assert float(np.min(kept_sel[:8, :12])) >= 0.90

    ovox_m = np.full((32, 32), 0.92, dtype=np.float64)
    ovox_m[28:, :] = 0.0  # 87.5% global O-Voxel pseudo-metallic collapse
    damped_ovox = isf.debias_ovoxel_pseudo_metallic(ovox_m, matte_r, dark_y, valid_mask=np.ones((32, 32), dtype=bool))
    assert float(np.median(damped_ovox[:28, :])) < 0.15

    # 2. Non-chalk dielectric roughness floor leaves authored R=0.50 (128) un-lifted while flooring plastic R=0.04 (10) to 0.28 (71)
    orm_t = np.zeros((16, 16, 3), dtype=np.uint8)
    orm_t[:, :8, 1] = 10
    orm_t[:, 8:, 1] = 128
    orm_ref, _ = isf.refine_svbrdf_orm(orm_t, min_dielectric_roughness=0.28)
    assert int(np.median(orm_ref[:, :8, 1])) == 71
    assert int(np.median(orm_ref[:, 8:, 1])) == 128


def test_t135_p3_guided_filter_step_boundary_zero_halo_vs_gaussian() -> None:
    """P3 test: 1-px step between dark wool (0.04) and fair skin (0.36) under 0.65 -> 1.35 ramp."""
    h, w = 128, 128
    _yy, xx = np.indices((h, w), dtype=np.float64)
    gt_y = np.where(xx < 64, 0.04, 0.36)
    gt_lin = np.stack([gt_y, gt_y * 0.95, gt_y * 0.90], axis=-1)
    illum = 0.65 + 0.70 * (xx / float(w - 1))
    lit_lin = np.clip(gt_lin * illum[..., None], 0.0, 1.0)
    lit_u8 = np.clip(np.round(gc.linear_to_srgb(lit_lin) * 255.0), 0, 255).astype(np.uint8)

    a0_u8, _, _ = ad.delight_rgb_array(lit_u8, sigma_frac=0.06, strength=0.65, highlight_knee=0.82)
    a1_u8, _, _, _ = isf.delight_conductor_aware(lit_u8, preset="auto_2027")

    y_a0 = isf.compute_linear_luma(gc.srgb_to_linear(a0_u8.astype(np.float64) / 255.0))
    y_a1 = isf.compute_linear_luma(gc.srgb_to_linear(a1_u8.astype(np.float64) / 255.0))

    # Measure boundary halo overshoot within 8 px of seam x=64 relative to interior plateau median
    a0_right_med = float(np.median(y_a0[:, 88:120]))
    a0_seam_band = y_a0[:, 64:72]
    a0_overshoot = float(np.max(np.abs(a0_seam_band - a0_right_med)))

    a1_right_med = float(np.median(y_a1[:, 88:120]))
    a1_left_med = float(np.median(y_a1[:, 8:40]))
    a1_overshoot = max(
        float(np.max(np.abs(y_a1[:, 64:72] - a1_right_med))),
        float(np.max(np.abs(y_a1[:, 56:64] - a1_left_med))),
    )

    assert a0_overshoot > 0.045, f"Expected A0 Gaussian seam halo > 0.045, got {a0_overshoot:.4f}"
    assert a1_overshoot <= 0.012, f"Expected A1 guided seam halo <= 0.012, got {a1_overshoot:.4f}"


def test_t135_p4_13class_segmentation_anatomical_prebinding_double_wall_and_overrides(tmp_path: Path) -> None:
    """P4 test: double-wall outer crimson velvet_wool vs inner charcoal silk_anisotropic (>= 95% purity), cornea vs iris, overrides, and unknown fallback."""
    # Build a 5 mm back-to-back double-walled coat quad grid (8x8 quads per wall = 128 tris outer + 128 tris inner)
    nx, ny = 9, 9
    xs = np.linspace(-0.25, 0.25, nx)
    ys = np.linspace(0.20, 0.80, ny)

    def _make_wall(z_val: float, outward_plus_z: bool, u_lo: float, u_hi: float):
        v_list, n_list, uv_list, f_list = [], [], [], []
        nz = 1.0 if outward_plus_z else -1.0
        for iy, yv in enumerate(ys):
            for ix, xv in enumerate(xs):
                v_list.append([xv, yv, z_val])
                n_list.append([0.0, 0.0, nz])
                u = u_lo + (u_hi - u_lo) * (ix / float(nx - 1))
                v = iy / float(ny - 1)
                uv_list.append([u, v])
        for iy in range(ny - 1):
            for ix in range(nx - 1):
                a = iy * nx + ix
                b = a + 1
                c = a + nx + 1
                d = a + nx
                if outward_plus_z:
                    f_list.extend([[a, b, c], [a, c, d]])
                else:
                    f_list.extend([[a, c, b], [a, d, c]])
        return (
            np.asarray(v_list, dtype=np.float32),
            np.asarray(n_list, dtype=np.float32),
            np.asarray(uv_list, dtype=np.float32),
            np.asarray(f_list, dtype=np.uint32),
        )

    vo, no, uvo, fo = _make_wall(0.0025, True, 0.05, 0.45)
    vi, ni, uvi, fi = _make_wall(-0.0025, False, 0.55, 0.95)
    coat_v = np.vstack([vo, vi])
    coat_n = np.vstack([no, ni])
    coat_uv = np.vstack([uvo, uvi])
    coat_f = np.vstack([fo, fi + len(vo)])

    # Left half of atlas: rich crimson wool (roughness=0.78, metallic=0.0)
    # Right half of atlas: smooth charcoal-violet silk lining (roughness=0.22, metallic=0.0)
    alb = np.zeros((64, 64, 3), dtype=np.uint8)
    alb[:, :32] = [178, 34, 48]
    alb[:, 32:] = [74, 64, 88]
    orm = np.zeros((64, 64, 3), dtype=np.uint8)
    orm[:, :32] = [245, 200, 0]
    orm[:, 32:] = [235, 56, 0]

    # Add transmissive cornea quad, opaque iris/sclera quad, and ultra-dark ambiguous quad (`unknown` fallback)
    q_pos = np.array([[-0.04, 0.90, 0.05], [0.04, 0.90, 0.05], [0.04, 0.96, 0.05], [-0.04, 0.96, 0.05]], dtype=np.float32)
    q_uv = np.array([[0.1, 0.1], [0.4, 0.1], [0.4, 0.4], [0.1, 0.4]], dtype=np.float32)
    q_f = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)

    dark_alb = np.full((16, 16, 3), 6, dtype=np.uint8)
    dark_orm = np.full((16, 16, 3), [200, 160, 0], dtype=np.uint8)

    glb_in = _build_textured_glb(
        tmp_path / "double_wall_hero.glb",
        [
            {"mesh_name": "garment_shell", "pos": coat_v, "nrm": coat_n, "uv": coat_uv, "faces": coat_f, "material": 0},
            {"mesh_name": "eye_cornea_mesh", "pos": q_pos, "uv": q_uv, "faces": q_f, "material": 1},
            {"mesh_name": "eye_l_mesh", "pos": q_pos - np.array([0.0, 0.0, 0.01], dtype=np.float32), "uv": q_uv, "faces": q_f, "material": 2},
            {"mesh_name": "mystery_patch", "pos": q_pos - np.array([0.0, 0.85, 0.0], dtype=np.float32), "uv": q_uv, "faces": q_f, "material": 3},
        ],
        [
            {
                "name": "garment_mat",
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}, "metallicFactor": 1.0, "roughnessFactor": 1.0},
            },
            {
                "name": "cornea_mat",
                "pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "roughnessFactor": 0.04, "metallicFactor": 0.0},
                "extensions": {"KHR_materials_transmission": {"transmissionFactor": 0.92}},
            },
            {
                "name": "eye_sclera_mat",
                "pbrMetallicRoughness": {"baseColorFactor": [0.92, 0.92, 0.94, 1.0], "roughnessFactor": 0.25, "metallicFactor": 0.0},
            },
            {
                "name": "unlabeled_pitch",
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 2}, "metallicRoughnessTexture": {"index": 3}, "metallicFactor": 1.0, "roughnessFactor": 1.0},
            },
        ],
        [("coat_alb", alb), ("coat_orm", orm), ("dark_alb", dark_alb), ("dark_orm", dark_orm)],
    )

    conf_png = tmp_path / "uv_conf.png"
    out_seg = tmp_path / "segmented.glb"
    rep = s3m.segment_glb_materials(
        glb_in,
        out_seg,
        archetype="hero_face_hands",
        confidence_png=conf_png,
    )
    assert conf_png.is_file()
    assert rep["double_wall_pairs_isolated"] > 0

    by_mesh = {p["mesh_name"]: p for p in rep["primitives"]}
    # Outer 128 tris -> velvet_wool, Inner 128 tris -> silk_anisotropic (>= 95% purity per side!)
    g_counts = by_mesh["garment_shell"]["domain_triangle_counts"]
    assert g_counts.get("velvet_wool", 0) >= int(0.95 * 128)
    assert g_counts.get("silk_anisotropic", 0) >= int(0.95 * 128)

    # Distinct eye_cornea vs eye_iris_sclera pre-binding
    assert by_mesh["eye_cornea_mesh"]["dominant_domain"] == "eye_cornea"
    assert by_mesh["eye_l_mesh"]["dominant_domain"] == "eye_iris_sclera"

    # Pitch-dark ambiguous patch falls back to `unknown` rather than evading into `chitin_iridescent`!
    assert by_mesh["mystery_patch"]["dominant_domain"] == "unknown"
    assert "chitin_iridescent" not in by_mesh["mystery_patch"]["domain_triangle_counts"]

    # Manual --overrides-json overrides `mystery_patch` deterministically to `leather`
    ov_path = tmp_path / "overrides.json"
    ov_path.write_text(json.dumps({"meshes": {"mystery_patch": "leather"}}), encoding="ascii")
    rep_ov = s3m.segment_glb_materials(glb_in, tmp_path / "seg_ov.glb", overrides_json=ov_path)
    by_mesh_ov = {p["mesh_name"]: p for p in rep_ov["primitives"]}
    assert by_mesh_ov["mystery_patch"]["dominant_domain"] == "leather"

    # E76.1 corrective arm checks:
    # 1. Non-naturalistic Okabe-Ito/Tol colorblind-safe qualitative false-color palette
    assert s3m.DOMAIN_PALETTE_U8["skin"] == (0, 114, 178)
    assert s3m.DOMAIN_PALETTE_U8["leather"] == (213, 94, 0)
    # 2. Warm-brown hide (leather) vs crimson coat (velvet_wool) hue split
    sample_lin = gc.srgb_to_linear(
        np.array([[54.0, 34.0, 18.0], [54.0, 34.0, 18.0], [145.0, 28.0, 38.0]], dtype=np.float64) / 255.0
    )
    lo_pair = s3m._compute_deterministic_12class_log_odds(
        sample_lin,
        np.array([0.46, 0.86, 0.80], dtype=np.float64),
        np.array([0.0, 0.0, 0.0], dtype=np.float64),
        np.array([0.12, 0.12, 0.65], dtype=np.float64),
        "M_HeroBodyOutfit",
        "HeroBody",
        "",
    )
    assert int(np.argmax(lo_pair[0])) == s3m.DOMAIN_TO_ID["leather"]
    assert lo_pair[1, s3m.DOMAIN_TO_ID["leather"]] > lo_pair[1, s3m.DOMAIN_TO_ID["velvet_wool"]]
    assert int(np.argmax(lo_pair[2])) == s3m.DOMAIN_TO_ID["velvet_wool"]
    # 3. No-underscore `M_MouthCavity` locks deterministically to `mucosa`
    lk_m, lk_id, _ = s3m._apply_anatomical_prebinding(
        None, {}, "M_MouthCavity", "HeadSkin", np.zeros((4, 3), dtype=np.float64), np.zeros(4, dtype=np.float64)
    )
    assert bool(np.all(lk_m)) and bool(np.all(lk_id == s3m.DOMAIN_TO_ID["mucosa"]))


def test_t135_d1_to_d4_diagnostics_clean_vs_seeded_bad_and_dash_o_refusals(tmp_path: Path) -> None:
    """Verify D1-D4 diagnostics distinguish clean vs seeded-bad controls without premature exit 4, while tool ANDONs survive -O."""
    h, w = 128, 128
    yy, xx = np.indices((h, w), dtype=np.float64)
    ao_u8 = np.clip(np.round((0.25 + 0.75 * (xx / float(w - 1))) * 255.0), 0, 255).astype(np.uint8)

    # Clean control: flat delit albedo (0 correlation with AO, 0 hotspots) + bimodal metallic (left 0.0, right 1.0)
    clean_alb = np.full((h, w, 3), 140, dtype=np.uint8)
    clean_metal = np.where(xx >= 96, 255, 0).astype(np.uint8)
    clean_orm = np.dstack([ao_u8, np.full((h, w), 160, dtype=np.uint8), clean_metal])

    # Seeded-bad control: albedo strongly correlated with AO + white specular hotspot blob + muddied mid-band metallic (0.50 = 128)
    bad_lin = np.stack([0.10 + 0.45 * (ao_u8 / 255.0)] * 3, axis=-1)
    hs_blob = ((xx - 80.0) ** 2 + (yy - 64.0) ** 2) <= 36.0
    bad_lin[hs_blob] = [0.95, 0.95, 0.94]
    bad_alb = np.clip(np.round(gc.linear_to_srgb(bad_lin) * 255.0), 0, 255).astype(np.uint8)
    bad_metal = np.where(xx >= 96, 128, 0).astype(np.uint8)
    bad_orm = np.dstack([ao_u8, np.full((h, w), 160, dtype=np.uint8), bad_metal])

    q_pos = np.array([[-0.3, 0.0, 0.0], [0.3, 0.0, 0.0], [0.3, 0.7, 0.0], [-0.3, 0.7, 0.0]], dtype=np.float32)
    q_uv = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)
    q_f = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
    mat_def = [
        {
            "name": "test_mat",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}, "metallicFactor": 1.0, "roughnessFactor": 1.0},
            "occlusionTexture": {"index": 1, "strength": 1.0},
        }
    ]

    clean_glb = _build_textured_glb(
        tmp_path / "clean.glb",
        [{"pos": q_pos, "uv": q_uv, "faces": q_f, "material": 0}],
        mat_def,
        [("alb", clean_alb), ("orm", clean_orm)],
    )
    bad_glb = _build_textured_glb(
        tmp_path / "bad.glb",
        [{"pos": q_pos, "uv": q_uv, "faces": q_f, "material": 0}],
        mat_def,
        [("alb", bad_alb), ("orm", bad_orm)],
    )

    cert_clean = cp.run_preflight(clean_glb, "environment_prop", skip_mesh_integrity=True, report_pbr_diagnostics=True)
    cert_bad = cp.run_preflight(bad_glb, "environment_prop", skip_mesh_integrity=True, report_pbr_diagnostics=True)

    gs_c = cert_clean["pbr_diagnostics"]["global_summary"]
    gs_b = cert_bad["pbr_diagnostics"]["global_summary"]
    assert cert_bad["pbr_diagnostics"]["diagnostic_only"] is True
    assert gs_c["d2_hotspot_texel_count"] == 0
    assert gs_b["d2_hotspot_texel_count"] >= 50 and gs_b["d2_largest_blob_texels"] >= 50
    assert gs_b["d1_max_abs_pearson_r"] > 0.70
    assert gs_c["d4_midband_texel_count"] == 0
    assert gs_b["d4_midband_texel_count"] > 400

    # Running fuse_glb_intrinsic_svbrdf on bad_glb drops D2 hotspots and D4 mid-band metallic!
    fused_glb = tmp_path / "fused.glb"
    isf.fuse_glb_intrinsic_svbrdf(bad_glb, fused_glb, preset="auto_2027")
    cert_fused = cp.run_preflight(fused_glb, "environment_prop", skip_mesh_integrity=True, report_pbr_diagnostics=True)
    gs_f = cert_fused["pbr_diagnostics"]["global_summary"]
    assert gs_f["d2_hotspot_texel_count"] < gs_b["d2_hotspot_texel_count"]
    assert gs_f["d4_midband_texel_count"] < gs_b["d4_midband_texel_count"]

    # Both new CLI tools refuse missing inputs with exit 4 + ANDON under `python -O`
    for tool_name in ("intrinsic_svbrdf_fuse.py", "segment_3d_materials.py"):
        proc = subprocess.run(
            [sys.executable, "-O", str(TOOLS / tool_name), "--glb", str(tmp_path / "nonexistent.glb"), "--dry-run"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 4, f"{tool_name} returned {proc.returncode}: {proc.stderr}"
        assert "ANDON:" in proc.stderr
