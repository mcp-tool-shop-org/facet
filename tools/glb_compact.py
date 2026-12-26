#!/usr/bin/env python3
"""Binary bufferView garbage collection and IEC 61966-2-1 linear-light helpers for glTF 2.0 GLBs.

Walks live bufferView references across accessors (including sparse indices and
sparse values), images, and extension payloads, rebuilds a 4-byte-aligned BIN
chunk without orphaned byte slices, and remaps all bufferView indices in place.

Also provides vectorized IEC 61966-2-1 sRGB <-> linear RGB transfer functions
and physical linear Rec.709 luminance helpers shared across PBR tools and gates.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys
from typing import Any

import numpy as np

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def srgb_to_linear(srgb_01: Any) -> np.ndarray:
    """Convert normalized [0, 1] sRGB values to linear light per IEC 61966-2-1."""
    c = np.clip(np.asarray(srgb_01, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, np.power((c + 0.055) / 1.055, 2.4))


def linear_to_srgb(lin_01: Any) -> np.ndarray:
    """Convert normalized [0, 1] linear-light values to sRGB per IEC 61966-2-1."""
    x = np.clip(np.asarray(lin_01, dtype=np.float64), 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


def linear_rec709_luminance(srgb_01: Any) -> np.ndarray:
    """Compute physical linear Rec.709 luminance Y from [0, 1] sRGB RGB(A) array."""
    lin = srgb_to_linear(srgb_01)
    return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]


def perceptual_srgb_luma_from_srgb(srgb_01: Any) -> np.ndarray:
    """Return IEC 61966-2-1 sRGB-encoded equivalent of physical linear Rec.709 luminance.

    On neutral greys (s, s, s) this equals s identically while accurately
    measuring true physical luminance on saturated primaries.
    """
    return linear_to_srgb(linear_rec709_luminance(srgb_01))


def read_glb_raw(path: str | Path) -> tuple[dict[str, Any], bytearray]:
    """Parse a binary glTF 2.0 (.glb) into (json_doc, mutable_bin_bytes)."""
    raw = Path(path).read_bytes()
    if len(raw) < 20:
        _andon(f"truncated GLB header (<20 bytes): {path}")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        _andon(f"invalid GLB magic/version in {path} (magic=0x{magic:08x}, version={version})")
    if total_len > len(raw):
        _andon(f"truncated GLB payload in {path} ({len(raw)} < {total_len})")

    offset = 12
    json_doc: dict[str, Any] | None = None
    bin_blob = bytearray()
    while offset + 8 <= total_len:
        c_len, c_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        c_data = raw[offset : offset + c_len]
        offset += c_len
        if c_type == CHUNK_JSON and json_doc is None:
            json_doc = json.loads(c_data.decode("utf-8"))
        elif c_type == CHUNK_BIN and not bin_blob:
            bin_blob = bytearray(c_data)

    if json_doc is None:
        _andon(f"missing JSON chunk in {path}")
    return json_doc, bin_blob


def write_glb_raw(path: str | Path, doc: dict[str, Any], bin_bytes: bytes | bytearray) -> None:
    """Write a 4-byte-aligned glTF 2.0 (.glb) file."""
    b_raw = bytes(bin_bytes)
    b_pad = (4 - (len(b_raw) % 4)) % 4
    if b_pad:
        b_raw += b"\x00" * b_pad
    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(b_raw)
    elif len(b_raw) > 0:
        doc["buffers"] = [{"byteLength": len(b_raw)}]

    j_raw = json.dumps(doc, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    j_pad = (4 - (len(j_raw) % 4)) % 4
    if j_pad:
        j_raw += b" " * j_pad

    total_len = 12 + 8 + len(j_raw) + (8 + len(b_raw) if len(b_raw) > 0 else 0)
    out_p = Path(path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("wb") as fh:
        fh.write(struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len))
        fh.write(struct.pack("<II", len(j_raw), CHUNK_JSON))
        fh.write(j_raw)
        if len(b_raw) > 0:
            fh.write(struct.pack("<II", len(b_raw), CHUNK_BIN))
            fh.write(b_raw)


def _collect_extension_bv_refs(obj: Any, live: set[int]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "bufferView" and isinstance(v, int) and not isinstance(v, bool):
                live.add(int(v))
            else:
                _collect_extension_bv_refs(v, live)
    elif isinstance(obj, list):
        for item in obj:
            _collect_extension_bv_refs(item, live)


def _remap_extension_bv_refs(obj: Any, remap: dict[int, int]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "bufferView" and isinstance(v, int) and not isinstance(v, bool) and int(v) in remap:
                obj[k] = remap[int(v)]
            else:
                _remap_extension_bv_refs(v, remap)
    elif isinstance(obj, list):
        for item in obj:
            _remap_extension_bv_refs(item, remap)


def _walk_material_texture_infos(obj: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict) and k.endswith("Texture") and isinstance(v.get("index"), int) and not isinstance(v.get("index"), bool):
                out.append(v)
            else:
                out.extend(_walk_material_texture_infos(v))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_walk_material_texture_infos(item))
    return out


def prune_unreachable_gltf_objects(doc: dict[str, Any]) -> dict[str, int]:
    """Prune unreachable accessors, textures, and images and remap live indices in place."""
    removed_acc = 0
    removed_tex = 0
    removed_img = 0

    old_accs = list(doc.get("accessors") or [])
    if old_accs and (doc.get("meshes") or doc.get("skins") or doc.get("animations")):
        live_accs: set[int] = set()
        for mesh in doc.get("meshes") or []:
            for prim in mesh.get("primitives") or []:
                if "indices" in prim and prim["indices"] is not None:
                    live_accs.add(int(prim["indices"]))
                for aidx in (prim.get("attributes") or {}).values():
                    if aidx is not None:
                        live_accs.add(int(aidx))
                for tgt in prim.get("targets") or []:
                    if isinstance(tgt, dict):
                        for taidx in tgt.values():
                            if taidx is not None:
                                live_accs.add(int(taidx))
        for skin in doc.get("skins") or []:
            if "inverseBindMatrices" in skin and skin["inverseBindMatrices"] is not None:
                live_accs.add(int(skin["inverseBindMatrices"]))
        for anim in doc.get("animations") or []:
            for samp in anim.get("samplers") or []:
                if "input" in samp and samp["input"] is not None:
                    live_accs.add(int(samp["input"]))
                if "output" in samp and samp["output"] is not None:
                    live_accs.add(int(samp["output"]))

        for ai in live_accs:
            if ai < 0 or ai >= len(old_accs):
                _andon(f"live accessor reference {ai} out of range [0, {len(old_accs)})")

        if len(live_accs) < len(old_accs):
            ordered_acc = sorted(live_accs)
            acc_remap = {old_i: new_i for new_i, old_i in enumerate(ordered_acc)}
            doc["accessors"] = [old_accs[old_i] for old_i in ordered_acc]
            removed_acc = len(old_accs) - len(ordered_acc)
            for mesh in doc.get("meshes") or []:
                for prim in mesh.get("primitives") or []:
                    if "indices" in prim and prim["indices"] is not None:
                        prim["indices"] = acc_remap[int(prim["indices"])]
                    attrs = prim.get("attributes") or {}
                    for ak, av in list(attrs.items()):
                        if av is not None:
                            attrs[ak] = acc_remap[int(av)]
                    for tgt in prim.get("targets") or []:
                        if isinstance(tgt, dict):
                            for tk, tv in list(tgt.items()):
                                if tv is not None:
                                    tgt[tk] = acc_remap[int(tv)]
            for skin in doc.get("skins") or []:
                if "inverseBindMatrices" in skin and skin["inverseBindMatrices"] is not None:
                    skin["inverseBindMatrices"] = acc_remap[int(skin["inverseBindMatrices"])]
            for anim in doc.get("animations") or []:
                for samp in anim.get("samplers") or []:
                    if "input" in samp and samp["input"] is not None:
                        samp["input"] = acc_remap[int(samp["input"])]
                    if "output" in samp and samp["output"] is not None:
                        samp["output"] = acc_remap[int(samp["output"])]

    old_texs = list(doc.get("textures") or [])
    if old_texs and doc.get("materials") is not None:
        tex_infos = _walk_material_texture_infos(doc.get("materials") or [])
        live_texs = {int(ti["index"]) for ti in tex_infos}
        for ti_idx in live_texs:
            if ti_idx < 0 or ti_idx >= len(old_texs):
                _andon(f"live texture reference {ti_idx} out of range [0, {len(old_texs)})")
        if len(live_texs) < len(old_texs):
            ordered_tex = sorted(live_texs)
            tex_remap = {old_i: new_i for new_i, old_i in enumerate(ordered_tex)}
            doc["textures"] = [old_texs[old_i] for old_i in ordered_tex]
            removed_tex = len(old_texs) - len(ordered_tex)
            for ti in tex_infos:
                ti["index"] = tex_remap[int(ti["index"])]
            if not doc["textures"]:
                doc.pop("textures", None)

    old_imgs = list(doc.get("images") or [])
    if old_imgs and (doc.get("materials") is not None or doc.get("textures") is not None):
        cur_texs = doc.get("textures") or []
        live_imgs: set[int] = set()
        for tx in cur_texs:
            if "source" in tx and tx["source"] is not None:
                live_imgs.add(int(tx["source"]))
            for ext_d in (tx.get("extensions") or {}).values():
                if isinstance(ext_d, dict) and "source" in ext_d and ext_d["source"] is not None:
                    live_imgs.add(int(ext_d["source"]))
        for im_i in live_imgs:
            if im_i < 0 or im_i >= len(old_imgs):
                _andon(f"live image reference {im_i} out of range [0, {len(old_imgs)})")
        if len(live_imgs) < len(old_imgs):
            ordered_img = sorted(live_imgs)
            img_remap = {old_i: new_i for new_i, old_i in enumerate(ordered_img)}
            doc["images"] = [old_imgs[old_i] for old_i in ordered_img]
            removed_img = len(old_imgs) - len(ordered_img)
            for tx in cur_texs:
                if "source" in tx and tx["source"] is not None:
                    tx["source"] = img_remap[int(tx["source"])]
                for ext_d in (tx.get("extensions") or {}).values():
                    if isinstance(ext_d, dict) and "source" in ext_d and ext_d["source"] is not None:
                        ext_d["source"] = img_remap[int(ext_d["source"])]
            if not doc["images"]:
                doc.pop("images", None)

    # Clean up stale texture format extensions when no live texture uses them
    cur_texs_after = doc.get("textures") or []
    for tex_ext in ("EXT_texture_webp", "KHR_texture_basisu"):
        still_used = any(tex_ext in (tx.get("extensions") or {}) for tx in cur_texs_after)
        if not still_used:
            if "extensionsUsed" in doc:
                eu = [e for e in (doc.get("extensionsUsed") or []) if e != tex_ext]
                if eu:
                    doc["extensionsUsed"] = eu
                else:
                    doc.pop("extensionsUsed", None)
            if "extensionsRequired" in doc:
                er = [e for e in (doc.get("extensionsRequired") or []) if e != tex_ext]
                if er:
                    doc["extensionsRequired"] = er
                else:
                    doc.pop("extensionsRequired", None)

    return {
        "unused_accessors_removed": removed_acc,
        "unused_textures_removed": removed_tex,
        "unused_images_removed": removed_img,
    }


def collect_live_buffer_views(doc: dict[str, Any]) -> set[int]:
    """Return the set of all reachable bufferView indices in a glTF JSON document."""
    live: set[int] = set()
    for acc in doc.get("accessors") or []:
        if "bufferView" in acc and acc["bufferView"] is not None:
            live.add(int(acc["bufferView"]))
        sparse = acc.get("sparse")
        if isinstance(sparse, dict):
            idx_d = sparse.get("indices")
            if isinstance(idx_d, dict) and "bufferView" in idx_d and idx_d["bufferView"] is not None:
                live.add(int(idx_d["bufferView"]))
            val_d = sparse.get("values")
            if isinstance(val_d, dict) and "bufferView" in val_d and val_d["bufferView"] is not None:
                live.add(int(val_d["bufferView"]))

    for img in doc.get("images") or []:
        if "bufferView" in img and img["bufferView"] is not None:
            live.add(int(img["bufferView"]))
        if "extensions" in img:
            _collect_extension_bv_refs(img["extensions"], live)

    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            if "extensions" in prim:
                _collect_extension_bv_refs(prim["extensions"], live)

    if "extensions" in doc:
        _collect_extension_bv_refs(doc["extensions"], live)

    return live


def compact_glb_bin(
    doc: dict[str, Any],
    bin_bytes: bytes | bytearray,
    *,
    prune_unused: bool = True,
) -> tuple[dict[str, Any], bytearray, dict[str, int]]:
    """Garbage-collect unreachable glTF objects/bufferViews and pack a 4-byte-aligned BIN chunk.

    Mutates ``doc`` in place (updating ``bufferViews``, ``buffers[0].byteLength``,
    and all ``bufferView`` index references) and returns ``(doc, new_bin, stats)``.
    """
    pruned_stats = (
        prune_unreachable_gltf_objects(doc)
        if prune_unused
        else {"unused_accessors_removed": 0, "unused_textures_removed": 0, "unused_images_removed": 0}
    )
    old_bvs = list(doc.get("bufferViews") or [])
    old_bin_len = len(bin_bytes)
    if not old_bvs:
        if doc.get("buffers"):
            doc["buffers"][0]["byteLength"] = 0
        return doc, bytearray(), {
            "buffer_views_before": 0,
            "buffer_views_after": 0,
            "orphaned_views_removed": 0,
            "bytes_before": old_bin_len,
            "bytes_after": 0,
            "reclaimed_bytes": old_bin_len,
            **pruned_stats,
        }

    live = collect_live_buffer_views(doc)
    for bv_i in live:
        if bv_i < 0 or bv_i >= len(old_bvs):
            _andon(f"live bufferView reference {bv_i} out of range [0, {len(old_bvs)})")

    ordered_live = sorted(live)
    remap: dict[int, int] = {}
    new_bvs: list[dict[str, Any]] = []
    new_bin = bytearray()

    for new_idx, old_idx in enumerate(ordered_live):
        bv = dict(old_bvs[old_idx])
        buf_idx = int(bv.get("buffer", 0))
        if buf_idx != 0:
            _andon(f"compact_glb_bin supports single BIN buffer 0 only (got buffer={buf_idx})")
        off = int(bv.get("byteOffset", 0))
        length = int(bv.get("byteLength", 0))
        if off < 0 or length < 0 or off + length > old_bin_len:
            _andon(
                f"bufferView {old_idx} slice [{off}:{off + length}] exceeds BIN size {old_bin_len}"
            )
        pad = (4 - (len(new_bin) % 4)) % 4
        if pad:
            new_bin.extend(b"\x00" * pad)
        new_off = len(new_bin)
        new_bin.extend(bin_bytes[off : off + length])
        bv["buffer"] = 0
        bv["byteOffset"] = new_off
        bv["byteLength"] = length
        new_bvs.append(bv)
        remap[old_idx] = new_idx

    tail_pad = (4 - (len(new_bin) % 4)) % 4
    if tail_pad:
        new_bin.extend(b"\x00" * tail_pad)

    for acc in doc.get("accessors") or []:
        if "bufferView" in acc and acc["bufferView"] is not None:
            acc["bufferView"] = remap[int(acc["bufferView"])]
        else:
            # glTF 2.0 JSON Schema forbids byteOffset on accessors that omit bufferView (e.g. sparse zero-base accessors)
            acc.pop("bufferView", None)
            acc.pop("byteOffset", None)
        sparse = acc.get("sparse")
        if isinstance(sparse, dict):
            idx_d = sparse.get("indices")
            if isinstance(idx_d, dict) and "bufferView" in idx_d and idx_d["bufferView"] is not None:
                idx_d["bufferView"] = remap[int(idx_d["bufferView"])]
            val_d = sparse.get("values")
            if isinstance(val_d, dict) and "bufferView" in val_d and val_d["bufferView"] is not None:
                val_d["bufferView"] = remap[int(val_d["bufferView"])]

    for img in doc.get("images") or []:
        if "bufferView" in img and img["bufferView"] is not None:
            img["bufferView"] = remap[int(img["bufferView"])]
        if "extensions" in img:
            _remap_extension_bv_refs(img["extensions"], remap)

    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            if "extensions" in prim:
                _remap_extension_bv_refs(prim["extensions"], remap)

    if "extensions" in doc:
        _remap_extension_bv_refs(doc["extensions"], remap)

    doc["bufferViews"] = new_bvs
    if new_bvs:
        doc["buffers"] = [{"byteLength": len(new_bin)}]
    else:
        doc["buffers"] = []

    stats = {
        "buffer_views_before": len(old_bvs),
        "buffer_views_after": len(new_bvs),
        "orphaned_views_removed": len(old_bvs) - len(new_bvs),
        "bytes_before": old_bin_len,
        "bytes_after": len(new_bin),
        "reclaimed_bytes": old_bin_len - len(new_bin),
        **pruned_stats,
    }
    return doc, new_bin, stats


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Garbage-collect unreachable glTF 2.0 bufferViews and compact the BIN chunk."
    )
    ap.add_argument("--glb", required=True, help="Input GLB file path.")
    ap.add_argument("--out", required=True, help="Output compacted GLB file path.")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    in_p = Path(args.glb)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")
    doc, bin_b = read_glb_raw(in_p)
    doc, compact_bin, stats = compact_glb_bin(doc, bin_b)
    write_glb_raw(args.out, doc, compact_bin)
    receipt = {"in": str(in_p), "out": str(args.out), **stats}
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="ascii")
    print("GLB COMPACT OK: " + json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
