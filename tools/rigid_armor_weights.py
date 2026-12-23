#!/usr/bin/env python3
"""Metallic island skin-weight locking for skinned GLB assets.

Pure Python + NumPy + Pillow (no bpy, no nvdiffrast).
Samples metallicRoughnessTexture blue channel (or metallicFactor scalar) at
TEXCOORD_0, clusters connected metallic mesh islands via triangle adjacency,
and locks JOINTS_0 / WEIGHTS_0 on qualifying islands so rigid plates never
stretch during animation. Geometry, skins, morph targets, and textures are
preserved byte-identically.
"""

from __future__ import annotations

import argparse
import io
import json
import struct
import sys
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

COMPONENT_DTYPES: dict[int, np.dtype[Any]] = {
    5120: np.dtype("<i1"),
    5121: np.dtype("<u1"),
    5122: np.dtype("<i2"),
    5123: np.dtype("<u2"),
    5125: np.dtype("<u4"),
    5126: np.dtype("<f4"),
}

TYPE_COUNTS: dict[str, int] = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT4": 16,
}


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


def _read_accessor(
    js_doc: dict[str, Any],
    bin_bytes: bytes,
    acc_idx: int,
) -> tuple[np.ndarray, int, bool]:
    accessors = js_doc.get("accessors") or []
    views = js_doc.get("bufferViews") or []
    if acc_idx < 0 or acc_idx >= len(accessors):
        raise SystemExit(f"ANDON: accessor index {acc_idx} out of range")
    acc = accessors[acc_idx]
    comp_type = int(acc["componentType"])
    if comp_type not in COMPONENT_DTYPES:
        raise SystemExit(f"ANDON: unsupported componentType {comp_type}")
    acc_type = str(acc["type"])
    if acc_type not in TYPE_COUNTS:
        raise SystemExit(f"ANDON: unsupported accessor type {acc_type!r}")
    dtype = COMPONENT_DTYPES[comp_type]
    ncomp = TYPE_COUNTS[acc_type]
    count = int(acc["count"])
    normalized = bool(acc.get("normalized", False))

    bv_idx = acc.get("bufferView")
    if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(views):
        raise SystemExit(f"ANDON: accessor {acc_idx} missing valid bufferView")
    bv = views[bv_idx]
    bv_offset = int(bv.get("byteOffset", 0))
    acc_offset = int(acc.get("byteOffset", 0))
    start = bv_offset + acc_offset
    item_bytes = dtype.itemsize * ncomp
    stride = int(bv.get("byteStride") or item_bytes)
    end = start + (count - 1) * stride + item_bytes if count > 0 else start
    if start < 0 or end > len(bin_bytes):
        raise SystemExit(f"ANDON: accessor {acc_idx} byte range out of bounds")

    if stride == item_bytes:
        arr = np.frombuffer(bin_bytes, dtype=dtype, count=count * ncomp, offset=start).copy()
        arr = arr.reshape((count, ncomp)) if ncomp > 1 else arr
    else:
        arr = np.empty((count, ncomp), dtype=dtype)
        for i in range(count):
            row_off = start + i * stride
            arr[i] = np.frombuffer(bin_bytes, dtype=dtype, count=ncomp, offset=row_off)
        if ncomp == 1:
            arr = arr.reshape((count,))
    return arr, comp_type, normalized


def _weights_to_float(weights_raw: np.ndarray, comp_type: int, normalized: bool) -> np.ndarray:
    if comp_type == 5126:
        return weights_raw.astype(np.float64)
    if normalized and comp_type == 5121:
        return weights_raw.astype(np.float64) / 255.0
    if normalized and comp_type == 5123:
        return weights_raw.astype(np.float64) / 65535.0
    return weights_raw.astype(np.float64)


