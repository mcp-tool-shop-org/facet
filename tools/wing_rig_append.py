"""Append symmetric wing bone chains and blend skin weights in a rigged GLB.

Pure Python + struct + json + numpy (no bpy import). Reads a glTF 2.0 GLB,
locates the chest joint, identifies dorsal-lateral wing candidate vertices,
appends chained wing_l_0..K-1 and wing_r_0..K-1 nodes under the chest node,
updates skins[0]["joints"] and inverseBindMatrices when present, and blends
dorsal-lateral wing weights onto the nearest wing segment with a C1 smoothstep
ramp while keeping POSITION and TEXCOORD_0 bytes untouched.

Usage:
  python tools/wing_rig_append.py --glb in_rigged.glb --out winged_rigged.glb
      [--chest-joint auto] [--segments 3] [--min-lat 0.08]
      [--min-up-offset 0.03] [--blend-falloff 0.06]
      [--dry-run] [--json-out receipt.json]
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

COMP_UNSIGNED_BYTE = 5121
COMP_UNSIGNED_SHORT = 5123
COMP_FLOAT = 5126

TYPE_COUNTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}

COMP_DTYPES = {
    COMP_UNSIGNED_BYTE: np.dtype("<u1"),
    COMP_UNSIGNED_SHORT: np.dtype("<u2"),
    COMP_FLOAT: np.dtype("<f4"),
}

AUTO_CHEST_CANDIDATES = (
    "chest",
    "spine2",
    "mixamorig:spine2",
    "spine_1",
    "spine_0",
)


def _pad4(data, pad_byte):
    rem = len(data) % 4
    if rem:
        return data + pad_byte * (4 - rem)
    return data


def read_glb(path):
    """Read and parse a glTF 2.0 GLB file into (doc_dict, bin_bytearray)."""
    glb_path = Path(path)
    if not glb_path.is_file():
        raise SystemExit(f"ANDON: input GLB not found: {glb_path}")
    raw = glb_path.read_bytes()
    if len(raw) < 12:
        raise SystemExit("ANDON: input file is too short to be a GLB header")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise SystemExit(f"ANDON: invalid GLB magic 0x{magic:08x}")
    if version != GLB_VERSION:
        raise SystemExit(f"ANDON: unsupported GLB version {version} (expected 2)")
    if total_len > len(raw):
        raise SystemExit("ANDON: truncated GLB file (header length exceeds bytes)")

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
    """Write a glTF 2.0 GLB file with 4-byte padded JSON and BIN chunks."""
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
        raise SystemExit(f"ANDON: accessor {accessor_idx} missing valid bufferView")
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


def write_accessor_inplace(doc, bin_bytes, accessor_idx, values):
    """Write a (count, n_comp) array back into an accessor's existing BIN slice."""
    base, stride, count, n_comp, dtype, elem_bytes = _accessor_layout(doc, accessor_idx)
    arr = np.asarray(values, dtype=dtype)
    if arr.shape != (count, n_comp):
        raise SystemExit(
            f"ANDON: accessor {accessor_idx} shape mismatch {arr.shape} vs {(count, n_comp)}"
        )
    if count == 0:
        return
    end = base + (count - 1) * stride + elem_bytes
    if end > len(bin_bytes):
        raise SystemExit(f"ANDON: accessor {accessor_idx} write exceeds BIN length")
    if stride == elem_bytes:
        bin_bytes[base : base + count * elem_bytes] = arr.tobytes()
        return
    for idx in range(count):
        off = base + idx * stride
        bin_bytes[off : off + elem_bytes] = arr[idx].tobytes()


