"""T115: Hermetic tests for tools/verify/lookdev_sheet.py and tools/_blender_lod.py."""
import ast
import os
import py_compile
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
LOOKDEV = TOOLS / "verify" / "lookdev_sheet.py"
BLOD = TOOLS / "_blender_lod.py"

sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "verify"))

import _blender_lod as BL  # noqa: E402
import lookdev_sheet as LS  # noqa: E402

BANNED = ("verified", "shipped", "works", "decisive", "validated", "proven")
MODES = [("normal", [], {}), ("dash-O", ["-O"], {}), ("PYTHONOPTIMIZE", [], {"PYTHONOPTIMIZE": "1"})]


def test_t115_ascii_no_banned_no_top_level_bpy_and_no_andon_assert():
    for path in (LOOKDEV, BLOD):
        py_compile.compile(str(path), doraise=True)
        src = path.read_bytes().decode("ascii")
        low = src.lower()
        for word in BANNED:
            assert word not in low, "Banned word %r in %s" % (word, path.name)
        tree = ast.parse(src)
        for node in tree.body:
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] != "bpy" for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] != "bpy"
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert) and "ANDON" in ast.dump(node):
                pytest.fail("Bare assert containing ANDON in %s:%d" % (path.name, node.lineno))


def test_t115_studio_hdri_deterministic_neutral_and_finite():
    a = LS.synthesize_studio_hdri(256, 128)
    b = LS.synthesize_studio_hdri(256, 128)
    assert a.shape == (128, 256, 4)
    assert a.dtype == np.float32
    assert np.array_equal(a, b)
    assert np.all(np.isfinite(a))
    assert float(a[..., :3].min()) > 0.0
    assert np.array_equal(a[..., 0], a[..., 1])
    assert np.array_equal(a[..., 1], a[..., 2])
    assert np.all(a[..., 3] == 1.0)


def test_t115_resolve_eevee_engine_handles_blender_4_and_5():
    assert LS.resolve_eevee_engine(["CYCLES", "BLENDER_EEVEE", "BLENDER_WORKBENCH"]) == "BLENDER_EEVEE"
    assert LS.resolve_eevee_engine(["CYCLES", "BLENDER_EEVEE_NEXT"]) == "BLENDER_EEVEE_NEXT"
    with pytest.raises(SystemExit) as exc:
        LS.resolve_eevee_engine(["CYCLES"])
    assert "ANDON:" in str(exc.value)


def test_t115_compose_3x2_sheet_writes_expected_dimensions(tmp_path):
    panels = []
    for idx in range(6):
        p = tmp_path / ("p%d.png" % idx)
        Image.new("RGB", (128, 128), (20 * idx, 80, 140)).save(p)
        panels.append(("Panel %d" % idx, str(p)))
    out_sheet = tmp_path / "sheet.png"
    path, w, h = LS.compose_3x2_sheet(panels, str(out_sheet), "Title", "Subtitle", cell=640)
    assert Path(path).is_file()
    assert (w, h) == (1992, 1458)


def test_t115_helper_filter_skips_col_and_bone_shapes():
    assert LS._is_helper_object("Icosphere.001") is True
    assert LS._is_helper_object("glTF_not_exported") is True
    assert LS._is_helper_object("lane7_norm_COL") is True
    assert LS._is_helper_object("hull_COL_0") is True
    assert LS._is_helper_object("geometry_0") is False
    assert LS._is_helper_object("ship_sail") is False


def test_t115_check_lod_contract_bounds():
    b0 = ([0.0, 0.0, 0.0], [1.0, 1.0, 1.0])
    b_ok = ([0.0, 0.0, 0.0], [1.01, 0.99, 1.0])
    b_bad = ([0.0, 0.0, 0.0], [1.05, 1.0, 1.0])

    assert BL.check_lod_contract(1000, 450, 200, b0, b_ok, "LOD1") == 0.01
    assert BL.check_lod_contract(1000, 450, 200, b0, b_ok, "LOD2") == 0.01

    with pytest.raises(SystemExit) as e1:
        BL.check_lod_contract(1000, 550, 200, b0, b0, "LOD1")
    assert "ANDON:" in str(e1.value)
    with pytest.raises(SystemExit) as e2:
        BL.check_lod_contract(1000, 450, 300, b0, b0, "LOD2")
    assert "ANDON:" in str(e2.value)
    with pytest.raises(SystemExit) as e3:
        BL.check_lod_contract(1000, 450, 200, b0, b_bad, "LOD2")
    assert "ANDON:" in str(e3.value)


@pytest.mark.parametrize("mode,flags,envx", MODES, ids=[m[0] for m in MODES])
def test_t115_missing_glb_refuses_in_every_mode(mode, flags, envx, tmp_path):
    env = os.environ.copy()
    env.pop("PYTHONOPTIMIZE", None)
    env.update(envx)
    for script, extra in (
        (LOOKDEV, ["--glb", str(tmp_path / "nope.glb"), "--out-sheet", str(tmp_path / "s.png")]),
        (BLOD, ["--glb", str(tmp_path / "nope.glb"), "--out-lod1", str(tmp_path / "l1.glb"), "--out-lod2", str(tmp_path / "l2.glb")]),
    ):
        proc = subprocess.run(
            [sys.executable] + list(flags) + [str(script)] + extra,
            env=env,
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120
        )
        assert proc.returncode != 0
        assert "ANDON:" in (proc.stdout + proc.stderr), "%s failed without ANDON under %s" % (script.name, mode)
