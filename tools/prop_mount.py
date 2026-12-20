"""Mount a prop_scale.py-scaled prop GLB into a posed figure's hand socket (no bpy).

Mechanizes mounting a scaled prop into a figure's hand socket and exporting a clean
2-node glTF 2.0 GLB (body + <prop_name>) ready for tools/verify/prop_contact.py.

  python tools/prop_mount.py --body-glb figure.glb --prop-glb scaled_prop.glb
                             --out composite.glb [--body-name body]
                             [--prop-name sword] [--socket hand_r | x,y,z]
                             [--palm-radius 0.045] [--socket-offset dx,dy,dz]
                             [--aim-dir 0,1,0] [--grip-mode {auto,crossguard,top_bail,center}]
                             [--json-out receipt.json]
"""
import argparse
import json
import math
import os
import struct

import numpy as np
import trimesh

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
SCALE_TOL = 1e-3
SLICE_COUNT = 50
VALID_GRIP_MODES = ("crossguard", "top_bail", "center")


def sidecar_path(glb_path):
    """Return the companion .prop.json path written by tools/prop_scale.py."""
    return os.path.splitext(glb_path)[0] + ".prop.json"


def _load_geometry(path, label):
    if not os.path.exists(path):
        raise SystemExit("ANDON: missing %s GLB at %s" % (label, path))
    try:
        loaded = trimesh.load(path, process=False)
    except Exception as exc:
        raise SystemExit("ANDON: failed to load %s GLB %s: %s" % (label, path, exc))
    geom = loaded.to_geometry() if hasattr(loaded, "to_geometry") else loaded
    if not hasattr(geom, "vertices") or len(geom.vertices) == 0:
        raise SystemExit("ANDON: %s GLB %s contains zero vertices" % (label, path))
    return geom


def _parse_vec3(spec, flag_name):
    parts = [p.strip() for p in str(spec).split(",")]
    if len(parts) != 3:
        raise SystemExit("ANDON: %s expects x,y,z (3 floats), got %r" % (flag_name, spec))
    try:
        vals = np.array([float(p) for p in parts], dtype=np.float64)
    except ValueError as exc:
        raise SystemExit("ANDON: %s contains non-numeric value %r: %s" % (flag_name, spec, exc))
    if not np.all(np.isfinite(vals)):
        raise SystemExit("ANDON: %s must be finite, got %r" % (flag_name, spec))
    return vals


