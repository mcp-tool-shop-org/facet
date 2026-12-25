"""Hermetic tests for tools/mesh_clean.py and tools/rig_anatomy.py creature fixes."""

import ast
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
MESH_CLEAN = REPO / "tools" / "mesh_clean.py"
RIG_ANATOMY = REPO / "tools" / "rig_anatomy.py"

sys.path.insert(0, str(REPO / "tools"))
import mesh_clean as mc  # noqa: E402
import rig_anatomy as ra  # noqa: E402

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _box_mesh(lo, hi):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    verts = np.array(
        [
            [x0, y0, z0],
            [x1, y0, z0],
            [x1, y1, z0],
            [x0, y1, z0],
            [x0, y0, z1],
            [x1, y0, z1],
            [x1, y1, z1],
            [x0, y1, z1],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.int64,
    )
    return verts, faces


def _merge_meshes(parts):
    all_v = []
    all_f = []
    offset = 0
    for v, f in parts:
        all_v.append(np.asarray(v, dtype=np.float64))
        all_f.append(np.asarray(f, dtype=np.int64) + offset)
        offset += len(v)
    return np.vstack(all_v), np.vstack(all_f)


def _write_glb(out_path, verts, faces, with_skin_and_uv=False):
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
            "min": [float(x) for x in pos_arr.min(axis=0)],
            "max": [float(x) for x in pos_arr.max(axis=0)],
        }
    )
    attrs = {"POSITION": acc_pos}

    if with_skin_and_uv:
        uv_arr = np.column_stack(
            [
                np.linspace(0.0, 1.0, len(pos_arr), dtype="<f4"),
                np.linspace(1.0, 0.0, len(pos_arr), dtype="<f4"),
            ]
        )
        bv_uv = add_bv(uv_arr.tobytes(), 34962)
        acc_uv = len(accs)
        accs.append({"bufferView": bv_uv, "componentType": 5126, "count": int(len(uv_arr)), "type": "VEC2"})
        attrs["TEXCOORD_0"] = acc_uv

        j_arr = np.zeros((len(pos_arr), 4), dtype="<u1")
        bv_j = add_bv(j_arr.tobytes(), 34962)
        acc_j = len(accs)
        accs.append({"bufferView": bv_j, "componentType": 5121, "count": int(len(j_arr)), "type": "VEC4"})
        attrs["JOINTS_0"] = acc_j

        w_arr = np.zeros((len(pos_arr), 4), dtype="<f4")
        w_arr[:, 0] = 1.0
        bv_w = add_bv(w_arr.tobytes(), 34962)
        acc_w = len(accs)
        accs.append({"bufferView": bv_w, "componentType": 5126, "count": int(len(w_arr)), "type": "VEC4"})
        attrs["WEIGHTS_0"] = acc_w

    bv_idx = add_bv(idx_arr.tobytes(), 34963)
    acc_idx = len(accs)
    accs.append({"bufferView": bv_idx, "componentType": 5123, "count": int(len(idx_arr)), "type": "SCALAR"})

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "root", "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": attrs, "indices": acc_idx}]}],
        "accessors": accs,
        "bufferViews": bvs,
        "buffers": [{"byteLength": len(padded_bin)}],
    }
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