def _float_to_weights(weights_f64: np.ndarray, comp_type: int, normalized: bool) -> bytes:
    if comp_type == 5126:
        return np.ascontiguousarray(weights_f64, dtype="<f4").tobytes()
    if normalized and comp_type == 5121:
        q = np.clip(np.round(weights_f64 * 255.0), 0, 255).astype(np.uint8)
        # Guarantee exact integer sum == 255 by adjusting the largest weight.
        diff = 255 - q.sum(axis=1)
        idx = np.argmax(q, axis=1)
        rows = np.arange(q.shape[0])
        q[rows, idx] = np.clip(q[rows, idx].astype(np.int32) + diff, 0, 255).astype(np.uint8)
        return np.ascontiguousarray(q, dtype="<u1").tobytes()
    if normalized and comp_type == 5123:
        q = np.clip(np.round(weights_f64 * 65535.0), 0, 65535).astype(np.uint16)
        diff = 65535 - q.sum(axis=1, dtype=np.int64)
        idx = np.argmax(q, axis=1)
        rows = np.arange(q.shape[0])
        q[rows, idx] = np.clip(q[rows, idx].astype(np.int64) + diff, 0, 65535).astype(np.uint16)
        return np.ascontiguousarray(q, dtype="<u2").tobytes()
    return np.ascontiguousarray(weights_f64, dtype="<f4").tobytes()


def _sample_material_metallic(
    js_doc: dict[str, Any],
    bin_bytes: bytes,
    mat_idx: int | None,
    uvs: np.ndarray | None,
    vert_count: int,
) -> np.ndarray:
    materials = js_doc.get("materials") or []
    if mat_idx is None or mat_idx < 0 or mat_idx >= len(materials):
        return np.zeros(vert_count, dtype=np.float64)
    pbr = materials[mat_idx].get("pbrMetallicRoughness") or {}
    metallic_factor = float(pbr.get("metallicFactor", 1.0))
    mr_ref = pbr.get("metallicRoughnessTexture")
    if not isinstance(mr_ref, dict) or uvs is None or "index" not in mr_ref:
        return np.full(vert_count, np.clip(metallic_factor, 0.0, 1.0), dtype=np.float64)

    textures = js_doc.get("textures") or []
    images = js_doc.get("images") or []
    views = js_doc.get("bufferViews") or []
    tex_idx = int(mr_ref["index"])
    if tex_idx < 0 or tex_idx >= len(textures):
        raise SystemExit(f"ANDON: metallicRoughnessTexture index {tex_idx} out of range")
    tex_obj = textures[tex_idx]
    if "source" in tex_obj and tex_obj["source"] is not None:
        img_idx = int(tex_obj["source"])
    else:
        webp_ext = (tex_obj.get("extensions") or {}).get("EXT_texture_webp") or {}
        if "source" not in webp_ext or webp_ext["source"] is None:
            raise SystemExit(f"ANDON: metallic texture {tex_idx} missing source / EXT_texture_webp")
        img_idx = int(webp_ext["source"])
    if img_idx < 0 or img_idx >= len(images):
        raise SystemExit(f"ANDON: image index {img_idx} out of range")
    bv_idx = images[img_idx].get("bufferView")
    if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(views):
        raise SystemExit(f"ANDON: metallic image {img_idx} missing valid bufferView")
    bv = views[bv_idx]
    start = int(bv.get("byteOffset", 0))
    length = int(bv.get("byteLength", 0))
    blob = bin_bytes[start : start + length]
    pil_img = Image.open(io.BytesIO(blob))
    rgb = np.array(pil_img.convert("RGB"), dtype=np.float64) / 255.0
    h, w, _ = rgb.shape
    metal_ch = rgb[..., 2]  # Blue channel carries metallic in glTF 2.0 MR texture.

    u = np.mod(uvs[:, 0], 1.0)
    v = np.mod(uvs[:, 1], 1.0)
    px = np.clip(np.round(u * float(w - 1)).astype(np.int64), 0, w - 1)
    py = np.clip(np.round(v * float(h - 1)).astype(np.int64), 0, h - 1)
    sampled = metal_ch[py, px] * metallic_factor
    return np.clip(sampled, 0.0, 1.0)


def _find_metallic_islands(
    triangles: np.ndarray,
    metallic_mask: np.ndarray,
    min_island_verts: int,
) -> tuple[list[list[int]], dict[int, set[int]]]:
    vert_count = int(metallic_mask.shape[0])
    adj: dict[int, set[int]] = {i: set() for i in range(vert_count)}
    for tri in triangles:
        a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
        adj[a].add(b)
        adj[a].add(c)
        adj[b].add(a)
        adj[b].add(c)
        adj[c].add(a)
        adj[c].add(b)

    visited = np.zeros(vert_count, dtype=bool)
    islands: list[list[int]] = []
    for start in range(vert_count):
        if not metallic_mask[start] or visited[start]:
            continue
        queue: deque[int] = deque([start])
        visited[start] = True
        island: list[int] = []
        while queue:
            v = queue.popleft()
            island.append(v)
            for nb in adj[v]:
                if metallic_mask[nb] and not visited[nb]:
                    visited[nb] = True
                    queue.append(nb)
        if len(island) >= min_island_verts:
            islands.append(sorted(island))
    return islands, adj