def _node_local_matrix(node):
    if "matrix" in node:
        mat = np.asarray(node["matrix"], dtype=np.float64)
        if mat.shape != (16,):
            raise SystemExit("ANDON: node matrix must have 16 elements")
        return mat.reshape((4, 4)).T.copy()

    mat = np.eye(4, dtype=np.float64)
    scale = node.get("scale")
    if scale is not None:
        sx, sy, sz = float(scale[0]), float(scale[1]), float(scale[2])
        s_mat = np.diag([sx, sy, sz, 1.0])
    else:
        s_mat = np.eye(4, dtype=np.float64)

    rot = node.get("rotation")
    if rot is not None:
        x, y, z, w = float(rot[0]), float(rot[1]), float(rot[2]), float(rot[3])
        norm = (x * x + y * y + z * z + w * w) ** 0.5
        if norm > 0.0:
            x, y, z, w = x / norm, y / norm, z / norm, w / norm
        r_mat = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0.0],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0.0],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
    else:
        r_mat = np.eye(4, dtype=np.float64)

    trans = node.get("translation")
    if trans is not None:
        t_mat = np.eye(4, dtype=np.float64)
        t_mat[0, 3] = float(trans[0])
        t_mat[1, 3] = float(trans[1])
        t_mat[2, 3] = float(trans[2])
    else:
        t_mat = np.eye(4, dtype=np.float64)

    mat = t_mat @ r_mat @ s_mat
    return mat


def compute_world_matrices(nodes):
    """Compose node local transforms down the node tree to world 4x4 matrices."""
    n_nodes = len(nodes)
    locals_list = [_node_local_matrix(n) for n in nodes]
    has_parent = [False] * n_nodes
    for node in nodes:
        for child_idx in node.get("children") or []:
            if 0 <= child_idx < n_nodes:
                has_parent[child_idx] = True

    world_mats = [np.eye(4, dtype=np.float64) for _ in range(n_nodes)]
    visited = set()

    def visit(idx, parent_mat):
        if idx in visited:
            raise SystemExit(f"ANDON: cycle detected in node hierarchy at node {idx}")
        visited.add(idx)
        cur = parent_mat @ locals_list[idx]
        world_mats[idx] = cur
        for child_idx in nodes[idx].get("children") or []:
            if child_idx < 0 or child_idx >= n_nodes:
                raise SystemExit(f"ANDON: child node index out of range: {child_idx}")
            visit(child_idx, cur)

    identity = np.eye(4, dtype=np.float64)
    for idx in range(n_nodes):
        if not has_parent[idx]:
            visit(idx, identity)
    if len(visited) != n_nodes:
        raise SystemExit("ANDON: disconnected cycle detected in node hierarchy")
    return world_mats


def locate_chest_joint(nodes, joint_indices, requested):
    """Find chest joint node index within skins[0]['joints']."""
    if not joint_indices:
        raise SystemExit("ANDON: skin has no joints")
    if requested != "auto":
        for j_idx in joint_indices:
            if nodes[j_idx].get("name") == requested:
                return j_idx
        target_low = requested.lower()
        for j_idx in joint_indices:
            if (nodes[j_idx].get("name") or "").lower() == target_low:
                return j_idx
        raise SystemExit(f"ANDON: chest joint '{requested}' not found in skins[0].joints")

    for cand in AUTO_CHEST_CANDIDATES:
        for j_idx in joint_indices:
            if (nodes[j_idx].get("name") or "").lower() == cand:
                return j_idx
    names = [nodes[j].get("name", f"node_{j}") for j in joint_indices]
    raise SystemExit(
        f"ANDON: unable to auto-detect chest joint from {AUTO_CHEST_CANDIDATES}; "
        f"available joints: {names}"
    )


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mesh_node_world_map(doc, world_mats):
    mesh_mats = {}
    for n_idx, node in enumerate(doc.get("nodes") or []):
        if "mesh" in node and node["mesh"] not in mesh_mats:
            mesh_mats[int(node["mesh"])] = world_mats[n_idx]
    return mesh_mats


def _transform_points(points, mat):
    if len(points) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    ones = np.ones((len(points), 1), dtype=np.float64)
    hom = np.concatenate([points.astype(np.float64), ones], axis=1)
    return (hom @ mat.T)[:, :3]


