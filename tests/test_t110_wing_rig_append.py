"""Hermetic tests for tools/wing_rig_append.py (zero GPU, zero bpy)."""

import ast
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "wing_rig_append.py"
RIG_REPORT = REPO / "tools" / "verify" / "rig_report.py"

sys.path.insert(0, str(REPO / "tools"))
import wing_rig_append as wra  # noqa: E402

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _build_synthetic_glb(
    out_path,
    include_skin=True,
    include_wings=True,
    joints_component_type=5121,
):
    # Medial torso vertices (pelvis/chest/head area)
    positions = [
        [0.00, 0.10, 0.00],  # 0 pelvis
        [0.02, 0.25, 0.00],  # 1 chest medial
        [-0.02, 0.25, 0.00],  # 2 chest medial
        [0.00, 0.35, 0.02],  # 3 chest upper medial
        [0.00, 0.50, 0.05],  # 4 head
        [0.03, 0.22, -0.04],  # 5 torso back
        [-0.03, 0.22, -0.04],  # 6 torso back
    ]
    uvs = [[0.1 * (i % 5), 0.1 * (i // 5)] for i in range(len(positions))]
    joints = [
        [0, 0, 0, 0],
        [1, 0, 0, 0],
        [1, 0, 0, 0],
        [1, 0, 0, 0],
        [2, 0, 0, 0],
        [1, 0, 0, 0],
        [1, 0, 0, 0],
    ]
    weights = [[1.0, 0.0, 0.0, 0.0] for _ in positions]
    indices = [0, 1, 2, 1, 3, 2, 3, 4, 5]

    left_wing_indices = []
    right_wing_indices = []
    if include_wings:
        # Left dorsal wing quad/strip (+X > 0.08, Y > 0.28) weighted 100% to chest (1)
        l_pts = [
            [0.10, 0.32, 0.00],  # near root
            [0.16, 0.35, 0.00],  # mid-root
            [0.24, 0.40, 0.01],  # mid
            [0.36, 0.46, 0.02],  # outer
            [0.45, 0.50, 0.02],  # wingtip
            [0.47, 0.52, -0.01],  # wingtip
        ]
        r_pts = [[-p[0], p[1], p[2]] for p in l_pts]
        for pt in l_pts:
            left_wing_indices.append(len(positions))
            positions.append(pt)
            uvs.append([0.75, 0.25])
            joints.append([1, 0, 0, 0])
            weights.append([1.0, 0.0, 0.0, 0.0])
        for pt in r_pts:
            right_wing_indices.append(len(positions))
            positions.append(pt)
            uvs.append([0.25, 0.75])
            joints.append([1, 0, 0, 0])
            weights.append([1.0, 0.0, 0.0, 0.0])
        for base_idx in (left_wing_indices[0], right_wing_indices[0]):
            indices.extend(
                [
                    base_idx,
                    base_idx + 1,
                    base_idx + 2,
                    base_idx + 2,
                    base_idx + 3,
                    base_idx + 4,
                    base_idx + 3,
                    base_idx + 4,
                    base_idx + 5,
                ]
            )

    pos_arr = np.asarray(positions, dtype="<f4")
    uv_arr = np.asarray(uvs, dtype="<f4")
    j_dtype = "<u1" if joints_component_type == 5121 else "<u2"
    j_arr = np.asarray(joints, dtype=j_dtype)
    w_arr = np.asarray(weights, dtype="<f4")
    idx_arr = np.asarray(indices, dtype="<u2")

    # Bone world positions: pelvis (0,0,0), chest (0,0.25,0), head (0,0.45,0)
    def inv_trans(tx, ty, tz):
        mat = np.eye(4, dtype=np.float32)
        mat[0, 3] = -tx
        mat[1, 3] = -ty
        mat[2, 3] = -tz
        return mat.T.reshape(16)

    ibm_arr = np.vstack(
        [
            inv_trans(0.0, 0.0, 0.0),
            inv_trans(0.0, 0.25, 0.0),
            inv_trans(0.0, 0.45, 0.0),
        ]
    ).astype("<f4")

    bin_buf = bytearray()
    buffer_views = []
    accessors = []

    def add_bv(raw_bytes, target=None):
        padded = _pad4(bytes(bin_buf), b"\x00")
        if len(padded) > len(bin_buf):
            bin_buf.extend(b"\x00" * (len(padded) - len(bin_buf)))
        off = len(bin_buf)
        bin_buf.extend(raw_bytes)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes)}
        if target is not None:
            bv["target"] = target
        bv_idx = len(buffer_views)
        buffer_views.append(bv)
        return bv_idx

    bv_pos = add_bv(pos_arr.tobytes(), target=34962)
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

    bv_uv = add_bv(uv_arr.tobytes(), target=34962)
    acc_uv = len(accessors)
    accessors.append(
        {
            "bufferView": bv_uv,
            "componentType": 5126,
            "count": int(len(uv_arr)),
            "type": "VEC2",
        }
    )

    bv_idx = add_bv(idx_arr.tobytes(), target=34963)
    acc_idx = len(accessors)
    accessors.append(
        {
            "bufferView": bv_idx,
            "componentType": 5123,
            "count": int(len(idx_arr)),
            "type": "SCALAR",
        }
    )

    attrs = {"POSITION": acc_pos, "TEXCOORD_0": acc_uv}
    nodes = [
        {"name": "mesh_root", "mesh": 0},
    ]
    skins = []
    if include_skin:
        bv_j = add_bv(j_arr.tobytes(), target=34962)
        acc_j = len(accessors)
        accessors.append(
            {
                "bufferView": bv_j,
                "componentType": joints_component_type,
                "count": int(len(j_arr)),
                "type": "VEC4",
            }
        )
        bv_w = add_bv(w_arr.tobytes(), target=34962)
        acc_w = len(accessors)
        accessors.append(
            {
                "bufferView": bv_w,
                "componentType": 5126,
                "count": int(len(w_arr)),
                "type": "VEC4",
            }
        )
        bv_ibm = add_bv(ibm_arr.tobytes())
        acc_ibm = len(accessors)
        accessors.append(
            {
                "bufferView": bv_ibm,
                "componentType": 5126,
                "count": 3,
                "type": "MAT4",
            }
        )
        attrs["JOINTS_0"] = acc_j
        attrs["WEIGHTS_0"] = acc_w
        nodes = [
            {"name": "pelvis", "translation": [0.0, 0.0, 0.0], "children": [1]},
            {"name": "chest", "translation": [0.0, 0.25, 0.0], "children": [2]},
            {"name": "head", "translation": [0.0, 0.20, 0.0]},
            {"name": "mesh_node", "mesh": 0, "skin": 0},
        ]
        skins = [
            {
                "name": "creature_skin",
                "joints": [0, 1, 2],
                "skeleton": 0,
                "inverseBindMatrices": acc_ibm,
            }
        ]

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 3] if include_skin else [0]}],
        "nodes": nodes,
        "meshes": [{"primitives": [{"attributes": attrs, "indices": acc_idx}]}],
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
    raw = (
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len)
        + struct.pack("<II", len(json_bytes), CHUNK_JSON)
        + json_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )
    out_path.write_bytes(raw)
    return left_wing_indices, right_wing_indices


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


