"""Child-process bootstrapper for the 4-stage MIT VAST-AI/UniRig CLI.

Enforces Windows RTX 5090 invariants inside each isolated child interpreter before
importing open3d, lightning, torch, or UniRig modules:
  1. DLL load-order guard: import bpy before open3d and lightning.
  2. Attention backend rewrite: recursively rewrite flash_attention_2 to sdpa and
     patch AutoModelForCausalLM.from_config.
  3. Scoped torch.load allowlist: allow weights_only=False only for checkpoint files
     whose resolved POSIX path sits under <trusted_hf_hub_root>/models--VAST-AI--UniRig/snapshots/<rev>/...,
     --unirig-repo, or --model-dir (rejecting traversal segments and disallowed extensions).
  4. ARWriter patch: force user_mode=False and output_dir=None so skeleton inference
     emits predict_skeleton.npz beside raw_data.npz.

Pure ASCII; no bare assert statements for runtime gates.
"""

import argparse
import os
import posixpath
import random
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

TRUSTED_EXTS = (".ckpt", ".safetensors", ".pt")
TRUSTED_HUB_MARKER = "models--VAST-AI--UniRig"
STUDIO_HF_CACHE_ROOTS = (
    "C:/AI-Models/hf-cache-hot",
    "C:/AI-Models/hf-cache-hot/hub",
    "E:/AI-Models/hf-cache",
    "E:/AI-Models/hf-cache/hub",
    "E:/AI-Models/hf-cache-hot",
    "E:/AI-Models/hf-cache-hot/hub",
)


def rewrite_attn_to_sdpa(cfg):
    """Recursively rewrite flash_attention_2 values in nested dicts/lists to sdpa."""
    if isinstance(cfg, dict):
        return {k: rewrite_attn_to_sdpa(v) for k, v in cfg.items()}
    if isinstance(cfg, list):
        return [rewrite_attn_to_sdpa(v) for v in cfg]
    if isinstance(cfg, tuple):
        return tuple(rewrite_attn_to_sdpa(v) for v in cfg)
    if isinstance(cfg, str) and cfg == "flash_attention_2":
        return "sdpa"
    return cfg


def _has_traversal(path_str):
    parts = path_str.replace("\\", "/").split("/")
    return any(p == ".." for p in parts)


def _normalize_posix(path_str):
    raw = str(path_str).strip().replace("\\", "/")
    try:
        resolved = os.path.realpath(raw).replace("\\", "/")
        if resolved:
            return resolved
    except (OSError, ValueError):
        pass
    return posixpath.normpath(raw)


def _is_under_root(candidate_norm, root_str):
    if not root_str or not isinstance(root_str, str) or not root_str.strip():
        return False
    if _has_traversal(root_str):
        return False
    root_norm = _normalize_posix(root_str).rstrip("/").lower()
    cand_low = candidate_norm.rstrip("/").lower()
    return bool(root_norm) and cand_low.startswith(root_norm + "/")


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
    try:
        roots.append(str(Path.home() / ".cache" / "huggingface" / "hub"))
    except (OSError, RuntimeError):
        pass
    roots.extend(STUDIO_HF_CACHE_ROOTS)
    if extra_roots:
        if isinstance(extra_roots, str):
            roots.append(extra_roots)
        else:
            roots.extend(extra_roots)
    out = []
    seen = set()
    for r in roots:
        if not isinstance(r, str) or not r.strip() or _has_traversal(r):
            continue
        raw = posixpath.normpath(r.strip().replace("\\", "/")).rstrip("/")
        cand = _normalize_posix(raw).rstrip("/")
        key = cand.lower()
        if cand and key not in seen:
            seen.add(key)
            out.append(cand)
    return out


def _is_under_trusted_hf_snapshot(candidate_norm, hub_roots):
    """Require <hub_root>/models--VAST-AI--UniRig/(snapshots/<rev>/<file>|blobs/<blob>)."""
    cand_low = candidate_norm.rstrip("/").lower()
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
    """Return True only for checkpoint files whose real path sits under allowed UniRig roots."""
    if not isinstance(path_str, str) or not path_str.strip():
        return False
    if "\x00" in path_str:
        return False
    if _has_traversal(path_str):
        return False

    norm_raw = path_str.strip().replace("\\", "/")
    if norm_raw.startswith("//") and not norm_raw.startswith("//?"):
        return False

    ext = posixpath.splitext(norm_raw)[1].lower()
    if ext not in TRUSTED_EXTS:
        return False

    cleaned = posixpath.normpath(norm_raw)
    if _has_traversal(cleaned):
        return False
    try:
        resolved = os.path.realpath(cleaned).replace("\\", "/")
    except (OSError, ValueError):
        return False
    if not resolved or _has_traversal(resolved):
        return False

    hub_roots = _trusted_hf_hub_roots(trusted_cache_roots)
    if _is_under_trusted_hf_snapshot(resolved, hub_roots):
        return True
    if _is_under_root(resolved, unirig_repo):
        return True
    if _is_under_root(resolved, model_dir):
        return True
    return False