def _collect_primitives(doc):
    meshes = doc.get("meshes") or []
    if not meshes:
        raise SystemExit("ANDON: GLB has no meshes")
    items = []
    for m_idx, mesh in enumerate(meshes):
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} missing POSITION")
            if "JOINTS_0" not in attrs:
                raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} missing JOINTS_0")
            if "WEIGHTS_0" not in attrs:
                raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} missing WEIGHTS_0")
            items.append((m_idx, p_idx, attrs))
    if not items:
        raise SystemExit("ANDON: GLB has no mesh primitives")
    return items


def _wing_joint_positions(side_pts, chest_pos, side_sign, segments, min_lat, min_up_offset):
    root = np.array(
        [
            chest_pos[0] + side_sign * min_lat,
            chest_pos[1] + min_up_offset,
            float(np.mean(side_pts[:, 2])),
        ],
        dtype=np.float64,
    )
    lat_dist = np.abs(side_pts[:, 0] - chest_pos[0])
    cutoff = float(np.percentile(lat_dist, 85.0))
    tip_mask = lat_dist >= cutoff
    tip = np.mean(side_pts[tip_mask], axis=0).astype(np.float64)
    if segments == 1:
        return [root]
    positions = []
    for i in range(segments):
        frac = float(i) / float(segments - 1)
        positions.append((1.0 - frac) * root + frac * tip)
    return positions


def _blend_vertex_weights(joints_row, weights_row, alpha, wing_palette_idx):
    accum = {}
    for j_val, w_val in zip(joints_row.tolist(), weights_row.tolist()):
        scaled = float(w_val) * (1.0 - float(alpha))
        if scaled > 0.0:
            accum[int(j_val)] = accum.get(int(j_val), 0.0) + scaled
    if alpha > 0.0:
        accum[int(wing_palette_idx)] = accum.get(int(wing_palette_idx), 0.0) + float(alpha)

    ranked = sorted(accum.items(), key=lambda pair: (-pair[1], pair[0]))[:4]
    while len(ranked) < 4:
        ranked.append((0, 0.0))

    out_j = np.array([pair[0] for pair in ranked], dtype=np.int64)
    out_w = np.array([pair[1] for pair in ranked], dtype=np.float32)
    total = float(np.sum(out_w))
    if total > 0.0:
        out_w = (out_w / total).astype(np.float32)
    else:
        out_j[:] = 0
        out_w[:] = 0.0
        out_w[0] = 1.0
    return out_j, out_w


