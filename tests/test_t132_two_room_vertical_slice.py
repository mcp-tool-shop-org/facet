"""T132: End-to-end tests for the Facet -> Blender -> Charter Worlds two-room vertical slice."""

import ast
import json
import os
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import assemble_room as AR  # noqa: E402
import charter_preflight as CP  # noqa: E402
import kit_prepare as KP  # noqa: E402
import room_compiler as RC  # noqa: E402
import verify_dual_collision as VDC  # noqa: E402

BANNED = ("verified", "shipped", "works", "decisive", "validated", "proven")
SLICE_SCRIPTS = (
    TOOLS / "kit_prepare.py",
    TOOLS / "_blender_lod.py",
    TOOLS / "charter_preflight.py",
    TOOLS / "room_compiler.py",
    TOOLS / "assemble_room.py",
    TOOLS / "verify_dual_collision.py",
)
MODES = [
    ("normal", [], {}),
    ("dash-O", ["-O"], {}),
    ("PYTHONOPTIMIZE", [], {"PYTHONOPTIMIZE": "1"}),
]


def _find_blender_exe():
    for cand in (
        os.environ.get("BLENDER_EXE"),
        r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
        shutil.which("blender"),
    ):
        if cand and Path(cand).is_file():
            return str(cand)
    return None


def _find_charter_worlds_repo():
    cand = Path(r"E:\AI\charter-worlds\charter-worlds")
    if (cand / "dist").is_dir() or (cand / "src" / "shared" / "glb-writer.ts").is_file():
        return cand
    return None


def test_t132_ascii_no_top_level_bpy_and_no_bare_asserts():
    for path in SLICE_SCRIPTS:
        py_compile.compile(str(path), doraise=True)
        src = path.read_bytes().decode("ascii")
        tree = ast.parse(src)
        for node in tree.body:
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] != "bpy" for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] != "bpy"
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                pytest.fail(f"Bare assert statement in {path.name}:{node.lineno}")

    for path in (
        TOOLS / "_blender_lod.py",
        TOOLS / "room_compiler.py",
        TOOLS / "assemble_room.py",
        TOOLS / "verify_dual_collision.py",
    ):
        low = path.read_text(encoding="ascii").lower()
        for word in BANNED:
            assert word not in low, f"Banned word {word!r} in {path.name}"


def test_t132_parametric_kit_preflight_and_portal_aperture_falsification(tmp_path):
    kit_dir = tmp_path / "kit"
    manifest = RC.build_parametric_kit(kit_dir, tex_res=128, portal_open_w_m=1.60)
    assert len(manifest["modules"]) == 6

    # Every generated parametric module must pass full architecture_kit Gates 1-4
    for mod_id, mrec in manifest["modules"].items():
        is_portal = mod_id == "Wall_Portal_4m"
        cert = CP.run_preflight(
            mrec["glb"],
            "architecture_kit",
            require_uv=True,
            require_pbr=True,
            surface_class="dielectric",
            check_mesh_integrity=True,
            require_stage="parametric_kit,kit_prepare,pbr_material_pack",
            check_portal_aperture=is_portal,
            min_portal_width_m=1.60,
            min_portal_height_m=1.95,
            require_walkgrid_parity=is_portal,
        )
        r_med = cert["modifiers"]["surface_pbr"]["roughness_median"]
        assert 0.58 <= r_med <= 0.92, f"{mod_id} roughness {r_med} outside [0.58, 0.92]"
        assert cert["modifiers"]["mesh_integrity"]["r_open"] == 0.0
        assert cert["anatomy"]["uv2"]["overlap_ratio"] == 0.0
        if is_portal:
            pa = cert["portal_aperture"]
            assert abs(pa["clear_width_m"] - 1.60) <= 1e-4
            assert abs(pa["left_jamb_m"] - 1.20) <= 1e-4
            assert abs(pa["right_jamb_m"] - 1.20) <= 1e-4
            assert pa["walkgrid_integer_cell_parity"] is True

    # Falsification 1: replacing compound_boxes with a single convex hull plugs the doorway and MUST fail
    portal_src = Path(manifest["modules"]["Wall_Portal_4m"]["glb"])
    doc_bad, bin_bad = KP.read_glb(portal_src)
    KP._strip_existing_col_scene_refs(doc_bad)
    KP.add_col_hull(doc_bad, bin_bad, "Wall_Portal_4m", col_mode="convex")
    bad_convex_glb = tmp_path / "portal_convex_plugged.glb"
    KP.write_glb(bad_convex_glb, doc_bad, bin_bad)

    with pytest.raises(SystemExit) as exc_convex:
        CP.run_preflight(
            bad_convex_glb,
            "architecture_kit",
            require_uv=True,
            check_portal_aperture=True,
        )
    assert "ANDON:" in str(exc_convex.value)
    assert "blocked by _COL" in str(exc_convex.value)

    # Falsification 2: centered 1.50 m opening in 4.00 m wall yields 1.25 m (12.5-cell) half-cell jambs
    albedo_png, orm_png, normal_png = RC.synthesize_matte_limestone_pbr_pngs(res=64, seed=7)
    b_1p5 = RC._QuadMeshBuilder()
    RC._build_portal_wall_module(b_1p5, wall_w=4.0, wall_h=2.5, wall_d=0.5, open_w=1.50, open_h=2.0)
    half_cell_glb = tmp_path / "Wall_Portal_1p5_halfcell.glb"
    RC.write_parametric_module_glb(
        half_cell_glb,
        "Wall_Portal_1p5",
        b_1p5,
        albedo_png,
        orm_png,
        normal_png,
        col_mode="compound_boxes",
    )
    # Passes without --require-walkgrid-parity, reporting walkgrid_integer_cell_parity == False
    cert_1p5 = CP.run_preflight(
        half_cell_glb,
        "architecture_kit",
        require_uv=True,
        check_portal_aperture=True,
        min_portal_width_m=1.50,
        require_walkgrid_parity=False,
    )
    assert cert_1p5["portal_aperture"]["walkgrid_integer_cell_parity"] is False
    assert abs(cert_1p5["portal_aperture"]["walkgrid_max_cell_residual_m"] - 0.05) <= 1e-3

    # Refuses when --require-walkgrid-parity is enforced
    with pytest.raises(SystemExit) as exc_parity:
        CP.run_preflight(
            half_cell_glb,
            "architecture_kit",
            require_uv=True,
            check_portal_aperture=True,
            min_portal_width_m=1.50,
            require_walkgrid_parity=True,
        )
    assert "ANDON:" in str(exc_parity.value)
    assert "WalkGrid cell parity" in str(exc_parity.value)


