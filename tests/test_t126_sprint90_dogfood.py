"""T126 - Sprint 90 multi-morphology dogfood gates (FACET-DOGFOOD-01, 03..07) and pipeline_stack_audit.

Covers:
  1. FACET-DOGFOOD-01 (`tools/reconstruct_mesh.py`):
     - `--rembg-policy` (`pre_matted_only`, `birefnet_mit`, `upstream_default`) & `--birefnet-model`
     - `validate_pre_matted_rgba` refusal on opaque RGB, all-255 RGBA, and all-0 RGBA
     - `install_pre_matted_rembg_guard` & `_PreMattedAlphaGuard` preventing `briaai/RMBG-2.0` load
     - `matte_image_birefnet_mit` CPU seam & barred-model refusal, plus `sidecar` `"rembg_policy"`
  2. FACET-DOGFOOD-03 (`tools/charter_preflight.py`):
     - Clause 2B `min(h_y, l_max)` probe scale + `0.095` threshold on `quadruped` / `winged_beast`
     - Positive control: slender 32mm single-shell legs on a long-tailed creature pass Gate 2B
     - Negative control: fused 6mm ventral shadow-curtain wall beneath belly halts at Gate 2B
  3. FACET-DOGFOOD-04 (`tools/mesh_clean.py`):
     - `--keep-dominant-shell-only` pruning 1-10% area non-dominant ghost shells while preserving
       `max_vert_frac`, `max_area_frac`, and `min_dominant_area_frac` ANDON gates
  4. FACET-DOGFOOD-05..07 (`tools/rigid_armor_weights.py`):
     - `build_dc_paired_surface_graph` bridging back-to-back solid-flesh DC double walls while
       never bridging external air gaps between adjacent fingers/membranes
     - `compute_lse_geodesic_skin_weights` + `audit_lbs_triangle_edge_stretch` cutting pinhole
       inner-cavity curl stretch from > 2.5x to < 1.15x with exact float32 partition of unity
     - `align_coronal_foot_z_origin` + `verify_joint_pivots_inside_surface` (<= 0.14m gate)
  5. Living Pipeline Stack auditor (`tools/pipeline_stack_audit.py`):
     - Pure-stdlib commercial SPDX allowlist, non-commercial exit-4 ANDON refusal unless blocked,
       GPL provenance (`UniRig`, `SkinTokens`) `in_process` exit-4 ANDON refusal, 40-hex & 64-hex
       pins, `--verify-disk` / `--verify-hashes`, and `--as-of` `re_audit_due` staleness checks.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
import os
import py_compile
import struct
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image
from scipy.sparse.csgraph import connected_components

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import charter_preflight as cp  # noqa: E402
import mesh_clean as mc  # noqa: E402
import pipeline_stack_audit as psa  # noqa: E402
import reconstruct_mesh as rm  # noqa: E402
import rigid_armor_weights as raw  # noqa: E402

BANNED_WORDS = ("verified", "shipped", "works", "decisive", "validated", "proven")
GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

QUADRUPED_JOINTS = [
    "pelvis",
    "spine_0",
    "chest",
    "neck",
    "head",
    "front_leg_l_0",
    "front_leg_l_1",
    "front_leg_r_0",
    "front_leg_r_1",
    "hind_leg_l_0",
    "hind_leg_l_1",
    "hind_leg_r_0",
    "hind_leg_r_1",
]

WINGED_BEAST_JOINTS = QUADRUPED_JOINTS + [
    "wing_l_0",
    "wing_l_1",
    "wing_r_0",
    "wing_r_1",
]


def _pad4(data: bytes, pad_byte: bytes) -> bytes:
    rem = len(data) % 4
    return data + pad_byte * (4 - rem) if rem else data


def _closed_box(lo: tuple[float, float, float], hi: tuple[float, float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Closed outward-oriented triangulated box."""
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    verts = np.array(
        [
            [x0, y0, z0],
            [x1, y0, z0],
            [x1, y1, z0],
            [x0, y1, z0],
            [x0, y0, z1],
            [x1, y0, z1],
            [x1, y1, z1],
            [x0, y1, z1],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 7, 6],
            [2, 3, 7],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.int64,
    )
    return verts, faces


def _subdivide_tris(verts: np.ndarray, faces: np.ndarray, steps: int = 1) -> tuple[np.ndarray, np.ndarray]:
    v = np.asarray(verts, dtype=np.float64)
    f = np.asarray(faces, dtype=np.int64)
    for _ in range(steps):
        edge_mid: dict[tuple[int, int], int] = {}
        v_list = v.tolist()
        new_f = []

        def get_mid(a: int, b: int) -> int:
            key = (a, b) if a < b else (b, a)
            if key not in edge_mid:
                va = v_list[a]
                vb = v_list[b]
                edge_mid[key] = len(v_list)
                v_list.append([0.5 * (va[0] + vb[0]), 0.5 * (va[1] + vb[1]), 0.5 * (va[2] + vb[2])])
            return edge_mid[key]

        for tri in f:
            i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
            m01 = get_mid(i0, i1)
            m12 = get_mid(i1, i2)
            m20 = get_mid(i2, i0)
            new_f.extend(
                [
                    [i0, m01, m20],
                    [i1, m12, m01],
                    [i2, m20, m12],
                    [m01, m12, m20],
                ]
            )
        v = np.asarray(v_list, dtype=np.float64)
        f = np.asarray(new_f, dtype=np.int64)
    return v, f


