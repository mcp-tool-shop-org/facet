"""T128 - Stage 1 semantic_binding_v1, sparse/implicit-zero glTF accessors, and LiteRT 478 conformance."""

from __future__ import annotations

import ast
import json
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

import charter_preflight as cp  # noqa: E402
import face_landmarks_478 as fl478  # noqa: E402
import hand_face_rig as hfr  # noqa: E402
import hero_face_detail as hfd  # noqa: E402
import pipeline_stack_audit as psa  # noqa: E402
import rigid_armor_weights as raw  # noqa: E402
import semantic_binding as sb  # noqa: E402

TASK_BUNDLE = Path(
    os.environ.get(
        fl478.TASK_ENV_VAR,
        "E:/AI-Models/ICT-FaceKit/face_landmarker.task",
    )
)
_HAS_TASK = TASK_BUNDLE.is_file()
try:
    import ai_edge_litert.interpreter  # noqa: F401

    _HAS_LITERT = True
except ImportError:
    _HAS_LITERT = False

try:
    import mediapipe as _mp  # noqa: F401

    _HAS_MEDIAPIPE_SDK = True
except ImportError:
    _HAS_MEDIAPIPE_SDK = False


def _build_hero_cube_head_glb(out_path: Path, *, split_first: bool = False) -> Path:
    """Build a synthetic 30-phalange + head skinned GLB with UVs and indices for order-independence tests."""
    nodes = [{"name": "hips", "translation": [0.0, 0.90, 0.0], "children": [1]}]
    nodes.append({"name": "head", "translation": [0.0, 0.55, 0.0], "children": []})
    joint_indices = [0, 1]
    for pname in hfr.PHALANGE_NAMES_STD:
        j_idx = len(nodes)
        nodes.append({"name": pname, "translation": [0.01, 0.0, 0.0]})
        nodes[0]["children"].append(j_idx)
        joint_indices.append(j_idx)

    verts: list[list[float]] = []
    uvs: list[list[float]] = []
    normals: list[list[float]] = []
    joints: list[list[int]] = []
    weights: list[list[float]] = []
    tris: list[list[int]] = []

    # Phalange anchor triangles on body
    for slot_idx in range(len(joint_indices)):
        base = len(verts)
        x0 = -0.25 + 0.015 * (slot_idx % 16)
        y0 = 0.85 + 0.03 * (slot_idx // 16)
        verts.extend([[x0, y0, 0.0], [x0 + 0.008, y0, 0.0], [x0, y0 + 0.008, 0.0]])
        uvs.extend([[0.1, 0.1], [0.12, 0.1], [0.1, 0.12]])
        normals.extend([[0.0, 0.0, 1.0]] * 3)
        joints.extend([[slot_idx, 0, 0, 0]] * 3)
        weights.extend([[1.0, 0.0, 0.0, 0.0]] * 3)
        tris.append([base, base + 1, base + 2])

    # Dense 10x10 front + back head surface grid weighted to head (slot 1)
    nx, ny = 10, 10
    for side_z, nz_sign in ((0.11, 1.0), (-0.11, -1.0)):
        grid_base = len(verts)
        for iy in range(ny):
            fy = iy / float(ny - 1)
            y = 1.35 + 0.24 * fy
            for ix in range(nx):
                fx = ix / float(nx - 1)
                x = -0.10 + 0.20 * fx
                verts.append([x, y, side_z])
                uvs.append([0.25 + 0.5 * fx, 0.25 + 0.5 * fy])
                normals.append([0.0, 0.0, nz_sign])
                joints.append([1, 0, 0, 0])
                weights.append([1.0, 0.0, 0.0, 0.0])
        for iy in range(ny - 1):
            for ix in range(nx - 1):
                a = grid_base + iy * nx + ix
                b = a + 1
                c = a + nx
                d = c + 1
                if nz_sign > 0:
                    tris.extend([[a, b, d], [a, d, c]])
                else:
                    tris.extend([[a, d, b], [a, c, d]])

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, len(nodes)]}],
        "nodes": nodes + [{"name": "hero_mesh", "mesh": 0, "skin": 0}],
        "meshes": [{"name": "hero_mesh", "primitives": []}],
        "materials": [
            {
                "name": "hero_mat",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.82, 0.67, 0.56, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.65,
                },
            }
        ],
        "skins": [{"joints": joint_indices}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_b = bytearray()
    p_acc = hfr._append_accessor(doc, bin_b, np.asarray(verts, dtype=np.float32), "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
    n_acc = hfr._append_accessor(doc, bin_b, np.asarray(normals, dtype=np.float32), "VEC3", hfr.COMP_FLOAT, target=34962)
    u_acc = hfr._append_accessor(doc, bin_b, np.asarray(uvs, dtype=np.float32), "VEC2", hfr.COMP_FLOAT, target=34962)
    j_acc = hfr._append_accessor(doc, bin_b, np.asarray(joints, dtype=np.uint16), "VEC4", hfr.COMP_USHORT, target=34962)
    w_acc = hfr._append_accessor(doc, bin_b, np.asarray(weights, dtype=np.float32), "VEC4", hfr.COMP_FLOAT, target=34962)
    i_acc = hfr._append_accessor(doc, bin_b, np.asarray(tris, dtype=np.uint32).reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963)
    doc["meshes"][0]["primitives"].append(
        {
            "attributes": {
                "POSITION": p_acc,
                "NORMAL": n_acc,
                "TEXCOORD_0": u_acc,
                "JOINTS_0": j_acc,
                "WEIGHTS_0": w_acc,
            },
            "indices": i_acc,
            "material": 0,
            "mode": 4,
        }
    )
    if split_first:
        # Simulate pre-split two-primitive mesh (body_prim + face_prim) before hand_face_rig runs
        prim0 = doc["meshes"][0]["primitives"][0]
        body_tris = tris[: len(joint_indices)]
        head_tris = tris[len(joint_indices) :]
        i0 = hfr._append_accessor(doc, bin_b, np.asarray(body_tris, dtype=np.uint32).reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963)
        i1 = hfr._append_accessor(doc, bin_b, np.asarray(head_tris, dtype=np.uint32).reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963)
        prim1 = dict(prim0, indices=i1)
        prim0["indices"] = i0
        doc["meshes"][0]["primitives"].append(prim1)

    hfr.write_glb(out_path, doc, bin_b)
    return out_path


def test_t128_stage1_hygiene_ascii_no_bare_andon_and_pipeline_stack() -> None:
    word_re = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)
    forbidden_mods = {"bpy", "trimesh", "nvdiffrast"}
    for rel in (
        "tools/semantic_binding.py",
        "tools/face_landmarks_478.py",
        "tools/hand_face_rig.py",
        "tools/hero_face_detail.py",
        "tools/rigid_armor_weights.py",
        "tools/charter_preflight.py",
    ):
        p = REPO / rel
        txt = p.read_bytes().decode("ascii")
        py_compile.compile(str(p), doraise=True)
        m = word_re.search(txt)
        assert m is None, f"Banned word {m.group(0)!r} in {rel}"
        tree = ast.parse(txt, filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                assert "ANDON" not in msg_src, f"Bare assert ANDON in {rel}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_mods
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in forbidden_mods

    manifest = json.loads((REPO / "PIPELINE_STACK.json").read_text(encoding="ascii"))
    summary = psa.validate_manifest(manifest, as_of=psa.date(2026, 12, 25), check_env=True)
    assert summary["ok"] is True
    assert summary["local_checkpoints"] >= 1
    assert summary["warnings"] == []


def test_t128_gltf_sparse_and_implicit_zero_accessors_across_all_four_readers() -> None:
    doc: dict[str, object] = {"accessors": [], "bufferViews": []}
    bin_b = bytearray()

    # 1. Implicit-zero VEC3 accessor (omitted bufferView)
    doc["accessors"].append(
        {
            "componentType": hfr.COMP_FLOAT,
            "count": 8,
            "type": "VEC3",
            "min": [0.0, 0.0, 0.0],
            "max": [0.0, 0.0, 0.0],
        }
    )
    for reader in (
        lambda d, b, i: hfr.read_accessor(d, b, i),
        lambda d, b, i: hfd.read_accessor(d, b, i),
        lambda d, b, i: raw._read_accessor(d, bytes(b), i)[0],
        lambda d, b, i: cp.read_accessor(d, bytes(b), i),
    ):
        z_arr = reader(doc, bin_b, 0)
        assert z_arr.shape == (8, 3)
        assert float(np.max(np.abs(z_arr))) == 0.0

    # 2. Sparse VEC3 accessor built via _append_sparse_or_dense_vec3_accessor
    dense = np.zeros((100, 3), dtype=np.float32)
    dense[7] = [0.012, -0.005, 0.008]
    dense[42] = [-0.004, 0.019, 0.001]
    sp_idx = hfr._append_sparse_or_dense_vec3_accessor(doc, bin_b, dense)
    assert "sparse" in doc["accessors"][sp_idx]
    assert doc["accessors"][sp_idx]["sparse"]["count"] == 2

    for reader in (
        lambda d, b, i: hfr.read_accessor(d, b, i),
        lambda d, b, i: hfd.read_accessor(d, b, i),
        lambda d, b, i: raw._read_accessor(d, bytes(b), i)[0],
        lambda d, b, i: cp.read_accessor(d, bytes(b), i),
    ):
        got = reader(doc, bin_b, sp_idx)
        np.testing.assert_allclose(got, dense, atol=1e-7)

    # 3. Illegal glTF 2.0 sparse.count == 0 MUST refuse via SystemExit
    bad_idx = len(doc["accessors"])
    doc["accessors"].append(
        {
            "componentType": hfr.COMP_FLOAT,
            "count": 10,
            "type": "VEC3",
            "sparse": {"count": 0, "indices": {}, "values": {}},
        }
    )
    for reader in (
        lambda d, b, i: hfr.read_accessor(d, b, i),
        lambda d, b, i: hfd.read_accessor(d, b, i),
        lambda d, b, i: raw._read_accessor(d, bytes(b), i)[0],
        lambda d, b, i: cp.read_accessor(d, bytes(b), i),
    ):
        with pytest.raises(SystemExit):
            reader(doc, bin_b, bad_idx)


def test_t128_hand_face_rig_and_multi_primitive_order_independence(tmp_path: Path) -> None:
    # Order A: split primitives first, then apply_face_rig --sparse-morphs
    in_split = _build_hero_cube_head_glb(tmp_path / "pre_split.glb", split_first=True)
    out_split = tmp_path / "pre_split_rigged.glb"
    r_a = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "hand_face_rig.py"),
            "--glb",
            str(in_split),
            "--out",
            str(out_split),
            "--apply-face-rig",
            "--sparse-morphs",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    assert r_a.returncode == 0, r_a.stderr + r_a.stdout
    doc_a, bin_a, _ = hfr.read_glb(out_split)
    checked = hfr.validate_face_rig(doc_a, bin_a)
    assert checked["morph_target_count"] == 6

    # Order B: apply_face_rig first on monolithic mesh, then split via hero_face_detail
    in_mono = _build_hero_cube_head_glb(tmp_path / "mono.glb", split_first=False)
    mid_mono = tmp_path / "mono_rigged.glb"
    out_hfd = tmp_path / "mono_rigged_detail.glb"
    r_b1 = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "hand_face_rig.py"),
            "--glb",
            str(in_mono),
            "--out",
            str(mid_mono),
            "--apply-face-rig",
            "--sparse-morphs",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    assert r_b1.returncode == 0, r_b1.stderr + r_b1.stdout
    r_b2 = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "hero_face_detail.py"),
            "--glb",
            str(mid_mono),
            "--out",
            str(out_hfd),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    assert r_b2.returncode == 0, r_b2.stderr + r_b2.stdout
    r_b3 = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "hand_face_rig.py"),
            "--glb",
            str(out_hfd),
            "--check-only",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    assert r_b3.returncode == 0, r_b3.stderr + r_b3.stdout
    doc_b, bin_b2, _ = hfr.read_glb(out_hfd)
    checked_b = hfr.validate_face_rig(doc_b, bin_b2)
    assert checked_b["morph_target_count"] == checked["morph_target_count"] == 6

    # Output equivalence across hero_face_detail <-> hand_face_rig orderings:
    # identical joint list, identical morph target names, and identical deformed 3D triangle geometry
    joints_a = [doc_a["nodes"][j].get("name") for j in doc_a["skins"][0]["joints"]]
    joints_b = [doc_b["nodes"][j].get("name") for j in doc_b["skins"][0]["joints"]]
    assert joints_a == joints_b
    names_a = doc_a["meshes"][0]["extras"]["targetNames"]
    names_b = doc_b["meshes"][0]["extras"]["targetNames"]
    assert names_a == names_b == list(hfr.MORPH_TARGET_NAMES)

    def _deformed_tri_centroids(d: dict, b: bytes, target_idx: int) -> np.ndarray:
        cents = []
        for pr in d["meshes"][0]["primitives"]:
            pos = hfr.read_accessor(d, b, pr["attributes"]["POSITION"]).astype(np.float64)
            if "targets" in pr and target_idx < len(pr["targets"]):
                pos = pos + hfr.read_accessor(d, b, pr["targets"][target_idx]["POSITION"]).astype(np.float64)
            tri_idx = hfr.read_accessor(d, b, pr["indices"]).reshape(-1, 3).astype(np.int64)
            c = (pos[tri_idx[:, 0]] + pos[tri_idx[:, 1]] + pos[tri_idx[:, 2]]) / 3.0
            cents.append(c)
        all_c = np.vstack(cents)
        order = np.lexsort((np.round(all_c[:, 2], 6), np.round(all_c[:, 1], 6), np.round(all_c[:, 0], 6)))
        return all_c[order]

    base_c_a = _deformed_tri_centroids(doc_a, bin_a, 999)
    base_c_b = _deformed_tri_centroids(doc_b, bin_b2, 999)
    np.testing.assert_allclose(base_c_a, base_c_b, atol=1e-6)
    for ti in range(len(names_a)):
        def_c_a = _deformed_tri_centroids(doc_a, bin_a, ti)
        def_c_b = _deformed_tri_centroids(doc_b, bin_b2, ti)
        assert float(np.max(np.abs(def_c_a - base_c_a))) > 1e-4
        np.testing.assert_allclose(def_c_a, def_c_b, atol=1e-6)


