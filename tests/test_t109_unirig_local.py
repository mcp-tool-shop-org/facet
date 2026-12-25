"""T109: Hermetic tests for tools/unirig_local.py (no GPU, no unirig-env, pure ASCII)."""
import ast
import json
import os
import py_compile
import stat
import struct
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO / "tools"
UNIRIG_PY = TOOLS_DIR / "unirig_local.py"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import unirig_local as ul  # noqa: E402


def _make_minimal_glb(path, verts=None, joints=0):
    """Write a minimal glTF 2.0 GLB with POSITION accessor and optional skin joints."""
    if verts is None:
        verts = [
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
        ]
    bin_data = b"".join(struct.pack("<fff", *v) for v in verts)
    while len(bin_data) % 4 != 0:
        bin_data += b"\x00"

    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]

    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(bin_data)}],
        "accessors": [{
            "bufferView": 0,
            "byteOffset": 0,
            "componentType": 5126,
            "count": len(verts),
            "type": "VEC3",
            "min": [min(xs), min(ys), min(zs)],
            "max": [max(xs), max(ys), max(zs)],
        }],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"mesh": 0, "name": "body"}],
    }
    if joints > 0:
        joint_indices = []
        for idx in range(joints):
            joint_indices.append(len(gltf["nodes"]))
            gltf["nodes"].append({"name": "bone_%d" % idx})
        gltf["skins"] = [{"joints": joint_indices}]

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    j_hdr = struct.pack("<II", len(json_bytes), 0x4E4F534A)
    b_hdr = struct.pack("<II", len(bin_data), 0x004E4942)
    Path(path).write_bytes(header + j_hdr + json_bytes + b_hdr + bin_data)


def test_pure_ascii_and_no_andon_assert():
    py_compile.compile(str(UNIRIG_PY), doraise=True)
    src = UNIRIG_PY.read_bytes().decode("ascii")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            if "ANDON" in ast.dump(node):
                pytest.fail("Bare assert containing ANDON is forbidden in tools/unirig_local.py")

    # Confirm no top-level bpy/open3d/lightning imports
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in ("bpy", "open3d", "lightning"):
                    pytest.fail("Disallowed top-level import: %s" % top)
        if isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in ("bpy", "open3d", "lightning"):
                pytest.fail("Disallowed top-level import-from: %s" % top)


def test_rewrite_attn_to_sdpa_nested():
    raw = {
        "model": {
            "attn_implementation": "flash_attention_2",
            "layers": [
                {"backend": "flash_attention_2", "heads": 8},
                {"backend": "eager", "heads": 4},
            ],
        },
        "keep_me": "unchanged",
        "count": 3,
    }
    rewritten = ul.rewrite_attn_to_sdpa(raw)
    assert rewritten["model"]["attn_implementation"] == "sdpa"
    assert rewritten["model"]["layers"][0]["backend"] == "sdpa"
    assert rewritten["model"]["layers"][1]["backend"] == "eager"
    assert rewritten["model"]["layers"][0]["heads"] == 8
    assert rewritten["keep_me"] == "unchanged"
    assert rewritten["count"] == 3
    # Original dict stays untouched
    assert raw["model"]["attn_implementation"] == "flash_attention_2"


def test_is_trusted_unirig_checkpoint():
    hf_ckpt = "/home/user/.cache/huggingface/hub/models--VAST-AI--UniRig/snapshots/abc/model.ckpt"
    hf_safe = "C:\\cache\\models--VAST-AI--UniRig\\snapshots\\abc\\weights.safetensors"
    repo_pt = "E:/AI-Models/UniRig/checkpoints/skeleton.pt"

    assert ul.is_trusted_unirig_checkpoint(
        hf_ckpt, trusted_cache_roots=["/home/user/.cache/huggingface/hub"]
    ) is True
    assert ul.is_trusted_unirig_checkpoint(
        hf_safe, trusted_cache_roots=["C:\\cache"]
    ) is True
    assert ul.is_trusted_unirig_checkpoint(repo_pt, unirig_repo="E:/AI-Models/UniRig") is True

    # Reject untrusted paths (including unanchored models--VAST-AI--UniRig dirs), traversal, and disallowed extensions
    assert ul.is_trusted_unirig_checkpoint("/tmp/untrusted/models--VAST-AI--UniRig/snapshots/abc/model.ckpt") is False
    assert ul.is_trusted_unirig_checkpoint("/tmp/evil.ckpt") is False
    assert ul.is_trusted_unirig_checkpoint("/tmp/evil.ckpt", unirig_repo="E:/AI-Models/UniRig") is False
    assert ul.is_trusted_unirig_checkpoint("models--VAST-AI--UniRig/../evil.ckpt") is False
    assert ul.is_trusted_unirig_checkpoint("E:/AI-Models/UniRig/../../evil.pt", unirig_repo="E:/AI-Models/UniRig") is False
    assert ul.is_trusted_unirig_checkpoint("models--VAST-AI--UniRig/snapshots/abc/payload.pkl") is False
    assert ul.is_trusted_unirig_checkpoint("") is False


def test_read_glb_summary_and_bootstrap_invariants(tmp_path):
    glb = tmp_path / "tri.glb"
    _make_minimal_glb(glb, verts=[(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 3.0, 4.0)], joints=2)
    info = ul.read_glb_summary(str(glb))
    assert info["valid_header"] is True
    assert info["position_vertex_count"] == 3
    assert info["bbox_min"] == [0.0, 0.0, 0.0]
    assert info["bbox_max"] == [2.0, 3.0, 4.0]
    assert info["joint_count"] == 2

    boot = ul.build_bootstrap_script("skeleton", str(glb), str(glb), "E:/AI-Models/UniRig", 42, "raw")
    assert boot.index("import bpy") < boot.index("import open3d")
    assert boot.index("import bpy") < boot.index("import lightning")
    assert "rewrite_attn_to_sdpa" in boot
    assert "is_trusted_unirig_checkpoint" in boot