def _vertex_area_weights(positions: np.ndarray | None, triangles: np.ndarray, vert_count: int) -> np.ndarray:
    areas = np.ones(vert_count, dtype=np.float64)
    if positions is None or triangles.shape[0] == 0:
        return areas
    acc = np.zeros(vert_count, dtype=np.float64)
    p0 = positions[triangles[:, 0]]
    p1 = positions[triangles[:, 1]]
    p2 = positions[triangles[:, 2]]
    tri_area = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    for k in range(3):
        np.add.at(acc, triangles[:, k], tri_area / 3.0)
    return np.where(acc > 1e-12, acc, 1e-12)


def _normalize_weights(weights: np.ndarray) -> np.ndarray:
    w = np.where(np.isfinite(weights), np.maximum(weights, 0.0), 0.0)
    sums = w.sum(axis=1)
    zero_mask = sums <= 1e-12
    if np.any(zero_mask):
        w[zero_mask] = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
        sums = w.sum(axis=1)
    return w / sums[:, None]


def _append_buffer_view(
    bin_buf: bytearray,
    js_doc: dict[str, Any],
    payload: bytes,
    target: int | None = None,
) -> int:
    pad = (4 - (len(bin_buf) % 4)) % 4
    if pad:
        bin_buf.extend(b"\x00" * pad)
    offset = len(bin_buf)
    bin_buf.extend(payload)
    views = js_doc.setdefault("bufferViews", [])
    bv_idx = len(views)
    entry: dict[str, Any] = {
        "buffer": 0,
        "byteOffset": offset,
        "byteLength": len(payload),
    }
    if target is not None:
        entry["target"] = target
    views.append(entry)
    buffers = js_doc.setdefault("buffers", [{"byteLength": 0}])
    buffers[0]["byteLength"] = len(bin_buf)
    return bv_idx


def _compute_border_rings(
    island_set: set[int],
    adj: dict[int, set[int]],
    max_ring: int,
) -> dict[int, int]:
    """Map island vertices within max_ring hops of a non-island neighbor to ring distance."""
    if max_ring <= 0:
        return {}
    rings: dict[int, int] = {}
    queue: deque[int] = deque()
    for v in island_set:
        if any(nb not in island_set for nb in adj[v]):
            rings[v] = 1
            queue.append(v)
    while queue:
        v = queue.popleft()
        d = rings[v]
        if d >= max_ring:
            continue
        for nb in adj[v]:
            if nb in island_set and nb not in rings:
                rings[nb] = d + 1
                queue.append(nb)
    return rings


