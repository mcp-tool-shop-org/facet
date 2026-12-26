"""Pre-handoff GLB geometry, skinning, anatomy, material, and LOD gate tool.

Pure Python + struct + json + numpy (no bpy, trimesh, or nvdiffrast imports;
Pillow is imported lazily only when --require-pbr decodes embedded textures).
Reads a glTF 2.0 GLB directly and checks an orthogonal two-axis gate model:

Axis 1 - Mutually exclusive structural --archetype (12 total):
  - Existing 5: biped_cloth, biped_armored, quadruped, winged_beast, prop
  - New 7: architecture_kit, environment_prop, foliage, vehicle_ship,
    multi_limb_exotic (requires --exotic-subtype), hero_face_hands,
    wearable_modular

Axis 2 - Composable modifiers (usable on any --archetype):
  - --require-pbr: ORM metallicRoughnessTexture variance + normalTexture
  - --material-profile <csv>: opaque, alpha_cutout, glass_transmissive, emissive
  - --lod-tier {none,single,lod0_2} with optional --lod1 and --lod2 GLB paths

All refusals exit non-zero via raise SystemExit("ANDON: ...") so checks remain
active under python -O.
"""

import argparse
import io
import json
import math
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

COMP_UNSIGNED_BYTE = 5121
COMP_UNSIGNED_SHORT = 5123
COMP_UNSIGNED_INT = 5125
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
    COMP_UNSIGNED_INT: np.dtype("<u4"),
    COMP_FLOAT: np.dtype("<f4"),
}

ARCHETYPES = (
    "biped_cloth",
    "biped_armored",
    "quadruped",
    "winged_beast",
    "prop",
    "architecture_kit",
    "environment_prop",
    "foliage",
    "vehicle_ship",
    "multi_limb_exotic",
    "hero_face_hands",
    "wearable_modular",
)

CHARACTER_SCALE_ARCHETYPES = (
    "biped_cloth",
    "biped_armored",
    "quadruped",
    "winged_beast",
    "multi_limb_exotic",
    "hero_face_hands",
)

SKINNED_ARCHETYPES = (
    "biped_cloth",
    "biped_armored",
    "quadruped",
    "winged_beast",
    "multi_limb_exotic",
    "hero_face_hands",
)

EXOTIC_SUBTYPES = ("serpentine", "arachnid", "multi_arm", "floating")
MATERIAL_PROFILES = ("opaque", "alpha_cutout", "glass_transmissive", "emissive")
SURFACE_CLASSES = ("dielectric", "metal", "mixed")
LOD_TIERS = ("none", "single", "lod0_2")
MIN_INTEGRITY_TRIS = 64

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

EXT_TRANSMISSION = "KHR_materials_transmission"
MIN_GLASS_INTERIOR_VERTS = 32
CHANNEL_STD_FLOOR = 0.01
GRID_TOL = 1e-3
DEFAULT_UV2_GRID = 128
DEFAULT_MAX_OVERLAP = 0.005
DEFAULT_TEX_RES = 1024
DEFAULT_MAX_PIVOT_DIST = 0.14
DEFAULT_MAX_DC_WEIGHT_DIFF = 0.35
DEFAULT_MAX_LBS_STRETCH = 2.25
DC_WALL_RADIUS_M = 0.009
RIGID_PLATE_DOMINANT_FLOOR = 0.85
HINGE_BEND_DEG = 45.0
HINGE_JOINT_TOKENS = (
    "elbow",
    "forearm",
    "knee",
    "shin",
    "calf",
    "thigh",
    "upper_arm",
    "front_leg",
    "hind_leg",
    "rear_leg",
    "fore_leg",
    "wing",
    "tail",
    "neck",
    "spine",
    "arm",
    "leg",
)

GENERIC_BONE_RE = re.compile(r"^bone_\d+$")
LEG_CHAIN_RE = re.compile(r"^(?:leg|limb|front_leg|hind_leg|fore_leg|rear_leg)_([a-z0-9]+(?:_[lr])?)(?:_\d+)?$")
ARM_CHAIN_RE = re.compile(r"^(?:arm|upper_arm|forearm|hand)_((?:upper|lower)_[lr]|[a-z0-9]+(?:_[lr])?)(?:_\d+)?$")


def read_glb(path):
    """Read and parse a glTF 2.0 GLB file into (doc_dict, bin_bytes)."""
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
    return doc, bin_chunk


SPARSE_INDEX_DTYPES = {
    COMP_UNSIGNED_BYTE: np.dtype("<u1"),
    COMP_UNSIGNED_SHORT: np.dtype("<u2"),
    COMP_UNSIGNED_INT: np.dtype("<u4"),
}


def _read_bv_slice(buffer_views, bin_bytes, bv_idx, acc_off, count, n_comp, dtype, label):
    if bv_idx is None or int(bv_idx) < 0 or int(bv_idx) >= len(buffer_views):
        raise SystemExit(f"ANDON: {label} missing valid bufferView")
    bv = buffer_views[int(bv_idx)]
    elem_bytes = dtype.itemsize * n_comp
    stride = int(bv.get("byteStride") or elem_bytes)
    if stride < elem_bytes:
        raise SystemExit(f"ANDON: invalid byteStride {stride} < {elem_bytes} on {label}")
    bv_off = int(bv.get("byteOffset", 0))
    off = int(acc_off)
    base = bv_off + off
    if bv_off < 0 or off < 0 or base < 0:
        raise SystemExit(f"ANDON: negative byteOffset {base} on {label}")
    if count == 0:
        return np.zeros((0, n_comp), dtype=dtype)
    end = base + (count - 1) * stride + elem_bytes
    if end > len(bin_bytes):
        raise SystemExit(f"ANDON: {label} extends past BIN length")
    if stride == elem_bytes:
        arr = np.frombuffer(bin_bytes, dtype=dtype, count=count * n_comp, offset=base)
        return arr.reshape((count, n_comp)).copy()
    out = np.empty((count, n_comp), dtype=dtype)
    for idx in range(count):
        out[idx] = np.frombuffer(bin_bytes, dtype=dtype, count=n_comp, offset=base + idx * stride)
    return out


def read_accessor(doc, bin_bytes, accessor_idx):
    """Read an accessor (dense, implicit-zero, or glTF 2.0 sparse) into a (count, n_comp) numpy array."""
    accessors = doc.get("accessors") or []
    buffer_views = doc.get("bufferViews") or []
    if accessor_idx < 0 or accessor_idx >= len(accessors):
        raise SystemExit(f"ANDON: accessor index out of range: {accessor_idx}")
    acc = accessors[accessor_idx]
    comp_type = acc.get("componentType")
    acc_type = acc.get("type")
    if comp_type not in COMP_DTYPES:
        raise SystemExit(f"ANDON: unsupported componentType {comp_type}")
    if acc_type not in TYPE_COUNTS:
        raise SystemExit(f"ANDON: unsupported accessor type {acc_type}")
    dtype = COMP_DTYPES[comp_type]
    n_comp = TYPE_COUNTS[acc_type]
    count = int(acc.get("count", 0))
    if count < 0:
        raise SystemExit(f"ANDON: negative accessor count {count}")

    bv_idx = acc.get("bufferView")
    if bv_idx is None:
        out = np.zeros((count, n_comp), dtype=dtype)
    else:
        out = _read_bv_slice(
            buffer_views,
            bin_bytes,
            bv_idx,
            int(acc.get("byteOffset", 0)),
            count,
            n_comp,
            dtype,
            f"accessor {accessor_idx}",
        )

    sparse = acc.get("sparse")
    if sparse is not None:
        if not isinstance(sparse, dict):
            raise SystemExit(f"ANDON: accessor {accessor_idx} sparse must be an object")
        sp_count = int(sparse.get("count", 0))
        if sp_count < 1 or sp_count > count:
            raise SystemExit(
                f"ANDON: accessor {accessor_idx} invalid sparse.count={sp_count} (count={count})"
            )
        idx_obj = sparse.get("indices")
        val_obj = sparse.get("values")
        if not isinstance(idx_obj, dict) or not isinstance(val_obj, dict):
            raise SystemExit(f"ANDON: accessor {accessor_idx} sparse missing indices/values")
        icomp = idx_obj.get("componentType")
        if icomp not in SPARSE_INDEX_DTYPES:
            raise SystemExit(
                f"ANDON: accessor {accessor_idx} unsupported sparse index componentType {icomp}"
            )
        sp_idx = _read_bv_slice(
            buffer_views,
            bin_bytes,
            idx_obj.get("bufferView"),
            int(idx_obj.get("byteOffset", 0)),
            sp_count,
            1,
            SPARSE_INDEX_DTYPES[icomp],
            f"accessor {accessor_idx} sparse.indices",
        ).reshape(-1).astype(np.int64)
        if np.any(sp_idx < 0) or np.any(sp_idx >= count):
            raise SystemExit(f"ANDON: accessor {accessor_idx} sparse index out of range")
        if sp_count > 1 and np.any(np.diff(sp_idx) <= 0):
            raise SystemExit(
                f"ANDON: accessor {accessor_idx} sparse indices must be strictly increasing"
            )
        sp_vals = _read_bv_slice(
            buffer_views,
            bin_bytes,
            val_obj.get("bufferView"),
            int(val_obj.get("byteOffset", 0)),
            sp_count,
            n_comp,
            dtype,
            f"accessor {accessor_idx} sparse.values",
        )
        out[sp_idx] = sp_vals
    return out


def _is_col_node(node):
    name = str(node.get("name") or "")
    extras = node.get("extras") or {}
    return (
        name.endswith("_COL")
        or "_COL_" in name
        or bool(extras.get("is_collider"))
        or bool(extras.get("collision_hull"))
    )


def _collect_primitives(doc, include_col=True):
    meshes = doc.get("meshes") or []
    if not meshes:
        raise SystemExit("ANDON: GLB has no meshes")
    col_mesh_indices = set()
    if not include_col:
        for node in doc.get("nodes") or []:
            if _is_col_node(node) and "mesh" in node:
                col_mesh_indices.add(int(node["mesh"]))
    items = []
    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_mesh_indices:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            items.append((m_idx, p_idx, attrs))
    if not items:
        raise SystemExit("ANDON: GLB has no mesh primitives")
    return items


def _prim_tri_count(doc, bin_bytes, prim):
    if "indices" in prim:
        idx_acc = doc["accessors"][int(prim["indices"])]
        return int(idx_acc.get("count", 0)) // 3
    attrs = prim.get("attributes") or {}
    if "POSITION" not in attrs:
        return 0
    pos_acc = doc["accessors"][int(attrs["POSITION"])]
    return int(pos_acc.get("count", 0)) // 3


def _prim_faces(doc, bin_bytes, prim, n_verts):
    if "indices" in prim:
        idx = read_accessor(doc, bin_bytes, int(prim["indices"])).reshape(-1).astype(np.int64)
        n_tris = len(idx) // 3
        return idx[: n_tris * 3].reshape((n_tris, 3)) if n_tris > 0 else np.zeros((0, 3), dtype=np.int64)
    n_tris = int(n_verts) // 3
    if n_tris == 0:
        return np.zeros((0, 3), dtype=np.int64)
    return np.arange(n_tris * 3, dtype=np.int64).reshape((n_tris, 3))


