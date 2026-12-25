"""Hermetic tests for facet v0.11.1 mesh, PBR, ship, anatomy, face-detail, and ANDON gates."""

import ast
import io
import json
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
TOOLS = REPO / "tools"

sys.path.insert(0, str(TOOLS))
import blender_norm_decimate as bnd  # noqa: E402
import charter_preflight as cp  # noqa: E402
import hero_face_detail as hfd  # noqa: E402
import mesh_clean as mc  # noqa: E402
import pbr_material_pack as pmp  # noqa: E402
import rig_anatomy as ra  # noqa: E402

BANNED_WORDS = ("verified", "shipped", "works", "decisive", "validated", "proven")
GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _encode_png(arr_u8):
    buf = io.BytesIO()
    Image.fromarray(arr_u8, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _build_textured_mesh_glb(
    out_path,
    verts,
    faces,
    uvs=None,
    albedo_rgb=(150, 145, 138),
    ao_val=210,
    rough_Range=(140, 210),
    metal_val=0,
    color0=None,
    add_col=True,
    stages=None,
):
    v = np.asarray(verts, dtype="<f4")
    f = np.asarray(faces, dtype="<u4").reshape(-1)
    if uvs is None:
        lo = v.min(axis=0)
        span = np.maximum(v.max(axis=0) - lo, 1e-5)
        u0 = np.stack([(v[:, 0] - lo[0]) / span[0], (v[:, 1] - lo[1]) / span[1]], axis=-1).astype("<f4")
    else:
        u0 = np.asarray(uvs, dtype="<f4")

    bin_buf = bytearray()
    bvs = []
    accs = []

    def add_bv(raw_b, target=None):
        rem = len(bin_buf) % 4
        if rem:
            bin_buf.extend(b"\x00" * (4 - rem))
        off = len(bin_buf)
        bin_buf.extend(raw_b)
        d = {"buffer": 0, "byteOffset": off, "byteLength": len(raw_b)}
        if target is not None:
            d["target"] = target
        bvs.append(d)
        return len(bvs) - 1

    def add_acc(arr, atype, ctype, target=None, minmax=False):
        bv_i = add_bv(np.ascontiguousarray(arr).tobytes(), target=target)
        ac = {"bufferView": bv_i, "componentType": ctype, "count": int(len(arr)), "type": atype}
        if minmax and len(arr) > 0:
            ac["min"] = [float(x) for x in arr.min(axis=0)]
            ac["max"] = [float(x) for x in arr.max(axis=0)]
        accs.append(ac)
        return len(accs) - 1

    alb_img = np.full((32, 32, 3), albedo_rgb, dtype=np.uint8)
    ao_ch = np.full((32, 32), int(ao_val), dtype=np.uint8)
    r_ch = np.tile(np.linspace(rough_Range[0], rough_Range[1], 32, dtype=np.uint8), (32, 1))
    m_ch = np.full((32, 32), int(metal_val), dtype=np.uint8)
    orm_img = np.stack([ao_ch, r_ch, m_ch], axis=-1)
    nrm_img = np.full((32, 32, 3), (128, 128, 255), dtype=np.uint8)

    images = []
    textures = []
    for tag, arr in (("alb", alb_img), ("orm", orm_img), ("nrm", nrm_img)):
        bv_i = add_bv(_encode_png(arr))
        images.append({"bufferView": bv_i, "mimeType": "image/png", "name": tag})
        textures.append({"source": len(images) - 1})

    attrs = {
        "POSITION": add_acc(v, "VEC3", 5126, 34962, minmax=True),
        "TEXCOORD_0": add_acc(u0, "VEC2", 5126, 34962, minmax=True),
    }
    if color0 is not None:
        attrs["COLOR_0"] = add_acc(np.asarray(color0, dtype="<f4"), "VEC4", 5126, 34962)
    idx_acc = add_acc(f, "SCALAR", 5125, 34963)

    meshes = [{"name": "render", "primitives": [{"attributes": attrs, "indices": idx_acc, "material": 0, "mode": 4}]}]
    nodes = [{"name": "render", "mesh": 0}]

    if add_col:
        box = trimesh.creation.box(extents=[0.5, 0.5, 0.5])
        box.apply_translation([0.0, 0.25, 0.0])
        cp_acc = add_acc(np.asarray(box.vertices, dtype="<f4"), "VEC3", 5126, 34962, minmax=True)
        ci_acc = add_acc(np.asarray(box.faces, dtype="<u2").reshape(-1), "SCALAR", 5123, 34963)
        meshes.append({"name": "render_COL", "primitives": [{"attributes": {"POSITION": cp_acc}, "indices": ci_acc}]})
        nodes.append({"name": "render_COL", "mesh": 1, "extras": {"collision_hull": True}})

    asset = {"version": "2.0"}
    if stages is not None:
        asset["extras"] = {"facet_stages": list(stages)}

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc = {
        "asset": asset,
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": [
            {
                "name": "mat0",
                "alphaMode": "OPAQUE",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 1},
                    "metallicFactor": 1.0,
                    "roughnessFactor": 1.0,
                },
                "occlusionTexture": {"index": 1},
                "normalTexture": {"index": 2},
            }
        ],
        "textures": textures,
        "images": images,
        "accessors": accs,
        "bufferViews": bvs,
        "buffers": [{"byteLength": len(padded_bin)}],
    }
    j_bytes = _pad4(json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"), b" ")
    total = 12 + 8 + len(j_bytes) + 8 + len(padded_bin)
    Path(out_path).write_bytes(
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, total)
        + struct.pack("<II", len(j_bytes), CHUNK_JSON)
        + j_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )


def test_v0111_source_ascii_no_banned_words_no_bare_andon():
    targets = [
        TOOLS / "blender_norm_decimate.py",
        TOOLS / "_blender_lod.py",
        TOOLS / "hero_face_detail.py",
        TOOLS / "ship_rig.py",
        TOOLS / "pbr_material_pack.py",
        TOOLS / "mesh_clean.py",
        TOOLS / "rig_anatomy.py",
        TOOLS / "charter_preflight.py",
        TOOLS / "verify" / "lookdev_sheet.py",
    ]
    for path in targets + [Path(__file__)]:
        txt = path.read_bytes().decode("ascii")
        py_compile.compile(str(path), doraise=True)
        if path != Path(__file__):
            low = txt.lower()
            for word in BANNED_WORDS:
                assert word not in low, f"Banned word {word!r} in {path}"
        tree = ast.parse(txt, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                if "ANDON" in msg_src:
                    raise AssertionError(f"Forbidden bare assert with ANDON in {path}")
            if path in (TOOLS / "blender_norm_decimate.py", TOOLS / "_blender_lod.py"):
                # Top-level bpy import check
                if isinstance(node, ast.Module):
                    for stmt in node.body:
                        if isinstance(stmt, ast.Import):
                            assert all(a.name != "bpy" for a in stmt.names)


def test_gate1_swiss_cheese_torn_mesh_refused_while_watertight_passes(tmp_path):
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=0.5)
    sphere.apply_translation([0.0, 0.5, 0.0])

    # Clean watertight mesh (>64 tris) passes Gate 1
    clean_glb = tmp_path / "clean_prop.glb"
    _build_textured_mesh_glb(clean_glb, sphere.vertices, sphere.faces)
    cert = cp.run_preflight(
        clean_glb,
        "environment_prop",
        require_uv=True,
        require_pbr=True,
        surface_class="dielectric",
    )
    assert cert["modifiers"]["mesh_integrity"]["r_open"] == 0.0
    assert cert["modifiers"]["mesh_integrity"]["n_micro"] == 0

    # Punch Swiss-cheese pinholes by dropping every 5th triangle
    keep_idx = [i for i in range(len(sphere.faces)) if i % 5 != 0]
    torn_faces = sphere.faces[keep_idx]
    torn_glb = tmp_path / "torn_prop.glb"
    _build_textured_mesh_glb(torn_glb, sphere.vertices, torn_faces)
    with pytest.raises(SystemExit) as exc:
        cp.run_preflight(torn_glb, "environment_prop", require_uv=True)
    assert "Gate 1" in str(exc.value)


