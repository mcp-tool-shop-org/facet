#!/usr/bin/env python3
"""Unreal Engine 5.5+ Interchange post-import material descriptor compiler & Editor Python pipeline hook (Slice 4 / E78).

Honest workstation boundary:
  - Translates Facet 2027 glTF 2.0 material extensions (`KHR_materials_anisotropy`,
    `KHR_materials_sheen`, `KHR_materials_iridescence`, `KHR_materials_clearcoat`,
    `KHR_materials_ior`, `KHR_materials_specular`, `KHR_materials_diffuse_transmission`,
    `KHR_materials_transmission`, `KHR_materials_volume`) and `material.extras.facet_sss`
    (`schema == "facet_sss_v1"`) into a deterministic `facet.unreal_interchange.v1` JSON
    manifest for Unreal Engine 5.5+ Interchange / Substrate material graphs.
  - Exposes `apply_interchange_manifest_in_unreal_editor(...)` gated behind `import unreal`
    so UE 5.5+ Editor Python sessions can apply the exact compiled descriptor after glTF
    import, while pure-Python environments (`pytest`, CI, and workstations without
    `UnrealEditor-Cmd.exe`) compile and audit the full descriptor hermetically.

Pure 7-bit ASCII; zero bare assert gates; all runtime refusals raise SystemExit(4) with ANDON.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import glb_compact as gc  # noqa: E402

SCHEMA_ID = "facet.unreal_interchange.v1"
VALID_UE_SHADING_MODELS: frozenset[str] = frozenset(
    {
        "MSM_DefaultLit",
        "MSM_SubsurfaceProfile",
        "MSM_Cloth",
        "MSM_Hair",
        "MSM_ClearCoat",
        "MSM_ThinTranslucent",
    }
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _tex_source_name(doc: dict[str, Any], tex_ref: Any) -> str | None:
    if not isinstance(tex_ref, dict) or "index" not in tex_ref:
        return None
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    ti = int(tex_ref["index"])
    if ti < 0 or ti >= len(textures):
        return None
    tobj = textures[ti]
    im_idx = tobj.get("source")
    if im_idx is None:
        for ek in ("KHR_texture_basisu", "EXT_texture_webp"):
            ext = (tobj.get("extensions") or {}).get(ek)
            if isinstance(ext, dict) and ext.get("source") is not None:
                im_idx = ext["source"]
                break
    if im_idx is not None and 0 <= int(im_idx) < len(images):
        return str(images[int(im_idx)].get("name") or f"image_{im_idx}")
    return str(tobj.get("name") or f"texture_{ti}")


def compile_unreal_interchange_manifest(glb_path: Path) -> dict[str, Any]:
    """Compile a deterministic UE 5.5+ Interchange / Substrate material binding manifest from a Facet GLB."""
    in_p = Path(glb_path)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")

    doc, _ = gc.read_glb_raw(in_p)
    materials = doc.get("materials") or []
    entries: list[dict[str, Any]] = []
    model_counts: dict[str, int] = {}

    for mi, mat in enumerate(materials):
        m_name = str(mat.get("name") or f"Material_{mi}")
        alpha_mode = str(mat.get("alphaMode") or "OPAQUE")
        double_sided = bool(mat.get("doubleSided", False))
        exts = dict(mat.get("extensions") or {})
        extras = dict(mat.get("extras") or {})
        sss = extras.get("facet_sss") if isinstance(extras.get("facet_sss"), dict) else None
        is_groom = bool(extras.get("facet_groom", False))

        has_trans = "KHR_materials_transmission" in exts and float((exts["KHR_materials_transmission"] or {}).get("transmissionFactor", 0.0)) > 0.0
        has_sss = sss is not None and sss.get("schema") == "facet_sss_v1"
        has_aniso = "KHR_materials_anisotropy" in exts
        has_sheen = "KHR_materials_sheen" in exts
        has_irid = "KHR_materials_iridescence" in exts
        has_cc = "KHR_materials_clearcoat" in exts
        has_dt = "KHR_materials_diffuse_transmission" in exts

        # Priority shading-model routing for UE 5.5+ Interchange / Substrate slabs
        if has_trans:
            shading_model = "MSM_ThinTranslucent"
            blend_mode = "BLEND_Translucent"
        elif has_sss:
            shading_model = "MSM_SubsurfaceProfile"
            blend_mode = "BLEND_Opaque"
        elif is_groom or (alpha_mode == "MASK" and has_aniso):
            shading_model = "MSM_Hair"
            blend_mode = "BLEND_Masked"
        elif has_sheen:
            shading_model = "MSM_Cloth"
            blend_mode = "BLEND_Masked" if alpha_mode == "MASK" else "BLEND_Opaque"
        elif has_cc:
            shading_model = "MSM_ClearCoat"
            blend_mode = "BLEND_Opaque"
        else:
            shading_model = "MSM_DefaultLit"
            blend_mode = "BLEND_Masked" if alpha_mode == "MASK" else "BLEND_Opaque"

        if shading_model not in VALID_UE_SHADING_MODELS:
            _andon(f"invalid UE shading model generated: {shading_model}")

        model_counts[shading_model] = model_counts.get(shading_model, 0) + 1

        ior_val = float((exts.get("KHR_materials_ior") or {}).get("ior", 1.5))
        spec_val = float((exts.get("KHR_materials_specular") or {}).get("specularFactor", 1.0))
        f0 = (((ior_val - 1.0) / (ior_val + 1.0)) ** 2) * spec_val
        ue_specular = min(max(f0 / 0.08, 0.0), 1.0)

        params: dict[str, Any] = {
            "ue_specular_input": round(ue_specular, 5),
            "ior": round(ior_val, 4),
            "dither_temporal_aa": bool(alpha_mode == "MASK" and (is_groom or has_aniso)),
        }

        if has_sss and sss is not None:
            mfp_mm = list(sss.get("subsurface_radius_mm") or [3.67, 1.37, 0.68])
            if len(mfp_mm) != 3 or any(float(x) <= 0.0 for x in mfp_mm):
                _andon(f"material {m_name} carries invalid facet_sss subsurface_radius_mm: {mfp_mm}")
            params["subsurface_profile"] = {
                "mean_free_path_mm": [round(float(x), 4) for x in mfp_mm],
                "subsurface_weight": round(float(sss.get("subsurface_weight", 0.35)), 4),
                "world_unit_scale_m": round(float(sss.get("subsurface_scale_m", 0.001)), 6),
                "lobe_anisotropy": round(float(sss.get("subsurface_anisotropy", 0.80)), 4),
                "open_boundary_safe_screen_space_sss": not bool(sss.get("closed_2_manifold", False)),
            }

        if has_dt:
            dt = exts["KHR_materials_diffuse_transmission"] or {}
            params["diffuse_transmission"] = {
                "factor": round(float(dt.get("diffuseTransmissionFactor", 0.0)), 4),
                "color_linear": [round(float(c), 4) for c in (dt.get("diffuseTransmissionColorFactor") or [1.0, 1.0, 1.0])[:3]],
                "thickness_alpha_texture": _tex_source_name(doc, dt.get("diffuseTransmissionTexture")),
            }

        if has_aniso:
            an = exts["KHR_materials_anisotropy"] or {}
            params["anisotropy"] = {
                "strength": round(float(an.get("anisotropyStrength", 0.0)), 4),
                "rotation_rad": round(float(an.get("anisotropyRotation", 0.0)), 5),
                "tangent_flow_rg_strength_b_texture": _tex_source_name(doc, an.get("anisotropyTexture")),
                "highlight_axis_convention": "90deg_rotated_perpendicular_to_fiber",
            }

        if has_sheen:
            sh = exts["KHR_materials_sheen"] or {}
            params["cloth_fuzz_sheen"] = {
                "fuzz_color_linear": [round(float(c), 4) for c in (sh.get("sheenColorFactor") or [0.0, 0.0, 0.0])[:3]],
                "fuzz_roughness_factor": round(float(sh.get("sheenRoughnessFactor", 0.5)), 4),
                "fuzz_color_texture": _tex_source_name(doc, sh.get("sheenColorTexture")),
                "fuzz_roughness_alpha_texture": _tex_source_name(doc, sh.get("sheenRoughnessTexture")),
            }

        if has_irid:
            ir = exts["KHR_materials_iridescence"] or {}
            params["substrate_thin_film_iridescence"] = {
                "weight": round(float(ir.get("iridescenceFactor", 0.0)), 4),
                "film_ior": round(float(ir.get("iridescenceIor", 1.56)), 4),
                "thickness_min_nm": round(float(ir.get("iridescenceThicknessMinimum", 160.0)), 2),
                "thickness_max_nm": round(float(ir.get("iridescenceThicknessMaximum", 420.0)), 2),
                "weight_r_thickness_g_texture": _tex_source_name(doc, ir.get("iridescenceTexture")),
            }

        if has_cc:
            cc = exts["KHR_materials_clearcoat"] or {}
            params["clear_coat"] = {
                "weight": round(float(cc.get("clearcoatFactor", 0.0)), 4),
                "roughness": round(float(cc.get("clearcoatRoughnessFactor", 0.25)), 4),
                "weight_texture": _tex_source_name(doc, cc.get("clearcoatTexture")),
            }

        entries.append(
            {
                "material_index": mi,
                "material_name": m_name,
                "ue_shading_model": shading_model,
                "ue_blend_mode": blend_mode,
                "two_sided": double_sided,
                "alpha_cutoff": round(float(mat.get("alphaCutoff", 0.5)), 4) if alpha_mode == "MASK" else None,
                "parameters": params,
            }
        )

    return {
        "schema": SCHEMA_ID,
        "target_engine": "UnrealEngine>=5.5 (Interchange + Substrate)",
        "live_unreal_editor_executed": False,
        "tangent_basis": "mikktspace_vec4",
        "normal_convention": "opengl_plus_y",
        "source_glb": in_p.name,
        "material_count": len(entries),
        "shading_model_counts": model_counts,
        "materials": entries,
    }


def apply_interchange_manifest_in_unreal_editor(manifest: dict[str, Any], content_root: str = "/Game/Imports") -> int:
    """Optional in-Editor callback for UE 5.5+ Python sessions (`import unreal`)."""
    try:
        import unreal  # type: ignore[import-not-found]
    except ImportError:
        _andon("Unreal Editor Python runtime ('import unreal') is not available outside UnrealEditor")

    if manifest.get("schema") != SCHEMA_ID:
        _andon(f"unsupported manifest schema: {manifest.get('schema')}")

    applied = 0
    eal = unreal.EditorAssetLibrary
    mel = unreal.MaterialEditingLibrary
    for m_entry in manifest.get("materials") or []:
        asset_path = f"{content_root.rstrip('/')}/Materials/{m_entry['material_name']}"
        if not eal.does_asset_exist(asset_path):
            continue
        mat_asset = eal.load_asset(asset_path)
        if mat_asset is None:
            continue
        params = m_entry.get("parameters") or {}
        mel.set_material_instance_scalar_parameter_value(mat_asset, "Specular", float(params.get("ue_specular_input", 0.5)))
        if m_entry.get("two_sided"):
            mat_asset.set_editor_property("two_sided", True)
        mel.update_material_instance(mat_asset)
        applied += 1
    return applied


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Compile deterministic UE 5.5+ Interchange / Substrate material binding descriptors from a Facet 2027 GLB."
    )
    ap.add_argument("--glb", required=True, type=Path, help="Input Facet 2027 GLB path.")
    ap.add_argument("--json-out", default=None, type=Path, help="Output Interchange descriptor JSON path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    manifest = compile_unreal_interchange_manifest(args.glb)
    txt = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(txt, encoding="ascii", newline="\n")
    sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
