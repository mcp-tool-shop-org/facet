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
import re
import struct
from pathlib import Path

import numpy as np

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
LOD_TIERS = ("none", "single", "lod0_2")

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


def read_accessor(doc, bin_bytes, accessor_idx):
    """Read an accessor into a (count, n_comp) numpy array."""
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


def _is_col_node(node):
    name = str(node.get("name") or "")
    extras = node.get("extras") or {}
    return name.endswith("_COL") or "_COL_" in name or bool(extras.get("is_collider"))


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
        stored_axis = float(sidecar_data["stored_longest_axis_units"])
        if not np.isfinite(stored_axis):
            raise SystemExit("ANDON: prop sidecar stored_longest_axis_units is non-finite")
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
        col_arr = _read_color0_normalized(doc, bin_bytes, attrs, f"foliage mesh {m_idx} prim {p_idx}")
        if col_arr is not None:
            if float(col_arr.min()) < -1e-6 or float(col_arr.max()) > 1.0 + 1e-6:
                raise SystemExit(
                    f"ANDON: foliage mesh {m_idx} prim {p_idx} COLOR_0 wind weights outside [0, 1]"
                )
            wind_checked += int(len(col_arr))
    col = _check_col_nodes(doc, bin_bytes, required=False, label="foliage")
    return {
        "archetype": "foliage",
        "ground_pivot": ground,
        "wind_color_verts_checked": wind_checked,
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
        for prim in mesh.get("primitives") or []:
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
                    displaced = int(np.sum(np.linalg.norm(deltas, axis=1) > 1e-6))
                    if displaced == 0 or displaced >= len(deltas):
                        raise SystemExit(
                            f"ANDON: morph target {t_name} is not localized "
                            f"(displaced={displaced}/{len(deltas)})"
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
            col_arr = _read_color0_normalized(
                doc, bin_bytes, attrs, f"wearable_modular mesh {m_idx} prim {p_idx}"
            )
            if col_arr is None:
                raise SystemExit(
                    f"ANDON: wearable_modular cloth_sim mesh {m_idx} prim {p_idx} missing COLOR_0 pin mask"
                )
            pos = read_accessor(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float64)
            r_vals.append(col_arr[:, 0])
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
        t_factor = float(tr.get("transmissionFactor", 0.0))
        r_factor = float(pbr.get("roughnessFactor", 1.0))
        m_factor = float(pbr.get("metallicFactor", 1.0))
        bc = pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0]
        alpha_val = float(bc[3]) if len(bc) >= 4 else 1.0
        return (
            t_factor >= 0.70
            and r_factor <= 0.25
            and m_factor <= 0.10
            and alpha_mode == "BLEND"
            and 0.12 <= alpha_val <= 0.38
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
    off = int(bv.get("byteOffset", 0))
    length = int(bv.get("byteLength", 0))
    raw = bin_bytes[off : off + length]
    try:
        with Image.open(io.BytesIO(raw)) as img:
            arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    except Exception as exc:
        raise SystemExit(f"ANDON: failed to decode {label} image: {exc}") from exc
    return arr


def _check_pbr_and_materials(doc, bin_bytes, require_pbr=False, material_profile=None):
    mats = doc.get("materials") or []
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
            raise SystemExit("ANDON: --require-pbr missing metallicRoughnessTexture")
        if nrm_tex is None:
            raise SystemExit("ANDON: --require-pbr missing normalTexture")
        orm_arr = _decode_embedded_image(doc, bin_bytes, mr_tex, "metallicRoughness")
        std_g = float(np.std(orm_arr[:, :, 1]))
        std_b = float(np.std(orm_arr[:, :, 2]))
        if std_g <= CHANNEL_STD_FLOOR and std_b <= CHANNEL_STD_FLOOR:
            raise SystemExit(
                f"ANDON: constant ORM map rejected (std_g={std_g:.5f}, std_b={std_b:.5f} <= {CHANNEL_STD_FLOOR})"
            )
        result["pbr"] = {
            "orm_std_g": round(std_g, 6),
            "orm_std_b": round(std_b, 6),
            "has_normal_texture": True,
        }

    if material_profile:
        requested = [p.strip() for p in material_profile.split(",") if p.strip()]
        for prof in requested:
            if prof not in MATERIAL_PROFILES:
                raise SystemExit(f"ANDON: unknown material profile {prof!r}")
            if not any(_material_matches_profile(m, prof) for m in mats):
                raise SystemExit(
                    f"ANDON: missing or out-of-spec material matching profile {prof!r}"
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


def _check_lod_tier(doc0, bin0, lod_tier, lod1_path=None, lod2_path=None):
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
    if t1 > 0.50 * t0:
        raise SystemExit(f"ANDON: LOD1 triangles {t1} > 0.50 * LOD0 ({t0})")
    if t2 > 0.25 * t0:
        raise SystemExit(f"ANDON: LOD2 triangles {t2} > 0.25 * LOD0 ({t0})")

    drift1 = float(max(np.linalg.norm(lo1 - lo0), np.linalg.norm(hi1 - hi0)) / diag0)
    drift2 = float(max(np.linalg.norm(lo2 - lo0), np.linalg.norm(hi2 - hi0)) / diag0)
    if drift1 > 0.02:
        raise SystemExit(f"ANDON: LOD1 AABB drift {drift1:.4f} > 0.02")
    if drift2 > 0.02:
        raise SystemExit(f"ANDON: LOD2 AABB drift {drift2:.4f} > 0.02")

    return {
        "lod_tier": "lod0_2",
        "lod0_tris": t0,
        "lod1_tris": t1,
        "lod2_tris": t2,
        "lod1_aabb_drift": round(drift1, 6),
        "lod2_aabb_drift": round(drift2, 6),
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
    lod_tier="none",
    lod1_path=None,
    lod2_path=None,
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
    include_col = archetype in SKINNED_ARCHETYPES or archetype == "prop"
    primitives = _collect_primitives(doc, include_col=include_col)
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
    )
    lod_info = _check_lod_tier(doc, bin_bytes, lod_tier, lod1_path=lod1_path, lod2_path=lod2_path)
    modifiers["lod"] = lod_info

    return {
        "glb": str(glb_path),
        "archetype": archetype,
        "require_uv": bool(require_uv),
        "geometry": geo,
        "skin": skin_info,
        "anatomy": anatomy_info,
        "modifiers": modifiers,
    }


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
        lod_tier=args.lod_tier,
        lod1_path=args.lod1,
        lod2_path=args.lod2,
    )
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(cert, indent=2) + "\n", encoding="ascii")

    print(
        f"CHARTER PREFLIGHT OK: archetype={cert['archetype']} "
        f"verts={cert['geometry']['vertex_count']} "
        f"joints={cert['skin']['joint_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
