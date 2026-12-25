"""Hermetic tests for tools/pbr_calibrate.py (Sprint 75 / T122)."""

from __future__ import annotations

import ast
import io
import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
SCRIPT = TOOLS_DIR / "pbr_calibrate.py"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import pbr_calibrate as pc  # noqa: E402

BANNED_WORDS = ("verified", "shipped", "works", "decisive", "validated", "proven")


def _pad4(data: bytes, fill: bytes) -> bytes:
    rem = (4 - (len(data) % 4)) % 4
    return data + (fill * rem) if rem else data


def _build_test_glb(
    out_path: Path,
    mr_rgb: np.ndarray,
    *,
    include_mr: bool = True,
    include_skin: bool = True,
) -> dict[str, bytes]:
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    nrm = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    uv = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    joints = np.array([[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]], dtype=np.uint16)
    weights = np.array([[1.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]], dtype=np.float32)

    chunks: list[tuple[bytes, int]] = []
    bvs: list[dict[str, int]] = []
    offset = 0

    def add_bv(raw: bytes) -> int:
        nonlocal offset
        idx = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        padded = _pad4(raw, b"\x00")
        chunks.append((padded, len(raw)))
        offset += len(padded)
        return idx

    bv_pos = add_bv(pos.tobytes())
    bv_nrm = add_bv(nrm.tobytes())
    bv_uv = add_bv(uv.tobytes())
    bv_joints = add_bv(joints.tobytes())
    bv_weights = add_bv(weights.tobytes())

    images: list[dict] = []
    textures: list[dict] = []
    mat_pbr: dict = {"baseColorFactor": [1.0, 1.0, 1.0, 1.0]}

    if include_mr:
        buf = io.BytesIO()
        Image.fromarray(mr_rgb).save(buf, format="PNG")
        bv_mr = add_bv(buf.getvalue())
        images.append({"bufferView": bv_mr, "mimeType": "image/png"})
        textures.append({"source": 0})
        mat_pbr["metallicRoughnessTexture"] = {"index": 0}

    # Trailing accessor after image bufferView to confirm downstream offset shifting.
    tail = np.array([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6], [0.7, 0.8, 0.9]], dtype=np.float32)
    bv_tail = add_bv(tail.tobytes())

    attrs = {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2, "COLOR_0": 5}
    accessors = [
        {"bufferView": bv_pos, "componentType": 5126, "count": 3, "type": "VEC3"},
        {"bufferView": bv_nrm, "componentType": 5126, "count": 3, "type": "VEC3"},
        {"bufferView": bv_uv, "componentType": 5126, "count": 3, "type": "VEC2"},
        {"bufferView": bv_joints, "componentType": 5123, "count": 3, "type": "VEC4"},
        {"bufferView": bv_weights, "componentType": 5126, "count": 3, "type": "VEC4"},
        {"bufferView": bv_tail, "componentType": 5126, "count": 3, "type": "VEC3"},
    ]
    if include_skin:
        attrs["JOINTS_0"] = 3
        attrs["WEIGHTS_0"] = 4

    gltf: dict = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": offset}],
        "bufferViews": bvs,
        "accessors": accessors,
        "materials": [{"name": "hero_mat", "pbrMetallicRoughness": mat_pbr}],
        "meshes": [{"name": "hero_mesh", "primitives": [{"attributes": attrs, "material": 0}]}],
        "nodes": [{"name": "hero_node", "mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    if images:
        gltf["images"] = images
    if textures:
        gltf["textures"] = textures
    if include_skin:
        gltf["nodes"].append({"name": "hips"})
        gltf["nodes"][0]["skin"] = 0
        gltf["skins"] = [{"joints": [1]}]

    bin_blob = b"".join(p for p, _ in chunks)
    json_blob = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    total = 12 + 8 + len(json_blob) + 8 + len(bin_blob)
    raw = (
        struct.pack("<III", pc.GLB_MAGIC, 2, total)
        + struct.pack("<II", len(json_blob), pc.CHUNK_JSON)
        + json_blob
        + struct.pack("<II", len(bin_blob), pc.CHUNK_BIN)
        + bin_blob
    )
    out_path.write_bytes(raw)
    return {
        "POSITION": pos.tobytes(),
        "NORMAL": nrm.tobytes(),
        "TEXCOORD_0": uv.tobytes(),
        "JOINTS_0": joints.tobytes(),
        "WEIGHTS_0": weights.tobytes(),
        "COLOR_0": tail.tobytes(),
    }


def _extract_attr_bytes(gltf: dict, bin_bytes: bytes, attr_name: str) -> bytes:
    acc_idx = gltf["meshes"][0]["primitives"][0]["attributes"][attr_name]
    bv_idx = gltf["accessors"][acc_idx]["bufferView"]
    bv = gltf["bufferViews"][bv_idx]
    off = int(bv.get("byteOffset", 0))
    length = int(bv["byteLength"])
    return bin_bytes[off : off + length]


def _extract_mr_rgb(gltf: dict, bin_bytes: bytes) -> np.ndarray:
    bv_idx = gltf["images"][0]["bufferView"]
    bv = gltf["bufferViews"][bv_idx]
    off = int(bv.get("byteOffset", 0))
    length = int(bv["byteLength"])
    return np.array(Image.open(io.BytesIO(bin_bytes[off : off + length])).convert("RGB"))


def _run_cli(args: list[str], *, optimize: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable]
    if optimize:
        cmd.append("-O")
    cmd.extend([str(SCRIPT), *args])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120)


def test_source_ascii_hygiene_and_banned_words() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert all(ord(ch) < 128 for ch in text)
    assert "\r" not in text
    lowered = text.lower()
    for term in BANNED_WORDS:
        assert term not in lowered, f"banned term found: {term}"
    assert "import bpy" not in lowered
    assert "import trimesh" not in lowered
    assert "import nvdiffrast" not in lowered
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Assert):
            rendered = ast.unparse(node)
            assert "ANDON" not in rendered, f"ANDON written as a deletable assert: {rendered}"


