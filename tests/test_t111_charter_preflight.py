"""Hermetic tests for tools/charter_preflight.py (zero GPU, zero bpy)."""

import ast
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "charter_preflight.py"

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

BIPED_JOINTS = [
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "shoulder_l",
    "upper_arm_l",
    "forearm_l",
    "hand_l",
    "shoulder_r",
    "upper_arm_r",
    "forearm_r",
    "hand_r",
    "thigh_l",
    "shin_l",
    "thigh_r",
    "shin_r",
]

QUADRUPED_JOINTS = [
    "pelvis",
    "spine_0",
    "chest",
    "neck",
    "head",
    "front_leg_l_0",
    "front_leg_l_1",
    "front_leg_r_0",
    "front_leg_r_1",
    "hind_leg_l_0",
    "hind_leg_l_1",
    "hind_leg_r_0",
    "hind_leg_r_1",
]

WINGED_BEAST_JOINTS = QUADRUPED_JOINTS + [
    "wing_l_0",
    "wing_l_1",
    "wing_r_0",
    "wing_r_1",
]


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _write_glb(
    out_path,
    positions,
    uvs=None,
    joint_names=None,
    joints=None,
    weights=None,
):
    pos_arr = np.asarray(positions, dtype="<f4")
    bin_buf = bytearray()
    buffer_views = []
    accessors = []

    def add_bv(raw_bytes):
        padded = _pad4(bytes(bin_buf), b"\x00")
        if len(padded) > len(bin_buf):
            bin_buf.extend(b"\x00" * (len(padded) - len(bin_buf)))
        off = len(bin_buf)
        bin_buf.extend(raw_bytes)
        idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes)})
        return idx

    bv_pos = add_bv(pos_arr.tobytes())
    acc_pos = len(accessors)
    accessors.append(
        {
            "bufferView": bv_pos,
            "componentType": 5126,
            "count": int(len(pos_arr)),
            "type": "VEC3",
            "min": [float(v) for v in pos_arr.min(axis=0)],
            "max": [float(v) for v in pos_arr.max(axis=0)],
        }
    )
    attrs = {"POSITION": acc_pos}

    if uvs is not None:
        uv_arr = np.asarray(uvs, dtype="<f4")
        bv_uv = add_bv(uv_arr.tobytes())
        acc_uv = len(accessors)
        accessors.append(
            {
                "bufferView": bv_uv,
                "componentType": 5126,
                "count": int(len(uv_arr)),
                "type": "VEC2",
            }
        )
        attrs["TEXCOORD_0"] = acc_uv

    nodes = []
    skins = []
    if joint_names is not None:
        n_v = len(pos_arr)
        j_arr = (
            np.asarray(joints, dtype="<u1")
            if joints is not None
            else np.zeros((n_v, 4), dtype="<u1")
        )
        w_data = weights if weights is not None else [[1.0, 0.0, 0.0, 0.0] for _ in range(n_v)]
        w_arr = np.asarray(w_data, dtype="<f4")

        bv_j = add_bv(j_arr.tobytes())
        acc_j = len(accessors)
        accessors.append(
            {
                "bufferView": bv_j,
                "componentType": 5121,
                "count": int(len(j_arr)),
                "type": "VEC4",
            }
        )
        bv_w = add_bv(w_arr.tobytes())
        acc_w = len(accessors)
        accessors.append(
            {
                "bufferView": bv_w,
                "componentType": 5126,
                "count": int(len(w_arr)),
                "type": "VEC4",
            }
        )
        attrs["JOINTS_0"] = acc_j
        attrs["WEIGHTS_0"] = acc_w
        nodes = [{"name": name} for name in joint_names]
        nodes.append({"name": "mesh_node", "mesh": 0, "skin": 0})
        skins = [{"joints": list(range(len(joint_names)))}]
    else:
        nodes = [{"name": "prop_mesh", "mesh": 0}]

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [len(nodes) - 1]}],
        "nodes": nodes,
        "meshes": [{"primitives": [{"attributes": attrs}]}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(padded_bin)}],
    }
    if skins:
        doc["skins"] = skins

    json_bytes = _pad4(
        json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"),
        b" ",
    )
    total_len = 12 + 8 + len(json_bytes) + 8 + len(padded_bin)
    out_path.write_bytes(
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len)
        + struct.pack("<II", len(json_bytes), CHUNK_JSON)
        + json_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )


def _open_t_biped_points():
    # Total height 1.80 (y in [0.0, 1.80]), open-T arms at h=0.70 (y=1.26)
    return [
        # feet / legs
        [-0.12, 0.00, 0.00],
        [0.12, 0.00, 0.00],
        # waist / mid-torso (h = 0.50..0.65 => y = 0.90..1.17), narrow width 0.32
        [-0.16, 0.95, 0.00],
        [0.16, 0.95, 0.00],
        [-0.16, 1.08, 0.00],
        [0.16, 1.08, 0.00],
        # upper torso + outstretched T-pose arms (h = 0.65..0.85 => y = 1.17..1.53)
        [-0.75, 1.26, 0.00],
        [-0.50, 1.26, 0.00],
        [-0.15, 1.26, 0.00],
        [0.15, 1.26, 0.00],
        [0.50, 1.26, 0.00],
        [0.75, 1.26, 0.00],
        # head
        [0.00, 1.80, 0.00],
    ]


def _fused_box_biped_points():
    # Total height 1.80, narrow fused torso+arms (no axilla gap, width ratio ~1.0)
    xs = np.linspace(-0.20, 0.20, 20)
    pts = [[0.0, 0.0, 0.0], [0.0, 1.80, 0.0]]
    for x in xs:
        pts.append([float(x), 0.99, 0.0])
        pts.append([float(x), 1.26, 0.0])
    return pts


def _run(args, optimize=False):
    cmd = [sys.executable]
    if optimize:
        cmd.append("-O")
    cmd.extend([str(TOOL)] + args)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120)


