"""Hermetic tests for tools/charter_preflight.py v0.11.0 2-axis 12-archetype matrix."""

import ast
import io
import json
import py_compile
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "charter_preflight.py"

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

BANNED_WORDS = ("verified", "shipped", "works", "decisive", "validated", "proven")

REQUIRED_SHIP_SOCKETS = (
    "socket_buoyancy_pivot",
    "socket_helm",
    "socket_lantern_bow",
    "socket_cargo_0",
    "socket_rider_0",
    "socket_mast_step_0",
)

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")
MORPH_NAMES = ("blink_l", "blink_r", "jaw_open", "smile", "frown", "brow_up")

BIPED_CORE = [
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "shoulder_l",
    "upper_arm_l",
    "forearm_l",
    "hand_l",
    "shoulder_r",
    "upper_arm_r",
    "forearm_r",
    "hand_r",
    "thigh_l",
    "shin_l",
    "thigh_r",
    "shin_r",
]

PHALANGES_STD = [
    f"{finger}_{seg}_{side}"
    for side in ("l", "r")
    for finger in FINGER_NAMES
    for seg in (1, 2, 3)
]

PHALANGES_FACET = [
    f"finger_{side}_{finger}_{seg}"
    for side in ("l", "r")
    for finger in FINGER_NAMES
    for seg in (0, 1, 2)
]


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


class _GlbBuilder:
    def __init__(self):
        self.bin_buf = bytearray()
        self.buffer_views = []
        self.accessors = []
        self.images = []
        self.textures = []
        self.materials = []
        self.meshes = []
        self.nodes = []
        self.skins = []
        self.extensions_used = []

    def add_bv(self, raw_bytes):
        rem = len(self.bin_buf) % 4
        if rem:
            self.bin_buf.extend(b"\x00" * (4 - rem))
        off = len(self.bin_buf)
        self.bin_buf.extend(raw_bytes)
        idx = len(self.buffer_views)
        self.buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes)})
        return idx

    def add_accessor(self, arr, acc_type, comp_type, include_minmax=False):
        np_arr = np.asarray(arr)
        bv = self.add_bv(np_arr.tobytes())
        acc = {
            "bufferView": bv,
            "componentType": comp_type,
            "count": int(len(np_arr)),
            "type": acc_type,
        }
        if include_minmax and len(np_arr) > 0:
            acc["min"] = [float(v) for v in np_arr.min(axis=0)]
            acc["max"] = [float(v) for v in np_arr.max(axis=0)]
        idx = len(self.accessors)
        self.accessors.append(acc)
        return idx

    def add_png_texture(self, rgb_array):
        img = Image.fromarray(np.asarray(rgb_array, dtype=np.uint8), mode="RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        bv = self.add_bv(buf.getvalue())
        img_idx = len(self.images)
        self.images.append({"bufferView": bv, "mimeType": "image/png"})
        tex_idx = len(self.textures)
        self.textures.append({"source": img_idx})
        return tex_idx

    def write(self, out_path, root_extras=None):
        padded_bin = _pad4(bytes(self.bin_buf), b"\x00")
        doc = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(self.nodes)))}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{"byteLength": len(padded_bin)}],
        }
        if self.materials:
            doc["materials"] = self.materials
        if self.textures:
            doc["textures"] = self.textures
        if self.images:
            doc["images"] = self.images
        if self.skins:
            doc["skins"] = self.skins
        if self.extensions_used:
            doc["extensionsUsed"] = self.extensions_used
        if root_extras is not None:
            doc["extras"] = root_extras

        json_bytes = _pad4(
            json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"),
            b" ",
        )
        total_len = 12 + 8 + len(json_bytes) + 8 + len(padded_bin)
        Path(out_path).write_bytes(
            struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len)
            + struct.pack("<II", len(json_bytes), CHUNK_JSON)
            + json_bytes
            + struct.pack("<II", len(padded_bin), CHUNK_BIN)
            + padded_bin
        )


def _run(args, optimize=False):
    cmd = [sys.executable]
    if optimize:
        cmd.append("-O")
    cmd.extend([str(TOOL)] + args)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120)


def _box_tri_positions(lo, hi):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    return np.array(
        [
            [x0, y0, z0],
            [x1, y0, z0],
            [x1, y1, z0],
            [x0, y0, z0],
            [x1, y1, z0],
            [x0, y1, z0],
            [x0, y0, z1],
            [x1, y0, z1],
            [x1, y1, z1],
            [x0, y0, z1],
            [x1, y1, z1],
            [x0, y1, z1],
        ],
        dtype="<f4",
    )