def _make_real_wf_project_bundle(*, zones, connections, schema_version="5.3.0"):
    project = {
        "id": "chapel-slice",
        "name": "Chapel Two-Room Slice",
        "description": "Producer-shaped World Forge 5.3 ProjectBundle golden.",
        "version": "1.0.0",
        "genre": "fantasy",
        "tones": ["solemn"],
        "difficulty": "standard",
        "narratorTone": "measured",
        "schemaVersion": schema_version,
        "mode": "interior",
        "map": {
            "id": "map-chapel",
            "name": "Chapel Threshold",
            "description": "Interior floorplan",
            "gridWidth": 24,
            "gridHeight": 24,
            "tileSize": 32,
        },
        "zones": zones,
        "connections": connections,
        "districts": [],
        "landmarks": [],
        "factionPresences": [],
        "pressureHotspots": [],
        "dialogues": [],
        "progressionTrees": [],
        "entityPlacements": [],
        "itemPlacements": [],
        "encounterAnchors": [],
        "spawnPoints": [],
        "craftingStations": [],
        "marketNodes": [],
        "tilesets": [],
        "tileLayers": [],
        "props": [],
        "propPlacements": [],
        "ambientLayers": [],
        "assets": [],
        "assetPacks": [],
    }
    return {
        "bundleVersion": 1,
        "exportedAt": "2026-12-25T22:00:00.000Z",
        "name": project["name"],
        "description": project["description"],
        "version": project["version"],
        "genre": project["genre"],
        "mode": project["mode"],
        "project": project,
        "summary": {
            "zones": len(zones),
            "entities": 0,
            "items": 0,
            "dialogues": 0,
            "districts": 0,
            "spawns": 0,
            "connections": len(connections),
            "encounters": 0,
            "assets": 0,
            "assetPacks": 0,
        },
        "dependencies": {"assetPackIds": []},
    }


