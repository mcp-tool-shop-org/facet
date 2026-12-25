"""Pure-Python ship/vehicle assembly, rigging, sockets, and walkable _COL tool.

Uses struct + json + numpy + Pillow + scipy.spatial.ConvexHull + stdlib only.
Zero bpy, zero GPU, zero trimesh.split() calls. Writes glTF 2.0 GLB files
with JSON chunks padded by 0x20 and BIN chunks padded by 0x00.

Usage:
  python tools/ship_rig.py --glb hull.glb --out ship.glb
      [--align-waterline] [--waterline-frac 0.32]
      [--add-sockets] [--add-rigging] [--rigging-mode {procedural,none}]
      [--mast-height-frac 0.82] [--furl-ratio 0.15] [--billow 0.10]
      [--add-col] [--validate] [--json-out receipt.json]
"""

import argparse
import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image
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
RIGGING_MODES = ("procedural", "none")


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
    asset = doc.setdefault("asset", {"version": "2.0"})
    extras = asset.setdefault("extras", {})
    stages = list(extras.get("facet_stages") or [])
    if "ship_rig" not in stages:
        stages.append("ship_rig")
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


def _append_bytes(doc, bin_bytes, raw_bytes, target=None):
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


def _append_accessor(doc, bin_bytes, arr, acc_type, comp_type, target=None, include_minmax=False):
    raw = np.ascontiguousarray(arr).tobytes()
    bv_idx = _append_bytes(doc, bin_bytes, raw, target=target)
    acc = {
        "bufferView": bv_idx,
        "byteOffset": 0,
        "componentType": int(comp_type),
        "count": int(len(arr)),
        "type": acc_type,
    }
    if include_minmax and len(arr) > 0:
        if acc_type == "SCALAR":
            flat = arr.reshape(-1)
            acc["min"] = [float(flat.min())]
            acc["max"] = [float(flat.max())]
        else:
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


def _find_thwart_clear_mast_step(hull_verts):
    """Choose a forward-of-midships centerline Z station avoiding raised thwart benches."""
    lo = hull_verts.min(axis=0)
    hi = hull_verts.max(axis=0)
    width = float(hi[0] - lo[0])
    length = float(hi[2] - lo[2])
    z_center = 0.5 * float(lo[2] + hi[2])

    # Scan [z_center + 0.04*L, z_center + 0.24*L] (forward of midships) for lowest interior deck/floor Y.
    best_z = z_center + 0.12 * length
    best_y = _deck_surface_y(hull_verts, best_z - 0.04 * length, best_z + 0.04 * length)
    lowest_score = best_y
    x_band = max(0.08 * width, 0.05)
    half_dz = max(0.025 * length, 0.04)

    for frac in np.linspace(0.04, 0.24, 17):
        zc = z_center + float(frac) * length
        mask = (
            (np.abs(hull_verts[:, 0] - 0.5 * float(lo[0] + hi[0])) <= x_band)
            & (hull_verts[:, 2] >= zc - half_dz)
            & (hull_verts[:, 2] <= zc + half_dz)
        )
        pts = hull_verts[mask]
        if len(pts) < 6:
            continue
        # On a boat with raised benches, a bench station has high p75(Y); clear floor well has low p75(Y).
        y_top_inner = float(np.percentile(pts[:, 1], 75.0))
        y_floor = float(np.percentile(pts[:, 1], 35.0))
        if y_top_inner < lowest_score:
            lowest_score = y_top_inner
            best_z = zc
            best_y = y_floor
    return float(best_y), float(best_z)


def _find_bow_anchor(hull_verts):
    """Anchor forestay to the actual forward stempost/bowsprit hull vertex, inset 6 mm into wood."""
    cx = 0.5 * float(hull_verts[:, 0].min() + hull_verts[:, 0].max())
    score = hull_verts[:, 2] - 2.0 * np.abs(hull_verts[:, 0] - cx) + 0.25 * hull_verts[:, 1]
    idx = int(np.argmax(score))
    pt = hull_verts[idx].copy()
    pt[1] -= 0.006
    pt[2] -= 0.010
    return pt


