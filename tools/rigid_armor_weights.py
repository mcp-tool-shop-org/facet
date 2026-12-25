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
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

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
    asset = js_doc.setdefault("asset", {"version": "2.0"})
    if not isinstance(asset, dict):
        asset = {"version": "2.0"}
        js_doc["asset"] = asset
    extras = asset.setdefault("extras", {})
    if not isinstance(extras, dict):
        extras = {}
        asset["extras"] = extras
    raw_stages = extras.get("facet_stages")
    stages: list[str] = []
    if isinstance(raw_stages, list):
        for item in raw_stages:
            s = str(item)
            if s not in stages:
                stages.append(s)
    if "rigid_armor_weights" not in stages:
        stages.append("rigid_armor_weights")
    extras["facet_stages"] = stages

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


SPARSE_INDEX_DTYPES: dict[int, np.dtype[Any]] = {
    5121: np.dtype("<u1"),
    5123: np.dtype("<u2"),
    5125: np.dtype("<u4"),
}


def _read_bv_array(
    views: list[dict[str, Any]],
    bin_bytes: bytes,
    bv_idx: Any,
    acc_offset: int,
    count: int,
    ncomp: int,
    dtype: np.dtype[Any],
    label: str,
) -> np.ndarray:
    if not isinstance(bv_idx, int) or bv_idx < 0 or bv_idx >= len(views):
        raise SystemExit(f"ANDON: {label} missing valid bufferView")
    bv = views[bv_idx]
    bv_offset = int(bv.get("byteOffset", 0))
    start = bv_offset + int(acc_offset)
    item_bytes = dtype.itemsize * ncomp
    stride = int(bv.get("byteStride") or item_bytes)
    if stride < item_bytes:
        raise SystemExit(f"ANDON: {label} invalid byteStride {stride} < {item_bytes}")
    end = start + (count - 1) * stride + item_bytes if count > 0 else start
    if bv_offset < 0 or acc_offset < 0 or start < 0 or end > len(bin_bytes):
        raise SystemExit(f"ANDON: {label} byte range out of bounds")
    if count == 0:
        return np.zeros((0, ncomp), dtype=dtype)
    if stride == item_bytes:
        return np.frombuffer(bin_bytes, dtype=dtype, count=count * ncomp, offset=start).reshape((count, ncomp)).copy()
    arr = np.empty((count, ncomp), dtype=dtype)
    for i in range(count):
        row_off = start + i * stride
        arr[i] = np.frombuffer(bin_bytes, dtype=dtype, count=ncomp, offset=row_off)
    return arr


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
    if count < 0:
        raise SystemExit(f"ANDON: negative accessor count {count}")
    normalized = bool(acc.get("normalized", False))

    bv_idx = acc.get("bufferView")
    if bv_idx is None:
        arr2d = np.zeros((count, ncomp), dtype=dtype)
    else:
        arr2d = _read_bv_array(
            views,
            bin_bytes,
            bv_idx,
            int(acc.get("byteOffset", 0)),
            count,
            ncomp,
            dtype,
            f"accessor {acc_idx}",
        )

    sparse = acc.get("sparse")
    if sparse is not None:
        if not isinstance(sparse, dict):
            raise SystemExit(f"ANDON: accessor {acc_idx} sparse must be an object")
        sp_count = int(sparse.get("count", 0))
        if sp_count < 1 or sp_count > count:
            raise SystemExit(f"ANDON: accessor {acc_idx} invalid sparse.count={sp_count}")
        idx_obj = sparse.get("indices")
        val_obj = sparse.get("values")
        if not isinstance(idx_obj, dict) or not isinstance(val_obj, dict):
            raise SystemExit(f"ANDON: accessor {acc_idx} sparse missing indices/values")
        icomp = int(idx_obj.get("componentType", -1))
        if icomp not in SPARSE_INDEX_DTYPES:
            raise SystemExit(f"ANDON: accessor {acc_idx} unsupported sparse index componentType {icomp}")
        sp_idx = _read_bv_array(
            views,
            bin_bytes,
            idx_obj.get("bufferView"),
            int(idx_obj.get("byteOffset", 0)),
            sp_count,
            1,
            SPARSE_INDEX_DTYPES[icomp],
            f"accessor {acc_idx} sparse.indices",
        ).reshape(-1).astype(np.int64)
        if np.any(sp_idx < 0) or np.any(sp_idx >= count):
            raise SystemExit(f"ANDON: accessor {acc_idx} sparse index out of bounds")
        if sp_count > 1 and np.any(np.diff(sp_idx) <= 0):
            raise SystemExit(f"ANDON: accessor {acc_idx} sparse indices must be strictly increasing")
        sp_vals = _read_bv_array(
            views,
            bin_bytes,
            val_obj.get("bufferView"),
            int(val_obj.get("byteOffset", 0)),
            sp_count,
            ncomp,
            dtype,
            f"accessor {acc_idx} sparse.values",
        )
        arr2d[sp_idx] = sp_vals

    arr = arr2d.reshape((count,)) if ncomp == 1 else arr2d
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