def _check_geometry_and_uv(doc, bin_bytes, primitives, glb_path, archetype, prop_sidecar, require_uv):
    all_pts = []
    uv_prim_count = 0
    for m_idx, p_idx, attrs in primitives:
        if "POSITION" not in attrs:
            raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} missing POSITION")
        pos_idx = int(attrs["POSITION"])
        pos_acc = doc["accessors"][pos_idx]
        if pos_acc.get("type") != "VEC3" or int(pos_acc.get("componentType", 0)) != COMP_FLOAT:
            raise SystemExit(
                f"ANDON: mesh {m_idx} prim {p_idx} POSITION must be VEC3 float32"
            )
        pts = read_accessor(doc, bin_bytes, pos_idx)
        if len(pts) == 0:
            raise SystemExit(f"ANDON: mesh {m_idx} prim {p_idx} has empty POSITION")
        if not np.all(np.isfinite(pts)):
            raise SystemExit(
                f"ANDON: mesh {m_idx} prim {p_idx} has non-finite POSITION coordinates"
            )
        all_pts.append(pts.astype(np.float64))

        if require_uv:
            if "TEXCOORD_0" not in attrs:
                raise SystemExit(
                    f"ANDON: mesh {m_idx} prim {p_idx} missing TEXCOORD_0 (--require-uv)"
                )
            uv_idx = int(attrs["TEXCOORD_0"])
            uv_acc = doc["accessors"][uv_idx]
            if uv_acc.get("type") != "VEC2":
                raise SystemExit(
                    f"ANDON: mesh {m_idx} prim {p_idx} TEXCOORD_0 must be VEC2"
                )
            uvs = read_accessor(doc, bin_bytes, uv_idx)
            if len(uvs) == 0 or not np.all(np.isfinite(uvs)):
                raise SystemExit(
                    f"ANDON: mesh {m_idx} prim {p_idx} TEXCOORD_0 empty or non-finite"
                )
            uv_prim_count += 1
        elif "TEXCOORD_0" in attrs:
            uv_prim_count += 1

    pts_all = np.concatenate(all_pts, axis=0)
    bmin = pts_all.min(axis=0)
    bmax = pts_all.max(axis=0)
    extents = bmax - bmin
    longest_axis = float(np.max(extents))
    height = float(extents[1])
    if longest_axis <= 0.0:
        raise SystemExit("ANDON: mesh bounding box longest axis must be positive")

    sidecar_info = None
    if archetype == "prop":
        sidecar_path = (
            Path(prop_sidecar)
            if prop_sidecar
            else Path(glb_path).with_suffix(".prop.json")
        )
        if not sidecar_path.is_file():
            raise SystemExit(
                f"ANDON: prop sidecar not found: {sidecar_path} "
                "(pass --prop-sidecar or provide <stem>.prop.json)"
            )
        try:
            sidecar_data = json.loads(sidecar_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit(f"ANDON: invalid prop sidecar JSON: {exc}") from exc
        if not isinstance(sidecar_data, dict):
            raise SystemExit("ANDON: prop sidecar root must be a JSON object")
        if abs(longest_axis - 1.002) <= 0.01:
            raise SystemExit(
                f"ANDON: prop appears unscaled at ~1.002 ({longest_axis:.5f})"
            )
        if "stored_longest_axis_units" not in sidecar_data:
            raise SystemExit(
                "ANDON: prop sidecar missing 'stored_longest_axis_units'"
            )
        raw_stored_axis = sidecar_data["stored_longest_axis_units"]
        if isinstance(raw_stored_axis, bool):
            raise SystemExit(
                f"ANDON: prop sidecar stored_longest_axis_units must be a finite number "
                f"(got bool); set a positive finite float in {sidecar_path}"
            )
        try:
            stored_axis = float(raw_stored_axis)
        except (TypeError, ValueError) as exc:
            raise SystemExit(
                f"ANDON: prop sidecar stored_longest_axis_units is not a finite number "
                f"({raw_stored_axis!r}); set a positive finite float in {sidecar_path}"
            ) from exc
        if not np.isfinite(stored_axis):
            raise SystemExit(
                f"ANDON: prop sidecar stored_longest_axis_units is non-finite; "
                f"set a positive finite float in {sidecar_path}"
            )
        if abs(longest_axis - stored_axis) > 1e-3:
            raise SystemExit(
                f"ANDON: prop longest axis {longest_axis:.5f} != "
                f"stored_longest_axis_units {stored_axis:.5f} (tol 1e-3)"
            )
        sidecar_info = {
            "path": str(sidecar_path),
            "stored_longest_axis_units": stored_axis,
        }
    elif archetype in CHARACTER_SCALE_ARCHETYPES:
        if longest_axis < 0.35 or longest_axis > 2.50:
            raise SystemExit(
                f"ANDON: archetype {archetype} longest axis {longest_axis:.4f} "
                "outside [0.35, 2.50]"
            )

    geo = {
        "vertex_count": int(len(pts_all)),
        "bbox_min": [round(float(v), 6) for v in bmin],
        "bbox_max": [round(float(v), 6) for v in bmax],
        "extents": [round(float(v), 6) for v in extents],
        "longest_axis": round(longest_axis, 6),
        "height_y": round(height, 6),
        "uv_primitives_present": int(uv_prim_count),
    }
    if sidecar_info is not None:
        geo["prop_sidecar"] = sidecar_info
    return pts_all, geo


def _check_ground_pivot(pts_all, label):
    bmin_y = float(pts_all[:, 1].min())
    height = float(pts_all[:, 1].max() - bmin_y)
    tol = max(0.02 * height, 0.02)
    if abs(bmin_y) > tol:
        raise SystemExit(
            f"ANDON: {label} ground pivot y={bmin_y:.5f} exceeds tolerance {tol:.5f}"
        )
    return {"min_y": round(bmin_y, 6), "tolerance": round(tol, 6)}


def _check_col_nodes(doc, bin_bytes, required=True, max_hulls=None, max_tris=None, label="asset"):
    meshes = doc.get("meshes") or []
    col_nodes = []
    total_tris = 0
    for node in doc.get("nodes") or []:
        if not _is_col_node(node):
            continue
        m_idx = node.get("mesh")
        if m_idx is None or m_idx < 0 or m_idx >= len(meshes):
            continue
        node_tris = 0
        for prim in meshes[m_idx].get("primitives") or []:
            node_tris += _prim_tri_count(doc, bin_bytes, prim)
        col_nodes.append({"name": str(node.get("name") or ""), "tris": int(node_tris)})
        total_tris += node_tris

    if required and len(col_nodes) == 0:
        raise SystemExit(f"ANDON: {label} missing required _COL collision hull node")
    if max_hulls is not None and len(col_nodes) > max_hulls:
        raise SystemExit(
            f"ANDON: {label} has {len(col_nodes)} _COL hulls (max {max_hulls})"
        )
    if max_tris is not None and total_tris > max_tris:
        raise SystemExit(
            f"ANDON: {label} _COL total triangles {total_tris} exceeds max {max_tris}"
        )
    return {
        "hull_count": int(len(col_nodes)),
        "total_tris": int(total_tris),
        "hulls": col_nodes,
    }


def _check_skin_and_weights(doc, bin_bytes, primitives, strict_norm_tol=None):
    skins = doc.get("skins") or []
    if not skins:
        raise SystemExit("ANDON: GLB has no skins")
    joint_indices = list(skins[0].get("joints") or [])
    if len(joint_indices) < 1:
        raise SystemExit("ANDON: skins[0] has no joints")
    nodes = doc.get("nodes") or []
    joint_names = []
    for j_idx in joint_indices:
        if j_idx < 0 or j_idx >= len(nodes):
            raise SystemExit(f"ANDON: skins[0].joints index out of range: {j_idx}")
        joint_names.append(str(nodes[j_idx].get("name") or f"node_{j_idx}"))

    n_joints = len(joint_indices)
    generic_count = sum(1 for name in joint_names if GENERIC_BONE_RE.match(name))
    generic_ratio = float(generic_count) / float(n_joints)
    if generic_ratio >= 0.50:
        raise SystemExit(
            f"ANDON: generic bone_N rig detected ({generic_count}/{n_joints} joints); "
            "run tools/rig_anatomy.py first"
        )

    total_verts = 0
    zero_weight_verts = 0
    normalized_verts = 0
    strict_bad_verts = 0
    out_of_range = 0
    for m_idx, p_idx, attrs in primitives:
        if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
            raise SystemExit(
                f"ANDON: mesh {m_idx} prim {p_idx} missing JOINTS_0 or WEIGHTS_0"
            )
        j_arr = read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"]))
        w_idx = int(attrs["WEIGHTS_0"])
        w_acc = doc["accessors"][w_idx]
        w_arr = read_accessor(doc, bin_bytes, w_idx)
        if j_arr.shape[1] != 4 or w_arr.shape[1] != 4:
            raise SystemExit(
                f"ANDON: mesh {m_idx} prim {p_idx} JOINTS_0/WEIGHTS_0 must be VEC4"
            )
        if len(j_arr) != len(w_arr):
            raise SystemExit(
                f"ANDON: mesh {m_idx} prim {p_idx} JOINTS_0/WEIGHTS_0 count mismatch"
            )
        bad_idx = int(np.sum((j_arr < 0) | (j_arr >= n_joints)))
        out_of_range += bad_idx
        w_f64 = w_arr.astype(np.float64)
        w_comp = int(w_acc.get("componentType", 0))
        if w_comp == COMP_UNSIGNED_BYTE:
            w_f64 = w_f64 / 255.0
        elif w_comp == COMP_UNSIGNED_SHORT:
            w_f64 = w_f64 / 65535.0
        row_sums = np.sum(w_f64, axis=1)
        total_verts += int(len(row_sums))
        zero_weight_verts += int(np.sum(row_sums <= 1e-6))
        normalized_verts += int(np.sum(np.abs(row_sums - 1.0) <= 0.02))
        if strict_norm_tol is not None:
            strict_bad_verts += int(np.sum(np.abs(row_sums - 1.0) > strict_norm_tol))

    if out_of_range > 0:
        raise SystemExit(f"ANDON: found {out_of_range} out-of-range joint indices")
    if total_verts == 0:
        raise SystemExit("ANDON: no skinned vertices found")

    zero_ratio = float(zero_weight_verts) / float(total_verts)
    norm_ratio = float(normalized_verts) / float(total_verts)
    if zero_ratio >= 0.01:
        raise SystemExit(
            f"ANDON: zero-weight vertices {zero_weight_verts}/{total_verts} "
            f"({zero_ratio * 100.0:.2f}% >= 1.00%)"
        )
    if norm_ratio < 0.98:
        raise SystemExit(
            f"ANDON: normalized weight rows {normalized_verts}/{total_verts} "
            f"({norm_ratio * 100.0:.2f}% < 98.00%)"
        )
    if strict_norm_tol is not None and strict_bad_verts > 0:
        raise SystemExit(
            f"ANDON: {strict_bad_verts}/{total_verts} vertices exceed strict "
            f"weight normalization tolerance {strict_norm_tol}"
        )

    return joint_names, {
        "joint_count": int(n_joints),
        "generic_bone_ratio": round(generic_ratio, 6),
        "zero_weight_ratio": round(zero_ratio, 6),
        "normalized_weight_ratio": round(norm_ratio, 6),
        "out_of_range_joint_indices": int(out_of_range),
    }


def _side_of_joint(low_name):
    if (
        "left" in low_name
        or low_name.endswith("_l")
        or low_name.endswith(".l")
        or "_l_" in low_name
        or low_name.startswith("l_")
    ):
        return "left"
    if (
        "right" in low_name
        or low_name.endswith("_r")
        or low_name.endswith(".r")
        or "_r_" in low_name
        or low_name.startswith("r_")
    ):
        return "right"
    return None


def _side_gap_1d(xs):
    if len(xs) < 2:
        return 0.0
    return float(np.max(np.diff(np.sort(xs))))


def _measure_axilla_clearance(pts_all):
    y_min = float(pts_all[:, 1].min())
    y_max = float(pts_all[:, 1].max())
    height = y_max - y_min
    if height <= 0.0:
        raise SystemExit("ANDON: biped_armored has zero Y height")
    h_norm = (pts_all[:, 1] - y_min) / height

    upper_mask = (h_norm >= 0.65) & (h_norm <= 0.85)
    lower_mask = (h_norm >= 0.50) & (h_norm <= 0.65)
    upper_pts = pts_all[upper_mask]
    lower_pts = pts_all[lower_mask]
    if len(upper_pts) < 4:
        raise SystemExit(
            f"ANDON: biped_armored upper-arm slice (h=0.65..0.85) has only {len(upper_pts)} vertices"
        )
    axilla_max_gap = 0.0
    for band in (0.65, 0.70, 0.75):
        sl = pts_all[np.abs(h_norm - band) <= 0.02]
        if len(sl) >= 2:
            xs = sl[:, 0]
            axilla_max_gap = max(
                axilla_max_gap,
                _side_gap_1d(xs[xs < 0.0]),
                _side_gap_1d(xs[xs > 0.0]),
            )
    upper_width = float(upper_pts[:, 0].max() - upper_pts[:, 0].min())
    lower_width = (
        float(lower_pts[:, 0].max() - lower_pts[:, 0].min())
        if len(lower_pts) >= 2
        else upper_width
    )
    width_ratio = (lower_width / upper_width) if upper_width > 0.0 else 1.0
    gap_threshold = 0.015 * height
    passed = (width_ratio < 0.58) or (axilla_max_gap >= gap_threshold)
    if not passed:
        raise SystemExit(
            "ANDON: biped_armored silhouette appears fused (low A-pose / narrow box): "
            f"width_ratio={width_ratio:.3f} (>= 0.58) and "
            f"axilla_max_gap={axilla_max_gap:.5f} (< {gap_threshold:.5f})"
        )
    return {
        "upper_arm_width": round(upper_width, 6),
        "lower_torso_width": round(lower_width, 6),
        "width_ratio": round(width_ratio, 6),
        "axilla_max_gap": round(axilla_max_gap, 6),
        "axilla_gap_threshold": round(gap_threshold, 6),
    }


def _check_biped_core(low_names, archetype):
    if len(low_names) < 15:
        raise SystemExit(
            f"ANDON: {archetype} requires >= 15 joints, got {len(low_names)}"
        )
    has_hips = any(n in ("hips", "mixamorig:hips", "pelvis") or "hips" in n for n in low_names)
    has_head = any(n in ("head", "mixamorig:head") or "head" in n for n in low_names)
    arm_sides = set()
    leg_sides = set()
    for n in low_names:
        side = _side_of_joint(n)
        if side is None:
            continue
        if any(tok_name in n for tok_name in ("arm", "shoulder", "elbow", "wrist", "hand")):
            arm_sides.add(side)
        if any(tok_name in n for tok_name in ("leg", "thigh", "shin", "calf", "knee", "ankle", "foot")):
            leg_sides.add(side)
    missing = []
    if not has_hips:
        missing.append("hips")
    if not has_head:
        missing.append("head")
    if arm_sides != {"left", "right"}:
        missing.append("bilateral_arms")
    if leg_sides != {"left", "right"}:
        missing.append("bilateral_legs")
    if missing:
        raise SystemExit(
            f"ANDON: {archetype} missing required anatomy joints: {', '.join(missing)}"
        )
    return {"arm_sides": sorted(arm_sides), "leg_sides": sorted(leg_sides)}


def _check_quadruped_anatomy(low_names, archetype):
    if len(low_names) < 12:
        raise SystemExit(
            f"ANDON: {archetype} requires >= 12 joints, got {len(low_names)}"
        )
    has_root = any("pelvis" in n or "hips" in n for n in low_names)
    has_head = any("neck" in n or "head" in n for n in low_names)
    has_fore = any(
        ("front" in n or "fore" in n) and ("leg" in n or "arm" in n or "paw" in n or "hoof" in n)
        for n in low_names
    ) or any("front_leg" in n or "foreleg" in n for n in low_names)
    has_hind = any(
        ("hind" in n or "back_leg" in n or "rear_leg" in n or "rear" in n)
        for n in low_names
    )
    missing = []
    if not has_root:
        missing.append("pelvis/hips")
    if not has_head:
        missing.append("neck/head")
    if not has_fore:
        missing.append("fore_limb")
    if not has_hind:
        missing.append("hind_limb")
    if missing:
        raise SystemExit(
            f"ANDON: {archetype} missing required anatomy joints: {', '.join(missing)}"
        )


def _check_grid_snap(pts_all, grid_step, tol=GRID_TOL):
    step = float(grid_step)
    if step <= 0.0:
        raise SystemExit(f"ANDON: --grid-step must be positive, got {step}")
    lo = pts_all.min(axis=0)
    hi = pts_all.max(axis=0)
    extents = hi - lo

    def _mod_err(val):
        rem = abs(val % step)
        return min(rem, abs(step - rem))

    ext_errs = [float(_mod_err(float(e))) for e in extents]
    piv_errs = [float(_mod_err(float(v))) for v in (lo[0], lo[1], lo[2])]
    max_ext_err = max(ext_errs)
    max_piv_err = max(piv_errs)
    if max_ext_err > tol or max_piv_err > tol:
        raise SystemExit(
            f"ANDON: architecture_kit footprint not snapped to grid_step={step}: "
            f"max_ext_err={max_ext_err:.5f}, max_piv_err={max_piv_err:.5f} (tol {tol})"
        )
    return {
        "grid_step": step,
        "max_ext_err": round(max_ext_err, 6),
        "max_piv_err": round(max_piv_err, 6),
    }


def _check_uv2_non_overlap(doc, bin_bytes, uv_grid=DEFAULT_UV2_GRID, max_overlap=DEFAULT_MAX_OVERLAP):
    meshes = doc.get("meshes") or []
    col_mesh_indices = {
        int(node["mesh"])
        for node in (doc.get("nodes") or [])
        if _is_col_node(node) and "mesh" in node
    }
    grid = np.zeros((uv_grid, uv_grid), dtype=np.int32)
    uv2_prims = 0
    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_mesh_indices:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "TEXCOORD_1" not in attrs:
                raise SystemExit(
                    f"ANDON: architecture_kit mesh {m_idx} prim {p_idx} missing TEXCOORD_1"
                )
            uv_idx = int(attrs["TEXCOORD_1"])
            uv_acc = doc["accessors"][uv_idx]
            if uv_acc.get("type") != "VEC2":
                raise SystemExit(
                    f"ANDON: architecture_kit mesh {m_idx} prim {p_idx} TEXCOORD_1 must be VEC2"
                )
            uvs = read_accessor(doc, bin_bytes, uv_idx).astype(np.float64)
            if len(uvs) == 0 or not np.all(np.isfinite(uvs)):
                raise SystemExit(
                    f"ANDON: architecture_kit mesh {m_idx} prim {p_idx} TEXCOORD_1 empty or non-finite"
                )
            uv2_prims += 1
            faces = _prim_faces(doc, bin_bytes, prim, len(uvs))
            for tri in faces:
                p = uvs[tri]
                umin = max(0, int(np.floor(float(p[:, 0].min()) * uv_grid)))
                umax = min(uv_grid - 1, int(np.ceil(float(p[:, 0].max()) * uv_grid)))
                vmin = max(0, int(np.floor(float(p[:, 1].min()) * uv_grid)))
                vmax = min(uv_grid - 1, int(np.ceil(float(p[:, 1].max()) * uv_grid)))
                if umax < umin or vmax < vmin:
                    continue
                v0 = p[1] - p[0]
                v1 = p[2] - p[0]
                denom = v0[0] * v1[1] - v1[0] * v0[1]
                if abs(denom) < 1e-12:
                    continue
                for iy in range(vmin, vmax + 1):
                    py = (iy + 0.5) / uv_grid
                    for ix in range(umin, umax + 1):
                        px = (ix + 0.5) / uv_grid
                        dv = np.array([px - p[0, 0], py - p[0, 1]])
                        u = (dv[0] * v1[1] - v1[0] * dv[1]) / denom
                        v = (v0[0] * dv[1] - dv[0] * v0[1]) / denom
                        if u > 1e-6 and v > 1e-6 and (u + v) < 1.0 - 1e-6:
                            grid[iy, ix] += 1

    covered = int(np.sum(grid > 0))
    overlapped = int(np.sum(grid > 1))
    overlap_ratio = (float(overlapped) / float(covered)) if covered > 0 else 0.0
    if overlap_ratio > max_overlap:
        raise SystemExit(
            f"ANDON: architecture_kit TEXCOORD_1 overlap ratio {overlap_ratio:.5f} > {max_overlap}"
        )
    return {
        "uv2_primitives": int(uv2_prims),
        "covered_cells": covered,
        "overlap_cells": overlapped,
        "overlap_ratio": round(overlap_ratio, 6),
    }


def _check_texel_density(doc, bin_bytes, min_texel_density=0.0):
    meshes = doc.get("meshes") or []
    col_mesh_indices = {
        int(node["mesh"])
        for node in (doc.get("nodes") or [])
        if _is_col_node(node) and "mesh" in node
    }
    world_area = 0.0
    uv_area = 0.0
    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_mesh_indices:
            continue
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "TEXCOORD_0" not in attrs:
                continue
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            uvs = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
            faces = _prim_faces(doc, bin_bytes, prim, len(pos))
            if len(faces) == 0:
                continue
            e1 = pos[faces[:, 1]] - pos[faces[:, 0]]
            e2 = pos[faces[:, 2]] - pos[faces[:, 0]]
            world_area += 0.5 * float(np.sum(np.linalg.norm(np.cross(e1, e2), axis=1)))
            ue1 = uvs[faces[:, 1]] - uvs[faces[:, 0]]
            ue2 = uvs[faces[:, 2]] - uvs[faces[:, 0]]
            uv_area += 0.5 * float(np.sum(np.abs(ue1[:, 0] * ue2[:, 1] - ue1[:, 1] * ue2[:, 0])))
    density = 0.0
    if world_area > 1e-12 and uv_area > 1e-12:
        density = float(np.sqrt(uv_area / world_area) * DEFAULT_TEX_RES)
    if min_texel_density > 0.0 and density < min_texel_density:
        raise SystemExit(
            f"ANDON: architecture_kit texel density {density:.2f} px/m < floor {min_texel_density:.2f}"
        )
    return {
        "world_area": round(world_area, 6),
        "uv_area": round(uv_area, 6),
        "texel_density_px_per_m": round(density, 4),
    }


def _check_architecture_kit(doc, bin_bytes, pts_all, grid_step, min_texel_density):
    ground = _check_ground_pivot(pts_all, "architecture_kit")
    grid = _check_grid_snap(pts_all, grid_step=grid_step)
    col = _check_col_nodes(doc, bin_bytes, required=True, label="architecture_kit")
    uv2 = _check_uv2_non_overlap(doc, bin_bytes)
    td = _check_texel_density(doc, bin_bytes, min_texel_density=min_texel_density)
    return {
        "archetype": "architecture_kit",
        "ground_pivot": ground,
        "grid_snap": grid,
        "col": col,
        "uv2": uv2,
        "texel_density": td,
    }


def _check_portal_aperture(
    doc,
    bin_bytes,
    pts_all,
    *,
    min_portal_width_m=1.50,
    min_portal_height_m=1.95,
    player_capsule_radius_m=0.22,
    walkgrid_cell_m=0.10,
    require_walkgrid_parity=False,
    require_tangents=False,
    forbid_orphaned_bufferviews=False,
):
    """Positive portal-aperture collider pass-through and WalkGrid cell-parity gate."""
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    world_mats, _parent_of = _compute_node_world_transforms(doc)

    col_verts_list = []
    col_faces_list = []
    v_off = 0
    for n_idx, node in enumerate(nodes):
        if not _is_col_node(node) or "mesh" not in node:
            continue
        m_idx = int(node["mesh"])
        if m_idx < 0 or m_idx >= len(meshes):
            continue
        wmat = world_mats[n_idx]
        for prim in meshes[m_idx].get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            if len(pos) == 0:
                continue
            hom = np.concatenate([pos, np.ones((len(pos), 1), dtype=np.float64)], axis=1)
            wpos = (hom @ wmat.T)[:, :3]
            faces = _prim_faces(doc, bin_bytes, prim, len(pos))
            if len(faces) == 0:
                continue
            col_verts_list.append(wpos)
            col_faces_list.append(faces + v_off)
            v_off += len(wpos)

    if not col_verts_list:
        raise SystemExit("ANDON: --check-portal-aperture requires non-empty _COL collision geometry")

    cv = np.vstack(col_verts_list)
    cf = np.vstack(col_faces_list)

    lo = pts_all.min(axis=0)
    hi = pts_all.max(axis=0)
    ext = hi - lo
    u_ax = 0 if float(ext[0]) >= float(ext[2]) else 2
    v_ax = 1

    step = 0.01
    nu = max(4, int(round(float(ext[u_ax]) / step)))
    nv = max(4, int(round(float(ext[v_ax]) / step)))
    du = float(ext[u_ax]) / float(nu)
    dv = float(ext[v_ax]) / float(nv)
    lo_u, lo_v = float(lo[u_ax]), float(lo[v_ax])

    blocked = np.zeros((nu, nv), dtype=bool)
    p2 = cv[:, [u_ax, v_ax]]
    for tri in cf:
        t = p2[tri]
        iu0 = max(0, int(math.floor((float(t[:, 0].min()) - lo_u) / du)))
        iu1 = min(nu - 1, int(math.floor((float(t[:, 0].max()) - lo_u) / du)))
        iv0 = max(0, int(math.floor((float(t[:, 1].min()) - lo_v) / dv)))
        iv1 = min(nv - 1, int(math.floor((float(t[:, 1].max()) - lo_v) / dv)))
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
            blocked[iu0 : iu1 + 1, iv0 : iv1 + 1] |= inside

    req_h_cells = max(1, int(math.floor((float(min_portal_height_m) - 0.015) / dv)))
    if req_h_cells > nv:
        raise SystemExit(
            f"ANDON: asset height {float(ext[v_ax]):.3f} m < required portal height {float(min_portal_height_m):.3f} m"
        )
    col_clear = ~np.any(blocked[:, :req_h_cells], axis=1)

    best_u0, best_u1 = 0, 0
    cur = 0
    while cur < nu:
        if not col_clear[cur]:
            cur += 1
            continue
        st = cur
        while cur < nu and col_clear[cur]:
            cur += 1
        if (cur - st) > (best_u1 - best_u0):
            best_u0, best_u1 = st, cur

    if best_u1 <= best_u0:
        raise SystemExit(
            "ANDON: portal aperture blocked by _COL collision hull (0.000 m clear floor-level pass-through); "
            "use tools/kit_prepare.py --add-col --col-mode compound_boxes"
        )

    raw_open_u0 = lo_u + float(best_u0) * du
    raw_open_u1 = lo_u + float(best_u1) * du

    # Snap opening boundaries to nearest _COL vertex plane within 1.5 * du for exact meter telemetry
    u_planes = np.unique(np.round(cv[:, u_ax], decimals=6))
    near0 = u_planes[np.abs(u_planes - raw_open_u0) <= 1.5 * du]
    near1 = u_planes[np.abs(u_planes - raw_open_u1) <= 1.5 * du]
    open_u0 = float(near0[np.argmin(np.abs(near0 - raw_open_u0))]) if len(near0) > 0 else raw_open_u0
    open_u1 = float(near1[np.argmin(np.abs(near1 - raw_open_u1))]) if len(near1) > 0 else raw_open_u1

    # Measure clear height across [best_u0, best_u1)
    clear_iv = req_h_cells
    while clear_iv < nv and not np.any(blocked[best_u0:best_u1, clear_iv]):
        clear_iv += 1
    raw_open_h = float(clear_iv) * dv
    v_planes = np.unique(np.round(cv[:, v_ax] - lo_v, decimals=6))
    near_h = v_planes[np.abs(v_planes - raw_open_h) <= 1.5 * dv]
    clear_height_m = float(near_h[np.argmin(np.abs(near_h - raw_open_h))]) if len(near_h) > 0 else raw_open_h

    clear_width_m = open_u1 - open_u0
    min_req_w = max(float(min_portal_width_m), 2.0 * float(player_capsule_radius_m))
    if clear_width_m + 1e-4 < min_req_w:
        raise SystemExit(
            f"ANDON: portal _COL clear opening width {clear_width_m:.4f} m < required {min_req_w:.4f} m"
        )
    if clear_height_m + 1e-4 < float(min_portal_height_m):
        raise SystemExit(
            f"ANDON: portal _COL clear opening height {clear_height_m:.4f} m < required {float(min_portal_height_m):.4f} m"
        )

    left_jamb_m = open_u0 - lo_u
    right_jamb_m = float(hi[u_ax]) - open_u1
    left_blocked = int(np.sum(blocked[:best_u0, :req_h_cells])) if best_u0 > 0 else 0
    right_blocked = int(np.sum(blocked[best_u1:, :req_h_cells])) if best_u1 < nu else 0
    if left_jamb_m < 0.10 or right_jamb_m < 0.10 or left_blocked == 0 or right_blocked == 0:
        raise SystemExit(
            f"ANDON: portal _COL missing bilateral blocking jambs "
            f"(left={left_jamb_m:.4f} m [{left_blocked} cells], right={right_jamb_m:.4f} m [{right_blocked} cells])"
        )

    cell = float(walkgrid_cell_m)
    if cell <= 0.0:
        raise SystemExit("ANDON: --walkgrid-cell-m must be positive")

    def _cell_rem(val):
        r = abs(val % cell)
        return min(r, abs(cell - r))

    rem_left = _cell_rem(left_jamb_m)
    rem_open = _cell_rem(clear_width_m)
    rem_right = _cell_rem(right_jamb_m)
    max_cell_rem = max(rem_left, rem_open, rem_right)
    cell_parity_ok = max_cell_rem <= 1.5e-3
    if require_walkgrid_parity and not cell_parity_ok:
        raise SystemExit(
            f"ANDON: portal jamb/opening violates integer {cell:.2f} m WalkGrid cell parity "
            f"(left={left_jamb_m:.4f} m, opening={clear_width_m:.4f} m, right={right_jamb_m:.4f} m, "
            f"max_rem={max_cell_rem:.4f} m); use integer-cell widths such as 1.60 m or 2.00 m in a 4.00 m wall"
        )

    return {
        "span_axis": "X" if u_ax == 0 else "Z",
        "clear_width_m": round(clear_width_m, 6),
        "clear_height_m": round(clear_height_m, 6),
        "left_jamb_m": round(left_jamb_m, 6),
        "right_jamb_m": round(right_jamb_m, 6),
        "player_capsule_radius_m": round(float(player_capsule_radius_m), 6),
        "capsule_clearance_per_side_m": round(0.5 * clear_width_m - float(player_capsule_radius_m), 6),
        "walkgrid_cell_m": round(cell, 6),
        "walkgrid_integer_cell_parity": bool(cell_parity_ok),
        "walkgrid_max_cell_residual_m": round(max_cell_rem, 6),
    }


def _check_environment_prop(doc, bin_bytes, pts_all):
    ground = _check_ground_pivot(pts_all, "environment_prop")
    col = _check_col_nodes(doc, bin_bytes, required=True, label="environment_prop")
    return {"archetype": "environment_prop", "ground_pivot": ground, "col": col}


def _read_color0_normalized(doc, bin_bytes, attrs, label):
    if "COLOR_0" not in attrs:
        return None
    c_idx = int(attrs["COLOR_0"])
    c_acc = doc["accessors"][c_idx]
    arr = read_accessor(doc, bin_bytes, c_idx).astype(np.float64)
    comp = int(c_acc.get("componentType", 0))
    if comp == COMP_UNSIGNED_BYTE:
        arr = arr / 255.0
    elif comp == COMP_UNSIGNED_SHORT:
        arr = arr / 65535.0
    if len(arr) == 0 or not np.all(np.isfinite(arr)):
        raise SystemExit(f"ANDON: {label} COLOR_0 empty or non-finite")
    return arr


def _read_scalar_or_channel0(doc, bin_bytes, attrs, key, label):
    if key not in attrs:
        return None
    acc_idx = int(attrs[key])
    acc = doc["accessors"][acc_idx]
    arr = read_accessor(doc, bin_bytes, acc_idx).astype(np.float64)
    comp = int(acc.get("componentType", 0))
    if comp == COMP_UNSIGNED_BYTE:
        arr = arr / 255.0
    elif comp == COMP_UNSIGNED_SHORT:
        arr = arr / 65535.0
    if len(arr) == 0 or not np.all(np.isfinite(arr)):
        raise SystemExit(f"ANDON: {label} {key} empty or non-finite")
    return arr[:, 0] if arr.ndim == 2 else arr.reshape(-1)


def _check_vertex_color_gate(doc, bin_bytes, primitives, allow_vertex_color=False):
    """Gate 3: Refuse COLOR_0 shader-mask bleed unless explicitly authorized and tint-clean."""
    checked_prims = 0
    for m_idx, p_idx, attrs in primitives:
        if "COLOR_0" not in attrs:
            continue
        label = f"mesh {m_idx} prim {p_idx}"
        if not allow_vertex_color:
            raise SystemExit(
                f"ANDON: COLOR_0 present on {label}; shader weights must use _WIND_WEIGHT or _CLOTH_PIN "
                "(strip COLOR_0 or pass --allow-vertex-color if intentional)"
            )
        col_arr = _read_color0_normalized(doc, bin_bytes, attrs, label)
        if col_arr.shape[1] < 3:
            raise SystemExit(f"ANDON: {label} COLOR_0 must have >= 3 RGB channels")
        rgb = col_arr[:, :3]
        meds = np.median(rgb, axis=0)
        if float(np.min(meds)) < 0.05 and float(np.max(meds)) > 0.15:
            raise SystemExit(
                f"ANDON: {label} COLOR_0 dead-channel shader-mask bleed detected "
                f"(medians={[round(float(x), 4) for x in meds]}); "
                "strip shader-mask COLOR_0 or move weights to _WIND_WEIGHT/_CLOTH_PIN"
            )
        min_ch = np.min(rgb, axis=1)
        blackout_frac = float(np.mean(min_ch <= 0.005))
        luma_mean = float(np.mean(0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]))
        if blackout_frac > 0.10 or luma_mean < 0.25:
            raise SystemExit(
                f"ANDON: {label} COLOR_0 channel-zero blackout detected "
                f"(zero_frac={blackout_frac:.4f}, mean_luma={luma_mean:.4f}); "
                "strip corrupted COLOR_0 or bake clean vertex colors"
            )
        checked_prims += 1
    return {"color0_primitives_checked": checked_prims, "allow_vertex_color": bool(allow_vertex_color)}