def test_dry_run_exits_zero_and_skips_out(tmp_path):
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    receipt_path = tmp_path / "receipt.json"
    _build_synthetic_glb(in_glb, include_skin=True, include_wings=True)

    res = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--segments",
            "3",
            "--dry-run",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert "WING RIG DRY-RUN OK" in res.stdout
    assert not out_glb.exists()
    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    assert receipt["dry_run"] is True
    assert receipt["chest_joint"] == "chest"
    assert receipt["left_candidate_vertices"] == 6
    assert receipt["right_candidate_vertices"] == 6
    assert receipt["old_joint_count"] == 3
    assert receipt["new_joint_count"] == 9
    assert len(receipt["proposed_joints"]) == 6


def test_live_append_weights_ibm_and_rig_report(tmp_path):
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    receipt_path = tmp_path / "receipt.json"
    left_idxs, right_idxs = _build_synthetic_glb(in_glb, include_skin=True, include_wings=True)

    res = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--segments",
            "3",
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert "WING RIG APPEND OK" in res.stdout
    assert out_glb.is_file()

    doc_in, bin_in = wra.read_glb(in_glb)
    doc_out, bin_out = wra.read_glb(out_glb)

    skin_out = doc_out["skins"][0]
    joint_names = [doc_out["nodes"][j]["name"] for j in skin_out["joints"]]
    for expected in (
        "wing_l_0",
        "wing_l_1",
        "wing_l_2",
        "wing_r_0",
        "wing_r_1",
        "wing_r_2",
    ):
        assert expected in joint_names

    ibm_acc_idx = skin_out["inverseBindMatrices"]
    assert doc_out["accessors"][ibm_acc_idx]["count"] == 9
    ibm_out = wra.read_accessor(doc_out, bin_out, ibm_acc_idx)
    assert ibm_out.shape == (9, 16)

    # POSITION and TEXCOORD_0 bytes must be identical before and after.
    attrs_in = doc_in["meshes"][0]["primitives"][0]["attributes"]
    attrs_out = doc_out["meshes"][0]["primitives"][0]["attributes"]
    for attr_name in ("POSITION", "TEXCOORD_0"):
        pos_in = wra.read_accessor(doc_in, bin_in, attrs_in[attr_name])
        pos_out = wra.read_accessor(doc_out, bin_out, attrs_out[attr_name])
        assert pos_in.tobytes() == pos_out.tobytes()

    joints_out = wra.read_accessor(doc_out, bin_out, attrs_out["JOINTS_0"])
    weights_out = wra.read_accessor(doc_out, bin_out, attrs_out["WEIGHTS_0"])
    row_sums = weights_out.sum(axis=1)
    assert np.allclose(row_sums, 1.0, atol=1e-6)

    # Medial torso vertices (0..6) must remain 100% on pelvis/chest/head (0, 1, 2).
    for v_idx in range(7):
        nz = np.flatnonzero(weights_out[v_idx] > 0.0)
        for slot in nz:
            assert int(joints_out[v_idx, slot]) in (0, 1, 2)

    # Wingtip vertices must carry > 0.85 weight on wing_l_2 / wing_r_2.
    wl2_palette = joint_names.index("wing_l_2")
    wr2_palette = joint_names.index("wing_r_2")
    for v_idx in left_idxs[-2:]:
        w_sum = float(weights_out[v_idx][joints_out[v_idx] == wl2_palette].sum())
        assert w_sum > 0.85, f"left tip v={v_idx} wing_l_2 weight={w_sum}"
    for v_idx in right_idxs[-2:]:
        w_sum = float(weights_out[v_idx][joints_out[v_idx] == wr2_palette].sum())
        assert w_sum > 0.85, f"right tip v={v_idx} wing_r_2 weight={w_sum}"

    # Verify tools/verify/rig_report.py --require-skin passes.
    rep = subprocess.run(
        [sys.executable, str(RIG_REPORT), "--glb", str(out_glb), "--require-skin"],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert rep.returncode == 0, rep.stderr + rep.stdout
    assert "RIG REPORT OK" in rep.stdout


def test_fail_closed_under_python_O_skinless_and_wingless(tmp_path):
    skinless = tmp_path / "skinless.glb"
    wingless = tmp_path / "wingless.glb"
    out_glb = tmp_path / "out.glb"
    _build_synthetic_glb(skinless, include_skin=False, include_wings=True)
    _build_synthetic_glb(wingless, include_skin=True, include_wings=False)

    for glb_path in (skinless, wingless):
        res = subprocess.run(
            [
                sys.executable,
                "-O",
                str(TOOL),
                "--glb",
                str(glb_path),
                "--out",
                str(out_glb),
            ],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120
        )
        assert res.returncode != 0
        combined = res.stderr + res.stdout
        assert "ANDON:" in combined
        assert not out_glb.exists()
