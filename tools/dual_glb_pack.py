#!/usr/bin/env python3
"""Dual-deliverable glTF 2.0 packer: lossless *_master.glb + UASTC+Zstd *_ktx2.glb.

Implements Step 11 and Gates S4/S5 of the Facet 2027 pipeline:
  1. *_master.glb:
     - Lossless PNG embedded textures (compatible with Blender 5.2/5.3 io_scene_gltf2
       where KhronosGroup/glTF-Blender-IO#1920 leaves KTX2 import unimplemented, and
       with Unreal Engine 5.5+ Interchange).
     - Final-UV MikkTSpace TANGENT (VEC4) ensured on all UV-mapped render primitives.
     - Exact preservation of _CLOTH_PIN, _WIND_WEIGHT, JOINTS_0, WEIGHTS_0, skins,
       animations, and morph targets (never runs gltfpack attribute stripping).
     - Material appearance extensions kept strictly in extensionsUsed (never extensionsRequired).
     - Unreachable bufferViews garbage-collected (0 orphaned bufferViews).

  2. *_ktx2.glb:
     - Encodes every embedded PNG to KTX2 UASTC + RDO + Zstd (level 18) + full mipmaps
       via Khronos KTX-Software v4.4+ (`ktx create` CLI, or synthetic test stub only in
       unit tests when explicitly opted in via --ktx-bin).
     - Assigns exact KHR_DF_TRANSFER_SRGB on color textures (baseColor, emissive,
       sheenColor, specularColor) and KHR_DF_TRANSFER_LINEAR on non-color textures
       (metallicRoughness, occlusion, normal, clearcoat, anisotropy, transmission, thickness).
     - Uses RGB UASTC (without RRRG --normal-mode swizzle by default) so Godot 4.4+,
       Three.js/WebGPU, and standard BasisU transcoders decode OpenGL +Y normals directly.
     - Declares KHR_texture_basisu in BOTH extensionsUsed and extensionsRequired when
       KTX2-only texture entries omit fallback PNG texture.source (Gate S4).
     - Transcodes each encoded KTX2 base mip via `ktx extract --transcode rgba8` to
       measure PSNR (dB) against *_master.glb and enforces >= --min-psnr-db (Gate S5).
"""

from __future__ import annotations

import argparse
import copy
import io
import json
import math
import os
from pathlib import Path
import shutil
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
        # Normal role takes precedence over generic linear_data; srgb_color stays srgb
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

    for im_i in range(len(doc.get("images") or [])):
        roles.setdefault(im_i, "srgb_color")
    return roles


def compute_psnr_db(ref_u8: np.ndarray, test_u8: np.ndarray) -> float:
    """Compute Peak Signal-to-Noise Ratio (dB) over matching channels of two uint8 images."""
    c = min(ref_u8.shape[2], test_u8.shape[2]) if ref_u8.ndim == 3 else 1
    a = ref_u8[..., :c].astype(np.float64) if ref_u8.ndim == 3 else ref_u8.astype(np.float64)
    b = test_u8[..., :c].astype(np.float64) if test_u8.ndim == 3 else test_u8.astype(np.float64)
    mse = float(np.mean((a - b) ** 2))
    if mse <= 1e-12:
        return 99.0
    return float(10.0 * math.log10((255.0 * 255.0) / mse))