def _check_mesh_integrity_gates(doc, bin_bytes, archetype, label="LOD0", check_stalactites=True):
    """Gates 1 & 2: 3D-welded open-edge / Swiss-cheese micro-hole gate + stalactite curtain gate."""
    meshes = doc.get("meshes") or []
    mats = doc.get("materials") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if _is_col_node(n) and "mesh" in n
    }

    solid_vs, solid_fs = [], []
    solid_v_off = 0
    cloth_stats = []
    mask_stats = []

    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_meshes:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            v = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            f = _prim_faces(doc, bin_bytes, prim, len(v))
            if len(f) == 0:
                continue
            mat_i = prim.get("material")
            mat = mats[int(mat_i)] if (mat_i is not None and 0 <= int(mat_i) < len(mats)) else {}
            alpha_mode = str(mat.get("alphaMode") or "OPAQUE")
            if alpha_mode == "BLEND" or _material_matches_profile(mat, "glass_transmissive"):
                continue
            if "_CLOTH_PIN" in attrs:
                cloth_stats.append((f"mesh {m_idx} prim {p_idx}", v, f))
                continue
            if alpha_mode == "MASK":
                mask_stats.append((f"mesh {m_idx} prim {p_idx}", v, f))
                continue
            solid_vs.append(v)
            solid_fs.append(f + solid_v_off)
            solid_v_off += len(v)

    def _measure_open_and_micro(verts, faces):
        lo, hi = verts.min(axis=0), verts.max(axis=0)
        diag = max(float(np.linalg.norm(hi - lo)), 1e-6)
        tol = max(1e-7, 1e-5 * diag)
        q = np.round((verts - lo) / tol).astype(np.int64)
        _, first_i, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
        wv = verts[first_i]
        wf = inv[faces]
        raw_tris = len(wf)
        nondeg = (wf[:, 0] != wf[:, 1]) & (wf[:, 1] != wf[:, 2]) & (wf[:, 2] != wf[:, 0])
        deg_frac = float(raw_tris - int(np.sum(nondeg))) / float(max(raw_tris, 1))
        wf = wf[nondeg]
        m_tris = len(wf)
        if m_tris == 0:
            return wv, wf, lo, hi, diag, 0.0, 0, 0.0, deg_frac
        u = np.concatenate([wf[:, 0], wf[:, 1], wf[:, 2]])
        w = np.concatenate([wf[:, 1], wf[:, 2], wf[:, 0]])
        elo, ehi = np.minimum(u, w), np.maximum(u, w)
        eh = (elo << np.int64(32)) | ehi
        ue, cnt = np.unique(eh, return_counts=True)
        open_eh = ue[cnt == 1]
        r_open = float(len(open_eh)) / float(max(m_tris, 1))
        n_micro = 0
        if len(open_eh) > 0:
            ou = (open_eh >> np.int64(32)).astype(np.int64)
            ov = (open_eh & np.int64(0xFFFFFFFF)).astype(np.int64)
            uv_ids, inv_o = np.unique(np.concatenate([ou, ov]), return_inverse=True)
            m_o = len(open_eh)
            ou_l, ov_l = inv_o[:m_o], inv_o[m_o:]
            adj_o = csr_matrix(
                (
                    np.ones(2 * m_o, dtype=np.int8),
                    (np.concatenate([ou_l, ov_l]), np.concatenate([ov_l, ou_l])),
                ),
                shape=(len(uv_ids), len(uv_ids)),
            )
            nc, lbl = connected_components(adj_o, directed=False)
            edge_comp = lbl[ou_l]
            ecounts = np.bincount(edge_comp, minlength=nc)
            for cid in np.flatnonzero((ecounts >= 3) & (ecounts <= 24)):
                pts_c = wv[uv_ids[lbl == cid]]
                if float(np.linalg.norm(pts_c.max(axis=0) - pts_c.min(axis=0))) < 0.04 * diag:
                    n_micro += 1
        r_micro = float(n_micro) / max(float(m_tris) / 1000.0, 1.0)
        return wv, wf, lo, hi, diag, r_open, n_micro, r_micro, deg_frac

    out = {"label": label}

    # Check single-sheet cloth/sail primitives: allow outer perimeter (R_open <= 0.22), zero interior pinholes
    for cl_name, cv, cf in cloth_stats:
        _wv, _wf, _lo, _hi, _d, r_op, n_mi, _r_mi, _df = _measure_open_and_micro(cv, cf)
        if r_op > 0.22 or n_mi > 0:
            raise SystemExit(
                f"ANDON: {label} cloth sheet {cl_name} torn topology "
                f"(R_open={r_op:.4f} > 0.22 or micro_holes={n_mi} > 0)"
            )

    # Check MASK foliage cards
    for mk_name, mv, mf in mask_stats:
        _wv, _wf, _lo, _hi, _d, r_op, _n_mi, _r_mi, _df = _measure_open_and_micro(mv, mf)
        if r_op > 1.25:
            raise SystemExit(
                f"ANDON: {label} MASK foliage {mk_name} shredded open-edge ratio {r_op:.4f} > 1.25"
            )

    if not solid_vs:
        return out

    sv = np.vstack(solid_vs)
    sf = np.vstack(solid_fs)
    wv, wf, lo, hi, diag, r_open, n_micro, r_micro, deg_frac = _measure_open_and_micro(sv, sf)

    has_glass = any(_material_matches_profile(m, "glass_transmissive") for m in mats)
    if archetype in ("wearable_modular", "vehicle_ship") or has_glass:
        max_r_open = 0.080
        max_r_micro = 2.5
    elif archetype == "foliage":
        max_r_open = 0.350
        max_r_micro = 85.0
    else:
        max_r_open = 0.030
        max_r_micro = 1.5

    if r_open > max_r_open or r_micro > max_r_micro:
        raise SystemExit(
            f"ANDON: {label} torn Swiss-cheese mesh topology failed Gate 1 "
            f"(R_open={r_open:.4f} [max {max_r_open:.3f}], "
            f"R_micro={r_micro:.2f}/1k tris [max {max_r_micro:.2f}], micro_holes={n_micro}); "
            "run tools/mesh_clean.py or remesh before handoff"
        )
    out["r_open"] = round(r_open, 6)
    out["n_micro"] = int(n_micro)
    out["r_micro_per_1k"] = round(r_micro, 4)
    out["degenerate_tri_frac"] = round(deg_frac, 6)

    if not check_stalactites or len(wf) < MIN_INTEGRITY_TRIS:
        return out

    # Gate 2: Stalactite Barcode (Clause 2A) + Ventral Thin Shadow-Curtain Area Ratio (Clause 2B)
    ext = hi - lo
    h_y = max(float(ext[1]), 1e-6)
    l_max = max(float(np.max(ext)), 1e-6)
    p0, p1, p2 = wv[wf[:, 0]], wv[wf[:, 1]], wv[wf[:, 2]]
    cr = np.cross(p1 - p0, p2 - p0)
    areas = 0.5 * np.linalg.norm(cr, axis=1)
    tot_area = max(float(np.sum(areas)), 1e-12)
    fn = cr / np.maximum(2.0 * areas[:, np.newaxis], 1e-12)
    fc = (p0 + p1 + p2) / 3.0

    f_min_y = np.minimum(np.minimum(p0[:, 1], p1[:, 1]), p2[:, 1])
    slab = np.flatnonzero(
        (fc[:, 1] >= lo[1] + 0.02 * h_y)
        & ((fc[:, 1] <= lo[1] + 0.25 * h_y) | ((fc[:, 1] <= lo[1] + 0.35 * h_y) & (f_min_y <= lo[1] + 0.10 * h_y)))
    )
    n_stalks = 0
    if len(slab) > 0:
        sf_sub = wf[slab]
        m_s = len(sf_sub)
        su = np.concatenate([sf_sub[:, 0], sf_sub[:, 1], sf_sub[:, 2]])
        sw = np.concatenate([sf_sub[:, 1], sf_sub[:, 2], sf_sub[:, 0]])
        fids = np.tile(np.arange(m_s, dtype=np.int64), 3)
        seh_raw = (np.minimum(su, sw) << np.int64(32)) | np.maximum(su, sw)
        order = np.argsort(seh_raw, kind="mergesort")
        seh, sfi = seh_raw[order], fids[order]
        same = np.flatnonzero(seh[:-1] == seh[1:])
        fa, fb = sfi[same], sfi[same + 1]
        neq = fa != fb
        fa, fb = fa[neq], fb[neq]
        adj_s = csr_matrix(
            (np.ones(2 * len(fa), dtype=np.int8), (np.concatenate([fa, fb]), np.concatenate([fb, fa]))),
            shape=(m_s, m_s),
        )
        nc, lbl = connected_components(adj_s, directed=False)
        for cid in range(nc):
            idx_local = np.flatnonzero(lbl == cid)
            if len(idx_local) < 3:
                continue
            g_idx = slab[idx_local]
            ca = areas[g_idx]
            asum = float(np.sum(ca))
            if asum <= 1e-12:
                continue
            mean_ny = float(np.sum(ca * np.abs(fn[g_idx, 1])) / asum)
            if mean_ny > 0.22:
                continue
            c_pts = wv[np.unique(wf[g_idx].ravel())][:, [0, 2]]
            if len(c_pts) < 3:
                continue
            c_cent = c_pts - c_pts.mean(axis=0)
            eigv = np.linalg.eigvalsh((c_cent.T @ c_cent) / float(len(c_pts)))
            w_min = 2.0 * math.sqrt(max(float(eigv[0]), 0.0))
            if w_min <= 0.015 * l_max:
                n_stalks += 1

    max_stalks = 12 if archetype in ("multi_limb_exotic", "vehicle_ship", "foliage") else 6
    if n_stalks > max_stalks:
        raise SystemExit(
            f"ANDON: {label} vertical stalactite barcode curtain failed Gate 2A "
            f"(N_stalks={n_stalks} > max {max_stalks}); "
            "run tools/mesh_clean.py --prune-floor-curtains"
        )

    # Clause 2B: Fused thin vertical shadow-curtain wall area ratio in lower 45% height
    # Applies to elevated multi-limb / quadruped creatures whose ventral space sits above open ground
    # (standing biped boot cuffs and tunic skirts legitimately occupy the lower 45% height band).
    f_vert = np.flatnonzero((fc[:, 1] <= lo[1] + 0.45 * h_y) & (np.abs(fn[:, 1]) <= 0.15))
    thin_curtain_area = 0.0
    if len(f_vert) > 0 and archetype in ("multi_limb_exotic", "quadruped", "winged_beast"):
        cell_h = max(0.015 * min(h_y, l_max), 1e-6)
        q_c = np.floor((fc[f_vert] - lo[np.newaxis, :]) / cell_h).astype(np.int64)
        vgrid = {}
        for li, fid in enumerate(f_vert):
            key = (int(q_c[li, 0]), int(q_c[li, 1]), int(q_c[li, 2]))
            vgrid.setdefault(key, []).append(int(fid))
        nxz = fn[:, [0, 2]]
        nxz_u = nxz / np.maximum(np.linalg.norm(nxz, axis=1, keepdims=True), 1e-9)
        for fid in f_vert:
            c = fc[fid]
            nh = nxz_u[fid]
            probe = c.copy()
            probe[0] -= 0.75 * cell_h * nh[0]
            probe[2] -= 0.75 * cell_h * nh[1]
            pk = np.floor((probe - lo) / cell_h).astype(np.int64)
            hit = False
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for gid in vgrid.get((int(pk[0]) + dx, int(pk[1]), int(pk[2]) + dz), ()):
                        if gid != fid and float(np.dot(nh, nxz_u[gid])) <= -0.70:
                            if math.hypot(float(fc[gid, 0] - c[0]), float(fc[gid, 2] - c[2])) <= 1.2 * cell_h:
                                hit = True
                                break
                    if hit:
                        break
                if hit:
                    break
            if hit:
                thin_curtain_area += float(areas[fid])

    curtain_ratio = thin_curtain_area / tot_area
    max_curtain_ratio = (
        0.095 if archetype in ("multi_limb_exotic", "quadruped", "winged_beast") else 0.030
    )
    if curtain_ratio > max_curtain_ratio:
        raise SystemExit(
            f"ANDON: {label} fused ventral shadow-curtain wall failed Gate 2B "
            f"(curtain_area_ratio={curtain_ratio:.4f} > {max_curtain_ratio:.3f}); "
            "run tools/mesh_clean.py --prune-floor-curtains or re-reconstruct with clean alpha matte"
        )

    out["n_stalks"] = int(n_stalks)
    out["thin_curtain_area_ratio"] = round(curtain_ratio, 6)
    return out


def _check_foliage(doc, bin_bytes, primitives, pts_all):
    ground = _check_ground_pivot(pts_all, "foliage")
    mats = doc.get("materials") or []
    has_foliage_mat = any(
        bool(m.get("doubleSided")) or str(m.get("alphaMode") or "OPAQUE") == "MASK"
        for m in mats
    )
    if not has_foliage_mat:
        raise SystemExit(
            "ANDON: foliage requires at least one doubleSided or alphaMode=MASK material"
        )
    wind_checked = 0
    for m_idx, p_idx, attrs in primitives:
        w_arr = _read_scalar_or_channel0(
            doc, bin_bytes, attrs, "_WIND_WEIGHT", f"foliage mesh {m_idx} prim {p_idx}"
        )
        if w_arr is not None:
            if float(w_arr.min()) < -1e-6 or float(w_arr.max()) > 1.0 + 1e-6:
                raise SystemExit(
                    f"ANDON: foliage mesh {m_idx} prim {p_idx} _WIND_WEIGHT outside [0, 1]"
                )
            wind_checked += int(len(w_arr))
    col = _check_col_nodes(doc, bin_bytes, required=False, label="foliage")
    return {
        "archetype": "foliage",
        "ground_pivot": ground,
        "wind_verts_checked": wind_checked,
        "col": col,
    }


def _check_vehicle_ship(doc, bin_bytes, pts_all):
    bmin_y = float(pts_all[:, 1].min())
    bmax_y = float(pts_all[:, 1].max())
    if bmin_y > 0.02 or bmax_y < -0.02:
        raise SystemExit(
            f"ANDON: vehicle_ship waterline y=0 outside mesh Y span [{bmin_y:.4f}, {bmax_y:.4f}]"
        )
    node_names = {str(n.get("name") or "") for n in (doc.get("nodes") or [])}
    missing = [name for name in REQUIRED_SHIP_SOCKETS if name not in node_names]
    if missing:
        raise SystemExit(
            f"ANDON: vehicle_ship missing required sockets: {', '.join(missing)}"
        )
    col = _check_col_nodes(
        doc,
        bin_bytes,
        required=True,
        max_hulls=MAX_SHIP_COL_HULLS,
        max_tris=MAX_SHIP_COL_TRIS,
        label="vehicle_ship",
    )
    return {
        "archetype": "vehicle_ship",
        "waterline_y_span": [round(bmin_y, 6), round(bmax_y, 6)],
        "sockets_found": list(REQUIRED_SHIP_SOCKETS),
        "col": col,
    }


def _check_multi_limb_exotic(low_names, exotic_subtype):
    if not exotic_subtype:
        raise SystemExit(
            "ANDON: multi_limb_exotic requires explicit --exotic-subtype "
            "{serpentine,arachnid,multi_arm,floating}"
        )
    if exotic_subtype not in EXOTIC_SUBTYPES:
        raise SystemExit(f"ANDON: unsupported --exotic-subtype: {exotic_subtype}")

    leftovers = [n for n in low_names if n.startswith("pelvis_limb_")]
    if leftovers:
        raise SystemExit(
            f"ANDON: multi_limb_exotic has leftover pelvis_limb_* joints: {', '.join(leftovers[:5])}"
        )

    leg_chains = set()
    leg_joints = []
    arm_chains = set()
    spine_tail_joints = []
    tentacle_joints = []
    core_joints = []

    for n in low_names:
        if any(p in n for p in ("spine", "tail", "neck")):
            spine_tail_joints.append(n)
        if n.startswith("tentacle_") or "tentacle" in n:
            tentacle_joints.append(n)
        if n in ("root", "core", "pelvis", "hips", "body") or "core" in n or "root" in n:
            core_joints.append(n)
        m_leg = LEG_CHAIN_RE.match(n)
        if m_leg:
            leg_chains.add(m_leg.group(1))
            leg_joints.append(n)
        elif any(p in n for p in ("leg", "thigh", "shin", "calf", "knee", "foot", "paw")):
            leg_joints.append(n)
        m_arm = ARM_CHAIN_RE.match(n)
        if m_arm:
            arm_chains.add(m_arm.group(1))

    if exotic_subtype == "serpentine":
        if len(leg_joints) > 0:
            raise SystemExit(
                f"ANDON: serpentine must have 0 leg joints, got {len(leg_joints)}"
            )
        if len(spine_tail_joints) < 8:
            raise SystemExit(
                f"ANDON: serpentine requires >= 8 spine/tail joints, got {len(spine_tail_joints)}"
            )
    elif exotic_subtype == "arachnid":
        if len(leg_chains) < 6:
            raise SystemExit(
                f"ANDON: arachnid requires >= 6 leg chains, got {len(leg_chains)}"
            )
    elif exotic_subtype == "multi_arm":
        if len(arm_chains) < 4:
            raise SystemExit(
                f"ANDON: multi_arm requires >= 4 arm chains, got {len(arm_chains)}"
            )
    elif exotic_subtype == "floating":
        if len(core_joints) < 1:
            raise SystemExit(
                "ANDON: floating requires >= 1 root/core joint"
            )

    return {
        "archetype": "multi_limb_exotic",
        "exotic_subtype": exotic_subtype,
        "spine_tail_joints": len(spine_tail_joints),
        "leg_chains": len(leg_chains),
        "arm_chains": len(arm_chains),
        "tentacle_joints": len(tentacle_joints),
        "core_joints": len(core_joints),
    }


def _check_hero_face_hands(doc, bin_bytes, primitives, joint_names, low_names):
    biped = _check_biped_core(low_names, "hero_face_hands")
    joint_map = {name.lower(): idx for idx, name in enumerate(joint_names)}
    if all(p in joint_map for p in PHALANGE_NAMES_STD):
        phalanges = list(PHALANGE_NAMES_STD)
        convention = "standard"
    elif all(p in joint_map for p in PHALANGE_NAMES_FACET):
        phalanges = list(PHALANGE_NAMES_FACET)
        convention = "facet"
    else:
        std_found = sum(1 for p in PHALANGE_NAMES_STD if p in joint_map)
        facet_found = sum(1 for p in PHALANGE_NAMES_FACET if p in joint_map)
        raise SystemExit(
            f"ANDON: hero_face_hands missing 30 finger phalanges "
            f"(std={std_found}/30, facet={facet_found}/30)"
        )

    weighted_counts = np.zeros(len(joint_names), dtype=np.int64)
    for _m_idx, _p_idx, attrs in primitives:
        j_arr = read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"]))
        w_idx = int(attrs["WEIGHTS_0"])
        w_acc = doc["accessors"][w_idx]
        w_arr = read_accessor(doc, bin_bytes, w_idx).astype(np.float64)
        comp = int(w_acc.get("componentType", 0))
        if comp == COMP_UNSIGNED_BYTE:
            w_arr = w_arr / 255.0
        elif comp == COMP_UNSIGNED_SHORT:
            w_arr = w_arr / 65535.0
        active = w_arr > 1e-6
        if np.any(active):
            idx_active = j_arr[active].astype(np.int64)
            np.add.at(weighted_counts, idx_active, 1)

    unweighted = [p for p in phalanges if weighted_counts[joint_map[p]] == 0]
    if unweighted:
        raise SystemExit(
            f"ANDON: hero_face_hands has {len(unweighted)} unweighted phalanges: "
            f"{', '.join(unweighted[:6])}"
        )

    all_node_names = {str(n.get("name") or "").lower() for n in (doc.get("nodes") or [])}
    missing_face = [name for name in FACE_NODE_NAMES if name not in all_node_names]
    if missing_face:
        raise SystemExit(
            f"ANDON: hero_face_hands missing face nodes: {', '.join(missing_face)}"
        )

    found_morphs = {}
    for mesh in doc.get("meshes") or []:
        extras = mesh.get("extras") or {}
        t_names = list(extras.get("targetNames") or [])
        prims = mesh.get("primitives") or []
        if not t_names or not prims:
            continue
        mesh_disp = {tn: 0 for tn in MORPH_TARGET_NAMES}
        mesh_tot = {tn: 0 for tn in MORPH_TARGET_NAMES}
        mesh_seen = set()
        for prim in prims:
            targets = prim.get("targets") or []
            if len(targets) != len(t_names):
                continue
            for t_name, tgt in zip(t_names, targets):
                if t_name in MORPH_TARGET_NAMES and "POSITION" in tgt:
                    acc_idx = int(tgt["POSITION"])
                    acc = doc["accessors"][acc_idx]
                    if acc.get("type") != "VEC3" or int(acc.get("componentType", 0)) != COMP_FLOAT:
                        raise SystemExit(
                            f"ANDON: morph target {t_name} must be FLOAT VEC3"
                        )
                    deltas = read_accessor(doc, bin_bytes, acc_idx).astype(np.float64)
                    if len(deltas) == 0 or not np.all(np.isfinite(deltas)):
                        raise SystemExit(
                            f"ANDON: morph target {t_name} empty or non-finite"
                        )
                    mesh_disp[t_name] += int(np.sum(np.linalg.norm(deltas, axis=1) > 1e-6))
                    mesh_tot[t_name] += int(len(deltas))
                    mesh_seen.add(t_name)
        for t_name in mesh_seen:
            displaced = mesh_disp[t_name]
            tot_v = mesh_tot[t_name]
            if displaced == 0 or displaced >= tot_v:
                raise SystemExit(
                    f"ANDON: morph target {t_name} is not localized "
                    f"(displaced={displaced}/{tot_v})"
                )
            found_morphs[t_name] = displaced

    missing_morphs = [name for name in MORPH_TARGET_NAMES if name not in found_morphs]
    if missing_morphs:
        raise SystemExit(
            f"ANDON: hero_face_hands missing morph targets: {', '.join(missing_morphs)}"
        )

    return {
        "archetype": "hero_face_hands",
        "arm_sides": biped["arm_sides"],
        "leg_sides": biped["leg_sides"],
        "phalange_convention": convention,
        "phalange_count": 30,
        "face_nodes": list(FACE_NODE_NAMES),
        "morph_targets": found_morphs,
    }


def _collect_wearable_extras(doc):
    merged = {}
    asset_extras = (doc.get("asset") or {}).get("extras")
    if isinstance(asset_extras, dict):
        merged.update(asset_extras)
    root_extras = doc.get("extras")
    if isinstance(root_extras, dict):
        merged.update(root_extras)
    for node in doc.get("nodes") or []:
        node_extras = node.get("extras")
        if isinstance(node_extras, dict) and "wearable_bind_mode" in node_extras:
            merged.update(node_extras)
    return merged


def _check_wearable_modular(doc, bin_bytes, primitives, pts_all):
    extras = _collect_wearable_extras(doc)
    mode = extras.get("wearable_bind_mode")
    if mode not in ("rigid_socket", "skinned_or_cloth"):
        raise SystemExit(
            "ANDON: wearable_modular requires extras.wearable_bind_mode in "
            "{'rigid_socket', 'skinned_or_cloth'}"
        )

    if mode == "rigid_socket":
        target_bone = extras.get("target_bone")
        if not isinstance(target_bone, str) or not target_bone.strip():
            raise SystemExit(
                "ANDON: wearable_modular rigid_socket requires non-empty extras.target_bone"
            )
        envelope = extras.get("clearance_envelope")
        if (
            not isinstance(envelope, (list, tuple))
            or len(envelope) != 3
            or not all(isinstance(v, (int, float)) and float(v) > 0.0 and np.isfinite(float(v)) for v in envelope)
        ):
            raise SystemExit(
                "ANDON: wearable_modular rigid_socket requires extras.clearance_envelope "
                "[rx, ry, rz] with 3 positive finite numbers"
            )
        radii = np.array([float(v) for v in envelope], dtype=np.float64) * 0.85
        norm_sq = np.sum((pts_all / radii[np.newaxis, :]) ** 2, axis=1)
        intrusion = float(np.mean(norm_sq <= 1.0))
        if intrusion > 0.15:
            raise SystemExit(
                f"ANDON: wearable_modular rigid_socket cavity intrusion {intrusion:.4f} > 0.15"
            )
        return (
            {"joint_count": 0},
            {
                "archetype": "wearable_modular",
                "wearable_bind_mode": mode,
                "target_bone": target_bone,
                "clearance_envelope": [float(v) for v in envelope],
                "cavity_intrusion": round(intrusion, 6),
            },
        )

    # skinned_or_cloth
    _joint_names, skin_info = _check_skin_and_weights(
        doc, bin_bytes, primitives, strict_norm_tol=1e-4
    )
    info = {"archetype": "wearable_modular", "wearable_bind_mode": mode}
    if extras.get("cloth_sim") is True:
        r_vals = []
        y_vals = []
        for m_idx, p_idx, attrs in primitives:
            pin_arr = _read_scalar_or_channel0(
                doc, bin_bytes, attrs, "_CLOTH_PIN", f"wearable_modular mesh {m_idx} prim {p_idx}"
            )
            if pin_arr is None:
                raise SystemExit(
                    f"ANDON: wearable_modular cloth_sim mesh {m_idx} prim {p_idx} missing _CLOTH_PIN pin mask"
                )
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            r_vals.append(pin_arr)
            y_vals.append(pos[:, 1])
        r_all = np.concatenate(r_vals)
        y_all = np.concatenate(y_vals)
        pinned = r_all >= 0.90
        free = r_all <= 0.20
        frac_pinned = float(np.mean(pinned))
        frac_free = float(np.mean(free))
        if frac_pinned < 0.05 or frac_pinned > 0.55:
            raise SystemExit(
                f"ANDON: wearable_modular cloth_sim pinned fraction {frac_pinned:.4f} "
                "outside [0.05, 0.55]"
            )
        if frac_free < 0.20:
            raise SystemExit(
                f"ANDON: wearable_modular cloth_sim free fraction {frac_free:.4f} < 0.20"
            )
        mean_y_pinned = float(np.mean(y_all[pinned]))
        mean_y_free = float(np.mean(y_all[free]))
        if mean_y_pinned <= mean_y_free:
            raise SystemExit(
                f"ANDON: wearable_modular cloth_sim mean_y(pinned)={mean_y_pinned:.4f} "
                f"<= mean_y(free)={mean_y_free:.4f}"
            )
        info["cloth_pin_mask"] = {
            "frac_pinned": round(frac_pinned, 6),
            "frac_free": round(frac_free, 6),
            "mean_y_pinned": round(mean_y_pinned, 6),
            "mean_y_free": round(mean_y_free, 6),
        }
    return skin_info, info


