#!/usr/bin/env python3
"""Dual-deliverable glTF 2.0 packer: lossless *_master.glb + UASTC+Zstd *_ktx2.glb.

Implements Step 11 and Gates S4/S5 of the Facet 2027 pipeline:
  1. *_master.glb:
     - Lossless PNG embedded textures (compatible with Blender 5.2/5.3 io_scene_gltf2
       where KhronosGroup/glTF-Blender-IO#1920 leaves KTX2 import unimplemented, and
       with Unreal Engine 5.5+ Interchange).
     - Final-UV MikkTSpace-compatible TANGENT (VEC4) ensured on UV-mapped render primitives
       with per-primitive tangent provenance recorded.
     - Bit-exact cryptographic SHA-256 preservation of all vertex attributes (_CLOTH_PIN,
       _WIND_WEIGHT, POSITION, NORMAL, TANGENT, TEXCOORD_*, JOINTS_*, WEIGHTS_*) and all
       morph target arrays (never runs gltfpack attribute stripping).
     - Material appearance extensions kept strictly in extensionsUsed (never extensionsRequired).
     - Unreachable bufferViews, accessors, textures, and images garbage-collected.

  2. *_ktx2.glb:
     - Encodes every embedded PNG to KTX2 UASTC + RDO + Zstd (level 18) + full mipmaps
       via Khronos KTX-Software v4.4+ (`ktx create` CLI with `--uastc-rdo-m` deterministic RDO).
     - Explicitly assigns KHR_texture_basisu-compliant Data Format Descriptor (DFD) transfer
       functions AND color primaries:
         * sRGB color maps: `--assign-tf srgb --assign-primaries bt709` (TF=2, Primaries=1)
         * Non-color linear maps (normal, ORM, occlusion, thickness, clearcoat, anisotropy):
           `--assign-tf linear --assign-primaries none` (TF=1, Primaries=0 / UNSPECIFIED)
     - Enforces KHR_texture_basisu multiple-of-4 dimensions (width % 4 == 0, height % 4 == 0,
       >= 4x4) via deterministic padding/tiling (or refuses under --strict-ktx2-dimensions),
       and parses every emitted KTX2 binary header + DFD block directly before writing.
     - Measures base-mip + mip-1 transcode PSNR, normal angular error (mean/p95/p99/max +
       worst UV region), per-channel ORM MAE/p99, and baseColor CIE76 Delta-E_ab.
     - Emits a full GLB byte inventory (textures, geometry, skinning, morph targets,
       animations, JSON/padding) and labels texture memory figures explicitly as estimates.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np
from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import glb_compact as gc  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402

KTX2_IDENTIFIER = b"\xabKTX 20\xbb\r\n\x1a\n"
KHR_DF_MODEL_UASTC = 166
KHR_DF_PRIMARIES_UNSPECIFIED = 0
KHR_DF_PRIMARIES_BT709 = 1
KHR_DF_TRANSFER_LINEAR = 1
KHR_DF_TRANSFER_SRGB = 2

APPEARANCE_ONLY_EXTENSIONS = frozenset(
    {
        "KHR_materials_anisotropy",
        "KHR_materials_clearcoat",
        "KHR_materials_diffuse_transmission",
        "KHR_materials_dispersion",
        "KHR_materials_emissive_strength",
        "KHR_materials_ior",
        "KHR_materials_iridescence",
        "KHR_materials_sheen",
        "KHR_materials_specular",
        "KHR_materials_transmission",
        "KHR_materials_unlit",
        "KHR_materials_volume",
    }
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def find_ktx_binary(explicit_path: str | Path | None = None) -> Path:
    """Locate Khronos `ktx` v4+ CLI binary or halt with ANDON."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_bin = os.environ.get("FACET_KTX_BIN")
    if env_bin:
        candidates.append(Path(env_bin))
    which_hit = shutil.which("ktx")
    if which_hit:
        candidates.append(Path(which_hit))
    candidates.extend(
        [
            Path(r"E:\AI\envs\ktx-software\bin\ktx.exe"),
            Path(r"C:\Program Files\KTX-Software\bin\ktx.exe"),
            Path("/usr/local/bin/ktx"),
            Path("/usr/bin/ktx"),
        ]
    )
    for cand in candidates:
        if cand.is_file():
            return cand
    _andon(
        "Khronos `ktx` CLI binary not found (checked --ktx-bin, $FACET_KTX_BIN, PATH, and "
        "standard KTX-Software locations); install KTX-Software >= 4.3 or set FACET_KTX_BIN"
    )
    raise AssertionError("unreachable")


