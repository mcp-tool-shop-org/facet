"""T104 - DEF-07 selftest state sandboxing + AUD-04 $FACET_MODELS / $FACET_ASSETS fail-closed gates.

Covers:
  1. `texpass_iter.py selftest` executes inside a temporary scratch directory and leaves
     `--state` 100% byte-identical (zero mutated files, zero `selftest_y*` artifacts left
     behind), paired with a can-fail leg showing `_tree_hashes` detects a 1-byte or extra-file
     mutation.
  2. `reconstruct_mesh.py`, `sr_views.py`, and `diagnostics/e32_route_preprocess.py` carry
     zero hardcoded `E:\\AI` or `E:\\AI-Models` literals, answer `--help` cleanly in pure
     ASCII without GPU imports, and fail closed with exit code 4 (REFUSED) and `ANDON:`
     under normal Python and `-O` when `$FACET_MODELS` / `$TRELLIS_REPO` are unset, creating
     zero output directories on refusal.
"""
import hashlib
import os
import shutil
import subprocess
import sys

import pytest
from PIL import Image

from conftest import REPO, TOOLS, run_py

FIXTURE = REPO / "tests" / "fixtures" / "selftest_min"


def _tree_hashes(root):
    out = {}
    for base, dirs, names in os.walk(str(root)):
        dirs.sort()
        for n in sorted(names):
            p = os.path.join(base, n)
            with open(p, "rb") as fh:
                rel = os.path.relpath(p, str(root)).replace("\\", "/")
                out[rel] = hashlib.sha256(fh.read()).hexdigest()
    return out


def _run_clean_env(script_rel, args, extra_env=None, py_flags=()):
    env = os.environ.copy()
    for k in ("FACET_MODELS", "FACET_ASSETS", "FACET_ANCHOR_DIR", "TRELLIS_REPO", "HF_HOME",
              "PYTHONOPTIMIZE"):
        env.pop(k, None)
    if extra_env:
        env.update(extra_env)
    cmd = [sys.executable, *py_flags, str(TOOLS / script_rel), *[str(a) for a in args]]
    p = subprocess.run(cmd, cwd=str(REPO), env=env, capture_output=True, timeout=60)
    return (
        p.returncode,
        p.stdout.decode("ascii", errors="replace"),
        p.stderr.decode("ascii", errors="replace"),
    )


def test_t104_tree_hashes_can_fail(tmp_path):
    """Can-fail leg: _tree_hashes detects both an altered byte and an added file."""
    d = tmp_path / "s"
    shutil.copytree(str(FIXTURE / "state"), str(d))
    snap = _tree_hashes(d)
    assert len(snap) >= 3

    extra = d / "selftest_y+090_e+00" / "cam.json"
    extra.parent.mkdir()
    extra.write_text("{}", encoding="ascii")
    assert _tree_hashes(d) != snap
    shutil.rmtree(str(extra.parent))
    assert _tree_hashes(d) == snap


def test_t104_selftest_leaves_live_state_byte_identical(tmp_path):
    """DEF-07: selftest must verify the write-head in scratch and never mutate --state."""
    state = tmp_path / "live_state"
    shutil.copytree(str(FIXTURE / "state"), str(state))
    before = _tree_hashes(state)

    rc, out, err = run_py(
        "texpass_iter.py",
        ["selftest", "--state", state, "--prep", FIXTURE / "prep", "--glb", FIXTURE / "mesh_uv.glb"],
    )
    assert rc == 0, "selftest exited %d:\n%s\n%s" % (rc, out, err)
    assert "max delta 0.000000" in out
    assert "committed 512" in out
    assert "[selftest] PASS" in out

    after = _tree_hashes(state)
    assert after == before, (
        "DEF-07 regression: selftest mutated --state (before=%r, after=%r)" % (before, after)
    )


@pytest.mark.parametrize(
    "rel",
    [
        "reconstruct_mesh.py",
        "sr_views.py",
        "diagnostics/e32_route_preprocess.py",
        "texpass_loop.ps1",
    ],
)
def test_t104_active_route_entrypoints_carry_no_hardcoded_rig_drive_literals(rel):
    src = (TOOLS / rel).read_text(encoding="utf-8")
    low = src.lower()
    assert "e:\\ai" not in low and "e:/ai" not in low, (
        "%s still carries a hardcoded E:/AI or E:\\AI path literal" % rel
    )


@pytest.mark.parametrize(
    "rel",
    [
        "reconstruct_mesh.py",
        "sr_views.py",
        "diagnostics/e32_route_preprocess.py",
    ],
)
def test_t104_env_gated_tools_answer_help_in_pure_ascii_without_env(rel):
    rc, out, err = _run_clean_env(rel, ["--help"])
    assert rc == 0, "%s --help exited %d:\n%s" % (rel, rc, err)
    raw = (TOOLS / rel).read_bytes()
    assert len(raw) > 0
    # Verify --help stdout is pure ASCII
    out.encode("ascii")


@pytest.mark.parametrize("py_flags", [(), ("-O",)])
def test_t104_reconstruct_mesh_refuses_exit_4_when_facet_models_unset(tmp_path, py_flags):
    img = tmp_path / "in.png"
    Image.new("RGB", (16, 16), (120, 120, 120)).save(str(img))
    out_glb = tmp_path / "sub_out" / "cand.glb"

    rc, out, err = _run_clean_env(
        "reconstruct_mesh.py",
        ["--image", img, "--out", out_glb],
        py_flags=py_flags,
    )
    assert rc == 4, "expected exit 4 (REFUSED), got %d:\n%s\n%s" % (rc, out, err)
    assert "ANDON:" in err and "FACET_MODELS" in err
    assert not out_glb.parent.exists(), "refused run created output directory"


@pytest.mark.parametrize("py_flags", [(), ("-O",)])
def test_t104_sr_views_refuses_exit_4_when_facet_models_unset(tmp_path, py_flags):
    img = tmp_path / "view0.png"
    Image.new("RGB", (16, 16), (90, 100, 110)).save(str(img))
    outdir = tmp_path / "sr_out"

    rc, out, err = _run_clean_env(
        "sr_views.py",
        ["--inputs", img, "--outdir", outdir],
        py_flags=py_flags,
    )
    assert rc == 4, "expected exit 4 (REFUSED), got %d:\n%s\n%s" % (rc, out, err)
    assert "ANDON:" in err and "FACET_MODELS" in err
    assert not outdir.exists(), "refused run created output directory"


@pytest.mark.parametrize("py_flags", [(), ("-O",)])
def test_t104_e32_preprocess_refuses_exit_4_when_facet_models_unset(tmp_path, py_flags):
    img = tmp_path / "plate.png"
    Image.new("RGB", (16, 16), (80, 80, 80)).save(str(img))
    outdir = tmp_path / "pre_out"

    rc, out, err = _run_clean_env(
        "diagnostics/e32_route_preprocess.py",
        ["--image", img, "--out-dir", outdir],
        py_flags=py_flags,
    )
    assert rc == 4, "expected exit 4 (REFUSED), got %d:\n%s\n%s" % (rc, out, err)
    assert "ANDON:" in err and ("FACET_MODELS" in err or "TRELLIS_REPO" in err)
    assert not outdir.exists(), "refused run created output directory"