def _read_glb_json(path):
    """Read only the JSON chunk from a glTF 2.0 GLB."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if len(raw) < 12:
        raise SystemExit("ANDON: %s is truncated (< 12 bytes)" % path)
    magic, version, length = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != 2:
        raise SystemExit("ANDON: %s is not a valid glTF 2.0 GLB" % path)
    offset = 12
    end = min(length, len(raw))
    while offset + 8 <= end:
        clen, ctype = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + clen > end:
            break
        if ctype == CHUNK_JSON:
            return json.loads(raw[offset:offset + clen].decode("utf-8"))
        offset += clen
    raise SystemExit("ANDON: %s contains no JSON chunk" % path)


def _node_local_matrix(node):
    if "matrix" in node and len(node["matrix"]) == 16:
        return np.array(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
    t = np.array(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
    q = np.array(node.get("rotation", (0.0, 0.0, 0.0, 1.0)), dtype=np.float64)
    s = np.array(node.get("scale", (1.0, 1.0, 1.0)), dtype=np.float64)
    x, y, z, w = q[0], q[1], q[2], q[3]
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm > 1e-12:
        x, y, z, w = x / norm, y / norm, z / norm, w / norm
    else:
        x, y, z, w = 0.0, 0.0, 0.0, 1.0
    rot = np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
        [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
        [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=np.float64)
    mat = np.eye(4, dtype=np.float64)
    mat[:3, :3] = rot * s[np.newaxis, :]
    mat[:3, 3] = t
    return mat


def _joint_world_position(glb_path, joint_name):
    gltf_obj = _read_glb_json(glb_path)
    nodes = gltf_obj.get("nodes", [])
    skins = gltf_obj.get("skins", [])
    skin_joints = set()
    for sk in skins:
        for j in sk.get("joints", []):
            skin_joints.add(int(j))

    parent_of = {}
    for idx, node in enumerate(nodes):
        for child in node.get("children", []):
            parent_of[int(child)] = idx

    world = [None] * len(nodes)

    def resolve(i, visiting):
        if world[i] is not None:
            return world[i]
        if i in visiting:
            raise SystemExit("ANDON: cycle in node hierarchy of %s at node %d" % (glb_path, i))
        visiting.add(i)
        local = _node_local_matrix(nodes[i])
        p = parent_of.get(i)
        wmat = local if p is None else resolve(p, visiting) @ local
        visiting.remove(i)
        world[i] = wmat
        return wmat

    # Prefer skin joints matching the exact requested name, then any node with that name
    candidates = [i for i, n in enumerate(nodes) if n.get("name") == joint_name and i in skin_joints]
    if not candidates:
        candidates = [i for i, n in enumerate(nodes) if n.get("name") == joint_name]
    if not candidates:
        known = sorted({n.get("name", "") for i, n in enumerate(nodes) if n.get("name")})
        raise SystemExit(
            "ANDON: socket joint %r not found in %s (available nodes: %s)"
            % (joint_name, glb_path, known[:20])
        )
    return resolve(candidates[0], set())[:3, 3].copy()


def _verify_prop_scale(prop_glb, prop_geom):
    side = sidecar_path(prop_glb)
    if not os.path.exists(side):
        raise SystemExit(
            "ANDON: %s has no sidecar at %s - run tools/prop_scale.py first"
            % (prop_glb, side)
        )
    try:
        with open(side, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError) as exc:
        raise SystemExit("ANDON: cannot read sidecar %s: %s" % (side, exc))

    if "stored_longest_axis_units" not in meta:
        raise SystemExit("ANDON: sidecar %s is missing stored_longest_axis_units" % side)

    size = prop_geom.bounds[1] - prop_geom.bounds[0]
    measured = float(np.max(size))
    declared = float(meta["stored_longest_axis_units"])

    if abs(measured - 1.002) < 0.01:
        raise SystemExit(
            "ANDON: prop %s longest axis is %.5f (~1.002 unscaled reconstruction); "
            "refusing to mount" % (prop_glb, measured)
        )
    err = abs(measured - declared)
    if err > SCALE_TOL:
        raise SystemExit(
            "ANDON: prop %s longest axis %.6f disagrees with sidecar "
            "stored_longest_axis_units %.6f (err %.6f > tol %.6f)"
            % (prop_glb, measured, declared, err, SCALE_TOL)
        )
    return meta, measured


def _resolve_grip_mode(cli_mode, meta):
    """Resolve effective grip mode with CLI > sidecar > crossguard precedence."""
    if cli_mode in VALID_GRIP_MODES:
        return cli_mode
    if cli_mode != "auto":
        raise SystemExit(
            "ANDON: invalid --grip-mode %r (expected auto or one of %s)"
            % (cli_mode, VALID_GRIP_MODES)
        )
    raw = meta.get("grip_mode")
    if raw is None:
        return "crossguard"
    if raw not in VALID_GRIP_MODES:
        raise SystemExit(
            "ANDON: invalid grip_mode %r in sidecar (expected one of %s)"
            % (raw, VALID_GRIP_MODES)
        )
    return raw


def _locate_grip_and_axis(prop_geom, meta, grip_mode="auto"):
    """Return (grip_point_local, blade_dir_unit, info_dict)."""
    verts = np.asarray(prop_geom.vertices, dtype=np.float64)
    lo = prop_geom.bounds[0].astype(np.float64)
    hi = prop_geom.bounds[1].astype(np.float64)
    size = hi - lo
    axis = int(np.argmax(size))
    length = float(size[axis])
    if length <= 1e-12:
        raise SystemExit("ANDON: prop has zero extent along its longest axis")

    resolved_mode = _resolve_grip_mode(grip_mode, meta)
    other = [i for i in (0, 1, 2) if i != axis]
    t_vals = (verts[:, axis] - lo[axis]) / length

    guard_t = None
    pommel_at_low = True
    blade_dir = np.zeros(3, dtype=np.float64)
    blade_dir[axis] = 1.0

    if resolved_mode == "crossguard":
        edges = np.linspace(0.0, 1.0, SLICE_COUNT + 1)
        widths = np.zeros(SLICE_COUNT, dtype=np.float64)
        for si in range(SLICE_COUNT):
            if si == SLICE_COUNT - 1:
                mask = (t_vals >= edges[si]) & (t_vals <= edges[si + 1])
            else:
                mask = (t_vals >= edges[si]) & (t_vals < edges[si + 1])
            pts = verts[mask]
            if len(pts) == 0:
                continue
            span0 = float(pts[:, other[0]].max() - pts[:, other[0]].min())
            span1 = float(pts[:, other[1]].max() - pts[:, other[1]].min())
            widths[si] = math.hypot(span0, span1)

        guard_idx = int(np.argmax(widths))
        guard_t = (guard_idx + 0.5) / float(SLICE_COUNT)
        pommel_at_low = guard_t < 0.5

        if pommel_at_low:
            grip_t = 0.52 * guard_t
            blade_dir[axis] = 1.0
        else:
            grip_t = 1.0 - 0.52 * (1.0 - guard_t)
            blade_dir[axis] = -1.0

        band = max(0.06, 2.0 / float(SLICE_COUNT))
        mask = np.abs(t_vals - grip_t) <= band
        if np.any(mask):
            auto_grip_pt = verts[mask].mean(axis=0)
        else:
            auto_grip_pt = 0.5 * (lo + hi)
        auto_grip_pt[axis] = lo[axis] + grip_t * length
        auto_source = "crossguard_scan"
    elif resolved_mode == "top_bail":
        grip_t = 0.96
        mask = verts[:, axis] >= (hi[axis] - 0.08 * length)
        if np.any(mask):
            auto_grip_pt = verts[mask].mean(axis=0)
        else:
            auto_grip_pt = 0.5 * (lo + hi)
        auto_grip_pt[axis] = hi[axis] - 0.04 * length
        auto_source = "top_bail"
    else:
        grip_t = 0.5
        mask = (t_vals >= 0.4) & (t_vals <= 0.6)
        if np.any(mask):
            auto_grip_pt = verts[mask].mean(axis=0)
        else:
            auto_grip_pt = 0.5 * (lo + hi)
        auto_grip_pt[axis] = 0.5 * (lo[axis] + hi[axis])
        auto_source = "center"

    explicit_grip = meta.get("grip_point_local")
    if explicit_grip is not None:
        if len(explicit_grip) != 3:
            raise SystemExit("ANDON: grip_point_local in sidecar must have 3 coordinates")
        grip_pt = np.array([float(v) for v in explicit_grip], dtype=np.float64)
        source = "sidecar_explicit"
    else:
        grip_pt = auto_grip_pt
        source = auto_source

    info = {
        "source": source,
        "grip_mode": resolved_mode,
        "longest_axis": ["x", "y", "z"][axis],
        "guard_t": float(guard_t) if guard_t is not None else None,
        "pommel_at_low": bool(pommel_at_low),
        "grip_t": float(grip_t),
        "grip_point_local": grip_pt.tolist(),
        "blade_dir_local": blade_dir.tolist(),
    }
    return grip_pt, blade_dir, info


def _rotation_matrix_align(src_vec, dst_vec):
    """Return 3x3 rotation matrix aligning unit vector src_vec to unit vector dst_vec."""
    s_norm = float(np.linalg.norm(src_vec))
    d_norm = float(np.linalg.norm(dst_vec))
    if s_norm < 1e-12 or d_norm < 1e-12:
        raise SystemExit("ANDON: --aim-dir must be a non-zero vector")
    a = src_vec / s_norm
    b = dst_vec / d_norm
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 1.0 - 1e-12:
        return np.eye(3, dtype=np.float64)
    if dot < -1.0 + 1e-12:
        # 180-degree rotation around any orthogonal axis
        ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if abs(float(np.dot(a, ref))) > 0.9:
            ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        k = np.cross(a, ref)
        k /= float(np.linalg.norm(k))
        return 2.0 * np.outer(k, k) - np.eye(3, dtype=np.float64)
    v = np.cross(a, b)
    s = float(np.linalg.norm(v))
    vx = np.array([
        [0.0, -v[2], v[1]],
        [v[2], 0.0, -v[0]],
        [-v[1], v[0], 0.0],
    ], dtype=np.float64)
    return np.eye(3, dtype=np.float64) + vx + (vx @ vx) * ((1.0 - dot) / (s * s))


def _resolve_socket(body_glb, body_geom, socket_spec, palm_radius, socket_offset):
    if socket_spec is None:
        raise SystemExit("ANDON: no --socket given and sidecar has no attach socket")
    parts = [p.strip() for p in str(socket_spec).split(",")]
    if len(parts) == 3:
        raw_pt = _parse_vec3(socket_spec, "--socket")
        mode = "explicit_xyz"
    else:
        raw_pt = _joint_world_position(body_glb, str(socket_spec))
        mode = "joint:%s" % socket_spec

    body_verts = np.asarray(body_geom.vertices, dtype=np.float64)
    dists = np.linalg.norm(body_verts - raw_pt[np.newaxis, :], axis=1)
    in_palm = body_verts[dists <= float(palm_radius)]
    if len(in_palm) > 0:
        refined = in_palm.mean(axis=0)
        palm_count = int(len(in_palm))
    else:
        refined = raw_pt.copy()
        palm_count = 0

    final_pt = refined + socket_offset
    return final_pt, {
        "mode": mode,
        "raw_socket": raw_pt.tolist(),
        "palm_radius": float(palm_radius),
        "palm_vertex_count": palm_count,
        "refined_socket": refined.tolist(),
        "socket_offset": socket_offset.tolist(),
        "final_socket": final_pt.tolist(),
    }


def _normalize_negative_vec_flags(argv):
    """Rewrite ['--socket', '-0.1,0.2,0.3'] -> ['--socket=-0.1,0.2,0.3'] so argparse accepts negative X."""
    vec_flags = {"--socket", "--socket-offset", "--aim-dir"}
    raw = list(os.sys.argv[1:] if argv is None else argv)
    out = []
    i = 0
    while i < len(raw):
        tok = raw[i]
        if tok in vec_flags and i + 1 < len(raw) and raw[i + 1].startswith("-"):
            nxt = raw[i + 1]
            if len(nxt) > 1 and (nxt[1].isdigit() or nxt[1] == "."):
                out.append("%s=%s" % (tok, nxt))
                i += 2
                continue
        out.append(tok)
        i += 1
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Mount a prop_scale.py-scaled prop GLB into a figure hand socket."
    )
    ap.add_argument("--body-glb", required=True, help="Posed figure GLB")
    ap.add_argument("--prop-glb", required=True, help="Scaled prop GLB with .prop.json sidecar")
    ap.add_argument("--out", required=True, help="Output composite 2-node GLB path")
    ap.add_argument("--body-name", default="body", help="Node name for the body mesh")
    ap.add_argument("--prop-name", default=None, help="Node name for the prop mesh")
    ap.add_argument("--socket", default=None, help="Joint name in --body-glb or x,y,z coordinates")
    ap.add_argument("--palm-radius", type=float, default=0.045,
                    help="Radius around socket for palm vertex refinement")
    ap.add_argument("--socket-offset", default=None, help="Optional dx,dy,dz offset after refinement")
    ap.add_argument("--aim-dir", default="0,1,0",
                    help="Target world direction for pommel->tip vector (default 0,1,0)")
    ap.add_argument("--grip-mode", default="auto",
                    choices=("auto", "crossguard", "top_bail", "center"),
                    help="Grip anchor mode (default: auto, falls back to sidecar or crossguard)")
    ap.add_argument("--json-out", default=None, help="Optional path for JSON mounting receipt")
    args = ap.parse_args(_normalize_negative_vec_flags(argv))

    body_geom = _load_geometry(args.body_glb, "body")
    prop_geom = _load_geometry(args.prop_glb, "prop")
    meta, measured_longest = _verify_prop_scale(args.prop_glb, prop_geom)

    prop_name = args.prop_name or meta.get("prop") or "prop"
    socket_spec = args.socket if args.socket is not None else meta.get("attach")
    socket_offset = (
        _parse_vec3(args.socket_offset, "--socket-offset")
        if args.socket_offset
        else np.zeros(3, dtype=np.float64)
    )
    aim_dir = _parse_vec3(args.aim_dir, "--aim-dir")

    grip_pt, blade_dir, grip_info = _locate_grip_and_axis(
        prop_geom, meta, grip_mode=args.grip_mode
    )
    socket_pt, socket_info = _resolve_socket(
        args.body_glb, body_geom, socket_spec, args.palm_radius, socket_offset
    )

    rot3 = _rotation_matrix_align(blade_dir, aim_dir)
    xform = np.eye(4, dtype=np.float64)
    xform[:3, :3] = rot3
    xform[:3, 3] = socket_pt - (rot3 @ grip_pt)
    prop_geom.apply_transform(xform)

    scene = trimesh.Scene({args.body_name: body_geom, prop_name: prop_geom})
    out_dir = os.path.dirname(os.path.abspath(args.out)) or "."
    os.makedirs(out_dir, exist_ok=True)
    glb_bytes = trimesh.exchange.gltf.export_glb(scene)
    with open(args.out, "wb") as fh:
        fh.write(glb_bytes)

    receipt = {
        "body_glb": args.body_glb,
        "prop_glb": args.prop_glb,
        "out_glb": args.out,
        "body_name": args.body_name,
        "prop_name": prop_name,
        "measured_longest_axis_units": measured_longest,
        "declared_longest_axis_units": float(meta["stored_longest_axis_units"]),
        "grip": grip_info,
        "socket": socket_info,
        "aim_dir": (aim_dir / float(np.linalg.norm(aim_dir))).tolist(),
        "transform_4x4": xform.tolist(),
    }
    if args.json_out:
        jdir = os.path.dirname(os.path.abspath(args.json_out)) or "."
        os.makedirs(jdir, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(receipt, fh, indent=2, ensure_ascii=True)
            fh.write("\n")

    print(
        "PROP MOUNT OK: %s + %s -> %s (socket=%s, grip=%s, longest=%.5f)"
        % (args.body_name, prop_name, args.out, socket_info["mode"], grip_info["source"], measured_longest)
    )


if __name__ == "__main__":
    main()