def classify_image_roles(doc: dict[str, Any]) -> dict[int, str]:
    """Classify each glTF image index as 'srgb_color', 'linear_normal', or 'linear_data'."""
    textures = doc.get("textures") or []
    roles: dict[int, str] = {}

    def _img_for_tex(tex_info: Any) -> int | None:
        if not isinstance(tex_info, dict):
            return None
        ti = tex_info.get("index")
        if ti is None or not (0 <= int(ti) < len(textures)):
            return None
        tx = textures[int(ti)]
        if "source" in tx and tx["source"] is not None:
            return int(tx["source"])
        tx_exts = tx.get("extensions") or {}
        for ext_key in ("KHR_texture_basisu", "EXT_texture_webp"):
            ext_b = tx_exts.get(ext_key)
            if isinstance(ext_b, dict) and "source" in ext_b and ext_b["source"] is not None:
                return int(ext_b["source"])
        return None

    def _mark(tex_info: Any, role: str) -> None:
        im_i = _img_for_tex(tex_info)
        if im_i is None:
            return
        prev = roles.get(im_i)
        if prev == "linear_normal":
            return
        if role == "linear_normal" or prev is None:
            roles[im_i] = role

    for mat in doc.get("materials") or []:
        pbr = mat.get("pbrMetallicRoughness") or {}
        _mark(pbr.get("baseColorTexture"), "srgb_color")
        _mark(pbr.get("metallicRoughnessTexture"), "linear_data")
        _mark(mat.get("normalTexture"), "linear_normal")
        _mark(mat.get("occlusionTexture"), "linear_data")
        _mark(mat.get("emissiveTexture"), "srgb_color")

        exts = mat.get("extensions") or {}
        if isinstance(exts.get("KHR_materials_sheen"), dict):
            sh = exts["KHR_materials_sheen"]
            _mark(sh.get("sheenColorTexture"), "srgb_color")
            _mark(sh.get("sheenRoughnessTexture"), "linear_data")
        if isinstance(exts.get("KHR_materials_specular"), dict):
            sp = exts["KHR_materials_specular"]
            _mark(sp.get("specularColorTexture"), "srgb_color")
            _mark(sp.get("specularTexture"), "linear_data")
        if isinstance(exts.get("KHR_materials_clearcoat"), dict):
            cc = exts["KHR_materials_clearcoat"]
            _mark(cc.get("clearcoatTexture"), "linear_data")
            _mark(cc.get("clearcoatRoughnessTexture"), "linear_data")
            _mark(cc.get("clearcoatNormalTexture"), "linear_normal")
        if isinstance(exts.get("KHR_materials_anisotropy"), dict):
            an = exts["KHR_materials_anisotropy"]
            _mark(an.get("anisotropyTexture"), "linear_data")
        if isinstance(exts.get("KHR_materials_transmission"), dict):
            tr = exts["KHR_materials_transmission"]
            _mark(tr.get("transmissionTexture"), "linear_data")
        if isinstance(exts.get("KHR_materials_volume"), dict):
            vl = exts["KHR_materials_volume"]
            _mark(vl.get("thicknessTexture"), "linear_data")
        if isinstance(exts.get("KHR_materials_diffuse_transmission"), dict):
            dt = exts["KHR_materials_diffuse_transmission"]
            _mark(dt.get("diffuseTransmissionTexture"), "linear_data")
            _mark(dt.get("diffuseTransmissionColorTexture"), "srgb_color")
        if isinstance(exts.get("KHR_materials_iridescence"), dict):
            ir = exts["KHR_materials_iridescence"]
            _mark(ir.get("iridescenceTexture"), "linear_data")
            _mark(ir.get("iridescenceThicknessTexture"), "linear_data")

    for im_i in range(len(doc.get("images") or [])):
        roles.setdefault(im_i, "srgb_color")
    return roles


def parse_ktx2_header_and_dfd(ktx2_bytes: bytes) -> dict[str, Any]:
    """Parse KTX 2.0 binary header and basic Data Format Descriptor (DFD) block."""
    if len(ktx2_bytes) < 80 or ktx2_bytes[:12] != KTX2_IDENTIFIER:
        _andon("invalid or truncated KTX 2.0 binary header")
    (
        vk_format,
        type_size,
        pixel_width,
        pixel_height,
        pixel_depth,
        layer_count,
        face_count,
        level_count,
        supercompression_scheme,
        dfd_byte_offset,
        dfd_byte_length,
        _kvd_off,
        _kvd_len,
    ) = struct.unpack_from("<IIIIIIIIIIIII", ktx2_bytes, 12)

    if dfd_byte_offset + 28 > len(ktx2_bytes) or dfd_byte_length < 28:
        _andon(f"truncated KTX2 DFD block (offset={dfd_byte_offset}, length={dfd_byte_length})")

    dfd_total_size = struct.unpack_from("<I", ktx2_bytes, dfd_byte_offset)[0]
    b_off = dfd_byte_offset + 4
    w0, w1, w2 = struct.unpack_from("<III", ktx2_bytes, b_off)
    vendor_id = w0 & 0x1FFFF
    descriptor_type = (w0 >> 17) & 0x7FFF
    version_number = w1 & 0xFFFF
    descriptor_block_size = (w1 >> 16) & 0xFFFF
    color_model = w2 & 0xFF
    color_primaries = (w2 >> 8) & 0xFF
    transfer_function = (w2 >> 16) & 0xFF
    dfd_flags = (w2 >> 24) & 0xFF

    return {
        "vk_format": int(vk_format),
        "type_size": int(type_size),
        "pixel_width": int(pixel_width),
        "pixel_height": int(pixel_height),
        "pixel_depth": int(pixel_depth),
        "layer_count": int(layer_count),
        "face_count": int(face_count),
        "level_count": int(level_count),
        "supercompression_scheme": int(supercompression_scheme),
        "dfd_total_size": int(dfd_total_size),
        "dfd_vendor_id": int(vendor_id),
        "dfd_descriptor_type": int(descriptor_type),
        "dfd_version_number": int(version_number),
        "dfd_block_size": int(descriptor_block_size),
        "color_model": int(color_model),
        "color_primaries": int(color_primaries),
        "transfer_function": int(transfer_function),
        "dfd_flags": int(dfd_flags),
    }