def test_t128_wheel_py_modules_and_apache_notice() -> None:
    import tomllib

    pyproj = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    py_mods = set(pyproj["tool"]["setuptools"]["py-modules"])
    expected_new = {
        "semantic_binding",
        "face_landmarks_478",
        "face_muscle_rig",
        "semantic_asset_adapters",
        "face_mocap_bake",
    }
    assert expected_new <= py_mods
    for mod in expected_new:
        assert (TOOLS / f"{mod}.py").is_file()

    lic_files = set(pyproj["project"].get("license-files", []))
    assert {"LICENSE", "NOTICE"} <= lic_files
    notice_p = REPO / "NOTICE"
    assert notice_p.is_file()
    notice_txt = notice_p.read_bytes().decode("ascii")
    assert "Apache License, Version 2.0" in notice_txt
    assert "mediapipe" in notice_txt.lower()
    assert "ai-edge-litert" in notice_txt.lower()


def test_t128_canonical_obj_uv_bijection_zero_identity_order_and_refusal() -> None:
    # Construct a permuted OBJ where 0 of N vertices satisfy vi == ti (derangement shift by 1)
    verts = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.5, 1.0, 0.0], [0.5, 0.5, 0.4]]
    true_uvs = [[0.10, 0.20], [0.90, 0.20], [0.50, 0.85], [0.50, 0.50]]
    # Store vt in cyclic shift: vt[0]=true_uvs[1], vt[1]=true_uvs[2], vt[2]=true_uvs[3], vt[3]=true_uvs[0]
    vt_lines = [true_uvs[(i + 1) % 4] for i in range(4)]
    # So vertex i (1-based i+1) maps to vt index ((i - 1) % 4) + 1 -> 0 identity matches!
    v_to_vt_1based = {i + 1: ((i - 1) % 4) + 1 for i in range(4)}
    lines = [f"v {x} {y} {z}" for x, y, z in verts]
    lines.extend(f"vt {u} {v}" for u, v in vt_lines)
    for a, b, c in ((1, 2, 3), (1, 2, 4), (2, 3, 4)):
        lines.append(f"f {a}/{v_to_vt_1based[a]} {b}/{v_to_vt_1based[b]} {c}/{v_to_vt_1based[c]}")

    parsed = fl478.parse_canonical_obj_uv_bijection("\n".join(lines))
    assert parsed["identity_index_matches"] == 0
    np.testing.assert_allclose(parsed["uvs_aligned"], np.asarray(true_uvs), atol=1e-9)

    # Negative control: conflicting UV seam split on vertex 1 must halt with SystemExit(4)
    bad_lines = list(lines) + ["f 1/1 2/1 3/2"]
    with pytest.raises(SystemExit) as exc:
        fl478.parse_canonical_obj_uv_bijection("\n".join(bad_lines))
    assert exc.value.code == 4


