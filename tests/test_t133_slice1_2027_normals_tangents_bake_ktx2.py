"""T133: Slice 1 2027 GLB realism foundations (OpenGL +Y normals, sRGB linearization, post-split FACS morphs, MikkTSpace tangents, double-wall high-to-low raycast baker, bufferView compaction, and dual PNG/KTX2 packing)."""

from __future__ import annotations

import ast
import io
import math
import os
from pathlib import Path
import py_compile
import re
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bake_high_to_low_warp as bhw  # noqa: E402
import charter_preflight as cp  # noqa: E402
import dual_glb_pack as dgp  # noqa: E402
import face_muscle_rig as fmr  # noqa: E402
import glb_compact as gc  # noqa: E402
import hero_face_detail as hfd  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402
import pbr_material_pack as pmp  # noqa: E402
import room_compiler as rc  # noqa: E402
import semantic_binding as sb  # noqa: E402
import ship_rig as sr  # noqa: E402

BANNED = ("verified", "shipped", "works", "decisive", "validated", "proven")
NEW_SLICE1_MODULES = (
    TOOLS / "glb_compact.py",
    TOOLS / "mikktspace_tangents.py",
    TOOLS / "bake_high_to_low_warp.py",
    TOOLS / "dual_glb_pack.py",
)
MODES = [
    ("normal", [], {}),
    ("dash-O", ["-O"], {}),
    ("PYTHONOPTIMIZE", [], {"PYTHONOPTIMIZE": "1"}),
]


def _run_tool_subprocess(script: Path, args: list[str], py_flags: list[str], extra_env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(extra_env)
    return subprocess.run(
        [sys.executable, *py_flags, str(script), *args],
        cwd=str(REPO),
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )


def _subdivide_octahedron(levels: int = 2) -> tuple[np.ndarray, np.ndarray]:
    verts = np.array(
        [
            [0.0, 1.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0],
            [-1.0, 0.0, 0.0],
            [0.0, 0.0, -1.0],
            [0.0, -1.0, 0.0],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 1, 4],
            [0, 4, 3],
            [0, 3, 2],
            [5, 1, 2],
            [5, 4, 1],
            [5, 3, 4],
            [5, 2, 3],
        ],
        dtype=np.int64,
    )
    for _ in range(levels):
        edge_mid: dict[tuple[int, int], int] = {}
        v_list = verts.tolist()
        new_f: list[list[int]] = []

        def _mid(i0: int, i1: int) -> int:
            key = (min(i0, i1), max(i0, i1))
            if key in edge_mid:
                return edge_mid[key]
            m = 0.5 * ( np.array(v_list[i0]) + np.array(v_list[i1]) )
            m /= max(float(np.linalg.norm(m)), 1e-12)
            idx = len(v_list)
            v_list.append(m.tolist())
            edge_mid[key] = idx
            return idx

        for a, b, c in faces:
            ab = _mid(int(a), int(b))
            bc = _mid(int(b), int(c))
            ca = _mid(int(c), int(a))
            new_f.extend(
                [
                    [int(a), ab, ca],
                    [int(b), bc, ab],
                    [int(c), ca, bc],
                    [ab, bc, ca],
                ]
            )
        verts = np.asarray(v_list, dtype=np.float64)
        faces = np.asarray(new_f, dtype=np.int64)
    return verts, faces


