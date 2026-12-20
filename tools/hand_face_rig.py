"""Pure-Python GLB post-pass and gate for 30-phalange hands, face nodes, and morph targets.

Uses struct + json + numpy + stdlib only.
Zero bpy, zero trimesh, zero nvdiffrast.
Writes glTF 2.0 GLB files with JSON chunks padded by 0x20 and BIN chunks padded by 0x00.

Usage:
  python tools/hand_face_rig.py --glb in.glb [--out out.glb]
      [--apply-face-rig] [--check-only] [--json-out receipt.json]
"""

import argparse
import json
import struct
from pathlib import Path

import numpy as np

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

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")
FACE_NODE_NAMES = ("jaw", "socket_eye_l", "socket_eye_r")
MORPH_TARGET_NAMES = ("blink_l", "blink_r", "jaw_open", "smile", "frown", "brow_up")

PHALANGE_NAMES_STD = tuple(
    f"{finger}_{seg}_{side}"
    for side in ("l", "r")
    for finger in FINGER_NAMES
    for seg in (1, 2, 3)
)
PHALANGE_NAMES_FACET = tuple(
    f"finger_{side}_{finger}_{seg}"
    for side in ("l", "r")
    for finger in FINGER_NAMES
    for seg in (0, 1, 2)
)


def _pad4(data, pad_byte):
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def read_glb(path, check_padding=True):
    """Read a glTF 2.0 GLB into (doc_dict, bin_bytearray, padding_report)."""
    glb_path = Path(path)
    if not glb_path.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {glb_path}")
    raw = glb_path.read_bytes()
    if len(raw) < 12:
        raise SystemExit(f"ANDON: truncated GLB header: {glb_path}")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        raise SystemExit(f"ANDON: invalid glTF 2.0 GLB: {glb_path}")
    if total_len > len(raw):
        raise SystemExit(f"ANDON: GLB header length {total_len} exceeds file size {len(raw)}")

    offset = 12
    json_chunk = None
    bin_chunk = b""
    has_bin = False
    while offset < total_len:
        if offset + 8 > total_len:
            raise SystemExit(f"ANDON: truncated GLB chunk header at offset {offset}")
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + chunk_len > total_len:
            raise SystemExit(f"ANDON: truncated GLB chunk body at offset {offset}")
        payload = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            json_chunk = payload
        elif chunk_type == CHUNK_BIN:
            bin_chunk = payload
            has_bin = True

    if json_chunk is None:
        raise SystemExit(f"ANDON: GLB missing JSON chunk: {glb_path}")
    if check_padding:
        if len(json_chunk) % 4 != 0:
            raise SystemExit(f"ANDON: JSON chunk length {len(json_chunk)} is not 4-byte aligned")
        if has_bin and len(bin_chunk) % 4 != 0:
            raise SystemExit(f"ANDON: BIN chunk length {len(bin_chunk)} is not 4-byte aligned")
        j_stripped = json_chunk.rstrip(b" ")
        trailing_json = json_chunk[len(j_stripped) :]
        if trailing_json and not all(b == 0x20 for b in trailing_json):
            raise SystemExit("ANDON: JSON chunk trailing padding must be 0x20 spaces")

    try:
        doc = json.loads(json_chunk.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"ANDON: invalid JSON chunk in {glb_path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise SystemExit(f"ANDON: GLB JSON root must be an object: {glb_path}")

    pad_info = {
        "json_bytes": len(json_chunk),
        "json_aligned_4": len(json_chunk) % 4 == 0,
        "bin_bytes": len(bin_chunk),
        "bin_aligned_4": len(bin_chunk) % 4 == 0,
    }
    return doc, bytearray(bin_chunk), pad_info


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
    bv_off = int(bv.get("byteOffset", 0))
    bv_len = int(bv.get("byteLength", 0))
    acc_off = int(acc.get("byteOffset", 0))
    if bv_off < 0 or bv_len < 0 or bv_off + bv_len > len(bin_bytes):
        raise SystemExit(f"ANDON: bufferView {bv_idx} extends past BIN length")
    if acc_off < 0:
        raise SystemExit(f"ANDON: negative byteOffset on accessor {accessor_idx}")
    base = bv_off + acc_off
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


def _find_head_node(doc):
    nodes = doc.get("nodes") or []
    for idx, node in enumerate(nodes):
        if node.get("name") == "head":
            return idx
    for idx, node in enumerate(nodes):
        name = str(node.get("name", ""))
        if name == "mixamorig:Head" or name.lower() == "head":
            return idx
    raise SystemExit("ANDON: head node is absent from GLB")


def _find_target_mesh_and_prim(doc):
    meshes = doc.get("meshes") or []
    nodes = doc.get("nodes") or []
    # Prefer the first skinned mesh with POSITION
    for node in nodes:
        if "skin" in node and "mesh" in node:
            m_idx = int(node["mesh"])
            prims = meshes[m_idx].get("primitives") or []
            for p_idx, prim in enumerate(prims):
                if "POSITION" in (prim.get("attributes") or {}):
                    return m_idx, p_idx
    # Fallback to first mesh with POSITION
    for m_idx, mesh in enumerate(meshes):
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            if "POSITION" in (prim.get("attributes") or {}):
                return m_idx, p_idx
    raise SystemExit("ANDON: GLB contains no mesh primitive with POSITION attribute")


def check_30_phalanges(doc, bin_bytes):
    """Gate all 30 finger phalanges for presence and nonzero skin weight on >= 1 vertex."""
    nodes = doc.get("nodes") or []
    skins = doc.get("skins") or []
    if not skins:
        raise SystemExit("ANDON: GLB has no skins for 30-phalange hand gate")

    joint_names_present = set()
    for skin in skins:
        for j_node in skin.get("joints") or []:
            if 0 <= int(j_node) < len(nodes):
                joint_names_present.add(str(nodes[int(j_node)].get("name", "")))

    std_hits = sum(1 for name in PHALANGE_NAMES_STD if name in joint_names_present)
    facet_hits = sum(1 for name in PHALANGE_NAMES_FACET if name in joint_names_present)
    if std_hits >= facet_hits:
        convention = "standard"
        required = PHALANGE_NAMES_STD
    else:
        convention = "facet"
        required = PHALANGE_NAMES_FACET

    missing = [name for name in required if name not in joint_names_present]
    if missing:
        raise SystemExit(
            f"ANDON: missing {len(missing)} finger phalanges ({convention} naming): {missing[:6]}"
        )

    weighted_counts = {name: 0 for name in required}
    meshes = doc.get("meshes") or []
    for node in nodes:
        if "skin" not in node or "mesh" not in node:
            continue
        skin = skins[int(node["skin"])]
        skin_joints = skin.get("joints") or []
        mesh = meshes[int(node["mesh"])]
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                continue
            j_arr = read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"]))
            w_arr = read_accessor(doc, bin_bytes, int(attrs["WEIGHTS_0"])).astype(np.float64)
            if j_arr.shape != w_arr.shape:
                raise SystemExit("ANDON: JOINTS_0 and WEIGHTS_0 shape mismatch")
            nz_mask = w_arr > 1e-6
            if not np.any(nz_mask):
                continue
            active_slots = np.unique(j_arr[nz_mask])
            for slot in active_slots:
                s_idx = int(slot)
                if 0 <= s_idx < len(skin_joints):
                    j_node = int(skin_joints[s_idx])
                    if 0 <= j_node < len(nodes):
                        j_name = str(nodes[j_node].get("name", ""))
                        if j_name in weighted_counts:
                            weighted_counts[j_name] += int(np.sum((j_arr == slot) & nz_mask))

    zero_weight = [name for name in required if weighted_counts[name] < 1]
    if zero_weight:
        raise SystemExit(
            f"ANDON: {len(zero_weight)} finger phalanges have zero skin weight: {zero_weight[:6]}"
        )

    return {
        "convention": convention,
        "phalange_count": len(required),
        "weighted_count": len(required) - len(zero_weight),
    }


def _compute_morph_deltas(positions, head_mask=None):
    """Build 6 localized nonzero FLOAT VEC3 morph delta arrays relative to head AABB."""
    pts = positions.astype(np.float64)
    n_verts = len(pts)
    if head_mask is not None and np.any(head_mask):
        ref_pts = pts[head_mask]
        active_indices = np.nonzero(head_mask)[0]
    else:
        ref_pts = pts
        active_indices = np.arange(n_verts, dtype=np.int64)

    lo = ref_pts.min(axis=0)
    hi = ref_pts.max(axis=0)
    center = 0.5 * (lo + hi)
    size = np.maximum(hi - lo, 1e-3)
    w, h, d = float(size[0]), float(size[1]), float(size[2])
    front_sign = 1.0

    def _gauss_delta(target_pt, sigma, disp_vec):
        deltas = np.zeros((n_verts, 3), dtype=np.float32)
        sub = pts[active_indices]
        diff = (sub - target_pt[np.newaxis, :]) / np.maximum(sigma, 1e-4)[np.newaxis, :]
        dist2 = np.sum(diff * diff, axis=1)
        weights = np.exp(-0.5 * dist2)
        if float(weights.max()) < 1e-4:
            # Guarantee nonzero localized delta even on coarse synthetic meshes
            nearest = int(np.argmin(dist2))
            weights[nearest] = 1.0
        deltas[active_indices] = (weights[:, np.newaxis] * disp_vec[np.newaxis, :]).astype(np.float32)
        return deltas

    eye_y = float(lo[1] + 0.62 * h)
    brow_y = float(lo[1] + 0.78 * h)
    mouth_y = float(lo[1] + 0.28 * h)
    jaw_y = float(lo[1] + 0.12 * h)
    front_z = float(center[2] + front_sign * 0.42 * d)
    eye_dx = 0.22 * w
    mouth_dx = 0.20 * w
    sigma_eye = np.array([0.16 * w, 0.14 * h, 0.35 * d], dtype=np.float64)
    sigma_jaw = np.array([0.36 * w, 0.22 * h, 0.45 * d], dtype=np.float64)
    sigma_mouth = np.array([0.28 * w, 0.16 * h, 0.40 * d], dtype=np.float64)
    sigma_brow = np.array([0.32 * w, 0.14 * h, 0.40 * d], dtype=np.float64)

    blink_l = _gauss_delta(
        np.array([center[0] + eye_dx, eye_y, front_z], dtype=np.float64),
        sigma_eye,
        np.array([0.0, -0.06 * h, 0.0], dtype=np.float64),
    )
    blink_r = _gauss_delta(
        np.array([center[0] - eye_dx, eye_y, front_z], dtype=np.float64),
        sigma_eye,
        np.array([0.0, -0.06 * h, 0.0], dtype=np.float64),
    )
    jaw_open = _gauss_delta(
        np.array([center[0], jaw_y, front_z], dtype=np.float64),
        sigma_jaw,
        np.array([0.0, -0.14 * h, -0.04 * d], dtype=np.float64),
    )
    smile_l = _gauss_delta(
        np.array([center[0] + mouth_dx, mouth_y, front_z], dtype=np.float64),
        sigma_mouth,
        np.array([0.03 * w, 0.06 * h, 0.02 * d], dtype=np.float64),
    )
    smile_r = _gauss_delta(
        np.array([center[0] - mouth_dx, mouth_y, front_z], dtype=np.float64),
        sigma_mouth,
        np.array([-0.03 * w, 0.06 * h, 0.02 * d], dtype=np.float64),
    )
    smile = smile_l + smile_r
    frown = -0.85 * smile
    brow_up = _gauss_delta(
        np.array([center[0], brow_y, front_z], dtype=np.float64),
        sigma_brow,
        np.array([0.0, 0.07 * h, 0.01 * d], dtype=np.float64),
    )

    return {
        "blink_l": blink_l,
        "blink_r": blink_r,
        "jaw_open": jaw_open,
        "smile": smile.astype(np.float32),
        "frown": frown.astype(np.float32),
        "brow_up": brow_up,
    }


def _decode_weights_float(doc, bin_bytes, w_acc_idx):
    w_acc = doc["accessors"][int(w_acc_idx)]
    w_arr = read_accessor(doc, bin_bytes, int(w_acc_idx)).astype(np.float64)
    comp = int(w_acc.get("componentType", 0))
    if comp == COMP_UBYTE:
        return w_arr / 255.0
    if comp == COMP_USHORT:
        return w_arr / 65535.0
    return w_arr


def _phalange_triples(convention):
    out = []
    for side in ("l", "r"):
        for finger in FINGER_NAMES:
            if convention == "facet":
                out.append((
                    f"finger_{side}_{finger}_0",
                    f"finger_{side}_{finger}_1",
                    f"finger_{side}_{finger}_2",
                ))
            else:
                out.append((
                    f"{finger}_1_{side}",
                    f"{finger}_2_{side}",
                    f"{finger}_3_{side}",
                ))
    return out


def repair_distal_tip_weights(doc, bin_bytes):
    """Transfer outermost 35% of middle-phalange vertices to unweighted distal tips."""
    nodes = doc.get("nodes") or []
    skins = doc.get("skins") or []
    if not skins:
        return []

    joint_names_present = set()
    for skin in skins:
        for j_node in skin.get("joints") or []:
            if 0 <= int(j_node) < len(nodes):
                joint_names_present.add(str(nodes[int(j_node)].get("name", "")))
    std_hits = sum(1 for name in PHALANGE_NAMES_STD if name in joint_names_present)
    facet_hits = sum(1 for name in PHALANGE_NAMES_FACET if name in joint_names_present)
    convention = "standard" if std_hits >= facet_hits else "facet"
    triples = _phalange_triples(convention)

    repairs = []
    meshes = doc.get("meshes") or []
    for node in nodes:
        if "skin" not in node or "mesh" not in node:
            continue
        skin = skins[int(node["skin"])]
        skin_joints = skin.get("joints") or []
        slot_by_name = {}
        for slot, j_node in enumerate(skin_joints):
            if 0 <= int(j_node) < len(nodes):
                slot_by_name[str(nodes[int(j_node)].get("name", ""))] = int(slot)
        mesh = meshes[int(node["mesh"])]
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                continue
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            j_acc_idx = int(attrs["JOINTS_0"])
            j_comp = int(doc["accessors"][j_acc_idx].get("componentType", COMP_USHORT))
            j_arr = read_accessor(doc, bin_bytes, j_acc_idx).copy()
            w_arr = _decode_weights_float(doc, bin_bytes, int(attrs["WEIGHTS_0"]))
            if j_arr.shape != w_arr.shape or len(pos) != len(j_arr):
                continue
            nz_mask = w_arr > 1e-6
            mesh_center = pos.mean(axis=0) if len(pos) > 0 else np.zeros(3, dtype=np.float64)
            changed = False

            for prox_name, mid_name, tip_name in triples:
                if mid_name not in slot_by_name or tip_name not in slot_by_name:
                    continue
                mid_slot = slot_by_name[mid_name]
                tip_slot = slot_by_name[tip_name]
                tip_hits = int(np.sum((j_arr == tip_slot) & nz_mask))
                if tip_hits > 0:
                    continue
                mid_mask_2d = (j_arr == mid_slot) & nz_mask
                mid_vert_mask = np.any(mid_mask_2d, axis=1)
                mid_vert_indices = np.nonzero(mid_vert_mask)[0]
                if len(mid_vert_indices) < 8:
                    continue
                mid_pts = pos[mid_vert_indices]
                mid_center = mid_pts.mean(axis=0)

                axis = None
                if prox_name in slot_by_name:
                    prox_slot = slot_by_name[prox_name]
                    prox_vert_mask = np.any((j_arr == prox_slot) & nz_mask, axis=1)
                    if np.any(prox_vert_mask):
                        diff = mid_center - pos[prox_vert_mask].mean(axis=0)
                        nrm = float(np.linalg.norm(diff))
                        if nrm > 1e-8:
                            axis = diff / nrm
                if axis is None:
                    centered = mid_pts - mid_center
                    cov = centered.T @ centered
                    eigvals, eigvecs = np.linalg.eigh(cov)
                    cand = eigvecs[:, int(np.argmax(eigvals))]
                    if float(np.dot(cand, mid_center - mesh_center)) < 0.0:
                        cand = -cand
                    nrm = float(np.linalg.norm(cand))
                    axis = cand / nrm if nrm > 1e-8 else np.array([1.0, 0.0, 0.0], dtype=np.float64)

                proj = (mid_pts - mid_center) @ axis
                cutoff = float(np.percentile(proj, 65.0))
                sel_verts = mid_vert_indices[proj >= cutoff]
                transferred = 0
                for vi in sel_verts:
                    hits = np.nonzero(mid_mask_2d[vi])[0]
                    for lane in hits:
                        j_arr[vi, lane] = tip_slot
                        transferred += 1
                if transferred > 0:
                    changed = True
                    repairs.append({
                        "mesh": int(node["mesh"]),
                        "prim": int(p_idx),
                        "mid_joint": mid_name,
                        "tip_joint": tip_name,
                        "vertices_transferred": int(len(sel_verts)),
                        "slots_reassigned": int(transferred),
                    })

            if changed:
                new_j_acc = _append_accessor(
                    doc, bin_bytes, j_arr, "VEC4", j_comp, target=34962, include_minmax=False
                )
                attrs["JOINTS_0"] = new_j_acc
    return repairs


def _head_vertex_mask(doc, bin_bytes, prim, head_node_idx):
    attrs = prim.get("attributes") or {}
    if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
        return None
    skins = doc.get("skins") or []
    head_slots = set()
    for skin in skins:
        for slot, j_node in enumerate(skin.get("joints") or []):
            if int(j_node) == int(head_node_idx):
                head_slots.add(slot)
    if not head_slots:
        return None
    j_arr = read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"]))
    w_arr = _decode_weights_float(doc, bin_bytes, int(attrs["WEIGHTS_0"]))
    mask = np.zeros(len(j_arr), dtype=bool)
    for slot in head_slots:
        mask |= np.any((j_arr == slot) & (w_arr > 0.05), axis=1)
    return mask if np.any(mask) else None


def apply_face_rig(doc, bin_bytes):
    """Append missing jaw/eye sockets under head and 6 glTF 2.0 morph targets."""
    head_idx = _find_head_node(doc)
    nodes = doc.setdefault("nodes", [])
    head_node = nodes[head_idx]
    children = head_node.setdefault("children", [])

    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}
    appended_nodes = []
    default_offsets = {
        "jaw": [0.0, -0.05, 0.04],
        "socket_eye_l": [0.035, 0.04, 0.08],
        "socket_eye_r": [-0.035, 0.04, 0.08],
    }
    for fname in FACE_NODE_NAMES:
        if fname in nodes_by_name:
            f_idx = nodes_by_name[fname]
        else:
            f_idx = len(nodes)
            nodes.append(
                {
                    "name": fname,
                    "translation": default_offsets[fname],
                    "extras": {"charter_face_node": True},
                }
            )
            nodes_by_name[fname] = f_idx
            appended_nodes.append(fname)
        if f_idx not in children:
            children.append(f_idx)

    m_idx, p_idx = _find_target_mesh_and_prim(doc)
    mesh = doc["meshes"][m_idx]
    prim = mesh["primitives"][p_idx]
    pos = read_accessor(doc, bin_bytes, int(prim["attributes"]["POSITION"]))
    h_mask = _head_vertex_mask(doc, bin_bytes, prim, head_idx)
    deltas_map = _compute_morph_deltas(pos, head_mask=h_mask)

    targets = []
    for tname in MORPH_TARGET_NAMES:
        arr = deltas_map[tname]
        if not np.all(np.isfinite(arr)):
            raise SystemExit(f"ANDON: non-finite morph delta generated for {tname}")
        acc_idx = _append_accessor(
            doc, bin_bytes, arr, "VEC3", COMP_FLOAT, target=34962, include_minmax=True
        )
        targets.append({"POSITION": acc_idx})

    prim["targets"] = targets
    mesh["weights"] = [0.0 for _ in MORPH_TARGET_NAMES]
    extras = mesh.setdefault("extras", {})
    extras["targetNames"] = list(MORPH_TARGET_NAMES)

    return {
        "head_node_index": int(head_idx),
        "appended_face_nodes": appended_nodes,
        "morph_target_count": len(targets),
        "target_names": list(MORPH_TARGET_NAMES),
        "mesh_index": int(m_idx),
        "primitive_index": int(p_idx),
    }


