"""T130 - Stage 3 Multi-Asset semantic_binding_v1 proof (Monster, Rigid Armor/Robot, Prop, Semantic Retopo)."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import py_compile
import re
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import hand_face_rig as hfr  # noqa: E402
import semantic_asset_adapters as saa  # noqa: E402
import semantic_binding as sb  # noqa: E402


def _write_mesh_glb(out_path: Path, verts: np.ndarray, tris: np.ndarray, name: str) -> Path:
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": name, "mesh": 0}],
        "meshes": [{"name": name, "primitives": []}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    bin_b = bytearray()
    p_acc = hfr._append_accessor(doc, bin_b, verts.astype(np.float32), "VEC3", hfr.COMP_FLOAT, target=34962, include_minmax=True)
    i_acc = hfr._append_accessor(doc, bin_b, tris.astype(np.uint32).reshape(-1), "SCALAR", hfr.COMP_UINT, target=34963)
    doc["meshes"][0]["primitives"].append({"attributes": {"POSITION": p_acc}, "indices": i_acc, "mode": 4})
    hfr.write_glb(out_path, doc, bin_b)
    return out_path


def _make_spider_glb(out_path: Path) -> Path:
    # Prosoma + abdomen + 8 legs + anterior chelicerae along +Z
    verts = []
    tris = []

    def _add_box(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, nx: int = 6, ny: int = 6, nz: int = 6) -> None:
        # Dense subdivided surface box
        xs = np.linspace(cx - sx, cx + sx, nx)
        ys = np.linspace(cy - sy, cy + sy, ny)
        zs = np.linspace(cz - sz, cz + sz, nz)
        for plane, c_val, flip in (
            ("z", cz + sz, False),
            ("z", cz - sz, True),
            ("x", cx + sx, False),
            ("x", cx - sx, True),
            ("y", cy + sy, False),
            ("y", cy - sy, True),
        ):
            base = len(verts)
            if plane == "z":
                g1, g2 = xs, ys
                for b in g2:
                    for a in g1:
                        verts.append([float(a), float(b), float(c_val)])
            elif plane == "x":
                g1, g2 = zs, ys
                for b in g2:
                    for a in g1:
                        verts.append([float(c_val), float(b), float(a)])
            else:
                g1, g2 = xs, zs
                for b in g2:
                    for a in g1:
                        verts.append([float(a), float(c_val), float(b)])
            n1, n2 = len(g1), len(g2)
            for j in range(n2 - 1):
                for i in range(n1 - 1):
                    v0 = base + j * n1 + i
                    v1 = v0 + 1
                    v2 = v0 + n1
                    v3 = v2 + 1
                    if not flip:
                        tris.extend([[v0, v1, v3], [v0, v3, v2]])
                    else:
                        tris.extend([[v0, v3, v1], [v0, v2, v3]])

    _add_box(0.0, 0.24, -0.22, 0.22, 0.16, 0.28, 7, 6, 7)  # abdomen
    _add_box(0.0, 0.20, 0.18, 0.15, 0.11, 0.16, 9, 8, 9)   # prosoma head
    _add_box(0.06, 0.14, 0.36, 0.03, 0.06, 0.04, 5, 5, 5)  # left chelicera
    _add_box(-0.06, 0.14, 0.36, 0.03, 0.06, 0.04, 5, 5, 5)  # right chelicera
    for k in range(4):
        z_leg = 0.05 + 0.08 * k
        _add_box(0.32, 0.12, z_leg, 0.18, 0.025, 0.025, 4, 3, 3)
        _add_box(-0.32, 0.12, z_leg, 0.18, 0.025, 0.025, 4, 3, 3)
    return _write_mesh_glb(out_path, np.asarray(verts), np.asarray(tris), "spider_monster")


def _make_armored_knight_glb(out_path: Path) -> Path:
    verts = []
    tris = []

    def _add_cyl(cx: float, y0: float, y1: float, rx: float, rz: float, nr: int = 12, ns: int = 18) -> None:
        base = len(verts)
        for ir in range(nr + 1):
            y = y0 + (y1 - y0) * (ir / float(nr))
            for iseg in range(ns):
                ang = 2.0 * math.pi * (iseg / float(ns))
                verts.append([cx + rx * math.cos(ang), y, rz * math.sin(ang)])
        for ir in range(nr):
            for iseg in range(ns):
                nxt = (iseg + 1) % ns
                a = base + ir * ns + iseg
                b = base + ir * ns + nxt
                c = base + (ir + 1) * ns + iseg
                d = base + (ir + 1) * ns + nxt
                tris.extend([[a, b, d], [a, d, c]])

    _add_cyl(0.0, 0.0, 1.48, 0.20, 0.14, 14, 16)     # armored torso/legs
    _add_cyl(0.0, 1.50, 1.78, 0.115, 0.125, 28, 36)  # dense helmet dome + visor slit
    _add_cyl(0.28, 1.32, 1.48, 0.09, 0.09, 8, 14)    # left pauldron
    _add_cyl(-0.28, 1.32, 1.48, 0.09, 0.09, 8, 14)   # right pauldron
    return _write_mesh_glb(out_path, np.asarray(verts), np.asarray(tris), "armored_knight")


def _make_longsword_glb(out_path: Path) -> Path:
    verts = []
    tris = []

    def _add_seg(y0: float, y1: float, wx: float, wz: float, ny: int = 8) -> None:
        xs = np.linspace(-wx, wx, 5)
        ys = np.linspace(y0, y1, ny)
        for z_val, flip in ((wz, False), (-wz, True)):
            base = len(verts)
            for y in ys:
                for x in xs:
                    verts.append([float(x), float(y), float(z_val)])
            nx = len(xs)
            for j in range(ny - 1):
                for i in range(nx - 1):
                    a = base + j * nx + i
                    b = a + 1
                    c = a + nx
                    d = c + 1
                    tris.extend([[a, b, d], [a, d, c]] if not flip else [[a, d, b], [a, c, d]])

    _add_seg(0.00, 0.05, 0.024, 0.020, 5)   # pommel
    _add_seg(0.05, 0.26, 0.016, 0.012, 12)  # 2H leather grip
    _add_seg(0.26, 0.29, 0.135, 0.016, 6)   # wide crossguard quillons (s ~ 0.23)
    _add_seg(0.29, 1.18, 0.026, 0.005, 24)  # double-edged steel blade
    return _write_mesh_glb(out_path, np.asarray(verts), np.asarray(tris), "longsword_prop")


def test_t130_semantic_asset_adapters_hygiene_ascii_and_no_banned_words() -> None:
    word_re = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)
    p = TOOLS / "semantic_asset_adapters.py"
    txt = p.read_bytes().decode("ascii")
    py_compile.compile(str(p), doraise=True)
    m = word_re.search(txt)
    assert m is None, f"Banned word {m.group(0)!r} in semantic_asset_adapters.py"
    tree = ast.parse(txt, filename=str(p))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            msg_src = ast.unparse(node.msg) if node.msg is not None else ""
            assert "ANDON" not in msg_src


def test_t130_monster_armor_prop_bindings_and_semantic_adaptive_retopo(tmp_path: Path) -> None:
    spider_p = _make_spider_glb(tmp_path / "spider.glb")
    knight_p = _make_armored_knight_glb(tmp_path / "knight.glb")
    sword_p = _make_longsword_glb(tmp_path / "longsword.glb")

    b_spider = saa.bind_monster_arachnid(spider_p)
    assert b_spider["subject_family"] == "monster"
    assert b_spider["points"]["human_stomion"]["presence_state"] == "not_applicable"
    assert "chelicera_hinge_l" in b_spider["axes"] and "chelicera_hinge_r" in b_spider["axes"]
    assert sum(1 for k in b_spider["points"] if k.startswith("eye_")) == 8

    b_knight = saa.bind_robot_or_rigid_armor(knight_p)
    assert b_knight["subject_family"] == "robot_armor"
    assert b_knight["regions"]["helmet_rigid_shell"]["deformation_policy"] == "rigid_plate"
    assert {"visor_hinge", "pauldron_hinge_l", "pauldron_hinge_r"} <= set(b_knight["axes"])

    b_sword = saa.bind_prop_weapon(sword_p)
    assert b_sword["subject_family"] == "prop"
    assert {"socket_grip_primary", "socket_grip_secondary", "crossguard_plane"} <= set(b_sword["frames"])
    # Crossguard sits above primary grip, which sits above secondary pommel-hand grip along Y
    y_guard = b_sword["frames"]["crossguard_plane"]["origin_m"][1]
    y_prim = b_sword["frames"]["socket_grip_primary"]["origin_m"][1]
    y_sec = b_sword["frames"]["socket_grip_secondary"]["origin_m"][1]
    assert y_guard > y_prim > y_sec > 0.0

    # Semantic-guided simplification retains >= 2.2x more protected visor-slit triangles over a NON-ZERO uniform baseline
    # AND achieves lower 3D feature surface RMS error (mm)!
    _doc, _bin, _mi, _pi, k_verts, k_tris, _ = saa._load_primary_mesh(knight_p)
    sem_simp = saa.semantic_adaptive_simplify(
        k_verts, k_tris, b_knight, base_cell_m=0.040, curve_band_m=0.045, curve_boost=4.0
    )
    uni_simp = saa.semantic_adaptive_simplify(
        k_verts, k_tris, None, base_cell_m=0.040, curve_band_m=0.045, curve_boost=4.0, eval_binding_doc=b_knight
    )
    sem_feat_kept = sem_simp["feature_triangles_retained"]
    uni_feat_kept = uni_simp["feature_triangles_retained"]
    assert uni_feat_kept >= 4, f"Uniform baseline collapsed to {uni_feat_kept}; non-zero denominator required"
    assert sem_feat_kept >= 2.2 * uni_feat_kept, (sem_feat_kept, uni_feat_kept)
    assert sem_simp["feature_surface_rms_mm"] < uni_simp["feature_surface_rms_mm"], (
        sem_simp["feature_surface_rms_mm"],
        uni_simp["feature_surface_rms_mm"],
    )

    sheet_p = saa.render_multi_asset_binding_sheet(
        [
            ("Monster: Spider (8 Eyes + Chelicerae)", spider_p, b_spider),
            ("Armor: Knight (Visor + Pauldron Hinges)", knight_p, b_knight),
            ("Prop: Longsword (2H HEMA Grasp Sockets)", sword_p, b_sword),
        ],
        tmp_path / "multi_asset_sheet.png",
    )
    assert sheet_p.is_file() and sheet_p.stat().st_size > 8000


def test_t130_robot_mechanism_articulation_and_prop_mount_contact(tmp_path: Path) -> None:
    import pytest

    spider_p = _make_spider_glb(tmp_path / "spider_act.glb")
    robot_p = saa.build_synthetic_robot_mechanism_glb(tmp_path / "robot_turret.glb")
    knight_p = _make_armored_knight_glb(tmp_path / "knight_act.glb")
    sword_p = _make_longsword_glb(tmp_path / "sword_act.glb")

    b_spider = saa.bind_monster_arachnid(spider_p)
    b_robot = saa.bind_robot_mechanism(robot_p)
    b_knight = saa.bind_robot_or_rigid_armor(knight_p)
    b_sword = saa.bind_prop_weapon(sword_p)

    assert b_robot["subject_family"] == "robot_mechanism"
    assert b_robot["axes"]["turret_yaw_axis"]["axis_type"] == "revolute"
    assert b_robot["axes"]["barrel_pitch_axis"]["axis_type"] == "revolute"
    assert b_robot["axes"]["recoil_slider_axis"]["axis_type"] == "prismatic"
    assert b_robot["controls"]["recoil_stroke"]["kind"] == "prismatic_m"

    act = saa.exercise_multi_asset_articulation_and_mount(
        spider_glb=spider_p,
        spider_binding=b_spider,
        robot_glb=robot_p,
        robot_binding=b_robot,
        armor_glb=knight_p,
        armor_binding=b_knight,
        sword_glb=sword_p,
        sword_binding=b_sword,
        out_dir=tmp_path / "action_out",
    )
    # 1. Arachnid fangs open cleanly with zero prosoma intersections
    assert act["arachnid_articulation"]["open_tip_gap_mm"] > act["arachnid_articulation"]["rest_tip_gap_mm"] + 12.0
    assert act["arachnid_articulation"]["prosoma_chelicera_intersections"] == 0

    # 2. Robot turret animates revolute yaw/pitch + prismatic recoil within bound limits
    rb = act["robot_mechanism_animation"]
    assert Path(rb["animated_glb"]).is_file()
    assert rb["limit_violations"] == 0
    assert rb["peak_recoil_stroke_mm"] > 50.0
    rdoc, _, _ = hfr.read_glb(rb["animated_glb"])
    assert len(rdoc["animations"][0]["channels"]) == 3

    # 3. Rigid armor visor lifts cleanly with 1.0000x rigid edge preservation
    am = act["rigid_armor_articulation"]
    assert am["visor_slit_lift_mm"] > 20.0
    assert am["max_rigid_edge_stretch_ratio"] == pytest.approx(1.0, abs=1e-4)

    # 4. Mounted HEMA longsword achieves exact socket lock and sub-millimeter palmar grip contact
    mp = act["mounted_prop_contact"]
    assert mp["socket_lock_residual_mm"] == 0.0
    assert mp["min_grip_contact_distance_mm"] <= 0.5
    assert mp["estimated_grip_contact_cm2"] > 8.0
    assert mp["crossguard_hand_clearance_mm"] > 15.0

    action_png = saa.render_multi_asset_action_and_mount_sheet(act, tmp_path / "action_sheet.png")
    assert action_png.is_file() and action_png.stat().st_size > 12000