def _create_dir_link_or_junction(link_path, target_dir):
    try:
        os.symlink(str(target_dir), str(link_path), target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        if os.name == "nt":
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
            return proc.returncode == 0
        return False


def test_t132_two_room_assembly_floor_offset_and_world_forge_compile(tmp_path):
    kit_dir = tmp_path / "kit"
    RC.build_parametric_kit(kit_dir, tex_res=64, portal_open_w_m=1.60)

    wf_bundle = _make_real_wf_project_bundle(
        zones=[
            {
                "id": "chapel_narthex",
                "name": "Chapel Narthex",
                "gridX": 0,
                "gridY": 0,
                "gridWidth": 8,
                "gridHeight": 8,
                "elevation": 0.0,
            },
            {
                "id": "chapel_choir",
                "name": "Chapel Choir",
                "gridX": 0,
                "gridY": 8,
                "gridWidth": 8,
                "gridHeight": 8,
                "elevation": 0.10,
            },
        ],
        connections=[
            {
                "fromZoneId": "chapel_narthex",
                "toZoneId": "chapel_choir",
                "kind": "door",
                "label": "Choir Arch",
                "bidirectional": True,
            }
        ],
    )
    wf_path = tmp_path / "slice.wfproject.json"
    wf_path.write_text(json.dumps(wf_bundle, indent=2), encoding="ascii")

    slice_dir = tmp_path / "slice"
    sl = RC.compile_two_room_slice(
        slice_dir,
        kit_dir,
        wf_project_path=wf_path,
    )
    assert set(sl["rooms"].keys()) == {"chapel_narthex", "chapel_choir"}
    assert sl["wf_import_ledger"]["envelope_kind"] == "ProjectBundle"
    assert sl["wf_import_ledger"]["bundle_version"] == 1
    assert sl["wf_import_ledger"]["source_schema_version"] == "5.3.0"
    assert sl["rooms"]["chapel_choir"]["floor_elevation_m"] == 0.10
    assert sl["readiness_states"] == {
        "numeric_diagnostics": "passed",
        "captured_reconstruction": "not_evaluated",
        "visual_acceptance": "pending_human_review",
    }

    # Bare WorldProject envelope is also accepted when top-level zones[] & id are present
    bare_path = tmp_path / "bare.world.json"
    bare_path.write_text(json.dumps(wf_bundle["project"], indent=2), encoding="ascii")
    sl_bare = RC.compile_two_room_slice(tmp_path / "slice_bare", kit_dir, wf_project_path=bare_path)
    assert sl_bare["wf_import_ledger"]["envelope_kind"] == "WorldProject"

    for room_id, rinfo in sl["rooms"].items():
        out_glb = Path(rinfo["spec_path"]).parent / "assembled_py.glb"
        rec = AR.assemble_and_check_room(rinfo["spec_path"], out_scene_glb=out_glb)
        assert rec["floor_top_max_err_m"] <= 1e-6
        assert rec["spawn_disc_clear"] is True
        assert rec["entry_discs_clear"] is True
        assert out_glb.is_file()

    # Refusal 1: KitBundle (.wfkit.json) must be deliberately refused
    kit_bundle_path = tmp_path / "starter.wfkit.json"
    kit_bundle_path.write_text(
        json.dumps(
            {
                "bundleVersion": 1,
                "name": "Starter Kit",
                "modes": ["interior"],
                "presetRefs": {"region": [], "encounter": []},
                "guideHints": {},
                "project": wf_bundle["project"],
            }
        ),
        encoding="ascii",
    )
    with pytest.raises(SystemExit) as exc_kit:
        RC.compile_two_room_slice(tmp_path / "bad_kit", kit_dir, wf_project_path=kit_bundle_path)
    assert "KitBundle" in str(exc_kit.value)

    # Refusal 2: Disconnected zones must NOT invent a forced portal
    disc_path = tmp_path / "disconnected.wfproject.json"
    disc_path.write_text(
        json.dumps(_make_real_wf_project_bundle(zones=wf_bundle["project"]["zones"], connections=[])),
        encoding="ascii",
    )
    with pytest.raises(SystemExit) as exc_disc:
        RC.compile_two_room_slice(tmp_path / "bad_disc", kit_dir, wf_project_path=disc_path)
    assert "no connecting ZoneConnection" in str(exc_disc.value)

    # Refusal 3: Unidirectional & conditional connections refuse by default, pass on explicit opt-in
    uni_cond_path = tmp_path / "uni_cond.wfproject.json"
    uni_cond_path.write_text(
        json.dumps(
            _make_real_wf_project_bundle(
                zones=wf_bundle["project"]["zones"],
                connections=[
                    {
                        "fromZoneId": "chapel_narthex",
                        "toZoneId": "chapel_choir",
                        "kind": "door",
                        "bidirectional": False,
                        "condition": "item:sanctum_key",
                    }
                ],
            )
        ),
        encoding="ascii",
    )
    with pytest.raises(SystemExit) as exc_uni:
        RC.compile_two_room_slice(tmp_path / "bad_uni", kit_dir, wf_project_path=uni_cond_path)
    assert "unidirectional" in str(exc_uni.value)

    with pytest.raises(SystemExit) as exc_cond:
        RC.compile_two_room_slice(
            tmp_path / "bad_cond",
            kit_dir,
            wf_project_path=uni_cond_path,
            allow_unidirectional=True,
        )
    assert "conditions" in str(exc_cond.value)

    sl_opt = RC.compile_two_room_slice(
        tmp_path / "ok_uni_cond",
        kit_dir,
        wf_project_path=uni_cond_path,
        allow_unidirectional=True,
        allow_conditional=True,
    )
    assert sl_opt["wf_import_ledger"]["unmapped_conditions"] == ["item:sanctum_key"]

    # Refusal 4: >2 zones without explicit --zone-a / --zone-b refuses rather than silently dropping
    three_zones = list(wf_bundle["project"]["zones"]) + [{"id": "crypt_vault", "name": "Crypt Vault"}]
    three_path = tmp_path / "three.wfproject.json"
    three_path.write_text(
        json.dumps(
            _make_real_wf_project_bundle(
                zones=three_zones,
                connections=wf_bundle["project"]["connections"],
            )
        ),
        encoding="ascii",
    )
    with pytest.raises(SystemExit) as exc_three:
        RC.compile_two_room_slice(tmp_path / "bad_three", kit_dir, wf_project_path=three_path)
    assert "--zone-a and --zone-b" in str(exc_three.value)

    sl_pair = RC.compile_two_room_slice(
        tmp_path / "ok_three",
        kit_dir,
        wf_project_path=three_path,
        zone_a_id="chapel_narthex",
        zone_b_id="chapel_choir",
    )
    assert sl_pair["wf_import_ledger"]["omitted_zone_ids"] == ["crypt_vault"]

    # P0 Path-Containment Matrix: absolute, '..', separators, slug collision, and symlink/junction
    for bad_comp in ("/etc/passwd", r"C:\Windows\System32", "..", "../escape", "a/b", r"a\b"):
        with pytest.raises(SystemExit) as exc_comp:
            RC._resolve_contained_path(slice_dir, bad_comp)
        assert "ANDON:" in str(exc_comp.value)

    hostile_cases = [
        ("abs_unix", "/etc/passwd", r"C:\Windows\System32"),
        ("dotdot", "../../escape_a", ".."),
        ("separators", "wing/north", r"wing\south"),
        ("collision", "chapel-hall", "chapel_hall"),
    ]
    sentinel_outside = tmp_path / "escape_a"
    for label, id_a, id_b in hostile_cases:
        h_path = tmp_path / f"hostile_{label}.wfproject.json"
        h_path.write_text(
            json.dumps(
                _make_real_wf_project_bundle(
                    zones=[{"id": id_a, "name": "Room A"}, {"id": id_b, "name": "Room B"}],
                    connections=[{"fromZoneId": id_a, "toZoneId": id_b, "bidirectional": True}],
                )
            ),
            encoding="ascii",
        )
        h_out = (tmp_path / f"out_{label}").resolve()
        h_sl = RC.compile_two_room_slice(h_out, kit_dir, wf_project_path=h_path)
        assert set(h_sl["rooms"].keys()) == {id_a, id_b}
        slug_set = set()
        for orig_id, rrec in h_sl["rooms"].items():
            sp = Path(rrec["spec_path"]).resolve()
            assert sp.is_relative_to(h_out)
            assert sp.parent.parent == h_out
            slug_set.add(rrec["dir_slug"])
            loaded_spec = json.loads(sp.read_text(encoding="utf-8"))
            assert loaded_spec["room_id"] == orig_id
        assert len(slug_set) == 2
    assert not sentinel_outside.exists()

    outside_target = tmp_path / "outside_target"
    outside_target.mkdir(parents=True, exist_ok=True)
    sym_slice = tmp_path / "sym_slice"
    sym_slice.mkdir(parents=True, exist_ok=True)
    if _create_dir_link_or_junction(sym_slice / "vestibule", outside_target):
        with pytest.raises(SystemExit) as exc_sym:
            RC.compile_two_room_slice(sym_slice, kit_dir)
        assert "ANDON:" in str(exc_sym.value)
        assert not (outside_target / "room.spec.json").exists()

    # Falsification: placing 0.50 m Floor_Slab at Y = 0.0 instead of Y = -0.50 lifts walkable top to +0.50 m
    bad_spec_path = tmp_path / "bad_floor_offset.spec.json"
    bad_spec = json.loads(Path(sl["rooms"]["chapel_narthex"]["spec_path"]).read_text(encoding="utf-8"))
    for pl in bad_spec["module_placements"]:
        if pl["role"] == "floor":
            pl["position_rub_m"][1] = 0.0
    bad_spec_path.write_text(json.dumps(bad_spec, indent=2), encoding="ascii")

    with pytest.raises(SystemExit) as exc_floor:
        AR.assemble_and_check_room(bad_spec_path)
    assert "ANDON:" in str(exc_floor.value)
    assert "Floor_Slab walkable top Y drifted" in str(exc_floor.value)


def _write_synthetic_cw_collision_glb(out_path, spec, *, seal_portal=False, shift_portal_x=0.0):
    """Build a cw_schema_version 1.0 room.collision.glb matching Charter Worlds glb-writer.ts."""
    fy = float(spec["floor_elevation_m"])
    ilo = spec["interior_bounds_rub"]["min"]
    ihi = spec["interior_bounds_rub"]["max"]
    x0, x1 = float(ilo[0]), float(ihi[0])
    z0, z1 = float(ilo[2]), float(ihi[2])

    # Walkable floor quad across interior + doorway threshold pad
    p_key = sorted(spec["portals"].keys())[0]
    p_pos = spec["portals"][p_key]["position"]
    pz = float(p_pos[2])
    z_min_nav = min(z0, pz - 0.25)
    z_max_nav = max(z1, pz + 0.25)

    f_verts = np.array(
        [
            [x0, fy, z_min_nav],
            [x0, fy, z_max_nav],
            [x1, fy, z_max_nav],
            [x1, fy, z_min_nav],
        ],
        dtype=np.float32,
    )
    f_faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)

    # Wall barrier quads around interior [x0..x1, z0..z1] with doorway gap [1.2..2.8] unless seal_portal
    wh = fy + 2.40
    w_quads = [
        # West (x = x0)
        ([x0, fy, z0], [x0, wh, z0], [x0, wh, z1], [x0, fy, z1]),
        # East (x = x1)
        ([x1, fy, z0], [x1, fy, z1], [x1, wh, z1], [x1, wh, z0]),
    ]
    portal_is_north = abs(pz - (z0 - 0.25)) < 0.30
    if portal_is_north:
        # South solid (z = z1)
        w_quads.append(([x0, fy, z1], [x0, wh, z1], [x1, wh, z1], [x1, fy, z1]))
        if seal_portal:
            w_quads.append(([x0, fy, z0], [x1, fy, z0], [x1, wh, z0], [x0, wh, z0]))
        else:
            w_quads.append(([x0, fy, z0], [1.2, fy, z0], [1.2, wh, z0], [x0, wh, z0]))
            w_quads.append(([2.8, fy, z0], [x1, fy, z0], [x1, wh, z0], [2.8, wh, z0]))
    else:
        # North solid (z = z0)
        w_quads.append(([x0, fy, z0], [x1, fy, z0], [x1, wh, z0], [x0, wh, z0]))
        if seal_portal:
            w_quads.append(([x0, fy, z1], [x0, wh, z1], [x1, wh, z1], [x1, fy, z1]))
        else:
            w_quads.append(([x0, fy, z1], [x0, wh, z1], [1.2, wh, z1], [1.2, fy, z1]))
            w_quads.append(([2.8, fy, z1], [2.8, wh, z1], [x1, wh, z1], [x1, fy, z1]))

    wv_list, wf_list = [], []
    for qi, (a, b, c, d) in enumerate(w_quads):
        base = 4 * qi
        wv_list.extend([a, b, c, d])
        wf_list.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])
    w_verts = np.asarray(wv_list, dtype=np.float32)
    w_faces = np.asarray(wf_list, dtype=np.uint32)

    doc = {
        "asset": {"version": "2.0", "generator": "Charter Worlds glb-writer"},
        "scene": 0,
        "scenes": [{"name": f"CW_Scene_{spec['room_id']}", "nodes": [0]}],
        "meshes": [],
        "nodes": [],
    }
    bin_bytes = bytearray()

    fp_acc = KP._append_accessor(doc, bin_bytes, f_verts, "VEC3", KP.COMP_FLOAT, target=34962, include_minmax=True)
    fi_acc = KP._append_accessor(doc, bin_bytes, f_faces.reshape(-1), "SCALAR", KP.COMP_UINT, target=34963)
    wp_acc = KP._append_accessor(doc, bin_bytes, w_verts, "VEC3", KP.COMP_FLOAT, target=34962, include_minmax=True)
    wi_acc = KP._append_accessor(doc, bin_bytes, w_faces.reshape(-1), "SCALAR", KP.COMP_UINT, target=34963)

    doc["meshes"].append({"name": "CW_Floor_Nav", "primitives": [{"attributes": {"POSITION": fp_acc}, "indices": fi_acc, "mode": 4}]})
    doc["meshes"].append({"name": "CW_Wall_Collider", "primitives": [{"attributes": {"POSITION": wp_acc}, "indices": wi_acc, "mode": 4}]})

    children = [1, 2]
    doc["nodes"].append(
        {
            "name": f"CW_Room_{spec['room_id']}",
            "children": children,
            "extras": {
                "cw_schema_version": "1.0",
                "cwKind": "roomRoot",
                "roomId": spec["room_id"],
                "roomName": spec["room_name"],
                "cellSizeMeters": 0.10,
                "reachableCellCount": 1600,
            },
        }
    )
    doc["nodes"].append({"name": "CW_Floor_Nav", "mesh": 0, "extras": {"cwKind": "floorNav", "roomId": spec["room_id"]}})
    doc["nodes"].append({"name": "CW_Wall_Collider", "mesh": 1, "extras": {"cwKind": "wallCollider", "roomId": spec["room_id"]}})

    children.append(len(doc["nodes"]))
    doc["nodes"].append(
        {
            "name": "CW_Spawn",
            "translation": list(spec["spawn_pose"]["position"]),
            "rotation": AR._yaw_deg_quat_xyzw(spec["spawn_pose"]["yaw_deg"]),
            "extras": {"cw_schema_version": "1.0", "cwKind": "spawn", "roomId": spec["room_id"]},
        }
    )
    for from_room, ep in spec["entry_poses"].items():
        children.append(len(doc["nodes"]))
        doc["nodes"].append(
            {
                "name": f"CW_Entry_{from_room}",
                "translation": list(ep["position"]),
                "rotation": AR._yaw_deg_quat_xyzw(ep["yaw_deg"]),
                "extras": {"cw_schema_version": "1.0", "cwKind": "entry", "roomId": spec["room_id"], "fromRoomId": from_room},
            }
        )
    for ex_id, pinfo in spec["portals"].items():
        children.append(len(doc["nodes"]))
        p_tr = [float(pinfo["position"][0]) + float(shift_portal_x), float(pinfo["position"][1]), float(pinfo["position"][2])]
        doc["nodes"].append(
            {
                "name": f"CW_Portal_{ex_id}",
                "translation": p_tr,
                "extras": {
                    "cw_schema_version": "1.0",
                    "cwKind": "portal",
                    "roomId": spec["room_id"],
                    "exitId": ex_id,
                    "targetRoomId": pinfo["target_room_id"],
                    "walkThroughEnabled": True,
                },
            }
        )
    KP.write_glb(out_path, doc, bin_bytes)


