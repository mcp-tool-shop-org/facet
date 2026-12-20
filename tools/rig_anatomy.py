"""Classify and rename generic glTF 2.0 skeleton joints without touching BIN bytes.

Reads a GLB container directly with struct + json + numpy (no bpy, no mesh loader),
computes world-space rest joint positions by composing node matrix/TRS down the node
tree, classifies generic bone_0..bone_N skeletons (biped, quadruped, winged_beast,
multi_limb), and optionally rewrites joint node names into the Mixamo or Armature
convention while keeping the BIN chunk byte-identical.

  python tools/rig_anatomy.py --glb in.glb [--out out.glb]
                              [--convention {mixamo,armature}]
                              [--report] [--json-out report.json]
"""
import argparse
import json
import math
import struct

import numpy as np

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

CONVENTIONS = ("mixamo", "armature")
EXOTIC_SUBTYPES = ("serpentine", "arachnid", "multi_arm", "floating")

FINGER_ORDER = ("thumb", "index", "middle", "ring", "pinky")


def read_glb_chunks(path):
    """Read (gltf_dict, bin_bytes_or_none) from a glTF 2.0 GLB container."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise SystemExit("ANDON: cannot read GLB %s: %s" % (path, exc))

    if len(raw) < 12:
        raise SystemExit("ANDON: %s is truncated (len %d < 12)" % (path, len(raw)))
    magic, version, length = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise SystemExit("ANDON: %s is not a GLB (magic %#x)" % (path, magic))
    if version != 2:
        raise SystemExit("ANDON: %s is glTF version %d, expected 2" % (path, version))
    if length > len(raw):
        raise SystemExit("ANDON: %s header length %d exceeds file size %d" % (path, length, len(raw)))

    offset = 12
    gltf_obj = None
    bin_bytes = None
    end = min(length, len(raw))
    while offset < end:
        if offset + 8 > end:
            raise SystemExit("ANDON: %s has truncated chunk header at offset %d" % (path, offset))
        clen, ctype = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + clen > end:
            raise SystemExit("ANDON: %s has truncated chunk body at offset %d" % (path, offset))
        payload = raw[offset:offset + clen]
        offset += clen
        if ctype == CHUNK_JSON:
            try:
                gltf_obj = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SystemExit("ANDON: %s has invalid JSON chunk: %s" % (path, exc))
        elif ctype == CHUNK_BIN:
            bin_bytes = payload

    if not isinstance(gltf_obj, dict):
        raise SystemExit("ANDON: %s has no valid JSON chunk" % path)
    return gltf_obj, bin_bytes


def write_glb_chunks(path, gltf_obj, bin_bytes):
    """Write a GLB preserving bin_bytes byte-for-byte (no re-encoding or padding shift)."""
    json_raw = json.dumps(gltf_obj, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(json_raw) % 4)) % 4
    if pad:
        json_raw = json_raw + (b" " * pad)

    chunks = [(CHUNK_JSON, json_raw)]
    if bin_bytes is not None:
        chunks.append((CHUNK_BIN, bin_bytes))

    total_len = 12 + sum(8 + len(payload) for _ctype, payload in chunks)
    parts = [struct.pack("<III", GLB_MAGIC, 2, total_len)]
    for ctype, payload in chunks:
        parts.append(struct.pack("<II", len(payload), ctype))
        parts.append(payload)

    with open(path, "wb") as fh:
        for part in parts:
            fh.write(part)


def _node_local_matrix(node):
    """Return 4x4 float64 local transform matrix for a glTF node."""
    if "matrix" in node:
        mat = node["matrix"]
        if len(mat) != 16:
            raise SystemExit("ANDON: node %r has invalid matrix length %d" % (node.get("name"), len(mat)))
        # glTF matrices are column-major
        return np.array(mat, dtype=np.float64).reshape((4, 4), order="F")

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

    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rot * s[np.newaxis, :]
    m[:3, 3] = t
    return m


def compute_world_transforms(gltf_obj):
    """Compute world 4x4 matrices and parent map for all glTF nodes."""
    nodes = gltf_obj.get("nodes", [])
    n = len(nodes)
    parent_of = {}
    for i, node in enumerate(nodes):
        for c in node.get("children", []):
            parent_of[c] = i

    world = [None] * n

    def resolve(idx, visiting):
        if world[idx] is not None:
            return world[idx]
        if idx in visiting:
            raise SystemExit("ANDON: cycle detected in glTF node hierarchy at node %d" % idx)
        visiting.add(idx)
        local = _node_local_matrix(nodes[idx])
        p = parent_of.get(idx)
        if p is None:
            wmat = local
        else:
            wmat = resolve(p, visiting) @ local
        visiting.remove(idx)
        world[idx] = wmat
        return wmat

    for i in range(n):
        resolve(i, set())
    return world, parent_of


def extract_skeleton(gltf_obj):
    """Extract primary skin joint indices, world positions, children, and parent map."""
    skins = gltf_obj.get("skins", [])
    if not skins:
        raise SystemExit("ANDON: GLB contains no skins")
    nodes = gltf_obj.get("nodes", [])
    joint_indices = []
    seen = set()
    for skin in skins:
        for j in skin.get("joints", []):
            if j not in seen:
                if j < 0 or j >= len(nodes):
                    raise SystemExit("ANDON: skin references out-of-range node index %d" % j)
                seen.add(j)
                joint_indices.append(j)
    if not joint_indices:
        raise SystemExit("ANDON: GLB skin contains zero joints")

    world, parent_of = compute_world_transforms(gltf_obj)
    jset = set(joint_indices)
    positions = {j: world[j][:3, 3].copy() for j in joint_indices}
    children = {j: [c for c in nodes[j].get("children", []) if c in jset] for j in joint_indices}
    joint_parent = {j: parent_of[j] if parent_of.get(j) in jset else None for j in joint_indices}
    roots = [j for j in joint_indices if joint_parent[j] is None]
    if not roots:
        raise SystemExit("ANDON: skin joint hierarchy has no root")

    return {
        "nodes": nodes,
        "joint_indices": joint_indices,
        "positions": positions,
        "children": children,
        "parent": joint_parent,
        "roots": roots,
    }


def _chain_nodes(start, children):
    """Follow a single-child chain from start; return list of node indices."""
    chain = [start]
    cur = start
    while len(children[cur]) == 1:
        cur = children[cur][0]
        chain.append(cur)
    return chain


def _subtree_nodes(start, children):
    """Return all node indices in the subtree rooted at start (inclusive)."""
    out = []
    stack = [start]
    while stack:
        cur = stack.pop()
        out.append(cur)
        for c in reversed(children[cur]):
            stack.append(c)
    return out


def _subtree_tip_pos(start, children, positions):
    """Mean position of leaves in start's subtree."""
    sub = _subtree_nodes(start, children)
    leaves = [n for n in sub if not children[n]]
    pts = [positions[n] for n in (leaves or sub)]
    return np.mean(np.stack(pts, axis=0), axis=0)


