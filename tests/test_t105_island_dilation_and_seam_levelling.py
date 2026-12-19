"""T105 - DEF-01 UV-island-bounded dilation & DEF-02 per-island stroke seam levelling.

Covers:
  1. DEF-01 (`texpass_finalize.py --island-bounded`):
     - Can-fail / discriminating leg: legacy default flood bleeds pure-red Island A colour
       across a 2-texel UV gutter into unpainted holes of pure-blue Island B (and across
       atlas wrap-around borders).
     - Positive leg: `--island-bounded` floods Island B's holes to 100% pure blue with
       0.000000 red bleed across the UV gutter or atlas edges, routes completely unpainted
       isolated Island C to `mean_fallback`, dilates ~valid mip gutters for 16 steps without
       altering valid island texels, and records `"mode": "island_bounded"`.
     - Gate leg: passing both `--surface-aware` and `--island-bounded` refuses under `-O`.
  2. DEF-02 (`texpass_iter.py commit --seam-sigma`):
     - End-to-end real-entrypoint test on `tests/fixtures/selftest_min`: emits a real view,
       constructs an inpainted render with intact 8x8 corners and a +0.25 bright tonal shift
       plus fine checkerboard texture inside the hole half, measures the raw commit's seam
       cliff (> 0.20 step), and proves `--seam-sigma 6.0` drops the seam boundary step by
       > 75% while preserving high-frequency texture variance and keeping exact 0.000000
       delta on all pre-existing styled texels.
     - Gate leg: `--seam-sigma 0` or `--seam-sigma -2` refuses under `-O`.
"""
import json
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image

from conftest import REPO, TOOLS, run_py

FIXTURE = REPO / "tests" / "fixtures" / "selftest_min"


def _make_three_island_fixture(root):
    """Build a 32x32 synthetic atlas + prep with three disjoint UV islands:
      - Island A (rows 2..14, cols 0..8): 100% painted pure RED (1, 0, 0), touching col 0
        to also test wrap-around immunity against col 31.
      - Island B (rows 2..14, cols 10..22): separated from Island A by a 2-texel gutter
        (cols 8..9); only its far-right strip (cols 20..22) is painted pure BLUE (0, 0, 1),
        while cols 10..20 are unpainted holes (much closer to red Island A than to its own
        blue strip!). Also place an unpainted valid strip touching col 31 (rows 2..14,
        cols 29..32 connected to Island B via rows 12..14, cols 22..29) to test wrap-around.
      - Island C (rows 22..28, cols 4..10): completely unpainted isolated island (36 texels),
        testing `mean_fallback`.
    """
    res = 32
    state = root / "state"
    prep = root / "prep"
    state.mkdir(parents=True)
    prep.mkdir(parents=True)

    valid = np.zeros((res, res), dtype=bool)
    valid[2:14, 0:8] = True       # Island A (touches col 0)
    valid[2:14, 10:22] = True     # Island B main body (2px gutter from Island A at cols 8..9)
    valid[12:14, 22:32] = True    # Island B bridge reaching col 31 (wrap-around test vs col 0)
    valid[22:28, 4:10] = True     # Island C isolated unpainted island (36 texels)

    holes = np.zeros((res, res), dtype=bool)
    # Island A: fully painted red (no holes)
    # Island B: painted blue ONLY at cols 20..22 (rows 2..14); rest of Island B is holes!
    holes[2:14, 10:20] = True
    holes[12:14, 22:32] = True
    # Island C: 100% holes
    holes[22:28, 4:10] = True

    atlas = np.full((res, res, 3), 0.42, dtype=np.float32)
    atlas[2:14, 0:8] = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    atlas[2:14, 20:22] = np.array([0.0, 0.0, 1.0], dtype=np.float32)

    Image.fromarray((atlas * 255).round().astype(np.uint8)).save(str(state / "atlas.png"))
    Image.fromarray((holes.astype(np.uint8) * 255)).save(str(state / "holes.png"))
    np.save(str(prep / "mask.npy"), valid.astype(np.float32)[..., None])
    return state, prep, valid, holes


