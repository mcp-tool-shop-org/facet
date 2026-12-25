"""Hermetic tests for Sprint 67 tools/kit_prepare.py."""

import ast
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

REPO = Path(__file__).resolve().parents[1]
KIT_PREPARE = REPO / "tools" / "kit_prepare.py"

sys.path.insert(0, str(REPO / "tools"))
import kit_prepare as kp  # noqa: E402

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _write_glb(out_path, verts, faces, uv0=None, uv1=None, node_name="prop"):
    pos_arr = np.asarray(verts, dtype="<f4")
    idx_arr = np.asarray(faces.reshape(-1), dtype="<u2")
    bin_buf = bytearray()
    bvs = []
    accs = []

    def add_bv(raw_bytes, target):
        padded = _pad4(bytes(bin_buf), b"\x00")
        if len(padded) > len(bin_buf):
            bin_buf.extend(b"\x00" * (len(padded) - len(bin_buf)))
        off = len(bin_buf)
        bin_buf.extend(raw_bytes)
        idx = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes), "target": target})
        return idx

    bv_pos = add_bv(pos_arr.tobytes(), 34962)
    acc_pos = len(accs)
    accs.append(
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

    if uv0 is not None:
        u0 = np.asarray(uv0, dtype="<f4")
        bv_u0 = add_bv(u0.tobytes(), 34962)
        attrs["TEXCOORD_0"] = len(accs)
        accs.append({"bufferView": bv_u0, "componentType": 5126, "count": int(len(u0)), "type": "VEC2"})

    if uv1 is not None:
        u1 = np.asarray(uv1, dtype="<f4")
        bv_u1 = add_bv(u1.tobytes(), 34962)
        attrs["TEXCOORD_1"] = len(accs)
        accs.append({"bufferView": bv_u1, "componentType": 5126, "count": int(len(u1)), "type": "VEC2"})

    bv_idx = add_bv(idx_arr.tobytes(), 34963)
    acc_idx = len(accs)
    accs.append({"bufferView": bv_idx, "componentType": 5123, "count": int(len(idx_arr)), "type": "SCALAR"})

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": node_name, "mesh": 0}],
        "meshes": [{"name": node_name, "primitives": [{"attributes": attrs, "indices": acc_idx, "mode": 4}]}],
        "accessors": accs,
        "bufferViews": bvs,
        "buffers": [{"byteLength": len(padded_bin)}],
    }
    json_bytes = _pad4(json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"), b" ")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(padded_bin)
    out_path.write_bytes(
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len)
        + struct.pack("<II", len(json_bytes), CHUNK_JSON)
        + json_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )


def _two_disjoint_quads(overlap=False):
    v = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [2.0, 0.0, 0.0],
            [3.0, 0.0, 0.0],
            [3.0, 1.0, 0.0],
            [2.0, 1.0, 0.0],
        ],
        dtype=np.float64,
    )
    f = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int64)
    if overlap:
        uv = np.array(
            [
                [0.1, 0.1],
                [0.6, 0.1],
                [0.6, 0.6],
                [0.1, 0.6],
                [0.2, 0.2],
                [0.7, 0.2],
                [0.7, 0.7],
                [0.2, 0.7],
            ],
            dtype=np.float64,
        )
    else:
        uv = np.array(
            [
                [0.05, 0.05],
                [0.45, 0.05],
                [0.45, 0.45],
                [0.05, 0.45],
                [0.55, 0.55],
                [0.95, 0.55],
                [0.95, 0.95],
                [0.55, 0.95],
            ],
            dtype=np.float64,
        )
    return v, f, uv


def test_source_ascii_no_banned_words_no_trimesh_split_no_bare_andon():
    banned = ("verified", "shipped", "works", "decisive", "validated", "proven")
    for path in (KIT_PREPARE, Path(__file__)):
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
            if path == KIT_PREPARE:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert alias.name != "trimesh"
                if isinstance(node, ast.ImportFrom):
                    assert (node.module or "") != "trimesh"
                if isinstance(node, ast.Attribute) and node.attr == "split":
                    if isinstance(node.value, ast.Name) and node.value.id == "trimesh":
                        raise AssertionError("Forbidden trimesh.split call")


