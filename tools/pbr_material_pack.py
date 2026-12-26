"""Pure-Python glTF 2.0 multi-material, analytic glass, and ORM packer.

Uses struct + json + numpy + Pillow (PIL.Image) + stdlib only.
Zero bpy, zero GPU, zero trimesh.split() calls. Writes glTF 2.0 GLB files
with JSON chunks padded by 0x20 and BIN chunks padded by 0x00.

Usage:
  python tools/pbr_material_pack.py --glb in.glb --out out.glb
      [--insert-glass {quad,cylinder}]
      [--glass-bounds xmin,ymin,zmin,xmax,ymax,zmax]
      [--pack-orm --ao ao.png --roughness rough.png --metallic metal.png]
      [--normal-map normal.png]
      [--require-pbr] [--material-profile opaque,glass_transmissive]
      [--json-out receipt.json]
"""

import argparse
import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image

import glb_compact as _gc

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

MATERIAL_PROFILES = ("opaque", "alpha_cutout", "glass_transmissive", "emissive")
SURFACE_CLASSES = ("unchanged", "dielectric", "metal", "mixed")
EXT_TRANSMISSION = "KHR_materials_transmission"
MIN_GLASS_INTERIOR_VERTS = 32
CHANNEL_STD_FLOOR = 0.01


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


def _read_accessor(doc, bin_bytes, accessor_idx):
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
        arr2d = arr.reshape((len(arr), -1))
        acc["min"] = [float(v) for v in arr2d.min(axis=0)]
        acc["max"] = [float(v) for v in arr2d.max(axis=0)]
    accs = doc.setdefault("accessors", [])
    acc_idx = len(accs)
    accs.append(acc)
    return acc_idx


def _material_matches_profile(mat, profile):
    if profile == "opaque":
        return mat.get("alphaMode", "OPAQUE") == "OPAQUE" and EXT_TRANSMISSION not in (mat.get("extensions") or {})
    if profile == "alpha_cutout":
        return mat.get("alphaMode") == "MASK" and bool(mat.get("doubleSided", False))
    if profile == "glass_transmissive":
        ext = (mat.get("extensions") or {}).get(EXT_TRANSMISSION) or {}
        has_ior = "KHR_materials_ior" in (mat.get("extensions") or {})
        tf = float(ext.get("transmissionFactor", 0.0))
        pbr = mat.get("pbrMetallicRoughness") or {}
        rough = float(pbr.get("roughnessFactor", 1.0))
        metal = float(pbr.get("metallicFactor", 1.0))
        bcf = pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0]
        alpha = float(bcf[3]) if len(bcf) == 4 else 1.0
        alpha_mode = mat.get("alphaMode", "OPAQUE")
        blend_ok = alpha_mode == "BLEND" and (0.12 <= alpha <= 0.38)
        refractive_opaque_ok = alpha_mode == "OPAQUE" and has_ior
        return tf >= 0.70 and rough <= 0.25 and metal <= 0.10 and (blend_ok or refractive_opaque_ok)
    if profile == "emissive":
        ef = mat.get("emissiveFactor") or [0.0, 0.0, 0.0]
        has_factor = len(ef) == 3 and max(float(v) for v in ef) > 0.0
        has_tex = "emissiveTexture" in mat
        return has_factor or has_tex
    return False


def _ensure_glass_material(doc, name="glass_transmissive"):
    exts_used = doc.setdefault("extensionsUsed", [])
    if EXT_TRANSMISSION not in exts_used:
        exts_used.append(EXT_TRANSMISSION)
    mats = doc.setdefault("materials", [])
    mat_idx = len(mats)
    mats.append(
        {
            "name": name,
            "alphaMode": "BLEND",
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.88, 0.94, 0.98, 0.24],
                "metallicFactor": 0.0,
                "roughnessFactor": 0.06,
            },
            "extensions": {EXT_TRANSMISSION: {"transmissionFactor": 0.92}},
        }
    )
    return mat_idx


def _parse_bounds_spec(spec):
    parts = [p.strip() for p in str(spec).split(",")]
    if len(parts) != 6:
        raise SystemExit(
            f"ANDON: --glass-bounds expects xmin,ymin,zmin,xmax,ymax,zmax (6 floats), got {spec!r}"
        )
    try:
        vals = [float(p) for p in parts]
    except ValueError as exc:
        raise SystemExit(f"ANDON: non-numeric --glass-bounds {spec!r}: {exc}") from exc
    lo = np.array(vals[:3], dtype=np.float64)
    hi = np.array(vals[3:], dtype=np.float64)
    if np.any(hi <= lo):
        raise SystemExit(f"ANDON: --glass-bounds max must exceed min: {vals}")
    return lo, hi