def encode_png_to_ktx2_uastc(
    png_bytes: bytes,
    role: str,
    ktx_bin: Path,
    *,
    zstd_level: int = 18,
    generate_mipmaps: bool = True,
) -> tuple[bytes, float, tuple[int, int, int]]:
    """Encode an embedded PNG to UASTC+Zstd KTX2 and measure transcoded RGBA8 PSNR (dB)."""
    with Image.open(io.BytesIO(png_bytes)) as im:
        has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in im.info)
        target_mode = "RGBA" if has_alpha else "RGB"
        src_arr = np.asarray(im.convert(target_mode), dtype=np.uint8)

    h, w, ch = src_arr.shape
    if role == "srgb_color":
        vk_fmt = "R8G8B8A8_SRGB" if ch == 4 else "R8G8B8_SRGB"
        tf_flag = "srgb"
        uastc_q = "2"
        rdo_l = "1.0"
    elif role == "linear_normal":
        vk_fmt = "R8G8B8A8_UNORM" if ch == 4 else "R8G8B8_UNORM"
        tf_flag = "linear"
        uastc_q = "3"
        rdo_l = "0.5"
    else:
        vk_fmt = "R8G8B8A8_UNORM" if ch == 4 else "R8G8B8_UNORM"
        tf_flag = "linear"
        uastc_q = "2"
        rdo_l = "0.75"

    with tempfile.TemporaryDirectory(prefix="facet_ktx2_") as tmp_d:
        td = Path(tmp_d)
        in_png = td / "in.png"
        out_ktx2 = td / "out.ktx2"
        dec_png = td / "decoded.png"
        Image.fromarray(src_arr, mode=target_mode).save(in_png, format="PNG")

        cmd = [
            str(ktx_bin),
            "create",
            "--format",
            vk_fmt,
            "--assign-tf",
            tf_flag,
            "--encode",
            "uastc",
            "--uastc-quality",
            uastc_q,
            "--uastc-rdo",
            "--uastc-rdo-l",
            rdo_l,
            "--zstd",
            str(int(zstd_level)),
        ]
        # Avoid mipmap generation on tiny 1x1 or 2x2 procedural swatches where mip filters edge-clamp
        if generate_mipmaps and min(w, h) >= 4:
            cmd.append("--generate-mipmap")
        cmd.extend([str(in_png), str(out_ktx2)])

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=180,
            check=False,
        )
        if proc.returncode != 0 or not out_ktx2.is_file():
            err = (proc.stderr or proc.stdout).strip()
            _andon(f"`ktx create` failed (exit {proc.returncode}, role={role}, fmt={vk_fmt}): {err}")

        ktx2_bytes = out_ktx2.read_bytes()
        if len(ktx2_bytes) < 12 or ktx2_bytes[:12] != b"\xabKTX 20\xbb\r\n\x1a\n":
            _andon("encoded KTX2 output lacks standard 12-byte KTX 2.0 identifier magic")

        # Transcode level 0 back to RGBA8 PNG to verify lossless/high-PSNR transcode integrity (Gate S5)
        ext_cmd = [
            str(ktx_bin),
            "extract",
            "--transcode",
            "rgba8",
            "--level",
            "0",
            str(out_ktx2),
            str(dec_png),
        ]
        proc_ext = subprocess.run(
            ext_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
        if proc_ext.returncode != 0 or not dec_png.is_file():
            err_e = (proc_ext.stderr or proc_ext.stdout).strip()
            _andon(f"`ktx extract --transcode rgba8` failed (exit {proc_ext.returncode}): {err_e}")

        with Image.open(dec_png) as dec_im:
            dec_arr = np.asarray(dec_im.convert(target_mode), dtype=np.uint8)

    psnr_db = compute_psnr_db(src_arr, dec_arr)
    return ktx2_bytes, psnr_db, (w, h, ch)


def _snapshot_custom_attributes(doc: dict[str, Any], bin_bytes: bytes | bytearray) -> dict[str, Any]:
    """Capture custom vertex attribute digests (_CLOTH_PIN, _WIND_WEIGHT, TANGENT, JOINTS_0, WEIGHTS_0)."""
    snap: dict[str, Any] = {}
    for mi, mesh in enumerate(doc.get("meshes") or []):
        for pi, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            tracked = {}
            for key in sorted(attrs.keys()):
                if key.startswith("_") or key in ("POSITION", "NORMAL", "TANGENT", "JOINTS_0", "WEIGHTS_0"):
                    arr = mkt.read_accessor_array(doc, bin_bytes, int(attrs[key]))
                    tracked[key] = {
                        "shape": list(arr.shape),
                        "dtype": str(arr.dtype),
                        "sum_f64": float(np.sum(arr.astype(np.float64))),
                    }
            snap[f"{mi}:{pi}"] = {
                "attributes": tracked,
                "target_count": len(prim.get("targets") or []),
            }
    return snap


def _verify_attribute_survival(master_snap: dict[str, Any], ktx2_snap: dict[str, Any]) -> list[str]:
    """Ensure every vertex attribute (including _CLOTH_PIN and _WIND_WEIGHT) and morph target survived identically."""
    if set(master_snap.keys()) != set(ktx2_snap.keys()):
        _andon(f"primitive count mismatch between master and ktx2 GLB ({ sorted(master_snap) } vs { sorted(ktx2_snap) })")
    preserved_custom: set[str] = set()
    for pk, m_rec in master_snap.items():
        k_rec = ktx2_snap[pk]
        if m_rec["target_count"] != k_rec["target_count"]:
            _andon(f"morph target count mismatch on prim {pk}: {m_rec['target_count']} != {k_rec['target_count']}")
        m_at = m_rec["attributes"]
        k_at = k_rec["attributes"]
        if set(m_at.keys()) != set(k_at.keys()):
            _andon(f"attribute set mismatch on prim {pk}: {sorted(m_at)} != {sorted(k_at)}")
        for ak, av in m_at.items():
            kv = k_at[ak]
            if av["shape"] != kv["shape"] or abs(av["sum_f64"] - kv["sum_f64"]) > 1e-4:
                _andon(f"attribute data drift on prim {pk} attr {ak}: {av} != {kv}")
            if ak.startswith("_"):
                preserved_custom.add(ak)
    return sorted(preserved_custom)


def pack_dual_deliverable_glbs(
    in_glb_path: str | Path,
    out_master_path: str | Path,
    out_ktx2_path: str | Path | None = None,
    *,
    ktx_bin: str | Path | None = None,
    zstd_level: int = 18,
    min_psnr_db: float = 32.0,
    ensure_tangents: bool = True,
) -> dict[str, Any]:
    """Produce *_master.glb (lossless PNG) and optional *_ktx2.glb (UASTC+Zstd KHR_texture_basisu)."""
    in_p = Path(in_glb_path)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")

    doc_m, bin_m = gc.read_glb_raw(in_p)

    tangent_stats = None
    if ensure_tangents:
        tangent_stats = mkt.ensure_glb_tangents(doc_m, bin_m, force_recompute=False)

    # Normalize any EXT_texture_webp images on *_master.glb into core lossless image/png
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

    # Sanitize extensionsRequired on master GLB: appearance extensions belong strictly in extensionsUsed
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
    master_snap = _snapshot_custom_attributes(doc_m, bin_m_compact)

    receipt: dict[str, Any] = {
        "input_glb": str(in_p),
        "master_glb": str(out_master_path),
        "master_size_bytes": int(master_bytes),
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
    png_vram_bytes = 0
    ktx2_vram_bytes = 0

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

        ktx2_blob, psnr_db, (w, h, _ch) = encode_png_to_ktx2_uastc(
            png_blob, role, ktx_exe, zstd_level=zstd_level, generate_mipmaps=True
        )
        if psnr_db < float(min_psnr_db):
            _andon(
                f"Gate S5 KTX2 UASTC transcode PSNR {psnr_db:.2f} dB < {min_psnr_db:.2f} dB "
                f"on image {im_i} ({img.get('name', 'unnamed')!r}, role={role})"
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

        # RGBA8 decoded + mips (~4/3) = 4 * w * h * 4/3 vs BC7/ASTC4x4 UASTC 8 bpp (1 byte/px * 4/3)
        png_vram_bytes += int(round(w * h * 4 * (4.0 / 3.0)))
        ktx2_vram_bytes += int(round(w * h * 1 * (4.0 / 3.0)))

        tex_reports.append(
            {
                "image_index": im_i,
                "name": str(img.get("name") or f"image_{im_i}"),
                "role": role,
                "width": w,
                "height": h,
                "png_bytes": ln,
                "ktx2_bytes": len(ktx2_blob),
                "transcode_psnr_db": round(psnr_db, 3),
            }
        )

    # Convert textures referencing image/ktx2 sources to KHR_texture_basisu extension bindings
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

    # Garbage-collect the old PNG bufferViews out of *_ktx2.glb!
    doc_k, bin_k_compact, gc_ktx2 = gc.compact_glb_bin(doc_k, bin_k)
    gc.write_glb_raw(out_ktx2_path, doc_k, bin_k_compact)

    ktx2_snap = _snapshot_custom_attributes(doc_k, bin_k_compact)
    preserved_custom_attrs = _verify_attribute_survival(master_snap, ktx2_snap)
    ktx2_bytes_disk = Path(out_ktx2_path).stat().st_size

    min_psnr_measured = min((r["transcode_psnr_db"] for r in tex_reports), default=99.0)
    vram_reduction_pct = (
        round(100.0 * (1.0 - float(ktx2_vram_bytes) / float(max(png_vram_bytes, 1))), 2)
        if png_vram_bytes > 0
        else 0.0
    )

    receipt.update(
        {
            "ktx2_glb": str(out_ktx2_path),
            "ktx2_size_bytes": int(ktx2_bytes_disk),
            "ktx2_bin_compaction": gc_ktx2,
            "ktx2_textures_encoded": converted_textures,
            "min_transcode_psnr_db": round(min_psnr_measured, 3),
            "estimated_gpu_vram_png_bytes": png_vram_bytes,
            "estimated_gpu_vram_ktx2_bytes": ktx2_vram_bytes,
            "estimated_gpu_vram_reduction_pct": vram_reduction_pct,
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