def _check_anatomy(archetype, joint_names, pts_all, exotic_subtype=None):
    if archetype == "prop":
        return {"archetype": archetype}
    low_names = [n.lower() for n in joint_names]

    if archetype in ("biped_cloth", "biped_armored"):
        biped = _check_biped_core(low_names, archetype)
        result = {
            "archetype": archetype,
            "arm_sides": biped["arm_sides"],
            "leg_sides": biped["leg_sides"],
        }
        if archetype == "biped_armored":
            result["axilla_check"] = _measure_axilla_clearance(pts_all)
        return result

    if archetype == "quadruped":
        _check_quadruped_anatomy(low_names, archetype)
        return {"archetype": archetype}

    if archetype == "winged_beast":
        _check_quadruped_anatomy(low_names, archetype)
        wing_l = [n for n in low_names if n.startswith("wing_l")]
        wing_r = [n for n in low_names if n.startswith("wing_r")]
        if len(wing_l) < 2 or len(wing_r) < 2:
            raise SystemExit(
                f"ANDON: winged_beast requires >= 2 wing_l* and >= 2 wing_r* joints "
                f"(got wing_l={len(wing_l)}, wing_r={len(wing_r)}); "
                "run tools/wing_rig_append.py first"
            )
        return {
            "archetype": archetype,
            "wing_l_joints": len(wing_l),
            "wing_r_joints": len(wing_r),
        }

    if archetype == "multi_limb_exotic":
        return _check_multi_limb_exotic(low_names, exotic_subtype)

    raise SystemExit(f"ANDON: unsupported archetype: {archetype}")


def _material_matches_profile(mat, profile):
    pbr = mat.get("pbrMetallicRoughness") or {}
    alpha_mode = str(mat.get("alphaMode") or "OPAQUE")
    exts = mat.get("extensions") or {}
    if profile == "opaque":
        return alpha_mode == "OPAQUE" and EXT_TRANSMISSION not in exts
    if profile == "alpha_cutout":
        return alpha_mode == "MASK"
    if profile == "emissive":
        em = mat.get("emissiveFactor") or [0.0, 0.0, 0.0]
        return any(float(v) > 0.0 for v in em) or "emissiveTexture" in mat
    if profile == "glass_transmissive":
        tr = exts.get(EXT_TRANSMISSION)
        if not isinstance(tr, dict):
            return False
        has_ior = "KHR_materials_ior" in exts
        t_factor = float(tr.get("transmissionFactor", 0.0))
        r_factor = float(pbr.get("roughnessFactor", 1.0))
        m_factor = float(pbr.get("metallicFactor", 1.0))
        bc = pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0]
        alpha_val = float(bc[3]) if len(bc) >= 4 else 1.0
        blend_ok = alpha_mode == "BLEND" and (0.12 <= alpha_val <= 0.38)
        refractive_opaque_ok = alpha_mode == "OPAQUE" and has_ior
        return (
            t_factor >= 0.70
            and r_factor <= 0.25
            and m_factor <= 0.10
            and (blend_ok or refractive_opaque_ok)
        )
    return False


def _decode_embedded_image(doc, bin_bytes, tex_info, label):
    try:
        from PIL import Image
    except ImportError as exc:
        raise SystemExit(f"ANDON: Pillow is required to decode {label} texture: {exc}") from exc

    tex_idx = tex_info.get("index")
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    if tex_idx is None or tex_idx < 0 or tex_idx >= len(textures):
        raise SystemExit(f"ANDON: {label} texture index out of range: {tex_idx}")
    img_idx = textures[tex_idx].get("source")
    if img_idx is None or img_idx < 0 or img_idx >= len(images):
        raise SystemExit(f"ANDON: {label} image index out of range: {img_idx}")
    bv_idx = images[img_idx].get("bufferView")
    bvs = doc.get("bufferViews") or []
    if bv_idx is None or bv_idx < 0 or bv_idx >= len(bvs):
        raise SystemExit(f"ANDON: {label} image must be embedded via bufferView")
    bv = bvs[bv_idx]
    try:
        off = int(bv.get("byteOffset", 0))
        length = int(bv.get("byteLength", 0))
    except (TypeError, ValueError) as exc:
        raise SystemExit(
            f"ANDON: {label} image bufferView {bv_idx} has non-integer byteOffset/byteLength; "
            "re-export the GLB with embedded textures"
        ) from exc
    if off < 0 or length <= 0 or off + length > len(bin_bytes):
        raise SystemExit(
            f"ANDON: {label} image bufferView {bv_idx} bounds [{off}:{off + length}] "
            f"out of range for BIN chunk ({len(bin_bytes)} bytes); re-export the GLB"
        )
    raw = bin_bytes[off : off + length]
    try:
        with Image.open(io.BytesIO(raw)) as img:
            arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    except Exception as exc:
        raise SystemExit(f"ANDON: failed to decode {label} image: {exc}") from exc
    return arr


def _weighted_quantile(values, weights, q):
    if len(values) == 0:
        return 0.0
    order = np.argsort(values)
    v_s = values[order]
    w_s = np.maximum(weights[order], 0.0)
    tot_w = float(np.sum(w_s))
    if tot_w <= 1e-15:
        return float(np.quantile(values, q))
    cdf = np.cumsum(w_s) / tot_w
    idx = int(np.searchsorted(cdf, float(q), side="left"))
    return float(v_s[min(max(idx, 0), len(v_s) - 1)])


def _check_area_weighted_surface_pbr(doc, bin_bytes, surface_class):
    """Gate 4: Area-weighted triangle-UV PBR check for dielectric/metal/mixed + crushed AO."""
    if surface_class not in SURFACE_CLASSES:
        raise SystemExit(f"ANDON: unsupported --surface-class {surface_class!r}")
    mats = doc.get("materials") or []
    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if _is_col_node(n) and "mesh" in n
    }

    tex_cache = {}

    def get_tex(tex_info, lbl):
        key = int(tex_info.get("index", -1))
        if key not in tex_cache:
            tex_cache[key] = _decode_embedded_image(doc, bin_bytes, tex_info, lbl)
        return tex_cache[key]

    all_areas = []
    all_metal = []
    all_rough = []
    all_ao = []
    all_luma = []
    all_luma_lin = []

    import glb_compact as _gc

    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_meshes:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            mat_i = prim.get("material")
            if mat_i is None or int(mat_i) < 0 or int(mat_i) >= len(mats):
                raise SystemExit(
                    f"ANDON: mesh {m_idx} prim {p_idx} missing assigned PBR material (untextured default white)"
                )
            mat = mats[int(mat_i)]
            if _material_matches_profile(mat, "glass_transmissive"):
                continue
            if "TEXCOORD_0" not in attrs:
                raise SystemExit(
                    f"ANDON: mesh {m_idx} prim {p_idx} missing TEXCOORD_0 required by --surface-class"
                )
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            uv = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
            faces = _prim_faces(doc, bin_bytes, prim, len(pos))
            if len(faces) == 0:
                continue
            p0, p1, p2 = pos[faces[:, 0]], pos[faces[:, 1]], pos[faces[:, 2]]
            areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
            valid = areas > 1e-14
            if not np.any(valid):
                continue
            faces_v = faces[valid]
            areas_v = areas[valid]
            uv_c = (uv[faces_v[:, 0]] + uv[faces_v[:, 1]] + uv[faces_v[:, 2]]) / 3.0
            u_wrap = np.mod(uv_c[:, 0], 1.0)
            v_wrap = np.mod(uv_c[:, 1], 1.0)

            pbr = mat.get("pbrMetallicRoughness") or {}
            m_fac = float(pbr.get("metallicFactor", 1.0))
            r_fac = float(pbr.get("roughnessFactor", 1.0))
            bcf = pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0]

            if "baseColorTexture" in pbr:
                bc_img = get_tex(pbr["baseColorTexture"], "baseColor")
                bh, bw = bc_img.shape[:2]
                bx = np.clip((u_wrap * bw).astype(np.int64), 0, bw - 1)
                by = np.clip((v_wrap * bh).astype(np.int64), 0, bh - 1)
                bc_s = bc_img[by, bx, :3] * np.asarray(bcf[:3], dtype=np.float64)[np.newaxis, :]
            else:
                bc_s = np.tile(np.asarray(bcf[:3], dtype=np.float64), (len(areas_v), 1))
            luma_lin_s = _gc.linear_rec709_luminance(bc_s)
            luma_s = _gc.linear_to_srgb(luma_lin_s)

            if "metallicRoughnessTexture" in pbr:
                mr_img = get_tex(pbr["metallicRoughnessTexture"], "metallicRoughness")
                mh, mw = mr_img.shape[:2]
                mx = np.clip((u_wrap * mw).astype(np.int64), 0, mw - 1)
                my = np.clip((v_wrap * mh).astype(np.int64), 0, mh - 1)
                rough_s = mr_img[my, mx, 1] * r_fac
                metal_s = mr_img[my, mx, 2] * m_fac
                ao_raw_s = mr_img[my, mx, 0]
            else:
                rough_s = np.full(len(areas_v), r_fac, dtype=np.float64)
                metal_s = np.full(len(areas_v), m_fac, dtype=np.float64)
                ao_raw_s = np.ones(len(areas_v), dtype=np.float64)

            if "occlusionTexture" in mat:
                occ_info = mat["occlusionTexture"]
                occ_str = float(occ_info.get("strength", 1.0))
                occ_img = get_tex(occ_info, "occlusion")
                oh, ow = occ_img.shape[:2]
                ox = np.clip((u_wrap * ow).astype(np.int64), 0, ow - 1)
                oy = np.clip((v_wrap * oh).astype(np.int64), 0, oh - 1)
                ao_s = 1.0 + occ_str * (occ_img[oy, ox, 0] - 1.0)
            else:
                ao_s = ao_raw_s

            all_areas.append(areas_v)
            all_metal.append(metal_s)
            all_rough.append(rough_s)
            all_ao.append(ao_s)
            all_luma.append(luma_s)
            all_luma_lin.append(luma_lin_s)

    if not all_areas:
        raise SystemExit("ANDON: --surface-class found zero opaque/cutout surface triangles")

    w = np.concatenate(all_areas)
    m_eff = np.concatenate(all_metal)
    r_eff = np.concatenate(all_rough)
    ao_eff = np.concatenate(all_ao)
    luma = np.concatenate(all_luma)
    luma_lin = np.concatenate(all_luma_lin)

    ao_p10 = _weighted_quantile(ao_eff, w, 0.10)
    ao_med = _weighted_quantile(ao_eff, w, 0.50)
    m_med = _weighted_quantile(m_eff, w, 0.50)
    m_p95 = _weighted_quantile(m_eff, w, 0.95)
    r_med = _weighted_quantile(r_eff, w, 0.50)
    l_med = _weighted_quantile(luma, w, 0.50)
    l_p90 = _weighted_quantile(luma, w, 0.90)
    l_lin_med = _weighted_quantile(luma_lin, w, 0.50)
    l_lin_p90 = _weighted_quantile(luma_lin, w, 0.90)

    if ao_p10 < 0.20 or ao_med < 0.45:
        raise SystemExit(
            f"ANDON: crushed ambient occlusion failed Gate 4 "
            f"(ao_p10={ao_p10:.4f} [min 0.20], ao_median={ao_med:.4f} [min 0.45]); "
            f"run tools/pbr_material_pack.py --surface-class {surface_class}"
        )

    if surface_class == "dielectric":
        if m_p95 > 0.08 or m_med > 0.04:
            raise SystemExit(
                f"ANDON: dielectric chrome-metallic hallucination failed Gate 4 "
                f"(metal_median={m_med:.4f} [max 0.04], metal_p95={m_p95:.4f} [max 0.08]); "
                "run tools/pbr_material_pack.py --surface-class dielectric"
            )
        if not (0.35 <= r_med <= 0.96):
            raise SystemExit(
                f"ANDON: dielectric roughness median {r_med:.4f} outside [0.35, 0.96]; "
                "run tools/pbr_material_pack.py --surface-class dielectric"
            )
        if l_med < 0.12 or l_p90 < 0.24:
            raise SystemExit(
                f"ANDON: under-exposed tar-black dielectric albedo failed Gate 4 "
                f"(luma_median={l_med:.4f} [min 0.12], luma_p90={l_p90:.4f} [min 0.24]); "
                "run tools/pbr_material_pack.py --surface-class dielectric --min-albedo-luma 0.30"
            )
    elif surface_class == "metal":
        if m_med < 0.70:
            raise SystemExit(
                f"ANDON: metal surface_class median metallic {m_med:.4f} < 0.70; "
                "run tools/pbr_material_pack.py --surface-class metal"
            )
        if not (0.12 <= r_med <= 0.72):
            raise SystemExit(
                f"ANDON: metal surface_class median roughness {r_med:.4f} outside [0.12, 0.72]; "
                "run tools/pbr_material_pack.py --surface-class metal"
            )
        if l_med < 0.22:
            raise SystemExit(
                f"ANDON: metal surface_class F0 albedo luma median {l_med:.4f} < 0.22; "
                "run tools/pbr_material_pack.py --surface-class metal"
            )
    elif surface_class == "mixed":
        dark_mask = luma < 0.18
        if np.any(dark_mask) and float(np.sum(w[dark_mask])) > 0.02 * float(np.sum(w)):
            dark_m_p90 = _weighted_quantile(m_eff[dark_mask], w[dark_mask], 0.90)
            if dark_m_p90 > 0.10:
                raise SystemExit(
                    f"ANDON: mixed dark-albedo chrome hallucination failed Gate 4 "
                    f"(p90 metallic on luma<0.18 = {dark_m_p90:.4f} > 0.10); "
                    "run tools/pbr_material_pack.py --surface-class mixed"
                )

    return {
        "surface_class": surface_class,
        "ao_p10": round(ao_p10, 6),
        "ao_median": round(ao_med, 6),
        "metallic_median": round(m_med, 6),
        "metallic_p95": round(m_p95, 6),
        "roughness_median": round(r_med, 6),
        "albedo_luma_median": round(l_med, 6),
        "albedo_luma_p90": round(l_p90, 6),
        "albedo_linear_luma_median": round(l_lin_med, 6),
        "albedo_linear_luma_p90": round(l_lin_p90, 6),
    }


def _check_slice1_2027_structural_gates(
    doc,
    bin_bytes,
    *,
    require_tangents=False,
    forbid_orphaned_bufferviews=False,
):
    """Enforce Slice 1 2027 Structural ANDONs: S2 (TANGENT VEC4), S3 (closed KHR_materials_volume), S4 (KTX2/BV GC)."""
    import glb_compact as _gc

    mats = doc.get("materials") or []
    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if _is_col_node(n) and "mesh" in n
    }
    report = {}

    # Gate S3: Always enforce full closed orientable 2-manifold guard on KHR_materials_volume (thicknessFactor > 0).
    # Evaluates the welded union of render primitives sharing each volumetric material so a closed solid split
    # across primitives of the same volumetric material is accepted, while open boundaries, >2-face non-manifold
    # edges, duplicate faces, orientation inversions, and bowtie/pinch vertices all refuse with exit 4.
    import bake_high_to_low_warp as _bhlw
    import dual_glb_pack as _dgp

    vol_mat_geoms: dict[int, tuple[list[np.ndarray], list[np.ndarray], list[str]]] = {}
    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_meshes:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            mat_i = prim.get("material")
            if mat_i is None or int(mat_i) < 0 or int(mat_i) >= len(mats):
                continue
            mat = mats[int(mat_i)]
            vol_ext = (mat.get("extensions") or {}).get("KHR_materials_volume")
            if not isinstance(vol_ext, dict):
                continue
            tf = float(vol_ext.get("thicknessFactor", 0.0))
            if tf <= 0.0:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            faces = _prim_faces(doc, bin_bytes, prim, len(pos))
            if len(faces) == 0:
                continue
            entry = vol_mat_geoms.setdefault(int(mat_i), ([], [], []))
            entry[0].append(pos)
            entry[1].append(np.asarray(faces, dtype=np.int64))
            entry[2].append(f"mesh {m_idx} prim {p_idx}")

    vol_open_violations = []
    for mat_i, (p_list, f_list, labels) in sorted(vol_mat_geoms.items()):
        mat = mats[mat_i]
        v_off = 0
        shifted_f = []
        for pa, fa in zip(p_list, f_list, strict=True):
            shifted_f.append(fa + v_off)
            v_off += len(pa)
        u_pos = np.vstack(p_list)
        u_faces = np.vstack(shifted_f)
        topo = _bhlw.check_closed_2_manifold(u_pos, u_faces, weld_tol=1e-5)
        if not topo["closed_2_manifold"]:
            vol_open_violations.append(
                f"mat={mat.get('name', mat_i)!r} ({'+'.join(labels[:3])}: "
                f"open_edges={topo['open_boundary_edges']}, "
                f"nonmanifold_edges={topo['nonmanifold_edges']}, "
                f"nonmanifold_verts={topo['nonmanifold_vertices']}, "
                f"orient_conflicts={topo['orientation_conflict_edges']}, "
                f"dup_faces={topo['duplicate_faces']})"
            )
    if vol_open_violations:
        raise SystemExit(
            "ANDON: Gate S3 refused KHR_materials_volume (thicknessFactor > 0) on non-closed or non-manifold "
            f"surface(s): {', '.join(vol_open_violations[:4])}; use KHR_materials_diffuse_transmission "
            "or repair to a closed orientable 2-manifold"
        )

    # Gate S4 (KTX2 contract): When KHR_texture_basisu is used without fallback texture.source,
    # KHR_texture_basisu must appear in BOTH extensionsUsed and extensionsRequired, and every
    # embedded image/ktx2 payload must satisfy KHR_texture_basisu multiple-of-4 dimensions and DFD primaries/transfer.
    textures = doc.get("textures") or []
    basisu_only_tex = [
        ti
        for ti, tx in enumerate(textures)
        if "KHR_texture_basisu" in (tx.get("extensions") or {}) and "source" not in tx
    ]
    if basisu_only_tex:
        exts_used = set(doc.get("extensionsUsed") or [])
        exts_req = set(doc.get("extensionsRequired") or [])
        if "KHR_texture_basisu" not in exts_used or "KHR_texture_basisu" not in exts_req:
            raise SystemExit(
                "ANDON: Gate S4 refused KTX2-only texture(s) without KHR_texture_basisu declared in both "
                f"extensionsUsed and extensionsRequired (textures={basisu_only_tex[:5]})"
            )
        report["ktx2_basisu_textures"] = len(basisu_only_tex)

    images_list = doc.get("images") or []
    bvs_list = doc.get("bufferViews") or []
    ktx2_img_indices = [
        ii for ii, im in enumerate(images_list) if str(im.get("mimeType") or "") == "image/ktx2" and im.get("bufferView") is not None
    ]
    if ktx2_img_indices:
        ktx2_roles = _dgp.classify_image_roles(doc)
        for ii in ktx2_img_indices:
            bv_k = bvs_list[int(images_list[ii]["bufferView"])]
            off_k = int(bv_k.get("byteOffset", 0))
            ln_k = int(bv_k["byteLength"])
            ktx2_raw = bytes(bin_bytes[off_k : off_k + ln_k])
            _dgp.check_ktx2_basisu_dfd(
                ktx2_raw,
                ktx2_roles.get(ii, "srgb_color"),
                image_label=f"images[{ii}]",
                require_multiple_of_4=True,
            )
        report["ktx2_dfd_checked_images"] = len(ktx2_img_indices)

    if forbid_orphaned_bufferviews:
        total_bvs = len(doc.get("bufferViews") or [])
        live_bvs = len(_gc.collect_live_buffer_views(doc))
        orphaned = total_bvs - live_bvs
        if orphaned > 0:
            raise SystemExit(
                f"ANDON: Gate S4 refused GLB carrying {orphaned} orphaned bufferView(s) "
                f"({live_bvs} live / {total_bvs} total); run tools/glb_compact.py"
            )
        report["orphaned_buffer_views"] = 0

    if require_tangents:
        checked_prims = 0
        for m_idx, mesh in enumerate(meshes):
            if m_idx in col_meshes:
                continue
            for p_idx, prim in enumerate(mesh.get("primitives") or []):
                attrs = prim.get("attributes") or {}
                if "POSITION" not in attrs:
                    continue
                mat_i = prim.get("material")
                mat = mats[int(mat_i)] if (mat_i is not None and 0 <= int(mat_i) < len(mats)) else {}
                needs_t = (
                    "normalTexture" in mat
                    or "KHR_materials_anisotropy" in (mat.get("extensions") or {})
                    or "TEXCOORD_0" in attrs
                )
                if not needs_t:
                    continue
                if "TANGENT" not in attrs or "NORMAL" not in attrs:
                    raise SystemExit(
                        f"ANDON: Gate S2 refused mesh {m_idx} prim {p_idx} missing TANGENT or NORMAL accessor "
                        "under --require-tangents; run tools/mikktspace_tangents.py"
                    )
                t_acc = doc["accessors"][int(attrs["TANGENT"])]
                if t_acc.get("type") != "VEC4" or int(t_acc.get("componentType", 0)) != COMP_FLOAT:
                    raise SystemExit(
                        f"ANDON: Gate S2 refused mesh {m_idx} prim {p_idx} non-FLOAT32 VEC4 TANGENT accessor"
                    )
                nrm = read_accessor(doc, bin_bytes, int(attrs["NORMAL"])).astype(np.float64)
                tan = read_accessor(doc, bin_bytes, int(attrs["TANGENT"])).astype(np.float64)
                if not (np.isfinite(tan).all() and np.isfinite(nrm).all()):
                    raise SystemExit(
                        f"ANDON: Gate S2 refused mesh {m_idx} prim {p_idx} with NaN/Inf TANGENT or NORMAL"
                    )
                t_len = np.linalg.norm(tan[:, :3], axis=1)
                if np.any(np.abs(t_len - 1.0) > 5e-3):
                    raise SystemExit(
                        f"ANDON: Gate S2 refused mesh {m_idx} prim {p_idx} non-unit TANGENT.xyz "
                        f"(max_err={float(np.max(np.abs(t_len - 1.0))):.5f})"
                    )
                w_err = np.max(np.abs(np.abs(tan[:, 3]) - 1.0))
                if w_err > 1e-3:
                    raise SystemExit(
                        f"ANDON: Gate S2 refused mesh {m_idx} prim {p_idx} invalid TANGENT.w handedness "
                        f"(max_| |w|-1 |={float(w_err):.5f}; expected -1.0 or +1.0)"
                    )
                ortho = np.max(np.abs(np.sum(nrm * tan[:, :3], axis=1)))
                if ortho > 5e-3:
                    raise SystemExit(
                        f"ANDON: Gate S2 refused mesh {m_idx} prim {p_idx} non-orthogonal NORMAL.TANGENT "
                        f"(max_|n.t|={float(ortho):.5f} > 0.005)"
                    )
                checked_prims += 1
        report["tangent_primitives_checked"] = checked_prims

    report["slice4_material_extensions"] = check_slice4_material_extensions(doc, bin_bytes)
    return report


_APPEARANCE_ONLY_KHR_EXTENSIONS = (
    "KHR_materials_anisotropy",
    "KHR_materials_clearcoat",
    "KHR_materials_diffuse_transmission",
    "KHR_materials_ior",
    "KHR_materials_iridescence",
    "KHR_materials_sheen",
    "KHR_materials_specular",
    "KHR_materials_transmission",
    "KHR_materials_volume",
)