def _make_non_overlap_uv2():
    return np.array(
        [
            [0.05, 0.05],
            [0.45, 0.05],
            [0.45, 0.45],
            [0.05, 0.05],
            [0.45, 0.45],
            [0.05, 0.45],
            [0.55, 0.55],
            [0.95, 0.55],
            [0.95, 0.95],
            [0.55, 0.55],
            [0.95, 0.95],
            [0.55, 0.95],
        ],
        dtype="<f4",
    )


def _add_col_mesh(builder, name="asset_COL", lo=(0.0, 0.0, 0.0), hi=(0.5, 0.5, 0.5)):
    pts = _box_tri_positions(lo, hi)
    pos_acc = builder.add_accessor(pts, "VEC3", 5126, include_minmax=True)
    m_idx = len(builder.meshes)
    builder.meshes.append({"primitives": [{"attributes": {"POSITION": pos_acc}}]})
    builder.nodes.append({"name": name, "mesh": m_idx})


def test_source_ascii_hygiene_and_banned_words():
    for path in (TOOL, Path(__file__)):
        raw = path.read_bytes()
        text = raw.decode("ascii")
        py_compile.compile(str(path), doraise=True)
        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                if "ANDON" in msg_src:
                    raise AssertionError(f"Forbidden bare assert with ANDON in {path}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in ("bpy", "trimesh", "nvdiffrast"):
                        if alias.name == bad or alias.name.startswith(bad + "."):
                            raise AssertionError(f"Forbidden import {alias.name} in {path}")
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for bad in ("bpy", "trimesh", "nvdiffrast"):
                    if mod == bad or mod.startswith(bad + "."):
                        raise AssertionError(f"Forbidden import {mod} in {path}")
        if path == TOOL:
            low = text.lower()
            for word in BANNED_WORDS:
                assert word not in low, f"Banned word {word!r} found in {path}"


def test_architecture_kit_pass_and_refusals(tmp_path):
    glb_ok = tmp_path / "wall.glb"
    b = _GlbBuilder()
    pts = _box_tri_positions((0.0, 0.0, 0.0), (2.0, 3.0, 0.5))
    uvs = _make_non_overlap_uv2()
    pos_acc = b.add_accessor(pts, "VEC3", 5126, include_minmax=True)
    uv0_acc = b.add_accessor(uvs, "VEC2", 5126)
    uv1_acc = b.add_accessor(uvs, "VEC2", 5126)
    b.meshes.append(
        {"primitives": [{"attributes": {"POSITION": pos_acc, "TEXCOORD_0": uv0_acc, "TEXCOORD_1": uv1_acc}}]}
    )
    b.nodes.append({"name": "wall_mesh", "mesh": 0})
    _add_col_mesh(b, "wall_COL", (0.0, 0.0, 0.0), (2.0, 3.0, 0.5))
    b.write(glb_ok)

    res = _run(["--glb", str(glb_ok), "--archetype", "architecture_kit", "--grid-step", "0.5"])
    assert res.returncode == 0, res.stderr + res.stdout
    assert "archetype=architecture_kit" in res.stdout

    # Unsnapped footprint refusal under python -O
    glb_bad = tmp_path / "wall_unsnapped.glb"
    b2 = _GlbBuilder()
    pts2 = _box_tri_positions((0.0, 0.0, 0.0), (2.13, 3.0, 0.5))
    pos2 = b2.add_accessor(pts2, "VEC3", 5126, include_minmax=True)
    uv2 = b2.add_accessor(uvs, "VEC2", 5126)
    b2.meshes.append({"primitives": [{"attributes": {"POSITION": pos2, "TEXCOORD_1": uv2}}]})
    b2.nodes.append({"name": "wall_mesh", "mesh": 0})
    _add_col_mesh(b2, "wall_COL")
    b2.write(glb_bad)
    res_bad = _run(["--glb", str(glb_bad), "--archetype", "architecture_kit"], optimize=True)
    assert res_bad.returncode != 0
    assert "ANDON:" in (res_bad.stderr + res_bad.stdout)

    # Overlapping TEXCOORD_1 refusal under python -O
    glb_ov = tmp_path / "wall_overlap.glb"
    b3 = _GlbBuilder()
    ov_uvs = np.array(
        [[0.1, 0.1], [0.8, 0.1], [0.8, 0.8], [0.1, 0.1], [0.8, 0.8], [0.1, 0.8]] * 2,
        dtype="<f4",
    )
    pos3 = b3.add_accessor(pts, "VEC3", 5126, include_minmax=True)
    uv3 = b3.add_accessor(ov_uvs, "VEC2", 5126)
    b3.meshes.append({"primitives": [{"attributes": {"POSITION": pos3, "TEXCOORD_1": uv3}}]})
    b3.nodes.append({"name": "wall_mesh", "mesh": 0})
    _add_col_mesh(b3, "wall_COL")
    b3.write(glb_ov)
    res_ov = _run(["--glb", str(glb_ov), "--archetype", "architecture_kit"], optimize=True)
    assert res_ov.returncode != 0
    assert "overlap" in (res_ov.stderr + res_ov.stdout)


def test_environment_prop_pass_and_refusal(tmp_path):
    glb_ok = tmp_path / "crate.glb"
    b = _GlbBuilder()
    pos = b.add_accessor(_box_tri_positions((-0.4, 0.0, -0.4), (0.4, 0.8, 0.4)), "VEC3", 5126, True)
    b.meshes.append({"primitives": [{"attributes": {"POSITION": pos}}]})
    b.nodes.append({"name": "crate", "mesh": 0})
    _add_col_mesh(b, "crate_COL")
    b.write(glb_ok)
    res = _run(["--glb", str(glb_ok), "--archetype", "environment_prop"])
    assert res.returncode == 0, res.stderr + res.stdout

    glb_nocol = tmp_path / "crate_nocol.glb"
    b2 = _GlbBuilder()
    pos2 = b2.add_accessor(_box_tri_positions((-0.4, 0.0, -0.4), (0.4, 0.8, 0.4)), "VEC3", 5126, True)
    b2.meshes.append({"primitives": [{"attributes": {"POSITION": pos2}}]})
    b2.nodes.append({"name": "crate", "mesh": 0})
    b2.write(glb_nocol)
    res_bad = _run(["--glb", str(glb_nocol), "--archetype", "environment_prop"], optimize=True)
    assert res_bad.returncode != 0
    assert "ANDON:" in (res_bad.stderr + res_bad.stdout)


def test_foliage_pass_and_refusal(tmp_path):
    glb_ok = tmp_path / "fern.glb"
    b = _GlbBuilder()
    pts = _box_tri_positions((-0.3, 0.0, -0.3), (0.3, 1.2, 0.3))
    wind = np.clip(pts[:, 1] / 1.2, 0.0, 1.0).astype("<f4")
    pos = b.add_accessor(pts, "VEC3", 5126, True)
    wnd = b.add_accessor(wind, "SCALAR", 5126)
    b.materials.append({"name": "leaf", "alphaMode": "MASK", "doubleSided": True})
    b.meshes.append({"primitives": [{"attributes": {"POSITION": pos, "_WIND_WEIGHT": wnd}, "material": 0}]})
    b.nodes.append({"name": "fern", "mesh": 0})
    b.write(glb_ok)
    res = _run(["--glb", str(glb_ok), "--archetype", "foliage"])
    assert res.returncode == 0, res.stderr + res.stdout

    glb_bad = tmp_path / "fern_opaque.glb"
    b2 = _GlbBuilder()
    pos2 = b2.add_accessor(pts, "VEC3", 5126, True)
    b2.materials.append({"name": "solid", "alphaMode": "OPAQUE", "doubleSided": False})
    b2.meshes.append({"primitives": [{"attributes": {"POSITION": pos2}, "material": 0}]})
    b2.nodes.append({"name": "fern", "mesh": 0})
    b2.write(glb_bad)
    res_bad = _run(["--glb", str(glb_bad), "--archetype", "foliage"], optimize=True)
    assert res_bad.returncode != 0
    assert "ANDON:" in (res_bad.stderr + res_bad.stdout)


def test_vehicle_ship_pass_and_refusal(tmp_path):
    glb_ok = tmp_path / "sloop.glb"
    b = _GlbBuilder()
    pos = b.add_accessor(_box_tri_positions((-1.5, -0.8, -4.0), (1.5, 2.2, 4.0)), "VEC3", 5126, True)
    b.meshes.append({"primitives": [{"attributes": {"POSITION": pos}}]})
    b.nodes.append({"name": "hull", "mesh": 0})
    for sock in REQUIRED_SHIP_SOCKETS:
        b.nodes.append({"name": sock})
    _add_col_mesh(b, "hull_COL_0", (-1.5, -0.8, -4.0), (1.5, 1.0, 4.0))
    b.write(glb_ok)
    res = _run(["--glb", str(glb_ok), "--archetype", "vehicle_ship"])
    assert res.returncode == 0, res.stderr + res.stdout

    glb_bad = tmp_path / "sloop_missing_sock.glb"
    b2 = _GlbBuilder()
    pos2 = b2.add_accessor(_box_tri_positions((-1.5, -0.8, -4.0), (1.5, 2.2, 4.0)), "VEC3", 5126, True)
    b2.meshes.append({"primitives": [{"attributes": {"POSITION": pos2}}]})
    b2.nodes.append({"name": "hull", "mesh": 0})
    for sock in REQUIRED_SHIP_SOCKETS[:-1]:
        b2.nodes.append({"name": sock})
    _add_col_mesh(b2, "hull_COL_0")
    b2.write(glb_bad)
    res_bad = _run(["--glb", str(glb_bad), "--archetype", "vehicle_ship"], optimize=True)
    assert res_bad.returncode != 0
    assert "socket_mast_step_0" in (res_bad.stderr + res_bad.stdout)


def _write_skinned_glb(out_path, pts, joint_names, joints=None, weights=None, extra_nodes=None, morphs=None, root_extras=None, colors=None, cloth_pin=None):
    b = _GlbBuilder()
    n_v = len(pts)
    j_arr = np.asarray(joints, dtype="<u1") if joints is not None else np.zeros((n_v, 4), dtype="<u1")
    w_arr = np.asarray(weights if weights is not None else [[1.0, 0.0, 0.0, 0.0] for _ in range(n_v)], dtype="<f4")
    pos_acc = b.add_accessor(np.asarray(pts, dtype="<f4"), "VEC3", 5126, True)
    j_acc = b.add_accessor(j_arr, "VEC4", 5121)
    w_acc = b.add_accessor(w_arr, "VEC4", 5126)
    attrs = {"POSITION": pos_acc, "JOINTS_0": j_acc, "WEIGHTS_0": w_acc}
    if colors is not None:
        attrs["COLOR_0"] = b.add_accessor(np.asarray(colors, dtype="<f4"), "VEC4", 5126)
    if cloth_pin is not None:
        attrs["_CLOTH_PIN"] = b.add_accessor(np.asarray(cloth_pin, dtype="<f4").reshape(-1), "SCALAR", 5126)
    prim = {"attributes": attrs}
    mesh = {"primitives": [prim]}
    if morphs is not None:
        t_names = []
        targets = []
        for m_name, deltas in morphs:
            t_names.append(m_name)
            t_acc = b.add_accessor(np.asarray(deltas, dtype="<f4"), "VEC3", 5126)
            targets.append({"POSITION": t_acc})
        prim["targets"] = targets
        mesh["extras"] = {"targetNames": t_names}
    b.meshes.append(mesh)
    for name in joint_names:
        b.nodes.append({"name": name})
    b.skins.append({"joints": list(range(len(joint_names)))})
    b.nodes.append({"name": "mesh_node", "mesh": 0, "skin": 0})
    for name in extra_nodes or ():
        b.nodes.append({"name": name})
    b.write(out_path, root_extras=root_extras)


def test_multi_limb_exotic_subtypes_and_refusals(tmp_path):
    pts = _box_tri_positions((-0.4, 0.0, -0.4), (0.4, 1.5, 0.4))

    serp = tmp_path / "snake.glb"
    _write_skinned_glb(serp, pts, ["root"] + [f"spine_{i}" for i in range(8)])
    # Missing mandatory --exotic-subtype
    res_missing = _run(["--glb", str(serp), "--archetype", "multi_limb_exotic"], optimize=True)
    assert res_missing.returncode != 0
    assert "ANDON:" in (res_missing.stderr + res_missing.stdout)
    # Passing serpentine
    assert _run(["--glb", str(serp), "--archetype", "multi_limb_exotic", "--exotic-subtype", "serpentine"]).returncode == 0

    arach = tmp_path / "spider.glb"
    _write_skinned_glb(arach, pts, ["core"] + [f"leg_l{i}_0" for i in range(3)] + [f"leg_r{i}_0" for i in range(3)])
    assert _run(["--glb", str(arach), "--archetype", "multi_limb_exotic", "--exotic-subtype", "arachnid"]).returncode == 0

    multi_arm = tmp_path / "asura.glb"
    _write_skinned_glb(multi_arm, pts, ["hips"] + [f"arm_a{i}_0" for i in range(4)])
    assert _run(["--glb", str(multi_arm), "--archetype", "multi_limb_exotic", "--exotic-subtype", "multi_arm"]).returncode == 0

    floating = tmp_path / "beholder.glb"
    _write_skinned_glb(floating, pts, ["core", "tentacle_0", "tentacle_1"])
    assert _run(["--glb", str(floating), "--archetype", "multi_limb_exotic", "--exotic-subtype", "floating"]).returncode == 0

    leftover = tmp_path / "leftover.glb"
    _write_skinned_glb(leftover, pts, ["core", "pelvis_limb_0", "tentacle_0"])
    res_left = _run(
        ["--glb", str(leftover), "--archetype", "multi_limb_exotic", "--exotic-subtype", "floating"],
        optimize=True,
    )
    assert res_left.returncode != 0
    assert "pelvis_limb_" in (res_left.stderr + res_left.stdout)


def test_hero_face_hands_both_conventions_and_refusal(tmp_path):
    for label, phalanges in (("std", PHALANGES_STD), ("facet", PHALANGES_FACET)):
        all_joints = BIPED_CORE + phalanges
        n_v = max(len(all_joints), 12)
        pts = np.zeros((n_v, 3), dtype="<f4")
        pts[:, 1] = np.linspace(0.0, 1.8, n_v)
        joints = np.zeros((n_v, 4), dtype="<u1")
        for i in range(len(all_joints)):
            joints[i, 0] = i
        morphs = []
        for idx, m_name in enumerate(MORPH_NAMES):
            deltas = np.zeros((n_v, 3), dtype="<f4")
            deltas[idx % n_v, 1] = 0.02
            morphs.append((m_name, deltas))
        glb = tmp_path / f"hero_{label}.glb"
        _write_skinned_glb(
            glb,
            pts,
            all_joints,
            joints=joints,
            extra_nodes=("jaw", "socket_eye_l", "socket_eye_r"),
            morphs=morphs,
        )
        res = _run(["--glb", str(glb), "--archetype", "hero_face_hands"])
        assert res.returncode == 0, res.stderr + res.stdout

    # Missing morph target refusal
    glb_bad = tmp_path / "hero_bad_morph.glb"
    all_joints = BIPED_CORE + PHALANGES_STD
    n_v = len(all_joints)
    pts = np.zeros((n_v, 3), dtype="<f4")
    pts[:, 1] = np.linspace(0.0, 1.8, n_v)
    joints = np.zeros((n_v, 4), dtype="<u1")
    for i in range(n_v):
        joints[i, 0] = i
    short_morphs = []
    for idx, m_name in enumerate(MORPH_NAMES[:-1]):
        deltas = np.zeros((n_v, 3), dtype="<f4")
        deltas[idx % n_v, 1] = 0.02
        short_morphs.append((m_name, deltas))
    _write_skinned_glb(
        glb_bad,
        pts,
        all_joints,
        joints=joints,
        extra_nodes=("jaw", "socket_eye_l", "socket_eye_r"),
        morphs=short_morphs,
    )
    res_bad = _run(["--glb", str(glb_bad), "--archetype", "hero_face_hands"], optimize=True)
    assert res_bad.returncode != 0
    assert "brow_up" in (res_bad.stderr + res_bad.stdout)


def test_wearable_modular_rigid_and_cloth(tmp_path):
    # rigid_socket pass (points outside 0.85 * [0.2, 0.2, 0.2])
    glb_rigid = tmp_path / "helm.glb"
    b = _GlbBuilder()
    pts = _box_tri_positions((-0.3, -0.3, -0.3), (0.3, 0.3, 0.3))
    pos = b.add_accessor(pts, "VEC3", 5126, True)
    b.meshes.append({"primitives": [{"attributes": {"POSITION": pos}}]})
    b.nodes.append({"name": "helm", "mesh": 0})
    b.write(
        glb_rigid,
        root_extras={
            "wearable_bind_mode": "rigid_socket",
            "target_bone": "head",
            "clearance_envelope": [0.2, 0.2, 0.2],
        },
    )
    assert _run(["--glb", str(glb_rigid), "--archetype", "wearable_modular"]).returncode == 0

    # rigid_socket cavity intrusion refusal
    glb_int = tmp_path / "helm_intrude.glb"
    b2 = _GlbBuilder()
    pts_in = _box_tri_positions((-0.05, -0.05, -0.05), (0.05, 0.05, 0.05))
    pos2 = b2.add_accessor(pts_in, "VEC3", 5126, True)
    b2.meshes.append({"primitives": [{"attributes": {"POSITION": pos2}}]})
    b2.nodes.append({"name": "helm", "mesh": 0})
    b2.write(
        glb_int,
        root_extras={
            "wearable_bind_mode": "rigid_socket",
            "target_bone": "head",
            "clearance_envelope": [0.2, 0.2, 0.2],
        },
    )
    res_int = _run(["--glb", str(glb_int), "--archetype", "wearable_modular"], optimize=True)
    assert res_int.returncode != 0
    assert "cavity intrusion" in (res_int.stderr + res_int.stdout)

    # skinned_or_cloth with cloth_sim=True pass via _CLOTH_PIN (zero COLOR_0)
    glb_cloth = tmp_path / "cloak.glb"
    pts_c = np.array([[0.0, float(y), 0.0] for y in np.linspace(0.0, 1.0, 10)], dtype="<f4")
    pins_c = np.zeros(10, dtype="<f4")
    pins_c[:6] = 0.05  # free lower 60%
    pins_c[6:8] = 0.50
    pins_c[8:] = 0.95  # pinned top 20%
    _write_skinned_glb(
        glb_cloth,
        pts_c,
        ["spine", "hips"],
        cloth_pin=pins_c,
        root_extras={"wearable_bind_mode": "skinned_or_cloth", "cloth_sim": True},
    )
    assert _run(["--glb", str(glb_cloth), "--archetype", "wearable_modular"]).returncode == 0


def test_modifiers_pbr_glass_and_lod(tmp_path):
    # Varying ORM + normalTexture passes --require-pbr
    glb_pbr = tmp_path / "pbr_ok.glb"
    b = _GlbBuilder()
    orm = np.zeros((8, 8, 3), dtype=np.uint8)
    orm[:, :, 1] = np.tile(np.linspace(40, 220, 8, dtype=np.uint8), (8, 1))
    orm[:, :, 2] = 128
    nrm = np.full((8, 8, 3), 128, dtype=np.uint8)
    orm_tex = b.add_png_texture(orm)
    nrm_tex = b.add_png_texture(nrm)
    b.materials.append(
        {
            "name": "pbr",
            "pbrMetallicRoughness": {"metallicRoughnessTexture": {"index": orm_tex}},
            "normalTexture": {"index": nrm_tex},
        }
    )
    pos = b.add_accessor(_box_tri_positions((-0.4, 0.0, -0.4), (0.4, 0.8, 0.4)), "VEC3", 5126, True)
    b.meshes.append({"primitives": [{"attributes": {"POSITION": pos}, "material": 0}]})
    b.nodes.append({"name": "obj", "mesh": 0})
    _add_col_mesh(b, "obj_COL")
    b.write(glb_pbr)
    assert _run(["--glb", str(glb_pbr), "--archetype", "environment_prop", "--require-pbr"]).returncode == 0

    # Constant 1x1 ORM dummy rejected
    glb_const = tmp_path / "pbr_const.glb"
    bc = _GlbBuilder()
    orm_const = np.full((1, 1, 3), 128, dtype=np.uint8)
    orm_t = bc.add_png_texture(orm_const)
    nrm_t = bc.add_png_texture(nrm)
    bc.materials.append(
        {
            "name": "const",
            "pbrMetallicRoughness": {"metallicRoughnessTexture": {"index": orm_t}},
            "normalTexture": {"index": nrm_t},
        }
    )
    posc = bc.add_accessor(_box_tri_positions((-0.4, 0.0, -0.4), (0.4, 0.8, 0.4)), "VEC3", 5126, True)
    bc.meshes.append({"primitives": [{"attributes": {"POSITION": posc}, "material": 0}]})
    bc.nodes.append({"name": "obj", "mesh": 0})
    _add_col_mesh(bc, "obj_COL")
    bc.write(glb_const)
    res_const = _run(
        ["--glb", str(glb_const), "--archetype", "environment_prop", "--require-pbr"],
        optimize=True,
    )
    assert res_const.returncode != 0
    assert "constant ORM" in (res_const.stderr + res_const.stdout)

    # glass_transmissive pass with >= 32 interior opaque vertices
    glb_glass = tmp_path / "lantern.glb"
    bg = _GlbBuilder()
    bg.extensions_used.append("KHR_materials_transmission")
    bg.materials.append(
        {
            "name": "glass",
            "alphaMode": "BLEND",
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.9, 0.95, 1.0, 0.25],
                "roughnessFactor": 0.10,
                "metallicFactor": 0.0,
            },
            "extensions": {"KHR_materials_transmission": {"transmissionFactor": 0.85}},
        }
    )
    bg.materials.append({"name": "flame", "alphaMode": "OPAQUE"})
    g_pts = _box_tri_positions((-0.5, 0.0, -0.5), (0.5, 1.0, 0.5))
    inner_pts = np.zeros((36, 3), dtype="<f4")
    inner_pts[:, 0] = np.linspace(-0.2, 0.2, 36)
    inner_pts[:, 1] = np.linspace(0.2, 0.8, 36)
    inner_pts[:, 2] = 0.0
    gp = bg.add_accessor(g_pts, "VEC3", 5126, True)
    ip = bg.add_accessor(inner_pts, "VEC3", 5126, True)
    bg.meshes.append(
        {
            "primitives": [
                {"attributes": {"POSITION": gp}, "material": 0},
                {"attributes": {"POSITION": ip}, "material": 1},
            ]
        }
    )
    bg.nodes.append({"name": "lantern", "mesh": 0})
    _add_col_mesh(bg, "lantern_COL")
    bg.write(glb_glass)
    res_g = _run(
        ["--glb", str(glb_glass), "--archetype", "environment_prop", "--material-profile", "glass_transmissive"]
    )
    assert res_g.returncode == 0, res_g.stderr + res_g.stdout

    # --lod-tier lod0_2 pass and refusal
    lod0 = tmp_path / "lod0.glb"
    lod1 = tmp_path / "lod1.glb"
    lod2 = tmp_path / "lod2.glb"
    for p, n_tris in ((lod0, 12), (lod1, 6), (lod2, 3)):
        bl = _GlbBuilder()
        tri_pts = np.zeros((n_tris * 3, 3), dtype="<f4")
        tri_pts[0] = [-0.5, 0.0, -0.5]
        tri_pts[1] = [0.5, 1.0, 0.5]
        lp = bl.add_accessor(tri_pts, "VEC3", 5126, True)
        bl.meshes.append({"primitives": [{"attributes": {"POSITION": lp}}]})
        bl.nodes.append({"name": "obj", "mesh": 0})
        _add_col_mesh(bl, "obj_COL")
        bl.write(p)
    res_lod = _run(
        [
            "--glb",
            str(lod0),
            "--archetype",
            "environment_prop",
            "--lod-tier",
            "lod0_2",
            "--lod1",
            str(lod1),
            "--lod2",
            str(lod2),
        ]
    )
    assert res_lod.returncode == 0, res_lod.stderr + res_lod.stdout

    # Too many tris in LOD1 (refused under python -O)
    res_lod_bad = _run(
        [
            "--glb",
            str(lod0),
            "--archetype",
            "environment_prop",
            "--lod-tier",
            "lod0_2",
            "--lod1",
            str(lod0),
            "--lod2",
            str(lod2),
        ],
        optimize=True,
    )
    assert res_lod_bad.returncode != 0
    assert "LOD1 triangles" in (res_lod_bad.stderr + res_lod_bad.stdout)


def test_exotic_regex_accepts_rig_anatomy_indexed_sided_names(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO / "tools"))
    import charter_preflight as cp

    for idx in range(6):
        for side in ("l", "r"):
            m = cp.LEG_CHAIN_RE.match(f"leg_{idx}_{side}_0")
            assert m is not None and m.group(1) == f"{idx}_{side}"
    assert cp.ARM_CHAIN_RE.match("arm_upper_l_1").group(1) == "upper_l"
    assert cp.ARM_CHAIN_RE.match("arm_0_r_2").group(1) == "0_r"
    assert cp.LEG_CHAIN_RE.match("leg_l_0").group(1) == "l"
