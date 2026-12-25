"""Hermetic tests for Sprint 68 tools/pbr_material_pack.py."""

import ast
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "pbr_material_pack.py"

sys.path.insert(0, str(REPO / "tools"))
import pbr_material_pack as pmp  # noqa: E402

CHUNK_JSON = 0x4E4F534A


def _write_textured_png(path, mode="L", size=(32, 32), constant=False):
    if mode == "L":
        if constant:
            arr = np.full(size, 128, dtype=np.uint8)
        else:
            grad = np.linspace(20, 230, size[1], dtype=np.uint8)
            arr = np.tile(grad[np.newaxis, :], (size[0], 1))
        Image.fromarray(arr, mode="L").save(path, format="PNG")
    else:
        arr = np.zeros((size[0], size[1], 3), dtype=np.uint8)
        arr[:, :, 0] = 128
        arr[:, :, 1] = 128
        arr[:, :, 2] = 255
        Image.fromarray(arr, mode="RGB").save(path, format="PNG")


def _write_lantern_with_wick_glb(out_path, include_wick=True, extra_mats=None):
    # Outer frame box + inner subdivided wick sphere (>= 32 verts inside eroded glass bounds)
    outer = trimesh.creation.box(extents=[0.4, 0.8, 0.4])
    outer.apply_translation([0.0, 0.4, 0.0])
    if include_wick:
        wick = trimesh.creation.icosphere(subdivisions=2, radius=0.06)
        wick.apply_translation([0.0, 0.4, 0.0])
        mesh = trimesh.util.concatenate([outer, wick])
    else:
        mesh = outer

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "lantern", "mesh": 0}],
        "meshes": [{"name": "lantern", "primitives": []}],
        "materials": [
            {
                "name": "brass_opaque",
                "alphaMode": "OPAQUE",
                "pbrMetallicRoughness": {"metallicFactor": 0.9, "roughnessFactor": 0.3},
            }
        ],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    if extra_mats:
        doc["materials"].extend(extra_mats)
    bin_bytes = bytearray()
    pos_acc = pmp._append_accessor(
        doc,
        bin_bytes,
        np.asarray(mesh.vertices, dtype=np.float32),
        "VEC3",
        pmp.COMP_FLOAT,
        target=34962,
        include_minmax=True,
    )
    idx_acc = pmp._append_accessor(
        doc,
        bin_bytes,
        np.asarray(mesh.faces, dtype=np.uint16).reshape(-1),
        "SCALAR",
        pmp.COMP_USHORT,
        target=34963,
    )
    doc["meshes"][0]["primitives"].append(
        {"attributes": {"POSITION": pos_acc}, "indices": idx_acc, "material": 0, "mode": 4}
    )
    pmp.write_glb(out_path, doc, bin_bytes)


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


def test_insert_glass_quad_and_cylinder_interior_gate(tmp_path):
    in_ok = tmp_path / "lantern_ok.glb"
    out_quad = tmp_path / "lantern_quad.glb"
    out_cyl = tmp_path / "lantern_cyl.glb"
    _write_lantern_with_wick_glb(in_ok, include_wick=True)

    for shape, out_p in (("quad", out_quad), ("cylinder", out_cyl)):
        res = subprocess.run(
            [
                sys.executable,
                "-O",
                str(TOOL),
                "--glb",
                str(in_ok),
                "--out",
                str(out_p),
                "--insert-glass",
                shape,
                "--material-profile",
                "opaque,glass_transmissive",
            ],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False, timeout=120
        )
        assert res.returncode == 0, res.stderr + res.stdout
        raw = out_p.read_bytes()
        j_len, j_type = struct.unpack_from("<II", raw, 12)
        assert j_type == CHUNK_JSON
        j_bytes = raw[20 : 20 + j_len]
        assert len(j_bytes) % 4 == 0
        assert all(b == 0x20 for b in j_bytes[len(j_bytes.rstrip(b" ")) :])

        doc, _ = pmp.read_glb(out_p)
        assert pmp.EXT_TRANSMISSION in doc.get("extensionsUsed", [])

    # Empty shell (< 32 interior verts) must refuse with ANDON:
    in_empty = tmp_path / "lantern_empty.glb"
    out_empty = tmp_path / "lantern_empty_out.glb"
    _write_lantern_with_wick_glb(in_empty, include_wick=False)
    res_bad = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOL),
            "--glb",
            str(in_empty),
            "--out",
            str(out_empty),
            "--insert-glass",
            "quad",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_bad.returncode != 0
    assert "ANDON:" in (res_bad.stderr + res_bad.stdout)