def _install_runtime_hooks(unirig_repo, model_dir=None):
    """Apply Windows DLL order, torch.load allowlist, SDPA rewrite, and ARWriter hook."""
    # Invariant 1: DLL load-order guard (bpy before open3d and lightning).
    import bpy  # noqa: F401
    import open3d  # noqa: F401
    import lightning  # noqa: F401

    if unirig_repo not in sys.path:
        sys.path.insert(0, unirig_repo)

    # Invariant 3: scoped weights_only=False allowlist for trusted UniRig checkpoints.
    import torch

    orig_torch_load = torch.load

    def _scoped_torch_load(f, *args, **kwargs):
        raw_name = getattr(f, "name", f)
        f_str = str(raw_name)
        if kwargs.get("weights_only") is not False and is_trusted_unirig_checkpoint(
            f_str, unirig_repo=unirig_repo, model_dir=model_dir
        ):
            kwargs["weights_only"] = False
        return orig_torch_load(f, *args, **kwargs)

    torch.load = _scoped_torch_load

    # Invariant 2: rewrite flash_attention_2 -> sdpa inside AutoModelForCausalLM.from_config.
    try:
        import transformers

        orig_from_config = transformers.AutoModelForCausalLM.from_config

        def _sdpa_from_config(config, **kwargs):
            if getattr(config, "_attn_implementation", None) == "flash_attention_2":
                config._attn_implementation = "sdpa"
            if getattr(config, "attn_implementation", None) == "flash_attention_2":
                config.attn_implementation = "sdpa"
            if kwargs.get("attn_implementation") == "flash_attention_2":
                kwargs["attn_implementation"] = "sdpa"
            return orig_from_config(config, **kwargs)

        transformers.AutoModelForCausalLM.from_config = _sdpa_from_config
    except ImportError:
        pass

    # Invariant 4: keep ARWriter emitting predict_skeleton.npz beside raw_data.npz.
    try:
        from src.system.ar import ARWriter

        orig_ar_init = ARWriter.__init__

        def _ar_init_with_npz(self, *args, **kwargs):
            orig_ar_init(self, *args, **kwargs)
            self.user_mode = False
            self.output_dir = None

        ARWriter.__init__ = _ar_init_with_npz
    except ImportError:
        pass


def _run_child_stage(unirig_repo, model_dir, exec_kind, exec_target, target_args):
    """Run one real VAST-AI/UniRig CLI stage in a fresh isolated child interpreter."""
    cmd = [
        sys.executable,
        os.path.abspath(__file__),
        "--exec-kind",
        exec_kind,
        "--exec-target",
        exec_target,
        "--unirig-repo",
        unirig_repo,
    ]
    if model_dir:
        cmd.extend(["--model-dir", model_dir])
    cmd.append("--")
    cmd.extend(target_args)
    env = dict(os.environ)
    env.pop("OCIO", None)
    env.setdefault("PYTHONUTF8", "1")
    proc = subprocess.run(cmd, env=env, check=False)
    if proc.returncode != 0:
        raise SystemExit(
            "ANDON: UniRig child %s:%s failed with exit %d"
            % (exec_kind, exec_target, proc.returncode)
        )


