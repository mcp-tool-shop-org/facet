"""Pure-Python ship/vehicle assembly, rigging, sockets, and walkable _COL tool.

Uses struct + json + numpy + scipy.spatial.ConvexHull + stdlib only.
Zero bpy, zero GPU, zero trimesh.split() calls. Writes glTF 2.0 GLB files
with JSON chunks padded by 0x20 and BIN chunks padded by 0x00.

Usage:
  python tools/ship_rig.py --glb hull.glb --out ship.glb
      [--align-waterline] [--waterline-frac 0.32]
      [--add-sockets] [--add-rigging] [--mast-height-frac 0.85]
      [--furl-ratio 0.35] [--billow 0.12]
      [--add-col] [--validate] [--json-out receipt.json]
"""

import argparse
import json
import math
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

REQUIRED_SHIP_SOCKETS = (
    "socket_buoyancy_pivot",
    "socket_helm",
    "socket_lantern_bow",
    "socket_cargo_0",
    "socket_rider_0",
    "socket_mast_step_0",
)
MAX_SHIP_COL_HULLS = 6
MAX_SHIP_COL_TRIS = 256

RIG_NODE_NAMES = ("ship_mast", "ship_rigging_ropes", "ship_sail")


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


def read_accessor(doc, bin_bytes, accessor_idx):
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
    return name.endswith("_COL") or bool(extras.get("collision_hull"))


def _is_rig_node(node):
    return str(node.get("name", "")) in RIG_NODE_NAMES


def _collect_hull_vertices(doc, bin_bytes):
    pts = []
    meshes = doc.get("meshes") or []
    for node in doc.get("nodes") or []:
        if "mesh" not in node or _is_col_node(node) or _is_rig_node(node):
            continue
        m = meshes[int(node["mesh"])]
        for prim in m.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pts.append(read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64))
    if not pts:
        raise SystemExit("ANDON: GLB has no hull mesh vertices")
    return np.vstack(pts)


def _deck_surface_y(hull_verts, z_lo, z_hi, inner_x_frac=0.55):
    """Estimate deck floor Y from inner hull vertices in the given Z band."""
    x_half = float(np.max(np.abs(hull_verts[:, 0]))) * float(inner_x_frac)
    mask = (
        (hull_verts[:, 2] >= z_lo)
        & (hull_verts[:, 2] <= z_hi)
        & (np.abs(hull_verts[:, 0]) <= max(x_half, 1e-4))
    )
    patch = hull_verts[mask]
    if len(patch) == 0:
        return float(np.percentile(hull_verts[:, 1], 55.0))
    return float(np.median(patch[:, 1]))


def align_waterline(doc, bin_bytes, waterline_frac=0.32):
    """Center X/Z and shift Y so calm waterline sits at y = 0.0."""
    wf = float(waterline_frac)
    if not (0.05 <= wf <= 0.85):
        raise SystemExit(f"ANDON: --waterline-frac must be in [0.05, 0.85], got {wf}")
    hv = _collect_hull_vertices(doc, bin_bytes)
    lo = hv.min(axis=0)
    hi = hv.max(axis=0)
    height = float(hi[1] - lo[1])
    if height <= 1e-6:
        raise SystemExit("ANDON: hull has zero vertical height")

    shift_x = 0.5 * float(lo[0] + hi[0])
    shift_y = float(lo[1]) + wf * height
    shift_z = 0.5 * float(lo[2] + hi[2])
    shift = np.array([shift_x, shift_y, shift_z], dtype=np.float32)

    updated = set()
    meshes = doc.get("meshes") or []
    for node in doc.get("nodes") or []:
        if "mesh" not in node:
            continue
        m = meshes[int(node["mesh"])]
        for prim in m.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            acc_idx = int(attrs["POSITION"])
            if acc_idx in updated:
                continue
            updated.add(acc_idx)
            pos = read_accessor(doc, bin_bytes, acc_idx).astype(np.float32)
            pos -= shift
            new_acc = _append_accessor(
                doc, bin_bytes, pos, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
            )
            doc["accessors"][acc_idx] = doc["accessors"].pop(new_acc)

    hv_after = _collect_hull_vertices(doc, bin_bytes)
    return {
        "waterline_frac": wf,
        "shift": [round(float(-s), 6) for s in shift],
        "min_y": round(float(hv_after[:, 1].min()), 6),
        "max_y": round(float(hv_after[:, 1].max()), 6),
    }


