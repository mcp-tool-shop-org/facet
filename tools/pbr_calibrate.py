#!/usr/bin/env python3
"""Calibrate dielectric roughness in glTF 2.0 GLB metallicRoughnessTexture maps.

Pure Python + struct + json + numpy with lazy Pillow import.
Zero bpy, trimesh, or nvdiffrast imports. All refusals raise SystemExit("ANDON: ...").
"""

from __future__ import annotations

import argparse
import io
import json
import struct
import sys
from pathlib import Path
from typing import Any

import numpy as np

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

METAL_LO = 0.25
METAL_HI = 0.45
MIN_STD_G = 0.01

PRESETS: dict[str, dict[str, float]] = {
    "auto_character": {"min_roughness": 0.52, "gamma": 0.85},
    "skin_hair_matte": {"min_roughness": 0.62, "gamma": 0.80},
    "leather_armor": {"min_roughness": 0.42, "gamma": 0.90},
    "metal_preserve": {"min_roughness": 0.35, "gamma": 0.95},
}


def _import_pil() -> Any:
    try:
        from PIL import Image
    except ImportError as exc:
        raise SystemExit(f"ANDON: Pillow is required for image calibration: {exc}") from exc
    return Image


def read_glb(path: str | Path) -> tuple[dict[str, Any], bytes]:
    """Read and validate a glTF 2.0 binary GLB file into (json_obj, bin_bytes)."""
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"ANDON: GLB file not found: {p}")
    raw = p.read_bytes()
    if len(raw) < 12:
        raise SystemExit(f"ANDON: GLB is truncated ({len(raw)} bytes < 12): {p}")
    magic, version, length = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise SystemExit(f"ANDON: invalid GLB magic {hex(magic)} in {p}")
    if version != 2:
        raise SystemExit(f"ANDON: unsupported glTF version {version} (expected 2) in {p}")
    if length > len(raw):
        raise SystemExit(f"ANDON: GLB header length {length} exceeds file size {len(raw)} in {p}")

    offset = 12
    end = min(length, len(raw))
    gltf_obj: dict[str, Any] | None = None
    bin_bytes: bytes = b""
    while offset < end:
        if offset + 8 > end:
            raise SystemExit(f"ANDON: truncated GLB chunk header at offset {offset} in {p}")
        clen, ctype = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + clen > end:
            raise SystemExit(f"ANDON: truncated GLB chunk body at offset {offset} in {p}")
        payload = raw[offset : offset + clen]
        offset += clen
        if ctype == CHUNK_JSON:
            try:
                parsed = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SystemExit(f"ANDON: invalid GLB JSON chunk in {p}: {exc}") from exc
            if not isinstance(parsed, dict):
                raise SystemExit(f"ANDON: GLB JSON root must be an object in {p}")
            gltf_obj = parsed
        elif ctype == CHUNK_BIN:
            bin_bytes = payload

    if gltf_obj is None:
        raise SystemExit(f"ANDON: GLB has no JSON chunk: {p}")
    return gltf_obj, bin_bytes