def test_t132_dual_collision_coregistration_and_falsification(tmp_path):
    kit_dir = tmp_path / "kit"
    RC.build_parametric_kit(kit_dir, tex_res=64, portal_open_w_m=1.60)
    slice_dir = tmp_path / "slice"
    sl = RC.compile_two_room_slice(slice_dir, kit_dir)

    spec_a_p = Path(sl["rooms"]["vestibule"]["spec_path"])
    spec_b_p = Path(sl["rooms"]["sanctum"]["spec_path"])
    spec_a = json.loads(spec_a_p.read_text(encoding="utf-8"))
    spec_b = json.loads(spec_b_p.read_text(encoding="utf-8"))

    cw_a = tmp_path / "vestibule.collision.glb"
    cw_b = tmp_path / "sanctum.collision.glb"
    _write_synthetic_cw_collision_glb(cw_a, spec_a)
    _write_synthetic_cw_collision_glb(cw_b, spec_b)

    rep = VDC.check_two_room_coregistration(spec_a_p, cw_a, spec_b_p, cw_b)
    assert rep["ok"] is True
    assert rep["room_a"]["wall_xz_p90_drift_m"] <= 0.05
    assert rep["room_b"]["wall_xz_p90_drift_m"] <= 0.05
    assert rep["readiness_states"] == {
        "numeric_diagnostics": "passed",
        "captured_reconstruction": "not_evaluated",
        "visual_acceptance": "pending_human_review",
    }

    # Falsification 1: shifting CW_Portal marker by +0.35 m (> 0.10 m WalkGrid cell) MUST fail
    cw_a_shifted = tmp_path / "vestibule_shifted_portal.collision.glb"
    _write_synthetic_cw_collision_glb(cw_a_shifted, spec_a, shift_portal_x=0.35)
    with pytest.raises(SystemExit) as exc_shift:
        VDC.check_two_room_coregistration(spec_a_p, cw_a_shifted, spec_b_p, cw_b)
    assert "ANDON:" in str(exc_shift.value)
    assert "CW_Portal_" in str(exc_shift.value)

    # Falsification 2: sealing CW_Wall_Collider across the doorway while CW_Floor_Nav and CW_Portal_* remain MUST fail
    cw_a_sealed = tmp_path / "vestibule_sealed_portal.collision.glb"
    _write_synthetic_cw_collision_glb(cw_a_sealed, spec_a, seal_portal=True)
    with pytest.raises(SystemExit) as exc_sealed:
        VDC.check_two_room_coregistration(spec_a_p, cw_a_sealed, spec_b_p, cw_b)
    assert "ANDON:" in str(exc_sealed.value)
    assert "blocks walk-through passage" in str(exc_sealed.value)