def _merge_parts(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    vs = []
    fs = []
    off = 0
    for v, f in parts:
        vs.append(v)
        fs.append(f + off)
        off += len(v)
    return np.vstack(vs), np.vstack(fs)


def _write_indexed_skinned_glb(
    out_path: Path,
    verts: np.ndarray,
    faces: np.ndarray,
    joint_names: list[str] | None = None,
) -> None:
    v_f32 = np.ascontiguousarray(verts, dtype="<f4")
    f_u32 = np.ascontiguousarray(faces.reshape(-1), dtype="<u4")
    bin_buf = bytearray()
    bvs = []
    accs = []

    def add_acc(arr: np.ndarray, atype: str, ctype: int, target: int | None = None, minmax: bool = False) -> int:
        rem = len(bin_buf) % 4
        if rem:
            bin_buf.extend(b"\x00" * (4 - rem))
        off = len(bin_buf)
        raw_b = np.ascontiguousarray(arr).tobytes()
        bin_buf.extend(raw_b)
        bv_d: dict[str, Any] = {"buffer": 0, "byteOffset": off, "byteLength": len(raw_b)}
        if target is not None:
            bv_d["target"] = target
        bvs.append(bv_d)
        ac_d: dict[str, Any] = {
            "bufferView": len(bvs) - 1,
            "componentType": ctype,
            "count": int(len(arr)),
            "type": atype,
        }
        if minmax and len(arr) > 0:
            ac_d["min"] = [float(x) for x in arr.min(axis=0)]
            ac_d["max"] = [float(x) for x in arr.max(axis=0)]
        accs.append(ac_d)
        return len(accs) - 1

    attrs: dict[str, int] = {"POSITION": add_acc(v_f32, "VEC3", 5126, 34962, minmax=True)}
    idx_acc = add_acc(f_u32, "SCALAR", 5125, 34963)
    nodes: list[dict[str, Any]] = []
    skins: list[dict[str, Any]] = []

    if joint_names is not None:
        j0 = np.zeros((len(v_f32), 4), dtype="<u1")
        w0 = np.zeros((len(v_f32), 4), dtype="<f4")
        w0[:, 0] = 1.0
        attrs["JOINTS_0"] = add_acc(j0, "VEC4", 5121, 34962)
        attrs["WEIGHTS_0"] = add_acc(w0, "VEC4", 5126, 34962)
        for jn in joint_names:
            nodes.append({"name": jn})
        nodes.append({"name": "creature_mesh", "mesh": 0, "skin": 0})
        skins.append({"joints": list(range(len(joint_names)))})
    else:
        nodes.append({"name": "mesh_root", "mesh": 0})

    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    doc: dict[str, Any] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [len(nodes) - 1]}],
        "nodes": nodes,
        "meshes": [{"primitives": [{"attributes": attrs, "indices": idx_acc, "mode": 4}]}],
        "accessors": accs,
        "bufferViews": bvs,
        "buffers": [{"byteLength": len(padded_bin)}],
    }
    if skins:
        doc["skins"] = skins
    j_bytes = _pad4(json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii"), b" ")
    tot = 12 + 8 + len(j_bytes) + 8 + len(padded_bin)
    out_path.write_bytes(
        struct.pack("<III", GLB_MAGIC, GLB_VERSION, tot)
        + struct.pack("<II", len(j_bytes), CHUNK_JSON)
        + j_bytes
        + struct.pack("<II", len(padded_bin), CHUNK_BIN)
        + padded_bin
    )


# ---------------------------------------------------------------------------
# 0. Source hygiene across all touched v0.12.1 modules
# ---------------------------------------------------------------------------


def test_t126_source_hygiene_ascii_no_bare_andon_and_stdlib_only_audit() -> None:
    tool_targets = [
        TOOLS / "reconstruct_mesh.py",
        TOOLS / "charter_preflight.py",
        TOOLS / "mesh_clean.py",
        TOOLS / "rigid_armor_weights.py",
        TOOLS / "pipeline_stack_audit.py",
    ]
    for path in tool_targets + [Path(__file__)]:
        py_compile.compile(str(path), doraise=True)
        txt = path.read_bytes().decode("ascii")
        tree = ast.parse(txt, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                msg_src = ast.unparse(node.msg) if node.msg is not None else ""
                if "ANDON" in msg_src:
                    raise AssertionError(f"Bare assert carrying ANDON in {path}:{node.lineno}")
        if path != Path(__file__):
            low = txt.lower()
            assert "e:/ai" not in low and "e:\\ai" not in low, f"Hardcoded workstation path in {path}"
            if path.name in ("reconstruct_mesh.py", "charter_preflight.py", "mesh_clean.py", "pipeline_stack_audit.py"):
                for bad in BANNED_WORDS:
                    assert bad not in low, f"Banned word {bad!r} in {path}"

    # Verify pipeline_stack_audit.py imports strictly Python stdlib modules.
    audit_tree = ast.parse((TOOLS / "pipeline_stack_audit.py").read_text(encoding="ascii"))
    for node in ast.walk(audit_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in sys.stdlib_module_names, f"Non-stdlib import {top!r} in pipeline_stack_audit.py"
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            assert top in sys.stdlib_module_names, f"Non-stdlib import {top!r} in pipeline_stack_audit.py"


# ---------------------------------------------------------------------------
# 1. FACET-DOGFOOD-01: Commercial-clean rembg policy guard in reconstruct_mesh.py
# ---------------------------------------------------------------------------


def test_t126_rembg_policy_argparser_defaults_and_sidecar(tmp_path: Path) -> None:
    assert rm.RECORDED == {
        "ptype": "1024_cascade",
        "decimation": 1000000,
        "texture": 4096,
        "remesh": 1,
        "remesh_project": 0,
    }
    args = rm.build_argparser().parse_args(["--image", "plate.png", "--out", "out.glb"])
    assert args.rembg_policy == "pre_matted_only"
    assert args.birefnet_model == "ZhengPeng7/BiRefNet"

    img_p = tmp_path / "plate.png"
    out_p = tmp_path / "out.glb"
    Image.new("RGBA", (8, 8), (120, 130, 140, 255)).save(img_p)
    out_p.write_bytes(b"glb")
    sc = rm.sidecar(args, str(img_p), 100, 200, str(out_p), 1.2, {"gen": 0.0, "to_glb": 0.0})
    assert sc["rembg_policy"] == "pre_matted_only"
    assert sc["nvdiffrast_used"] is False


def test_t126_validate_pre_matted_rgba_and_alpha_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    rgb = Image.new("RGB", (16, 16), (90, 90, 90))
    with pytest.raises(SystemExit) as e_rgb:
        rm.validate_pre_matted_rgba(rgb)
    assert "ANDON:" in str(e_rgb.value) and "pre_matted_only" in str(e_rgb.value)

    opaque_rgba = Image.new("RGBA", (16, 16), (90, 90, 90, 255))
    with pytest.raises(SystemExit) as e_op:
        rm.validate_pre_matted_rgba(opaque_rgba)
    assert "ANDON:" in str(e_op.value) and "255 opaque" in str(e_op.value)

    empty_rgba = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    with pytest.raises(SystemExit) as e_em:
        rm.validate_pre_matted_rgba(empty_rgba)
    assert "ANDON:" in str(e_em.value) and "0 empty" in str(e_em.value)

    clean_rgba = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y in range(4, 12):
        for x in range(4, 12):
            clean_rgba.putpixel((x, y), (200, 140, 90, 255))
    assert rm.validate_pre_matted_rgba(clean_rgba) is True

    # Verify install_pre_matted_rembg_guard monkeypatches trellis2.pipelines.rembg.BiRefNet
    fake_rembg = types.ModuleType("trellis2.pipelines.rembg")
    fake_rembg.BiRefNet = object  # type: ignore[attr-defined]
    fake_t2 = types.ModuleType("trellis2")
    fake_pipes = types.ModuleType("trellis2.pipelines")
    fake_pipes.rembg = fake_rembg  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "trellis2", fake_t2)
    monkeypatch.setitem(sys.modules, "trellis2.pipelines", fake_pipes)
    monkeypatch.setitem(sys.modules, "trellis2.pipelines.rembg", fake_rembg)

    guard_cls = rm.install_pre_matted_rembg_guard()
    assert fake_rembg.BiRefNet is guard_cls
    guard = fake_rembg.BiRefNet("briaai/RMBG-2.0")
    assert guard.intercepted_model_name == "briaai/RMBG-2.0"
    assert guard.to("cuda").cuda().cpu().eval() is guard
    with pytest.raises(SystemExit) as e_call:
        guard(rgb)
    assert "ANDON:" in str(e_call.value) and "briaai/RMBG-2.0" in str(e_call.value)


def test_t126_reconstruct_cli_refuses_unmatted_rgb_and_barred_birefnet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_trellis_dir = tmp_path / "fake_trellis"
    fake_trellis_dir.mkdir()
    rgb_path = tmp_path / "concept_rgb.png"
    Image.new("RGB", (24, 24), (128, 128, 128)).save(rgb_path)
    out_glb = tmp_path / "out_dir" / "mesh.glb"

    for opt_flag in ([], ["-O"]):
        proc = subprocess.run(
            [
                sys.executable,
                *opt_flag,
                str(TOOLS / "reconstruct_mesh.py"),
                "--image",
                str(rgb_path),
                "--out",
                str(out_glb),
                "--trellis-repo",
                str(fake_trellis_dir),
                "--rembg-policy",
                "pre_matted_only",
            ],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL,
            check=False, timeout=120
        )
        assert proc.returncode != 0
        assert "ANDON:" in (proc.stderr + proc.stdout)
        assert "pre_matted_only" in (proc.stderr + proc.stdout)
        assert not out_glb.parent.exists()

    # Refuses barred briaai/RMBG-2.0 under --rembg-policy birefnet_mit before creating outdir
    proc_barred = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "reconstruct_mesh.py"),
            "--image",
            str(rgb_path),
            "--out",
            str(out_glb),
            "--trellis-repo",
            str(fake_trellis_dir),
            "--rembg-policy",
            "birefnet_mit",
            "--birefnet-model",
            "briaai/RMBG-2.0",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL,
        check=False, timeout=120
    )
    assert proc_barred.returncode != 0
    assert "ANDON:" in (proc_barred.stderr + proc_barred.stdout)
    assert not out_glb.parent.exists()

    # Also exercise in-process CLI entrypoints for pre_matted_only and barred birefnet_mit
    with pytest.raises(SystemExit) as e_inproc1:
        rm.main(
            [
                "--image",
                str(rgb_path),
                "--out",
                str(out_glb),
                "--trellis-repo",
                str(fake_trellis_dir),
                "--rembg-policy",
                "pre_matted_only",
            ]
        )
    assert "pre_matted_only" in str(e_inproc1.value)

    with pytest.raises(SystemExit) as e_inproc2:
        rm.main(
            [
                "--image",
                str(rgb_path),
                "--out",
                str(out_glb),
                "--trellis-repo",
                str(fake_trellis_dir),
                "--rembg-policy",
                "birefnet_mit",
                "--birefnet-model",
                "briaai/RMBG-2.0",
            ]
        )
    assert "ANDON:" in str(e_inproc2.value)

    # Exercise matte_image_birefnet_mit CPU seam via lightweight module stubs (zero GPU!)
    with pytest.raises(SystemExit):
        rm.matte_image_birefnet_mit(Image.new("RGB", (16, 16)), model_name="briaai/RMBG-2.0")

    class _FakeTensor:
        def __init__(self, arr: np.ndarray) -> None:
            self._arr = arr
            self.dtype = "float32"

        def unsqueeze(self, _dim: int) -> "_FakeTensor":
            return self

        def to(self, **_kw: Any) -> "_FakeTensor":
            return self

        def float(self) -> "_FakeTensor":
            return self

        def sigmoid(self) -> "_FakeTensor":
            return _FakeTensor(1.0 / (1.0 + np.exp(-self._arr)))

        def cpu(self) -> list["_FakeTensor"]:
            return [self]

        def squeeze(self) -> "_FakeTensor":
            return self

        def numpy(self) -> np.ndarray:
            return self._arr

    class _FakeNoGrad:
        def __enter__(self) -> None:
            return None

        def __exit__(self, *_a: Any) -> None:
            return None

    def _run_stubbed_birefnet(logits_grid: np.ndarray) -> Image.Image:
        fake_torch = types.ModuleType("torch")
        fake_torch.cuda = types.SimpleNamespace(is_available=lambda: False, empty_cache=lambda: None)  # type: ignore[attr-defined]
        fake_torch.no_grad = lambda: _FakeNoGrad()  # type: ignore[attr-defined]

        fake_tv = types.ModuleType("torchvision")
        fake_tfm = types.SimpleNamespace(
            Compose=lambda steps: (lambda _im: _FakeTensor(logits_grid)),
            Resize=lambda sz: sz,
            ToTensor=lambda: None,
            Normalize=lambda m, s: (m, s),
        )
        fake_tv.transforms = fake_tfm  # type: ignore[attr-defined]

        class _FakeModel:
            def parameters(self) -> Any:
                return iter([_FakeTensor(logits_grid)])

            def eval(self) -> "_FakeModel":
                return self

            def to(self, _dev: str) -> "_FakeModel":
                return self

            def __call__(self, inp: _FakeTensor) -> list[_FakeTensor]:
                return [inp]

        fake_hf = types.ModuleType("transformers")
        fake_hf.AutoModelForImageSegmentation = types.SimpleNamespace(  # type: ignore[attr-defined]
            from_pretrained=lambda *_a, **_kw: _FakeModel()
        )

        monkeypatch.setitem(sys.modules, "torch", fake_torch)
        monkeypatch.setitem(sys.modules, "torchvision", fake_tv)
        monkeypatch.setitem(sys.modules, "transformers", fake_hf)
        return rm.matte_image_birefnet_mit(Image.new("RGB", (32, 32), (180, 120, 80)))

    good_logits = np.full((32, 32), -4.0, dtype=np.float32)
    good_logits[8:24, 8:24] = 4.0
    matted = _run_stubbed_birefnet(good_logits)
    assert matted.mode == "RGBA"
    assert rm.validate_pre_matted_rgba(matted) is True

    bad_logits = np.full((32, 32), -6.0, dtype=np.float32)
    with pytest.raises(SystemExit) as e_fg:
        _run_stubbed_birefnet(bad_logits)
    assert "foreground fraction" in str(e_fg.value)


