"""Hermetic GLB gate for posed-as-rest rigged characters (no bpy).

Reads raw glTF 2.0 GLB bytes with struct + json + numpy and checks:
  1. Skin retention: skins non-empty and every skinned primitive keeps
     JOINTS_0 and WEIGHTS_0.
  2. Per-vertex L2 displacement (when max_angle_deg > 0.5): matching vertex
     counts and max displacement >= max(1e-3 * bbox_diag_in, 1e-4).
  3. Target joint world transform delta (when max_angle_deg > 0.5): at least
     one target joint (or any skin joint when requested_targets is omitted)
     moves by rotation >= 0.5 * max_angle_deg degrees OR translation
     >= 1e-3 * bbox_diag_in.
  4. Rest-bind matrix identity: for every joint k in skins[0],
     max(|G_out[joint_node[k]] @ IBM_out[k] - I_4|) <= 1e-4.

Usage:
  python tools/_glb_pose_check.py --in-glb rest.glb --out-glb posed.glb
      [--target-bone arm_r] [--max-angle-deg 35.0] [--json-out receipt.json]
"""

import argparse
import json
import math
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

POSE_ACTIVE_DEG_MIN = 0.5
IBM_IDENTITY_TOL = 1e-4


def _read_glb(path):
    glb_path = Path(path)
    if not glb_path.is_file():
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig input GLB not found: {glb_path}"
        )
    raw = glb_path.read_bytes()
    if len(raw) < 12:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig truncated GLB header: {glb_path}"
        )
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig invalid glTF 2.0 GLB: {glb_path}"
        )
    end = min(total_len, len(raw))
    offset = 12
    json_chunk = None
    bin_chunk = b""
    while offset + 8 <= end:
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + chunk_len > end:
            raise SystemExit(
                f"ANDON: pose_rig --keep-rig truncated GLB chunk: {glb_path}"
            )
        payload = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            json_chunk = payload
        elif chunk_type == CHUNK_BIN:
            bin_chunk = payload
    if json_chunk is None:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig GLB missing JSON chunk: {glb_path}"
        )
    try:
        doc = json.loads(json_chunk.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig invalid JSON chunk in {glb_path}: {exc}"
        ) from exc
    if not isinstance(doc, dict):
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig JSON root must be an object: {glb_path}"
        )
    return doc, bin_chunk


def _read_accessor(doc, bin_bytes, accessor_idx, label):
    accessors = doc.get("accessors") or []
    buffer_views = doc.get("bufferViews") or []
    if accessor_idx < 0 or accessor_idx >= len(accessors):
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig accessor {accessor_idx} out of range ({label})"
        )
    acc = accessors[accessor_idx]
    bv_idx = acc.get("bufferView")
    if bv_idx is None or bv_idx < 0 or bv_idx >= len(buffer_views):
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig accessor {accessor_idx} missing bufferView ({label})"
        )
    bv = buffer_views[bv_idx]
    comp_type = acc.get("componentType")
    acc_type = acc.get("type")
    if comp_type not in COMP_DTYPES or acc_type not in TYPE_COUNTS:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig unsupported accessor format ({label})"
        )
    dtype = COMP_DTYPES[comp_type]
    n_comp = TYPE_COUNTS[acc_type]
    count = int(acc.get("count", 0))
    elem_bytes = dtype.itemsize * n_comp
    stride = int(bv.get("byteStride") or elem_bytes)
    if stride < elem_bytes:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig invalid byteStride {stride} ({label})"
        )
    base = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    if count == 0:
        return np.zeros((0, n_comp), dtype=dtype)
    end = base + (count - 1) * stride + elem_bytes
    if end > len(bin_bytes):
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig accessor {accessor_idx} past BIN end ({label})"
        )
    if stride == elem_bytes:
        arr = np.frombuffer(bin_bytes, dtype=dtype, count=count * n_comp, offset=base)
        return arr.reshape((count, n_comp)).copy()
    out = np.empty((count, n_comp), dtype=dtype)
    for idx in range(count):
        off = base + idx * stride
        out[idx] = np.frombuffer(bin_bytes, dtype=dtype, count=n_comp, offset=off)
    return out


