"""Pure-Python GLB preparation and gate tool for kits, props, and foliage.

Uses struct + json + numpy + scipy.spatial.ConvexHull + stdlib only.
Zero bpy, zero GPU, zero trimesh.split() calls. Writes glTF 2.0 GLB files
with JSON chunks padded by 0x20 and BIN chunks padded by 0x00.

Usage:
  python tools/kit_prepare.py --glb in.glb --out out.glb
      [--mode {architecture_kit,environment_prop,foliage}]
      [--grid-unit 0.5] [--align-ground] [--add-col]
      [--col-mode {convex,compound_boxes,preserve}]
      [--copy-uv0-to-uv1] [--check-uv2] [--uv2-grid 1024]
      [--max-overlap 0.005] [--min-texel-density 0.0] [--texture-res 1024]
      [--bake-wind-weights] [--check-lods lod1.glb lod2.glb]
      [--json-out receipt.json] [--dry-run]
"""

import argparse
import json
import math
import subprocess
import struct
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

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

MAX_COL_TRIS = 256
COL_MODES = ("convex", "compound_boxes", "preserve")
GRID_TOL = 1e-3
DEFAULT_TEX_RES = 1024
DEFAULT_UV2_GRID = 1024
DEFAULT_MAX_OVERLAP = 0.005


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def read_glb(path):
    """Read a glTF 2.0 GLB into (doc_dict, bin_bytearray)."""
    glb_path = Path(path)
    if not glb_path.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {glb_path}")
    raw = glb_path.read_bytes()
    if len(raw) < 12:
        raise SystemExit(f"ANDON: truncated GLB header: {glb_path}")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        raise SystemExit(f"ANDON: invalid glTF 2.0 GLB: {glb_path}")
    end = min(total_len, len(raw))
    offset = 12
    json_chunk = None
    bin_chunk = b""
    while offset + 8 <= end:
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + chunk_len > end:
            raise SystemExit(f"ANDON: truncated GLB chunk: {glb_path}")
        payload = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            json_chunk = payload
        elif chunk_type == CHUNK_BIN:
            bin_chunk = payload
    if json_chunk is None:
        raise SystemExit(f"ANDON: GLB missing JSON chunk: {glb_path}")
    try:
        doc = json.loads(json_chunk.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"ANDON: invalid JSON chunk in {glb_path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise SystemExit(f"ANDON: GLB JSON root must be an object: {glb_path}")
    return doc, bytearray(bin_chunk)


def write_glb(path, doc, bin_bytes):
    """Write a glTF 2.0 GLB with JSON padded by 0x20 and BIN padded by 0x00."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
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
    if comp_type not in COMP_DTYPES or acc_type not in TYPE_COUNTS:
        raise SystemExit(f"ANDON: unsupported accessor format on {accessor_idx}")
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


def _append_accessor(doc, bin_bytes, arr, acc_type, comp_type, target=None, include_minmax=False):
    padded = _pad4(bytes(bin_bytes), b"\x00")
    if len(padded) > len(bin_bytes):
        bin_bytes.extend(b"\x00" * (len(padded) - len(bin_bytes)))
    raw = np.ascontiguousarray(arr).tobytes()
    off = len(bin_bytes)
    bin_bytes.extend(raw)
    bv = {"buffer": 0, "byteOffset": off, "byteLength": len(raw)}
    if target is not None:
        bv["target"] = target
    bvs = doc.setdefault("bufferViews", [])
    bv_idx = len(bvs)
    bvs.append(bv)
    acc = {
        "bufferView": bv_idx,
        "byteOffset": 0,
        "componentType": int(comp_type),
        "count": int(len(arr)),
        "type": acc_type,
    }
    if include_minmax and len(arr) > 0:
        arr2d = arr.reshape((len(arr), -1))
        acc["min"] = [float(v) for v in arr2d.min(axis=0)]
        acc["max"] = [float(v) for v in arr2d.max(axis=0)]
    accs = doc.setdefault("accessors", [])
    acc_idx = len(accs)
    accs.append(acc)
    return acc_idx


def _is_col_node(node):
    name = str(node.get("name", ""))
    extras = node.get("extras") or {}
    return (
        name.endswith("_COL")
        or "_COL_" in name
        or bool(extras.get("collision_hull"))
        or bool(extras.get("is_collider"))
    )


def _iter_mesh_primitives(doc, include_col=False):
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    seen_mesh_prims = set()
    if nodes:
        for n_idx, node in enumerate(nodes):
            if "mesh" not in node:
                continue
            if not include_col and _is_col_node(node):
                continue
            m_idx = int(node["mesh"])
            if m_idx < 0 or m_idx >= len(meshes):
                continue
            for p_idx, prim in enumerate(meshes[m_idx].get("primitives") or []):
                tag = (m_idx, p_idx)
                if tag in seen_mesh_prims:
                    continue
                seen_mesh_prims.add(tag)
                yield n_idx, m_idx, p_idx, prim
    else:
        for m_idx, mesh in enumerate(meshes):
            for p_idx, prim in enumerate(mesh.get("primitives") or []):
                yield -1, m_idx, p_idx, prim


def _prim_faces(doc, bin_bytes, prim, n_verts):
    if "indices" in prim:
        idx = read_accessor(doc, bin_bytes, int(prim["indices"])).reshape(-1).astype(np.int64)
        if len(idx) % 3 != 0:
            raise SystemExit("ANDON: primitive index count is not a multiple of 3")
        return idx.reshape((-1, 3))
    if n_verts % 3 != 0:
        raise SystemExit("ANDON: non-indexed primitive vertex count is not a multiple of 3")
    return np.arange(n_verts, dtype=np.int64).reshape((-1, 3))


def _collect_geometry(doc, bin_bytes, include_col=False):
    all_verts = []
    all_faces = []
    offset = 0
    for _n_idx, _m_idx, _p_idx, prim in _iter_mesh_primitives(doc, include_col=include_col):
        mode = int(prim.get("mode", 4))
        if mode != 4:
            continue
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs:
            continue
        pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
        faces = _prim_faces(doc, bin_bytes, prim, len(pos))
        all_verts.append(pos)
        all_faces.append(faces + offset)
        offset += len(pos)
    if not all_verts:
        raise SystemExit("ANDON: GLB contains no non-_COL triangle mesh geometry")
    return np.vstack(all_verts), np.vstack(all_faces)


def check_grid_snap(verts, grid_unit=0.5, tol=GRID_TOL):
    """Check bounding extents and pivot modulo grid_unit."""
    g = float(grid_unit)
    if g <= 0.0:
        raise SystemExit(f"ANDON: --grid-unit must be positive, got {g}")
    lo = verts.min(axis=0)
    hi = verts.max(axis=0)
    extents = hi - lo

    def _mod_err(val):
        rem = abs(val % g)
        return min(rem, abs(g - rem))

    ext_errs = [float(_mod_err(float(e))) for e in extents]
    piv_errs = [float(_mod_err(float(v))) for v in (lo[0], lo[1], lo[2])]
    max_ext_err = max(ext_errs)
    max_piv_err = max(piv_errs)
    snapped = (max_ext_err <= tol) and (max_piv_err <= tol)
    return {
        "grid_unit": g,
        "tol": float(tol),
        "extents": [round(float(e), 6) for e in extents],
        "extent_errors": [round(e, 6) for e in ext_errs],
        "pivot_errors": [round(e, 6) for e in piv_errs],
        "snapped": bool(snapped),
    }


def align_ground(doc, bin_bytes):
    """Translate all POSITION vertices along Y so min_y == 0.0."""
    verts, _faces = _collect_geometry(doc, bin_bytes, include_col=False)
    min_y = float(verts[:, 1].min())
    updated_accs = set()
    for _n_idx, _m_idx, _p_idx, prim in _iter_mesh_primitives(doc, include_col=True):
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs:
            continue
        acc_idx = int(attrs["POSITION"])
        if acc_idx in updated_accs:
            continue
        updated_accs.add(acc_idx)
        pos = read_accessor(doc, bin_bytes, acc_idx).astype(np.float32)
        pos[:, 1] -= np.float32(min_y)
        new_bv = _append_accessor(
            doc, bin_bytes, pos, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
        )
        # Replace accessor metadata in place so all referencing primitives stay wired
        doc["accessors"][acc_idx] = doc["accessors"].pop(new_bv)
    return {"min_y_shift": round(-min_y, 6)}


def watertight_telemetry(verts, faces):
    """3D-welded half-edge telemetry without trimesh.split()."""
    if len(verts) == 0 or len(faces) == 0:
        raise SystemExit("ANDON: cannot compute watertight telemetry on empty mesh")
    bmin = verts.min(axis=0)
    bmax = verts.max(axis=0)
    l_max = float(np.max(bmax - bmin))
    if l_max <= 0.0:
        raise SystemExit("ANDON: degenerate mesh bounding box (L_max <= 0)")
    center = 0.5 * (bmin + bmax)
    quant = np.round((verts - center) / (1e-6 * l_max)).astype(np.int64)
    _, first_idx, inverse = np.unique(
        quant, axis=0, return_index=True, return_inverse=True
    )
    wf = inverse.astype(np.int64)[faces]
    u = np.concatenate([wf[:, 0], wf[:, 1], wf[:, 2]])
    v = np.concatenate([wf[:, 1], wf[:, 2], wf[:, 0]])
    lo = np.minimum(u, v)
    hi = np.maximum(u, v)
    edge_hashes = (lo << np.int64(32)) | hi
    _uniq, counts = np.unique(edge_hashes, return_counts=True)
    boundary_edges = int(np.sum(counts == 1))
    non_manifold_edges = int(np.sum(counts > 2))
    return {
        "total_tris": int(len(faces)),
        "welded_verts": int(len(first_idx)),
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "watertight": bool(boundary_edges == 0 and non_manifold_edges == 0),
    }


def _read_png_dimensions_from_glb(doc, bin_bytes):
    images = doc.get("images") or []
    bvs = doc.get("bufferViews") or []
    for img in images:
        bv_idx = img.get("bufferView")
        if bv_idx is None or bv_idx < 0 or bv_idx >= len(bvs):
            continue
        bv = bvs[int(bv_idx)]
        off = int(bv.get("byteOffset", 0))
        length = int(bv.get("byteLength", 0))
        blob = bytes(bin_bytes[off : off + length])
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack_from(">II", blob, 16)
            if w > 0 and h > 0:
                return int(max(w, h))
    return DEFAULT_TEX_RES


def check_texel_density(doc, bin_bytes, min_texel_density=0.0, texture_res=None):
    """Compute median px/m texel density across primitives with TEXCOORD_0."""
    res = int(texture_res) if texture_res is not None else _read_png_dimensions_from_glb(doc, bin_bytes)
    densities = []
    for _n_idx, _m_idx, _p_idx, prim in _iter_mesh_primitives(doc, include_col=False):
        if int(prim.get("mode", 4)) != 4:
            continue
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs or "TEXCOORD_0" not in attrs:
            continue
        pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
        uv = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
        faces = _prim_faces(doc, bin_bytes, prim, len(pos))
        p0, p1, p2 = pos[faces[:, 0]], pos[faces[:, 1]], pos[faces[:, 2]]
        area3d = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
        u0, u1, u2 = uv[faces[:, 0]], uv[faces[:, 1]], uv[faces[:, 2]]
        d1 = u1 - u0
        d2 = u2 - u0
        area_uv = 0.5 * np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0])
        valid = area3d > 1e-12
        if np.any(valid):
            px_per_m = np.sqrt(area_uv[valid] / area3d[valid]) * float(res)
            densities.append(px_per_m)
    if not densities:
        if min_texel_density > 0.0:
            raise SystemExit("ANDON: texel density check requires TEXCOORD_0")
        return {"texture_res": res, "median_px_per_m": None}
    all_d = np.concatenate(densities)
    med = float(np.median(all_d))
    if min_texel_density > 0.0 and med < float(min_texel_density):
        raise SystemExit(
            f"ANDON: median texel density {med:.2f} px/m < floor {float(min_texel_density):.2f} px/m"
        )
    return {"texture_res": res, "median_px_per_m": round(med, 4)}


def _farthest_point_subsample(points, k):
    """Deterministic farthest-point sampling returning k points."""
    n = len(points)
    if n <= k:
        return points
    chosen = np.empty(k, dtype=np.int64)
    chosen[0] = 0
    min_d2 = np.sum((points - points[0]) ** 2, axis=1)
    for i in range(1, k):
        nxt = int(np.argmax(min_d2))
        chosen[i] = nxt
        d2 = np.sum((points - points[nxt]) ** 2, axis=1)
        min_d2 = np.minimum(min_d2, d2)
    return points[chosen]


def _build_convex_hull_mesh(points, max_tris=MAX_COL_TRIS):
    uniq = np.unique(np.round(points, decimals=6), axis=0)
    if len(uniq) < 4:
        raise SystemExit("ANDON: need at least 4 distinct vertices to build _COL hull")
    hull = ConvexHull(uniq)
    simplices = hull.simplices
    # Cap vertex count deterministically so hull has <= max_tris triangles
    target_v = min(len(uniq), (max_tris + 4) // 2)
    while len(simplices) > max_tris and target_v >= 4:
        sub = _farthest_point_subsample(uniq, target_v)
        hull = ConvexHull(sub)
        uniq_used = sub
        simplices = hull.simplices
        if len(simplices) <= max_tris:
            uniq = uniq_used
            break
        target_v = max(4, int(target_v * 0.8))
    if len(simplices) > max_tris:
        raise SystemExit(
            f"ANDON: _COL convex hull exceeds {max_tris} triangles ({len(simplices)})"
        )
    used_idx = np.unique(simplices.ravel())
    remap = np.full(len(uniq), -1, dtype=np.int64)
    remap[used_idx] = np.arange(len(used_idx), dtype=np.int64)
    hull_verts = uniq[used_idx].astype(np.float32)
    hull_faces = remap[simplices].astype(np.uint16)
    return hull_verts, hull_faces


def _box_mesh_arrays(lo_xyz, hi_xyz):
    """Build an 8-vertex, 12-triangle outward-CCW box mesh from (lo_xyz, hi_xyz)."""
    x0, y0, z0 = float(lo_xyz[0]), float(lo_xyz[1]), float(lo_xyz[2])
    x1, y1, z1 = float(hi_xyz[0]), float(hi_xyz[1]), float(hi_xyz[2])
    verts = np.array(
        [
            [x0, y0, z0],
            [x1, y0, z0],
            [x1, y1, z0],
            [x0, y1, z0],
            [x0, y0, z1],
            [x1, y0, z1],
            [x1, y1, z1],
            [x0, y1, z1],
        ],
        dtype=np.float32,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
            [0, 1, 5],
            [0, 5, 4],
            [3, 7, 6],
            [3, 6, 2],
        ],
        dtype=np.uint16,
    )
    return verts, faces


def _decompose_compound_collider_boxes(verts, faces, cell_m=0.01, max_boxes=MAX_COL_TRIS // 12):
    """Decompose solid wall/frame geometry into aperture-preserving AABB boxes.

    Projects render triangles onto the wider horizontal span axis vs vertical Y.
    Any through-aperture (doorway, archway, open window cut completely through the
    thickness axis) has zero covering triangles in that 2D projection and stays
    open, while jambs, sills, and lintels become clean 12-triangle boxes.
    """
    lo = verts.min(axis=0)
    hi = verts.max(axis=0)
    ext = hi - lo
    if float(np.min(ext)) <= 1e-5:
        raise SystemExit("ANDON: degenerate 3D bounding box for --col-mode compound_boxes")

    u_ax = 0 if float(ext[0]) >= float(ext[2]) else 2
    w_ax = 2 if u_ax == 0 else 0
    v_ax = 1

    step = max(float(cell_m), float(max(ext[u_ax], ext[v_ax])) / 512.0)
    nu = max(1, int(round(float(ext[u_ax]) / step)))
    nv = max(1, int(round(float(ext[v_ax]) / step)))
    du = float(ext[u_ax]) / float(nu)
    dv = float(ext[v_ax]) / float(nv)

    occ = np.zeros((nu, nv), dtype=bool)
    p2 = verts[:, [u_ax, v_ax]]
    lo_u, lo_v = float(lo[u_ax]), float(lo[v_ax])

    for tri in faces:
        t = p2[tri]
        t_min_u = float(t[:, 0].min())
        t_max_u = float(t[:, 0].max())
        t_min_v = float(t[:, 1].min())
        t_max_v = float(t[:, 1].max())
        iu0 = max(0, int(math.floor((t_min_u - lo_u) / du)))
        iu1 = min(nu - 1, int(math.floor((t_max_u - lo_u) / du)))
        iv0 = max(0, int(math.floor((t_min_v - lo_v) / dv)))
        iv1 = min(nv - 1, int(math.floor((t_max_v - lo_v) / dv)))
        if iu1 < iu0 or iv1 < iv0:
            continue
        a, b, c = t[0], t[1], t[2]
        denom = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(denom) < 1e-12:
            continue
        us = lo_u + (np.arange(iu0, iu1 + 1, dtype=np.float64) + 0.5) * du
        vs = lo_v + (np.arange(iv0, iv1 + 1, dtype=np.float64) + 0.5) * dv
        gu, gv = np.meshgrid(us, vs, indexing="ij")
        w0 = ((b[1] - c[1]) * (gu - c[0]) + (c[0] - b[0]) * (gv - c[1])) / denom
        w1 = ((c[1] - a[1]) * (gu - c[0]) + (a[0] - c[0]) * (gv - c[1])) / denom
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if np.any(inside):
            occ[iu0 : iu1 + 1, iv0 : iv1 + 1] |= inside

    if not np.any(occ):
        return [(lo.copy(), hi.copy())]

    def _greedy_rects(grid_mask):
        rem = grid_mask.copy()
        rects = []
        g_nu, g_nv = rem.shape
        while np.any(rem):
            flat_idx = int(np.argmax(rem))
            r_u0, r_v0 = divmod(flat_idx, g_nv)
            # Prefer full-height vertical jamb columns first when starting at floor v=0
            r_v1 = r_v0 + 1
            while r_v1 < g_nv and rem[r_u0, r_v1]:
                r_v1 += 1
            r_u1 = r_u0 + 1
            while r_u1 < g_nu and np.all(rem[r_u1, r_v0:r_v1]):
                r_u1 += 1
            rem[r_u0:r_u1, r_v0:r_v1] = False
            rects.append((r_u0, r_u1, r_v0, r_v1))
        return rects

    rects = _greedy_rects(occ)
    if len(rects) > max_boxes:
        return _decompose_compound_collider_boxes(
            verts, faces, cell_m=max(step * 2.0, 0.10), max_boxes=max_boxes
        )

    boxes = []
    for iu0, iu1, iv0, iv1 in rects:
        b_lo = lo.copy()
        b_hi = hi.copy()
        b_lo[u_ax] = lo_u + float(iu0) * du
        b_hi[u_ax] = lo_u + float(iu1) * du
        b_lo[v_ax] = lo_v + float(iv0) * dv
        b_hi[v_ax] = lo_v + float(iv1) * dv
        b_lo[w_ax] = float(lo[w_ax])
        b_hi[w_ax] = float(hi[w_ax])
        boxes.append((b_lo, b_hi))
    return boxes


def _strip_existing_col_scene_refs(doc):
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    col_ids = {idx for idx, n in enumerate(nodes) if _is_col_node(n)}
    if not col_ids:
        return 0
    non_col_meshes = {
        int(n["mesh"])
        for idx, n in enumerate(nodes)
        if idx not in col_ids and "mesh" in n
    }
    for idx in col_ids:
        m_idx = nodes[idx].get("mesh")
        if m_idx is not None and 0 <= int(m_idx) < len(meshes) and int(m_idx) not in non_col_meshes:
            meshes[int(m_idx)]["primitives"] = []
    for sc in doc.get("scenes") or []:
        if "nodes" in sc:
            sc["nodes"] = [int(i) for i in sc["nodes"] if int(i) not in col_ids]
    for idx, n in enumerate(nodes):
        if idx in col_ids:
            n.pop("mesh", None)
            n["extras"] = {}
            n["name"] = f"_retired_col_{idx}"
        elif "children" in n:
            n["children"] = [int(c) for c in n["children"] if int(c) not in col_ids]
    return len(col_ids)


def add_col_hull(doc, bin_bytes, stem, col_mode="convex"):
    """Append _COL collision node(s) using convex, compound_boxes, or preserve mode."""
    if col_mode not in COL_MODES:
        raise SystemExit(f"ANDON: unsupported --col-mode {col_mode!r}; expected one of {COL_MODES}")

    if col_mode == "preserve":
        info = check_col_nodes(doc, bin_bytes, required=True)
        return {
            "col_mode": "preserve",
            "col_node_count": info["col_node_count"],
            "col_tris": info["col_total_tris"],
        }

    verts, faces = _collect_geometry(doc, bin_bytes, include_col=False)
    if col_mode == "convex":
        hull_v, hull_f = _build_convex_hull_mesh(verts, max_tris=MAX_COL_TRIS)
        pos_acc = _append_accessor(
            doc, bin_bytes, hull_v, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
        )
        idx_acc = _append_accessor(
            doc,
            bin_bytes,
            hull_f.reshape(-1),
            "SCALAR",
            COMP_USHORT,
            target=34963,
            include_minmax=False,
        )
        meshes = doc.setdefault("meshes", [])
        mesh_idx = len(meshes)
        col_name = f"{stem}_COL"
        meshes.append(
            {
                "name": col_name,
                "primitives": [{"attributes": {"POSITION": pos_acc}, "indices": idx_acc, "mode": 4}],
            }
        )
        nodes = doc.setdefault("nodes", [])
        node_idx = len(nodes)
        nodes.append(
            {
                "name": col_name,
                "mesh": mesh_idx,
                "extras": {"collision_hull": True, "col_mode": "convex"},
            }
        )
        scenes = doc.setdefault("scenes", [{"nodes": []}])
        scenes[0].setdefault("nodes", []).append(node_idx)
        return {
            "col_mode": "convex",
            "col_node": col_name,
            "col_node_count": 1,
            "col_tris": int(len(hull_f)),
            "col_verts": int(len(hull_v)),
        }

    # compound_boxes mode
    _strip_existing_col_scene_refs(doc)
    boxes = _decompose_compound_collider_boxes(verts, faces)
    if len(boxes) * 12 > MAX_COL_TRIS:
        raise SystemExit(
            f"ANDON: compound_boxes produced {len(boxes) * 12} tris > limit {MAX_COL_TRIS}"
        )
    meshes = doc.setdefault("meshes", [])
    nodes = doc.setdefault("nodes", [])
    scenes = doc.setdefault("scenes", [{"nodes": []}])
    col_names = []
    tot_tris = 0
    tot_verts = 0
    for b_idx, (b_lo, b_hi) in enumerate(boxes):
        bv, bf = _box_mesh_arrays(b_lo, b_hi)
        pos_acc = _append_accessor(
            doc, bin_bytes, bv, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
        )
        idx_acc = _append_accessor(
            doc,
            bin_bytes,
            bf.reshape(-1),
            "SCALAR",
            COMP_USHORT,
            target=34963,
            include_minmax=False,
        )
        mesh_idx = len(meshes)
        col_name = f"{stem}_COL_{b_idx}" if len(boxes) > 1 else f"{stem}_COL"
        meshes.append(
            {
                "name": col_name,
                "primitives": [{"attributes": {"POSITION": pos_acc}, "indices": idx_acc, "mode": 4}],
            }
        )
        node_idx = len(nodes)
        nodes.append(
            {
                "name": col_name,
                "mesh": mesh_idx,
                "extras": {"collision_hull": True, "col_mode": "compound_boxes"},
            }
        )
        scenes[0].setdefault("nodes", []).append(node_idx)
        col_names.append(col_name)
        tot_tris += int(len(bf))
        tot_verts += int(len(bv))

    return {
        "col_mode": "compound_boxes",
        "col_node": col_names[0],
        "col_nodes": col_names,
        "col_node_count": len(col_names),
        "col_tris": tot_tris,
        "col_verts": tot_verts,
    }


def check_col_nodes(doc, bin_bytes, required=False):
    col_nodes = [n for n in (doc.get("nodes") or []) if _is_col_node(n)]
    if required and not col_nodes:
        raise SystemExit("ANDON: missing required _COL collision node")
    total_tris = 0
    meshes = doc.get("meshes") or []
    for node in col_nodes:
        if "mesh" not in node:
            continue
        m = meshes[int(node["mesh"])]
        for prim in m.get("primitives") or []:
            pos = read_accessor(doc, bin_bytes, int(prim["attributes"]["POSITION"]))
            faces = _prim_faces(doc, bin_bytes, prim, len(pos))
            total_tris += len(faces)
    if total_tris > MAX_COL_TRIS:
        raise SystemExit(
            f"ANDON: _COL triangle count {total_tris} exceeds limit {MAX_COL_TRIS}"
        )
    return {"col_node_count": int(len(col_nodes)), "col_total_tris": int(total_tris)}


def copy_uv0_to_uv1(doc, bin_bytes):
    """Copy TEXCOORD_0 to TEXCOORD_1 across all non-_COL primitives."""
    copied = 0
    for _n_idx, _m_idx, _p_idx, prim in _iter_mesh_primitives(doc, include_col=False):
        attrs = prim.get("attributes") or {}
        if "TEXCOORD_0" not in attrs:
            raise SystemExit("ANDON: --copy-uv0-to-uv1 requires TEXCOORD_0 on all primitives")
        uv0 = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float32)
        uv1_acc = _append_accessor(
            doc, bin_bytes, uv0, "VEC2", COMP_FLOAT, target=34962, include_minmax=True
        )
        attrs["TEXCOORD_1"] = uv1_acc
        copied += 1
    return {"uv1_primitives_copied": int(copied)}


def check_uv2_overlap(doc, bin_bytes, uv2_grid=DEFAULT_UV2_GRID, max_overlap=DEFAULT_MAX_OVERLAP):
    """Vectorized numpy UV2 overlap check with centroid-inward shrink."""
    g = int(uv2_grid)
    if g < 16:
        raise SystemExit(f"ANDON: --uv2-grid must be >= 16, got {g}")
    shrink = 0.75 / float(g)
    occ = np.zeros((g, g), dtype=np.int32)
    tri_count = 0
    checked_prims = 0

    for _n_idx, _m_idx, _p_idx, prim in _iter_mesh_primitives(doc, include_col=False):
        if int(prim.get("mode", 4)) != 4:
            continue
        attrs = prim.get("attributes") or {}
        if "TEXCOORD_1" not in attrs:
            raise SystemExit("ANDON: missing TEXCOORD_1 for --check-uv2")
        uv = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_1"])).astype(np.float64)
        if len(uv) == 0 or not np.all(np.isfinite(uv)):
            raise SystemExit("ANDON: TEXCOORD_1 contains empty or non-finite values")
        if float(uv.min()) < -1e-5 or float(uv.max()) > 1.0 + 1e-5:
            raise SystemExit(
                f"ANDON: TEXCOORD_1 out of [0, 1] bounds (min={uv.min():.5f}, max={uv.max():.5f})"
            )
        pos_count = int(doc["accessors"][int(attrs["POSITION"])]["count"])
        faces = _prim_faces(doc, bin_bytes, prim, pos_count)
        checked_prims += 1

        for f in faces:
            tri = uv[f]
            c = tri.mean(axis=0)
            vecs = tri - c
            lens = np.linalg.norm(vecs, axis=1, keepdims=True)
            shrunk = c + np.where(lens > 1e-12, vecs * np.maximum(0.0, 1.0 - shrink / np.maximum(lens, 1e-12)), 0.0)
            px = shrunk * float(g - 1)
            x0 = max(0, int(math.floor(float(px[:, 0].min()))))
            x1 = min(g - 1, int(math.ceil(float(px[:, 0].max()))))
            y0 = max(0, int(math.floor(float(px[:, 1].min()))))
            y1 = min(g - 1, int(math.ceil(float(px[:, 1].max()))))
            if x1 < x0 or y1 < y0:
                continue
            p0, p1, p2 = px[0], px[1], px[2]
            denom = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
            if abs(denom) < 1e-12:
                continue
            xs = np.arange(x0, x1 + 1, dtype=np.float64) + 0.5
            ys = np.arange(y0, y1 + 1, dtype=np.float64) + 0.5
            gx, gy = np.meshgrid(xs, ys)
            w0 = ((p1[1] - p2[1]) * (gx - p2[0]) + (p2[0] - p1[0]) * (gy - p2[1])) / denom
            w1 = ((p2[1] - p0[1]) * (gx - p2[0]) + (p0[0] - p2[0]) * (gy - p2[1])) / denom
            w2 = 1.0 - w0 - w1
            inside = (w0 >= 0.0) & (w1 >= 0.0) & (w2 >= 0.0)
            if np.any(inside):
                occ[y0 : y1 + 1, x0 : x1 + 1][inside] += 1
            tri_count += 1

    if checked_prims == 0:
        raise SystemExit("ANDON: no primitives checked for UV2 overlap")

    covered = int(np.sum(occ > 0))
    overlapped = int(np.sum(occ > 1))
    overlap_ratio = float(overlapped) / float(covered) if covered > 0 else 0.0
    if overlap_ratio > float(max_overlap):
        raise SystemExit(
            f"ANDON: UV2 overlap ratio {overlap_ratio:.5f} > max_overlap {float(max_overlap):.5f}"
        )
    return {
        "uv2_grid": g,
        "covered_texels": covered,
        "overlapped_texels": overlapped,
        "overlap_ratio": round(overlap_ratio, 6),
        "tris_rasterized": int(tri_count),
    }


def bake_wind_weights(doc, bin_bytes):
    """Bake SCALAR FLOAT _WIND_WEIGHT wind weights on all non-_COL primitives (never COLOR_0)."""
    verts, _faces = _collect_geometry(doc, bin_bytes, include_col=False)
    min_y = float(verts[:, 1].min())
    max_y = float(verts[:, 1].max())
    height = max(max_y - min_y, 1e-6)
    cx = float(0.5 * (verts[:, 0].min() + verts[:, 0].max()))
    cz = float(0.5 * (verts[:, 2].min() + verts[:, 2].max()))
    radii = np.hypot(verts[:, 0] - cx, verts[:, 2] - cz)
    max_r = max(float(radii.max()), 1e-6)

    baked_prims = 0
    for _n_idx, _m_idx, _p_idx, prim in _iter_mesh_primitives(doc, include_col=False):
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs:
            continue
        pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
        t = np.clip((pos[:, 1] - min_y) / height, 0.0, 1.0)
        v_sway = np.clip(0.5 * (1.0 - np.cos(math.pi * t)), 0.0, 1.0)
        r_reach = np.clip(np.hypot(pos[:, 0] - cx, pos[:, 2] - cz) / max_r, 0.0, 1.0)
        raw_w = v_sway * (0.65 + 0.35 * r_reach)
        w_hi = max(float(raw_w.max()), 1e-8)
        wind = np.clip(raw_w / w_hi, 0.0, 1.0).astype(np.float32)
        wind_acc = _append_accessor(
            doc, bin_bytes, wind, "SCALAR", COMP_FLOAT, target=34962, include_minmax=True
        )
        attrs.pop("COLOR_0", None)
        attrs["_WIND_WEIGHT"] = wind_acc
        baked_prims += 1
    return {
        "wind_primitives_baked": int(baked_prims),
        "attribute": "_WIND_WEIGHT",
        "height": round(height, 6),
        "max_r": round(max_r, 6),
    }


def check_lods(lod0_path, lod1_path, lod2_path):
    """Check 3-tier LOD triangle budgets and AABB drift."""
    info = []
    for label, p in (("LOD0", lod0_path), ("LOD1", lod1_path), ("LOD2", lod2_path)):
        d, b = read_glb(p)
        v, f = _collect_geometry(d, b, include_col=False)
        info.append((label, len(f), v.min(axis=0), v.max(axis=0)))

    n0, n1, n2 = info[0][1], info[1][1], info[2][1]
    if n0 <= 0:
        raise SystemExit("ANDON: LOD0 has zero triangles")
    if n1 > int(math.floor(0.50 * n0)):
        raise SystemExit(f"ANDON: LOD1 tris {n1} > 50% of LOD0 tris {n0}")
    if n2 > int(math.floor(0.25 * n0)):
        raise SystemExit(f"ANDON: LOD2 tris {n2} > 25% of LOD0 tris {n0}")
    if not (n2 < n1):
        raise SystemExit(f"ANDON: LOD2 tris {n2} must be strictly less than LOD1 tris {n1}")

    bmin0, bmax0 = info[0][2], info[0][3]
    max_ext = max(float(np.max(bmax0 - bmin0)), 1e-6)
    max_drift = 0.0
    for _lbl, _nf, bmin_k, bmax_k in info[1:]:
        drift = max(float(np.max(np.abs(bmin_k - bmin0))), float(np.max(np.abs(bmax_k - bmax0))))
        max_drift = max(max_drift, drift)
    if max_drift > 0.02 * max_ext:
        raise SystemExit(
            f"ANDON: LOD AABB drift {max_drift:.6f} > 2% of max extent ({0.02 * max_ext:.6f})"
        )
    return {
        "lod0_tris": int(n0),
        "lod1_tris": int(n1),
        "lod2_tris": int(n2),
        "max_aabb_drift": round(max_drift, 6),
        "drift_limit": round(0.02 * max_ext, 6),
    }


def invoke_blender_lod(in_glb, out_lod1, out_lod2, blender_exe="blender"):
    """Helper to invoke tools/_blender_lod.py when Blender is available."""
    script = Path(__file__).resolve().parent / "_blender_lod.py"
    if not script.is_file():
        raise SystemExit(f"ANDON: missing helper script {script}")
    cmd = [
        str(blender_exe),
        "--background",
        "--python",
        str(script),
        "--",
        "--glb",
        str(in_glb),
        "--out-lod1",
        str(out_lod1),
        "--out-lod2",
        str(out_lod2),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise SystemExit(f"ANDON: _blender_lod.py failed (rc={res.returncode}): {res.stderr}")
    return res.stdout


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Prepare and gate modular kit, environment prop, and foliage GLBs."
    )
    parser.add_argument("--glb", required=True, help="Input GLB path.")
    parser.add_argument("--out", default=None, help="Output GLB path.")
    parser.add_argument(
        "--mode",
        default="environment_prop",
        choices=("architecture_kit", "environment_prop", "foliage"),
        help="Asset preparation mode (default: environment_prop).",
    )
    parser.add_argument("--grid-unit", type=float, default=0.5, help="Grid snap unit in meters (default: 0.5).")
    parser.add_argument("--align-ground", action="store_true", help="Shift Y so min_y == 0.0.")
    parser.add_argument("--add-col", action="store_true", help="Append or check _COL collision node(s) (<= 256 tris).")
    parser.add_argument(
        "--col-mode",
        default="convex",
        choices=COL_MODES,
        help="Collider authoring mode for --add-col (default: convex; use compound_boxes for portals/arches).",
    )
    parser.add_argument("--copy-uv0-to-uv1", action="store_true", help="Copy TEXCOORD_0 to TEXCOORD_1.")
    parser.add_argument("--check-uv2", action="store_true", help="Check TEXCOORD_1 bounds and overlap.")
    parser.add_argument("--uv2-grid", type=int, default=DEFAULT_UV2_GRID, help="UV2 occupancy grid size.")
    parser.add_argument("--max-overlap", type=float, default=DEFAULT_MAX_OVERLAP, help="Max UV2 overlap ratio.")
    parser.add_argument("--min-texel-density", type=float, default=0.0, help="Min median px/m texel density.")
    parser.add_argument("--texture-res", type=int, default=None, help="Override texture resolution for density.")
    parser.add_argument("--bake-wind-weights", action="store_true", help="Bake foliage _WIND_WEIGHT scalar weights.")
    parser.add_argument("--check-lods", nargs=2, metavar=("LOD1", "LOD2"), default=None, help="Check LOD1 and LOD2 GLBs.")
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    parser.add_argument("--dry-run", action="store_true", help="Run checks without writing --out.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes = read_glb(args.glb)
    stem = Path(args.glb).stem
    receipt = {"mode": args.mode, "input_glb": str(args.glb), "dry_run": bool(args.dry_run)}

    if args.align_ground:
        receipt["align_ground"] = align_ground(doc, bin_bytes)

    if args.copy_uv0_to_uv1:
        receipt["copy_uv0_to_uv1"] = copy_uv0_to_uv1(doc, bin_bytes)

    if args.bake_wind_weights:
        receipt["wind_weights"] = bake_wind_weights(doc, bin_bytes)

    if args.add_col:
        receipt["col_added"] = add_col_hull(doc, bin_bytes, stem, col_mode=args.col_mode)

    verts, faces = _collect_geometry(doc, bin_bytes, include_col=False)
    receipt["watertight"] = watertight_telemetry(verts, faces)

    if args.mode == "architecture_kit":
        receipt["grid_snap"] = check_grid_snap(verts, grid_unit=args.grid_unit)

    if args.min_texel_density > 0.0 or args.texture_res is not None:
        receipt["texel_density"] = check_texel_density(
            doc, bin_bytes, min_texel_density=args.min_texel_density, texture_res=args.texture_res
        )

    if args.check_uv2:
        receipt["uv2_overlap"] = check_uv2_overlap(
            doc, bin_bytes, uv2_grid=args.uv2_grid, max_overlap=args.max_overlap
        )

    receipt["col_check"] = check_col_nodes(doc, bin_bytes, required=bool(args.add_col))

    if args.check_lods:
        receipt["lod_check"] = check_lods(args.glb, args.check_lods[0], args.check_lods[1])

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")

    if not args.dry_run and args.out:
        write_glb(args.out, doc, bin_bytes)
        receipt["output_glb"] = str(args.out)

    print(
        f"KIT PREPARE OK: mode={args.mode} tris={receipt['watertight']['total_tris']} "
        f"watertight={receipt['watertight']['watertight']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