def _build_uv_sphere_glb(
    out_path: Path,
    *,
    radius: float = 0.45,
    center_y: float = 0.45,
    n_rings: int = 16,
    n_segs: int = 24,
    open_bottom: bool = False,
    mat_extensions: dict | None = None,
    alpha_mode: str = "OPAQUE",
) -> Path:
    verts: list[list[float]] = []
    nrms: list[list[float]] = []
    uvs: list[list[float]] = []
    tris: list[list[int]] = []

    max_ring = n_rings - 2 if open_bottom else n_rings
    for ir in range(max_ring + 1):
        vf = ir / float(n_rings)
        phi = math.pi * vf
        sp, cp_v = math.sin(phi), math.cos(phi)
        # Disjoint left/right hemisphere UV charts to avoid periodic seam-wrap triangles
        for iseg in range(n_segs + 1):
            uf = iseg / float(n_segs)
            th = 2.0 * math.pi * uf
            nx = sp * math.cos(th)
            nz = sp * math.sin(th)
            ny = cp_v
            verts.append([radius * nx, center_y + radius * ny, radius * nz])
            nrms.append([nx, ny, nz])
            uvs.append([0.05 + 0.90 * uf, 0.05 + 0.90 * vf])

    stride = n_segs + 1
    for ir in range(max_ring):
        for iseg in range(n_segs):
            a = ir * stride + iseg
            b = ir * stride + iseg + 1
            c = (ir + 1) * stride + iseg
            d = (ir + 1) * stride + iseg + 1
            if ir > 0:
                tris.append([a, b, c])
            if ir < n_rings - 1 or open_bottom:
                tris.append([b, d, c])

    mat: dict[str, object] = {
        "name": "test_sphere_mat",
        "alphaMode": alpha_mode,
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.8, 0.8, 0.8, 1.0],
            "metallicFactor": 0.0,
            "roughnessFactor": 0.5,
        },
    }
    if mat_extensions:
        mat["extensions"] = mat_extensions

    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": [
            {"name": "sphere_render", "mesh": 0},
            {"name": "sphere_COL", "mesh": 1, "extras": {"collision_hull": True}},
        ],
        "materials": [mat],
        "meshes": [
            {"name": "sphere_render", "primitives": []},
            {"name": "sphere_COL", "primitives": []},
        ],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    if mat_extensions:
        doc["extensionsUsed"] = sorted(mat_extensions.keys())

    bin_b = bytearray()
    pos_arr = np.asarray(verts, dtype=np.float32)
    pos_arr[:, 1] -= float(pos_arr[:, 1].min())
    nrm_arr = np.asarray(nrms, dtype=np.float32)
    uv_arr = np.asarray(uvs, dtype=np.float32)
    idx_arr = np.asarray(tris, dtype=np.uint16).reshape(-1)

    pa = mkt.append_accessor_array(doc, bin_b, pos_arr, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    na = mkt.append_accessor_array(doc, bin_b, nrm_arr, "VEC3", mkt.COMP_FLOAT, target=34962)
    ua = mkt.append_accessor_array(doc, bin_b, uv_arr, "VEC2", mkt.COMP_FLOAT, target=34962)
    ia = mkt.append_accessor_array(doc, bin_b, idx_arr, "SCALAR", mkt.COMP_USHORT, target=34963)
    doc["meshes"][0]["primitives"].append(
        {"attributes": {"POSITION": pa, "NORMAL": na, "TEXCOORD_0": ua}, "indices": ia, "material": 0, "mode": 4}
    )

    # Minimal closed tetrahedron collider
    c_pos = np.array([[0.0, 0.0, 0.0], [0.2, 0.0, 0.0], [0.1, 0.2, 0.0], [0.1, 0.1, 0.2]], dtype=np.float32)
    c_idx = np.array([0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3], dtype=np.uint16)
    cpa = mkt.append_accessor_array(doc, bin_b, c_pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    cia = mkt.append_accessor_array(doc, bin_b, c_idx, "SCALAR", mkt.COMP_USHORT, target=34963)
    doc["meshes"][1]["primitives"].append({"attributes": {"POSITION": cpa}, "indices": cia, "mode": 4})

    gc.write_glb_raw(out_path, doc, bin_b)
    return out_path


def test_t133_ascii_no_bare_asserts_and_no_banned_words():
    for path in NEW_SLICE1_MODULES:
        py_compile.compile(str(path), doraise=True)
        src = path.read_bytes().decode("ascii")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                pytest.fail(f"Bare assert statement in {path.name}:{node.lineno}")
        for word in BANNED:
            if re.search(rf"\b{re.escape(word)}\b", src, re.IGNORECASE):
                pytest.fail(f"Banned word {word!r} in {path.name}")


def test_t133_gate_s1_opengl_plus_y_sobel_normal_sign_across_all_four_emitters():
    """Gate S1: Raised hemisphere bump must emit OpenGL +Y green > 128 on upper slope and < 128 on lower slope."""
    res = 64
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32)
    cx, cy, rad = 32.0, 32.0, 16.0
    dist2 = ((xx - cx) / rad) ** 2 + ((yy - cy) / rad) ** 2
    height = np.where(dist2 < 1.0, np.sqrt(np.maximum(1.0 - dist2, 0.0)), 0.0).astype(np.float32)

    n_face = hfd._sobel_normal(height, strength=4.5)
    n_pbr = pmp._height_to_sobel_normal(height, strength=4.5)
    n_ship = sr._sobel_normal(height, strength=4.5)
    n_room = rc._height_to_normal_rgb(height, strength=4.5)

    # Row 24 is upper slope (above center row 32 -> +Y_OpenGL -> green > 128)
    # Row 40 is lower slope (below center row 32 -> -Y_OpenGL -> green < 128)
    # Col 24 is left slope (-X -> red < 128), Col 40 is right slope (+X -> red > 128)
    for label, arr in (
        ("hero_face_detail", n_face),
        ("pbr_material_pack", n_pbr),
        ("ship_rig", n_ship),
        ("room_compiler", n_room),
    ):
        assert int(arr[24, 32, 1]) > 140, f"{label} upper slope green inverted: {arr[24, 32]}"
        assert int(arr[40, 32, 1]) < 116, f"{label} lower slope green inverted: {arr[40, 32]}"
        assert int(arr[32, 24, 0]) < 116, f"{label} left slope red inverted: {arr[32, 24]}"
        assert int(arr[32, 40, 0]) > 140, f"{label} right slope red inverted: {arr[32, 40]}"
        assert int(arr[32, 32, 2]) >= 240, f"{label} apex blue too low: {arr[32, 32]}"


def test_t133_gate_s5_iec61966_srgb_linearization_accuracy():
    """Gate S5: Linear Rec.709 luminance must linearize sRGB before applying Rec.709 weights."""
    sat_green = np.array([[[0.0, 180.0 / 255.0, 0.0]]], dtype=np.float64)
    naive_gamma_luma = 0.7152 * (180.0 / 255.0)
    lin_y = float(gc.linear_rec709_luminance(sat_green)[0, 0])
    expected_lin_y = 0.7152 * (((180.0 / 255.0 + 0.055) / 1.055) ** 2.4)
    assert abs(lin_y - expected_lin_y) < 1e-12
    assert abs(naive_gamma_luma - lin_y) > 0.15

    # Neutral sRGB greys preserve perceptual identity after linearize -> Rec.709 -> sRGB encode
    grey = np.array([[[0.42, 0.42, 0.42]]], dtype=np.float64)
    assert abs(float(gc.perceptual_srgb_luma_from_srgb(grey)[0, 0]) - 0.42) < 1e-9


def test_t133_gate_s2_mikktspace_single_v_flip_and_mirrored_seam_splitting(tmp_path: Path):
    """Gate S2: Standard glTF quad emits TANGENT=[1,0,0,+1] and mirrored UV seams split in lockstep."""
    pos_q = np.array(
        [[-0.5, 0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, -0.5, 0.0], [0.5, -0.5, 0.0]],
        dtype=np.float32,
    )
    nrm_q = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    # glTF UV top-left origin: v=0 at y=+0.5 (top), v=1 at y=-0.5 (bottom)
    uv_q = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]], dtype=np.float32)
    faces_q = np.array([[0, 2, 1], [1, 2, 3]], dtype=np.uint32)

    tan_q, new_f_q, remap_q = mkt.compute_mikktspace_tangents(pos_q, nrm_q, uv_q, faces_q)
    assert len(remap_q) == 4
    assert np.allclose(tan_q[:, :3], np.tile([[1.0, 0.0, 0.0]], (4, 1)), atol=1e-5)
    assert np.allclose(tan_q[:, 3], np.ones(4, dtype=np.float32), atol=1e-5)
    # Bitangent B = cross(N, T) * w = [0, +1, 0] (+Y_OpenGL upward!)
    bitan = np.cross(nrm_q, tan_q[:, :3]) * tan_q[:, 3:4]
    assert np.allclose(bitan, np.tile([[0.0, 1.0, 0.0]], (4, 1)), atol=1e-5)

    # Mirrored butterfly mesh sharing seam x=0 (vertices 1 and 4 shared by +1 left quad and -1 mirrored right quad)
    pos_m = np.array(
        [
            [-1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [1.0, 1.0, 0.0],
            [-1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    nrm_m = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (6, 1))
    # Both left (x in [-1,0]) and right (x in [0,1]) mirror u=0 at outer edge to u=1 at x=0 seam
    uv_m = np.array(
        [[0.0, 0.0], [1.0, 0.0], [0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [0.0, 1.0]],
        dtype=np.float32,
    )
    faces_m = np.array([[0, 3, 1], [1, 3, 4], [1, 4, 2], [2, 4, 5]], dtype=np.uint32)

    doc_m: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "mirror_wing", "mesh": 0}],
        "materials": [{"name": "wing_mat", "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.7}}],
        "meshes": [{"name": "mirror_wing", "primitives": []}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_m = bytearray()
    pa = mkt.append_accessor_array(doc_m, bin_m, pos_m, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    na = mkt.append_accessor_array(doc_m, bin_m, nrm_m, "VEC3", mkt.COMP_FLOAT, target=34962)
    ua = mkt.append_accessor_array(doc_m, bin_m, uv_m, "VEC2", mkt.COMP_FLOAT, target=34962)
    pin_arr = np.array([1.0, 0.5, 1.0, 0.8, 0.25, 0.8], dtype=np.float32)
    wind_arr = (1.0 - pin_arr).astype(np.float32)
    pina = mkt.append_accessor_array(doc_m, bin_m, pin_arr, "SCALAR", mkt.COMP_FLOAT, target=34962)
    winda = mkt.append_accessor_array(doc_m, bin_m, wind_arr, "SCALAR", mkt.COMP_FLOAT, target=34962)
    morph_d = np.array([[0.0, 0.0, 0.02 * i] for i in range(6)], dtype=np.float32)
    ma = mkt.append_accessor_array(doc_m, bin_m, morph_d, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    ia = mkt.append_accessor_array(doc_m, bin_m, faces_m.reshape(-1).astype(np.uint16), "SCALAR", mkt.COMP_USHORT, target=34963)
    doc_m["meshes"][0]["primitives"].append(
        {
            "attributes": {"POSITION": pa, "NORMAL": na, "TEXCOORD_0": ua, "_CLOTH_PIN": pina, "_WIND_WEIGHT": winda},
            "targets": [{"POSITION": ma}],
            "indices": ia,
            "material": 0,
            "mode": 4,
        }
    )

    in_glb = tmp_path / "mirror_in.glb"
    out_glb = tmp_path / "mirror_out.glb"
    gc.write_glb_raw(in_glb, doc_m, bin_m)
    assert mkt.main(["--glb", str(in_glb), "--out", str(out_glb)]) == 0

    doc_o, bin_o = gc.read_glb_raw(out_glb)
    prim_o = doc_o["meshes"][0]["primitives"][0]
    tan_o = mkt.read_accessor_array(doc_o, bin_o, int(prim_o["attributes"]["TANGENT"]))
    pin_o = mkt.read_accessor_array(doc_o, bin_o, int(prim_o["attributes"]["_CLOTH_PIN"]))
    morph_o = mkt.read_accessor_array(doc_o, bin_o, int(prim_o["targets"][0]["POSITION"]))
    assert len(tan_o) == 8  # 6 original + 2 split seam vertices (1 and 4)
    assert len(pin_o) == 8
    assert len(morph_o) == 8
    assert set(np.round(tan_o[:, 3], 3).tolist()) == {-1.0, 1.0}
    assert len(doc_o["bufferViews"]) == len(gc.collect_live_buffer_views(doc_o))


@pytest.mark.parametrize("mode_name,py_flags,extra_env", MODES)
def test_t133_gates_s2_s3_s4_preflight_refusals_survive_python_optimize(
    tmp_path: Path, mode_name: str, py_flags: list[str], extra_env: dict[str, str]
):
    """Gates S2, S3, and S4 must fail closed under normal, -O, and PYTHONOPTIMIZE=1 execution."""
    # 1. Gate S3: open bottom sphere with KHR_materials_volume thicknessFactor > 0 must be refused
    open_vol = _build_uv_sphere_glb(
        tmp_path / f"open_vol_{mode_name}.glb",
        open_bottom=True,
        mat_extensions={
            "KHR_materials_transmission": {"transmissionFactor": 0.9},
            "KHR_materials_volume": {"thicknessFactor": 0.04},
        },
    )
    res_s3 = _run_tool_subprocess(
        TOOLS / "charter_preflight.py",
        ["--glb", str(open_vol), "--archetype", "environment_prop", "--skip-mesh-integrity"],
        py_flags,
        extra_env,
    )
    assert res_s3.returncode != 0
    assert "Gate S3 refused KHR_materials_volume" in (res_s3.stderr + res_s3.stdout)

    # Closed watertight sphere with KHR_materials_transmission (OPAQUE + KHR_materials_ior) + KHR_materials_volume passes
    closed_vol = _build_uv_sphere_glb(
        tmp_path / f"closed_vol_{mode_name}.glb",
        open_bottom=False,
        alpha_mode="OPAQUE",
        mat_extensions={
            "KHR_materials_ior": {"ior": 1.50},
            "KHR_materials_transmission": {"transmissionFactor": 0.92},
            "KHR_materials_volume": {"thicknessFactor": 0.04},
        },
    )
    assert mkt.main(["--glb", str(closed_vol), "--out", str(closed_vol)]) == 0
    res_s3_ok = _run_tool_subprocess(
        TOOLS / "charter_preflight.py",
        [
            "--glb",
            str(closed_vol),
            "--archetype",
            "environment_prop",
            "--require-tangents",
            "--forbid-orphaned-bufferviews",
            "--skip-mesh-integrity",
        ],
        py_flags,
        extra_env,
    )
    assert res_s3_ok.returncode == 0, res_s3_ok.stderr + res_s3_ok.stdout

    # 2. Gate S2: UV sphere lacking TANGENT must be refused under --require-tangents
    no_tan = _build_uv_sphere_glb(tmp_path / f"no_tan_{mode_name}.glb", open_bottom=False)
    res_s2 = _run_tool_subprocess(
        TOOLS / "charter_preflight.py",
        ["--glb", str(no_tan), "--archetype", "environment_prop", "--require-tangents", "--skip-mesh-integrity"],
        py_flags,
        extra_env,
    )
    assert res_s2.returncode != 0
    assert "Gate S2 refused" in (res_s2.stderr + res_s2.stdout)

    # 3. Gate S4: Orphaned bufferView must be refused under --forbid-orphaned-bufferviews
    doc_ob, bin_ob = gc.read_glb_raw(closed_vol)
    bin_ob.extend(b"ORPHANED_BYTES_16")
    doc_ob["bufferViews"].append({"buffer": 0, "byteOffset": len(bin_ob) - 17, "byteLength": 17})
    orphan_glb = tmp_path / f"orphan_{mode_name}.glb"
    gc.write_glb_raw(orphan_glb, doc_ob, bin_ob)
    res_s4 = _run_tool_subprocess(
        TOOLS / "charter_preflight.py",
        [
            "--glb",
            str(orphan_glb),
            "--archetype",
            "environment_prop",
            "--forbid-orphaned-bufferviews",
            "--skip-mesh-integrity",
        ],
        py_flags,
        extra_env,
    )
    assert res_s4.returncode != 0
    assert "Gate S4 refused GLB carrying 1 orphaned bufferView" in (res_s4.stderr + res_s4.stdout)


def test_t133_post_split_hero_face_detail_to_face_muscle_rig_seam_zero(tmp_path: Path):
    """Pre-split hero_head_detail_mat primitives from hero_face_detail must extract cleanly into hero_head_mesh."""
    from test_t129_face_muscle_rig_and_oral_pocket import _build_double_wall_hero_glb

    raw_hero = tmp_path / "hero_raw.glb"
    _, bdoc = _build_double_wall_hero_glb(raw_hero, double_wall=False)

    # Add a +Z nose protrusion so hero_face_detail auto-detects +Z front matching bdoc, plus synthetic albedo PNG
    doc, bin_b = gc.read_glb_raw(raw_hero)
    pa_hero = int(doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    pos_hero = mkt.read_accessor_array(doc, bin_b, pa_hero).astype(np.float32)
    nose_mask = (pos_hero[:, 1] > 1.52) & (pos_hero[:, 1] < 1.58) & (pos_hero[:, 2] > 0.06) & (np.abs(pos_hero[:, 0]) < 0.03)
    pos_hero[nose_mask, 2] += 0.016
    doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"] = mkt.append_accessor_array(
        doc, bin_b, pos_hero, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True
    )
    alb = np.full((64, 64, 3), 172, dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(alb, mode="RGB").save(buf, format="PNG")
    png_raw = buf.getvalue()
    pad = (4 - (len(bin_b) % 4)) % 4
    if pad:
        bin_b.extend(b"\x00" * pad)
    off = len(bin_b)
    bin_b.extend(png_raw)
    bvs = doc.setdefault("bufferViews", [])
    bv_i = len(bvs)
    bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(png_raw)})
    doc["images"] = [{"bufferView": bv_i, "mimeType": "image/png", "name": "hero_albedo"}]
    doc["textures"] = [{"source": 0, "name": "hero_albedo"}]
    doc["materials"] = [
        {
            "name": "hero_body_mat",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.7},
        }
    ]
    doc["meshes"][0]["primitives"][0]["material"] = 0
    gc.write_glb_raw(raw_hero, doc, bin_b)

    detailed_glb = tmp_path / "hero_detailed.glb"
    assert hfd.main(["--glb", str(raw_hero), "--out", str(detailed_glb), "--face-res", "256"]) == 0

    doc_d, bin_d = gc.read_glb_raw(detailed_glb)
    assert len(doc_d["meshes"][0]["primitives"]) == 2
    assert len(doc_d["bufferViews"]) == len(gc.collect_live_buffer_views(doc_d))

    # Re-snap semantic_binding_v1 landmarks onto hero_head_detail_mat (prim 1) after hero_face_detail split
    face_pr = doc_d["meshes"][0]["primitives"][1]
    v_det = mkt.read_accessor_array(doc_d, bin_d, int(face_pr["attributes"]["POSITION"])).astype(np.float64)
    t_det = mkt.read_accessor_array(doc_d, bin_d, int(face_pr["indices"])).reshape(-1, 3).astype(np.int64)
    bdoc["asset_sha256"] = sb.sha256_file(detailed_glb)
    for pid, prec in list(bdoc["points"].items()):
        if prec.get("provenance") == "manual":
            bdoc["points"][pid] = sb.bind_point_record(
                point_id=pid,
                position_m=prec["position_m"],
                vertices=v_det,
                triangles=t_det,
                provenance="manual",
                snap_to_surface=True,
            )
    rigged_glb = tmp_path / "hero_rigged.glb"
    rec_fmr = fmr.compile_face_muscle_rig(
        detailed_glb,
        out_glb_path=rigged_glb,
        binding_doc=bdoc,
        face_tier="tier2_anatomical_32",
        split_head_mesh=True,
    )
    assert rec_fmr["split_head_mesh"] is True

    doc_r, bin_r = gc.read_glb_raw(rigged_glb)
    head_meshes = [m for m in doc_r["meshes"] if m.get("name") == "hero_head_mesh"]
    assert len(head_meshes) == 1
    assert len(head_meshes[0]["primitives"][0].get("targets") or []) == 32
    assert len(doc_r["bufferViews"]) == len(gc.collect_live_buffer_views(doc_r))

    f_cert = cp._check_face_rig(doc_r, bin_r)
    assert f_cert["ok"] is True
    assert f_cert["clause_f4_seam_lock"]["max_seam_world_gap_m"] <= 1e-6


def test_t133_double_wall_high_to_low_bake_and_dual_glb_pack(tmp_path: Path):
    """4mm hollow double-wall high-poly mesh bakes onto low-poly without inner-wall normal flips and packs cleanly."""
    # Construct high-poly 4mm double-walled fluted sphere (outer r=0.450 + fluted ridges, inner r=0.442 inverted)
    v_unit, f_unit = _subdivide_octahedron(levels=4)
    theta = np.arctan2(v_unit[:, 2], v_unit[:, 0])
    phi = np.arccos(np.clip(v_unit[:, 1], -1.0, 1.0))
    fluting = 0.010 * np.cos(6.0 * theta) * (np.sin(phi) ** 2) * np.cos(4.0 * phi)
    r_outer = 0.450 + fluting
    v_outer = v_unit * r_outer[:, None] + np.array([[0.0, 0.450, 0.0]])
    v_inner = v_unit * (r_outer[:, None] - 0.004) + np.array([[0.0, 0.450, 0.0]])
    f_inner = f_unit[:, [0, 2, 1]] + len(v_outer)

    v_hi = np.vstack([v_outer, v_inner]).astype(np.float32)
    uv_hi = np.column_stack(
        [
            0.5 + np.arctan2(v_hi[:, 2], v_hi[:, 0]) / (2.0 * math.pi),
            np.clip((0.90 - v_hi[:, 1]) / 0.90, 0.0, 1.0),
        ]
    ).astype(np.float32)
    f_hi = np.vstack([f_unit, f_inner]).astype(np.uint32)

    # Give high-poly source spatially varying albedo + ORM textures to exercise --transfer-pbr
    yy_h, xx_h = np.mgrid[0:64, 0:64].astype(np.float32) / 63.0
    hi_alb_u8 = np.round(np.clip(np.stack([0.45 + 0.25 * xx_h, 0.42 + 0.20 * yy_h, 0.38 + 0.15 * xx_h], axis=-1), 0.0, 1.0) * 255.0).astype(np.uint8)
    hi_orm_u8 = np.round(np.clip(np.stack([np.ones_like(xx_h), 0.35 + 0.45 * np.sin(math.pi * xx_h) * np.cos(math.pi * yy_h), np.zeros_like(xx_h)], axis=-1), 0.0, 1.0) * 255.0).astype(np.uint8)
    b_alb, b_orm = io.BytesIO(), io.BytesIO()
    Image.fromarray(hi_alb_u8, mode="RGB").save(b_alb, format="PNG")
    Image.fromarray(hi_orm_u8, mode="RGB").save(b_orm, format="PNG")

    doc_hi: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "hi_double_wall", "mesh": 0}],
        "materials": [
            {
                "name": "hi_mat",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 1},
                    "metallicFactor": 0.0,
                    "roughnessFactor": 1.0,
                },
            }
        ],
        "textures": [{"source": 0}, {"source": 1}],
        "images": [
            {"bufferView": 0, "mimeType": "image/png", "name": "hi_alb"},
            {"bufferView": 1, "mimeType": "image/png", "name": "hi_orm"},
        ],
        "meshes": [{"name": "hi_double_wall", "primitives": []}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_hi = bytearray()
    for p_raw in (b_alb.getvalue(), b_orm.getvalue()):
        pad_h = (4 - (len(bin_hi) % 4)) % 4
        if pad_h:
            bin_hi.extend(b"\x00" * pad_h)
        off_h = len(bin_hi)
        bin_hi.extend(p_raw)
        doc_hi["bufferViews"].append({"buffer": 0, "byteOffset": off_h, "byteLength": len(p_raw)})
    pa_h = mkt.append_accessor_array(doc_hi, bin_hi, v_hi, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
    ua_h = mkt.append_accessor_array(doc_hi, bin_hi, uv_hi, "VEC2", mkt.COMP_FLOAT, target=34962)
    ia_h = mkt.append_accessor_array(doc_hi, bin_hi, f_hi.reshape(-1), "SCALAR", mkt.COMP_UINT, target=34963)
    doc_hi["meshes"][0]["primitives"].append(
        {"attributes": {"POSITION": pa_h, "TEXCOORD_0": ua_h}, "indices": ia_h, "material": 0, "mode": 4}
    )
    hi_glb = tmp_path / "double_wall_high.glb"
    gc.write_glb_raw(hi_glb, doc_hi, bin_hi)

    low_glb = _build_uv_sphere_glb(tmp_path / "sphere_low.glb", radius=0.450, center_y=0.450, n_rings=14, n_segs=20)
    # Plant a stale EXT_texture_webp texture + custom _CLOTH_PIN/_WIND_WEIGHT on low_glb to test pruning & survival
    doc_l, bin_l = gc.read_glb_raw(low_glb)
    webp_buf = io.BytesIO()
    Image.fromarray(np.full((16, 16, 3), 120, dtype=np.uint8), mode="RGB").save(webp_buf, format="WEBP")
    w_raw = webp_buf.getvalue()
    pad = (4 - (len(bin_l) % 4)) % 4
    if pad:
        bin_l.extend(b"\x00" * pad)
    w_off = len(bin_l)
    bin_l.extend(w_raw)
    doc_l["bufferViews"].append({"buffer": 0, "byteOffset": w_off, "byteLength": len(w_raw)})
    doc_l["images"] = [{"bufferView": len(doc_l["bufferViews"]) - 1, "mimeType": "image/webp", "name": "stale_webp"}]
    doc_l["textures"] = [{"extensions": {"EXT_texture_webp": {"source": 0}}, "name": "stale_webp_tex"}]
    doc_l["extensionsUsed"] = ["EXT_texture_webp"]
    doc_l["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    n_lv = int(doc_l["accessors"][int(doc_l["meshes"][0]["primitives"][0]["attributes"]["POSITION"])]["count"])
    doc_l["meshes"][0]["primitives"][0]["attributes"]["_CLOTH_PIN"] = mkt.append_accessor_array(
        doc_l, bin_l, np.ones(n_lv, dtype=np.float32), "SCALAR", mkt.COMP_FLOAT, target=34962
    )
    doc_l["meshes"][0]["primitives"][0]["attributes"]["_WIND_WEIGHT"] = mkt.append_accessor_array(
        doc_l, bin_l, np.zeros(n_lv, dtype=np.float32), "SCALAR", mkt.COMP_FLOAT, target=34962
    )
    gc.write_glb_raw(low_glb, doc_l, bin_l)

    baked_glb = tmp_path / "sphere_baked.glb"
    maps_dir = tmp_path / "maps"
    rec_bake = bhw.bake_high_to_low(
        hi_glb,
        low_glb,
        baked_glb,
        maps_dir=maps_dir,
        resolution=128,
        ssaa=2,
        backend="open3d",
        ao_rays=8,
        thickness_rays=8,
        transfer_pbr=True,
        unwrap_xatlas=False,
    )
    assert rec_bake["backend_used"] == "open3d_embree"
    assert rec_bake["materials"][0]["closed_manifold"] is True
    assert rec_bake["materials"][0]["normal_tilt_p50_deg"] < 25.0
    assert rec_bake["materials"][0]["normal_tilt_p95_deg"] > 1.5

    # Inspect baked OpenGL +Y normal map: zero inner-wall inversion (blue channel >= 127 under 1-LSB TPDF dither)
    nrm_png = np.asarray(Image.open(maps_dir / "test_sphere_mat_normal.png").convert("RGB"), dtype=np.uint8)
    assert int(nrm_png[:, :, 2].min()) >= 127

    # Pack master (+ ktx2 when Khronos ktx binary is installed)
    master_glb = tmp_path / "sphere_master.glb"
    ktx_candidates = [
        os.environ.get("FACET_KTX_BIN"),
        r"E:\AI\envs\ktx-software\bin\ktx.exe",
        r"C:\Program Files\KTX-Software\bin\ktx.exe",
    ]
    has_ktx = any(c and Path(c).is_file() for c in ktx_candidates)
    ktx2_glb = (tmp_path / "sphere_ktx2.glb") if has_ktx else None

    pack_rec = dgp.pack_dual_deliverable_glbs(baked_glb, master_glb, ktx2_glb)
    doc_ms, bin_ms = gc.read_glb_raw(master_glb)
    assert "EXT_texture_webp" not in (doc_ms.get("extensionsUsed") or [])
    assert all(im.get("mimeType") == "image/png" for im in (doc_ms.get("images") or []))
    assert len(doc_ms["bufferViews"]) == len(gc.collect_live_buffer_views(doc_ms))

    cert_m = cp.run_preflight(
        master_glb,
        "environment_prop",
        require_pbr=True,
        require_tangents=True,
        forbid_orphaned_bufferviews=True,
        skip_mesh_integrity=True,
    )
    assert cert_m["modifiers"]["slice1_structural_gates"]["orphaned_buffer_views"] == 0

    if ktx2_glb is not None:
        assert pack_rec["min_transcode_psnr_db"] >= 32.0
        assert pack_rec["preserved_custom_attributes"] == ["_CLOTH_PIN", "_WIND_WEIGHT"]
        doc_kx, bin_kx = gc.read_glb_raw(ktx2_glb)
        assert "KHR_texture_basisu" in (doc_kx.get("extensionsUsed") or [])
        assert "KHR_texture_basisu" in (doc_kx.get("extensionsRequired") or [])
        assert "EXT_texture_webp" not in (doc_kx.get("extensionsUsed") or [])
        assert all("EXT_texture_webp" not in (tx.get("extensions") or {}) for tx in (doc_kx.get("textures") or []))
        s4_kx = cp._check_slice1_2027_structural_gates(
            doc_kx, bin_kx, require_tangents=True, forbid_orphaned_bufferviews=True
        )
        assert s4_kx["orphaned_buffer_views"] == 0
        assert s4_kx["ktx2_basisu_textures"] == len(doc_kx["textures"])
