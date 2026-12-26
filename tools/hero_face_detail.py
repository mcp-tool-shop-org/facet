"""Pure-Python dedicated 1024x1024 face/eye texel-density and anatomical eye detail tool.

Solves the 16x10-texel full-body eye blur bottleneck on hero_face_hands GLBs without
altering skeleton joints or breaking morph targets:
  1. Isolates the front-facing head triangle patch (via head joint weights + bind normal).
  2. Splits the skinned mesh into two lockstep primitives (body + hero_head_detail),
     compacting POSITION, NORMAL, TEXCOORD_0, JOINTS_0, WEIGHTS_0, and all morph
     target delta accessors identically so skinning and facial morphs stay intact.
  3. Unwraps hero_head_detail into [0.06, 0.94]^2 of a dedicated 1024x1024 dielectric
     PBR material resampled bilinearly from the body atlas (zero perimeter seam).
  4. Composites high-resolution palpebral almond eye anatomy (off-white shaded sclera,
     upper-lid cast shadow, dark limbus, radial iris fibers, pupil, catchlight, and
     glossy 0.14 corneal roughness) at the 3D eye landmarks.

Uses struct + json + numpy + Pillow + stdlib only. Zero bpy, zero trimesh, zero GPU.
Pure ASCII; no bare assert statements for runtime gates.
"""

import argparse
import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image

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


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def read_glb(path):
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {p}")
    raw = p.read_bytes()
    if len(raw) < 12:
        raise SystemExit(f"ANDON: truncated GLB header: {p}")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        raise SystemExit(f"ANDON: invalid glTF 2.0 GLB: {p}")
    if total_len < 12 or total_len > len(raw):
        raise SystemExit(
            f"ANDON: truncated GLB file (header length {total_len} vs {len(raw)} bytes): {p}"
        )
    off = 12
    doc = None
    bin_chunk = b""
    while off + 8 <= total_len:
        clen, ctype = struct.unpack_from("<II", raw, off)
        off += 8
        if off + clen > total_len:
            raise SystemExit(f"ANDON: truncated GLB chunk in {p}")
        payload = raw[off : off + clen]
        off += clen
        if ctype == CHUNK_JSON:
            try:
                doc = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SystemExit(f"ANDON: invalid GLB JSON chunk in {p}: {exc}") from exc
        elif ctype == CHUNK_BIN:
            bin_chunk = payload
    if not isinstance(doc, dict):
        raise SystemExit(f"ANDON: missing JSON chunk in {p}")
    return doc, bytearray(bin_chunk)


def write_glb(path, doc, bin_bytes):
    out_p = Path(path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    asset = doc.setdefault("asset", {"version": "2.0"})
    extras = asset.setdefault("extras", {})
    stages = list(extras.get("facet_stages") or [])
    if "hero_face_detail" not in stages:
        stages.append("hero_face_detail")
    extras["facet_stages"] = stages
    padded_bin = _pad4(bytes(bin_bytes), b"\x00")
    buffers = doc.setdefault("buffers", [{}])
    if not buffers:
        buffers.append({})
    buffers[0]["byteLength"] = len(padded_bin)
    j_bytes = _pad4(
        json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"),
        b" ",
    )
    total = 12 + 8 + len(j_bytes) + 8 + len(padded_bin)
    out_p.write_bytes(
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, total)
        + struct.pack("<II", len(j_bytes), CHUNK_JSON)
        + j_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )


SPARSE_INDEX_DTYPES = {
    COMP_UBYTE: np.dtype("<u1"),
    COMP_USHORT: np.dtype("<u2"),
    COMP_UINT: np.dtype("<u4"),
}


def _read_bv_slice(bvs, bin_bytes, bv_idx, acc_off, count, n_comp, dtype, label):
    if bv_idx is None or int(bv_idx) < 0 or int(bv_idx) >= len(bvs):
        raise SystemExit(f"ANDON: {label} missing valid bufferView")
    bv = bvs[int(bv_idx)]
    elem = dtype.itemsize * n_comp
    stride = int(bv.get("byteStride") or elem)
    if stride < elem:
        raise SystemExit(f"ANDON: invalid byteStride {stride} < {elem} on {label}")
    bv_off = int(bv.get("byteOffset", 0))
    off = int(acc_off)
    base = bv_off + off
    if bv_off < 0 or off < 0 or base < 0:
        raise SystemExit(f"ANDON: negative byteOffset {base} on {label}")
    if count == 0:
        return np.zeros((0, n_comp), dtype=dtype)
    end = base + (count - 1) * stride + elem
    if end > len(bin_bytes):
        raise SystemExit(f"ANDON: {label} extends past BIN length")
    if stride == elem:
        return np.frombuffer(bin_bytes, dtype=dtype, count=count * n_comp, offset=base).reshape((count, n_comp)).copy()
    out = np.empty((count, n_comp), dtype=dtype)
    for i in range(count):
        out[i] = np.frombuffer(bin_bytes, dtype=dtype, count=n_comp, offset=base + i * stride)
    return out


def read_accessor(doc, bin_bytes, acc_idx):
    accs = doc.get("accessors") or []
    bvs = doc.get("bufferViews") or []
    idx = int(acc_idx)
    if idx < 0 or idx >= len(accs):
        raise SystemExit(f"ANDON: accessor index out of range: {idx}")
    acc = accs[idx]
    comp = acc.get("componentType")
    atype = acc.get("type")
    if comp not in COMP_DTYPES:
        raise SystemExit(f"ANDON: unsupported componentType {comp}")
    if atype not in TYPE_COUNTS:
        raise SystemExit(f"ANDON: unsupported accessor type {atype}")
    dtype = COMP_DTYPES[comp]
    n_comp = TYPE_COUNTS[atype]
    count = int(acc.get("count", 0))
    if count < 0:
        raise SystemExit(f"ANDON: negative accessor count {count}")

    bv_idx = acc.get("bufferView")
    if bv_idx is None:
        out = np.zeros((count, n_comp), dtype=dtype)
    else:
        out = _read_bv_slice(bvs, bin_bytes, bv_idx, int(acc.get("byteOffset", 0)), count, n_comp, dtype, f"accessor {idx}")

    sparse = acc.get("sparse")
    if sparse is not None:
        if not isinstance(sparse, dict):
            raise SystemExit(f"ANDON: accessor {idx} sparse must be an object")
        sp_count = int(sparse.get("count", 0))
        if sp_count < 1 or sp_count > count:
            raise SystemExit(f"ANDON: accessor {idx} invalid sparse.count={sp_count}")
        idx_obj = sparse.get("indices")
        val_obj = sparse.get("values")
        if not isinstance(idx_obj, dict) or not isinstance(val_obj, dict):
            raise SystemExit(f"ANDON: accessor {idx} sparse missing indices/values")
        icomp = idx_obj.get("componentType")
        if icomp not in SPARSE_INDEX_DTYPES:
            raise SystemExit(f"ANDON: accessor {idx} unsupported sparse index componentType {icomp}")
        sp_idx = _read_bv_slice(
            bvs, bin_bytes, idx_obj.get("bufferView"), int(idx_obj.get("byteOffset", 0)),
            sp_count, 1, SPARSE_INDEX_DTYPES[icomp], f"accessor {idx} sparse.indices",
        ).reshape(-1).astype(np.int64)
        if np.any(sp_idx < 0) or np.any(sp_idx >= count):
            raise SystemExit(f"ANDON: accessor {idx} sparse index out of bounds")
        if sp_count > 1 and np.any(np.diff(sp_idx) <= 0):
            raise SystemExit(f"ANDON: accessor {idx} sparse indices must be strictly increasing")
        sp_vals = _read_bv_slice(
            bvs, bin_bytes, val_obj.get("bufferView"), int(val_obj.get("byteOffset", 0)),
            sp_count, n_comp, dtype, f"accessor {idx} sparse.values",
        )
        out[sp_idx] = sp_vals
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
    idx = len(bvs)
    bvs.append(bv)
    return idx


def _append_accessor(doc, bin_bytes, arr, acc_type, comp_type, target=None, include_minmax=False, normalized=False):
    raw = np.ascontiguousarray(arr).tobytes()
    bv_idx = _append_bytes(doc, bin_bytes, raw, target=target)
    acc = {
        "bufferView": bv_idx,
        "byteOffset": 0,
        "componentType": int(comp_type),
        "count": int(len(arr)),
        "type": acc_type,
    }
    if normalized:
        acc["normalized"] = True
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
    idx = len(accs)
    accs.append(acc)
    return idx


