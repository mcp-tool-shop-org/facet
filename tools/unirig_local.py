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
STUDIO_HF_CACHE_ROOTS = (
    "C:/AI-Models/hf-cache-hot",
    "C:/AI-Models/hf-cache-hot/hub",
    "E:/AI-Models/hf-cache",
    "E:/AI-Models/hf-cache/hub",
    "E:/AI-Models/hf-cache-hot",
    "E:/AI-Models/hf-cache-hot/hub",
)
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


def _trusted_hf_hub_roots(extra_roots=None):
    """Return trusted Hugging Face hub cache root directories."""
    roots = []
    for env_key in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        val = os.environ.get(env_key, "").strip()
        if val:
            roots.append(val)
    hf_home = os.environ.get("HF_HOME", "").strip()
    if hf_home:
        roots.append(os.path.join(hf_home, "hub"))
        roots.append(hf_home)
    home = os.path.expanduser("~")
    if home and home != "~":
        roots.append(os.path.join(home, ".cache", "huggingface", "hub"))
    roots.extend(STUDIO_HF_CACHE_ROOTS)
    if extra_roots:
        if isinstance(extra_roots, str):
            roots.append(extra_roots)
        else:
            roots.extend(extra_roots)
    out = []
    seen = set()
    for r in roots:
        if not isinstance(r, str) or not r.strip() or _has_traversal_segment(r):
            continue
        raw = posixpath.normpath(_normalize_slash(r.strip())).rstrip("/")
        try:
            cand = os.path.realpath(raw).replace("\\", "/").rstrip("/")
        except (OSError, ValueError):
            continue
        key = cand.lower()
        if cand and key not in seen:
            seen.add(key)
            out.append(cand)
    return out


def _is_under_trusted_hf_snapshot(cand_norm, hub_roots):
    """Require <hub_root>/models--VAST-AI--UniRig/(snapshots/<rev>/<file>|blobs/<blob>)."""
    cand_low = cand_norm.rstrip("/").lower()
    marker_low = TRUSTED_HUB_MARKER.lower()
    for root in hub_roots:
        prefix = root.rstrip("/").lower() + "/" + marker_low + "/"
        if cand_low.startswith(prefix):
            rel = cand_low[len(prefix):]
            rel_parts = [p for p in rel.split("/") if p]
            if len(rel_parts) >= 3 and rel_parts[0] == "snapshots" and rel_parts[1]:
                return True
            if len(rel_parts) >= 2 and rel_parts[0] == "blobs" and rel_parts[1]:
                return True
    return False


