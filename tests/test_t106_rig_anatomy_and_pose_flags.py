"""T106: Rig anatomy classifier and pose_rig.py flag/kNN verification (hermetic, no bpy)."""
import ast
import importlib.util
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
RIG_ANATOMY_PY = REPO / "tools" / "rig_anatomy.py"
POSE_RIG_PY = REPO / "tools" / "pose_rig.py"
RIG_REPORT_PY = REPO / "tools" / "verify" / "rig_report.py"


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build_glb(nodes, joint_indices, bin_bytes=None, with_skin=True):
    """Build a minimal valid glTF 2.0 GLB with POSITION, JOINTS_0, WEIGHTS_0."""
    if bin_bytes is None:
        pos = np.array([
            [0.0, 0.0, 0.0],
            [0.1, 0.5, 0.0],
            [-0.1, 1.0, 0.0],
            [0.0, 1.6, 0.0],
        ], dtype=np.float32)
        joints = np.array([
            [0, 0, 0, 0],
            [0, 1, 0, 0],
            [1, 2, 0, 0],
            [2, 0, 0, 0],
        ], dtype=np.uint8)
        weights = np.array([
            [1.0, 0.0, 0.0, 0.0],
            [0.5, 0.5, 0.0, 0.0],
            [0.3, 0.7, 0.0, 0.0],
            [1.0, 0.0, 0.0, 0.0],
        ], dtype=np.float32)
        bin_bytes = pos.tobytes() + joints.tobytes() + weights.tobytes()

    attrs = {"POSITION": 0}
    accessors = [
        {
            "bufferView": 0,
            "componentType": 5126,
            "count": 4,
            "type": "VEC3",
            "min": [-0.1, 0.0, 0.0],
            "max": [0.1, 1.6, 0.0],
        }
    ]
    buffer_views = [
        {"buffer": 0, "byteOffset": 0, "byteLength": 48}
    ]
    if with_skin:
        attrs["JOINTS_0"] = 1
        attrs["WEIGHTS_0"] = 2
        buffer_views.extend([
            {"buffer": 0, "byteOffset": 48, "byteLength": 16},
            {"buffer": 0, "byteOffset": 64, "byteLength": 64},
        ])
        accessors.extend([
            {"bufferView": 1, "componentType": 5121, "count": 4, "type": "VEC4"},
            {"bufferView": 2, "componentType": 5126, "count": 4, "type": "VEC4"},
        ])

    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_bytes)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
        "meshes": [{"name": "body", "primitives": [{"attributes": attrs}]}],
        "nodes": nodes,
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    if with_skin:
        gltf["skins"] = [{"joints": list(joint_indices)}]

    json_raw = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(json_raw) % 4)) % 4
    if pad:
        json_raw += b" " * pad

    total_len = 12 + 8 + len(json_raw) + 8 + len(bin_bytes)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    jhead = struct.pack("<II", len(json_raw), 0x4E4F534A)
    bhead = struct.pack("<II", len(bin_bytes), 0x004E4942)
    return header + jhead + json_raw + bhead + bin_bytes, bin_bytes


def _make_node(name, pos, children=None):
    node = {"name": name, "translation": [float(pos[0]), float(pos[1]), float(pos[2])]}
    if children:
        node["children"] = list(children)
    return node