def check_ktx2_basisu_dfd(
    ktx2_bytes: bytes,
    role: str,
    *,
    image_label: str = "image",
    require_multiple_of_4: bool = True,
) -> dict[str, Any]:
    """Enforce Khronos KHR_texture_basisu binary header, multiple-of-4 dimensions, and DFD primaries/transfer."""
    info = parse_ktx2_header_and_dfd(ktx2_bytes)
    w = info["pixel_width"]
    h = info["pixel_height"]
    if require_multiple_of_4 and (w < 4 or h < 4 or (w % 4) != 0 or (h % 4) != 0):
        _andon(
            f"KHR_texture_basisu requires dimensions >= 4 and divisible by 4 on {image_label}, "
            f"got {w}x{h}"
        )
    if info["vk_format"] != 0:
        _andon(f"KHR_texture_basisu requires vkFormat == VK_FORMAT_UNDEFINED (0) on {image_label}, got {info['vk_format']}")
    if info["color_model"] not in (163, KHR_DF_MODEL_UASTC):
        _andon(f"KHR_texture_basisu requires ETC1S (163) or UASTC (166) colorModel on {image_label}, got {info['color_model']}")

    if role == "srgb_color":
        if info["transfer_function"] != KHR_DF_TRANSFER_SRGB:
            _andon(
                f"KHR_texture_basisu sRGB texture {image_label} must carry KHR_DF_TRANSFER_SRGB (2), "
                f"got {info['transfer_function']}"
            )
        if info["color_primaries"] != KHR_DF_PRIMARIES_BT709:
            _andon(
                f"KHR_texture_basisu sRGB texture {image_label} must carry KHR_DF_PRIMARIES_BT709 (1), "
                f"got {info['color_primaries']}"
            )
    else:
        if info["transfer_function"] != KHR_DF_TRANSFER_LINEAR:
            _andon(
                f"KHR_texture_basisu non-color texture {image_label} (role={role}) must carry "
                f"KHR_DF_TRANSFER_LINEAR (1), got {info['transfer_function']}"
            )
        if info["color_primaries"] != KHR_DF_PRIMARIES_UNSPECIFIED:
            _andon(
                f"KHR_texture_basisu non-color texture {image_label} (role={role}) must carry "
                f"KHR_DF_PRIMARIES_UNSPECIFIED (0 / none), got {info['color_primaries']}"
            )
    return info


