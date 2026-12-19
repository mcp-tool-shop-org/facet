"""Local driver for MIT VAST-AI/UniRig auto-rigging (no bpy/open3d/lightning at import).

Runs UniRig in two stages (skeleton -> skin) inside the isolated unirig-env Python
interpreter with Windows RTX 5090 invariants encoded in a generated bootstrap script:
  1. DLL load-order guard: import bpy before open3d or lightning.
  2. Attention backend rewrite: recursively rewrite flash_attention_2 to sdpa.
  3. Scoped checkpoint allowlist: accept only .ckpt/.safetensors/.pt files under
     models--VAST-AI--UniRig or the configured --unirig-repo directory.

  python tools/unirig_local.py --glb in.glb --out rigged.glb
                               [--unirig-repo PATH] [--unirig-python PATH]
                               [--seed 42] [--require-same-shape]
                               [--convention {raw,mixamo,armature}]
                               [--dry-run] [--json-out receipt.json]
"""
import argparse
import json
import math
import os
import posixpath
import struct
import subprocess
import sys
import tempfile

DEFAULT_UNIRIG_REPO = "E:/AI-Models/UniRig"
DEFAULT_UNIRIG_PYTHON = "E:/AI-Models/unirig-env/Scripts/python.exe"
ENV_UNIRIG_REPO = "FACET_UNIRIG_REPO"
ENV_UNIRIG_PYTHON = "FACET_UNIRIG_PYTHON"

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

TRUSTED_CKPT_EXTS = (".ckpt", ".safetensors", ".pt")
TRUSTED_HUB_MARKER = "models--VAST-AI--UniRig"
SHAPE_BBOX_TOL = 1e-4

_COMPONENT_SIZE = {
    5120: 1,
    5121: 1,
    5122: 2,
    5123: 2,
    5125: 4,
    5126: 4,
}
_TYPE_COUNT = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


def rewrite_attn_to_sdpa(cfg):
    """Recursively rewrite flash_attention_2 settings in nested dicts/lists to sdpa."""
    if isinstance(cfg, dict):
        out = {}
        for key, val in cfg.items():
            out[key] = rewrite_attn_to_sdpa(val)
        return out
    if isinstance(cfg, list):
        return [rewrite_attn_to_sdpa(item) for item in cfg]
    if isinstance(cfg, tuple):
        return tuple(rewrite_attn_to_sdpa(item) for item in cfg)
    if isinstance(cfg, str) and cfg == "flash_attention_2":
        return "sdpa"
    return cfg


def _normalize_slash(path_str):
    return path_str.replace("\\", "/")


def _has_traversal_segment(path_str):
    parts = _normalize_slash(path_str).split("/")
    return any(p == ".." for p in parts)


def _is_under_prefix(norm_path, norm_prefix):
    p = norm_path.rstrip("/").lower()
    base = norm_prefix.rstrip("/").lower()
    if not base:
        return False
    return p == base or p.startswith(base + "/")


def is_trusted_unirig_checkpoint(path_str, unirig_repo=None):
    """Return True only for .ckpt/.safetensors/.pt under allowed UniRig locations.

    Accepts paths containing the models--VAST-AI--UniRig cache directory segment
    or paths rooted inside unirig_repo. Rejects traversal segments (..), untrusted
    roots, and disallowed file extensions.
    """
    if not isinstance(path_str, str) or not path_str.strip():
        return False
    if "\x00" in path_str:
        return False
    if _has_traversal_segment(path_str):
        return False

    norm = _normalize_slash(path_str.strip())
    if norm.startswith("//") and not norm.startswith("//?"):
        return False

    ext = posixpath.splitext(norm)[1].lower()
    if ext not in TRUSTED_CKPT_EXTS:
        return False

    # Collapse duplicate slashes without resolving .. (already rejected above)
    cleaned = posixpath.normpath(norm)
    if _has_traversal_segment(cleaned):
        return False
    parts = [p for p in cleaned.split("/") if p]

    # Allow Hugging Face hub cache layout: .../models--VAST-AI--UniRig/.../<file>.<ext>
    for idx, seg in enumerate(parts[:-1]):
        if seg == TRUSTED_HUB_MARKER and idx < len(parts) - 1:
            return True

    if unirig_repo and isinstance(unirig_repo, str) and unirig_repo.strip():
        if not _has_traversal_segment(unirig_repo):
            repo_norm = posixpath.normpath(_normalize_slash(unirig_repo.strip()))
            if _is_under_prefix(cleaned, repo_norm) and cleaned.lower() != repo_norm.lower():
                return True

    return False