# ---------------------------------------------------------------------------
# 2. FACET-DOGFOOD-03: Slender-limb Clause 2B calibration in charter_preflight.py
# ---------------------------------------------------------------------------


def _build_slender_long_tail_creature(with_shadow_curtain: bool) -> tuple[np.ndarray, np.ndarray]:
    """0.88m-tall quadruped with 1.95m snout-to-tail span and four 32mm single-shell legs."""
    parts: list[tuple[np.ndarray, np.ndarray]] = [
        # Torso + long tail spanning z in [-1.15, +0.80] => l_max = 1.95m, h_y = 0.88m
        _subdivide_tris(*_closed_box((-0.14, 0.44, -0.35), (0.14, 0.88, 0.80)), steps=2),
        _subdivide_tris(*_closed_box((-0.05, 0.52, -1.15), (0.05, 0.62, -0.33)), steps=2),
    ]
    # Four slender 32mm (0.032m) single-shell digitigrade legs resting at y=0.0
    for lx in (-0.11, 0.11):
        for lz in (-0.28, 0.52):
            parts.append(
                _subdivide_tris(
                    *_closed_box((lx - 0.016, 0.0, lz - 0.016), (lx + 0.016, 0.46, lz + 0.016)),
                    steps=2,
                )
            )
    if with_shadow_curtain:
        # Fused 6mm-thin vertical ventral shadow-curtain sheet hanging under belly
        parts.append(
            _subdivide_tris(
                *_closed_box((-0.003, 0.02, -0.30), (0.003, 0.40, 0.65)),
                steps=2,
            )
        )
    return _merge_parts(parts)


def test_t126_clause_2b_slender_quadruped_and_winged_beast_controls(tmp_path: Path) -> None:
    clean_v, clean_f = _build_slender_long_tail_creature(with_shadow_curtain=False)
    curtain_v, curtain_f = _build_slender_long_tail_creature(with_shadow_curtain=True)

    for arch, j_names in (("quadruped", QUADRUPED_JOINTS), ("winged_beast", WINGED_BEAST_JOINTS)):
        clean_glb = tmp_path / f"{arch}_clean.glb"
        _write_indexed_skinned_glb(clean_glb, clean_v, clean_f, joint_names=j_names)
        cert = cp.run_preflight(clean_glb, arch)
        mi = cert["modifiers"]["mesh_integrity"]
        assert mi["thin_curtain_area_ratio"] < 0.095

        bad_glb = tmp_path / f"{arch}_curtain.glb"
        _write_indexed_skinned_glb(bad_glb, curtain_v, curtain_f, joint_names=j_names)
        with pytest.raises(SystemExit) as exc:
            cp.run_preflight(bad_glb, arch)
        assert "ANDON:" in str(exc.value) and "Gate 2B" in str(exc.value)


