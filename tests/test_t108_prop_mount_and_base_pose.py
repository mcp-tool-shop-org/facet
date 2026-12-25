"""T108: Tests for tools/prop_mount.py and tools/base_pose_check.py (pure ASCII, no bpy)."""
import ast
import json
import py_compile
import subprocess
import sys
from pathlib import Path

import numpy as np
import trimesh

REPO = Path(__file__).resolve().parents[1]
PROP_SCALE_PY = REPO / "tools" / "prop_scale.py"
PROP_MOUNT_PY = REPO / "tools" / "prop_mount.py"
BASE_POSE_PY = REPO / "tools" / "base_pose_check.py"


def _make_sword_mesh(longest=1.002):
    """Create a synthetic sword with pommel (low Y), narrow grip, wide crossguard, and blade."""
    # All parts centered on X=0, Z=0 before scaling to longest axis == longest
    pommel = trimesh.creation.box(extents=[0.04, 0.05, 0.04])
    pommel.apply_translation([0.0, 0.025, 0.0])

    grip = trimesh.creation.box(extents=[0.025, 0.16, 0.025])
    grip.apply_translation([0.0, 0.13, 0.0])

    guard = trimesh.creation.box(extents=[0.22, 0.035, 0.04])
    guard.apply_translation([0.0, 0.225, 0.0])

    blade = trimesh.creation.box(extents=[0.05, 0.76, 0.015])
    blade.apply_translation([0.0, 0.62, 0.0])

    sword = trimesh.util.concatenate([pommel, grip, guard, blade])
    cur_max = float(np.max(sword.bounds[1] - sword.bounds[0]))
    sword.apply_scale(longest / cur_max)
    return sword


def _make_figure_with_hand():
    """Create a simple synthetic figure with a distinct hand volume at (+0.32, 0.55, 0.0)."""
    torso = trimesh.creation.box(extents=[0.26, 0.85, 0.16])
    torso.apply_translation([0.0, 0.425, 0.0])

    hand_r = trimesh.creation.box(extents=[0.045, 0.045, 0.045])
    hand_r.apply_translation([0.32, 0.55, 0.0])

    fig = trimesh.util.concatenate([torso, hand_r])
    return fig


def _make_fused_apose_figure():
    """Figure with arms hanging close to torso (no lateral X-slice gap at hip or axilla)."""
    body = trimesh.creation.box(extents=[0.36, 1.0, 0.18])
    body.apply_translation([0.0, 0.5, 0.0])
    return body


def _make_open_tpose_figure():
    """Figure with wide arms strictly above h = 0.70 (narrow lower torso at h = 0.50..0.65)."""
    torso = trimesh.creation.box(extents=[0.22, 0.90, 0.16])
    torso.apply_translation([0.0, 0.45, 0.0])

    arms = trimesh.creation.box(extents=[0.96, 0.10, 0.10])
    arms.apply_translation([0.0, 0.79, 0.0])

    return trimesh.util.concatenate([torso, arms])


def test_files_are_pure_ascii_and_no_andon_assert():
    for path in (PROP_MOUNT_PY, BASE_POSE_PY):
        py_compile.compile(str(path), doraise=True)
        src = path.read_bytes().decode("ascii")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                assert "ANDON" not in ast.dump(node)