def write_glb(path: str | Path, gltf_obj: dict[str, Any], bin_bytes: bytes) -> None:
    """Write a glTF 2.0 binary GLB with 4-byte 0x20 JSON and 0x00 BIN padding."""
    json_raw = json.dumps(gltf_obj, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    j_pad = (4 - (len(json_raw) % 4)) % 4
    if j_pad:
        json_raw = json_raw + (b" " * j_pad)
    b_pad = (4 - (len(bin_bytes) % 4)) % 4
    padded_bin = bin_bytes + (b"\x00" * b_pad) if b_pad else bin_bytes

    # Update buffer[0].byteLength if present so glTF consumers see exact chunk size.
    buffers = gltf_obj.get("buffers")
    if isinstance(buffers, list) and buffers and isinstance(buffers[0], dict):
        buffers[0]["byteLength"] = len(padded_bin)
        json_raw = json.dumps(gltf_obj, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        j_pad = (4 - (len(json_raw) % 4)) % 4
        if j_pad:
            json_raw = json_raw + (b" " * j_pad)

    total_len = 12 + 8 + len(json_raw) + (8 + len(padded_bin) if padded_bin else 0)
    parts = [
        struct.pack("<III", GLB_MAGIC, 2, total_len),
        struct.pack("<II", len(json_raw), CHUNK_JSON),
        json_raw,
    ]
    if padded_bin:
        parts.append(struct.pack("<II", len(padded_bin), CHUNK_BIN))
        parts.append(padded_bin)
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"".join(parts))


def _find_mr_image_indices(gltf_obj: dict[str, Any]) -> list[int]:
    materials = gltf_obj.get("materials") or []
    textures = gltf_obj.get("textures") or []
    images = gltf_obj.get("images") or []
    seen: list[int] = []
    for mat in materials:
        if not isinstance(mat, dict):
            continue
        pbr = mat.get("pbrMetallicRoughness")
        if not isinstance(pbr, dict):
            continue
        mr = pbr.get("metallicRoughnessTexture")
        if not isinstance(mr, dict):
            continue
        tex_idx = mr.get("index")
        if not isinstance(tex_idx, int) or tex_idx < 0 or tex_idx >= len(textures):
            raise SystemExit(f"ANDON: invalid metallicRoughnessTexture index {tex_idx!r}")
        src_idx = textures[tex_idx].get("source")
        if not isinstance(src_idx, int) or src_idx < 0 or src_idx >= len(images):
            raise SystemExit(f"ANDON: invalid texture source image index {src_idx!r}")
        if src_idx not in seen:
            seen.append(src_idx)
    if not seen:
        raise SystemExit("ANDON: GLB contains no pbrMetallicRoughness.metallicRoughnessTexture")
    return seen


def _measure_mr_stats(rgb: np.ndarray, *, ref_g: np.ndarray | None = None) -> dict[str, float]:
    g = rgb[:, :, 1].astype(np.float64) / 255.0
    b = rgb[:, :, 2].astype(np.float64) / 255.0
    metallic_frac = float(np.mean(b >= METAL_HI))
    stats: dict[str, float] = {
        "p10_roughness": round(float(np.percentile(g, 10)), 6),
        "p50_roughness": round(float(np.percentile(g, 50)), 6),
        "p90_roughness": round(float(np.percentile(g, 90)), 6),
        "std_g": round(float(np.std(g)), 6),
        "std_b": round(float(np.std(b)), 6),
        "metallic_frac": round(metallic_frac, 6),
    }
    if ref_g is not None:
        stats["lifted_frac"] = round(float(np.mean((g - ref_g) > (0.5 / 255.0))), 6)
    else:
        stats["lifted_frac"] = 0.0
    return stats


def calibrate_mr_array(
    arr: np.ndarray,
    *,
    min_roughness: float,
    gamma: float,
) -> tuple[np.ndarray, dict[str, float], dict[str, float]]:
    """Lift overly glossy dielectric texels while keeping AO (R) and metal (B>=0.45) intact."""
    if arr.ndim != 3 or arr.shape[2] < 3:
        raise SystemExit("ANDON: metallicRoughnessTexture must have at least 3 channels (RGB/RGBA)")
    if not (0.0 <= min_roughness <= 0.99):
        raise SystemExit(f"ANDON: min_roughness out of range [0.0, 0.99]: {min_roughness}")
    if not (0.1 <= gamma <= 3.0):
        raise SystemExit(f"ANDON: gamma out of range [0.1, 3.0]: {gamma}")

    out = arr.copy()
    r_in = arr[:, :, 1].astype(np.float64) / 255.0
    metal = arr[:, :, 2].astype(np.float64) / 255.0
    before = _measure_mr_stats(arr[:, :, :3])

    # Smooth dielectric blend weight: 1.0 for B < 0.25, 0.0 for B >= 0.45.
    t = np.clip((METAL_HI - metal) / (METAL_HI - METAL_LO), 0.0, 1.0)
    blend = t * t * (3.0 - 2.0 * t)

    r_lifted = min_roughness + (1.0 - min_roughness) * np.power(np.clip(r_in, 0.0, 1.0), gamma)
    r_target = np.maximum(r_in, r_lifted)
    r_out = r_in + blend * (r_target - r_in)

    # Preserve micro-variation when input roughness is non-constant or falls below std_g floor.
    if float(np.std(r_out)) <= MIN_STD_G and float(np.std(r_in)) > MIN_STD_G:
        span = float(np.percentile(r_in, 95) - np.percentile(r_in, 5))
        if span > 1e-6:
            centered = (r_in - float(np.mean(r_in))) / span
            r_out = np.clip(r_out + blend * centered * 0.06, 0.0, 1.0)
    if float(np.std(r_out)) <= MIN_STD_G:
        raise SystemExit(
            f"ANDON: calibrated roughness collapsed to near-constant std_g={float(np.std(r_out)):.6f}"
        )

    out_u8 = np.rint(np.clip(r_out, 0.0, 1.0) * 255.0).astype(np.uint8)
    # Force exact preservation on hard metallic texels (B >= 0.45).
    hard_metal = metal >= METAL_HI
    out[:, :, 1] = np.where(hard_metal, arr[:, :, 1], out_u8)
    # R (AO), B (metallic), and optional A remain bit-identical.
    after = _measure_mr_stats(out[:, :, :3], ref_g=r_in)
    return out, before, after


def _replace_buffer_view_bytes(
    gltf_obj: dict[str, Any],
    bin_bytes: bytes,
    bv_idx: int,
    new_payload: bytes,
) -> bytes:
    """Replace one bufferView slice inside BIN and shift downstream offsets cleanly."""
    bviews = gltf_obj.get("bufferViews") or []
    if bv_idx < 0 or bv_idx >= len(bviews):
        raise SystemExit(f"ANDON: bufferView index out of range: {bv_idx}")
    bv = bviews[bv_idx]
    if int(bv.get("buffer", 0)) != 0:
        raise SystemExit(f"ANDON: bufferView {bv_idx} targets non-zero buffer")

    old_off = int(bv.get("byteOffset", 0))
    old_len = int(bv.get("byteLength", 0))
    if old_off < 0 or old_off + old_len > len(bin_bytes):
        raise SystemExit(f"ANDON: bufferView {bv_idx} bounds exceed BIN chunk size")

    # Preserve 4-byte alignment for every subsequent bufferView.
    pad = (4 - (len(new_payload) % 4)) % 4
    padded_new = new_payload + (b"\x00" * pad)
    old_pad = (4 - (old_len % 4)) % 4
    old_span = old_len + old_pad
    if old_off + old_span > len(bin_bytes):
        old_span = len(bin_bytes) - old_off

    delta = len(padded_new) - old_span
    new_bin = bin_bytes[:old_off] + padded_new + bin_bytes[old_off + old_span :]
    bv["byteLength"] = len(new_payload)
    if delta != 0:
        for idx, other in enumerate(bviews):
            if idx == bv_idx or int(other.get("buffer", 0)) != 0:
                continue
            other_off = int(other.get("byteOffset", 0))
            if other_off >= old_off + old_len:
                other["byteOffset"] = other_off + delta
    return new_bin


def calibrate_glb(
    in_glb: str | Path,
    out_glb: str | Path,
    *,
    preset: str = "auto_character",
    min_roughness: float | None = None,
    gamma: float | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Calibrate metallicRoughnessTexture maps in a GLB and return a JSON report."""
    if preset not in PRESETS:
        known = ", ".join(sorted(PRESETS))
        raise SystemExit(f"ANDON: unknown preset '{preset}'; expected one of: {known}")
    eff_min_rough = PRESETS[preset]["min_roughness"] if min_roughness is None else float(min_roughness)
    eff_gamma = PRESETS[preset]["gamma"] if gamma is None else float(gamma)

    Image = _import_pil()
    gltf_obj, bin_bytes = read_glb(in_glb)
    updated_gltf = json.loads(json.dumps(gltf_obj))
    updated_bin = bin_bytes
    mr_indices = _find_mr_image_indices(updated_gltf)
    images = updated_gltf.get("images") or []
    bviews = updated_gltf.get("bufferViews") or []

    image_reports: list[dict[str, Any]] = []
    for img_idx in mr_indices:
        img_meta = images[img_idx]
        bv_idx = img_meta.get("bufferView")
        if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(bviews):
            raise SystemExit(f"ANDON: image {img_idx} has invalid bufferView {bv_idx!r}")
        bv = bviews[bv_idx]
        off = int(bv.get("byteOffset", 0))
        length = int(bv.get("byteLength", 0))
        raw_img = updated_bin[off : off + length]

        pil_img = Image.open(io.BytesIO(raw_img))
        orig_mode = pil_img.mode
        arr = np.array(pil_img.convert("RGBA" if "A" in orig_mode else "RGB"))
        cal_arr, before, after = calibrate_mr_array(
            arr,
            min_roughness=eff_min_rough,
            gamma=eff_gamma,
        )

        buf = io.BytesIO()
        Image.fromarray(cal_arr).save(buf, format="PNG")
        new_png = buf.getvalue()
        img_meta["mimeType"] = "image/png"
        updated_bin = _replace_buffer_view_bytes(updated_gltf, updated_bin, bv_idx, new_png)

        image_reports.append(
            {
                "image_index": img_idx,
                "buffer_view": bv_idx,
                "width": int(arr.shape[1]),
                "height": int(arr.shape[0]),
                "before": before,
                "after": after,
            }
        )

    if not dry_run:
        write_glb(out_glb, updated_gltf, updated_bin)

    primary = image_reports[0]
    return {
        "in_glb": str(in_glb),
        "out_glb": str(out_glb),
        "dry_run": bool(dry_run),
        "preset": preset,
        "min_roughness": eff_min_rough,
        "gamma": eff_gamma,
        "image_count": len(image_reports),
        "before": primary["before"],
        "after": primary["after"],
        "images": image_reports,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calibrate dielectric roughness in glTF 2.0 GLB metallicRoughnessTexture maps."
    )
    parser.add_argument("--glb", required=True, help="Input GLB file path.")
    parser.add_argument("--out", required=True, help="Output calibrated GLB file path.")
    parser.add_argument(
        "--preset",
        default="auto_character",
        choices=sorted(PRESETS),
        help="Calibration preset.",
    )
    parser.add_argument("--min-roughness", type=float, default=None, help="Override preset floor roughness.")
    parser.add_argument("--gamma", type=float, default=None, help="Override preset gamma exponent.")
    parser.add_argument("--dry-run", action="store_true", help="Compute stats without writing output GLB.")
    parser.add_argument("--json-out", default=None, help="Optional JSON report output path.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = calibrate_glb(
        args.glb,
        args.out,
        preset=args.preset,
        min_roughness=args.min_roughness,
        gamma=args.gamma,
        dry_run=args.dry_run,
    )
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