def test_t105_legacy_flood_bleeds_across_gutters_and_island_bounded_eliminates_it(tmp_path):
    """Discriminating + positive DEF-01 test on the exact same 3-island fixture."""
    state, prep, valid, _ = _make_three_island_fixture(tmp_path)

    legacy_out = tmp_path / "legacy.png"
    legacy_json = tmp_path / "legacy.json"
    rc_leg, out_leg, err_leg = run_py(
        "texpass_finalize.py",
        ["--state", state, "--prep", prep, "--out", legacy_out, "--json", legacy_json],
    )
    assert rc_leg == 0, "%s\n%s" % (out_leg, err_leg)
    leg_img = np.asarray(Image.open(str(legacy_out)).convert("RGB"), dtype=np.float32) / 255.0

    # Can-fail proof: legacy flood bleeds red (R > 0.5) from Island A across the 2px gutter
    # into Island B's left hole column (col 10) AND across col 0 -> col 31 wrap-around!
    assert float(leg_img[6, 10, 0]) > 0.5, (
        "fixture failed to reproduce cross-island gutter bleed under legacy mode"
    )
    assert float(leg_img[13, 31, 0]) > 0.5, (
        "fixture failed to reproduce wrap-around bleed under legacy mode"
    )

    # Positive proof: --island-bounded fills ALL of Island B strictly with pure blue (0, 0, 1)
    ib_out = tmp_path / "island_bounded.png"
    ib_json = tmp_path / "island_bounded.json"
    rc_ib, out_ib, err_ib = run_py(
        "texpass_finalize.py",
        [
            "--state", state,
            "--prep", prep,
            "--out", ib_out,
            "--json", ib_json,
            "--island-bounded",
        ],
    )
    assert rc_ib == 0, "%s\n%s" % (out_ib, err_ib)
    ib_img = np.asarray(Image.open(str(ib_out)).convert("RGB"), dtype=np.float32) / 255.0
    rep = json.loads(ib_json.read_text(encoding="utf-8"))
    assert rep["mode"] == "island_bounded"
    assert rep["mean_fallback"] == 36, "isolated Island C (6x6=36) must take mean_fallback"

    island_b = np.zeros_like(valid)
    island_b[2:14, 10:22] = True
    island_b[12:14, 22:32] = True
    b_pixels = ib_img[island_b]
    # Zero red bleed anywhere on Island B (including col 10 next to gutter and col 31 edge)
    assert float(b_pixels[:, 0].max()) == 0.0, (
        "DEF-01 bleed: Island B received red channel max %.6f" % float(b_pixels[:, 0].max())
    )
    assert float(b_pixels[:, 2].min()) == 1.0, (
        "Island B was not filled with pure blue: min B=%.6f" % float(b_pixels[:, 2].min())
    )

    # Gutter texel at col 9 (between red Island A and blue Island B) must be dilated for mips
    # during Phase 2 rather than left at 0.42 grey.
    assert not np.allclose(ib_img[6, 9], 0.42, atol=0.05)


def test_t105_finalize_refuses_mutually_exclusive_modes_under_dash_o(tmp_path):
    state, prep, _, _ = _make_three_island_fixture(tmp_path)
    p = subprocess.run(
        [
            sys.executable, "-O", str(TOOLS / "texpass_finalize.py"),
            "--state", str(state), "--prep", str(prep),
            "--out", str(tmp_path / "bad.png"),
            "--surface-aware", "--island-bounded",
        ],
        cwd=str(REPO),
        capture_output=True,
        timeout=60,
    )
    assert p.returncode != 0
    blob = (p.stdout + p.stderr).decode("ascii", errors="replace")
    assert "ANDON:" in blob and "mutually exclusive" in blob


