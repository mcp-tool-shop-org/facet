"""T107 - 3D cross-chart face-banding elimination in project_twins.py and
active-frontier BFS equivalence in texpass_finalize.py --island-bounded.

Pure ASCII. Hermetic (runs in CI with facet-env / open3d>=0.20.0, zero network,
zero GPU, zero recorded external trees).
"""
import json
import subprocess
import sys

import numpy as np
import trimesh
from PIL import Image

from conftest import tool


def _write_two_island_face_fixture(tmp_path):
    """Build a synthetic 128x128 prep directory with TWO separated UV islands
    that meet side-by-side on a single flat Z-up frontal face plane (y = 0).

    Left half of face (x in [-0.20, 0.00], z in [0.10, 0.45]) -> UV island A (rows 16..56, cols 16..48)
    Right half of face (x in [0.00, +0.20], z in [0.10, 0.45]) -> UV island B (rows 72..112, cols 72..104)
    Lower torso block (x in [-0.20, +0.20], z in [-0.45, 0.05]) -> UV island C (rows 16..56, cols 72..112)

    Two twin views at 256x256:
      view 0 (yaw 0, front): paints warm peach (190, 145, 120) uniformly across figure
      view 1 (yaw 45): paints brighter shifted peach (232, 185, 160) on right cheek (+42 RGB step!)
      view 7 (yaw 315): paints cooler darker peach (152, 112, 92) on left cheek (-38 RGB step!)
    """
    prep = tmp_path / "prep"
    prep.mkdir()
    res = 128

    # Build simple 3-quad mesh matching the three regions so raycast visibility holds
    verts = np.array([
        # glTF Y-up: std (x, y_std, z_std) <-> glTF (x, z_std, -y_std)
        [-0.20, 0.10, 0.0], [0.00, 0.10, 0.0], [0.00, 0.45, 0.0], [-0.20, 0.45, 0.0],
        [0.00, 0.10, 0.0], [0.20, 0.10, 0.0], [0.20, 0.45, 0.0], [0.00, 0.45, 0.0],
        [-0.20, -0.45, 0.0], [0.20, -0.45, 0.0], [0.20, 0.05, 0.0], [-0.20, 0.05, 0.0],
        [-0.20, -0.45, -0.06], [0.20, -0.45, -0.06], [0.20, 0.45, -0.06], [-0.20, 0.45, -0.06],
    ], dtype=np.float64)
    # Normal facing -Y (front camera at yaw 0 has dtc = (0, -1, 0))
    faces = np.array([
        [0, 1, 2], [0, 2, 3],
        [4, 5, 6], [4, 6, 7],
        [8, 9, 10], [8, 10, 11],
        [13, 12, 14], [14, 12, 15],
    ], dtype=np.int64)
    mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    mesh.export(str(prep / "prep_uv.glb"))

    lo = np.array([-0.40, -0.10, -0.90], dtype=np.float32)
    hi = np.array([+0.40, +0.20, +0.90], dtype=np.float32)
    maxabs = 0.90

    pos_u = np.zeros((res, res, 3), dtype=np.float32)
    nor_u = np.full((res, res, 3), 0.5, dtype=np.float32)
    mask = np.zeros((res, res, 3), dtype=np.float32)

    def encode_p(P_world):
        # project_twins decodes: P = (pos_u * (hi - lo) + lo) / maxabs * 0.5
        # => pos_u = (P * 2 * maxabs - lo) / (hi - lo)
        return ((P_world * (2.0 * maxabs) - lo) / (hi - lo)).astype(np.float32)

    # Normal = (0, -0.92, 0) slightly curved outward in X so view 1 (+X) wins right edge & view 7 (-X) wins left edge!
    # Island A: left face x in [-0.18, -0.002], z in [0.14, 0.42]
    for r_i, z in enumerate(np.linspace(0.14, 0.42, 36)):
        for c_i, x in enumerate(np.linspace(-0.18, -0.002, 28)):
            rr, cc = 16 + r_i, 16 + c_i
            nx = float(np.clip(x * 3.8, -0.82, 0.0))
            ny = -float(np.sqrt(max(1.0 - nx * nx, 0.05)))
            pos_u[rr, cc] = encode_p(np.array([x, 0.0, z], dtype=np.float32))
            nor_u[rr, cc] = (np.array([nx, ny, 0.0], dtype=np.float32) + 1.0) * 0.5
            mask[rr, cc] = 1.0

    # Island B: right face x in [+0.002, +0.18], z in [0.14, 0.42] (SEPARATED in UV space!)
    for r_i, z in enumerate(np.linspace(0.14, 0.42, 36)):
        for c_i, x in enumerate(np.linspace(0.002, 0.18, 28)):
            rr, cc = 74 + r_i, 74 + c_i
            nx = float(np.clip(x * 3.8, 0.0, 0.82))
            ny = -float(np.sqrt(max(1.0 - nx * nx, 0.05)))
            pos_u[rr, cc] = encode_p(np.array([x, 0.0, z], dtype=np.float32))
            nor_u[rr, cc] = (np.array([nx, ny, 0.0], dtype=np.float32) + 1.0) * 0.5
            mask[rr, cc] = 1.0

    # Island C: torso x in [-0.16, +0.16], z in [-0.40, 0.02]
    for r_i, z in enumerate(np.linspace(-0.40, 0.02, 36)):
        for c_i, x in enumerate(np.linspace(-0.16, 0.16, 28)):
            rr, cc = 16 + r_i, 74 + c_i
            pos_u[rr, cc] = encode_p(np.array([x, 0.0, z], dtype=np.float32))
            nor_u[rr, cc] = (np.array([0.0, -1.0, 0.0], dtype=np.float32) + 1.0) * 0.5
            mask[rr, cc] = 1.0

    np.save(str(prep / "pos.npy"), pos_u)
    np.save(str(prep / "nor.npy"), nor_u)
    np.save(str(prep / "mask.npy"), mask)

    # Render exact silhouette masks for views 0 (0 deg), 1 (45 deg), 7 (315 deg)
    # Frame: W=256, H=256, aspect 256,256, margin 1.204 -> bbox_z = 0.90, v_ext = h_ext = 0.90 * 1.204 = 1.0836
    # crop covers top 45% of 256x256 frame (headband: z in [0.10, 0.45])
    meta = {
        "res": res,
        "lo": lo.tolist(),
        "hi": hi.tolist(),
        "maxabs": maxabs,
        "crop": [40.0, 10.0, 216.0, 118.0],
        "crop_res": 256,
    }
    (prep / "meta.json").write_text(json.dumps(meta), encoding="ascii")

    # Synthesize matching 256x256 twins with exact projected figure rectangles over neutral grey (120, 122, 126)
    W = H = 256
    bmid = np.array([0.0, 0.03, 0.0], dtype=np.float64)
    v_ext = h_ext = 0.90 * 1.204

    twins = {}
    colours = {
        0: np.array([190, 145, 120], dtype=np.uint8),
        1: np.array([232, 185, 160], dtype=np.uint8),
        7: np.array([152, 112, 92], dtype=np.uint8),
    }
    # Sample dense surface points on the 3 front quads to paint exact registered twin silhouettes
    xs_g, zs_g = np.meshgrid(np.linspace(-0.20, 0.20, 220), np.linspace(-0.45, 0.45, 360))
    in_fig = ((zs_g >= 0.10) & (zs_g <= 0.45)) | ((zs_g >= -0.45) & (zs_g <= 0.05))
    pts = np.stack([xs_g[in_fig], np.zeros_like(xs_g[in_fig]), zs_g[in_fig]], axis=-1)

    for v_idx, col in colours.items():
        deg = np.radians(v_idx * 45.0)
        right = np.array([np.cos(deg), np.sin(deg), 0.0])
        up = np.array([0.0, 0.0, 1.0])
        rel = pts - bmid[None, :]
        px = np.clip(np.rint(((rel @ right) / h_ext + 0.5) * W - 0.5).astype(int), 0, W - 1)
        py = np.clip(np.rint((0.5 - (rel @ up) / v_ext) * H - 0.5).astype(int), 0, H - 1)
        im = np.full((H, W, 3), [120, 122, 126], dtype=np.uint8)
        # Dilate 1 px when splatting so raster covers every pixel inside the quad
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                im[np.clip(py + dy, 0, H - 1), np.clip(px + dx, 0, W - 1)] = col
        p_out = tmp_path / f"twin_{v_idx}.png"
        Image.fromarray(im).save(str(p_out))
        twins[v_idx] = str(p_out)

    return prep, twins