def _append_named_node(doc, name, translation=None, mesh_idx=None, extras=None):
    nodes = doc.setdefault("nodes", [])
    existing = next((n for n in nodes if n.get("name") == name), None)
    node = existing if existing is not None else {"name": name}
    if translation is not None:
        node["translation"] = [float(v) for v in translation]
    if mesh_idx is not None:
        node["mesh"] = int(mesh_idx)
    if extras is not None:
        node["extras"] = dict(extras)
    if existing is None:
        idx = len(nodes)
        nodes.append(node)
        doc.setdefault("scenes", [{"nodes": []}])[0].setdefault("nodes", []).append(idx)
        return idx
    return nodes.index(existing)


def add_sockets(doc, bin_bytes):
    """Add all 6 mandatory named empty socket nodes with charter_socket extras."""
    hv = _collect_hull_vertices(doc, bin_bytes)
    lo = hv.min(axis=0)
    hi = hv.max(axis=0)
    width = float(hi[0] - lo[0])
    length = float(hi[2] - lo[2])

    deck_mid_y = _deck_surface_y(hv, -0.15 * length, 0.15 * length)
    deck_stern_y = _deck_surface_y(hv, lo[2] + 0.08 * length, lo[2] + 0.30 * length)
    rider_y = _deck_surface_y(hv, lo[2] + 0.12 * length, lo[2] + 0.28 * length)

    specs = {
        "socket_buoyancy_pivot": ([0.0, 0.0, 0.0], {"charter_socket": True}),
        "socket_mast_step_0": ([0.0, deck_mid_y, 0.05 * length], {"charter_socket": True}),
        "socket_helm": ([0.0, deck_stern_y, lo[2] + 0.16 * length], {"charter_socket": True}),
        "socket_lantern_bow": (
            [0.0, float(hi[1]) + 0.08, hi[2] - 0.05 * length],
            {"charter_socket": True},
        ),
        "socket_cargo_0": (
            [0.0, deck_mid_y, -0.12 * length],
            {
                "charter_socket": True,
                "clearance_box": [round(0.45 * width, 4), round(0.35 * width, 4), round(0.22 * length, 4)],
            },
        ),
        "socket_rider_0": ([0.0, rider_y, lo[2] + 0.20 * length], {"charter_socket": True}),
    }
    for name, (pos, extras) in specs.items():
        _append_named_node(doc, name, translation=pos, extras=extras)
    return {name: [round(v, 6) for v in pos] for name, (pos, _e) in specs.items()}


def _build_tapered_cylinder(p0, p1, r0, r1, segments=10):
    axis = p1 - p0
    axis_len = float(np.linalg.norm(axis))
    if axis_len < 1e-8:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint16)
    d = axis / axis_len
    ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(d, ref))) > 0.9:
        ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    u = np.cross(d, ref)
    u /= float(np.linalg.norm(u))
    v = np.cross(d, u)

    verts = []
    faces = []
    for i in range(segments):
        th = 2.0 * math.pi * float(i) / float(segments)
        radial = math.cos(th) * u + math.sin(th) * v
        verts.append(p0 + r0 * radial)
        verts.append(p1 + r1 * radial)
    for i in range(segments):
        nxt = (i + 1) % segments
        b0, t0 = 2 * i, 2 * i + 1
        b1, t1 = 2 * nxt, 2 * nxt + 1
        faces.append([b0, b1, t1])
        faces.append([b0, t1, t0])
    return np.asarray(verts, dtype=np.float32), np.asarray(faces, dtype=np.uint16)


def _concat_parts(parts):
    vs = []
    fs = []
    off = 0
    for v, f in parts:
        if len(v) == 0 or len(f) == 0:
            continue
        vs.append(np.asarray(v, dtype=np.float32))
        fs.append(np.asarray(f, dtype=np.uint16) + off)
        off += len(v)
    return np.vstack(vs), np.vstack(fs)