# ---------------------------------------------------------------------------
# 3. FACET-DOGFOOD-04: --keep-dominant-shell-only in mesh_clean.py
# ---------------------------------------------------------------------------


def test_t126_mesh_clean_keep_dominant_shell_only(tmp_path: Path) -> None:
    # Dominant body cube (~95.8% area, 768 tris) + 4.2% area ghost island (48 tris)
    body_v, body_f = _subdivide_tris(*_closed_box((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)), steps=3)
    ghost_v, ghost_f = _subdivide_tris(*_closed_box((1.30, 0.20, 0.20), (1.51, 0.41, 0.41)), steps=1)
    verts, faces = _merge_parts([(body_v, body_f), (ghost_v, ghost_f)])

    in_glb = tmp_path / "ghost_island.glb"
    _write_indexed_skinned_glb(in_glb, verts, faces)

    # Default clean_glb leaves a 4.2% non-sliver island untouched because > 0.0005 debris threshold
    doc0, bin0 = mc.read_glb(in_glb)
    rec_default = mc.clean_glb(doc0, bin0, max_vert_frac=0.20, max_area_frac=0.10, dry_run=True)
    assert rec_default["keep_dominant_shell_only"] is False
    assert rec_default["primitives"][0]["components_pruned"] == 0

    # With --keep-dominant-shell-only and tight default --max-area-frac 0.015, ANDON gate still fires!
    out_refused = tmp_path / "refused.glb"
    res_refused = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "mesh_clean.py"),
            "--glb",
            str(in_glb),
            "--out",
            str(out_refused),
            "--keep-dominant-shell-only",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL,
        check=False, timeout=120
    )
    assert res_refused.returncode != 0
    assert "ANDON:" in (res_refused.stderr + res_refused.stdout)
    assert not out_refused.exists()

    # With --keep-dominant-shell-only and explicit --max-vert-frac / --max-area-frac budgets, prunes cleanly!
    out_clean = tmp_path / "dom_only.glb"
    rec_json = tmp_path / "dom_only.json"
    res_ok = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "mesh_clean.py"),
            "--glb",
            str(in_glb),
            "--out",
            str(out_clean),
            "--json-out",
            str(rec_json),
            "--keep-dominant-shell-only",
            "--max-vert-frac",
            "0.15",
            "--max-area-frac",
            "0.08",
        ],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL,
        check=False, timeout=120
    )
    assert res_ok.returncode == 0, res_ok.stderr + res_ok.stdout
    rec = json.loads(rec_json.read_text(encoding="ascii"))
    assert rec["keep_dominant_shell_only"] is True
    assert rec["primitives"][0]["components_pruned"] == 1
    assert rec["primitives"][0]["dominant_shell_pruned_faces"] == len(ghost_f)
    assert rec["primitives"][0]["kept_faces"] == len(body_f)

    # Also exercise mesh_clean.main in-process so coverage tools see Stage 1 pruning directly
    out_inproc = tmp_path / "dom_inproc.glb"
    rc_mc = mc.main(
        [
            "--glb",
            str(in_glb),
            "--out",
            str(out_inproc),
            "--keep-dominant-shell-only",
            "--max-vert-frac",
            "0.15",
            "--max-area-frac",
            "0.08",
        ]
    )
    assert rc_mc == 0 and out_inproc.is_file()


# ---------------------------------------------------------------------------
# 4. FACET-DOGFOOD-05..07: DC-wall graph, LSE geodesic skinning, coronal Z, LBS audit
# ---------------------------------------------------------------------------


def _make_grid_ribbon(
    nx: int,
    nz: int,
    x_span: tuple[float, float],
    z_span: tuple[float, float],
    y_val: float,
    normal_up: bool,
) -> tuple[np.ndarray, np.ndarray]:
    xs = np.linspace(x_span[0], x_span[1], nx)
    zs = np.linspace(z_span[0], z_span[1], nz)
    verts = []
    for zi in range(nz):
        for xi in range(nx):
            verts.append([float(xs[xi]), float(y_val), float(zs[zi])])
    faces = []
    for zi in range(nz - 1):
        for xi in range(nx - 1):
            a = zi * nx + xi
            b = a + 1
            c = a + nx
            d = c + 1
            if normal_up:
                # Outward normal +Y: (b - a) = +X, (c - a) = +Z, (+Z) x (+X) = +Y -> [a, c, b]
                faces.append([a, c, b])
                faces.append([b, c, d])
            else:
                # Outward normal -Y: (+X) x (+Z) = -Y -> [a, b, c]
                faces.append([a, b, c])
                faces.append([b, d, c])
    return np.asarray(verts, dtype=np.float64), np.asarray(faces, dtype=np.int64)


