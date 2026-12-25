"""Hermetic tests for Sprint 66 prop_mount grip modes and _glb_pose_check."""

import ast
import json
import math
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

REPO = Path(__file__).resolve().parents[1]
PROP_MOUNT = REPO / "tools" / "prop_mount.py"
POSE_CHECK = REPO / "tools" / "_glb_pose_check.py"

sys.path.insert(0, str(REPO / "tools"))
import _glb_pose_check as gpc  # noqa: E402

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _rot_z_4x4(deg):
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    mat = np.eye(4, dtype=np.float64)
    mat[0, 0] = c
    mat[0, 1] = -s
    mat[1, 0] = s
    mat[1, 1] = c
    return mat


def _write_rigged_glb(
    out_path,
    verts,
    faces,
    joint_world_mats,
    ibm_mats=None,
    joint_names=None,
    include_skin=True,
    include_joints=True,
    include_weights=True,
):
    """Write a minimal glTF 2.0 rigged GLB with root -> child bone hierarchy."""
    if joint_names is None:
        joint_names = ["pelvis", "arm_r"]
    if ibm_mats is None:
        ibm_mats = [np.linalg.inv(m) for m in joint_world_mats]

    pos_arr = np.asarray(verts, dtype="<f4")
    idx_arr = np.asarray(faces.reshape(-1), dtype="<u2")
    j_arr = np.zeros((len(pos_arr), 4), dtype="<u1")
    j_arr[:, 0] = 1
    w_arr = np.zeros((len(pos_arr), 4), dtype="<f4")
    w_arr[:, 0] = 1.0

    bin_buf = bytearray()
    bvs = []
    accs = []

    def add_bv(raw_bytes, target=None):
        padded = _pad4(bytes(bin_buf), b"\x00")
        if len(padded) > len(bin_buf):
            bin_buf.extend(b"\x00" * (len(padded) - len(bin_buf)))
        off = len(bin_buf)
        bin_buf.extend(raw_bytes)
        idx = len(bvs)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes)}
        if target is not None:
            bv["target"] = target
        bvs.append(bv)
        return idx

    bv_pos = add_bv(pos_arr.tobytes(), 34962)
    acc_pos = len(accs)
    accs.append(
        {
            "bufferView": bv_pos,
            "componentType": 5126,
            "count": int(len(pos_arr)),
            "type": "VEC3",
            "min": [float(x) for x in pos_arr.min(axis=0)],
            "max": [float(x) for x in pos_arr.max(axis=0)],
        }
    )
    attrs = {"POSITION": acc_pos}

    if include_joints:
        bv_j = add_bv(j_arr.tobytes(), 34962)
        acc_j = len(accs)
        accs.append({"bufferView": bv_j, "componentType": 5121, "count": int(len(j_arr)), "type": "VEC4"})
        attrs["JOINTS_0"] = acc_j

    if include_weights:
        bv_w = add_bv(w_arr.tobytes(), 34962)
        acc_w = len(accs)
        accs.append({"bufferView": bv_w, "componentType": 5126, "count": int(len(w_arr)), "type": "VEC4"})
        attrs["WEIGHTS_0"] = acc_w

    bv_idx = add_bv(idx_arr.tobytes(), 34963)
    acc_idx = len(accs)
    accs.append({"bufferView": bv_idx, "componentType": 5123, "count": int(len(idx_arr)), "type": "SCALAR"})

    ibm_flat = np.vstack([np.asarray(m, dtype="<f4").reshape(-1, order="F") for m in ibm_mats])
    bv_ibm = add_bv(ibm_flat.tobytes())
    acc_ibm = len(accs)
    accs.append({"bufferView": bv_ibm, "componentType": 5126, "count": int(len(ibm_mats)), "type": "MAT4"})

    # Compute local matrices for chain: node 1 (pelvis) -> node 2 (arm_r)
    local_0 = joint_world_mats[0]
    local_1 = np.linalg.inv(joint_world_mats[0]) @ joint_world_mats[1]

    mesh_node = {"name": "body", "mesh": 0}
    if include_skin:
        mesh_node["skin"] = 0

    nodes = [
        mesh_node,
        {
            "name": joint_names[0],
            "matrix": [float(v) for v in local_0.reshape(-1, order="F")],
            "children": [2],
        },
        {
            "name": joint_names[1],
            "matrix": [float(v) for v in local_1.reshape(-1, order="F")],
        },
    ]

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": nodes,
        "meshes": [{"primitives": [{"attributes": attrs, "indices": acc_idx}]}],
        "accessors": accs,
        "bufferViews": bvs,
        "buffers": [{"byteLength": 0}],
    }
    if include_skin:
        doc["skins"] = [{"joints": [1, 2], "inverseBindMatrices": acc_ibm}]

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc["buffers"][0]["byteLength"] = len(padded_bin)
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