def test_dry_run_exits_zero_and_writes_receipt(tmp_path):
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    receipt = tmp_path / "receipt.json"
    _make_minimal_glb(in_glb)

    proc = subprocess.run(
        [
            sys.executable, str(UNIRIG_PY),
            "--glb", str(in_glb),
            "--out", str(out_glb),
            "--convention", "mixamo",
            "--dry-run",
            "--json-out", str(receipt),
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "UNIRIG DRY-RUN OK" in proc.stdout
    data = json.loads(receipt.read_text(encoding="utf-8"))
    assert data["mode"] == "dry_run"
    assert [s["name"] for s in data["stages"][:2]] == ["skeleton", "skin"]
    assert data["input_summary"]["position_vertex_count"] == 3


def test_fail_closed_under_python_O(tmp_path):
    missing_glb = tmp_path / "nope.glb"
    corrupt_glb = tmp_path / "bad.glb"
    corrupt_glb.write_bytes(b"NOT_A_GLB_FILE")
    valid_glb = tmp_path / "ok.glb"
    out_glb = tmp_path / "out.glb"
    _make_minimal_glb(valid_glb)

    for target in (missing_glb, corrupt_glb):
        p = subprocess.run(
            [sys.executable, "-O", str(UNIRIG_PY), "--glb", str(target), "--out", str(out_glb), "--dry-run"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
        )
        assert p.returncode != 0
        if "ANDON:" not in (p.stdout + p.stderr):
            pytest.fail("Expected ANDON refusal for %s, got: %s" % (target, p.stdout + p.stderr))

    # Live mode with missing --unirig-python
    p_live = subprocess.run(
        [
            sys.executable, "-O", str(UNIRIG_PY),
            "--glb", str(valid_glb), "--out", str(out_glb),
            "--unirig-python", str(tmp_path / "missing_python.exe"),
            "--unirig-repo", str(tmp_path),
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p_live.returncode != 0
    if "ANDON:" not in (p_live.stdout + p_live.stderr):
        pytest.fail("Expected ANDON refusal for missing unirig-python")

    # --require-same-shape mismatch (vertex count and bbox)
    in_s = ul.read_glb_summary(str(valid_glb))
    diff_verts = tmp_path / "diff_verts.glb"
    _make_minimal_glb(diff_verts, verts=[(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)])
    with pytest.raises(SystemExit) as exc1:
        ul.check_same_shape(in_s, ul.read_glb_summary(str(diff_verts)))
    if "ANDON:" not in str(exc1.value):
        pytest.fail("Expected ANDON refusal on vertex count mismatch")

    diff_bbox = tmp_path / "diff_bbox.glb"
    _make_minimal_glb(diff_bbox, verts=[(0, 0, 0), (1.05, 0, 0), (0, 1, 0)])
    with pytest.raises(SystemExit) as exc2:
        ul.check_same_shape(in_s, ul.read_glb_summary(str(diff_bbox)))
    if "ANDON:" not in str(exc2.value):
        pytest.fail("Expected ANDON refusal on bbox mismatch")


def test_live_mode_with_fake_python_strips_ocio_and_passes_same_shape(tmp_path):
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "rigged.glb"
    receipt = tmp_path / "live.json"
    repo_dir = tmp_path / "fake_unirig"
    repo_dir.mkdir()
    _make_minimal_glb(in_glb)

    # Lightweight fake python executable that confirms OCIO is stripped and writes 3-joint GLB
    helper_py = tmp_path / "fake_runner.py"
    helper_py.write_text(
        "import os, sys\n"
        "sys.path.insert(0, %r)\n"
        "from test_t109_unirig_local import _make_minimal_glb\n"
        "if 'OCIO' in os.environ:\n"
        "    raise SystemExit('OCIO leaked into child env')\n"
        "args = sys.argv[2:]\n"
        "out_p = args[args.index('--out-glb') + 1]\n"
        "stage = args[args.index('--stage') + 1]\n"
        "joints = 3 if stage == 'skin' else 1\n"
        "_make_minimal_glb(out_p, joints=joints)\n"
        "print('FAKE_STAGE_OK:' + stage)\n"
        % str(REPO / "tests"),
        encoding="utf-8",
    )
    if os.name == "nt":
        fake_py = tmp_path / "fake_unirig_python.cmd"
        fake_py.write_text(
            "@echo off\r\n\"%s\" \"%s\" %%*\r\n" % (sys.executable, str(helper_py)),
            encoding="utf-8",
        )
    else:
        fake_py = tmp_path / "fake_unirig_python.sh"
        fake_py.write_text(
            "#!/bin/sh\nexec \"%s\" \"%s\" \"$@\"\n" % (sys.executable, str(helper_py)),
            encoding="utf-8",
        )
        fake_py.chmod(fake_py.stat().st_mode | stat.S_IXUSR)

    env = dict(os.environ)
    env["OCIO"] = "/some/leaky/config.ocio"

    proc = subprocess.run(
        [
            sys.executable, str(UNIRIG_PY),
            "--glb", str(in_glb),
            "--out", str(out_glb),
            "--unirig-repo", str(repo_dir),
            "--unirig-python", str(fake_py),
            "--require-same-shape",
            "--seed", "77",
            "--json-out", str(receipt),
        ],
        env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "UNIRIG OK:" in proc.stdout
    data = json.loads(receipt.read_text(encoding="utf-8"))
    assert data["mode"] == "live"
    assert data["output_summary"]["joint_count"] == 3
    assert data["shape_bbox_max_delta"] == 0.0
    assert len(data["stage_results"]) == 2
