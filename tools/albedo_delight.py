#!/usr/bin/env python3
"""Frequency-separated linear-light albedo delighting for GLB baseColor textures.

Pure Python + NumPy + Pillow + SciPy (no bpy, no nvdiffrast, no cv2).
Rewrites only targeted image bufferViews (and optional AO texture references)
so geometry, skins, morph targets, UVs, normals, and unrelated textures remain
byte-identical in the output GLB container.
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
from PIL import Image
from scipy.ndimage import gaussian_filter

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

PRESETS: dict[str, dict[str, float]] = {
    "auto_character": {
        "sigma_frac": 0.06,
        "strength": 0.65,
        "highlight_knee": 0.82,
    },
    "gentle": {
        "sigma_frac": 0.08,
        "strength": 0.35,
        "highlight_knee": 0.90,
    },
    "aggressive": {
        "sigma_frac": 0.045,
        "strength": 0.90,
        "highlight_knee": 0.72,
    },
}

MIME_TO_FORMAT = {
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/webp": "WEBP",
}


def srgb_to_linear(arr: np.ndarray) -> np.ndarray:
    """Convert sRGB float array in [0, 1] to linear-light RGB."""
    x = np.clip(arr.astype(np.float64), 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


def linear_to_srgb(arr: np.ndarray) -> np.ndarray:
    """Convert linear-light RGB float array to sRGB in [0, 1]."""
    x = np.clip(arr.astype(np.float64), 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


def compute_luminance(rgb_lin: np.ndarray) -> np.ndarray:
    """Compute Rec.709 linear luminance from an (H, W, 3) linear RGB array."""
    return 0.2126 * rgb_lin[..., 0] + 0.7152 * rgb_lin[..., 1] + 0.0722 * rgb_lin[..., 2]


def read_glb(path: Path) -> tuple[dict[str, Any], bytes]:
    """Read and parse a GLB v2 container into (json_doc, bin_bytes)."""
    raw = path.read_bytes()
    if len(raw) < 12:
        raise SystemExit(f"ANDON: GLB shorter than 12-byte header: {path}")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise SystemExit(f"ANDON: invalid GLB magic {magic:#x} in {path}")
    if version != GLB_VERSION:
        raise SystemExit(f"ANDON: unsupported GLB version {version} in {path}")
    if total_len != len(raw):
        raise SystemExit(
            f"ANDON: GLB declared length {total_len} != actual size {len(raw)} in {path}"
        )

    offset = 12
    js_doc: dict[str, Any] | None = None
    bin_bytes = b""
    while offset < total_len:
        if offset + 8 > total_len:
            raise SystemExit(f"ANDON: truncated chunk header at offset {offset} in {path}")
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + chunk_len > total_len:
            raise SystemExit(
                f"ANDON: truncated chunk body type={chunk_type:#x} at offset {offset} in {path}"
            )
        payload = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            js_doc = json.loads(payload.decode("utf-8"))
        elif chunk_type == CHUNK_BIN:
            bin_bytes = payload

    if js_doc is None or not isinstance(js_doc, dict):
        raise SystemExit(f"ANDON: missing JSON chunk in {path}")
    return js_doc, bin_bytes


def write_glb(path: Path, js_doc: dict[str, Any], bin_bytes: bytes) -> None:
    """Serialize a GLB v2 container with 4-byte aligned JSON and BIN chunks."""
    js_raw = json.dumps(js_doc, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    js_pad = (4 - (len(js_raw) % 4)) % 4
    js_chunk = js_raw + (b" " * js_pad)

    bin_pad = (4 - (len(bin_bytes) % 4)) % 4
    bin_chunk = bin_bytes + (b"\x00" * bin_pad)

    has_bin = len(bin_chunk) > 0
    total_len = 12 + 8 + len(js_chunk) + (8 + len(bin_chunk) if has_bin else 0)

    parts = [
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len),
        struct.pack("<II", len(js_chunk), CHUNK_JSON),
        js_chunk,
    ]
    if has_bin:
        parts.append(struct.pack("<II", len(bin_chunk), CHUNK_BIN))
        parts.append(bin_chunk)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(parts))


def _decode_image(bin_bytes: bytes, js_doc: dict[str, Any], img_idx: int) -> tuple[Image.Image, str]:
    images = js_doc.get("images") or []
    views = js_doc.get("bufferViews") or []
    if img_idx < 0 or img_idx >= len(images):
        raise SystemExit(f"ANDON: image index {img_idx} out of range")
    img_def = images[img_idx]
    bv_idx = img_def.get("bufferView")
    if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(views):
        raise SystemExit(f"ANDON: image {img_idx} missing valid bufferView")
    bv = views[bv_idx]
    start = int(bv.get("byteOffset", 0))
    length = int(bv.get("byteLength", 0))
    if start < 0 or length <= 0 or start + length > len(bin_bytes):
        raise SystemExit(f"ANDON: image {img_idx} bufferView range out of bounds")
    blob = bin_bytes[start : start + length]
    mime = str(img_def.get("mimeType", "image/png")).lower()
    pil_img = Image.open(io.BytesIO(blob))
    pil_img.load()
    return pil_img, mime


def _encode_image(pil_img: Image.Image, mime: str) -> tuple[bytes, str]:
    fmt = MIME_TO_FORMAT.get(mime, "PNG")
    out_mime = mime if fmt != "PNG" else "image/png"
    buf = io.BytesIO()
    if fmt == "JPEG":
        rgb_img = pil_img.convert("RGB")
        rgb_img.save(buf, format="JPEG", quality=95)
    elif fmt == "WEBP":
        pil_img.save(buf, format="WEBP", lossless=True)
    else:
        pil_img.save(buf, format="PNG")
    return buf.getvalue(), out_mime


def _append_buffer_view(
    bin_buf: bytearray,
    js_doc: dict[str, Any],
    payload: bytes,
) -> int:
    pad = (4 - (len(bin_buf) % 4)) % 4
    if pad:
        bin_buf.extend(b"\x00" * pad)
    offset = len(bin_buf)
    bin_buf.extend(payload)
    views = js_doc.setdefault("bufferViews", [])
    bv_idx = len(views)
    views.append(
        {
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(payload),
        }
    )
    buffers = js_doc.setdefault("buffers", [{"byteLength": 0}])
    buffers[0]["byteLength"] = len(bin_buf)
    return bv_idx


def delight_rgb_array(
    rgb_u8: np.ndarray,
    sigma_frac: float,
    strength: float,
    highlight_knee: float,
) -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """Apply frequency-separated linear-light delighting and soft highlight knee.

    Returns (delighted_rgb_u8, ao_field_01, stats_dict).
    """
    if rgb_u8.ndim != 3 or rgb_u8.shape[2] != 3:
        raise SystemExit("ANDON: expected (H, W, 3) RGB uint8 image")
    if sigma_frac <= 0.0 or sigma_frac > 0.5:
        raise SystemExit(f"ANDON: sigma_frac out of range (0, 0.5]: {sigma_frac}")
    if strength < 0.0 or strength > 1.0:
        raise SystemExit(f"ANDON: strength out of range [0, 1]: {strength}")
    if highlight_knee <= 0.1 or highlight_knee >= 1.0:
        raise SystemExit(f"ANDON: highlight_knee out of range (0.1, 1.0): {highlight_knee}")

    h, w, _ = rgb_u8.shape
    rgb_lin = srgb_to_linear(rgb_u8.astype(np.float64) / 255.0)
    lum = compute_luminance(rgb_lin)

    sigma = max(1.0, float(min(h, w)) * sigma_frac)
    low_freq = gaussian_filter(lum, sigma=sigma, mode="nearest")
    low_ref = max(float(np.median(low_freq)), 1e-4)
    low_ratio = np.clip(low_freq / low_ref, 0.25, 4.0)

    # Flatten excess low-frequency illumination drift while preserving high-frequency detail.
    divisor = np.power(low_ratio, strength)
    delit_lin = rgb_lin / divisor[..., None]

    # Soft-clamp clipped specular highlights baked into diffuse albedo via smooth knee rolloff.
    out_lum = compute_luminance(delit_lin)
    p75_lum = float(np.percentile(out_lum, 75))
    effective_knee = max(highlight_knee, min(p75_lum + 0.05, 0.96))
    highlight_mask = out_lum > effective_knee
    highlight_count = int(np.count_nonzero(highlight_mask))

    if highlight_count > 0:
        excess = np.maximum(out_lum - effective_knee, 0.0)
        headroom = max(0.05, 1.0 - effective_knee)
        rolled = effective_knee + headroom * (excess / (excess + headroom))
        scale = np.where(highlight_mask, rolled / np.maximum(out_lum, 1e-6), 1.0)
        delit_lin = delit_lin * scale[..., None]

    delit_lin = np.clip(delit_lin, 0.0, 1.0)
    if not np.all(np.isfinite(delit_lin)):
        raise SystemExit("ANDON: non-finite values produced during delighting")

    out_srgb = linear_to_srgb(delit_lin)
    out_u8 = np.clip(np.round(out_srgb * 255.0), 0.0, 255.0).astype(np.uint8)

    # Normalized low-frequency shading ratio suitable for AO channel export.
    p90_low = max(float(np.percentile(low_freq, 90)), 1e-4)
    ao_field = np.clip(low_freq / p90_low, 0.0, 1.0).astype(np.float32)

    low_after = gaussian_filter(compute_luminance(delit_lin), sigma=sigma, mode="nearest")
    stats = {
        "height": float(h),
        "width": float(w),
        "sigma_px": round(sigma, 3),
        "low_freq_std_before": round(float(np.std(low_freq)), 6),
        "low_freq_std_after": round(float(np.std(low_after)), 6),
        "lum_mean_before": round(float(np.mean(lum)), 6),
        "lum_mean_after": round(float(np.mean(compute_luminance(delit_lin))), 6),
        "highlight_pixels_rolled": float(highlight_count),
        "highlight_frac_rolled": round(float(highlight_count) / float(h * w), 6),
        "ao_mean": round(float(np.mean(ao_field)), 6),
        "ao_min": round(float(np.min(ao_field)), 6),
    }
    return out_u8, ao_field, stats


def _resolve_texture_source(tex_obj: dict[str, Any], tex_idx: int) -> int:
    if "source" in tex_obj and tex_obj["source"] is not None:
        return int(tex_obj["source"])
    exts = tex_obj.get("extensions") or {}
    for ext_name in ("EXT_texture_webp", "KHR_texture_basisu"):
        ext = exts.get(ext_name)
        if isinstance(ext, dict) and "source" in ext and ext["source"] is not None:
            return int(ext["source"])
    raise SystemExit(f"ANDON: texture {tex_idx} missing source / EXT_texture_webp source")


def _build_texture_entry(orig_tex: dict[str, Any], new_img_idx: int, out_mime: str) -> dict[str, Any]:
    tex_entry: dict[str, Any] = {}
    if "sampler" in orig_tex:
        tex_entry["sampler"] = orig_tex["sampler"]
    orig_exts = orig_tex.get("extensions") or {}
    if out_mime == "image/webp" and isinstance(orig_exts.get("EXT_texture_webp"), dict):
        tex_entry["extensions"] = {"EXT_texture_webp": {"source": new_img_idx}}
        if "source" in orig_tex:
            tex_entry["source"] = new_img_idx
    else:
        tex_entry["source"] = new_img_idx
    return tex_entry


def _bake_ao_into_material(
    js_doc: dict[str, Any],
    bin_buf: bytearray,
    mat: dict[str, Any],
    ao_field: np.ndarray,
    pack_ao_in_mr_r: bool,
) -> dict[str, Any]:
    ao_u8 = np.clip(np.round(ao_field * 255.0), 0.0, 255.0).astype(np.uint8)
    ao_pil = Image.fromarray(ao_u8, mode="L")
    textures = js_doc.setdefault("textures", [])
    images = js_doc.setdefault("images", [])
    pbr = mat.get("pbrMetallicRoughness") or {}

    if pack_ao_in_mr_r and isinstance(pbr.get("metallicRoughnessTexture"), dict):
        mr_ref = pbr["metallicRoughnessTexture"]
        mr_tex_idx = int(mr_ref["index"])
        mr_img_idx = _resolve_texture_source(textures[mr_tex_idx], mr_tex_idx)
        mr_pil, _ = _decode_image(bytes(bin_buf), js_doc, mr_img_idx)
        mr_rgb = np.array(mr_pil.convert("RGB"), dtype=np.uint8)
        mh, mw, _ = mr_rgb.shape
        if ao_pil.size != (mw, mh):
            ao_resized = ao_pil.resize((mw, mh), resample=Image.Resampling.BILINEAR)
            ao_ch = np.array(ao_resized, dtype=np.uint8)
        else:
            ao_ch = ao_u8
        # Write R=AO while leaving G (roughness) and B (metallic) untouched.
        packed = mr_rgb.copy()
        packed[..., 0] = ao_ch
        out_bytes, out_mime = _encode_image(Image.fromarray(packed, mode="RGB"), "image/png")
        new_bv = _append_buffer_view(bin_buf, js_doc, out_bytes)
        new_img_idx = len(images)
        images.append({"bufferView": new_bv, "mimeType": out_mime})
        new_tex_idx = len(textures)
        tex_entry: dict[str, Any] = {"source": new_img_idx}
        if "sampler" in textures[mr_tex_idx]:
            tex_entry["sampler"] = textures[mr_tex_idx]["sampler"]
        textures.append(tex_entry)
        pbr["metallicRoughnessTexture"]["index"] = new_tex_idx
        occ_entry: dict[str, Any] = {"index": new_tex_idx, "strength": 1.0}
        if "texCoord" in mr_ref:
            occ_entry["texCoord"] = mr_ref["texCoord"]
        mat["occlusionTexture"] = occ_entry
        return {"ao_mode": "mr_r_packed", "ao_texture_index": new_tex_idx}

    ao_rgb_pil = Image.fromarray(np.stack([ao_u8, ao_u8, ao_u8], axis=-1), mode="RGB")
    out_bytes, out_mime = _encode_image(ao_rgb_pil, "image/png")
    new_bv = _append_buffer_view(bin_buf, js_doc, out_bytes)
    new_img_idx = len(images)
    images.append({"bufferView": new_bv, "mimeType": out_mime})
    new_tex_idx = len(textures)
    textures.append({"source": new_img_idx})
    occ_entry = {"index": new_tex_idx, "strength": 1.0}
    bc_ref = pbr.get("baseColorTexture") or {}
    if "texCoord" in bc_ref:
        occ_entry["texCoord"] = bc_ref["texCoord"]
    mat["occlusionTexture"] = occ_entry
    return {"ao_mode": "occlusion_texture", "ao_texture_index": new_tex_idx}


def process_glb(
    in_path: Path,
    out_path: Path | None,
    preset: str,
    sigma_frac: float | None = None,
    strength: float | None = None,
    highlight_knee: float | None = None,
    bake_ao_channel: bool = False,
    pack_ao_in_mr_r: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Delight all embedded baseColorTextures in a GLB and optionally bake AO."""
    if preset not in PRESETS:
        raise SystemExit(f"ANDON: unknown preset {preset!r}")
    cfg = PRESETS[preset]
    use_sigma = cfg["sigma_frac"] if sigma_frac is None else float(sigma_frac)
    use_strength = cfg["strength"] if strength is None else float(strength)
    use_knee = cfg["highlight_knee"] if highlight_knee is None else float(highlight_knee)

    js_doc, orig_bin = read_glb(in_path)
    bin_buf = bytearray(orig_bin)
    materials = js_doc.get("materials") or []
    textures = js_doc.get("textures") or []
    images = js_doc.get("images") or []

    processed_images: dict[int, tuple[int, np.ndarray, dict[str, float]]] = {}
    mat_reports: list[dict[str, Any]] = []

    for mat_idx, mat in enumerate(materials):
        pbr = mat.get("pbrMetallicRoughness") or {}
        bc_ref = pbr.get("baseColorTexture")
        if not isinstance(bc_ref, dict) or "index" not in bc_ref:
            continue
        tex_idx = int(bc_ref["index"])
        if tex_idx < 0 or tex_idx >= len(textures):
            raise SystemExit(f"ANDON: material {mat_idx} baseColorTexture index out of range")
        img_idx = _resolve_texture_source(textures[tex_idx], tex_idx)
        if img_idx < 0 or img_idx >= len(images):
            raise SystemExit(f"ANDON: texture {tex_idx} source image index out of range")

        if img_idx not in processed_images:
            pil_img, mime = _decode_image(orig_bin, js_doc, img_idx)
            has_alpha = pil_img.mode in ("RGBA", "LA")
            if has_alpha:
                rgba = np.array(pil_img.convert("RGBA"), dtype=np.uint8)
                rgb_in = rgba[..., :3]
                alpha_ch = rgba[..., 3]
            else:
                rgb_in = np.array(pil_img.convert("RGB"), dtype=np.uint8)
                alpha_ch = None

            delit_rgb, ao_field, stats = delight_rgb_array(
                rgb_in,
                sigma_frac=use_sigma,
                strength=use_strength,
                highlight_knee=use_knee,
            )

            if has_alpha and alpha_ch is not None:
                out_arr = np.dstack([delit_rgb, alpha_ch])
                out_pil = Image.fromarray(out_arr, mode="RGBA")
            else:
                out_pil = Image.fromarray(delit_rgb, mode="RGB")

            out_bytes, out_mime = _encode_image(out_pil, mime)
            new_bv = _append_buffer_view(bin_buf, js_doc, out_bytes)
            new_img_idx = len(images)
            images.append({"bufferView": new_bv, "mimeType": out_mime})
            processed_images[img_idx] = (new_img_idx, ao_field, stats)

        new_img_idx, ao_field, stats = processed_images[img_idx]
        out_mime_cur = str(images[new_img_idx].get("mimeType", "image/png")).lower()
        # Update only this texture's source reference to the new bufferView image.
        new_tex_idx = len(textures)
        tex_entry = _build_texture_entry(textures[tex_idx], new_img_idx, out_mime_cur)
        textures.append(tex_entry)
        pbr["baseColorTexture"]["index"] = new_tex_idx

        entry_report: dict[str, Any] = {
            "material_index": mat_idx,
            "material_name": str(mat.get("name", f"mat_{mat_idx}")),
            "source_image_index": img_idx,
            "new_image_index": new_img_idx,
            "new_texture_index": new_tex_idx,
            **stats,
        }
        if bake_ao_channel or pack_ao_in_mr_r:
            ao_info = _bake_ao_into_material(
                js_doc,
                bin_buf,
                mat,
                ao_field,
                pack_ao_in_mr_r=pack_ao_in_mr_r,
            )
            entry_report.update(ao_info)
        mat_reports.append(entry_report)

    compaction_stats: dict[str, int] | None = None
    if not dry_run:
        if out_path is None:
            raise SystemExit("ANDON: --out is required when --dry-run is not set")
        import glb_compact as _gc

        js_doc, bin_buf, compaction_stats = _gc.compact_glb_bin(js_doc, bin_buf)
        write_glb(out_path, js_doc, bytes(bin_buf))

    return {
        "tool": "albedo_delight",
        "preset": preset,
        "params": {
            "sigma_frac": use_sigma,
            "strength": use_strength,
            "highlight_knee": use_knee,
            "bake_ao_channel": bool(bake_ao_channel),
            "pack_ao_in_mr_r": bool(pack_ao_in_mr_r),
        },
        "dry_run": bool(dry_run),
        "input": str(in_path),
        "output": str(out_path) if out_path is not None and not dry_run else None,
        "materials_processed": len(mat_reports),
        "unique_images_delit": len(processed_images),
        "original_bin_bytes": len(orig_bin),
        "output_bin_bytes": len(bin_buf),
        "bin_compaction": compaction_stats,
        "materials": mat_reports,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Frequency-separated linear-light GLB baseColor albedo delighter."
    )
    parser.add_argument("--glb", required=True, type=Path, help="Input GLB path")
    parser.add_argument("--out", type=Path, default=None, help="Output GLB path")
    parser.add_argument(
        "--preset",
        choices=sorted(PRESETS.keys()),
        default="auto_character",
        help="Delighting parameter preset",
    )
    parser.add_argument("--sigma-frac", type=float, default=None, help="Gaussian sigma fraction")
    parser.add_argument("--strength", type=float, default=None, help="Low-frequency flatten strength")
    parser.add_argument(
        "--highlight-knee",
        type=float,
        default=None,
        help="Linear luminance knee for soft highlight rolloff",
    )
    parser.add_argument(
        "--bake-ao-channel",
        action="store_true",
        help="Write derived AO ratio to material occlusionTexture",
    )
    parser.add_argument(
        "--pack-ao-in-mr-r",
        action="store_true",
        help="Pack derived AO into R channel of metallicRoughnessTexture (preserves G/B)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Analyze without writing output GLB")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report path")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.glb.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {args.glb}")

    report = process_glb(
        in_path=args.glb,
        out_path=args.out,
        preset=args.preset,
        sigma_frac=args.sigma_frac,
        strength=args.strength,
        highlight_knee=args.highlight_knee,
        bake_ao_channel=args.bake_ao_channel,
        pack_ao_in_mr_r=args.pack_ao_in_mr_r,
        dry_run=args.dry_run,
    )
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    else:
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
