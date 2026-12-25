"""T129 - Stage 2 and Stage 4 face_muscle_rig.py, Clauses F1-F5, Tier 2 FACS+correctives, and oral pocket."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import py_compile
import re
import subprocess
import sys

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import charter_preflight as cp  # noqa: E402
import face_muscle_rig as fmr  # noqa: E402
import hand_face_rig as hfr  # noqa: E402
import semantic_binding as sb  # noqa: E402


def _build_double_wall_hero_glb(
    out_path: Path,
    *,
    double_wall: bool = True,
) -> tuple[Path, dict[str, object]]:
    """Build a watertight 30-phalange hero GLB with a curved head shell (single or 6mm DC double-wall)."""
    nodes = [
        {"name": "hips", "translation": [0.0, 0.92, 0.0], "children": [1, 2, 3, 4, 5]},
        {"name": "spine", "translation": [0.0, 0.22, 0.0], "children": [6]},
        {"name": "thigh_l", "translation": [0.10, -0.05, 0.0], "children": [7]},
        {"name": "thigh_r", "translation": [-0.10, -0.05, 0.0], "children": [8]},
        {"name": "upper_arm_l", "translation": [0.18, 0.42, 0.0], "children": [9]},
        {"name": "upper_arm_r", "translation": [-0.18, 0.42, 0.0], "children": [10]},
        {"name": "neck", "translation": [0.0, 0.24, 0.0], "children": [11]},
        {"name": "shin_l", "translation": [0.0, -0.42, 0.0], "children": [12]},
        {"name": "shin_r", "translation": [0.0, -0.42, 0.0], "children": [13]},
        {"name": "forearm_l", "translation": [0.22, 0.0, 0.0], "children": [14]},
        {"name": "forearm_r", "translation": [-0.22, 0.0, 0.0], "children": [15]},
        {"name": "head", "translation": [0.0, 0.14, 0.0], "children": []},
        {"name": "foot_l", "translation": [0.0, -0.42, 0.04], "children": []},
        {"name": "foot_r", "translation": [0.0, -0.42, 0.04], "children": []},
        {"name": "hand_l", "translation": [0.20, 0.0, 0.0], "children": []},
        {"name": "hand_r", "translation": [-0.20, 0.0, 0.0], "children": []},
    ]
    joint_indices = list(range(len(nodes)))
    for pname in hfr.PHALANGE_NAMES_STD:
        parent_hand = 14 if pname.endswith("_l") else 15
        j_idx = len(nodes)
        nodes.append({"name": pname, "translation": [0.02 if pname.endswith("_l") else -0.02, 0.0, 0.0]})
        nodes[parent_hand]["children"].append(j_idx)
        joint_indices.append(j_idx)

    verts: list[list[float]] = []
    normals: list[list[float]] = []
    uvs: list[list[float]] = []
    joints: list[list[int]] = []
    weights: list[list[float]] = []
    tris: list[list[int]] = []

    # Small closed tetrahedron per body/phalange joint so every joint has positive weight & zero open edges
    for slot_i in range(len(joint_indices)):
        if slot_i == 11:  # head slot handled by dense curved head shell below
            continue
        bx = -0.35 + 0.016 * (slot_i % 24)
        by = 0.02 if slot_i in (12, 13) else (0.65 + 0.025 * (slot_i // 24))
        bz = 0.0
        b0 = len(verts)
        tet = [
            [bx, by, bz],
            [bx + 0.010, by, bz],
            [bx + 0.005, by + 0.010, bz],
            [bx + 0.005, by + 0.004, bz + 0.010],
        ]
        for pt in tet:
            verts.append(pt)
            normals.append([0.0, 0.0, 1.0])
            uvs.append([0.1, 0.1])
            joints.append([slot_i, 0, 0, 0])
            weights.append([1.0, 0.0, 0.0, 0.0])
        tris.extend(
            [
                [b0, b0 + 2, b0 + 1],
                [b0, b0 + 1, b0 + 3],
                [b0 + 1, b0 + 2, b0 + 3],
                [b0 + 2, b0, b0 + 3],
            ]
        )

    # Closed ellipsoid head + neck collar (y from 1.40 to 1.72, center at (0, 1.56, 0), rx=0.095, ry=0.13, rz=0.105)
    head_slot = 11
    neck_slot = 6

    def _add_ellipsoid_shell(scale_r: float, invert: bool) -> None:
        n_rings, n_segs = 22, 28
        base = len(verts)
        rx, ry, rz = 0.095 * scale_r, 0.130 * scale_r, 0.105 * scale_r
        cy = 1.56
        for ir in range(n_rings + 1):
            vf = ir / float(n_rings)
            # ir=0 top pole (+Y), ir=n_rings bottom neck pole (-Y)
            phi = math.pi * vf
            sp, cp_v = math.sin(phi), math.cos(phi)
            for iseg in range(n_segs):
                uf = iseg / float(n_segs)
                th = 2.0 * math.pi * uf
                nx = sp * math.cos(th)
                nz = sp * math.sin(th)
                ny = cp_v
                px = rx * nx
                py = cy + ry * ny
                pz = rz * nz
                nvec = [-nx, -ny, -nz] if invert else [nx, ny, nz]
                verts.append([px, py, pz])
                normals.append(nvec)
                uvs.append([0.15 + 0.70 * uf, 0.15 + 0.70 * vf])
                # Bottom 2 rings blend smoothly to neck_slot so body/head split seam exists!
                if vf >= 0.86:
                    joints.append([neck_slot, head_slot, 0, 0])
                    weights.append([0.75, 0.25, 0.0, 0.0])
                else:
                    joints.append([head_slot, 0, 0, 0])
                    weights.append([1.0, 0.0, 0.0, 0.0])

        for ir in range(n_rings):
            for iseg in range(n_segs):
                nxt = (iseg + 1) % n_segs
                a = base + ir * n_segs + iseg
                b = base + ir * n_segs + nxt
                c_i = base + (ir + 1) * n_segs + iseg
                d = base + (ir + 1) * n_segs + nxt
                if not invert:
                    tris.extend([[a, b, c_i], [b, d, c_i]])
                else:
                    tris.extend([[a, c_i, b], [b, c_i, d]])

    _add_ellipsoid_shell(1.0, invert=False)
    if double_wall:
        # 5.5 mm inner Dual-Contouring cavity shell (0.945 scale -> ~5.5 mm separation < 9 mm DC_WALL_RADIUS_M)
        _add_ellipsoid_shell(0.945, invert=True)

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, len(nodes)]}],
        "nodes": nodes + [{"name": "hero_body", "mesh": 0, "skin": 0}],
        "meshes": [{"name": "hero_body", "primitives": []}],
        "materials": [
            {
                "name": "skin_mat",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.83, 0.68, 0.58, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.62,
                },
            }
        ],
        "skins": [{"joints": joint_indices}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_b = bytearray()
    worlds, _ = fmr.compute_node_world_matrices(doc)
    ibms = np.stack(
        [np.linalg.inv(worlds[jn]).astype(np.float32).reshape(16, order="F") for jn in joint_indices],
        axis=0,
    )
    doc["skins"][0]["inverseBindMatrices"] = hfr._append_accessor(doc, bin_b, ibms, "MAT4", hfr.COMP_FLOAT)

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
    hfr.write_glb(out_path, doc, bin_b)

    # Author a clean anatomical 478-subset semantic_binding_v1 on the outer head shell (+Z front)
    v_arr = np.asarray(verts, dtype=np.float64)
    t_arr = np.asarray(tris, dtype=np.int64)
    bdoc = sb.new_semantic_binding(
        asset_sha256=sb.sha256_file(out_path),
        subject_id="synthetic_warden",
        subject_family="humanoid",
        archetype="hero_face_hands",
        adapter_id="canonical_ellipsoid_478",
        front_axis="+Z",
    )
    # Place key anatomical 478 points across eyes, brows, nose, mouth stomion, cheeks, and mandible
    key_coords: dict[int, list[float]] = {
        # Right eye (-X) & Left eye (+X)
        33: [-0.044, 1.585, 0.088],
        133: [-0.018, 1.585, 0.098],
        159: [-0.031, 1.594, 0.095],
        145: [-0.031, 1.577, 0.095],
        263: [0.044, 1.585, 0.088],
        362: [0.018, 1.585, 0.098],
        386: [0.031, 1.594, 0.095],
        374: [0.031, 1.577, 0.095],
        # Full eyelid upper/lower rims
        246: [-0.041, 1.589, 0.090], 161: [-0.037, 1.592, 0.093], 160: [-0.034, 1.594, 0.094],
        158: [-0.028, 1.594, 0.095], 157: [-0.024, 1.592, 0.096], 173: [-0.020, 1.589, 0.097],
        7: [-0.040, 1.581, 0.090], 163: [-0.036, 1.579, 0.093], 144: [-0.033, 1.577, 0.094],
        153: [-0.028, 1.577, 0.095], 154: [-0.024, 1.579, 0.096], 155: [-0.020, 1.581, 0.097],
        466: [0.041, 1.589, 0.090], 388: [0.037, 1.592, 0.093], 387: [0.034, 1.594, 0.094],
        385: [0.028, 1.594, 0.095], 384: [0.024, 1.592, 0.096], 398: [0.020, 1.589, 0.097],
        249: [0.040, 1.581, 0.090], 390: [0.036, 1.579, 0.093], 373: [0.033, 1.577, 0.094],
        380: [0.028, 1.577, 0.095], 381: [0.024, 1.579, 0.096], 382: [0.020, 1.581, 0.097],
        # Brows
        55: [-0.018, 1.610, 0.096], 107: [-0.026, 1.614, 0.094], 66: [-0.033, 1.615, 0.092],
        105: [-0.039, 1.614, 0.089], 63: [-0.045, 1.611, 0.086], 70: [-0.050, 1.607, 0.082],
        46: [-0.047, 1.605, 0.084], 53: [-0.040, 1.607, 0.088], 52: [-0.033, 1.608, 0.091], 65: [-0.025, 1.608, 0.094],
        285: [0.018, 1.610, 0.096], 336: [0.026, 1.614, 0.094], 296: [0.033, 1.615, 0.092],
        334: [0.039, 1.614, 0.089], 293: [0.045, 1.611, 0.086], 300: [0.050, 1.607, 0.082],
        276: [0.047, 1.605, 0.084], 283: [0.040, 1.607, 0.088], 282: [0.033, 1.608, 0.091], 295: [0.025, 1.608, 0.094],
        # Nose & cheeks & tragus
        1: [0.0, 1.548, 0.105], 98: [-0.015, 1.544, 0.099], 327: [0.015, 1.544, 0.099],
        117: [-0.038, 1.560, 0.088], 346: [0.038, 1.560, 0.088],
        205: [-0.045, 1.535, 0.082], 425: [0.045, 1.535, 0.082],
        234: [-0.088, 1.555, 0.010], 454: [0.088, 1.555, 0.010],
        # Mouth outer & inner stomion rings (y_stomion ~ 1.508)
        61: [-0.028, 1.508, 0.094], 291: [0.028, 1.508, 0.094],
        78: [-0.025, 1.508, 0.095], 308: [0.025, 1.508, 0.095],
        0: [0.0, 1.518, 0.099], 37: [-0.010, 1.517, 0.098], 267: [0.010, 1.517, 0.098],
        39: [-0.018, 1.514, 0.096], 269: [0.018, 1.514, 0.096],
        40: [-0.023, 1.511, 0.095], 270: [0.023, 1.511, 0.095],
        185: [-0.026, 1.509, 0.094], 409: [0.026, 1.509, 0.094],
        13: [0.0, 1.511, 0.099], 82: [-0.008, 1.511, 0.098], 312: [0.008, 1.511, 0.098],
        81: [-0.014, 1.510, 0.097], 311: [0.014, 1.510, 0.097],
        80: [-0.019, 1.509, 0.096], 310: [0.019, 1.509, 0.096],
        191: [-0.022, 1.509, 0.095], 415: [0.022, 1.509, 0.095],
        # Lower lip & chin
        14: [0.0, 1.504, 0.098], 87: [-0.008, 1.504, 0.098], 317: [0.008, 1.504, 0.098],
        178: [-0.014, 1.505, 0.097], 402: [0.014, 1.505, 0.097],
        88: [-0.019, 1.506, 0.096], 318: [0.019, 1.506, 0.096],
        95: [-0.022, 1.507, 0.095], 324: [0.022, 1.507, 0.095],
        17: [0.0, 1.496, 0.096], 84: [-0.010, 1.497, 0.095], 314: [0.010, 1.497, 0.095],
        181: [-0.018, 1.500, 0.094], 405: [0.018, 1.500, 0.094],
        91: [-0.022, 1.503, 0.094], 321: [0.022, 1.503, 0.094],
        146: [-0.026, 1.505, 0.094], 375: [0.026, 1.505, 0.094],
        18: [0.0, 1.476, 0.086], 152: [0.0, 1.448, 0.068], 175: [0.0, 1.456, 0.074],
    }
    for li, coord in key_coords.items():
        bdoc["points"][f"mp478_{li:03d}"] = sb.bind_point_record(
            point_id=f"mp478_{li:03d}",
            position_m=coord,
            vertices=v_arr,
            triangles=t_arr,
            provenance="manual",
            snap_to_surface=True,
        )

    bdoc["points"]["eye_center_r"] = sb.bind_point_record(
        point_id="eye_center_r",
        position_m=[-0.031, 1.585, 0.082],
        vertices=v_arr,
        triangles=t_arr,
        provenance="derived",
        snap_to_surface=False,
    )
    bdoc["points"]["eye_center_l"] = sb.bind_point_record(
        point_id="eye_center_l",
        position_m=[0.031, 1.585, 0.082],
        vertices=v_arr,
        triangles=t_arr,
        provenance="derived",
        snap_to_surface=False,
    )
    sb.add_frame_record(bdoc, frame_id="socket_eye_r", origin_m=[-0.031, 1.585, 0.082], parent_node="head", role="optical_pivot")
    sb.add_frame_record(bdoc, frame_id="socket_eye_l", origin_m=[0.031, 1.585, 0.082], parent_node="head", role="optical_pivot")
    sb.add_axis_record(
        bdoc,
        axis_id="jaw_tmj",
        origin_m=[0.0, 1.545, 0.024],
        direction=[1.0, 0.0, 0.0],
        axis_type="curved_tmj",
        min_limit=0.0,
        max_limit=0.62,
        eminence_slope=0.3044,
        parent_node="head",
        child_node="jaw",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="lip_ring_4_stomion",
        point_ids=[f"mp478_{i:03d}" for i in (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)],
        closed=True,
        role="topology_barrier",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="eyelid_rim_r",
        point_ids=[f"mp478_{i:03d}" for i in (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)],
        closed=True,
        role="deformation_loop",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="eyelid_rim_l",
        point_ids=[f"mp478_{i:03d}" for i in (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466)],
        closed=True,
        role="deformation_loop",
    )
    return out_path, bdoc


def test_t129_face_muscle_rig_hygiene_ascii_and_no_banned_words() -> None:
    word_re = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)
    p = TOOLS / "face_muscle_rig.py"
    txt = p.read_bytes().decode("ascii")
    py_compile.compile(str(p), doraise=True)
    m = word_re.search(txt)
    assert m is None, f"Banned word {m.group(0)!r} in face_muscle_rig.py"
    tree = ast.parse(txt, filename=str(p))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            msg_src = ast.unparse(node.msg) if node.msg is not None else ""
            assert "ANDON" not in msg_src


def test_t129_stage2_tier1_double_wall_preflight_clauses_f1_to_f5_and_refusals(tmp_path: Path) -> None:
    in_glb, bdoc = _build_double_wall_hero_glb(tmp_path / "hero_dc.glb", double_wall=True)
    out_glb = tmp_path / "hero_dc_rigged.glb"
    proof_png = tmp_path / "hero_dc_proof.png"

    receipt = fmr.compile_face_muscle_rig(
        in_glb,
        out_glb_path=out_glb,
        binding_doc=bdoc,
        face_tier="tier1_charter",
        eye_rig_mode="split_spheres",
        carve_oral_pocket=False,
        sparse_morphs=True,
        split_head_mesh=True,
    )
    assert receipt["split_head_mesh"] is True
    assert receipt["seam_pair_count"] > 0
    assert receipt["jaw_weighted_vertices"] > 10
    assert receipt["max_ibm_inversion_residual"] <= 1e-6
    assert receipt["topology_admission"]["dc_wall_coupling"]["status"] == "MEASURED"
    assert receipt["topology_admission"]["dc_wall_coupling"]["pair_count"] > 50
    assert receipt["self_intersection_audit"]["eyelid_vs_eyeball_rest"] == 0
    assert receipt["self_intersection_audit"]["eyelid_vs_eyeball_blink"] == 0

    fmr.render_face_rig_proof_sheet(out_glb, proof_png)
    assert proof_png.is_file() and proof_png.stat().st_size > 5000

    # Passes both hand_face_rig.py --check-only and charter_preflight.py --check-face-rig under python -O
    r_hfr = subprocess.run(
        [sys.executable, "-O", str(TOOLS / "hand_face_rig.py"), "--glb", str(out_glb), "--check-only"],
        capture_output=True, text=True, encoding="utf-8", check=False, timeout=60,
    )
    assert r_hfr.returncode == 0, r_hfr.stderr + r_hfr.stdout

    cert = cp.run_preflight(
        out_glb,
        "hero_face_hands",
        skip_mesh_integrity=True,
        check_face_rig=True,
    )
    fr = cert["face_rig"]
    assert fr["ok"] is True
    assert fr["clause_f2_stomion_parting"]["morph_only_gain_m"] > 0.005
    assert fr["clause_f2_stomion_parting"]["jaw_only_30deg_gain_m"] > 0.002
    assert fr["clause_f4_seam_lock"]["seam_world_gap_status"] == "MEASURED"
    assert fr["clause_f4_seam_lock"]["neck_locked_vertex_count"] > 0
    assert fr["clause_f4_seam_lock"]["max_seam_morph_delta_m"] == 0.0
    assert fr["clause_f4_seam_lock"]["max_seam_world_gap_m"] is not None
    assert fr["clause_f4_seam_lock"]["max_seam_world_gap_m"] <= 1e-5
    assert fr["clause_f5_dc_wall_lockstep"]["status"] == "MEASURED"
    assert fr["clause_f5_dc_wall_lockstep"]["max_dc_morph_diff_m"] == 0.0

    # Single-wall asset reports Clause F5 as UNMEASURED (pair_count == 0), never fake MEASURED
    in_sw, bdoc_sw = _build_double_wall_hero_glb(tmp_path / "hero_sw.glb", double_wall=False)
    out_sw = tmp_path / "hero_sw_rigged.glb"
    fmr.compile_face_muscle_rig(in_sw, out_glb_path=out_sw, binding_doc=bdoc_sw)
    cert_sw = cp.run_preflight(out_sw, "hero_face_hands", skip_mesh_integrity=True, check_face_rig=True)
    assert cert_sw["face_rig"]["clause_f5_dc_wall_lockstep"]["status"] == "UNMEASURED"
    assert cert_sw["face_rig"]["clause_f5_dc_wall_lockstep"]["pair_count"] == 0

    # Unsplit head mesh (seam_pair_count == 0) reports Clause F4 world-gap as NOT_APPLICABLE_PRE_SPLIT (None), never 0.0 m
    out_nosplit = tmp_path / "hero_sw_nosplit_rigged.glb"
    fmr.compile_face_muscle_rig(in_sw, out_glb_path=out_nosplit, binding_doc=bdoc_sw, split_head_mesh=False)
    cert_nosplit = cp.run_preflight(out_nosplit, "hero_face_hands", skip_mesh_integrity=True, check_face_rig=True)
    f4_ns = cert_nosplit["face_rig"]["clause_f4_seam_lock"]
    assert f4_ns["seam_pair_count"] == 0
    assert f4_ns["seam_world_gap_status"] == "NOT_APPLICABLE_PRE_SPLIT"
    assert f4_ns["max_seam_world_gap_m"] is None
    assert f4_ns["neck_locked_vertex_count"] > 0
    assert f4_ns["max_seam_morph_delta_m"] == 0.0

    # Negative Control 1 (Clause F2/F3): Legacy hand_face_rig (unweighted jaw + frown = -0.85*smile) MUST refuse!
    leg_glb = tmp_path / "legacy_rig.glb"
    doc_leg, bin_leg, _ = hfr.read_glb(in_sw)
    hfr.apply_face_rig(doc_leg, bin_leg)
    hfr.write_glb(leg_glb, doc_leg, bin_leg)
    r_leg = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "charter_preflight.py"),
            "--glb",
            str(leg_glb),
            "--archetype",
            "hero_face_hands",
            "--skip-mesh-integrity",
            "--check-face-rig",
        ],
        capture_output=True, text=True, encoding="utf-8", check=False, timeout=60,
    )
    assert r_leg.returncode == 4
    assert "FACE_RIG:F2" in r_leg.stderr

    # Negative Control 2 (Clause F1): Floating eye socket > 0.25 m outside head refuses with F1
    doc_bad_f1, bin_bad_f1, _ = hfr.read_glb(out_glb)
    for nd in doc_bad_f1["nodes"]:
        if nd.get("name") == "socket_eye_l":
            nd["translation"] = [0.65, 0.40, 0.50]
    bad_f1_p = tmp_path / "bad_f1.glb"
    hfr.write_glb(bad_f1_p, doc_bad_f1, bin_bad_f1)
    with pytest.raises(SystemExit) as e_f1:
        cp.run_preflight(bad_f1_p, "hero_face_hands", skip_mesh_integrity=True, check_face_rig=True)
    assert e_f1.value.code == 4

    # Negative Control 3 (Clause F3): Overwriting frown = -0.85 * smile refuses with F3
    doc_bad_f3, bin_bad_f3, _ = hfr.read_glb(out_sw)
    hm_idx = [i for i, m in enumerate(doc_bad_f3["meshes"]) if m.get("name") == "hero_head_mesh"][0]
    hm = doc_bad_f3["meshes"][hm_idx]
    tn_list = hm["extras"]["targetNames"]
    sm_acc = hm["primitives"][0]["targets"][tn_list.index("smile")]["POSITION"]
    sm_arr = hfr.read_accessor(doc_bad_f3, bin_bad_f3, sm_acc)
    bad_fr_acc = hfr._append_accessor(
        doc_bad_f3, bin_bad_f3, (-0.85 * sm_arr).astype(np.float32), "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True
    )
    hm["primitives"][0]["targets"][tn_list.index("frown")]["POSITION"] = bad_fr_acc
    bad_f3_p = tmp_path / "bad_f3.glb"
    hfr.write_glb(bad_f3_p, doc_bad_f3, bin_bad_f3)
    with pytest.raises(SystemExit) as e_f3:
        cp.run_preflight(bad_f3_p, "hero_face_hands", skip_mesh_integrity=True, check_face_rig=True)
    assert e_f3.value.code == 4


def test_t129_stage4_tier2_anatomical_32_correctives_and_watertight_oral_pocket(tmp_path: Path) -> None:
    in_glb, bdoc = _build_double_wall_hero_glb(tmp_path / "hero_t2.glb", double_wall=True)
    out_t2 = tmp_path / "hero_t2_oral.glb"

    rec = fmr.compile_face_muscle_rig(
        in_glb,
        out_glb_path=out_t2,
        binding_doc=bdoc,
        face_tier="tier2_anatomical_32",
        eye_rig_mode="split_spheres",
        carve_oral_pocket=True,
        sparse_morphs=True,
        split_head_mesh=True,
    )
    assert rec["morph_target_count"] == 32
    assert rec["oral_pocket"]["carved"] is True
    assert rec["oral_pocket"]["pouch_r_open"] == 0.0
    assert rec["self_intersection_audit"]["eyelid_vs_eyeball_rest"] == 0
    assert rec["self_intersection_audit"]["eyelid_vs_eyeball_blink"] == 0
    assert rec["self_intersection_audit"]["lips_vs_teeth_rest"] == 0
    assert rec["self_intersection_audit"]["lips_vs_teeth_open"] == 0

    # Verify Tier 2 superset passes both hand_face_rig --check-only and charter_preflight --check-face-rig
    doc_t2, bin_t2, _ = hfr.read_glb(out_t2)
    hfr_res = hfr.validate_face_rig(doc_t2, bin_t2)
    assert hfr_res["morph_target_count"] == 32

    cert_t2 = cp.run_preflight(out_t2, "hero_face_hands", skip_mesh_integrity=True, check_face_rig=True)
    assert cert_t2["face_rig"]["ok"] is True
    assert cert_t2["face_rig"]["morph_target_count"] == 32
    assert sum(cert_t2["face_rig"]["clause_f6_self_intersection"].values()) == 0


def test_t129_tier3_arkit_60_normal_deltas_closeups_and_f6_self_intersection_refusal(tmp_path: Path) -> None:
    in_glb, bdoc = _build_double_wall_hero_glb(tmp_path / "hero_t3.glb", double_wall=True)
    out_t3 = tmp_path / "hero_t3_arkit60.glb"

    rec_t3 = fmr.compile_face_muscle_rig(
        in_glb,
        out_glb_path=out_t3,
        binding_doc=bdoc,
        face_tier="tier3_arkit_60",
        eye_rig_mode="split_spheres",
        carve_oral_pocket=True,
        sparse_morphs=True,
        split_head_mesh=True,
    )
    assert rec_t3["morph_target_count"] == 60
    assert sum(rec_t3["self_intersection_audit"].values()) == 0

    # Verify NORMAL morph target deltas are emitted alongside POSITION on hero_head_mesh
    doc_t3, bin_t3, _ = hfr.read_glb(out_t3)
    hm_idx = [i for i, m in enumerate(doc_t3["meshes"]) if m.get("name") == "hero_head_mesh"][0]
    head_prim = doc_t3["meshes"][hm_idx]["primitives"][0]
    assert len(head_prim["targets"]) == 60
    assert "POSITION" in head_prim["targets"][0] and "NORMAL" in head_prim["targets"][0]
    tn_list = doc_t3["meshes"][hm_idx]["extras"]["targetNames"]
    n_delta_open = hfr.read_accessor(doc_t3, bin_t3, head_prim["targets"][tn_list.index("jaw_open")]["NORMAL"])
    assert float(np.max(np.linalg.norm(n_delta_open, axis=1))) > 1e-3

    # Verify native 1:1 closeup rendering helper produces 4 distinct frames
    closeups = fmr.render_fullsize_expression_frames(out_t3, tmp_path / "closeups", resolution=256)
    assert len(closeups) == 4 and all(p.is_file() for p in closeups)

    cert_t3 = cp.run_preflight(out_t3, "hero_face_hands", skip_mesh_integrity=True, check_face_rig=True)
    assert cert_t3["face_rig"]["ok"] is True
    assert cert_t3["face_rig"]["morph_target_count"] == 60
    assert sum(cert_t3["face_rig"]["clause_f6_self_intersection"].values()) == 0

    # Negative Control 4 (Clause F6): Translating eyeball sphere forward through eyelid shell MUST refuse (exit 4)!
    doc_bad_f6, bin_bad_f6, _ = hfr.read_glb(out_t3)
    for nd in doc_bad_f6["nodes"]:
        if nd.get("name") == "socket_eye_l":
            tr = list(nd.get("translation", [0.0, 0.0, 0.0]))
            tr[2] += 0.015  # push eyeball 15 mm forward straight through eyelid shell (stays < 0.08 m F1 head bbox!)
            nd["translation"] = tr
    bad_f6_p = tmp_path / "bad_f6.glb"
    hfr.write_glb(bad_f6_p, doc_bad_f6, bin_bad_f6)
    r_f6 = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "charter_preflight.py"),
            "--glb",
            str(bad_f6_p),
            "--archetype",
            "hero_face_hands",
            "--skip-mesh-integrity",
            "--check-face-rig",
        ],
        capture_output=True, text=True, encoding="utf-8", check=False, timeout=60,
    )
    assert r_f6.returncode == 4
    assert "FACE_RIG:F6" in r_f6.stderr

    # Also verify compile_face_muscle_rig itself refuses by default (fail_on_self_intersection=True) on an intersecting eyeball mesh
    doc_col_in, bin_col_in, _ = hfr.read_glb(out_t3)
    for em in doc_col_in["meshes"]:
        if em.get("name") == "eye_l_mesh":
            p_idx_e = em["primitives"][0]["attributes"]["POSITION"]
            ev_arr = hfr.read_accessor(doc_col_in, bin_col_in, p_idx_e).copy()
            ev_arr[:, 2] += 0.015  # shift eyeball mesh straight through eyelid shell
            em["primitives"][0]["attributes"]["POSITION"] = hfr._append_accessor(
                doc_col_in, bin_col_in, ev_arr.astype(np.float32), "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True
            )
    col_in_p = tmp_path / "col_in.glb"
    hfr.write_glb(col_in_p, doc_col_in, bin_col_in)
    bdoc_col = json.loads(json.dumps(bdoc))
    bdoc_col["asset_sha256"] = sb.sha256_file(col_in_p)
    with pytest.raises(SystemExit) as exc_col:
        fmr.compile_face_muscle_rig(col_in_p, out_glb_path=tmp_path / "col_out.glb", binding_doc=bdoc_col)
    assert exc_col.value.code == 4

    # Negative Control 5 (enforce_topology_admission=True): Fused upper/lower stomion on identical triangle refuses!
    bdoc_fused = json.loads(json.dumps(bdoc))
    same_pt = bdoc_fused["points"]["mp478_013"]
    for pid_f in bdoc_fused["curves"]["lip_ring_4_stomion"]["point_ids"]:
        bdoc_fused["points"][pid_f] = json.loads(json.dumps(same_pt))
        bdoc_fused["points"][pid_f]["id"] = pid_f
    with pytest.raises(SystemExit) as exc_adm:
        fmr.compile_face_muscle_rig(
            in_glb,
            out_glb_path=tmp_path / "fused_out.glb",
            binding_doc=bdoc_fused,
            enforce_topology_admission=True,
        )
    assert exc_adm.value.code == 4