def _subtree_centroid(start, children, positions):
    sub = _subtree_nodes(start, children)
    pts = [positions[n] for n in sub]
    return np.mean(np.stack(pts, axis=0), axis=0)


def _detect_axes(skel):
    """Auto-detect (up_axis, lateral_axis, forward_axis) indices in (0, 1, 2).

    glTF is canonically Y-up (axis 1), but some exporters emit Z-up (axis 2).
    We compare root-to-max-descendant span along Y vs Z, and pick the wider
    remaining horizontal axis as lateral (left/right).
    """
    positions = skel["positions"]
    root_pos = positions[skel["roots"][0]]
    pts = np.stack([positions[j] for j in skel["joint_indices"]], axis=0)
    span = pts.max(axis=0) - pts.min(axis=0)

    # Check upward and downward (to floor) span from root along Y (1) vs Z (2)
    y_up_span = float(pts[:, 1].max() - root_pos[1])
    z_up_span = float(pts[:, 2].max() - root_pos[2])
    y_down_span = float(root_pos[1] - pts[:, 1].min())
    z_down_span = float(root_pos[2] - pts[:, 2].min())

    # Identify bilateral off-midline leaf joints (hands/feet/wings) so a long
    # Y-up quadruped whose snout (+Z) and tail (-Z) outspan its height (Y) is
    # never mistaken for a Z-up skeleton.
    children = skel["children"]
    leaves = [j for j in skel["joint_indices"] if not children[j]]
    x_thresh = max(0.04 * float(span[0]), 1e-4)
    off_mid = [positions[j] for j in leaves if abs(float(positions[j][0] - root_pos[0])) > x_thresh]
    z_looks_like_fore_aft = False
    if len(off_mid) >= 2 and span[1] > 1e-6 and span[2] > 1e-6:
        min_y_off = min(float(p[1]) for p in off_mid)
        min_z_off = min(float(p[2]) for p in off_mid)
        # Grounded feet reach the Y floor, whereas Z min is an axial tail tip
        if (min_y_off - float(pts[:, 1].min())) <= 0.12 * float(span[1]) and (
            min_z_off - float(pts[:, 2].min())
        ) >= 0.25 * float(span[2]):
            z_looks_like_fore_aft = True

    # Default to canonical glTF Y-up unless Z clearly carries vertical rise
    # and downward leg reach to the floor.
    if (
        not z_looks_like_fore_aft
        and z_up_span > y_up_span * 1.15
        and z_down_span > y_down_span * 1.15
        and span[2] >= span[1]
    ):
        up = 2
        horiz = (0, 1)
    else:
        up = 1
        horiz = (0, 2)

    # Lateral axis: prefer X (0) if symmetric around root or comparable to depth
    h0, h1 = horiz
    rel = pts - root_pos[np.newaxis, :]
    sym0 = abs(float(rel[:, h0].max() + rel[:, h0].min()))
    sym1 = abs(float(rel[:, h1].max() + rel[:, h1].min()))
    # Pick axis 0 (X) unless axis 1/2 is dramatically wider AND more symmetric
    if span[h1] > span[h0] * 1.4 and sym1 < sym0 * 0.5:
        lat, fwd = h1, h0
    else:
        lat, fwd = h0, h1

    return up, lat, fwd