def _node_local_matrix(node):
    if "matrix" in node and len(node["matrix"]) == 16:
        return np.asarray(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
    t = np.asarray(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
    q = np.asarray(node.get("rotation", (0.0, 0.0, 0.0, 1.0)), dtype=np.float64)
    s = np.asarray(node.get("scale", (1.0, 1.0, 1.0)), dtype=np.float64)
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm > 1e-12:
        x, y, z, w = x / norm, y / norm, z / norm, w / norm
    else:
        x, y, z, w = 0.0, 0.0, 0.0, 1.0
    rot = np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )
    mat = np.eye(4, dtype=np.float64)
    mat[:3, :3] = rot * s[np.newaxis, :]
    mat[:3, 3] = t
    return mat


def _world_matrices(doc, label):
    nodes = doc.get("nodes") or []
    parent_of = {}
    for idx, node in enumerate(nodes):
        for child in node.get("children") or []:
            parent_of[int(child)] = idx

    world = [None] * len(nodes)

    def resolve(node_idx, visiting):
        if world[node_idx] is not None:
            return world[node_idx]
        if node_idx in visiting:
            raise SystemExit(
                f"ANDON: pose_rig --keep-rig node cycle at {node_idx} ({label})"
            )
        visiting.add(node_idx)
        local = _node_local_matrix(nodes[node_idx])
        parent = parent_of.get(node_idx)
        wmat = local if parent is None else resolve(parent, visiting) @ local
        visiting.remove(node_idx)
        world[node_idx] = wmat
        return wmat

    for idx in range(len(nodes)):
        resolve(idx, set())
    return world


def _rotation_delta_deg(mat_a, mat_b):
    ra = mat_a[:3, :3]
    rb = mat_b[:3, :3]
    na = np.linalg.norm(ra, axis=0)
    nb = np.linalg.norm(rb, axis=0)
    if np.any(na < 1e-12) or np.any(nb < 1e-12):
        return 0.0
    ua = ra / na[np.newaxis, :]
    ub = rb / nb[np.newaxis, :]
    rel = ua.T @ ub
    trace = float(np.trace(rel))
    cos_theta = float(np.clip(0.5 * (trace - 1.0), -1.0, 1.0))
    return math.degrees(math.acos(cos_theta))


def _check_skin_retention(doc, bin_bytes, label):
    skins = doc.get("skins") or []
    if len(skins) < 1:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig skin dropped (len(skins) == 0) in {label}"
        )
    meshes = doc.get("meshes") or []
    skinned_nodes = [
        node for node in (doc.get("nodes") or []) if "skin" in node and "mesh" in node
    ]
    if not skinned_nodes:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig no skinned mesh nodes in {label}"
        )

    all_positions = []
    prim_count = 0
    for node in skinned_nodes:
        mesh_idx = int(node["mesh"])
        if mesh_idx < 0 or mesh_idx >= len(meshes):
            raise SystemExit(
                f"ANDON: pose_rig --keep-rig mesh index {mesh_idx} out of range ({label})"
            )
        prims = meshes[mesh_idx].get("primitives") or []
        for p_idx, prim in enumerate(prims):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                raise SystemExit(
                    f"ANDON: pose_rig --keep-rig missing POSITION on mesh {mesh_idx} prim {p_idx} ({label})"
                )
            if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                raise SystemExit(
                    f"ANDON: pose_rig --keep-rig missing JOINTS_0/WEIGHTS_0 on mesh {mesh_idx} prim {p_idx} ({label})"
                )
            pos = _read_accessor(doc, bin_bytes, int(attrs["POSITION"]), label).astype(np.float64)
            _read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"]), label)
            _read_accessor(doc, bin_bytes, int(attrs["WEIGHTS_0"]), label)
            all_positions.append(pos)
            prim_count += 1

    if prim_count == 0:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig zero skinned primitives in {label}"
        )
    verts = np.vstack(all_positions) if all_positions else np.zeros((0, 3), dtype=np.float64)
    return verts, prim_count


def _parse_skin_ibms(doc, bin_bytes, label):
    skin = (doc.get("skins") or [{}])[0]
    joints = [int(j) for j in (skin.get("joints") or [])]
    if not joints:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig skins[0].joints is empty in {label}"
        )
    ibm_acc = skin.get("inverseBindMatrices")
    if ibm_acc is None:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig skins[0] missing inverseBindMatrices in {label}"
        )
    raw = _read_accessor(doc, bin_bytes, int(ibm_acc), label).astype(np.float64)
    if len(raw) != len(joints):
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig inverseBindMatrices count {len(raw)} != joints count {len(joints)} ({label})"
        )
    ibms = [raw[idx].reshape((4, 4), order="F") for idx in range(len(joints))]
    return joints, ibms