def _decode_tex_rgb(doc, bin_bytes, tex_info, default_rgb=(180, 145, 120)):
    if tex_info is None:
        return np.full((64, 64, 3), default_rgb, dtype=np.uint8)
    t_idx = int(tex_info["index"])
    s_idx = int(doc["textures"][t_idx]["source"])
    bv = doc["bufferViews"][int(doc["images"][s_idx]["bufferView"])]
    off = int(bv.get("byteOffset", 0))
    blob = bytes(bin_bytes[off : off + int(bv["byteLength"])])
    with Image.open(io.BytesIO(blob)) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8)


def _bilinear_sample_rgb(img_u8, u, v):
    """Sample RGB uint8 image at continuous glTF UV arrays u, v in [0, 1]."""
    h, w = img_u8.shape[:2]
    x = np.clip(u, 0.0, 1.0) * float(w - 1)
    y = np.clip(v, 0.0, 1.0) * float(h - 1)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (x - x0)[..., np.newaxis].astype(np.float32)
    fy = (y - y0)[..., np.newaxis].astype(np.float32)
    img_f = img_u8.astype(np.float32)
    c00 = img_f[y0, x0]
    c10 = img_f[y0, x1]
    c01 = img_f[y1, x0]
    c11 = img_f[y1, x1]
    top = c00 * (1.0 - fx) + c10 * fx
    bot = c01 * (1.0 - fx) + c11 * fx
    return np.clip(top * (1.0 - fy) + bot * fy, 0.0, 255.0)