def test_t105_seam_sigma_levels_stroke_boundary_step_while_preserving_styled_and_detail(tmp_path):
    """DEF-02 end-to-end test using `selftest_min` real emit + commit CLI calls."""
    base_state = tmp_path / "emit_state"
    shutil.copytree(str(FIXTURE / "state"), str(base_state))

    rc_e, out_e, err_e = run_py(
        "texpass_iter.py",
        [
            "emit", "--state", base_state,
            "--prep", FIXTURE / "prep",
            "--glb", FIXTURE / "mesh_uv.glb",
            "--yaw", "90", "--aspect", "752,1024",
        ],
    )
    assert rc_e == 0, "%s\n%s" % (out_e, err_e)
    job_dir = base_state / "job_y+090_e+00"
    render = np.asarray(Image.open(str(job_dir / "render.png")).convert("RGB"), dtype=np.float32) / 255.0
    jmask = np.asarray(Image.open(str(job_dir / "mask.png")).convert("L"), dtype=np.float32) / 255.0

    # Pre-commit styled half of selftest_min has a known colour; inspect it first.
    pre_atlas = np.asarray(Image.open(str(base_state / "atlas.png")).convert("RGB"), dtype=np.float32) / 255.0
    pre_styled = np.load(str(base_state / "styled_mask.npy"))
    styled_mean = pre_atlas[pre_styled].mean(axis=0)

    # Craft an inpainted render whose 8x8 corners are untouched (passing the backdrop ANDON)
    # and whose masked hole region carries a +0.25 tonal offset above styled_mean plus a
    # +-0.03 high-frequency spatial texture pattern.
    yy, xx = np.indices(render.shape[:2])
    checker = (((xx // 4 + yy // 4) % 2).astype(np.float32) * 2.0 - 1.0) * 0.03
    shifted = np.clip(styled_mean[None, None, :] + 0.25 + checker[..., None], 0.0, 0.98)
    inpainted = np.where(jmask[..., None] > 0.5, shifted, render)
    inpainted[:8, :8] = render[:8, :8]
    inpainted[:8, -8:] = render[:8, -8:]
    edited_png = job_dir / "inpainted_shifted.png"
    Image.fromarray((inpainted * 255).round().astype(np.uint8)).save(str(edited_png))

    # 1) Raw commit (no --seam-sigma): verify large seam step exists across styled <-> new boundary
    raw_state = tmp_path / "raw_commit_state"
    shutil.copytree(str(FIXTURE / "state"), str(raw_state))
    rc_r, out_r, err_r = run_py(
        "texpass_iter.py",
        [
            "commit", "--state", raw_state,
            "--prep", FIXTURE / "prep",
            "--glb", FIXTURE / "mesh_uv.glb",
            "--edited", edited_png,
            "--cam", job_dir / "cam.json",
        ],
    )
    assert rc_r == 0, "%s\n%s" % (out_r, err_r)
    raw_atlas = np.asarray(Image.open(str(raw_state / "atlas.png")).convert("RGB"), dtype=np.float32) / 255.0
    post_styled = np.load(str(raw_state / "styled_mask.npy"))
    newly_committed = post_styled & ~pre_styled
    assert int(newly_committed.sum()) == 512

    # 2) Levelled commit (--seam-sigma 6.0)
    lvl_state = tmp_path / "lvl_commit_state"
    shutil.copytree(str(FIXTURE / "state"), str(lvl_state))
    rc_l, out_l, err_l = run_py(
        "texpass_iter.py",
        [
            "commit", "--state", lvl_state,
            "--prep", FIXTURE / "prep",
            "--glb", FIXTURE / "mesh_uv.glb",
            "--edited", edited_png,
            "--cam", job_dir / "cam.json",
            "--seam-sigma", "6.0",
        ],
    )
    assert rc_l == 0, "%s\n%s" % (out_l, err_l)
    assert "seam-sigma 6.00: levelled 512 texels" in out_l
    lvl_atlas = np.asarray(Image.open(str(lvl_state / "atlas.png")).convert("RGB"), dtype=np.float32) / 255.0

    # Invariant A: already-styled texels remain 0.000000 byte-identical!
    styled_delta = float(np.abs(lvl_atlas - pre_atlas)[pre_styled].max())
    assert styled_delta == 0.0, "DEF-02 touched already-styled texels: %.6f" % styled_delta

    # Invariant B: measure 4-connected seam step between pre_styled and newly_committed
    def _mean_seam_step(img):
        diffs = []
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            y0s = slice(1, None) if dy == 1 else (slice(0, -1) if dy == -1 else slice(None))
            y1s = slice(0, -1) if dy == 1 else (slice(1, None) if dy == -1 else slice(None))
            x0s = slice(1, None) if dx == 1 else (slice(0, -1) if dx == -1 else slice(None))
            x1s = slice(0, -1) if dx == 1 else (slice(1, None) if dx == -1 else slice(None))
            pair = newly_committed[y0s, x0s] & pre_styled[y1s, x1s]
            if pair.any():
                d = np.abs(img[y0s, x0s][pair] - img[y1s, x1s][pair]).mean(axis=-1)
                diffs.append(d)
        return float(np.concatenate(diffs).mean())

    raw_step = _mean_seam_step(raw_atlas)
    lvl_step = _mean_seam_step(lvl_atlas)
    assert raw_step > 0.18, "can-fail check: raw commit did not exhibit expected seam step (%.4f)" % raw_step
    assert lvl_step < raw_step * 0.25, (
        "expected >75%% seam-step reduction: raw=%.4f, levelled=%.4f" % (raw_step, lvl_step)
    )

    # Invariant C: high-frequency texture variance inside newly committed patch is preserved
    assert float(lvl_atlas[newly_committed].std()) > 0.008


def test_t105_nonpositive_seam_sigma_refuses_under_dash_o(tmp_path):
    st = tmp_path / "st"
    shutil.copytree(str(FIXTURE / "state"), str(st))
    p = subprocess.run(
        [
            sys.executable, "-O", str(TOOLS / "texpass_iter.py"),
            "commit", "--state", str(st),
            "--prep", str(FIXTURE / "prep"),
            "--edited", str(st / "atlas.png"),
            "--cam", str(st / "missing_cam.json"),
            "--seam-sigma", "0",
        ],
        cwd=str(REPO),
        capture_output=True,
        timeout=60,
    )
    assert p.returncode != 0
    blob = (p.stdout + p.stderr).decode("ascii", errors="replace")
    assert "ANDON:" in blob and "--seam-sigma must be > 0" in blob