def check_posed_rig_glb(in_glb, out_glb, requested_targets=None, max_angle_deg=0.0):
    """Enforce posed-as-rest rigged GLB invariants; raise SystemExit('ANDON: ...') on failure."""
    in_doc, in_bin = _read_glb(in_glb)
    out_doc, out_bin = _read_glb(out_glb)

    # Clause 1: skin retention on output (and read input positions)
    v_out, out_prim_count = _check_skin_retention(out_doc, out_bin, str(out_glb))
    v_in, _in_prim_count = _check_skin_retention(in_doc, in_bin, str(in_glb))

    # Clause 4: rest-bind matrix identity on output skins[0]
    out_world = _world_matrices(out_doc, str(out_glb))
    out_joints, out_ibms = _parse_skin_ibms(out_doc, out_bin, str(out_glb))
    eye4 = np.eye(4, dtype=np.float64)
    max_ibm_err = 0.0
    worst_joint_name = ""
    out_nodes = out_doc.get("nodes") or []
    for k, node_idx in enumerate(out_joints):
        if node_idx < 0 or node_idx >= len(out_world):
            raise SystemExit(
                f"ANDON: pose_rig --keep-rig joint node {node_idx} out of range in {out_glb}"
            )
        prod = out_world[node_idx] @ out_ibms[k]
        err = float(np.max(np.abs(prod - eye4)))
        if err > max_ibm_err:
            max_ibm_err = err
            worst_joint_name = str(out_nodes[node_idx].get("name", f"node_{node_idx}"))
    if max_ibm_err > IBM_IDENTITY_TOL:
        raise SystemExit(
            "ANDON: pose_rig --keep-rig G_out @ IBM_out drifted from I_4 "
            f"(max_err={max_ibm_err:.6e} > {IBM_IDENTITY_TOL:.6e} at joint {worst_joint_name})"
        )

    angle_f = float(max_angle_deg)
    bbox_diag_in = 0.0
    if len(v_in) > 0:
        bbox_diag_in = float(np.linalg.norm(v_in.max(axis=0) - v_in.min(axis=0)))

    receipt = {
        "in_glb": str(in_glb),
        "out_glb": str(out_glb),
        "max_angle_deg": angle_f,
        "pose_active_checked": angle_f > POSE_ACTIVE_DEG_MIN,
        "skinned_primitives_out": int(out_prim_count),
        "skin_joints_out": int(len(out_joints)),
        "vertex_count_in": int(len(v_in)),
        "vertex_count_out": int(len(v_out)),
        "bbox_diag_in": round(bbox_diag_in, 6),
        "max_ibm_identity_err": float(max_ibm_err),
        "max_vertex_disp": None,
        "vertex_disp_threshold": None,
        "max_target_rot_deg": None,
        "max_target_trans": None,
        "targets_checked": [],
    }

    if angle_f <= POSE_ACTIVE_DEG_MIN:
        return receipt

    # Clause 2: per-vertex L2 displacement (with <= 2% glTF seam-split tolerance)
    if len(v_in) == 0:
        raise SystemExit(
            "ANDON: pose_rig --keep-rig empty vertex buffer in input GLB"
        )
    count_delta_frac = abs(len(v_out) - len(v_in)) / float(len(v_in))
    if len(v_out) != len(v_in):
        if count_delta_frac > 0.02:
            raise SystemExit(
                f"ANDON: pose_rig --keep-rig vertex count mismatch ({len(v_in)} in vs {len(v_out)} out, delta={count_delta_frac:.4f} > 0.02)"
            )
        try:
            from scipy.spatial import cKDTree

            dists, _ = cKDTree(v_in).query(v_out)
            max_disp = float(np.max(dists))
            disp_mode = "kd_nearest_seam_split"
        except ImportError:
            step = max(1, len(v_out) // 2048)
            sample = v_out[::step]
            max_disp = 0.0
            for idx_s in range(0, len(sample), 64):
                chunk = sample[idx_s : idx_s + 64]
                diff = chunk[:, np.newaxis, :] - v_in[np.newaxis, :, :]
                d2 = np.sum(diff * diff, axis=2)
                max_disp = max(max_disp, float(np.sqrt(np.max(np.min(d2, axis=1)))))
            disp_mode = "numpy_sample_seam_split"
    else:
        disps = np.linalg.norm(v_out - v_in, axis=1)
        max_disp = float(np.max(disps))
        disp_mode = "exact_index"
    disp_thresh = max(1e-3 * bbox_diag_in, 1e-4)
    receipt["displacement_mode"] = disp_mode
    receipt["max_vertex_disp"] = round(max_disp, 6)
    receipt["vertex_disp_threshold"] = round(disp_thresh, 6)
    if max_disp < disp_thresh:
        raise SystemExit(
            "ANDON: pose_rig --keep-rig max vertex displacement "
            f"{max_disp:.6e} < threshold {disp_thresh:.6e}"
        )

    # Clause 3: target joint world transform delta
    in_world = _world_matrices(in_doc, str(in_glb))
    in_joints, _in_ibms = _parse_skin_ibms(in_doc, in_bin, str(in_glb))
    in_nodes = in_doc.get("nodes") or []

    in_by_name = {}
    for node_idx in in_joints:
        name = in_nodes[node_idx].get("name")
        if name:
            in_by_name[str(name)] = node_idx
    out_by_name = {}
    for node_idx in out_joints:
        name = out_nodes[node_idx].get("name")
        if name:
            out_by_name[str(name)] = node_idx

    targets = [str(t) for t in (requested_targets or []) if str(t)]
    pairs = []
    if targets:
        for tname in targets:
            if tname in in_by_name and tname in out_by_name:
                pairs.append((tname, in_by_name[tname], out_by_name[tname]))
    else:
        for k, out_idx in enumerate(out_joints):
            out_name = str(out_nodes[out_idx].get("name", f"joint_{k}"))
            if out_name in in_by_name:
                pairs.append((out_name, in_by_name[out_name], out_idx))
            elif k < len(in_joints):
                pairs.append((out_name, in_joints[k], out_idx))

    if not pairs:
        raise SystemExit(
            f"ANDON: pose_rig --keep-rig no matching target joints found for {targets}"
        )

    rot_thresh_deg = 0.5 * angle_f
    trans_thresh = 1e-3 * bbox_diag_in
    max_rot_deg = 0.0
    max_trans = 0.0
    checked_names = []
    for name, in_idx, out_idx in pairs:
        g_in = in_world[in_idx]
        g_out = out_world[out_idx]
        r_deg = _rotation_delta_deg(g_in, g_out)
        t_dist = float(np.linalg.norm(g_out[:3, 3] - g_in[:3, 3]))
        max_rot_deg = max(max_rot_deg, r_deg)
        max_trans = max(max_trans, t_dist)
        checked_names.append(name)

    receipt["max_target_rot_deg"] = round(max_rot_deg, 6)
    receipt["max_target_trans"] = round(max_trans, 6)
    receipt["targets_checked"] = checked_names

    if max_rot_deg < rot_thresh_deg and max_trans < trans_thresh:
        raise SystemExit(
            "ANDON: pose_rig --keep-rig target joint delta below threshold "
            f"(max_rot_deg={max_rot_deg:.4f} < {rot_thresh_deg:.4f}, "
            f"max_trans={max_trans:.6e} < {trans_thresh:.6e})"
        )
    return receipt


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Check posed-as-rest rigged GLB skin retention, motion, and IBM identity."
    )
    parser.add_argument("--in-glb", required=True, help="Rest/input rigged GLB path.")
    parser.add_argument("--out-glb", required=True, help="Posed/output rigged GLB path.")
    parser.add_argument(
        "--target-bone",
        action="append",
        default=[],
        help="Target joint name to check (repeatable).",
    )
    parser.add_argument(
        "--max-angle-deg",
        type=float,
        default=0.0,
        help="Maximum requested pose angle in degrees (default: 0.0).",
    )
    parser.add_argument("--json-out", default=None, help="Optional JSON receipt path.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    receipt = check_posed_rig_glb(
        args.in_glb,
        args.out_glb,
        requested_targets=args.target_bone or None,
        max_angle_deg=args.max_angle_deg,
    )
    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")
    print(
        "GLB POSE CHECK OK: "
        f"joints={receipt['skin_joints_out']} "
        f"max_ibm_err={receipt['max_ibm_identity_err']:.3e} "
        f"max_disp={receipt['max_vertex_disp']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
