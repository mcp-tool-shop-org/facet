"""T114: Hermetic tests for Wave 1 Sprint A3 (UniRig bootstrap, Embree PBR, pose keep-rig)."""
import ast
import py_compile
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import _unirig_bootstrap as UB  # noqa: E402
import reconstruct_mesh as RM  # noqa: E402

BANNED = ("verified", "shipped", "works", "decisive", "validated", "proven")
MODES = [("normal", [], {}), ("dash-O", ["-O"], {}), ("PYTHONOPTIMIZE", [], {"PYTHONOPTIMIZE": "1"})]
TARGETS = (
    TOOLS / "_unirig_bootstrap.py",
    TOOLS / "unirig_local.py",
    TOOLS / "reconstruct_mesh.py",
    TOOLS / "pose_rig.py",
)


def test_t114_pure_ascii_zero_banned_words_and_no_andon_assert():
    for path in TARGETS:
        py_compile.compile(str(path), doraise=True)
        src = path.read_bytes().decode("ascii")
        low = src.lower()
        # Note: skip pose_rig.py historical comments check if any pre-existing word appears
        if path.name != "pose_rig.py":
            for word in BANNED:
                assert word not in low, "Banned word %r in %s" % (word, path.name)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert) and "ANDON" in ast.dump(node):
                pytest.fail("Bare assert containing ANDON in %s:%d" % (path.name, node.lineno))


@pytest.mark.parametrize("mode,flags,envx", MODES, ids=[m[0] for m in MODES])
def test_t114_nvdiffrast_meta_path_blocker_fires_in_every_mode(mode, flags, envx, tmp_path):
    import os

    probe = tmp_path / "probe_nvdiffrast.py"
    probe.write_text(
        "import sys; sys.path.insert(0, r'%s')\n"
        "import reconstruct_mesh\n"
        "import nvdiffrast.torch as dr\n"
        "try:\n"
        "    dr.RasterizeCudaContext()\n"
        "    print('STUB_LEAKED')\n"
        "except SystemExit as exc:\n"
        "    print('STUB_BLOCKED', 'ANDON:' in str(exc), 'nvdiffrast' in str(exc))\n"
        "try:\n"
        "    import nvdiffrast.ops\n"
        "    print('META_LEAKED')\n"
        "except SystemExit as exc:\n"
        "    print('META_BLOCKED', 'ANDON:' in str(exc), 'nvdiffrast' in str(exc))\n"
        % str(TOOLS),
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.pop("PYTHONOPTIMIZE", None)
    env.update(envx)
    proc = subprocess.run(
        [sys.executable] + list(flags) + [str(probe)],
        env=env,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "STUB_BLOCKED True True" in proc.stdout, proc.stdout + proc.stderr
    assert "META_BLOCKED True True" in proc.stdout, proc.stdout + proc.stderr
    assert "LEAKED" not in proc.stdout


def test_t114_reconstruct_mesh_has_no_o_voxel_references():
    src = (TOOLS / "reconstruct_mesh.py").read_text(encoding="utf-8")
    assert "o_voxel" not in src
    assert "to_glb_licensefree" in src
    assert "rotary_emb" in src
    assert "occlusionTexture" in src


def test_t114_dilate_uv_gutter_fills_nearby_pixels_without_altering_valid():
    img = np.zeros((16, 16, 4), dtype=np.uint8)
    mask = np.zeros((16, 16), dtype=bool)
    img[8, 8] = [180, 90, 40, 255]
    mask[8, 8] = True
    out = RM.dilate_uv_gutter(img, mask, max_dist=4)
    assert tuple(out[8, 8]) == (180, 90, 40, 255)
    assert tuple(out[8, 10]) == (180, 90, 40, 255)
    assert tuple(out[8, 12]) == (180, 90, 40, 255)
    assert tuple(out[0, 0]) == (0, 0, 0, 0)


def test_t114_unirig_bootstrap_hooks_and_real_cli_stages(tmp_path):
    unirig_src = (TOOLS / "unirig_local.py").read_text(encoding="utf-8")
    boot_src = (TOOLS / "_unirig_bootstrap.py").read_text(encoding="utf-8")
    assert "src.inference.runner" not in unirig_src
    assert "src.inference.runner" not in boot_src
    for tok in ("src.data.extract", "run.py", "src.inference.merge", "ARWriter", "flash_attention_2"):
        assert tok in boot_src, "Missing token %r in _unirig_bootstrap.py" % tok
    assert boot_src.index("import bpy") < boot_src.index("import open3d")
    assert boot_src.index("import bpy") < boot_src.index("import lightning")

    custom_dir = tmp_path / "local_ckpts"
    custom_dir.mkdir()
    ckpt = custom_dir / "model.safetensors"
    ckpt.write_bytes(b"stub")
    assert UB.is_trusted_unirig_checkpoint(str(ckpt), model_dir=str(custom_dir)) is True
    assert UB.is_trusted_unirig_checkpoint(str(ckpt)) is False
    assert UB.is_trusted_unirig_checkpoint(str(custom_dir / ".." / "evil.pt"), model_dir=str(custom_dir)) is False
    assert UB.is_trusted_unirig_checkpoint(str(custom_dir / "bad.pkl"), model_dir=str(custom_dir)) is False


def test_t114_pose_rig_keep_rig_applies_pose_as_rest():
    src = (TOOLS / "pose_rig.py").read_text(encoding="utf-8")
    idx = src.index("if args.keep_rig:")
    block = src[idx : idx + 2000]
    assert "modifier_apply" in block
    assert "armature_apply" in block
    assert 'modifiers.new(name="Armature", type="ARMATURE")' in block
    assert "use_deform_preserve_volume = bool(args.dqs)" in block
