"""Rotate a third-party GLB into the pipeline's convention WITHOUT destroying it.

The downstream chain (project_texture, turn_render, facing_atlas, project_multiview) assumes
glTF **+Y up** with the figure's FRONT facing **+Z** — what TRELLIS.2 emits, and what
"view 0 = front" means everywhere. Tripo does not follow that: measured 2026-08-02 across
three separate exports, the front faces **+X** (correct only at view 2). Feeding an unrotated
Tripo mesh to project_texture silently projects the concept onto the figure's SIDE.

⛔⛔ THE BUG THIS FILE EXISTS TO NOT REPEAT — measured, do not reintroduce.

`trimesh.Scene.to_mesh()` DESTROYS the GLB's authored vertex normals. trimesh then recomputes
them per-face and a smooth 4,869-face head renders **heavily faceted** — every polygon
visible. It looks exactly like a bad texture bake from the generator, and on 2026-08-02 it
nearly got a third-party mesh blamed for damage this tool had done.

Measured, mean vertex-normal spread within a face (0 = flat/faceted, higher = smooth):

    source as loaded ................ 0.7122
    to_mesh() ....................... 0.1457   <- 80% of the smoothing destroyed
    load(process=False) + to_mesh() .. 0.1457   <- process=False does NOT save you
    no to_mesh() + carry normals ..... 0.7122   <- what this file does now

⚠ An earlier "fix" captured `vertex_normals` AFTER `to_mesh()` and rotated those — i.e. it
carefully preserved already-destroyed data, and still measured 0.1457. **Capture before you
concatenate, or better, never concatenate.**

⭐ NOTE: rotating the mesh at all is the second-best answer. The right fix is a `--yaw-offset`
on the CAMERA in `turn_render.py` / `project_texture.py`, so a third-party mesh is consumed
in place and never rewritten. This tool exists because that does not exist yet.

  normalize_mesh.py --glb in.glb --out out.glb [--yaw -90] [--zup] [--verify]
"""
import argparse
import math
from pathlib import Path

import numpy as np
import trimesh

ap = argparse.ArgumentParser()
ap.add_argument("--glb", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--yaw", type=float, default=-90.0, help="degrees about +Y; Tripo needs -90")
ap.add_argument("--zup", action="store_true", help="first rotate -90 about X (Z-up sources)")
ap.add_argument("--verify", action="store_true", default=True,
                help="assert the normals survived; abort rather than emit a faceted mesh")
args = ap.parse_args()


def normal_spread(m):
    """Mean disagreement between a face's own vertex normals. 0 => flat-shaded."""
    vn = np.asarray(m.vertex_normals)
    return float(np.linalg.norm(vn[m.faces[:, 0]] - vn[m.faces[:, 1]], axis=1).mean())


# ⛔ process=False AND no to_mesh(). Both matter.
scene = trimesh.load(args.glb, process=False)
if isinstance(scene, trimesh.Scene):
    geoms = list(scene.geometry.values())
    if len(geoms) != 1:
        raise SystemExit(f"ERROR: {len(geoms)} geometries. Concatenating would destroy the "
                         "authored normals — handle this case explicitly, do not to_mesh().")
    mesh = geoms[0]
else:
    mesh = scene

before_spread = normal_spread(mesh)
before_ext = (mesh.bounds[1] - mesh.bounds[0]).round(3)

R = np.eye(4)
if args.zup:
    R = trimesh.transformations.rotation_matrix(math.radians(-90), [1, 0, 0]) @ R
if args.yaw:
    R = trimesh.transformations.rotation_matrix(math.radians(args.yaw), [0, 1, 0]) @ R

if not np.allclose(R, np.eye(4)):
    n0 = np.asarray(mesh.vertex_normals).copy()      # capture BEFORE any mutation
    mesh.apply_transform(R)
    n = n0 @ R[:3, :3].T
    mesh.vertex_normals = n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-8)

lo, hi = mesh.bounds
mesh.apply_translation(-(lo + hi) / 2.0)

after_spread = normal_spread(mesh)
after_ext = (mesh.bounds[1] - mesh.bounds[0]).round(3)

print(f"[norm] extent {before_ext} -> {after_ext}")
print(f"[norm] tall axis {['X','Y','Z'][int(np.argmax(after_ext))]} (want Y)")
print(f"[norm] normal spread {before_spread:.4f} -> {after_spread:.4f} (want unchanged)")

if args.verify and after_spread < before_spread * 0.9:
    raise SystemExit(f"ABORT: vertex normals degraded {before_spread:.4f} -> {after_spread:.4f}. "
                     "The mesh would render faceted. Nothing written.")

import sys as _sys
_tools_dir = str(Path(__file__).resolve().parent)
if _tools_dir not in _sys.path:
    _sys.path.insert(0, _tools_dir)
import charter_preflight as _cp
import glb_compact as _gc

_in_doc, _in_bin = _gc.read_glb_raw(args.glb)
_src_tangents = None
_in_meshes = _in_doc.get("meshes") or []
if len(_in_meshes) == 1 and len(_in_meshes[0].get("primitives") or []) == 1:
    _in_attrs = _in_meshes[0]["primitives"][0].get("attributes") or {}
    if "TANGENT" in _in_attrs:
        _t0 = _cp.read_accessor(_in_doc, bytes(_in_bin), int(_in_attrs["TANGENT"])).astype(np.float64)
        if len(_t0) == len(mesh.vertices):
            if not np.allclose(R, np.eye(4)):
                _t_xyz = _t0[:, :3] @ R[:3, :3].T
                _t_xyz /= np.linalg.norm(_t_xyz, axis=1, keepdims=True).clip(1e-8)
                _det_sign = -1.0 if float(np.linalg.det(R[:3, :3])) < 0.0 else 1.0
                _t_w = (_t0[:, 3:4] * _det_sign)
                _src_tangents = np.concatenate([_t_xyz, _t_w], axis=1).astype(np.float32)
            else:
                _src_tangents = _t0.astype(np.float32)

Path(args.out).parent.mkdir(parents=True, exist_ok=True)
mesh.export(args.out)

if _src_tangents is not None:
    _out_doc, _out_bin = _gc.read_glb_raw(args.out)
    _out_prims = (_out_doc.get("meshes") or [{}])[0].get("primitives") or []
    if len(_out_prims) == 1:
        _out_pos_acc = _out_doc["accessors"][int(_out_prims[0]["attributes"]["POSITION"])]
        if int(_out_pos_acc["count"]) == len(_src_tangents):
            _pad = (4 - (len(_out_bin) % 4)) % 4
            if _pad:
                _out_bin.extend(b"\x00" * _pad)
            _t_bytes = np.ascontiguousarray(_src_tangents, dtype="<f4").tobytes()
            _bv_idx = len(_out_doc.setdefault("bufferViews", []))
            _out_doc["bufferViews"].append(
                {"buffer": 0, "byteOffset": len(_out_bin), "byteLength": len(_t_bytes), "target": 34962}
            )
            _out_bin.extend(_t_bytes)
            _acc_idx = len(_out_doc.setdefault("accessors", []))
            _out_doc["accessors"].append(
                {"bufferView": _bv_idx, "byteOffset": 0, "componentType": 5126, "count": len(_src_tangents), "type": "VEC4"}
            )
            _out_prims[0]["attributes"]["TANGENT"] = _acc_idx
            _gc.write_glb_raw(args.out, _out_doc, _out_bin)

print(f"[out ] {args.out} ({Path(args.out).stat().st_size/1e6:.1f} MB)")