def _format_name(canonical, convention):
    """Map canonical anatomical token to Mixamo or Armature bone name."""
    if convention == "armature":
        return canonical

    mixamo_map = {
        "hips": "mixamorig:Hips",
        "spine": "mixamorig:Spine",
        "spine1": "mixamorig:Spine1",
        "spine2": "mixamorig:Spine2",
        "chest": "mixamorig:Spine2",
        "neck": "mixamorig:Neck",
        "head": "mixamorig:Head",
        "clavicle_l": "mixamorig:LeftShoulder",
        "clavicle_r": "mixamorig:RightShoulder",
        "upper_arm_l": "mixamorig:LeftArm",
        "upper_arm_r": "mixamorig:RightArm",
        "forearm_l": "mixamorig:LeftForeArm",
        "forearm_r": "mixamorig:RightForeArm",
        "hand_l": "mixamorig:LeftHand",
        "hand_r": "mixamorig:RightHand",
        "thigh_l": "mixamorig:LeftUpLeg",
        "thigh_r": "mixamorig:RightUpLeg",
        "shin_l": "mixamorig:LeftLeg",
        "shin_r": "mixamorig:RightLeg",
        "foot_l": "mixamorig:LeftFoot",
        "foot_r": "mixamorig:RightFoot",
        "toe_l": "mixamorig:LeftToeBase",
        "toe_r": "mixamorig:RightToeBase",
    }
    if canonical in mixamo_map:
        return mixamo_map[canonical]

    # Finger chains: finger_<l|r>_<finger>_<idx> -> mixamorig:LeftHandIndex1
    parts = canonical.split("_")
    if len(parts) == 4 and parts[0] == "finger" and parts[1] in ("l", "r"):
        side = "Left" if parts[1] == "l" else "Right"
        fname = parts[2].capitalize()
        idx = int(parts[3]) + 1
        return "mixamorig:%sHand%s%d" % (side, fname, idx)

    # Extra spine segments: spine3 -> mixamorig:Spine3
    if canonical.startswith("spine") and canonical[5:].isdigit():
        return "mixamorig:Spine%s" % canonical[5:]
    if canonical.startswith("neck") and canonical[4:].isdigit():
        return "mixamorig:Neck%s" % canonical[4:]
    if canonical.startswith("head") and canonical[4:].isdigit():
        return "mixamorig:Head%s" % canonical[4:]

    # Creature chains remain descriptive ASCII tokens in both conventions
    return canonical


def _assign_finger_chain(branch_children, hand_node, side_tag, positions, fwd, up, children, rename_map):
    """Assign thumb/index/middle/ring/pinky names to finger sub-chains."""
    # Sort finger branches across the forward/up spread for deterministic ordering
    def fkey(idx):
        p = _subtree_centroid(idx, children, positions)
        return (-float(p[fwd]), float(p[up]), idx)

    ordered = sorted(branch_children, key=fkey)
    for fi, start in enumerate(ordered):
        fname = FINGER_ORDER[fi] if fi < len(FINGER_ORDER) else ("finger%d" % fi)
        chain = _chain_nodes(start, children)
        for seg, node_idx in enumerate(chain):
            rename_map[node_idx] = "finger_%s_%s_%d" % (side_tag, fname, seg)
        # Handle any extra branching inside a finger subtree deterministically
        tail = chain[-1]
        if len(children[tail]) > 1:
            for bi, bc in enumerate(sorted(children[tail])):
                for si, snode in enumerate(_subtree_nodes(bc, children)):
                    rename_map[snode] = "finger_%s_%s_b%d_%d" % (side_tag, fname, bi, si)


def _assign_arm_chain(start, side_tag, positions, lat, fwd, up, children, rename_map):
    """Classify arm subtree (optional clavicle + upper_arm + forearm + hand + fingers)."""
    chain = _chain_nodes(start, children)
    tail = chain[-1]
    sub_children = children[tail]

    # Decide if chain[0] is a clavicle: if we have >= 4 nodes in the main chain,
    # or >= 3 nodes with finger children branching off the last node (hand).
    has_fingers = len(sub_children) >= 2
    if len(chain) >= 4 or (len(chain) == 3 and has_fingers):
        arm_roles = ["clavicle", "upper_arm", "forearm", "hand"]
    elif len(chain) == 3:
        arm_roles = ["upper_arm", "forearm", "hand"]
    elif len(chain) == 2:
        arm_roles = ["upper_arm", "forearm"]
    else:
        arm_roles = ["upper_arm"]

    for i, node_idx in enumerate(chain):
        if i < len(arm_roles):
            rename_map[node_idx] = "%s_%s" % (arm_roles[i], side_tag)
        else:
            rename_map[node_idx] = "finger_%s_index_%d" % (side_tag, i - len(arm_roles))

    if has_fingers:
        _assign_finger_chain(sub_children, tail, side_tag, positions, fwd, up, children, rename_map)
    elif len(sub_children) == 1:
        # Rare single continuation child
        for si, snode in enumerate(_subtree_nodes(sub_children[0], children)):
            rename_map[snode] = "hand_%s_ext_%d" % (side_tag, si)


def _assign_leg_chain(start, side_tag, children, rename_map):
    """Classify leg chain into thigh, shin, foot, toe."""
    roles = ["thigh", "shin", "foot", "toe"]
    chain = _chain_nodes(start, children)
    for i, node_idx in enumerate(chain):
        if i < len(roles):
            rename_map[node_idx] = "%s_%s" % (roles[i], side_tag)
        else:
            rename_map[node_idx] = "toe_%s_%d" % (side_tag, i - len(roles))
    tail = chain[-1]
    if len(children[tail]) > 1:
        for bi, bc in enumerate(sorted(children[tail])):
            for si, snode in enumerate(_subtree_nodes(bc, children)):
                rename_map[snode] = "toe_%s_b%d_%d" % (side_tag, bi, si)


