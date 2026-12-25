"""Hermetic tests for tools/character_backends.py (Sprint 74 / T121)."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
SCRIPT = TOOLS_DIR / "character_backends.py"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import character_backends as cb  # noqa: E402

BANNED_WORDS = ("verified", "shipped", "works", "decisive", "validated", "proven")


def _run_cli(args: list[str], *, optimize: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable]
    if optimize:
        cmd.append("-O")
    cmd.extend([str(SCRIPT), *args])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=120)


def test_source_ascii_hygiene_and_banned_words() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert all(ord(ch) < 128 for ch in text)
    assert "\r" not in text
    lowered = text.lower()
    for term in BANNED_WORDS:
        assert term not in lowered, f"banned term found: {term}"
    assert "import bpy" not in lowered
    assert "import torch" not in lowered
    assert "import trimesh" not in lowered
    assert "nvdiffrast\n" not in lowered
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Assert):
            rendered = ast.unparse(node)
            assert "ANDON" not in rendered, f"ANDON written as a deletable assert: {rendered}"


def test_registry_counts_and_fields() -> None:
    expected_cleared = {
        "pixal3d",
        "pixal3d_mv",
        "trellis2",
        "step1x3d_geo",
        "direct3d_s2",
        "hi3dgen",
        "mpfb2",
        "metahuman",
    }
    expected_blocked = {
        "triposg",
        "partcrafter",
        "triposf",
        "3dtopia_xl",
        "anigen",
        "omnifacerig",
        "unitex",
        "ultrashape",
        "hunyuan3d",
    }
    assert set(cb.CLEARED_BACKENDS) == expected_cleared
    assert set(cb.BLOCKED_BACKENDS) == expected_blocked
    required_fields = {
        "license",
        "mode",
        "requires_multiview",
        "archetypes",
        "default_venv_env",
        "default_repo_env",
        "notes",
    }
    for name, entry in cb.CLEARED_BACKENDS.items():
        assert required_fields.issubset(entry.keys()), name
        assert isinstance(entry["requires_multiview"], bool)
        assert isinstance(entry["archetypes"], list) and entry["archetypes"]


def test_blocked_backends_halt_with_andon() -> None:
    expected_fragments = {
        "triposg": "RMBG-1.4",
        "partcrafter": "briarmbg.py",
        "triposf": "FlexiCubes",
        "3dtopia_xl": "nvdiffrast",
        "anigen": "CUBVH",
        "omnifacerig": "FAIR Noncommercial",
        "unitex": "FLUX LoRA",
        "ultrashape": "Hunyuan",
        "hunyuan3d": "1M MAU",
    }
    for name, fragment in expected_fragments.items():
        with pytest.raises(SystemExit) as exc:
            cb.resolve_backend(name)
        msg = str(exc.value)
        assert msg.startswith("ANDON:")
        assert fragment in msg


def test_unknown_backend_halts_under_optimize() -> None:
    proc = _run_cli(["--check", "triposg"], optimize=True)
    assert proc.returncode != 0
    assert "ANDON:" in proc.stderr
    assert "RMBG-1.4" in proc.stderr

    proc2 = _run_cli(["--check", "not_a_backend"], optimize=True)
    assert proc2.returncode != 0
    assert "ANDON:" in proc2.stderr


def test_build_pixal3d_clean_config_single_and_mv(tmp_path: Path) -> None:
    cfg = cb.build_pixal3d_clean_config(tmp_path / "ckpts", multiview=False)
    raw = json.dumps(cfg)
    assert "rembg_model" not in raw
    assert "briaai" not in raw.lower()
    assert "rmbg" not in raw.lower()
    assert cfg["args"]["local_files_only"] is True
    assert cfg["args"]["image_cond_model"] == "camenduru/dinov3-vitl16-pretrain-lvd1689m"
    assert cfg["default_pipeline_type"] == "1536_cascade"
    assert not cfg["args"]["sparse_structure_flow_model"].endswith("_mv")

    out_json = tmp_path / "pixal3d_mv.json"
    proc = _run_cli(
        [
            "--emit-pixal3d-config",
            "--ckpts-dir",
            str(tmp_path / "ckpts"),
            "--multiview",
            "--out",
            str(out_json),
        ]
    )
    assert proc.returncode == 0, proc.stderr
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert loaded["multiview"] is True
    assert loaded["args"]["sparse_structure_flow_model"].endswith("_mv")
    assert loaded["args"]["shape_slat_flow_model_1024"].endswith("_mv")
    assert "rembg_model" not in json.dumps(loaded)


def test_build_pixal3d_clean_config_rejects_tainted_dinov3(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        cb.build_pixal3d_clean_config(tmp_path, dinov3_model="briaai/RMBG-2.0")
    assert "ANDON:" in str(exc.value)


def test_recommend_backends_roles_and_flags() -> None:
    lead_default = cb.recommend_backends("cutscene_lead")
    lead_names = [b["name"] for b in lead_default]
    assert "metahuman" not in lead_names

    lead_eula = cb.recommend_backends("cutscene_lead", allow_eula=True)
    assert lead_eula[0]["name"] == "metahuman"

    boss_pbr = cb.recommend_backends("boss_sculpt", require_pbr=True)
    assert all(b["mode"] != "geo_only" for b in boss_pbr)

    boss_geo = cb.recommend_backends("boss_sculpt", require_pbr=False)
    assert any(b["mode"] == "geo_only" for b in boss_geo)

    crowd_rig = cb.recommend_backends("crowd_npc", require_rig=True)
    assert crowd_rig[0]["name"] == "mpfb2"

    with pytest.raises(SystemExit) as exc:
        cb.recommend_backends("boss_sculpt", require_rig=True)
    assert "ANDON:" in str(exc.value)


def test_cli_list_and_dry_run(tmp_path: Path) -> None:
    proc_list = _run_cli(["--list"])
    assert proc_list.returncode == 0
    data = json.loads(proc_list.stdout)
    assert len(data["cleared"]) == 8
    assert len(data["blocked"]) == 9

    report_path = tmp_path / "plan.json"
    proc_dry = _run_cli(
        [
            "--dry-run",
            "--backend",
            "pixal3d",
            "--input",
            "plate.png",
            "--out",
            "hero.glb",
            "--json-out",
            str(report_path),
        ]
    )
    assert proc_dry.returncode == 0, proc_dry.stderr
    plan = json.loads(report_path.read_text(encoding="utf-8"))
    assert plan["dry_run"] is True
    assert plan["backend"] == "pixal3d"
    assert plan["mode"] == "pbr"

    proc_bad = _run_cli(
        ["--dry-run", "--backend", "hunyuan3d", "--input", "plate.png", "--out", "hero.glb"]
    )
    assert proc_bad.returncode != 0
    assert "ANDON:" in proc_bad.stderr


def test_cli_recommend_mode_guards_tainted_dinov3_and_env_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. --recommend CLI combinations.
    r_lead = _run_cli(["--recommend", "cutscene_lead"])
    assert r_lead.returncode == 0, r_lead.stderr
    lead_names = [b["name"] for b in json.loads(r_lead.stdout)["backends"]]
    assert "metahuman" not in lead_names

    r_lead_eula = _run_cli(["--recommend", "cutscene_lead", "--allow-eula"])
    assert r_lead_eula.returncode == 0, r_lead_eula.stderr
    lead_eula_names = [b["name"] for b in json.loads(r_lead_eula.stdout)["backends"]]
    assert lead_eula_names[0] == "metahuman"

    r_boss_geo = _run_cli(["--recommend", "boss_sculpt", "--allow-geo-only"])
    assert r_boss_geo.returncode == 0, r_boss_geo.stderr
    boss_modes = [b["mode"] for b in json.loads(r_boss_geo.stdout)["backends"]]
    assert "geo_only" in boss_modes

    r_crowd_rig = _run_cli(["--recommend", "crowd_npc", "--require-rig"])
    assert r_crowd_rig.returncode == 0, r_crowd_rig.stderr
    crowd_names = [b["name"] for b in json.loads(r_crowd_rig.stdout)["backends"]]
    assert crowd_names[0] == "mpfb2"

    # 2. Zero-mode, dual-mode, and missing companion flag refusals under python -O.
    refusal_cases = (
        [],
        ["--list", "--check", "pixal3d"],
        ["--emit-pixal3d-config", "--out", str(tmp_path / "cfg.json")],
        ["--emit-pixal3d-config", "--ckpts-dir", str(tmp_path)],
        ["--dry-run", "--backend", "pixal3d", "--input", "plate.png"],
        ["--dry-run", "--backend", "pixal3d", "--out", "hero.glb"],
        ["--dry-run", "--input", "plate.png", "--out", "hero.glb"],
    )
    for argv in refusal_cases:
        proc = _run_cli(argv, optimize=True)
        assert proc.returncode != 0, f"expected refusal for {argv}"
        assert "ANDON:" in proc.stderr, f"missing ANDON in stderr for {argv}: {proc.stderr}"

    # 3. CLI tainted --dinov3-model refusal writes no config file.
    tainted_out = tmp_path / "tainted_pixal3d.json"
    r_taint = _run_cli(
        [
            "--emit-pixal3d-config",
            "--ckpts-dir",
            str(tmp_path / "ckpts"),
            "--out",
            str(tainted_out),
            "--dinov3-model",
            "briaai/RMBG-2.0",
        ],
        optimize=True,
    )
    assert r_taint.returncode != 0
    assert "ANDON:" in r_taint.stderr
    assert not tainted_out.exists()

    # 4. resolve_backend() env-var resolution + whitespace/case normalization.
    monkeypatch.setenv("FACET_PIXAL3D_VENV", "/opt/facet/pixal3d-venv")
    monkeypatch.setenv("FACET_PIXAL3D_REPO", "/opt/facet/pixal3d-repo")
    resolved = cb.resolve_backend("  PiXaL3D \t")
    assert resolved["name"] == "pixal3d"
    assert resolved["status"] == "cleared"
    assert resolved["resolved_venv"] == "/opt/facet/pixal3d-venv"
    assert resolved["resolved_repo"] == "/opt/facet/pixal3d-repo"

    monkeypatch.delenv("FACET_TRELLIS2_VENV", raising=False)
    monkeypatch.delenv("FACET_TRELLIS2_REPO", raising=False)
    resolved_unset = cb.resolve_backend("TRELLIS2")
    assert resolved_unset["name"] == "trellis2"
    assert resolved_unset["resolved_venv"] is None
    assert resolved_unset["resolved_repo"] is None

    with pytest.raises(SystemExit) as e_empty:
        cb.resolve_backend("   ")
    assert "ANDON:" in str(e_empty.value)