def test_gate2_stalactite_curtain_refused_and_pruned_by_mesh_clean(tmp_path):
    body = trimesh.creation.icosphere(subdivisions=3, radius=0.45)
    body.apply_translation([0.0, 0.75, 0.0])
    # Real thick pedestal leg resting at y=0.0 (w_min = 0.20 >> 0.015 * L_max -> preserved)
    pedestal = trimesh.creation.cylinder(radius=0.10, height=0.70, sections=16)
    pedestal.apply_transform(trimesh.transformations.rotation_matrix(0.5 * np.pi, [1, 0, 0]))
    pedestal.apply_translation([0.0, 0.35, 0.0])
    parts = [body, pedestal]
    # Add 16 thin vertical stalactite stalks hanging from body belly down to y=0.0
    for k in range(16):
        ang = 2.0 * np.pi * k / 16.0
        stalk = trimesh.creation.cylinder(radius=0.004, height=0.55, sections=6)
        stalk.apply_transform(trimesh.transformations.rotation_matrix(0.5 * np.pi, [1, 0, 0]))
        stalk.apply_translation([0.32 * np.cos(ang), 0.275, 0.32 * np.sin(ang)])
        parts.append(stalk)
    bad_mesh = trimesh.util.concatenate(parts)

    bad_glb = tmp_path / "stalactite_prop.glb"
    _build_textured_mesh_glb(bad_glb, bad_mesh.vertices, bad_mesh.faces)
    with pytest.raises(SystemExit) as exc:
        cp.run_preflight(bad_glb, "environment_prop")
    assert "Gate 2" in str(exc.value)

    # Clean via mesh_clean --prune-floor-curtains and confirm stage stamp + Gate 2 pass
    cleaned_glb = tmp_path / "cleaned_prop.glb"
    res = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "mesh_clean.py"),
            "--glb",
            str(bad_glb),
            "--out",
            str(cleaned_glb),
            "--prune-floor-curtains",
            "--max-vert-frac",
            "0.35",
            "--max-area-frac",
            "0.35",
            "--min-dominant-area-frac",
            "0.70",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    cert = cp.run_preflight(cleaned_glb, "environment_prop", require_stage="mesh_clean")
    assert cert["modifiers"]["mesh_integrity"]["n_stalks"] == 0


def test_gate3_color0_bleed_refused(tmp_path):
    sphere = trimesh.creation.icosphere(subdivisions=2, radius=0.4)
    sphere.apply_translation([0.0, 0.4, 0.0])
    bleed = np.zeros((len(sphere.vertices), 4), dtype="<f4")
    bleed[:, 0] = 0.8
    bleed[:, 3] = 1.0
    bad_glb = tmp_path / "bleed.glb"
    _build_textured_mesh_glb(bad_glb, sphere.vertices, sphere.faces, color0=bleed)

    with pytest.raises(SystemExit) as exc1:
        cp.run_preflight(bad_glb, "environment_prop")
    assert "COLOR_0 present" in str(exc1.value)

    with pytest.raises(SystemExit) as exc2:
        cp.run_preflight(bad_glb, "environment_prop", allow_vertex_color=True)
    assert "dead-channel" in str(exc2.value)


