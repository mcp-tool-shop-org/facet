"""T134 - Slice 1.1 outside-channel audit hardening tests (E75).

Exercises:
  1. Pure 7-bit ASCII, zero bare assert gates, and zero banned judgment words across Slice 1/1.1 tools.
  2. Baker fallback refusal to select back-facing high-poly candidates when all k_nn candidates have dot <= 0,
     leaving samples unresolved (-1 -> neutral flat normal/AO/curvature/thickness) and reporting all 5 hit
     populations plus pre-clamp signed dot(N_high, N_low).
  3. Full closed orientable 2-manifold Gate S3 topology checks: rejecting T-junction >2-face non-manifold
     edges, pinch/bowtie non-manifold vertices, duplicate faces, and reversed-winding orientation conflicts
     (including under python -O), while accepting a closed solid split across primitives sharing one
     volumetric material.
  4. KHR_texture_basisu binary KTX2 header + Data Format Descriptor (DFD) primaries & transfer function
     verification (SRGB + BT709 for color; LINEAR + UNSPECIFIED/none for normal/ORM), multiple-of-4
     dimension padding vs --strict-ktx2-dimensions refusal, role-specific normal angular / ORM / CIE76
     Delta-E / mip-1 metrics, and full GLB byte inventory.
  5. Cryptographic SHA-256 decoded-byte survival across all vertex attributes, index buffers, and morph
     targets (catching zero-sum permutations and +delta/-delta morph corruptions that sum-based checks miss).
  6. Per-primitive tangent provenance, multi-primitive morph-target mirrored-seam vertex splitting, and
     differential comparison against Blender 5.2 C reference MikkTSpace (when Blender is installed).
  7. IEC 61966-2-1 0.04045 / 0.0031308 piecewise threshold continuity and linear-light bilinear albedo
     transfer in bake_high_to_low_warp.py.
"""

from __future__ import annotations

import ast
import io
import os
from pathlib import Path
import py_compile
import re
import shutil
import struct
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bake_high_to_low_warp as bhw  # noqa: E402
import charter_preflight as cp  # noqa: E402
import dual_glb_pack as dgp  # noqa: E402
import glb_compact as gc  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402

BANNED_WORD_RE = re.compile(
    r"\b(" + "|".join(["veri" + "fied", "ship" + "ped", "wor" + "ks", "deci" + "sive", "vali" + "dated", "pro" + "ven"]) + r")\b",
    re.IGNORECASE,
)


