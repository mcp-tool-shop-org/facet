"""Pre-handoff GLB geometry, skinning, anatomy, and bind-pose gate tool.

Pure Python + struct + json + numpy (no bpy import). Reads a glTF 2.0 GLB
directly and checks archetype-specific gates before handoff:
  - Geometry finiteness, scale bounds (prop sidecar + unscaled 1.002 refusal),
    and optional TEXCOORD_0 UV check (--require-uv).
  - Skin and weight liveness for non-prop archetypes (joint bounds, zero-weight
    ratio, normalized row ratio, refusal of generic bone_N rigs).
  - Archetype anatomy checks (biped_cloth, biped_armored with axilla clearance
    and open-T width ratio, quadruped, winged_beast requiring bilateral wings).

All refusals exit non-zero via raise SystemExit("ANDON: ...") so checks remain
active under python -O.
"""

import argparse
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

ARCHETYPES = ("biped_cloth", "biped_armored", "quadruped", "winged_beast", "prop")
GENERIC_BONE_RE = re.compile(r"^bone_\d+$")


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


def _collect_primitives(doc):
    meshes = doc.get("meshes") or []
    if not meshes:
        raise SystemExit("ANDON: GLB has no meshes")
    items = []
    for m_idx, mesh in enumerate(meshes):
        for p_idx, prim in enumerate(mesh.get("primitives") or []):
            attrs = prim.get("attributes") or {}
            items.append((m_idx, p_idx, attrs))
    if not items:
        raise SystemExit("ANDON: GLB has no mesh primitives")
    return items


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
    else:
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


def _check_skin_and_weights(doc, bin_bytes, primitives):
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

    # Match tools/base_pose_check.py bands: upper-arm span across horizontal/wide-T
    # heights (0.65..0.85), waist/mid-torso span above hip tassets (0.50..0.65),
    # and per-side thin horizontal slices (+/-0.02) at axilla bands (0.65, 0.70, 0.75).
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


def _check_anatomy(archetype, joint_names, pts_all):
    if archetype == "prop":
        return {"archetype": archetype}
    low_names = [n.lower() for n in joint_names]

    if archetype in ("biped_cloth", "biped_armored"):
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
            if any(tok in n for tok in ("arm", "shoulder", "elbow", "wrist", "hand")):
                arm_sides.add(side)
            if any(tok in n for tok in ("leg", "thigh", "shin", "calf", "knee", "ankle", "foot")):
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
        result = {"archetype": archetype, "arm_sides": sorted(arm_sides), "leg_sides": sorted(leg_sides)}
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

    raise SystemExit(f"ANDON: unsupported archetype: {archetype}")


def run_preflight(glb_path, archetype, prop_sidecar=None, require_uv=False):
    """Run all Charter preflight gates and return the certificate dict."""
    if archetype not in ARCHETYPES:
        raise SystemExit(f"ANDON: unsupported archetype: {archetype}")
    doc, bin_bytes = read_glb(glb_path)
    primitives = _collect_primitives(doc)
    pts_all, geo = _check_geometry_and_uv(
        doc,
        bin_bytes,
        primitives,
        glb_path,
        archetype,
        prop_sidecar,
        require_uv,
    )
    if archetype == "prop":
        skin_info = {"joint_count": 0}
        joint_names = []
    else:
        joint_names, skin_info = _check_skin_and_weights(doc, bin_bytes, primitives)

    anatomy_info = _check_anatomy(archetype, joint_names, pts_all)
    return {
        "glb": str(glb_path),
        "archetype": archetype,
        "require_uv": bool(require_uv),
        "geometry": geo,
        "skin": skin_info,
        "anatomy": anatomy_info,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Run pre-handoff geometry, skinning, anatomy, and bind-pose gates on a GLB."
    )
    parser.add_argument("--glb", required=True, help="Input GLB asset path.")
    parser.add_argument(
        "--archetype",
        required=True,
        choices=ARCHETYPES,
        help="Asset archetype gate profile.",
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