def _classify_biped(skel, up, lat, fwd):
    """Try to classify skeleton as a biped. Returns (rename_map, details) or None."""
    positions = skel["positions"]
    children = skel["children"]
    root = skel["roots"][0]
    root_pos = positions[root]
    root_children = children[root]
    if len(root_children) < 3:
        return None

    # Partition root children into downward legs and upward spine candidate(s).
    # Use the end of each root child's unbranched chain (chest vs foot/toe)
    # rather than mean subtree leaf height so A-pose bipeds whose finger leaves
    # hang below pelvis height still classify their spine as upward.
    scored = []
    for c in root_children:
        c_chain = _chain_nodes(c, children)
        end_pos = positions[c_chain[-1]]
        dy = float(end_pos[up] - root_pos[up])
        dl = float(positions[c][lat] - root_pos[lat])
        scored.append((c, dy, dl))

    downward = [x for x in scored if x[1] < 0.0]
    upward = [x for x in scored if x[1] >= 0.0]
    if len(downward) != 2 or len(upward) != 1:
        return None

    spine_start = upward[0][0]
    # Sort legs by signed lateral coordinate: +lat = left (l), -lat = right (r)
    downward_sorted = sorted(downward, key=lambda x: (-x[2], x[0]))
    leg_l, leg_r = downward_sorted[0][0], downward_sorted[1][0]

    # Walk upward spine chain to chest branch (>= 3 children)
    spine_chain = _chain_nodes(spine_start, children)
    chest = spine_chain[-1]
    chest_children = children[chest]
    if len(chest_children) < 3:
        return None

    # Separate chest children into medial neck/head chain and 2 lateral arm chains
    chest_pos = positions[chest]
    arm_candidates = []
    for c in chest_children:
        tip = _subtree_tip_pos(c, children, positions)
        abs_lat = abs(float(tip[lat] - chest_pos[lat]))
        up_delta = float(tip[up] - chest_pos[up])
        signed_lat = float(tip[lat] - chest_pos[lat])
        arm_candidates.append((c, abs_lat, up_delta, signed_lat))

    # Neck is the most medial upward child
    neck_cand = sorted(arm_candidates, key=lambda x: (x[1], -x[2], x[0]))[0]
    others = [x for x in arm_candidates if x[0] != neck_cand[0]]
    if len(others) < 2:
        return None

    # Require the two lateral branches to sit on opposite sides of the chest
    others_sorted = sorted(others, key=lambda x: (-x[3], x[0]))
    if len(others_sorted) == 2 and others_sorted[0][3] * others_sorted[1][3] >= 0.0:
        return None

    arm_l = others_sorted[0][0]
    arm_r = others_sorted[1][0]
    extra_chest = [x[0] for x in others_sorted[2:]]

    rename_map = {root: "hips"}
    if len(spine_chain) == 1:
        rename_map[spine_chain[0]] = "chest"
    elif len(spine_chain) == 2:
        rename_map[spine_chain[0]] = "spine"
        rename_map[spine_chain[1]] = "chest"
    else:
        for i, node_idx in enumerate(spine_chain[:-1]):
            rename_map[node_idx] = "spine" if i == 0 else ("spine%d" % i)
        rename_map[chest] = "chest"

    # Neck + head chain
    neck_chain = _chain_nodes(neck_cand[0], children)
    if len(neck_chain) == 1:
        rename_map[neck_chain[0]] = "head"
    else:
        rename_map[neck_chain[0]] = "neck"
        rename_map[neck_chain[1]] = "head"
        for i, node_idx in enumerate(neck_chain[2:]):
            rename_map[node_idx] = "head%d" % (i + 1)

    _assign_arm_chain(arm_l, "l", positions, lat, fwd, up, children, rename_map)
    _assign_arm_chain(arm_r, "r", positions, lat, fwd, up, children, rename_map)
    _assign_leg_chain(leg_l, "l", children, rename_map)
    _assign_leg_chain(leg_r, "r", children, rename_map)

    for bi, ec in enumerate(extra_chest):
        for si, snode in enumerate(_subtree_nodes(ec, children)):
            rename_map[snode] = "chest_extra_%d_%d" % (bi, si)

    return rename_map, {
        "archetype": "biped",
        "spine_count": len(spine_chain),
        "has_clavicles": ("clavicle_l" in rename_map.values() or "clavicle_r" in rename_map.values()),
        "finger_joint_count": sum(1 for v in rename_map.values() if v.startswith("finger_")),
    }