def _recompute_welded_vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Compute area-weighted vertex normals welded across coincident UV-seam splits."""
    v_arr = np.asarray(vertices, dtype=np.float64)
    f_arr = np.asarray(faces, dtype=np.int64)
    if len(v_arr) == 0 or len(f_arr) == 0:
        return np.zeros_like(v_arr, dtype=np.float64)
    v0, v1, v2 = v_arr[f_arr[:, 0]], v_arr[f_arr[:, 1]], v_arr[f_arr[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    vn = np.zeros_like(v_arr, dtype=np.float64)
    np.add.at(vn, f_arr[:, 0], fn)
    np.add.at(vn, f_arr[:, 1], fn)
    np.add.at(vn, f_arr[:, 2], fn)
    vq, inv = np.unique(np.round(v_arr, 4), axis=0, return_inverse=True)
    if len(vq) < len(v_arr):
        vn_q = np.zeros((len(vq), 3), dtype=np.float64)
        np.add.at(vn_q, inv, vn)
        vn = vn_q[inv]
    vn /= np.maximum(np.linalg.norm(vn, axis=-1, keepdims=True), 1e-12)
    return vn


def build_dc_paired_surface_graph(
    vertices: np.ndarray,
    faces: np.ndarray,
    bridge_radius_m: float = 0.0015,
    dc_wall_radius_m: float = 0.009,
    *,
    connect_isolated_islands: bool = False,
) -> csr_matrix:
    """Build CSR geodesic surface graph with UV-seam welds and signed back-to-back DC pairing.

    Pairs inner dual-contouring cavity shells directly to overlying outer skin across solid
    flesh (dot(V_v - V_u, N_u) < -0.0004, dot(V_u - V_v, N_v) < -0.0004, dot(N_u, N_v) < -0.25
    within dc_wall_radius_m) while never bridging across external air gaps between fingers,
    toes, arms, or wing membranes (where facing normals yield dot > 0).
    """
    v_arr = np.asarray(vertices, dtype=np.float64)
    f_arr = np.asarray(faces, dtype=np.int64)
    if v_arr.ndim != 2 or v_arr.shape[1] != 3 or len(v_arr) == 0:
        raise SystemExit("ANDON: vertices must be a non-empty (N, 3) array")
    if f_arr.ndim != 2 or f_arr.shape[1] != 3 or len(f_arr) == 0:
        raise SystemExit("ANDON: faces must be a non-empty (M, 3) triangle index array")

    n_v = len(v_arr)
    u = np.concatenate([f_arr[:, 0], f_arr[:, 1], f_arr[:, 2]])
    v = np.concatenate([f_arr[:, 1], f_arr[:, 2], f_arr[:, 0]])
    d = np.maximum(np.linalg.norm(v_arr[u] - v_arr[v], axis=1), 1e-5)

    rows: list[np.ndarray] = [u, v]
    cols: list[np.ndarray] = [v, u]
    vals: list[np.ndarray] = [d, d]

    tree = cKDTree(v_arr)
    if bridge_radius_m > 0.0:
        eff_r = max(float(bridge_radius_m), 1e-5)
        pairs = tree.query_pairs(r=eff_r, output_type="ndarray")
        if len(pairs) > 0:
            pu, pv = pairs[:, 0], pairs[:, 1]
            pd = np.maximum(np.linalg.norm(v_arr[pu] - v_arr[pv], axis=1), 1e-5)
            rows.extend([pu, pv])
            cols.extend([pv, pu])
            vals.extend([pd, pd])

    if dc_wall_radius_m > 0.0:
        vn = _recompute_welded_vertex_normals(v_arr, f_arr)
        dc_pairs = tree.query_pairs(r=float(dc_wall_radius_m), output_type="ndarray")
        if len(dc_pairs) > 0:
            du, dv = dc_pairs[:, 0], dc_pairs[:, 1]
            dvec = v_arr[dv] - v_arr[du]
            dlen = np.maximum(np.linalg.norm(dvec, axis=1), 1e-5)
            dot_u = np.sum(dvec * vn[du], axis=1)
            dot_v = np.sum((-dvec) * vn[dv], axis=1)
            ndot = np.sum(vn[du] * vn[dv], axis=1)
            is_solid_wall = (dot_u < -0.0004) & (dot_v < -0.0004) & (ndot < -0.25)
            if np.any(is_solid_wall):
                su, sv, sd = du[is_solid_wall], dv[is_solid_wall], dlen[is_solid_wall]
                rows.extend([su, sv])
                cols.extend([sv, su])
                vals.extend([sd, sd])

    graph = coo_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
        shape=(n_v, n_v),
    ).tocsr()

    if connect_isolated_islands:
        n_comp, labels = connected_components(graph, directed=False)
        if n_comp > 1:
            counts = np.bincount(labels)
            main_lbl = int(np.argmax(counts))
            main_idx = np.flatnonzero(labels == main_lbl)
            main_tree = cKDTree(v_arr[main_idx])
            bu: list[int] = []
            bv: list[int] = []
            bd: list[float] = []
            for cid in range(n_comp):
                if cid == main_lbl:
                    continue
                c_idx = np.flatnonzero(labels == cid)
                dists, nn = main_tree.query(v_arr[c_idx], k=1)
                close_locals = np.flatnonzero(dists <= 0.025)
                if len(close_locals) < min(32, len(c_idx)):
                    best_locals = np.argsort(dists)[: min(32, len(c_idx))]
                else:
                    best_locals = close_locals
                for loc_i in best_locals:
                    src_v = int(c_idx[int(loc_i)])
                    dst_v = int(main_idx[int(nn[int(loc_i)])])
                    gap = max(float(dists[int(loc_i)]), 1e-4)
                    bu.extend([src_v, dst_v])
                    bv.extend([dst_v, src_v])
                    bd.extend([gap, gap])
            if bu:
                rows.append(np.asarray(bu, dtype=np.int64))
                cols.append(np.asarray(bv, dtype=np.int64))
                vals.append(np.asarray(bd, dtype=np.float64))
                graph = coo_matrix(
                    (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                    shape=(n_v, n_v),
                ).tocsr()

    return graph


def compute_lse_geodesic_skin_weights(
    vertices: np.ndarray,
    faces: np.ndarray,
    segments: list[tuple[int, np.ndarray, np.ndarray, float]],
    *,
    n_joints: int | None = None,
    bridge_radius_m: float = 0.0015,
    dc_wall_radius_m: float = 0.009,
    samples_per_seg: int = 7,
    forbid_masks: dict[int, np.ndarray] | None = None,
    hard_barriers: dict[int, np.ndarray] | None = None,
    rigid_overrides: list[tuple[np.ndarray, int, float]] | None = None,
    smooth_iters: int = 10,
    connect_isolated_islands: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute top-4 (JOINTS_0, WEIGHTS_0) via per-vertex Log-Sum-Exp geodesic softmax.

    Eliminates Gaussian underflow cliffs at extremities, diffuses territory boundaries on
    the surface graph, averages coincident UV-seam vertices, and enforces exact float32
    partition of unity.
    """
    v_arr = np.asarray(vertices, dtype=np.float64)
    f_arr = np.asarray(faces, dtype=np.int64)
    if not segments:
        raise SystemExit("ANDON: segments must contain at least one (joint_idx, p0, p1, sigma_m) tuple")

    graph = build_dc_paired_surface_graph(
        v_arr,
        f_arr,
        bridge_radius_m=bridge_radius_m,
        dc_wall_radius_m=dc_wall_radius_m,
        connect_isolated_islands=connect_isolated_islands,
    )
    tree = cKDTree(v_arr)
    n_v = len(v_arr)
    max_seg_j = max(int(s[0]) for s in segments)
    total_joints = int(n_joints) if n_joints is not None else (max_seg_j + 1)
    if total_joints <= max_seg_j:
        raise SystemExit(
            f"ANDON: n_joints={total_joints} smaller than max segment joint index {max_seg_j} + 1"
        )

    log_w = np.full((n_v, total_joints), -1e12, dtype=np.float64)
    k_seed = min(3, n_v)
    n_samp = max(2, int(samples_per_seg))

    for j_idx_raw, p0_raw, p1_raw, sigma_m in segments:
        j_idx = int(j_idx_raw)
        p0 = np.asarray(p0_raw, dtype=np.float64)
        p1 = np.asarray(p1_raw, dtype=np.float64)
        ts = np.linspace(0.0, 1.0, n_samp)
        pts = p0[None, :] * (1.0 - ts[:, None]) + p1[None, :] * ts[:, None]
        euclid_seed_d, seed_v = tree.query(pts, k=k_seed)
        seed_flat = np.unique(np.asarray(seed_v).ravel())
        geo_d = dijkstra(graph, directed=False, indices=seed_flat, min_only=True)
        min_seed_off = float(np.min(euclid_seed_d))
        eff_d = geo_d + 0.20 * min_seed_off
        sig = max(float(sigma_m), 0.030)
        lw = np.where(np.isfinite(eff_d), -((np.where(np.isfinite(eff_d), eff_d, 0.0) / sig) ** 1.85), -1e12)
        if forbid_masks is not None and j_idx in forbid_masks:
            lw = np.where(forbid_masks[j_idx], -1e12, lw)
        if hard_barriers is not None and j_idx in hard_barriers:
            lw = np.where(hard_barriers[j_idx], -1e12, lw)
        log_w[:, j_idx] = np.maximum(log_w[:, j_idx], lw)

    max_lw = np.max(log_w, axis=1, keepdims=True)
    all_forbid = max_lw[:, 0] <= -1e11
    if np.any(all_forbid):
        fallback_j = int(segments[0][0])
        log_w[all_forbid, fallback_j] = 0.0
        max_lw = np.max(log_w, axis=1, keepdims=True)

    raw_w = np.where(log_w > -1e11, np.exp(np.clip(log_w - max_lw, -40.0, 0.0)), 0.0)
    raw_w /= np.maximum(np.sum(raw_w, axis=1, keepdims=True), 1e-12)

    if rigid_overrides is not None:
        for r_mask, target_j, alpha in rigid_overrides:
            idx_m = np.flatnonzero(r_mask)
            if len(idx_m) == 0:
                continue
            a = float(np.clip(alpha, 0.0, 1.0))
            one_hot = np.zeros((len(idx_m), total_joints), dtype=np.float64)
            one_hot[:, int(target_j)] = 1.0
            raw_w[idx_m] = (1.0 - a) * raw_w[idx_m] + a * one_hot

    total_smooth = max(0, int(smooth_iters))
    if total_smooth > 0:
        adj = (graph > 0).astype(np.float64)
        deg = np.maximum(np.asarray(adj.sum(axis=1)).ravel(), 1.0)
        for it in range(total_smooth):
            nbr_avg = (adj @ raw_w) / deg[:, None]
            raw_w = 0.55 * raw_w + 0.45 * nbr_avg
            if rigid_overrides is not None and it < (total_smooth - 6):
                for r_mask, target_j, alpha in rigid_overrides:
                    if alpha >= 0.90:
                        idx_m = np.flatnonzero(r_mask)
                        if len(idx_m) > 0:
                            one_hot = np.zeros((len(idx_m), total_joints), dtype=np.float64)
                            one_hot[:, int(target_j)] = 1.0
                            raw_w[idx_m] = 0.15 * raw_w[idx_m] + 0.85 * one_hot
            if hard_barriers is not None:
                for j_idx, hmask in hard_barriers.items():
                    if 0 <= j_idx < total_joints:
                        raw_w[hmask, j_idx] = 0.0
            raw_w /= np.maximum(np.sum(raw_w, axis=1, keepdims=True), 1e-12)

    vq, inv, counts = np.unique(np.round(v_arr, 4), axis=0, return_inverse=True, return_counts=True)
    if len(vq) < n_v:
        summed = np.zeros((len(vq), total_joints), dtype=np.float64)
        np.add.at(summed, inv, raw_w)
        summed /= np.maximum(counts[:, None], 1.0)
        raw_w = summed[inv]

    k_top = min(4, total_joints)
    sorted_j = np.argsort(-raw_w, axis=1)[:, :k_top].astype(np.uint16)
    sorted_w = np.take_along_axis(raw_w, sorted_j.astype(np.int64), axis=1)
    if k_top < 4:
        pad_j = np.zeros((n_v, 4 - k_top), dtype=np.uint16)
        pad_w = np.zeros((n_v, 4 - k_top), dtype=np.float64)
        top4_j = np.hstack([sorted_j, pad_j])
        top4_w = np.hstack([sorted_w, pad_w])
    else:
        top4_j = sorted_j
        top4_w = sorted_w

    top4_w = np.where(top4_w >= 1e-5, top4_w, 0.0)
    sums = np.sum(top4_w, axis=1, keepdims=True)
    bad = sums[:, 0] <= 1e-9
    if np.any(bad):
        top4_w[bad, 0] = 1.0
        sums[bad, 0] = 1.0
    w_f32 = (top4_w / sums).astype(np.float32)
    s32 = np.sum(w_f32, axis=1, keepdims=True)
    w_f32 = w_f32 / np.maximum(s32, np.float32(1e-12))
    residual = np.float32(1.0) - np.sum(w_f32[:, 1:], axis=1)
    w_f32[:, 0] = np.clip(residual, np.float32(0.0), np.float32(1.0))
    return top4_j, w_f32