def _derive_glass_bounds(doc, bin_bytes):
    all_pts = []
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = _read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            all_pts.append(pos)
    if not all_pts:
        raise SystemExit("ANDON: cannot derive --glass-bounds without mesh POSITION data")
    verts = np.vstack(all_pts)
    lo = verts.min(axis=0)
    hi = verts.max(axis=0)
    size = hi - lo
    center_xz = 0.5 * (lo + hi)
    half_x = 0.5 * size[0] * 0.85
    half_z = 0.5 * size[2] * 0.85
    g_lo = np.array([center_xz[0] - half_x, lo[1] + 0.25 * size[1], center_xz[2] - half_z], dtype=np.float64)
    g_hi = np.array([center_xz[0] + half_x, lo[1] + 0.75 * size[1], center_xz[2] + half_z], dtype=np.float64)
    return g_lo, g_hi


def _build_quad_panes(lo, hi):
    """Build 4 double-sided side panes forming a hollow glass box with [0, 1] UVs, NORMAL, and TANGENT."""
    x0, y0, z0 = float(lo[0]), float(lo[1]), float(lo[2])
    x1, y1, z1 = float(hi[0]), float(hi[1]), float(hi[2])
    quads = [
        ([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0]),
        ([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [0.0, 0.0, -1.0], [-1.0, 0.0, 0.0, 1.0]),
        ([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0, 1.0]),
        ([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 1.0]),
    ]
    verts = []
    normals = []
    tangents = []
    uvs = []
    faces = []
    for a, b, c, d, n_vec, t_vec in quads:
        base = len(verts)
        verts.extend([a, b, c, d])
        normals.extend([n_vec, n_vec, n_vec, n_vec])
        tangents.extend([t_vec, t_vec, t_vec, t_vec])
        uvs.extend([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]])
        faces.append([base, base + 1, base + 2])
        faces.append([base, base + 2, base + 3])
    return (
        np.asarray(verts, dtype=np.float32),
        np.asarray(normals, dtype=np.float32),
        np.asarray(tangents, dtype=np.float32),
        np.asarray(uvs, dtype=np.float32),
        np.asarray(faces, dtype=np.uint16),
    )


def _build_cylinder_chimney(lo, hi, segments=24):
    """Build a thin-walled hollow cylinder chimney centered in XZ with [0, 1] UVs, NORMAL, and TANGENT."""
    cx = 0.5 * float(lo[0] + hi[0])
    cz = 0.5 * float(lo[2] + hi[2])
    rx = max(0.5 * float(hi[0] - lo[0]), 1e-6)
    rz = max(0.5 * float(hi[2] - lo[2]), 1e-6)
    y0, y1 = float(lo[1]), float(hi[1])
    verts = []
    normals = []
    tangents = []
    uvs = []
    faces = []
    for i in range(segments):
        u = float(i) / float(segments)
        theta = 2.0 * math.pi * u
        ct = math.cos(theta)
        st = math.sin(theta)
        x = cx + rx * ct
        z = cz + rz * st
        nx_r = ct / rx
        nz_r = st / rz
        nl = math.hypot(nx_r, nz_r) + 1e-12
        n_vec = [nx_r / nl, 0.0, nz_r / nl]
        tx_r = -rx * st
        tz_r = rz * ct
        tl = math.hypot(tx_r, tz_r) + 1e-12
        t_vec = [tx_r / tl, 0.0, tz_r / tl, 1.0]
        verts.append([x, y0, z])
        verts.append([x, y1, z])
        normals.append(n_vec)
        normals.append(n_vec)
        tangents.append(t_vec)
        tangents.append(t_vec)
        uvs.append([u, 1.0])
        uvs.append([u, 0.0])
    for i in range(segments):
        nxt = (i + 1) % segments
        b0, t0 = 2 * i, 2 * i + 1
        b1, t1 = 2 * nxt, 2 * nxt + 1
        faces.append([b0, b1, t1])
        faces.append([b0, t1, t0])
    return (
        np.asarray(verts, dtype=np.float32),
        np.asarray(normals, dtype=np.float32),
        np.asarray(tangents, dtype=np.float32),
        np.asarray(uvs, dtype=np.float32),
        np.asarray(faces, dtype=np.uint16),
    )


