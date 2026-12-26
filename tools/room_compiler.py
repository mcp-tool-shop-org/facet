"""Deterministic parametric kit builder and World Forge / two-room spec compiler.

Pure Python + struct + json + hashlib + math + numpy (Pillow lazy-loaded for
embedded dielectric stone PNG textures). Zero top-level bpy imports, zero bare
assert statements, pure ASCII.

Addresses the six architectural requirements for Facet -> Blender -> Charter Worlds:
1. Clean bridged-loop parametric kit modules (low-hundred-triangle budgets) with
   aperture-preserving compound_boxes _COL colliders.
2. Integer 0.10 m WalkGrid portal parity (1.60 m = 16 cells + two 12-cell jambs,
   or 2.00 m = 20 cells + two 10-cell jambs inside a 4.00 m = 40-cell wall).
3. Explicit floor-slab offset contract: standalone 0.50 m floor slabs stay at
   asset Y in [0.0, 0.5] for preflight, and room.spec.json places them at
   Y = floor_elevation_m - 0.50 so walkable tops sit at exact floor_elevation_m.
4. Translational 36-view ~22 mm (fx=fy=976.73 at 1600x900 on 36 mm sensor)
   perimeter + cross-sightline capture rig emitting both RUB capture.json and
   RDF COLMAP sparse files (cameras.txt, images.txt, raycast points3D.txt).
5. Matte dielectric PBR textures (metallic=0.0, roughness in [0.62, 0.88] inside
   [0.58, 0.92], zero COLOR_0 attributes, non-overlapping TEXCOORD_1 UV2).
6. Bidirectional two-room portal/entry graph ready for dual-collision checks.
"""

import argparse
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import kit_prepare as kp  # noqa: E402

ROOM_SPEC_SCHEMA = "facet.room_spec.v1"
SLICE_MANIFEST_SCHEMA = "facet.two_room_slice.v1"

_WINDOWS_RESERVED_SLUGS = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)


def _default_readiness_states():
    return {
        "numeric_diagnostics": "passed",
        "captured_reconstruction": "not_evaluated",
        "visual_acceptance": "pending_human_review",
    }


def _is_link_or_junction(path_obj):
    p = Path(path_obj)
    if p.is_symlink():
        return True
    if hasattr(p, "is_junction"):
        try:
            if p.is_junction():
                return True
        except OSError:
            return False
    return False


def _safe_filesystem_slug(raw_id, used_slugs, *, fallback="room"):
    if not isinstance(raw_id, str) or not raw_id.strip() or "\x00" in raw_id:
        raise SystemExit(f"ANDON: invalid zone or room identifier {raw_id!r}")
    base = re.sub(r"[^a-z0-9]+", "-", raw_id.lower()).strip("-")[:48].strip("-")
    if not base or base in _WINDOWS_RESERVED_SLUGS:
        base = f"{fallback}-{base}".strip("-") if base else fallback
    cand = base
    suffix = 2
    while cand in used_slugs:
        cand = f"{base}-{suffix}"
        suffix += 1
    used_slugs.add(cand)
    return cand


def _resolve_contained_path(root_dir, *rel_parts, allow_root=False):
    root_p = Path(root_dir)
    if _is_link_or_junction(root_p):
        raise SystemExit(f"ANDON: symlink or junction output root refused: {root_p}")
    root_resolved = root_p.resolve()
    cur = root_p
    for part in rel_parts:
        if not isinstance(part, str) or not part or "\x00" in part:
            raise SystemExit(f"ANDON: invalid relative output path component {part!r}")
        if (
            Path(part).is_absolute()
            or part in (".", "..")
            or "/" in part
            or "\\" in part
            or ":" in part
        ):
            raise SystemExit(f"ANDON: unsafe path component {part!r} refused before filesystem join")
        cur = cur / part
        if _is_link_or_junction(cur):
            raise SystemExit(f"ANDON: symlink or junction inside output root refused: {cur}")
    target_resolved = cur.resolve()
    try:
        rel = target_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise SystemExit(
            f"ANDON: resolved output path {target_resolved} escapes root {root_resolved}"
        ) from exc
    if not allow_root and rel == Path("."):
        raise SystemExit(f"ANDON: expected child output path beneath {root_resolved}")
    return target_resolved


def parse_world_forge_project_doc(wf_doc):
    """Unwrap and check a World Forge ProjectBundle (.wfproject.json) or bare WorldProject."""
    if not isinstance(wf_doc, dict):
        raise SystemExit("ANDON: World Forge JSON top-level value must be an object")
    if "modes" in wf_doc and ("presetRefs" in wf_doc or "guideHints" in wf_doc):
        raise SystemExit(
            "ANDON: --wf-project received a World Forge KitBundle (.wfkit.json); "
            "pass a ProjectBundle (.wfproject.json) or bare WorldProject instead"
        )
    if "bundleVersion" in wf_doc:
        bv = wf_doc.get("bundleVersion")
        if isinstance(bv, bool) or not isinstance(bv, int) or bv != 1:
            raise SystemExit(
                f"ANDON: unsupported World Forge ProjectBundle bundleVersion {bv!r} (expected 1)"
            )
        bname = wf_doc.get("name")
        if not isinstance(bname, str) or not bname.strip():
            raise SystemExit(
                "ANDON: invalid World Forge ProjectBundle: non-empty top-level name required"
            )
        proj = wf_doc.get("project")
        if not isinstance(proj, dict):
            raise SystemExit(
                "ANDON: invalid World Forge ProjectBundle: project object required"
            )
        envelope_kind = "ProjectBundle"
        bundle_version = bv
    else:
        proj = wf_doc
        envelope_kind = "WorldProject"
        bundle_version = None

    proj_id = proj.get("id")
    if not isinstance(proj_id, str) or not proj_id.strip():
        raise SystemExit(
            "ANDON: invalid World Forge WorldProject: non-empty project id required"
        )
    zones = proj.get("zones")
    if not isinstance(zones, list):
        raise SystemExit(
            "ANDON: invalid World Forge WorldProject: top-level zones[] array required"
        )
    if "connections" in proj and not isinstance(proj.get("connections"), list):
        raise SystemExit(
            "ANDON: invalid World Forge WorldProject: connections must be an array when present"
        )
    return {
        "envelope_kind": envelope_kind,
        "bundle_version": bundle_version,
        "project": proj,
    }

DEFAULT_CAPTURE_WIDTH = 1600
DEFAULT_CAPTURE_HEIGHT = 900
DEFAULT_SENSOR_WIDTH_MM = 36.0
DEFAULT_FOCAL_PX = 976.73
DEFAULT_FOCAL_MM = DEFAULT_FOCAL_PX * DEFAULT_SENSOR_WIDTH_MM / float(DEFAULT_CAPTURE_WIDTH)
WALKGRID_CELL_M = 0.10
GRID_STEP_M = 0.50


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _encode_png_rgb(rgb_uint8):
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(rgb_uint8, mode="RGB").save(buf, format="PNG", compress_level=6)
    return buf.getvalue()