def align_coronal_foot_z_origin(
    vertices: np.ndarray,
    foot_height_frac: float = 0.065,
    min_lateral_x: float = 0.03,
) -> tuple[np.ndarray, float]:
    """Shift mesh Z so grounded lateral feet sit on the Z=0 coronal plane (FACET-DOGFOOD-05)."""
    v_out = np.array(vertices, dtype=np.float64, copy=True)
    if v_out.ndim != 2 or v_out.shape[1] != 3 or len(v_out) == 0:
        raise SystemExit("ANDON: vertices must be a non-empty (N, 3) array")
    y_min = float(v_out[:, 1].min())
    h_y = float(v_out[:, 1].max() - y_min)
    foot_mask = (v_out[:, 1] <= y_min + float(foot_height_frac) * h_y) & (
        np.abs(v_out[:, 0]) > float(min_lateral_x)
    )
    z_feet_shift = float(np.median(v_out[foot_mask, 2])) if int(np.sum(foot_mask)) >= 4 else 0.0
    v_out[:, 2] -= z_feet_shift
    return v_out, z_feet_shift


def verify_joint_pivots_inside_surface(
    vertices: np.ndarray,
    joint_positions: np.ndarray | dict[str, np.ndarray] | list[np.ndarray],
    max_dist_m: float = 0.14,
    *,
    joint_names: list[str] | None = None,
) -> dict[str, Any]:
    """Refuse with ANDON if any skeleton joint pivot floats > max_dist_m from surface (FACET-DOGFOOD-05)."""
    v_arr = np.asarray(vertices, dtype=np.float64)
    if v_arr.ndim != 2 or v_arr.shape[1] != 3 or len(v_arr) == 0:
        raise SystemExit("ANDON: vertices must be a non-empty (N, 3) array")
    if isinstance(joint_positions, dict):
        names = list(joint_positions.keys())
        pts = np.asarray([joint_positions[k] for k in names], dtype=np.float64)
    else:
        pts = np.asarray(joint_positions, dtype=np.float64)
        if pts.ndim == 1 and pts.shape[0] == 3:
            pts = pts[None, :]
        names = list(joint_names) if joint_names is not None else [f"joint_{i}" for i in range(len(pts))]
    if len(pts) == 0:
        return {"ok": True, "max_pivot_to_surface_m": 0.0, "per_joint_dist_m": {}}

    tree = cKDTree(v_arr)
    dists, _ = tree.query(pts, k=1)
    dists_arr = np.atleast_1d(np.asarray(dists, dtype=np.float64))
    max_d = 0.0
    per_joint: dict[str, float] = {}
    limit = float(max_dist_m)
    for idx, d_val in enumerate(dists_arr):
        d_f = float(d_val)
        label = names[idx] if idx < len(names) else f"joint_{idx}"
        per_joint[label] = d_f
        if d_f > max_d:
            max_d = d_f
        if d_f > limit:
            raise SystemExit(
                f"ANDON: joint pivot {label!r} floats {d_f:.4f}m outside mesh surface "
                f"(> max_dist_m={limit:.4f}m)"
            )
    return {
        "ok": True,
        "max_pivot_to_surface_m": max_d,
        "per_joint_dist_m": per_joint,
    }