def test_t132_blender53_border_lock_lod_and_capture_smoke(tmp_path):
    blender_exe = _find_blender_exe()
    if blender_exe is None:
        pytest.skip("Blender 5.2/5.3 binary not installed on this runner")

    kit_dir = tmp_path / "kit"
    manifest = RC.build_parametric_kit(kit_dir, tex_res=64, portal_open_w_m=1.60)
    portal_glb = manifest["modules"]["Wall_Portal_4m"]["glb"]
    lod1_glb = tmp_path / "Wall_Portal_4m_lod1.glb"
    lod2_glb = tmp_path / "Wall_Portal_4m_lod2.glb"
    lod_json = tmp_path / "lod_receipt.json"

    proc_lod = subprocess.run(
        [
            blender_exe,
            "--background",
            "--python",
            str(TOOLS / "_blender_lod.py"),
            "--",
            "--glb",
            str(portal_glb),
            "--out-lod1",
            str(lod1_glb),
            "--out-lod2",
            str(lod2_glb),
            "--border-lock-tol-m",
            "0.0005",
            "--json-out",
            str(lod_json),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=180,
    )
    assert proc_lod.returncode == 0, f"_blender_lod.py failed:\n{proc_lod.stdout}\n{proc_lod.stderr}"
    lod_rec = json.loads(lod_json.read_text(encoding="utf-8"))
    assert lod_rec["lod1_meter_drift_m"] <= 0.0005
    assert lod_rec["lod2_meter_drift_m"] <= 0.0005

    # Also prove headless Blender room assembly + RUB glTF round-trip + 2-frame ~22 mm render
    slice_dir = tmp_path / "slice"
    sl = RC.compile_two_room_slice(slice_dir, kit_dir)
    spec_a_p = sl["rooms"]["vestibule"]["spec_path"]
    bl_glb = tmp_path / "vestibule_blender_assembled.glb"
    frames_dir = tmp_path / "vestibule_frames"

    proc_asm = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "assemble_room.py"),
            "--spec",
            str(spec_a_p),
            "--blender-exe",
            blender_exe,
            "--blender-out-glb",
            str(bl_glb),
            "--render-dir",
            str(frames_dir),
            "--engine",
            "BLENDER_WORKBENCH",
            "--res-percent",
            "25",
            "--max-frames",
            "2",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=180,
    )
    assert proc_asm.returncode == 0, f"assemble_room.py Blender failed:\n{proc_asm.stdout}\n{proc_asm.stderr}"
    assert bl_glb.is_file()
    assert (frames_dir / "frame_0000.png").is_file()
    assert (frames_dir / "frame_0001.png").is_file()