def _build_34_joint_biped():
    """Synthetic 34-joint UniRig-style biped (generic bone_0..bone_33) in Y-up."""
    nodes = []

    def add(pos, children=None):
        idx = len(nodes)
        nodes.append(_make_node("bone_%d" % idx, pos, children))
        return idx

    # All positions are LOCAL relative to parent; we build parent->child links after
    raw_specs = [
        # 0: hips (root)
        ((0.0, 0.95, 0.0), [1, 26, 30]),
        # 1: spine, 2: spine1, 3: chest
        ((0.0, 0.12, 0.0), [2]),
        ((0.0, 0.12, 0.0), [3]),
        ((0.0, 0.14, 0.0), [4, 6, 16]),
        # 4: neck, 5: head
        ((0.0, 0.12, 0.0), [5]),
        ((0.0, 0.16, 0.0), []),
        # Left arm (+X): 6 clav, 7 upper, 8 fore, 9 hand
        ((0.06, 0.04, 0.0), [7]),
        ((0.14, 0.0, 0.0), [8]),
        ((0.26, 0.0, 0.0), [9]),
        ((0.24, 0.0, 0.0), [10, 12, 14]),
        # Left fingers: thumb(10,11), index(12,13), middle(14,15)
        ((0.04, 0.0, 0.05), [11]),
        ((0.04, 0.0, 0.03), []),
        ((0.06, 0.0, 0.01), [13]),
        ((0.05, 0.0, 0.0), []),
        ((0.06, 0.0, -0.02), [15]),
        ((0.05, 0.0, 0.0), []),
        # Right arm (-X): 16 clav, 17 upper, 18 fore, 19 hand
        ((-0.06, 0.04, 0.0), [17]),
        ((-0.14, 0.0, 0.0), [18]),
        ((-0.26, 0.0, 0.0), [19]),
        ((-0.24, 0.0, 0.0), [20, 22, 24]),
        # Right fingers: thumb(20,21), index(22,23), middle(24,25)
        ((-0.04, 0.0, 0.05), [21]),
        ((-0.04, 0.0, 0.03), []),
        ((-0.06, 0.0, 0.01), [23]),
        ((-0.05, 0.0, 0.0), []),
        ((-0.06, 0.0, -0.02), [25]),
        ((-0.05, 0.0, 0.0), []),
        # Left leg (+X): 26 thigh, 27 shin, 28 foot, 29 toe
        ((0.10, -0.05, 0.0), [27]),
        ((0.0, -0.42, 0.0), [28]),
        ((0.0, -0.42, 0.0), [29]),
        ((0.0, -0.04, 0.12), []),
        # Right leg (-X): 30 thigh, 31 shin, 32 foot, 33 toe
        ((-0.10, -0.05, 0.0), [31]),
        ((0.0, -0.42, 0.0), [32]),
        ((0.0, -0.42, 0.0), [33]),
        ((0.0, -0.04, 0.12), []),
    ]
    for pos, ch in raw_specs:
        add(pos, ch)
    assert len(nodes) == 34
    return nodes, list(range(34))


def _build_27_joint_dragon(with_wings=True):
    """Synthetic 27-joint Dragon creature (spine, neck/head, tail, 4 legs, optional wings)."""
    nodes = []

    def add(pos, children=None):
        idx = len(nodes)
        nodes.append(_make_node("bone_%d" % idx, pos, children))
        return idx

    chest_children = [4, 7, 10]
    if with_wings:
        chest_children.extend([13, 16])

    raw_specs = [
        # 0: pelvis (root)
        ((0.0, 0.8, 0.0), [1, 19, 22, 25]),
        # 1..3: torso -> chest
        ((0.0, 0.05, 0.25), [2]),
        ((0.0, 0.05, 0.25), [3]),
        ((0.0, 0.05, 0.25), chest_children),
        # 4..6: neck -> head
        ((0.0, 0.15, 0.20), [5]),
        ((0.0, 0.15, 0.20), [6]),
        ((0.0, 0.05, 0.20), []),
        # 7..9: front leg L
        ((0.20, -0.10, 0.0), [8]),
        ((0.0, -0.35, 0.0), [9]),
        ((0.0, -0.35, 0.05), []),
        # 10..12: front leg R
        ((-0.20, -0.10, 0.0), [11]),
        ((0.0, -0.35, 0.0), [12]),
        ((0.0, -0.35, 0.05), []),
        # 13..15: dorsal wing L (or extra spine when with_wings=False)
        ((0.18, 0.25, -0.05), [14]),
        ((0.40, 0.30, -0.05), [15]),
        ((0.40, 0.15, -0.05), []),
        # 16..18: dorsal wing R
        ((-0.18, 0.25, -0.05), [17]),
        ((-0.40, 0.30, -0.05), [18]),
        ((-0.40, 0.15, -0.05), []),
        # 19..21: hind leg L
        ((0.22, -0.08, 0.0), [20]),
        ((0.0, -0.36, 0.0), [21]),
        ((0.0, -0.36, 0.06), []),
        # 22..24: hind leg R
        ((-0.22, -0.08, 0.0), [23]),
        ((0.0, -0.36, 0.0), [24]),
        ((0.0, -0.36, 0.06), []),
        # 25..26: tail
        ((0.0, -0.05, -0.30), [26]),
        ((0.0, -0.05, -0.35), []),
    ]
    for pos, ch in raw_specs:
        add(pos, ch)
    if not with_wings:
        # Remove wing branches to test pure quadruped
        nodes[3]["children"] = [4, 7, 10]
        keep = [i for i in range(27) if i not in (13, 14, 15, 16, 17, 18)]
        return nodes, keep
    assert len(nodes) == 27
    return nodes, list(range(27))