def test_t126_dc_wall_pairs_solid_flesh_never_air_gap_and_cuts_cavity_stretch() -> None:
    nx, nz = 17, 41
    # 1) Disconnected check: back-to-back solid wall (6.5mm) pairs to 1 component;
    #    face-to-face air gap (6.5mm) stays 2 separate components!
    outer_v, outer_f = _make_grid_ribbon(nx, nz, (-0.03, 0.03), (0.0, 1.0), y_val=0.000, normal_up=True)
    inner_v, inner_f = _make_grid_ribbon(nx, nz, (-0.03, 0.03), (0.0, 1.0), y_val=-0.0065, normal_up=False)
    air_finger_v, air_finger_f = _make_grid_ribbon(nx, nz, (-0.03, 0.03), (0.0, 1.0), y_val=+0.0065, normal_up=False)

    v_solid, f_solid = _merge_parts([(outer_v, outer_f), (inner_v, inner_f)])
    g_solid = raw.build_dc_paired_surface_graph(
        v_solid, f_solid, bridge_radius_m=0.0012, dc_wall_radius_m=0.009, connect_isolated_islands=False
    )
    nc_solid, _ = connected_components(g_solid, directed=False)
    assert nc_solid == 1, "Back-to-back 6.5mm solid wall must pair into 1 geodesic component"

    v_air, f_air = _merge_parts([(outer_v, outer_f), (air_finger_v, air_finger_f)])
    g_air = raw.build_dc_paired_surface_graph(
        v_air, f_air, bridge_radius_m=0.0012, dc_wall_radius_m=0.009, connect_isolated_islands=False
    )
    nc_air, _ = connected_components(g_air, directed=False)
    assert nc_air == 2, "Face-to-face 6.5mm external air gap must NEVER bridge across open air"

    # 2) Pinhole-connected double-wall tail + proximal-connected 2nd finger across 6.5mm air gap:
    #    - Inner cavity tube connects to outer skin only at proximal (z=0.0) & distal (z=1.0)
    #      dual-contouring pinholes (isolating the mid-tail hollow cavity from bones 1 & 2 unless
    #      DC-wall pairing bridges across the 6.5mm solid flesh!).
    #    - 2nd finger connects to outer skin at proximal palm z=0.0 via base triangles.
    n_layer = len(outer_v)
    v_all, f_base = _merge_parts([(outer_v, outer_f), (inner_v, inner_f), (air_finger_v, air_finger_f)])
    extra_tris = []
    # Proximal & distal pinholes at z=0.0 and z=1.0 linking outer (layer 0) <-> inner (layer 1)
    for row_base in (0, (nz - 1) * nx):
        for xi in range(nx - 1):
            u0, u1 = row_base + xi, row_base + xi + 1
            w0, w1 = n_layer + row_base + xi, n_layer + row_base + xi + 1
            extra_tris.extend([[u0, u1, w0], [u1, w1, w0]])
    # Proximal palm bridge at z=0.0 (first row zi = 0) linking outer (layer 0) <-> 2nd finger (layer 2)
    for xi in range(nx - 1):
        u0, u1 = xi, xi + 1
        a0, a1 = 2 * n_layer + xi, 2 * n_layer + xi + 1
        extra_tris.extend([[u0, a0, u1], [u1, a0, a1]])
    f_all = np.vstack([f_base, np.asarray(extra_tris, dtype=np.int64)])

    # Check zero cross-air edges for z >= 0.10 between layer 0 and layer 2
    g_full = raw.build_dc_paired_surface_graph(v_all, f_all, bridge_radius_m=0.0012, dc_wall_radius_m=0.009)
    distal_outer = np.arange(4 * nx, n_layer)
    distal_air = np.arange(2 * n_layer + 4 * nx, 3 * n_layer)
    assert g_full[distal_outer][:, distal_air].nnz == 0

    # Define 4 chained tail bones seated at y=-0.0005 (all k=3 nearest seeds land on outer_v!)
    # and bone 4 seated at y=+0.0070 (all k=3 nearest seeds land on air_finger_v!).
    segments = [
        (0, np.array([0.0, -0.0005, 0.00]), np.array([0.0, -0.0005, 0.25]), 0.11),
        (1, np.array([0.0, -0.0005, 0.25]), np.array([0.0, -0.0005, 0.50]), 0.11),
        (2, np.array([0.0, -0.0005, 0.50]), np.array([0.0, -0.0005, 0.75]), 0.11),
        (3, np.array([0.0, -0.0005, 0.75]), np.array([0.0, -0.0005, 1.00]), 0.11),
        (4, np.array([0.0, +0.0070, 0.15]), np.array([0.0, +0.0070, 1.00]), 0.14),
    ]

    j_nodc, w_nodc = raw.compute_lse_geodesic_skin_weights(
        v_all, f_all, segments, bridge_radius_m=0.0012, dc_wall_radius_m=0.0, smooth_iters=8
    )
    j_dc, w_dc = raw.compute_lse_geodesic_skin_weights(
        v_all, f_all, segments, bridge_radius_m=0.0012, dc_wall_radius_m=0.009, smooth_iters=8
    )

    # Exact float32 partition of unity on every vertex
    assert float(np.max(np.abs(np.sum(w_dc, axis=1) - 1.0))) <= 1e-6
    assert np.all(np.isfinite(w_dc))
    # Distal 2nd-finger tip stays > 95% owned by bone 4 (zero bleed across 6mm air gap!)
    tip_air_idx = 2 * n_layer + (nz - 1) * nx + (nx // 2)
    tip_b4_slot = np.flatnonzero(j_dc[tip_air_idx] == 4)
    assert len(tip_b4_slot) == 1 and float(w_dc[tip_air_idx, tip_b4_slot[0]]) > 0.95

    # Build parent-chained 38-deg curl across tail bones 1..3 (bone 0 & bone 4 remain at rest)
    pivots = [0.0, 0.25, 0.50, 0.75]
    g_bind = [np.eye(4, dtype=np.float64) for _ in range(5)]
    for bi, pz in enumerate(pivots):
        g_bind[bi][2, 3] = pz
    g_pose = [np.eye(4, dtype=np.float64) for _ in range(5)]
    g_pose[0] = g_bind[0].copy()
    ang = math.radians(38.0)
    r_x = np.array(
        [[1.0, 0.0, 0.0], [0.0, math.cos(ang), -math.sin(ang)], [0.0, math.sin(ang), math.cos(ang)]],
        dtype=np.float64,
    )
    for bi in (1, 2, 3):
        l_rel = np.eye(4, dtype=np.float64)
        l_rel[:3, :3] = r_x
        l_rel[2, 3] = pivots[bi] - pivots[bi - 1]
        g_pose[bi] = g_pose[bi - 1] @ l_rel
    skin_mats = np.stack([g_pose[i] @ np.linalg.inv(g_bind[i]) for i in range(5)], axis=0)

    audit_nodc = raw.audit_lbs_triangle_edge_stretch(v_all, f_all, j_nodc, w_nodc, skin_mats)
    audit_dc = raw.audit_lbs_triangle_edge_stretch(v_all, f_all, j_dc, w_dc, skin_mats)

    assert audit_nodc["max_edge_stretch"] > 2.5, f"Expected pinhole stretch > 2.5x without DC pairing, got {audit_nodc}"
    assert audit_dc["max_edge_stretch"] < 1.15, f"Expected DC-paired stretch < 1.15x, got {audit_dc}"

    # Verify multi-frame (T, J, 4, 4) support, UV-seam split-vertex welding, rigid_overrides, and barriers
    multi_frames = np.stack([np.repeat(np.eye(4)[None, ...], 5, axis=0), skin_mats], axis=0)
    audit_multi = raw.audit_lbs_triangle_edge_stretch(v_all, f_all, j_dc, w_dc, multi_frames)
    assert math.isclose(audit_multi["max_edge_stretch"], audit_dc["max_edge_stretch"], rel_tol=1e-6)

    # Duplicate vertex 0 as a UV-seam split vertex + detached armor rivet island
    rivet_v, rivet_f = _closed_box((-0.01, -0.025, 0.10), (0.01, -0.018, 0.12))
    v_split = np.vstack([v_all, v_all[:1].copy(), rivet_v])
    f_split = np.vstack([f_all, np.array([[len(v_all), 1, nx]], dtype=np.int64), rivet_f + len(v_all) + 1])
    forbid = {4: v_split[:, 1] < 0.003}
    barriers = {3: v_split[:, 2] < 0.20}
    rigid_ov = [(v_split[:, 2] < 0.08, 0, 0.95)]
    j_sp, w_sp = raw.compute_lse_geodesic_skin_weights(
        v_split,
        f_split,
        segments,
        forbid_masks=forbid,
        hard_barriers=barriers,
        rigid_overrides=rigid_ov,
        smooth_iters=10,
        connect_isolated_islands=True,
    )
    assert np.allclose(w_sp[0], w_sp[len(v_all)], atol=1e-6)
    assert np.array_equal(j_sp[0], j_sp[len(v_all)])


def test_t126_coronal_foot_z_alignment_and_pivot_surface_gate() -> None:
    # Winged biped centered by bbox Z-midpoint: grounded talons sit at Z=+0.65m while
    # a 1.60m posterior tail extends to Z=-0.95m (bbox midpoint = -0.15m -> Z=0 template floats!)
    feet_l, feet_lf = _subdivide_tris(*_closed_box((0.12, 0.00, 0.60), (0.22, 0.10, 0.70)), steps=1)
    feet_r, feet_rf = _subdivide_tris(*_closed_box((-0.22, 0.00, 0.60), (-0.12, 0.10, 0.70)), steps=1)
    torso_v, torso_f = _subdivide_tris(*_closed_box((-0.14, 0.10, 0.58), (0.14, 1.80, 0.72)), steps=3)
    tail_v, tail_f = _subdivide_tris(*_closed_box((-0.05, 0.45, -0.95), (0.05, 0.55, 0.57)), steps=1)
    v_raw, _ = _merge_parts([(feet_l, feet_lf), (feet_r, feet_rf), (torso_v, torso_f), (tail_v, tail_f)])

    template_pivots = {
        "pelvis": np.array([0.0, 0.78, 0.0]),
        "chest": np.array([0.0, 1.24, 0.0]),
        "head": np.array([0.0, 1.68, 0.02]),
    }
    # Before coronal foot Z shift, Z=0 spine/head pivots float > 0.50m behind torso -> ANDON!
    with pytest.raises(SystemExit) as exc:
        raw.verify_joint_pivots_inside_surface(v_raw, template_pivots, max_dist_m=0.14)
    assert "ANDON:" in str(exc.value) and "floats" in str(exc.value)

    v_aligned, z_shift = raw.align_coronal_foot_z_origin(v_raw)
    assert z_shift == pytest.approx(0.65, abs=0.02)
    res = raw.verify_joint_pivots_inside_surface(v_aligned, template_pivots, max_dist_m=0.14)
    assert res["ok"] is True
    assert res["max_pivot_to_surface_m"] <= 0.14

    # Exercise 1D joint array, empty joint list, <4 joints top-k padding, and ANDON input guards
    res_1d = raw.verify_joint_pivots_inside_surface(v_aligned, np.array([0.0, 0.78, 0.0]), max_dist_m=0.14)
    assert res_1d["ok"] is True
    assert raw.verify_joint_pivots_inside_surface(v_aligned, [])["max_pivot_to_surface_m"] == 0.0

    two_bone_segs = [
        (0, np.array([0.0, 0.2, 0.0]), np.array([0.0, 0.9, 0.0]), 0.25),
        (1, np.array([0.0, 0.9, 0.0]), np.array([0.0, 1.7, 0.0]), 0.25),
    ]
    _, torso_f_aligned = _subdivide_tris(*_closed_box((-0.14, 0.10, -0.07), (0.14, 1.80, 0.07)), steps=1)
    torso_v_aligned, _ = _subdivide_tris(*_closed_box((-0.14, 0.10, -0.07), (0.14, 1.80, 0.07)), steps=1)
    j2, w2 = raw.compute_lse_geodesic_skin_weights(
        torso_v_aligned,
        torso_f_aligned,
        two_bone_segs,
        n_joints=2,
        forbid_masks={0: np.ones(len(torso_v_aligned), dtype=bool), 1: np.ones(len(torso_v_aligned), dtype=bool)},
        smooth_iters=0,
    )
    assert j2.shape == (len(torso_v_aligned), 4) and np.allclose(w2.sum(axis=1), 1.0)
    assert raw._recompute_welded_vertex_normals(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)).shape == (0, 3)

    for bad_call in (
        lambda: raw.build_dc_paired_surface_graph(np.zeros((0, 3)), torso_f_aligned),
        lambda: raw.build_dc_paired_surface_graph(torso_v_aligned, np.zeros((0, 3), dtype=np.int64)),
        lambda: raw.compute_lse_geodesic_skin_weights(torso_v_aligned, torso_f_aligned, []),
        lambda: raw.compute_lse_geodesic_skin_weights(torso_v_aligned, torso_f_aligned, two_bone_segs, n_joints=1),
        lambda: raw.align_coronal_foot_z_origin(np.zeros((0, 3))),
        lambda: raw.verify_joint_pivots_inside_surface(np.zeros((0, 3)), template_pivots),
        lambda: raw.audit_lbs_triangle_edge_stretch(torso_v_aligned, torso_f_aligned, j2, w2, np.zeros((2, 4))),
        lambda: raw.audit_lbs_triangle_edge_stretch(torso_v_aligned, torso_f_aligned, j2, w2, np.zeros((2, 3, 3))),
    ):
        with pytest.raises(SystemExit):
            bad_call()