def _build_catenary_rope(p_start, p_end, sag=0.12, steps=10, radius=0.012, sides=6):
    """Analytic catenary curve y(s) = a * cosh(s / a) wrapped in a 6-sided tube."""
    pts = []
    a = max(0.5, 1.0 / max(sag, 1e-4))
    cosh_half = math.cosh(0.5 / a)
    denom = max(cosh_half - 1.0, 1e-8)
    for i in range(steps + 1):
        t = float(i) / float(steps)
        s = t - 0.5
        base = (1.0 - t) * p_start + t * p_end
        drop = sag * (cosh_half - math.cosh(s / a)) / denom
        base[1] -= drop
        pts.append(base)
    seg_parts = []
    for i in range(steps):
        seg_parts.append(_build_tapered_cylinder(pts[i], pts[i + 1], radius, radius, segments=sides))
    return _concat_parts(seg_parts)


def _build_curved_sail(center_top, span_x, drop_y, furl_ratio=0.35, billow=0.12, nx=8, ny=8):
    """Manifold double-sided curved quad-grid sail with COLOR_0.r pin weights."""
    fr = float(np.clip(furl_ratio, 0.0, 1.0))
    eff_drop = drop_y * (1.0 - 0.72 * fr)
    eff_billow = billow * (1.0 - 0.65 * fr)

    verts = []
    cols = []
    for iy in range(ny + 1):
        v = float(iy) / float(ny)  # 0 at top yardarm, 1 at bottom foot
        pin_r = 1.0 - v
        for ix in range(nx + 1):
            u = float(ix) / float(nx)
            x = (u - 0.5) * span_x
            y = float(center_top[1]) - v * eff_drop
            z = float(center_top[2]) + eff_billow * math.sin(math.pi * v) * math.sin(math.pi * u)
            verts.append([x, y, z])
            cols.append([pin_r, 0.0, 0.0, 1.0])

    front_faces = []
    for iy in range(ny):
        for ix in range(nx):
            a = iy * (nx + 1) + ix
            b = a + 1
            c = a + (nx + 1) + 1
            d = a + (nx + 1)
            front_faces.append([a, b, c])
            front_faces.append([a, c, d])

    n_front = len(verts)
    back_verts = [[p[0], p[1], p[2] - 0.004] for p in verts]
    back_cols = list(cols)
    back_faces = [[f[0] + n_front, f[2] + n_front, f[1] + n_front] for f in front_faces]

    all_v = np.asarray(verts + back_verts, dtype=np.float32)
    all_c = np.asarray(cols + back_cols, dtype=np.float32)
    all_f = np.asarray(front_faces + back_faces, dtype=np.uint16)
    return all_v, all_f, all_c


def _planar_uv0(verts):
    """Generate normalized [0, 1] VEC2 float32 UV coordinates from vertex bounds."""
    v = np.asarray(verts, dtype=np.float64)
    if len(v) == 0:
        return np.zeros((0, 2), dtype=np.float32)
    lo = v.min(axis=0)
    hi = v.max(axis=0)
    span = hi - lo
    # Pick the two widest axes for clean [0, 1] planar projection
    axes = np.argsort(span)[::-1][:2]
    u_ax, v_ax = int(axes[0]), int(axes[1])
    u = (v[:, u_ax] - lo[u_ax]) / span[u_ax] if span[u_ax] > 1e-9 else np.zeros(len(v))
    w = (v[:, v_ax] - lo[v_ax]) / span[v_ax] if span[v_ax] > 1e-9 else np.zeros(len(v))
    return np.clip(np.stack([u, w], axis=1), 0.0, 1.0).astype(np.float32)


def _append_mesh_node(doc, bin_bytes, name, verts, faces, colors=None, extras=None, include_uv=False):
    pos_acc = _append_accessor(
        doc, bin_bytes, verts, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
    )
    idx_acc = _append_accessor(
        doc, bin_bytes, faces.reshape(-1), "SCALAR", COMP_USHORT, target=34963
    )
    attrs = {"POSITION": pos_acc}
    if include_uv:
        uvs = _planar_uv0(verts)
        attrs["TEXCOORD_0"] = _append_accessor(
            doc, bin_bytes, uvs, "VEC2", COMP_FLOAT, target=34962, include_minmax=True
        )
    if colors is not None:
        attrs["COLOR_0"] = _append_accessor(
            doc, bin_bytes, colors, "VEC4", COMP_FLOAT, target=34962
        )
    meshes = doc.setdefault("meshes", [])
    mesh_idx = len(meshes)
    meshes.append({"name": name, "primitives": [{"attributes": attrs, "indices": idx_acc, "mode": 4}]})
    _append_named_node(doc, name, mesh_idx=mesh_idx, extras=extras)
    return mesh_idx