def _run_high_level_stage(ns):
    """Dispatch high-level skeleton (extract+skeleton) or skin (skin+merge) stages."""
    unirig_repo = os.path.abspath(ns.unirig_repo)
    model_dir = os.path.abspath(ns.model_dir) if ns.model_dir else None
    cache_dir = Path(ns.cache_dir).resolve() if ns.cache_dir else Path(ns.out_glb).resolve().parent
    cache_dir.mkdir(parents=True, exist_ok=True)
    orig_glb = Path(ns.orig_glb or ns.in_glb).resolve()
    stem = orig_glb.stem
    work_glb = cache_dir / (stem + ".glb")
    if not work_glb.is_file():
        shutil.copy2(str(orig_glb), str(work_glb))
    stem_dir = cache_dir / stem
    stem_dir.mkdir(parents=True, exist_ok=True)

    if ns.stage == "skeleton":
        _run_child_stage(
            unirig_repo,
            model_dir,
            "module",
            "src.data.extract",
            [
                "--config=configs/data/quick_inference.yaml",
                "--require_suffix=obj,fbx,FBX,dae,glb,gltf,vrm",
                "--force_override=true",
                "--num_runs=1",
                "--id=0",
                "--time=2026_12_19_00_00_00",
                "--faces_target_count=%d" % int(ns.faces),
                "--input=%s" % str(work_glb),
                "--output_dir=%s" % str(cache_dir),
            ],
        )
        skel_fbx = stem_dir / "skeleton.fbx"
        pred_npz = stem_dir / "predict_skeleton.npz"
        if pred_npz.is_file():
            pred_npz.unlink()
        root_npz = cache_dir / "predict_skeleton.npz"
        pre_root_mtime = root_npz.stat().st_mtime_ns if root_npz.is_file() else None
        start_ns = time.time_ns()
        _run_child_stage(
            unirig_repo,
            model_dir,
            "script",
            "run.py",
            [
                "--task=configs/task/quick_inference_skeleton_articulationxl_ar_256.yaml",
                "--seed=%d" % int(ns.rng_index),
                "--input=%s" % str(work_glb),
                "--output=%s" % str(skel_fbx),
                "--npz_dir=%s" % str(cache_dir),
            ],
        )
        if not pred_npz.is_file():
            stem_cands = []
            for cand in stem_dir.rglob("predict_skeleton.npz"):
                try:
                    mtime = cand.stat().st_mtime_ns
                except OSError:
                    continue
                if mtime >= start_ns:
                    stem_cands.append((mtime, str(cand), cand))
            if stem_cands:
                stem_cands.sort(key=lambda item: (item[0], item[1]), reverse=True)
                shutil.copy2(str(stem_cands[0][2]), str(pred_npz))
            elif root_npz.is_file():
                try:
                    root_mtime = root_npz.stat().st_mtime_ns
                except OSError:
                    root_mtime = None
                if root_mtime is not None and (
                    pre_root_mtime is None or root_mtime > pre_root_mtime
                ):
                    shutil.copy2(str(root_npz), str(pred_npz))
        if not pred_npz.is_file():
            raise SystemExit(
                "ANDON: UniRig skeleton stage did not write a fresh predict_skeleton.npz under %s"
                % stem_dir
            )
        shutil.copy2(str(work_glb), str(ns.out_glb))
        return

    if ns.stage == "skin":
        skin_dir = cache_dir / "skin_res"
        skin_dir.mkdir(parents=True, exist_ok=True)
        _run_child_stage(
            unirig_repo,
            model_dir,
            "script",
            "run.py",
            [
                "--task=configs/task/quick_inference_unirig_skin.yaml",
                "--seed=%d" % int(ns.rng_index),
                "--input=%s" % str(work_glb),
                "--output_dir=%s" % str(skin_dir),
                "--npz_dir=%s" % str(cache_dir),
                "--data_name=predict_skeleton.npz",
            ],
        )
        cands = list(skin_dir.rglob("result_fbx.fbx")) + list(skin_dir.rglob("*.fbx"))
        if not cands:
            raise SystemExit("ANDON: UniRig skin stage wrote no FBX under %s" % skin_dir)
        skin_fbx = cands[0]
        _run_child_stage(
            unirig_repo,
            model_dir,
            "module",
            "src.inference.merge",
            [
                "--require_suffix=obj,fbx,FBX,dae,glb,gltf,vrm",
                "--num_runs=1",
                "--id=0",
                "--source=%s" % str(skin_fbx),
                "--target=%s" % str(orig_glb),
                "--output=%s" % str(Path(ns.out_glb).resolve()),
            ],
        )
        if not Path(ns.out_glb).is_file():
            raise SystemExit("ANDON: UniRig merge stage did not write %s" % ns.out_glb)
        return

    raise SystemExit("ANDON: unsupported UniRig stage %r" % ns.stage)


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw_argv:
        sep = raw_argv.index("--")
        head, tail = raw_argv[:sep], raw_argv[sep + 1 :]
    else:
        head, tail = raw_argv, []

    ap = argparse.ArgumentParser(description="Bootstrap real 4-stage VAST-AI/UniRig CLI.")
    ap.add_argument("--unirig-repo", required=True)
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--exec-kind", choices=("module", "script"), default=None)
    ap.add_argument("--exec-target", default=None)
    ap.add_argument("--stage", choices=("skeleton", "skin"), default=None)
    ap.add_argument("--in-glb", default=None)
    ap.add_argument("--out-glb", default=None)
    ap.add_argument("--orig-glb", default=None)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--rng-index", type=int, default=42)
    ap.add_argument("--faces", type=int, default=50000)
    ap.add_argument("--convention", default="raw")
    ns = ap.parse_args(head)

    random.seed(int(ns.rng_index))
    unirig_repo = os.path.abspath(ns.unirig_repo)
    model_dir = os.path.abspath(ns.model_dir) if ns.model_dir else None

    if ns.exec_kind and ns.exec_target:
        _install_runtime_hooks(unirig_repo, model_dir=model_dir)
        os.chdir(unirig_repo)
        sys.argv = [ns.exec_target] + tail
        if ns.exec_kind == "module":
            runpy.run_module(ns.exec_target, run_name="__main__")
        else:
            runpy.run_path(ns.exec_target, run_name="__main__")
        return

    if not ns.stage or not ns.in_glb or not ns.out_glb:
        raise SystemExit(
            "ANDON: pass either (--exec-kind, --exec-target) or (--stage, --in-glb, --out-glb)"
        )
    _run_high_level_stage(ns)


if __name__ == "__main__":
    main()