def test_gate4_dielectric_chrome_and_crushed_ao_repaired_by_pbr_pack(tmp_path):
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=0.5)
    sphere.apply_translation([0.0, 0.5, 0.0])

    # Hallucinated chrome metallic=250, crushed AO=15, tar-black stone albedo=(32,32,34)
    bad_glb = tmp_path / "tar_chrome_stone.glb"
    _build_textured_mesh_glb(
        bad_glb,
        sphere.vertices,
        sphere.faces,
        albedo_rgb=(32, 32, 34),
        ao_val=15,
        metal_val=250,
    )
    with pytest.raises(SystemExit) as exc:
        cp.run_preflight(bad_glb, "environment_prop", require_uv=True, surface_class="dielectric")
    assert "Gate 4" in str(exc.value)

    fixed_glb = tmp_path / "fixed_stone.glb"
    doc, bin_b = pmp.read_glb(bad_glb)
    pmp.sanitize_embedded_pbr(doc, bin_b, surface_class="dielectric", min_albedo_luma=0.30)
    pmp.write_glb(fixed_glb, doc, bin_b)

    cert = cp.run_preflight(
        fixed_glb,
        "environment_prop",
        require_uv=True,
        require_pbr=True,
        surface_class="dielectric",
    )
    sp = cert["modifiers"]["surface_pbr"]
    assert sp["metallic_p95"] == 0.0
    assert sp["ao_median"] >= 0.45
    assert sp["albedo_luma_median"] >= 0.24


def test_rig_anatomy_arachnid_expands_midline_hub_with_asymmetric_legs():
    # Root 0 at X=0 -> midline hub 1 at X=0.002 with abdomen 2 (X=0) + 4 right legs + 1 left leg,
    # plus 3 left legs directly on root 0 => 8 legs total (4 L, 4 R).
    positions = {
        0: np.array([0.0, 0.20, 0.0]),
        1: np.array([0.002, 0.21, -0.06]),
        2: np.array([0.0, 0.23, -0.25]),
        3: np.array([0.0, 0.22, -0.45]),
    }
    children = {0: [1], 1: [2], 2: [3], 3: []}
    nxt = 4
    # 3 left legs under root 0 (+X)
    for z in (0.18, 0.08, -0.02):
        a, b = nxt, nxt + 1
        nxt += 2
        positions[a] = np.array([0.14, 0.16, z])
        positions[b] = np.array([0.38, 0.02, z])
        children[0].append(a)
        children[a] = [b]
        children[b] = []
    # 1 left leg + 4 right legs under midline hub 1 (asymmetric -> average tip X is strongly negative!)
    for side_x, z in ((0.36, -0.14), (-0.36, 0.16), (-0.38, 0.06), (-0.38, -0.04), (-0.36, -0.14)):
        a, b = nxt, nxt + 1
        nxt += 2
        positions[a] = np.array([0.4 * side_x, 0.16, z])
        positions[b] = np.array([side_x, 0.02, z])
        children[1].append(a)
        children[a] = [b]
        children[b] = []

    skel = {
        "positions": positions,
        "children": children,
        "roots": [0],
        "joint_indices": sorted(positions.keys()),
        "axes": {"lat": 0, "up": 1, "fwd": 2},
    }
    rmap, details = ra._classify_exotic(skel, 1, 0, 2, "arachnid")
    assert details["leg_chain_count"] == 8
    assert rmap[1].startswith("spine_")