def check_slice4_material_extensions(doc, bin_bytes):
    """Check Slice 4 Khronos material extension schema, channel-packing, and extensionsRequired rules."""
    exts_used = set(doc.get("extensionsUsed") or [])
    exts_req = set(doc.get("extensionsRequired") or [])
    bad_req = sorted(ext for ext in _APPEARANCE_ONLY_KHR_EXTENSIONS if ext in exts_req)
    if bad_req:
        raise SystemExit(
            f"ANDON: appearance extension(s) {bad_req} forbidden in extensionsRequired; "
            "declare material appearance extensions in extensionsUsed only"
        )

    mats = doc.get("materials") or []
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    bvs = doc.get("bufferViews") or []
    checked = {"sheen": 0, "anisotropy": 0, "iridescence": 0}

    def _decode_png_mode_and_shape(tex_info, label):
        from PIL import Image as _PilImage

        if not isinstance(tex_info, dict) or "index" not in tex_info:
            raise SystemExit(f"ANDON: {label} missing valid texture index")
        ti = int(tex_info["index"])
        if ti < 0 or ti >= len(textures):
            raise SystemExit(f"ANDON: {label} texture index {ti} out of range")
        tobj = textures[ti]
        ii = tobj.get("source")
        if ii is None:
            return None, None
        if int(ii) < 0 or int(ii) >= len(images):
            raise SystemExit(f"ANDON: {label} image source {ii} out of range")
        im_obj = images[int(ii)]
        if str(im_obj.get("mimeType") or "") == "image/ktx2":
            return "KTX2", None
        bvi = im_obj.get("bufferView")
        if bvi is None or int(bvi) < 0 or int(bvi) >= len(bvs):
            raise SystemExit(f"ANDON: {label} bufferView {bvi} out of range")
        bv = bvs[int(bvi)]
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        pil_im = _PilImage.open(io.BytesIO(bytes(bin_bytes[off : off + ln])))
        return pil_im.mode, pil_im.size

    for mi, mat in enumerate(mats):
        m_exts = mat.get("extensions") or {}
        m_label = f"materials[{mi}] ({mat.get('name', mi)!r})"
        for ek in m_exts:
            if ek.startswith("KHR_materials_") and ek not in exts_used:
                raise SystemExit(f"ANDON: {m_label} uses {ek} without declaring it in extensionsUsed")

        if "KHR_materials_sheen" in m_exts:
            sh = m_exts["KHR_materials_sheen"] or {}
            scf = sh.get("sheenColorFactor", [0.0, 0.0, 0.0])
            if not isinstance(scf, list) or len(scf) != 3 or any(not (0.0 <= float(c) <= 1.0) for c in scf):
                raise SystemExit(f"ANDON: {m_label} KHR_materials_sheen sheenColorFactor out of [0, 1]^3: {scf}")
            srf = float(sh.get("sheenRoughnessFactor", 0.0))
            if not (0.0 <= srf <= 1.0):
                raise SystemExit(f"ANDON: {m_label} KHR_materials_sheen sheenRoughnessFactor out of [0, 1]: {srf}")
            if "sheenRoughnessTexture" in sh:
                mode_s, _ = _decode_png_mode_and_shape(sh["sheenRoughnessTexture"], f"{m_label}.sheenRoughnessTexture")
                if mode_s not in (None, "KTX2", "RGBA", "LA"):
                    raise SystemExit(
                        f"ANDON: {m_label} KHR_materials_sheen sheenRoughnessTexture has mode {mode_s!r} "
                        "(missing Alpha channel; Khronos spec reads sheen roughness from Alpha 'A')"
                    )
            checked["sheen"] += 1

        if "KHR_materials_anisotropy" in m_exts:
            an = m_exts["KHR_materials_anisotropy"] or {}
            ast_v = float(an.get("anisotropyStrength", 0.0))
            if not (0.0 <= ast_v <= 1.0):
                raise SystemExit(f"ANDON: {m_label} KHR_materials_anisotropy strength out of [0, 1]: {ast_v}")
            checked["anisotropy"] += 1

        if "KHR_materials_iridescence" in m_exts:
            if "KHR_materials_unlit" in m_exts or "KHR_materials_pbrSpecularGlossiness" in m_exts:
                raise SystemExit(
                    f"ANDON: {m_label} KHR_materials_iridescence cannot combine with unlit or pbrSpecularGlossiness"
                )
            ir = m_exts["KHR_materials_iridescence"] or {}
            ir_f = float(ir.get("iridescenceFactor", 0.0))
            ir_ior = float(ir.get("iridescenceIor", 1.3))
            t_min = float(ir.get("iridescenceThicknessMinimum", 100.0))
            t_max = float(ir.get("iridescenceThicknessMaximum", 400.0))
            if not (0.0 <= ir_f <= 1.0):
                raise SystemExit(f"ANDON: {m_label} KHR_materials_iridescence factor out of [0, 1]: {ir_f}")
            if ir_ior < 1.0:
                raise SystemExit(f"ANDON: {m_label} KHR_materials_iridescence IOR < 1.0: {ir_ior}")
            if t_min < 0.0 or t_max < t_min:
                raise SystemExit(
                    f"ANDON: {m_label} KHR_materials_iridescence invalid thickness bounds [{t_min}, {t_max}]"
                )
            checked["iridescence"] += 1

    return checked


def _check_pbr_and_materials(
    doc,
    bin_bytes,
    require_pbr=False,
    material_profile=None,
    surface_class=None,
    require_uv=False,
):
    mats = doc.get("materials") or []
    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if _is_col_node(n) and "mesh" in n
    }
    if require_pbr or require_uv or surface_class:
        tot_r_tris = 0
        unassigned = []
        for m_idx, mesh in enumerate(meshes):
            if m_idx in col_meshes:
                continue
            for p_idx, prim in enumerate(mesh.get("primitives") or []):
                tc = _prim_tri_count(doc, bin_bytes, prim)
                tot_r_tris += tc
                mat_i = prim.get("material")
                if mat_i is None or int(mat_i) < 0 or int(mat_i) >= len(mats):
                    unassigned.append(f"mesh {m_idx} prim {p_idx}")
        if unassigned and (surface_class or (require_pbr and tot_r_tris >= MIN_INTEGRITY_TRIS)):
            raise SystemExit(
                f"ANDON: untextured default-white render primitives missing material: {', '.join(unassigned[:5])}"
            )

    result = {}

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
            raise SystemExit(
                "ANDON: --require-pbr missing metallicRoughnessTexture; "
                "pack ORM maps with tools/pbr_material_pack.py"
            )
        if nrm_tex is None:
            raise SystemExit(
                "ANDON: --require-pbr missing normalTexture; "
                "bake or pack normal map with tools/pbr_material_pack.py"
            )
        orm_arr = _decode_embedded_image(doc, bin_bytes, mr_tex, "metallicRoughness")
        std_g = float(np.std(orm_arr[:, :, 1]))
        std_b = float(np.std(orm_arr[:, :, 2]))
        if std_g <= CHANNEL_STD_FLOOR and std_b <= CHANNEL_STD_FLOOR:
            raise SystemExit(
                f"ANDON: constant ORM map rejected (std_g={std_g:.5f}, std_b={std_b:.5f} <= {CHANNEL_STD_FLOOR}); "
                "pack spatially varying roughness/metallic with tools/pbr_material_pack.py"
            )
        result["pbr"] = {
            "orm_std_g": round(std_g, 6),
            "orm_std_b": round(std_b, 6),
            "has_normal_texture": True,
        }

    if surface_class:
        result["surface_pbr"] = _check_area_weighted_surface_pbr(doc, bin_bytes, surface_class)

    if material_profile is not None:
        raw_tokens = [p.strip() for p in str(material_profile).split(",")]
        if not raw_tokens or any(not tok for tok in raw_tokens):
            raise SystemExit(
                f"ANDON: --material-profile contains empty or blank token(s) in {material_profile!r}; "
                f"pass a non-empty CSV from {', '.join(MATERIAL_PROFILES)}"
            )
        requested = raw_tokens
        for prof in requested:
            if prof not in MATERIAL_PROFILES:
                raise SystemExit(
                    f"ANDON: unknown material profile {prof!r}; "
                    f"expected one of {', '.join(MATERIAL_PROFILES)}"
                )
            if not any(_material_matches_profile(m, prof) for m in mats):
                raise SystemExit(
                    f"ANDON: missing or out-of-spec material matching profile {prof!r}; "
                    "configure the required glTF material slot or adjust --material-profile"
                )
        result["material_profiles"] = requested

        if "glass_transmissive" in requested:
            exts_used = set(doc.get("extensionsUsed") or [])
            if EXT_TRANSMISSION not in exts_used:
                raise SystemExit(
                    f"ANDON: glass_transmissive requires {EXT_TRANSMISSION} in extensionsUsed"
                )
            glass_indices = {
                idx for idx, m in enumerate(mats) if _material_matches_profile(m, "glass_transmissive")
            }
            glass_pts = []
            interior_pts = []
            for mesh in doc.get("meshes") or []:
                for prim in mesh.get("primitives") or []:
                    attrs = prim.get("attributes") or {}
                    if "POSITION" not in attrs:
                        continue
                    pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
                    m_idx = prim.get("material")
                    if m_idx is not None and int(m_idx) in glass_indices:
                        glass_pts.append(pos)
                    elif m_idx is None or (
                        _material_matches_profile(mats[int(m_idx)], "opaque")
                        or _material_matches_profile(mats[int(m_idx)], "emissive")
                    ):
                        interior_pts.append(pos)
            if not glass_pts:
                raise SystemExit("ANDON: glass_transmissive profile has no mesh primitives")
            gv = np.vstack(glass_pts)
            g_lo = gv.min(axis=0)
            g_hi = gv.max(axis=0)
            pad = 0.05 * (g_hi - g_lo)
            e_lo = g_lo + pad
            e_hi = g_hi - pad
            inside_count = 0
            if interior_pts:
                iv = np.vstack(interior_pts)
                inside_mask = np.all(
                    (iv > e_lo[np.newaxis, :]) & (iv < e_hi[np.newaxis, :]),
                    axis=1,
                )
                inside_count = int(np.sum(inside_mask))
            if inside_count < MIN_GLASS_INTERIOR_VERTS:
                raise SystemExit(
                    f"ANDON: glass_transmissive encloses fewer than {MIN_GLASS_INTERIOR_VERTS} "
                    f"interior opaque/emissive vertices (got {inside_count})"
                )
            result["glass_interior_verts"] = inside_count

    return result


def _glb_tri_count_and_aabb(doc, bin_bytes):
    meshes = doc.get("meshes") or []
    col_mesh_indices = {
        int(node["mesh"])
        for node in (doc.get("nodes") or [])
        if _is_col_node(node) and "mesh" in node
    }
    tris = 0
    pts_list = []
    for m_idx, mesh in enumerate(meshes):
        if m_idx in col_mesh_indices:
            continue
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pts_list.append(read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64))
            tris += _prim_tri_count(doc, bin_bytes, prim)
    if not pts_list:
        raise SystemExit("ANDON: LOD GLB has no mesh geometry")
    pts = np.vstack(pts_list)
    return int(tris), pts.min(axis=0), pts.max(axis=0)


def _check_lod_tier(doc0, bin0, lod_tier, lod1_path=None, lod2_path=None, archetype="environment_prop"):
    if lod_tier == "none":
        return {"lod_tier": "none"}
    if lod_tier == "single":
        return {"lod_tier": "single"}
    if lod_tier != "lod0_2":
        raise SystemExit(f"ANDON: unsupported --lod-tier: {lod_tier}")
    if not lod1_path or not lod2_path:
        raise SystemExit("ANDON: --lod-tier lod0_2 requires both --lod1 and --lod2 GLB paths")

    t0, lo0, hi0 = _glb_tri_count_and_aabb(doc0, bin0)
    doc1, bin1 = read_glb(lod1_path)
    t1, lo1, hi1 = _glb_tri_count_and_aabb(doc1, bin1)
    doc2, bin2 = read_glb(lod2_path)
    t2, lo2, hi2 = _glb_tri_count_and_aabb(doc2, bin2)

    if t0 <= 0:
        raise SystemExit("ANDON: LOD0 has zero triangles")
    diag0 = float(np.linalg.norm(hi0 - lo0))
    if diag0 <= 0.0:
        raise SystemExit("ANDON: LOD0 has degenerate bounding box")
    if t1 <= 0:
        raise SystemExit("ANDON: LOD1 has zero triangles")
    if t2 <= 0:
        raise SystemExit("ANDON: LOD2 has zero triangles")
    if t1 > 0.50 * t0:
        raise SystemExit(f"ANDON: LOD1 triangles {t1} > 0.50 * LOD0 ({t0})")
    if t2 > 0.25 * t0:
        raise SystemExit(f"ANDON: LOD2 triangles {t2} > 0.25 * LOD0 ({t0})")
    if not (t2 < t1):
        raise SystemExit(f"ANDON: LOD2 triangles {t2} must be strictly less than LOD1 ({t1})")

    drift1 = float(max(np.linalg.norm(lo1 - lo0), np.linalg.norm(hi1 - hi0)) / diag0)
    drift2 = float(max(np.linalg.norm(lo2 - lo0), np.linalg.norm(hi2 - hi0)) / diag0)
    if drift1 > 0.02:
        raise SystemExit(f"ANDON: LOD1 AABB drift {drift1:.4f} > 0.02")
    if drift2 > 0.02:
        raise SystemExit(f"ANDON: LOD2 AABB drift {drift2:.4f} > 0.02")

    if t1 >= MIN_INTEGRITY_TRIS:
        _check_mesh_integrity_gates(doc1, bin1, archetype, label="LOD1", check_stalactites=False)
    if t2 >= MIN_INTEGRITY_TRIS:
        _check_mesh_integrity_gates(doc2, bin2, archetype, label="LOD2", check_stalactites=False)

    return {
        "lod_tier": "lod0_2",
        "lod0_tris": t0,
        "lod1_tris": t1,
        "lod2_tris": t2,
        "lod1_aabb_drift": round(drift1, 6),
        "lod2_aabb_drift": round(drift2, 6),
    }


def _rig_def_andon(msg):
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _load_rigid_armor_weights():
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import rigid_armor_weights as raw_mod

    return raw_mod


