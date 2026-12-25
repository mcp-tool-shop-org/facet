"""Check a figure GLB for arm-to-torso fusing / bridge risk before rigging (no bpy).

Measures lateral horizontal X-slice gaps across hip/wrist bands and axilla/pauldron
bands, connected vertex components (via scipy.sparse.csgraph, NOT trimesh.split()),
and boundary/non-manifold edge counts via numpy.

  python tools/base_pose_check.py --glb figure.glb
                                  [--require-hip-gap 0.02]
                                  [--require-axilla-gap 0.02]
                                  [--json-out report.json]
"""
import argparse
import json
import os

import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

HIP_BANDS = (0.45, 0.50, 0.55)
AXILLA_BANDS = (0.65, 0.70, 0.75)
SLICE_HALF_HEIGHT = 0.02
OPEN_T_WIDTH_RATIO = 0.55


def _load_mesh(path):
    if not os.path.exists(path):
        raise SystemExit("ANDON: missing GLB at %s" % path)
    try:
        loaded = trimesh.load(path, process=False)
    except Exception as exc:
        raise SystemExit("ANDON: failed to load GLB %s: %s" % (path, exc))
    geom = loaded.to_geometry() if hasattr(loaded, "to_geometry") else loaded
    if not hasattr(geom, "vertices") or len(geom.vertices) == 0:
        raise SystemExit("ANDON: GLB %s contains zero vertices" % path)
    return geom


def _count_components(n_verts, faces):
    if n_verts == 0:
        return 0
    if len(faces) == 0:
        return int(n_verts)
    f = np.asarray(faces, dtype=np.int64)
    rows = np.concatenate([f[:, 0], f[:, 1], f[:, 2], f[:, 1], f[:, 2], f[:, 0]])
    cols = np.concatenate([f[:, 1], f[:, 2], f[:, 0], f[:, 0], f[:, 1], f[:, 2]])
    data = np.ones(len(rows), dtype=np.int8)
    adj = coo_matrix((data, (rows, cols)), shape=(n_verts, n_verts))
    n_comp, _labels = connected_components(adj, directed=False)
    return int(n_comp)


def _edge_stats(faces):
    if len(faces) == 0:
        return 0, 0
    f = np.asarray(faces, dtype=np.int64)
    e01 = np.sort(f[:, [0, 1]], axis=1)
    e12 = np.sort(f[:, [1, 2]], axis=1)
    e20 = np.sort(f[:, [2, 0]], axis=1)
    edges = np.vstack([e01, e12, e20])
    _uniq, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = int(np.sum(counts == 1))
    non_manifold = int(np.sum(counts > 2))
    return boundary, non_manifold


def _side_gap(xs):
    """Largest horizontal gap between sorted 1D X coordinates on one side."""
    if len(xs) < 2:
        return 0.0
    s = np.sort(xs)
    return float(np.max(np.diff(s)))


def _measure_band_gaps(verts, h_norm, up_axis, lat_axis, bands):
    results = {}
    for b in bands:
        mask = np.abs(h_norm - b) <= SLICE_HALF_HEIGHT
        pts = verts[mask]
        if len(pts) == 0:
            results["%.2f" % b] = {
                "height": float(b),
                "vertex_count": 0,
                "left_gap": 0.0,
                "right_gap": 0.0,
                "max_gap": 0.0,
                "span_x": 0.0,
            }
            continue
        x = pts[:, lat_axis]
        left_gap = _side_gap(x[x < 0.0])
        right_gap = _side_gap(x[x > 0.0])
        results["%.2f" % b] = {
            "height": float(b),
            "vertex_count": int(len(pts)),
            "left_gap": float(left_gap),
            "right_gap": float(right_gap),
            "max_gap": float(max(left_gap, right_gap)),
            "span_x": float(x.max() - x.min()),
        }
    return results


def _band_width(verts, h_norm, lat_axis, h_lo, h_hi):
    mask = (h_norm >= h_lo) & (h_norm <= h_hi)
    pts = verts[mask]
    if len(pts) == 0:
        return 0.0
    x = pts[:, lat_axis]
    return float(x.max() - x.min())