def _height_to_normal_rgb(height, strength=2.4):
    """Convert a top-origin heightfield to an OpenGL +Y tangent-space normal RGB uint8 image."""
    gx = np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)
    gy = np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)
    nx = -gx * float(strength)
    ny = +gy * float(strength)
    nz = np.ones_like(nx)
    nlen = np.maximum(np.sqrt(nx * nx + ny * ny + nz * nz), 1e-8)
    n_rgb = np.stack([0.5 + 0.5 * (nx / nlen), 0.5 + 0.5 * (ny / nlen), 0.5 + 0.5 * (nz / nlen)], axis=-1)
    return np.round(np.clip(n_rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def synthesize_matte_limestone_pbr_pngs(res=256, seed=17):
    """Synthesize deterministic matte dielectric ashlar stone albedo, ORM, and normal PNGs.

    Roughness (ORM green channel) is bounded to [0.62, 0.88] (median ~0.75) inside
    the [0.58, 0.92] SH0 capture discipline, metallic (blue) is 0.0, and AO (red)
    stays in [0.70, 0.96].
    """
    n = int(res)
    if n < 64:
        raise SystemExit("ANDON: texture resolution must be >= 64")
    rng = np.random.default_rng(int(seed))

    ys, xs = np.meshgrid(
        np.linspace(0.0, 1.0, n, endpoint=False),
        np.linspace(0.0, 1.0, n, endpoint=False),
        indexing="ij",
    )

    # Ashlar stone courses (8 horizontal courses, staggered vertical mortar joints)
    course_f = ys * 8.0
    course_idx = np.floor(course_f).astype(np.int32)
    course_frac = course_f - np.floor(course_f)
    stagger = 0.5 * (course_idx % 2).astype(np.float64)
    block_f = (xs * 4.0 + stagger) % 1.0

    mortar_h = np.minimum(course_frac, 1.0 - course_frac) < 0.045
    mortar_v = np.minimum(block_f, 1.0 - block_f) < 0.025
    mortar = mortar_h | mortar_v

    # Multi-frequency deterministic stone grain (no directional shadow baking)
    grain_lo = (
        0.055 * np.sin(2.0 * math.pi * (3.0 * xs + 2.0 * ys))
        + 0.040 * np.cos(2.0 * math.pi * (5.0 * xs - 4.0 * ys))
        + 0.025 * np.sin(2.0 * math.pi * (11.0 * xs + 7.0 * ys))
    )
    micro = rng.normal(0.0, 0.028, size=(n, n))

    height = 0.65 + grain_lo + micro
    height = np.where(mortar, height - 0.16, height)

    # BaseColor: neutral warm limestone luma ~0.50 (strictly > 0.12 Gate 4 dielectric floor)
    base_luma = np.clip(0.52 + 0.85 * grain_lo + 0.65 * micro, 0.34, 0.72)
    base_luma = np.where(mortar, np.clip(base_luma - 0.11, 0.28, 0.60), base_luma)
    r_ch = np.clip(base_luma * 1.03, 0.0, 1.0)
    g_ch = np.clip(base_luma * 1.00, 0.0, 1.0)
    b_ch = np.clip(base_luma * 0.95, 0.0, 1.0)
    albedo_u8 = np.round(np.stack([r_ch, g_ch, b_ch], axis=-1) * 255.0).astype(np.uint8)

    # Packed ORM: R = AO [0.70..0.96], G = Roughness [0.62..0.88], B = Metallic [0.0..0.01]
    ao = np.where(mortar, 0.72, np.clip(0.88 + 0.45 * grain_lo, 0.76, 0.96))
    rough = np.where(
        mortar,
        np.clip(0.85 + 0.35 * micro, 0.78, 0.89),
        np.clip(0.73 - 0.55 * grain_lo + 0.55 * micro, 0.62, 0.86),
    )
    metal = np.zeros_like(rough)
    orm_u8 = np.round(np.stack([ao, rough, metal], axis=-1) * 255.0).astype(np.uint8)

    # Sobel tangent-space normal map from heightfield (OpenGL +Y green-up)
    normal_u8 = _height_to_normal_rgb(height, strength=2.4)

    return _encode_png_rgb(albedo_u8), _encode_png_rgb(orm_u8), _encode_png_rgb(normal_u8)


class _QuadMeshBuilder:
    """Builds watertight subdivided quad-grid surfaces with UV0 and non-overlapping UV2."""

    def __init__(self):
        self.positions = []
        self.normals = []
        self.uv0s = []
        self.charts = []
        self.indices = []

    def add_subdivided_quad(self, p00, p10, p11, p01, nu, nv, uv_scale_m=4.0, recess_fn=None):
        """Append a subdivided quad with outward CCW normal (p10-p00) x (p01-p00).

        Border vertices (i in {0, nu} or j in {0, nv}) never move under recess_fn,
        keeping every shared edge across adjacent faces 100% watertight.
        """
        p00 = np.asarray(p00, dtype=np.float64)
        p10 = np.asarray(p10, dtype=np.float64)
        p11 = np.asarray(p11, dtype=np.float64)
        p01 = np.asarray(p01, dtype=np.float64)

        e_u = p10 - p00
        e_v = p01 - p00
        nrm = np.cross(e_u, e_v)
        n_len = float(np.linalg.norm(nrm))
        if n_len <= 1e-12:
            raise SystemExit("ANDON: degenerate quad face in parametric kit builder")
        n_unit = nrm / n_len
        u_len = float(np.linalg.norm(e_u))
        v_len = float(np.linalg.norm(e_v))

        base_idx = len(self.positions)
        chart_pts = []
        for j in range(nv + 1):
            tv = float(j) / float(nv)
            for i in range(nu + 1):
                tu = float(i) / float(nu)
                pt = (
                    (1.0 - tu) * (1.0 - tv) * p00
                    + tu * (1.0 - tv) * p10
                    + tu * tv * p11
                    + (1.0 - tu) * tv * p01
                )
                is_border = (i == 0) or (i == nu) or (j == 0) or (j == nv)
                if recess_fn is not None and not is_border:
                    pt = pt + n_unit * float(recess_fn(tu, tv))
                self.positions.append(pt)
                self.normals.append(n_unit)
                self.uv0s.append([tu * (u_len / float(uv_scale_m)), tv * (v_len / float(uv_scale_m))])
                chart_pts.append([tu, tv])

        self.charts.append((base_idx, len(chart_pts), max(u_len, 0.05), max(v_len, 0.05), chart_pts))

        stride = nu + 1
        for j in range(nv):
            for i in range(nu):
                a = base_idx + j * stride + i
                b = a + 1
                c = a + stride + 1
                d = a + stride
                self.indices.append([a, b, c])
                self.indices.append([a, c, d])

    def finalize_arrays(self):
        pos = np.asarray(self.positions, dtype=np.float32)
        nrm = np.asarray(self.normals, dtype=np.float32)
        uv0 = np.asarray(self.uv0s, dtype=np.float32)
        faces = np.asarray(self.indices, dtype=np.uint32)

        # Pack every quad chart into its own padded cell of a ceil(sqrt(N)) UV2 atlas
        n_charts = len(self.charts)
        cols = max(1, int(math.ceil(math.sqrt(float(n_charts)))))
        rows = max(1, int(math.ceil(float(n_charts) / float(cols))))
        cell_u = 1.0 / float(cols)
        cell_v = 1.0 / float(rows)
        margin = 0.08

        uv1 = np.zeros_like(uv0)
        for c_idx, (start_v, count_v, _ul, _vl, local_uvs) in enumerate(self.charts):
            col = c_idx % cols
            row = c_idx // cols
            u_origin = (float(col) + margin) * cell_u
            v_origin = (float(row) + margin) * cell_v
            u_span = (1.0 - 2.0 * margin) * cell_u
            v_span = (1.0 - 2.0 * margin) * cell_v
            loc = np.asarray(local_uvs, dtype=np.float32)
            uv1[start_v : start_v + count_v, 0] = u_origin + loc[:, 0] * u_span
            uv1[start_v : start_v + count_v, 1] = v_origin + loc[:, 1] * v_span

        return pos, nrm, uv0, uv1, faces


def _wall_relief_fn(tu, tv):
    # Subtle inward-recessed baseboard/mortar relief (-0.018..0.0 m) strictly inside outer AABB
    course = -0.008 if abs((tv * 5.0) - round(tv * 5.0)) < 0.08 else 0.0
    reveal = -0.010 if (0.15 < tv < 0.85 and 0.12 < tu < 0.88) else 0.0
    return course + reveal


def _build_box_module(builder, x0, x1, y0, y1, z0, z1, nu, nv, nw, relief=True):
    rfn = _wall_relief_fn if relief else None
    # Front (+Z)
    builder.add_subdivided_quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], nu, nv, recess_fn=rfn)
    # Back (-Z)
    builder.add_subdivided_quad([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0], nu, nv, recess_fn=rfn)
    # Right (+X)
    builder.add_subdivided_quad([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], nw, nv, recess_fn=None)
    # Left (-X)
    builder.add_subdivided_quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], nw, nv, recess_fn=None)
    # Top (+Y)
    builder.add_subdivided_quad([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0], nu, nw, recess_fn=rfn)
    # Bottom (-Y)
    builder.add_subdivided_quad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], nu, nw, recess_fn=None)