def test_files_are_pure_ascii():
    for p in (RIG_ANATOMY_PY, POSE_RIG_PY):
        raw = p.read_bytes()
        assert raw.decode("ascii") is not None


def test_biped_34_joint_mixamo_and_armature_preserve_bin(tmp_path):
    nodes, joints = _build_34_joint_biped()
    glb_bytes, orig_bin = _build_glb(nodes, joints)
    in_glb = tmp_path / "biped.glb"
    in_glb.write_bytes(glb_bytes)

    rig_mod = _load_module("rig_anatomy", RIG_ANATOMY_PY)

    for conv in ("mixamo", "armature"):
        out_glb = tmp_path / ("biped_%s.glb" % conv)
        rep_json = tmp_path / ("biped_%s.json" % conv)
        proc = subprocess.run(
            [sys.executable, str(RIG_ANATOMY_PY),
             "--glb", str(in_glb), "--out", str(out_glb),
             "--convention", conv, "--report", "--json-out", str(rep_json)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        rep = json.loads(rep_json.read_text(encoding="utf-8"))
        assert rep["archetype"] == "biped"
        assert rep["convention"] == conv
        assert rep["joint_count"] == 34
        assert rep["details"]["has_clavicles"] is True
        assert rep["details"]["finger_joint_count"] == 12

        out_gltf, out_bin = rig_mod.read_glb_chunks(str(out_glb))
        assert out_bin == orig_bin
        names = {n["name"] for n in out_gltf["nodes"]}
        if conv == "mixamo":
            assert "mixamorig:Hips" in names
            assert "mixamorig:LeftShoulder" in names
            assert "mixamorig:RightArm" in names
            assert "mixamorig:LeftHand" in names
            assert "mixamorig:LeftUpLeg" in names
            assert "mixamorig:RightToeBase" in names
        else:
            assert "hips" in names
            assert "clavicle_l" in names
            assert "upper_arm_r" in names
            assert "hand_l" in names
            assert "thigh_l" in names
            assert "toe_r" in names

        # Compatible with tools/verify/rig_report.py --require-skin
        rr = subprocess.run(
            [sys.executable, str(RIG_REPORT_PY), "--glb", str(out_glb), "--require-skin"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
        )
        assert rr.returncode == 0, rr.stdout + rr.stderr
        assert "RIG REPORT OK" in rr.stdout


def test_dragon_27_joint_winged_beast_and_quadruped(tmp_path):
    rig_mod = _load_module("rig_anatomy", RIG_ANATOMY_PY)

    # Winged dragon
    nodes, joints = _build_27_joint_dragon(with_wings=True)
    glb_bytes, orig_bin = _build_glb(nodes, joints)
    in_glb = tmp_path / "dragon.glb"
    in_glb.write_bytes(glb_bytes)
    out_glb = tmp_path / "dragon_out.glb"
    rep_json = tmp_path / "dragon.json"

    proc = subprocess.run(
        [sys.executable, str(RIG_ANATOMY_PY),
         "--glb", str(in_glb), "--out", str(out_glb),
         "--convention", "armature", "--json-out", str(rep_json)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rep = json.loads(rep_json.read_text(encoding="utf-8"))
    assert rep["archetype"] == "winged_beast"
    assert rep["joint_count"] == 27
    assert rep["details"]["tail_joint_count"] == 2
    assert rep["details"]["wing_joint_count"] == 6
    _g, out_bin = rig_mod.read_glb_chunks(str(out_glb))
    assert out_bin == orig_bin

    # Wingless quadruped
    qnodes, qjoints = _build_27_joint_dragon(with_wings=False)
    qbytes, qbin = _build_glb(qnodes, qjoints)
    qin = tmp_path / "quad.glb"
    qin.write_bytes(qbytes)
    qrep_json = tmp_path / "quad.json"
    proc2 = subprocess.run(
        [sys.executable, str(RIG_ANATOMY_PY),
         "--glb", str(qin), "--convention", "mixamo", "--json-out", str(qrep_json)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert proc2.returncode == 0, proc2.stdout + proc2.stderr
    qrep = json.loads(qrep_json.read_text(encoding="utf-8"))
    assert qrep["archetype"] == "quadruped"
    assert qrep["details"]["tail_joint_count"] == 2
    assert qrep["details"]["wing_joint_count"] == 0


def test_fail_closed_andon_under_python_O(tmp_path):
    # Skinless GLB
    nodes, joints = _build_34_joint_biped()
    skinless_bytes, _b = _build_glb(nodes, joints, with_skin=False)
    skinless_path = tmp_path / "skinless.glb"
    skinless_path.write_bytes(skinless_bytes)

    p1 = subprocess.run(
        [sys.executable, "-O", str(RIG_ANATOMY_PY), "--glb", str(skinless_path), "--report"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p1.returncode != 0
    assert "ANDON:" in (p1.stdout + p1.stderr)

    # Corrupt GLB
    corrupt_path = tmp_path / "corrupt.glb"
    corrupt_path.write_bytes(b"not a glb at all")
    p2 = subprocess.run(
        [sys.executable, "-O", str(RIG_ANATOMY_PY), "--glb", str(corrupt_path), "--report"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120
    )
    assert p2.returncode != 0
    assert "ANDON:" in (p2.stdout + p2.stderr)


def test_pose_rig_compile_flags_and_numpy_knn_fallback(monkeypatch):
    py_compile.compile(str(POSE_RIG_PY), doraise=True)
    src = POSE_RIG_PY.read_text(encoding="ascii")
    tree = ast.parse(src)
    # No bare assert mentioning ANDON
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            assert "ANDON" not in ast.dump(node)

    pose_mod = _load_module("pose_rig", POSE_RIG_PY)
    args = pose_mod.parse_args([
        "--glb", "in.glb", "--out", "out.glb",
        "--set", "mixamorig:LeftArm=1,0,0",
        "--rotate", "mixamorig:LeftArm=0,0,1,45",
        "--dqs", "--clavicle-split", "0.35",
        "--knn-smooth", "2", "--knn-k", "12", "--knn-sigma", "0.015", "--knn-radius", "0.05",
        "--keep-rig",
    ])
    assert args.dqs is True
    assert args.keep_rig is True
    assert args.clavicle_split == pytest.approx(0.35)
    assert args.knn_smooth == 2
    assert args.knn_k == 12
    assert args.rotate == ["mixamorig:LeftArm=0,0,1,45"]

    # Force pure-NumPy fallback by blocking scipy.spatial import
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name.startswith("scipy"):
            raise ImportError("scipy disabled for fallback test")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    pts = np.array([
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],   # welded duplicate
        [0.005, 0.0, 0.0],
        [0.5, 0.0, 0.0],   # far point outside radius
    ], dtype=np.float64)
    w = np.array([
        [1.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64)
    sm = pose_mod.knn_smooth_weights(pts, w, passes=1, k=4, sigma=0.010, radius=0.020)
    assert sm.shape == w.shape
    assert np.allclose(sm.sum(axis=1), 1.0, atol=1e-9)
    # Welded duplicates match identically
    assert np.allclose(sm[0], sm[1], atol=1e-12)
    # Far point isolated outside radius keeps its weight
    assert sm[3, 4] == pytest.approx(1.0)

    # Exercise >512-point 3D spatial-grid cell-list branch against brute-force parity
    rng = np.random.default_rng(106)
    cloud = rng.uniform(-0.2, 0.2, size=(640, 3))
    d_grid, i_grid = pose_mod._query_knn_numpy(cloud, 8, 0.06)
    d_brute, _i_brute = pose_mod._query_knn_numpy_brute(cloud, 8, 0.06 * 0.06)
    assert np.allclose(
        np.where(np.isfinite(d_grid), d_grid, -1.0),
        np.where(np.isfinite(d_brute), d_brute, -1.0),
        atol=1e-12,
    )


def test_apose_low_fingers_biped_and_two_hub_long_quadruped():
    rig_mod = _load_module("rig_anatomy", RIG_ANATOMY_PY)

    # 1) A-pose biped whose finger leaves hang below pelvis Y (like narrow A-pose Drell)
    nodes, joints = _build_34_joint_biped()
    # Drop left and right upper_arm/forearm/hand vertically so finger leaves sit below hips (Y=0.95)
    nodes[7]["translation"] = [0.06, -0.18, 0.0]
    nodes[8]["translation"] = [0.03, -0.22, 0.0]
    nodes[9]["translation"] = [0.02, -0.18, 0.0]
    nodes[17]["translation"] = [-0.06, -0.18, 0.0]
    nodes[18]["translation"] = [-0.03, -0.22, 0.0]
    nodes[19]["translation"] = [-0.02, -0.18, 0.0]
    glb_bytes, _b = _build_glb(nodes, joints)
    gltf_obj, _bin = rig_mod.read_glb_chunks_bytes(glb_bytes) if hasattr(rig_mod, "read_glb_chunks_bytes") else (json.loads(glb_bytes[20:20 + struct.unpack_from("<I", glb_bytes, 12)[0]].decode("utf-8")), b"")
    rep, _m = rig_mod.classify_and_map(gltf_obj, convention="armature")
    assert rep["archetype"] == "biped"
    assert rep["up_axis"] == "Y"

    # 2) Two-hub Y-up quadruped (hind legs on lumbar hub, front legs on chest hub, Z span > Y span)
    q_nodes = [
        _make_node("bone_0", (0.0, -0.065, 0.104), [1, 13]),     # root -> lumbar hub + tail
        _make_node("bone_1", (0.0, 0.019, 0.083), [2, 9, 11]),   # lumbar hub -> chest + hind legs
        _make_node("bone_2", (0.0, 0.036, 0.078), [3, 5, 7]),    # chest hub -> neck + front legs
        _make_node("bone_3", (0.0, 0.090, 0.100), [4]),          # neck
        _make_node("bone_4", (0.0, 0.030, 0.110), []),           # head (+Z=+0.475)
        _make_node("bone_5", (0.08, -0.08, 0.0), [6]),           # front leg L
        _make_node("bone_6", (0.04, -0.11, 0.01), []),           # front foot L (Y=-0.17)
        _make_node("bone_7", (-0.08, -0.08, 0.0), [8]),          # front leg R
        _make_node("bone_8", (-0.04, -0.11, 0.01), []),          # front foot R (Y=-0.17)
        _make_node("bone_9", (0.065, -0.11, -0.04), [10]),       # hind leg L
        _make_node("bone_10", (0.035, -0.10, -0.05), []),        # hind foot L (Y=-0.256)
        _make_node("bone_11", (-0.065, -0.11, -0.04), [12]),     # hind leg R
        _make_node("bone_12", (-0.035, -0.10, -0.05), []),       # hind foot R (Y=-0.256)
        _make_node("bone_13", (0.0, -0.10, -0.18), [14]),        # tail_0
        _make_node("bone_14", (0.0, -0.07, -0.27), []),          # tail_1 (-Z=-0.346)
    ]
    q_bytes, _qb = _build_glb(q_nodes, list(range(len(q_nodes))))
    q_gltf = json.loads(q_bytes[20:20 + struct.unpack_from("<I", q_bytes, 12)[0]].decode("utf-8"))
    q_rep, _qm = rig_mod.classify_and_map(q_gltf, convention="armature")
    assert q_rep["up_axis"] == "Y"
    assert q_rep["archetype"] == "quadruped"
    assert q_rep["details"]["hind_leg_joint_count"] == 4
    assert q_rep["details"]["front_leg_joint_count"] == 4
    assert q_rep["details"]["tail_joint_count"] == 2