def insert_glass_primitive(doc, bin_bytes, shape="quad", bounds_spec=None):
    """Append an analytic glass_transmissive primitive without altering existing BIN slices."""
    if shape not in ("quad", "cylinder"):
        raise SystemExit(f"ANDON: unsupported --insert-glass shape {shape!r}")
    lo, hi = _parse_bounds_spec(bounds_spec) if bounds_spec else _derive_glass_bounds(doc, bin_bytes)
    if shape == "quad":
        verts, normals, tangents, uvs, faces = _build_quad_panes(lo, hi)
    else:
        verts, normals, tangents, uvs, faces = _build_cylinder_chimney(lo, hi, segments=24)

    mat_idx = _ensure_glass_material(doc, name=f"glass_{shape}")
    pos_acc = _append_accessor(
        doc, bin_bytes, verts, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
    )
    nrm_acc = _append_accessor(
        doc, bin_bytes, normals, "VEC3", COMP_FLOAT, target=34962, include_minmax=False
    )
    tan_acc = _append_accessor(
        doc, bin_bytes, tangents, "VEC4", COMP_FLOAT, target=34962, include_minmax=False
    )
    uv_acc = _append_accessor(
        doc, bin_bytes, uvs, "VEC2", COMP_FLOAT, target=34962, include_minmax=True
    )
    idx_acc = _append_accessor(
        doc,
        bin_bytes,
        faces.reshape(-1),
        "SCALAR",
        COMP_USHORT,
        target=34963,
        include_minmax=False,
    )
    prim = {
        "attributes": {
            "POSITION": pos_acc,
            "NORMAL": nrm_acc,
            "TANGENT": tan_acc,
            "TEXCOORD_0": uv_acc,
        },
        "indices": idx_acc,
        "material": mat_idx,
        "mode": 4,
    }
    meshes = doc.setdefault("meshes", [])
    if meshes:
        meshes[0].setdefault("primitives", []).append(prim)
    else:
        meshes.append({"name": f"glass_{shape}", "primitives": [prim]})
        nodes = doc.setdefault("nodes", [])
        nodes.append({"name": f"glass_{shape}", "mesh": 0})
        doc.setdefault("scenes", [{"nodes": []}])[0].setdefault("nodes", []).append(len(nodes) - 1)
    return {
        "shape": shape,
        "material_index": int(mat_idx),
        "verts": int(len(verts)),
        "tris": int(len(faces)),
        "bounds_min": [round(float(v), 6) for v in lo],
        "bounds_max": [round(float(v), 6) for v in hi],
    }


def _load_gray_array(path, target_size=None, default_val=1.0):
    if path is None:
        h, w = target_size if target_size is not None else (2, 2)
        return np.full((h, w), int(round(default_val * 255.0)), dtype=np.uint8)
    with Image.open(path) as raw_img:
        img = raw_img.convert("L")
        if target_size is not None and img.size != (target_size[1], target_size[0]):
            img = img.resize((target_size[1], target_size[0]), Image.Resampling.BILINEAR)
        return np.asarray(img, dtype=np.uint8)


def pack_orm_image(ao_path, roughness_path, metallic_path, out_png):
    """Pack R=AO, G=roughness, B=metallic into a single RGB PNG."""
    ref_path = roughness_path or metallic_path or ao_path
    if ref_path is None:
        raise SystemExit("ANDON: --pack-orm requires at least one of --ao, --roughness, --metallic")
    with Image.open(ref_path) as ref:
        target_size = (ref.height, ref.width)
    ao = _load_gray_array(ao_path, target_size=target_size, default_val=1.0)
    rough = _load_gray_array(roughness_path, target_size=target_size, default_val=0.8)
    metal = _load_gray_array(metallic_path, target_size=target_size, default_val=0.0)
    orm = np.stack([ao, rough, metal], axis=-1)
    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(orm, mode="RGB").save(out_p, format="PNG")
    return orm


def embed_orm_and_normal(doc, bin_bytes, orm_bytes, normal_bytes=None):
    """Embed ORM PNG once (shared by metallicRoughnessTexture and occlusionTexture)."""
    bv_orm = _append_bytes(doc, bin_bytes, orm_bytes)
    images = doc.setdefault("images", [])
    orm_img_idx = len(images)
    images.append({"bufferView": bv_orm, "mimeType": "image/png", "name": "orm_packed"})

    textures = doc.setdefault("textures", [])
    orm_tex_idx = len(textures)
    textures.append({"source": orm_img_idx})

    normal_tex_idx = None
    if normal_bytes is not None:
        bv_nrm = _append_bytes(doc, bin_bytes, normal_bytes)
        nrm_img_idx = len(images)
        images.append({"bufferView": bv_nrm, "mimeType": "image/png", "name": "normal_map"})
        normal_tex_idx = len(textures)
        textures.append({"source": nrm_img_idx})

    mats = doc.setdefault("materials", [])
    if not mats:
        mats.append({"name": "default_opaque", "alphaMode": "OPAQUE", "pbrMetallicRoughness": {}})
    target_mat = mats[0]
    pbr = target_mat.setdefault("pbrMetallicRoughness", {})
    pbr["metallicRoughnessTexture"] = {"index": orm_tex_idx}
    target_mat["occlusionTexture"] = {"index": orm_tex_idx}
    if normal_tex_idx is not None:
        target_mat["normalTexture"] = {"index": normal_tex_idx}
    return {
        "orm_image_index": int(orm_img_idx),
        "orm_texture_index": int(orm_tex_idx),
        "normal_texture_index": int(normal_tex_idx) if normal_tex_idx is not None else None,
    }