def add_rigging(doc, bin_bytes, mast_height_frac=0.85, furl_ratio=0.35, billow=0.12):
    """Append ship_mast, ship_rigging_ropes, and ship_sail as separate mesh nodes."""
    hv = _collect_hull_vertices(doc, bin_bytes)
    lo = hv.min(axis=0)
    hi = hv.max(axis=0)
    width = float(hi[0] - lo[0])
    length = float(hi[2] - lo[2])

    mast_z = 0.05 * length
    deck_y = _deck_surface_y(hv, mast_z - 0.1 * length, mast_z + 0.1 * length)
    mast_h = max(0.5, float(mast_height_frac) * length)
    mast_base = np.array([0.0, deck_y, mast_z], dtype=np.float64)
    mast_top = np.array([0.0, deck_y + mast_h, mast_z], dtype=np.float64)
    yard_y = deck_y + 0.80 * mast_h
    yard_half = 0.60 * width

    mast_pole = _build_tapered_cylinder(mast_base, mast_top, 0.055 * width, 0.025 * width, segments=10)
    yard = _build_tapered_cylinder(
        np.array([-yard_half, yard_y, mast_z], dtype=np.float64),
        np.array([yard_half, yard_y, mast_z], dtype=np.float64),
        0.025 * width,
        0.020 * width,
        segments=8,
    )
    mv, mf = _concat_parts([mast_pole, yard])
    _append_mesh_node(doc, bin_bytes, "ship_mast", mv, mf, include_uv=True)

    bow_pt = np.array([0.0, float(hi[1]), float(hi[2])], dtype=np.float64)
    stern_l = np.array([0.42 * width, float(hi[1]), float(lo[2])], dtype=np.float64)
    stern_r = np.array([-0.42 * width, float(hi[1]), float(lo[2])], dtype=np.float64)
    shroud_l = np.array([0.48 * width, float(hi[1]), mast_z], dtype=np.float64)
    shroud_r = np.array([-0.48 * width, float(hi[1]), mast_z], dtype=np.float64)

    ropes = [
        _build_catenary_rope(mast_top, bow_pt, sag=0.10 * mast_h),
        _build_catenary_rope(mast_top, stern_l, sag=0.08 * mast_h),
        _build_catenary_rope(mast_top, stern_r, sag=0.08 * mast_h),
        _build_catenary_rope(mast_top, shroud_l, sag=0.04 * mast_h),
        _build_catenary_rope(mast_top, shroud_r, sag=0.04 * mast_h),
    ]
    rv, rf = _concat_parts(ropes)
    _append_mesh_node(doc, bin_bytes, "ship_rigging_ropes", rv, rf, include_uv=True)

    sv, sf, sc = _build_curved_sail(
        center_top=np.array([0.0, yard_y, mast_z + 0.03 * width], dtype=np.float64),
        span_x=1.85 * yard_half,
        drop_y=0.58 * mast_h,
        furl_ratio=furl_ratio,
        billow=billow,
    )
    _append_mesh_node(doc, bin_bytes, "ship_sail", sv, sf, colors=sc, include_uv=True)

    return {
        "mast_height": round(mast_h, 6),
        "mast_tris": int(len(mf)),
        "rope_tris": int(len(rf)),
        "sail_tris": int(len(sf)),
        "furl_ratio": float(furl_ratio),
    }


def _farthest_subsample(points, k):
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