def process_wing_rig(
    doc,
    bin_bytes,
    chest_joint="auto",
    segments=3,
    min_lat=0.08,
    min_up_offset=0.03,
    blend_falloff=0.06,
    dry_run=False,
):
    """Analyze and optionally append symmetric wing chains and skin weights."""
    if segments < 1 or segments > 6:
        raise SystemExit(f"ANDON: --segments must be in [1, 6], got {segments}")
    if min_lat < 0.0:
        raise SystemExit(f"ANDON: --min-lat must be >= 0, got {min_lat}")
    if blend_falloff <= 0.0:
        raise SystemExit(f"ANDON: --blend-falloff must be > 0, got {blend_falloff}")

    skins = doc.get("skins") or []
    if not skins:
        raise SystemExit("ANDON: GLB has no skins")
    skin = skins[0]
    joint_indices = list(skin.get("joints") or [])
    if not joint_indices:
        raise SystemExit("ANDON: skins[0] has no joints")

    nodes = doc.get("nodes") or []
    if not nodes:
        raise SystemExit("ANDON: GLB has no nodes")

    primitives = _collect_primitives(doc)
    world_mats = compute_world_matrices(nodes)
    chest_idx = locate_chest_joint(nodes, joint_indices, chest_joint)
    chest_name = nodes[chest_idx].get("name", f"node_{chest_idx}")
    chest_world_mat = world_mats[chest_idx]
    chest_pos = chest_world_mat[:3, 3].copy()

    mesh_mats = _mesh_node_world_map(doc, world_mats)
    identity = np.eye(4, dtype=np.float64)

    prim_world_pts = []
    left_pts_list = []
    right_pts_list = []
    for m_idx, _p_idx, attrs in primitives:
        pos_local = read_accessor(doc, bin_bytes, int(attrs["POSITION"]))
        if pos_local.shape[1] != 3:
            raise SystemExit("ANDON: POSITION accessor must be VEC3")
        pts_world = _transform_points(pos_local, mesh_mats.get(m_idx, identity))
        prim_world_pts.append(pts_world)
        dx = pts_world[:, 0] - chest_pos[0]
        dy = pts_world[:, 1] - chest_pos[1]
        left_mask = (dx > min_lat) & (dy > min_up_offset)
        right_mask = (dx < -min_lat) & (dy > min_up_offset)
        if np.any(left_mask):
            left_pts_list.append(pts_world[left_mask])
        if np.any(right_mask):
            right_pts_list.append(pts_world[right_mask])

    left_pts = np.concatenate(left_pts_list, axis=0) if left_pts_list else np.zeros((0, 3))
    right_pts = np.concatenate(right_pts_list, axis=0) if right_pts_list else np.zeros((0, 3))
    if len(left_pts) < 4:
        raise SystemExit(
            f"ANDON: left wing candidate count {len(left_pts)} < 4 "
            f"(min_lat={min_lat}, min_up_offset={min_up_offset})"
        )
    if len(right_pts) < 4:
        raise SystemExit(
            f"ANDON: right wing candidate count {len(right_pts)} < 4 "
            f"(min_lat={min_lat}, min_up_offset={min_up_offset})"
        )

    left_positions = _wing_joint_positions(
        left_pts, chest_pos, 1.0, segments, min_lat, min_up_offset
    )
    right_positions = _wing_joint_positions(
        right_pts, chest_pos, -1.0, segments, min_lat, min_up_offset
    )

    new_joint_count = 2 * segments
    old_joint_count = len(joint_indices)
    total_joint_count = old_joint_count + new_joint_count

    receipt = {
        "dry_run": bool(dry_run),
        "chest_joint": chest_name,
        "chest_node_index": int(chest_idx),
        "chest_world_pos": [round(float(v), 6) for v in chest_pos],
        "segments_per_side": int(segments),
        "min_lat": float(min_lat),
        "min_up_offset": float(min_up_offset),
        "blend_falloff": float(blend_falloff),
        "left_candidate_vertices": int(len(left_pts)),
        "right_candidate_vertices": int(len(right_pts)),
        "old_joint_count": int(old_joint_count),
        "new_joint_count": int(total_joint_count),
        "proposed_joints": {
            f"wing_l_{i}": [round(float(v), 6) for v in left_positions[i]]
            for i in range(segments)
        }
        | {
            f"wing_r_{i}": [round(float(v), 6) for v in right_positions[i]]
            for i in range(segments)
        },
    }

    if dry_run:
        return receipt

    # Refuse uint8 JOINTS_0 overflow before mutating document or binary payload.
    accessors = doc.get("accessors") or []
    for _m_idx, _p_idx, attrs in primitives:
        j_acc = accessors[int(attrs["JOINTS_0"])]
        if int(j_acc.get("componentType", 0)) == COMP_UNSIGNED_BYTE and total_joint_count > 256:
            raise SystemExit(
                f"ANDON: JOINTS_0 uint8 cannot address {total_joint_count} joints (> 256)"
            )

    def append_chain(prefix, positions):
        parent_idx = chest_idx
        parent_world = chest_world_mat
        chain_node_indices = []
        chain_world_mats = []
        for seg_idx, pos in enumerate(positions):
            inv_parent = np.linalg.inv(parent_world)
            local_pos_h = inv_parent @ np.array([pos[0], pos[1], pos[2], 1.0], dtype=np.float64)
            new_node = {
                "name": f"{prefix}_{seg_idx}",
                "translation": [
                    float(local_pos_h[0]),
                    float(local_pos_h[1]),
                    float(local_pos_h[2]),
                ],
            }
            new_idx = len(nodes)
            nodes.append(new_node)
            parent_children = nodes[parent_idx].setdefault("children", [])
            parent_children.append(new_idx)

            local_mat = _node_local_matrix(new_node)
            cur_world = parent_world @ local_mat
            chain_node_indices.append(new_idx)
            chain_world_mats.append(cur_world)
            parent_idx = new_idx
            parent_world = cur_world
        return chain_node_indices, chain_world_mats

    left_node_indices, left_world_mats = append_chain("wing_l", left_positions)
    right_node_indices, right_world_mats = append_chain("wing_r", right_positions)

    left_palette_start = len(joint_indices)
    joint_indices.extend(left_node_indices)
    right_palette_start = len(joint_indices)
    joint_indices.extend(right_node_indices)
    skin["joints"] = joint_indices

    new_world_mats = left_world_mats + right_world_mats
    ibm_updated = False
    if "inverseBindMatrices" in skin:
        ibm_idx = int(skin["inverseBindMatrices"])
        old_ibm = read_accessor(doc, bin_bytes, ibm_idx)
        if old_ibm.shape[1] != 16:
            raise SystemExit("ANDON: inverseBindMatrices accessor must be MAT4")
        new_rows = []
        for w_mat in new_world_mats:
            inv_mat = np.linalg.inv(w_mat)
            col_major = inv_mat.T.reshape(16).astype(np.float32)
            new_rows.append(col_major)
        combined_ibm = np.vstack([old_ibm.astype(np.float32), np.vstack(new_rows)])
        ibm_payload = combined_ibm.astype("<f4").tobytes()

        padded_len = len(_pad4(bytes(bin_bytes), b"\x00"))
        if padded_len > len(bin_bytes):
            bin_bytes.extend(b"\x00" * (padded_len - len(bin_bytes)))
        new_bv_offset = len(bin_bytes)
        bin_bytes.extend(ibm_payload)

        buffer_views = doc.setdefault("bufferViews", [])
        new_bv_idx = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": new_bv_offset,
                "byteLength": len(ibm_payload),
            }
        )
        ibm_acc = accessors[ibm_idx]
        ibm_acc["bufferView"] = new_bv_idx
        ibm_acc["byteOffset"] = 0
        ibm_acc["count"] = int(combined_ibm.shape[0])
        ibm_updated = True

    left_arr = np.asarray(left_positions, dtype=np.float64)
    right_arr = np.asarray(right_positions, dtype=np.float64)
    blended_vertices = 0

    for (_m_idx, _p_idx, attrs), pts_world in zip(primitives, prim_world_pts):
        j_acc_idx = int(attrs["JOINTS_0"])
        w_acc_idx = int(attrs["WEIGHTS_0"])
        joints_arr = read_accessor(doc, bin_bytes, j_acc_idx)
        weights_arr = read_accessor(doc, bin_bytes, w_acc_idx)
        if joints_arr.shape[1] != 4 or weights_arr.shape[1] != 4:
            raise SystemExit("ANDON: JOINTS_0 and WEIGHTS_0 must be VEC4")

        out_joints = joints_arr.copy()
        out_weights = weights_arr.astype(np.float32).copy()

        dx = pts_world[:, 0] - chest_pos[0]
        dy = pts_world[:, 1] - chest_pos[1]
        left_mask = (dx > min_lat) & (dy > min_up_offset)
        right_mask = (dx < -min_lat) & (dy > min_up_offset)

        for v_idx in np.flatnonzero(left_mask):
            lat_past = float(dx[v_idx]) - min_lat
            alpha = float(_smoothstep(0.0, blend_falloff, lat_past))
            dists = np.linalg.norm(left_arr - pts_world[v_idx], axis=1)
            seg_i = int(np.argmin(dists))
            nj, nw = _blend_vertex_weights(
                joints_arr[v_idx],
                weights_arr[v_idx],
                alpha,
                left_palette_start + seg_i,
            )
            out_joints[v_idx] = nj.astype(joints_arr.dtype)
            out_weights[v_idx] = nw
            blended_vertices += 1

        for v_idx in np.flatnonzero(right_mask):
            lat_past = float(-dx[v_idx]) - min_lat
            alpha = float(_smoothstep(0.0, blend_falloff, lat_past))
            dists = np.linalg.norm(right_arr - pts_world[v_idx], axis=1)
            seg_i = int(np.argmin(dists))
            nj, nw = _blend_vertex_weights(
                joints_arr[v_idx],
                weights_arr[v_idx],
                alpha,
                right_palette_start + seg_i,
            )
            out_joints[v_idx] = nj.astype(joints_arr.dtype)
            out_weights[v_idx] = nw
            blended_vertices += 1

        write_accessor_inplace(doc, bin_bytes, j_acc_idx, out_joints)
        write_accessor_inplace(doc, bin_bytes, w_acc_idx, out_weights)

    receipt["blended_vertices"] = int(blended_vertices)
    receipt["inverse_bind_matrices_updated"] = bool(ibm_updated)
    receipt["appended_joint_names"] = [
        f"wing_l_{i}" for i in range(segments)
    ] + [f"wing_r_{i}" for i in range(segments)]
    return receipt


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Append symmetric wing bone chains and blend skin weights in a rigged GLB."
    )
    parser.add_argument("--glb", required=True, help="Input rigged GLB path.")
    parser.add_argument("--out", required=True, help="Output winged GLB path.")
    parser.add_argument(
        "--chest-joint",
        default="auto",
        help="Chest joint name or 'auto' (default: auto).",
    )
    parser.add_argument(
        "--segments",
        type=int,
        default=3,
        help="Wing segments per side in [1, 6] (default: 3).",
    )
    parser.add_argument(
        "--min-lat",
        type=float,
        default=0.08,
        help="Minimum |X - chest_x| threshold for wing candidates (default: 0.08).",
    )
    parser.add_argument(
        "--min-up-offset",
        type=float,
        default=0.03,
        help="Minimum (Y - chest_y) offset for dorsal wing candidates (default: 0.03).",
    )
    parser.add_argument(
        "--blend-falloff",
        type=float,
        default=0.06,
        help="Lateral smoothstep blend distance past min-lat (default: 0.06).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report candidate counts and proposed joints without writing --out.",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Optional path to write JSON receipt.",
    )
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    doc, bin_bytes = read_glb(args.glb)
    receipt = process_wing_rig(
        doc,
        bin_bytes,
        chest_joint=args.chest_joint,
        segments=args.segments,
        min_lat=args.min_lat,
        min_up_offset=args.min_up_offset,
        blend_falloff=args.blend_falloff,
        dry_run=args.dry_run,
    )
    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")

    if args.dry_run:
        print(
            "WING RIG DRY-RUN OK: "
            f"left={receipt['left_candidate_vertices']} "
            f"right={receipt['right_candidate_vertices']} "
            f"joints={receipt['old_joint_count']}->{receipt['new_joint_count']}"
        )
        return 0

    write_glb(args.out, doc, bin_bytes)
    print(
        "WING RIG APPEND OK: "
        f"left={receipt['left_candidate_vertices']} "
        f"right={receipt['right_candidate_vertices']} "
        f"joints={receipt['old_joint_count']}->{receipt['new_joint_count']} "
        f"blended={receipt['blended_vertices']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
