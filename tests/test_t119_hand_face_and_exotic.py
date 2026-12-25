"""Hermetic tests for Sprint 70 hand_face_rig.py and rig_anatomy exotic subtypes."""

import ast
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
HAND_TOOL = REPO / "tools" / "hand_face_rig.py"
ANAT_TOOL = REPO / "tools" / "rig_anatomy.py"

sys.path.insert(0, str(REPO / "tools"))
import hand_face_rig as hfr  # noqa: E402
import rig_anatomy as ra  # noqa: E402

CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _make_hand_face_glb(
    out_path,
    naming="standard",
    omit_phalange=None,
    zero_weight_phalange=None,
    include_head=True,
    include_face_and_morphs=False,
):
    """Build a synthetic skinned character GLB with 30 phalanges and a head grid."""
    phalanges = list(hfr.PHALANGE_NAMES_STD if naming == "standard" else hfr.PHALANGE_NAMES_FACET)
    if omit_phalange is not None:
        phalanges = [name for name in phalanges if name != omit_phalange]

    nodes = []
    # Node 0: root hips
    nodes.append({"name": "hips", "translation": [0.0, 0.9, 0.0], "children": []})
    joint_indices = [0]

    head_idx = None
    if include_head:
        head_idx = len(nodes)
        nodes.append({"name": "head", "translation": [0.0, 0.6, 0.0], "children": []})
        nodes[0]["children"].append(head_idx)
        joint_indices.append(head_idx)

    for pname in phalanges:
        idx = len(nodes)
        nodes.append({"name": pname, "translation": [0.01, 0.0, 0.0]})
        nodes[0]["children"].append(idx)
        joint_indices.append(idx)

    # Create a head+hand vertex cloud so every morph region has vertices
    verts = []
    joints_list = []
    weights_list = []

    # 30 vertices anchored to each phalange slot (or 0 weight if requested)
    for slot_idx, j_node in enumerate(joint_indices):
        j_name = nodes[j_node]["name"]
        verts.append([0.05 * (slot_idx % 5), 1.0 + 0.02 * (slot_idx // 5), 0.0])
        if zero_weight_phalange is not None and j_name == zero_weight_phalange:
            joints_list.append([0, 0, 0, 0])
            weights_list.append([1.0, 0.0, 0.0, 0.0])
        else:
            joints_list.append([slot_idx, 0, 0, 0])
            weights_list.append([1.0, 0.0, 0.0, 0.0])

    # Add a 5x5x2 front/back grid around the head region weighted to head_idx (slot 1)
    head_slot = 1 if include_head else 0
    for iy in range(5):
        y = 1.35 + 0.08 * iy
        for ix in range(5):
            x = -0.12 + 0.06 * ix
            verts.append([x, y, 0.12])
            joints_list.append([head_slot, 0, 0, 0])
            weights_list.append([1.0, 0.0, 0.0, 0.0])
            verts.append([x, y, -0.12])
            joints_list.append([head_slot, 0, 0, 0])
            weights_list.append([1.0, 0.0, 0.0, 0.0])

    pos_arr = np.asarray(verts, dtype=np.float32)
    j_arr = np.asarray(joints_list, dtype=np.uint16)
    w_arr = np.asarray(weights_list, dtype=np.float32)

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, len(nodes)]}],
        "nodes": nodes + [{"name": "char_mesh", "mesh": 0, "skin": 0}],
        "meshes": [{"name": "char_mesh", "primitives": []}],
        "skins": [{"joints": joint_indices}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_bytes = bytearray()
    pos_acc = hfr._append_accessor(doc, bin_bytes, pos_arr, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
    j_acc = hfr._append_accessor(doc, bin_bytes, j_arr, "VEC4", hfr.COMP_USHORT, target=34962)
    w_acc = hfr._append_accessor(doc, bin_bytes, w_arr, "VEC4", hfr.COMP_FLOAT, target=34962)
    doc["meshes"][0]["primitives"].append(
        {"attributes": {"POSITION": pos_acc, "JOINTS_0": j_acc, "WEIGHTS_0": w_acc}, "mode": 4}
    )

    if include_face_and_morphs and include_head:
        hfr.apply_face_rig(doc, bin_bytes)

    hfr.write_glb(out_path, doc, bin_bytes)


def _make_chain_skeleton(nodes, joint_indices, parent_idx, positions, prefix="bone"):
    prev = parent_idx
    for i, pos in enumerate(positions):
        idx = len(nodes)
        nodes.append({"name": f"{prefix}_{len(nodes)}", "translation": list(pos), "children": []})
        nodes[prev].setdefault("children", []).append(idx)
        joint_indices.append(idx)
        prev = idx
    return prev


def _make_exotic_glb(out_path, kind):
    nodes = [{"name": "root", "translation": [0.0, 0.5, 0.0], "children": []}]
    joints = [0]

    if kind == "serpentine_ok":
        _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.0, 0.25]] * 4)
        _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.0, -0.25]] * 5)
    elif kind == "serpentine_short":
        _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.0, 0.25]] * 2)
        _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.0, -0.25]] * 2)
    elif kind == "serpentine_legged":
        _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.0, 0.25]] * 4)
        _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.0, -0.25]] * 4)
        _make_chain_skeleton(nodes, joints, 0, [[0.3, -0.2, 0.0], [0.2, -0.3, 0.0]])
    elif kind == "arachnid_ok":
        for k in range(4):
            z = -0.3 + 0.2 * k
            _make_chain_skeleton(nodes, joints, 0, [[0.35, -0.1, z], [0.3, -0.25, 0.0]])
            _make_chain_skeleton(nodes, joints, 0, [[-0.35, -0.1, z], [-0.3, -0.25, 0.0]])
    elif kind == "arachnid_few":
        for k in range(2):
            _make_chain_skeleton(nodes, joints, 0, [[0.35, -0.1, 0.1 * k], [0.3, -0.25, 0.0]])
            _make_chain_skeleton(nodes, joints, 0, [[-0.35, -0.1, 0.1 * k], [-0.3, -0.25, 0.0]])
    elif kind == "multi_arm_ok":
        _make_chain_skeleton(nodes, joints, 0, [[0.3, -0.4, 0.0], [0.0, -0.4, 0.0]])
        _make_chain_skeleton(nodes, joints, 0, [[-0.3, -0.4, 0.0], [0.0, -0.4, 0.0]])
        torso = _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.5, 0.0]])
        for dy in (0.15, -0.1):
            _make_chain_skeleton(nodes, joints, torso, [[0.35, dy, 0.0], [0.3, 0.0, 0.0]])
            _make_chain_skeleton(nodes, joints, torso, [[-0.35, dy, 0.0], [-0.3, 0.0, 0.0]])
    elif kind == "multi_arm_few":
        torso = _make_chain_skeleton(nodes, joints, 0, [[0.0, 0.5, 0.0]])
        _make_chain_skeleton(nodes, joints, torso, [[0.35, 0.1, 0.0], [0.3, 0.0, 0.0]])
        _make_chain_skeleton(nodes, joints, torso, [[-0.35, 0.1, 0.0], [-0.3, 0.0, 0.0]])
    elif kind == "floating_ok":
        for k in range(3):
            angle = 2.0 * np.pi * k / 3.0
            dx = float(0.3 * np.cos(angle))
            dz = float(0.3 * np.sin(angle))
            _make_chain_skeleton(nodes, joints, 0, [[dx, -0.2, dz], [dx * 0.5, -0.3, dz * 0.5]])

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "skins": [{"joints": joints}],
    }
    ra.write_glb_chunks(str(out_path), doc, None)