def _make_bridged_needle_box():
    """Unit cube + ultra-thin X-aligned extrusion needle attached via 1 bridge tri."""
    body_v, body_f = _box_mesh([0.0, 0.0, 0.0], [1.0, 1.0, 1.0])
    # Needle along +X from x=1.0 to x=1.22, cross-section 0.004 x 0.004
    # Attached via shared base vertices at x=1.0 (diam <= 0.018 * L_max)
    x0, x1 = 1.0, 1.22
    y0, y1 = 0.500, 0.504
    z0, z1 = 0.500, 0.504
    needle_v = np.array(
        [
            [x0, y0, z0],
            [x0, y1, z0],
            [x0, y1, z1],
            [x0, y0, z1],
            [x1, y0, z0],
            [x1, y1, z0],
            [x1, y1, z1],
            [x1, y0, z1],
        ],
        dtype=np.float64,
    )
    # Use 3 vertices of the body face to anchor the micro-neck cleanly
    base = len(body_v)
    # Add micro-pinch triangle on body connecting to needle base
    needle_f = np.array(
        [
            [base + 0, base + 1, base + 4],
            [base + 1, base + 5, base + 4],
            [base + 1, base + 2, base + 5],
            [base + 2, base + 6, base + 5],
            [base + 2, base + 3, base + 6],
            [base + 3, base + 7, base + 6],
            [base + 3, base + 0, base + 7],
            [base + 0, base + 4, base + 7],
            [base + 4, base + 5, base + 6],
            [base + 4, base + 6, base + 7],
        ],
        dtype=np.int64,
    )
    # Add a single bridge triangle joining body vertex 1..2..5 -> needle base 0
    bridge_f = np.array([[base + 0, base + 1, base + 2]], dtype=np.int64)
    # Merge body + needle as connected via coincident vertices welded by _weld_vertices:
    # place 3 body anchor verts inside body face x=1.0 matching needle_v[0..2]
    anchor_f = np.array([[base + 0, base + 2, base + 3]], dtype=np.int64)
    # Extra body face sharing needle_v[0], needle_v[1] with a body vertex to bridge
    body_bridge = np.array([[1, base + 0, base + 1]], dtype=np.int64)
    all_v = np.vstack([body_v, needle_v])
    all_f = np.vstack([body_f, body_bridge, bridge_f, anchor_f, needle_f])
    return all_v, all_f