def analyze_base_pose(glb_path):
    mesh = _load_mesh(glb_path)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64) if hasattr(mesh, "faces") else np.zeros((0, 3), dtype=np.int64)

    lo = verts.min(axis=0)
    hi = verts.max(axis=0)
    ext = hi - lo

    # Detect vertical height axis: Y (1) or Z (2) by max extent
    up_axis = 2 if ext[2] > ext[1] else 1
    lat_axis = 0
    height = float(ext[up_axis])
    if height <= 1e-12:
        raise SystemExit("ANDON: GLB %s has zero vertical height extent" % glb_path)

    h_norm = (verts[:, up_axis] - lo[up_axis]) / height
    n_components = _count_components(len(verts), faces)
    boundary_edges, non_manifold_edges = _edge_stats(faces)

    hip_bands = _measure_band_gaps(verts, h_norm, up_axis, lat_axis, HIP_BANDS)
    axilla_bands = _measure_band_gaps(verts, h_norm, up_axis, lat_axis, AXILLA_BANDS)

    hip_min_gap = min(v["max_gap"] for v in hip_bands.values())
    axilla_min_gap = min(v["max_gap"] for v in axilla_bands.values())
    hip_max_gap = max(v["max_gap"] for v in hip_bands.values())
    axilla_max_gap = max(v["max_gap"] for v in axilla_bands.values())

    lower_torso_width = _band_width(verts, h_norm, lat_axis, 0.50, 0.65)
    upper_arm_span = _band_width(verts, h_norm, lat_axis, 0.75, 0.85)
    width_ratio = (lower_torso_width / upper_arm_span) if upper_arm_span > 1e-9 else 1.0

    # Pose classification
    gap_thresh = 0.015 * height
    is_open_t = (upper_arm_span > 1e-9) and (width_ratio < OPEN_T_WIDTH_RATIO)
    hip_clear = hip_max_gap >= gap_thresh
    axilla_clear = axilla_max_gap >= gap_thresh

    if is_open_t:
        classification = "OPEN_T_OR_WIDE"
    elif hip_clear and axilla_clear:
        classification = "CLEAR_APOSE"
    elif (not hip_clear) and (not axilla_clear):
        classification = "HIP_AND_AXILLA_BRIDGE_RISK"
    elif not hip_clear:
        classification = "HIP_BRIDGE_RISK"
    else:
        classification = "AXILLA_BRIDGE_RISK"

    return {
        "glb": glb_path,
        "vertices": int(len(verts)),
        "faces": int(len(faces)),
        "components": n_components,
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "up_axis": ["x", "y", "z"][up_axis],
        "height": height,
        "hip_bands": hip_bands,
        "axilla_bands": axilla_bands,
        "hip_min_gap": float(hip_min_gap),
        "hip_max_gap": float(hip_max_gap),
        "axilla_min_gap": float(axilla_min_gap),
        "axilla_max_gap": float(axilla_max_gap),
        "lower_torso_width": float(lower_torso_width),
        "upper_arm_span": float(upper_arm_span),
        "width_ratio": float(width_ratio),
        "classification": classification,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Inspect a figure GLB for arm-to-torso fusing and bridge risk."
    )
    ap.add_argument("--glb", required=True, help="Input figure GLB path")
    ap.add_argument("--require-hip-gap", type=float, default=None,
                    help="Minimum required lateral gap in hip/wrist band (0.45..0.55)")
    ap.add_argument("--require-axilla-gap", type=float, default=None,
                    help="Minimum required lateral gap in axilla/pauldron band (0.65..0.75)")
    ap.add_argument("--json-out", default=None, help="Optional JSON report output path")
    args = ap.parse_args(argv)

    rep = analyze_base_pose(args.glb)
    if args.json_out:
        jdir = os.path.dirname(os.path.abspath(args.json_out)) or "."
        os.makedirs(jdir, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=2, ensure_ascii=True)
            fh.write("\n")

    print(
        "BASE POSE: %s  up=%s  height=%.4f  components=%d  boundary=%d  non_manifold=%d"
        % (rep["classification"], rep["up_axis"], rep["height"],
           rep["components"], rep["boundary_edges"], rep["non_manifold_edges"])
    )
    print(
        "  hip_max_gap=%.5f  axilla_max_gap=%.5f  lower_w=%.4f  upper_w=%.4f  ratio=%.3f"
        % (rep["hip_max_gap"], rep["axilla_max_gap"],
           rep["lower_torso_width"], rep["upper_arm_span"], rep["width_ratio"])
    )

    if rep["classification"] != "OPEN_T_OR_WIDE":
        if args.require_hip_gap is not None and rep["hip_max_gap"] < args.require_hip_gap:
            raise SystemExit(
                "ANDON: hip/wrist gap %.5f < required %.5f (%s)"
                % (rep["hip_max_gap"], args.require_hip_gap, rep["classification"])
            )
        if args.require_axilla_gap is not None and rep["axilla_max_gap"] < args.require_axilla_gap:
            raise SystemExit(
                "ANDON: axilla/pauldron gap %.5f < required %.5f (%s)"
                % (rep["axilla_max_gap"], args.require_axilla_gap, rep["classification"])
            )


if __name__ == "__main__":
    main()
