"""Tests for tools/rigid_armor_weights.py (T124 / Sprint 79)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "rigid_armor_weights.py"
sys.path.insert(0, str(REPO_ROOT / "tools"))

import rigid_armor_weights as raw  # noqa: E402


def _make_mr_png(width: int = 32, height: int = 32) -> bytes:
    """Left half metallic (B=230), right half cloth (B=15)."""
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[..., 1] = 128
    arr[:, : width // 2, 2] = 230
    arr[:, width // 2 :, 2] = 15
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _build_skinned_grid_glb(out_path: Path, nx: int = 6, ny: int = 6) -> dict[str, bytes]:
    """Two disconnected grids in one primitive: left plate (metallic), right cloth."""
    positions: list[list[float]] = []
    uvs: list[list[float]] = []
    joints: list[list[int]] = []
    weights: list[list[float]] = []
    indices: list[int] = []

    def add_grid(x_off: float, u_start: float, u_end: float, dom_joint: int) -> None:
        base = len(positions)
        for j in range(ny):
            for i in range(nx):
                tx = i / float(nx - 1)
                ty = j / float(ny - 1)
                positions.append([x_off + tx, ty, 0.0])
                uvs.append([u_start + tx * (u_end - u_start), ty])
                if i < nx - 1:
                    joints.append([dom_joint, dom_joint + 1, 0, 0])
                    weights.append([0.75, 0.25, 0.0, 0.0])
                else:
                    joints.append([dom_joint + 1, dom_joint, 0, 0])
                    weights.append([0.65, 0.35, 0.0, 0.0])
        for j in range(ny - 1):
            for i in range(nx - 1):
                a = base + j * nx + i
                b = a + 1
                c = a + nx
                d = c + 1
                indices.extend([a, b, c, b, d, c])

    # Metallic plate (36 verts, UV x in [0.05, 0.40]).
    add_grid(0.0, 0.05, 0.40, dom_joint=1)
    # Non-metallic cloth (36 verts, UV x in [0.60, 0.95]).
    add_grid(3.0, 0.60, 0.95, dom_joint=2)

    pos_b = np.array(positions, dtype="<f4").tobytes()
    uv_b = np.array(uvs, dtype="<f4").tobytes()
    j_b = np.array(joints, dtype="<u1").tobytes()
    w_b = np.array(weights, dtype="<f4").tobytes()
    idx_b = np.array(indices, dtype="<u2").tobytes()
    mr_b = _make_mr_png()

    bin_buf = bytearray()
    views = []

    def add_view(data: bytes) -> int:
        pad = (4 - (len(bin_buf) % 4)) % 4
        if pad:
            bin_buf.extend(b"\x00" * pad)
        off = len(bin_buf)
        bin_buf.extend(data)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(data)})
        return len(views) - 1

    bv_pos = add_view(pos_b)
    bv_uv = add_view(uv_b)
    bv_j = add_view(j_b)
    bv_w = add_view(w_b)
    bv_idx = add_view(idx_b)
    bv_mr = add_view(mr_b)

    vc = len(positions)
    ic = len(indices)
    js_doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_buf)}],
        "bufferViews": views,
        "accessors": [
            {"bufferView": bv_pos, "componentType": 5126, "count": vc, "type": "VEC3"},
            {"bufferView": bv_uv, "componentType": 5126, "count": vc, "type": "VEC2"},
            {"bufferView": bv_j, "componentType": 5121, "count": vc, "type": "VEC4"},
            {"bufferView": bv_w, "componentType": 5126, "count": vc, "type": "VEC4"},
            {"bufferView": bv_idx, "componentType": 5123, "count": ic, "type": "SCALAR"},
        ],
        "images": [{"bufferView": bv_mr, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [
            {
                "name": "armor_mat",
                "pbrMetallicRoughness": {
                    "metallicFactor": 1.0,
                    "metallicRoughnessTexture": {"index": 0},
                },
            }
        ],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 0,
                            "TEXCOORD_0": 1,
                            "JOINTS_0": 2,
                            "WEIGHTS_0": 3,
                        },
                        "indices": 4,
                        "material": 0,
                    }
                ]
            }
        ],
        "skins": [{"joints": [0, 1, 2, 3]}],
        "nodes": [{"name": "root"}, {"name": "pauldron"}, {"name": "cloth"}, {"name": "end"}, {"mesh": 0, "skin": 0}],
        "scenes": [{"nodes": [0, 4]}],
        "scene": 0,
    }
    raw.write_glb(out_path, js_doc, bytes(bin_buf))
    return {"pos": pos_b, "uv": uv_b, "idx": idx_b, "mr": mr_b, "w": w_b}


def test_dominant_mode_locks_metallic_only(tmp_path: Path) -> None:
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    rep_path = tmp_path / "rep.json"
    orig = _build_skinned_grid_glb(in_glb)

    proc = subprocess.run(
        [
            sys.executable,
            str(TOOL_PATH),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--mode",
            "dominant",
            "--metal-threshold",
            "0.55",
            "--min-island-verts",
            "24",
            "--json-out",
            str(rep_path),
        ],
        check=True,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=120
    )
    if proc.returncode != 0:
        raise ValueError("non-zero CLI exit")
    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    if rep["total_islands_locked"] != 1 or rep["total_vertices_locked"] != 36:
        raise ValueError(f"unexpected lock counts: {rep}")

    js_out, bin_out = raw.read_glb(out_glb)
    # Verify untouched geometry and MR texture bufferViews are byte-identical.
    for bv_i, buf_label in ((0, "pos"), (1, "uv"), (4, "idx"), (5, "mr")):
        bv = js_out["bufferViews"][bv_i]
        if bin_out[bv["byteOffset"] : bv["byteOffset"] + bv["byteLength"]] != orig[buf_label]:
            raise ValueError(f"bufferView {bv_i} mutated")

    attrs = js_out["meshes"][0]["primitives"][0]["attributes"]
    j_out, j_comp, _ = raw._read_accessor(js_out, bin_out, attrs["JOINTS_0"])
    w_out, w_comp, _ = raw._read_accessor(js_out, bin_out, attrs["WEIGHTS_0"])
    if j_comp != 5121 or w_comp != 5126:
        raise ValueError("component types were not preserved")

    # Metallic plate (verts 0..35) locked 100% to dominant joint 1.
    if not np.all(j_out[:36, 0] == 1) or not np.allclose(w_out[:36, 0], 1.0):
        raise ValueError("metallic island was not locked to dominant joint")
    # Non-metallic cloth (verts 36..71) untouched.
    w_orig = np.frombuffer(orig["w"], dtype="<f4").reshape((-1, 4))
    if not np.allclose(w_out[36:], w_orig[36:]):
        raise ValueError("non-metallic cloth weights were modified")


def test_shoulder_blend_feathers_border(tmp_path: Path) -> None:
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    _build_skinned_grid_glb(in_glb)

    rep = raw.process_glb(
        in_path=in_glb,
        out_path=out_glb,
        mode="shoulder_blend",
        metal_threshold=0.55,
        min_island_verts=24,
        blend_ring=1,
        border_alpha=0.35,
    )
    if rep["total_islands_locked"] != 1:
        raise ValueError("expected 1 metallic island")
    js_out, bin_out = raw.read_glb(out_glb)
    attrs = js_out["meshes"][0]["primitives"][0]["attributes"]
    w_out, _, _ = raw._read_accessor(js_out, bin_out, attrs["WEIGHTS_0"])
    sums = w_out.sum(axis=1)
    if float(np.max(np.abs(sums - 1.0))) > 1e-5:
        raise ValueError("weights are not normalized")


def test_dry_run_skips_output(tmp_path: Path) -> None:
    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "never.glb"
    _build_skinned_grid_glb(in_glb)

    rep = raw.process_glb(
        in_path=in_glb,
        out_path=out_glb,
        mode="dominant",
        dry_run=True,
    )
    if out_glb.exists():
        raise ValueError("dry_run must not write output GLB")
    if rep["total_vertices_locked"] != 36:
        raise ValueError("expected 36 vertices reported in dry_run")