def _find_gunwale_anchor(hull_verts, z_target, side_sign, length):
    """Anchor shroud/sheet to an actual outer gunwale rail vertex (+1 port, -1 starboard)."""
    band = max(0.06 * length, 0.08)
    mask = np.abs(hull_verts[:, 2] - z_target) <= band
    slice_pts = hull_verts[mask]
    if len(slice_pts) < 8:
        slice_pts = hull_verts
    y_cut = float(np.percentile(slice_pts[:, 1], 75.0))
    top_pts = slice_pts[slice_pts[:, 1] >= y_cut]
    if len(top_pts) == 0:
        top_pts = slice_pts
    idx = int(np.argmax(top_pts[:, 0]) if side_sign > 0 else np.argmin(top_pts[:, 0]))
    pt = top_pts[idx].copy()
    # Inset 8 mm inward and 5 mm downward so rope embeds cleanly in the cap-rail timber.
    pt[0] -= float(side_sign) * 0.008
    pt[1] -= 0.005
    return pt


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

    mast_y, mast_z = _find_thwart_clear_mast_step(hv)
    deck_mid_y = _deck_surface_y(hv, -0.15 * length, 0.15 * length)
    deck_stern_y = _deck_surface_y(hv, lo[2] + 0.08 * length, lo[2] + 0.30 * length)
    rider_y = _deck_surface_y(hv, lo[2] + 0.12 * length, lo[2] + 0.28 * length)
    bow_pt = _find_bow_anchor(hv)

    specs = {
        "socket_buoyancy_pivot": ([0.0, 0.0, 0.0], {"charter_socket": True}),
        "socket_mast_step_0": ([0.0, mast_y, mast_z], {"charter_socket": True}),
        "socket_helm": ([0.0, deck_stern_y, lo[2] + 0.16 * length], {"charter_socket": True}),
        "socket_lantern_bow": (
            [float(bow_pt[0]), float(bow_pt[1]) + 0.08, float(bow_pt[2])],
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


def _encode_png(arr_u8):
    buf = io.BytesIO()
    Image.fromarray(arr_u8, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _sobel_normal(height_f32, strength=2.0):
    hp = np.pad(height_f32.astype(np.float32), 1, mode="wrap")
    gx = (
        (hp[:-2, 2:] + 2.0 * hp[1:-1, 2:] + hp[2:, 2:])
        - (hp[:-2, :-2] + 2.0 * hp[1:-1, :-2] + hp[2:, :-2])
    ) / 8.0
    gy = (
        (hp[2:, :-2] + 2.0 * hp[2:, 1:-1] + hp[2:, 2:])
        - (hp[:-2, :-2] + 2.0 * hp[:-2, 1:-1] + hp[:-2, 2:])
    ) / 8.0
    nx = -gx * float(strength)
    ny = -gy * float(strength)
    nz = np.ones_like(height_f32, dtype=np.float32)
    nl = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    rgb = np.stack([nx / nl, ny / nl, nz / nl], axis=-1)
    return np.clip((rgb * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)


def _embed_procedural_pbr_material(doc, bin_bytes, name, albedo_u8, orm_u8, normal_u8, double_sided=False):
    images = doc.setdefault("images", [])
    textures = doc.setdefault("textures", [])
    mats = doc.setdefault("materials", [])

    def add_tex(png_bytes, tag):
        bv = _append_bytes(doc, bin_bytes, png_bytes)
        im_idx = len(images)
        images.append({"bufferView": bv, "mimeType": "image/png", "name": f"{name}_{tag}"})
        tx_idx = len(textures)
        textures.append({"source": im_idx})
        return tx_idx

    bc_tex = add_tex(_encode_png(albedo_u8), "albedo")
    orm_tex = add_tex(_encode_png(orm_u8), "orm")
    nrm_tex = add_tex(_encode_png(normal_u8), "normal")

    mat_idx = len(mats)
    mats.append(
        {
            "name": name,
            "alphaMode": "OPAQUE",
            "doubleSided": bool(double_sided),
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": bc_tex},
                "metallicFactor": 0.0,
                "roughnessFactor": 1.0,
                "metallicRoughnessTexture": {"index": orm_tex},
            },
            "occlusionTexture": {"index": orm_tex},
            "normalTexture": {"index": nrm_tex},
        }
    )
    return mat_idx


def _value_noise_2d(sz, cells_u, cells_v, seed):
    """Deterministic tileable 2D bilinear value noise in [-1, 1]."""
    rng = np.random.default_rng(int(seed))
    grid = rng.uniform(-1.0, 1.0, size=(int(cells_v), int(cells_u))).astype(np.float32)
    gy = np.linspace(0.0, float(cells_v), sz, endpoint=False, dtype=np.float32)
    gx = np.linspace(0.0, float(cells_u), sz, endpoint=False, dtype=np.float32)
    y0 = np.floor(gy).astype(np.int64) % int(cells_v)
    x0 = np.floor(gx).astype(np.int64) % int(cells_u)
    y1 = (y0 + 1) % int(cells_v)
    x1 = (x0 + 1) % int(cells_u)
    fy = (gy - np.floor(gy))[:, np.newaxis]
    fx = (gx - np.floor(gx))[np.newaxis, :]
    fy = fy * fy * (3.0 - 2.0 * fy)
    fx = fx * fx * (3.0 - 2.0 * fx)
    c00 = grid[y0[:, np.newaxis], x0[np.newaxis, :]]
    c10 = grid[y0[:, np.newaxis], x1[np.newaxis, :]]
    c01 = grid[y1[:, np.newaxis], x0[np.newaxis, :]]
    c11 = grid[y1[:, np.newaxis], x1[np.newaxis, :]]
    top = c00 * (1.0 - fx) + c10 * fx
    bot = c01 * (1.0 - fx) + c11 * fx
    return top * (1.0 - fy) + bot * fy


def _sample_hull_oak_rgb(doc, bin_bytes):
    """Match mast/spar dark-oak base tone to the hull's actual baseColorTexture percentiles."""
    default_lo = np.array([52.0, 41.0, 31.0], dtype=np.float32)
    default_hi = np.array([96.0, 77.0, 58.0], dtype=np.float32)
    try:
        mats = doc.get("materials") or []
        textures = doc.get("textures") or []
        images = doc.get("images") or []
        bvs = doc.get("bufferViews") or []
        if not mats:
            return default_lo, default_hi
        bc = (mats[0].get("pbrMetallicRoughness") or {}).get("baseColorTexture")
        if bc is None:
            return default_lo, default_hi
        s_idx = int(textures[int(bc["index"])]["source"])
        bv = bvs[int(images[s_idx]["bufferView"])]
        off = int(bv.get("byteOffset", 0))
        blob = bytes(bin_bytes[off : off + int(bv["byteLength"])])
        with Image.open(io.BytesIO(blob)) as im:
            small = np.asarray(im.convert("RGB").resize((128, 128)), dtype=np.float32)
        luma = 0.2126 * small[:, :, 0] + 0.7152 * small[:, :, 1] + 0.0722 * small[:, :, 2]
        valid = small[(luma > 18.0) & (luma < 210.0)]
        if len(valid) < 64:
            return default_lo, default_hi
        lo_rgb = np.percentile(valid, 28.0, axis=0).astype(np.float32)
        hi_rgb = np.percentile(valid, 80.0, axis=0).astype(np.float32)
        return np.clip(lo_rgb, 28.0, 140.0), np.clip(np.maximum(hi_rgb, lo_rgb + 24.0), 52.0, 185.0)
    except Exception:
        return default_lo, default_hi


def _build_ship_rig_materials(doc, bin_bytes, tex_size=512):
    """Synthesize stochastic hull-matched oak, 3-strand tarred hemp, and stitched flax sailcloth PBR."""
    sz = int(tex_size)
    u = np.linspace(0.0, 1.0, sz, endpoint=False, dtype=np.float32)[np.newaxis, :]
    v = np.linspace(0.0, 1.0, sz, endpoint=False, dtype=np.float32)[:, np.newaxis]

    # 1. Non-periodic stochastic weathered oak spar timber (matched to hull oak RGB, zero dowel fluting)
    oak_lo, oak_hi = _sample_hull_oak_rgb(doc, bin_bytes)
    n_coarse = _value_noise_2d(sz, 10, 4, seed=4101)
    n_med = _value_noise_2d(sz, 28, 8, seed=4102)
    n_fine = _value_noise_2d(sz, 84, 18, seed=4103)
    n_pores = _value_noise_2d(sz, 160, 44, seed=4104)
    warp_u = u + 0.06 * n_coarse + 0.02 * n_med
    cathedral = np.sin(2.0 * math.pi * (3.5 * warp_u + 0.45 * n_coarse))
    wood_t = np.clip(
        0.50 + 0.20 * cathedral + 0.22 * n_med + 0.16 * n_fine + 0.10 * n_pores,
        0.0,
        1.0,
    )
    # Dark wrought-iron ferrule bands near base, hounds, and spar tips
    iron_band = (
        ((v > 0.02) & (v < 0.045))
        | ((v > 0.76) & (v < 0.79))
        | ((v > 0.965) & (v < 0.99))
    ).astype(np.float32)
    oak_rgb_f = oak_lo[np.newaxis, np.newaxis, :] + wood_t[..., np.newaxis] * (
        oak_hi - oak_lo
    )[np.newaxis, np.newaxis, :]
    iron_rgb_f = np.array([38.0, 36.0, 35.0], dtype=np.float32)[np.newaxis, np.newaxis, :]
    wood_rgb = np.clip(
        oak_rgb_f * (1.0 - iron_band[..., np.newaxis]) + iron_rgb_f * iron_band[..., np.newaxis],
        0.0,
        255.0,
    ).astype(np.uint8)
    wood_ao = np.clip(188.0 + 54.0 * wood_t - 30.0 * iron_band, 145.0, 250.0).astype(np.uint8)
    wood_rough = np.clip(
        (186.0 + 38.0 * (1.0 - wood_t)) * (1.0 - iron_band) + 128.0 * iron_band,
        115.0,
        236.0,
    ).astype(np.uint8)
    wood_orm = np.stack([wood_ao, wood_rough, np.zeros_like(wood_ao)], axis=-1)
    wood_h = np.clip(0.55 * wood_t + 0.25 * n_pores + 0.35 * iron_band, 0.0, 1.0)
    wood_nrm = _sobel_normal(wood_h, strength=2.8)
    mat_wood = _embed_procedural_pbr_material(
        doc, bin_bytes, "ship_mast_wood", wood_rgb, wood_orm, wood_nrm, double_sided=False
    )

    # 2. Deep-grooved 3-strand laid tarred-hemp rope + fibrous micro-normal
    phase = (3.0 * u + 22.0 * v) % 1.0
    strand_arc = np.sqrt(np.maximum(0.0, 1.0 - np.square((phase - 0.5) * 2.0)))
    yarn = 0.5 + 0.5 * np.sin(2.0 * math.pi * (18.0 * u - 14.0 * v))
    fuzz = _value_noise_2d(sz, 96, 96, seed=4201)
    hemp_t = np.clip(0.62 * strand_arc + 0.22 * yarn + 0.16 * (0.5 + 0.5 * fuzz), 0.0, 1.0)
    hemp_rgb = np.stack(
        [
            74.0 + 54.0 * hemp_t,
            62.0 + 45.0 * hemp_t,
            45.0 + 33.0 * hemp_t,
        ],
        axis=-1,
    ).astype(np.uint8)
    hemp_ao = np.clip(132.0 + 112.0 * strand_arc, 125.0, 248.0).astype(np.uint8)
    hemp_rough = np.clip(214.0 + 26.0 * (1.0 - hemp_t), 192.0, 246.0).astype(np.uint8)
    hemp_orm = np.stack([hemp_ao, hemp_rough, np.zeros_like(hemp_ao)], axis=-1)
    hemp_nrm = _sobel_normal(hemp_t, strength=4.2)
    mat_rope = _embed_procedural_pbr_material(
        doc, bin_bytes, "ship_hemp_rope", hemp_rgb, hemp_orm, hemp_nrm, double_sided=False
    )

    # 3. Stitched weathered slub-flax lugsail (broadcloth seams, double stitching, bolt-rope hem, leather corners, wind folds)
    weave_u = np.sin(2.0 * math.pi * 148.0 * u)
    weave_v = np.sin(2.0 * math.pi * 148.0 * v)
    weave = 0.5 * weave_u + 0.5 * weave_v
    slub = 0.55 * _value_noise_2d(sz, 14, 14, seed=4301) + 0.45 * _value_noise_2d(sz, 42, 36, seed=4302)
    # Soft diagonal wind-tension billows from clew/peak toward tack
    folds = (
        0.55 * np.sin(2.0 * math.pi * (2.2 * u + 1.4 * v + 0.08 * slub)) * np.sin(math.pi * v)
        + 0.45 * np.sin(2.0 * math.pi * (3.7 * u - 1.9 * v + 0.06 * slub)) * np.sin(math.pi * u)
    )
    panel_phase = (u * 7.0) % 1.0
    panel_dist = np.minimum(panel_phase, 1.0 - panel_phase)
    seam_overlap = np.clip((0.045 - panel_dist) / 0.045, 0.0, 1.0).astype(np.float32)
    stitch_dash = ((np.sin(2.0 * math.pi * 96.0 * v) > 0.15).astype(np.float32)) * (
        (np.abs(panel_dist - 0.022) < 0.008).astype(np.float32)
    )
    boltrope_hem = ((u < 0.024) | (u > 0.976) | (v < 0.024) | (v > 0.976)).astype(np.float32)
    # Triangular oiled-leather corner tabling patches at throat, peak, tack, and clew
    c_tl = ((u + v) < 0.14).astype(np.float32)
    c_tr = (((1.0 - u) + v) < 0.15).astype(np.float32)
    c_bl = ((u + (1.0 - v)) < 0.15).astype(np.float32)
    c_br = (((1.0 - u) + (1.0 - v)) < 0.17).astype(np.float32)
    leather_patch = np.clip(c_tl + c_tr + c_bl + c_br, 0.0, 1.0)

    salt_stain = 1.0 - 0.18 * (v ** 1.65) - 0.06 * (1.0 - np.sin(math.pi * u))
    cloth_shade = np.clip(
        salt_stain * (0.92 + 0.09 * slub + 0.04 * folds)
        * (1.0 - 0.14 * seam_overlap - 0.22 * stitch_dash)
        + 0.022 * weave,
        0.45,
        1.12,
    )
    flax_rgb = np.stack(
        [
            162.0 * cloth_shade,
            145.0 * cloth_shade,
            118.0 * cloth_shade,
        ],
        axis=-1,
    )
    leather_rgb = np.stack(
        [
            86.0 + 18.0 * slub,
            64.0 + 14.0 * slub,
            44.0 + 10.0 * slub,
        ],
        axis=-1,
    )
    hem_rgb = np.stack(
        [
            92.0 + 20.0 * weave,
            77.0 + 16.0 * weave,
            55.0 + 12.0 * weave,
        ],
        axis=-1,
    )
    sail_rgb_f = flax_rgb * (1.0 - leather_patch[..., np.newaxis]) + leather_rgb * leather_patch[..., np.newaxis]
    sail_rgb_f = sail_rgb_f * (1.0 - boltrope_hem[..., np.newaxis]) + hem_rgb * boltrope_hem[..., np.newaxis]
    sail_rgb = np.clip(sail_rgb_f, 45.0, 224.0).astype(np.uint8)

    sail_ao = np.clip(
        222.0 - 48.0 * seam_overlap - 35.0 * boltrope_hem - 24.0 * leather_patch + 16.0 * folds + 12.0 * slub,
        140.0,
        250.0,
    ).astype(np.uint8)
    sail_rough = np.clip(
        214.0 + 18.0 * seam_overlap - 28.0 * leather_patch + 14.0 * weave + 10.0 * slub,
        165.0,
        248.0,
    ).astype(np.uint8)
    sail_orm = np.stack([sail_ao, sail_rough, np.zeros_like(sail_ao)], axis=-1)
    sail_h = np.clip(
        0.52
        + 0.16 * weave
        + 0.12 * slub
        + 0.18 * folds
        - 0.34 * seam_overlap
        - 0.20 * stitch_dash
        + 0.28 * boltrope_hem
        + 0.22 * leather_patch,
        0.0,
        1.0,
    )
    sail_nrm = _sobel_normal(sail_h, strength=3.1)
    mat_sail = _embed_procedural_pbr_material(
        doc, bin_bytes, "ship_canvas_sail", sail_rgb, sail_orm, sail_nrm, double_sided=True
    )
    return mat_wood, mat_rope, mat_sail


def _build_smooth_tube(path_pts, radii, segments=20, cap_ends=True):
    """Build a watertight smooth-shaded tube along path_pts with [0, 1] UVs and NORMALs."""
    pts = np.asarray(path_pts, dtype=np.float64)
    rads = np.asarray(radii, dtype=np.float64)
    n_rings = len(pts)
    if n_rings < 2:
        return (
            np.zeros((0, 3), dtype=np.float32),
            np.zeros((0, 3), dtype=np.float32),
            np.zeros((0, 2), dtype=np.float32),
            np.zeros((0, 3), dtype=np.uint32),
        )

    tangents = np.zeros_like(pts)
    tangents[0] = pts[1] - pts[0]
    tangents[-1] = pts[-1] - pts[-2]
    if n_rings > 2:
        tangents[1:-1] = pts[2:] - pts[:-2]
    t_lens = np.maximum(np.linalg.norm(tangents, axis=1, keepdims=True), 1e-9)
    tangents /= t_lens

    d0 = tangents[0]
    ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(d0, ref))) > 0.9:
        ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    u_vec = np.cross(d0, ref)
    u_vec /= max(float(np.linalg.norm(u_vec)), 1e-9)
    v_vec = np.cross(d0, u_vec)

    arc = np.zeros(n_rings, dtype=np.float64)
    arc[1:] = np.cumsum(np.linalg.norm(pts[1:] - pts[:-1], axis=1))
    tot_len = max(float(arc[-1]), 1e-6)

    verts = []
    norms = []
    uvs = []
    faces = []

    # Seam-duplicated ring (segments + 1) so U wraps [0, 1] without seam twist; welded 3D positions match.
    stride = segments + 1
    for ri in range(n_rings):
        if ri > 0:
            d_cur = tangents[ri]
            u_proj = u_vec - np.dot(u_vec, d_cur) * d_cur
            un = float(np.linalg.norm(u_proj))
            if un > 1e-7:
                u_vec = u_proj / un
                v_vec = np.cross(d_cur, u_vec)
        v_coord = float(arc[ri] / tot_len)
        r_here = float(rads[ri])
        c_here = pts[ri]
        for si in range(stride):
            u_coord = float(si) / float(segments)
            ang = 2.0 * math.pi * (float(si % segments) / float(segments))
            radial = math.cos(ang) * u_vec + math.sin(ang) * v_vec
            verts.append(c_here + r_here * radial)
            norms.append(radial)
            uvs.append([u_coord, v_coord])

    for ri in range(n_rings - 1):
        base0 = ri * stride
        base1 = (ri + 1) * stride
        for si in range(segments):
            a = base0 + si
            b = base0 + si + 1
            c = base1 + si + 1
            d = base1 + si
            faces.append([a, b, c])
            faces.append([a, c, d])

    if cap_ends:
        # Bottom cap at ring 0 (normal -tangents[0]), top cap at ring -1 (normal +tangents[-1])
        c_bot_idx = len(verts)
        verts.append(pts[0])
        norms.append(-tangents[0])
        uvs.append([0.5, 0.0])
        for si in range(segments):
            faces.append([c_bot_idx, si + 1, si])

        c_top_idx = len(verts)
        verts.append(pts[-1])
        norms.append(tangents[-1])
        uvs.append([0.5, 1.0])
        top_base = (n_rings - 1) * stride
        for si in range(segments):
            faces.append([c_top_idx, top_base + si, top_base + si + 1])

    return (
        np.asarray(verts, dtype=np.float32),
        np.asarray(norms, dtype=np.float32),
        np.asarray(uvs, dtype=np.float32),
        np.asarray(faces, dtype=np.uint32),
    )


def _build_box_with_uv_normals(lo, hi):
    x0, y0, z0 = float(lo[0]), float(lo[1]), float(lo[2])
    x1, y1, z1 = float(hi[0]), float(hi[1]), float(hi[2])
    quads = [
        (([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]), [0.0, 0.0, 1.0]),
        (([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0]), [0.0, 0.0, -1.0]),
        (([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1]), [1.0, 0.0, 0.0]),
        (([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]), [-1.0, 0.0, 0.0]),
        (([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0]), [0.0, 1.0, 0.0]),
        (([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]), [0.0, -1.0, 0.0]),
    ]
    vs, ns, us, fs = [], [], [], []
    for corners, nrm in quads:
        b = len(vs)
        vs.extend(corners)
        ns.extend([nrm] * 4)
        us.extend([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
        fs.append([b, b + 1, b + 2])
        fs.append([b, b + 2, b + 3])
    return (
        np.asarray(vs, dtype=np.float32),
        np.asarray(ns, dtype=np.float32),
        np.asarray(us, dtype=np.float32),
        np.asarray(fs, dtype=np.uint32),
    )


def _concat_rich_parts(parts):
    vs, ns, us, fs = [], [], [], []
    off = 0
    for v, n, u, f in parts:
        if len(v) == 0 or len(f) == 0:
            continue
        vs.append(np.asarray(v, dtype=np.float32))
        ns.append(np.asarray(n, dtype=np.float32))
        us.append(np.asarray(u, dtype=np.float32))
        fs.append(np.asarray(f, dtype=np.uint32) + off)
        off += len(v)
    return np.vstack(vs), np.vstack(ns), np.vstack(us), np.vstack(fs)


def _build_catenary_rope(p_start, p_end, sag_frac=0.018, steps=14, radius=0.012, sides=10):
    """Analytic catenary rope tube anchored cleanly between 3D endpoints."""
    chord = float(np.linalg.norm(p_end - p_start))
    sag = max(0.002, float(sag_frac) * chord)
    pts = []
    a = 1.6
    cosh_half = math.cosh(0.5 / a)
    denom = max(cosh_half - 1.0, 1e-8)
    for i in range(steps + 1):
        t = float(i) / float(steps)
        s = t - 0.5
        pt = (1.0 - t) * p_start + t * p_end
        drop = sag * (cosh_half - math.cosh(s / a)) / denom
        pt = pt.copy()
        pt[1] -= drop
        pts.append(pt)
    rads = np.full(len(pts), float(radius), dtype=np.float64)
    return _build_smooth_tube(pts, rads, segments=sides, cap_ends=True)


def _build_torus_collar(center, axis_dir, major_r, minor_r, n_major=18, n_minor=8):
    """Build a closed hemp parrel / lashing collar ring."""
    d = np.asarray(axis_dir, dtype=np.float64)
    d /= max(float(np.linalg.norm(d)), 1e-9)
    ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(d, ref))) > 0.9:
        ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    u = np.cross(d, ref)
    u /= max(float(np.linalg.norm(u)), 1e-9)
    v = np.cross(d, u)
    ring_pts = []
    for i in range(n_major + 1):
        th = 2.0 * math.pi * float(i) / float(n_major)
        ring_pts.append(center + major_r * (math.cos(th) * u + math.sin(th) * v))
    rads = np.full(len(ring_pts), float(minor_r), dtype=np.float64)
    return _build_smooth_tube(ring_pts, rads, segments=n_minor, cap_ends=False)


def _build_lug_sail(yard_fore, yard_aft, drop_fore, drop_aft, furl_ratio=0.15, billow=0.10, nx=28, ny=28):
    """Build an asymmetrical canted coastal dipping-lug sail with forward-raked luff, wind belly, and _CLOTH_PIN."""
    fr = float(np.clip(furl_ratio, 0.0, 1.0))
    eff_fore = float(drop_fore) * (1.0 - 0.86 * fr)
    eff_aft = float(drop_aft) * (1.0 - 0.86 * fr)
    yard_vec = yard_aft - yard_fore
    yard_len = max(float(np.linalg.norm(yard_vec)), 1e-6)
    yard_dir = yard_vec / yard_len
    up_vec = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    leeward = np.cross(yard_dir, up_vec)
    ln = float(np.linalg.norm(leeward))
    leeward = leeward / ln if ln > 1e-6 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
    if leeward[0] < 0.0:
        leeward = -leeward

    # Asymmetric dipping-lug quadrilateral: fore luff rakes forward toward stem, aft leech flares slightly aft
    fore_rake = -0.16 * yard_len * (1.0 - 0.80 * fr) * yard_dir
    aft_flare = 0.07 * yard_len * (1.0 - 0.80 * fr) * yard_dir
    eff_billow = float(billow) * 1.65 * yard_len * (1.0 - 0.70 * fr)

    grid = np.zeros((ny + 1, nx + 1, 3), dtype=np.float64)
    uvs = np.zeros(((ny + 1) * (nx + 1), 2), dtype=np.float32)
    pins = np.zeros((ny + 1) * (nx + 1), dtype=np.float32)

    for iy in range(ny + 1):
        v = float(iy) / float(ny)  # 0 along yardarm bolt-rope, 1 at bottom foot
        pin_w = float(max(0.0, 1.0 - v) ** 1.35)
        twist_rad = math.radians(10.5) * (v ** 1.15)
        b_dir = math.cos(twist_rad) * leeward - math.sin(twist_rad) * yard_dir
        for ix in range(nx + 1):
            u = float(ix) / float(nx)  # 0 at fore luff, 1 at aft leech
            top_pt = (1.0 - u) * yard_fore + u * yard_aft
            local_drop = (1.0 - u) * eff_fore + u * eff_aft
            # Trapezoidal fore-rake + aft-flare + arched foot roach & curved aft leech
            chord_shift = ((1.0 - u) * fore_rake + u * aft_flare) * (v ** 0.92)
            leech_roach = 0.045 * yard_len * (1.0 - 0.80 * fr) * math.sin(math.pi * v) * (u ** 2.2) * yard_dir
            foot_arch = -0.065 * local_drop * math.sin(math.pi * u)
            # Aerodynamic cambered draft (maximum fullness ~38% aft of luff, smooth catenary belly vertically)
            u_camber = math.sin(math.pi * (u ** 0.78))
            v_camber = math.sin(math.pi * (0.08 + 0.86 * (v ** 0.88)))
            belly = eff_billow * u_camber * v_camber
            pt = top_pt + chord_shift + leech_roach
            pt[1] -= v * local_drop + foot_arch * v
            pt += belly * b_dir
            grid[iy, ix] = pt
            k = iy * (nx + 1) + ix
            uvs[k] = [u, 1.0 - v]
            pins[k] = pin_w

    # Compute smooth vertex normals from grid tangents
    du_grid = np.zeros_like(grid)
    dv_grid = np.zeros_like(grid)
    du_grid[:, 1:-1] = grid[:, 2:] - grid[:, :-2]
    du_grid[:, 0] = grid[:, 1] - grid[:, 0]
    du_grid[:, -1] = grid[:, -1] - grid[:, -2]
    dv_grid[1:-1, :] = grid[2:, :] - grid[:-2, :]
    dv_grid[0, :] = grid[1, :] - grid[0, :]
    dv_grid[-1, :] = grid[-1, :] - grid[-2, :]
    nrm_grid = np.cross(dv_grid, du_grid)
    n_len = np.maximum(np.linalg.norm(nrm_grid, axis=2, keepdims=True), 1e-9)
    nrm_grid /= n_len

    faces = []
    for iy in range(ny):
        for ix in range(nx):
            a = iy * (nx + 1) + ix
            b = a + 1
            c = a + (nx + 1) + 1
            d = a + (nx + 1)
            faces.append([a, d, c])
            faces.append([a, c, b])

    tack_pt = grid[ny, 0].copy()
    clew_pt = grid[ny, nx].copy()
    return (
        grid.reshape((-1, 3)).astype(np.float32),
        nrm_grid.reshape((-1, 3)).astype(np.float32),
        uvs,
        np.asarray(faces, dtype=np.uint32),
        pins,
        tack_pt,
        clew_pt,
    )


def _append_mesh_node(
    doc,
    bin_bytes,
    name,
    verts,
    faces,
    normals=None,
    uvs=None,
    cloth_pin=None,
    material_idx=None,
    extras=None,
):
    pos_acc = _append_accessor(
        doc, bin_bytes, np.asarray(verts, dtype=np.float32), "VEC3", COMP_FLOAT, target=34962, include_minmax=True
    )
    use_u32 = int(len(verts)) > 65535
    idx_dtype = np.uint32 if use_u32 else np.uint16
    idx_comp = COMP_UINT if use_u32 else COMP_USHORT
    idx_acc = _append_accessor(
        doc, bin_bytes, np.asarray(faces, dtype=idx_dtype).reshape(-1), "SCALAR", idx_comp, target=34963
    )
    attrs = {"POSITION": pos_acc}
    if normals is not None:
        attrs["NORMAL"] = _append_accessor(
            doc, bin_bytes, np.asarray(normals, dtype=np.float32), "VEC3", COMP_FLOAT, target=34962
        )
    if uvs is not None:
        attrs["TEXCOORD_0"] = _append_accessor(
            doc, bin_bytes, np.asarray(uvs, dtype=np.float32), "VEC2", COMP_FLOAT, target=34962, include_minmax=True
        )
    if cloth_pin is not None:
        attrs["_CLOTH_PIN"] = _append_accessor(
            doc,
            bin_bytes,
            np.asarray(cloth_pin, dtype=np.float32).reshape(-1),
            "SCALAR",
            COMP_FLOAT,
            target=34962,
            include_minmax=True,
        )
    prim = {"attributes": attrs, "indices": idx_acc, "mode": 4}
    if material_idx is not None:
        prim["material"] = int(material_idx)
    meshes = doc.setdefault("meshes", [])
    mesh_idx = len(meshes)
    meshes.append({"name": name, "primitives": [prim]})
    _append_named_node(doc, name, mesh_idx=mesh_idx, extras=extras)
    return mesh_idx


def trim_stern_wheel_overhang(doc, bin_bytes):
    """Remove any anachronistic spoked wheel disk overhanging behind the upper sternpost while preserving hull & lower rudder."""
    hv = _collect_hull_vertices(doc, bin_bytes)
    lo = hv.min(axis=0)
    hi = hv.max(axis=0)
    length = float(hi[2] - lo[2])
    height = float(hi[1] - lo[1])
    z_cut = float(lo[2]) + 0.036 * length
    y_rudder_top = float(lo[1]) + 0.38 * height

    trimmed_tris = 0
    meshes = doc.get("meshes") or []
    seen_meshes = set()
    for node in doc.get("nodes") or []:
        if "mesh" not in node or _is_col_node(node) or _is_rig_node(node):
            continue
        mi = int(node["mesh"])
        if mi in seen_meshes:
            continue
        seen_meshes.add(mi)
        for prim in meshes[mi].get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "indices" not in prim:
                continue
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            faces = read_accessor(doc, bin_bytes, int(prim["indices"])).reshape((-1, 3)).astype(np.int64)
            in_wheel = (
                ((pos[:, 2] < z_cut) & (pos[:, 1] > y_rudder_top))
                | (
                    (pos[:, 2] < float(lo[2]) + 0.052 * length)
                    & (pos[:, 1] > float(lo[1]) + 0.76 * height)
                    & (np.abs(pos[:, 0]) < 0.14 * length)
                )
            )
            drop_tri = in_wheel[faces[:, 0]] | in_wheel[faces[:, 1]] | in_wheel[faces[:, 2]]
            if not np.any(drop_tri):
                continue
            cut_verts = np.unique(faces[drop_tri].ravel())
            surv_faces = faces[~drop_tri]
            if len(surv_faces) < 12:
                continue
            surv_vset = np.zeros(len(pos), dtype=bool)
            surv_vset[np.unique(surv_faces.ravel())] = True
            rim_verts = cut_verts[surv_vset[cut_verts]]
            if len(rim_verts) >= 3:
                hub_c = pos[rim_verts].mean(axis=0)
                pos_mod = pos.copy()
                pos_mod[in_wheel & (~surv_vset)] = hub_c
                p_acc = int(attrs["POSITION"])
                p_f32 = pos_mod.astype(np.float32)
                bv_p = _append_bytes(doc, bin_bytes, np.ascontiguousarray(p_f32).tobytes(), target=34962)
                doc["accessors"][p_acc]["bufferView"] = bv_p
                doc["accessors"][p_acc]["byteOffset"] = 0
                doc["accessors"][p_acc]["min"] = [float(v) for v in p_f32.min(axis=0)]
                doc["accessors"][p_acc]["max"] = [float(v) for v in p_f32.max(axis=0)]

            use_u32 = len(pos) > 65535
            idx_arr = surv_faces.reshape(-1).astype(np.uint32 if use_u32 else np.uint16)
            idx_acc = int(prim["indices"])
            bv_i = _append_bytes(doc, bin_bytes, np.ascontiguousarray(idx_arr).tobytes(), target=34963)
            doc["accessors"][idx_acc]["bufferView"] = bv_i
            doc["accessors"][idx_acc]["byteOffset"] = 0
            doc["accessors"][idx_acc]["componentType"] = COMP_UINT if use_u32 else COMP_USHORT
            doc["accessors"][idx_acc]["count"] = int(len(idx_arr))
            trimmed_tris += int(np.sum(drop_tri))
    return {"trimmed_wheel_tris": int(trimmed_tris)}


def add_rigging(
    doc,
    bin_bytes,
    mast_height_frac=0.82,
    furl_ratio=0.15,
    billow=0.10,
    rigging_mode="procedural",
):
    """Append textured coastal lugger ship_mast, ship_rigging_ropes, and ship_sail."""
    if rigging_mode not in RIGGING_MODES:
        raise SystemExit(f"ANDON: unsupported --rigging-mode {rigging_mode!r}")
    if rigging_mode == "none":
        return {"rigging_mode": "none", "mast_tris": 0, "rope_tris": 0, "sail_tris": 0}

    hv = _collect_hull_vertices(doc, bin_bytes)
    lo = hv.min(axis=0)
    hi = hv.max(axis=0)
    length = float(hi[2] - lo[2])

    mat_wood, mat_rope, mat_sail = _build_ship_rig_materials(doc, bin_bytes, tex_size=512)

    deck_y, mast_z = _find_thwart_clear_mast_step(hv)
    for n in doc.get("nodes") or []:
        if n.get("name") == "socket_mast_step_0":
            n["translation"] = [0.0, float(deck_y), float(mast_z)]

    fr = float(np.clip(furl_ratio, 0.0, 1.0))
    mast_h = max(0.5, float(mast_height_frac) * length)
    r_base = max(0.017, 0.021 * length)

    # Smoothly tapered solid oak mast spar (with slight aft rake) + bevel-stepped oak mast partner chock
    n_mast_rings = 11
    ts = np.linspace(0.0, 1.0, n_mast_rings)
    mast_pts = [
        np.array([0.0, deck_y - 0.025 + t * (mast_h + 0.025), mast_z - 0.032 * mast_h * t], dtype=np.float64)
        for t in ts
    ]
    mast_rads = [r_base * (1.0 - 0.42 * (t ** 1.25)) for t in ts]
    mast_tube = _build_smooth_tube(mast_pts, mast_rads, segments=24, cap_ends=True)

    chock_hw = 1.70 * r_base
    chock_h = 1.35 * r_base
    chock_box = _build_box_with_uv_normals(
        [-chock_hw, deck_y - 0.02, mast_z - 1.35 * chock_hw],
        [chock_hw, deck_y + chock_h, mast_z + 1.35 * chock_hw],
    )

    # Authentic asymmetrical dipping-lug yardarm:
    # - Crosses mast at 28% fore / 72% aft with a 23-deg peak-up cant (lowering smoothly when furled)
    # - Gentle 7-deg sheeted yaw keeps the entire sail inside the centerline corridor, 100% clear of port/starboard shrouds
    hound_pt = np.array([0.0, deck_y + 0.89 * mast_h, mast_z - 0.0285 * mast_h], dtype=np.float64)
    sling_h_frac = 0.72 - 0.24 * fr
    mast_at_sling = np.array([0.0, deck_y + sling_h_frac * mast_h, mast_z - 0.032 * sling_h_frac * mast_h], dtype=np.float64)
    sling_pt = mast_at_sling + np.array([1.28 * r_base, 0.0, 0.0], dtype=np.float64)
    yard_len = 0.58 * length
    yaw = math.radians(1.5)
    tilt = math.radians(23.0 * (1.0 - 0.75 * fr) + 3.0)
    y_dir = np.array(
        [
            math.sin(yaw) * math.cos(tilt),
            math.sin(tilt),
            -math.cos(yaw) * math.cos(tilt),
        ],
        dtype=np.float64,
    )
    y_dir /= float(np.linalg.norm(y_dir))
    yard_fore = sling_pt - 0.28 * yard_len * y_dir
    yard_aft = sling_pt + 0.72 * yard_len * y_dir
    y_ts = np.linspace(0.0, 1.0, 9)
    yard_pts = [(1.0 - t) * yard_fore + t * yard_aft for t in y_ts]
    r_yard = 0.58 * r_base
    yard_rads = [r_yard * (0.62 + 0.38 * math.sin(math.pi * t)) for t in y_ts]
    yard_tube = _build_smooth_tube(yard_pts, yard_rads, segments=18, cap_ends=True)

    # Hull-mounted wooden deadeye / chainplate blocks at all 4 shroud landings + bow stem fitting + aft sheet cleat
    bow_pt = _find_bow_anchor(hv)
    shroud_p1 = _find_gunwale_anchor(hv, mast_z + 0.05 * length, +1, length)
    shroud_p2 = _find_gunwale_anchor(hv, mast_z - 0.02 * length, +1, length)
    shroud_s1 = _find_gunwale_anchor(hv, mast_z + 0.05 * length, -1, length)
    shroud_s2 = _find_gunwale_anchor(hv, mast_z - 0.02 * length, -1, length)
    aft_cleat_pt = _find_gunwale_anchor(hv, max(lo[2] + 0.14 * length, mast_z - 0.36 * length), +1, length)
    stem_tack_pt = np.array([0.0, bow_pt[1] - 0.015 * length, min(bow_pt[2], hi[2] - 0.04 * length)], dtype=np.float64)

    hw_parts = [mast_tube, chock_box, yard_tube]
    cp_w = max(0.014, 0.0055 * length)
    for anc in (shroud_p1, shroud_p2, shroud_s1, shroud_s2):
        out_s = 1.0 if anc[0] >= 0.0 else -1.0
        # Iron-strapped gunwale chainplate + rounded deadeye block seated into gunwale timber
        hw_parts.append(
            _build_box_with_uv_normals(
                [anc[0] - 0.9 * cp_w, anc[1] - 3.4 * cp_w, anc[2] - 1.4 * cp_w],
                [anc[0] + out_s * 1.3 * cp_w, anc[1] + 1.2 * cp_w, anc[2] + 1.4 * cp_w],
            )
        )
        hw_parts.append(
            _build_torus_collar(
                anc + np.array([0.0, 1.5 * cp_w, 0.0], dtype=np.float64),
                np.array([1.0, 0.0, 0.0], dtype=np.float64),
                major_r=1.35 * cp_w,
                minor_r=0.75 * cp_w,
                n_major=14,
                n_minor=8,
            )
        )
    # Bow stemhead iron tack cringle block & aft quarter horned belaying cleat
    hw_parts.append(
        _build_box_with_uv_normals(
            [stem_tack_pt[0] - 1.1 * cp_w, stem_tack_pt[1] - 1.8 * cp_w, stem_tack_pt[2] - 2.0 * cp_w],
            [stem_tack_pt[0] + 1.1 * cp_w, stem_tack_pt[1] + 1.2 * cp_w, stem_tack_pt[2] + 1.6 * cp_w],
        )
    )
    hw_parts.append(
        _build_box_with_uv_normals(
            [aft_cleat_pt[0] - 1.2 * cp_w, aft_cleat_pt[1] - 0.8 * cp_w, aft_cleat_pt[2] - 2.8 * cp_w],
            [aft_cleat_pt[0] + 1.2 * cp_w, aft_cleat_pt[1] + 1.4 * cp_w, aft_cleat_pt[2] + 2.8 * cp_w],
        )
    )
    # Wooden parrel bead collar encircling mast at yardarm crossing
    for bead_i in range(8):
        ang = 2.0 * math.pi * float(bead_i) / 8.0
        bp = mast_at_sling + 1.18 * r_base * np.array([math.cos(ang), 0.0, math.sin(ang)], dtype=np.float64)
        hw_parts.append(
            _build_box_with_uv_normals(
                [bp[0] - 0.85 * cp_w, bp[1] - 0.95 * cp_w, bp[2] - 0.85 * cp_w],
                [bp[0] + 0.85 * cp_w, bp[1] + 0.95 * cp_w, bp[2] + 0.85 * cp_w],
            )
        )

    # Authentic stern rudder-head stock + curved dark-oak tiller handle reaching forward over aft deck
    stern_top_pts = hv[hv[:, 2] <= lo[2] + 0.08 * length]
    stern_gunwale_y = float(np.percentile(stern_top_pts[:, 1], 92.0)) if len(stern_top_pts) > 8 else float(hi[1] * 0.72)
    rudder_z = float(lo[2]) + 0.022 * length
    stock_hw = 1.15 * cp_w
    hw_parts.append(
        _build_box_with_uv_normals(
            [-stock_hw, float(lo[1]) + 0.12 * (hi[1] - lo[1]), rudder_z - 2.6 * stock_hw],
            [stock_hw, stern_gunwale_y + 2.4 * cp_w, rudder_z + 1.4 * stock_hw],
        )
    )
    tiller_len = 0.14 * length
    t_ts = np.linspace(0.0, 1.0, 9)
    tiller_pts = [
        np.array(
            [
                0.0,
                stern_gunwale_y + 1.9 * cp_w + 0.016 * length * math.sin(math.pi * t) + 0.008 * length * t,
                rudder_z + t * tiller_len,
            ],
            dtype=np.float64,
        )
        for t in t_ts
    ]
    tiller_rads = [cp_w * (0.95 - 0.35 * t + 0.18 * (t ** 4)) for t in t_ts]
    hw_parts.append(_build_smooth_tube(tiller_pts, tiller_rads, segments=14, cap_ends=True))

    mv, mn, mu, mf = _concat_rich_parts(hw_parts)
    _append_mesh_node(
        doc, bin_bytes, "ship_mast", mv, mf, normals=mn, uvs=mu, material_idx=mat_wood
    )

    # Sail laced snugly right against underside of canted yardarm (zero curtain-ring gap!)
    bolt_fore = yard_fore + 0.025 * (yard_aft - yard_fore) - np.array([0.0, 0.52 * r_yard, 0.0])
    bolt_aft = yard_aft - 0.025 * (yard_aft - yard_fore) - np.array([0.0, 0.52 * r_yard, 0.0])
    sv, sn, su, sf, spins, tack_pt, clew_pt = _build_lug_sail(
        yard_fore=bolt_fore,
        yard_aft=bolt_aft,
        drop_fore=0.38 * mast_h,
        drop_aft=0.58 * mast_h,
        furl_ratio=fr,
        billow=billow,
        nx=28,
        ny=28,
    )
    _append_mesh_node(
        doc,
        bin_bytes,
        "ship_sail",
        sv,
        sf,
        normals=sn,
        uvs=su,
        cloth_pin=spins,
        material_idx=mat_sail,
    )

    # Standing & running rigging:
    # - Shrouds terminate onto the raised gunwale deadeyes strictly forward/outside the sail envelope (0 sail intersection!)
    # - Tack leads straight forward to stem_tack_pt (never diagonally across interior cockpit!)
    # - Halyard runs from yard sling through masthead hound and taut down alongside mast to partner chock
    r_rope = max(0.0045, 0.0024 * length)
    de_off = np.array([0.0, 1.8 * cp_w, 0.0], dtype=np.float64)
    halyard_base = np.array([-1.25 * r_base, deck_y + 1.1 * chock_h, mast_z - 0.4 * chock_hw], dtype=np.float64)

    rope_parts = [
        _build_catenary_rope(hound_pt, bow_pt, sag_frac=0.010, radius=1.18 * r_rope, sides=10),
        _build_catenary_rope(hound_pt, shroud_p1 + de_off, sag_frac=0.008, radius=r_rope, sides=10),
        _build_catenary_rope(hound_pt, shroud_p2 + de_off, sag_frac=0.009, radius=r_rope, sides=10),
        _build_catenary_rope(hound_pt, shroud_s1 + de_off, sag_frac=0.008, radius=r_rope, sides=10),
        _build_catenary_rope(hound_pt, shroud_s2 + de_off, sag_frac=0.009, radius=r_rope, sides=10),
        _build_catenary_rope(hound_pt, sling_pt, sag_frac=0.004, steps=6, radius=0.95 * r_rope, sides=8),
        _build_catenary_rope(hound_pt, halyard_base, sag_frac=0.003, steps=8, radius=0.88 * r_rope, sides=8),
        _build_catenary_rope(tack_pt, stem_tack_pt, sag_frac=0.014, steps=10, radius=0.88 * r_rope, sides=8),
        _build_catenary_rope(clew_pt, aft_cleat_pt + np.array([0.0, 1.0 * cp_w, 0.0]), sag_frac=0.018, steps=12, radius=0.88 * r_rope, sides=8),
        _build_torus_collar(
            mast_at_sling,
            np.array([0.0, 1.0, 0.0], dtype=np.float64),
            major_r=1.22 * r_base,
            minor_r=0.95 * r_rope,
        ),
    ]
    # Tight rope robands wrapped snug around yardarm (no loose floating curtain rings)
    for gt in np.linspace(0.05, 0.95, 9):
        yp = (1.0 - gt) * yard_fore + gt * yard_aft
        rope_parts.append(
            _build_torus_collar(yp, y_dir, major_r=0.96 * r_yard, minor_r=0.48 * r_rope, n_major=12, n_minor=6)
        )

    rv, rn, ru, rf = _concat_rich_parts(rope_parts)
    _append_mesh_node(
        doc, bin_bytes, "ship_rigging_ropes", rv, rf, normals=rn, uvs=ru, material_idx=mat_rope
    )

    return {
        "rigging_mode": "procedural",
        "mast_step_z": round(mast_z, 6),
        "mast_step_y": round(deck_y, 6),
        "mast_height": round(mast_h, 6),
        "mast_tris": int(len(mf)),
        "rope_tris": int(len(rf)),
        "sail_tris": int(len(sf)),
        "furl_ratio": float(furl_ratio),
        "cloth_pin_attribute": "_CLOTH_PIN",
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
    below_pts = hv[hv[:, 1] <= deck_y + 1e-3]
    below = _box_hull_from_points(below_pts, max_tris=44) if len(below_pts) >= 4 else None
    if below is None:
        below = _axis_box_mesh([lo[0], lo[1], lo[2]], [hi[0], deck_y, hi[2]])
    pieces.append(("hull_below_deck_COL", below[0], below[1]))

    pieces.append((
        "bulwark_port_COL",
        *_axis_box_mesh([hi[0] - bulwark_t, deck_y, lo[2]], [hi[0], hi[1], hi[2]]),
    ))
    pieces.append((
        "bulwark_stbd_COL",
        *_axis_box_mesh([lo[0], deck_y, lo[2]], [lo[0] + bulwark_t, hi[1], hi[2]]),
    ))
    pieces.append((
        "stern_cabin_COL",
        *_axis_box_mesh([lo[0], deck_y, lo[2]], [hi[0], hi[1], lo[2] + 0.20 * length]),
    ))

    mast_node = next((n for n in doc.get("nodes") or [] if n.get("name") == "ship_mast"), None)
    if mast_node is not None and "mesh" in mast_node:
        m_mesh = doc["meshes"][int(mast_node["mesh"])]
        m_pos = read_accessor(doc, bin_bytes, int(m_mesh["primitives"][0]["attributes"]["POSITION"]))
        mlo = m_pos.min(axis=0)
        mhi = m_pos.max(axis=0)
        step_node = next((n for n in doc.get("nodes") or [] if n.get("name") == "socket_mast_step_0"), None)
        mz = float(step_node["translation"][2]) if step_node and "translation" in step_node else 0.12 * length
        mast_r = max(0.025 * length, 0.04)
        pieces.append((
            "mast_0_COL",
            *_axis_box_mesh([-mast_r, float(mlo[1]), mz - mast_r], [mast_r, float(mhi[1]), mz + mast_r]),
        ))

    total_tris = 0
    for name, pv, pf in pieces:
        _append_mesh_node(doc, bin_bytes, name, pv, pf, extras={"collision_hull": True})
        total_tris += len(pf)

    return {"col_hull_count": int(len(pieces)), "col_total_tris": int(total_tris)}


def validate_ship_glb(glb_path):
    """Enforce waterline span, 6 required sockets, clearance_box, materials, and _COL caps."""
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

    meshes = doc.get("meshes") or []
    mats = doc.get("materials") or []
    for rname in RIG_NODE_NAMES:
        if rname in nodes_by_name and "mesh" in nodes_by_name[rname]:
            r_prim = meshes[int(nodes_by_name[rname]["mesh"])]["primitives"][0]
            if r_prim.get("material") is None or int(r_prim["material"]) >= len(mats):
                raise SystemExit(f"ANDON: ship rig node {rname!r} missing assigned PBR material")
            if "COLOR_0" in (r_prim.get("attributes") or {}):
                raise SystemExit(f"ANDON: ship rig node {rname!r} must not write COLOR_0")

    col_nodes = [n for n in (doc.get("nodes") or []) if _is_col_node(n)]
    if len(col_nodes) > MAX_SHIP_COL_HULLS:
        raise SystemExit(
            f"ANDON: ship _COL count {len(col_nodes)} exceeds MAX_SHIP_COL_HULLS={MAX_SHIP_COL_HULLS}"
        )
    col_tris = 0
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
    parser.add_argument("--add-rigging", action="store_true", help="Add coastal lugger mast, ropes, and sail.")
    parser.add_argument(
        "--rigging-mode",
        choices=RIGGING_MODES,
        default="procedural",
        help="Rigging synthesis mode when --add-rigging is set (default: procedural).",
    )
    parser.add_argument("--mast-height-frac", type=float, default=0.82, help="Mast height fraction of hull length.")
    parser.add_argument("--furl-ratio", type=float, default=0.15, help="Sail furl ratio in [0.0, 1.0].")
    parser.add_argument("--billow", type=float, default=0.10, help="Sail billow amplitude.")
    parser.add_argument(
        "--trim-stern-overhang",
        action="store_true",
        help="Trim anachronistic spoked wheel overhanging aft of sternpost before mounting stern rudder/tiller.",
    )
    parser.add_argument("--add-col", action="store_true", help="Add walkable-deck sliced compound _COL nodes.")
    parser.add_argument("--validate", action="store_true", help="Run ship GLB checks on output.")
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt path.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes = read_glb(args.glb)
    receipt = {"input_glb": str(args.glb)}

    if args.trim_stern_overhang:
        receipt["stern_trim"] = trim_stern_wheel_overhang(doc, bin_bytes)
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
            rigging_mode=args.rigging_mode,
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