def _classify_creature(skel, up, lat, fwd):
    """Classify quadruped / winged_beast / multi_limb creature skeletons."""
    positions = skel["positions"]
    children = skel["children"]
    root = skel["roots"][0]
    root_pos = positions[root]

    # Collect all branching hubs along the primary spine/body trunk
    rename_map = {root: "pelvis"}
    tail_nodes = []
    hind_legs = []
    front_legs = []
    wings = []
    neck_nodes = []

    def is_wing_like(node_idx):
        tip = _subtree_tip_pos(node_idx, children, positions)
        lat_span = abs(float(tip[lat] - root_pos[lat]))
        up_span = float(tip[up] - positions[node_idx][up])
        return up_span > 0.05 or (lat_span > 0.25 and up_span >= -0.05)

    def label_branch_chain(start, prefix):
        chain = _chain_nodes(start, children)
        for i, n in enumerate(chain):
            rename_map[n] = "%s_%d" % (prefix, i)
        tail_n = chain[-1]
        if len(children[tail_n]) > 1:
            for bi, bc in enumerate(sorted(children[tail_n])):
                for si, sn in enumerate(_subtree_nodes(bc, children)):
                    rename_map[sn] = "%s_b%d_%d" % (prefix, bi, si)
        return chain

    # Compute sagittal body width for midline-base tail detection.
    all_lat_vals = [float(pos[lat]) for pos in positions.values()]
    body_width = (max(all_lat_vals) - min(all_lat_vals)) if all_lat_vals else 1.0
    if body_width <= 1e-6:
        body_width = 1.0
    midline_tol = 0.06 * body_width

    def _pair_bilateral_downward_legs(cand_nodes, hub_pos):
        """Split candidate child nodes into (left_leg, right_leg, remaining)."""
        downward = []
        for cn in cand_nodes:
            tip = _subtree_tip_pos(cn, children, positions)
            dx_tip = float(tip[lat] - hub_pos[lat])
            if abs(dx_tip) > 0.05 and float(tip[up]) < float(hub_pos[up]):
                downward.append((cn, dx_tip))
        best_pair = None
        best_score = None
        for i in range(len(downward)):
            ni, xi = downward[i]
            for j in range(i + 1, len(downward)):
                nj, xj = downward[j]
                if xi * xj < 0.0:
                    # Prefer most symmetric lateral pair with largest span
                    asym = abs(abs(xi) - abs(xj))
                    span = abs(xi - xj)
                    score = (asym, -span, ni, nj)
                    if best_score is None or score < best_score:
                        best_score = score
                        best_pair = (ni, nj) if xi >= 0.0 else (nj, ni)
        if best_pair is None:
            return None, None, list(cand_nodes)
        used = {best_pair[0], best_pair[1]}
        remaining = [cn for cn in cand_nodes if cn not in used]
        return best_pair[0], best_pair[1], remaining

    def label_posterior_chain(start, prefix, start_idx=0):
        """Label posterior chain; split sacral/pelvic hubs into hind legs + tail."""
        chain = _chain_nodes(start, children)
        for i, n in enumerate(chain):
            rename_map[n] = "%s_%d" % (prefix, start_idx + i)
            tail_nodes.append(n)
        end_n = chain[-1]
        end_ch = children[end_n]
        if len(end_ch) < 2:
            return chain
        end_pos = positions[end_n]
        if not hind_legs:
            l_leg, r_leg, rem = _pair_bilateral_downward_legs(end_ch, end_pos)
            if l_leg is not None and r_leg is not None:
                hind_legs.extend(label_branch_chain(l_leg, "hind_leg_l"))
                hind_legs.extend(label_branch_chain(r_leg, "hind_leg_r"))
                next_idx = start_idx + len(chain)
                for ri, rn in enumerate(sorted(rem)):
                    sub_prefix = prefix if ri == 0 else ("%s%d" % (prefix, ri))
                    label_posterior_chain(rn, sub_prefix, next_idx if ri == 0 else 0)
                return chain
        for bi, bc in enumerate(sorted(end_ch)):
            for si, sn in enumerate(_subtree_nodes(bc, children)):
                rename_map[sn] = "%s_b%d_%d" % (prefix, bi, si)
        return chain

    # Partition root children into: forward torso/spine, backward tail, lateral hind legs
    root_children = children[root]
    lateral_root = []
    axial_root = []
    for c in root_children:
        tip = _subtree_tip_pos(c, children, positions)
        abs_lat = abs(float(tip[lat] - root_pos[lat]))
        base_lat = abs(float(positions[c][lat] - root_pos[lat]))
        dfwd = float(tip[fwd] - root_pos[fwd])
        sub_sz = len(_subtree_nodes(c, children))
        if abs_lat > 0.05:
            lateral_root.append((c, float(tip[lat] - root_pos[lat]), base_lat, dfwd, sub_sz))
        else:
            axial_root.append((c, dfwd, sub_sz))

    # Separate bilateral downward hind-leg pairs from unpaired midline-base curved tails
    if len(lateral_root) >= 2:
        lat_nodes = [item[0] for item in lateral_root]
        left_hind, right_hind, rem_lat = _pair_bilateral_downward_legs(lat_nodes, root_pos)
        if left_hind is not None and right_hind is not None:
            hind_legs.extend(label_branch_chain(left_hind, "hind_leg_l"))
            hind_legs.extend(label_branch_chain(right_hind, "hind_leg_r"))
            extra_idx = 0
            for item in lateral_root:
                cn, _slat, base_lat, dfwd, sub_sz = item
                if cn in (left_hind, right_hind):
                    continue
                if base_lat <= midline_tol:
                    axial_root.append((cn, dfwd, sub_sz))
                else:
                    label_branch_chain(cn, "pelvis_limb_%d" % extra_idx)
                    extra_idx += 1
        else:
            lat_sorted = sorted(lateral_root, key=lambda x: (-x[1], x[0]))
            left_hind, right_hind = lat_sorted[0][0], lat_sorted[1][0]
            hind_legs.extend(label_branch_chain(left_hind, "hind_leg_l"))
            hind_legs.extend(label_branch_chain(right_hind, "hind_leg_r"))
            extra_idx = 0
            for cn, _slat, base_lat, dfwd, sub_sz in lat_sorted[2:]:
                if base_lat <= midline_tol:
                    axial_root.append((cn, dfwd, sub_sz))
                else:
                    label_branch_chain(cn, "pelvis_limb_%d" % extra_idx)
                    extra_idx += 1
    elif len(lateral_root) == 1:
        cn, slat, base_lat, dfwd, sub_sz = lateral_root[0]
        if base_lat <= midline_tol:
            axial_root.append((cn, dfwd, sub_sz))
        else:
            side = "l" if slat >= 0 else "r"
            hind_legs.extend(label_branch_chain(cn, "hind_leg_%s" % side))

    # Separate axial root children into torso (largest subtree / positive fwd) and tail
    torso_start = None
    if axial_root:
        # Largest subtree is usually torso; if tied, pick the higher forward value
        axial_sorted = sorted(axial_root, key=lambda x: (-x[2], -x[1], x[0]))
        torso_start = axial_sorted[0][0]
        for ti, (tc, _df, _sz) in enumerate(axial_sorted[1:]):
            prefix = "tail" if ti == 0 else ("tail%d" % ti)
            label_posterior_chain(tc, prefix)

    def _has_downstream_lateral_hub(start_node):
        for n in _subtree_nodes(start_node, children):
            n_ch = children[n]
            if len(n_ch) >= 2:
                n_pos = positions[n]
                lat_cnt = sum(
                    1 for cc in n_ch
                    if abs(float(_subtree_tip_pos(cc, children, positions)[lat] - n_pos[lat])) > 0.05
                )
                if lat_cnt >= 2:
                    return True
        return False

    # Walk torso/spine from torso_start through pelvic/lumbar and chest/shoulder hubs
    if torso_start is not None:
        spine_idx = 0
        cur = torso_start
        while cur is not None:
            ch = children[cur]
            if len(ch) == 0:
                rename_map[cur] = "head"
                neck_nodes.append(cur)
                break
            if len(ch) == 1:
                rename_map[cur] = "spine_%d" % spine_idx
                spine_idx += 1
                cur = ch[0]
                continue

            cur_pos = positions[cur]
            lat_branches = []
            axial_branches = []
            for c in ch:
                tip = _subtree_tip_pos(c, children, positions)
                signed_lat = float(tip[lat] - cur_pos[lat])
                if abs(signed_lat) > 0.05:
                    lat_branches.append((c, signed_lat, is_wing_like(c)))
                else:
                    axial_branches.append((c, float(tip[up] - cur_pos[up]), float(tip[fwd] - cur_pos[fwd])))

            # Check if an axial branch continues forward to a downstream shoulder/chest hub
            trunk_continuations = [
                ab for ab in axial_branches if _has_downstream_lateral_hub(ab[0])
            ]
            if trunk_continuations and not hind_legs and lat_branches:
                rename_map[cur] = "spine_%d" % spine_idx
                spine_idx += 1
                l_sorted = sorted(lat_branches, key=lambda b: (-b[1], b[0]))
                for li, (ln, _llat, _wl) in enumerate(l_sorted):
                    side = "l" if li == 0 else ("r" if li == 1 else ("x%d" % li))
                    hind_legs.extend(label_branch_chain(ln, "hind_leg_%s" % side))
                trunk_sorted = sorted(trunk_continuations, key=lambda x: (-x[2], -x[1], x[0]))
                next_trunk = trunk_sorted[0][0]
                for ei, (en, _du, _df) in enumerate(axial_branches):
                    if en != next_trunk:
                        label_branch_chain(en, "spine_extra_%d" % ei)
                cur = next_trunk
                continue

            # Terminal chest/shoulder hub (neck + front legs + optional dorsal wings)
            rename_map[cur] = "chest" if spine_idx > 0 else "spine_0"
            spine_idx += 1

            # Pair lateral branches into wings (dorsal/elevated) and front legs (lower)
            wing_cands = [b for b in lat_branches if b[2]]
            leg_cands = [b for b in lat_branches if not b[2]]
            # If we have 4 lateral branches and is_wing_like put all in one bucket, split by tip height
            if len(lat_branches) >= 4 and (len(wing_cands) < 2 or len(leg_cands) < 2):
                by_h = sorted(lat_branches, key=lambda b: -float(_subtree_tip_pos(b[0], children, positions)[up]))
                wing_cands = by_h[:2]
                leg_cands = by_h[2:]

            if wing_cands:
                w_sorted = sorted(wing_cands, key=lambda b: (-b[1], b[0]))
                for wi, (wn, wlat, _wl) in enumerate(w_sorted):
                    side = "l" if wi == 0 else ("r" if wi == 1 else ("x%d" % wi))
                    wings.extend(label_branch_chain(wn, "wing_%s" % side))

            if leg_cands:
                l_sorted = sorted(leg_cands, key=lambda b: (-b[1], b[0]))
                for li, (ln, llat, _wl) in enumerate(l_sorted):
                    side = "l" if li == 0 else ("r" if li == 1 else ("x%d" % li))
                    front_legs.extend(label_branch_chain(ln, "front_leg_%s" % side))

            if axial_branches:
                ax_sorted = sorted(axial_branches, key=lambda x: (-x[1], -x[2], x[0]))
                neck_start = ax_sorted[0][0]
                nchain = label_branch_chain(neck_start, "neck")
                neck_nodes.extend(nchain)
                if nchain:
                    rename_map[nchain[-1]] = "head"
                for ei, (en, _du, _df) in enumerate(ax_sorted[1:]):
                    label_branch_chain(en, "spine_extra_%d" % ei)
            break

    # Assign any remaining unmapped joints deterministically
    for idx, j in enumerate(skel["joint_indices"]):
        if j not in rename_map:
            rename_map[j] = "aux_%d" % idx

    limb_count = (1 if hind_legs else 0) + (1 if front_legs else 0)
    if wings and (hind_legs or front_legs):
        archetype = "winged_beast"
    elif limb_count >= 2:
        archetype = "quadruped"
    else:
        archetype = "multi_limb"

    return rename_map, {
        "archetype": archetype,
        "tail_joint_count": len(tail_nodes),
        "wing_joint_count": len(wings),
        "front_leg_joint_count": len(front_legs),
        "hind_leg_joint_count": len(hind_legs),
        "neck_joint_count": len(neck_nodes),
    }