def is_trusted_unirig_checkpoint(
    path_str, unirig_repo=None, model_dir=None, trusted_cache_roots=None
):
    """Return True only for .ckpt/.safetensors/.pt under allowed UniRig locations.

    Accepts paths whose resolved real path sits under a trusted Hugging Face hub
    cache root at <hub_root>/models--VAST-AI--UniRig/snapshots/<rev>/... or
    blobs/<blob>, or rooted inside unirig_repo or model_dir. Rejects traversal
    segments (..), symlink/junction escapes, untrusted roots, and disallowed
    file extensions.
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
    try:
        resolved = os.path.realpath(cleaned).replace("\\", "/")
    except (OSError, ValueError):
        return False
    if not resolved or _has_traversal_segment(resolved):
        return False

    hub_roots = _trusted_hf_hub_roots(trusted_cache_roots)
    if _is_under_trusted_hf_snapshot(resolved, hub_roots):
        return True
    for root in (unirig_repo, model_dir):
        if root and isinstance(root, str) and root.strip():
            if not _has_traversal_segment(root):
                repo_norm = posixpath.normpath(_normalize_slash(root.strip()))
                try:
                    repo_res = os.path.realpath(repo_norm).replace("\\", "/")
                except (OSError, ValueError):
                    continue
                if _is_under_prefix(resolved, repo_res) and resolved.lower() != repo_res.lower():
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


_BOOTSTRAP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_unirig_bootstrap.py")


def build_bootstrap_script(*_unused_args, **_unused_kwargs):
    """Return pure-ASCII bootstrap source from tools/_unirig_bootstrap.py."""
    with open(_BOOTSTRAP_FILE, "r", encoding="utf-8") as fh:
        return fh.read()


def build_plan(in_glb, out_glb, unirig_repo, unirig_python, rng_index, convention, require_same_shape, in_summary):
    """Build the structured two-stage execution plan wrapping the 4-stage UniRig CLI."""
    rig_anatomy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rig_anatomy.py")
    stages = [
        {
            "name": "skeleton",
            "runner": unirig_python,
            "repo": unirig_repo,
            "in_glb": in_glb,
            "cli_stages": ["src.data.extract", "run.py:skeleton"],
        },
        {
            "name": "skin",
            "runner": unirig_python,
            "repo": unirig_repo,
            "out_glb": out_glb,
            "cli_stages": ["run.py:skin", "src.inference.merge"],
        },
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
        "rng_index": int(rng_index),
        "convention": convention,
        "require_same_shape": bool(require_same_shape),
        "invariants": [
            "dll_load_order_bpy_before_open3d_lightning",
            "attn_backend_rewrite_flash_attention_2_to_sdpa",
            "scoped_checkpoint_allowlist",
            "ar_writer_npz_emit",
            "child_bootstrapper_isolation",
        ],
        "input_summary": in_summary,
        "stages": stages,
    }


def _child_env(rng_index):
    env = dict(os.environ)
    env.pop("OCIO", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONHASHSEED"] = str(int(rng_index))
    return env


def _write_json(path, data):
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=True)
        fh.write("\n")


def _run_stage(
    unirig_python,
    script_path,
    stage,
    in_glb,
    out_glb,
    unirig_repo,
    rng_index,
    convention,
    orig_glb=None,
    cache_dir=None,
    faces=50000,
    model_dir=None,
):
    cmd = [
        unirig_python,
        script_path,
        "--stage", stage,
        "--in-glb", in_glb,
        "--out-glb", out_glb,
        "--unirig-repo", unirig_repo,
        "--rng-index", str(int(rng_index)),
        "--convention", convention,
        "--faces", str(int(faces)),
    ]
    if orig_glb:
        cmd.extend(["--orig-glb", orig_glb])
    if cache_dir:
        cmd.extend(["--cache-dir", cache_dir])
    if model_dir:
        cmd.extend(["--model-dir", model_dir])
    proc = subprocess.run(cmd, env=_child_env(rng_index), capture_output=True, text=True, check=False)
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
        description="Local driver for MIT VAST-AI/UniRig 4-stage auto-rigging."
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
    ap.add_argument("--model-dir", default=None, help="Optional extra trusted checkpoint directory")
    ap.add_argument("--faces", type=int, default=50000, help="Target face count for extract stage")
    ap.add_argument("--seed", dest="rng_index", type=int, default=42, help="Deterministic RNG index")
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
        rng_index=args.rng_index,
        convention=args.convention,
        require_same_shape=args.require_same_shape,
        in_summary=in_summary,
    )

    if args.dry_run:
        if args.json_out:
            _write_json(args.json_out, plan)
        print(
            "UNIRIG DRY-RUN OK: verts=%d convention=%s rng=%d"
            % (in_summary["position_vertex_count"], args.convention, int(args.rng_index))
        )
        return

    if not os.path.isfile(args.unirig_python):
        raise SystemExit("ANDON: missing --unirig-python executable at %s" % args.unirig_python)
    if not os.path.isdir(args.unirig_repo):
        raise SystemExit("ANDON: missing --unirig-repo directory at %s" % args.unirig_repo)
    if not os.path.isfile(_BOOTSTRAP_FILE):
        raise SystemExit("ANDON: missing UniRig bootstrapper at %s" % _BOOTSTRAP_FILE)

    out_dir = os.path.dirname(os.path.abspath(args.out)) or "."
    os.makedirs(out_dir, exist_ok=True)

    stage_results = []
    with tempfile.TemporaryDirectory(prefix="facet_unirig_") as tmpdir:
        skel_glb = os.path.join(tmpdir, "skeleton.glb")
        cache_dir = os.path.join(tmpdir, "cache")
        os.makedirs(cache_dir, exist_ok=True)

        stage_results.append(_run_stage(
            args.unirig_python,
            _BOOTSTRAP_FILE,
            "skeleton",
            args.glb,
            skel_glb,
            args.unirig_repo,
            args.rng_index,
            args.convention,
            orig_glb=args.glb,
            cache_dir=cache_dir,
            faces=args.faces,
            model_dir=args.model_dir,
        ))
        stage_results.append(_run_stage(
            args.unirig_python,
            _BOOTSTRAP_FILE,
            "skin",
            skel_glb,
            args.out,
            args.unirig_repo,
            args.rng_index,
            args.convention,
            orig_glb=args.glb,
            cache_dir=cache_dir,
            faces=args.faces,
            model_dir=args.model_dir,
        ))

    if not os.path.isfile(args.out):
        raise SystemExit("ANDON: UniRig skin stage did not produce output GLB at %s" % args.out)

    rig_anatomy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rig_anatomy.py")
    renamed_convention = None
    if args.convention in ("mixamo", "armature") and os.path.isfile(rig_anatomy_path):
        rproc = subprocess.run(
            [sys.executable, rig_anatomy_path, "--glb", args.out, "--out", args.out, "--convention", args.convention],
            env=_child_env(args.rng_index),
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