def validate_face_rig(doc, bin_bytes):
    """Validate jaw/eye sockets under head and 6 nonzero finite FLOAT VEC3 morph targets."""
    head_idx = _find_head_node(doc)
    nodes = doc.get("nodes") or []
    head_children = set(nodes[head_idx].get("children") or [])
    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}

    missing_nodes = []
    unparented = []
    for fname in FACE_NODE_NAMES:
        if fname not in nodes_by_name:
            missing_nodes.append(fname)
        elif nodes_by_name[fname] not in head_children:
            unparented.append(fname)
    if missing_nodes:
        raise SystemExit(f"ANDON: missing required face nodes: {missing_nodes}")
    if unparented:
        raise SystemExit(f"ANDON: face nodes not parented under head: {unparented}")

    m_idx, p_idx = _find_target_mesh_and_prim(doc)
    mesh = doc["meshes"][m_idx]
    prim = mesh["primitives"][p_idx]
    targets = prim.get("targets") or []
    if len(targets) != len(MORPH_TARGET_NAMES):
        raise SystemExit(
            f"ANDON: expected {len(MORPH_TARGET_NAMES)} morph targets, found {len(targets)}"
        )
    weights = mesh.get("weights") or []
    if len(weights) != len(MORPH_TARGET_NAMES):
        raise SystemExit(
            f"ANDON: mesh.weights length {len(weights)} != {len(MORPH_TARGET_NAMES)}"
        )
    target_names = (mesh.get("extras") or {}).get("targetNames") or []
    if list(target_names) != list(MORPH_TARGET_NAMES):
        raise SystemExit(
            f"ANDON: mesh.extras.targetNames mismatch: {target_names!r}"
        )

    pos_count = int(doc["accessors"][int(prim["attributes"]["POSITION"])]["count"])
    target_stats = {}
    for idx, tname in enumerate(MORPH_TARGET_NAMES):
        t_obj = targets[idx]
        if "POSITION" not in t_obj:
            raise SystemExit(f"ANDON: morph target {tname!r} missing POSITION accessor")
        acc_idx = int(t_obj["POSITION"])
        acc = doc["accessors"][acc_idx]
        if acc.get("componentType") != COMP_FLOAT or acc.get("type") != "VEC3":
            raise SystemExit(f"ANDON: morph target {tname!r} must be FLOAT VEC3")
        if int(acc.get("count", -1)) != pos_count:
            raise SystemExit(f"ANDON: morph target {tname!r} count mismatch")
        if "min" not in acc or "max" not in acc:
            raise SystemExit(f"ANDON: morph target {tname!r} missing min/max bounds")
        arr = read_accessor(doc, bin_bytes, acc_idx)
        if not np.all(np.isfinite(arr)):
            raise SystemExit(f"ANDON: morph target {tname!r} contains non-finite delta")
        max_abs = float(np.max(np.abs(arr))) if len(arr) else 0.0
        if max_abs <= 1e-7:
            raise SystemExit(f"ANDON: morph target {tname!r} has zero displacement")
        target_stats[tname] = round(max_abs, 6)

    return {
        "head_node_index": int(head_idx),
        "face_nodes": list(FACE_NODE_NAMES),
        "morph_target_count": len(targets),
        "target_max_delta": target_stats,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Gate 30-phalange hands and apply/check face nodes and 6 glTF morph targets."
    )
    parser.add_argument("--glb", required=True, help="Input rigged GLB path.")
    parser.add_argument("--out", default=None, help="Output GLB path.")
    parser.add_argument(
        "--repair-distal-tip-weights",
        action="store_true",
        help="Opt-in transfer of outermost 35%% of middle-phalange vertices to unweighted distal tips.",
    )
    parser.add_argument(
        "--apply-face-rig",
        action="store_true",
        help="Append missing jaw/eye nodes and 6 morph targets.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Run strict gates without writing an output GLB.",
    )
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt output path.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes, pad_info = read_glb(args.glb, check_padding=True)
    receipt = {
        "input_glb": str(args.glb),
        "padding_in": pad_info,
    }

    if args.repair_distal_tip_weights and not args.check_only:
        receipt["distal_tip_repairs"] = repair_distal_tip_weights(doc, bin_bytes)

    receipt["hands"] = check_30_phalanges(doc, bin_bytes)

    if args.apply_face_rig and not args.check_only:
        receipt["face_applied"] = apply_face_rig(doc, bin_bytes)

    receipt["face_check"] = validate_face_rig(doc, bin_bytes)

    if args.out and not args.check_only:
        write_glb(args.out, doc, bin_bytes)
        _, _, out_pad = read_glb(args.out, check_padding=True)
        receipt["output_glb"] = str(args.out)
        receipt["padding_out"] = out_pad

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")

    print(f"HAND FACE RIG OK: hands={receipt['hands']['convention']} morphs={receipt['face_check']['morph_target_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