def _decode_embedded_image(doc, bin_bytes, tex_info, label):
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    bvs = doc.get("bufferViews") or []
    tex_idx = int(tex_info.get("index", -1))
    if tex_idx < 0 or tex_idx >= len(textures):
        raise SystemExit(f"ANDON: {label} texture index out of range: {tex_idx}")
    src_idx = int(textures[tex_idx].get("source", -1))
    if src_idx < 0 or src_idx >= len(images):
        raise SystemExit(f"ANDON: {label} image source out of range: {src_idx}")
    bv_idx = images[src_idx].get("bufferView")
    if bv_idx is None or int(bv_idx) < 0 or int(bv_idx) >= len(bvs):
        raise SystemExit(f"ANDON: {label} image missing embedded bufferView")
    bv = bvs[int(bv_idx)]
    off = int(bv.get("byteOffset", 0))
    length = int(bv.get("byteLength", 0))
    blob = bytes(bin_bytes[off : off + length])
    try:
        with Image.open(io.BytesIO(blob)) as raw_img:
            img = raw_img.convert("RGB")
            return np.asarray(img, dtype=np.float64) / 255.0
    except Exception as exc:
        raise SystemExit(f"ANDON: failed to decode embedded {label} image: {exc}") from exc


def _encode_png_rgb_or_rgba(arr_u8, mode="RGB"):
    buf = io.BytesIO()
    Image.fromarray(arr_u8, mode=mode).save(buf, format="PNG")
    return buf.getvalue()