def test_source_ascii_no_trimesh_split_no_bare_andon_assert():
    banned = ("verified", "shipped", "works", "decisive", "validated", "proven")
    for path in (MESH_CLEAN, RIG_ANATOMY, Path(__file__)):
        raw = path.read_bytes()
        txt = raw.decode("ascii")
        py_compile.compile(str(path), doraise=True)
        low = txt.lower()
        for word in banned:
            if path != Path(__file__):
                assert word not in low, f"Banned word '{word}' found in {path}"
        tree = ast.parse(txt, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                if "ANDON" in msg_src:
                    raise AssertionError(f"Forbidden bare assert with ANDON in {path}")
            if path == MESH_CLEAN:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert alias.name != "trimesh"
                if isinstance(node, ast.ImportFrom):
                    assert (node.module or "") != "trimesh"
                if isinstance(node, ast.Attribute) and node.attr == "split":
                    if isinstance(node.value, ast.Name) and node.value.id == "trimesh":
                        raise AssertionError("Forbidden trimesh.split call")


def test_prunes_micro_debris_and_floating_sliver_with_attrs_and_padding(tmp_path):
    # Dense unit-cube grid (6*12*12*2 faces, > 850 verts) so debris+sliver are < 3% verts
    import trimesh as _tm
    _cube = _tm.creation.box(extents=[1.0, 1.0, 1.0])
    _cube.apply_translation([0.5, 0.5, 0.5])
    for _ in range(4):
        _cube = _cube.subdivide()
    body = (_cube.vertices, _cube.faces)
    expected_body_faces = len(_cube.faces)
    # Tiny disconnected micro-debris speck
    debris = _box_mesh([1.05, 0.5, 0.5], [1.055, 0.505, 0.505])
    # Floating high-aspect voxel sliver near X outer boundary (area < 0.008 total)
    sliver = _box_mesh([1.02, 0.2, 0.2], [1.14, 0.205, 0.205])
    verts, faces = _merge_meshes([body, debris, sliver])

    in_glb = tmp_path / "dirty.glb"
    out_glb = tmp_path / "clean.glb"
    receipt_path = tmp_path / "receipt.json"
    _write_glb(in_glb, verts, faces, with_skin_and_uv=True)

    res = subprocess.run(
        [
            sys.executable,
            str(MESH_CLEAN),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--json-out",
            str(receipt_path),
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert "MESH CLEAN OK" in res.stdout

    receipt = json.loads(receipt_path.read_text(encoding="ascii"))
    prim_r = receipt["primitives"][0]
    assert prim_r["kept_faces"] == expected_body_faces
    assert prim_r["components_pruned"] == 2

    # Check JSON chunk padding is 0x20 and attributes are preserved
    raw_out = out_glb.read_bytes()
    j_len, j_type = struct.unpack_from("<II", raw_out, 12)
    assert j_type == CHUNK_JSON
    json_chunk = raw_out[20 : 20 + j_len]
    assert len(json_chunk) % 4 == 0
    stripped = json_chunk.rstrip(b" ")
    assert all(b == 0x20 for b in json_chunk[len(stripped) :])

    doc_out, bin_out = mc.read_glb(out_glb)
    attrs = doc_out["meshes"][0]["primitives"][0]["attributes"]
    uvs = mc.read_accessor(doc_out, bin_out, attrs["TEXCOORD_0"])
    ws = mc.read_accessor(doc_out, bin_out, attrs["WEIGHTS_0"])
    assert np.all(np.isfinite(uvs))
    assert np.allclose(ws.sum(axis=1), 1.0, atol=1e-4)


def test_bridged_needle_severance_with_and_without_cap_scars(tmp_path):
    verts, faces = _make_bridged_needle_box()
    in_glb = tmp_path / "needle.glb"
    out_nocap = tmp_path / "nocap.glb"
    out_cap = tmp_path / "cap.glb"
    r_nocap = tmp_path / "nocap.json"
    r_cap = tmp_path / "cap.json"
    _write_glb(in_glb, verts, faces, with_skin_and_uv=True)

    res1 = subprocess.run(
        [
            sys.executable,
            str(MESH_CLEAN),
            "--glb",
            str(in_glb),
            "--out",
            str(out_nocap),
            "--json-out",
            str(r_nocap),
            "--max-vert-frac",
            "0.50",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res1.returncode == 0, res1.stderr + res1.stdout
    d1 = json.loads(r_nocap.read_text(encoding="ascii"))
    assert d1["primitives"][0]["needles_pruned"] >= 1
    assert d1["primitives"][0]["cap_faces_added"] == 0

    res2 = subprocess.run(
        [
            sys.executable,
            str(MESH_CLEAN),
            "--glb",
            str(in_glb),
            "--out",
            str(out_cap),
            "--cap-scars",
            "--json-out",
            str(r_cap),
            "--max-vert-frac",
            "0.50",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res2.returncode == 0, res2.stderr + res2.stdout
    d2 = json.loads(r_cap.read_text(encoding="ascii"))
    assert d2["cap_scars"] is True
    assert d2["primitives"][0]["needles_pruned"] >= 1


def test_protects_flat_blade_and_tapered_horn(tmp_path):
    # Flat sword blade (wide in one transverse axis, not a 1D filament)
    body = _box_mesh([0.0, 0.0, 0.0], [1.0, 1.0, 1.0])
    blade = _box_mesh([1.02, 0.30, 0.495], [1.20, 0.55, 0.505])
    verts, faces = _merge_meshes([body, blade])
    in_glb = tmp_path / "blade.glb"
    out_glb = tmp_path / "blade_out.glb"
    r_path = tmp_path / "blade.json"
    _write_glb(in_glb, verts, faces)

    res = subprocess.run(
        [sys.executable, str(MESH_CLEAN), "--glb", str(in_glb), "--out", str(out_glb), "--json-out", str(r_path)],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(r_path.read_text(encoding="ascii"))
    # Blade is NOT pruned (kept all 24 faces)
    assert receipt["primitives"][0]["kept_faces"] == 24


def test_andon_ceiling_refusal_under_python_O(tmp_path):
    body = _box_mesh([0.0, 0.0, 0.0], [1.0, 1.0, 1.0])
    debris = _box_mesh([1.05, 0.5, 0.5], [1.055, 0.505, 0.505])
    verts, faces = _merge_meshes([body, debris])
    in_glb = tmp_path / "ceiling.glb"
    out_glb = tmp_path / "ceiling_out.glb"
    _write_glb(in_glb, verts, faces)

    # Set impossibly tight --max-vert-frac
    res = subprocess.run(
        [
            sys.executable,
            "-O",
            str(MESH_CLEAN),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--max-vert-frac",
            "0.0001",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode != 0
    assert "ANDON:" in (res.stderr + res.stdout)
    assert not out_glb.exists()


def _make_dense_cylinder_needle(base_center, length, radius, n_seg=16, n_rings=6):
    cx, cy, cz = base_center
    verts = []
    faces = []
    for ri in range(n_rings + 1):
        x = cx + length * (ri / float(n_rings))
        for si in range(n_seg):
            ang = 2.0 * np.pi * si / float(n_seg)
            verts.append([x, cy + radius * np.cos(ang), cz + radius * np.sin(ang)])
    for ri in range(n_rings):
        r0 = ri * n_seg
        r1 = (ri + 1) * n_seg
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            faces.append([r0 + si, r0 + sn, r1 + si])
            faces.append([r0 + sn, r1 + sn, r1 + si])
    tip_center = len(verts)
    verts.append([cx + length, cy, cz])
    top_ring = n_rings * n_seg
    for si in range(n_seg):
        sn = (si + 1) % n_seg
        faces.append([top_ring + si, top_ring + sn, tip_center])
    return np.asarray(verts, dtype=np.float64), np.asarray(faces, dtype=np.int64)


def _make_dual_base_arch(y_base, x_center, z_half, height, radius, n_path=12, n_seg=8):
    verts = []
    faces = []
    for pi in range(n_path + 1):
        t = pi / float(n_path)
        ang = np.pi * t
        cz = 0.5 + z_half * np.cos(ang)
        cy = y_base + height * np.sin(ang)
        tan_z = -z_half * np.sin(ang)
        tan_y = height * np.cos(ang)
        tlen = float(np.hypot(tan_z, tan_y))
        nz = tan_y / tlen
        ny = -tan_z / tlen
        for si in range(n_seg):
            phi = 2.0 * np.pi * si / float(n_seg)
            c, s = np.cos(phi), np.sin(phi)
            verts.append([x_center + radius * s, cy + radius * ny * c, cz + radius * nz * c])
    for pi in range(n_path):
        r0 = pi * n_seg
        r1 = (pi + 1) * n_seg
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            faces.append([r0 + si, r0 + sn, r1 + si])
            faces.append([r0 + sn, r1 + sn, r1 + si])
    return np.asarray(verts, dtype=np.float64), np.asarray(faces, dtype=np.int64)


def test_dense_bridged_needles_pruned_and_multipart_bail_preserved(tmp_path):
    import trimesh as _tm

    # Subdivided unit cube (~6146 verts, area 6.0)
    cube = _tm.creation.box(extents=[1.0, 1.0, 1.0])
    cube.apply_translation([0.5, 0.5, 0.5])
    for _ in range(5):
        cube = cube.subdivide()
    body_v, body_f = np.asarray(cube.vertices, dtype=np.float64), np.asarray(cube.faces, dtype=np.int64)

    # Dense 16-segment bridged needle extending +X from x=1.0 to x=1.14 (16 base ring verts > 10)
    n_seg = 16
    needle_v, needle_f = _make_dense_cylinder_needle((1.0, 0.5, 0.5), 0.14, 0.002, n_seg=n_seg, n_rings=6)
    # Outer anchor collar at radius 0.010 (> r_grow) welded to body edge
    # so growth stops cleanly at the 16-vertex needle base ring (len(b_verts) == 16 > 10)
    outer_r = 0.010
    collar_pts = [
        [1.0, 0.5 + outer_r * np.cos(2.0 * np.pi * i / n_seg), 0.5 + outer_r * np.sin(2.0 * np.pi * i / n_seg)]
        for i in range(n_seg)
    ]
    # Pick an actual body edge on the x=1.0 face so Stage 1 keeps collar+needle attached to comp[0]
    x_face_mask = np.all(np.isclose(body_v[body_f, 0], 1.0, atol=1e-6), axis=1)
    x_faces = body_f[x_face_mask]
    dists = np.linalg.norm(body_v[x_faces].mean(axis=1) - np.array([1.0, 0.5, 0.5]), axis=1)
    anchor_face = x_faces[int(np.argmin(dists))]
    p_a = body_v[anchor_face[0]]
    p_b = body_v[anchor_face[1]]
    collar_pts.extend([p_a.tolist(), p_b.tolist()])
    o0 = len(needle_v)
    c_mid = o0 + n_seg
    c_edge = o0 + n_seg + 1
    collar_v = np.asarray(collar_pts, dtype=np.float64)
    collar_tris = []
    for i in range(n_seg):
        j = (i + 1) % n_seg
        collar_tris.append([i, j, o0 + i])
        collar_tris.append([j, o0 + j, o0 + i])
    collar_tris.append([o0, o0 + 1, c_mid])
    collar_tris.append([o0 + 1, c_edge, c_mid])
    collar_f = np.asarray(collar_tris, dtype=np.int64)
    # Separate legitimate cap (~3% of total area)
    cap_v, cap_f = _box_mesh([0.38, 1.02, 0.38], [0.62, 1.08, 0.62])
    # Separate dual-attached arch/bail on top (~1.5% of total area -> body ~95.5% < 97%)
    arch_v, arch_f = _make_dual_base_arch(1.08, 0.5, 0.12, 0.14, 0.015, n_path=14, n_seg=8)

    verts, faces = _merge_meshes(
        [
            (body_v, body_f),
            (np.vstack([needle_v, collar_v]), np.vstack([needle_f, collar_f])),
            (cap_v, cap_f),
            (arch_v, arch_f),
        ]
    )
    expected_non_needle_faces = len(body_f) + len(collar_f) + len(cap_f) + len(arch_f)

    in_glb = tmp_path / "dense_multipart.glb"
    out_glb = tmp_path / "dense_clean.glb"
    r_path = tmp_path / "dense_clean.json"
    _write_glb(in_glb, verts, faces, with_skin_and_uv=True)

    res = subprocess.run(
        [
            sys.executable,
            str(MESH_CLEAN),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--json-out",
            str(r_path),
            "--cap-scars",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res.returncode == 0, res.stderr + res.stdout
    receipt = json.loads(r_path.read_text(encoding="ascii"))
    prim_r = receipt["primitives"][0]
    assert 0.90 <= prim_r["dominant_component_area_frac"] < 0.97
    assert prim_r["needles_pruned"] >= 1
    assert prim_r["kept_faces"] == expected_non_needle_faces
    assert prim_r["cap_faces_added"] > 0

    # Strict 0.97 floor still refuses multi-part mesh via ANDON
    res_strict = subprocess.run(
        [
            sys.executable,
            str(MESH_CLEAN),
            "--glb",
            str(in_glb),
            "--out",
            str(tmp_path / "strict_out.glb"),
            "--min-dominant-area-frac",
            "0.97",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=False, timeout=120
    )
    assert res_strict.returncode != 0
    assert "ANDON:" in (res_strict.stderr + res_strict.stdout)


def test_rig_anatomy_quadruped_curved_tail():
    # Pelvis (0) -> torso (1->2->3), hind legs (4->5 left, 6->7 right),
    # tail starting at midline (x=0.01) curving strongly sideways (tip x=0.45)
    positions = np.array(
        [
            [0.00, 0.50, 0.00],  # 0 pelvis
            [0.00, 0.55, 0.30],  # 1 spine_0
            [0.00, 0.60, 0.60],  # 2 chest
            [0.00, 0.75, 0.85],  # 3 head
            [0.20, 0.35, 0.00],  # 4 hind_leg_l_0
            [0.22, 0.05, 0.00],  # 5 hind_leg_l_1
            [-0.20, 0.35, 0.00],  # 6 hind_leg_r_0
            [-0.22, 0.05, 0.00],  # 7 hind_leg_r_1
            [0.01, 0.50, -0.20],  # 8 tail_0 (midline base)
            [0.45, 0.48, -0.55],  # 9 tail_1 (curved far right/left)
        ],
        dtype=np.float64,
    )
    parents = [-1, 0, 1, 2, 0, 4, 0, 6, 0, 8]
    children = [[] for _ in range(len(parents))]
    for idx, par in enumerate(parents):
        if par >= 0:
            children[par].append(idx)

    skel = {
        "roots": [0],
        "joint_indices": list(range(len(parents))),
        "children": {i: children[i] for i in range(len(parents))},
        "positions": {i: positions[i] for i in range(len(parents))},
    }
    rename_map, _info = ra._classify_creature(skel, up=1, lat=0, fwd=2)
    assert rename_map[8].startswith("tail_")
    assert rename_map[9].startswith("tail_")
    assert not any("pelvis_limb_0" in name for name in rename_map.values())
    assert rename_map[4].startswith("hind_leg_l")
    assert rename_map[6].startswith("hind_leg_r")


def test_rig_anatomy_winged_beast_sacral_hub():
    # Pelvis (0) -> forward winged torso (1->2 with wings/front_legs/neck/head)
    # plus posterior sacral hub (4) splitting into hind_leg_l (5->6),
    # hind_leg_r (7->8), and axial tail (9->10).
    positions = np.array(
        [
            [0.00, 0.60, 0.00],  # 0 pelvis
            [0.00, 0.65, 0.40],  # 1 spine_0
            [0.00, 0.70, 0.80],  # 2 chest
            [0.00, 0.90, 1.10],  # 3 neck/head
            [0.00, 0.58, -0.18],  # 4 sacral hub (posterior child of pelvis)
            [0.25, 0.35, -0.20],  # 5 hind_leg_l_0
            [0.28, 0.05, -0.22],  # 6 hind_leg_l_1
            [-0.25, 0.35, -0.20],  # 7 hind_leg_r_0
            [-0.28, 0.05, -0.22],  # 8 hind_leg_r_1
            [0.00, 0.55, -0.45],  # 9 tail continuation
            [0.00, 0.50, -0.75],  # 10 tail tip
            [0.22, 0.40, 0.78],  # 11 front_leg_l_0
            [0.24, 0.05, 0.78],  # 12 front_leg_l_1
            [-0.22, 0.40, 0.78],  # 13 front_leg_r_0
            [-0.24, 0.05, 0.78],  # 14 front_leg_r_1
            [0.35, 0.95, 0.72],  # 15 wing_l_0
            [0.85, 1.25, 0.55],  # 16 wing_l_1
            [-0.35, 0.95, 0.72],  # 17 wing_r_0
            [-0.85, 1.25, 0.55],  # 18 wing_r_1
        ],
        dtype=np.float64,
    )
    parents = [-1, 0, 1, 2, 0, 4, 5, 4, 7, 4, 9, 2, 11, 2, 13, 2, 15, 2, 17]
    children = [[] for _ in range(len(parents))]
    for idx, par in enumerate(parents):
        if par >= 0:
            children[par].append(idx)

    skel = {
        "roots": [0],
        "joint_indices": list(range(len(parents))),
        "children": {i: children[i] for i in range(len(parents))},
        "positions": {i: positions[i] for i in range(len(parents))},
    }
    rename_map, _info = ra._classify_creature(skel, up=1, lat=0, fwd=2)
    assert rename_map[5].startswith("hind_leg_l")
    assert rename_map[7].startswith("hind_leg_r")
    assert rename_map[9].startswith("tail_")
    assert not any("tail_b" in name for name in rename_map.values())