def _read_glb_chunks(glb_path):
    if not glb_path or not os.path.isfile(glb_path):
        raise SystemExit("ANDON: missing GLB file at %s" % glb_path)
    try:
        with open(glb_path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise SystemExit("ANDON: failed to read GLB %s: %s" % (glb_path, exc))

    if len(raw) < 12:
        raise SystemExit("ANDON: GLB %s is truncated (< 12 bytes)" % glb_path)

    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise SystemExit("ANDON: GLB %s has invalid magic 0x%08x" % (glb_path, magic))
    if version != GLB_VERSION:
        raise SystemExit("ANDON: GLB %s has unsupported glTF version %d" % (glb_path, version))
    if total_len < 12 or total_len > len(raw):
        raise SystemExit(
            "ANDON: GLB %s header length %d exceeds file size %d"
            % (glb_path, total_len, len(raw))
        )

    offset = 12
    json_obj = None
    bin_bytes = b""
    while offset + 8 <= total_len:
        clen, ctype = struct.unpack_from("<II", raw, offset)
        offset += 8
        if offset + clen > total_len:
            raise SystemExit("ANDON: GLB %s contains truncated chunk" % glb_path)
        payload = raw[offset:offset + clen]
        offset += clen
        if ctype == CHUNK_JSON:
            try:
                json_obj = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise SystemExit("ANDON: GLB %s has invalid JSON chunk: %s" % (glb_path, exc))
        elif ctype == CHUNK_BIN:
            bin_bytes = payload

    if not isinstance(json_obj, dict):
        raise SystemExit("ANDON: GLB %s has no valid JSON chunk" % glb_path)
    return json_obj, bin_bytes


def _accessor_bounds_from_bin(json_obj, bin_bytes, accessor):
    """Read float32 VEC3 min/max directly from BIN chunk when missing on accessor."""
    if accessor.get("componentType") != 5126 or accessor.get("type") != "VEC3":
        return None, None
    count = int(accessor.get("count", 0))
    if count <= 0:
        return None, None
    bv_idx = accessor.get("bufferView")
    buffer_views = json_obj.get("bufferViews", [])
    if bv_idx is None or bv_idx < 0 or bv_idx >= len(buffer_views):
        return None, None
    bv = buffer_views[bv_idx]
    bv_offset = int(bv.get("byteOffset", 0))
    acc_offset = int(accessor.get("byteOffset", 0))
    stride = int(bv.get("byteStride") or 12)
    start = bv_offset + acc_offset
    if stride < 12 or start < 0:
        return None, None
    end_needed = start + (count - 1) * stride + 12
    if end_needed > len(bin_bytes):
        return None, None

    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    for i in range(count):
        x, y, z = struct.unpack_from("<fff", bin_bytes, start + i * stride)
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise SystemExit("ANDON: GLB POSITION accessor contains non-finite vertex")
        if x < lo[0]:
            lo[0] = x
        if y < lo[1]:
            lo[1] = y
        if z < lo[2]:
            lo[2] = z
        if x > hi[0]:
            hi[0] = x
        if y > hi[1]:
            hi[1] = y
        if z > hi[2]:
            hi[2] = z
    return lo, hi


def read_glb_summary(glb_path):
    """Return header validity, POSITION vertex count, and bbox min/max for a GLB."""
    json_obj, bin_bytes = _read_glb_chunks(glb_path)
    accessors = json_obj.get("accessors", [])
    meshes = json_obj.get("meshes", [])

    pos_indices = []
    for mesh in meshes:
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            if "POSITION" in attrs:
                pos_indices.append(int(attrs["POSITION"]))

    if not pos_indices:
        raise SystemExit("ANDON: GLB %s contains no POSITION attribute" % glb_path)

    total_vertices = 0
    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    seen_any_bounds = False

    for idx in pos_indices:
        if idx < 0 or idx >= len(accessors):
            raise SystemExit("ANDON: GLB %s references out-of-range accessor %d" % (glb_path, idx))
        acc = accessors[idx]
        ctype = acc.get("componentType")
        atype = acc.get("type")
        if ctype not in _COMPONENT_SIZE or atype not in _TYPE_COUNT:
            raise SystemExit("ANDON: GLB %s has invalid POSITION accessor format" % glb_path)
        count = int(acc.get("count", 0))
        if count <= 0:
            raise SystemExit("ANDON: GLB %s has empty POSITION accessor" % glb_path)
        total_vertices += count

        acc_min = acc.get("min")
        acc_max = acc.get("max")
        if isinstance(acc_min, list) and len(acc_min) == 3 and isinstance(acc_max, list) and len(acc_max) == 3:
            pmin = [float(v) for v in acc_min]
            pmax = [float(v) for v in acc_max]
        else:
            pmin, pmax = _accessor_bounds_from_bin(json_obj, bin_bytes, acc)
        if pmin is not None and pmax is not None:
            seen_any_bounds = True
            for axis in range(3):
                if pmin[axis] < lo[axis]:
                    lo[axis] = pmin[axis]
                if pmax[axis] > hi[axis]:
                    hi[axis] = pmax[axis]

    if not seen_any_bounds:
        raise SystemExit("ANDON: GLB %s POSITION accessors lack bounds data" % glb_path)

    skins = json_obj.get("skins", [])
    joint_count = sum(len(sk.get("joints", [])) for sk in skins)

    return {
        "valid_header": True,
        "magic": GLB_MAGIC,
        "version": GLB_VERSION,
        "position_vertex_count": total_vertices,
        "bbox_min": lo,
        "bbox_max": hi,
        "skin_count": len(skins),
        "joint_count": joint_count,
    }


def check_same_shape(in_summary, out_summary, tol=SHAPE_BBOX_TOL):
    """Raise SystemExit(ANDON: ...) if vertex counts or bbox bounds diverge."""
    in_v = int(in_summary["position_vertex_count"])
    out_v = int(out_summary["position_vertex_count"])
    if in_v != out_v:
        raise SystemExit(
            "ANDON: --require-same-shape vertex count mismatch (in=%d, out=%d)"
            % (in_v, out_v)
        )
    deltas = []
    for axis in range(3):
        deltas.append(abs(float(in_summary["bbox_min"][axis]) - float(out_summary["bbox_min"][axis])))
        deltas.append(abs(float(in_summary["bbox_max"][axis]) - float(out_summary["bbox_max"][axis])))
    max_delta = max(deltas) if deltas else 0.0
    if max_delta > float(tol):
        raise SystemExit(
            "ANDON: --require-same-shape bbox delta %.6g exceeds tolerance %.6g"
            % (max_delta, float(tol))
        )
    return max_delta


def build_bootstrap_script(stage, in_glb, out_glb, unirig_repo, seed, convention):
    """Generate pure-ASCII bootstrap runner for unirig-env with RTX 5090 invariants."""
    payload = json.dumps({
        "stage": stage,
        "in_glb": in_glb,
        "out_glb": out_glb,
        "unirig_repo": unirig_repo,
        "seed": int(seed),
        "convention": convention,
        "trusted_exts": list(TRUSTED_CKPT_EXTS),
        "trusted_hub_marker": TRUSTED_HUB_MARKER,
    }, ensure_ascii=True)
    lines = [
        "# Auto-generated UniRig local bootstrap script (pure ASCII).",
        "import json",
        "import os",
        "import posixpath",
        "import random",
        "import sys",
        "",
        "CONFIG = json.loads(%r)" % payload,
        "",
        "# Invariant 1: DLL load-order guard (bpy before open3d or lightning).",
        "import bpy  # noqa: F401",
        "import open3d  # noqa: F401",
        "import lightning  # noqa: F401",
        "",
        "# Invariant 2: recursive flash_attention_2 -> sdpa config rewrite.",
        "def rewrite_attn_to_sdpa(cfg):",
        "    if isinstance(cfg, dict):",
        "        return {k: rewrite_attn_to_sdpa(v) for k, v in cfg.items()}",
        "    if isinstance(cfg, list):",
        "        return [rewrite_attn_to_sdpa(v) for v in cfg]",
        "    if isinstance(cfg, str) and cfg == 'flash_attention_2':",
        "        return 'sdpa'",
        "    return cfg",
        "",
        "# Invariant 3: scoped checkpoint allowlist.",
        "def is_trusted_unirig_checkpoint(path_str, unirig_repo=None):",
        "    if not isinstance(path_str, str) or not path_str.strip():",
        "        return False",
        "    norm = path_str.strip().replace('\\\\', '/')",
        "    if any(p == '..' for p in norm.split('/')):",
        "        return False",
        "    ext = posixpath.splitext(norm)[1].lower()",
        "    if ext not in CONFIG['trusted_exts']:",
        "        return False",
        "    parts = [p for p in posixpath.normpath(norm).split('/') if p]",
        "    if CONFIG['trusted_hub_marker'] in parts[:-1]:",
        "        return True",
        "    if unirig_repo:",
        "        rn = posixpath.normpath(unirig_repo.strip().replace('\\\\', '/')).rstrip('/').lower()",
        "        cn = posixpath.normpath(norm).rstrip('/').lower()",
        "        if cn.startswith(rn + '/'):",
        "            return True",
        "    return False",
        "",
        "random.seed(CONFIG['seed'])",
        "repo = CONFIG['unirig_repo']",
        "if repo not in sys.path:",
        "    sys.path.insert(0, repo)",
        "",
        "from src.inference.runner import run_stage  # type: ignore",
        "stage_cfg = rewrite_attn_to_sdpa({",
        "    'stage': CONFIG['stage'],",
        "    'input_glb': CONFIG['in_glb'],",
        "    'output_glb': CONFIG['out_glb'],",
        "    'seed': CONFIG['seed'],",
        "    'convention': CONFIG['convention'],",
        "    'attn_implementation': 'flash_attention_2',",
        "})",
        "run_stage(stage_cfg, check_ckpt=lambda p: is_trusted_unirig_checkpoint(p, repo))",
        "",
    ]
    return "\n".join(lines)


def build_plan(in_glb, out_glb, unirig_repo, unirig_python, seed, convention, require_same_shape, in_summary):
    """Build the structured two-stage execution plan dictionary."""
    rig_anatomy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rig_anatomy.py")
    stages = [
        {"name": "skeleton", "runner": unirig_python, "repo": unirig_repo, "in_glb": in_glb},
        {"name": "skin", "runner": unirig_python, "repo": unirig_repo, "out_glb": out_glb},
    ]
    if convention in ("mixamo", "armature"):
        stages.append({
            "name": "rig_anatomy_rename",
            "convention": convention,
            "script": rig_anatomy_path,
            "script_present": os.path.isfile(rig_anatomy_path),
        })
    if require_same_shape:
        stages.append({
            "name": "require_same_shape",
            "expected_vertex_count": in_summary["position_vertex_count"],
            "bbox_tol": SHAPE_BBOX_TOL,
        })
    return {
        "mode": "dry_run",
        "in_glb": in_glb,
        "out_glb": out_glb,
        "unirig_repo": unirig_repo,
        "unirig_python": unirig_python,
        "seed": int(seed),
        "convention": convention,
        "require_same_shape": bool(require_same_shape),
        "invariants": [
            "dll_load_order_bpy_before_open3d_lightning",
            "attn_backend_rewrite_flash_attention_2_to_sdpa",
            "scoped_checkpoint_allowlist",
        ],
        "input_summary": in_summary,
        "stages": stages,
    }


def _child_env(seed):
    env = dict(os.environ)
    env.pop("OCIO", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONHASHSEED"] = str(int(seed))
    return env


def _write_json(path, data):
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=True)
        fh.write("\n")


def _run_stage(unirig_python, script_path, stage, in_glb, out_glb, unirig_repo, seed, convention):
    cmd = [
        unirig_python,
        script_path,
        "--stage", stage,
        "--in-glb", in_glb,
        "--out-glb", out_glb,
        "--unirig-repo", unirig_repo,
        "--seed", str(int(seed)),
        "--convention", convention,
    ]
    proc = subprocess.run(cmd, env=_child_env(seed), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise SystemExit(
            "ANDON: UniRig stage %s exited with code %d: %s"
            % (stage, proc.returncode, detail[:400])
        )
    return {
        "stage": stage,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "").strip()[:400],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Local driver for MIT VAST-AI/UniRig two-stage auto-rigging."
    )
    ap.add_argument("--glb", required=True, help="Input GLB path")
    ap.add_argument("--out", required=True, help="Output rigged GLB path")
    ap.add_argument(
        "--unirig-repo",
        default=os.environ.get(ENV_UNIRIG_REPO, DEFAULT_UNIRIG_REPO),
        help="Path to local VAST-AI/UniRig checkout (env %s)" % ENV_UNIRIG_REPO,
    )
    ap.add_argument(
        "--unirig-python",
        default=os.environ.get(ENV_UNIRIG_PYTHON, DEFAULT_UNIRIG_PYTHON),
        help="Path to isolated unirig-env python executable (env %s)" % ENV_UNIRIG_PYTHON,
    )
    ap.add_argument("--seed", type=int, default=42, help="Deterministic seed integer")
    ap.add_argument(
        "--require-same-shape",
        action="store_true",
        help="Refuse if output POSITION vertex count or bbox deviates > 1e-4",
    )
    ap.add_argument(
        "--convention",
        choices=("raw", "mixamo", "armature"),
        default="raw",
        help="Optional output joint naming convention",
    )
    ap.add_argument("--dry-run", action="store_true", help="Inspect GLB and emit plan without running UniRig")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt output path")
    args = ap.parse_args(argv)

    in_summary = read_glb_summary(args.glb)
    plan = build_plan(
        in_glb=args.glb,
        out_glb=args.out,
        unirig_repo=args.unirig_repo,
        unirig_python=args.unirig_python,
        seed=args.seed,
        convention=args.convention,
        require_same_shape=args.require_same_shape,
        in_summary=in_summary,
    )

    if args.dry_run:
        if args.json_out:
            _write_json(args.json_out, plan)
        print(
            "UNIRIG DRY-RUN OK: verts=%d convention=%s seed=%d"
            % (in_summary["position_vertex_count"], args.convention, int(args.seed))
        )
        return

    if not os.path.isfile(args.unirig_python):
        raise SystemExit("ANDON: missing --unirig-python executable at %s" % args.unirig_python)
    if not os.path.isdir(args.unirig_repo):
        raise SystemExit("ANDON: missing --unirig-repo directory at %s" % args.unirig_repo)

    out_dir = os.path.dirname(os.path.abspath(args.out)) or "."
    os.makedirs(out_dir, exist_ok=True)

    stage_results = []
    with tempfile.TemporaryDirectory(prefix="facet_unirig_") as tmpdir:
        skel_glb = os.path.join(tmpdir, "skeleton.glb")
        skel_script = os.path.join(tmpdir, "run_skeleton.py")
        skin_script = os.path.join(tmpdir, "run_skin.py")

        with open(skel_script, "w", encoding="utf-8") as fh:
            fh.write(build_bootstrap_script(
                "skeleton", args.glb, skel_glb, args.unirig_repo, args.seed, args.convention
            ))
        with open(skin_script, "w", encoding="utf-8") as fh:
            fh.write(build_bootstrap_script(
                "skin", skel_glb, args.out, args.unirig_repo, args.seed, args.convention
            ))

        stage_results.append(_run_stage(
            args.unirig_python, skel_script, "skeleton", args.glb, skel_glb,
            args.unirig_repo, args.seed, args.convention,
        ))
        stage_results.append(_run_stage(
            args.unirig_python, skin_script, "skin", skel_glb, args.out,
            args.unirig_repo, args.seed, args.convention,
        ))

    if not os.path.isfile(args.out):
        raise SystemExit("ANDON: UniRig skin stage did not produce output GLB at %s" % args.out)

    rig_anatomy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rig_anatomy.py")
    renamed_convention = None
    if args.convention in ("mixamo", "armature") and os.path.isfile(rig_anatomy_path):
        rproc = subprocess.run(
            [sys.executable, rig_anatomy_path, "--glb", args.out, "--out", args.out, "--convention", args.convention],
            env=_child_env(args.seed),
            capture_output=True,
            text=True,
            check=False,
        )
        if rproc.returncode != 0:
            raise SystemExit(
                "ANDON: rig_anatomy rename exited with code %d: %s"
                % (rproc.returncode, (rproc.stderr or rproc.stdout or "").strip()[:400])
            )
        renamed_convention = args.convention

    out_summary = read_glb_summary(args.out)
    bbox_delta = None
    if args.require_same_shape:
        bbox_delta = check_same_shape(in_summary, out_summary, tol=SHAPE_BBOX_TOL)

    receipt = dict(plan)
    receipt["mode"] = "live"
    receipt["stage_results"] = stage_results
    receipt["output_summary"] = out_summary
    receipt["renamed_convention"] = renamed_convention
    receipt["shape_bbox_max_delta"] = bbox_delta
    if args.json_out:
        _write_json(args.json_out, receipt)

    print(
        "UNIRIG OK: in_verts=%d out_verts=%d joints=%d convention=%s"
        % (
            in_summary["position_vertex_count"],
            out_summary["position_vertex_count"],
            out_summary["joint_count"],
            args.convention,
        )
    )


if __name__ == "__main__":
    main()