# ---------------------------------------------------------------------------
# 5. Living Pipeline Stack & License Manifest Validator (pipeline_stack_audit.py)
# ---------------------------------------------------------------------------


def _sample_pipeline_manifest(tmp_path: Path) -> tuple[dict[str, Any], Path, Path]:
    hf_file = tmp_path / "birefnet_mit.safetensors"
    hf_file.write_bytes(b"mit-birefnet-weights")
    hf_sha = hashlib.sha256(hf_file.read_bytes()).hexdigest()

    local_file = tmp_path / "wan22_i2v_fp8.safetensors"
    local_file.write_bytes(b"apache2-wan22-weights")
    local_sha = hashlib.sha256(local_file.read_bytes()).hexdigest()

    repo_dir = tmp_path / "fake_repo"
    (repo_dir / ".github").mkdir(parents=True)
    (repo_dir / ".github" / "dependabot.yml").write_text("version: 2\n", encoding="ascii")

    doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "updated_at": "2026-12-23T23:03:00Z",
        "owner_policy": {
            "allowed_spdx": [
                "MIT",
                "Apache-2.0",
                "BSD-2-Clause",
                "BSD-3-Clause",
                "CC0-1.0",
                "ISC",
                "CC-BY-4.0",
                "OpenRAIL++",
                "MIT-CMU",
            ],
            "conditional_tracked_spdx": [
                "Meta-DINOv3-License",
                "NVIDIA-Open-Model-License",
            ],
            "denied_spdx": [
                "CC-BY-NC-4.0",
                "GPL-3.0-only",
                "SLEAP-Modified-BSD3-NonCommercial",
            ],
            "territorial_exclusions": ["EU", "UK", "KR"],
            "require_separate_code_and_weights_audit": True,
            "gpl_isolation_mode": "os_subprocess_only",
        },
        "hf_checkpoints": [
            {
                "id": "birefnet_mit",
                "stage": "facet",
                "status": "active",
                "repo_id": "ZhengPeng7/BiRefNet",
                "revision": "e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4",
                "files": [
                    {
                        "path": "model.safetensors",
                        "sha256": hf_sha,
                        "local_path": hf_file.as_posix(),
                    }
                ],
                "license_code": "MIT",
                "license_weights": "MIT",
                "commercial_ok": True,
                "territorial_flags": [],
                "re_audit_due": "2027-03-23",
            },
            {
                "id": "briaai_rmbg_2_0_blocked",
                "stage": "facet",
                "status": "blocked",
                "repo_id": "briaai/RMBG-2.0",
                "revision": "6a88d6a65119856a743be87ec1e6bee6f08e1f93",
                "files": [],
                "license_code": "CC-BY-NC-4.0",
                "license_weights": "CC-BY-NC-4.0",
                "commercial_ok": False,
                "territorial_flags": [],
                "re_audit_due": "2027-03-23",
            },
        ],
        "local_checkpoints": [
            {
                "id": "wan22_i2v_fp8",
                "stage": "wan22",
                "local_path": local_file.as_posix(),
                "sha256": local_sha,
                "license_weights": "Apache-2.0",
                "commercial_ok": True,
                "re_audit_due": "2027-03-23",
            }
        ],
        "research_repos": [
            {
                "id": "facet",
                "url": "https://github.com/mcp-tool-shop-org/facet",
                "local_repo": repo_dir.as_posix(),
                "head_sha": "04c1ccb2db1eb282eae7a90f75848dd7e7a11727",
                "spdx": "MIT",
                "isolation": "in_process",
                "dependency_flags": [],
                "re_audit_due": "2027-03-23",
            },
            {
                "id": "unirig",
                "url": "https://github.com/VAST-AI-Research/UniRig",
                "head_sha": "6793c6640ff01c8fb389f3993434124bb43d2933",
                "spdx": "MIT",
                "isolation": "os_subprocess_only",
                "dependency_flags": ["gpl3-subtree:michelangelo"],
                "re_audit_due": "2027-02-01",
            },
            {
                "id": "skintokens_candidate",
                "url": "https://github.com/VAST-AI-Research/SkinTokens",
                "head_sha": "",
                "spdx": "MIT",
                "isolation": "eval_candidate",
                "dependency_flags": ["gpl3-provenance:michelangelo-44pct"],
                "re_audit_due": "2027-01-31",
            },
            {
                "id": "sleap_blocked",
                "url": "https://github.com/talmolab/sleap",
                "head_sha": "",
                "spdx": "SLEAP-Modified-BSD3-NonCommercial",
                "isolation": "blocked",
                "dependency_flags": ["non-commercial-clause"],
                "re_audit_due": "2027-06-23",
            },
        ],
        "toolchains": [{"name": "blender-lts", "version_pin": "5.2.6-lts"}],
        "dependabot_sync": {
            "repos": [
                {
                    "slug": "mcp-tool-shop-org/facet",
                    "local_root": repo_dir.as_posix(),
                    "config_path": ".github/dependabot.yml",
                }
            ]
        },
        "audit_gates": {
            "staleness_window_days": 90,
            "on_expired_reaudit": "warn_bridge_task",
            "on_denied_spdx": "exit_4_andon",
            "on_missing_sha256": "exit_4_andon",
        },
        "dogfood_findings": [{"id": "FACET-DOGFOOD-01"}],
    }
    return doc, hf_file, local_file