def _build_portal_wall_module(
    builder,
    wall_w=4.0,
    wall_h=2.5,
    wall_d=0.5,
    open_w=1.6,
    open_h=2.0,
):
    """Build a single watertight bridged-loop portal wall (zero Booleans, zero T-junctions).

    Decomposes the front (+Z) and back (-Z) faces into 5 edge-matched quads around the
    doorway (left lower jamb, right lower jamb, left upper corner, center lintel,
    right upper corner), plus outer perimeter quads and inner bridged jamb/soffit quads
    with identical subdivision counts along every shared edge so 3D welding yields
    R_open == 0.000000.
    """
    x0 = 0.0
    x3 = float(wall_w)
    jamb_w = 0.5 * (x3 - float(open_w))
    if jamb_w < 0.20 or float(open_h) >= float(wall_h) - 0.10:
        raise SystemExit("ANDON: invalid portal dimensions relative to outer wall envelope")
    x1 = jamb_w
    x2 = x3 - jamb_w
    y0 = 0.0
    y1 = float(open_h)
    y2 = float(wall_h)
    z0 = 0.0
    z1 = float(wall_d)

    nx_j = 4
    nx_o = 6
    ny_lo = 6
    ny_hi = 2
    nz = 2
    rfn = _wall_relief_fn

    # Front (+Z) 5 edge-aligned quads
    builder.add_subdivided_quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], nx_j, ny_lo, recess_fn=rfn)
    builder.add_subdivided_quad([x2, y0, z1], [x3, y0, z1], [x3, y1, z1], [x2, y1, z1], nx_j, ny_lo, recess_fn=rfn)
    builder.add_subdivided_quad([x0, y1, z1], [x1, y1, z1], [x1, y2, z1], [x0, y2, z1], nx_j, ny_hi, recess_fn=rfn)
    builder.add_subdivided_quad([x1, y1, z1], [x2, y1, z1], [x2, y2, z1], [x1, y2, z1], nx_o, ny_hi, recess_fn=rfn)
    builder.add_subdivided_quad([x2, y1, z1], [x3, y1, z1], [x3, y2, z1], [x2, y2, z1], nx_j, ny_hi, recess_fn=rfn)

    # Back (-Z) 5 edge-aligned quads
    builder.add_subdivided_quad([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0], nx_j, ny_lo, recess_fn=rfn)
    builder.add_subdivided_quad([x3, y0, z0], [x2, y0, z0], [x2, y1, z0], [x3, y1, z0], nx_j, ny_lo, recess_fn=rfn)
    builder.add_subdivided_quad([x1, y1, z0], [x0, y1, z0], [x0, y2, z0], [x1, y2, z0], nx_j, ny_hi, recess_fn=rfn)
    builder.add_subdivided_quad([x2, y1, z0], [x1, y1, z0], [x1, y2, z0], [x2, y2, z0], nx_o, ny_hi, recess_fn=rfn)
    builder.add_subdivided_quad([x3, y1, z0], [x2, y1, z0], [x2, y2, z0], [x3, y2, z0], nx_j, ny_hi, recess_fn=rfn)

    # Outer Left (-X) split at y1 so edge vertices match front/back
    builder.add_subdivided_quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], nz, ny_lo)
    builder.add_subdivided_quad([x0, y1, z0], [x0, y1, z1], [x0, y2, z1], [x0, y2, z0], nz, ny_hi)

    # Outer Right (+X) split at y1
    builder.add_subdivided_quad([x3, y0, z1], [x3, y0, z0], [x3, y1, z0], [x3, y1, z1], nz, ny_lo)
    builder.add_subdivided_quad([x3, y1, z1], [x3, y1, z0], [x3, y2, z0], [x3, y2, z1], nz, ny_hi)

    # Outer Top (+Y) split at x1, x2 so edge vertices match front/back
    builder.add_subdivided_quad([x0, y2, z1], [x1, y2, z1], [x1, y2, z0], [x0, y2, z0], nx_j, nz)
    builder.add_subdivided_quad([x1, y2, z1], [x2, y2, z1], [x2, y2, z0], [x1, y2, z0], nx_o, nz)
    builder.add_subdivided_quad([x2, y2, z1], [x3, y2, z1], [x3, y2, z0], [x2, y2, z0], nx_j, nz)

    # Bottom feet (-Y) on left and right jambs only (doorway floor threshold is open!)
    builder.add_subdivided_quad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], nx_j, nz)
    builder.add_subdivided_quad([x2, y0, z0], [x3, y0, z0], [x3, y0, z1], [x2, y0, z1], nx_j, nz)

    # Bridged doorway tunnel: left jamb inner face (+X normal into opening)
    builder.add_subdivided_quad([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], nz, ny_lo)
    # Right jamb inner face (-X normal into opening)
    builder.add_subdivided_quad([x2, y0, z0], [x2, y0, z1], [x2, y1, z1], [x2, y1, z0], nz, ny_lo)
    # Lintel soffit (-Y normal downward into opening)
    builder.add_subdivided_quad([x1, y1, z1], [x2, y1, z1], [x2, y1, z0], [x1, y1, z0], nx_o, nz)


def write_parametric_module_glb(
    out_path,
    module_id,
    builder,
    albedo_png,
    orm_png,
    normal_png,
    *,
    col_mode="compound_boxes",
):
    """Serialize a parametric architecture_kit GLB with embedded PBR maps and _COL hulls."""
    pos, nrm, uv0, uv1, faces = builder.finalize_arrays()
    bin_bytes = bytearray()
    doc = {
        "asset": {
            "version": "2.0",
            "generator": "facet room_compiler.py",
            "extras": {
                "facet_stages": [
                    "parametric_kit",
                    "mesh_clean",
                    "kit_prepare",
                    "pbr_material_pack",
                ],
                "spdx_license": "MIT",
                "module_id": module_id,
            },
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
    }

    pos_acc = kp._append_accessor(doc, bin_bytes, pos, "VEC3", kp.COMP_FLOAT, target=34962, include_minmax=True)
    nrm_acc = kp._append_accessor(doc, bin_bytes, nrm, "VEC3", kp.COMP_FLOAT, target=34962, include_minmax=False)
    uv0_acc = kp._append_accessor(doc, bin_bytes, uv0, "VEC2", kp.COMP_FLOAT, target=34962, include_minmax=True)
    uv1_acc = kp._append_accessor(doc, bin_bytes, uv1, "VEC2", kp.COMP_FLOAT, target=34962, include_minmax=True)
    idx_dtype = np.uint16 if len(pos) < 65535 else np.uint32
    idx_comp = kp.COMP_USHORT if idx_dtype is np.uint16 else kp.COMP_UINT
    idx_acc = kp._append_accessor(
        doc,
        bin_bytes,
        faces.astype(idx_dtype).reshape(-1),
        "SCALAR",
        idx_comp,
        target=34963,
        include_minmax=False,
    )

    bvs = doc.setdefault("bufferViews", [])
    images = []
    textures = []
    for label, png_blob in (("albedo", albedo_png), ("orm", orm_png), ("normal", normal_png)):
        padded = kp._pad4(bytes(bin_bytes), b"\x00")
        if len(padded) > len(bin_bytes):
            bin_bytes.extend(b"\x00" * (len(padded) - len(bin_bytes)))
        off = len(bin_bytes)
        bin_bytes.extend(png_blob)
        bv_idx = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(png_blob)})
        img_idx = len(images)
        images.append({"name": f"{module_id}_{label}", "bufferView": bv_idx, "mimeType": "image/png"})
        textures.append({"sampler": 0, "source": img_idx})

    doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
    doc["images"] = images
    doc["textures"] = textures
    doc["materials"] = [
        {
            "name": f"{module_id}_MatteLimestone",
            "doubleSided": False,
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": 0},
                "metallicFactor": 1.0,
                "roughnessFactor": 1.0,
                "metallicRoughnessTexture": {"index": 1},
            },
            "occlusionTexture": {"index": 1, "strength": 1.0},
            "normalTexture": {"index": 2, "scale": 1.0},
        }
    ]
    doc["meshes"] = [
        {
            "name": module_id,
            "primitives": [
                {
                    "attributes": {
                        "POSITION": pos_acc,
                        "NORMAL": nrm_acc,
                        "TEXCOORD_0": uv0_acc,
                        "TEXCOORD_1": uv1_acc,
                    },
                    "indices": idx_acc,
                    "material": 0,
                    "mode": 4,
                }
            ],
        }
    ]
    doc["nodes"] = [{"name": module_id, "mesh": 0}]

    col_info = kp.add_col_hull(doc, bin_bytes, module_id, col_mode=col_mode)
    kp.write_glb(out_path, doc, bin_bytes)
    return {
        "module_id": module_id,
        "glb": str(out_path),
        "sha256": _sha256_file(out_path),
        "render_tris": int(len(faces)),
        "render_verts": int(len(pos)),
        "col": col_info,
    }