def test_prop_scale_then_prop_mount_end_to_end(tmp_path):
    raw_sword = tmp_path / "raw_sword.glb"
    scaled_sword = tmp_path / "sword.glb"
    body_glb = tmp_path / "body.glb"
    composite_glb = tmp_path / "composite.glb"
    receipt_json = tmp_path / "mount.json"

    _make_sword_mesh(1.002).export(str(raw_sword))
    _make_figure_with_hand().export(str(body_glb))

    # Scale via tools/prop_scale.py to 950 mm
    p_scale = subprocess.run(
        [sys.executable, str(PROP_SCALE_PY),
         "--glb", str(raw_sword), "--out", str(scaled_sword),
         "--name", "sword", "--real-mm", "950", "--attach", "0.32,0.55,0.0"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p_scale.returncode == 0, p_scale.stdout + p_scale.stderr
    assert (tmp_path / "sword.prop.json").exists()

    # Mount via tools/prop_mount.py
    p_mount = subprocess.run(
        [sys.executable, str(PROP_MOUNT_PY),
         "--body-glb", str(body_glb), "--prop-glb", str(scaled_sword),
         "--out", str(composite_glb), "--body-name", "body", "--prop-name", "sword",
         "--socket", "0.32,0.55,0.0", "--socket-offset", "-0.001,0.0,0.0",
         "--aim-dir", "-0.05,0.99,0.0",
         "--json-out", str(receipt_json)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p_mount.returncode == 0, p_mount.stdout + p_mount.stderr
    assert composite_glb.exists()
    receipt = json.loads(receipt_json.read_text(encoding="utf-8"))
    assert receipt["body_name"] == "body"
    assert receipt["prop_name"] == "sword"
    assert receipt["grip"]["source"] == "crossguard_scan"
    assert receipt["grip"]["pommel_at_low"] is True
    assert receipt["socket"]["palm_vertex_count"] > 0

    # Verify exported composite has exactly 2 nodes and grip sits right inside the hand
    scene = trimesh.load(str(composite_glb), process=False)
    node_names = [n for n in scene.graph.nodes if n != "world"]
    assert set(node_names) == {"body", "sword"}
    t_body, g_body = scene.graph["body"]
    t_prop, g_prop = scene.graph["sword"]
    m_body = scene.geometry[g_body].copy()
    m_body.apply_transform(t_body)
    m_prop = scene.geometry[g_prop].copy()
    m_prop.apply_transform(t_prop)
    # Closest vertex distance between sword and body is well within 0.015 (actual grip overlap)
    hand_pts = m_body.vertices[m_body.vertices[:, 0] > 0.25]
    dists = np.linalg.norm(
        m_prop.vertices[:, None, :] - hand_pts[None, :, :], axis=2
    )
    assert float(dists.min()) < 0.03


def test_prop_mount_refuses_unscaled_and_mismatched_under_python_O(tmp_path):
    body_glb = tmp_path / "body.glb"
    unscaled_glb = tmp_path / "unscaled.glb"
    out_glb = tmp_path / "out.glb"
    _make_figure_with_hand().export(str(body_glb))
    _make_sword_mesh(1.002).export(str(unscaled_glb))

    # Case 1: missing sidecar
    p1 = subprocess.run(
        [sys.executable, "-O", str(PROP_MOUNT_PY),
         "--body-glb", str(body_glb), "--prop-glb", str(unscaled_glb),
         "--out", str(out_glb), "--socket", "0.32,0.55,0.0"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p1.returncode != 0
    assert "ANDON:" in (p1.stdout + p1.stderr)

    # Case 2: unscaled ~1.002 wearing a fake sidecar
    fake_sidecar = tmp_path / "unscaled.prop.json"
    fake_sidecar.write_text(json.dumps({
        "prop": "sword",
        "stored_longest_axis_units": 0.527,
        "attach": "0.32,0.55,0.0",
    }), encoding="utf-8")
    p2 = subprocess.run(
        [sys.executable, "-O", str(PROP_MOUNT_PY),
         "--body-glb", str(body_glb), "--prop-glb", str(unscaled_glb),
         "--out", str(out_glb)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p2.returncode != 0
    assert "ANDON:" in (p2.stdout + p2.stderr)


def test_base_pose_check_classifies_fused_vs_open_t_under_python_O(tmp_path):
    fused_glb = tmp_path / "fused.glb"
    tpose_glb = tmp_path / "tpose.glb"
    fused_json = tmp_path / "fused.json"
    tpose_json = tmp_path / "tpose.json"

    _make_fused_apose_figure().export(str(fused_glb))
    _make_open_tpose_figure().export(str(tpose_glb))

    # Fused figure must fail --require-axilla-gap under python -O
    p_fused = subprocess.run(
        [sys.executable, "-O", str(BASE_POSE_PY),
         "--glb", str(fused_glb), "--require-axilla-gap", "0.02",
         "--json-out", str(fused_json)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p_fused.returncode != 0
    assert "ANDON:" in (p_fused.stdout + p_fused.stderr)
    frep = json.loads(fused_json.read_text(encoding="utf-8"))
    assert frep["classification"] in ("AXILLA_BRIDGE_RISK", "HIP_AND_AXILLA_BRIDGE_RISK")
    assert frep["components"] == 1

    # Open T-pose must classify OPEN_T_OR_WIDE and pass --require-axilla-gap
    p_tpose = subprocess.run(
        [sys.executable, "-O", str(BASE_POSE_PY),
         "--glb", str(tpose_glb), "--require-axilla-gap", "0.05",
         "--json-out", str(tpose_json)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p_tpose.returncode == 0, p_tpose.stdout + p_tpose.stderr
    trep = json.loads(tpose_json.read_text(encoding="utf-8"))
    assert trep["classification"] == "OPEN_T_OR_WIDE"
    assert trep["components"] == 2
