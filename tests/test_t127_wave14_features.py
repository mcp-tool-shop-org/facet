"""T127 - Wave 14 shipped features: MCP --version/--self-check, --check-rig-deformation, and PIPELINE_STACK.json."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import charter_preflight as cp  # noqa: E402
import measure_mcp as mm  # noqa: E402
import pipeline_stack_audit as psa  # noqa: E402
import record_mcp as rm  # noqa: E402
import rigid_armor_weights as raw  # noqa: E402


def _run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=120,
    )


def _pad4(b: bytes, pad: bytes) -> bytes:
    rem = len(b) % 4
    return b + pad * (4 - rem) if rem else b


def _build_skinned_capsule_glb(
    out_path: Path,
    *,
    skinned: bool = True,
    outside_pivot: bool = False,
) -> Path:
    """Build a minimal closed 2-bone skinned box GLB in [0, 1] m Y height."""
    # Subdivide a vertical column [-0.06, 0.06] x [0.0, 1.0] x [-0.06, 0.06]
    xs = [-0.06, 0.06]
    ys = [0.0, 0.10, 0.25, 0.45, 0.55, 0.75, 1.0]
    zs = [-0.06, 0.06]
    verts_list: list[list[float]] = []
    idx_grid: dict[tuple[int, int, int], int] = {}
    for iy, y in enumerate(ys):
        for iz, z in enumerate(zs):
            for ix, x in enumerate(xs):
                idx_grid[(ix, iy, iz)] = len(verts_list)
                verts_list.append([x, y, z])

    faces_list: list[list[int]] = []
    # Side quads along Y segments
    ring = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for iy in range(len(ys) - 1):
        for k in range(4):
            ix0, iz0 = ring[k]
            ix1, iz1 = ring[(k + 1) % 4]
            a = idx_grid[(ix0, iy, iz0)]
            b = idx_grid[(ix1, iy, iz1)]
            c = idx_grid[(ix1, iy + 1, iz1)]
            d = idx_grid[(ix0, iy + 1, iz0)]
            faces_list.append([a, b, c])
            faces_list.append([a, c, d])
    # Bottom cap (iy=0) and top cap (iy=max)
    b00, b10, b11, b01 = idx_grid[(0, 0, 0)], idx_grid[(1, 0, 0)], idx_grid[(1, 0, 1)], idx_grid[(0, 0, 1)]
    faces_list.extend([[b00, b11, b10], [b00, b01, b11]])
    top = len(ys) - 1
    t00, t10, t11, t01 = idx_grid[(0, top, 0)], idx_grid[(1, top, 0)], idx_grid[(1, top, 1)], idx_grid[(0, top, 1)]
    faces_list.extend([[t00, t10, t11], [t00, t11, t01]])

    verts = np.asarray(verts_list, dtype=np.float32)
    faces = np.asarray(faces_list, dtype=np.uint32)
    uvs = np.column_stack(((verts[:, 0] + 0.06) / 0.12, verts[:, 1])).astype(np.float32)

    n_v = len(verts)
    joints = np.zeros((n_v, 4), dtype=np.uint16)
    joints[:, 0] = 0
    joints[:, 1] = 1
    w1 = np.clip(verts[:, 1], 0.0, 1.0).astype(np.float32)
    weights = np.zeros((n_v, 4), dtype=np.float32)
    weights[:, 0] = 1.0 - w1
    weights[:, 1] = w1

    p0 = np.array([0.0, 0.10, 0.0], dtype=np.float32)
    p1_rel = np.array([0.50 if outside_pivot else 0.0, 0.45, 0.0], dtype=np.float32)
    ibm0 = np.eye(4, dtype=np.float32)
    ibm0[:3, 3] = -p0
    ibm1 = np.eye(4, dtype=np.float32)
    ibm1[:3, 3] = -(p0 + p1_rel)
    ibms = np.stack([ibm0.T, ibm1.T], axis=0).astype(np.float32)

    chunks: list[bytes] = []
    views: list[dict[str, int]] = []
    accessors: list[dict[str, object]] = []

    def add_acc(arr: np.ndarray, comp_type: int, acc_type: str, target: int | None = None, with_minmax: bool = False) -> int:
        raw_b = arr.tobytes()
        offset = sum(len(c) for c in chunks)
        padded = _pad4(raw_b, b"\x00")
        chunks.append(padded)
        v_entry: dict[str, int] = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw_b)}
        if target is not None:
            v_entry["target"] = target
        views.append(v_entry)
        a_entry: dict[str, object] = {
            "bufferView": len(views) - 1,
            "componentType": comp_type,
            "count": int(arr.shape[0]),
            "type": acc_type,
        }
        if with_minmax:
            a_entry["min"] = arr.min(axis=0).astype(float).tolist()
            a_entry["max"] = arr.max(axis=0).astype(float).tolist()
        accessors.append(a_entry)
        return len(accessors) - 1

    pos_acc = add_acc(verts, 5126, "VEC3", 34962, with_minmax=True)
    uv_acc = add_acc(uvs, 5126, "VEC2", 34962)
    idx_acc = add_acc(faces.reshape(-1), 5125, "SCALAR", 34963)

    attrs: dict[str, int] = {"POSITION": pos_acc, "TEXCOORD_0": uv_acc}
    nodes: list[dict[str, object]] = [
        {"name": "mesh_root", "mesh": 0},
        {"name": "capsule_COL", "mesh": 1},
    ]
    root_nodes = [0, 1]
    js_doc: dict[str, object] = {
        "asset": {"version": "2.0", "extras": {"facet_stages": ["blender_norm_decimate"]}},
        "scene": 0,
        "scenes": [{"nodes": root_nodes}],
        "nodes": nodes,
        "meshes": [
            {"primitives": [{"attributes": attrs, "indices": idx_acc, "material": 0}]},
            {"primitives": [{"attributes": {"POSITION": pos_acc}, "indices": idx_acc}]},
        ],
        "materials": [{"name": "cloth", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.5, 0.5, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.8}}],
        "bufferViews": views,
        "accessors": accessors,
    }

    if skinned:
        j_acc = add_acc(joints, 5123, "VEC4", 34962)
        w_acc = add_acc(weights, 5126, "VEC4", 34962)
        ibm_acc = add_acc(ibms.reshape(2, 16), 5126, "MAT4")
        attrs["JOINTS_0"] = j_acc
        attrs["WEIGHTS_0"] = w_acc
        nodes[0]["skin"] = 0
        j0_idx = len(nodes)
        j1_idx = j0_idx + 1
        nodes.append({"name": "pelvis", "translation": p0.astype(float).tolist(), "children": [j1_idx]})
        nodes.append({"name": "spine_0", "translation": p1_rel.astype(float).tolist()})
        root_nodes.append(j0_idx)
        js_doc["skins"] = [{"joints": [j0_idx, j1_idx], "inverseBindMatrices": ibm_acc}]

    bin_blob = b"".join(chunks)
    js_doc["buffers"] = [{"byteLength": len(bin_blob)}]
    raw.write_glb(out_path, js_doc, bin_blob)
    return out_path


def test_t127_measure_and_record_mcp_version_and_self_check(tmp_path: Path) -> None:
    r_mv = _run_py(TOOLS / "measure_mcp.py", "--version")
    assert r_mv.returncode == 0
    assert r_mv.stdout.strip().startswith("facet-measure ")

    r_ms = _run_py(TOOLS / "measure_mcp.py", "--self-check", "--json")
    assert r_ms.returncode == 0, r_ms.stderr
    m_doc = json.loads(r_ms.stdout)
    assert m_doc["tool"] == "facet-measure"
    assert m_doc["tools_total"] == 8
    assert m_doc["ok"] is True
    assert mm.self_check_report()["ok"] is True

    r_rv = _run_py(TOOLS / "record_mcp.py", "--version")
    assert r_rv.returncode == 0
    assert r_rv.stdout.strip() == f"facet-mcp {rm.SERVER_VERSION}"

    r_rs = _run_py(TOOLS / "record_mcp.py", "--self-check", "--json")
    assert r_rs.returncode == 0, r_rs.stderr
    r_doc = json.loads(r_rs.stdout)
    assert r_doc["tool"] == "facet-mcp"
    assert r_doc["state"] == "SERVING"
    assert r_doc["ok"] is True

    # Negative control: missing DB refuses with exit 4 and ANDON on stderr
    r_bad = _run_py(TOOLS / "record_mcp.py", "--db", str(tmp_path / "missing.db"), "--self-check", "--json")
    assert r_bad.returncode == 4
    assert "ANDON:" in r_bad.stderr


def test_t127_charter_preflight_check_rig_deformation_and_stage_stamp(tmp_path: Path) -> None:
    good_glb = _build_skinned_capsule_glb(tmp_path / "good_skinned.glb", skinned=True, outside_pivot=False)
    js_good, _ = raw.read_glb(good_glb)
    stages = js_good["asset"]["extras"]["facet_stages"]
    assert "rigid_armor_weights" in stages

    cert = cp.run_preflight(good_glb, archetype="environment_prop", check_rig_deformation=True)
    assert cert["rig_deformation"]["ok"] is True

    # Unskinned GLB must refuse --check-rig-deformation with exit 4
    unskinned = _build_skinned_capsule_glb(tmp_path / "unskinned.glb", skinned=False)
    r_un = _run_py(TOOLS / "charter_preflight.py", "--glb", str(unskinned), "--archetype", "environment_prop", "--check-rig-deformation")
    assert r_un.returncode == 4
    assert "ANDON:" in r_un.stderr

    # Outside pivot (> 0.14m from mesh surface) must refuse --check-rig-deformation with exit 4
    bad_piv = _build_skinned_capsule_glb(tmp_path / "bad_pivot.glb", skinned=True, outside_pivot=True)
    r_bp = _run_py(TOOLS / "charter_preflight.py", "--glb", str(bad_piv), "--archetype", "environment_prop", "--check-rig-deformation")
    assert r_bp.returncode == 4
    assert "ANDON:" in r_bp.stderr


def test_t127_committed_pipeline_stack_check_env_and_json_refusal(tmp_path: Path) -> None:
    manifest_p = REPO / "PIPELINE_STACK.json"
    assert manifest_p.is_file()
    doc = json.loads(manifest_p.read_text(encoding="ascii"))

    res = psa.validate_manifest(doc, as_of=psa.date(2026, 12, 25), check_env=True)
    assert res["ok"] is True
    assert res["warnings"] == []
    assert res["toolchains"] >= 5

    # Unhashable nested list in owner_policy.allowed_spdx refuses via SystemExit(4), never TypeError
    bad_unhashable = copy.deepcopy(doc)
    bad_unhashable["owner_policy"]["allowed_spdx"] = [["MIT"]]
    with pytest.raises(SystemExit) as e_unh:
        psa.validate_manifest(bad_unhashable)
    assert e_unh.value.code == 4

    # Malformed toolchains item refuses via SystemExit(4)
    bad_tc = copy.deepcopy(doc)
    bad_tc["toolchains"] = [{"name": ""}]
    bad_tc_p = tmp_path / "bad_tc.json"
    out_json = tmp_path / "refusal.json"
    bad_tc_p.write_text(json.dumps(bad_tc), encoding="ascii")

    r_ref = _run_py(
        TOOLS / "pipeline_stack_audit.py",
        "--manifest",
        str(bad_tc_p),
        "--json",
        "--json-out",
        str(out_json),
    )
    assert r_ref.returncode == 4
    assert "ANDON:" in r_ref.stderr
    ref_stdout = json.loads(r_ref.stdout)
    ref_file = json.loads(out_json.read_text(encoding="ascii"))
    assert ref_stdout["ok"] is False and ref_stdout["exit_code"] == 4
    assert ref_file["ok"] is False and ref_file["exit_code"] == 4

    # --check-env + --strict-env catches version mismatch on a known installed package
    drift_doc = copy.deepcopy(doc)
    drift_doc["toolchains"].append({"name": "pytest", "python_package": "pytest", "version_pin": "==0.0.1"})
    with pytest.raises(SystemExit) as e_drift:
        psa.validate_manifest(drift_doc, check_env=True, strict_env=True)
    assert e_drift.value.code == 4