def _box_hull_from_points(pts, max_tris):
    uniq = np.unique(np.round(pts, decimals=5), axis=0)
    if len(uniq) < 4:
        return None
    if max_tris < 12:
        return None
    target_v = min(len(uniq), max(4, (max_tris + 4) // 2))
    sub = _farthest_subsample(uniq, target_v)
    try:
        hull = ConvexHull(sub)
        simplices = hull.simplices
    except Exception:
        lo = uniq.min(axis=0)
        hi = uniq.max(axis=0)
        corners = np.array(
            [[lo[0], lo[1], lo[2]], [hi[0], lo[1], lo[2]], [hi[0], hi[1], lo[2]], [lo[0], hi[1], lo[2]],
             [lo[0], lo[1], hi[2]], [hi[0], lo[1], hi[2]], [hi[0], hi[1], hi[2]], [lo[0], hi[1], hi[2]]],
            dtype=np.float64,
        )
        hull = ConvexHull(corners)
        sub = corners
        simplices = hull.simplices
    while len(simplices) > max_tris and len(sub) > 4:
        sub = _farthest_subsample(sub, max(4, int(len(sub) * 0.75)))
        hull = ConvexHull(sub)
        simplices = hull.simplices
    used = np.unique(simplices.ravel())
    remap = np.full(len(sub), -1, dtype=np.int64)
    remap[used] = np.arange(len(used), dtype=np.int64)
    return sub[used].astype(np.float32), remap[simplices].astype(np.uint16)


def _axis_box_mesh(lo, hi):
    x0, y0, z0 = float(lo[0]), float(lo[1]), float(lo[2])
    x1, y1, z1 = float(hi[0]), float(hi[1]), float(hi[2])
    v = np.array(
        [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
         [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],
        dtype=np.float32,
    )
    f = np.array(
        [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
         [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
         [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]],
        dtype=np.uint16,
    )
    return v, f


def add_walkable_col(doc, bin_bytes):
    """Build <= 6 convex _COL pieces (<= 256 tris total) preserving open midship deck."""
    hv = _collect_hull_vertices(doc, bin_bytes)
    lo = hv.min(axis=0)
    hi = hv.max(axis=0)
    width = float(hi[0] - lo[0])
    length = float(hi[2] - lo[2])
    deck_y = _deck_surface_y(hv, -0.20 * length, 0.20 * length)
    bulwark_t = max(0.08 * width, 0.05)

    pieces = []
    # 1. Below-deck hull (capped at deck_y so open deck remains recessed and walkable)
    below_pts = hv[hv[:, 1] <= deck_y + 1e-3]
    below = _box_hull_from_points(below_pts, max_tris=44) if len(below_pts) >= 4 else None
    if below is None:
        below = _axis_box_mesh([lo[0], lo[1], lo[2]], [hi[0], deck_y, hi[2]])
    pieces.append(("hull_below_deck_COL", below[0], below[1]))

    # 2. Port bulwark (+X rail)
    pieces.append((
        "bulwark_port_COL",
        *_axis_box_mesh([hi[0] - bulwark_t, deck_y, lo[2]], [hi[0], hi[1], hi[2]]),
    ))
    # 3. Starboard bulwark (-X rail)
    pieces.append((
        "bulwark_stbd_COL",
        *_axis_box_mesh([lo[0], deck_y, lo[2]], [lo[0] + bulwark_t, hi[1], hi[2]]),
    ))
    # 4. Stern cabin / transom block
    pieces.append((
        "stern_cabin_COL",
        *_axis_box_mesh([lo[0], deck_y, lo[2]], [hi[0], hi[1], lo[2] + 0.20 * length]),
    ))

    # 5. Mast column COL (strictly excludes ropes & sails)
    mast_node = next((n for n in doc.get("nodes") or [] if n.get("name") == "ship_mast"), None)
    if mast_node is not None and "mesh" in mast_node:
        m_mesh = doc["meshes"][int(mast_node["mesh"])]
        m_pos = read_accessor(doc, bin_bytes, int(m_mesh["primitives"][0]["attributes"]["POSITION"]))
        mlo = m_pos.min(axis=0)
        mhi = m_pos.max(axis=0)
        mast_r = max(0.06 * width, 0.04)
        pieces.append((
            "mast_0_COL",
            *_axis_box_mesh([-mast_r, float(mlo[1]), 0.05 * length - mast_r], [mast_r, float(mhi[1]), 0.05 * length + mast_r]),
        ))

    total_tris = 0
    for name, pv, pf in pieces:
        _append_mesh_node(doc, bin_bytes, name, pv, pf, extras={"collision_hull": True})
        total_tris += len(pf)

    return {"col_hull_count": int(len(pieces)), "col_total_tris": int(total_tris)}


def validate_ship_glb(glb_path):
    """Enforce waterline span, 6 required sockets, clearance_box, and _COL caps."""
    doc, bin_bytes = read_glb(glb_path)
    hv = _collect_hull_vertices(doc, bin_bytes)
    min_y = float(hv[:, 1].min())
    max_y = float(hv[:, 1].max())
    if not (min_y < 0.0 and max_y > 0.0):
        raise SystemExit(
            f"ANDON: ship waterline must span y=0 (min_y={min_y:.4f}, max_y={max_y:.4f})"
        )

    nodes_by_name = {str(n.get("name", "")): n for n in (doc.get("nodes") or [])}
    missing = [s for s in REQUIRED_SHIP_SOCKETS if s not in nodes_by_name]
    if missing:
        raise SystemExit(f"ANDON: missing required ship sockets: {missing}")

    for sname in REQUIRED_SHIP_SOCKETS:
        extras = nodes_by_name[sname].get("extras") or {}
        if extras.get("charter_socket") is not True:
            raise SystemExit(f"ANDON: socket {sname!r} missing extras.charter_socket == true")

    cargo_extras = nodes_by_name["socket_cargo_0"].get("extras") or {}
    cbox = cargo_extras.get("clearance_box")
    if not (isinstance(cbox, list) and len(cbox) == 3 and all(float(v) > 0.0 for v in cbox)):
        raise SystemExit("ANDON: socket_cargo_0 missing positive 3-float clearance_box")

    col_nodes = [n for n in (doc.get("nodes") or []) if _is_col_node(n)]
    if len(col_nodes) > MAX_SHIP_COL_HULLS:
        raise SystemExit(
            f"ANDON: ship _COL count {len(col_nodes)} exceeds MAX_SHIP_COL_HULLS={MAX_SHIP_COL_HULLS}"
        )
    col_tris = 0
    meshes = doc.get("meshes") or []
    for n in col_nodes:
        if "mesh" not in n:
            continue
        for prim in meshes[int(n["mesh"])].get("primitives") or []:
            idx_acc = prim.get("indices")
            if idx_acc is not None:
                col_tris += int(doc["accessors"][int(idx_acc)]["count"]) // 3
            else:
                col_tris += int(doc["accessors"][int(prim["attributes"]["POSITION"])]["count"]) // 3
    if col_tris > MAX_SHIP_COL_TRIS:
        raise SystemExit(
            f"ANDON: ship _COL tris {col_tris} exceeds MAX_SHIP_COL_TRIS={MAX_SHIP_COL_TRIS}"
        )

    return {
        "glb": str(glb_path),
        "min_y": round(min_y, 6),
        "max_y": round(max_y, 6),
        "socket_count": len(REQUIRED_SHIP_SOCKETS),
        "col_hull_count": len(col_nodes),
        "col_total_tris": col_tris,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Assemble hull waterline, sockets, rigging, and walkable _COL for ships."
    )
    parser.add_argument("--glb", required=True, help="Input hull GLB path.")
    parser.add_argument("--out", default=None, help="Output assembled ship GLB path.")
    parser.add_argument("--align-waterline", action="store_true", help="Center X/Z and align waterline at y=0.")
    parser.add_argument("--waterline-frac", type=float, default=0.32, help="Waterline height fraction (default: 0.32).")
    parser.add_argument("--add-sockets", action="store_true", help="Add 6 required ship socket nodes.")
    parser.add_argument("--add-rigging", action="store_true", help="Add procedural mast, catenary ropes, and sail.")
    parser.add_argument("--mast-height-frac", type=float, default=0.85, help="Mast height fraction of hull length.")
    parser.add_argument("--furl-ratio", type=float, default=0.35, help="Sail furl ratio in [0.0, 1.0].")
    parser.add_argument("--billow", type=float, default=0.12, help="Sail billow amplitude.")
    parser.add_argument("--add-col", action="store_true", help="Add walkable-deck sliced compound _COL nodes.")
    parser.add_argument("--validate", action="store_true", help="Run ship GLB checks on output.")
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt path.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes = read_glb(args.glb)
    receipt = {"input_glb": str(args.glb)}

    if args.align_waterline:
        receipt["waterline"] = align_waterline(doc, bin_bytes, waterline_frac=args.waterline_frac)
    if args.add_sockets:
        receipt["sockets"] = add_sockets(doc, bin_bytes)
    if args.add_rigging:
        receipt["rigging"] = add_rigging(
            doc,
            bin_bytes,
            mast_height_frac=args.mast_height_frac,
            furl_ratio=args.furl_ratio,
            billow=args.billow,
        )
    if args.add_col:
        receipt["col"] = add_walkable_col(doc, bin_bytes)

    target_path = args.out or args.glb
    if args.out:
        write_glb(args.out, doc, bin_bytes)
        receipt["output_glb"] = str(args.out)

    if args.validate:
        receipt["checks"] = validate_ship_glb(target_path)

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")

    print(f"SHIP RIG OK: target={target_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