def test_calibrate_lifts_dielectric_preserves_metal_ao_and_geometry(tmp_path: Path) -> None:
    # 32x32 map: left half dielectric glossy (varying G), right half metal (B=200)
    rgb = np.zeros((32, 32, 3), dtype=np.uint8)
    rgb[:, :, 0] = np.arange(32, dtype=np.uint8)[None, :] * 7  # AO channel R
    grad = np.linspace(20, 120, 32, dtype=np.uint8)[:, None]
    rgb[:, :16, 1] = grad  # glossy dielectric roughness
    rgb[:, :16, 2] = 10  # non-metal (B < 0.25)
    rgb[:, 16:, 1] = grad // 2  # metal roughness
    rgb[:, 16:, 2] = 200  # metal (B >= 0.45)

    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    orig_attrs = _build_test_glb(in_glb, rgb)

    report = pc.calibrate_glb(in_glb, out_glb, preset="auto_character")
    assert report["after"]["p50_roughness"] > report["before"]["p50_roughness"]
    assert report["after"]["std_g"] > 0.01
    assert report["after"]["lifted_frac"] > 0.0
    assert report["after"]["metallic_frac"] == report["before"]["metallic_frac"]

    out_gltf, out_bin = pc.read_glb(out_glb)
    out_rgb = _extract_mr_rgb(out_gltf, out_bin)
    # AO (R) and metallic (B) stay bit-identical everywhere.
    assert np.array_equal(out_rgb[:, :, 0], rgb[:, :, 0])
    assert np.array_equal(out_rgb[:, :, 2], rgb[:, :, 2])
    # Metal half roughness stays bit-identical.
    assert np.array_equal(out_rgb[:, 16:, 1], rgb[:, 16:, 1])
    # Dielectric half roughness is lifted.
    assert np.all(out_rgb[:, :16, 1] >= rgb[:, :16, 1])
    assert np.mean(out_rgb[:, :16, 1]) > np.mean(rgb[:, :16, 1]) + 40

    # All geometry/skinning/trailing attribute bytes stay untouched.
    for attr_name, expected in orig_attrs.items():
        assert _extract_attr_bytes(out_gltf, out_bin, attr_name) == expected
    assert out_gltf["skins"] == [{"joints": [1]}]
    assert len(out_gltf["nodes"]) == 2


def test_presets_and_dry_run_cli(tmp_path: Path) -> None:
    rgb = np.zeros((16, 16, 3), dtype=np.uint8)
    rgb[:, :, 0] = 255
    rgb[:, :, 1] = np.linspace(30, 140, 16, dtype=np.uint8)[:, None]
    rgb[:, :, 2] = 0

    in_glb = tmp_path / "char.glb"
    out_glb = tmp_path / "char_cal.glb"
    rep_json = tmp_path / "report.json"
    _build_test_glb(in_glb, rgb)

    proc = _run_cli(
        [
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--preset",
            "skin_hair_matte",
            "--dry-run",
            "--json-out",
            str(rep_json),
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert not out_glb.exists()
    data = json.loads(rep_json.read_text(encoding="utf-8"))
    assert data["dry_run"] is True
    assert data["preset"] == "skin_hair_matte"
    assert data["min_roughness"] == 0.62
    assert data["after"]["p10_roughness"] >= 0.62


def test_missing_mr_texture_halts_under_optimize(tmp_path: Path) -> None:
    rgb = np.zeros((8, 8, 3), dtype=np.uint8)
    no_mr = tmp_path / "no_mr.glb"
    _build_test_glb(no_mr, rgb, include_mr=False)

    proc = _run_cli(["--glb", str(no_mr), "--out", str(tmp_path / "o.glb")], optimize=True)
    assert proc.returncode != 0
    assert "ANDON:" in proc.stderr


def test_constant_roughness_halts_with_andon(tmp_path: Path) -> None:
    flat = np.full((8, 8, 3), 80, dtype=np.uint8)
    flat[:, :, 2] = 0
    with pytest.raises(SystemExit) as exc:
        pc.calibrate_mr_array(flat, min_roughness=0.52, gamma=0.85)
    assert "ANDON:" in str(exc.value)
