"""Pure-Python GLB voxel-wall sliver and floating micro-debris pruner.

Uses struct + json + numpy + scipy.sparse.csgraph only (zero bpy, zero GPU,
zero trimesh.split()). Reads and writes glTF 2.0 GLB files with JSON chunks
padded using 0x20 and BIN chunks padded using 0x00.

Usage:
  python tools/mesh_clean.py --glb in.glb --out clean.glb
      [--json-out receipt.json] [--max-vert-frac 0.04]
      [--max-area-frac 0.015] [--cap-scars] [--dry-run]
"""

import argparse
import json
import math
import struct
from collections import deque
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

COMP_BYTE = 5120
COMP_UBYTE = 5121
COMP_SHORT = 5122
COMP_USHORT = 5123
COMP_UINT = 5125
COMP_FLOAT = 5126

COMP_DTYPES = {
    COMP_BYTE: np.dtype("<i1"),
    COMP_UBYTE: np.dtype("<u1"),
    COMP_SHORT: np.dtype("<i2"),
    COMP_USHORT: np.dtype("<u2"),
    COMP_UINT: np.dtype("<u4"),
    COMP_FLOAT: np.dtype("<f4"),
}

TYPE_COUNTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}

COMPACT_ATTRS = (
    "POSITION",
    "NORMAL",
    "TANGENT",
    "TEXCOORD_0",
    "TEXCOORD_1",
    "COLOR_0",
    "JOINTS_0",
    "WEIGHTS_0",
)


def _pad4(data, pad_byte):
    rem = len(data) % 4
    if rem:
        return data + pad_byte * (4 - rem)
    return data


def read_glb(path):
    """Read a glTF 2.0 GLB into (doc_dict, bin_bytes)."""
    glb_path = Path(path)
    if not glb_path.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {glb_path}")
    raw = glb_path.read_bytes()
    if len(raw) < 12:
        raise SystemExit("ANDON: input file too short for GLB header")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise SystemExit(f"ANDON: invalid GLB magic 0x{magic:08x}")
    if version != GLB_VERSION:
        raise SystemExit(f"ANDON: unsupported GLB version {version} (expected 2)")
    if total_len > len(raw):
        raise SystemExit("ANDON: truncated GLB file")

    offset = 12
    json_chunk = None
    bin_chunk = b""
    while offset + 8 <= total_len:
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + chunk_len > total_len:
            raise SystemExit("ANDON: truncated GLB chunk")
        payload = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            json_chunk = payload
        elif chunk_type == CHUNK_BIN:
            bin_chunk = payload

    if json_chunk is None:
        raise SystemExit("ANDON: GLB missing JSON chunk")
    try:
        doc = json.loads(json_chunk.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"ANDON: invalid GLB JSON chunk: {exc}") from exc
    if not isinstance(doc, dict):
        raise SystemExit("ANDON: GLB JSON root must be an object")
    return doc, bytearray(bin_chunk)