def _write_body_and_lantern(tmp_path, extra_meta=None):
    body = trimesh.creation.box(extents=[0.4, 1.6, 0.3])
    body_glb = tmp_path / "body.glb"
    body_glb.write_bytes(trimesh.exchange.gltf.export_glb(trimesh.Scene({"body": body})))

    # Upright lantern: wide base at low Y, narrow bail at top Y
    base = trimesh.creation.box(extents=[0.24, 0.30, 0.24])
    base.apply_translation([0.0, 0.15, 0.0])
    bail = trimesh.creation.box(extents=[0.06, 0.10, 0.06])
    bail.apply_translation([0.0, 0.35, 0.0])
    lantern = trimesh.util.concatenate([base, bail])
    prop_glb = tmp_path / "lantern.glb"
    prop_glb.write_bytes(trimesh.exchange.gltf.export_glb(trimesh.Scene({"lantern": lantern})))

    size = lantern.bounds[1] - lantern.bounds[0]
    meta = {
        "prop": "lantern",
        "attach": "0.25,1.0,0.0",
        "stored_longest_axis_units": float(np.max(size)),
    }
    if extra_meta:
        meta.update(extra_meta)
    (tmp_path / "lantern.prop.json").write_text(json.dumps(meta), encoding="ascii")
    return body_glb, prop_glb, lantern


def test_source_ascii_no_banned_words_no_bare_andon_assert():
    banned = ("verified", "shipped", "works", "decisive", "validated", "proven")
    for path in (PROP_MOUNT, POSE_CHECK, Path(__file__)):
        raw = path.read_bytes()
        txt = raw.decode("ascii")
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