def _classify_exotic(skel, up, lat, fwd, subtype):
    """Classify skeleton joints under an explicit exotic subtype with zero pelvis_limb_* leftovers."""
    if subtype not in EXOTIC_SUBTYPES:
        raise SystemExit(
            "ANDON: unknown exotic subtype %r (expected one of %s)" % (subtype, list(EXOTIC_SUBTYPES))
        )

    positions = skel["positions"]
    children = skel["children"]
    root = skel["roots"][0]
    root_pos = positions[root]
    rename_map = {}

    def label_chain(start, prefix):
        chain = _chain_nodes(start, children)
        for i, n in enumerate(chain):
            rename_map[n] = "%s_%d" % (prefix, i)
        tail_n = chain[-1]
        if len(children[tail_n]) > 1:
            for bi, bc in enumerate(sorted(children[tail_n])):
                for si, sn in enumerate(_subtree_nodes(bc, children)):
                    rename_map[sn] = "%s_b%d_%d" % (prefix, bi, si)
        return chain

    if subtype == "serpentine":
        rename_map[root] = "spine_0"
        axial_count = 1
        leg_count = 0
        # Reject any lateral/downward leg-like branches; allow only axial spine/tail chains
        def walk_axial(node_idx, prefix, start_idx):
            nonlocal axial_count, leg_count
            idx = start_idx
            cur = node_idx
            while cur is not None:
                rename_map[cur] = "%s_%d" % (prefix, idx)
                axial_count += 1
                idx += 1
                ch = children[cur]
                if not ch:
                    break
                if len(ch) == 1:
                    cur = ch[0]
                    continue
                cur_pos = positions[cur]
                lat_kids = [
                    c for c in ch
                    if abs(float(_subtree_tip_pos(c, children, positions)[lat] - cur_pos[lat])) > 0.05
                ]
                if lat_kids:
                    leg_count += len(lat_kids)
                    raise SystemExit(
                        "ANDON: serpentine skeleton must have 0 legs, found %d lateral branch(es)" % leg_count
                    )
                for bi, bc in enumerate(sorted(ch)):
                    walk_axial(bc, "tail" if bi == 0 else ("tail%d" % bi), 0 if bi > 0 else idx)
                break

        root_ch = children[root]
        for ci, c in enumerate(root_ch):
            tip = _subtree_tip_pos(c, children, positions)
            if abs(float(tip[lat] - root_pos[lat])) > 0.05:
                leg_count += 1
        if leg_count > 0:
            raise SystemExit(
                "ANDON: serpentine skeleton must have 0 legs, found %d lateral branch(es)" % leg_count
            )
        for ci, c in enumerate(root_ch):
            tip = _subtree_tip_pos(c, children, positions)
            is_fwd = float(tip[fwd] - root_pos[fwd]) >= 0.0
            if ci == 0 and is_fwd:
                walk_axial(c, "spine", 1)
            else:
                walk_axial(c, "tail" if ci <= 1 else ("tail%d" % ci), 0)

        if axial_count < 8:
            raise SystemExit(
                "ANDON: serpentine skeleton requires >= 8 axial spine/tail joints, found %d" % axial_count
            )
        details = {
            "archetype": "serpentine",
            "exotic_subtype": "serpentine",
            "axial_joint_count": axial_count,
            "leg_chain_count": 0,
        }

    elif subtype == "arachnid":
        rename_map[root] = "core_0"
        lateral_chains = []
        lat_vals = [float(p[lat]) for p in positions.values()]
        lat_span = max(max(lat_vals) - min(lat_vals), 1e-3) if lat_vals else 1.0

        # Expand midline multi-child spine/abdomen hubs BEFORE evaluating _subtree_tip_pos,
        # so asymmetric leg counts under a central hub never misclassify the hub as 1 leg.
        def collect_arachnid_hub(hub, depth=0):
            for c in children[hub]:
                c_lat_off = abs(float(positions[c][lat] - root_pos[lat]))
                if c_lat_off <= 0.08 * lat_span and len(children[c]) >= 2:
                    rename_map[c] = "spine_%d" % depth
                    collect_arachnid_hub(c, depth + 1)
                    continue
                tip = _subtree_tip_pos(c, children, positions)
                slat = float(tip[lat] - positions[hub][lat])
                if abs(slat) > min(0.05, 0.05 * lat_span):
                    lateral_chains.append((c, slat))
                else:
                    rename_map[c] = "spine_%d" % depth
                    collect_arachnid_hub(c, depth + 1)

        collect_arachnid_hub(root, 0)
        if len(lateral_chains) < 6:
            raise SystemExit(
                "ANDON: arachnid skeleton requires >= 6 lateral leg chains, found %d" % len(lateral_chains)
            )
        left_chains = sorted(
            [item for item in lateral_chains if item[1] >= 0.0],
            key=lambda x: (-float(_subtree_tip_pos(x[0], children, positions)[fwd]), x[0]),
        )
        right_chains = sorted(
            [item for item in lateral_chains if item[1] < 0.0],
            key=lambda x: (-float(_subtree_tip_pos(x[0], children, positions)[fwd]), x[0]),
        )
        for k, (cn, _sl) in enumerate(left_chains):
            label_chain(cn, "leg_%d_l" % k)
        for k, (cn, _sl) in enumerate(right_chains):
            label_chain(cn, "leg_%d_r" % k)
        details = {
            "archetype": "arachnid",
            "exotic_subtype": "arachnid",
            "leg_chain_count": len(lateral_chains),
        }

    elif subtype == "multi_arm":
        rename_map[root] = "pelvis"
        arm_chains = []
        spine_idx = 0

        def collect_arm_hub(hub):
            nonlocal spine_idx
            for c in children[hub]:
                tip = _subtree_tip_pos(c, children, positions)
                slat = float(tip[lat] - positions[hub][lat])
                du = float(tip[up] - root_pos[up])
                if abs(slat) > 0.05 and du >= -0.05:
                    arm_chains.append((c, slat, float(tip[up])))
                elif abs(slat) > 0.05:
                    side = "l" if slat >= 0.0 else "r"
                    label_chain(c, "leg_%s" % side)
                else:
                    if len(children[c]) >= 2:
                        rename_map[c] = "spine_%d" % spine_idx
                        spine_idx += 1
                        collect_arm_hub(c)
                    else:
                        if du > 0.0:
                            label_chain(c, "head")
                        else:
                            label_chain(c, "tail")

        collect_arm_hub(root)
        if len(arm_chains) < 4:
            raise SystemExit(
                "ANDON: multi_arm skeleton requires >= 4 upper arm chains, found %d" % len(arm_chains)
            )
        left_arms = sorted([a for a in arm_chains if a[1] >= 0.0], key=lambda x: (-x[2], x[0]))
        right_arms = sorted([a for a in arm_chains if a[1] < 0.0], key=lambda x: (-x[2], x[0]))
        for k, (cn, _sl, _up) in enumerate(left_arms):
            label_chain(cn, "arm_%d_l" % k)
        for k, (cn, _sl, _up) in enumerate(right_arms):
            label_chain(cn, "arm_%d_r" % k)
        details = {
            "archetype": "multi_arm",
            "exotic_subtype": "multi_arm",
            "arm_chain_count": len(arm_chains),
        }

    else:  # floating
        rename_map[root] = "core_0"
        tentacle_idx = 0
        for c in children[root]:
            label_chain(c, "tentacle_%d" % tentacle_idx)
            tentacle_idx += 1
        details = {
            "archetype": "floating",
            "exotic_subtype": "floating",
            "tentacle_chain_count": tentacle_idx,
        }

    for idx, j in enumerate(skel["joint_indices"]):
        if j not in rename_map:
            rename_map[j] = "aux_%d" % idx

    leftovers = [v for v in rename_map.values() if v.startswith("pelvis_limb_")]
    if leftovers:
        raise SystemExit("ANDON: exotic subtype %r left pelvis_limb_* joints: %s" % (subtype, leftovers))

    return rename_map, details


