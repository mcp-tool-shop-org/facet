"""Tests for tools/albedo_delight.py (T123 / Sprint 78)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "albedo_delight.py"
sys.path.insert(0, str(REPO_ROOT / "tools"))

import albedo_delight  # noqa: E402


def _make_png_bytes(arr: np.ndarray, mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr, mode=mode).save(buf, format="PNG")
    return buf.getvalue()


def _build_test_glb(
    out_path: Path,
    base_color_png: bytes,
    mr_png: bytes | None = None,
) -> dict[str, bytes]:
    pos_bytes = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        dtype="<f4",
    ).tobytes()
    uv_bytes = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype="<f4").tobytes()
    idx_bytes = np.array([0, 1, 2], dtype="<u2").tobytes()

    bin_buf = bytearray()
    views = []

    def add_view(data: bytes) -> int:
        pad = (4 - (len(bin_buf) % 4)) % 4
        if pad:
            bin_buf.extend(b"\x00" * pad)
        off = len(bin_buf)
        bin_buf.extend(data)
        bv_idx = len(views)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(data)})
        return bv_idx

    bv_pos = add_view(pos_bytes)
    bv_uv = add_view(uv_bytes)
    bv_idx = add_view(idx_bytes)
    bv_bc = add_view(base_color_png)

    images = [{"bufferView": bv_bc, "mimeType": "image/png"}]
    textures = [{"source": 0}]
    pbr: dict[str, object] = {
        "baseColorTexture": {"index": 0},
        "metallicFactor": 1.0,
        "roughnessFactor": 1.0,
    }
    if mr_png is not None:
        bv_mr = add_view(mr_png)
        images.append({"bufferView": bv_mr, "mimeType": "image/png"})
        textures.append({"source": 1})
        pbr["metallicRoughnessTexture"] = {"index": 1}

    js_doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_buf)}],
        "bufferViews": views,
        "accessors": [
            {"bufferView": bv_pos, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": bv_uv, "componentType": 5126, "count": 3, "type": "VEC2"},
            {"bufferView": bv_idx, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "images": images,
        "textures": textures,
        "materials": [{"name": "hero_mat", "pbrMetallicRoughness": pbr}],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                        "indices": 2,
                        "material": 0,
                    }
                ]
            }
        ],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    albedo_delight.write_glb(out_path, js_doc, bytes(bin_buf))
    return {"pos": pos_bytes, "uv": uv_bytes, "idx": idx_bytes}


def _extract_image_array(glb_path: Path, img_idx: int) -> np.ndarray:
    js_doc, bin_bytes = albedo_delight.read_glb(glb_path)
    img_def = js_doc["images"][img_idx]
    bv = js_doc["bufferViews"][img_def["bufferView"]]
    blob = bin_bytes[bv["byteOffset"] : bv["byteOffset"] + bv["byteLength"]]
    img = Image.open(io.BytesIO(blob))
    return np.array(img)


def _synthetic_lit_albedo(size: int = 128) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size]
    # Low-frequency shading gradient across texture.
    grad = 0.25 + 0.55 * (x / float(size - 1))
    # High-frequency micro-detail checkerboard.
    detail = ((x // 2 + y // 2) % 2).astype(np.float64) * 0.08 - 0.04
    base = np.clip(grad + detail, 0.02, 0.99)
    # Clipped specular hotspot.
    dist2 = (x - size * 0.25) ** 2 + (y - size * 0.25) ** 2
    spec = np.where(dist2 < 16, 1.0, 0.0)
    rgb = np.stack([base, base * 0.9, base * 0.8], axis=-1)
    rgb = np.maximum(rgb, spec[..., None])
    return np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)


def test_delight_flattens_low_freq_and_rolls_highlights() -> None:
    src = _synthetic_lit_albedo(128)
    out, ao_field, stats = albedo_delight.delight_rgb_array(
        src,
        sigma_frac=0.06,
        strength=0.85,
        highlight_knee=0.78,
    )
    if out.shape != src.shape or out.dtype != np.uint8:
        raise ValueError("unexpected output shape or dtype")
    if ao_field.shape != (128, 128):
        raise ValueError("unexpected AO field shape")
    if stats["low_freq_std_after"] >= stats["low_freq_std_before"]:
        raise ValueError("expected low-frequency shading variance to decrease")
    if stats["highlight_pixels_rolled"] <= 0:
        raise ValueError("expected specular hotspot pixels to roll off")


def test_glb_rewrite_preserves_geometry_and_bakes_mr_ao(tmp_path: Path) -> None:
    bc = _synthetic_lit_albedo(64)
    mr = np.zeros((64, 64, 3), dtype=np.uint8)
    mr[..., 0] = 255  # old R
    mr[..., 1] = 173  # roughness G
    mr[..., 2] = 42   # metallic B

    in_glb = tmp_path / "in.glb"
    out_glb = tmp_path / "out.glb"
    rep_path = tmp_path / "report.json"
    orig_bufs = _build_test_glb(in_glb, _make_png_bytes(bc), _make_png_bytes(mr))

    proc = subprocess.run(
        [
            sys.executable,
            str(TOOL_PATH),
            "--glb",
            str(in_glb),
            "--out",
            str(out_glb),
            "--preset",
            "auto_character",
            "--bake-ao-channel",
            "--pack-ao-in-mr-r",
            "--json-out",
            str(rep_path),
        ],
        check=True,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=120
    )
    if proc.returncode != 0:
        raise ValueError("non-zero exit code")
    report = json.loads(rep_path.read_text(encoding="utf-8"))
    if report["materials_processed"] != 1:
        raise ValueError("expected 1 material processed")

    js_out, bin_out = albedo_delight.read_glb(out_glb)
    # Untouched geometry bufferViews remain byte-identical.
    bv0 = js_out["bufferViews"][0]
    bv1 = js_out["bufferViews"][1]
    bv2 = js_out["bufferViews"][2]
    if bin_out[bv0["byteOffset"] : bv0["byteOffset"] + bv0["byteLength"]] != orig_bufs["pos"]:
        raise ValueError("POSITION bytes mutated")
    if bin_out[bv1["byteOffset"] : bv1["byteOffset"] + bv1["byteLength"]] != orig_bufs["uv"]:
        raise ValueError("TEXCOORD_0 bytes mutated")
    if bin_out[bv2["byteOffset"] : bv2["byteOffset"] + bv2["byteLength"]] != orig_bufs["idx"]:
        raise ValueError("indices bytes mutated")

    # Verify metallic (B) and roughness (G) channels are untouched while R holds AO.
    mat = js_out["materials"][0]
    mr_tex_idx = mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"]
    mr_img_idx = js_out["textures"][mr_tex_idx]["source"]
    mr_out = _extract_image_array(out_glb, mr_img_idx)
    if not np.all(mr_out[..., 1] == 173):
        raise ValueError("roughness G channel was modified")
    if not np.all(mr_out[..., 2] == 42):
        raise ValueError("metallic B channel was modified")
    if int(np.min(mr_out[..., 0])) >= 250:
        raise ValueError("AO was not packed into R channel")
    if mat["occlusionTexture"]["index"] != mr_tex_idx:
        raise ValueError("occlusionTexture did not point to packed MR texture")


def test_dry_run_and_occlusion_texture_mode(tmp_path: Path) -> None:
    bc = _synthetic_lit_albedo(64)
    in_glb = tmp_path / "in.glb"
    dry_out = tmp_path / "should_not_exist.glb"
    ao_out = tmp_path / "ao_out.glb"
    _build_test_glb(in_glb, _make_png_bytes(bc), mr_png=None)

    report_dry = albedo_delight.process_glb(
        in_path=in_glb,
        out_path=dry_out,
        preset="gentle",
        dry_run=True,
    )
    if dry_out.exists():
        raise ValueError("dry_run must not write output GLB")
    if report_dry["materials_processed"] != 1:
        raise ValueError("expected 1 material in dry_run")

    albedo_delight.process_glb(
        in_path=in_glb,
        out_path=ao_out,
        preset="aggressive",
        bake_ao_channel=True,
        dry_run=False,
    )
    js_out, _ = albedo_delight.read_glb(ao_out)
    occ = js_out["materials"][0].get("occlusionTexture")
    if not isinstance(occ, dict) or "index" not in occ:
        raise ValueError("expected occlusionTexture reference in output GLB")


def test_malformed_glb_raises_andon(tmp_path: Path) -> None:
    bad = tmp_path / "bad.glb"
    bad.write_bytes(b"NOT_A_GLB_123456")
    try:
        albedo_delight.read_glb(bad)
    except SystemExit as exc:
        if "ANDON:" not in str(exc):
            raise ValueError(f"missing ANDON prefix: {exc}") from exc
    else:
        raise ValueError("expected SystemExit on malformed GLB")


def test_ext_texture_webp_source_preserved(tmp_path: Path) -> None:
    bc = _synthetic_lit_albedo(32)
    buf = io.BytesIO()
    Image.fromarray(bc, mode="RGB").save(buf, format="WEBP", lossless=True)
    webp_bytes = buf.getvalue()

    in_glb = tmp_path / "webp_in.glb"
    out_glb = tmp_path / "webp_out.glb"
    _build_test_glb(in_glb, webp_bytes, mr_png=None)
    js_doc, bin_b = albedo_delight.read_glb(in_glb)
    js_doc["images"][0]["mimeType"] = "image/webp"
    src_idx = js_doc["textures"][0].pop("source")
    js_doc["textures"][0]["extensions"] = {"EXT_texture_webp": {"source": src_idx}}
    js_doc["extensionsUsed"] = ["EXT_texture_webp"]
    albedo_delight.write_glb(in_glb, js_doc, bin_b)

    rep = albedo_delight.process_glb(in_path=in_glb, out_path=out_glb, preset="auto_character")
    if rep["materials_processed"] != 1:
        raise ValueError("expected 1 WebP material processed")
    js_out, _ = albedo_delight.read_glb(out_glb)
    new_tex_idx = js_out["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    ext = (js_out["textures"][new_tex_idx].get("extensions") or {}).get("EXT_texture_webp")
    if not isinstance(ext, dict) or "source" not in ext:
        raise ValueError("expected EXT_texture_webp source on output texture")
