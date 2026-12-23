#!/usr/bin/env python3
"""Registry, taint guard, and clean-config emitter for character 3D backends.

Pure standard library (zero bpy, torch, trimesh, or nvdiffrast imports).
All refusals raise SystemExit("ANDON: ...") so checks remain active under python -O.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

CLEARED_BACKENDS: dict[str, dict[str, Any]] = {
    "pixal3d": {
        "license": "MIT",
        "mode": "pbr",
        "requires_multiview": False,
        "archetypes": [
            "stylized_hero",
            "dialogue_bust",
            "third_person_rpg",
            "armor_prop",
        ],
        "default_venv_env": "FACET_PIXAL3D_VENV",
        "default_repo_env": "FACET_PIXAL3D_REPO",
        "notes": "Single-view 4K PBR generation with pure-local config (zero RMBG-2.0, zero nvdiffrast).",
    },
    "pixal3d_mv": {
        "license": "MIT",
        "mode": "pbr",
        "requires_multiview": True,
        "archetypes": [
            "stylized_hero",
            "dialogue_bust",
            "third_person_rpg",
            "armor_prop",
        ],
        "default_venv_env": "FACET_PIXAL3D_VENV",
        "default_repo_env": "FACET_PIXAL3D_REPO",
        "notes": "Multi-view 4K PBR generation with pure-local *_mv checkpoints (zero RMBG-2.0, zero nvdiffrast).",
    },
    "trellis2": {
        "license": "MIT",
        "mode": "pbr",
        "requires_multiview": False,
        "archetypes": [
            "stylized_hero",
            "dialogue_bust",
            "third_person_rpg",
            "boss_sculpt",
            "armor_prop",
        ],
        "default_venv_env": "FACET_TRELLIS2_VENV",
        "default_repo_env": "FACET_TRELLIS2_REPO",
        "notes": "MIT 4B PBR backend; use 1024_cascade fallback when dense busts approach 32 GB CuMesh fill_holes limits.",
    },
    "step1x3d_geo": {
        "license": "Apache-2.0",
        "mode": "geo_only",
        "requires_multiview": False,
        "archetypes": [
            "stylized_hero",
            "dialogue_bust",
            "boss_sculpt",
            "armor_prop",
        ],
        "default_venv_env": "FACET_STEP1X3D_VENV",
        "default_repo_env": "FACET_STEP1X3D_REPO",
        "notes": "Geometry stage only; texture stage excluded because it requires nvdiffrast.",
    },
    "direct3d_s2": {
        "license": "MIT",
        "mode": "geo_only",
        "requires_multiview": False,
        "archetypes": [
            "stylized_hero",
            "dialogue_bust",
            "boss_sculpt",
            "armor_prop",
        ],
        "default_venv_env": "FACET_DIRECT3D_S2_VENV",
        "default_repo_env": "FACET_DIRECT3D_S2_REPO",
        "notes": "HF wushuang98/Direct3D-S2 subfolder direct3d-s2-v-1-1; geometry stage only.",
    },
    "hi3dgen": {
        "license": "MIT/Apache-2.0",
        "mode": "geo_only",
        "requires_multiview": False,
        "archetypes": [
            "boss_sculpt",
            "armor_prop",
            "dialogue_bust",
        ],
        "default_venv_env": "FACET_HI3DGEN_VENV",
        "default_repo_env": "FACET_HI3DGEN_REPO",
        "notes": "Geometry stage only using MIT/Apache-2.0 normal-prediction checkpoints.",
    },
    "mpfb2": {
        "license": "CC0-output/GPL-3.0-addon",
        "mode": "parametric_rigged",
        "requires_multiview": False,
        "archetypes": [
            "crowd_npc",
            "third_person_rpg",
        ],
        "default_venv_env": "FACET_MPFB2_BLENDER",
        "default_repo_env": "FACET_MPFB2_ADDON",
        "notes": "Crowd, mannequin, and rig-test baseline with parametric rigged CC0 mesh output.",
    },
    "metahuman": {
        "license": "UE-EULA",
        "mode": "external_eula",
        "requires_multiview": False,
        "archetypes": [
            "cutscene_lead",
            "dialogue_bust",
        ],
        "default_venv_env": "FACET_METAHUMAN_UE_DIR",
        "default_repo_env": "FACET_METAHUMAN_PROJECT",
        "notes": "UE 5.7 cutscene lead path; free below $1M gross revenue, royalty terms apply thereafter.",
    },
}

BLOCKED_BACKENDS: dict[str, str] = {
    "triposg": "RMBG-1.4 + HunyuanDiT + FlashVDM in NOTICE",
    "partcrafter": "briarmbg.py copies RMBG-1.4 + TripoSG lineage",
    "triposf": "FlexiCubes NVIDIA non-commercial license",
    "3dtopia_xl": "nvdiffrast in requirements.txt",
    "anigen": "nvdiffrast + instant-ngp CUBVH non-commercial",
    "omnifacerig": "FAIR Noncommercial Research License v1",
    "unitex": "nvdiffrast + FLUX LoRA",
    "ultrashape": "custom/Hunyuan conditional terms",
    "hunyuan3d": "EU/UK/KR exclusion + 1M MAU cap",
}

KNOWN_ROLES: tuple[str, ...] = (
    "cutscene_lead",
    "stylized_hero",
    "dialogue_bust",
    "third_person_rpg",
    "crowd_npc",
    "boss_sculpt",
    "armor_prop",
)

_ROLE_PRIORITY: dict[str, tuple[str, ...]] = {
    "cutscene_lead": ("metahuman", "pixal3d_mv", "pixal3d", "trellis2"),
    "stylized_hero": ("pixal3d_mv", "pixal3d", "trellis2", "step1x3d_geo", "direct3d_s2"),
    "dialogue_bust": ("metahuman", "pixal3d_mv", "pixal3d", "trellis2", "step1x3d_geo", "direct3d_s2", "hi3dgen"),
    "third_person_rpg": ("pixal3d", "pixal3d_mv", "trellis2", "mpfb2"),
    "crowd_npc": ("mpfb2", "pixal3d", "trellis2"),
    "boss_sculpt": ("trellis2", "step1x3d_geo", "direct3d_s2", "hi3dgen"),
    "armor_prop": ("pixal3d", "pixal3d_mv", "trellis2", "hi3dgen", "step1x3d_geo", "direct3d_s2"),
}


def resolve_backend(name: str) -> dict[str, Any]:
    """Return metadata for a cleared backend or halt with ANDON on blocked/unknown names."""
    norm = name.strip().lower()
    if not norm:
        raise SystemExit("ANDON: empty backend name")
    if norm in BLOCKED_BACKENDS:
        raise SystemExit(
            f"ANDON: backend '{norm}' is blocked ({BLOCKED_BACKENDS[norm]})"
        )
    if norm not in CLEARED_BACKENDS:
        known = ", ".join(sorted(CLEARED_BACKENDS))
        raise SystemExit(
            f"ANDON: unknown backend '{norm}'; cleared backends are: {known}"
        )
    entry = dict(CLEARED_BACKENDS[norm])
    entry["name"] = norm
    entry["status"] = "cleared"
    entry["resolved_venv"] = os.environ.get(entry["default_venv_env"])
    entry["resolved_repo"] = os.environ.get(entry["default_repo_env"])
    return entry


def build_pixal3d_clean_config(
    ckpts_dir: str | Path,
    *,
    multiview: bool = False,
    dinov3_model: str = "camenduru/dinov3-vitl16-pretrain-lvd1689m",
    default_pipeline_type: str = "1536_cascade",
) -> dict[str, Any]:
    """Build a pure-local Pixal3D pipeline JSON config with zero rembg/RMBG entries."""
    base_str = str(ckpts_dir).strip()
    if not base_str:
        raise SystemExit("ANDON: ckpts_dir must be a non-empty path")
    if "briaai" in dinov3_model.lower() or "rmbg" in dinov3_model.lower():
        raise SystemExit(
            f"ANDON: tainted dinov3_model rejected: '{dinov3_model}'"
        )
    suffix = "_mv" if multiview else ""
    base_path = Path(base_str)

    def _local(name: str) -> str:
        return (base_path / name).as_posix()

    cfg: dict[str, Any] = {
        "name": f"Pixal3D{suffix}",
        "default_pipeline_type": default_pipeline_type,
        "multiview": bool(multiview),
        "args": {
            "sparse_structure_flow_model": _local(f"ss_flow_img_dit_L_16l8_fp16{suffix}"),
            "sparse_structure_decoder": _local("ss_dec_conv3d_16l8_fp16"),
            "shape_slat_flow_model_512": _local(f"shape_slat_flow_img_dit_L_1024_fp16{suffix}"),
            "shape_slat_flow_model_1024": _local(f"shape_slat_flow_img_dit_L_1536_fp16{suffix}"),
            "shape_slat_decoder": _local("shape_slat_dec_gs_swin8_B_64l8gs32_fp16"),
            "tex_slat_flow_model_1024": _local(f"tex_slat_flow_img_dit_L_1024_fp16{suffix}"),
            "tex_slat_decoder": _local("tex_slat_dec_gs_swin8_B_64l8gs32_fp16"),
            "image_cond_model": dinov3_model,
            "local_files_only": True,
        },
        "policy": {
            "rembg_disabled": True,
            "nvdiffrast_disabled": True,
            "alpha_source": "upstream_pre_matted",
        },
    }
    serialized = json.dumps(cfg).lower()
    if "rembg_model" in serialized or "briaai" in serialized or "rmbg" in serialized:
        raise SystemExit("ANDON: generated Pixal3D config contains forbidden matting reference")
    return cfg


def recommend_backends(
    role: str,
    *,
    require_pbr: bool = True,
    require_rig: bool = False,
    allow_eula: bool = False,
) -> list[dict[str, Any]]:
    """Return prioritized cleared backends matching a character production role."""
    norm_role = role.strip().lower()
    if norm_role not in KNOWN_ROLES:
        known = ", ".join(KNOWN_ROLES)
        raise SystemExit(
            f"ANDON: unknown role '{norm_role}'; expected one of: {known}"
        )

    candidates: list[dict[str, Any]] = []
    for name in _ROLE_PRIORITY[norm_role]:
        info = CLEARED_BACKENDS[name]
        mode = info["mode"]
        if mode == "external_eula" and not allow_eula:
            continue
        if require_pbr and mode == "geo_only":
            continue
        if require_rig and mode not in ("parametric_rigged", "external_eula"):
            continue
        entry = dict(info)
        entry["name"] = name
        entry["role"] = norm_role
        candidates.append(entry)

    if not candidates:
        raise SystemExit(
            f"ANDON: no cleared backend matches role='{norm_role}' "
            f"(require_pbr={require_pbr}, require_rig={require_rig}, allow_eula={allow_eula})"
        )
    return candidates


def _build_dry_run_plan(
    backend_name: str,
    input_path: str,
    out_glb: str,
) -> dict[str, Any]:
    resolved = resolve_backend(backend_name)
    plan: dict[str, Any] = {
        "dry_run": True,
        "backend": resolved["name"],
        "license": resolved["license"],
        "mode": resolved["mode"],
        "requires_multiview": resolved["requires_multiview"],
        "input": input_path,
        "out": out_glb,
        "venv_env": resolved["default_venv_env"],
        "repo_env": resolved["default_repo_env"],
        "resolved_venv": resolved["resolved_venv"],
        "resolved_repo": resolved["resolved_repo"],
        "notes": resolved["notes"],
    }
    return plan


def _write_json(target: str, payload: Any) -> None:
    out_path = Path(target)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    out_path.write_text(text, encoding="utf-8", newline="\n")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Character 3D backend registry, taint guard, and clean Pixal3D config emitter."
    )
    parser.add_argument("--list", action="store_true", help="List cleared and blocked backends as JSON.")
    parser.add_argument("--check", default=None, help="Resolve a single backend name (halts on blocked/unknown).")
    parser.add_argument("--recommend", default=None, help="Recommend cleared backends for a production role.")
    parser.add_argument("--allow-geo-only", action="store_true", help="Include geometry-only backends in recommendations.")
    parser.add_argument("--require-rig", action="store_true", help="Filter recommendations to rigged backends.")
    parser.add_argument("--allow-eula", action="store_true", help="Allow UE-EULA external backends in recommendations.")
    parser.add_argument("--emit-pixal3d-config", action="store_true", help="Emit a pure-local Pixal3D JSON config.")
    parser.add_argument("--ckpts-dir", default=None, help="Local checkpoint directory for --emit-pixal3d-config.")
    parser.add_argument("--multiview", action="store_true", help="Emit multi-view (*_mv) Pixal3D checkpoint paths.")
    parser.add_argument("--dinov3-model", default="camenduru/dinov3-vitl16-pretrain-lvd1689m", help="DINOv3 model identifier.")
    parser.add_argument("--default-pipeline-type", default="1536_cascade", help="Default Pixal3D pipeline type.")
    parser.add_argument("--dry-run", action="store_true", help="Emit a non-executing launch plan JSON.")
    parser.add_argument("--backend", default=None, help="Backend name for --dry-run.")
    parser.add_argument("--input", dest="input_path", default=None, help="Input image or folder for --dry-run.")
    parser.add_argument("--out", default=None, help="Output file path (JSON config or target GLB).")
    parser.add_argument("--json-out", default=None, help="Optional JSON report output path for --dry-run.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    modes = sum(
        [
            bool(args.list),
            args.check is not None,
            args.recommend is not None,
            bool(args.emit_pixal3d_config),
            bool(args.dry_run),
        ]
    )
    if modes != 1:
        raise SystemExit(
            "ANDON: specify exactly one of --list, --check, --recommend, --emit-pixal3d-config, or --dry-run"
        )

    if args.list:
        payload = {
            "cleared": CLEARED_BACKENDS,
            "blocked": BLOCKED_BACKENDS,
            "roles": list(KNOWN_ROLES),
        }
        sys.stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        return 0

    if args.check is not None:
        resolved = resolve_backend(args.check)
        sys.stdout.write(json.dumps(resolved, indent=2, sort_keys=True) + "\n")
        return 0

    if args.recommend is not None:
        matches = recommend_backends(
            args.recommend,
            require_pbr=not args.allow_geo_only,
            require_rig=args.require_rig,
            allow_eula=args.allow_eula,
        )
        sys.stdout.write(json.dumps({"role": args.recommend, "backends": matches}, indent=2, sort_keys=True) + "\n")
        return 0

    if args.emit_pixal3d_config:
        if not args.ckpts_dir:
            raise SystemExit("ANDON: --emit-pixal3d-config requires --ckpts-dir")
        if not args.out:
            raise SystemExit("ANDON: --emit-pixal3d-config requires --out")
        cfg = build_pixal3d_clean_config(
            args.ckpts_dir,
            multiview=args.multiview,
            dinov3_model=args.dinov3_model,
            default_pipeline_type=args.default_pipeline_type,
        )
        _write_json(args.out, cfg)
        sys.stdout.write(json.dumps(cfg, indent=2, sort_keys=True) + "\n")
        return 0

    # --dry-run
    if not args.backend or not args.input_path or not args.out:
        raise SystemExit("ANDON: --dry-run requires --backend, --input, and --out")
    plan = _build_dry_run_plan(args.backend, args.input_path, args.out)
    if args.json_out:
        _write_json(args.json_out, plan)
    sys.stdout.write(json.dumps(plan, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