def test_align_ground_grid_snap_and_col_hull(tmp_path):
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=0.5)
    # Offset so min_y = 0.25 and snapped extents = 1.0 x 1.0 x 1.0
    sphere.apply_translation([0.5, 0.75, 0.5])
    in_glb = tmp_path / "wall_block.glb"
    out_glb = tmp_path / "wall_block_out.glb"
    r_path = tmp_path / "receipt.json"
    _write_glb(in_glb, sphere.vertices, sphere.faces)

    res = subprocess.run(
        [
            sys.executable,
            str(KIT_PREPARE),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--mode",
            "architecture_kit",
            "--grid-unit",
            "0.5",
            "--align-ground",
            "--add-col",
            "--json-out",
            str(r_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(r_path.read_text(encoding="ascii"))
    assert receipt["watertight"]["watertight"] is True
    assert receipt["col_added"]["col_tris"] <= kp.MAX_COL_TRIS
    assert receipt["grid_snap"]["snapped"] is True

    # JSON chunk padded with 0x20
    raw = out_glb.read_bytes()
    j_len, j_type = struct.unpack_from("<II", raw, 12)
    assert j_type == CHUNK_JSON
    j_bytes = raw[20 : 20 + j_len]
    assert len(j_bytes) % 4 == 0
    assert all(b == 0x20 for b in j_bytes[len(j_bytes.rstrip(b" ")) :])

    doc_out, bin_out = kp.read_glb(out_glb)
    col_nodes = [n for n in doc_out["nodes"] if n.get("name") == "wall_block_COL"]
    assert len(col_nodes) == 1
    assert col_nodes[0]["extras"]["collision_hull"] is True
    verts_out, _ = kp._collect_geometry(doc_out, bin_out, include_col=False)
    assert abs(float(verts_out[:, 1].min())) < 1e-5


def test_uv2_copy_and_overlap_pass_and_fail_under_O(tmp_path):
    v_ok, f_ok, uv_ok = _two_disjoint_quads(overlap=False)
    in_ok = tmp_path / "ok.glb"
    out_ok = tmp_path / "ok_uv1.glb"
    _write_glb(in_ok, v_ok, f_ok, uv0=uv_ok)

    res_ok = subprocess.run(
        [
            sys.executable,
            "-O",
            str(KIT_PREPARE),
            "--glb",
            str(in_ok),
            "--out",
            str(out_ok),
            "--copy-uv0-to-uv1",
            "--check-uv2",
            "--uv2-grid",
            "128",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_ok.returncode == 0, res_ok.stderr + res_ok.stdout

    v_bad, f_bad, uv_bad = _two_disjoint_quads(overlap=True)
    in_bad = tmp_path / "bad.glb"
    _write_glb(in_bad, v_bad, f_bad, uv1=uv_bad)
    res_bad = subprocess.run(
        [
            sys.executable,
            "-O",
            str(KIT_PREPARE),
            "--glb",
            str(in_bad),
            "--check-uv2",
            "--uv2-grid",
            "128",
            "--dry-run",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_bad.returncode != 0
    assert "ANDON:" in (res_bad.stderr + res_bad.stdout)


def test_foliage_wind_weights_c1_bounds(tmp_path):
    cyl = trimesh.creation.cylinder(radius=0.5, height=2.0, sections=16)
    in_glb = tmp_path / "tree.glb"
    out_glb = tmp_path / "tree_out.glb"
    _write_glb(in_glb, cyl.vertices, cyl.faces)

    res = subprocess.run(
        [
            sys.executable,
            str(KIT_PREPARE),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--mode",
            "foliage",
            "--bake-wind-weights",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    doc, bin_b = kp.read_glb(out_glb)
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    assert "COLOR_0" not in attrs
    wind_acc = attrs["_WIND_WEIGHT"]
    assert doc["accessors"][wind_acc]["type"] == "SCALAR"
    wind = kp.read_accessor(doc, bin_b, wind_acc).reshape(-1)
    assert wind.shape == (len(cyl.vertices),)
    assert float(wind.min()) >= 0.0 and float(wind.max()) <= 1.0
    assert abs(float(wind.min())) < 1e-5
    assert abs(float(wind.max()) - 1.0) < 1e-5


def test_texel_density_floor_refusal(tmp_path):
    v, f, uv = _two_disjoint_quads(overlap=False)
    glb = tmp_path / "low_td.glb"
    _write_glb(glb, v, f, uv0=uv * 0.05)
    doc, bin_b = kp.read_glb(glb)
    with pytest.raises(SystemExit) as exc:
        kp.check_texel_density(doc, bin_b, min_texel_density=500.0, texture_res=512)
    assert "ANDON:" in str(exc.value)


def test_lod_checker_pass_and_fail(tmp_path):
    m0 = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    m1 = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    m2 = trimesh.creation.icosphere(subdivisions=1, radius=1.0)
    p0, p1, p2 = tmp_path / "l0.glb", tmp_path / "l1.glb", tmp_path / "l2.glb"
    _write_glb(p0, m0.vertices, m0.faces)
    _write_glb(p1, m1.vertices, m1.faces)
    _write_glb(p2, m2.vertices, m2.faces)
    res = kp.check_lods(p0, p1, p2)
    assert res["lod1_tris"] <= int(0.50 * res["lod0_tris"])
    assert res["lod2_tris"] <= int(0.25 * res["lod0_tris"])

    # Fail: LOD1 too dense (same as LOD0)
    with pytest.raises(SystemExit) as exc:
        kp.check_lods(p0, p0, p2)
    assert "ANDON:" in str(exc.value)

    # Fail: AABB drift > 2%
    m2_bad = m2.copy()
    m2_bad.apply_translation([0.5, 0.0, 0.0])
    p2_bad = tmp_path / "l2_bad.glb"
    _write_glb(p2_bad, m2_bad.vertices, m2_bad.faces)
    with pytest.raises(SystemExit) as exc2:
        kp.check_lods(p0, p1, p2_bad)
    assert "ANDON:" in str(exc2.value)


def test_invoke_blender_lod_uses_matching_flags(monkeypatch, tmp_path):
    seen = {}

    def fake_run(cmd, capture_output, text, check):
        seen["cmd"] = list(cmd)

        class _Proc:
            returncode = 0
            stdout = "BLENDER LOD OK"
            stderr = ""

        return _Proc()

    monkeypatch.setattr(subprocess, "run", fake_run)
    out = kp.invoke_blender_lod(tmp_path / "in.glb", tmp_path / "l1.glb", tmp_path / "l2.glb")
    assert "BLENDER LOD OK" in out
    cmd = seen["cmd"]
    assert "--glb" in cmd and "--out-lod1" in cmd and "--out-lod2" in cmd
    assert "--in-glb" not in cmd and "--lod1-out" not in cmd and "--lod2-out" not in cmd
