"""Tests for tools/cumesh_preflight.py (T125 / Sprint 81)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "cumesh_preflight.py"

PATCHED_SDC = """
#include <cstdint>
#include <limits>
__device__ float sample_udf(const float* udf, uint32_t idx) {
    if (idx == 0xffffffffu || idx == std::numeric_limits<uint32_t>::max()) {
        return 1.0f;
    }
    return udf[idx];
}
"""

UNPATCHED_SDC = """
#include <cstdint>
__device__ float sample_udf(const float* udf, uint32_t idx) {
    return udf[idx];
}
"""

PATCHED_DTYPES = """
struct Vec3f {
    float x, y, z;
    __host__ __device__ Vec3f() : x(0.f), y(0.f), z(0.f) {}
    __host__ __device__ Vec3f(float a, float b, float c) : x(a), y(b), z(c) {}
};
"""

UNPATCHED_DTYPES = """
struct Vec3f {
    float x, y, z;
    Vec3f() : x(0.f), y(0.f), z(0.f) {}
};
"""

PATCHED_CLEAN_UP = """
void clean_mesh() {}
"""

PATCHED_IO = """
void CuMesh::init() {
    clear_cache();
}
"""

PATCHED_CUMESH = """
void CuMesh::clear_cache() {
    num_conn_comps = 0;
    num_bound_loops = 0;
}
"""

PATCHED_REMESH = """
def remesh(verts, q):
    hashmap_vert = {}
    distances_vert = None
    hashmap_vox = {}
    n2 = (q[:, 4] - q[:, 3]) + (q[:, 5] - q[:, 3])
    del hashmap_vert, distances_vert, hashmap_vox
    return n2
"""

UNPATCHED_REMESH_NORMALS = """
def remesh(verts, q):
    hashmap_vert = {}
    distances_vert = None
    hashmap_vox = {}
    n2 = (q[:, 2] - q[:, 1]) + (q[:, 3] - q[:, 1])
    del hashmap_vert, distances_vert, hashmap_vox
    return n2
"""


def _write_tree(
    root: Path,
    sdc: str = PATCHED_SDC,
    dtypes: str = PATCHED_DTYPES,
    clean_up: str = PATCHED_CLEAN_UP,
    io_src: str = PATCHED_IO,
    cumesh_src: str = PATCHED_CUMESH,
    remesh_src: str = PATCHED_REMESH,
) -> Path:
    files = {
        root / "src" / "remesh" / "simple_dual_contour.cu": sdc,
        root / "src" / "dtypes.cuh": dtypes,
        root / "src" / "clean_up.cu": clean_up,
        root / "src" / "io.cu": io_src,
        root / "src" / "cumesh.cu": cumesh_src,
        root / "cumesh" / "remeshing.py": remesh_src,
    }
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL_PATH), *args],
        check=False,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=120
    )


def test_patched_tree_passes_and_writes_json(tmp_path: Path) -> None:
    tree = _write_tree(tmp_path / "cumesh_ok")
    out_json = tmp_path / "report.json"
    proc = _run_cli("--source-dir", str(tree), "--json-out", str(out_json))
    if proc.returncode != 0:
        raise ValueError(f"expected exit 0, got {proc.returncode}: {proc.stderr}")
    data = json.loads(out_json.read_text(encoding="utf-8"))
    if not data["ok"] or data["failed_checks"]:
        raise ValueError(f"unexpected report: {data}")
    if len(data["checks"]) != 5:
        raise ValueError(f"expected 5 checks, got {len(data['checks'])}")


def test_unpatched_sdc_fails_andon(tmp_path: Path) -> None:
    tree = _write_tree(tmp_path / "cumesh_bad_sdc", sdc=UNPATCHED_SDC)
    proc = _run_cli("--source-dir", str(tree))
    if proc.returncode != 1:
        raise ValueError(f"expected exit 1, got {proc.returncode}")
    if "ANDON:" not in proc.stderr or "PR_39_OOB_UDF_GUARD" not in proc.stderr:
        raise ValueError(f"expected ANDON + PR_39_OOB_UDF_GUARD in stderr: {proc.stderr}")


def test_unpatched_dtypes_fails(tmp_path: Path) -> None:
    tree = _write_tree(tmp_path / "cumesh_bad_dtypes", dtypes=UNPATCHED_DTYPES)
    proc = _run_cli("--source-dir", str(tree))
    if proc.returncode != 1:
        raise ValueError(f"expected exit 1, got {proc.returncode}")
    if "PR_41_HOST_DEVICE_VEC3F" not in proc.stderr:
        raise ValueError(f"expected PR_41_HOST_DEVICE_VEC3F in stderr: {proc.stderr}")


def test_remeshing_py_bad_normals_fails(tmp_path: Path) -> None:
    bad_file = tmp_path / "remeshing.py"
    bad_file.write_text(UNPATCHED_REMESH_NORMALS, encoding="utf-8")
    out_json = tmp_path / "remesh_report.json"
    proc = _run_cli("--remeshing-py", str(bad_file), "--json-out", str(out_json))
    if proc.returncode != 1:
        raise ValueError(f"expected exit 1, got {proc.returncode}")
    if "ANDON:" not in proc.stderr or "PR_46_QUAD_SPLIT_NORMALS" not in proc.stderr:
        raise ValueError(f"expected PR_46_QUAD_SPLIT_NORMALS in stderr: {proc.stderr}")
    data = json.loads(out_json.read_text(encoding="utf-8"))
    if data["ok"] or "PR_46_QUAD_SPLIT_NORMALS" not in data["failed_checks"]:
        raise ValueError(f"unexpected report: {data}")