def classify_and_map(gltf_obj, convention="mixamo", exotic_subtype=None):
    """Classify skeleton joints and return (report_dict, node_idx_to_new_name)."""
    if convention not in CONVENTIONS:
        raise SystemExit("ANDON: unknown convention %r (expected one of %s)" % (convention, list(CONVENTIONS)))

    skel = extract_skeleton(gltf_obj)
    up, lat, fwd = _detect_axes(skel)

    if exotic_subtype is not None:
        canonical_map, details = _classify_exotic(skel, up, lat, fwd, exotic_subtype)
    else:
        biped = _classify_biped(skel, up, lat, fwd)
        if biped is not None:
            canonical_map, details = biped
        else:
            canonical_map, details = _classify_creature(skel, up, lat, fwd)

    # Guarantee every skin joint has a unique name in the target convention
    mapped = {}
    used = set()
    for j in skel["joint_indices"]:
        canon = canonical_map.get(j, "aux_%d" % j)
        name = _format_name(canon, convention)
        if name in used:
            k = 1
            while "%s_%d" % (name, k) in used:
                k += 1
            name = "%s_%d" % (name, k)
        used.add(name)
        mapped[j] = name

    axis_labels = ("X", "Y", "Z")
    report = {
        "archetype": details["archetype"],
        "convention": convention,
        "joint_count": len(skel["joint_indices"]),
        "up_axis": axis_labels[up],
        "lateral_axis": axis_labels[lat],
        "forward_axis": axis_labels[fwd],
        "roots": [mapped[r] for r in skel["roots"]],
        "details": details,
        "mapping": [
            {
                "node_index": j,
                "old_name": skel["nodes"][j].get("name") or "",
                "canonical_name": canonical_map.get(j, ""),
                "new_name": mapped[j],
            }
            for j in skel["joint_indices"]
        ],
    }
    if exotic_subtype is not None:
        bad = [n for n in mapped.values() if n.startswith("pelvis_limb_")]
        if bad:
            raise SystemExit("ANDON: exotic subtype %r mapped pelvis_limb_* joints: %s" % (exotic_subtype, bad))
    return report, mapped