def test_mesh_clean_compacts_morph_targets_and_hero_face_detail_splits_cleanly(tmp_path):
    # Skinned sphere head + floating shrapnel debris + 6 morph targets
    head = trimesh.creation.icosphere(subdivisions=3, radius=0.14)
    head.apply_translation([0.0, 1.62, 0.0])
    torso = trimesh.creation.box(extents=[0.42, 1.35, 0.24])
    torso.apply_translation([0.0, 0.72, 0.0])
    debris = trimesh.creation.icosphere(subdivisions=1, radius=0.004)
    debris.apply_translation([0.35, 1.65, 0.0])
    full = trimesh.util.concatenate([torso, head, debris])

    raw_glb = tmp_path / "hero_raw.glb"
    _build_textured_mesh_glb(raw_glb, full.vertices, full.faces, albedo_rgb=(175, 138, 114), add_col=False)
    doc, bin_b = hfd.read_glb(raw_glb)
    n_v = len(full.vertices)
    # Add head + body skinning and 6 morph targets
    is_head = full.vertices[:, 1] > 1.44
    joints = np.zeros((n_v, 4), dtype="<u1")
    joints[is_head, 0] = 1
    weights = np.zeros((n_v, 4), dtype="<f4")
    weights[:, 0] = 1.0
    prim = doc["meshes"][0]["primitives"][0]
    prim["attributes"]["JOINTS_0"] = hfd._append_accessor(doc, bin_b, joints, "VEC4", 5121, 34962)
    prim["attributes"]["WEIGHTS_0"] = hfd._append_accessor(doc, bin_b, weights, "VEC4", 5126, 34962)
    t_names = ["blink_l", "blink_r", "jaw_open", "smile", "frown", "brow_up"]
    targets = []
    for ti, tn in enumerate(t_names):
        d = np.zeros((n_v, 3), dtype="<f4")
        # Displace front head vertices
        front_h = is_head & (full.vertices[:, 2] > 0.04)
        d[front_h, 1] = 0.005 * (ti + 1)
        targets.append({"POSITION": hfd._append_accessor(doc, bin_b, d, "VEC3", 5126, 34962, include_minmax=True)})
    prim["targets"] = targets
    doc["meshes"][0]["extras"] = {"targetNames": t_names}
    doc["nodes"] = [
        {"name": "hips"},
        {"name": "head"},
        {"name": "hero_mesh", "mesh": 0, "skin": 0},
    ]
    doc["skins"] = [{"joints": [0, 1]}]
    doc["scenes"] = [{"nodes": [0, 1, 2]}]
    hfd.write_glb(raw_glb, doc, bin_b)

    clean_p = tmp_path / "hero_clean.glb"
    doc_c, bin_c = mc.read_glb(raw_glb)
    mc.clean_glb(doc_c, bin_c, max_vert_frac=0.08, min_dominant_area_frac=0.50)
    mc.write_glb(clean_p, doc_c, bin_c)

    # Confirm morph target counts match compacted POSITION count
    p0 = doc_c["meshes"][0]["primitives"][0]
    pos_cnt = doc_c["accessors"][p0["attributes"]["POSITION"]]["count"]
    for tgt in p0["targets"]:
        assert doc_c["accessors"][tgt["POSITION"]]["count"] == pos_cnt

    # Run hero_face_detail 1024x1024 split + anatomical eye composite
    detail_p = tmp_path / "hero_detail.glb"
    doc_d, bin_d = hfd.read_glb(clean_p)
    rep = hfd.upgrade_hero_face_detail(doc_d, bin_d, face_res=512)
    hfd.write_glb(detail_p, doc_d, bin_d)
    assert rep["face_tris"] >= 12
    assert len(doc_d["meshes"][0]["primitives"]) == 2
    for pr in doc_d["meshes"][0]["primitives"]:
        pc = doc_d["accessors"][pr["attributes"]["POSITION"]]["count"]
        for tgt in pr["targets"]:
            assert doc_d["accessors"][tgt["POSITION"]]["count"] == pc


def test_blender_norm_decimate_argparser_and_stage_stamp(tmp_path):
    assert bnd.parse_box_size("2.0,2.5,0.5") == (2.0, 2.5, 0.5)
    with pytest.raises(SystemExit):
        bnd.parse_box_size("2.0,-1.0,0.5")
    g = tmp_path / "s.glb"
    sphere = trimesh.creation.icosphere(subdivisions=1, radius=0.5)
    _build_textured_mesh_glb(g, sphere.vertices, sphere.faces, add_col=False)
    stages = bnd.stamp_facet_stage(g, "blender_norm_decimate")
    assert "blender_norm_decimate" in stages