def _run_audit_cli(manifest_path: Path, *extra: str, optimize: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable]
    if optimize:
        cmd.append("-O")
    cmd.extend([str(TOOLS / "pipeline_stack_audit.py"), "--manifest", str(manifest_path), *extra])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, check=False, timeout=120)


def test_t126_pipeline_stack_audit_pass_disk_hashes_and_staleness(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc, hf_file, local_file = _sample_pipeline_manifest(tmp_path)
    mpath = tmp_path / "PIPELINE_STACK.json"
    out_json = tmp_path / "audit_out.json"
    mpath.write_text(json.dumps(doc, indent=2), encoding="ascii")

    # Both in-process main() and real-boundary subprocess CLI
    rc_in = psa.main(
        [
            "--manifest",
            str(mpath),
            "--as-of",
            "2026-12-24",
            "--verify-disk",
            "--verify-hashes",
            "--json",
            "--json-out",
            str(out_json),
        ]
    )
    assert rc_in == 0
    capsys.readouterr()

    res = _run_audit_cli(
        mpath,
        "--as-of",
        "2026-12-24",
        "--verify-disk",
        "--verify-hashes",
        "--json",
        "--json-out",
        str(out_json),
    )
    assert res.returncode == 0, res.stderr + res.stdout
    summary = json.loads(res.stdout)
    assert summary["ok"] is True
    assert summary["active_hf_checkpoints"] == 1
    assert summary["blocked_hf_checkpoints"] == 1
    assert summary["warnings"] == []
    assert json.loads(out_json.read_text(encoding="ascii"))["ok"] is True

    # Non-JSON human summary + --as-of staleness warning when past 2027-02-01 (in-process + CLI)
    assert psa.main(["--manifest", str(mpath), "--as-of", "2027-02-15"]) == 0
    cap_warn = capsys.readouterr()
    assert "PIPELINE_STACK_OK" in cap_warn.out and "[warn]" in cap_warn.err

    res_warn = _run_audit_cli(mpath, "--as-of", "2027-02-15")
    assert res_warn.returncode == 0
    assert "PIPELINE_STACK_OK" in res_warn.stdout
    assert "warnings=2" in res_warn.stdout
    assert "[warn]" in res_warn.stderr and "skintokens_candidate" in res_warn.stderr

    # Invalid --as-of date, missing manifest, and malformed JSON exit 4 in-process
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not-json", encoding="ascii")
    for bad_argv in (
        ["--manifest", str(tmp_path / "missing.json")],
        ["--manifest", str(bad_json)],
        ["--manifest", str(mpath), "--as-of", "not-a-date"],
    ):
        with pytest.raises(SystemExit) as e_cli:
            psa.main(bad_argv)
        assert e_cli.value.code == 4

    # Local checkpoint tamper & blocked local checkpoint coverage
    orig_local = local_file.read_bytes()
    local_file.write_bytes(b"tampered-local")
    with pytest.raises(SystemExit) as e_lt:
        psa.main(["--manifest", str(mpath), "--verify-hashes"])
    assert e_lt.value.code == 4
    local_file.write_bytes(orig_local)

    # Tamper 1 byte in pinned HF file -> --verify-hashes exits 4 ANDON (in-process + python -O)
    hf_file.write_bytes(b"tampered-weights")
    with pytest.raises(SystemExit) as e_ht:
        psa.main(["--manifest", str(mpath), "--verify-hashes"])
    assert e_ht.value.code == 4
    res_tamper = _run_audit_cli(mpath, "--verify-hashes", optimize=True)
    assert res_tamper.returncode == 4
    assert "ANDON:" in res_tamper.stderr and "sha256 mismatch" in res_tamper.stderr

    # Additional fast in-process schema/policy/disk edge branches
    doc_bl = copy.deepcopy(doc)
    doc_bl["local_checkpoints"][0].update({"status": "blocked", "commercial_ok": False})
    assert psa.validate_manifest(doc_bl)["blocked_local_checkpoints"] == 1

    for mut in (
        lambda d: d.pop("toolchains"),
        lambda d: d.update({"schema_version": "2.0.0"}),
        lambda d: d["owner_policy"].update({"require_separate_code_and_weights_audit": False}),
        lambda d: d["owner_policy"].update({"gpl_isolation_mode": "invalid"}),
        lambda d: d["owner_policy"].update({"gpl_isolation_mode": "banned"}),
        lambda d: d["hf_checkpoints"][0].update({"files": []}),
        lambda d: d["hf_checkpoints"][0].update({"re_audit_due": "bad-date"}),
        lambda d: d["hf_checkpoints"][1].update({"commercial_ok": True}),
        lambda d: d["research_repos"][0].update({"isolation": "unknown"}),
        lambda d: d["research_repos"][0].update({"spdx": "Custom-NonCommercial"}),
        lambda d: d["research_repos"][0].update({"spdx": "GPL-3.0-only", "isolation": "in_process"}),
        lambda d: d["research_repos"][0].update({"local_repo": str(tmp_path / "no_dir")}),
    ):
        d_bad = copy.deepcopy(doc)
        mut(d_bad)
        with pytest.raises(SystemExit) as e_v:
            psa.validate_manifest(d_bad, verify_disk=True)
        assert e_v.value.code == 4


@pytest.mark.parametrize(
    "case_id,mutator,expected_substr",
    [
        (
            "skintokens_gpl_in_process",
            lambda d: d["research_repos"][2].update(
                {"isolation": "in_process", "head_sha": "1111111111111111111111111111111111111111"}
            ),
            "GPL lineage",
        ),
        (
            "unirig_gpl_in_process",
            lambda d: d["research_repos"][1].update({"isolation": "in_process"}),
            "GPL lineage",
        ),
        (
            "rmbg2_active_non_commercial",
            lambda d: d["hf_checkpoints"][1].update({"status": "active", "commercial_ok": True}),
            "CC-BY-NC-4.0",
        ),
        (
            "sleap_unblocked_non_commercial",
            lambda d: d["research_repos"][3].update(
                {"isolation": "os_subprocess_only", "head_sha": "2222222222222222222222222222222222222222"}
            ),
            "SLEAP-Modified-BSD3-NonCommercial",
        ),
        (
            "unpinned_hf_branch_name",
            lambda d: d["hf_checkpoints"][0].update({"revision": "main"}),
            "40-hex commit SHA",
        ),
        (
            "missing_64hex_sha256",
            lambda d: d["local_checkpoints"][0].update({"sha256": "deadbeef"}),
            "64-hex",
        ),
        (
            "territorial_exclusion_eu",
            lambda d: d["hf_checkpoints"][0].update({"territorial_flags": ["EU"]}),
            "territorial exclusions",
        ),
        (
            "sneak_nc_into_owner_allowlist",
            lambda d: d["owner_policy"]["allowed_spdx"].append("CC-BY-NC-4.0"),
            "owner_policy allowlist",
        ),
        (
            "expired_reaudit_hard_gate",
            lambda d: d["audit_gates"].update({"on_expired_reaudit": "exit_4_andon"}),
            "expired before",
        ),
    ],
)
def test_t126_pipeline_stack_audit_refusals_exit_4_under_python_O(
    tmp_path: Path, case_id: str, mutator: Any, expected_substr: str
) -> None:
    doc, _, _ = _sample_pipeline_manifest(tmp_path)
    bad_doc = copy.deepcopy(doc)
    mutator(bad_doc)
    mpath = tmp_path / f"bad_{case_id}.json"
    mpath.write_text(json.dumps(bad_doc, indent=2), encoding="ascii")

    with pytest.raises(SystemExit) as e_in:
        psa.main(["--manifest", str(mpath), "--as-of", "2027-03-01"])
    assert e_in.value.code == 4

    res = _run_audit_cli(mpath, "--as-of", "2027-03-01", optimize=True)
    assert res.returncode == 4, f"{case_id} exited {res.returncode}: {res.stderr}"
    assert "ANDON:" in res.stderr
    assert expected_substr in res.stderr


def test_t126_pipeline_stack_audit_edge_branches_atomic_write_and_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doc, _, _ = _sample_pipeline_manifest(tmp_path)

    # 1. skipped_no_local_path warnings in both --json and plain modes.
    doc_nolocal = copy.deepcopy(doc)
    doc_nolocal["hf_checkpoints"][0]["files"][0].pop("local_path", None)
    doc_nolocal["local_checkpoints"][0].pop("local_path", None)
    m_nolocal = tmp_path / "nolocal.json"
    m_nolocal.write_text(json.dumps(doc_nolocal, indent=2), encoding="ascii")

    assert psa.main(["--manifest", str(m_nolocal), "--as-of", "2026-12-24", "--verify-disk", "--json"]) == 0
    cap_json = capsys.readouterr()
    parsed_json = json.loads(cap_json.out)
    assert parsed_json["skipped_no_local_path"] == 2
    assert "[warn]" in cap_json.err and "lacked local_path" in cap_json.err

    res_json_cli = _run_audit_cli(m_nolocal, "--as-of", "2026-12-24", "--verify-disk", "--json")
    assert res_json_cli.returncode == 0
    assert json.loads(res_json_cli.stdout)["skipped_no_local_path"] == 2
    assert "[warn]" in res_json_cli.stderr and "lacked local_path" in res_json_cli.stderr

    assert psa.main(["--manifest", str(m_nolocal), "--as-of", "2026-12-24", "--verify-disk"]) == 0
    cap_plain = capsys.readouterr()
    assert "PIPELINE_STACK_OK" in cap_plain.out and "warnings=1" in cap_plain.out
    assert "[warn]" in cap_plain.err and "lacked local_path" in cap_plain.err

    res_plain_cli = _run_audit_cli(m_nolocal, "--as-of", "2026-12-24", "--verify-disk")
    assert res_plain_cli.returncode == 0
    assert "PIPELINE_STACK_OK" in res_plain_cli.stdout
    assert "[warn]" in res_plain_cli.stderr and "lacked local_path" in res_plain_cli.stderr

    # 2. Missing dependabot_sync config under --verify-disk -> exit 4 refusal.
    doc_nodep = copy.deepcopy(doc)
    doc_nodep["dependabot_sync"]["repos"][0]["config_path"] = ".github/missing-dependabot.yml"
    with pytest.raises(SystemExit) as e_dep:
        psa.validate_manifest(doc_nodep, as_of=None, verify_disk=True)
    assert e_dep.value.code == 4
    dep_err = capsys.readouterr().err
    assert "ANDON:" in dep_err and "dependabot_sync" in dep_err

    # 3. Blocked local checkpoint with commercial_ok=True -> exit 4 refusal.
    doc_bad_local = copy.deepcopy(doc)
    doc_bad_local["local_checkpoints"][0].update({"status": "blocked", "commercial_ok": True})
    with pytest.raises(SystemExit) as e_bl:
        psa.validate_manifest(doc_bad_local)
    assert e_bl.value.code == 4
    bl_err = capsys.readouterr().err
    assert "ANDON:" in bl_err and "commercial_ok=true" in bl_err

    # 4. _write_text_atomic failure cleanup:
    #    (a) --json-out targeting a path whose parent is an existing regular file.
    m_ok = tmp_path / "ok.json"
    m_ok.write_text(json.dumps(doc, indent=2), encoding="ascii")
    parent_file = tmp_path / "blocker_file"
    parent_file.write_text("not a dir", encoding="ascii")
    with pytest.raises(SystemExit) as e_parent:
        psa.main(["--manifest", str(m_ok), "--as-of", "2026-12-24", "--json-out", str(parent_file / "out.json")])
    assert e_parent.value.code == 4
    assert list(tmp_path.glob("*.tmp")) == []
    capsys.readouterr()

    #    (b) os.replace raising OSError after temp file creation cleans up .tmp.
    atomic_dir = tmp_path / "atomic_fail"
    atomic_dir.mkdir()
    target_out = atomic_dir / "summary.json"

    def _fail_replace(_src: str, _dst: object) -> None:
        raise OSError("simulated atomic replace failure")

    monkeypatch.setattr(os, "replace", _fail_replace)
    with pytest.raises(SystemExit) as e_rep:
        psa._write_text_atomic(target_out, '{"ok": true}\n')
    assert e_rep.value.code == 4
    rep_err = capsys.readouterr().err
    assert "ANDON:" in rep_err and "simulated atomic replace failure" in rep_err
    assert not target_out.exists()
    assert list(atomic_dir.glob("*.tmp")) == []

    # 5. CLI exit code 2 on missing --manifest / invalid flag vs exit 4 on policy refusal.
    r_no_manifest = subprocess.run(
        [sys.executable, str(TOOLS / "pipeline_stack_audit.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=120,
    )
    assert r_no_manifest.returncode == 2

    r_bad_flag = subprocess.run(
        [sys.executable, str(TOOLS / "pipeline_stack_audit.py"), "--not-a-real-flag"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=120,
    )
    assert r_bad_flag.returncode == 2

    r_missing_file = _run_audit_cli(tmp_path / "does_not_exist.json")
    assert r_missing_file.returncode == 4
    assert "ANDON:" in r_missing_file.stderr