def _height_to_sobel_normal(height_f32, strength=2.2):
    hp = np.pad(height_f32.astype(np.float32), 1, mode="edge")
    gx = (
        (hp[:-2, 2:] + 2.0 * hp[1:-1, 2:] + hp[2:, 2:])
        - (hp[:-2, :-2] + 2.0 * hp[1:-1, :-2] + hp[2:, :-2])
    ) / 8.0
    gy = (
        (hp[2:, :-2] + 2.0 * hp[2:, 1:-1] + hp[2:, 2:])
        - (hp[:-2, :-2] + 2.0 * hp[:-2, 1:-1] + hp[:-2, 2:])
    ) / 8.0
    nx = -gx * float(strength)
    # glTF 2.0 normalTexture requires OpenGL +Y (green up). On top-origin PNG arrays,
    # gy = bottom - top > 0 on the upper slope of a raised bump, so ny = +gy yields G > 128.
    ny = +gy * float(strength)
    nz = np.ones_like(height_f32, dtype=np.float32)
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    rgb = np.stack([nx / nlen, ny / nlen, nz / nlen], axis=-1)
    return np.clip((rgb * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)


def sanitize_embedded_pbr(
    doc,
    bin_bytes,
    surface_class="unchanged",
    min_albedo_luma=0.0,
    auto_normal=False,
    normal_strength=2.2,
):
    """Sanitize embedded PBR ORM, albedo exposure, explicit glTF factors, and Sobel normal map."""
    if surface_class not in SURFACE_CLASSES:
        raise SystemExit(f"ANDON: unsupported --surface-class {surface_class!r}")
    mats = doc.get("materials") or []
    updated_mats = 0
    ao_lifted_mats = 0
    albedo_lifted_mats = 0
    normals_added = 0

    for mat in mats:
        if _material_matches_profile(mat, "glass_transmissive"):
            continue
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        bc_arr = None
        bc_rgba = None
        bc_info = pbr.get("baseColorTexture")
        if bc_info is not None:
            textures = doc.get("textures") or []
            images = doc.get("images") or []
            bvs = doc.get("bufferViews") or []
            t_idx = int(bc_info.get("index", -1))
            if 0 <= t_idx < len(textures):
                s_idx = int(textures[t_idx].get("source", -1))
                if 0 <= s_idx < len(images) and images[s_idx].get("bufferView") is not None:
                    bv = bvs[int(images[s_idx]["bufferView"])]
                    blob = bytes(
                        bin_bytes[int(bv.get("byteOffset", 0)) : int(bv.get("byteOffset", 0)) + int(bv["byteLength"])]
                    )
                    with Image.open(io.BytesIO(blob)) as raw_im:
                        has_alpha = raw_im.mode in ("RGBA", "LA")
                        bc_rgba = np.asarray(raw_im.convert("RGBA" if has_alpha else "RGB"), dtype=np.uint8)
                        bc_arr = bc_rgba[:, :, :3].astype(np.float32) / 255.0

        eff_min_luma = max(float(min_albedo_luma), 0.30 if surface_class == "metal" else 0.0)
        if bc_arr is not None and eff_min_luma > 0.0:
            bc_lin = _gc.srgb_to_linear(bc_arr)
            luma_lin = 0.2126 * bc_lin[:, :, 0] + 0.7152 * bc_lin[:, :, 1] + 0.0722 * bc_lin[:, :, 2]
            luma = _gc.linear_to_srgb(luma_lin)
            active = luma > (0.002 if surface_class == "metal" else 0.02)
            cur_med_lin = float(np.median(luma_lin[active])) if np.any(active) else float(np.median(luma_lin))
            cur_med = float(_gc.linear_to_srgb(cur_med_lin))
            tgt = float(eff_min_luma)
            tgt_lin = float(_gc.srgb_to_linear(tgt))
            if cur_med < tgt:
                # Gamma curve lift in linear light keeps highlights in [0, 1] and preserves mortar/grain contrast;
                # metal surfaces also apply a physical F0 reflectance floor so hollow cavities never crush to black
                # while keeping outer forged steel grounded in gritty oiled-steel reflectance.
                safe_med_lin = max(cur_med_lin, 1e-4)
                gamma_lin = max(0.32, min(0.95, math.log(max(tgt_lin, 1e-4)) / math.log(safe_med_lin)))
                curved_lin = np.power(np.clip(bc_lin, 0.0, 1.0), gamma_lin)
                curved = _gc.linear_to_srgb(curved_lin).astype(np.float32)
                if surface_class == "metal":
                    curved = 0.22 + 0.64 * curved
                lifted_rgb = np.clip(curved * 255.0, 0.0, 255.0).astype(
                    np.uint8
                )
                if bc_rgba.shape[2] == 4:
                    new_bc = np.concatenate([lifted_rgb, bc_rgba[:, :, 3:4]], axis=-1)
                    png_b = _encode_png_rgb_or_rgba(new_bc, mode="RGBA")
                else:
                    png_b = _encode_png_rgb_or_rgba(lifted_rgb, mode="RGB")
                new_bv = _append_bytes(doc, bin_bytes, png_b)
                s_idx = int(doc["textures"][int(bc_info["index"])]["source"])
                doc["images"][s_idx]["bufferView"] = new_bv
                doc["images"][s_idx]["mimeType"] = "image/png"
                bc_arr = lifted_rgb.astype(np.float32) / 255.0
                albedo_lifted_mats += 1

        mr_info = pbr.get("metallicRoughnessTexture")
        orm_u8 = None
        if mr_info is not None:
            orm_f = _decode_embedded_image(doc, bin_bytes, mr_info, "metallicRoughness")
            if "occlusionTexture" in mat and mat["occlusionTexture"].get("index") != mr_info.get("index"):
                occ_f = _decode_embedded_image(doc, bin_bytes, mat["occlusionTexture"], "occlusion")
                ao_ch = occ_f[:, :, 0].copy()
            else:
                ao_ch = orm_f[:, :, 0].copy()
            rough_ch = orm_f[:, :, 1].copy()
            metal_ch = orm_f[:, :, 2].copy()

            if surface_class != "unchanged":
                # Lift crushed hollow-shell AO (e.g. median 0.06 on double-walled TRELLIS shells).
                if float(np.median(ao_ch)) < 0.48 or float(np.percentile(ao_ch, 10.0)) < 0.22:
                    ao_ch = np.clip(0.48 + 0.52 * ao_ch, 0.28, 1.0)
                    ao_lifted_mats += 1

                if surface_class == "dielectric":
                    # glTF 2.0 hardwires F0=0.04 Fresnel at metallic=0.0; non-zero mixes metal BRDF.
                    metal_ch = np.zeros_like(metal_ch)
                    r_lo, r_hi = float(np.percentile(rough_ch, 2.0)), float(np.percentile(rough_ch, 98.0))
                    if r_hi - r_lo < 0.04:
                        ref_var = bc_arr[:, :, 1] if (bc_arr is not None and bc_arr.shape[:2] == rough_ch.shape) else ao_ch
                        rough_ch = np.clip(0.72 + 0.16 * (0.5 - ref_var), 0.45, 0.92)
                    else:
                        norm_r = np.clip((rough_ch - r_lo) / max(r_hi - r_lo, 1e-5), 0.0, 1.0)
                        rough_ch = 0.46 + 0.44 * norm_r
                    if float(np.std(rough_ch)) < 0.025:
                        # Sparse UV atlases (e.g. branching foliage) can have >80% uniform gutter;
                        # derive physically grounded bark-vs-leaf micro-roughness variation across [0.44, 0.90].
                        if bc_arr is not None and bc_arr.shape[:2] == rough_ch.shape:
                            # Greener foliage texels are waxier (lower roughness) than grey/brown bark
                            green_excess = bc_arr[:, :, 1] - 0.5 * (bc_arr[:, :, 0] + bc_arr[:, :, 2])
                            luma_v = _gc.perceptual_srgb_luma_from_srgb(bc_arr).astype(np.float32)
                            mod_field = luma_v - 1.5 * green_excess
                        else:
                            mod_field = ao_ch
                        m_lo, m_hi = float(np.min(mod_field)), float(np.max(mod_field))
                        if m_hi - m_lo > 1e-4:
                            m_norm = (mod_field - m_lo) / (m_hi - m_lo)
                            rough_ch = np.clip(0.44 + 0.46 * m_norm, 0.42, 0.92)
                        else:
                            gy = np.linspace(0.0, 1.0, rough_ch.shape[0], dtype=np.float32)[:, np.newaxis]
                            rough_ch = np.clip(0.56 + 0.24 * gy, 0.42, 0.92)
                    pbr["metallicFactor"] = 0.0
                    pbr["roughnessFactor"] = 1.0
                elif surface_class == "metal":
                    metal_ch = np.clip(np.maximum(metal_ch, 0.85), 0.0, 1.0)
                    rough_ch = np.clip(0.20 + 0.45 * rough_ch, 0.16, 0.68)
                    pbr["metallicFactor"] = 1.0
                    pbr["roughnessFactor"] = 1.0
                elif surface_class == "mixed":
                    # Physical dark-albedo guard: real bare metals in glTF never have sRGB luma < 0.18.
                    if bc_arr is not None:
                        if bc_arr.shape[:2] != metal_ch.shape:
                            bc_rs = np.asarray(
                                Image.fromarray(np.clip(bc_arr * 255.0, 0, 255).astype(np.uint8)).resize(
                                    (metal_ch.shape[1], metal_ch.shape[0]), Image.Resampling.BILINEAR
                                ),
                                dtype=np.float32,
                            ) / 255.0
                        else:
                            bc_rs = bc_arr
                        luma_rs = _gc.perceptual_srgb_luma_from_srgb(bc_rs).astype(np.float32)
                        dark_mask = luma_rs < 0.18
                        metal_ch = np.where(dark_mask, 0.0, metal_ch)
                        # Also suppress mid-dark cloth/leather false-chrome unless distinctly bright specular metal
                        mid_dark = (luma_rs >= 0.18) & (luma_rs < 0.30)
                        metal_ch = np.where(mid_dark, metal_ch * 0.20, metal_ch)
                    rough_ch = np.clip(0.24 + 0.68 * rough_ch, 0.22, 0.92)
                    pbr["metallicFactor"] = 1.0
                    pbr["roughnessFactor"] = 1.0

                orm_u8 = np.clip(np.stack([ao_ch, rough_ch, metal_ch], axis=-1) * 255.0, 0.0, 255.0).astype(
                    np.uint8
                )
                orm_png = _encode_png_rgb_or_rgba(orm_u8, mode="RGB")
                orm_bv = _append_bytes(doc, bin_bytes, orm_png)
                images = doc.setdefault("images", [])
                textures = doc.setdefault("textures", [])
                orm_img_idx = len(images)
                images.append({"bufferView": orm_bv, "mimeType": "image/png", "name": "orm_sanitized"})
                orm_tex_idx = len(textures)
                textures.append({"source": orm_img_idx})
                pbr["metallicRoughnessTexture"] = {"index": orm_tex_idx}
                mat["occlusionTexture"] = {"index": orm_tex_idx}
                updated_mats += 1
            else:
                orm_u8 = np.clip(np.stack([ao_ch, rough_ch, metal_ch], axis=-1) * 255.0, 0.0, 255.0).astype(
                    np.uint8
                )
                pbr.setdefault("metallicFactor", 1.0)
                pbr.setdefault("roughnessFactor", 1.0)
        else:
            if surface_class == "dielectric":
                pbr["metallicFactor"] = 0.0
                pbr.setdefault("roughnessFactor", 0.78)
            elif surface_class == "metal":
                pbr["metallicFactor"] = 0.90
                pbr.setdefault("roughnessFactor", 0.35)
            else:
                pbr.setdefault("metallicFactor", 0.0)
                pbr.setdefault("roughnessFactor", 0.80)

        if auto_normal and "normalTexture" not in mat:
            if bc_arr is not None:
                luma_h = _gc.linear_rec709_luminance(bc_arr).astype(np.float32)
                if orm_u8 is not None and orm_u8.shape[:2] == luma_h.shape:
                    h_field = 0.65 * luma_h + 0.35 * (orm_u8[:, :, 0].astype(np.float32) / 255.0)
                else:
                    h_field = luma_h
            elif orm_u8 is not None:
                h_field = orm_u8[:, :, 0].astype(np.float32) / 255.0
            else:
                h_field = None
            if h_field is not None:
                nrm_u8 = _height_to_sobel_normal(h_field, strength=normal_strength)
                nrm_bv = _append_bytes(doc, bin_bytes, _encode_png_rgb_or_rgba(nrm_u8, mode="RGB"))
                images = doc.setdefault("images", [])
                textures = doc.setdefault("textures", [])
                nrm_img_idx = len(images)
                images.append({"bufferView": nrm_bv, "mimeType": "image/png", "name": "normal_sobel"})
                nrm_tex_idx = len(textures)
                textures.append({"source": nrm_img_idx})
                mat["normalTexture"] = {"index": nrm_tex_idx}
                normals_added += 1

    return {
        "surface_class": surface_class,
        "materials_sanitized": int(updated_mats),
        "ao_lifted_materials": int(ao_lifted_mats),
        "albedo_lifted_materials": int(albedo_lifted_mats),
        "normals_added": int(normals_added),
    }


def check_pbr_channels(glb_path, require_pbr=False, material_profiles=None):
    """Enforce PBR texture variance, material slot profiles, and glass interior geometry."""
    doc, bin_bytes = read_glb(glb_path)
    mats = doc.get("materials") or []
    receipt = {
        "glb": str(glb_path),
        "material_count": int(len(mats)),
        "require_pbr": bool(require_pbr),
    }

    if require_pbr:
        mr_tex = None
        nrm_tex = None
        for mat in mats:
            pbr = mat.get("pbrMetallicRoughness") or {}
            if mr_tex is None and "metallicRoughnessTexture" in pbr:
                mr_tex = pbr["metallicRoughnessTexture"]
            if nrm_tex is None and "normalTexture" in mat:
                nrm_tex = mat["normalTexture"]
        if mr_tex is None:
            raise SystemExit("ANDON: --require-pbr missing metallicRoughnessTexture")
        if nrm_tex is None:
            raise SystemExit("ANDON: --require-pbr missing normalTexture")
        orm_arr = _decode_embedded_image(doc, bin_bytes, mr_tex, "metallicRoughness")
        std_g = float(np.std(orm_arr[:, :, 1]))
        std_b = float(np.std(orm_arr[:, :, 2]))
        receipt["orm_std_g"] = round(std_g, 6)
        receipt["orm_std_b"] = round(std_b, 6)
        if std_g <= CHANNEL_STD_FLOOR and std_b <= CHANNEL_STD_FLOOR:
            raise SystemExit(
                f"ANDON: constant ORM map rejected (std_g={std_g:.5f}, std_b={std_b:.5f} <= {CHANNEL_STD_FLOOR})"
            )

    requested = list(material_profiles or [])
    for prof in requested:
        if prof not in MATERIAL_PROFILES:
            raise SystemExit(f"ANDON: unknown material profile {prof!r}")
        if not any(_material_matches_profile(m, prof) for m in mats):
            raise SystemExit(
                f"ANDON: missing or out-of-spec material matching profile {prof!r}"
            )
    if requested:
        receipt["material_profiles_checked"] = requested

    # Enclosed interior geometry gate whenever a glass_transmissive material exists
    glass_mat_indices = {
        idx for idx, m in enumerate(mats) if _material_matches_profile(m, "glass_transmissive")
    }
    if glass_mat_indices:
        glass_pts = []
        interior_pts = []
        for mesh in doc.get("meshes") or []:
            for prim in mesh.get("primitives") or []:
                attrs = prim.get("attributes") or {}
                if "POSITION" not in attrs:
                    continue
                pos = _read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
                m_idx = prim.get("material")
                if m_idx is not None and int(m_idx) in glass_mat_indices:
                    glass_pts.append(pos)
                elif m_idx is not None and (
                    _material_matches_profile(mats[int(m_idx)], "opaque")
                    or _material_matches_profile(mats[int(m_idx)], "emissive")
                ):
                    interior_pts.append(pos)
                elif m_idx is None:
                    interior_pts.append(pos)
        if glass_pts:
            gv = np.vstack(glass_pts)
            g_lo = gv.min(axis=0)
            g_hi = gv.max(axis=0)
            pad = 0.05 * (g_hi - g_lo)
            e_lo = g_lo + pad
            e_hi = g_hi - pad
            inside_count = 0
            if interior_pts:
                iv = np.vstack(interior_pts)
                inside_mask = np.all((iv > e_lo[np.newaxis, :]) & (iv < e_hi[np.newaxis, :]), axis=1)
                inside_count = int(np.sum(inside_mask))
            receipt["glass_interior_verts"] = inside_count
            if inside_count < MIN_GLASS_INTERIOR_VERTS:
                raise SystemExit(
                    f"ANDON: glass_transmissive envelope encloses zero interior geometry "
                    f"({inside_count} < {MIN_GLASS_INTERIOR_VERTS})"
                )
    return receipt


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Pack multi-material glTF PBR channels and analytic glass primitives."
    )
    parser.add_argument("--glb", required=True, help="Input GLB path.")
    parser.add_argument("--out", default=None, help="Output GLB path.")
    parser.add_argument(
        "--insert-glass",
        choices=("quad", "cylinder"),
        default=None,
        help="Append analytic glass_transmissive primitive.",
    )
    parser.add_argument(
        "--glass-bounds",
        default=None,
        help="Explicit glass bounds xmin,ymin,zmin,xmax,ymax,zmax.",
    )
    parser.add_argument("--pack-orm", action="store_true", help="Pack AO/roughness/metallic PNG into GLB.")
    parser.add_argument("--ao", default=None, help="Ambient occlusion PNG path.")
    parser.add_argument("--roughness", default=None, help="Roughness PNG path.")
    parser.add_argument("--metallic", default=None, help="Metallic PNG path.")
    parser.add_argument("--normal-map", default=None, help="Tangent-space normal PNG path.")
    parser.add_argument(
        "--surface-class",
        choices=SURFACE_CLASSES,
        default="unchanged",
        help="Sanitize embedded PBR channels for dielectric, metal, or mixed assets.",
    )
    parser.add_argument(
        "--min-albedo-luma",
        type=float,
        default=0.0,
        help="Optional minimum median sRGB albedo luma lift for under-exposed stone/wood.",
    )
    parser.add_argument(
        "--auto-normal",
        action="store_true",
        help="Synthesize and embed Sobel normalTexture from albedo + AO if missing.",
    )
    parser.add_argument(
        "--normal-strength",
        type=float,
        default=2.2,
        help="Sobel normal strength when --auto-normal is set (default: 2.2).",
    )
    parser.add_argument("--require-pbr", action="store_true", help="Require non-constant ORM + normal map.")
    parser.add_argument(
        "--material-profile",
        default=None,
        help="Comma-separated required material profiles.",
    )
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes = read_glb(args.glb)
    receipt = {"input_glb": str(args.glb)}

    if args.insert_glass:
        receipt["glass_inserted"] = insert_glass_primitive(
            doc, bin_bytes, shape=args.insert_glass, bounds_spec=args.glass_bounds
        )

    if args.pack_orm:
        tmp_buf = io.BytesIO()
        ref_path = args.roughness or args.metallic or args.ao
        if ref_path is None:
            raise SystemExit("ANDON: --pack-orm requires at least one of --ao, --roughness, --metallic")
        with Image.open(ref_path) as ref:
            sz = (ref.height, ref.width)
        ao = _load_gray_array(args.ao, target_size=sz, default_val=1.0)
        rough = _load_gray_array(args.roughness, target_size=sz, default_val=0.8)
        metal = _load_gray_array(args.metallic, target_size=sz, default_val=0.0)
        Image.fromarray(np.stack([ao, rough, metal], axis=-1), mode="RGB").save(tmp_buf, format="PNG")
        nrm_bytes = Path(args.normal_map).read_bytes() if args.normal_map else None
        receipt["orm_embedded"] = embed_orm_and_normal(doc, bin_bytes, tmp_buf.getvalue(), nrm_bytes)

    if args.surface_class != "unchanged" or args.min_albedo_luma > 0.0 or args.auto_normal:
        receipt["sanitized"] = sanitize_embedded_pbr(
            doc,
            bin_bytes,
            surface_class=args.surface_class,
            min_albedo_luma=args.min_albedo_luma,
            auto_normal=args.auto_normal,
            normal_strength=args.normal_strength,
        )

    target_path = args.out or args.glb
    if args.out:
        doc, bin_bytes, gc_stats = _gc.compact_glb_bin(doc, bin_bytes)
        receipt["bin_compaction"] = gc_stats
        write_glb(args.out, doc, bin_bytes)
        receipt["output_glb"] = str(args.out)

    profiles = [p.strip() for p in args.material_profile.split(",") if p.strip()] if args.material_profile else None
    if args.require_pbr or profiles or args.insert_glass:
        receipt["pbr_check"] = check_pbr_channels(
            target_path, require_pbr=args.require_pbr, material_profiles=profiles
        )

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")

    print(f"PBR MATERIAL PACK OK: input={args.glb}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