def write_glb(path, doc, bin_bytes):
    """Write a glTF 2.0 GLB with JSON padded by 0x20 and BIN padded by 0x00."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    asset = doc.setdefault("asset", {"version": "2.0"})
    extras = asset.setdefault("extras", {})
    stages = list(extras.get("facet_stages") or [])
    if "mesh_clean" not in stages:
        stages.append("mesh_clean")
    extras["facet_stages"] = stages
    padded_bin = _pad4(bytes(bin_bytes), b"\x00")
    buffers = doc.setdefault("buffers", [{}])
    if not buffers:
        buffers.append({})
    buffers[0]["byteLength"] = len(padded_bin)

    json_bytes = _pad4(
        json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"),
        b" ",
    )
    total_len = 12 + 8 + len(json_bytes) + 8 + len(padded_bin)
    header = struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len)
    chunk_j = struct.pack("<II", len(json_bytes), CHUNK_JSON) + json_bytes
    chunk_b = struct.pack("<II", len(padded_bin), CHUNK_BIN) + padded_bin
    out_path.write_bytes(header + chunk_j + chunk_b)


def _accessor_layout(doc, accessor_idx):
    accessors = doc.get("accessors") or []
    buffer_views = doc.get("bufferViews") or []
    if accessor_idx < 0 or accessor_idx >= len(accessors):
        raise SystemExit(f"ANDON: accessor index out of range: {accessor_idx}")
    acc = accessors[accessor_idx]
    bv_idx = acc.get("bufferView")
    if bv_idx is None or bv_idx < 0 or bv_idx >= len(buffer_views):
        raise SystemExit(f"ANDON: accessor {accessor_idx} missing bufferView")
    bv = buffer_views[bv_idx]
    comp_type = acc.get("componentType")
    acc_type = acc.get("type")
    if comp_type not in COMP_DTYPES:
        raise SystemExit(f"ANDON: unsupported componentType {comp_type}")
    if acc_type not in TYPE_COUNTS:
        raise SystemExit(f"ANDON: unsupported accessor type {acc_type}")
    dtype = COMP_DTYPES[comp_type]
    n_comp = TYPE_COUNTS[acc_type]
    count = int(acc.get("count", 0))
    elem_bytes = dtype.itemsize * n_comp
    stride = int(bv.get("byteStride") or elem_bytes)
    if stride < elem_bytes:
        raise SystemExit(f"ANDON: invalid byteStride {stride} < {elem_bytes}")
    base = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    return base, stride, count, n_comp, dtype, elem_bytes


def read_accessor(doc, bin_bytes, accessor_idx):
    """Read an accessor into a (count, n_comp) numpy array."""
    base, stride, count, n_comp, dtype, elem_bytes = _accessor_layout(doc, accessor_idx)
    if count == 0:
        return np.zeros((0, n_comp), dtype=dtype)
    end = base + (count - 1) * stride + elem_bytes
    if end > len(bin_bytes):
        raise SystemExit(f"ANDON: accessor {accessor_idx} extends past BIN length")
    if stride == elem_bytes:
        arr = np.frombuffer(bin_bytes, dtype=dtype, count=count * n_comp, offset=base)
        return arr.reshape((count, n_comp)).copy()
    out = np.empty((count, n_comp), dtype=dtype)
    for idx in range(count):
        off = base + idx * stride
        out[idx] = np.frombuffer(bin_bytes, dtype=dtype, count=n_comp, offset=off)
    return out


def _append_buffer_view(doc, bin_bytes, raw_bytes, target=None):
    padded = _pad4(bytes(bin_bytes), b"\x00")
    if len(padded) > len(bin_bytes):
        bin_bytes.extend(b"\x00" * (len(padded) - len(bin_bytes)))
    off = len(bin_bytes)
    bin_bytes.extend(raw_bytes)
    bv = {"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes)}
    if target is not None:
        bv["target"] = target
    bvs = doc.setdefault("bufferViews", [])
    bv_idx = len(bvs)
    bvs.append(bv)
    return bv_idx


def _weld_vertices(positions):
    bmin = positions.min(axis=0)
    bmax = positions.max(axis=0)
    extents = bmax - bmin
    l_max = float(np.max(extents))
    if l_max <= 0.0:
        raise SystemExit("ANDON: degenerate mesh bounding box (L_max <= 0)")
    center = 0.5 * (bmin + bmax)
    quant = np.round((positions - center) / (1e-6 * l_max)).astype(np.int64)
    _, first_idx, inverse = np.unique(
        quant, axis=0, return_index=True, return_inverse=True
    )
    welded_pos = positions[first_idx].astype(np.float64)
    return welded_pos, inverse.astype(np.int64), bmin, bmax, l_max


def _build_face_adjacency(welded_faces):
    n_faces = len(welded_faces)
    if n_faces == 0:
        return csr_matrix((0, 0), dtype=np.int8)
    u = np.concatenate([welded_faces[:, 0], welded_faces[:, 1], welded_faces[:, 2]])
    v = np.concatenate([welded_faces[:, 1], welded_faces[:, 2], welded_faces[:, 0]])
    f_ids = np.tile(np.arange(n_faces, dtype=np.int64), 3)
    lo = np.minimum(u, v)
    hi = np.maximum(u, v)
    edge_hashes = (lo << np.int64(32)) | hi
    order = np.argsort(edge_hashes, kind="mergesort")
    sorted_hashes = edge_hashes[order]
    sorted_faces = f_ids[order]

    rows = []
    cols = []
    same = np.flatnonzero(sorted_hashes[:-1] == sorted_hashes[1:])
    for pos in same:
        fa = int(sorted_faces[pos])
        fb = int(sorted_faces[pos + 1])
        if fa != fb:
            rows.append(fa)
            cols.append(fb)
            rows.append(fb)
            cols.append(fa)
    if not rows:
        return csr_matrix((n_faces, n_faces), dtype=np.int8)
    data = np.ones(len(rows), dtype=np.int8)
    return csr_matrix((data, (rows, cols)), shape=(n_faces, n_faces))


def _face_areas(positions, faces):
    if len(faces) == 0:
        return np.zeros(0, dtype=np.float64)
    p0 = positions[faces[:, 0]]
    p1 = positions[faces[:, 1]]
    p2 = positions[faces[:, 2]]
    cross = np.cross(p1 - p0, p2 - p0)
    return 0.5 * np.linalg.norm(cross, axis=1)


def _eval_clauses_3_to_5(pts, bmin, bmax, l_max):
    """Return (passed_3_4_5_minus_taper, L_axial, d_perp_90, e1)."""
    if len(pts) < 3:
        return False, 0.0, 0.0, np.array([1.0, 0.0, 0.0], dtype=np.float64)
    centered = pts - pts.mean(axis=0)
    cov = (centered.T @ centered) / float(len(pts))
    eigvals, eigvecs = np.linalg.eigh(cov)
    # Sort descending
    order = np.argsort(eigvals)[::-1]
    e1 = eigvecs[:, order[0]]
    e2 = eigvecs[:, order[1]]
    e3 = eigvecs[:, order[2]]

    proj1 = centered @ e1
    l_axial = float(proj1.max() - proj1.min())
    proj2 = centered @ e2
    proj3 = centered @ e3
    rad_perp = np.sqrt(proj2 * proj2 + proj3 * proj3)
    d_perp_90 = float(2.0 * np.percentile(rad_perp, 90.0))

    # Clause 3: high-aspect 1D filament
    if d_perp_90 <= 0.0:
        d_perp_90 = 1e-12
    aspect = l_axial / d_perp_90
    if aspect < 6.0 or d_perp_90 > 0.015 * l_max:
        return False, l_axial, d_perp_90, e1

    # Clause 5: canonical voxel-axis alignment AND distal tip near AABB face
    abs_e1 = np.abs(e1)
    dom_axis = int(np.argmax(abs_e1))
    if float(abs_e1[dom_axis]) < 0.985:
        return False, l_axial, d_perp_90, e1

    axis_coords = pts[:, dom_axis]
    near_lo = abs(float(axis_coords.min()) - float(bmin[dom_axis])) <= 0.015 * l_max
    near_hi = abs(float(axis_coords.max()) - float(bmax[dom_axis])) <= 0.015 * l_max
    if not (near_lo or near_hi):
        return False, l_axial, d_perp_90, e1
    return True, l_axial, d_perp_90, e1


def _connected_vertex_clusters(vert_ids, welded_adj, welded_pos, l_max):
    v_set = set(int(v) for v in vert_ids)
    seen = set()
    clusters = []
    for v in v_set:
        if v in seen:
            continue
        q = deque([v])
        seen.add(v)
        comp = []
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nb in welded_adj.get(cur, ()):
                if nb in v_set and nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        clusters.append(comp)
    if len(clusters) > 1:
        return clusters
    if len(vert_ids) >= 2:
        pts = welded_pos[np.asarray(sorted(v_set), dtype=np.int64)]
        diffs = pts[:, None, :] - pts[None, :, :]
        max_span = float(np.sqrt(np.max(np.sum(diffs * diffs, axis=2))))
        if max_span > 0.05 * l_max:
            return [[v] for v in v_set]
    return clusters


def _vertex_diameter(vert_ids, welded_pos):
    if len(vert_ids) < 2:
        return 0.0
    pts = welded_pos[np.asarray(list(vert_ids), dtype=np.int64)]
    diffs = pts[:, None, :] - pts[None, :, :]
    return float(np.sqrt(np.max(np.sum(diffs * diffs, axis=2))))


def _order_boundary_loop(vert_ids, welded_pos):
    pts = welded_pos[np.asarray(list(vert_ids), dtype=np.int64)]
    centroid = pts.mean(axis=0)
    centered = pts - centroid
    if len(vert_ids) <= 3:
        return list(vert_ids)
    cov = (centered.T @ centered) / float(len(pts))
    eigvals, eigvecs = np.linalg.eigh(cov)
    order = np.argsort(eigvals)[::-1]
    u_axis = eigvecs[:, order[0]]
    v_axis = eigvecs[:, order[1]]
    angles = np.arctan2(centered @ v_axis, centered @ u_axis)
    idx_order = np.argsort(angles)
    return [vert_ids[int(i)] for i in idx_order]


def _two_ring_filament_faces(welded_pos, welded_faces, l_max):
    n_w = len(welded_pos)
    adj = [set() for _ in range(n_w)]
    for f in welded_faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        adj[a].add(b)
        adj[a].add(c)
        adj[b].add(a)
        adj[b].add(c)
        adj[c].add(a)
        adj[c].add(b)

    vert_is_fil = np.zeros(n_w, dtype=bool)
    thresh = 0.012 * l_max
    for v_idx in range(n_w):
        ring1 = adj[v_idx]
        nb_set = set(ring1)
        nb_set.add(v_idx)
        for u in ring1:
            nb_set.update(adj[u])
        if len(nb_set) < 3:
            vert_is_fil[v_idx] = True
            continue
        pts = welded_pos[np.asarray(list(nb_set), dtype=np.int64)]
        centered = pts - pts.mean(axis=0)
        cov = (centered.T @ centered) / float(len(pts))
        eigvals = np.linalg.eigvalsh(cov)
        eigvals = np.maximum(eigvals, 0.0)
        # eigvalsh returns ascending: lambda_3, lambda_2, lambda_1
        r_perp = float(np.sqrt(eigvals[0] + eigvals[1]))
        if r_perp <= thresh:
            vert_is_fil[v_idx] = True

    face_flags = (
        vert_is_fil[welded_faces[:, 0]]
        & vert_is_fil[welded_faces[:, 1]]
        & vert_is_fil[welded_faces[:, 2]]
    )
    return face_flags, adj


def _local_vert_adj(welded_faces, face_ids):
    adj = {}
    for f_i in face_ids:
        a, b, c = int(welded_faces[f_i, 0]), int(welded_faces[f_i, 1]), int(welded_faces[f_i, 2])
        adj.setdefault(a, set()).update((b, c))
        adj.setdefault(b, set()).update((a, c))
        adj.setdefault(c, set()).update((a, b))
    return adj


def _boundary_verts_for_island(welded_faces, k_faces, vert_face_count):
    k_uverts, k_ucounts = np.unique(welded_faces[k_faces].ravel(), return_counts=True)
    b_mask = vert_face_count[k_uverts] > k_ucounts
    return [int(v) for v in k_uverts[b_mask]], k_uverts, k_ucounts


def _collect_cap_loop(k_faces, b_verts, faces, inv, adj_f, keep_mask, welded_pos):
    b_set = set(b_verts)
    k_set = set(int(f) for f in k_faces)
    rep_map = {}
    indptr = adj_f.indptr
    indices = adj_f.indices
    for f_i in k_faces:
        start = int(indptr[f_i])
        end = int(indptr[f_i + 1])
        for nb in indices[start:end]:
            nb_i = int(nb)
            if nb_i in k_set or not keep_mask[nb_i]:
                continue
            for raw_vi in faces[nb_i]:
                w_vi = int(inv[int(raw_vi)])
                if w_vi in b_set and w_vi not in rep_map:
                    rep_map[w_vi] = int(raw_vi)
    if len(rep_map) < len(b_set):
        for f_i in k_faces:
            for raw_vi in faces[f_i]:
                w_vi = int(inv[int(raw_vi)])
                if w_vi in b_set and w_vi not in rep_map:
                    rep_map[w_vi] = int(raw_vi)
    ordered_w = _order_boundary_loop(list(rep_map.keys()), welded_pos)
    if len(ordered_w) >= 3:
        return [rep_map[w_vi] for w_vi in ordered_w]
    return None


def _vertex_diameter_2d(vert_ids, welded_pos, u_ax, v_ax):
    if len(vert_ids) < 2:
        return 0.0
    pts = welded_pos[np.asarray(list(vert_ids), dtype=np.int64)][:, [u_ax, v_ax]]
    diffs = pts[:, None, :] - pts[None, :, :]
    return float(np.sqrt(np.max(np.sum(diffs * diffs, axis=2))))


def _validate_and_maybe_peel_needle(
    k_faces,
    welded_pos,
    welded_faces,
    vert_face_count,
    bmin,
    bmax,
    l_max,
    axis_info=None,
):
    """Validate candidate island against Clauses 1-5; allow one fillet-ring peel."""
    cur_faces = np.asarray(k_faces, dtype=np.int64)
    for attempt in range(2):
        if len(cur_faces) == 0:
            return None, None, None, None
        b_verts, k_uverts, k_ucounts = _boundary_verts_for_island(
            welded_faces, cur_faces, vert_face_count
        )
        if len(b_verts) == 0:
            return None, None, None, None
        # Clauses 3 & 5: high-aspect 1D filament + canonical axis + AABB face
        k_pts = welded_pos[k_uverts]
        ok_35, l_axial, d_perp_90, e1 = _eval_clauses_3_to_5(k_pts, bmin, bmax, l_max)
        if not ok_35:
            return None, None, None, None

        # Ultra-tight grazing canonical-axis whisker exception (allows dual-seam puncture)
        is_grazing_whisker = False
        if axis_info is not None:
            dom_axis, u_ax, v_ax = axis_info
            abs_e1 = np.abs(e1)
            aspect = l_axial / max(d_perp_90, 1e-12)
            diam_b_perp = _vertex_diameter_2d(b_verts, welded_pos, u_ax, v_ax)
            is_grazing_whisker = (
                aspect >= 12.0
                and d_perp_90 <= 0.008 * l_max
                and float(abs_e1[dom_axis]) >= 0.995
                and diam_b_perp <= 0.018 * l_max
                and diam_b_perp <= 1.6 * d_perp_90
            )

        # Clause 1: single-base peninsula (strict everywhere except grazing whiskers)
        local_adj = _local_vert_adj(welded_faces, cur_faces)
        clusters = _connected_vertex_clusters(b_verts, local_adj, welded_pos, l_max)
        if not is_grazing_whisker and len(clusters) > 1:
            return None, None, None, None

        # Clauses 2 & 4: pinched micro-neck and zero-taper stalk
        diam_b = _vertex_diameter(b_verts, welded_pos)
        pinch_ok = (diam_b <= 0.018 * l_max and diam_b <= 1.6 * d_perp_90) or is_grazing_whisker

        if not pinch_ok:
            if attempt == 0:
                b_arr = np.asarray(b_verts, dtype=np.int64)
                f_verts = welded_faces[cur_faces]
                touches = (
                    np.isin(f_verts[:, 0], b_arr)
                    | np.isin(f_verts[:, 1], b_arr)
                    | np.isin(f_verts[:, 2], b_arr)
                )
                cur_faces = cur_faces[~touches]
                continue
            return None, None, None, None

        return cur_faces, b_verts, k_uverts, k_ucounts
    return None, None, None, None


def _grow_axial_tube(seed_faces, adj_f, keep_mask, welded_pos, welded_faces, f_dwall, axis, u_ax, v_ax, c_u, c_v, r_grow, max_dwall):
    indptr = adj_f.indptr
    indices = adj_f.indices
    grown = set(int(f) for f in seed_faces)
    q = deque(grown)
    r_grow_sq = r_grow * r_grow
    while q:
        cur = q.popleft()
        start = int(indptr[cur])
        end = int(indptr[cur + 1])
        for nb in indices[start:end]:
            nb_i = int(nb)
            if nb_i in grown or not keep_mask[nb_i]:
                continue
            if float(f_dwall[nb_i]) > max_dwall:
                continue
            fv = welded_faces[nb_i]
            du = welded_pos[fv, u_ax] - c_u
            dv = welded_pos[fv, v_ax] - c_v
            if np.all(du * du + dv * dv <= r_grow_sq):
                grown.add(nb_i)
                q.append(nb_i)
    return np.asarray(sorted(grown), dtype=np.int64)


def _find_outer_slab_needle_candidates(
    welded_pos,
    welded_faces,
    adj_f,
    keep_mask,
    vert_face_count,
    bmin,
    bmax,
    l_max,
    faces,
    inv,
    cap_scars,
):
    """Tessellation-invariant canonical-axis outer-slab + axial cylinder-growth pass."""
    face_centroids = welded_pos[welded_faces].mean(axis=1)
    needles_pruned = 0
    needle_faces = 0
    cap_loops = []
    wall_tol = 0.015 * l_max
    max_dwall = 0.55 * l_max
    depth_fracs = (0.22, 0.16, 0.12, 0.08, 0.05, 0.03)

    for axis in (0, 1, 2):
        other = [a for a in (0, 1, 2) if a != axis]
        u_ax, v_ax = other[0], other[1]
        for is_max in (False, True):
            if is_max:
                v_dwall = float(bmax[axis]) - welded_pos[:, axis]
                f_dwall = float(bmax[axis]) - face_centroids[:, axis]
            else:
                v_dwall = welded_pos[:, axis] - float(bmin[axis])
                f_dwall = face_centroids[:, axis] - float(bmin[axis])

            if not np.any(keep_mask & (f_dwall <= wall_tol)):
                continue

            for depth_frac in depth_fracs:
                slab_faces = np.flatnonzero(keep_mask & (f_dwall <= depth_frac * l_max))
                if len(slab_faces) == 0:
                    continue
                sub_adj = adj_f[slab_faces][:, slab_faces]
                n_sub, sub_labels = connected_components(sub_adj, directed=False)
                for sid in range(n_sub):
                    seed_faces = slab_faces[np.flatnonzero(sub_labels == sid)]
                    if len(seed_faces) == 0 or not np.any(keep_mask[seed_faces]):
                        continue
                    seed_faces = seed_faces[keep_mask[seed_faces]]
                    seed_verts = np.unique(welded_faces[seed_faces].ravel())
                    if float(np.min(v_dwall[seed_verts])) > wall_tol:
                        continue
                    pts = welded_pos[seed_verts]
                    ext_u = float(np.ptp(pts[:, u_ax]))
                    ext_v = float(np.ptp(pts[:, v_ax]))
                    ext_perp = max(ext_u, ext_v)
                    if ext_perp > wall_tol:
                        continue
                    ext_ax = float(np.ptp(pts[:, axis]))
                    if ext_ax < 3.0 * max(ext_perp, 1e-12):
                        continue

                    c_u = float(np.median(pts[:, u_ax]))
                    c_v = float(np.median(pts[:, v_ax]))
                    r_seed = max(0.5 * ext_perp, 0.001 * l_max)
                    r_grow = min(0.009 * l_max, max(1.45 * r_seed, r_seed + 0.0005 * l_max))
                    grown_faces = _grow_axial_tube(
                        seed_faces,
                        adj_f,
                        keep_mask,
                        welded_pos,
                        welded_faces,
                        f_dwall,
                        axis,
                        u_ax,
                        v_ax,
                        c_u,
                        c_v,
                        r_grow,
                        max_dwall,
                    )
                    res_faces, b_verts, k_uverts, k_ucounts = _validate_and_maybe_peel_needle(
                        grown_faces,
                        welded_pos,
                        welded_faces,
                        vert_face_count,
                        bmin,
                        bmax,
                        l_max,
                        axis_info=(axis, u_ax, v_ax),
                    )
                    if res_faces is None:
                        continue

                    keep_mask[res_faces] = False
                    vert_face_count[k_uverts] -= k_ucounts
                    needles_pruned += 1
                    needle_faces += len(res_faces)

                    if cap_scars and 3 <= len(b_verts) <= 64:
                        loop = _collect_cap_loop(
                            res_faces, b_verts, faces, inv, adj_f, keep_mask, welded_pos
                        )
                        if loop is not None:
                            cap_loops.append(loop)

    return needles_pruned, needle_faces, cap_loops


def _prune_floor_curtains(welded_pos, welded_faces, adj_f, keep_mask, areas, bmin, bmax, l_max):
    """Prune 2D thin vertical shadow-curtain walls extruded beneath oblique limbs."""
    surv = np.flatnonzero(keep_mask)
    if len(surv) == 0:
        return 0, 0

    p0 = welded_pos[welded_faces[:, 0]]
    p1 = welded_pos[welded_faces[:, 1]]
    p2 = welded_pos[welded_faces[:, 2]]
    raw_n = np.cross(p1 - p0, p2 - p0)
    n_len = np.maximum(np.linalg.norm(raw_n, axis=1, keepdims=True), 1e-12)
    f_nrm = raw_n / n_len
    f_cen = (p0 + p1 + p2) / 3.0

    height = max(float(bmax[1] - bmin[1]), 1e-6)
    y_cut_max = float(bmin[1]) + 0.55 * height
    vert_mask = keep_mask & (np.abs(f_nrm[:, 1]) <= 0.22) & (f_cen[:, 1] <= y_cut_max)
    vert_idx = np.flatnonzero(vert_mask)
    if len(vert_idx) == 0:
        return 0, 0

    # Quantize 3D voxel hash grid at h = 0.014 * l_max to detect opposing thin vertical walls.
    cell_h = max(0.014 * l_max, 1e-6)
    q_coords = np.floor((f_cen[vert_idx] - bmin[np.newaxis, :]) / cell_h).astype(np.int64)
    grid = {}
    for local_i, f_id in enumerate(vert_idx):
        key = (int(q_coords[local_i, 0]), int(q_coords[local_i, 1]), int(q_coords[local_i, 2]))
        grid.setdefault(key, []).append(int(f_id))

    thin_wall_flag = np.zeros(len(welded_faces), dtype=bool)
    nxz = f_nrm[:, [0, 2]]
    nxz_len = np.maximum(np.linalg.norm(nxz, axis=1, keepdims=True), 1e-9)
    nxz_unit = nxz / nxz_len

    for f_id in vert_idx:
        c = f_cen[f_id]
        nh = nxz_unit[f_id]
        found_opp = False
        for step_scale in (0.45, 0.95):
            probe = c.copy()
            probe[0] -= step_scale * cell_h * nh[0]
            probe[2] -= step_scale * cell_h * nh[1]
            pk = np.floor((probe - bmin) / cell_h).astype(np.int64)
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    cand_list = grid.get((int(pk[0]) + dx, int(pk[1]), int(pk[2]) + dz))
                    if not cand_list:
                        continue
                    for g_id in cand_list:
                        if g_id == f_id:
                            continue
                        if float(np.dot(nh, nxz_unit[g_id])) <= -0.65:
                            dist_xz = math.hypot(
                                float(f_cen[g_id, 0] - c[0]),
                                float(f_cen[g_id, 2] - c[2]),
                            )
                            if dist_xz <= 1.25 * cell_h:
                                found_opp = True
                                break
                    if found_opp:
                        break
                if found_opp:
                    break
            if found_opp:
                break
        if found_opp:
            thin_wall_flag[f_id] = True

    cand_faces = np.flatnonzero(thin_wall_flag)
    if len(cand_faces) == 0:
        return 0, 0

    # Grow by 1 face ring into adjacent plumb-vertical lower faces so narrow curtain caps/edges join.
    indptr = adj_f.indptr
    indices = adj_f.indices
    for f_id in list(cand_faces):
        for nb in indices[indptr[f_id] : indptr[f_id + 1]]:
            nb_i = int(nb)
            if keep_mask[nb_i] and not thin_wall_flag[nb_i]:
                if abs(float(f_nrm[nb_i, 1])) <= 0.30 and float(f_cen[nb_i, 1]) <= y_cut_max:
                    thin_wall_flag[nb_i] = True

    cand_faces = np.flatnonzero(thin_wall_flag)
    sub_adj = adj_f[cand_faces][:, cand_faces]
    n_sub, sub_labels = connected_components(sub_adj, directed=False)

    curtains_pruned = 0
    curtain_faces = 0
    for sid in range(n_sub):
        comp_f = cand_faces[np.flatnonzero(sub_labels == sid)]
        if len(comp_f) < 4:
            continue
        comp_set = set(int(x) for x in comp_f)
        comp_verts = np.unique(welded_faces[comp_f].ravel())
        pts = welded_pos[comp_verts]
        min_y = float(pts[:, 1].min())
        max_y = float(pts[:, 1].max())
        span_y = max_y - min_y
        if span_y < 2.2 * cell_h:
            continue

        # Collect cut boundary vertices shared with surviving non-curtain faces.
        cut_ys = []
        for f_id in comp_f:
            for nb in indices[indptr[f_id] : indptr[f_id + 1]]:
                nb_i = int(nb)
                if keep_mask[nb_i] and nb_i not in comp_set:
                    shared = set(int(v) for v in welded_faces[f_id]).intersection(
                        int(v) for v in welded_faces[nb_i]
                    )
                    for sv in shared:
                        cut_ys.append(float(welded_pos[sv, 1]))

        near_floor = (min_y - float(bmin[1])) <= 0.08 * height
        med_y = float(np.median(pts[:, 1]))
        upper_hung = (len(cut_ys) == 0) or (float(np.mean(cut_ys)) >= med_y + 0.08 * span_y)
        if near_floor or upper_hung:
            keep_mask[comp_f] = False
            curtains_pruned += 1
            curtain_faces += len(comp_f)

    # Secondary sweep: drop any small disconnected ventral fragments orphaned after curtain severance.
    if curtains_pruned > 0:
        rem_idx = np.flatnonzero(keep_mask)
        if len(rem_idx) > 0:
            rem_adj = adj_f[rem_idx][:, rem_idx]
            n_rc, rc_labels = connected_components(rem_adj, directed=False)
            if n_rc > 1:
                rc_areas = np.zeros(n_rc, dtype=np.float64)
                np.add.at(rc_areas, rc_labels, areas[rem_idx])
                dom_rc = int(np.argmax(rc_areas))
                tot_rem_area = max(float(np.sum(rc_areas)), 1e-12)
                for rcid in range(n_rc):
                    if rcid == dom_rc:
                        continue
                    if float(rc_areas[rcid]) < 0.02 * tot_rem_area:
                        drop_f = rem_idx[np.flatnonzero(rc_labels == rcid)]
                        keep_mask[drop_f] = False
                        curtain_faces += len(drop_f)

    return curtains_pruned, curtain_faces


def _analyze_primitive(
    positions,
    faces,
    cap_scars=False,
    prune_floor_curtains=False,
    max_debris_area_frac=0.0005,
    keep_dominant_shell_only=False,
):
    welded_pos, inv, bmin, bmax, l_max = _weld_vertices(positions)
    welded_faces = inv[faces]
    adj_f = _build_face_adjacency(welded_faces)
    areas = _face_areas(positions, faces)
    total_area = float(np.sum(areas))
    if total_area <= 0.0:
        raise SystemExit("ANDON: total mesh surface area must be positive")

    n_faces = len(faces)
    keep_mask = np.ones(n_faces, dtype=bool)

    # Stage 1: Disconnected components
    n_comp, labels = connected_components(adj_f, directed=False)
    comp_areas = np.zeros(n_comp, dtype=np.float64)
    np.add.at(comp_areas, labels, areas)
    dom_comp = int(np.argmax(comp_areas))
    dom_area_frac = float(comp_areas[dom_comp] / total_area)

    debris_thresh = max(0.0, float(max_debris_area_frac)) * total_area
    custom_debris = float(max_debris_area_frac) > 0.0005 + 1e-12
    micro_debris_faces = 0
    floating_sliver_faces = 0
    dominant_shell_pruned_faces = 0
    pruned_comps = 0
    for cid in range(n_comp):
        if cid == dom_comp:
            continue
        c_idx = np.flatnonzero(labels == cid)
        c_area = float(comp_areas[cid])
        if keep_dominant_shell_only:
            keep_mask[c_idx] = False
            dominant_shell_pruned_faces += len(c_idx)
            pruned_comps += 1
            continue
        if c_area < debris_thresh and (custom_debris or len(c_idx) < 500):
            keep_mask[c_idx] = False
            micro_debris_faces += len(c_idx)
            pruned_comps += 1
            continue
        if c_area < 0.008 * total_area:
            c_verts = np.unique(welded_faces[c_idx].ravel())
            c_pts = welded_pos[c_verts]
            ok_345, _la, _dp, _e1 = _eval_clauses_3_to_5(c_pts, bmin, bmax, l_max)
            if ok_345:
                keep_mask[c_idx] = False
                floating_sliver_faces += len(c_idx)
                pruned_comps += 1

    # Stage 2: Bridged extrusion needle severance on surviving faces
    surv_idx = np.flatnonzero(keep_mask)
    needles_pruned = 0
    needle_faces = 0
    cap_loops = []
    if len(surv_idx) > 0:
        vert_face_count = np.bincount(
            welded_faces[keep_mask].ravel(), minlength=len(welded_pos)
        )
        # Pass 2a: Tessellation-invariant canonical-axis outer-slab + axial tube growth
        s_pruned, s_faces, s_caps = _find_outer_slab_needle_candidates(
            welded_pos,
            welded_faces,
            adj_f,
            keep_mask,
            vert_face_count,
            bmin,
            bmax,
            l_max,
            faces,
            inv,
            cap_scars,
        )
        needles_pruned += s_pruned
        needle_faces += s_faces
        cap_loops.extend(s_caps)

        # Pass 2b: Legacy 2-ring filament check on low-poly meshes only
        if len(welded_pos) <= 20000:
            fil_flags, vert_adj = _two_ring_filament_faces(welded_pos, welded_faces, l_max)
            cand_mask = keep_mask & fil_flags
            cand_faces = np.flatnonzero(cand_mask)
            if len(cand_faces) > 0:
                sub_adj = adj_f[cand_faces][:, cand_faces]
                n_sub, sub_labels = connected_components(sub_adj, directed=False)
                for sid in range(n_sub):
                    k_faces = cand_faces[np.flatnonzero(sub_labels == sid)]
                    if len(k_faces) == 0 or not np.all(keep_mask[k_faces]):
                        continue
                    res_faces, b_verts, k_uverts, k_ucounts = _validate_and_maybe_peel_needle(
                        k_faces,
                        welded_pos,
                        welded_faces,
                        vert_face_count,
                        bmin,
                        bmax,
                        l_max,
                    )
                    if res_faces is None:
                        continue
                    keep_mask[res_faces] = False
                    vert_face_count[k_uverts] -= k_ucounts
                    needles_pruned += 1
                    needle_faces += len(res_faces)

                    if cap_scars and 3 <= len(b_verts) <= 64:
                        loop = _collect_cap_loop(
                            res_faces, b_verts, faces, inv, adj_f, keep_mask, welded_pos
                        )
                        if loop is not None:
                            cap_loops.append(loop)

    curtains_pruned = 0
    curtain_faces = 0
    if prune_floor_curtains and np.any(keep_mask):
        curtains_pruned, curtain_faces = _prune_floor_curtains(
            welded_pos, welded_faces, adj_f, keep_mask, areas, bmin, bmax, l_max
        )

    kept_faces = faces[keep_mask]
    cap_tris = []
    if cap_scars and cap_loops:
        for loop in cap_loops:
            v0 = loop[0]
            for i in range(1, len(loop) - 1):
                cap_tris.append([v0, loop[i], loop[i + 1]])

    removed_area = float(np.sum(areas[~keep_mask]))
    used_before = len(np.unique(faces.ravel()))
    used_after_verts = np.unique(kept_faces.ravel()) if len(kept_faces) > 0 else np.zeros(0, dtype=np.int64)
    removed_verts = int(used_before - len(used_after_verts))

    stats = {
        "total_faces": int(n_faces),
        "kept_faces": int(len(kept_faces)),
        "cap_faces_added": int(len(cap_tris)),
        "total_verts": int(used_before),
        "removed_verts": int(removed_verts),
        "total_area": float(total_area),
        "removed_area": float(removed_area),
        "dominant_component_area_frac": float(dom_area_frac),
        "components_total": int(n_comp),
        "components_pruned": int(pruned_comps),
        "micro_debris_faces": int(micro_debris_faces),
        "floating_sliver_faces": int(floating_sliver_faces),
        "dominant_shell_pruned_faces": int(dominant_shell_pruned_faces),
        "needles_pruned": int(needles_pruned),
        "needle_faces": int(needle_faces),
        "curtains_pruned": int(curtains_pruned),
        "curtain_faces": int(curtain_faces),
    }
    return keep_mask, cap_tris, stats


def _compact_primitive(doc, bin_bytes, prim, kept_faces, cap_tris):
    attrs = prim.get("attributes") or {}
    if cap_tris:
        cap_arr = np.asarray(cap_tris, dtype=np.int64)
        all_faces = np.vstack([kept_faces.astype(np.int64), cap_arr])
    else:
        all_faces = kept_faces.astype(np.int64)

    used_old = np.unique(all_faces.ravel())
    max_old = int(doc["accessors"][int(attrs["POSITION"])]["count"])
    remap = np.full(max_old, -1, dtype=np.int64)
    remap[used_old] = np.arange(len(used_old), dtype=np.int64)
    new_faces = remap[all_faces]

    attr_keys = list(dict.fromkeys(list(COMPACT_ATTRS) + list(attrs.keys())))
    for attr_name in attr_keys:
        if attr_name not in attrs:
            continue
        acc_idx = int(attrs[attr_name])
        acc = doc["accessors"][acc_idx]
        arr = read_accessor(doc, bin_bytes, acc_idx)
        compacted = arr[used_old]
        raw_bytes = compacted.tobytes()
        new_bv = _append_buffer_view(doc, bin_bytes, raw_bytes, target=34962)
        acc["bufferView"] = new_bv
        acc["byteOffset"] = 0
        acc["count"] = int(len(compacted))
        if attr_name == "POSITION" and len(compacted) > 0:
            acc["min"] = [float(v) for v in compacted.min(axis=0)]
            acc["max"] = [float(v) for v in compacted.max(axis=0)]
        elif "min" in acc and "max" in acc and len(compacted) > 0:
            if acc.get("type") == "SCALAR":
                flat_c = compacted.reshape(-1)
                acc["min"] = [float(flat_c.min())]
                acc["max"] = [float(flat_c.max())]
            else:
                acc["min"] = [float(v) for v in compacted.min(axis=0)]
                acc["max"] = [float(v) for v in compacted.max(axis=0)]

        # Post-check attribute invariants
        if attr_name == "WEIGHTS_0" and len(compacted) > 0:
            w_sum = np.sum(compacted.astype(np.float64), axis=1)
            max_err = float(np.max(np.abs(w_sum - 1.0)))
            if max_err > 1e-4:
                raise SystemExit(
                    f"ANDON: WEIGHTS_0 normalization drift after compaction: max_err={max_err:.6e}"
                )
        if attr_name == "TEXCOORD_0" and len(compacted) > 0:
            if not np.all(np.isfinite(compacted)):
                raise SystemExit("ANDON: non-finite TEXCOORD_0 after compaction")

    # Compact morph target delta accessors in lockstep so targets[*].POSITION.count == POSITION.count
    for tgt in prim.get("targets") or []:
        for t_attr, t_acc_idx in list(tgt.items()):
            t_acc = doc["accessors"][int(t_acc_idx)]
            t_arr = read_accessor(doc, bin_bytes, int(t_acc_idx))
            t_comp = t_arr[used_old]
            t_bv = _append_buffer_view(doc, bin_bytes, t_comp.tobytes(), target=34962)
            new_t_acc = dict(t_acc)
            new_t_acc["bufferView"] = t_bv
            new_t_acc["byteOffset"] = 0
            new_t_acc["count"] = int(len(t_comp))
            if len(t_comp) > 0 and ("min" in new_t_acc or t_attr == "POSITION"):
                new_t_acc["min"] = [float(v) for v in t_comp.min(axis=0)]
                new_t_acc["max"] = [float(v) for v in t_comp.max(axis=0)]
            new_idx = len(doc["accessors"])
            doc["accessors"].append(new_t_acc)
            tgt[t_attr] = new_idx

    # Compact indices
    idx_acc_idx = int(prim["indices"])
    idx_acc = doc["accessors"][idx_acc_idx]
    out_dtype = np.dtype("<u4") if len(used_old) > 65535 else np.dtype("<u2")
    out_comp = COMP_UINT if len(used_old) > 65535 else COMP_USHORT
    flat_idx = new_faces.reshape(-1).astype(out_dtype)
    new_idx_bv = _append_buffer_view(doc, bin_bytes, flat_idx.tobytes(), target=34963)
    idx_acc["bufferView"] = new_idx_bv
    idx_acc["byteOffset"] = 0
    idx_acc["componentType"] = out_comp
    idx_acc["count"] = int(len(flat_idx))


def clean_glb(
    doc,
    bin_bytes,
    max_vert_frac=0.04,
    max_area_frac=0.015,
    min_dominant_area_frac=0.90,
    cap_scars=False,
    prune_floor_curtains=False,
    max_debris_area_frac=0.0005,
    keep_dominant_shell_only=False,
    dry_run=False,
):
    """Run Stage 1 + Stage 2 cleanup across all indexed triangle primitives."""
    meshes = doc.get("meshes") or []
    if not meshes:
        raise SystemExit("ANDON: GLB has no meshes")

    total_verts = 0
    total_removed_verts = 0
    total_area = 0.0
    total_removed_area = 0.0
    prim_receipts = []
    min_dom_area_frac = 1.0

    work_items = []
    for m_idx, mesh in enumerate(meshes):
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            mode = int(prim.get("mode", 4))
            if mode != 4:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} missing POSITION")
            if "indices" not in prim:
                raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} must be indexed")
            pos_arr = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            idx_arr = read_accessor(doc, bin_bytes, int(prim["indices"])).reshape(-1).astype(np.int64)
            if len(idx_arr) % 3 != 0:
                raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} index count not multiple of 3")
            faces = idx_arr.reshape((-1, 3))
            keep_mask, cap_tris, stats = _analyze_primitive(
                pos_arr,
                faces,
                cap_scars=cap_scars,
                prune_floor_curtains=prune_floor_curtains,
                max_debris_area_frac=max_debris_area_frac,
                keep_dominant_shell_only=keep_dominant_shell_only,
            )

            total_verts += stats["total_verts"]
            total_removed_verts += stats["removed_verts"]
            total_area += stats["total_area"]
            total_removed_area += stats["removed_area"]
            min_dom_area_frac = min(min_dom_area_frac, stats["dominant_component_area_frac"])
            prim_receipts.append({"mesh": m_idx, "prim": p_idx, **stats})
            work_items.append((prim, faces[keep_mask], cap_tris))

    if not work_items:
        raise SystemExit("ANDON: GLB has no triangle primitives")

    vert_frac = float(total_removed_verts) / float(total_verts) if total_verts > 0 else 0.0
    area_frac = float(total_removed_area) / float(total_area) if total_area > 0.0 else 0.0

    if vert_frac > max_vert_frac:
        raise SystemExit(
            f"ANDON: removed vertex fraction {vert_frac:.5f} > max_vert_frac {max_vert_frac:.5f}"
        )
    if area_frac > max_area_frac:
        raise SystemExit(
            f"ANDON: removed area fraction {area_frac:.5f} > max_area_frac {max_area_frac:.5f}"
        )
    if min_dom_area_frac < min_dominant_area_frac:
        raise SystemExit(
            f"ANDON: dominant component retains {min_dom_area_frac * 100.0:.2f}% area "
            f"(< {min_dominant_area_frac * 100.0:.2f}%)"
        )

    if not dry_run:
        for prim, kept_faces, cap_tris in work_items:
            _compact_primitive(doc, bin_bytes, prim, kept_faces, cap_tris)

    return {
        "dry_run": bool(dry_run),
        "cap_scars": bool(cap_scars),
        "prune_floor_curtains": bool(prune_floor_curtains),
        "keep_dominant_shell_only": bool(keep_dominant_shell_only),
        "max_vert_frac": float(max_vert_frac),
        "max_area_frac": float(max_area_frac),
        "min_dominant_area_frac": float(min_dominant_area_frac),
        "total_verts": int(total_verts),
        "removed_verts": int(total_removed_verts),
        "removed_vert_frac": round(vert_frac, 6),
        "total_area": round(total_area, 6),
        "removed_area": round(total_removed_area, 6),
        "removed_area_frac": round(area_frac, 6),
        "dominant_component_area_frac": round(min_dom_area_frac, 6),
        "primitives": prim_receipts,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Prune floating micro-debris and bridged voxel-wall needles from a GLB."
    )
    parser.add_argument("--glb", required=True, help="Input GLB path.")
    parser.add_argument("--out", required=True, help="Output cleaned GLB path.")
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    parser.add_argument(
        "--max-vert-frac",
        type=float,
        default=0.04,
        help="Maximum allowed fraction of removed vertices (default: 0.04).",
    )
    parser.add_argument(
        "--max-area-frac",
        type=float,
        default=0.015,
        help="Maximum allowed fraction of removed surface area (default: 0.015).",
    )
    parser.add_argument(
        "--min-dominant-area-frac",
        type=float,
        default=0.90,
        help="Minimum allowed dominant component surface area fraction (default: 0.90).",
    )
    parser.add_argument(
        "--cap-scars",
        action="store_true",
        help="Triangle-fan cap small boundary scars left by severed needles.",
    )
    parser.add_argument(
        "--prune-floor-curtains",
        action="store_true",
        help="Prune 2D thin vertical shadow-curtain walls beneath elevated limbs.",
    )
    parser.add_argument(
        "--max-debris-area-frac",
        type=float,
        default=0.0005,
        help="Disconnected component area fraction threshold for debris removal (default: 0.0005).",
    )
    parser.add_argument(
        "--keep-dominant-shell-only",
        action="store_true",
        help="Prune all non-dominant welded-3D components regardless of debris area fraction.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze and emit receipt without writing --out.",
    )
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes = read_glb(args.glb)
    receipt = clean_glb(
        doc,
        bin_bytes,
        max_vert_frac=args.max_vert_frac,
        max_area_frac=args.max_area_frac,
        min_dominant_area_frac=args.min_dominant_area_frac,
        cap_scars=args.cap_scars,
        prune_floor_curtains=args.prune_floor_curtains,
        max_debris_area_frac=args.max_debris_area_frac,
        keep_dominant_shell_only=args.keep_dominant_shell_only,
        dry_run=args.dry_run,
    )
    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")

    if args.dry_run:
        print(
            "MESH CLEAN DRY-RUN OK: "
            f"removed_verts={receipt['removed_verts']} "
            f"removed_area_frac={receipt['removed_area_frac']:.5f}"
        )
        return 0

    write_glb(args.out, doc, bin_bytes)
    print(
        "MESH CLEAN OK: "
        f"removed_verts={receipt['removed_verts']} "
        f"removed_area_frac={receipt['removed_area_frac']:.5f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