def test_t107_harmonize_and_surface3d_eliminate_cross_island_face_step(tmp_path):
    prep, twins = _write_two_island_face_fixture(tmp_path)
    base_png = tmp_path / "base.png"
    fix_png = tmp_path / "fixed.png"

    common = [
        sys.executable, tool("project_twins.py"),
        "--prep", str(prep),
        "--aspect", "256,256",
        "--reg-iou-min", "0.70",
        "--view", f"0={twins[0]}",
        "--view", f"1={twins[1]}",
        "--view", f"7={twins[7]}",
    ]
    r0 = subprocess.run(common + ["--out", str(base_png)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert r0.returncode == 0, r0.stderr + "\n" + r0.stdout

    r1 = subprocess.run(common + [
        "--out", str(fix_png),
        "--harmonize-views",
        "--seam-level", "surface3d",
        "--head-front-bias", "2.5",
        "--head-blend",
        "--blend-power", "3.0",
    ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert r1.returncode == 0, r1.stderr + "\n" + r1.stdout

    at_base = np.asarray(Image.open(str(base_png)).convert("RGB"), dtype=np.float32)
    at_fix = np.asarray(Image.open(str(fix_png)).convert("RGB"), dtype=np.float32)

    # Compare outer left cheek (Island A, col 19) vs outer right cheek (Island B, col 98)
    # where views 7 and 1 win in baseline across TWO SEPARATED UV ISLANDS!
    left_base = at_base[24:44, 18:22].mean(axis=(0, 1))
    right_base = at_base[82:102, 96:100].mean(axis=(0, 1))
    spread_base = float(np.linalg.norm(right_base - left_base))

    left_fix = at_fix[24:44, 18:22].mean(axis=(0, 1))
    right_fix = at_fix[82:102, 96:100].mean(axis=(0, 1))
    spread_fix = float(np.linalg.norm(right_fix - left_fix))

    assert spread_base > 35.0, f"expected large baseline cross-island step, got {spread_base:.2f}"
    assert spread_fix < spread_base * 0.20, (
        f"expected >80% reduction in cross-island face spread, got {spread_base:.2f} -> {spread_fix:.2f}"
    )


def test_t107_frontier_bfs_island_bounded_matches_dense_wavefront_exactly(tmp_path):
    """Verify the optimized active-frontier Phase 1 flood in texpass_finalize.py
    --island-bounded produces bit-exact output compared to the dense 4-neighbour
    reference wavefront across multi-island + isolated fallback charts.
    """
    res = 48
    valid = np.zeros((res, res), dtype=bool)
    valid[4:20, 4:24] = True      # Island 1: partially painted
    valid[26:42, 6:22] = True     # Island 2: partially painted with different colour
    valid[28:40, 30:42] = True    # Island 3: completely unpainted -> mean_fallback

    holes = valid.copy()
    atlas_u8 = np.full((res, res, 3), 107, dtype=np.uint8)
    # Seed 2 painted regions in Island 1 and 1 painted region in Island 2
    atlas_u8[5:9, 5:9] = [210, 70, 50]
    holes[5:9, 5:9] = False
    atlas_u8[15:19, 18:23] = [60, 150, 220]
    holes[15:19, 18:23] = False
    atlas_u8[28:33, 8:13] = [90, 200, 110]
    holes[28:33, 8:13] = False

    # Reference dense computation (exact pre-optimization loop)
    img_ref = atlas_u8.astype(np.float32) / 255.0
    have = valid & ~holes
    grown = have.copy()
    for _ in range(res * 2):
        if not (valid & ~grown).any():
            break
        acc = np.zeros((res, res, 3), dtype=np.float32)
        cnt = np.zeros((res, res), dtype=np.float32)
        gf = grown.astype(np.float32)
        acc[1:, :] += img_ref[:-1, :] * gf[:-1, :, None]; cnt[1:, :] += gf[:-1, :]
        acc[:-1, :] += img_ref[1:, :] * gf[1:, :, None]; cnt[:-1, :] += gf[1:, :]
        acc[:, 1:] += img_ref[:, :-1] * gf[:, :-1, None]; cnt[:, 1:] += gf[:, :-1]
        acc[:, :-1] += img_ref[:, 1:] * gf[:, 1:, None]; cnt[:, :-1] += gf[:, 1:]
        fill = valid & ~grown & (cnt > 0.0)
        if not fill.any():
            break
        img_ref[fill] = acc[fill] / cnt[fill][..., None]
        grown |= fill
    if (valid & ~grown).any():
        img_ref[valid & ~grown] = img_ref[have].mean(axis=0)
        grown |= valid
    for _ in range(16):
        acc = np.zeros((res, res, 3), dtype=np.float32)
        cnt = np.zeros((res, res), dtype=np.float32)
        gf = grown.astype(np.float32)
        acc[1:, :] += img_ref[:-1, :] * gf[:-1, :, None]; cnt[1:, :] += gf[:-1, :]
        acc[:-1, :] += img_ref[1:, :] * gf[1:, :, None]; cnt[:-1, :] += gf[1:, :]
        acc[:, 1:] += img_ref[:, :-1] * gf[:, :-1, None]; cnt[:, 1:] += gf[:, :-1]
        acc[:, :-1] += img_ref[:, 1:] * gf[:, 1:, None]; cnt[:, :-1] += gf[:, 1:]
        fill = ~valid & ~grown & (cnt > 0.0)
        if not fill.any():
            break
        img_ref[fill] = acc[fill] / cnt[fill][..., None]
        grown |= fill
    u8_ref = (img_ref * 255.0).round().astype(np.uint8)

    # Run shipped CLI
    state = tmp_path / "state"
    prep = tmp_path / "prep"
    state.mkdir(); prep.mkdir()
    Image.fromarray(atlas_u8).save(str(state / "atlas.png"))
    Image.fromarray((holes.astype(np.uint8) * 255)).save(str(state / "holes.png"))
    np.save(str(prep / "mask.npy"), np.repeat(valid[:, :, None].astype(np.float32), 3, axis=2))
    out_png = tmp_path / "final.png"

    res_cli = subprocess.run([
        sys.executable, tool("texpass_finalize.py"),
        "--state", str(state), "--prep", str(prep), "--out", str(out_png),
        "--island-bounded",
    ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert res_cli.returncode == 0, res_cli.stderr + "\n" + res_cli.stdout
    u8_cli = np.asarray(Image.open(str(out_png)).convert("RGB"), dtype=np.uint8)
    assert np.array_equal(u8_cli, u8_ref), (
        f"max diff = {int(np.abs(u8_cli.astype(int) - u8_ref.astype(int)).max())}"
    )