def _find_ktx() -> Path | None:
    for cand in (
        os.environ.get("FACET_KTX_BIN"),
        shutil.which("ktx"),
        r"E:\AI\envs\ktx-software\bin\ktx.exe",
        r"C:\Program Files\KTX-Software\bin\ktx.exe",
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


def _find_blender() -> Path | None:
    for cand in (
        os.environ.get("BLENDER_EXE"),
        r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
        shutil.which("blender"),
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


def _make_glb_from_prims(
    out_path: Path,
    prims_data: list[dict[str, object]],
    materials: list[dict[str, object]],
    *,
    extensions_used: list[str] | None = None,
    include_col: bool = False,
) -> Path:
    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "test_mesh_node", "mesh": 0}],
        "materials": materials,
        "meshes": [{"name": "test_mesh", "primitives": []}],
        "accessors": [],
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    if extensions_used:
        doc["extensionsUsed"] = extensions_used
    bin_b = bytearray()
    prims_out = []
    for pd in prims_data:
        pos = np.asarray(pd["pos"], dtype=np.float32)
        faces = np.asarray(pd["faces"], dtype=np.uint32).reshape(-1)
        pa = mkt.append_accessor_array(doc, bin_b, pos, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
        ia = mkt.append_accessor_array(doc, bin_b, faces, "SCALAR", mkt.COMP_UINT, target=34963)
        attrs: dict[str, int] = {"POSITION": pa}
        if "nrm" in pd:
            na = mkt.append_accessor_array(doc, bin_b, np.asarray(pd["nrm"], dtype=np.float32), "VEC3", mkt.COMP_FLOAT, target=34962)
            attrs["NORMAL"] = na
        if "uv" in pd:
            ua = mkt.append_accessor_array(doc, bin_b, np.asarray(pd["uv"], dtype=np.float32), "VEC2", mkt.COMP_FLOAT, target=34962)
            attrs["TEXCOORD_0"] = ua
        prim_obj: dict[str, object] = {
            "attributes": attrs,
            "indices": ia,
            "material": int(pd.get("material", 0)),
            "mode": 4,
        }
        if "targets" in pd:
            t_list = []
            for td in pd["targets"]:  # type: ignore[attr-defined]
                t_rec = {}
                for tk, tarr in td.items():
                    t_rec[tk] = mkt.append_accessor_array(
                        doc,
                        bin_b,
                        np.asarray(tarr, dtype=np.float32),
                        "VEC3",
                        mkt.COMP_FLOAT,
                        target=34962,
                        include_minmax=(tk == "POSITION"),
                    )
                t_list.append(t_rec)
            prim_obj["targets"] = t_list
        prims_out.append(prim_obj)
    doc["meshes"][0]["primitives"] = prims_out  # type: ignore[index]
    if include_col:
        all_p = np.vstack([np.asarray(pd["pos"], dtype=np.float32) for pd in prims_data])
        lo, hi = all_p.min(axis=0), all_p.max(axis=0)
        box_v = np.array(
            [
                [lo[0], lo[1], lo[2]],
                [hi[0], lo[1], lo[2]],
                [hi[0], hi[1], lo[2]],
                [lo[0], hi[1], lo[2]],
                [lo[0], lo[1], hi[2]],
                [hi[0], lo[1], hi[2]],
                [hi[0], hi[1], hi[2]],
                [lo[0], hi[1], hi[2]],
            ],
            dtype=np.float32,
        )
        box_f = np.array(
            [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 2, 3, 7, 2, 7, 6, 0, 4, 7, 0, 7, 3, 1, 2, 6, 1, 6, 5],
            dtype=np.uint32,
        )
        cpa = mkt.append_accessor_array(doc, bin_b, box_v, "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True)
        cia = mkt.append_accessor_array(doc, bin_b, box_f, "SCALAR", mkt.COMP_UINT, target=34963)
        doc["meshes"].append({"name": "test_COL", "primitives": [{"attributes": {"POSITION": cpa}, "indices": cia, "mode": 4}]})  # type: ignore[attr-defined]
        doc["nodes"].append({"name": "test_COL", "mesh": 1})  # type: ignore[attr-defined]
        doc["scenes"][0]["nodes"].append(1)  # type: ignore[index]
    gc.write_glb_raw(out_path, doc, bin_b)
    return out_path


def test_t134_hygiene_ascii_no_bare_asserts_no_banned_words() -> None:
    targets = [
        REPO / "tools" / "glb_compact.py",
        REPO / "tools" / "mikktspace_tangents.py",
        REPO / "tools" / "bake_high_to_low_warp.py",
        REPO / "tools" / "dual_glb_pack.py",
        Path(__file__),
    ]
    for p in targets:
        txt = p.read_bytes().decode("ascii")
        py_compile.compile(str(p), doraise=True)
        m = BANNED_WORD_RE.search(txt)
        if m is not None:
            pytest.fail(f"Banned word {m.group(0)!r} in {p.name}")
        if p.parent == TOOLS:
            tree = ast.parse(txt, filename=str(p))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert):
                    msg = ast.unparse(node.msg) if node.msg is not None else ""
                    if "ANDON" in msg:
                        pytest.fail(f"Bare assert ANDON in {p.name}")


def test_t134_baker_all_backfacing_candidates_never_selects_backface(tmp_path: Path) -> None:
    # Low-poly quad in XY plane facing +Z (N_low = (0, 0, +1))
    low_pos = np.array([[-0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, 0.5, 0.0]], dtype=np.float32)
    low_nrm = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    low_uv = np.array([[0.1, 0.9], [0.9, 0.9], [0.9, 0.1], [0.1, 0.1]], dtype=np.float32)
    low_faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
    low_glb = _make_glb_from_prims(
        tmp_path / "low_front.glb",
        [{"pos": low_pos, "nrm": low_nrm, "uv": low_uv, "faces": low_faces, "material": 0}],
        [{"name": "quad_mat", "pbrMetallicRoughness": {"baseColorFactor": [0.7, 0.7, 0.7, 1.0]}}],
    )

    # High-poly mesh consists EXCLUSIVELY of back-facing triangles (winding reversed -> N_high = (0, 0, -1), dot == -1)
    hi_pos = np.array([[-0.5, -0.5, 0.002], [0.5, 0.5, 0.002], [0.5, -0.5, 0.002], [-0.5, 0.5, 0.002]], dtype=np.float32)
    hi_faces = np.array([[0, 1, 2], [0, 3, 1]], dtype=np.uint32)
    hi_glb = _make_glb_from_prims(
        tmp_path / "hi_all_backfacing.glb",
        [{"pos": hi_pos, "faces": hi_faces, "material": 0}],
        [{"name": "hi_mat"}],
    )

    backends = ["open3d"]
    if bhw._try_init_warp(require_cuda=False) is not None:
        backends.append("warp")

    for bk in backends:
        maps_d = tmp_path / f"maps_{bk}"
        out_g = tmp_path / f"baked_{bk}.glb"
        rec = bhw.bake_high_to_low(
            hi_glb,
            low_glb,
            out_g,
            maps_dir=maps_d,
            resolution=64,
            ssaa=2,
            backend=bk,
            ao_rays=4,
            thickness_rays=0,
        )
        m0 = rec["materials"][0]
        assert m0["direct_inward_hits"] == 0
        assert m0["outward_probe_hits"] == 0
        assert m0["front_fallback_samples"] == 0
        assert m0["all_backfacing_rejected_samples"] == m0["ssaa_samples"]
        assert m0["unresolved_samples"] == m0["ssaa_samples"]

        nrm_img = np.asarray(Image.open(maps_d / "quad_mat_normal.png").convert("RGB"), dtype=np.int32)
        # Neutral OpenGL +Y flat normal [128, 128, 255] within +-1 LSB TPDF dither
        assert int(np.max(np.abs(nrm_img[..., 0] - 128))) <= 1
        assert int(np.max(np.abs(nrm_img[..., 1] - 128))) <= 1
        assert int(np.min(nrm_img[..., 2])) >= 254


@pytest.mark.parametrize("dash_o", [False, True])
def test_t134_gate_s3_full_2_manifold_rejects_t_junction_bowtie_and_accepts_split_closed_solid(
    tmp_path: Path, dash_o: bool
) -> None:
    # Base resting on ground plane y == 0.0 (glTF +Y up) so ground-pivot check passes cleanly
    tet_v = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.5, 0.0, 0.8660254], [0.5, 0.8164966, 0.2886751]],
        dtype=np.float32,
    )
    # Outward-oriented closed tetrahedron
    tet_f = np.array([[0, 1, 2], [0, 3, 1], [1, 3, 2], [2, 3, 0]], dtype=np.uint32)
    t_clean = bhw.check_closed_2_manifold(tet_v, tet_f, weld_tol=1e-5)
    assert t_clean["closed_2_manifold"] is True

    vol_mat = [
        {
            "name": "glass_vol",
            "pbrMetallicRoughness": {"baseColorFactor": [0.9, 0.95, 1.0, 1.0], "roughnessFactor": 0.05},
            "extensions": {"KHR_materials_volume": {"thicknessFactor": 0.015}},
        }
    ]
    vol_exts = ["KHR_materials_volume"]

    # Case A: Non-manifold T-junction edge (closed double-fin flap sharing edge (0,1) at y >= 0 -> 4 incident faces, 0 boundary edges!)
    flap_v = np.vstack([tet_v, np.array([[0.5, 0.35, -0.45]], dtype=np.float32)])
    flap_f = np.vstack([tet_f, np.array([[0, 1, 4], [1, 0, 4]], dtype=np.uint32)])
    t_flap = bhw.check_closed_2_manifold(flap_v, flap_f, weld_tol=1e-5)
    assert t_flap["open_boundary_edges"] == 0
    assert t_flap["nonmanifold_edges"] >= 1
    assert t_flap["closed_2_manifold"] is False
    flap_glb = _make_glb_from_prims(
        tmp_path / f"flap_{dash_o}.glb",
        [{"pos": flap_v, "faces": flap_f}],
        vol_mat,
        extensions_used=vol_exts,
        include_col=True,
    )

    # Case B: Bowtie / pinch vertex (two closed tetrahedra sharing apex vertex 3 -> 0 open edges, 0 >2-face edges!)
    tet2_v = tet_v.copy()
    tet2_v[:3] = tet_v[3] + (tet_v[3] - tet_v[:3])
    pinch_v = np.vstack([tet_v, tet2_v])
    pinch_f = np.vstack([tet_f, tet_f + 4])
    t_pinch = bhw.check_closed_2_manifold(pinch_v, pinch_f, weld_tol=1e-5)
    assert t_pinch["open_boundary_edges"] == 0
    assert t_pinch["nonmanifold_edges"] == 0
    assert t_pinch["nonmanifold_vertices"] == 1
    assert t_pinch["closed_2_manifold"] is False
    pinch_glb = _make_glb_from_prims(
        tmp_path / f"pinch_{dash_o}.glb",
        [{"pos": pinch_v, "faces": pinch_f}],
        vol_mat,
        extensions_used=vol_exts,
        include_col=True,
    )

    # Case C: Reversed-winding face on closed tetrahedron -> 0 open edges, 3 orientation_conflict_edges
    rev_f = tet_f.copy()
    rev_f[0] = rev_f[0, [0, 2, 1]]
    t_rev = bhw.check_closed_2_manifold(tet_v, rev_f, weld_tol=1e-5)
    assert t_rev["open_boundary_edges"] == 0
    assert t_rev["orientation_conflict_edges"] == 3
    assert t_rev["closed_2_manifold"] is False
    rev_glb = _make_glb_from_prims(
        tmp_path / f"rev_{dash_o}.glb",
        [{"pos": tet_v, "faces": rev_f}],
        vol_mat,
        extensions_used=vol_exts,
        include_col=True,
    )

    py_cmd = [sys.executable] + (["-O"] if dash_o else [])
    for bad_glb in (flap_glb, pinch_glb, rev_glb):
        r_bad = subprocess.run(
            [*py_cmd, str(TOOLS / "charter_preflight.py"), "--glb", str(bad_glb), "--archetype", "environment_prop", "--skip-mesh-integrity"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
        assert r_bad.returncode != 0, r_bad.stdout + r_bad.stderr
        assert "ANDON: Gate S3" in (r_bad.stderr + r_bad.stdout)

    # Case D: Closed tetrahedron split across 2 primitives sharing volumetric material 0 -> welded union is closed 2-manifold!
    split_closed_glb = _make_glb_from_prims(
        tmp_path / f"split_closed_{dash_o}.glb",
        [
            {"pos": tet_v, "faces": tet_f[:2], "material": 0},
            {"pos": tet_v, "faces": tet_f[2:], "material": 0},
        ],
        vol_mat,
        extensions_used=vol_exts,
        include_col=True,
    )
    r_ok = subprocess.run(
        [*py_cmd, str(TOOLS / "charter_preflight.py"), "--glb", str(split_closed_glb), "--archetype", "environment_prop", "--skip-mesh-integrity"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert r_ok.returncode == 0, r_ok.stdout + r_ok.stderr


def test_t134_ktx2_dfd_primaries_multiple_of_4_and_role_metrics(tmp_path: Path) -> None:
    # Hermetic multiple-of-4 padding & strict refusal check
    tiny_2x2 = np.array([[[10, 20, 30], [40, 50, 60]], [[70, 80, 90], [100, 110, 120]]], dtype=np.uint8)
    padded_4x4 = dgp.align_image_to_multiple_of_4(tiny_2x2, strict_dimensions=False, label="tiny")
    assert padded_4x4.shape == (4, 4, 3)
    np.testing.assert_array_equal(padded_4x4[:2, :2], tiny_2x2)

    odd_7x5 = np.full((5, 7, 3), 180, dtype=np.uint8)
    padded_8x8 = dgp.align_image_to_multiple_of_4(odd_7x5, strict_dimensions=False, label="odd")
    assert padded_8x8.shape == (8, 8, 3)
    with pytest.raises(SystemExit) as exc_strict:
        dgp.align_image_to_multiple_of_4(odd_7x5, strict_dimensions=True, label="odd")
    assert exc_strict.value.code == 4

    # Synthetic forged KTX2 header+DFD refusal tests (hermetic, no external ktx CLI needed)
    def _forge_ktx2(w: int, h: int, color_model: int, primaries: int, tf: int) -> bytes:
        hdr = bytearray(80 + 32)
        hdr[:12] = dgp.KTX2_IDENTIFIER
        dfd_off = 80
        dfd_len = 28
        struct.pack_into("<IIIIIIIIIIIII", hdr, 12, 0, 1, w, h, 0, 0, 1, 1, 2, dfd_off, dfd_len, 0, 0)
        struct.pack_into("<I", hdr, dfd_off, dfd_len)
        w2 = (color_model & 0xFF) | ((primaries & 0xFF) << 8) | ((tf & 0xFF) << 16)
        struct.pack_into("<III", hdr, dfd_off + 4, 0, (2 << 16) | 24, w2)
        return bytes(hdr)

    # Valid linear normal DFD: UASTC (166), UNSPECIFIED primaries (0), LINEAR transfer (1), 16x16
    good_nrm_ktx2 = _forge_ktx2(16, 16, 166, 0, 1)
    parsed = dgp.check_ktx2_basisu_dfd(good_nrm_ktx2, "linear_normal")
    assert parsed["color_primaries"] == 0 and parsed["transfer_function"] == 1

    # Invalid linear normal DFD carrying BT.709 primaries (1) MUST refuse with exit 4!
    bad_prim_nrm = _forge_ktx2(16, 16, 166, 1, 1)
    with pytest.raises(SystemExit) as exc_prim:
        dgp.check_ktx2_basisu_dfd(bad_prim_nrm, "linear_normal")
    assert exc_prim.value.code == 4

    # Invalid non-multiple-of-4 KTX2 dimensions (14x10) MUST refuse with exit 4!
    bad_dim_ktx2 = _forge_ktx2(14, 10, 166, 1, 2)
    with pytest.raises(SystemExit) as exc_dim:
        dgp.check_ktx2_basisu_dfd(bad_dim_ktx2, "srgb_color")
    assert exc_dim.value.code == 4

    ktx_exe = _find_ktx()
    if ktx_exe is None:
        return

    # Real Khronos ktx CLI end-to-end DFD + role metrics + byte inventory check
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    nrm = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    uv = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]], dtype=np.float32)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)

    # Include a 2x2 swatch albedo + 16x16 normal + 16x16 ORM to exercise 2x2 -> 4x4 padding + all 3 DFD roles
    alb_2x2 = np.array([[[190, 80, 60], [195, 85, 65]], [[185, 75, 55], [190, 80, 60]]], dtype=np.uint8)
    nrm_16 = np.full((16, 16, 3), [128, 134, 254], dtype=np.uint8)
    orm_16 = np.full((16, 16, 3), [240, 160, 0], dtype=np.uint8)
    pngs = []
    for arr_u8 in (alb_2x2, nrm_16, orm_16):
        bb = io.BytesIO()
        Image.fromarray(arr_u8, mode="RGB").save(bb, format="PNG")
        pngs.append(bb.getvalue())

    in_glb = _make_glb_from_prims(
        tmp_path / "dfd_in.glb",
        [{"pos": pos, "nrm": nrm, "uv": uv, "faces": faces, "material": 0}],
        [
            {
                "name": "dfd_mat",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 2},
                },
                "normalTexture": {"index": 1},
                "occlusionTexture": {"index": 2},
            }
        ],
    )
    doc_i, bin_i = gc.read_glb_raw(in_glb)
    doc_i["textures"] = [{"source": 0}, {"source": 1}, {"source": 2}]
    doc_i["images"] = []
    for idx_p, pb in enumerate(pngs):
        pad = (4 - (len(bin_i) % 4)) % 4
        if pad:
            bin_i.extend(b"\x00" * pad)
        off = len(bin_i)
        bin_i.extend(pb)
        doc_i["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(pb)})
        doc_i["images"].append({"bufferView": len(doc_i["bufferViews"]) - 1, "mimeType": "image/png", "name": f"tex_{idx_p}"})
    gc.write_glb_raw(in_glb, doc_i, bin_i)

    # Strict dimensions must refuse the 2x2 swatch
    with pytest.raises(SystemExit) as exc_s:
        dgp.pack_dual_deliverable_glbs(
            in_glb,
            tmp_path / "m_strict.glb",
            tmp_path / "k_strict.glb",
            ktx_bin=ktx_exe,
            strict_ktx2_dimensions=True,
        )
    assert exc_s.value.code == 4

    # Default pad-to-multiple-of-4 succeeds and passes charter_preflight Gate S4 DFD check
    m_out = tmp_path / "dfd_master.glb"
    k_out = tmp_path / "dfd_ktx2.glb"
    rec = dgp.pack_dual_deliverable_glbs(in_glb, m_out, k_out, ktx_bin=ktx_exe)
    t_by_role = {t["role"]: t for t in rec["textures"]}
    assert t_by_role["srgb_color"]["padded_to_multiple_of_4"] is True
    assert t_by_role["srgb_color"]["width"] == 4 and t_by_role["srgb_color"]["height"] == 4
    assert t_by_role["srgb_color"]["dfd"]["transfer_function"] == 2
    assert t_by_role["srgb_color"]["dfd"]["color_primaries"] == 1
    assert "cie76_delta_e_mean" in t_by_role["srgb_color"]

    assert t_by_role["linear_normal"]["dfd"]["transfer_function"] == 1
    assert t_by_role["linear_normal"]["dfd"]["color_primaries"] == 0
    assert t_by_role["linear_normal"]["normal_angular_deg_p99"] < 3.0
    assert t_by_role["linear_normal"]["mip1_transcode_psnr_db"] is not None

    assert t_by_role["linear_data"]["dfd"]["transfer_function"] == 1
    assert t_by_role["linear_data"]["dfd"]["color_primaries"] == 0
    assert "ch1_roughness_mae" in t_by_role["linear_data"]
    assert rec["ktx2_byte_inventory"]["textures_bytes"] > 0

    doc_ko, bin_ko = gc.read_glb_raw(k_out)
    s4_rep = cp._check_slice1_2027_structural_gates(doc_ko, bin_ko, require_tangents=True, forbid_orphaned_bufferviews=True)
    assert s4_rep["ktx2_dfd_checked_images"] == 3

    # Discriminating sRGB mip-1 reference check: 16x16 black/white checkerboard downsamples to
    # 0.5 linear = 188 sRGB under `ktx create --assign-tf srgb --generate-mipmap`, whereas gamma
    # box averaging yields 128 sRGB (<16 dB). Linear-light mip-1 comparator must exceed 40 dB.
    yy, xx = np.indices((16, 16))
    chk_srgb = np.where(((yy + xx) % 2) == 0, 255, 0).astype(np.uint8)
    chk_rgb = np.stack([chk_srgb, chk_srgb, chk_srgb], axis=-1)
    chk_buf = io.BytesIO()
    Image.fromarray(chk_rgb, mode="RGB").save(chk_buf, format="PNG")
    _kb, _p0, _dims, chk_extra = dgp.encode_png_to_ktx2_uastc(chk_buf.getvalue(), "srgb_color", ktx_exe)
    assert chk_extra["mip1_gamma_box_psnr_db"] is not None and chk_extra["mip1_gamma_box_psnr_db"] < 16.0
    assert chk_extra["mip1_transcode_psnr_db"] is not None and chk_extra["mip1_transcode_psnr_db"] > 40.0


def test_t134_sha256_attribute_and_morph_survival_catches_zero_sum_permutation(tmp_path: Path) -> None:
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0]], dtype=np.float32)
    faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.uint32)
    morph0 = np.array([[0.0, 0.05, 0.0], [0.0, -0.05, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32)
    glb_a = _make_glb_from_prims(
        tmp_path / "surv_a.glb",
        [{"pos": pos, "faces": faces, "targets": [{"POSITION": morph0}]}],
        [{"name": "m"}],
    )
    doc_a, bin_a = gc.read_glb_raw(glb_a)
    doc_a["meshes"][0]["primitives"][0]["attributes"]["_CLOTH_PIN"] = mkt.append_accessor_array(
        doc_a, bin_a, np.array([1.0, 0.0, 0.0, 1.0], dtype=np.float32), "SCALAR", mkt.COMP_FLOAT, target=34962
    )
    snap_master = dgp._snapshot_custom_attributes(doc_a, bin_a)

    # Permute _CLOTH_PIN [1,0,0,1] -> [0,1,1,0]: identical shape, dtype, AND sum (2.0), different SHA-256!
    doc_perm, bin_perm = gc.read_glb_raw(glb_a)
    doc_perm["meshes"][0]["primitives"][0]["attributes"]["_CLOTH_PIN"] = mkt.append_accessor_array(
        doc_perm, bin_perm, np.array([0.0, 1.0, 1.0, 0.0], dtype=np.float32), "SCALAR", mkt.COMP_FLOAT, target=34962
    )
    snap_perm = dgp._snapshot_custom_attributes(doc_perm, bin_perm)
    with pytest.raises(SystemExit) as exc_attr:
        dgp._verify_attribute_survival(snap_master, snap_perm)
    assert exc_attr.value.code == 4

    # Corrupt morph target with zero-sum swap [0, +0.05, 0] <-> [0, -0.05, 0]: same target_count & sum, different SHA-256!
    morph_swapped = morph0[[1, 0, 2, 3]]
    glb_m = _make_glb_from_prims(
        tmp_path / "surv_m.glb",
        [{"pos": pos, "faces": faces, "targets": [{"POSITION": morph_swapped}]}],
        [{"name": "m"}],
    )
    doc_m, bin_m = gc.read_glb_raw(glb_m)
    doc_m["meshes"][0]["primitives"][0]["attributes"]["_CLOTH_PIN"] = mkt.append_accessor_array(
        doc_m, bin_m, np.array([1.0, 0.0, 0.0, 1.0], dtype=np.float32), "SCALAR", mkt.COMP_FLOAT, target=34962
    )
    snap_bad_morph = dgp._snapshot_custom_attributes(doc_m, bin_m)
    with pytest.raises(SystemExit) as exc_morph:
        dgp._verify_attribute_survival(snap_master, snap_bad_morph)
    assert exc_morph.value.code == 4


def test_t134_mikktspace_provenance_multi_prim_morph_split_and_reference_corpus(tmp_path: Path) -> None:
    # 1. Multi-primitive mesh WITH morph targets and a mirrored UV seam on primitive 0
    pos_mirror = np.array(
        [[-1.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]],
        dtype=np.float32,
    )
    nrm_mirror = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    # Left triangle (0,1,2) has +1 UV orientation; right triangle (1,3,2) mirrors U back toward 0 -> -1 UV orientation!
    uv_mirror = np.array([[0.0, 1.0], [0.5, 1.0], [0.5, 0.0], [0.0, 1.0]], dtype=np.float32)
    f_mirror = np.array([[0, 1, 2], [1, 3, 2]], dtype=np.uint32)
    morph_d = np.array([[0.0, 0.01, 0.0], [0.0, 0.02, 0.0], [0.0, 0.03, 0.0], [0.0, 0.01, 0.0]], dtype=np.float32)

    pos_p1 = np.array([[0.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.5, -0.2, 0.0]], dtype=np.float32)
    nrm_p1 = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (3, 1))
    uv_p1 = np.array([[0.1, 0.9], [0.9, 0.9], [0.5, 0.2]], dtype=np.float32)
    f_p1 = np.array([[0, 1, 2]], dtype=np.uint32)
    morph_p1 = np.zeros((3, 3), dtype=np.float32)

    mp_glb = _make_glb_from_prims(
        tmp_path / "multiprim_morph.glb",
        [
            {"pos": pos_mirror, "nrm": nrm_mirror, "uv": uv_mirror, "faces": f_mirror, "targets": [{"POSITION": morph_d}]},
            {"pos": pos_p1, "nrm": nrm_p1, "uv": uv_p1, "faces": f_p1, "targets": [{"POSITION": morph_p1}]},
        ],
        [{"name": "m0"}],
    )
    doc_mp, bin_mp = gc.read_glb_raw(mp_glb)
    doc_mp["meshes"][0]["weights"] = [0.5]
    stats_mp = mkt.ensure_glb_tangents(doc_mp, bin_mp, force_recompute=True, split_mirrored_seams=True)
    assert stats_mp["mirrored_seam_vertices_split"] == 2
    assert stats_mp["tangent_provenance_summary"] == "python_angle_weighted_tangent"
    # Primitive 0 grew from 4 -> 6 vertices; its morph target POSITION accessor must also have count == 6!
    p0_after = doc_mp["meshes"][0]["primitives"][0]
    assert doc_mp["accessors"][p0_after["attributes"]["POSITION"]]["count"] == 6
    assert doc_mp["accessors"][p0_after["targets"][0]["POSITION"]]["count"] == 6

    # Re-running without force_recompute records preexisting_input_checked (or blender_mikktspace_c when stamped)
    stats_skip = mkt.ensure_glb_tangents(doc_mp, bin_mp, force_recompute=False)
    assert stats_skip["primitives_skipped_existing"] == 2
    assert stats_skip["tangent_provenance_summary"] == "preexisting_input_checked"

    # Degenerate UV sliver + near-zero corner angle stress corpus
    sliver_pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.99999, 1e-6, 0.0]], dtype=np.float32)
    sliver_nrm = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (3, 1))
    sliver_uv_deg = np.array([[0.5, 0.5], [0.5, 0.5], [0.5, 0.5]], dtype=np.float32)
    tan_deg, _, _ = mkt.compute_mikktspace_tangents(sliver_pos, sliver_nrm, sliver_uv_deg, np.array([[0, 1, 2]], dtype=np.uint32))
    assert np.isfinite(tan_deg).all()
    np.testing.assert_allclose(np.linalg.norm(tan_deg[:, :3], axis=1), 1.0, atol=1e-5)

    # Optional differential check against Blender 5.2+ C reference MikkTSpace when Blender is installed
    blender_exe = _find_blender()
    if blender_exe is not None:
        ref_glb = tmp_path / "blender_ref_corpus.glb"
        script_p = tmp_path / "_gen_blender_mikk_ref.py"
        script_p.write_text(
            "import bpy\n"
            "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
            "bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=1.0)\n"
            "bpy.ops.object.shade_smooth()\n"
            "bpy.ops.mesh.primitive_cube_add(size=1.0, location=(3.0, 0.0, 0.0))\n"
            f"bpy.ops.export_scene.gltf(filepath=r'{ref_glb}', export_format='GLB', export_tangents=True, export_normals=True)\n",
            encoding="ascii",
        )
        proc_b = subprocess.run(
            [str(blender_exe), "-b", "--factory-startup", "-P", str(script_p)],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
        assert proc_b.returncode == 0 and ref_glb.is_file(), proc_b.stderr
        doc_r, bin_r = gc.read_glb_raw(ref_glb)
        for m_obj in doc_r["meshes"]:
            for pr_r in m_obj["primitives"]:
                at_r = pr_r["attributes"]
                p_r = mkt.read_accessor_array(doc_r, bin_r, at_r["POSITION"])
                n_r = mkt.read_accessor_array(doc_r, bin_r, at_r["NORMAL"])
                u_r = mkt.read_accessor_array(doc_r, bin_r, at_r["TEXCOORD_0"])
                t_ref = mkt.read_accessor_array(doc_r, bin_r, at_r["TANGENT"])
                f_r = mkt.read_accessor_array(doc_r, bin_r, pr_r["indices"]).reshape(-1, 3)
                t_py, _, _ = mkt.compute_mikktspace_tangents(p_r, n_r, u_r, f_r, split_mirrored_seams=False)
                assert float(np.mean(np.sign(t_ref[:, 3]) == np.sign(t_py[:, 3]))) == 1.0
                dots = np.clip(np.sum(t_ref[:, :3] * t_py[:, :3], axis=1), -1.0, 1.0)
                ang_deg = np.degrees(np.arccos(dots))
                assert float(np.percentile(ang_deg, 99.0)) < 0.75


def test_t134_srgb_piecewise_knee_and_linear_light_baker_albedo_transfer(tmp_path: Path) -> None:
    # 1. Exact IEC 61966-2-1 0.04045 / 0.0031308 piecewise continuity & round-trip
    samples = np.array([0.0, 0.01, 0.04045, 0.0404501, 0.18, 0.5, 0.9, 1.0], dtype=np.float64)
    lin = gc.srgb_to_linear(samples)
    assert abs(lin[2] - (0.04045 / 12.92)) < 1e-15
    assert abs(lin[3] - lin[2]) < 1e-7
    rt = gc.linear_to_srgb(lin)
    np.testing.assert_allclose(rt, samples, atol=1e-7)

    # 2. Linear-light bilinear albedo filtering in bake_high_to_low_warp.py:
    # Midpoint between pure black (0) and pure white (255) in linear light is 0.5 linear -> ~188 sRGB (NOT 128 naive sRGB!)
    q_pos = np.array([[-0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, 0.5, 0.0]], dtype=np.float32)
    q_nrm = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (4, 1))
    # Map entire low-poly quad to exact horizontal midpoint u=0.5 of a 2x2 [black | white] high-poly texture
    hi_uv = np.array([[0.5, 0.5], [0.5, 0.5], [0.5, 0.5], [0.5, 0.5]], dtype=np.float32)
    lo_uv = np.array([[0.25, 0.75], [0.75, 0.75], [0.75, 0.25], [0.25, 0.25]], dtype=np.float32)
    q_faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)

    bw_tex = np.array([[[0, 0, 0], [255, 255, 255]], [[0, 0, 0], [255, 255, 255]]], dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(bw_tex, mode="RGB").save(buf, format="PNG")
    hi_glb = _make_glb_from_prims(
        tmp_path / "bw_hi.glb",
        [{"pos": q_pos, "nrm": q_nrm, "uv": hi_uv, "faces": q_faces}],
        [{"name": "bw_m", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
    )
    doc_h, bin_h = gc.read_glb_raw(hi_glb)
    raw_p = buf.getvalue()
    pad = (4 - (len(bin_h) % 4)) % 4
    if pad:
        bin_h.extend(b"\x00" * pad)
    off = len(bin_h)
    bin_h.extend(raw_p)
    doc_h["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_p)})
    doc_h["images"] = [{"bufferView": len(doc_h["bufferViews"]) - 1, "mimeType": "image/png"}]
    doc_h["textures"] = [{"source": 0}]
    gc.write_glb_raw(hi_glb, doc_h, bin_h)

    lo_glb = _make_glb_from_prims(
        tmp_path / "bw_lo.glb",
        [{"pos": q_pos, "nrm": q_nrm, "uv": lo_uv, "faces": q_faces}],
        [{"name": "bw_lo_m"}],
    )
    maps_out = tmp_path / "bw_maps"
    bhw.bake_high_to_low(
        hi_glb,
        lo_glb,
        tmp_path / "bw_baked.glb",
        maps_dir=maps_out,
        resolution=64,
        ssaa=1,
        backend="open3d",
        ao_rays=0,
        thickness_rays=0,
        transfer_pbr=True,
    )
    baked_alb = np.asarray(Image.open(maps_out / "bw_lo_m_albedo.png").convert("RGB"), dtype=np.int32)
    center_val = int(baked_alb[32, 32, 0])
    # 0.5 linear -> 1.055 * (0.5 ** (1/2.4)) - 0.055 = 0.735357 -> 188 uint8 (vs 128 in gamma-compressed sRGB)
    assert 185 <= center_val <= 191, f"Expected linear-light midpoint ~188 sRGB, got {center_val}"


def test_t134_dc_wall_pair_detection_invariant_to_seam_vertex_split() -> None:
    """Splitting a rim vertex at a UV/tangent seam must not create false DC solid-wall pairs across an eyelid air aperture."""
    import face_muscle_rig as fmr

    # Construct an upper eyelid crease (y = +0.004 m) above a lower eyelid rim (y = -0.003 m, 7 mm air aperture):
    # Upper rim vertex 1 shares an outward-facing front lid triangle (+Z) and a slightly tucked palpebral margin triangle.
    # Welded, vertex 1's normal points forward (+Z) and never pairs with lower rim vertex 4 across the air gap.
    # Unwelded (split into 1 and 6), duplicate 6 owns only the downward-tucked margin triangle (-Y), which would falsely
    # pair across the 7 mm open eye aperture unless detect_dc_solid_wall_pairs welds 3D positions before normal accumulation.
    verts_welded = np.array(
        [
            [-0.006, 0.004, 0.000],  # 0 upper left
            [0.000, 0.004, 0.001],   # 1 upper center rim
            [0.006, 0.004, 0.000],   # 2 upper right
            [0.000, 0.014, 0.000],   # 3 upper brow (+Z large outer face)
            [0.000, 0.004, -0.002],  # 4 upper inner margin (-Y tucked face)
            [-0.005, -0.003, 0.000], # 5 lower left
            [0.000, -0.003, 0.001],  # 6 lower center rim (7 mm below upper rim across open eye air gap)
            [0.005, -0.003, 0.000],  # 7 lower right
            [0.000, -0.013, 0.000],  # 8 lower cheek (+Z)
            [0.000, -0.003, -0.002], # 9 lower inner margin (+Y tucked face)
        ],
        dtype=np.float64,
    )
    tris_welded = np.array(
        [
            [0, 1, 3],
            [1, 2, 3],
            [0, 4, 1],
            [1, 4, 2],
            [5, 8, 6],
            [6, 8, 7],
            [5, 6, 9],
            [6, 7, 9],
        ],
        dtype=np.int64,
    )
    res_welded = fmr.detect_dc_solid_wall_pairs(verts_welded, tris_welded, max_radius_m=0.009)
    assert res_welded["pair_count"] == 0

    # Now split upper rim vertex 1 -> duplicate 10 and lower rim vertex 6 -> duplicate 11 on the tucked margin faces
    verts_split = np.vstack([verts_welded, verts_welded[[1, 6]]])
    tris_split = np.array(
        [
            [0, 1, 3],
            [1, 2, 3],
            [0, 4, 10],
            [10, 4, 2],
            [5, 8, 6],
            [6, 8, 7],
            [5, 11, 9],
            [11, 7, 9],
        ],
        dtype=np.int64,
    )
    # Discriminator: raw unwelded normals point 10 (-Y) and 11 (+Y) directly against each other!
    unwelded_vn = fmr._compute_vertex_normals(verts_split, tris_split)
    assert float(np.dot(unwelded_vn[10], unwelded_vn[11])) < -0.55

    # Welded DC detector remains invariant under UV/tangent vertex splitting (0 false pairs across the air gap)
    res_split = fmr.detect_dc_solid_wall_pairs(verts_split, tris_split, max_radius_m=0.009)
    assert res_split["pair_count"] == 0