def test_t128_semantic_binding_schema_manual_import_retopo_weights_and_uv_keepout(tmp_path: Path) -> None:
    glb_p = _build_hero_cube_head_glb(tmp_path / "bind_target.glb")
    sites = {
        "snap_to_surface": True,
        "points": {
            "lip_l": [-0.04, 1.43, 0.11],
            "lip_mid": [0.00, 1.43, 0.11],
            "lip_r": [0.04, 1.43, 0.11],
            "missing_antenna": {"presence_state": "not_applicable", "provenance": "manual"},
        },
        "curves": {
            "lip_seal": {
                "point_ids": ["lip_l", "lip_mid", "lip_r"],
                "closed": False,
                "role": "uv_seam_keepout",
            }
        },
        "frames": {
            "grip_primary": {
                "origin_m": [0.0, 1.10, 0.05],
                "quaternion_xyzw": [0.0, 0.0, 0.0, 1.0],
                "role": "grasp_socket",
            }
        },
        "axes": {
            "visor_hinge": {
                "origin_m": [0.0, 1.52, 0.04],
                "direction": [1.0, 0.0, 0.0],
                "axis_type": "revolute",
                "min_limit": 0.0,
                "max_limit": 1.05,
            }
        },
        "controls": {
            "visor_open": {
                "kind": "revolute_rad",
                "target_ref": "visor_hinge",
                "min_value": 0.0,
                "max_value": 1.05,
            }
        },
    }
    bdoc = sb.import_manual_sites(
        glb_path=glb_p,
        sites_payload=sites,
        subject_id="test_hero",
        subject_family="humanoid",
        archetype="hero_face_hands",
        default_provenance="manual",
    )
    # Manual sites preserve 'manual' provenance rather than claiming detector measurement
    assert bdoc["points"]["lip_mid"]["provenance"] == "manual"
    assert bdoc["points"]["missing_antenna"]["presence_state"] == "not_applicable"

    doc, bin_b, _ = hfr.read_glb(glb_p)
    prim = doc["meshes"][0]["primitives"][0]
    verts = hfr.read_accessor(doc, bin_b, prim["attributes"]["POSITION"]).astype(np.float64)
    uvs = hfr.read_accessor(doc, bin_b, prim["attributes"]["TEXCOORD_0"]).astype(np.float64)
    tris = hfr.read_accessor(doc, bin_b, prim["indices"]).reshape(-1, 3).astype(np.int64)

    # Deforming vertices by +0.05m translates bound point identically via barycentric evaluation
    shifted = verts + np.array([0.0, 0.05, -0.02])
    orig_pt = sb.evaluate_bound_point(bdoc["points"]["lip_mid"], verts, tris)
    new_pt = sb.evaluate_bound_point(bdoc["points"]["lip_mid"], shifted, tris)
    np.testing.assert_allclose(new_pt - orig_pt, np.array([0.0, 0.05, -0.02]), atol=1e-6)

    tri_w = sb.compute_semantic_triangle_weights(bdoc, verts, tris, curve_band_m=0.04, curve_boost=4.0)
    assert float(np.max(tri_w)) > 2.5
    assert float(np.min(tri_w)) == 1.0

    uv_audit = sb.audit_uv_seam_keepout(verts, tris, uvs, bdoc, keepout_radius_m=0.004)
    assert uv_audit["total_keepout_hits"] == 0

    cams = sb.plan_semantic_inspection_cameras(bdoc)
    assert len(cams) == 4

    # Negative control: tampered provenance refuses under SystemExit(4)
    bad = json.loads(json.dumps(bdoc))
    bad["points"]["lip_mid"]["provenance"] = "guessed"
    with pytest.raises(SystemExit) as exc:
        sb.validate_semantic_binding(bad)
    assert exc.value.code == 4