def apply_joint_names(gltf_obj, mapped):
    """Apply node index -> new name mapping onto a copy of gltf_obj JSON."""
    updated = json.loads(json.dumps(gltf_obj))
    nodes = updated.get("nodes", [])
    for idx, new_name in mapped.items():
        nodes[idx]["name"] = new_name
    return updated


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Classify and rename generic glTF 2.0 skeleton joints without altering BIN bytes."
    )
    ap.add_argument("--glb", required=True, help="Input rigged GLB file")
    ap.add_argument("--out", default=None, help="Output GLB file with renamed joint nodes")
    ap.add_argument("--convention", choices=CONVENTIONS, default="mixamo",
                    help="Target bone naming convention")
    ap.add_argument("--exotic-subtype", choices=EXOTIC_SUBTYPES, default=None,
                    help="Explicit exotic creature subtype classifier")
    ap.add_argument("--report", action="store_true", help="Print anatomy classification report")
    ap.add_argument("--json-out", default=None, help="Write JSON classification report to path")
    args = ap.parse_args(argv)

    gltf_obj, bin_bytes = read_glb_chunks(args.glb)
    report, mapped = classify_and_map(gltf_obj, convention=args.convention, exotic_subtype=args.exotic_subtype)

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=True)
            fh.write("\n")

    if args.report or not args.out:
        print("RIG ANATOMY: archetype=%s convention=%s joints=%d up=%s lat=%s fwd=%s"
              % (report["archetype"], report["convention"], report["joint_count"],
                 report["up_axis"], report["lateral_axis"], report["forward_axis"]))
        print("  roots: %s" % ", ".join(report["roots"]))
        for item in report["mapping"]:
            print("  [%2d] %-16s -> %s" % (item["node_index"], item["old_name"], item["new_name"]))

    if args.out:
        updated = apply_joint_names(gltf_obj, mapped)
        write_glb_chunks(args.out, updated, bin_bytes)
        print("WROTE %s (BIN bytes preserved: %d)"
              % (args.out, 0 if bin_bytes is None else len(bin_bytes)))


if __name__ == "__main__":
    main()