def _node_local_matrix(node):
    """Return 4x4 float64 local transform matrix for a glTF node."""
    if "matrix" in node:
        mat = node["matrix"]
        if len(mat) != 16:
            _rig_def_andon(
                f"node {node.get('name')!r} has invalid matrix length {len(mat)}"
            )
        return np.array(mat, dtype=np.float64).reshape((4, 4), order="F")

    t = np.array(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
    q = np.array(node.get("rotation", (0.0, 0.0, 0.0, 1.0)), dtype=np.float64)
    s = np.array(node.get("scale", (1.0, 1.0, 1.0)), dtype=np.float64)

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

    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rot * s[np.newaxis, :]
    m[:3, 3] = t
    return m


def _compute_node_world_transforms(doc):
    """Compute world 4x4 matrices and parent map for all glTF nodes."""
    nodes = doc.get("nodes") or []
    n = len(nodes)
    parent_of = {}
    for idx, node in enumerate(nodes):
        for child in node.get("children") or []:
            parent_of[int(child)] = idx

    world = [None] * n

    def resolve(idx, visiting):
        if world[idx] is not None:
            return world[idx]
        if idx in visiting:
            _rig_def_andon(f"cycle detected in glTF node hierarchy at node {idx}")
        visiting.add(idx)
        local = _node_local_matrix(nodes[idx])
        p = parent_of.get(idx)
        wmat = local if p is None else (resolve(p, visiting) @ local)
        visiting.remove(idx)
        world[idx] = wmat
        return wmat

    for idx in range(n):
        resolve(idx, set())
    return world, parent_of


def _axis_angle_matrix(axis, angle_rad):
    ax = np.asarray(axis, dtype=np.float64)
    nrm = float(np.linalg.norm(ax))
    if nrm <= 1e-12:
        ax = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    else:
        ax = ax / nrm
    kx, ky, kz = float(ax[0]), float(ax[1]), float(ax[2])
    k_mat = np.array(
        [[0.0, -kz, ky], [kz, 0.0, -kx], [-ky, kx, 0.0]],
        dtype=np.float64,
    )
    rot3 = (
        np.eye(3, dtype=np.float64)
        + math.sin(angle_rad) * k_mat
        + (1.0 - math.cos(angle_rad)) * (k_mat @ k_mat)
    )
    mat = np.eye(4, dtype=np.float64)
    mat[:3, :3] = rot3
    return mat


def _check_rig_deformation(
    doc,
    bin_bytes,
    archetype,
    *,
    max_pivot_dist=DEFAULT_MAX_PIVOT_DIST,
    max_dc_weight_diff=DEFAULT_MAX_DC_WEIGHT_DIFF,
    max_lbs_stretch=DEFAULT_MAX_LBS_STRETCH,
    check_portal_aperture=False,
    min_portal_width_m=1.50,
    min_portal_height_m=1.95,
    player_capsule_radius_m=0.22,
    walkgrid_cell_m=0.10,
    require_walkgrid_parity=False,
    require_tangents=False,
    forbid_orphaned_bufferviews=False,
):
    """Axis 2 rig deformation audit: pivot containment, DC walls, rigid plates, LBS bend."""
    skins = doc.get("skins") or []
    if not skins or not (skins[0].get("joints") or []):
        _rig_def_andon(
            "--check-rig-deformation requires a skinned GLB with non-empty skins[0].joints"
        )

    nodes = doc.get("nodes") or []
    joint_indices = [int(j) for j in skins[0]["joints"]]
    n_joints = len(joint_indices)
    for j_idx in joint_indices:
        if j_idx < 0 or j_idx >= len(nodes):
            _rig_def_andon(f"skins[0].joints index out of range: {j_idx}")
    joint_names = [str(nodes[j_idx].get("name") or f"node_{j_idx}") for j_idx in joint_indices]

    world_mats, parent_of = _compute_node_world_transforms(doc)
    joint_world_pos = np.stack([world_mats[j_idx][:3, 3] for j_idx in joint_indices], axis=0)

    col_meshes = {
        int(n["mesh"])
        for n in nodes
        if _is_col_node(n) and "mesh" in n
    }
    materials = doc.get("materials") or []
    skinned_prims = []
    for m_idx, mesh in enumerate(doc.get("meshes") or []):
        if m_idx in col_meshes:
            continue
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                continue
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            j_arr = read_accessor(doc, bin_bytes, int(attrs["JOINTS_0"])).astype(np.int64)
            w_idx = int(attrs["WEIGHTS_0"])
            w_acc = doc["accessors"][w_idx]
            w_arr = read_accessor(doc, bin_bytes, w_idx).astype(np.float64)
            w_comp = int(w_acc.get("componentType", 0))
            if w_comp == COMP_UNSIGNED_BYTE:
                w_arr = w_arr / 255.0
            elif w_comp == COMP_UNSIGNED_SHORT:
                w_arr = w_arr / 65535.0
            if len(pos) == 0 or j_arr.shape[1] != 4 or w_arr.shape[1] != 4:
                continue
            faces = _prim_faces(doc, bin_bytes, prim, len(pos))
            uvs = (
                read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
                if "TEXCOORD_0" in attrs
                else None
            )
            mat_i = prim.get("material")
            mat_idx = int(mat_i) if mat_i is not None and 0 <= int(mat_i) < len(materials) else None
            skinned_prims.append(
                {
                    "mesh_index": m_idx,
                    "prim_index": p_idx,
                    "pos": pos,
                    "faces": faces,
                    "joints": j_arr,
                    "weights": w_arr,
                    "uvs": uvs,
                    "mat_idx": mat_idx,
                }
            )

    if not skinned_prims:
        _rig_def_andon(
            "--check-rig-deformation requires at least one mesh primitive with JOINTS_0 and WEIGHTS_0"
        )

    raw_mod = _load_rigid_armor_weights()

    all_v_list = []
    all_f_list = []
    all_j_list = []
    all_w_list = []
    v_off = 0
    for sp in skinned_prims:
        all_v_list.append(sp["pos"])
        all_j_list.append(sp["joints"])
        all_w_list.append(sp["weights"])
        if len(sp["faces"]) > 0:
            all_f_list.append(sp["faces"] + v_off)
        v_off += len(sp["pos"])

    all_verts = np.vstack(all_v_list)
    all_joints = np.vstack(all_j_list)
    all_weights = np.vstack(all_w_list)
    all_faces = (
        np.vstack(all_f_list) if all_f_list else np.zeros((0, 3), dtype=np.int64)
    )

    if int(np.sum((all_joints < 0) | (all_joints >= n_joints))) > 0:
        _rig_def_andon("out-of-range JOINTS_0 indices encountered during --check-rig-deformation")

    # 1. World-space joint-pivot surface containment
    try:
        pivot_res = raw_mod.verify_joint_pivots_inside_surface(
            all_verts,
            joint_world_pos,
            max_dist_m=float(max_pivot_dist),
            joint_names=joint_names,
        )
    except SystemExit as exc:
        msg = str(exc.code)
        if msg.startswith("ANDON:"):
            sys.stderr.write(f"{msg}\n")
            raise SystemExit(4) from None
        _rig_def_andon(msg)

    pivot_info = {
        "ok": True,
        "joint_count": int(n_joints),
        "max_pivot_to_surface_m": round(float(pivot_res["max_pivot_to_surface_m"]), 6),
        "threshold_m": float(max_pivot_dist),
    }

    # 2. Back-to-back Dual-Contouring double-wall skin-weight agreement
    dc_pair_count = 0
    dc_max_l1 = 0.0
    dc_p95_l1 = 0.0
    dc_divergent = 0
    if len(all_faces) > 0:
        vn = raw_mod._recompute_welded_vertex_normals(all_verts, all_faces)
        tree = cKDTree(all_verts)
        dc_pairs = tree.query_pairs(r=DC_WALL_RADIUS_M, output_type="ndarray")
        if len(dc_pairs) > 0:
            du, dv = dc_pairs[:, 0], dc_pairs[:, 1]
            dvec = all_verts[dv] - all_verts[du]
            dot_u = np.sum(dvec * vn[du], axis=1)
            dot_v = np.sum((-dvec) * vn[dv], axis=1)
            ndot = np.sum(vn[du] * vn[dv], axis=1)
            is_solid_wall = (dot_u < -0.0004) & (dot_v < -0.0004) & (ndot < -0.25)
            if np.any(is_solid_wall):
                su = du[is_solid_wall]
                sv = dv[is_solid_wall]
                dc_pair_count = int(len(su))
                uniq_v, inv = np.unique(np.concatenate([su, sv]), return_inverse=True)
                w_dense = np.zeros((len(uniq_v), n_joints), dtype=np.float64)
                ju_sub = all_joints[uniq_v]
                wu_sub = all_weights[uniq_v]
                row_idx = np.arange(len(uniq_v))
                for slot in range(4):
                    np.add.at(w_dense, (row_idx, ju_sub[:, slot]), wu_sub[:, slot])
                half = len(su)
                diff_l1 = np.sum(np.abs(w_dense[inv[:half]] - w_dense[inv[half:]]), axis=1)
                dc_max_l1 = float(np.max(diff_l1))
                dc_p95_l1 = float(np.percentile(diff_l1, 95.0))
                dc_divergent = int(np.sum(diff_l1 > float(max_dc_weight_diff)))
                if dc_max_l1 > float(max_dc_weight_diff):
                    _rig_def_andon(
                        f"DC double-wall weight divergence L1={dc_max_l1:.4f} > "
                        f"{float(max_dc_weight_diff):.4f} across {dc_divergent}/{dc_pair_count} "
                        f"back-to-back wall pairs (radius={DC_WALL_RADIUS_M}m); "
                        "run tools/rigid_armor_weights.py (compute_lse_geodesic_skin_weights with "
                        "dc_wall_radius_m=0.009) to pair inner/outer cavity walls"
                    )

    dc_info = {
        "ok": True,
        "radius_m": DC_WALL_RADIUS_M,
        "pair_count": dc_pair_count,
        "max_weight_l1": round(dc_max_l1, 6),
        "p95_weight_l1": round(dc_p95_l1, 6),
        "divergent_pairs": dc_divergent,
        "threshold": float(max_dc_weight_diff),
    }

    # 3. Rigid metallic-plate weight purity check
    mr_tex_cache = {}
    islands_checked = 0
    min_dom_conc = 1.0
    for sp in skinned_prims:
        mat_idx = sp["mat_idx"]
        if mat_idx is None or len(sp["faces"]) == 0:
            continue
        pbr = materials[mat_idx].get("pbrMetallicRoughness") or {}
        metallic = None
        metal_thresh = 0.55
        if "metallicRoughnessTexture" in pbr and sp["uvs"] is not None:
            mr_ref = pbr["metallicRoughnessTexture"]
            t_key = int(mr_ref.get("index", -1))
            if t_key not in mr_tex_cache:
                mr_tex_cache[t_key] = _decode_embedded_image(
                    doc, bin_bytes, mr_ref, "metallicRoughness"
                )
            mr_img = mr_tex_cache[t_key]
            mh, mw = mr_img.shape[:2]
            u_wrap = np.mod(sp["uvs"][:, 0], 1.0)
            v_wrap = np.mod(sp["uvs"][:, 1], 1.0)
            px = np.clip(np.round(u_wrap * float(mw - 1)).astype(np.int64), 0, mw - 1)
            py = np.clip(np.round(v_wrap * float(mh - 1)).astype(np.int64), 0, mh - 1)
            m_fac = float(pbr.get("metallicFactor", 1.0))
            metallic = np.clip(mr_img[py, px, 2].astype(np.float64) * m_fac, 0.0, 1.0)
            metal_thresh = 0.55
        elif "metallicFactor" in pbr:
            m_fac = float(pbr["metallicFactor"])
            metal_thresh = 0.55 if archetype == "biped_armored" else 0.75
            metallic = np.full(len(sp["pos"]), np.clip(m_fac, 0.0, 1.0), dtype=np.float64)

        if metallic is None:
            continue
        metallic_mask = metallic >= metal_thresh
        if int(np.count_nonzero(metallic_mask)) < 24:
            continue
        islands, _ = raw_mod._find_metallic_islands(sp["faces"], metallic_mask, min_island_verts=24)
        if not islands:
            continue
        area_w = raw_mod._vertex_area_weights(sp["pos"], sp["faces"], len(sp["pos"]))
        j_p = sp["joints"]
        w_p = sp["weights"]
        for island_id, island_verts in enumerate(islands):
            joint_totals = {}
            for v in island_verts:
                vw = float(area_w[v])
                for slot in range(4):
                    wt = float(w_p[v, slot])
                    if wt > 0.0:
                        jid = int(j_p[v, slot])
                        joint_totals[jid] = joint_totals.get(jid, 0.0) + wt * vw
            if not joint_totals:
                continue
            dom_joint = max(joint_totals.items(), key=lambda item: (item[1], -item[0]))[0]
            dom_shares = []
            for v in island_verts:
                share = 0.0
                for slot in range(4):
                    if int(j_p[v, slot]) == dom_joint:
                        share += float(w_p[v, slot])
                dom_shares.append(share)
            mean_dom = float(np.mean(dom_shares))
            islands_checked += 1
            if mean_dom < min_dom_conc:
                min_dom_conc = mean_dom
            if mean_dom < RIGID_PLATE_DOMINANT_FLOOR:
                _rig_def_andon(
                    f"rigid metallic plate island {island_id} ({len(island_verts)} verts on "
                    f"mesh {sp['mesh_index']} prim {sp['prim_index']}) has low dominant-joint "
                    f"concentration {mean_dom:.4f} < {RIGID_PLATE_DOMINANT_FLOOR:.2f} "
                    "(unlocked rubber-stretching plate); run tools/rigid_armor_weights.py "
                    "--mode dominant or --mode shoulder_blend"
                )

    plate_info = {
        "ok": True,
        "islands_checked": int(islands_checked),
        "min_dominant_weight": round(float(min_dom_conc), 6),
        "threshold": RIGID_PLATE_DOMINANT_FLOOR,
    }

    # 4. Bounded synthetic 45-degree hinge-bend LBS triangle-edge stretch check
    node_to_joint = {node_idx: ji for ji, node_idx in enumerate(joint_indices)}
    joint_parent = [None] * n_joints
    joint_children = [[] for _ in range(n_joints)]
    for ji, node_idx in enumerate(joint_indices):
        cur = parent_of.get(node_idx)
        while cur is not None:
            if cur in node_to_joint:
                pj = node_to_joint[cur]
                joint_parent[ji] = pj
                joint_children[pj].append(ji)
                break
            cur = parent_of.get(cur)

    def _subtree(root_j):
        out = {root_j}
        stack = [root_j]
        while stack:
            cur_j = stack.pop()
            for ch in joint_children[cur_j]:
                if ch not in out:
                    out.add(ch)
                    stack.append(ch)
        return out

    active_joints = set()
    active_mask = all_weights > 0.10
    if np.any(active_mask):
        active_joints = {int(j) for j in np.unique(all_joints[active_mask])}

    named_hinges = []
    fallback_hinges = []
    for ji, jname in enumerate(joint_names):
        low = jname.lower()
        if ji == 0 and n_joints > 1 and joint_parent[ji] is None:
            continue
        if any(tok in low for tok in HINGE_JOINT_TOKENS):
            named_hinges.append(ji)
        else:
            fallback_hinges.append(ji)

    active_named = [ji for ji in named_hinges if ji in active_joints]
    active_fallback = [ji for ji in fallback_hinges if ji in active_joints]
    candidates = active_named + active_fallback
    if not candidates and n_joints > 1:
        candidates = (named_hinges + fallback_hinges)[:2]
    selected_hinges = candidates[:6]

    frames = []
    tested_names = []
    angle_rad = math.radians(HINGE_BEND_DEG)
    for ji in selected_hinges:
        pivot = joint_world_pos[ji]
        bone_vec = None
        if joint_parent[ji] is not None:
            bone_vec = pivot - joint_world_pos[joint_parent[ji]]
        elif joint_children[ji]:
            bone_vec = joint_world_pos[joint_children[ji][0]] - pivot
        axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if bone_vec is not None:
            b_norm = float(np.linalg.norm(bone_vec))
            if b_norm > 1e-6 and abs(float(bone_vec[0]) / b_norm) > 0.85:
                axis = np.array([0.0, 0.0, 1.0], dtype=np.float64)

        t_to = np.eye(4, dtype=np.float64)
        t_to[:3, 3] = pivot
        t_from = np.eye(4, dtype=np.float64)
        t_from[:3, 3] = -pivot
        t_bend = t_to @ _axis_angle_matrix(axis, angle_rad) @ t_from

        sub = _subtree(ji)
        frame = np.repeat(np.eye(4, dtype=np.float64)[None, ...], n_joints, axis=0)
        for sj in sub:
            frame[sj] = t_bend
        frames.append(frame)
        tested_names.append(joint_names[ji])

    lbs_max = 1.0
    lbs_p99 = 1.0
    lbs_min_ratio = 1.0
    if frames and len(all_faces) > 0:
        lbs_res = raw_mod.audit_lbs_triangle_edge_stretch(
            all_verts,
            all_faces,
            all_joints,
            all_weights,
            np.stack(frames, axis=0),
        )
        lbs_max = float(lbs_res["max_edge_stretch"])
        lbs_p99 = float(lbs_res["p99_edge_stretch"])
        lbs_min_ratio = float(lbs_res["min_edge_ratio"])
        if lbs_max > float(max_lbs_stretch):
            _rig_def_andon(
                f"synthetic {HINGE_BEND_DEG:.0f}-deg hinge-bend LBS max_edge_stretch={lbs_max:.4f} > "
                f"{float(max_lbs_stretch):.4f} across joints {tested_names} "
                "(cross-limb weight leak or unbridged inner wall); "
                "re-solve geodesic weights with tools/rigid_armor_weights.py"
            )

    lbs_info = {
        "ok": True,
        "angle_deg": HINGE_BEND_DEG,
        "joints_tested": tested_names,
        "max_edge_stretch": round(lbs_max, 6),
        "p99_edge_stretch": round(lbs_p99, 6),
        "min_edge_ratio": round(lbs_min_ratio, 6),
        "threshold": float(max_lbs_stretch),
    }

    return {
        "ok": True,
        "pivot_containment": pivot_info,
        "dc_double_wall": dc_info,
        "rigid_plate_purity": plate_info,
        "lbs_hinge_stretch": lbs_info,
    }


def _face_rig_andon(clause: str, msg: str) -> None:
    sys.stderr.write(f"ANDON: [FACE_RIG:{clause}] {msg}\n")
    raise SystemExit(4)


def _check_face_rig(doc, bin_bytes, *, allow_asymmetric_eyes=False):
    """Axis 2 --check-face-rig: Clauses F1-F5 for musculature-aware 478-point facial rigs."""
    import face_muscle_rig as fmr

    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    skins = doc.get("skins") or []
    if not skins:
        _face_rig_andon("F1", "GLB has no skins[0]; --check-face-rig requires a skinned rig")

    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}
    for req_n in FACE_NODE_NAMES:
        if req_n not in nodes_by_name:
            _face_rig_andon("F1", f"missing required face node {req_n!r}")

    head_candidates = [
        i for i, n in enumerate(nodes)
        if str(n.get("name", "")).lower() in ("head", "mixamorig:head")
    ]
    if not head_candidates:
        _face_rig_andon("F1", "head node is absent from GLB")
    head_idx = head_candidates[0]
    jaw_idx = nodes_by_name["jaw"]
    eye_l_idx = nodes_by_name["socket_eye_l"]
    eye_r_idx = nodes_by_name["socket_eye_r"]

    joint_nodes = [int(j) for j in (skins[0].get("joints") or [])]
    if jaw_idx not in joint_nodes:
        _face_rig_andon("F2", "jaw node is absent from skins[0].joints (unweighted placeholder jaw)")
    jaw_slot = joint_nodes.index(jaw_idx)

    worlds, _ = fmr.compute_node_world_matrices(doc)
    p_jaw = worlds[jaw_idx][:3, 3]
    p_el = worlds[eye_l_idx][:3, 3]
    p_er = worlds[eye_r_idx][:3, 3]
    iod_m = float(np.linalg.norm(p_el - p_er))

    # Locate head mesh carrying facial targetNames
    head_m_idx = None
    for m_i, m_obj in enumerate(meshes):
        tn = list((m_obj.get("extras") or {}).get("targetNames") or [])
        if len(tn) >= len(MORPH_TARGET_NAMES) and tuple(tn[: len(MORPH_TARGET_NAMES)]) == MORPH_TARGET_NAMES:
            head_m_idx = m_i
            break
    if head_m_idx is None:
        _face_rig_andon("F2", f"no mesh carries extras.targetNames starting with {list(MORPH_TARGET_NAMES)}")

    head_mesh = meshes[head_m_idx]
    target_names = list((head_mesh.get("extras") or {}).get("targetNames") or [])
    mats_all = doc.get("materials") or []
    skin_prims = []
    for cand_pr in head_mesh.get("primitives") or []:
        cat = cand_pr.get("attributes") or {}
        if "POSITION" not in cat or "JOINTS_0" not in cat or "WEIGHTS_0" not in cat:
            continue
        mi_c = cand_pr.get("material")
        mn_c = (
            str(mats_all[int(mi_c)].get("name") or "").lower()
            if (mi_c is not None and 0 <= int(mi_c) < len(mats_all))
            else ""
        )
        if any(tok in mn_c for tok in ("mouth", "cavity", "oral")):
            continue
        skin_prims.append(cand_pr)
    if not skin_prims:
        skin_prims = [head_mesh["primitives"][0]]

    pos_parts, tri_parts, j_parts, w_parts = [], [], [], []
    delta_parts = {tn: [] for tn in target_names}
    v_off_h = 0
    for spr_h in skin_prims:
        sat_h = spr_h["attributes"]
        p_chunk = read_accessor(doc, bin_bytes, int(sat_h["POSITION"])).astype(np.float64)
        if "indices" in spr_h:
            t_chunk = read_accessor(doc, bin_bytes, int(spr_h["indices"])).reshape(-1, 3).astype(np.int64) + v_off_h
        else:
            t_chunk = np.arange(len(p_chunk), dtype=np.int64).reshape(-1, 3) + v_off_h
        j_chunk = read_accessor(doc, bin_bytes, int(sat_h["JOINTS_0"])).astype(np.int64)
        w_chunk = read_accessor(doc, bin_bytes, int(sat_h["WEIGHTS_0"])).astype(np.float64)
        if doc["accessors"][int(sat_h["WEIGHTS_0"])].get("normalized"):
            mw_c = np.max(w_chunk)
            if mw_c > 1.5:
                w_chunk = w_chunk / (255.0 if mw_c <= 255.5 else 65535.0)
        pos_parts.append(p_chunk)
        tri_parts.append(t_chunk)
        j_parts.append(j_chunk)
        w_parts.append(w_chunk)
        spr_tgts = spr_h.get("targets") or []
        for ti_h, tn in enumerate(target_names):
            if ti_h < len(spr_tgts) and "POSITION" in spr_tgts[ti_h]:
                delta_parts[tn].append(read_accessor(doc, bin_bytes, int(spr_tgts[ti_h]["POSITION"])).astype(np.float64))
            else:
                delta_parts[tn].append(np.zeros_like(p_chunk))
        v_off_h += len(p_chunk)

    h_pos = np.vstack(pos_parts)
    h_tris = np.vstack(tri_parts)
    h_joints = np.vstack(j_parts)
    h_weights = np.vstack(w_parts)

    # Clause F1: Orbital & TMJ head-hull proximity + distinct bilateral eye sockets
    # Measure head envelope over all head/jaw/eye-weighted vertices across skinned character primitives
    # so both unsplit full-body meshes and front-mask split meshes (e.g. hero_head_detail_mat + cranial body)
    # evaluate orbital/TMJ pivots against the full 3D cranial envelope rather than torso or front-only slice.
    head_family_slots = [
        si
        for si, jn in enumerate(joint_nodes)
        if jn in (head_idx, jaw_idx, eye_l_idx, eye_r_idx)
        or any(tok in str(nodes[jn].get("name", "")).lower() for tok in ("head", "jaw", "eye", "tongue"))
    ]
    if head_family_slots:
        env_chunks = []
        skinned_mesh_ids = {int(n["mesh"]) for n in nodes if "mesh" in n and "skin" in n}
        if not skinned_mesh_ids:
            skinned_mesh_ids = {head_m_idx}
        for sm_i in sorted(skinned_mesh_ids):
            if sm_i < 0 or sm_i >= len(meshes):
                continue
            for spr in meshes[sm_i].get("primitives") or []:
                sat = spr.get("attributes") or {}
                if "POSITION" not in sat or "JOINTS_0" not in sat or "WEIGHTS_0" not in sat:
                    continue
                sp = read_accessor(doc, bin_bytes, int(sat["POSITION"])).astype(np.float64)
                sj = read_accessor(doc, bin_bytes, int(sat["JOINTS_0"])).astype(np.int64)
                sw = read_accessor(doc, bin_bytes, int(sat["WEIGHTS_0"])).astype(np.float64)
                if doc["accessors"][int(sat["WEIGHTS_0"])].get("normalized"):
                    mw = np.max(sw)
                    if mw > 1.5:
                        sw = sw / (255.0 if mw <= 255.5 else 65535.0)
                sw_sum = np.sum(np.where(np.isin(sj, head_family_slots), sw, 0.0), axis=1)
                smask = sw_sum > 0.25
                if np.any(smask):
                    env_chunks.append(sp[smask])
        if env_chunks:
            h_pos_env_cand = np.vstack(env_chunks)
            h_pos_env = h_pos_env_cand if len(h_pos_env_cand) >= 8 else h_pos
        else:
            h_pos_env = h_pos
    else:
        h_pos_env = h_pos
    h_tree = cKDTree(h_pos_env)
    h_lo = np.min(h_pos_env, axis=0)
    h_hi = np.max(h_pos_env, axis=0)
    h_ext = h_hi - h_lo
    h_span = max(float(h_ext[1]), 0.05)
    # Interior central pivots (such as the inter-condylar jaw midpoint on a hollow head shell)
    # can sit up to one head half-radius from outer skin while remaining inside [h_lo, h_hi].
    max_outside_aabb = max(0.025, 0.12 * h_span)
    max_surf_dist = max(0.095, 0.55 * float(np.max(h_ext)))
    for label, pt_w in (("jaw", p_jaw), ("socket_eye_l", p_el), ("socket_eye_r", p_er)):
        outside_vec = np.maximum(0.0, np.maximum(h_lo - pt_w, pt_w - h_hi))
        outside_dist = float(np.linalg.norm(outside_vec))
        dist_s, _ = h_tree.query(pt_w, k=1)
        if outside_dist > max_outside_aabb or float(dist_s) > max_surf_dist:
            _face_rig_andon(
                "F1",
                f"{label} pivot sits outside head envelope "
                f"(outside_aabb={outside_dist:.4f} m > {max_outside_aabb:.4f} m, surf_dist={float(dist_s):.4f} m)",
            )
    min_eye_sep = max(0.015, 0.10 * h_span)
    if iod_m < min_eye_sep:
        _face_rig_andon("F1", f"shared or collapsed eye socket centroids (iod={iod_m:.5f} m < {min_eye_sep:.5f} m)")

    head_mid_x = float(0.5 * (np.min(h_pos_env[:, 0]) + np.max(h_pos_env[:, 0])))
    asym_x = abs((float(p_el[0]) - head_mid_x) + (float(p_er[0]) - head_mid_x))
    max_asym = max(0.012, 0.08 * h_span)
    if not allow_asymmetric_eyes and asym_x > max_asym:
        _face_rig_andon("F1", f"bilateral eye socket X-asymmetry {asym_x:.5f} m > {max_asym:.5f} m")

    # Also verify distinct eye_l / eye_r mesh centroids when split_spheres mesh nodes are present
    if (
        "eye_l" in nodes_by_name
        and "eye_r" in nodes_by_name
        and "mesh" in nodes[nodes_by_name["eye_l"]]
        and "mesh" in nodes[nodes_by_name["eye_r"]]
    ):
        el_m = meshes[int(nodes[nodes_by_name["eye_l"]]["mesh"])]["primitives"][0]
        er_m = meshes[int(nodes[nodes_by_name["eye_r"]]["mesh"])]["primitives"][0]
        c_el = np.mean(read_accessor(doc, bin_bytes, int(el_m["attributes"]["POSITION"])), axis=0)
        c_er = np.mean(read_accessor(doc, bin_bytes, int(er_m["attributes"]["POSITION"])), axis=0)
        if float(np.linalg.norm(c_el - c_er)) < min_eye_sep:
            _face_rig_andon("F1", "split eyeball meshes eye_l and eye_r share a collapsed centroid")

    # Load morph target deltas across all outer skin primitives of head_mesh
    deltas_by_name = {tn: np.vstack(delta_parts[tn]) for tn in target_names}

    # Clause F2: Three-Arm Stomion Parting Independence (morph-only, jaw-only, combined)
    jaw_delta = deltas_by_name["jaw_open"]
    jaw_v_weight = np.sum(np.where(h_joints == jaw_slot, h_weights, 0.0), axis=1)
    if float(np.max(jaw_v_weight)) < 0.05:
        _face_rig_andon("F2", "jaw joint has zero effective vertex skin weights (< 0.05 max)")

    # Identify upper-lip philtrum vs lower-lip stomion sample sets
    bdoc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1")
    front_sign = -1.0 if str(((bdoc or {}).get("coordinates") or {}).get("front_axis", "+Z")).startswith("-") else 1.0
    h_prim_tree = cKDTree(h_pos)
    if isinstance(bdoc, dict) and "mp478_013" in (bdoc.get("points") or {}) and "mp478_014" in (bdoc.get("points") or {}):
        p_up = np.asarray(bdoc["points"]["mp478_013"]["position_m"], dtype=np.float64)
        p_lo = np.asarray(bdoc["points"]["mp478_014"]["position_m"], dtype=np.float64)
        _, i_up = h_prim_tree.query(p_up, k=min(4, len(h_pos)))
        _, i_lo = h_prim_tree.query(p_lo, k=min(4, len(h_pos)))
        up_ids = np.atleast_1d(i_up)
        lo_ids = np.atleast_1d(i_lo)
        # Ensure lo_ids sit strictly on the downward-moving mandibular/lower-lip side
        cand_lo = np.flatnonzero((jaw_delta[:, 1] < -1e-4) | (jaw_v_weight > 0.15))
        if len(cand_lo) > 0:
            d_cand = np.linalg.norm(h_pos[cand_lo] - p_lo[None, :], axis=1)
            lo_ids = cand_lo[np.argsort(d_cand)[: min(6, len(cand_lo))]]
        cand_up = np.flatnonzero((np.abs(jaw_delta[:, 1]) <= 0.20 * max(float(np.max(-jaw_delta[:, 1])), 1e-5)) & (jaw_v_weight < 0.05))
        if len(cand_up) > 0:
            d_up = np.linalg.norm(h_pos[cand_up] - p_up[None, :], axis=1)
            up_ids = cand_up[np.argsort(d_up)[: min(6, len(cand_up))]]
    else:
        lo_ids = np.argsort(jaw_delta[:, 1])[:6]
        up_ids = np.flatnonzero(np.abs(jaw_delta[:, 1]) <= 1e-5)[:6]
        if len(up_ids) == 0:
            up_ids = np.argsort(-h_pos[:, 1])[:6]

    # Arm 2A: morph-only
    up_dy_morph = float(np.mean(jaw_delta[up_ids, 1]))
    lo_dy_morph = float(np.mean(jaw_delta[lo_ids, 1]))
    morph_only_gain = up_dy_morph - lo_dy_morph
    if morph_only_gain <= 0.002:
        _face_rig_andon("F2", f"morph-only jaw_open stomion parting gain {morph_only_gain:.5f} m <= 0.002 m")
    if abs(min(0.0, up_dy_morph)) > 0.25 * abs(lo_dy_morph):
        _face_rig_andon(
            "F2",
            f"upper-lip downward drag {abs(min(0.0, up_dy_morph)):.5f} m exceeds 25% of lower-lip travel {abs(lo_dy_morph):.5f} m",
        )

    # Arm 2B: jaw-only 30-deg curved TMJ rotation (transformed into head parent frame + composed with bind_rot)
    base_jq = list(nodes[jaw_idx].get("rotation") or [0.0, 0.0, 0.0, 1.0])
    q_tmj, dt_tmj = fmr.evaluate_curved_tmj_transform(
        math.radians(30.0),
        iod_m=iod_m,
        front_z_sign=front_sign,
        parent_world_rot_3x3=worlds[head_idx][:3, :3],
        bind_rot_xyzw=base_jq,
    )
    pose_doc = json.loads(json.dumps({"nodes": nodes}))
    base_jt = list(nodes[jaw_idx].get("translation") or [0.0, 0.0, 0.0])
    pose_doc["nodes"][jaw_idx]["rotation"] = q_tmj
    pose_doc["nodes"][jaw_idx]["translation"] = [base_jt[k] + dt_tmj[k] for k in range(3)]
    dyn_worlds, _ = fmr.compute_node_world_matrices(pose_doc)
    ibm_raw = read_accessor(doc, bin_bytes, int(skins[0]["inverseBindMatrices"])).astype(np.float64)
    ibms = [r.reshape(4, 4, order="F") for r in ibm_raw]
    skin_mats = [dyn_worlds[jn] @ ibms[si] for si, jn in enumerate(joint_nodes)]

    def _apply_lbs(v_in, j_arr, w_arr):
        hom = np.concatenate([v_in, np.ones((len(v_in), 1), dtype=np.float64)], axis=1)
        out = np.zeros_like(v_in)
        for k in range(4):
            wk = w_arr[:, k]
            act = wk > 1e-6
            if not np.any(act):
                continue
            for sl in np.unique(j_arr[act, k]):
                sel = act & (j_arr[:, k] == sl)
                out[sel] += wk[sel, None] * (hom[sel] @ skin_mats[int(sl)][:3, :].T)
        return out

    v_jaw_only = _apply_lbs(h_pos, h_joints, h_weights)
    jaw_only_gain = float(np.mean((v_jaw_only[up_ids, 1] - h_pos[up_ids, 1])) - np.mean((v_jaw_only[lo_ids, 1] - h_pos[lo_ids, 1])))
    if jaw_only_gain <= 0.001:
        _face_rig_andon("F2", f"jaw-only 30-deg TMJ opening produced insufficient parting ({jaw_only_gain:.5f} m)")

    # Arm 2C: combined morph + 30-deg curved TMJ
    v_comb = _apply_lbs(h_pos + jaw_delta, h_joints, h_weights)
    comb_gain = float(np.mean(v_comb[up_ids, 1] - h_pos[up_ids, 1]) - np.mean(v_comb[lo_ids, 1] - h_pos[lo_ids, 1]))
    min_comb_gain = min(0.012, 0.16 * iod_m)
    if comb_gain < min_comb_gain:
        _face_rig_andon("F2", f"combined jaw_open + 30-deg TMJ parting {comb_gain:.5f} m < {min_comb_gain:.5f} m")

    # Clause F3: smile / frown Non-Collinearity + Mentalis Chin-Boss +Y Lift
    d_smile = deltas_by_name["smile"].reshape(-1)
    d_frown = deltas_by_name["frown"].reshape(-1)
    ns = float(np.linalg.norm(d_smile))
    nf = float(np.linalg.norm(d_frown))
    if ns <= 1e-7 or nf <= 1e-7:
        _face_rig_andon("F3", "smile or frown morph has zero norm")
    cos_sf = float(np.dot(d_smile, d_frown) / (ns * nf))
    if cos_sf <= -0.65:
        _face_rig_andon(
            "F3",
            f"frown is collinearly inverted smile (cos={cos_sf:.4f} <= -0.65); use anatomical DAO + mentalis",
        )
    max_frown_y = float(np.max(deltas_by_name["frown"][:, 1]))
    if max_frown_y <= 1e-5:
        _face_rig_andon("F3", f"frown lacks positive mentalis chin-boss +Y lift (max_dy={max_frown_y:.6f} m)")

    # Clause F4: Neck-Seam Zero-Delta Lock & Equal World-Space Seam Deformation
    head_sub_nodes = fmr._collect_node_subtree(nodes, head_idx)
    head_sub_slots = np.asarray(
        sorted({si for si, jn in enumerate(joint_nodes) if int(jn) in head_sub_nodes}),
        dtype=np.int64,
    )
    seam_prim_idx = int((head_mesh.get("extras") or {}).get("seam_head_prim_index", 0))
    if 0 <= seam_prim_idx < len(head_mesh["primitives"]) and seam_prim_idx != 0:
        s_prim = head_mesh["primitives"][seam_prim_idx]
        s_at = s_prim["attributes"]
        s_pos = read_accessor(doc, bin_bytes, int(s_at["POSITION"])).astype(np.float64)
        s_joints = read_accessor(doc, bin_bytes, int(s_at["JOINTS_0"])).astype(np.int64)
        s_weights = read_accessor(doc, bin_bytes, int(s_at["WEIGHTS_0"])).astype(np.float64)
        if doc["accessors"][int(s_at["WEIGHTS_0"])].get("normalized"):
            m_sw = np.max(s_weights)
            if m_sw > 1.5:
                s_weights = s_weights / (255.0 if m_sw <= 255.5 else 65535.0)
        s_deltas = {}
        for tn, tobj in zip(target_names, s_prim.get("targets") or []):
            s_deltas[tn] = (
                read_accessor(doc, bin_bytes, int(tobj["POSITION"])).astype(np.float64)
                if "POSITION" in tobj
                else np.zeros_like(s_pos)
            )
        s_v_comb = _apply_lbs(s_pos + s_deltas.get("jaw_open", np.zeros_like(s_pos)), s_joints, s_weights)
    else:
        s_pos = h_pos
        s_joints = h_joints
        s_weights = h_weights
        s_deltas = deltas_by_name
        s_v_comb = v_comb

    non_head_jaw_w = np.sum(
        np.where(~np.isin(s_joints, head_sub_slots), s_weights, 0.0),
        axis=1,
    )
    neck_mask = non_head_jaw_w >= 0.50
    seam_pairs = list((head_mesh.get("extras") or {}).get("seam_vertex_pairs") or [])
    seam_head_ids = [int(pair[1]) for pair in seam_pairs if len(pair) == 2 and 0 <= int(pair[1]) < len(s_pos)]
    locked_check = neck_mask.copy()
    if seam_head_ids:
        locked_check[seam_head_ids] = True

    max_seam_morph_delta = 0.0
    if np.any(locked_check):
        for tn, d_arr in s_deltas.items():
            md = float(np.max(np.linalg.norm(d_arr[locked_check], axis=1)))
            if md > max_seam_morph_delta:
                max_seam_morph_delta = md
            if md > 1e-6:
                _face_rig_andon("F4", f"morph target {tn!r} leaks {md:.6f} m onto neck/seam vertices (> 1e-6 m)")

    neck_locked_vertex_count = int(np.sum(locked_check))
    max_seam_world_gap: float | None = None
    seam_world_gap_status = "NOT_APPLICABLE_PRE_SPLIT"
    if seam_pairs and head_m_idx != 0:
        b_prim = meshes[0]["primitives"][0]
        b_attrs = b_prim["attributes"]
        b_pos = read_accessor(doc, bin_bytes, int(b_attrs["POSITION"])).astype(np.float64)
        b_joints = read_accessor(doc, bin_bytes, int(b_attrs["JOINTS_0"])).astype(np.int64)
        b_weights = read_accessor(doc, bin_bytes, int(b_attrs["WEIGHTS_0"])).astype(np.float64)
        b_world_def = _apply_lbs(b_pos, b_joints, b_weights)
        b_idx_arr = np.array([int(p[0]) for p in seam_pairs], dtype=np.int64)
        h_idx_arr = np.array([int(p[1]) for p in seam_pairs], dtype=np.int64)
        valid_sp = (b_idx_arr < len(b_world_def)) & (h_idx_arr < len(s_v_comb))
        if np.any(valid_sp):
            seam_world_gap_status = "MEASURED"
            gaps = np.linalg.norm(b_world_def[b_idx_arr[valid_sp]] - s_v_comb[h_idx_arr[valid_sp]], axis=1)
            max_seam_world_gap = float(np.max(gaps))
            if max_seam_world_gap > 1e-5:
                _face_rig_andon(
                    "F4",
                    f"body/head split seam cracks by {max_seam_world_gap:.6f} m under combined jaw+morph deformation",
                )

    # Clause F5: Conditional DC Double-Wall Morph Lockstep (0 pairs -> UNMEASURED, never fake pass)
    dc_res = fmr.detect_dc_solid_wall_pairs(h_pos, h_tris, max_radius_m=DC_WALL_RADIUS_M)
    max_dc_morph_diff = None
    if dc_res["pair_count"] > 0:
        pa, pb = dc_res["pairs"][:, 0], dc_res["pairs"][:, 1]
        max_dc_morph_diff = 0.0
        for tn, d_arr in deltas_by_name.items():
            diff = float(np.max(np.linalg.norm(d_arr[pa] - d_arr[pb], axis=1)))
            if diff > max_dc_morph_diff:
                max_dc_morph_diff = diff
            if diff > 0.0015:
                _face_rig_andon(
                    "F5",
                    f"morph target {tn!r} diverges by {diff:.5f} m across back-to-back DC walls (> 0.0015 m)",
                )

    # Clause F6: 3D Triangle Self-Intersection Refusal Gate (eyelids vs eyeballs & lips vs carved dental arches)
    eye_hits_rest = 0
    eye_hits_blink = 0
    preexisting_eye_rest = 0
    preexisting_eye_blink = 0
    lip_hits_teeth_rest = 0
    lip_hits_teeth_open = 0
    lid_v_mask = (np.linalg.norm(deltas_by_name["blink_l"], axis=1) > 1e-4) | (
        np.linalg.norm(deltas_by_name["blink_r"], axis=1) > 1e-4
    )
    lid_tris = h_tris[np.any(lid_v_mask[h_tris], axis=1)]
    rest_skin_mats = [worlds[jn] @ ibms[si] for si, jn in enumerate(joint_nodes)]

    def _apply_lbs_with(mats, v_in, j_arr, w_arr):
        hom = np.concatenate([v_in, np.ones((len(v_in), 1), dtype=np.float64)], axis=1)
        out = np.zeros_like(v_in)
        for k in range(4):
            wk = w_arr[:, k]
            act = wk > 1e-6
            if not np.any(act):
                continue
            for sl in np.unique(j_arr[act, k]):
                sel = act & (j_arr[:, k] == sl)
                out[sel] += wk[sel, None] * (hom[sel] @ mats[int(sl)][:3, :].T)
        return out

    h_pos_rest = _apply_lbs_with(rest_skin_mats, h_pos, h_joints, h_weights)
    blink_pos = _apply_lbs_with(
        rest_skin_mats,
        h_pos + deltas_by_name["blink_l"] + deltas_by_name["blink_r"],
        h_joints,
        h_weights,
    )
    open_pos = v_comb
    lip_v_mask = np.linalg.norm(jaw_delta, axis=1) > (0.35 * max(float(np.max(np.linalg.norm(jaw_delta, axis=1))), 1e-5))
    lip_tris = h_tris[np.any(lip_v_mask[h_tris], axis=1)]

    for nd_c in nodes:
        if "mesh" not in nd_c or int(nd_c["mesh"]) == head_m_idx:
            continue
        cm = meshes[int(nd_c["mesh"])]
        cm_name = str(cm.get("name") or nd_c.get("name") or "").lower()
        nd_low = str(nd_c.get("name") or "").lower()
        is_compiler_eye = cm_name in (
            "eye_l_mesh",
            "eye_r_mesh",
            "eye_cornea_l_mesh",
            "eye_cornea_r_mesh",
        ) or nd_low in ("eye_l", "eye_r", "eye_cornea_l", "eye_cornea_r")
        is_artist_eye = (not is_compiler_eye) and any(
            tok in cm_name for tok in ("sclera", "eyeball", "cornea")
        )
        is_split_eye = is_compiler_eye or is_artist_eye
        is_carved_teeth = "dental_arches" in cm_name
        if not (is_split_eye or is_carved_teeth):
            continue
        for cprim in cm.get("primitives") or []:
            cattrs = cprim.get("attributes") or {}
            if "POSITION" not in cattrs:
                continue
            cv = read_accessor(doc, bin_bytes, int(cattrs["POSITION"])).astype(np.float64)
            ct = (
                read_accessor(doc, bin_bytes, int(cprim["indices"])).reshape(-1, 3).astype(np.int64)
                if "indices" in cprim
                else np.arange(len(cv), dtype=np.int64).reshape(-1, 3)
            )
            if "JOINTS_0" in cattrs and "WEIGHTS_0" in cattrs:
                cj = read_accessor(doc, bin_bytes, int(cattrs["JOINTS_0"])).astype(np.int64)
                cw_idx = int(cattrs["WEIGHTS_0"])
                cw = read_accessor(doc, bin_bytes, cw_idx).astype(np.float64)
                cw_comp = int(doc["accessors"][cw_idx].get("componentType", 0))
                if cw_comp == COMP_UNSIGNED_BYTE:
                    cw /= 255.0
                elif cw_comp == COMP_UNSIGNED_SHORT:
                    cw /= 65535.0
                cv_rest = _apply_lbs_with(rest_skin_mats, cv, cj, cw)
                cv_open = _apply_lbs_with(skin_mats, cv, cj, cw)
            else:
                cv_rest = cv
                cv_open = cv
            if is_compiler_eye and len(lid_tris) > 0:
                eye_hits_rest += fmr._triangles_intersect_pair_sets(h_pos_rest, lid_tris, cv_rest, ct)
                eye_hits_blink += fmr._triangles_intersect_pair_sets(blink_pos, lid_tris, cv_rest, ct)
            elif is_artist_eye and len(lid_tris) > 0:
                preexisting_eye_rest += fmr._triangles_intersect_pair_sets(h_pos_rest, lid_tris, cv_rest, ct)
                preexisting_eye_blink += fmr._triangles_intersect_pair_sets(blink_pos, lid_tris, cv_rest, ct)
            if is_carved_teeth and len(lip_tris) > 0:
                lip_hits_teeth_rest += fmr._triangles_intersect_pair_sets(h_pos_rest, lip_tris, cv_rest, ct)
                lip_hits_teeth_open += fmr._triangles_intersect_pair_sets(open_pos, lip_tris, cv_open, ct)

    artist_eye_bad = preexisting_eye_blink > preexisting_eye_rest or preexisting_eye_rest > 200
    if (eye_hits_rest + eye_hits_blink + lip_hits_teeth_rest + lip_hits_teeth_open) > 0 or artist_eye_bad:
        _face_rig_andon(
            "F6",
            "3D facial triangle self-intersection detected "
            f"(eye_rest={eye_hits_rest}, eye_blink={eye_hits_blink}, "
            f"artist_eye_rest={preexisting_eye_rest}, artist_eye_blink={preexisting_eye_blink}, "
            f"teeth_rest={lip_hits_teeth_rest}, teeth_open={lip_hits_teeth_open})",
        )

    return {
        "ok": True,
        "head_mesh_index": int(head_m_idx),
        "morph_target_count": len(target_names),
        "clause_f1_pivot_proximity": {
            "iod_m": round(iod_m, 6),
            "eye_x_asymmetry_m": round(asym_x, 6),
        },
        "clause_f2_stomion_parting": {
            "morph_only_gain_m": round(morph_only_gain, 6),
            "jaw_only_30deg_gain_m": round(jaw_only_gain, 6),
            "combined_gain_m": round(comb_gain, 6),
        },
        "clause_f3_smile_frown": {
            "cosine_similarity": round(cos_sf, 6),
            "max_frown_mentalis_y_m": round(max_frown_y, 6),
        },
        "clause_f4_seam_lock": {
            "seam_pair_count": len(seam_pairs),
            "seam_world_gap_status": seam_world_gap_status,
            "neck_locked_vertex_count": neck_locked_vertex_count,
            "max_seam_morph_delta_m": round(max_seam_morph_delta, 8),
            "max_seam_world_gap_m": None if max_seam_world_gap is None else round(max_seam_world_gap, 8),
        },
        "clause_f5_dc_wall_lockstep": {
            "status": dc_res["status"],
            "pair_count": dc_res["pair_count"],
            "max_dc_morph_diff_m": None if max_dc_morph_diff is None else round(max_dc_morph_diff, 6),
        },
        "clause_f6_self_intersection": {
            "eyelid_vs_eyeball_rest": int(eye_hits_rest),
            "eyelid_vs_eyeball_blink": int(eye_hits_blink),
            "lips_vs_teeth_rest": int(lip_hits_teeth_rest),
            "lips_vs_teeth_open": int(lip_hits_teeth_open),
        },
    }