def _sobel_normal(height_f32, strength=1.8):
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
    # glTF 2.0 normalTexture mandates OpenGL +Y (green up). On top-origin PNG arrays,
    # gy = bottom - top > 0 on the upper slope of a raised bump, so ny = +gy yields G > 128.
    ny = +gy * float(strength)
    nz = np.ones_like(height_f32, dtype=np.float32)
    nl = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    rgb = np.stack([nx / nl, ny / nl, nz / nl], axis=-1)
    return np.clip((rgb * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)


def _encode_png(arr_u8):
    buf = io.BytesIO()
    Image.fromarray(arr_u8, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _find_head_vertices(doc, bin_bytes, prim, pos):
    nodes = doc.get("nodes") or []
    skins = doc.get("skins") or []
    attrs = prim.get("attributes") or {}
    head_nodes = {
        i for i, n in enumerate(nodes) if "head" in str(n.get("name", "")).lower()
    }
    if head_nodes and skins and "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
        head_slots = set()
        for sk in skins:
            for slot, jn in enumerate(sk.get("joints") or []):
                if int(jn) in head_nodes:
                    head_slots.add(int(slot))
        if head_slots:
            j_arr = read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"]))
            w_acc = doc["accessors"][int(attrs["WEIGHTS_0"])]
            w_arr = read_accessor(doc, bin_bytes, int(attrs["WEIGHTS_0"])).astype(np.float64)
            if int(w_acc.get("componentType", 0)) == COMP_UBYTE:
                w_arr /= 255.0
            elif int(w_acc.get("componentType", 0)) == COMP_USHORT:
                w_arr /= 65535.0
            mask = np.zeros(len(pos), dtype=bool)
            for s in head_slots:
                mask |= np.any((j_arr == s) & (w_arr > 0.20), axis=1)
            if int(np.sum(mask)) >= 24:
                return mask
    y_min, y_max = float(pos[:, 1].min()), float(pos[:, 1].max())
    return pos[:, 1] >= (y_min + 0.84 * (y_max - y_min))


def _rasterize_body_uv_onto_face_atlas(
    face_uvs, orig_uvs, face_depths, sub_faces, body_albedo, body_orm, res=1024
):
    """Barycentrically map original body textures onto the new 1024x1024 face UV layout with Z-buffering."""
    u_map = np.zeros((res, res), dtype=np.float32)
    v_map = np.zeros((res, res), dtype=np.float32)
    z_buf = np.full((res, res), -1e30, dtype=np.float32)
    valid = np.zeros((res, res), dtype=bool)

    px = face_uvs[:, 0] * float(res - 1)
    py = face_uvs[:, 1] * float(res - 1)

    for tri in sub_faces:
        i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
        x0, y0 = float(px[i0]), float(py[i0])
        x1, y1 = float(px[i1]), float(py[i1])
        x2, y2 = float(px[i2]), float(py[i2])
        xmin = max(0, int(math.floor(min(x0, x1, x2))))
        xmax = min(res - 1, int(math.ceil(max(x0, x1, x2))))
        ymin = max(0, int(math.floor(min(y0, y1, y2))))
        ymax = min(res - 1, int(math.ceil(max(y0, y1, y2))))
        if xmax < xmin or ymax < ymin:
            continue
        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-8:
            continue
        xs = np.arange(xmin, xmax + 1, dtype=np.float32)[np.newaxis, :]
        ys = np.arange(ymin, ymax + 1, dtype=np.float32)[:, np.newaxis]
        w0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
        w1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue
        oz = (
            w0 * float(face_depths[i0])
            + w1 * float(face_depths[i1])
            + w2 * float(face_depths[i2])
        )
        sub_z = z_buf[ymin : ymax + 1, xmin : xmax + 1]
        win = inside & (oz >= sub_z)
        if not np.any(win):
            continue
        ou = (
            w0 * float(orig_uvs[i0, 0])
            + w1 * float(orig_uvs[i1, 0])
            + w2 * float(orig_uvs[i2, 0])
        )
        ov = (
            w0 * float(orig_uvs[i0, 1])
            + w1 * float(orig_uvs[i1, 1])
            + w2 * float(orig_uvs[i2, 1])
        )
        sub_v = valid[ymin : ymax + 1, xmin : xmax + 1]
        sub_u = u_map[ymin : ymax + 1, xmin : xmax + 1]
        sub_vv = v_map[ymin : ymax + 1, xmin : xmax + 1]
        sub_z[win] = oz[win]
        sub_u[win] = ou[win]
        sub_vv[win] = ov[win]
        sub_v[win] = True

    # Nearest-neighbor gutter dilation (12 iterations) so mipmaps never bleed black borders
    albedo = np.full((res, res, 3), 140, dtype=np.float32)
    orm = np.zeros((res, res, 3), dtype=np.float32)
    orm[:, :, 0] = 220.0
    orm[:, :, 1] = 165.0
    if np.any(valid):
        albedo[valid] = _bilinear_sample_rgb(body_albedo, u_map[valid], v_map[valid])
        orm[valid] = _bilinear_sample_rgb(body_orm, u_map[valid], v_map[valid])
        filled = valid.copy()
        for _ in range(12):
            if np.all(filled):
                break
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                shifted_f = np.roll(np.roll(filled, dy, axis=0), dx, axis=1)
                grow = (~filled) & shifted_f
                if np.any(grow):
                    albedo[grow] = np.roll(np.roll(albedo, dy, axis=0), dx, axis=1)[grow]
                    orm[grow] = np.roll(np.roll(orm, dy, axis=0), dx, axis=1)[grow]
                    filled[grow] = True
    return albedo, orm, valid


def _composite_anatomical_eyes(albedo_f32, orm_f32, valid_mask, eye_uv_centers, eye_rx_uv, iris_rgb=(88, 56, 32)):
    """Composite crisp palpebral almond eyes (sclera, lid shadow, limbus, iris fibers, pupil, catchlight)."""
    res = albedo_f32.shape[0]
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32)
    uu = xx / float(res - 1)
    vv = yy / float(res - 1)

    rx = max(float(eye_rx_uv), 0.018)
    # Realistic masculine palpebral fissure: vertical lid opening is ~26% of width while circular iris
    # radius is ~46% of half-width, so upper/lower eyelids naturally clip top/bottom of the iris (zero bug-eye scleral show).
    ry = 0.27 * rx
    r_iris = 0.46 * rx
    r_pupil = 0.38 * r_iris

    for side_idx, (cu_raw, cv_raw) in enumerate(eye_uv_centers):
        # Lock center onto the baked achromatic white-sclera slit (high luma, near-zero RGB saturation)
        win_x = int(max(10, round(1.35 * rx * res)))
        win_y = int(max(10, round(1.25 * rx * res)))
        cx_i = int(np.clip(round(cu_raw * (res - 1)), win_x, res - 1 - win_x))
        cy_i = int(np.clip(round(cv_raw * (res - 1)), win_y, res - 1 - win_y))
        patch = albedo_f32[cy_i - win_y : cy_i + win_y + 1, cx_i - win_x : cx_i + win_x + 1]
        v_patch = valid_mask[cy_i - win_y : cy_i + win_y + 1, cx_i - win_x : cx_i + win_x + 1]
        cu, cv = float(cu_raw), float(cv_raw)
        if np.any(v_patch):
            luma_p = 0.2126 * patch[:, :, 0] + 0.7152 * patch[:, :, 1] + 0.0722 * patch[:, :, 2]
            sat_p = np.max(patch, axis=2) - np.min(patch, axis=2)
            achrom_score = luma_p - 2.2 * sat_p
            valid_scores = achrom_score[v_patch]
            p96 = float(np.percentile(valid_scores, 96.5))
            p50 = float(np.median(valid_scores))
            if p96 - p50 > 8.0:
                wt = np.where(v_patch & (achrom_score >= p96), achrom_score - p50, 0.0)
                wsum = float(np.sum(wt))
                if wsum > 1e-4:
                    py_loc, px_loc = np.mgrid[0 : patch.shape[0], 0 : patch.shape[1]].astype(np.float32)
                    cu = float(cx_i - win_x + float(np.sum(px_loc * wt)) / wsum) / float(res - 1)
                    cv = float(cy_i - win_y + float(np.sum(py_loc * wt)) / wsum) / float(res - 1)

        du = (uu - cu) / rx
        # Almond palpebral curve tapering cleanly into medial and lateral canthi
        x_clamped = np.clip(np.abs(du), 0.0, 1.2)
        half_open = np.maximum(0.0, 1.0 - np.power(np.minimum(x_clamped, 1.0), 1.85))
        v_top = cv - 0.98 * ry * half_open
        v_bot = cv + 0.96 * ry * half_open
        span_v = np.maximum(v_bot - v_top, 1e-6)

        in_almond = (np.abs(du) < 0.98) & (vv >= v_top) & (vv <= v_bot)
        lid_dist = np.minimum(vv - v_top, v_bot - vv) / np.maximum(0.28 * ry, 1e-5)
        aperture_alpha = np.where(in_almond, np.clip(lid_dist, 0.0, 1.0), 0.0)

        # Warm shaded off-white sclera (only visible in medial/lateral corners, never blinding white)
        corner_shade = 1.0 - 0.34 * np.clip(du * du, 0.0, 1.0)
        upper_lid_t = np.clip((vv - v_top) / span_v, 0.0, 1.0)
        lid_shadow = 0.58 + 0.42 * np.clip(upper_lid_t / 0.48, 0.0, 1.0)
        sclera_shade = corner_shade * lid_shadow
        sclera = np.stack(
            [
                196.0 * sclera_shade,
                185.0 * sclera_shade,
                178.0 * sclera_shade,
            ],
            axis=-1,
        )

        # Iris + limbus + radial stroma fibers + pupil + pinpoint upper-left catchlight
        ic_v = cv - 0.04 * ry
        rad = np.hypot(uu - cu, vv - ic_v)
        ang = np.arctan2(vv - ic_v, uu - cu)
        iris_norm = rad / max(r_iris, 1e-5)

        fibers = (
            0.55 * np.sin(26.0 * ang + 1.3 * side_idx)
            + 0.30 * np.cos(43.0 * ang - 0.7)
            + 0.15 * np.sin(14.0 * iris_norm * math.pi)
        )
        col_r, col_g, col_b = float(iris_rgb[0]), float(iris_rgb[1]), float(iris_rgb[2])
        collarette = np.exp(-np.square((iris_norm - 0.50) / 0.20))
        stroma_gain = np.clip(0.80 + 0.34 * collarette + 0.16 * fibers, 0.42, 1.40) * lid_shadow
        iris_col = np.stack(
            [col_r * stroma_gain, col_g * stroma_gain, col_b * stroma_gain],
            axis=-1,
        )

        limbus_w = np.clip((iris_norm - 0.74) / 0.24, 0.0, 1.0)
        limbus_col = np.array([20.0, 14.0, 12.0], dtype=np.float32)[np.newaxis, np.newaxis, :]
        iris_layered = iris_col * (1.0 - 0.82 * limbus_w[..., np.newaxis]) + limbus_col * (
            0.82 * limbus_w[..., np.newaxis]
        )

        iris_mask = np.clip((1.03 - iris_norm) / 0.10, 0.0, 1.0)[..., np.newaxis]
        pupil_mask = np.clip((1.05 - (rad / max(r_pupil, 1e-5))) / 0.16, 0.0, 1.0)[..., np.newaxis]
        pupil_col = np.array([9.0, 8.0, 10.0], dtype=np.float32)[np.newaxis, np.newaxis, :]

        eye_rgb = sclera * (1.0 - iris_mask) + iris_layered * iris_mask
        eye_rgb = eye_rgb * (1.0 - pupil_mask) + pupil_col * pupil_mask

        # Subtle pinpoint upper-left corneal catchlight
        cl_u = cu - 0.24 * r_iris
        cl_v = cv - 0.18 * ry
        cl_d = np.hypot(uu - cl_u, vv - cl_v) / max(0.11 * r_iris, 1e-5)
        catch = np.clip(1.0 - cl_d, 0.0, 1.0) ** 1.8
        eye_rgb = eye_rgb + catch[..., np.newaxis] * 195.0
        eye_rgb = np.clip(eye_rgb, 0.0, 248.0)

        # Crisp dark upper lash crease along v_top
        lash_band = (np.abs(du) < 1.02) & (np.abs(vv - v_top) <= 0.22 * ry)
        lash_w = np.where(
            lash_band,
            0.58 * (1.0 - np.abs(vv - v_top) / max(0.22 * ry, 1e-5)) * np.clip(1.04 - np.abs(du), 0.0, 1.0),
            0.0,
        )

        a_w = aperture_alpha[..., np.newaxis]
        albedo_f32[:] = albedo_f32 * (1.0 - a_w) + eye_rgb * a_w
        lash_rgb = np.array([28.0, 21.0, 18.0], dtype=np.float32)[np.newaxis, np.newaxis, :]
        lw3 = lash_w[..., np.newaxis]
        albedo_f32[:] = albedo_f32 * (1.0 - lw3) + lash_rgb * lw3

        # Glossy wet corneal roughness (G = 36/255 ~ 0.14) and zero metallic inside eye aperture
        cornea_w = (aperture_alpha * np.clip(1.2 - iris_norm * 0.5, 0.4, 1.0))
        orm_f32[:, :, 1] = orm_f32[:, :, 1] * (1.0 - cornea_w) + 36.0 * cornea_w
        orm_f32[:, :, 2] = 0.0


def _value_noise_2d(h, w, cy, cx, seed):
    rng = np.random.default_rng(int(seed))
    grid = rng.uniform(-1.0, 1.0, size=(int(cy), int(cx))).astype(np.float32)
    gy = np.linspace(0.0, float(cy), int(h), endpoint=False, dtype=np.float32)
    gx = np.linspace(0.0, float(cx), int(w), endpoint=False, dtype=np.float32)
    y0 = np.floor(gy).astype(np.int64) % int(cy)
    x0 = np.floor(gx).astype(np.int64) % int(cx)
    y1 = (y0 + 1) % int(cy)
    x1 = (x0 + 1) % int(cx)
    fy = (gy - np.floor(gy))[:, np.newaxis]
    fx = (gx - np.floor(gx))[np.newaxis, :]
    fy = fy * fy * (3.0 - 2.0 * fy)
    fx = fx * fx * (3.0 - 2.0 * fx)
    c00 = grid[y0[:, np.newaxis], x0[np.newaxis, :]]
    c10 = grid[y0[:, np.newaxis], x1[np.newaxis, :]]
    c01 = grid[y1[:, np.newaxis], x0[np.newaxis, :]]
    c11 = grid[y1[:, np.newaxis], x1[np.newaxis, :]]
    return (c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy


def _smooth_chin_beard_drips(pos, faces, head_v_mask, h_lo, h_span, h_center, front_sign):
    """Weld-locked 3D Laplacian smoothing on lower chin-beard fringe to remove downward voxel-drip spikes."""
    diag = max(float(np.linalg.norm(h_span)), 1e-4)
    tol = max(1e-7, 1e-5 * diag)
    q = np.round((pos - pos.min(axis=0)) / tol).astype(np.int64)
    _, first_i, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    wv = pos[first_i].copy()
    wf = inv[faces]

    w_head = np.zeros(len(wv), dtype=bool)
    w_head[inv[head_v_mask]] = True
    fringe = (
        w_head
        & (wv[:, 1] >= h_lo[1] - 0.04 * h_span[1])
        & (wv[:, 1] <= h_lo[1] + 0.30 * h_span[1])
        & (np.abs(wv[:, 0] - h_center[0]) <= 0.29 * h_span[0])
        & ((front_sign * (wv[:, 2] - h_center[2])) >= 0.02 * h_span[2])
    )
    fringe_ids = np.flatnonzero(fringe)
    if len(fringe_ids) < 8:
        return pos, 0

    # Build welded adjacency only around fringe vertices
    e0 = np.concatenate([wf[:, 0], wf[:, 1], wf[:, 2], wf[:, 1], wf[:, 2], wf[:, 0]])
    e1 = np.concatenate([wf[:, 1], wf[:, 2], wf[:, 0], wf[:, 0], wf[:, 1], wf[:, 2]])
    f_mask_e = fringe[e0]
    eu = e0[f_mask_e]
    ev = e1[f_mask_e]

    smoothed_tips = 0
    for it in range(10):
        sums = np.zeros((len(wv), 3), dtype=np.float64)
        cnts = np.zeros(len(wv), dtype=np.float64)
        np.add.at(sums, eu, wv[ev])
        np.add.at(cnts, eu, 1.0)
        valid_f = fringe_ids[cnts[fringe_ids] > 0]
        if len(valid_f) == 0:
            break
        nb_mean = sums[valid_f] / cnts[valid_f, np.newaxis]
        dy = wv[valid_f, 1] - nb_mean[:, 1]
        is_drip = dy < -0.00025 * diag
        if it == 0:
            smoothed_tips = int(np.sum(is_drip))
        alpha = np.where(is_drip, 0.78, 0.42)[:, np.newaxis]
        new_p = (1.0 - alpha) * wv[valid_f] + alpha * nb_mean
        # Retract downward stalactite tips cleanly toward neighbor contour
        new_p[:, 1] = np.where(is_drip, np.maximum(new_p[:, 1], nb_mean[:, 1] - 0.00015 * diag), new_p[:, 1])
        wv[valid_f] = new_p

    return wv[inv], smoothed_tips


def _enhance_beard_strands_and_face_height(face_alb_f32, face_orm_f32, valid_px):
    """Synthesize directional hair-lock strand breakup on beard/mustache/hair and skin micro-pores."""
    res = face_alb_f32.shape[0]
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32)
    uu = xx / float(res - 1)
    vv = yy / float(res - 1)

    luma = 0.2126 * face_alb_f32[:, :, 0] + 0.7152 * face_alb_f32[:, :, 1] + 0.0722 * face_alb_f32[:, :, 2]
    red_lead = face_alb_f32[:, :, 0] - face_alb_f32[:, :, 1]

    # Hair/beard/mustache mask: low red-over-green excess compared to warm pink/peach skin, excluding bright sclera
    is_hair = (
        valid_px
        & (luma < 134.0)
        & (red_lead < 19.0)
        & ((vv >= 0.48) | (vv <= 0.26) | ((vv >= 0.34) & (vv <= 0.43)))
    )
    # Directional strand flow: vertical locks with slight radial splay in beard, horizontal sweep in mustache
    dx_c = uu - 0.50
    splay_u = uu - 0.22 * dx_c * np.clip((vv - 0.52) / 0.42, 0.0, 1.0)
    v_strands = (
        0.50 * _value_noise_2d(res, res, 18, 210, seed=5101)
        + 0.32 * _value_noise_2d(res, res, 36, 420, seed=5102)
        + 0.18 * np.sin(2.0 * math.pi * (165.0 * splay_u + 1.8 * _value_noise_2d(res, res, 14, 24, seed=5103)))
    )
    # Mustache outward sweep (v in 0.50..0.64)
    m_weight = np.exp(-np.square((vv - 0.575) / 0.065)) * np.exp(-np.square(dx_c / 0.24))
    h_strands = (
        0.55 * _value_noise_2d(res, res, 160, 26, seed=5104)
        + 0.45 * np.sin(2.0 * math.pi * (115.0 * (vv + 0.30 * np.abs(dx_c))))
    )
    strands = (1.0 - m_weight) * v_strands + m_weight * h_strands

    # Soft feather on hair mask
    hw = is_hair.astype(np.float32)
    for _ in range(2):
        hw = 0.25 * (
            np.roll(hw, 1, axis=0) + np.roll(hw, -1, axis=0) + np.roll(hw, 1, axis=1) + np.roll(hw, -1, axis=1)
        )

    # Shift olive-clay beard toward natural dark umber/charcoal hair locks with +/-14% strand contrast
    strand_gain = 1.0 + 0.15 * strands * hw
    face_alb_f32[:, :, 0] = np.clip(face_alb_f32[:, :, 0] * strand_gain, 14.0, 252.0)
    face_alb_f32[:, :, 1] = np.clip(face_alb_f32[:, :, 1] * (1.0 - 0.05 * hw) * strand_gain, 12.0, 252.0)
    face_alb_f32[:, :, 2] = np.clip(face_alb_f32[:, :, 2] * (1.0 - 0.03 * hw) * strand_gain, 12.0, 252.0)
    face_orm_f32[:, :, 0] = np.clip(face_orm_f32[:, :, 0] - 28.0 * np.maximum(0.0, -strands) * hw, 58.0, 252.0)
    face_orm_f32[:, :, 1] = np.clip(face_orm_f32[:, :, 1] + 22.0 * hw, 32.0, 238.0)

    import glb_compact as _gc

    pores = 0.6 * _value_noise_2d(res, res, 240, 240, seed=5105) + 0.4 * _value_noise_2d(res, res, 440, 440, seed=5106)
    base_luma = _gc.linear_rec709_luminance(np.clip(face_alb_f32, 0.0, 255.0) / 255.0).astype(np.float32)
    height_map = base_luma + 0.095 * strands * hw + 0.018 * pores * (1.0 - hw)
    return _sobel_normal(height_map, strength=2.6)


def _upgrade_body_vneck_and_hardware(
    doc,
    bin_bytes,
    src_mat,
    pos,
    uv0,
    body_sub_faces,
    h_lo,
    h_span,
    h_center,
    front_sign,
    face_alb_f32,
    valid_px,
    body_albedo,
    body_orm,
):
    """Weather flat pastel-pink V-neck cutout with 3D sub-beard/collar AO and add brass hardware specular."""
    bh, bw = body_albedo.shape[:2]
    if bh < 64 or bw < 64:
        return 0, 0

    alb = body_albedo.astype(np.float32).copy()
    orm = body_orm.astype(np.float32).copy()
    if orm.shape[:2] != (bh, bw):
        orm = np.asarray(
            Image.fromarray(np.clip(orm, 0, 255).astype(np.uint8)).resize((bw, bh), Image.Resampling.BILINEAR),
            dtype=np.float32,
        )

    # Sample weathered forehead/cheek skin tone from hero_face atlas so neck matches face seamlessly
    f_res = face_alb_f32.shape[0]
    y0_s, y1_s = int(0.18 * f_res), int(0.32 * f_res)
    x0_s, x1_s = int(0.30 * f_res), int(0.70 * f_res)
    sub_f = face_alb_f32[y0_s:y1_s, x0_s:x1_s]
    sub_v = valid_px[y0_s:y1_s, x0_s:x1_s]
    if np.any(sub_v):
        face_skin_med = np.median(sub_f[sub_v], axis=0).astype(np.float32)
    else:
        face_skin_med = np.array([156.0, 122.0, 110.0], dtype=np.float32)

    p0 = pos[body_sub_faces[:, 0]]
    p1 = pos[body_sub_faces[:, 1]]
    p2 = pos[body_sub_faces[:, 2]]
    tc = (p0 + p1 + p2) / 3.0
    tn = np.cross(p1 - p0, p2 - p0)
    tn /= np.maximum(np.linalg.norm(tn, axis=1, keepdims=True), 1e-12)

    # 1. Seamless V-neck & throat skin weathering + soft sub-beard/collar AO across ALL neck UV islands
    # Collect every body triangle in the neck/upper-chest band (no per-triangle color skipping, plus 10px UV gutter
    # dilation so xatlas UV chart seams never leave pink cracks or sawtooth edges).
    in_neck_zone = (
        (tc[:, 1] >= h_lo[1] - 0.55 * h_span[1])
        & (tc[:, 1] <= h_lo[1] + 0.50 * h_span[1])
        & (np.abs(tc[:, 0] - h_center[0]) <= 0.48 * h_span[0])
    )
    beard_zone = (
        (pos[:, 1] >= h_lo[1] - 0.02 * h_span[1])
        & (pos[:, 1] <= h_lo[1] + 0.36 * h_span[1])
        & (np.abs(pos[:, 0] - h_center[0]) <= 0.28 * h_span[0])
        & ((front_sign * (pos[:, 2] - h_center[2])) >= 0.08 * h_span[2])
    )
    beard_pts = pos[beard_zone]
    if len(beard_pts) > 400:
        beard_pts = beard_pts[:: max(1, len(beard_pts) // 400)]

    neck_tris = body_sub_faces[np.flatnonzero(in_neck_zone)]
    neck_px_touched = 0
    brass_px_touched = 0
    if len(neck_tris) > 0:
        collar_pts_list = []
        for tri in neck_tris:
            uv_t = uv0[tri]
            cx_px = int(np.clip(round(float(uv_t[:, 0].mean()) * (bw - 1)), 0, bw - 1))
            cy_px = int(np.clip(round(float(uv_t[:, 1].mean()) * (bh - 1)), 0, bh - 1))
            c_rgb = alb[cy_px, cx_px]
            c_luma = 0.2126 * float(c_rgb[0]) + 0.7152 * float(c_rgb[1]) + 0.0722 * float(c_rgb[2])
            if c_luma < 92.0:
                collar_pts_list.append(pos[tri].mean(axis=0))
        collar_pts = np.asarray(collar_pts_list, dtype=np.float64) if collar_pts_list else np.zeros((0, 3))
        if len(collar_pts) > 400:
            collar_pts = collar_pts[:: max(1, len(collar_pts) // 400)]

        neck_uverts = np.unique(neck_tris.ravel())
        v_ao = {}
        diag_h = max(float(h_span[1]), 1e-4)
        for vi in neck_uverts:
            pt = pos[int(vi)]
            ao_b = 0.88
            if len(beard_pts) > 0:
                d_b = float(np.min(np.linalg.norm(beard_pts - pt[np.newaxis, :], axis=1))) / diag_h
                # Gentle, realistic cast shadow beneath overhanging chin beard (0.52..0.88, never pitch-dark)
                ao_b = min(ao_b, 0.52 + 0.36 * min(1.0, d_b / 0.22))
            ao_c = 0.90
            if len(collar_pts) > 0:
                d_c = float(np.min(np.linalg.norm(collar_pts - pt[np.newaxis, :], axis=1))) / diag_h
                ao_c = 0.58 + 0.32 * min(1.0, d_c / 0.12)
            v_ao[int(vi)] = float(np.clip(min(ao_b, ao_c), 0.52, 0.88))

        neck_mask = np.zeros((bh, bw), dtype=bool)
        neck_ao_map = np.full((bh, bw), 0.74, dtype=np.float32)
        for tri in neck_tris:
            i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
            x0, y0 = float(uv0[i0, 0]) * (bw - 1), float(uv0[i0, 1]) * (bh - 1)
            x1, y1 = float(uv0[i1, 0]) * (bw - 1), float(uv0[i1, 1]) * (bh - 1)
            x2, y2 = float(uv0[i2, 0]) * (bw - 1), float(uv0[i2, 1]) * (bh - 1)
            # Skip abnormal wrap-around triangles spanning wide across the atlas
            if (max(x0, x1, x2) - min(x0, x1, x2)) > 0.25 * bw or (max(y0, y1, y2) - min(y0, y1, y2)) > 0.25 * bh:
                continue
            xmin = max(0, int(math.floor(min(x0, x1, x2))) - 2)
            xmax = min(bw - 1, int(math.ceil(max(x0, x1, x2))) + 2)
            ymin = max(0, int(math.floor(min(y0, y1, y2))) - 2)
            ymax = min(bh - 1, int(math.ceil(max(y0, y1, y2))) + 2)
            if xmax < xmin or ymax < ymin:
                continue
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-8:
                continue
            xs = np.arange(xmin, xmax + 1, dtype=np.float32)[np.newaxis, :]
            ys = np.arange(ymin, ymax + 1, dtype=np.float32)[:, np.newaxis]
            w0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
            w1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -0.15) & (w1 >= -0.15) & (w2 >= -0.15)
            if not np.any(inside):
                continue
            cw0 = np.clip(w0, 0.0, 1.0)
            cw1 = np.clip(w1, 0.0, 1.0)
            cw2 = np.clip(w2, 0.0, 1.0)
            wsum = np.maximum(cw0 + cw1 + cw2, 1e-6)
            ao_interp = (cw0 * v_ao[i0] + cw1 * v_ao[i1] + cw2 * v_ao[i2]) / wsum
            sub_m = neck_mask[ymin : ymax + 1, xmin : xmax + 1]
            sub_a = neck_ao_map[ymin : ymax + 1, xmin : xmax + 1]
            sub_a[inside] = np.where(sub_m[inside], 0.5 * (sub_a[inside] + ao_interp[inside]), ao_interp[inside])
            sub_m[inside] = True

        # Dilate neck_mask & neck_ao_map 10 pixels into xatlas UV gutters so zero pink seam cracks ever appear
        if np.any(neck_mask):
            for _ in range(10):
                for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    sh_m = np.roll(np.roll(neck_mask, dy, axis=0), dx, axis=1)
                    grow = (~neck_mask) & sh_m
                    if np.any(grow):
                        neck_ao_map[grow] = np.roll(np.roll(neck_ao_map, dy, axis=0), dx, axis=1)[grow]
                        neck_mask[grow] = True

            ys_n, xs_n = np.nonzero(neck_mask)
            ny0, ny1 = max(0, int(ys_n.min()) - 4), min(bh, int(ys_n.max()) + 5)
            nx0, nx1 = max(0, int(xs_n.min()) - 4), min(bw, int(xs_n.max()) + 5)
            sub_alb = alb[ny0:ny1, nx0:nx1]
            sub_orm = orm[ny0:ny1, nx0:nx1]
            sub_m = neck_mask[ny0:ny1, nx0:nx1]
            sub_ao = neck_ao_map[ny0:ny1, nx0:nx1]
            # Smooth continuous soft-weight on skin chromaticity (R - G) so skin-to-leather border blends seamlessly
            rg_diff = sub_alb[:, :, 0] - sub_alb[:, :, 1]
            skin_w = np.clip((rg_diff - 6.0) / 14.0, 0.0, 1.0) * np.clip((sub_alb[:, :, 0] - 92.0) / 36.0, 0.0, 1.0)
            skin_w *= sub_m.astype(np.float32)
            # Smooth AO field across UV patch to eliminate triangle-edge banding
            for _ in range(4):
                sub_ao = 0.20 * (
                    sub_ao
                    + np.roll(sub_ao, 1, axis=0)
                    + np.roll(sub_ao, -1, axis=0)
                    + np.roll(sub_ao, 1, axis=1)
                    + np.roll(sub_ao, -1, axis=1)
                )
            if float(skin_w.max()) > 0.05:
                sh, sw = sub_alb.shape[:2]
                grime = (
                    0.55 * _value_noise_2d(sh, sw, max(4, sh // 18), max(4, sw // 18), 5201)
                    + 0.45 * _value_noise_2d(sh, sw, max(8, sh // 4), max(8, sw // 4), 5202)
                )
                # Warm weathered skin target matched directly to cheek/forehead median
                tgt_skin = (0.28 * sub_alb + 0.72 * face_skin_med[np.newaxis, np.newaxis, :]) * (
                    0.95 + 0.07 * grime[..., np.newaxis]
                )
                shaded_skin = np.clip(tgt_skin * sub_ao[..., np.newaxis], 45.0, 235.0)
                sw3 = skin_w[..., np.newaxis]
                sub_alb[:] = sub_alb * (1.0 - sw3) + shaded_skin * sw3
                new_ao_u8 = np.clip(sub_ao * 238.0, 96.0, 232.0)
                sub_orm[:, :, 0] = sub_orm[:, :, 0] * (1.0 - skin_w) + new_ao_u8 * skin_w
                new_r_u8 = np.clip(164.0 - 16.0 * grime, 132.0, 198.0)
                sub_orm[:, :, 1] = sub_orm[:, :, 1] * (1.0 - skin_w) + new_r_u8 * skin_w
                sub_orm[:, :, 2] = sub_orm[:, :, 2] * (1.0 - skin_w)
                neck_px_touched = int(np.sum(skin_w > 0.25))

    # 2. Subtle ORM-only metallic/roughness separation on raised chest clasp & collar studs (ZERO albedo blotches!)
    in_chest_zone = (
        (tc[:, 1] >= h_lo[1] - 1.15 * h_span[1])
        & (tc[:, 1] <= h_lo[1] + 0.10 * h_span[1])
        & (np.abs(tc[:, 0] - h_center[0]) <= 0.85 * h_span[0])
        & ((front_sign * (tc[:, 2] - h_center[2])) >= 0.02 * h_span[2])
        & ((front_sign * tn[:, 2]) >= 0.22)
    )
    chest_tris = body_sub_faces[np.flatnonzero(in_chest_zone)]
    if len(chest_tris) > 0:
        hw_mask = np.zeros((bh, bw), dtype=bool)
        for tri in chest_tris:
            i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
            x0, y0 = float(uv0[i0, 0]) * (bw - 1), float(uv0[i0, 1]) * (bh - 1)
            x1, y1 = float(uv0[i1, 0]) * (bw - 1), float(uv0[i1, 1]) * (bh - 1)
            x2, y2 = float(uv0[i2, 0]) * (bw - 1), float(uv0[i2, 1]) * (bh - 1)
            if (max(x0, x1, x2) - min(x0, x1, x2)) > 0.20 * bw or (max(y0, y1, y2) - min(y0, y1, y2)) > 0.20 * bh:
                continue
            xmin, xmax = max(0, int(math.floor(min(x0, x1, x2)))), min(bw - 1, int(math.ceil(max(x0, x1, x2))))
            ymin, ymax = max(0, int(math.floor(min(y0, y1, y2)))), min(bh - 1, int(math.ceil(max(y0, y1, y2))))
            if xmax >= xmin and ymax >= ymin:
                hw_mask[ymin : ymax + 1, xmin : xmax + 1] = True
        if np.any(hw_mask):
            ys_h, xs_h = np.nonzero(hw_mask)
            hy0, hy1 = max(0, int(ys_h.min())), min(bh, int(ys_h.max()) + 1)
            hx0, hx1 = max(0, int(xs_h.min())), min(bw, int(xs_h.max()) + 1)
            s_alb = alb[hy0:hy1, hx0:hx1]
            s_orm = orm[hy0:hy1, hx0:hx1]
            s_m = hw_mask[hy0:hy1, hx0:hx1]
            s_luma = 0.2126 * s_alb[:, :, 0] + 0.7152 * s_alb[:, :, 1] + 0.0722 * s_alb[:, :, 2]
            # Smooth ORM-only specular response on lighter olive-brass hardware (zero albedo color edits!)
            brass_w = (
                s_m.astype(np.float32)
                * np.clip((s_luma - 76.0) / 28.0, 0.0, 1.0)
                * np.clip((22.0 - np.abs((s_alb[:, :, 0] - s_alb[:, :, 1]) - 11.0)) / 14.0, 0.0, 1.0)
            )
            if float(brass_w.max()) > 0.1:
                s_orm[:, :, 1] = s_orm[:, :, 1] * (1.0 - 0.55 * brass_w) + 92.0 * (0.55 * brass_w)
                s_orm[:, :, 2] = np.maximum(s_orm[:, :, 2], 185.0 * brass_w)
                brass_px_touched = int(np.sum(brass_w > 0.35))

    # Re-encode updated body albedo, ORM, and crisp grained leather/hardware Sobel normal map
    images = doc.setdefault("images", [])
    textures = doc.setdefault("textures", [])
    src_pbr = src_mat.setdefault("pbrMetallicRoughness", {})
    if src_pbr.get("baseColorTexture") is not None:
        alb_u8 = np.clip(alb, 0.0, 255.0).astype(np.uint8)
        bv_a = _append_bytes(doc, bin_bytes, _encode_png(alb_u8))
        im_a = int(textures[int(src_pbr["baseColorTexture"]["index"])]["source"])
        images[im_a]["bufferView"] = bv_a
        images[im_a]["mimeType"] = "image/png"
        import glb_compact as _gc

        # Synthesize sharper leather-pore + hardware relief normal map on body material from linear luminance
        luma_b = _gc.linear_rec709_luminance(np.clip(alb, 0.0, 255.0) / 255.0).astype(np.float32)
        tile_g = _value_noise_2d(256, 256, 64, 64, 5301)
        reps_y = (bh + 255) // 256
        reps_x = (bw + 255) // 256
        grain_b = np.tile(tile_g, (reps_y, reps_x))[:bh, :bw]
        nrm_b = _sobel_normal(luma_b + 0.020 * grain_b, strength=3.0)
        bv_n = _append_bytes(doc, bin_bytes, _encode_png(nrm_b))
        if src_mat.get("normalTexture") is not None:
            im_n = int(textures[int(src_mat["normalTexture"]["index"])]["source"])
            images[im_n]["bufferView"] = bv_n
            images[im_n]["mimeType"] = "image/png"
        else:
            im_n = len(images)
            images.append({"bufferView": bv_n, "mimeType": "image/png", "name": "hero_body_normal"})
            tx_n = len(textures)
            textures.append({"source": im_n})
            src_mat["normalTexture"] = {"index": tx_n}
    if src_pbr.get("metallicRoughnessTexture") is not None:
        orm_u8 = np.clip(orm, 0.0, 255.0).astype(np.uint8)
        bv_o = _append_bytes(doc, bin_bytes, _encode_png(orm_u8))
        im_o = int(textures[int(src_pbr["metallicRoughnessTexture"]["index"])]["source"])
        images[im_o]["bufferView"] = bv_o
        images[im_o]["mimeType"] = "image/png"
        src_pbr["metallicFactor"] = 1.0
        src_pbr["roughnessFactor"] = 1.0

    return neck_px_touched, brass_px_touched


def _compact_subset_primitive(doc, bin_bytes, src_prim, sub_faces, override_uv0=None, material_idx=None):
    """Build a new glTF primitive from a triangle subset, compacting all attributes and morph targets."""
    src_attrs = src_prim.get("attributes") or {}
    used = np.unique(sub_faces.ravel())
    max_v = int(doc["accessors"][int(src_attrs["POSITION"])]["count"])
    remap = np.full(max_v, -1, dtype=np.int64)
    remap[used] = np.arange(len(used), dtype=np.int64)
    local_faces = remap[sub_faces]

    new_attrs = {}
    for k, acc_idx in src_attrs.items():
        if k == "TEXCOORD_0" and override_uv0 is not None:
            new_attrs["TEXCOORD_0"] = _append_accessor(
                doc,
                bin_bytes,
                np.asarray(override_uv0, dtype=np.float32),
                "VEC2",
                COMP_FLOAT,
                target=34962,
                include_minmax=True,
            )
            continue
        old_acc = doc["accessors"][int(acc_idx)]
        arr = read_accessor(doc, bin_bytes, int(acc_idx))
        sub = arr[used]
        new_attrs[k] = _append_accessor(
            doc,
            bin_bytes,
            sub,
            old_acc["type"],
            int(old_acc["componentType"]),
            target=34962,
            include_minmax=(k in ("POSITION", "TEXCOORD_0") or "min" in old_acc),
            normalized=bool(old_acc.get("normalized", False)),
        )

    use_u32 = len(used) > 65535
    idx_arr = local_faces.reshape(-1).astype(np.uint32 if use_u32 else np.uint16)
    idx_acc = _append_accessor(
        doc,
        bin_bytes,
        idx_arr,
        "SCALAR",
        COMP_UINT if use_u32 else COMP_USHORT,
        target=34963,
    )

    new_prim = {
        "attributes": new_attrs,
        "indices": idx_acc,
        "mode": int(src_prim.get("mode", 4)),
    }
    if material_idx is not None:
        new_prim["material"] = int(material_idx)
    elif "material" in src_prim:
        new_prim["material"] = int(src_prim["material"])

    if "targets" in src_prim:
        new_targets = []
        for tgt in src_prim["targets"]:
            nt = {}
            for tk, t_acc_idx in tgt.items():
                t_old = doc["accessors"][int(t_acc_idx)]
                t_arr = read_accessor(doc, bin_bytes, int(t_acc_idx))
                t_sub = t_arr[used]
                nt[tk] = _append_accessor(
                    doc,
                    bin_bytes,
                    t_sub,
                    t_old["type"],
                    int(t_old["componentType"]),
                    target=34962,
                    include_minmax=(tk == "POSITION" or "min" in t_old),
                )
            new_targets.append(nt)
        new_prim["targets"] = new_targets

    return new_prim, used


def upgrade_hero_face_detail(
    doc,
    bin_bytes,
    face_res=1024,
    iris_rgb=(88, 56, 32),
    enhance_eyes=True,
    eye_y_frac=0.585,
    eye_x_frac=0.175,
    eye_scale=1.0,
):
    """Split front-head triangles into a 1024x1024 hero_head_detail primitive with anatomical eyes."""
    meshes = doc.get("meshes") or []
    nodes = doc.get("nodes") or []
    target_m = None
    for n in nodes:
        if "skin" in n and "mesh" in n:
            target_m = int(n["mesh"])
            break
    if target_m is None:
        if not meshes:
            raise SystemExit("ANDON: GLB has no meshes for hero_face_detail")
        target_m = 0

    mesh = meshes[target_m]
    prims = mesh.get("primitives") or []
    if not prims:
        raise SystemExit("ANDON: target mesh has no primitives")
    src_prim = prims[0]
    attrs = src_prim.get("attributes") or {}
    if "POSITION" not in attrs or "TEXCOORD_0" not in attrs:
        raise SystemExit("ANDON: hero_face_detail requires POSITION and TEXCOORD_0 on primary primitive")

    pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
    uv0 = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
    if "indices" in src_prim:
        faces = read_accessor(doc, bin_bytes, int(src_prim["indices"])).reshape((-1, 3)).astype(np.int64)
    else:
        faces = np.arange(len(pos), dtype=np.int64).reshape((-1, 3))

    head_v_mask = _find_head_vertices(doc, bin_bytes, src_prim, pos)
    head_pts = pos[head_v_mask]
    if len(head_pts) < 16:
        raise SystemExit("ANDON: insufficient head vertices detected for hero_face_detail")

    h_lo = head_pts.min(axis=0)
    h_hi = head_pts.max(axis=0)
    h_center = 0.5 * (h_lo + h_hi)
    h_span = np.maximum(h_hi - h_lo, 1e-4)

    p0, p1, p2 = pos[faces[:, 0]], pos[faces[:, 1]], pos[faces[:, 2]]
    tri_nrm = np.cross(p1 - p0, p2 - p0)
    tri_nrm /= np.maximum(np.linalg.norm(tri_nrm, axis=1, keepdims=True), 1e-12)
    tri_cen = (p0 + p1 + p2) / 3.0

    # Determine whether character faces +Z or -Z:
    # 1. On full-body bipeds, toes always project forward relative to ankles.
    # 2. Fall back to head/nose extremum only on head-only busts.
    y_all_min, y_all_max = float(pos[:, 1].min()), float(pos[:, 1].max())
    y_all_span = max(y_all_max - y_all_min, 1e-4)
    feet_pts = pos[pos[:, 1] <= y_all_min + 0.06 * y_all_span]
    ankle_pts = pos[
        (pos[:, 1] >= y_all_min + 0.08 * y_all_span)
        & (pos[:, 1] <= y_all_min + 0.15 * y_all_span)
    ]
    if y_all_span > 2.2 * float(h_span[1]) and len(feet_pts) >= 16 and len(ankle_pts) >= 16:
        toe_dz = float(feet_pts[:, 2].mean()) - float(ankle_pts[:, 2].mean())
        front_sign = 1.0 if toe_dz >= 0.0 else -1.0
    else:
        mid_head = head_pts[
            (head_pts[:, 1] >= h_lo[1] + 0.30 * h_span[1]) & (head_pts[:, 1] <= h_lo[1] + 0.72 * h_span[1])
        ]
        if len(mid_head) >= 8:
            z_mid_box = 0.5 * (float(mid_head[:, 2].min()) + float(mid_head[:, 2].max()))
            z_med = float(np.median(mid_head[:, 2]))
            front_sign = 1.0 if z_mid_box >= z_med else -1.0
        else:
            front_sign = 1.0

    # Smooth downward chin-beard voxel-drip spikes in welded 3D lockstep before primitive split
    pos_smoothed, beard_drips_smoothed = _smooth_chin_beard_drips(
        pos, faces, head_v_mask, h_lo, h_span, h_center, front_sign
    )
    if beard_drips_smoothed > 0:
        pos = pos_smoothed
        pos_acc_idx = int(attrs["POSITION"])
        pos_f32 = pos.astype(np.float32)
        bv_p = _append_bytes(doc, bin_bytes, np.ascontiguousarray(pos_f32).tobytes(), target=34962)
        doc["accessors"][pos_acc_idx]["bufferView"] = bv_p
        doc["accessors"][pos_acc_idx]["byteOffset"] = 0
        doc["accessors"][pos_acc_idx]["min"] = [float(v) for v in pos_f32.min(axis=0)]
        doc["accessors"][pos_acc_idx]["max"] = [float(v) for v in pos_f32.max(axis=0)]
        p0, p1, p2 = pos[faces[:, 0]], pos[faces[:, 1]], pos[faces[:, 2]]
        tri_nrm = np.cross(p1 - p0, p2 - p0)
        tri_nrm /= np.maximum(np.linalg.norm(tri_nrm, axis=1, keepdims=True), 1e-12)
        tri_cen = (p0 + p1 + p2) / 3.0

    cand_head = (
        head_v_mask[faces[:, 0]]
        & head_v_mask[faces[:, 1]]
        & head_v_mask[faces[:, 2]]
        & (tri_cen[:, 1] >= h_lo[1] + 0.14 * h_span[1])
        & (tri_cen[:, 1] <= h_hi[1] - 0.06 * h_span[1])
        & ((front_sign * (tri_cen[:, 2] - h_center[2])) >= 0.02 * h_span[2])
        & ((front_sign * tri_nrm[:, 2]) >= 0.18)
        & ((tri_cen[:, 1] >= h_lo[1] + 0.42 * h_span[1]) | (tri_nrm[:, 1] >= -0.50))
    )
    # Front-most depth envelope check so recessed throat triangles behind an overhanging beard
    # remain in body_prim with their own UVs instead of colliding in orthographic XY projection.
    cand_idx = np.flatnonzero(cand_head)
    if len(cand_idx) >= 12:
        gn = 48
        gx = np.clip(
            ((tri_cen[cand_idx, 0] - h_lo[0]) / float(h_span[0]) * (gn - 1)).astype(np.int64),
            0,
            gn - 1,
        )
        gy = np.clip(
            ((tri_cen[cand_idx, 1] - h_lo[1]) / float(h_span[1]) * (gn - 1)).astype(np.int64),
            0,
            gn - 1,
        )
        gz = (front_sign * tri_cen[cand_idx, 2]).astype(np.float64)
        z_env = np.full((gn, gn), -1e30, dtype=np.float64)
        np.maximum.at(z_env, (gy, gx), gz)
        # 3x3 max pooling so slanted cheeks/nose sides aren't clipped by adjacent peak cell
        z_pad = np.pad(z_env, 1, mode="edge")
        z_pool = z_env.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                z_pool = np.maximum(z_pool, z_pad[1 + dy : 1 + dy + gn, 1 + dx : 1 + dx + gn])
        keep_front = gz >= (z_pool[gy, gx] - 0.14 * float(h_span[2]))
        tri_in_head = np.zeros(len(faces), dtype=bool)
        tri_in_head[cand_idx[keep_front]] = True
    else:
        tri_in_head = cand_head
    face_tri_idx = np.flatnonzero(tri_in_head)
    body_tri_idx = np.flatnonzero(~tri_in_head)
    if len(face_tri_idx) < 12 or len(body_tri_idx) < 12:
        raise SystemExit(
            f"ANDON: invalid front-face split (face_tris={len(face_tri_idx)}, body_tris={len(body_tri_idx)})"
        )

    face_sub_faces = faces[face_tri_idx]
    body_sub_faces = faces[body_tri_idx]
    face_used = np.unique(face_sub_faces.ravel())
    face_pts = pos[face_used]
    face_orig_uvs = uv0[face_used]

    # Front-orthographic / gentle cylindrical unwrap into [0.06, 0.94]^2 (glTF UV: v=0 top, v=1 bottom)
    f_lo = face_pts.min(axis=0)
    f_hi = face_pts.max(axis=0)
    f_span = np.maximum(f_hi - f_lo, 1e-4)
    # Using front view: character's right (-X) on left of image or (+X) on right so u increases left-to-right
    x_proj = front_sign * (face_pts[:, 0] - 0.5 * (f_lo[0] + f_hi[0]))
    x_half = max(0.5 * float(f_span[0]), 1e-4)
    u_new = 0.50 + 0.44 * np.clip(x_proj / x_half, -1.0, 1.0)
    v_new = 0.94 - 0.88 * np.clip((face_pts[:, 1] - f_lo[1]) / float(f_span[1]), 0.0, 1.0)
    face_new_uvs = np.stack([u_new, v_new], axis=-1).astype(np.float32)

    remap_f = np.full(len(pos), -1, dtype=np.int64)
    remap_f[face_used] = np.arange(len(face_used), dtype=np.int64)
    local_face_tris = remap_f[face_sub_faces]

    mats = doc.setdefault("materials", [])
    src_mat = mats[int(src_prim.get("material", 0))] if mats else {}
    src_pbr = src_mat.get("pbrMetallicRoughness") or {}
    body_albedo = _decode_tex_rgb(doc, bin_bytes, src_pbr.get("baseColorTexture"))
    body_orm = _decode_tex_rgb(doc, bin_bytes, src_pbr.get("metallicRoughnessTexture"), default_rgb=(220, 165, 0))

    res = int(face_res)
    face_depths = (front_sign * face_pts[:, 2]).astype(np.float32)
    face_alb_f32, face_orm_f32, valid_px = _rasterize_body_uv_onto_face_atlas(
        face_new_uvs, face_orig_uvs, face_depths, local_face_tris, body_albedo, body_orm, res=res
    )
    # Enforce dielectric skin PBR on face ORM (metallic = 0, uncrushed AO)
    face_orm_f32[:, :, 0] = np.clip(72.0 + 0.72 * face_orm_f32[:, :, 0], 70.0, 252.0)
    face_orm_f32[:, :, 1] = np.clip(face_orm_f32[:, :, 1], 115.0, 225.0)
    face_orm_f32[:, :, 2] = 0.0

    # Anatomical eye landmarks on the front-face UV layout:
    eye_y_world = float(h_lo[1] + float(eye_y_frac) * h_span[1])
    eye_v_uv = float(0.94 - 0.88 * np.clip((eye_y_world - f_lo[1]) / float(f_span[1]), 0.0, 1.0))
    eye_du = 0.44 * min(0.42, (float(eye_x_frac) * float(h_span[0])) / x_half)
    eye_centers_uv = [(0.50 - eye_du, eye_v_uv), (0.50 + eye_du, eye_v_uv)]
    eye_rx_uv = float(eye_scale) * 0.44 * min(0.135, (0.056 * float(h_span[0])) / x_half)

    if enhance_eyes:
        _composite_anatomical_eyes(
            face_alb_f32,
            face_orm_f32,
            valid_px,
            eye_centers_uv,
            eye_rx_uv=eye_rx_uv,
            iris_rgb=iris_rgb,
        )

    # Also shade any lower-chin/neck pink skin pixels captured at the bottom margin of face_alb_f32 (vv > 0.70)
    # so the face_prim-to-body_prim border beneath the beard has zero pastel-pink seam teeth.
    y_cut = int(0.70 * res)
    bot_alb = face_alb_f32[y_cut:, :]
    bot_orm = face_orm_f32[y_cut:, :]
    bot_val = valid_px[y_cut:, :]
    bot_rg = bot_alb[:, :, 0] - bot_alb[:, :, 1]
    bot_skin_w = (
        bot_val.astype(np.float32)
        * np.clip((bot_rg - 7.0) / 12.0, 0.0, 1.0)
        * np.clip((bot_alb[:, :, 0] - 96.0) / 34.0, 0.0, 1.0)
    )
    if float(bot_skin_w.max()) > 0.05:
        y0_fs, y1_fs = int(0.18 * res), int(0.32 * res)
        x0_fs, x1_fs = int(0.30 * res), int(0.70 * res)
        sv_f = valid_px[y0_fs:y1_fs, x0_fs:x1_fs]
        f_med = (
            np.median(face_alb_f32[y0_fs:y1_fs, x0_fs:x1_fs][sv_f], axis=0).astype(np.float32)
            if np.any(sv_f)
            else np.array([156.0, 122.0, 110.0], dtype=np.float32)
        )
        # Re-dilate shaded tone into bottom UV gutter so mipmaps never pull pastel pink
        bot_all_rg = bot_alb[:, :, 0] - bot_alb[:, :, 1]
        bot_any_pink = np.clip((bot_all_rg - 7.0) / 12.0, 0.0, 1.0) * np.clip((bot_alb[:, :, 0] - 96.0) / 34.0, 0.0, 1.0)
        shaded_bot = np.clip((0.28 * bot_alb + 0.72 * f_med[np.newaxis, np.newaxis, :]) * 0.54, 42.0, 220.0)
        bw3 = bot_any_pink[..., np.newaxis]
        bot_alb[:] = bot_alb * (1.0 - bw3) + shaded_bot * bw3
        bot_orm[:, :, 0] = bot_orm[:, :, 0] * (1.0 - bot_any_pink) + 128.0 * bot_any_pink

    face_nrm_u8 = _enhance_beard_strands_and_face_height(face_alb_f32, face_orm_f32, valid_px)
    face_alb_u8 = np.clip(face_alb_f32, 0.0, 255.0).astype(np.uint8)
    face_orm_u8 = np.clip(face_orm_f32, 0.0, 255.0).astype(np.uint8)

    neck_px, brass_px = (0, 0)
    if mats:
        neck_px, brass_px = _upgrade_body_vneck_and_hardware(
            doc,
            bin_bytes,
            mats[int(src_prim.get("material", 0))],
            pos,
            uv0,
            body_sub_faces,
            h_lo,
            h_span,
            h_center,
            front_sign,
            face_alb_f32,
            valid_px,
            body_albedo,
            body_orm,
        )

    images = doc.setdefault("images", [])
    textures = doc.setdefault("textures", [])

    def _embed_tex(arr_u8, tag):
        bv = _append_bytes(doc, bin_bytes, _encode_png(arr_u8))
        im_i = len(images)
        images.append({"bufferView": bv, "mimeType": "image/png", "name": f"hero_face_{tag}"})
        tx_i = len(textures)
        textures.append({"source": im_i})
        return tx_i

    alb_tx = _embed_tex(face_alb_u8, "albedo")
    orm_tx = _embed_tex(face_orm_u8, "orm")
    nrm_tx = _embed_tex(face_nrm_u8, "normal")

    face_mat_idx = len(mats)
    mats.append(
        {
            "name": "hero_head_detail_mat",
            "alphaMode": "OPAQUE",
            "doubleSided": False,
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": alb_tx},
                "metallicFactor": 0.0,
                "roughnessFactor": 1.0,
                "metallicRoughnessTexture": {"index": orm_tx},
            },
            "occlusionTexture": {"index": orm_tx},
            "normalTexture": {"index": nrm_tx},
        }
    )

    body_prim, body_used = _compact_subset_primitive(doc, bin_bytes, src_prim, body_sub_faces)
    face_prim, _f_used = _compact_subset_primitive(
        doc,
        bin_bytes,
        src_prim,
        face_sub_faces,
        override_uv0=face_new_uvs,
        material_idx=face_mat_idx,
    )
    mesh["primitives"] = [body_prim, face_prim] + list(prims[1:])

    return {
        "face_resolution": res,
        "body_verts": int(len(body_used)),
        "face_verts": int(len(face_used)),
        "body_tris": int(len(body_sub_faces)),
        "face_tris": int(len(face_sub_faces)),
        "face_material_index": int(face_mat_idx),
        "eye_centers_uv": [[round(u, 4), round(v, 4)] for u, v in eye_centers_uv],
        "enhance_eyes": bool(enhance_eyes),
        "beard_drips_smoothed": int(beard_drips_smoothed),
        "vneck_ao_texels": int(neck_px),
        "brass_hardware_texels": int(brass_px),
    }


def _parse_rgb(spec):
    parts = [int(x.strip()) for x in str(spec).split(",")]
    if len(parts) != 3 or any(v < 0 or v > 255 for v in parts):
        raise SystemExit(f"ANDON: --iris-rgb expects R,G,B in 0..255, got {spec!r}")
    return (parts[0], parts[1], parts[2])


def build_arg_parser():
    ap = argparse.ArgumentParser(
        description="Split front-head triangles into a 1024x1024 hero_head_detail primitive with anatomical eyes."
    )
    ap.add_argument("--glb", required=True, help="Input hero_face_hands GLB path.")
    ap.add_argument("--out", required=True, help="Output upgraded GLB path.")
    ap.add_argument("--face-res", type=int, default=1024, help="Dedicated face texture resolution (default: 1024).")
    ap.add_argument("--iris-rgb", default="88,56,32", help="Iris base sRGB color R,G,B (default: 88,56,32).")
    ap.add_argument("--eye-y-frac", type=float, default=0.56, help="Eye vertical fraction of head height (default: 0.56).")
    ap.add_argument("--eye-x-frac", type=float, default=0.195, help="Half interpupillary fraction of head width (default: 0.195).")
    ap.add_argument("--eye-scale", type=float, default=1.0, help="Eye radius scale multiplier (default: 1.0).")
    ap.add_argument("--no-eye-composite", action="store_true", help="Skip anatomical iris/sclera compositing.")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    return ap


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    if args.face_res < 256 or args.face_res > 4096:
        raise SystemExit(f"ANDON: --face-res {args.face_res} outside [256, 4096]")
    iris_rgb = _parse_rgb(args.iris_rgb)
    doc, bin_bytes = read_glb(args.glb)
    receipt = upgrade_hero_face_detail(
        doc,
        bin_bytes,
        face_res=args.face_res,
        iris_rgb=iris_rgb,
        enhance_eyes=not args.no_eye_composite,
        eye_y_frac=args.eye_y_frac,
        eye_x_frac=args.eye_x_frac,
        eye_scale=args.eye_scale,
    )
    import glb_compact as _gc

    doc, bin_bytes, gc_stats = _gc.compact_glb_bin(doc, bin_bytes)
    receipt["bin_compaction"] = gc_stats
    write_glb(args.out, doc, bin_bytes)
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")
    print("HERO FACE DETAIL OK: " + json.dumps(receipt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
