#!/usr/bin/env python3
"""Static preflight auditor for CuMesh Blackwell sm_120 / MSVC safety fixes.

Pure Python stdlib (no GPU, no torch, no bpy).
Checks either a full CuMesh source checkout (--source-dir) for all 5 known
spike/corruption fixes or a standalone installed cumesh/remeshing.py file
(--remeshing-py) for the Python-side remeshing checks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CHECK_NAMES = (
    "PR_39_OOB_UDF_GUARD",
    "PR_41_HOST_DEVICE_VEC3F",
    "PR_44_INIT_CLEAR_CACHE",
    "PR_45_REMESH_TEMP_RELEASE",
    "PR_46_QUAD_SPLIT_NORMALS",
)

SOURCE_FILES = {
    "simple_dual_contour": Path("src") / "remesh" / "simple_dual_contour.cu",
    "dtypes": Path("src") / "dtypes.cuh",
    "clean_up": Path("src") / "clean_up.cu",
    "io": Path("src") / "io.cu",
    "cumesh": Path("src") / "cumesh.cu",
    "remeshing": Path("cumesh") / "remeshing.py",
}


def _read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _check_pr39_oob_udf_guard(sdc_text: str | None) -> dict[str, Any]:
    if sdc_text is None:
        return {
            "id": "PR_39_OOB_UDF_GUARD",
            "passed": False,
            "file": str(SOURCE_FILES["simple_dual_contour"]),
            "reason": "missing src/remesh/simple_dual_contour.cu",
        }
    has_sentinel = bool(
        re.search(
            r"0x[fF]{8}|numeric_limits\s*<\s*uint32_t\s*>\s*::\s*max\s*\(\s*\)|UINT32_MAX",
            sdc_text,
        )
    )
    has_bounds_guard = bool(
        re.search(
            r"if\s*\([^)]*(?:0x[fF]{8}|UINT32_MAX|numeric_limits\s*<\s*uint32_t\s*>|idx\s*>=\s*\w+|<\s*0\s*\|\||>=\s*res)",
            sdc_text,
        )
    )
    # Also accept sentinel check appearing before udf[...] indexing.
    udf_pos = sdc_text.find("udf[")
    sentinel_pos = -1
    for pat in (r"0x[fF]{8}", r"numeric_limits\s*<\s*uint32_t\s*>\s*::\s*max\s*\(\s*\)", r"UINT32_MAX"):
        match = re.search(pat, sdc_text)
        if match is not None:
            sentinel_pos = match.start()
            break
    passed = (has_sentinel or has_bounds_guard) and (
        udf_pos == -1 or (sentinel_pos != -1 and sentinel_pos < udf_pos) or has_bounds_guard
    )
    reason = "ok" if passed else "missing uint32 sentinel or bounds guard before udf[idx]"
    return {
        "id": "PR_39_OOB_UDF_GUARD",
        "passed": passed,
        "file": str(SOURCE_FILES["simple_dual_contour"]),
        "reason": reason,
    }


def _check_pr41_host_device_vec3f(
    dtypes_text: str | None,
    clean_up_text: str | None,
) -> dict[str, Any]:
    if dtypes_text is None and clean_up_text is None:
        return {
            "id": "PR_41_HOST_DEVICE_VEC3F",
            "passed": False,
            "file": str(SOURCE_FILES["dtypes"]),
            "reason": "missing src/dtypes.cuh and src/clean_up.cu",
        }
    vec3f_hd = False
    if dtypes_text is not None:
        # Look for Vec3f struct/class block carrying __host__ __device__ on a constructor.
        vec3f_match = re.search(r"(?:struct|class)\s+Vec3f\b[\s\S]{0,1200}", dtypes_text)
        if vec3f_match is not None:
            block = vec3f_match.group(0)
            if re.search(r"__host__\s+__device__\s+(?:inline\s+)?Vec3f\s*\(", block):
                vec3f_hd = True
    midpoint_kernel = False
    if clean_up_text is not None:
        if re.search(r"midpoint", clean_up_text, re.IGNORECASE) and re.search(
            r"zero|0\.0f|0\.f", clean_up_text, re.IGNORECASE
        ):
            midpoint_kernel = True
    passed = vec3f_hd or midpoint_kernel
    reason = (
        "ok"
        if passed
        else "missing __host__ __device__ on Vec3f constructor in dtypes.cuh and no zero-init midpoint kernel in clean_up.cu"
    )
    return {
        "id": "PR_41_HOST_DEVICE_VEC3F",
        "passed": passed,
        "file": str(SOURCE_FILES["dtypes"]),
        "reason": reason,
    }


def _check_pr44_init_clear_cache(
    io_text: str | None,
    cumesh_text: str | None,
) -> dict[str, Any]:
    if io_text is None or cumesh_text is None:
        missing = []
        if io_text is None:
            missing.append(str(SOURCE_FILES["io"]))
        if cumesh_text is None:
            missing.append(str(SOURCE_FILES["cumesh"]))
        return {
            "id": "PR_44_INIT_CLEAR_CACHE",
            "passed": False,
            "file": ", ".join(missing),
            "reason": f"missing required file(s): {', '.join(missing)}",
        }
    init_match = re.search(r"CuMesh::init\s*\([^)]*\)\s*\{[\s\S]{0,1500}", io_text)
    has_clear_cache = init_match is not None and "clear_cache()" in init_match.group(0)
    has_conn_reset = bool(re.search(r"num_conn_comps\s*=\s*(?:0|-1)", cumesh_text))
    has_loop_reset = bool(re.search(r"num_bound_loops\s*=\s*(?:0|-1)", cumesh_text))
    passed = has_clear_cache and has_conn_reset and has_loop_reset
    problems = []
    if not has_clear_cache:
        problems.append("CuMesh::init missing clear_cache()")
    if not has_conn_reset:
        problems.append("cumesh.cu missing num_conn_comps reset")
    if not has_loop_reset:
        problems.append("cumesh.cu missing num_bound_loops reset")
    return {
        "id": "PR_44_INIT_CLEAR_CACHE",
        "passed": passed,
        "file": f"{SOURCE_FILES['io']}, {SOURCE_FILES['cumesh']}",
        "reason": "ok" if passed else "; ".join(problems),
    }


def _check_pr45_remesh_temp_release(remesh_text: str | None, file_label: str) -> dict[str, Any]:
    if remesh_text is None:
        return {
            "id": "PR_45_REMESH_TEMP_RELEASE",
            "passed": False,
            "file": file_label,
            "reason": f"missing {file_label}",
        }
    required_names = ("hashmap_vert", "distances_vert", "hashmap_vox")
    missing = [
        name
        for name in required_names
        if not re.search(rf"\bdel\b[^\n]*\b{name}\b", remesh_text)
    ]
    passed = len(missing) == 0
    return {
        "id": "PR_45_REMESH_TEMP_RELEASE",
        "passed": passed,
        "file": file_label,
        "reason": "ok" if passed else f"missing del release for: {', '.join(missing)}",
    }


def _check_pr46_quad_split_normals(remesh_text: str | None, file_label: str) -> dict[str, Any]:
    if remesh_text is None:
        return {
            "id": "PR_46_QUAD_SPLIT_NORMALS",
            "passed": False,
            "file": file_label,
            "reason": f"missing {file_label}",
        }
    has_4_minus_3 = bool(re.search(r"\[\s*:\s*,\s*4\s*\]\s*\]?\s*-\s*[^\n]*\[\s*:\s*,\s*3\s*\]", remesh_text))
    has_5_minus_3 = bool(re.search(r"\[\s*:\s*,\s*5\s*\]\s*\]?\s*-\s*[^\n]*\[\s*:\s*,\s*3\s*\]", remesh_text))
    has_bad_bug = bool(
        re.search(r"\[\s*:\s*,\s*2\s*\]\s*\]?\s*-\s*[^\n]*\[\s*:\s*,\s*1\s*\]", remesh_text)
        and re.search(r"\[\s*:\s*,\s*3\s*\]\s*\]?\s*-\s*[^\n]*\[\s*:\s*,\s*1\s*\]", remesh_text)
    )
    passed = has_4_minus_3 and has_5_minus_3 and not has_bad_bug
    if has_bad_bug:
        reason = "second-triangle normal still references columns (1, 2, 3) instead of (3, 4, 5)"
    elif not (has_4_minus_3 and has_5_minus_3):
        reason = "missing second-triangle normal differences [:, 4] - [:, 3] and [:, 5] - [:, 3]"
    else:
        reason = "ok"
    return {
        "id": "PR_46_QUAD_SPLIT_NORMALS",
        "passed": passed,
        "file": file_label,
        "reason": reason,
    }


def audit_source_dir(source_dir: Path) -> dict[str, Any]:
    """Run all 5 static preflight checks on a CuMesh source checkout."""
    sdc = _read_text(source_dir / SOURCE_FILES["simple_dual_contour"])
    dtypes = _read_text(source_dir / SOURCE_FILES["dtypes"])
    clean_up = _read_text(source_dir / SOURCE_FILES["clean_up"])
    io_src = _read_text(source_dir / SOURCE_FILES["io"])
    cumesh_src = _read_text(source_dir / SOURCE_FILES["cumesh"])
    remesh_src = _read_text(source_dir / SOURCE_FILES["remeshing"])

    checks = [
        _check_pr39_oob_udf_guard(sdc),
        _check_pr41_host_device_vec3f(dtypes, clean_up),
        _check_pr44_init_clear_cache(io_src, cumesh_src),
        _check_pr45_remesh_temp_release(remesh_src, str(SOURCE_FILES["remeshing"])),
        _check_pr46_quad_split_normals(remesh_src, str(SOURCE_FILES["remeshing"])),
    ]
    failed = [c["id"] for c in checks if not c["passed"]]
    return {
        "tool": "cumesh_preflight",
        "mode": "source_dir",
        "target": str(source_dir),
        "ok": len(failed) == 0,
        "checks": checks,
        "failed_checks": failed,
    }


def audit_remeshing_file(remeshing_path: Path) -> dict[str, Any]:
    """Run checks 4 and 5 directly on an installed cumesh/remeshing.py file."""
    remesh_src = _read_text(remeshing_path)
    label = str(remeshing_path)
    checks = [
        _check_pr45_remesh_temp_release(remesh_src, label),
        _check_pr46_quad_split_normals(remesh_src, label),
    ]
    failed = [c["id"] for c in checks if not c["passed"]]
    return {
        "tool": "cumesh_preflight",
        "mode": "remeshing_py",
        "target": label,
        "ok": len(failed) == 0,
        "checks": checks,
        "failed_checks": failed,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Static preflight auditor for CuMesh Blackwell sm_120 / MSVC fixes."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--source-dir", type=Path, help="Path to CuMesh source checkout")
    target.add_argument(
        "--remeshing-py",
        type=Path,
        help="Path to installed cumesh/remeshing.py (runs checks 4 and 5 only)",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report path")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.source_dir is not None:
        if not args.source_dir.is_dir():
            sys.stderr.write(f"ANDON: source directory not found: {args.source_dir}\n")
            return 1
        report = audit_source_dir(args.source_dir)
    else:
        if not args.remeshing_py.is_file():
            sys.stderr.write(f"ANDON: remeshing file not found: {args.remeshing_py}\n")
            return 1
        report = audit_remeshing_file(args.remeshing_py)

    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)

    if not report["ok"]:
        sys.stderr.write(
            f"ANDON: CuMesh preflight failed checks: {', '.join(report['failed_checks'])}\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