def compute_pbr_diagnostics(doc, bin_bytes):
    """Slice 2 (E76) calibrated PBR diagnostics D1-D4 (strictly non-halting; separate numerators & denominators)."""
    import glb_compact as gc_mod
    from scipy.ndimage import binary_dilation, binary_erosion, label as cc_label

    materials = doc.get("materials") or []
    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if _is_col_node(n) and "mesh" in n
    }

    # Build per-material UV chart masks via exact 2D triangle fill so unmapped gutter pixels never dilute denominators
    mat_uv_tris: dict[int, list[np.ndarray]] = {}
    for mi, mesh in enumerate(meshes):
        if mi in col_meshes:
            continue
        for prim in mesh.get("primitives") or []:
            m_idx = prim.get("material")
            attrs = prim.get("attributes") or {}
            if m_idx is None or "TEXCOORD_0" not in attrs:
                continue
            uv = read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
            if len(uv) == 0:
                continue
            if "indices" in prim:
                tris = read_accessor(doc, bin_bytes, int(prim["indices"])).reshape(-1, 3).astype(np.int64)
            else:
                tris = np.arange(len(uv), dtype=np.int64).reshape(-1, 3)
            if len(tris) > 0:
                mat_uv_tris.setdefault(int(m_idx), []).append(uv[tris])

    def _build_valid_mask(m_idx: int, h: int, w: int) -> np.ndarray:
        tri_chunks = mat_uv_tris.get(m_idx)
        if not tri_chunks:
            return np.ones((h, w), dtype=bool)
        t_uv = np.vstack(tri_chunks)
        gh = min(h, 1024)
        gw = min(w, 1024)
        grid = np.zeros((gh, gw), dtype=bool)
        tile_shift = np.floor(np.min(t_uv, axis=1, keepdims=True))
        t_uv = np.clip(t_uv - tile_shift, 0.0, 1.0)
        tx = t_uv[:, :, 0] * float(gw - 1)
        ty = t_uv[:, :, 1] * float(gh - 1)
        min_xa = np.maximum(0, np.floor(np.min(tx, axis=1)).astype(np.int64))
        max_xa = np.minimum(gw - 1, np.ceil(np.max(tx, axis=1)).astype(np.int64))
        min_ya = np.maximum(0, np.floor(np.min(ty, axis=1)).astype(np.int64))
        max_ya = np.minimum(gh - 1, np.ceil(np.max(ty, axis=1)).astype(np.int64))
        small = ((max_xa - min_xa) <= 2) & ((max_ya - min_ya) <= 2)
        if np.any(small):
            tx_s, ty_s = tx[small], ty[small]
            for px_v, py_v in (
                (tx_s[:, 0], ty_s[:, 0]),
                (tx_s[:, 1], ty_s[:, 1]),
                (tx_s[:, 2], ty_s[:, 2]),
                (np.mean(tx_s, axis=1), np.mean(ty_s, axis=1)),
                (0.5 * (tx_s[:, 0] + tx_s[:, 1]), 0.5 * (ty_s[:, 0] + ty_s[:, 1])),
                (0.5 * (tx_s[:, 1] + tx_s[:, 2]), 0.5 * (ty_s[:, 1] + ty_s[:, 2])),
                (0.5 * (tx_s[:, 2] + tx_s[:, 0]), 0.5 * (ty_s[:, 2] + ty_s[:, 0])),
            ):
                ix = np.clip(np.round(px_v).astype(np.int64), 0, gw - 1)
                iy = np.clip(np.round(py_v).astype(np.int64), 0, gh - 1)
                grid[iy, ix] = True
        for ti in np.flatnonzero(~small):
            x0, x1, x2 = float(tx[ti, 0]), float(tx[ti, 1]), float(tx[ti, 2])
            y0, y1, y2 = float(ty[ti, 0]), float(ty[ti, 1]), float(ty[ti, 2])
            min_x, max_x = int(min_xa[ti]), int(max_xa[ti])
            min_y, max_y = int(min_ya[ti]), int(max_ya[ti])
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-8:
                grid[min_y : max_y + 1, min_x : max_x + 1] = True
                continue
            xs = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :]
            ys = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None]
            w0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / denom
            w1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / denom
            w2 = 1.0 - w0 - w1
            grid[min_y : max_y + 1, min_x : max_x + 1] |= (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if int(np.count_nonzero(grid)) < 4:
            return np.ones((h, w), dtype=bool)
        if (gh, gw) == (h, w):
            return grid
        from PIL import Image as _PilMaskIm

        up = _PilMaskIm.fromarray(grid.astype(np.uint8) * 255, mode="L").resize((w, h), resample=_PilMaskIm.Resampling.NEAREST)
        return np.asarray(up, dtype=np.uint8) > 0

    eight_conn = np.ones((3, 3), dtype=np.int32)
    per_mat_reports = []
    global_diel_lumas = []
    total_hotspot_num = 0
    total_diel_den = 0
    max_hotspot_blob = 0
    total_midmetal_num = 0
    total_eroded_den = 0
    max_midmetal_blob = 0

    for m_idx, mat in enumerate(materials):
        if not isinstance(mat, dict):
            continue
        exts = mat.get("extensions") or {}
        if "KHR_materials_transmission" in exts and float(
            (exts["KHR_materials_transmission"] or {}).get("transmissionFactor", 0.0)
        ) >= 0.75:
            continue

        pbr = mat.get("pbrMetallicRoughness") or {}
        bc_ref = pbr.get("baseColorTexture")
        if not isinstance(bc_ref, dict) or "index" not in bc_ref:
            continue
        try:
            bc_arr = _decode_embedded_image(doc, bin_bytes, bc_ref, "baseColor")
        except SystemExit:
            continue

        h, w = bc_arr.shape[:2]
        v_mask = _build_valid_mask(m_idx, h, w)
        if bc_arr.shape[2] >= 4:
            a_ok = bc_arr[..., 3] > (16.0 / 255.0)
            if np.any(a_ok):
                v_mask = v_mask & a_ok

        bc_fac = np.asarray((pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0])[:3], dtype=np.float64)
        rgb_lin = gc_mod.srgb_to_linear(np.clip(bc_arr[..., :3].astype(np.float64), 0.0, 1.0)) * bc_fac[None, None, :]
        y_lin = 0.2126 * rgb_lin[..., 0] + 0.7152 * rgb_lin[..., 1] + 0.0722 * rgb_lin[..., 2]

        metal_map = np.zeros((h, w), dtype=np.float64)
        ao_map = None
        mr_ref = pbr.get("metallicRoughnessTexture")
        if isinstance(mr_ref, dict) and "index" in mr_ref:
            try:
                mr_arr = _decode_embedded_image(doc, bin_bytes, mr_ref, "metallicRoughness")
                if mr_arr.shape[:2] != (h, w):
                    from PIL import Image as _PilIm

                    mr_u8 = np.clip(np.round(mr_arr[..., :3] * 255.0), 0, 255).astype(np.uint8)
                    mr_arr = np.asarray(_PilIm.fromarray(mr_u8).resize((w, h), _PilIm.Resampling.BILINEAR), dtype=np.float64) / 255.0
                metal_map = np.clip(mr_arr[..., 2].astype(np.float64) * float(pbr.get("metallicFactor", 1.0)), 0.0, 1.0)
                # Exclude uninitialized zero-buffer UV gutter texels where both albedo and ORM are exact (0, 0, 0)
                non_gutter = (np.max(bc_arr[..., :3], axis=-1) > 0.0) | (np.max(mr_arr[..., :3], axis=-1) > 0.0)
                if np.any(non_gutter):
                    v_mask = v_mask & non_gutter
                occ_ref = mat.get("occlusionTexture")
                if isinstance(occ_ref, dict) and occ_ref.get("index") == mr_ref.get("index"):
                    ao_map = np.clip(mr_arr[..., 0].astype(np.float64), 0.0, 1.0)
            except SystemExit:
                pass
        elif "metallicFactor" in pbr:
            metal_map = np.full((h, w), np.clip(float(pbr["metallicFactor"]), 0.0, 1.0), dtype=np.float64)

        if ao_map is None and isinstance(mat.get("occlusionTexture"), dict):
            try:
                occ_arr = _decode_embedded_image(doc, bin_bytes, mat["occlusionTexture"], "occlusion")
                if occ_arr.shape[:2] != (h, w):
                    from PIL import Image as _PilIm

                    oc_u8 = np.clip(np.round(occ_arr[..., :3] * 255.0), 0, 255).astype(np.uint8)
                    occ_arr = np.asarray(_PilIm.fromarray(oc_u8).resize((w, h), _PilIm.Resampling.BILINEAR), dtype=np.float64) / 255.0
                ao_map = np.clip(occ_arr[..., 0].astype(np.float64), 0.0, 1.0)
            except SystemExit:
                pass

        diel_mask = v_mask & (metal_map < 0.15)
        diel_cnt = int(np.count_nonzero(diel_mask))
        med_y = float(np.median(y_lin[diel_mask])) if diel_cnt > 0 else 0.0

        # D1 (P1-A): AO-albedo linear-luma Pearson correlation on non-black dielectric domains (median Y_lin >= 0.08)
        if ao_map is None or diel_cnt < 16:
            d1_info = {
                "status": "SKIPPED_NO_AO_OR_DIELECTRIC",
                "pearson_r": None,
                "covariance_numerator": None,
                "ao_std_denominator": None,
                "luma_std_denominator": None,
                "median_linear_luma": round(med_y, 6),
                "valid_texel_count": diel_cnt,
            }
        elif med_y < 0.08:
            d1_info = {
                "status": "SKIPPED_DARK_DOMAIN_LT_0P08",
                "pearson_r": None,
                "covariance_numerator": None,
                "ao_std_denominator": round(float(np.std(ao_map[diel_mask])), 6),
                "luma_std_denominator": round(float(np.std(y_lin[diel_mask])), 6),
                "median_linear_luma": round(med_y, 6),
                "valid_texel_count": diel_cnt,
            }
        else:
            ao_v = ao_map[diel_mask]
            yl_v = y_lin[diel_mask]
            ao_std = float(np.std(ao_v))
            yl_std = float(np.std(yl_v))
            cov = float(np.mean((ao_v - float(np.mean(ao_v))) * (yl_v - float(np.mean(yl_v)))))
            if ao_std <= 1e-4 or yl_std <= 1e-4:
                d1_info = {
                    "status": "SKIPPED_CONSTANT_SIGNAL",
                    "pearson_r": 0.0,
                    "covariance_numerator": round(cov, 8),
                    "ao_std_denominator": round(ao_std, 6),
                    "luma_std_denominator": round(yl_std, 6),
                    "median_linear_luma": round(med_y, 6),
                    "valid_texel_count": diel_cnt,
                }
            else:
                r_val = float(np.clip(cov / (ao_std * yl_std), -1.0, 1.0))
                d1_info = {
                    "status": "MEASURED",
                    "pearson_r": round(r_val, 6),
                    "covariance_numerator": round(cov, 8),
                    "ao_std_denominator": round(ao_std, 6),
                    "luma_std_denominator": round(yl_std, 6),
                    "median_linear_luma": round(med_y, 6),
                    "valid_texel_count": diel_cnt,
                }

        # D2 (P1-B): Non-emissive dielectric specular hotspot blob inventory (Y_lin > 0.85 and S_hsv < 0.12)
        emissive_fac = mat.get("emissiveFactor") or [0.0, 0.0, 0.0]
        is_emissive = ("emissiveTexture" in mat) or any(float(x) > 0.05 for x in emissive_fac[:3])
        if is_emissive or diel_cnt == 0:
            hs_cnt = 0
            hs_max_blob = 0
        else:
            c_max = np.max(rgb_lin, axis=-1)
            c_min = np.min(rgb_lin, axis=-1)
            s_hsv = np.where(c_max > 1e-6, (c_max - c_min) / np.maximum(c_max, 1e-6), 0.0)
            hs_mask = diel_mask & (y_lin > 0.85) & (s_hsv < 0.12)
            hs_cnt = int(np.count_nonzero(hs_mask))
            if hs_cnt > 0:
                lbl_hs, n_hs = cc_label(hs_mask, structure=eight_conn)
                hs_max_blob = int(np.max(np.bincount(lbl_hs.ravel())[1:])) if n_hs > 0 else hs_cnt
            else:
                hs_max_blob = 0
            total_hotspot_num += hs_cnt
            total_diel_den += diel_cnt
            max_hotspot_blob = max(max_hotspot_blob, hs_max_blob)

        d2_info = {
            "is_emissive_excluded": bool(is_emissive),
            "hotspot_texel_count": hs_cnt,
            "dielectric_texel_count": diel_cnt,
            "hotspot_area_fraction": round(hs_cnt / float(max(diel_cnt, 1)), 6) if not is_emissive else 0.0,
            "largest_blob_texels": hs_max_blob,
        }

        # D3 (P2-A): Dielectric linear Rec.709 luminance quantiles
        if diel_cnt > 0:
            yl_d = y_lin[diel_mask]
            global_diel_lumas.append(yl_d)
            d3_info = {
                "dielectric_texel_count": diel_cnt,
                "p01": round(float(np.percentile(yl_d, 1.0)), 6),
                "p50": round(float(np.percentile(yl_d, 50.0)), 6),
                "p99": round(float(np.percentile(yl_d, 99.0)), 6),
                "mean": round(float(np.mean(yl_d)), 6),
            }
        else:
            d3_info = {"dielectric_texel_count": 0, "p01": None, "p50": None, "p99": None, "mean": None}

        # D4 (P2-B): 2px-eroded metallic bimodality mid-band [0.15, 0.85] inventory
        hi_m = metal_map >= 0.50
        eroded_hi = binary_erosion(hi_m, iterations=2)
        dilated_hi = binary_dilation(hi_m, iterations=2)
        trans_rim = dilated_hi & (~eroded_hi)
        eroded_v = binary_erosion(v_mask, iterations=2)
        interior_mask = eroded_v & (~trans_rim)
        int_cnt = int(np.count_nonzero(interior_mask))
        mid_mask = interior_mask & (metal_map >= 0.15) & (metal_map <= 0.85)
        mid_cnt = int(np.count_nonzero(mid_mask))
        if mid_cnt > 0:
            lbl_mm, n_mm = cc_label(mid_mask, structure=eight_conn)
            mid_max_blob = int(np.max(np.bincount(lbl_mm.ravel())[1:])) if n_mm > 0 else mid_cnt
        else:
            mid_max_blob = 0
        total_midmetal_num += mid_cnt
        total_eroded_den += int_cnt
        max_midmetal_blob = max(max_midmetal_blob, mid_max_blob)

        d4_info = {
            "midband_texel_count": mid_cnt,
            "eroded_interior_texel_count": int_cnt,
            "midband_area_fraction": round(mid_cnt / float(max(int_cnt, 1)), 6),
            "largest_midband_blob_texels": mid_max_blob,
        }

        per_mat_reports.append(
            {
                "material_index": m_idx,
                "material_name": str(mat.get("name") or f"mat_{m_idx}"),
                "d1_ao_albedo_correlation": d1_info,
                "d2_dielectric_specular_hotspots": d2_info,
                "d3_dielectric_linear_luma": d3_info,
                "d4_eroded_metallic_bimodality": d4_info,
            }
        )

    if global_diel_lumas:
        all_yl = np.concatenate(global_diel_lumas)
        g_d3 = {
            "dielectric_texel_count": int(all_yl.size),
            "p01": round(float(np.percentile(all_yl, 1.0)), 6),
            "p50": round(float(np.percentile(all_yl, 50.0)), 6),
            "p99": round(float(np.percentile(all_yl, 99.0)), 6),
            "mean": round(float(np.mean(all_yl)), 6),
        }
    else:
        g_d3 = {"dielectric_texel_count": 0, "p01": None, "p50": None, "p99": None, "mean": None}

    measured_d1 = [
        m["d1_ao_albedo_correlation"]["pearson_r"]
        for m in per_mat_reports
        if m["d1_ao_albedo_correlation"]["status"] == "MEASURED"
        and m["d1_ao_albedo_correlation"]["pearson_r"] is not None
    ]

    return {
        "diagnostic_only": True,
        "materials_evaluated": len(per_mat_reports),
        "global_summary": {
            "d1_measured_material_count": len(measured_d1),
            "d1_mean_abs_pearson_r": round(float(np.mean(np.abs(measured_d1))), 6) if measured_d1 else None,
            "d1_max_abs_pearson_r": round(float(np.max(np.abs(measured_d1))), 6) if measured_d1 else None,
            "d2_hotspot_texel_count": total_hotspot_num,
            "d2_dielectric_texel_count": total_diel_den,
            "d2_hotspot_area_fraction": round(total_hotspot_num / float(max(total_diel_den, 1)), 6),
            "d2_largest_blob_texels": max_hotspot_blob,
            "d3_dielectric_linear_luma": g_d3,
            "d4_midband_texel_count": total_midmetal_num,
            "d4_eroded_interior_texel_count": total_eroded_den,
            "d4_midband_area_fraction": round(total_midmetal_num / float(max(total_eroded_den, 1)), 6),
            "d4_largest_midband_blob_texels": max_midmetal_blob,
        },
        "materials": per_mat_reports,
    }