def test_t132_live_charter_worlds_pose_health_walkgrid_and_collision_bridge(tmp_path):
    cw_repo = _find_charter_worlds_repo()
    node_exe = shutil.which("node")
    if cw_repo is None or node_exe is None:
        pytest.skip("Local charter-worlds checkout or Node.js not present")
    if not (cw_repo / "dist" / "server" / "colmap-health.js").is_file():
        pytest.skip("charter-worlds dist/ build not present")

    kit_dir = tmp_path / "kit"
    RC.build_parametric_kit(kit_dir, tex_res=64, portal_open_w_m=1.60)
    slice_dir = tmp_path / "slice"
    sl = RC.compile_two_room_slice(slice_dir, kit_dir)

    # Run real charter-worlds dist modules on BOTH compiled rooms:
    # 1. parseCaptureJsonPoses on capture.json
    # 2. analyzeColmapPoseHealth on colmap_sparse (cameras.txt + images.txt + points3D.txt)
    # 3. extractWalkGrid on dense floor+wall surfel cloud + buildRoomCollisionGlb -> room.collision.glb
    bridge_mjs = tmp_path / "cw_bridge.mjs"
    bridge_mjs.write_text(
        """
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { join } from 'node:path';

const cwDist = process.argv[2];
const sliceManifestPath = process.argv[3];
const outDir = process.argv[4];

const parser = await import(pathToFileURL(join(cwDist, 'server', 'colmap-parser.js')).href);
const health = await import(pathToFileURL(join(cwDist, 'server', 'colmap-health.js')).href);
const walkGridMod = await import(pathToFileURL(join(cwDist, 'shared', 'walk-grid.js')).href);
const glbWriter = await import(pathToFileURL(join(cwDist, 'shared', 'glb-writer.js')).href);

const slice = JSON.parse(readFileSync(sliceManifestPath, 'utf8'));
const report = {};

for (const [roomId, rinfo] of Object.entries(slice.rooms)) {
  const spec = JSON.parse(readFileSync(rinfo.spec_path, 'utf8'));
  const capRaw = JSON.parse(readFileSync(rinfo.capture_json, 'utf8'));
  const parsedCap = parser.parseCaptureJsonPoses(capRaw);

  const cams = parser.parseColmapCamerasTxt(readFileSync(join(rinfo.colmap_sparse_dir, 'cameras.txt'), 'utf8'));
  const imgs = parser.parseColmapImagesTxt(readFileSync(join(rinfo.colmap_sparse_dir, 'images.txt'), 'utf8'));
  const pts = parser.parseColmapPoints3DTxt(readFileSync(join(rinfo.colmap_sparse_dir, 'points3D.txt'), 'utf8'));
  const hRep = health.analyzeColmapPoseHealth({ cameras: cams, images: imgs, points3D: pts });

  // Synthesize dense surfel cloud matching the assembled room's interior floor & 0.5m walls (with doorway opening)
  const lo = spec.interior_bounds_rub.min;
  const hi = spec.interior_bounds_rub.max;
  const fy = spec.floor_elevation_m;
  const portalKey = Object.keys(spec.portals)[0];
  const portal = spec.portals[portalKey];
  const portalIsNorth = Math.abs(portal.position[2] - (lo[2] - 0.25)) < 0.30;

  const pos = [];
  // Dense 5 cm floor surfels across interior + doorway passage
  const zFloorMin = portalIsNorth ? lo[2] - 0.45 : lo[2];
  const zFloorMax = portalIsNorth ? hi[2] : hi[2] + 0.45;
  for (let x = lo[0] + 0.025; x <= hi[0] - 0.025; x += 0.05) {
    for (let z = zFloorMin; z <= zFloorMax; z += 0.05) {
      const inDoorTunnel = (z < lo[2] || z > hi[2]);
      if (inDoorTunnel && (x < 1.20 || x > 2.80)) continue;
      pos.push([x, fy, z]);
    }
  }
  // Headroom wall obstacle surfels along North, South, West, East inner wall bands
  for (let y = fy + 0.45; y <= fy + 1.65; y += 0.20) {
    for (let z = lo[2]; z <= hi[2]; z += 0.08) {
      pos.push([lo[0] - 0.08, y, z]);
      pos.push([hi[0] + 0.08, y, z]);
    }
    for (let x = lo[0]; x <= hi[0]; x += 0.08) {
      const inDoorGap = (x >= 1.20 && x <= 2.80);
      if (!(portalIsNorth && inDoorGap)) pos.push([x, y, lo[2] - 0.08]);
      if (!(!portalIsNorth && inDoorGap)) pos.push([x, y, hi[2] + 0.08]);
    }
  }

  const count = pos.length;
  const positions = new Float32Array(count * 3);
  const scales = new Float32Array(count * 3);
  const rotations = new Float32Array(count * 4);
  const colors = new Uint8Array(count * 4);
  for (let i = 0; i < count; i++) {
    positions[i * 3] = pos[i][0];
    positions[i * 3 + 1] = pos[i][1];
    positions[i * 3 + 2] = pos[i][2];
    scales[i * 3] = 0.035;
    scales[i * 3 + 1] = 0.015;
    scales[i * 3 + 2] = 0.035;
    rotations[i * 4] = 1.0;
    colors[i * 4] = 140;
    colors[i * 4 + 1] = 135;
    colors[i * 4 + 2] = 128;
    colors[i * 4 + 3] = 245;
  }

  const spawnPose = {
    position: spec.spawn_pose.position,
    yawDeg: spec.spawn_pose.yaw_deg,
    moveRadiusMeters: spec.spawn_pose.move_radius_m,
  };
  const entryPoses = {};
  for (const [fromId, ep] of Object.entries(spec.entry_poses)) {
    entryPoses[fromId] = { position: ep.position, yawDeg: ep.yaw_deg, moveRadiusMeters: ep.move_radius_m };
  }
  const portalAnchors = {
    [portalKey]: {
      position: portal.position,
      triggerRadiusMeters: portal.trigger_radius_m,
      walkThroughEnabled: true,
      label: portalKey,
    },
  };

  const wgRes = walkGridMod.extractWalkGrid(
    { count, shDegree: 0, positions, scales, rotations, colors },
    { spawnPose, entryPoses, portalAnchors, captureEnvelope: hRep.captureEnvelope },
  );

  const roomNode = {
    id: roomId,
    name: spec.room_name,
    interactables: [],
    occupants: [],
    neural: {
      bakedSplat: {
        spawnPose,
        entryPoses,
        portalAnchors,
        hotspotAnchors: {},
        occupantAnchors: {},
      },
    },
  };
  const roomExits = [
    {
      id: portalKey,
      fromRoomId: roomId,
      toRoomId: portal.target_room_id,
      transitionLabel: portalKey,
    },
  ];
  const glbBytes = glbWriter.buildRoomCollisionGlb(roomNode, wgRes.walkGrid, wgRes.decoded, { roomExits });
  const outGlb = join(outDir, `${roomId}.collision.glb`);
  writeFileSync(outGlb, glbBytes);

  report[roomId] = {
    capturePoses: parsedCap.poses.length,
    healthStatus: hRep.status,
    healthBlocking: hRep.blocking,
    findings: hRep.findings,
    parallaxRatio: hRep.metrics.parallaxRatio,
    collapseRatio: hRep.metrics.collapseRatio,
    medianFocalPx: hRep.metrics.medianFocalPx,
    reachableCells: wgRes.walkGrid.reachableCellCount,
    collisionGlb: outGlb,
  };
}
writeFileSync(join(outDir, 'cw_bridge_report.json'), JSON.stringify(report, null, 2));
""",
        encoding="ascii",
    )

    cw_out = tmp_path / "cw_out"
    cw_out.mkdir(parents=True, exist_ok=True)
    proc_cw = subprocess.run(
        [
            node_exe,
            str(bridge_mjs),
            str(cw_repo / "dist"),
            str(slice_dir / "slice_manifest.json"),
            str(cw_out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=60,
    )
    assert proc_cw.returncode == 0, f"Charter Worlds bridge failed:\n{proc_cw.stdout}\n{proc_cw.stderr}"
    cw_rep = json.loads((cw_out / "cw_bridge_report.json").read_text(encoding="utf-8"))

    for room_id in ("vestibule", "sanctum"):
        r = cw_rep[room_id]
        assert r["capturePoses"] == 36
        assert r["healthStatus"] == "ok", f"{room_id} pose health findings: {r['findings']}"
        assert r["healthBlocking"] is False
        assert r["findings"] == []
        assert r["parallaxRatio"] >= 0.40
        assert r["collapseRatio"] >= 0.80
        assert abs(r["medianFocalPx"] - 976.73) <= 1e-3
        assert r["reachableCells"] >= 1400

    # Now verify real Charter Worlds room.collision.glb against Facet _COL via verify_dual_collision.py!
    dual_rep = VDC.check_two_room_coregistration(
        sl["rooms"]["vestibule"]["spec_path"],
        cw_rep["vestibule"]["collisionGlb"],
        sl["rooms"]["sanctum"]["spec_path"],
        cw_rep["sanctum"]["collisionGlb"],
    )
    assert dual_rep["ok"] is True
    assert dual_rep["room_a"]["wall_xz_p90_drift_m"] <= 0.10
    assert dual_rep["room_b"]["wall_xz_p90_drift_m"] <= 0.10


@pytest.mark.parametrize("mode,flags,envx", MODES, ids=[m[0] for m in MODES])
def test_t132_cli_refusals_survive_python_optimize(mode, flags, envx, tmp_path):
    env = os.environ.copy()
    env.pop("PYTHONOPTIMIZE", None)
    env.update(envx)

    cases = [
        (TOOLS / "room_compiler.py", ["compile-slice", "--out-dir", str(tmp_path / "o"), "--kit-dir", str(tmp_path / "missing")]),
        (TOOLS / "assemble_room.py", ["--spec", str(tmp_path / "missing.spec.json")]),
        (
            TOOLS / "verify_dual_collision.py",
            ["--spec-a", str(tmp_path / "missing.json"), "--cw-collision-a", str(tmp_path / "missing.glb"), "--spec-b", str(tmp_path / "only_b.json")],
        ),
    ]
    for script, cli_args in cases:
        proc = subprocess.run(
            [sys.executable] + list(flags) + [str(script)] + cli_args,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
        assert proc.returncode != 0
        assert "ANDON:" in (proc.stdout + proc.stderr), f"{script.name} failed without ANDON under {mode}"