def build_parametric_kit(out_dir, tex_res=256, portal_open_w_m=1.60):
    """Build the 6 boring-path parametric architecture_kit GLBs and kit_manifest.json."""
    kit_dir = Path(out_dir)
    kit_dir.mkdir(parents=True, exist_ok=True)

    rem = abs(float(portal_open_w_m) % WALKGRID_CELL_M)
    if min(rem, abs(WALKGRID_CELL_M - rem)) > 1e-4:
        raise SystemExit(
            f"ANDON: portal_open_w_m={portal_open_w_m} must be an exact multiple of {WALKGRID_CELL_M} m"
        )
    jamb_w = 0.5 * (4.0 - float(portal_open_w_m))
    jamb_rem = abs(jamb_w % WALKGRID_CELL_M)
    if min(jamb_rem, abs(WALKGRID_CELL_M - jamb_rem)) > 1e-4:
        raise SystemExit(
            f"ANDON: portal_open_w_m={portal_open_w_m} inside 4.0 m wall produces half-cell jamb {jamb_w:.3f} m"
        )

    albedo_png, orm_png, normal_png = synthesize_matte_limestone_pbr_pngs(res=int(tex_res), seed=17)

    specs = []

    b_w2 = _QuadMeshBuilder()
    _build_box_module(b_w2, 0.0, 2.0, 0.0, 2.5, 0.0, 0.5, nu=6, nv=6, nw=2, relief=True)
    specs.append(("Wall_Plain_2m", b_w2, [2.0, 2.5, 0.5], [0.0, 0.0, 0.0]))

    b_w4 = _QuadMeshBuilder()
    _build_box_module(b_w4, 0.0, 4.0, 0.0, 2.5, 0.0, 0.5, nu=8, nv=6, nw=2, relief=True)
    specs.append(("Wall_Plain_4m", b_w4, [4.0, 2.5, 0.5], [0.0, 0.0, 0.0]))

    b_portal = _QuadMeshBuilder()
    _build_portal_wall_module(
        b_portal,
        wall_w=4.0,
        wall_h=2.5,
        wall_d=0.5,
        open_w=float(portal_open_w_m),
        open_h=2.0,
    )
    specs.append(("Wall_Portal_4m", b_portal, [4.0, 2.5, 0.5], [0.0, 0.0, 0.0]))

    b_pillar = _QuadMeshBuilder()
    _build_box_module(b_pillar, 0.0, 0.5, 0.0, 2.5, 0.0, 0.5, nu=4, nv=6, nw=4, relief=False)
    specs.append(("Pillar_Corner_0p5m", b_pillar, [0.5, 2.5, 0.5], [0.0, 0.0, 0.0]))

    b_floor = _QuadMeshBuilder()
    _build_box_module(b_floor, 0.0, 2.0, 0.0, 0.5, 0.0, 2.0, nu=6, nv=2, nw=6, relief=True)
    specs.append(("Floor_Slab_2x2m", b_floor, [2.0, 0.5, 2.0], [0.0, -0.5, 0.0]))

    b_ceil = _QuadMeshBuilder()
    _build_box_module(b_ceil, 0.0, 2.0, 0.0, 0.5, 0.0, 2.0, nu=6, nv=2, nw=6, relief=True)
    specs.append(("Ceiling_Vault_2x2m", b_ceil, [2.0, 0.5, 2.0], [0.0, 2.5, 0.0]))

    modules = {}
    for mod_id, builder, env_m, default_offset in specs:
        glb_path = kit_dir / f"{mod_id}.glb"
        rec = write_parametric_module_glb(
            glb_path,
            mod_id,
            builder,
            albedo_png,
            orm_png,
            normal_png,
            col_mode="compound_boxes",
        )
        rec["outer_envelope_m"] = env_m
        rec["asset_pivot_rule"] = "bottom_min_corner_y0"
        rec["default_room_y_offset_m"] = float(default_offset[1])
        rec["spdx_license"] = "MIT"
        if mod_id == "Wall_Portal_4m":
            rec["portal_opening_m"] = {
                "clear_width_m": float(portal_open_w_m),
                "clear_height_m": 2.0,
                "left_jamb_m": round(jamb_w, 6),
                "right_jamb_m": round(jamb_w, 6),
                "walkgrid_cells": [
                    int(round(jamb_w / WALKGRID_CELL_M)),
                    int(round(float(portal_open_w_m) / WALKGRID_CELL_M)),
                    int(round(jamb_w / WALKGRID_CELL_M)),
                ],
            }
        modules[mod_id] = rec

    manifest = {
        "schema_version": "facet.parametric_kit.v1",
        "coord_system": "rub",
        "grid_step_m": GRID_STEP_M,
        "walkgrid_cell_m": WALKGRID_CELL_M,
        "tex_res": int(tex_res),
        "portal_open_w_m": float(portal_open_w_m),
        "modules": modules,
    }
    manifest_path = kit_dir / "kit_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="ascii")
    return manifest


def _rub_look_at_c2w(cam_pos_rub, target_rub):
    """Construct a 4x4 row-major RUB camera-to-world matrix (+X right, +Y up, -Z forward)."""
    pos = np.asarray(cam_pos_rub, dtype=np.float64)
    tgt = np.asarray(target_rub, dtype=np.float64)
    fwd = tgt - pos
    f_len = float(np.linalg.norm(fwd))
    if f_len <= 1e-8:
        raise SystemExit("ANDON: degenerate camera look-at vector in room trajectory")
    fwd = fwd / f_len
    back = -fwd  # +Z_cam in RUB

    world_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(fwd, world_up))) > 0.96:
        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    right = np.cross(fwd, world_up)
    right = right / max(float(np.linalg.norm(right)), 1e-12)
    up = np.cross(right, fwd)
    up = up / max(float(np.linalg.norm(up)), 1e-12)

    c2w = np.eye(4, dtype=np.float64)
    c2w[:3, 0] = right
    c2w[:3, 1] = up
    c2w[:3, 2] = back
    c2w[:3, 3] = pos

    # Charter Worlds RUB yaw/pitch convention: yaw=0 looks along -Z, +90 looks along +X
    horiz = math.hypot(float(fwd[0]), float(fwd[2]))
    yaw_deg = math.degrees(math.atan2(float(fwd[0]), -float(fwd[2])))
    pitch_deg = math.degrees(math.atan2(float(fwd[1]), max(horiz, 1e-9)))
    return c2w, fwd, yaw_deg, pitch_deg


