"""Hermetic tests for Sprint 69 tools/ship_rig.py."""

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
TOOL = REPO / "tools" / "ship_rig.py"

sys.path.insert(0, str(REPO / "tools"))
import ship_rig as sr  # noqa: E402

CHUNK_JSON = 0x4E4F534A


def _make_open_hull_glb(out_path):
    """Create a recessed open-deck hull (+Z bow forward, +Y up, +X port)."""
    # Floor slab + port rail + starboard rail + stern wall + bow wall
    floor = trimesh.creation.box(extents=[2.0, 0.8, 6.0])
    floor.apply_translation([0.5, 0.4, 1.0])
    port = trimesh.creation.box(extents=[0.2, 0.7, 6.0])
    port.apply_translation([1.4, 1.15, 1.0])
    stbd = trimesh.creation.box(extents=[0.2, 0.7, 6.0])
    stbd.apply_translation([-0.4, 1.15, 1.0])
    stern = trimesh.creation.box(extents=[2.0, 0.9, 0.6])
    stern.apply_translation([0.5, 1.25, -1.7])
    bow = trimesh.creation.box(extents=[2.0, 0.7, 0.5])
    bow.apply_translation([0.5, 1.15, 3.75])
    hull = trimesh.util.concatenate([floor, port, stbd, stern, bow])

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "hull", "mesh": 0}],
        "meshes": [{"name": "hull", "primitives": []}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_bytes = bytearray()
    pos_acc = sr._append_accessor(
        doc,
        bin_bytes,
        np.asarray(hull.vertices, dtype=np.float32),
        "VEC3",
        sr.COMP_FLOAT,
        target=34962,
        include_minmax=True,
    )
    idx_acc = sr._append_accessor(
        doc,
        bin_bytes,
        np.asarray(hull.faces, dtype=np.uint16).reshape(-1),
        "SCALAR",
        sr.COMP_USHORT,
        target=34963,
    )
    doc["meshes"][0]["primitives"].append(
        {"attributes": {"POSITION": pos_acc}, "indices": idx_acc, "mode": 4}
    )
    sr.write_glb(out_path, doc, bin_bytes)


def test_source_ascii_no_banned_words_no_trimesh_split_no_bare_andon():
    banned = ("verified", "shipped", "works", "decisive", "validated", "proven")
    for path in (TOOL, Path(__file__)):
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
            if path == TOOL:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert alias.name != "trimesh"
                if isinstance(node, ast.ImportFrom):
                    assert (node.module or "") != "trimesh"


def test_full_ship_assembly_and_validation_under_O(tmp_path):
    in_glb = tmp_path / "hull.glb"
    out_glb = tmp_path / "ship.glb"
    r_path = tmp_path / "receipt.json"
    _make_open_hull_glb(in_glb)

    res = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOL),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--align-waterline",
            "--waterline-frac",
            "0.32",
            "--add-sockets",
            "--add-rigging",
            "--furl-ratio",
            "0.35",
            "--billow",
            "0.12",
            "--add-col",
            "--validate",
            "--json-out",
            str(r_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(r_path.read_text(encoding="ascii"))
    assert receipt["waterline"]["min_y"] < 0.0 < receipt["waterline"]["max_y"]
    assert receipt["col"]["col_hull_count"] <= sr.MAX_SHIP_COL_HULLS
    assert receipt["col"]["col_total_tris"] <= sr.MAX_SHIP_COL_TRIS

    # Check 0x20 JSON padding
    raw = out_glb.read_bytes()
    j_len, j_type = struct.unpack_from("<II", raw, 12)
    assert j_type == CHUNK_JSON
    j_bytes = raw[20 : 20 + j_len]
    assert len(j_bytes) % 4 == 0
    assert all(b == 0x20 for b in j_bytes[len(j_bytes.rstrip(b" ")) :])

    doc, bin_b = sr.read_glb(out_glb)
    nodes = {n["name"]: n for n in doc["nodes"]}
    for sname in sr.REQUIRED_SHIP_SOCKETS:
        assert sname in nodes
        assert nodes[sname]["extras"]["charter_socket"] is True
    assert len(nodes["socket_cargo_0"]["extras"]["clearance_box"]) == 3

    # Sail _CLOTH_PIN SCALAR gradient (1.0 along top yardarm, 0.0 along bottom foot; zero COLOR_0 bleed)
    sail_mesh = doc["meshes"][nodes["ship_sail"]["mesh"]]
    sail_attrs = sail_mesh["primitives"][0]["attributes"]
    assert "COLOR_0" not in sail_attrs
    pin_acc = sail_attrs["_CLOTH_PIN"]
    assert doc["accessors"][pin_acc]["type"] == "SCALAR"
    pins = sr.read_accessor(doc, bin_b, pin_acc).reshape(-1)
    assert abs(float(pins.max()) - 1.0) < 1e-5
    assert abs(float(pins.min()) - 0.0) < 1e-5
    for rname in ("ship_mast", "ship_rigging_ropes", "ship_sail"):
        rprim = doc["meshes"][nodes[rname]["mesh"]]["primitives"][0]
        assert rprim.get("material") is not None

    # Open walkable deck check: vertical probe at midship center (x=0.0, z=-0.3)
    # should NOT hit a bulwark or cabin roof above deck level.
    hv = sr._collect_hull_vertices(doc, bin_b)
    deck_y = sr._deck_surface_y(hv, -1.2, 1.2)
    for cname in ("bulwark_port_COL", "bulwark_stbd_COL", "stern_cabin_COL"):
        cmesh = doc["meshes"][nodes[cname]["mesh"]]
        cpos = sr.read_accessor(doc, bin_b, cmesh["primitives"][0]["attributes"]["POSITION"])
        clo, chi = cpos.min(axis=0), cpos.max(axis=0)
        inside_xz = (clo[0] <= 0.0 <= chi[0]) and (clo[2] <= -0.3 <= chi[2])
        assert not inside_xz, f"{cname} blocks midship walkable deck center"
    below_mesh = doc["meshes"][nodes["hull_below_deck_COL"]["mesh"]]
    bpos = sr.read_accessor(doc, bin_b, below_mesh["primitives"][0]["attributes"]["POSITION"])
    assert float(bpos[:, 1].max()) <= deck_y + 0.01

    # Rider socket snap within <= 0.005 of measured inner deck patch
    rider_y = nodes["socket_rider_0"]["translation"][1]
    lo_z, hi_z = float(hv[:, 2].min()), float(hv[:, 2].max())
    length = hi_z - lo_z
    measured_y = sr._deck_surface_y(hv, lo_z + 0.12 * length, lo_z + 0.28 * length)
    assert abs(rider_y - measured_y) <= 0.005


def test_furl_ratio_changes_sail_drop(tmp_path):
    in_glb = tmp_path / "hull.glb"
    _make_open_hull_glb(in_glb)
    out_open = tmp_path / "open.glb"
    out_furled = tmp_path / "furled.glb"

    for furl, out_p in (("0.0", out_open), ("0.9", out_furled)):
        res = subprocess.run(
            [
                sys.executable,
                str(TOOL),
                "--glb",
                str(in_glb),
                "--out",
                str(out_p),
                "--align-waterline",
                "--add-rigging",
                "--furl-ratio",
                furl,
            ],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120
        )
        assert res.returncode == 0, res.stderr + res.stdout

    heights = []
    for p in (out_open, out_furled):
        doc, bin_b = sr.read_glb(p)
        snode = next(n for n in doc["nodes"] if n["name"] == "ship_sail")
        spos = sr.read_accessor(doc, bin_b, doc["meshes"][snode["mesh"]]["primitives"][0]["attributes"]["POSITION"])
        heights.append(float(spos[:, 1].max() - spos[:, 1].min()))
    assert heights[1] < 0.5 * heights[0]


def test_validate_ship_glb_refuses_unaligned_and_missing_sockets(tmp_path):
    raw_hull = tmp_path / "raw_hull.glb"
    _make_open_hull_glb(raw_hull)
    with pytest.raises(SystemExit) as exc1:
        sr.validate_ship_glb(raw_hull)
    assert "ANDON:" in str(exc1.value)

    aligned = tmp_path / "aligned.glb"
    subprocess.run(
        [sys.executable, str(TOOL), "--glb", str(raw_hull), "--out", str(aligned), "--align-waterline"],
        check=True,
        capture_output=True, timeout=120
    )
    with pytest.raises(SystemExit) as exc2:
        sr.validate_ship_glb(aligned)
    assert "ANDON:" in str(exc2.value)


def test_rigging_meshes_emit_uv0_while_col_stays_position_only(tmp_path):
    hull = tmp_path / "hull.glb"
    out = tmp_path / "ship.glb"
    _make_open_hull_glb(hull)
    subprocess.run(
        [sys.executable, str(TOOL), "--glb", str(hull), "--out", str(out), "--align-waterline", "--add-rigging", "--add-col"],
        check=True,
        capture_output=True, timeout=120
    )
    doc, bin_b = sr.read_glb(out)
    for node in doc["nodes"]:
        if "mesh" not in node:
            continue
        name = node.get("name", "")
        attrs = doc["meshes"][node["mesh"]]["primitives"][0]["attributes"]
        if name in ("ship_mast", "ship_rigging_ropes", "ship_sail"):
            assert "TEXCOORD_0" in attrs
            uv = sr.read_accessor(doc, bin_b, attrs["TEXCOORD_0"])
            assert uv.shape[1] == 2 and float(uv.min()) >= 0.0 and float(uv.max()) <= 1.0
        elif name.endswith("_COL"):
            assert "TEXCOORD_0" not in attrs