def process_glb(
    in_path: Path,
    out_path: Path | None,
    mode: str,
    metal_threshold: float = 0.55,
    min_island_verts: int = 24,
    blend_ring: int = 1,
    border_alpha: float = 0.35,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Lock skin weights on qualifying metallic islands of a skinned GLB."""
    if mode not in ("dominant", "shoulder_blend"):
        raise SystemExit(f"ANDON: unsupported mode {mode!r}")
    if not (0.0 <= metal_threshold <= 1.0):
        raise SystemExit(f"ANDON: metal_threshold out of [0, 1]: {metal_threshold}")
    if min_island_verts < 1:
        raise SystemExit(f"ANDON: min_island_verts must be >= 1: {min_island_verts}")
    if blend_ring < 0:
        raise SystemExit(f"ANDON: blend_ring must be >= 0: {blend_ring}")
    if not (0.0 <= border_alpha <= 1.0):
        raise SystemExit(f"ANDON: border_alpha out of [0, 1]: {border_alpha}")

    js_doc, orig_bin = read_glb(in_path)
    bin_buf = bytearray(orig_bin)
    meshes = js_doc.get("meshes") or []
    accessors = js_doc.get("accessors") or []

    prim_reports: list[dict[str, Any]] = []
    total_islands_locked = 0
    total_verts_locked = 0

    for mesh_idx, mesh in enumerate(meshes):
        for prim_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                continue
            j_acc_idx = int(attrs["JOINTS_0"])
            w_acc_idx = int(attrs["WEIGHTS_0"])
            joints_orig, j_comp, j_norm = _read_accessor(js_doc, orig_bin, j_acc_idx)
            weights_raw, w_comp, w_norm = _read_accessor(js_doc, orig_bin, w_acc_idx)
            if joints_orig.ndim != 2 or joints_orig.shape[1] != 4:
                raise SystemExit(f"ANDON: JOINTS_0 on mesh {mesh_idx} prim {prim_idx} is not VEC4")
            if weights_raw.ndim != 2 or weights_raw.shape[1] != 4:
                raise SystemExit(f"ANDON: WEIGHTS_0 on mesh {mesh_idx} prim {prim_idx} is not VEC4")

            vert_count = int(joints_orig.shape[0])
            weights_f64 = _weights_to_float(weights_raw, w_comp, w_norm)
            weights_new = weights_f64.copy()
            joints_new = joints_orig.copy()

            positions = None
            if "POSITION" in attrs:
                positions, _, _ = _read_accessor(js_doc, orig_bin, int(attrs["POSITION"]))
                positions = positions.astype(np.float64)
            uvs = None
            if "TEXCOORD_0" in attrs:
                uvs, _, _ = _read_accessor(js_doc, orig_bin, int(attrs["TEXCOORD_0"]))
                uvs = uvs.astype(np.float64)

            if "indices" in prim:
                idx_arr, _, _ = _read_accessor(js_doc, orig_bin, int(prim["indices"]))
                if idx_arr.size % 3 != 0:
                    raise SystemExit(f"ANDON: mesh {mesh_idx} prim {prim_idx} indices not multiple of 3")
                triangles = idx_arr.reshape((-1, 3)).astype(np.int64)
            else:
                tri_count = vert_count // 3
                triangles = np.arange(tri_count * 3, dtype=np.int64).reshape((-1, 3))

            mat_idx = int(prim["material"]) if "material" in prim else None
            metallic = _sample_material_metallic(js_doc, orig_bin, mat_idx, uvs, vert_count)
            metallic_mask = metallic >= metal_threshold
            islands, adj = _find_metallic_islands(triangles, metallic_mask, min_island_verts)
            area_w = _vertex_area_weights(positions, triangles, vert_count)

            island_reports: list[dict[str, Any]] = []
            prim_verts_locked = 0

            for island_id, island_verts in enumerate(islands):
                island_set = set(island_verts)
                joint_totals: dict[int, float] = {}
                for v in island_verts:
                    vw = float(area_w[v])
                    for slot in range(4):
                        wt = float(weights_f64[v, slot])
                        if wt > 0.0:
                            j_id = int(joints_orig[v, slot])
                            joint_totals[j_id] = joint_totals.get(j_id, 0.0) + wt * vw
                if not joint_totals:
                    dom_joint = int(joints_orig[island_verts[0], 0])
                else:
                    dom_joint = max(joint_totals.items(), key=lambda item: (item[1], -item[0]))[0]

                border_rings = (
                    _compute_border_rings(island_set, adj, blend_ring)
                    if mode == "shoulder_blend"
                    else {}
                )

                for v in island_verts:
                    if mode == "shoulder_blend" and v in border_rings:
                        ring_d = border_rings[v]
                        alpha = border_alpha / float(ring_d)
                        blended: dict[int, float] = {dom_joint: 1.0 - alpha}
                        for slot in range(4):
                            wt = float(weights_f64[v, slot]) * alpha
                            if wt > 0.0:
                                j_id = int(joints_orig[v, slot])
                                blended[j_id] = blended.get(j_id, 0.0) + wt
                        top4 = sorted(blended.items(), key=lambda item: (-item[1], item[0]))[:4]
                        j_row = np.zeros(4, dtype=joints_orig.dtype)
                        w_row = np.zeros(4, dtype=np.float64)
                        for slot, (j_id, wt) in enumerate(top4):
                            j_row[slot] = j_id
                            w_row[slot] = wt
                        joints_new[v] = j_row
                        weights_new[v] = w_row
                    else:
                        j_row = np.zeros(4, dtype=joints_orig.dtype)
                        w_row = np.zeros(4, dtype=np.float64)
                        j_row[0] = dom_joint
                        w_row[0] = 1.0
                        joints_new[v] = j_row
                        weights_new[v] = w_row

                prim_verts_locked += len(island_verts)
                island_reports.append(
                    {
                        "island_id": island_id,
                        "vertex_count": len(island_verts),
                        "border_vertices": len(border_rings),
                        "dominant_joint": dom_joint,
                    }
                )

            if prim_verts_locked > 0:
                weights_new = _normalize_weights(weights_new)
                if not np.all(np.isfinite(weights_new)):
                    raise SystemExit("ANDON: non-finite weight generated")
                sums = weights_new.sum(axis=1)
                max_err = float(np.max(np.abs(sums - 1.0)))
                if max_err > 1e-5:
                    raise SystemExit(f"ANDON: weight normalization error {max_err}")

                j_bytes = np.ascontiguousarray(joints_new, dtype=joints_orig.dtype).tobytes()
                w_bytes = _float_to_weights(weights_new, w_comp, w_norm)

                new_j_bv = _append_buffer_view(bin_buf, js_doc, j_bytes)
                new_w_bv = _append_buffer_view(bin_buf, js_doc, w_bytes)

                new_j_acc = dict(accessors[j_acc_idx])
                new_j_acc["bufferView"] = new_j_bv
                new_j_acc["byteOffset"] = 0
                if j_norm:
                    new_j_acc["normalized"] = True
                new_j_acc_idx = len(accessors)
                accessors.append(new_j_acc)

                new_w_acc = dict(accessors[w_acc_idx])
                new_w_acc["bufferView"] = new_w_bv
                new_w_acc["byteOffset"] = 0
                if w_norm:
                    new_w_acc["normalized"] = True
                new_w_acc_idx = len(accessors)
                accessors.append(new_w_acc)

                attrs["JOINTS_0"] = new_j_acc_idx
                attrs["WEIGHTS_0"] = new_w_acc_idx

                total_islands_locked += len(islands)
                total_verts_locked += prim_verts_locked

            prim_reports.append(
                {
                    "mesh_index": mesh_idx,
                    "primitive_index": prim_idx,
                    "vertex_count": vert_count,
                    "metallic_vertices": int(np.count_nonzero(metallic_mask)),
                    "islands_locked": len(islands),
                    "vertices_locked": prim_verts_locked,
                    "islands": island_reports,
                }
            )

    if not dry_run:
        if out_path is None:
            raise SystemExit("ANDON: --out is required when --dry-run is not set")
        write_glb(out_path, js_doc, bytes(bin_buf))

    return {
        "tool": "rigid_armor_weights",
        "mode": mode,
        "params": {
            "metal_threshold": metal_threshold,
            "min_island_verts": min_island_verts,
            "blend_ring": blend_ring,
            "border_alpha": border_alpha,
        },
        "dry_run": bool(dry_run),
        "input": str(in_path),
        "output": str(out_path) if out_path is not None and not dry_run else None,
        "total_islands_locked": total_islands_locked,
        "total_vertices_locked": total_verts_locked,
        "primitives": prim_reports,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lock skin weights on rigid metallic islands of a skinned GLB."
    )
    parser.add_argument("--glb", required=True, type=Path, help="Input skinned GLB path")
    parser.add_argument("--out", type=Path, default=None, help="Output GLB path")
    parser.add_argument(
        "--mode",
        choices=("dominant", "shoulder_blend"),
        default="dominant",
        help="Weight locking mode",
    )
    parser.add_argument("--metal-threshold", type=float, default=0.55)
    parser.add_argument("--min-island-verts", type=int, default=24)
    parser.add_argument("--blend-ring", type=int, default=1)
    parser.add_argument("--border-alpha", type=float, default=0.35)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json-out", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.glb.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {args.glb}")

    report = process_glb(
        in_path=args.glb,
        out_path=args.out,
        mode=args.mode,
        metal_threshold=args.metal_threshold,
        min_island_verts=args.min_island_verts,
        blend_ring=args.blend_ring,
        border_alpha=args.border_alpha,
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