def test_prop_mount_top_bail_keeps_lantern_upright(tmp_path):
    body_glb, prop_glb, lantern = _write_body_and_lantern(tmp_path)
    out_glb = tmp_path / "out_bail.glb"
    receipt_path = tmp_path / "bail.json"
    res = subprocess.run(
        [
            sys.executable,
            str(PROP_MOUNT),
            "--body-glb",
            str(body_glb),
            "--prop-glb",
            str(prop_glb),
            "--out",
            str(out_glb),
            "--socket",
            "0.25,1.0,0.0",
            "--aim-dir",
            "0,1,0",
            "--grip-mode",
            "top_bail",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    xform = np.asarray(receipt["transform_4x4"], dtype=np.float64)
    assert xform[1, 1] > 0.99
    hi_y = float(lantern.bounds[1][1])
    lo_y = float(lantern.bounds[0][1])
    expected_y = hi_y - 0.04 * (hi_y - lo_y)
    assert receipt["grip"]["grip_mode"] == "top_bail"
    assert receipt["grip"]["source"] == "top_bail"
    assert abs(receipt["grip"]["grip_point_local"][1] - expected_y) < 1e-5


def test_prop_mount_center_mode(tmp_path):
    body_glb, prop_glb, lantern = _write_body_and_lantern(tmp_path)
    out_glb = tmp_path / "out_center.glb"
    receipt_path = tmp_path / "center.json"
    res = subprocess.run(
        [
            sys.executable,
            str(PROP_MOUNT),
            "--body-glb",
            str(body_glb),
            "--prop-glb",
            str(prop_glb),
            "--out",
            str(out_glb),
            "--socket",
            "0.25,1.0,0.0",
            "--grip-mode",
            "center",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    mid_y = 0.5 * (float(lantern.bounds[0][1]) + float(lantern.bounds[1][1]))
    assert receipt["grip"]["grip_mode"] == "center"
    assert receipt["grip"]["source"] == "center"
    assert abs(receipt["grip"]["grip_point_local"][1] - mid_y) < 1e-5


def test_prop_mount_sidecar_grip_mode_and_invalid_refusal(tmp_path):
    body_glb, prop_glb, _lantern = _write_body_and_lantern(
        tmp_path, extra_meta={"grip_mode": "top_bail"}
    )
    out_glb = tmp_path / "out_auto.glb"
    receipt_path = tmp_path / "auto.json"
    res = subprocess.run(
        [
            sys.executable,
            str(PROP_MOUNT),
            "--body-glb",
            str(body_glb),
            "--prop-glb",
            str(prop_glb),
            "--out",
            str(out_glb),
            "--socket",
            "0.25,1.0,0.0",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    assert receipt["grip"]["grip_mode"] == "top_bail"
    assert receipt["grip"]["source"] == "top_bail"

    # Invalid sidecar grip_mode must refuse with ANDON:
    side = tmp_path / "lantern.prop.json"
    meta = json.loads(side.read_text(encoding="ascii"))
    meta["grip_mode"] = "bogus_mode"
    side.write_text(json.dumps(meta), encoding="ascii")
    res_bad = subprocess.run(
        [
            sys.executable,
            str(PROP_MOUNT),
            "--body-glb",
            str(body_glb),
            "--prop-glb",
            str(prop_glb),
            "--out",
            str(tmp_path / "out_bad.glb"),
            "--socket",
            "0.25,1.0,0.0",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_bad.returncode != 0
    assert "ANDON:" in (res_bad.stderr + res_bad.stdout)


def test_prop_mount_explicit_grip_point_overrides_mode(tmp_path):
    explicit = [0.01, 0.22, -0.02]
    body_glb, prop_glb, _lantern = _write_body_and_lantern(
        tmp_path, extra_meta={"grip_point_local": explicit}
    )
    receipt_path = tmp_path / "override.json"
    res = subprocess.run(
        [
            sys.executable,
            str(PROP_MOUNT),
            "--body-glb",
            str(body_glb),
            "--prop-glb",
            str(prop_glb),
            "--out",
            str(tmp_path / "out_override.glb"),
            "--socket",
            "0.25,1.0,0.0",
            "--grip-mode",
            "top_bail",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    assert receipt["grip"]["source"] == "sidecar_explicit"
    assert receipt["grip"]["grip_mode"] == "top_bail"
    assert np.allclose(receipt["grip"]["grip_point_local"], explicit, atol=1e-6)


def test_glb_pose_check_passing_posed_rig(tmp_path):
    cube = trimesh.creation.box(extents=[0.5, 1.0, 0.4])
    verts_in = np.asarray(cube.vertices, dtype=np.float64)
    faces = np.asarray(cube.faces, dtype=np.int64)

    g0 = np.eye(4, dtype=np.float64)
    g1_in = np.eye(4, dtype=np.float64)
    g1_in[:3, 3] = [0.2, 0.4, 0.0]

    rot = _rot_z_4x4(30.0)
    g1_out = g1_in @ rot
    verts_out = (verts_in @ rot[:3, :3].T)

    in_glb = tmp_path / "rest.glb"
    out_glb = tmp_path / "posed.glb"
    _write_rigged_glb(in_glb, verts_in, faces, [g0, g1_in])
    _write_rigged_glb(out_glb, verts_out, faces, [g0, g1_out])

    receipt = gpc.check_posed_rig_glb(
        in_glb, out_glb, requested_targets=["arm_r"], max_angle_deg=30.0
    )
    assert receipt["pose_active_checked"] is True
    assert receipt["max_ibm_identity_err"] <= 1e-4
    assert receipt["max_target_rot_deg"] >= 29.5
    assert receipt["max_vertex_disp"] > 0.05


def test_glb_pose_check_refuses_unchanged_rest_pose_normal_and_O(tmp_path):
    cube = trimesh.creation.box(extents=[0.5, 1.0, 0.4])
    verts = np.asarray(cube.vertices, dtype=np.float64)
    faces = np.asarray(cube.faces, dtype=np.int64)
    g0 = np.eye(4, dtype=np.float64)
    g1 = np.eye(4, dtype=np.float64)
    g1[:3, 3] = [0.2, 0.4, 0.0]

    in_glb = tmp_path / "rest.glb"
    out_glb = tmp_path / "same.glb"
    _write_rigged_glb(in_glb, verts, faces, [g0, g1])
    _write_rigged_glb(out_glb, verts, faces, [g0, g1])

    for args in (
        [sys.executable, str(POSE_CHECK)],
        [sys.executable, "-O", str(POSE_CHECK)],
    ):
        res = subprocess.run(
            args
            + [
                "--in-glb",
                str(in_glb),
                "--out-glb",
                str(out_glb),
                "--target-bone",
                "arm_r",
                "--max-angle-deg",
                "30.0",
            ],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120
        )
        assert res.returncode != 0
        assert "ANDON:" in (res.stderr + res.stdout)


def test_glb_pose_check_refuses_missing_skin_and_attrs(tmp_path):
    cube = trimesh.creation.box(extents=[0.5, 1.0, 0.4])
    verts = np.asarray(cube.vertices, dtype=np.float64)
    faces = np.asarray(cube.faces, dtype=np.int64)
    g0 = np.eye(4, dtype=np.float64)
    g1 = np.eye(4, dtype=np.float64)
    g1[:3, 3] = [0.2, 0.4, 0.0]

    in_glb = tmp_path / "rest.glb"
    _write_rigged_glb(in_glb, verts, faces, [g0, g1])

    no_skin = tmp_path / "no_skin.glb"
    _write_rigged_glb(no_skin, verts, faces, [g0, g1], include_skin=False)
    with pytest.raises(SystemExit) as exc1:
        gpc.check_posed_rig_glb(in_glb, no_skin, max_angle_deg=0.0)
    assert "ANDON:" in str(exc1.value)

    no_joints = tmp_path / "no_joints.glb"
    _write_rigged_glb(no_joints, verts, faces, [g0, g1], include_joints=False)
    with pytest.raises(SystemExit) as exc2:
        gpc.check_posed_rig_glb(in_glb, no_joints, max_angle_deg=0.0)
    assert "ANDON:" in str(exc2.value)

    no_weights = tmp_path / "no_weights.glb"
    _write_rigged_glb(no_weights, verts, faces, [g0, g1], include_weights=False)
    with pytest.raises(SystemExit) as exc3:
        gpc.check_posed_rig_glb(in_glb, no_weights, max_angle_deg=0.0)
    assert "ANDON:" in str(exc3.value)


def test_glb_pose_check_refuses_vert_mismatch_bad_ibm_and_under_threshold(tmp_path):
    cube = trimesh.creation.box(extents=[0.5, 1.0, 0.4])
    verts = np.asarray(cube.vertices, dtype=np.float64)
    faces = np.asarray(cube.faces, dtype=np.int64)
    g0 = np.eye(4, dtype=np.float64)
    g1_in = np.eye(4, dtype=np.float64)
    g1_in[:3, 3] = [0.2, 0.4, 0.0]

    in_glb = tmp_path / "rest.glb"
    _write_rigged_glb(in_glb, verts, faces, [g0, g1_in])

    # Vertex count mismatch
    sub = cube.subdivide()
    out_mismatch = tmp_path / "mismatch.glb"
    rot30 = _rot_z_4x4(30.0)
    _write_rigged_glb(
        out_mismatch,
        np.asarray(sub.vertices, dtype=np.float64),
        np.asarray(sub.faces, dtype=np.int64),
        [g0, g1_in @ rot30],
    )
    with pytest.raises(SystemExit) as exc_mm:
        gpc.check_posed_rig_glb(
            in_glb, out_mismatch, requested_targets=["arm_r"], max_angle_deg=30.0
        )
    assert "ANDON:" in str(exc_mm.value)

    # Broken G @ IBM != I_4
    bad_ibm = np.linalg.inv(g1_in @ rot30)
    bad_ibm[0, 3] += 0.05
    out_bad_ibm = tmp_path / "bad_ibm.glb"
    _write_rigged_glb(
        out_bad_ibm,
        verts @ rot30[:3, :3].T,
        faces,
        [g0, g1_in @ rot30],
        ibm_mats=[np.linalg.inv(g0), bad_ibm],
    )
    with pytest.raises(SystemExit) as exc_ibm:
        gpc.check_posed_rig_glb(
            in_glb, out_bad_ibm, requested_targets=["arm_r"], max_angle_deg=30.0
        )
    assert "ANDON:" in str(exc_ibm.value)

    # Small rotation (5 deg) below 0.5 * 30.0 = 15.0 deg threshold
    rot5 = _rot_z_4x4(5.0)
    out_small = tmp_path / "small.glb"
    _write_rigged_glb(
        out_small,
        verts @ rot5[:3, :3].T,
        faces,
        [g0, g1_in @ rot5],
    )
    with pytest.raises(SystemExit) as exc_small:
        gpc.check_posed_rig_glb(
            in_glb, out_small, requested_targets=["arm_r"], max_angle_deg=30.0
        )
    assert "ANDON:" in str(exc_small.value)


def test_glb_pose_check_allows_small_seam_split_delta(tmp_path):
    # 100-vertex input with +1 duplicated seam-split vertex (1% <= 2% tolerance)
    xs = np.linspace(-0.25, 0.25, 100, dtype=np.float64)
    verts = np.column_stack([xs, np.linspace(0.0, 1.0, 100), np.zeros(100)])
    faces = np.array([[i, i + 1, min(i + 2, 99)] for i in range(98)], dtype=np.int64)
    g0 = np.eye(4, dtype=np.float64)
    g1_in = np.eye(4, dtype=np.float64)
    g1_in[:3, 3] = [0.2, 0.4, 0.0]

    in_glb = tmp_path / "rest100.glb"
    _write_rigged_glb(in_glb, verts, faces, [g0, g1_in])

    rot30 = _rot_z_4x4(30.0)
    verts_posed = verts @ rot30[:3, :3].T
    verts_split = np.vstack([verts_posed, verts_posed[-1:]])
    out_split = tmp_path / "posed101.glb"
    _write_rigged_glb(out_split, verts_split, faces, [g0, g1_in @ rot30])

    receipt = gpc.check_posed_rig_glb(
        in_glb, out_split, requested_targets=["arm_r"], max_angle_deg=30.0
    )
    assert receipt["vertex_count_in"] == 100
    assert receipt["vertex_count_out"] == 101
    assert receipt["displacement_mode"] in ("kd_nearest_seam_split", "numpy_sample_seam_split")
    assert receipt["max_ibm_identity_err"] <= gpc.IBM_IDENTITY_TOL