def test_source_ascii_compile_and_ast_hygiene():
    for path in (TOOL, Path(__file__)):
        raw = path.read_bytes()
        raw.decode("ascii")
        py_compile.compile(str(path), doraise=True)
        tree = ast.parse(raw.decode("ascii"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                if "ANDON" in msg_src:
                    raise AssertionError(f"Forbidden bare assert with ANDON in {path}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "bpy" or alias.name.startswith("bpy."):
                        raise AssertionError(f"Forbidden bpy import in {path}")
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod == "bpy" or mod.startswith("bpy."):
                    raise AssertionError(f"Forbidden bpy import in {path}")


def test_passing_biped_armored_with_uv(tmp_path):
    glb = tmp_path / "knight.glb"
    cert_path = tmp_path / "knight.json"
    pts = _open_t_biped_points()
    uvs = [[0.5, 0.5] for _ in pts]
    _write_glb(glb, pts, uvs=uvs, joint_names=BIPED_JOINTS)

    res = _run(
        ["--glb", str(glb), "--archetype", "biped_armored", "--require-uv", "--json-out", str(cert_path)]
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert "CHARTER PREFLIGHT OK: archetype=biped_armored" in res.stdout
    cert = json.loads(cert_path.read_text(encoding="ascii"))
    assert cert["skin"]["joint_count"] == len(BIPED_JOINTS)
    assert cert["anatomy"]["axilla_check"]["width_ratio"] < 0.58


def test_passing_winged_beast(tmp_path):
    glb = tmp_path / "dragon.glb"
    pts = [
        [0.0, 0.0, 0.0],
        [0.0, 1.2, 0.0],
        [-0.8, 0.9, 0.0],
        [0.8, 0.9, 0.0],
    ]
    _write_glb(glb, pts, joint_names=WINGED_BEAST_JOINTS)

    res = _run(["--glb", str(glb), "--archetype", "winged_beast"])
    assert res.returncode == 0, res.stderr + res.stdout
    assert "CHARTER PREFLIGHT OK: archetype=winged_beast" in res.stdout


def test_passing_prop_with_sidecar(tmp_path):
    glb = tmp_path / "sword.glb"
    sidecar = tmp_path / "sword.prop.json"
    pts = [
        [0.0, 0.0, 0.0],
        [0.05, 0.85, 0.02],
        [-0.05, 0.20, -0.02],
    ]
    _write_glb(glb, pts)
    sidecar.write_text(
        json.dumps({"stored_longest_axis_units": 0.85}) + "\n",
        encoding="ascii",
    )

    res = _run(["--glb", str(glb), "--archetype", "prop"])
    assert res.returncode == 0, res.stderr + res.stdout
    assert "CHARTER PREFLIGHT OK: archetype=prop" in res.stdout


def test_refuses_generic_bone_names_under_python_O(tmp_path):
    glb = tmp_path / "generic.glb"
    generic_names = [f"bone_{i}" for i in range(16)]
    _write_glb(glb, _open_t_biped_points(), joint_names=generic_names)

    res = _run(["--glb", str(glb), "--archetype", "biped_cloth"], optimize=True)
    assert res.returncode != 0
    assert "ANDON:" in (res.stderr + res.stdout)
    assert "rig_anatomy.py" in (res.stderr + res.stdout)


def test_refuses_fused_biped_armored_under_python_O(tmp_path):
    glb = tmp_path / "fused.glb"
    _write_glb(glb, _fused_box_biped_points(), joint_names=BIPED_JOINTS)

    res = _run(["--glb", str(glb), "--archetype", "biped_armored"], optimize=True)
    assert res.returncode != 0
    assert "ANDON:" in (res.stderr + res.stdout)


def test_refuses_winged_beast_missing_wings_under_python_O(tmp_path):
    glb = tmp_path / "no_wings.glb"
    pts = [
        [0.0, 0.0, 0.0],
        [0.0, 1.2, 0.0],
        [-0.5, 0.8, 0.0],
        [0.5, 0.8, 0.0],
    ]
    _write_glb(glb, pts, joint_names=QUADRUPED_JOINTS)

    res = _run(["--glb", str(glb), "--archetype", "winged_beast"], optimize=True)
    assert res.returncode != 0
    assert "ANDON:" in (res.stderr + res.stdout)
    assert "wing_rig_append.py" in (res.stderr + res.stdout)


def test_refuses_prop_unscaled_and_missing_sidecar_under_python_O(tmp_path):
    unscaled = tmp_path / "unscaled.glb"
    unscaled_sc = tmp_path / "unscaled.prop.json"
    _write_glb(unscaled, [[0.0, 0.0, 0.0], [0.0, 1.002, 0.0]])
    unscaled_sc.write_text(
        json.dumps({"stored_longest_axis_units": 1.002}) + "\n",
        encoding="ascii",
    )
    res1 = _run(["--glb", str(unscaled), "--archetype", "prop"], optimize=True)
    assert res1.returncode != 0
    assert "ANDON:" in (res1.stderr + res1.stdout)
    assert "1.002" in (res1.stderr + res1.stdout)

    missing_sc = tmp_path / "missing_sc.glb"
    _write_glb(missing_sc, [[0.0, 0.0, 0.0], [0.0, 0.65, 0.0]])
    res2 = _run(["--glb", str(missing_sc), "--archetype", "prop"], optimize=True)
    assert res2.returncode != 0
    assert "ANDON:" in (res2.stderr + res2.stdout)


def test_refuses_dead_zero_weight_skinning_under_python_O(tmp_path):
    glb = tmp_path / "dead_weights.glb"
    pts = _open_t_biped_points()
    dead_w = [[0.0, 0.0, 0.0, 0.0] for _ in pts]
    _write_glb(glb, pts, joint_names=BIPED_JOINTS, weights=dead_w)

    res = _run(["--glb", str(glb), "--archetype", "biped_cloth"], optimize=True)
    assert res.returncode != 0
    assert "ANDON:" in (res.stderr + res.stdout)
    assert "zero-weight" in (res.stderr + res.stdout)