def run_preflight(
    glb_path,
    archetype,
    prop_sidecar=None,
    require_uv=False,
    exotic_subtype=None,
    grid_step=0.5,
    min_texel_density=0.0,
    require_pbr=False,
    material_profile=None,
    surface_class=None,
    lod_tier="none",
    lod1_path=None,
    lod2_path=None,
    allow_vertex_color=False,
    check_mesh_integrity=False,
    skip_mesh_integrity=False,
    require_stage=None,
    check_rig_deformation=False,
    check_face_rig=False,
    allow_asymmetric_eyes=False,
    max_pivot_dist=DEFAULT_MAX_PIVOT_DIST,
    max_dc_weight_diff=DEFAULT_MAX_DC_WEIGHT_DIFF,
    max_lbs_stretch=DEFAULT_MAX_LBS_STRETCH,
    check_portal_aperture=False,
    min_portal_width_m=1.50,
    min_portal_height_m=1.95,
    player_capsule_radius_m=0.22,
    walkgrid_cell_m=0.10,
    require_walkgrid_parity=False,
    require_tangents=False,
    forbid_orphaned_bufferviews=False,
    report_pbr_diagnostics=False,
):
    """Run all Charter preflight gates and return the certificate dict."""
    if archetype not in ARCHETYPES:
        raise SystemExit(f"ANDON: unsupported archetype: {archetype}")
    if archetype == "multi_limb_exotic" and not exotic_subtype:
        raise SystemExit(
            "ANDON: multi_limb_exotic requires explicit --exotic-subtype "
            "{serpentine,arachnid,multi_arm,floating}"
        )

    doc, bin_bytes = read_glb(glb_path)
    if require_stage:
        req_stages = [s.strip() for s in str(require_stage).split(",") if s.strip()]
        asset_extras = (doc.get("asset") or {}).get("extras") or {}
        have_stages = set(asset_extras.get("facet_stages") or [])
        missing_stages = [s for s in req_stages if s not in have_stages]
        if missing_stages:
            raise SystemExit(
                f"ANDON: GLB missing required stage receipt(s) {missing_stages} "
                f"(found {sorted(have_stages)})"
            )

    include_col = archetype in SKINNED_ARCHETYPES or archetype == "prop"
    primitives = _collect_primitives(doc, include_col=include_col)
    color_gate_info = _check_vertex_color_gate(
        doc, bin_bytes, primitives, allow_vertex_color=allow_vertex_color
    )
    pts_all, geo = _check_geometry_and_uv(
        doc,
        bin_bytes,
        primitives,
        glb_path,
        archetype,
        prop_sidecar,
        require_uv,
    )

    if archetype == "architecture_kit":
        skin_info = {"joint_count": 0}
        anatomy_info = _check_architecture_kit(
            doc, bin_bytes, pts_all, grid_step=grid_step, min_texel_density=min_texel_density
        )
    elif archetype == "environment_prop":
        skin_info = {"joint_count": 0}
        anatomy_info = _check_environment_prop(doc, bin_bytes, pts_all)
    elif archetype == "foliage":
        skin_info = {"joint_count": 0}
        anatomy_info = _check_foliage(doc, bin_bytes, primitives, pts_all)
    elif archetype == "vehicle_ship":
        skin_info = {"joint_count": 0}
        anatomy_info = _check_vehicle_ship(doc, bin_bytes, pts_all)
    elif archetype == "hero_face_hands":
        joint_names, skin_info = _check_skin_and_weights(doc, bin_bytes, primitives)
        low_names = [n.lower() for n in joint_names]
        anatomy_info = _check_hero_face_hands(doc, bin_bytes, primitives, joint_names, low_names)
    elif archetype == "wearable_modular":
        skin_info, anatomy_info = _check_wearable_modular(doc, bin_bytes, primitives, pts_all)
    elif archetype == "prop":
        skin_info = {"joint_count": 0}
        anatomy_info = _check_anatomy(archetype, [], pts_all)
    else:
        joint_names, skin_info = _check_skin_and_weights(doc, bin_bytes, primitives)
        anatomy_info = _check_anatomy(
            archetype, joint_names, pts_all, exotic_subtype=exotic_subtype
        )

    modifiers = _check_pbr_and_materials(
        doc,
        bin_bytes,
        require_pbr=require_pbr,
        material_profile=material_profile,
        surface_class=surface_class,
        require_uv=require_uv,
    )
    modifiers["vertex_color_gate"] = color_gate_info
    s1_gates = _check_slice1_2027_structural_gates(
        doc,
        bin_bytes,
        require_tangents=bool(require_tangents),
        forbid_orphaned_bufferviews=bool(forbid_orphaned_bufferviews),
    )
    if s1_gates:
        modifiers["slice1_structural_gates"] = s1_gates

    meshes = doc.get("meshes") or []
    col_meshes = {
        int(n["mesh"])
        for n in (doc.get("nodes") or [])
        if _is_col_node(n) and "mesh" in n
    }
    total_render_tris = sum(
        _prim_tri_count(doc, bin_bytes, prim)
        for mi, m in enumerate(meshes)
        if mi not in col_meshes
        for prim in (m.get("primitives") or [])
    )
    if not skip_mesh_integrity and (check_mesh_integrity or total_render_tris >= MIN_INTEGRITY_TRIS):
        modifiers["mesh_integrity"] = _check_mesh_integrity_gates(
            doc, bin_bytes, archetype, label="LOD0", check_stalactites=True
        )

    lod_info = _check_lod_tier(
        doc, bin_bytes, lod_tier, lod1_path=lod1_path, lod2_path=lod2_path, archetype=archetype
    )
    modifiers["lod"] = lod_info

    rig_def_info = None
    if check_rig_deformation:
        rig_def_info = _check_rig_deformation(
            doc,
            bin_bytes,
            archetype,
            max_pivot_dist=max_pivot_dist,
            max_dc_weight_diff=max_dc_weight_diff,
            max_lbs_stretch=max_lbs_stretch,
        )
        modifiers["rig_deformation"] = rig_def_info

    face_rig_info = None
    if check_face_rig:
        face_rig_info = _check_face_rig(
            doc,
            bin_bytes,
            allow_asymmetric_eyes=bool(allow_asymmetric_eyes),
        )
        modifiers["face_rig"] = face_rig_info

    portal_info = None
    if check_portal_aperture:
        portal_info = _check_portal_aperture(
            doc,
            bin_bytes,
            pts_all,
            min_portal_width_m=min_portal_width_m,
            min_portal_height_m=min_portal_height_m,
            player_capsule_radius_m=player_capsule_radius_m,
            walkgrid_cell_m=walkgrid_cell_m,
            require_walkgrid_parity=bool(require_walkgrid_parity),
        )
        modifiers["portal_aperture"] = portal_info

    pbr_diag_info = None
    if report_pbr_diagnostics:
        pbr_diag_info = compute_pbr_diagnostics(doc, bin_bytes)
        modifiers["pbr_diagnostics"] = pbr_diag_info

    cert = {
        "glb": str(glb_path),
        "archetype": archetype,
        "require_uv": bool(require_uv),
        "geometry": geo,
        "skin": skin_info,
        "anatomy": anatomy_info,
        "modifiers": modifiers,
    }
    if rig_def_info is not None:
        cert["rig_deformation"] = rig_def_info
    if face_rig_info is not None:
        cert["face_rig"] = face_rig_info
    if portal_info is not None:
        cert["portal_aperture"] = portal_info
    if pbr_diag_info is not None:
        cert["pbr_diagnostics"] = pbr_diag_info
    return cert


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Run pre-handoff geometry, skinning, anatomy, material, and LOD gates on a GLB."
    )
    parser.add_argument("--glb", required=True, help="Input GLB asset path.")
    parser.add_argument(
        "--archetype",
        required=True,
        choices=ARCHETYPES,
        help="Axis 1 structural asset archetype gate profile.",
    )
    parser.add_argument(
        "--exotic-subtype",
        default=None,
        choices=EXOTIC_SUBTYPES,
        help="Required subtype for --archetype multi_limb_exotic.",
    )
    parser.add_argument(
        "--grid-step",
        type=float,
        default=0.5,
        help="Grid snap step in meters for --archetype architecture_kit (default: 0.5).",
    )
    parser.add_argument(
        "--min-texel-density",
        type=float,
        default=0.0,
        help="Optional minimum texel density (px/m) for --archetype architecture_kit.",
    )
    parser.add_argument(
        "--prop-sidecar",
        default=None,
        help="Optional sidecar JSON path for --archetype prop.",
    )
    parser.add_argument(
        "--require-uv",
        action="store_true",
        help="Require finite VEC2 TEXCOORD_0 on every mesh primitive.",
    )
    parser.add_argument(
        "--require-pbr",
        action="store_true",
        help="Axis 2: require packed ORM metallicRoughnessTexture (non-constant) and normalTexture.",
    )
    parser.add_argument(
        "--material-profile",
        default=None,
        help="Axis 2: comma-separated required slots from opaque,alpha_cutout,glass_transmissive,emissive.",
    )
    parser.add_argument(
        "--surface-class",
        default=None,
        choices=SURFACE_CLASSES,
        help="Axis 2: area-weighted PBR metallic, roughness, exposure, and AO gate.",
    )
    parser.add_argument(
        "--allow-vertex-color",
        action="store_true",
        help="Allow non-bleeding COLOR_0 vertex colors (default refuses COLOR_0 in favor of _WIND_WEIGHT/_CLOTH_PIN).",
    )
    parser.add_argument(
        "--check-mesh-integrity",
        action="store_true",
        help="Force 3D-welded open-edge, Swiss-cheese micro-hole, and stalactite gates even below 64 tris.",
    )
    parser.add_argument(
        "--skip-mesh-integrity",
        action="store_true",
        help="Skip 3D-welded topology and stalactite gates (synthetic test override only).",
    )
    parser.add_argument(
        "--require-stage",
        default=None,
        help="Comma-separated required asset.extras.facet_stages stage entries (e.g. mesh_clean).",
    )
    parser.add_argument(
        "--check-rig-deformation",
        action="store_true",
        help=(
            "Axis 2: run rig deformation checks (joint-pivot surface containment, DC double-wall "
            "weight agreement, rigid metallic-plate purity, synthetic 45-deg LBS edge stretch)."
        ),
    )
    parser.add_argument(
        "--check-face-rig",
        action="store_true",
        help=(
            "Axis 2: run musculature-aware facial rig checks (Clauses F1-F5: orbital/TMJ proximity, "
            "3-arm stomion parting, smile/frown non-collinearity, seam lock, conditional DC wall lockstep)."
        ),
    )
    parser.add_argument(
        "--allow-asymmetric-eyes",
        action="store_true",
        help="Allow intentional lateral eye-socket asymmetry under --check-face-rig.",
    )
    parser.add_argument(
        "--max-pivot-dist",
        type=float,
        default=DEFAULT_MAX_PIVOT_DIST,
        help=f"Max joint-pivot distance outside mesh surface in meters (default: {DEFAULT_MAX_PIVOT_DIST}).",
    )
    parser.add_argument(
        "--max-dc-weight-diff",
        type=float,
        default=DEFAULT_MAX_DC_WEIGHT_DIFF,
        help=f"Max L1 weight divergence across back-to-back DC walls (default: {DEFAULT_MAX_DC_WEIGHT_DIFF}).",
    )
    parser.add_argument(
        "--max-lbs-stretch",
        type=float,
        default=DEFAULT_MAX_LBS_STRETCH,
        help=f"Max triangle edge stretch under synthetic 45-deg hinge bend (default: {DEFAULT_MAX_LBS_STRETCH}).",
    )
    parser.add_argument(
        "--lod-tier",
        default="none",
        choices=LOD_TIERS,
        help="Axis 2: LOD tier profile (default: none).",
    )
    parser.add_argument(
        "--lod1",
        default=None,
        help="Path to LOD1 GLB when --lod-tier lod0_2.",
    )
    parser.add_argument(
        "--lod2",
        default=None,
        help="Path to LOD2 GLB when --lod-tier lod0_2.",
    )
    parser.add_argument(
        "--check-portal-aperture",
        action="store_true",
        help="Axis 2: require _COL colliders to preserve a pass-through doorway/arch aperture with blocking jambs.",
    )
    parser.add_argument(
        "--min-portal-width-m",
        type=float,
        default=1.50,
        help="Minimum clear doorway width in meters for --check-portal-aperture (default: 1.50).",
    )
    parser.add_argument(
        "--min-portal-height-m",
        type=float,
        default=1.95,
        help="Minimum clear doorway height in meters for --check-portal-aperture (default: 1.95).",
    )
    parser.add_argument(
        "--player-capsule-radius-m",
        type=float,
        default=0.22,
        help="Player collision capsule radius in meters for --check-portal-aperture (default: 0.22).",
    )
    parser.add_argument(
        "--walkgrid-cell-m",
        type=float,
        default=0.10,
        help="WalkGrid cell size in meters for portal jamb/aperture parity checks (default: 0.10).",
    )
    parser.add_argument(
        "--require-walkgrid-parity",
        action="store_true",
        help="Refuse portals whose jamb or opening widths are non-integer multiples of --walkgrid-cell-m.",
    )
    parser.add_argument(
        "--require-tangents",
        action="store_true",
        help="Gate S2: require finite unit orthonormal VEC4 MikkTSpace TANGENT on every UV/normal primitive.",
    )
    parser.add_argument(
        "--forbid-orphaned-bufferviews",
        action="store_true",
        help="Gate S4: refuse GLBs containing unreachable orphaned bufferViews.",
    )
    parser.add_argument(
        "--report-pbr-diagnostics",
        action="store_true",
        help="Slice 2 (E76): compute non-halting calibrated PBR diagnostics D1-D4 (AO-albedo corr, hotspots, linear luma, eroded mid-metal).",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Optional output path for JSON preflight certificate.",
    )
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    cert = run_preflight(
        args.glb,
        args.archetype,
        prop_sidecar=args.prop_sidecar,
        require_uv=args.require_uv,
        exotic_subtype=args.exotic_subtype,
        grid_step=args.grid_step,
        min_texel_density=args.min_texel_density,
        require_pbr=args.require_pbr,
        material_profile=args.material_profile,
        surface_class=args.surface_class,
        lod_tier=args.lod_tier,
        lod1_path=args.lod1,
        lod2_path=args.lod2,
        allow_vertex_color=args.allow_vertex_color,
        check_mesh_integrity=args.check_mesh_integrity,
        skip_mesh_integrity=args.skip_mesh_integrity,
        require_stage=args.require_stage,
        check_rig_deformation=args.check_rig_deformation,
        check_face_rig=args.check_face_rig,
        allow_asymmetric_eyes=args.allow_asymmetric_eyes,
        max_pivot_dist=args.max_pivot_dist,
        max_dc_weight_diff=args.max_dc_weight_diff,
        max_lbs_stretch=args.max_lbs_stretch,
        check_portal_aperture=args.check_portal_aperture,
        min_portal_width_m=args.min_portal_width_m,
        min_portal_height_m=args.min_portal_height_m,
        player_capsule_radius_m=args.player_capsule_radius_m,
        walkgrid_cell_m=args.walkgrid_cell_m,
        require_walkgrid_parity=args.require_walkgrid_parity,
        require_tangents=args.require_tangents,
        forbid_orphaned_bufferviews=args.forbid_orphaned_bufferviews,
        report_pbr_diagnostics=args.report_pbr_diagnostics,
    )
    if args.json_out:
        out_path = Path(args.json_out)
        tmp_path = None
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="ascii",
                newline="\n",
                dir=str(out_path.parent),
                prefix=f".{out_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = fh.name
                fh.write(json.dumps(cert, indent=2) + "\n")
                fh.flush()
            os.replace(tmp_path, out_path)
        except OSError as exc:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            raise SystemExit(
                f"ANDON: failed to write --json-out {out_path}: {exc}; "
                "check directory permissions and disk space"
            ) from exc

    print(
        f"CHARTER PREFLIGHT OK: archetype={cert['archetype']} "
        f"verts={cert['geometry']['vertex_count']} "
        f"joints={cert['skin']['joint_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