def test_orm_single_image_sharing_and_variance_gate(tmp_path):
    in_glb = tmp_path / "mat.glb"
    out_ok = tmp_path / "mat_orm_ok.glb"
    out_const = tmp_path / "mat_orm_const.glb"
    _write_lantern_with_wick_glb(in_glb, include_wick=True)

    ao = tmp_path / "ao.png"
    rough_ok = tmp_path / "rough_ok.png"
    rough_const = tmp_path / "rough_const.png"
    metal_const = tmp_path / "metal_const.png"
    nrm = tmp_path / "nrm.png"
    _write_textured_png(ao, "L", (32, 32), constant=True)
    _write_textured_png(rough_ok, "L", (32, 32), constant=False)
    _write_textured_png(rough_const, "L", (1, 1), constant=True)
    _write_textured_png(metal_const, "L", (1, 1), constant=True)
    _write_textured_png(nrm, "RGB", (32, 32), constant=False)

    orm_out = tmp_path / "packed_orm.png"
    arr = pmp.pack_orm_image(ao, rough_ok, metal_const, orm_out)
    assert arr.shape == (32, 32, 3)

    res_ok = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--glb",
            str(in_glb),
            "--out",
            str(out_ok),
            "--pack-orm",
            "--ao",
            str(ao),
            "--roughness",
            str(rough_ok),
            "--metallic",
            str(metal_const),
            "--normal-map",
            str(nrm),
            "--require-pbr",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_ok.returncode == 0, res_ok.stderr + res_ok.stdout
    doc_ok, _ = pmp.read_glb(out_ok)
    mat0 = doc_ok["materials"][0]
    mr_idx = mat0["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"]
    occ_idx = mat0["occlusionTexture"]["index"]
    assert mr_idx == occ_idx
    assert doc_ok["textures"][mr_idx]["source"] == 0
    assert len(doc_ok["images"]) == 2  # ORM (shared) + normal

    # 1x1 constant ORM must fail with ANDON:
    res_const = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOL),
            "--glb",
            str(in_glb),
            "--out",
            str(out_const),
            "--pack-orm",
            "--roughness",
            str(rough_const),
            "--metallic",
            str(metal_const),
            "--normal-map",
            str(nrm),
            "--require-pbr",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_const.returncode != 0
    assert "ANDON:" in (res_const.stderr + res_const.stdout)


def test_alpha_cutout_and_emissive_slot_checks(tmp_path):
    glb = tmp_path / "slots.glb"
    _write_lantern_with_wick_glb(
        glb,
        include_wick=True,
        extra_mats=[
            {"name": "leaf_mask", "alphaMode": "MASK", "alphaCutoff": 0.5, "doubleSided": True},
            {"name": "flame", "emissiveFactor": [1.0, 0.5, 0.1]},
        ],
    )
    receipt = pmp.check_pbr_channels(
        glb, material_profiles=["opaque", "alpha_cutout", "emissive"]
    )
    assert receipt["material_count"] == 3

    with pytest.raises(SystemExit) as exc:
        pmp.check_pbr_channels(glb, material_profiles=["glass_transmissive"])
    assert "ANDON:" in str(exc.value)


def test_insert_glass_primitive_emits_uv0(tmp_path):
    for shape in ("quad", "cylinder"):
        glb = tmp_path / f"lantern_{shape}.glb"
        _write_lantern_with_wick_glb(glb, include_wick=True)
        doc, bin_b = pmp.read_glb(glb)
        prefix_len = len(bin_b)
        prefix_bytes = bytes(bin_b)
        pmp.insert_glass_primitive(doc, bin_b, shape=shape)
        assert bytes(bin_b[:prefix_len]) == prefix_bytes
        glass_prim = doc["meshes"][0]["primitives"][-1]
        assert "TEXCOORD_0" in glass_prim["attributes"]
        uv = pmp._read_accessor(doc, bin_b, glass_prim["attributes"]["TEXCOORD_0"])
        assert uv.shape[1] == 2
        assert float(uv.min()) >= 0.0 and float(uv.max()) <= 1.0