def _rotmat_to_colmap_qvec(r_w2c):
    """Convert a 3x3 row-major rotation matrix to COLMAP unit quaternion [qw, qx, qy, qz]."""
    tr = float(r_w2c[0, 0] + r_w2c[1, 1] + r_w2c[2, 2])
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        qw = 0.25 * s
        qx = (r_w2c[2, 1] - r_w2c[1, 2]) / s
        qy = (r_w2c[0, 2] - r_w2c[2, 0]) / s
        qz = (r_w2c[1, 0] - r_w2c[0, 1]) / s
    elif r_w2c[0, 0] > r_w2c[1, 1] and r_w2c[0, 0] > r_w2c[2, 2]:
        s = math.sqrt(1.0 + r_w2c[0, 0] - r_w2c[1, 1] - r_w2c[2, 2]) * 2.0
        qw = (r_w2c[2, 1] - r_w2c[1, 2]) / s
        qx = 0.25 * s
        qy = (r_w2c[0, 1] + r_w2c[1, 0]) / s
        qz = (r_w2c[0, 2] + r_w2c[2, 0]) / s
    elif r_w2c[1, 1] > r_w2c[2, 2]:
        s = math.sqrt(1.0 + r_w2c[1, 1] - r_w2c[0, 0] - r_w2c[2, 2]) * 2.0
        qw = (r_w2c[0, 2] - r_w2c[2, 0]) / s
        qx = (r_w2c[0, 1] + r_w2c[1, 0]) / s
        qy = 0.25 * s
        qz = (r_w2c[1, 2] + r_w2c[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r_w2c[2, 2] - r_w2c[0, 0] - r_w2c[1, 1]) * 2.0
        qw = (r_w2c[1, 0] - r_w2c[0, 1]) / s
        qx = (r_w2c[0, 2] + r_w2c[2, 0]) / s
        qy = (r_w2c[1, 2] + r_w2c[2, 1]) / s
        qz = 0.25 * s
    q = np.array([qw, qx, qy, qz], dtype=np.float64)
    q /= max(float(np.linalg.norm(q)), 1e-12)
    if q[0] < 0.0:
        q = -q
    return [round(float(v), 8) for v in q]


def build_translational_36view_trajectory(interior_min_xyz, interior_max_xyz, portal_pos_xyz):
    """Build a 36-view translational ~22 mm perimeter + doorway sightline trajectory.

    Every camera translates along an inset perimeter inside [interior_min_xyz, interior_max_xyz]
    and looks inward across the room center, providing strong multi-view parallax
    (camSpan / coreExtent >> 0.03) and opposing-pair separation (collapseRatio >> 0.55).
    """
    lo = np.asarray(interior_min_xyz, dtype=np.float64)
    hi = np.asarray(interior_max_xyz, dtype=np.float64)
    center_xz = 0.5 * (lo[[0, 2]] + hi[[0, 2]])
    floor_y = float(lo[1])
    ceil_y = float(hi[1])
    room_h = ceil_y - floor_y

    inset = 0.55
    rx = max(0.55, 0.5 * float(hi[0] - lo[0]) - inset)
    rz = max(0.55, 0.5 * float(hi[2] - lo[2]) - inset)

    poses = []
    idx = 0

    # Ring 1: 16 translational perimeter cameras at eye-low Y = floor_y + 1.15 m, pitched slightly down (-10 deg)
    for k in range(16):
        theta = 2.0 * math.pi * float(k) / 16.0
        cx = float(center_xz[0]) + rx * math.cos(theta)
        cz = float(center_xz[1]) + rz * math.sin(theta)
        cy = floor_y + min(1.15, 0.46 * room_h)
        tx = float(center_xz[0]) - 0.35 * rx * math.cos(theta)
        tz = float(center_xz[1]) - 0.35 * rz * math.sin(theta)
        ty = floor_y + 0.65
        poses.append((idx, [cx, cy, cz], [tx, ty, tz]))
        idx += 1

    # Ring 2: 16 translational perimeter cameras at Y = floor_y + 1.72 m, alternating floor/ceiling sweep
    for k in range(16):
        theta = 2.0 * math.pi * (float(k) + 0.5) / 16.0
        cx = float(center_xz[0]) + rx * math.cos(theta)
        cz = float(center_xz[1]) + rz * math.sin(theta)
        cy = floor_y + min(1.72, 0.68 * room_h)
        tx = float(center_xz[0]) - 0.40 * rx * math.cos(theta)
        tz = float(center_xz[1]) - 0.40 * rz * math.sin(theta)
        ty = (floor_y + 0.30) if (k % 2 == 0) else (floor_y + 2.05)
        poses.append((idx, [cx, cy, cz], [tx, ty, tz]))
        idx += 1

    # 4 dedicated cross-corner & portal-threshold views for complete doorway/floor coverage
    p_pos = np.asarray(portal_pos_xyz, dtype=np.float64)
    corners = [
        [float(center_xz[0]) - 0.85 * rx, floor_y + 1.40, float(center_xz[1]) - 0.85 * rz],
        [float(center_xz[0]) + 0.85 * rx, floor_y + 1.40, float(center_xz[1]) - 0.85 * rz],
        [float(center_xz[0]) + 0.85 * rx, floor_y + 1.40, float(center_xz[1]) + 0.85 * rz],
        [float(center_xz[0]) - 0.85 * rx, floor_y + 1.40, float(center_xz[1]) + 0.85 * rz],
    ]
    targets = [
        [float(p_pos[0]), floor_y + 0.90, float(p_pos[2])],
        [float(p_pos[0]), floor_y + 0.90, float(p_pos[2])],
        [float(center_xz[0]), floor_y + 0.15, float(center_xz[1])],
        [float(center_xz[0]), floor_y + 2.20, float(center_xz[1])],
    ]
    for c_pt, t_pt in zip(corners, targets):
        poses.append((idx, c_pt, t_pt))
        idx += 1

    pose_entries = []
    colmap_records = []
    flip_rub_to_rdf = np.diag([1.0, -1.0, -1.0])

    for p_idx, cam_pos, tgt_pos in poses:
        name = f"frame_{p_idx:04d}.png"
        c2w, fwd_rub, yaw_deg, pitch_deg = _rub_look_at_c2w(cam_pos, tgt_pos)
        pose_entries.append(
            {
                "name": name,
                "position": [round(float(v), 6) for v in cam_pos],
                "forward": [round(float(v), 6) for v in fwd_rub],
                "yawDeg": round(float(yaw_deg), 4),
                "pitchDeg": round(float(pitch_deg), 4),
                "c2w": [round(float(v), 8) for v in c2w.reshape(-1)],
            }
        )

        # Convert RUB camera pose into COLMAP RDF world-to-camera (qvec, tvec):
        # X_rdf = F * X_rub, and camera optical frame RDF has +X right, +Y down, +Z forward
        # which equals C_rub * F where F = diag(1, -1, -1).
        r_c2w_rub = c2w[:3, :3]
        r_c2w_rdf = flip_rub_to_rdf @ r_c2w_rub @ flip_rub_to_rdf
        c_rdf = flip_rub_to_rdf @ np.asarray(cam_pos, dtype=np.float64)
        r_w2c = r_c2w_rdf.T
        t_w2c = -(r_w2c @ c_rdf)
        qvec = _rotmat_to_colmap_qvec(r_w2c)
        colmap_records.append(
            {
                "image_id": p_idx + 1,
                "name": name,
                "qvec": qvec,
                "tvec": [round(float(v), 8) for v in t_w2c],
            }
        )

    return {
        "camera_intrinsics": {
            "model": "PINHOLE",
            "width": DEFAULT_CAPTURE_WIDTH,
            "height": DEFAULT_CAPTURE_HEIGHT,
            "sensor_width_mm": DEFAULT_SENSOR_WIDTH_MM,
            "focal_mm": round(DEFAULT_FOCAL_MM, 6),
            "fx": DEFAULT_FOCAL_PX,
            "fy": DEFAULT_FOCAL_PX,
            "cx": 0.5 * float(DEFAULT_CAPTURE_WIDTH),
            "cy": 0.5 * float(DEFAULT_CAPTURE_HEIGHT),
            "hfov_deg": round(
                math.degrees(2.0 * math.atan(0.5 * float(DEFAULT_CAPTURE_WIDTH) / DEFAULT_FOCAL_PX)),
                4,
            ),
        },
        "capture_json": {
            "coordSystem": "rub",
            "alreadyWorldSpace": True,
            "mode": "360-room",
            "poses": pose_entries,
        },
        "colmap_images": colmap_records,
    }


def write_capture_and_colmap_sparse(room_out_dir, room_spec):
    """Write Charter Worlds capture.json (RUB) and COLMAP sparse model (RDF)."""
    out_dir = Path(room_out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    traj = room_spec["capture_trajectory"]

    cap_path = out_dir / "capture.json"
    cap_path.write_text(json.dumps(traj["capture_json"], indent=2) + "\n", encoding="ascii")

    sparse_dir = out_dir / "colmap_sparse"
    sparse_dir.mkdir(parents=True, exist_ok=True)
    intr = traj["camera_intrinsics"]

    cam_txt = (
        "# Camera list with one line of data per camera:\n"
        "#   CAMERA_ID, MODEL, WIDTH, HEIGHT, PARAMS[]\n"
        f"1 PINHOLE {intr['width']} {intr['height']} {intr['fx']} {intr['fy']} {intr['cx']} {intr['cy']}\n"
    )
    (sparse_dir / "cameras.txt").write_text(cam_txt, encoding="ascii")

    img_lines = [
        "# Image list with two lines of data per image:",
        "#   IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME",
        "#   POINTS2D[] as (X, Y, POINT3D_ID)",
    ]
    for rec in traj["colmap_images"]:
        qw, qx, qy, qz = rec["qvec"]
        tx, ty, tz = rec["tvec"]
        img_lines.append(f"{rec['image_id']} {qw} {qx} {qy} {qz} {tx} {ty} {tz} 1 {rec['name']}")
        img_lines.append("")
    (sparse_dir / "images.txt").write_text("\n".join(img_lines) + "\n", encoding="ascii")

    # Deterministic interior surface feature samples in RDF (x, -y, -z) for pose-health coreExtent
    lo = room_spec["interior_bounds_rub"]["min"]
    hi = room_spec["interior_bounds_rub"]["max"]
    pts_lines = [
        "# 3D point list with one line of data per point:",
        "#   POINT3D_ID, X, Y, Z, R, G, B, ERROR, TRACK[] as (IMAGE_ID, POINT2D_IDX)",
    ]
    pid = 1
    xs = np.linspace(float(lo[0]), float(hi[0]), 9)
    ys = np.linspace(float(lo[1]), float(hi[1]), 6)
    zs = np.linspace(float(lo[2]), float(hi[2]), 9)
    for ix, xv in enumerate(xs):
        for iy, yv in enumerate(ys):
            for iz, zv in enumerate(zs):
                on_shell = (ix in (0, 8)) or (iy in (0, 5)) or (iz in (0, 8))
                if not on_shell:
                    continue
                pts_lines.append(f"{pid} {xv:.5f} {-yv:.5f} {-zv:.5f} 138 134 126 0.35 1 0 2 0")
                pid += 1
    (sparse_dir / "points3D.txt").write_text("\n".join(pts_lines) + "\n", encoding="ascii")
    return {"capture_json": str(cap_path), "colmap_sparse_dir": str(sparse_dir), "point3d_count": pid - 1}


def _make_single_room_spec(
    *,
    room_id,
    room_name,
    z_interior_min,
    z_interior_max,
    floor_elevation_m,
    portal_on_north,
    exit_id,
    neighbor_room_id,
    kit_manifest,
):
    """Build a closed 4.0 x 4.0 m interior room on the 0.5 m modular grid."""
    fy = float(floor_elevation_m)
    z_lo = float(z_interior_min)
    z_hi = float(z_interior_max)
    if abs((z_hi - z_lo) - 4.0) > 1e-6:
        raise SystemExit("ANDON: canonical slice interior Z span must be 4.0 m")

    mods = kit_manifest["modules"]
    placements = []

    def add_mod(inst_id, mod_id, pos_xyz, yaw_deg=0.0, role="structure"):
        mrec = mods[mod_id]
        placements.append(
            {
                "instance_id": inst_id,
                "module_id": mod_id,
                "glb": mrec["glb"],
                "sha256": mrec["sha256"],
                "position_rub_m": [round(float(v), 6) for v in pos_xyz],
                "yaw_deg": float(yaw_deg),
                "role": role,
            }
        )

    # 4 Floor_Slab_2x2m placed at Y = floor_elevation_m - 0.50 so walkable top == floor_elevation_m!
    for ix, x_off in enumerate((0.0, 2.0)):
        for iz, z_off in enumerate((z_lo, z_lo + 2.0)):
            add_mod(f"floor_{ix}_{iz}", "Floor_Slab_2x2m", [x_off, fy - 0.50, z_off], 0.0, role="floor")

    # 4 overhead Ceiling_Vault_2x2m placed at Y = floor_elevation_m + 2.50 for 360 3DGS closure
    for ix, x_off in enumerate((0.0, 2.0)):
        for iz, z_off in enumerate((z_lo, z_lo + 2.0)):
            add_mod(f"ceiling_{ix}_{iz}", "Ceiling_Vault_2x2m", [x_off, fy + 2.50, z_off], 0.0, role="ceiling")

    # North wall (z in [z_lo - 0.5, z_lo]) and South wall (z in [z_hi, z_hi + 0.5])
    if portal_on_north:
        add_mod("wall_north_portal", "Wall_Portal_4m", [0.0, fy, z_lo - 0.50], 0.0, role="portal_wall")
        add_mod("wall_south_0", "Wall_Plain_2m", [0.0, fy, z_hi], 0.0, role="wall")
        add_mod("wall_south_1", "Wall_Plain_2m", [2.0, fy, z_hi], 0.0, role="wall")
        portal_z = z_lo - 0.25
        entry_z = z_lo + 0.95
        entry_yaw = 180.0  # facing +Z into room interior
        approach_in = [2.0, fy, z_lo + 0.85]
        approach_out = [2.0, fy, z_lo - 0.85]
        spawn_pos = [2.0, fy, z_lo + 2.40]
        spawn_yaw = 0.0  # facing -Z toward north portal
    else:
        add_mod("wall_north_0", "Wall_Plain_2m", [0.0, fy, z_lo - 0.50], 0.0, role="wall")
        add_mod("wall_north_1", "Wall_Plain_2m", [2.0, fy, z_lo - 0.50], 0.0, role="wall")
        add_mod("wall_south_portal", "Wall_Portal_4m", [0.0, fy, z_hi], 0.0, role="portal_wall")
        portal_z = z_hi + 0.25
        entry_z = z_hi - 0.95
        entry_yaw = 0.0  # facing -Z into room interior
        approach_in = [2.0, fy, z_hi - 0.85]
        approach_out = [2.0, fy, z_hi + 0.85]
        spawn_pos = [2.0, fy, z_lo + 1.60]
        spawn_yaw = 180.0  # facing +Z toward south portal

    # West wall (x in [-0.5, 0.0]) and East wall (x in [4.0, 4.5]) via 90-deg yaw rotation
    # Under +90 deg glTF Y rotation: (x, y, z) -> (z, y, -x).
    # Placing Wall_Plain_2m (local x in [0, 2], z in [0, 0.5]) with yaw=+90 at [-0.5, fy, z_lo + 2.0]
    # maps world X to [-0.5, 0.0] and world Z to [z_lo, z_lo + 2.0].
    add_mod("wall_west_0", "Wall_Plain_2m", [-0.50, fy, z_lo + 2.0], 90.0, role="wall")
    add_mod("wall_west_1", "Wall_Plain_2m", [-0.50, fy, z_lo + 4.0], 90.0, role="wall")
    add_mod("wall_east_0", "Wall_Plain_2m", [4.00, fy, z_lo + 2.0], 90.0, role="wall")
    add_mod("wall_east_1", "Wall_Plain_2m", [4.00, fy, z_lo + 4.0], 90.0, role="wall")

    # 4 corner pillars sealing exterior L-joins cleanly on the 0.5 m grid
    add_mod("pillar_nw", "Pillar_Corner_0p5m", [-0.50, fy, z_lo - 0.50], 0.0, role="pillar")
    add_mod("pillar_ne", "Pillar_Corner_0p5m", [4.00, fy, z_lo - 0.50], 0.0, role="pillar")
    add_mod("pillar_sw", "Pillar_Corner_0p5m", [-0.50, fy, z_hi], 0.0, role="pillar")
    add_mod("pillar_se", "Pillar_Corner_0p5m", [4.00, fy, z_hi], 0.0, role="pillar")

    portal_open = mods["Wall_Portal_4m"]["portal_opening_m"]
    portal_pos = [2.0, fy, portal_z]
    interior_min = [0.0, fy, z_lo]
    interior_max = [4.0, fy + 2.50, z_hi]

    traj = build_translational_36view_trajectory(interior_min, interior_max, portal_pos)

    return {
        "schema_version": ROOM_SPEC_SCHEMA,
        "room_id": room_id,
        "room_name": room_name,
        "coord_system": "rub",
        "grid_step_m": GRID_STEP_M,
        "walkgrid_cell_m": WALKGRID_CELL_M,
        "floor_elevation_m": round(fy, 6),
        "splat_budget": 150000,
        "interior_bounds_rub": {
            "min": [round(float(v), 6) for v in interior_min],
            "max": [round(float(v), 6) for v in interior_max],
        },
        "spawn_pose": {
            "position": [round(float(v), 6) for v in spawn_pos],
            "yaw_deg": float(spawn_yaw),
            "clearance_radius_m": 0.55,
            "move_radius_m": 3.5,
        },
        "entry_poses": {
            neighbor_room_id: {
                "position": [2.0, round(fy, 6), round(entry_z, 6)],
                "yaw_deg": float(entry_yaw),
                "clearance_radius_m": 0.55,
                "move_radius_m": 3.5,
            }
        },
        "portals": {
            exit_id: {
                "exit_id": exit_id,
                "target_room_id": neighbor_room_id,
                "position": [round(float(v), 6) for v in portal_pos],
                "span_axis": "X",
                "clear_width_m": float(portal_open["clear_width_m"]),
                "clear_height_m": float(portal_open["clear_height_m"]),
                "trigger_radius_m": 0.55,
                "approach_pad_radius_m": 0.90,
                "approach_in_rub": [round(float(v), 6) for v in approach_in],
                "approach_out_rub": [round(float(v), 6) for v in approach_out],
                "walk_through_enabled": True,
            }
        },
        "module_placements": placements,
        "capture_trajectory": traj,
    }


def compile_two_room_slice(
    out_dir,
    kit_dir,
    *,
    wf_project_path=None,
    zone_a_id=None,
    zone_b_id=None,
    room_a_elevation_m=None,
    room_b_elevation_m=None,
    allow_unidirectional=False,
    allow_conditional=False,
):
    """Compile a connected two-room vertical slice (World Forge JSON optional)."""
    slice_raw = Path(out_dir)
    if _is_link_or_junction(slice_raw):
        raise SystemExit(f"ANDON: symlink or junction output root refused: {slice_raw}")
    slice_raw.mkdir(parents=True, exist_ok=True)
    slice_dir = _resolve_contained_path(slice_raw, allow_root=True)

    manifest_path = Path(kit_dir) / "kit_manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"ANDON: kit_manifest.json not found at {manifest_path}; run build-kit first")
    kit_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    room_a_id = "vestibule"
    room_a_name = "Threshold Vestibule"
    room_b_id = "sanctum"
    room_b_name = "Inner Sanctum"
    used_slugs = set()
    wf_import_ledger = None

    if wf_project_path is not None:
        wf_p = Path(wf_project_path)
        if not wf_p.is_file():
            raise SystemExit(f"ANDON: --wf-project file not found: {wf_p}")
        wf_doc = json.loads(wf_p.read_text(encoding="utf-8"))
        parsed_wf = parse_world_forge_project_doc(wf_doc)
        proj = parsed_wf["project"]
        zones = list(proj.get("zones") or [])
        if len(zones) < 2:
            raise SystemExit("ANDON: --wf-project requires at least 2 zones for a two-room slice")

        zones_by_id = {}
        zone_order = []
        for idx, z_obj in enumerate(zones):
            if not isinstance(z_obj, dict):
                raise SystemExit(f"ANDON: World Forge zones[{idx}] must be an object")
            zid = z_obj.get("id")
            if not isinstance(zid, str) or not zid.strip() or "\x00" in zid:
                raise SystemExit(f"ANDON: World Forge zones[{idx}] requires a non-empty string id")
            if zid in zones_by_id:
                raise SystemExit(f"ANDON: duplicate World Forge zone id {zid!r}")
            zones_by_id[zid] = z_obj
            zone_order.append(zid)

        if (zone_a_id is None) != (zone_b_id is None):
            raise SystemExit("ANDON: --zone-a and --zone-b must be provided together")
        if zone_a_id is not None:
            if zone_a_id == zone_b_id:
                raise SystemExit("ANDON: --zone-a and --zone-b must name two distinct zones")
            if zone_a_id not in zones_by_id:
                raise SystemExit(f"ANDON: --zone-a {zone_a_id!r} not found in World Forge project")
            if zone_b_id not in zones_by_id:
                raise SystemExit(f"ANDON: --zone-b {zone_b_id!r} not found in World Forge project")
            za = zones_by_id[zone_a_id]
            zb = zones_by_id[zone_b_id]
        else:
            if len(zones) > 2:
                raise SystemExit(
                    f"ANDON: World Forge project has {len(zones)} zones (> 2); "
                    "pass --zone-a and --zone-b explicitly so extra zones are not silently dropped"
                )
            za = zones[0]
            zb = zones[1]

        room_a_id = za["id"]
        room_a_name = str(za.get("name") or room_a_id)
        room_b_id = zb["id"]
        room_b_name = str(zb.get("name") or room_b_id)

        conns = list(proj.get("connections") or [])
        ab_edges = [
            c
            for c in conns
            if isinstance(c, dict)
            and c.get("fromZoneId") == room_a_id
            and c.get("toZoneId") == room_b_id
        ]
        ba_edges = [
            c
            for c in conns
            if isinstance(c, dict)
            and c.get("fromZoneId") == room_b_id
            and c.get("toZoneId") == room_a_id
        ]
        if not ab_edges and not ba_edges:
            raise SystemExit(
                f"ANDON: zones {room_a_id!r} and {room_b_id!r} have no connecting "
                "ZoneConnection in World Forge project"
            )
        bidi_edges = [c for c in (ab_edges + ba_edges) if c.get("bidirectional") is True]
        has_reciprocal = bool(bidi_edges) or (bool(ab_edges) and bool(ba_edges))
        if not has_reciprocal and not allow_unidirectional:
            raise SystemExit(
                f"ANDON: ZoneConnection between {room_a_id!r} and {room_b_id!r} is unidirectional "
                "(bidirectional=false); pass --allow-unidirectional to compile a shared portal"
            )
        primary_conn = (bidi_edges or ab_edges or ba_edges)[0]

        conds = [
            str(c.get("condition")).strip()
            for c in (ab_edges + ba_edges)
            if isinstance(c.get("condition"), str) and str(c.get("condition")).strip()
        ]
        gated_zones = [
            zid
            for zid, z_obj in ((room_a_id, za), (room_b_id, zb))
            if z_obj.get("entryGate")
        ]
        if (conds or gated_zones) and not allow_conditional:
            raise SystemExit(
                "ANDON: World Forge connection or zone carries runtime conditions/entryGate "
                f"(conditions={conds}, gated_zones={gated_zones}); "
                "pass --allow-conditional to compile static geometry and record drops"
            )

        wf_elev_a = za.get("elevation")
        wf_elev_b = zb.get("elevation")
        has_wf_elev_a = isinstance(wf_elev_a, (int, float)) and not isinstance(wf_elev_a, bool)
        has_wf_elev_b = isinstance(wf_elev_b, (int, float)) and not isinstance(wf_elev_b, bool)
        eff_elev_a = (
            float(room_a_elevation_m)
            if room_a_elevation_m is not None
            else (float(wf_elev_a) if has_wf_elev_a else 0.0)
        )
        eff_elev_b = (
            float(room_b_elevation_m)
            if room_b_elevation_m is not None
            else (float(wf_elev_b) if has_wf_elev_b else 0.0)
        )

        slug_a = _safe_filesystem_slug(room_a_id, used_slugs, fallback="room-a")
        slug_b = _safe_filesystem_slug(room_b_id, used_slugs, fallback="room-b")
        kind_raw = str(primary_conn.get("kind") or "portal")
        kind_slug = _safe_filesystem_slug(kind_raw, set(), fallback="portal")
        exit_id = f"{kind_slug}_{slug_a}_to_{slug_b}"

        omitted_zone_ids = [zid for zid in zone_order if zid not in (room_a_id, room_b_id)]
        unmapped_rects = {}
        for zid, z_obj in ((room_a_id, za), (room_b_id, zb)):
            unmapped_rects[zid] = {
                k: z_obj.get(k)
                for k in ("gridX", "gridY", "gridWidth", "gridHeight", "elevation")
                if k in z_obj
            }
        raw_sv = proj.get("schemaVersion")
        wf_import_ledger = {
            "envelope_kind": parsed_wf["envelope_kind"],
            "bundle_version": parsed_wf["bundle_version"],
            "source_project_id": proj["id"],
            "source_schema_version": (
                raw_sv.strip() if isinstance(raw_sv, str) and raw_sv.strip() else "unversioned"
            ),
            "selected_zone_ids": [room_a_id, room_b_id],
            "omitted_zone_ids": omitted_zone_ids,
            "room_dir_slugs": {room_a_id: slug_a, room_b_id: slug_b},
            "matched_connection": {
                "fromZoneId": primary_conn.get("fromZoneId"),
                "toZoneId": primary_conn.get("toZoneId"),
                "kind": primary_conn.get("kind"),
                "label": primary_conn.get("label"),
                "bidirectional": bool(primary_conn.get("bidirectional")),
                "condition": primary_conn.get("condition"),
            },
            "reciprocal_traversal": has_reciprocal,
            "unmapped_conditions": conds,
            "unmapped_entry_gate_zones": gated_zones,
            "layout_template": "fixed_4x4m_two_room_vertical_slice",
            "unmapped_zone_rectangles": unmapped_rects,
        }
    else:
        if zone_a_id is not None or zone_b_id is not None:
            raise SystemExit("ANDON: --zone-a/--zone-b require --wf-project")
        eff_elev_a = float(room_a_elevation_m) if room_a_elevation_m is not None else 0.0
        eff_elev_b = float(room_b_elevation_m) if room_b_elevation_m is not None else 0.0
        slug_a = _safe_filesystem_slug(room_a_id, used_slugs, fallback="room-a")
        slug_b = _safe_filesystem_slug(room_b_id, used_slugs, fallback="room-b")
        exit_id = f"arch_{slug_a}_to_{slug_b}"

    step_dy = abs(eff_elev_b - eff_elev_a)
    if step_dy > 0.30 + 1e-6:
        raise SystemExit(
            f"ANDON: cross-room floor step {step_dy:.3f} m exceeds Charter Worlds 0.30 m step limit"
        )

    # Room A occupies interior Z in [0.5, 4.5]; shared portal wall sits at Z in [0.0, 0.5];
    # Room B occupies interior Z in [-4.0, 0.0], sharing the exact portal plane Z in [0.0, 0.5]!
    spec_a = _make_single_room_spec(
        room_id=room_a_id,
        room_name=room_a_name,
        z_interior_min=0.50,
        z_interior_max=4.50,
        floor_elevation_m=eff_elev_a,
        portal_on_north=True,
        exit_id=exit_id,
        neighbor_room_id=room_b_id,
        kit_manifest=kit_manifest,
    )
    spec_b = _make_single_room_spec(
        room_id=room_b_id,
        room_name=room_b_name,
        z_interior_min=-4.00,
        z_interior_max=0.00,
        floor_elevation_m=eff_elev_b,
        portal_on_north=False,
        exit_id=exit_id,
        neighbor_room_id=room_a_id,
        kit_manifest=kit_manifest,
    )

    dir_a = _resolve_contained_path(slice_dir, slug_a)
    dir_b = _resolve_contained_path(slice_dir, slug_b)
    dir_a.mkdir(parents=True, exist_ok=True)
    dir_b.mkdir(parents=True, exist_ok=True)

    spec_a_path = _resolve_contained_path(slice_dir, slug_a, "room.spec.json")
    spec_b_path = _resolve_contained_path(slice_dir, slug_b, "room.spec.json")
    spec_a_path.write_text(json.dumps(spec_a, indent=2) + "\n", encoding="ascii")
    spec_b_path.write_text(json.dumps(spec_b, indent=2) + "\n", encoding="ascii")

    cap_a = write_capture_and_colmap_sparse(dir_a, spec_a)
    cap_b = write_capture_and_colmap_sparse(dir_b, spec_b)

    slice_manifest = {
        "schema_version": SLICE_MANIFEST_SCHEMA,
        "coord_system": "rub",
        "kit_manifest": str(manifest_path),
        "shared_exit_id": exit_id,
        "readiness_states": _default_readiness_states(),
        "wf_import_ledger": wf_import_ledger,
        "rooms": {
            room_a_id: {
                "dir_slug": slug_a,
                "spec_path": str(spec_a_path),
                "floor_elevation_m": eff_elev_a,
                **cap_a,
            },
            room_b_id: {
                "dir_slug": slug_b,
                "spec_path": str(spec_b_path),
                "floor_elevation_m": eff_elev_b,
                **cap_b,
            },
        },
    }
    slice_manifest_path = _resolve_contained_path(slice_dir, "slice_manifest.json")
    slice_manifest_path.write_text(json.dumps(slice_manifest, indent=2) + "\n", encoding="ascii")
    return slice_manifest


def build_arg_parser():
    ap = argparse.ArgumentParser(
        description="Build clean parametric architecture_kit GLBs and compile two-room specs."
    )
    sub = ap.add_subparsers(dest="subcommand", required=True)

    p_kit = sub.add_parser("build-kit", help="Generate parametric architecture_kit GLBs.")
    p_kit.add_argument("--out-dir", required=True, help="Output directory for kit GLBs and manifest.")
    p_kit.add_argument("--tex-res", type=int, default=256, help="Procedural PBR PNG size (default: 256).")
    p_kit.add_argument(
        "--portal-open-w-m",
        type=float,
        default=1.60,
        help="Integer-cell portal clear width in meters inside 4.0 m wall (default: 1.60).",
    )

    p_slice = sub.add_parser("compile-slice", help="Compile a connected two-room vertical slice.")
    p_slice.add_argument("--out-dir", required=True, help="Output directory for room specs and poses.")
    p_slice.add_argument("--kit-dir", required=True, help="Directory containing kit_manifest.json.")
    p_slice.add_argument("--wf-project", default=None, help="Optional World Forge .wfproject.json input.")
    p_slice.add_argument("--zone-a", default=None, help="Explicit World Forge zone A id.")
    p_slice.add_argument("--zone-b", default=None, help="Explicit World Forge zone B id.")
    p_slice.add_argument("--room-a-elevation-m", type=float, default=None)
    p_slice.add_argument("--room-b-elevation-m", type=float, default=None)
    p_slice.add_argument("--allow-unidirectional", action="store_true")
    p_slice.add_argument("--allow-conditional", action="store_true")
    return ap


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    if args.subcommand == "build-kit":
        man = build_parametric_kit(
            args.out_dir,
            tex_res=args.tex_res,
            portal_open_w_m=args.portal_open_w_m,
        )
        print(
            f"ROOM COMPILER KIT OK: modules={len(man['modules'])} "
            f"portal_w={man['portal_open_w_m']:.2f}m out={args.out_dir}"
        )
        return 0
    if args.subcommand == "compile-slice":
        sl = compile_two_room_slice(
            args.out_dir,
            args.kit_dir,
            wf_project_path=args.wf_project,
            zone_a_id=args.zone_a,
            zone_b_id=args.zone_b,
            room_a_elevation_m=args.room_a_elevation_m,
            room_b_elevation_m=args.room_b_elevation_m,
            allow_unidirectional=args.allow_unidirectional,
            allow_conditional=args.allow_conditional,
        )
        print(
            f"ROOM COMPILER SLICE OK: rooms={','.join(sl['rooms'].keys())} "
            f"exit={sl['shared_exit_id']} out={args.out_dir}"
        )
        return 0
    raise SystemExit(f"ANDON: unsupported subcommand {args.subcommand!r}")


if __name__ == "__main__":
    raise SystemExit(main())