def test_source_ascii_no_banned_words_no_forbidden_imports_no_bare_andon():
    banned = ("verified", "shipped", "works", "decisive", "validated", "proven")
    forbidden_mods = ("bpy", "trimesh", "nvdiffrast")
    for path in (HAND_TOOL, ANAT_TOOL, Path(__file__)):
        txt = path.read_bytes().decode("ascii")
        py_compile.compile(str(path), doraise=True)
        if path != Path(__file__):
            low = txt.lower()
            for word in banned:
                assert word not in low, f"Banned word '{word}' found in {path}"
        tree = ast.parse(txt, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                if "ANDON" in msg_src:
                    raise AssertionError(f"Forbidden bare assert with ANDON in {path}")
            if path in (HAND_TOOL, ANAT_TOOL):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert alias.name.split(".")[0] not in forbidden_mods
                if isinstance(node, ast.ImportFrom):
                    mod = (node.module or "").split(".")[0]
                    assert mod not in forbidden_mods


def test_30_phalanges_both_conventions_and_refusals_under_O(tmp_path):
    for naming in ("standard", "facet"):
        in_glb = tmp_path / f"char_{naming}.glb"
        out_glb = tmp_path / f"char_{naming}_rig.glb"
        _make_hand_face_glb(in_glb, naming=naming)
        res = subprocess.run(
            [sys.executable, "-O", str(HAND_TOOL), "--glb", str(in_glb), "--out", str(out_glb), "--apply-face-rig"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120
        )
        assert res.returncode == 0, res.stderr + res.stdout

    # Missing phalange refuses under -O
    miss_glb = tmp_path / "miss.glb"
    _make_hand_face_glb(miss_glb, naming="standard", omit_phalange="pinky_3_r")
    res_miss = subprocess.run(
        [sys.executable, "-O", str(HAND_TOOL), "--glb", str(miss_glb), "--check-only"],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_miss.returncode != 0
    assert "ANDON:" in (res_miss.stderr + res_miss.stdout)

    # Zero-weight phalange refuses under -O
    zw_glb = tmp_path / "zw.glb"
    _make_hand_face_glb(zw_glb, naming="facet", zero_weight_phalange="finger_l_ring_2")
    res_zw = subprocess.run(
        [sys.executable, "-O", str(HAND_TOOL), "--glb", str(zw_glb), "--check-only"],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_zw.returncode != 0
    assert "ANDON:" in (res_zw.stderr + res_zw.stdout)


def test_apply_face_rig_and_recheck_padding_and_morphs(tmp_path):
    in_glb = tmp_path / "bare.glb"
    out_glb = tmp_path / "faced.glb"
    receipt_path = tmp_path / "receipt.json"
    _make_hand_face_glb(in_glb, naming="facet", include_head=True, include_face_and_morphs=False)

    # Without --apply-face-rig, validate-only refuses missing face nodes/morphs
    res_refuse = subprocess.run(
        [sys.executable, "-O", str(HAND_TOOL), "--glb", str(in_glb), "--check-only"],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_refuse.returncode != 0
    assert "ANDON:" in (res_refuse.stderr + res_refuse.stdout)

    # Apply face rig
    res_apply = subprocess.run(
        [
            sys.executable,
            "-O",
            str(HAND_TOOL),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--apply-face-rig",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_apply.returncode == 0, res_apply.stderr + res_apply.stdout
    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    assert receipt["face_check"]["morph_target_count"] == 6
    assert receipt["padding_out"]["json_aligned_4"] is True
    assert receipt["padding_out"]["bin_aligned_4"] is True

    # Check raw 0x20 JSON padding
    raw = out_glb.read_bytes()
    j_len, j_type = struct.unpack_from("<II", raw, 12)
    assert j_type == CHUNK_JSON
    j_bytes = raw[20 : 20 + j_len]
    assert len(j_bytes) % 4 == 0
    assert all(b == 0x20 for b in j_bytes[len(j_bytes.rstrip(b" ")) :])

    doc, bin_b, _ = hfr.read_glb(out_glb, check_padding=True)
    nodes_by_name = {n["name"]: i for i, n in enumerate(doc["nodes"])}
    head_children = set(doc["nodes"][nodes_by_name["head"]]["children"])
    for fname in hfr.FACE_NODE_NAMES:
        assert fname in nodes_by_name
        assert nodes_by_name[fname] in head_children
    mesh0 = doc["meshes"][0]
    assert mesh0["weights"] == [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    assert mesh0["extras"]["targetNames"] == list(hfr.MORPH_TARGET_NAMES)
    targets = mesh0["primitives"][0]["targets"]
    assert len(targets) == 6
    for t in targets:
        acc_idx = t["POSITION"]
        acc = doc["accessors"][acc_idx]
        assert acc["componentType"] == hfr.COMP_FLOAT
        assert acc["type"] == "VEC3"
        assert "min" in acc and "max" in acc
        arr = hfr.read_accessor(doc, bin_b, acc_idx)
        assert np.all(np.isfinite(arr))
        assert float(np.max(np.abs(arr))) > 1e-7

    # Re-run validate-only on output GLB
    res_check = subprocess.run(
        [sys.executable, "-O", str(HAND_TOOL), "--glb", str(out_glb), "--check-only"],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_check.returncode == 0, res_check.stderr + res_check.stdout


@pytest.mark.parametrize(
    "kind,subtype",
    [
        ("serpentine_ok", "serpentine"),
        ("arachnid_ok", "arachnid"),
        ("multi_arm_ok", "multi_arm"),
        ("floating_ok", "floating"),
    ],
)
def test_exotic_subtypes_classify_cleanly_zero_pelvis_limb(tmp_path, kind, subtype):
    glb = tmp_path / f"{kind}.glb"
    r_json = tmp_path / f"{kind}.json"
    _make_exotic_glb(glb, kind)
    res = subprocess.run(
        [
            sys.executable,
            "-O",
            str(ANAT_TOOL),
            "--glb",
            str(glb),
            "--convention",
            "armature",
            "--exotic-subtype",
            subtype,
            "--json-out",
            str(r_json),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    report = json.loads(r_json.read_text(encoding="ascii"))
    assert report["archetype"] == subtype
    names = [item["new_name"] for item in report["mapping"]]
    assert not any(n.startswith("pelvis_limb_") for n in names)


@pytest.mark.parametrize(
    "kind,subtype",
    [
        ("serpentine_short", "serpentine"),
        ("serpentine_legged", "serpentine"),
        ("arachnid_few", "arachnid"),
        ("multi_arm_few", "multi_arm"),
    ],
)
def test_exotic_subtypes_refuse_invalid_under_O(tmp_path, kind, subtype):
    glb = tmp_path / f"{kind}.glb"
    _make_exotic_glb(glb, kind)
    res = subprocess.run(
        [
            sys.executable,
            "-O",
            str(ANAT_TOOL),
            "--glb",
            str(glb),
            "--convention",
            "armature",
            "--exotic-subtype",
            subtype,
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode != 0
    assert "ANDON:" in (res.stderr + res.stdout)


def test_repair_distal_tip_weights_opt_in_preserves_default_refusal(tmp_path):
    zw_glb = tmp_path / "zw_tip.glb"
    repaired_glb = tmp_path / "repaired_tip.glb"
    receipt_path = tmp_path / "repair_receipt.json"
    _make_hand_face_glb(zw_glb, naming="facet", include_head=True, include_face_and_morphs=False)

    # Zero out the distal ring tip and give enough vertices on the middle phalange to split
    doc, bin_b, _ = hfr.read_glb(zw_glb, check_padding=True)
    nodes_by_name = {n["name"]: i for i, n in enumerate(doc["nodes"])}
    skin_joints = doc["skins"][0]["joints"]
    mid_slot = skin_joints.index(nodes_by_name["finger_l_ring_1"])
    tip_slot = skin_joints.index(nodes_by_name["finger_l_ring_2"])
    prox_slot = skin_joints.index(nodes_by_name["finger_l_ring_0"])
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    pos = hfr.read_accessor(doc, bin_b, attrs["POSITION"]).copy()
    j_arr = hfr.read_accessor(doc, bin_b, attrs["JOINTS_0"]).copy()
    w_arr = hfr.read_accessor(doc, bin_b, attrs["WEIGHTS_0"]).copy()

    # Reassign tip vertices to middle and spread 12 verts along X
    extra_pos = np.tile(pos[0:1], (12, 1))
    extra_pos[:, 0] = np.linspace(0.0, 0.12, 12)
    extra_j = np.zeros((12, 4), dtype=j_arr.dtype)
    extra_j[:3, 0] = prox_slot
    extra_j[3:, 0] = mid_slot
    extra_w = np.zeros((12, 4), dtype=w_arr.dtype)
    extra_w[:, 0] = 1.0
    j_arr[j_arr == tip_slot] = mid_slot
    pos2 = np.vstack([pos, extra_pos])
    j2 = np.vstack([j_arr, extra_j])
    w2 = np.vstack([w_arr, extra_w])
    attrs["POSITION"] = hfr._append_accessor(doc, bin_b, pos2, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
    attrs["JOINTS_0"] = hfr._append_accessor(doc, bin_b, j2, "VEC4", doc["accessors"][attrs["JOINTS_0"]]["componentType"], target=34962)
    attrs["WEIGHTS_0"] = hfr._append_accessor(doc, bin_b, w2, "VEC4", doc["accessors"][attrs["WEIGHTS_0"]]["componentType"], target=34962)
    # Remove indices so non-indexed primitive stays aligned with new vertex count
    doc["meshes"][0]["primitives"][0].pop("indices", None)
    # Trim extra verts if not multiple of 3 (n_verts + 12)
    if len(pos2) % 3 != 0:
        pad_n = 3 - (len(pos2) % 3)
        pos2 = np.vstack([pos2, np.tile(pos2[-1:], (pad_n, 1))])
        j2 = np.vstack([j2, np.tile(j2[-1:], (pad_n, 1))])
        w2 = np.vstack([w2, np.tile(w2[-1:], (pad_n, 1))])
        attrs["POSITION"] = hfr._append_accessor(doc, bin_b, pos2, "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
        attrs["JOINTS_0"] = hfr._append_accessor(doc, bin_b, j2, "VEC4", doc["accessors"][attrs["JOINTS_0"]]["componentType"], target=34962)
        attrs["WEIGHTS_0"] = hfr._append_accessor(doc, bin_b, w2, "VEC4", doc["accessors"][attrs["WEIGHTS_0"]]["componentType"], target=34962)
    hfr.write_glb(zw_glb, doc, bin_b)

    # Default (no flag) still refuses unweighted distal tip
    res_def = subprocess.run(
        [sys.executable, "-O", str(HAND_TOOL), "--glb", str(zw_glb), "--apply-face-rig", "--out", str(repaired_glb)],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_def.returncode != 0
    assert "finger_l_ring_2" in (res_def.stderr + res_def.stdout)

    # Opt-in flag repairs distal tip cleanly and keeps weight sums intact
    res_rep = subprocess.run(
        [
            sys.executable,
            "-O",
            str(HAND_TOOL),
            "--glb",
            str(zw_glb),
            "--out",
            str(repaired_glb),
            "--repair-distal-tip-weights",
            "--apply-face-rig",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_rep.returncode == 0, res_rep.stderr + res_rep.stdout
    rec = json.loads(receipt_path.read_text(encoding="ascii"))
    assert rec["hands"]["weighted_count"] == 30
    assert any(r["tip_joint"] == "finger_l_ring_2" and r["vertices_transferred"] > 0 for r in rec["distal_tip_repairs"])
    doc_o, bin_o, _ = hfr.read_glb(repaired_glb, check_padding=True)
    w_o = hfr._decode_weights_float(doc_o, bin_o, doc_o["meshes"][0]["primitives"][0]["attributes"]["WEIGHTS_0"])
    assert np.allclose(w_o.sum(axis=1), 1.0, atol=1e-4)