def audit_lbs_triangle_edge_stretch(
    vertices: np.ndarray,
    faces: np.ndarray,
    joints_0: np.ndarray,
    weights_0: np.ndarray,
    joint_skin_matrices: np.ndarray,
) -> dict[str, float]:
    """Evaluate Linear Blend Skinning deformation and return max edge stretch and min Y (FACET-DOGFOOD-06/07)."""
    v_arr = np.asarray(vertices, dtype=np.float64)
    f_arr = np.asarray(faces, dtype=np.int64)
    j_arr = np.asarray(joints_0, dtype=np.int64)
    w_arr = np.asarray(weights_0, dtype=np.float64)
    mats = np.asarray(joint_skin_matrices, dtype=np.float64)

    if mats.ndim == 3:
        frames = mats[None, ...]
    elif mats.ndim == 4:
        frames = mats
    else:
        raise SystemExit("ANDON: joint_skin_matrices must have shape (J, 4, 4) or (T, J, 4, 4)")
    if frames.shape[-2:] != (4, 4):
        raise SystemExit("ANDON: joint_skin_matrices last two dims must be (4, 4)")

    u = np.concatenate([f_arr[:, 0], f_arr[:, 1], f_arr[:, 2]])
    v = np.concatenate([f_arr[:, 1], f_arr[:, 2], f_arr[:, 0]])
    rest_len = np.linalg.norm(v_arr[u] - v_arr[v], axis=1)
    valid = rest_len > 1e-6
    if not np.any(valid):
        raise SystemExit("ANDON: mesh has no non-degenerate triangle edges")
    u_val = u[valid]
    v_val = v[valid]
    r_val = rest_len[valid]

    v_hom = np.column_stack([v_arr, np.ones(len(v_arr), dtype=np.float64)])
    max_stretch = 0.0
    p99_stretch = 0.0
    min_ratio = float("inf")
    min_y = float("inf")

    for frame_m in frames:
        m_vert = np.einsum("nk,nkij->nij", w_arr, frame_m[j_arr])
        v_def = np.einsum("nij,nj->ni", m_vert[:, :3, :], v_hom)
        def_len = np.linalg.norm(v_def[u_val] - v_def[v_val], axis=1)
        ratios = def_len / r_val
        max_stretch = max(max_stretch, float(np.max(ratios)))
        p99_stretch = max(p99_stretch, float(np.percentile(ratios, 99.0)))
        min_ratio = min(min_ratio, float(np.min(ratios)))
        min_y = min(min_y, float(np.min(v_def[:, 1])))

    return {
        "max_edge_stretch": max_stretch,
        "p99_edge_stretch": p99_stretch,
        "min_edge_ratio": min_ratio,
        "min_deformed_y": min_y,
    }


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