@pytest.mark.skipif(not (_HAS_TASK and _HAS_LITERT), reason="Requires face_landmarker.task and ai-edge-litert")
def test_t128_litert_478_bundle_integrity_no_face_and_sdk_conformance(tmp_path: Path) -> None:
    # Tampered SHA-256 refuses with SystemExit(4)
    with pytest.raises(SystemExit) as exc:
        fl478.LiteRTFaceLandmarkerV2(
            task_path=TASK_BUNDLE,
            expected_sha256="0" * 64,
        )
    assert exc.value.code == 4

    lm = fl478.LiteRTFaceLandmarkerV2(task_path=TASK_BUNDLE)
    assert len(lm.canonical["vertices_m"]) == 468
    assert len(lm.canonical["triangles"]) == 898
    assert int(np.sum(lm.canonical["procrustes_weights"] > 0)) == 33

    # Blank uniform image returns 0 faces cleanly
    blank = np.full((320, 320, 3), 120, dtype=np.uint8)
    no_res = lm.detect_image(blank)
    assert no_res["face_count"] == 0

    # Render Drell character head if present locally, or test against MediaPipe SDK if installed
    drell_glb = Path("E:/AI/facet/_drell_apose_proxy.glb")
    if drell_glb.is_file():
        reg = fl478.register_character_face_478(
            drell_glb,
            subject_id="drell_proxy",
            task_path=TASK_BUNDLE,
            overlay_png=tmp_path / "drell_overlay.png",
        )
        assert (tmp_path / "drell_overlay.png").is_file()
        assert len(reg["binding"]["points"]) == 480
        assert "per_view_hit_counts" in reg
        assert "median_multiview_spread_mm" in reg
        prov_set = {
            p["provenance"]
            for k, p in reg["binding"]["points"].items()
            if k.startswith("mp478_")
        }
        assert prov_set <= {"detected", "derived"}

    if _HAS_MEDIAPIPE_SDK:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision

        env_portrait = os.environ.get("FACET_PORTRAIT_FIXTURE", "").strip()
        src_img = Path(env_portrait) if env_portrait and Path(env_portrait).is_file() else None
        opts = mp_vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(TASK_BUNDLE)),
            output_face_blendshapes=True,
            num_faces=1,
        )
        with mp_vision.FaceLandmarker.create_from_options(opts) as sdk_lm:
            if drell_glb.is_file():
                # Closed-visor helmet negative control: both SDK and LiteRT agree 0 exposed faces
                d_doc, d_bin = cp.read_glb(drell_glb)
                d_prim = d_doc["meshes"][0]["primitives"][0]
                d_v = cp.read_accessor(d_doc, d_bin, d_prim["attributes"]["POSITION"]).astype(np.float64)
                d_t = cp.read_accessor(d_doc, d_bin, d_prim["indices"]).reshape(-1, 3).astype(np.int64)
                ymn, ymx = float(d_v[:, 1].min()), float(d_v[:, 1].max())
                hp = d_v[d_v[:, 1] >= (ymx - 0.16 * (ymx - ymn))]
                cm = 0.5 * (hp.min(axis=0) + hp.max(axis=0))
                sp = float(max(hp[:, 0].max() - hp[:, 0].min(), hp[:, 1].max() - hp[:, 1].min()) * 1.45)
                rv = fl478.render_orthographic_head_view(d_v, d_t, center_m=cm, span_m=sp, yaw_deg=0.0, z_sign=1.0, resolution=512)
                d_rgb = np.asarray(rv["image_rgb"], dtype=np.uint8).copy()
                sdk_drell = sdk_lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=d_rgb))
                our_drell = lm.detect_image(d_rgb)
                assert len(sdk_drell.face_landmarks) == our_drell["face_count"] == 0

            if src_img is not None:
                base_pil = Image.open(src_img).convert("RGB")
                variants = {
                    "frontal": base_pil,
                    "mirrored": base_pil.transpose(Image.Transpose.FLIP_LEFT_RIGHT),
                    "nonsquare": base_pil.resize((800, 560), Image.Resampling.BILINEAR),
                    "rotated14": base_pil.rotate(14.0, resample=Image.Resampling.BILINEAR),
                }
                for vname, pil_im in variants.items():
                    rgb = np.asarray(pil_im, dtype=np.uint8).copy()
                    sdk_res = sdk_lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
                    our_res = lm.detect_image(rgb)
                    assert len(sdk_res.face_landmarks) == our_res["face_count"] == 1, vname
                    sdk_pts = np.array(
                        [[p.x, p.y] for p in sdk_res.face_landmarks[0]], dtype=np.float64
                    )
                    our_pts = our_res["faces"][0]["landmarks_norm"][:, :2]
                    mean_err = float(np.mean(np.linalg.norm(our_pts - sdk_pts, axis=1)))
                    assert mean_err < 0.003, f"{vname} mean normalized XY drift {mean_err:.5f} >= 0.003"

                    # 1. Exact 52-channel HUND submodel parity (< 1e-6) given identical 146 XY points (proving aspect unskew & indices)
                    assert len(sdk_res.face_blendshapes) == 1, vname
                    sdk_bs = {c.category_name: float(c.score) for c in sdk_res.face_blendshapes[0]}
                    h_im, w_im = rgb.shape[:2]
                    sub_idx = np.asarray(fl478.K_LANDMARKS_SUBSET_146, dtype=np.int64)
                    bs_in_exact = (sdk_pts[sub_idx] * np.array([[w_im, h_im]])).astype(np.float32)[None, :, :]
                    lm._bs.set_tensor(lm._bs_in, bs_in_exact)
                    lm._bs.invoke()
                    raw52_exact = lm._bs.get_tensor(lm._bs_out).reshape(52)
                    submodel_max_diff = max(
                        abs(float(raw52_exact[i]) - sdk_bs[n])
                        for i, n in enumerate(fl478.BLENDSHAPE_CATEGORY_NAMES_52)
                    )
                    assert submodel_max_diff < 1e-6, f"{vname} HUND submodel drift {submodel_max_diff:.8f}"

                    # 2. End-to-end BlazeFace -> 478 Landmarker -> 52-channel HUND blendshape parity
                    our_bs = our_res["faces"][0]["blendshapes"]
                    assert set(sdk_bs) == set(our_bs) and len(our_bs) == 52
                    bs_diffs = [abs(our_bs[k] - sdk_bs[k]) for k in sdk_bs]
                    assert float(np.mean(bs_diffs)) < 0.015, f"{vname} mean blendshape diff {np.mean(bs_diffs):.5f}"
                    assert max(bs_diffs) < 0.16, f"{vname} max blendshape diff {max(bs_diffs):.5f}"

                    if vname == "frontal":
                        conf_png = tmp_path / "sdk_conformance_3panel.png"
                        conf_metrics = fl478.render_sdk_conformance_sheet(
                            rgb, sdk_pts, sdk_bs, our_res["faces"][0], conf_png
                        )
                        assert conf_png.is_file() and conf_png.stat().st_size > 10000
                        assert conf_metrics["compared_blendshapes"] == 51
                        assert conf_metrics["mean_blendshape_abs_diff"] < 0.015

                    # Verify tracking + tracking-loss reacquisition
                    lm.reset_tracking()
                    t1 = lm.detect_image(rgb, use_tracking=True)
                    assert t1["face_count"] == 1
                    t2 = lm.detect_image(rgb, use_tracking=True)
                    assert t2["face_count"] == 1 and t2["faces"][0]["roi_source"] == "tracked_roi"
                    t_lost = lm.detect_image(blank, use_tracking=True)
                    assert t_lost["face_count"] == 0
                    t_reacq = lm.detect_image(rgb, use_tracking=True)
                    assert t_reacq["face_count"] == 1