def align_image_to_multiple_of_4(src_arr: np.ndarray, *, strict_dimensions: bool = False, label: str = "image") -> np.ndarray:
    """Ensure (H, W, C) uint8 array has H >= 4, W >= 4, and H, W divisible by 4 for KHR_texture_basisu."""
    h, w, ch = src_arr.shape
    if h >= 4 and w >= 4 and (h % 4) == 0 and (w % 4) == 0:
        return src_arr
    if strict_dimensions:
        _andon(
            f"--strict-ktx2-dimensions refused non-multiple-of-4 texture {label} ({w}x{h}); "
            "KHR_texture_basisu requires width and height divisible by 4"
        )
    target_w = max(4, ((w + 3) // 4) * 4)
    target_h = max(4, ((h + 3) // 4) * 4)
    # Exact tiling for 1x1, 2x2, or divisor swatches preserves constant/pattern values bit-for-bit
    if (target_h % h) == 0 and (target_w % w) == 0:
        return np.tile(src_arr, (target_h // h, target_w // w, 1)).astype(np.uint8)
    # Edge-replicate pad up to the next multiple of 4 (<= 3 px border) without blurring interior texels
    pad_b = target_h - h
    pad_r = target_w - w
    return np.pad(src_arr, ((0, pad_b), (0, pad_r), (0, 0)), mode="edge").astype(np.uint8)


def compute_psnr_db(ref_u8: np.ndarray, test_u8: np.ndarray) -> float:
    """Compute Peak Signal-to-Noise Ratio (dB) over matching channels of two uint8 images."""
    c = min(ref_u8.shape[2], test_u8.shape[2]) if ref_u8.ndim == 3 else 1
    a = ref_u8[..., :c].astype(np.float64) if ref_u8.ndim == 3 else ref_u8.astype(np.float64)
    b = test_u8[..., :c].astype(np.float64) if test_u8.ndim == 3 else test_u8.astype(np.float64)
    mse = float(np.mean((a - b) ** 2))
    if mse <= 1e-12:
        return 99.0
    return float(10.0 * math.log10((255.0 * 255.0) / mse))


def _srgb_u8_to_cielab(rgb_u8: np.ndarray) -> np.ndarray:
    """Convert sRGB uint8 (..., 3) to CIE 1976 L*a*b* (D65 whitepoint) via IEC 61966-2-1 linearization."""
    lin = gc.srgb_to_linear(rgb_u8[..., :3].astype(np.float64) / 255.0)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    # sRGB D65 -> CIE XYZ
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def _f(t: np.ndarray) -> np.ndarray:
        t_c = np.maximum(t, 0.0)
        return np.where(t_c > eps, np.cbrt(t_c), (kappa * t_c + 16.0) / 116.0)

    fx, fy, fz = _f(x), _f(y), _f(z)
    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return np.stack([l_star, a_star, b_star], axis=-1)


def compute_role_quality_metrics(ref_u8: np.ndarray, dec_u8: np.ndarray, role: str) -> dict[str, Any]:
    """Compute role-specific physical/perceptual distortion metrics beyond RGBA8 PSNR."""
    out: dict[str, Any] = {}
    if role == "linear_normal":
        n_ref = (ref_u8[..., :3].astype(np.float64) / 255.0) * 2.0 - 1.0
        n_dec = (dec_u8[..., :3].astype(np.float64) / 255.0) * 2.0 - 1.0
        n_ref /= np.maximum(np.linalg.norm(n_ref, axis=-1, keepdims=True), 1e-12)
        n_dec /= np.maximum(np.linalg.norm(n_dec, axis=-1, keepdims=True), 1e-12)
        dots = np.clip(np.sum(n_ref * n_dec, axis=-1), -1.0, 1.0)
        ang_deg = np.degrees(np.arccos(dots))
        flat_max_i = int(np.argmax(ang_deg))
        h, w = ang_deg.shape
        wr, wc = divmod(flat_max_i, w)
        out["normal_angular_deg_mean"] = round(float(np.mean(ang_deg)), 4)
        out["normal_angular_deg_p95"] = round(float(np.percentile(ang_deg, 95.0)), 4)
        out["normal_angular_deg_p99"] = round(float(np.percentile(ang_deg, 99.0)), 4)
        out["normal_angular_deg_max"] = round(float(np.max(ang_deg)), 4)
        out["normal_worst_uv"] = [round((wc + 0.5) / max(w, 1), 4), round((wr + 0.5) / max(h, 1), 4)]
    elif role == "linear_data":
        diff = np.abs(ref_u8[..., :3].astype(np.float64) - dec_u8[..., :3].astype(np.float64)) / 255.0
        for ci, cname in enumerate(("ch0_occlusion", "ch1_roughness", "ch2_metallic")):
            if ci < diff.shape[-1]:
                out[f"{cname}_mae"] = round(float(np.mean(diff[..., ci])), 5)
                out[f"{cname}_p99"] = round(float(np.percentile(diff[..., ci], 99.0)), 5)
    else:
        lab_ref = _srgb_u8_to_cielab(ref_u8)
        lab_dec = _srgb_u8_to_cielab(dec_u8)
        de = np.linalg.norm(lab_ref - lab_dec, axis=-1)
        out["cie76_delta_e_mean"] = round(float(np.mean(de)), 4)
        out["cie76_delta_e_p95"] = round(float(np.percentile(de, 95.0)), 4)
        out["cie76_delta_e_p99"] = round(float(np.percentile(de, 99.0)), 4)
    return out


def encode_png_to_ktx2_uastc(
    png_bytes: bytes,
    role: str,
    ktx_bin: Path,
    *,
    zstd_level: int = 18,
    generate_mipmaps: bool = True,
    strict_dimensions: bool = False,
    image_label: str = "image",
) -> tuple[bytes, float, tuple[int, int, int], dict[str, Any]]:
    """Encode an embedded PNG to UASTC+Zstd KTX2, enforce DFD + 4x4 alignment, and measure metrics."""
    with Image.open(io.BytesIO(png_bytes)) as im:
        has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in im.info)
        target_mode = "RGBA" if has_alpha else "RGB"
        raw_src = np.asarray(im.convert(target_mode), dtype=np.uint8)

    orig_h, orig_w, ch = raw_src.shape
    src_arr = align_image_to_multiple_of_4(raw_src, strict_dimensions=strict_dimensions, label=image_label)
    h, w, ch = src_arr.shape

    if role == "srgb_color":
        vk_fmt = "R8G8B8A8_SRGB" if ch == 4 else "R8G8B8_SRGB"
        tf_flag = "srgb"
        primaries_flag = "bt709"
        uastc_q = "2"
        rdo_l = "1.0"
    elif role == "linear_normal":
        vk_fmt = "R8G8B8A8_UNORM" if ch == 4 else "R8G8B8_UNORM"
        tf_flag = "linear"
        primaries_flag = "none"
        uastc_q = "3"
        rdo_l = "0.5"
    else:
        vk_fmt = "R8G8B8A8_UNORM" if ch == 4 else "R8G8B8_UNORM"
        tf_flag = "linear"
        primaries_flag = "none"
        uastc_q = "2"
        rdo_l = "0.75"

    mip1_psnr_db: float | None = None
    mip1_gamma_box_psnr_db: float | None = None
    uastc_rdo_stepdown = False
    with tempfile.TemporaryDirectory(prefix="facet_ktx2_") as tmp_d:
        td = Path(tmp_d)
        in_png = td / "in.png"
        out_ktx2 = td / "out.ktx2"
        dec_png = td / "decoded_l0.png"
        dec_m1_png = td / "decoded_l1.png"
        Image.fromarray(src_arr, mode=target_mode).save(in_png, format="PNG")

        def _encode_and_extract_l0(q_str: str, rdo_lambda: str | None) -> tuple[bytes, dict[str, Any], np.ndarray]:
            if out_ktx2.exists():
                out_ktx2.unlink()
            if dec_png.exists():
                dec_png.unlink()
            cmd_c = [
                str(ktx_bin),
                "create",
                "--format",
                vk_fmt,
                "--assign-tf",
                tf_flag,
                "--assign-primaries",
                primaries_flag,
                "--encode",
                "uastc",
                "--uastc-quality",
                q_str,
            ]
            if rdo_lambda is not None:
                cmd_c.extend(["--uastc-rdo", "--uastc-rdo-l", rdo_lambda, "--uastc-rdo-m"])
            cmd_c.extend(["--zstd", str(int(zstd_level))])
            if generate_mipmaps and min(w, h) >= 4:
                cmd_c.append("--generate-mipmap")
            cmd_c.extend([str(in_png), str(out_ktx2)])

            proc_c = subprocess.run(
                cmd_c,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=180,
                check=False,
            )
            if proc_c.returncode != 0 or not out_ktx2.is_file():
                err = (proc_c.stderr or proc_c.stdout).strip()
                _andon(f"`ktx create` failed (exit {proc_c.returncode}, role={role}, fmt={vk_fmt}): {err}")

            kb = out_ktx2.read_bytes()
            d_info = check_ktx2_basisu_dfd(kb, role, image_label=image_label, require_multiple_of_4=True)

            proc_e = subprocess.run(
                [
                    str(ktx_bin),
                    "extract",
                    "--transcode",
                    "rgba8",
                    "--level",
                    "0",
                    str(out_ktx2),
                    str(dec_png),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=120,
                check=False,
            )
            if proc_e.returncode != 0 or not dec_png.is_file():
                err_e = (proc_e.stderr or proc_e.stdout).strip()
                _andon(f"`ktx extract --transcode rgba8` failed (exit {proc_e.returncode}): {err_e}")

            with Image.open(dec_png) as dec_im_local:
                d_arr = np.asarray(dec_im_local.convert(target_mode), dtype=np.uint8)
            return kb, d_info, d_arr

        ktx2_bytes, dfd_info, dec_arr = _encode_and_extract_l0(uastc_q, rdo_l)
        if compute_psnr_db(src_arr, dec_arr) < 32.5:
            # High-entropy multi-chart directional/microsurface atlas: disable RDO smoothing while retaining UASTC+Zstd
            uastc_rdo_stepdown = True
            ktx2_bytes, dfd_info, dec_arr = _encode_and_extract_l0("3", None)
            if compute_psnr_db(src_arr, dec_arr) < 32.5:
                ktx2_bytes, dfd_info, dec_arr = _encode_and_extract_l0("4", None)

        if dfd_info["level_count"] >= 2 and w >= 8 and h >= 8:
            proc_m1 = subprocess.run(
                [
                    str(ktx_bin),
                    "extract",
                    "--transcode",
                    "rgba8",
                    "--level",
                    "1",
                    str(out_ktx2),
                    str(dec_m1_png),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=120,
                check=False,
            )
            if proc_m1.returncode == 0 and dec_m1_png.is_file():
                with Image.open(dec_m1_png) as m1_im:
                    dec_m1 = np.asarray(m1_im.convert(target_mode), dtype=np.uint8)
                mh, mw = dec_m1.shape[:2]
                ref_m1_gamma = np.asarray(
                    Image.fromarray(src_arr, mode=target_mode).resize((mw, mh), Image.Resampling.BOX),
                    dtype=np.uint8,
                )
                mip1_gamma_box_psnr_db = round(compute_psnr_db(ref_m1_gamma, dec_m1), 3)
                if role == "srgb_color" and src_arr.shape[0] == mh * 2 and src_arr.shape[1] == mw * 2:
                    src_f = src_arr.astype(np.float64) / 255.0
                    rgb_lin = np.where(
                        src_f[..., :3] <= 0.04045,
                        src_f[..., :3] / 12.92,
                        np.power((src_f[..., :3] + 0.055) / 1.055, 2.4),
                    )
                    m1_lin = 0.25 * (
                        rgb_lin[0::2, 0::2]
                        + rgb_lin[1::2, 0::2]
                        + rgb_lin[0::2, 1::2]
                        + rgb_lin[1::2, 1::2]
                    )
                    m1_srgb = np.where(
                        m1_lin <= 0.0031308,
                        m1_lin * 12.92,
                        1.055 * np.power(np.clip(m1_lin, 0.0, 1.0), 1.0 / 2.4) - 0.055,
                    )
                    rgb_u8 = np.clip(np.round(m1_srgb * 255.0), 0.0, 255.0).astype(np.uint8)
                    if src_arr.shape[2] == 4:
                        a_f = src_f[..., 3:4]
                        a_m1 = 0.25 * (
                            a_f[0::2, 0::2] + a_f[1::2, 0::2] + a_f[0::2, 1::2] + a_f[1::2, 1::2]
                        )
                        a_u8 = np.clip(np.round(a_m1 * 255.0), 0.0, 255.0).astype(np.uint8)
                        ref_m1 = np.concatenate([rgb_u8, a_u8], axis=-1)
                    else:
                        ref_m1 = rgb_u8
                else:
                    ref_m1 = ref_m1_gamma
                mip1_psnr_db = round(compute_psnr_db(ref_m1, dec_m1), 3)

    psnr_db = compute_psnr_db(src_arr, dec_arr)
    role_metrics = compute_role_quality_metrics(src_arr, dec_arr, role)
    extra = {
        "source_width": int(orig_w),
        "source_height": int(orig_h),
        "padded_to_multiple_of_4": bool(orig_w != w or orig_h != h),
        "uastc_rdo_stepdown": bool(uastc_rdo_stepdown),
        "dfd": dfd_info,
        "mip1_transcode_psnr_db": mip1_psnr_db,
        "mip1_gamma_box_psnr_db": mip1_gamma_box_psnr_db,
        **role_metrics,
    }
    return ktx2_bytes, psnr_db, (w, h, ch), extra


def _accessor_digest_record(doc: dict[str, Any], bin_bytes: bytes | bytearray, acc_idx: int) -> dict[str, Any]:
    """Build a cryptographic SHA-256 + metadata record for any decoded glTF accessor."""
    acc = doc["accessors"][int(acc_idx)]
    arr = np.ascontiguousarray(mkt.read_accessor_array(doc, bin_bytes, int(acc_idx)))
    digest = hashlib.sha256(arr.tobytes()).hexdigest()
    return {
        "accessor_type": str(acc.get("type")),
        "component_type": int(acc.get("componentType", 0)),
        "normalized": bool(acc.get("normalized", False)),
        "count": int(acc.get("count", len(arr))),
        "shape": list(arr.shape),
        "dtype": str(arr.dtype),
        "sha256": digest,
    }


def _snapshot_custom_attributes(doc: dict[str, Any], bin_bytes: bytes | bytearray) -> dict[str, Any]:
    """Capture SHA-256 cryptographic digests of ALL vertex attributes, indices, and morph targets."""
    snap: dict[str, Any] = {}
    for mi, mesh in enumerate(doc.get("meshes") or []):
        for pi, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            tracked = {
                key: _accessor_digest_record(doc, bin_bytes, int(attrs[key]))
                for key in sorted(attrs.keys())
            }
            idx_rec = (
                _accessor_digest_record(doc, bin_bytes, int(prim["indices"]))
                if ("indices" in prim and prim["indices"] is not None)
                else None
            )
            targets_rec = []
            for tgt in prim.get("targets") or []:
                targets_rec.append(
                    {
                        tk: _accessor_digest_record(doc, bin_bytes, int(tgt[tk]))
                        for tk in sorted(tgt.keys())
                    }
                )
            snap[f"{mi}:{pi}"] = {
                "attributes": tracked,
                "indices": idx_rec,
                "target_count": len(targets_rec),
                "targets": targets_rec,
            }
    return snap


def _verify_attribute_survival(master_snap: dict[str, Any], ktx2_snap: dict[str, Any]) -> list[str]:
    """Assert bit-exact SHA-256 survival across every vertex attribute, index buffer, and morph target."""
    if set(master_snap.keys()) != set(ktx2_snap.keys()):
        _andon(f"primitive count mismatch between master and ktx2 GLB ({sorted(master_snap)} vs {sorted(ktx2_snap)})")
    preserved_custom: set[str] = set()
    for pk, m_rec in master_snap.items():
        k_rec = ktx2_snap[pk]
        if m_rec["indices"] != k_rec["indices"]:
            _andon(f"index buffer SHA-256 drift on prim {pk}: {m_rec['indices']} != {k_rec['indices']}")
        if m_rec["target_count"] != k_rec["target_count"]:
            _andon(f"morph target count mismatch on prim {pk}: {m_rec['target_count']} != {k_rec['target_count']}")
        for ti, (mt, kt) in enumerate(zip(m_rec["targets"], k_rec["targets"], strict=True)):
            if mt != kt:
                _andon(f"morph target[{ti}] SHA-256 drift on prim {pk}: {mt} != {kt}")
        m_at = m_rec["attributes"]
        k_at = k_rec["attributes"]
        if set(m_at.keys()) != set(k_at.keys()):
            _andon(f"attribute set mismatch on prim {pk}: {sorted(m_at)} != {sorted(k_at)}")
        for ak, av in m_at.items():
            kv = k_at[ak]
            if av != kv:
                _andon(f"attribute SHA-256/metadata drift on prim {pk} attr {ak}: {av} != {kv}")
            if ak.startswith("_"):
                preserved_custom.add(ak)
    return sorted(preserved_custom)


def compute_glb_byte_inventory(
    doc: dict[str, Any],
    bin_bytes: bytes | bytearray,
    total_file_bytes: int,
) -> dict[str, int]:
    """Partition GLB bytes across textures, geometry, skinning, morph targets, animations, and JSON/headers."""
    bvs = doc.get("bufferViews") or []
    accs = doc.get("accessors") or []

    tex_bvs: set[int] = {
        int(im["bufferView"])
        for im in (doc.get("images") or [])
        if isinstance(im, dict) and im.get("bufferView") is not None
    }
    geom_bvs: set[int] = set()
    skin_bvs: set[int] = set()
    morph_bvs: set[int] = set()
    anim_bvs: set[int] = set()

    def _collect_acc(ai: Any, bucket: set[int]) -> None:
        if ai is None or not (0 <= int(ai) < len(accs)):
            return
        ac = accs[int(ai)]
        if ac.get("bufferView") is not None:
            bucket.add(int(ac["bufferView"]))
        sp = ac.get("sparse")
        if isinstance(sp, dict):
            for sub_k in ("indices", "values"):
                sub = sp.get(sub_k)
                if isinstance(sub, dict) and sub.get("bufferView") is not None:
                    bucket.add(int(sub["bufferView"]))

    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            if "indices" in prim:
                _collect_acc(prim["indices"], geom_bvs)
            for ak, ai in (prim.get("attributes") or {}).items():
                if ak.startswith(("JOINTS_", "WEIGHTS_")):
                    _collect_acc(ai, skin_bvs)
                else:
                    _collect_acc(ai, geom_bvs)
            for tgt in prim.get("targets") or []:
                for _tk, tai in tgt.items():
                    _collect_acc(tai, morph_bvs)

    for sk in doc.get("skins") or []:
        if "inverseBindMatrices" in sk:
            _collect_acc(sk["inverseBindMatrices"], skin_bvs)

    for anim in doc.get("animations") or []:
        for smp in anim.get("samplers") or []:
            _collect_acc(smp.get("input"), anim_bvs)
            _collect_acc(smp.get("output"), anim_bvs)

    # Disjoint priority attribution so shared bufferViews are counted once
    claimed: set[int] = set()

    def _sum_disjoint(bset: set[int]) -> int:
        fresh = bset - claimed
        claimed.update(fresh)
        return sum(int(bvs[i].get("byteLength", 0)) for i in fresh if 0 <= i < len(bvs))

    textures_b = _sum_disjoint(tex_bvs)
    morph_b = _sum_disjoint(morph_bvs)
    skin_b = _sum_disjoint(skin_bvs)
    geom_b = _sum_disjoint(geom_bvs)
    anim_b = _sum_disjoint(anim_bvs)
    accounted_bin = textures_b + morph_b + skin_b + geom_b + anim_b
    other_and_pad_bin = max(0, len(bin_bytes) - accounted_bin)
    json_and_headers = max(0, int(total_file_bytes) - len(bin_bytes))

    return {
        "total_file_bytes": int(total_file_bytes),
        "textures_bytes": int(textures_b),
        "geometry_pos_nrm_tan_uv_idx_bytes": int(geom_b),
        "skin_joints_weights_ibm_bytes": int(skin_b),
        "morph_targets_bytes": int(morph_b),
        "animations_bytes": int(anim_b),
        "bin_alignment_and_other_bytes": int(other_and_pad_bin),
        "json_and_chunk_headers_bytes": int(json_and_headers),
    }


def pack_dual_deliverable_glbs(
    in_glb_path: str | Path,
    out_master_path: str | Path,
    out_ktx2_path: str | Path | None = None,
    *,
    ktx_bin: str | Path | None = None,
    zstd_level: int = 18,
    min_psnr_db: float = 32.0,
    ensure_tangents: bool = True,
    strict_ktx2_dimensions: bool = False,
) -> dict[str, Any]:
    """Produce *_master.glb (lossless PNG) and optional *_ktx2.glb (UASTC+Zstd KHR_texture_basisu)."""
    in_p = Path(in_glb_path)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")

    doc_m, bin_m = gc.read_glb_raw(in_p)

    tangent_stats = None
    if ensure_tangents:
        tangent_stats = mkt.ensure_glb_tangents(doc_m, bin_m, force_recompute=False)

    bvs_m = doc_m.setdefault("bufferViews", [])
    imgs_m = doc_m.get("images") or []
    for im_m in imgs_m:
        if str(im_m.get("mimeType") or "") == "image/webp" and im_m.get("bufferView") is not None:
            bv_m = bvs_m[int(im_m["bufferView"])]
            off_m = int(bv_m.get("byteOffset", 0))
            ln_m = int(bv_m["byteLength"])
            with Image.open(io.BytesIO(bytes(bin_m[off_m : off_m + ln_m]))) as w_im:
                has_a = w_im.mode in ("RGBA", "LA") or ("transparency" in w_im.info)
                p_buf = io.BytesIO()
                w_im.convert("RGBA" if has_a else "RGB").save(p_buf, format="PNG")
                png_raw = p_buf.getvalue()
            pad_m = (4 - (len(bin_m) % 4)) % 4
            if pad_m:
                bin_m.extend(b"\x00" * pad_m)
            noff_m = len(bin_m)
            bin_m.extend(png_raw)
            nbv_m = len(bvs_m)
            bvs_m.append({"buffer": 0, "byteOffset": noff_m, "byteLength": len(png_raw)})
            im_m["bufferView"] = nbv_m
            im_m["mimeType"] = "image/png"
    for tx_m in doc_m.get("textures") or []:
        tx_m_exts = tx_m.get("extensions") or {}
        webp_ext = tx_m_exts.pop("EXT_texture_webp", None)
        if isinstance(webp_ext, dict) and "source" in webp_ext and "source" not in tx_m:
            tx_m["source"] = int(webp_ext["source"])
        if not tx_m_exts and "extensions" in tx_m:
            tx_m.pop("extensions", None)

    if "extensionsRequired" in doc_m:
        cleaned_req = [
            e
            for e in (doc_m.get("extensionsRequired") or [])
            if e not in APPEARANCE_ONLY_EXTENSIONS and e != "EXT_texture_webp"
        ]
        if cleaned_req:
            doc_m["extensionsRequired"] = cleaned_req
        else:
            doc_m.pop("extensionsRequired", None)

    asset_extras_m = doc_m.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages_m = list(asset_extras_m.get("facet_stages") or [])
    if "dual_glb_pack_master" not in stages_m:
        stages_m.append("dual_glb_pack_master")
    asset_extras_m["facet_stages"] = stages_m

    doc_m, bin_m_compact, gc_master = gc.compact_glb_bin(doc_m, bin_m)
    gc.write_glb_raw(out_master_path, doc_m, bin_m_compact)
    master_bytes = Path(out_master_path).stat().st_size
    master_sha256 = hashlib.sha256(Path(out_master_path).read_bytes()).hexdigest()
    master_snap = _snapshot_custom_attributes(doc_m, bin_m_compact)
    master_inventory = compute_glb_byte_inventory(doc_m, bin_m_compact, master_bytes)

    receipt: dict[str, Any] = {
        "input_glb": str(in_p),
        "master_glb": str(out_master_path),
        "master_sha256": master_sha256,
        "master_size_bytes": int(master_bytes),
        "master_byte_inventory": master_inventory,
        "master_bin_compaction": gc_master,
        "mikktspace_tangents": tangent_stats,
        "ktx2_glb": None,
    }

    if out_ktx2_path is None:
        return receipt

    ktx_exe = find_ktx_binary(ktx_bin)
    doc_k = copy.deepcopy(doc_m)
    bin_k = bytearray(bin_m_compact)

    roles = classify_image_roles(doc_k)
    images = doc_k.get("images") or []
    bvs = doc_k.setdefault("bufferViews", [])
    textures = doc_k.get("textures") or []

    tex_reports: list[dict[str, Any]] = []
    est_rgba8_mip_bytes = 0
    est_8bpp_mip_bytes = 0

    for im_i, img in enumerate(images):
        bv_idx = img.get("bufferView")
        mime = str(img.get("mimeType") or "")
        if bv_idx is None or mime == "image/ktx2":
            continue
        bv = bvs[int(bv_idx)]
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        png_blob = bytes(bin_k[off : off + ln])
        role = roles.get(im_i, "srgb_color")
        im_name = str(img.get("name") or f"image_{im_i}")

        ktx2_blob, psnr_db, (w, h, _ch), extra_metrics = encode_png_to_ktx2_uastc(
            png_blob,
            role,
            ktx_exe,
            zstd_level=zstd_level,
            generate_mipmaps=True,
            strict_dimensions=strict_ktx2_dimensions,
            image_label=f"images[{im_i}] ({im_name})",
        )
        if psnr_db < float(min_psnr_db):
            _andon(
                f"Gate S5 KTX2 UASTC transcode PSNR {psnr_db:.2f} dB < {min_psnr_db:.2f} dB "
                f"on image {im_i} ({im_name!r}, role={role})"
            )

        pad = (4 - (len(bin_k) % 4)) % 4
        if pad:
            bin_k.extend(b"\x00" * pad)
        new_off = len(bin_k)
        bin_k.extend(ktx2_blob)
        new_bv_i = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": new_off, "byteLength": len(ktx2_blob)})

        img["bufferView"] = new_bv_i
        img["mimeType"] = "image/ktx2"
        img.pop("uri", None)

        # Analytical dimension-based texture memory model: RGBA8 (32 bpp) vs BC7/ASTC_4x4 (8 bpp) * 4/3 mip chain
        est_rgba8_mip_bytes += int(round(w * h * 4 * (4.0 / 3.0)))
        est_8bpp_mip_bytes += int(round(w * h * 1 * (4.0 / 3.0)))

        tex_reports.append(
            {
                "image_index": im_i,
                "name": im_name,
                "role": role,
                "width": w,
                "height": h,
                "png_bytes": ln,
                "ktx2_bytes": len(ktx2_blob),
                "transcode_psnr_db": round(psnr_db, 3),
                **extra_metrics,
            }
        )

    converted_textures = 0
    for tx in textures:
        tx_exts = tx.get("extensions") or {}
        src_i = tx.get("source")
        if src_i is None and isinstance(tx_exts.get("EXT_texture_webp"), dict):
            src_i = tx_exts["EXT_texture_webp"].get("source")
        if src_i is not None and 0 <= int(src_i) < len(images):
            if images[int(src_i)].get("mimeType") == "image/ktx2":
                tx.pop("source", None)
                tx_exts.pop("EXT_texture_webp", None)
                tx_exts["KHR_texture_basisu"] = {"source": int(src_i)}
                tx["extensions"] = tx_exts
                converted_textures += 1

    if converted_textures > 0:
        exts_used = [e for e in (doc_k.get("extensionsUsed") or []) if e != "EXT_texture_webp"]
        if "KHR_texture_basisu" not in exts_used:
            exts_used.append("KHR_texture_basisu")
        doc_k["extensionsUsed"] = exts_used

        exts_req = [
            e
            for e in (doc_k.get("extensionsRequired") or [])
            if e not in APPEARANCE_ONLY_EXTENSIONS and e != "EXT_texture_webp"
        ]
        if "KHR_texture_basisu" not in exts_req:
            exts_req.append("KHR_texture_basisu")
        doc_k["extensionsRequired"] = exts_req

    asset_extras_k = doc_k.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages_k = list(asset_extras_k.get("facet_stages") or [])
    if "dual_glb_pack_ktx2" not in stages_k:
        stages_k.append("dual_glb_pack_ktx2")
    asset_extras_k["facet_stages"] = stages_k

    doc_k, bin_k_compact, gc_ktx2 = gc.compact_glb_bin(doc_k, bin_k)
    gc.write_glb_raw(out_ktx2_path, doc_k, bin_k_compact)

    ktx2_snap = _snapshot_custom_attributes(doc_k, bin_k_compact)
    preserved_custom_attrs = _verify_attribute_survival(master_snap, ktx2_snap)
    ktx2_bytes_disk = Path(out_ktx2_path).stat().st_size
    ktx2_sha256 = hashlib.sha256(Path(out_ktx2_path).read_bytes()).hexdigest()
    ktx2_inventory = compute_glb_byte_inventory(doc_k, bin_k_compact, ktx2_bytes_disk)

    min_psnr_measured = min((r["transcode_psnr_db"] for r in tex_reports), default=99.0)
    est_reduction_pct = (
        round(100.0 * (1.0 - float(est_8bpp_mip_bytes) / float(max(est_rgba8_mip_bytes, 1))), 2)
        if est_rgba8_mip_bytes > 0
        else 0.0
    )

    receipt.update(
        {
            "ktx2_glb": str(out_ktx2_path),
            "ktx2_sha256": ktx2_sha256,
            "ktx2_size_bytes": int(ktx2_bytes_disk),
            "ktx2_byte_inventory": ktx2_inventory,
            "ktx2_bin_compaction": gc_ktx2,
            "ktx2_textures_encoded": converted_textures,
            "min_transcode_psnr_db": round(min_psnr_measured, 3),
            "estimated_texture_memory_model": "rgba8_32bpp_to_block_8bpp_with_4_over_3_mip_factor",
            "estimated_texture_memory_rgba8_mip_bytes": est_rgba8_mip_bytes,
            "estimated_texture_memory_8bpp_mip_bytes": est_8bpp_mip_bytes,
            "estimated_texture_memory_reduction_pct": est_reduction_pct,
            "estimated_gpu_vram_png_bytes": est_rgba8_mip_bytes,
            "estimated_gpu_vram_ktx2_bytes": est_8bpp_mip_bytes,
            "estimated_gpu_vram_reduction_pct": est_reduction_pct,
            "attribute_survival_method": "sha256_exact_decoded_accessor_and_morph_bytes",
            "preserved_custom_attributes": preserved_custom_attrs,
            "textures": tex_reports,
        }
    )
    return receipt


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Emit dual lossless *_master.glb (PNG) and supercompressed *_ktx2.glb (UASTC+Zstd KHR_texture_basisu)."
    )
    ap.add_argument("--glb", required=True, help="Input GLB path.")
    ap.add_argument("--out-master", required=True, help="Output lossless PNG *_master.glb path.")
    ap.add_argument("--out-ktx2", default=None, help="Optional output UASTC+Zstd *_ktx2.glb path.")
    ap.add_argument("--ktx-bin", default=None, help="Optional explicit path to Khronos `ktx` v4+ CLI binary.")
    ap.add_argument("--zstd-level", type=int, default=18, help="Zstandard supercompression level [1..22] (default: 18).")
    ap.add_argument("--min-psnr-db", type=float, default=32.0, help="Gate S5 minimum UASTC transcode PSNR in dB (default: 32.0).")
    ap.add_argument("--strict-ktx2-dimensions", action="store_true", help="Refuse rather than pad textures whose width/height are not multiples of 4.")
    ap.add_argument("--no-ensure-tangents", action="store_true", help="Skip automatic MikkTSpace TANGENT check.")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.zstd_level < 1 or args.zstd_level > 22:
        _andon(f"--zstd-level {args.zstd_level} outside [1, 22]")
    receipt = pack_dual_deliverable_glbs(
        args.glb,
        args.out_master,
        args.out_ktx2,
        ktx_bin=args.ktx_bin,
        zstd_level=args.zstd_level,
        min_psnr_db=args.min_psnr_db,
        ensure_tangents=not bool(args.no_ensure_tangents),
        strict_ktx2_dimensions=bool(args.strict_ktx2_dimensions),
    )
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="ascii")
    print(
        "DUAL GLB PACK OK: "
        + json.dumps(
            {
                "master": receipt["master_glb"],
                "ktx2": receipt["ktx2_glb"],
                "min_psnr_db": receipt.get("min_transcode_psnr_db"),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
