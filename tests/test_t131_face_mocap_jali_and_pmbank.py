"""T131 - Stage 5 face_mocap_bake.py: 1-Euro filter, monocular compensators, JALI /p,b,m/ 3D lock, capture CLI, and FACE_PMBANK_v1."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import py_compile
import re
import subprocess
import sys

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import face_mocap_bake as fmb  # noqa: E402
import face_muscle_rig as fmr  # noqa: E402
import hand_face_rig as hfr  # noqa: E402
from test_t129_face_muscle_rig_and_oral_pocket import _build_double_wall_hero_glb  # noqa: E402


def test_t131_face_mocap_bake_hygiene_ascii_and_no_banned_words() -> None:
    word_re = re.compile(r"\b(verified|shipped|works|decisive|validated|proven)\b", re.IGNORECASE)
    p = TOOLS / "face_mocap_bake.py"
    txt = p.read_bytes().decode("ascii")
    py_compile.compile(str(p), doraise=True)
    m = word_re.search(txt)
    assert m is None, f"Banned word {m.group(0)!r} in face_mocap_bake.py"
    tree = ast.parse(txt, filename=str(p))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            msg_src = ast.unparse(node.msg) if node.msg is not None else ""
            assert "ANDON" not in msg_src


def test_t131_five_region_1euro_cuts_stationary_jitter_while_preserving_fast_blink_peak() -> None:
    fps = 60.0
    n = 180
    rng = np.random.default_rng(42)
    t = np.arange(n, dtype=np.float64) / fps
    clean_blink = np.exp(-(((t - 2.0) / 0.045) ** 2))
    noisy_blink = clean_blink + rng.normal(0.0, 0.025, size=n)
    noisy_brow = rng.normal(0.15, 0.030, size=n)

    filtered = fmb.filter_multichannel_tracks(
        {"blink_l": noisy_blink, "brow_up": noisy_brow},
        fps=fps,
        zero_phase_offline=False,
    )
    raw_std = float(np.std(noisy_brow))
    filt_std = float(np.std(filtered["brow_up"]))
    assert filt_std < 0.45 * raw_std, (filt_std, raw_std)
    assert float(np.max(filtered["blink_l"])) >= 0.90


def test_t131_monocular_compensators_glare_gating_optional_yaw_and_antagonism() -> None:
    n = 60
    gl = np.full(n, 0.05, dtype=np.float64)
    gr = np.full(n, 0.04, dtype=np.float64)
    gl[25] = 0.65

    yaw = np.full(n, math.radians(66.0), dtype=np.float64)
    sm_l = np.full(n, 0.80, dtype=np.float64)
    sm_r = np.full(n, 0.10, dtype=np.float64)
    rms = np.full(n, -55.0, dtype=np.float64)
    jaw_drift = np.full(n, 0.08, dtype=np.float64)

    comp_off, diag_off = fmb.apply_monocular_compensators(
        {
            "gaze_yaw_l_rad": gl,
            "gaze_yaw_r_rad": gr,
            "head_yaw_rad": yaw,
            "mouth_smile_l": sm_l,
            "mouth_smile_r": sm_r,
            "jaw_open": jaw_drift,
        },
        fps=60.0,
        enable_yaw_symmetry_rolloff=False,
        audio_rms_dbfs=rms,
    )
    assert diag_off["glare_gated_frames_l"] >= 1
    assert abs(float(comp_off["gaze_yaw_l_rad"][25]) - 0.05) < 0.03
    assert float(comp_off["mouth_smile_r"][10]) == pytest.approx(0.10)
    assert diag_off["silent_pause_clamped_frames"] > 20
    assert float(comp_off["jaw_open"][-1]) < 0.02

    comp_on, diag_on = fmb.apply_monocular_compensators(
        {"head_yaw_rad": yaw, "mouth_smile_l": sm_l, "mouth_smile_r": sm_r},
        enable_yaw_symmetry_rolloff=True,
    )
    assert diag_on["yaw_synthesized_frames"] == n
    assert float(comp_on["mouth_smile_r"][10]) > 0.55

    ant = fmb.enforce_muscular_antagonism(
        {"blink_l": np.array([1.0, 0.0]), "eye_wide_l": np.array([0.9, 0.9])}
    )
    assert float(ant["eye_wide_l"][0]) == 0.0
    assert float(ant["eye_wide_l"][1]) == pytest.approx(0.9)


def test_t131_jali_order_invariance_3d_stomion_closure_correctives_and_pmbank_roundtrip(tmp_path: Path) -> None:
    events = [
        ("AA", 0.10, 0.35),
        ("PBM", 0.45, 0.55),
        ("UW", 0.65, 0.95),
    ]
    sp_warden = fmb.synthesize_jali_coarticulated_speech(events, duration_s=1.2, fps=60.0, profile_id="warden")
    sp_warden_rev = fmb.synthesize_jali_coarticulated_speech(
        list(reversed(events)), duration_s=1.2, fps=60.0, profile_id="warden"
    )
    # Order-invariant simultaneous Cohen-Massaro dominance blending
    np.testing.assert_allclose(sp_warden["jaw_open"], sp_warden_rev["jaw_open"], atol=1e-9)
    np.testing.assert_allclose(sp_warden["mouth_close"], sp_warden_rev["mouth_close"], atol=1e-9)

    sp_drell = fmb.synthesize_jali_coarticulated_speech(events, duration_s=1.2, fps=60.0, profile_id="drell")

    pbm_frame = 30
    aa_frame = 13
    assert float(sp_warden["track_aperture_proxy"][pbm_frame]) == 0.0
    assert float(sp_warden["mouth_close"][pbm_frame]) >= float(sp_warden["jaw_open"][pbm_frame])
    assert float(sp_warden["jaw_open"][aa_frame]) > float(sp_drell["jaw_open"][aa_frame]) * 1.4

    # Closed rest-to-rest loop (start == end -> chord_len == 0) MUST refuse rather than inflating path ratio; non-closed V-C-V span (AA->PBM->UW) > 1.25
    r_pearson = fmb.compute_trajectory_pearson_r(sp_warden["jaw_open"], sp_drell["jaw_open"])
    assert 0.85 <= r_pearson <= 1.0
    sp_closed = {
        k: np.concatenate([np.zeros(1, dtype=np.float64), np.asarray(v, dtype=np.float64), np.zeros(1, dtype=np.float64)])
        for k, v in sp_warden.items()
        if k in ("jaw_open", "mouth_funnel", "mouth_stretch", "mouth_close")
    }
    with pytest.raises(SystemExit) as exc_closed:
        fmb.compute_piecewise_lip_path_ratio(sp_closed)
    assert exc_closed.value.code == 4
    r_pw_path = fmb.compute_piecewise_lip_path_ratio(sp_warden, start_frame=aa_frame, end_frame=48)
    assert 1.25 < r_pw_path < 10.0

    # All 4 quadratic correctives populate (corr_jaw_close, corr_jaw_funnel, corr_jaw_smile_l, corr_jaw_smile_r)
    q_probe = fmb.populate_quadratic_correctives(
        {
            "jaw_open": np.array([0.8]),
            "mouth_close": np.array([0.7]),
            "mouth_funnel": np.array([0.6]),
            "mouth_smile_l": np.array([0.75]),
            "mouth_smile_r": np.array([0.65]),
        }
    )
    assert float(q_probe["corr_jaw_close"][0]) == pytest.approx(0.56)
    assert float(q_probe["corr_jaw_funnel"][0]) == pytest.approx(0.48)
    assert float(q_probe["corr_jaw_smile_l"][0]) == pytest.approx(0.60)
    assert float(q_probe["corr_jaw_smile_r"][0]) == pytest.approx(0.52)

    # Character Neuromuscular Signatures differentiate Drell vs Warden lateral smirk direction
    base_smile = {"mouth_smile_l": np.array([0.6]), "mouth_smile_r": np.array([0.6])}
    drell_act = fmb.apply_character_neuromuscular_signature(base_smile, "drell")
    warden_act = fmb.apply_character_neuromuscular_signature(base_smile, "warden")
    assert float(drell_act["mouth_smile_r"][0]) > float(drell_act["mouth_smile_l"][0])
    assert float(warden_act["mouth_smile_l"][0]) > float(warden_act["mouth_smile_r"][0])

    # Build rigged GLB + extract real asset-measured craniofacial metrics (non-0.063 custom IOD!)
    in_glb, bdoc = _build_double_wall_hero_glb(tmp_path / "hero_bake_in.glb", double_wall=False)
    # Widen eye centers to 74 mm IOD so asset-measured IOD != 0.063 m default is directly tested
    bdoc["points"]["eye_center_r"]["position_m"] = [-0.037, 1.585, 0.082]
    bdoc["points"]["eye_center_l"]["position_m"] = [0.037, 1.585, 0.082]
    bdoc["frames"]["socket_eye_r"]["origin_m"] = [-0.037, 1.585, 0.082]
    bdoc["frames"]["socket_eye_l"]["origin_m"] = [0.037, 1.585, 0.082]

    cranio = fmb.extract_craniofacial_metrics(bdoc)
    assert abs(cranio["iod_m"] - 0.074) < 1e-4
    assert cranio["rho_mouth"] != 1.0 and cranio["rho_lower"] != 1.0 and cranio["rho_jaw"] != 1.0

    # Inject vertical gaze_pitch_rad and horizontal vergence to prove 2-DOF eye rotation baking
    sp_warden["gaze_pitch_rad"] = np.full(len(sp_warden["jaw_open"]), 0.20, dtype=np.float64)
    sp_warden["gaze_yaw_rad"] = np.full(len(sp_warden["jaw_open"]), 0.12, dtype=np.float64)
    sp_warden["gaze_vergence_rad"] = np.full(len(sp_warden["jaw_open"]), 0.05, dtype=np.float64)

    # 1,200-byte SIMD-aligned FACE_PMBANK_v1 pack/unpack with dynamic flags, real cal10, & worst-event max_abs_err
    blob = fmb.pack_face_pmbank_v1(
        sp_warden,
        fps=60.0,
        profile_id="warden",
        binding_doc=bdoc,
        cyclic=True,
    )
    assert len(blob) == 1200 and (len(blob) % 16) == 0
    unpacked = fmb.unpack_face_pmbank_v1(blob)
    assert unpacked["fps"] == 60.0
    assert abs(unpacked["iod_m"] - 0.074) < 1e-3
    assert (unpacked["flags"] & 1) != 0 and (unpacked["flags"] & 2) != 0 and (unpacked["flags"] & 4) != 0
    assert unpacked["craniofacial_ratios"]["rho_mouth"] == pytest.approx(cranio["rho_mouth"], rel=1e-3)
    # Worst-event transient & RMS round-trip error check on K=8 Fourier FACE_PMBANK_v1 channels
    for ch_key in ("jaw_open", "mouth_close", "mouth_funnel"):
        diff = np.abs(sp_warden[ch_key] - unpacked["tracks"][ch_key])
        max_err = float(np.max(diff))
        rms_err = float(np.sqrt(np.mean(np.square(diff))))
        assert max_err < 0.10, (ch_key, max_err)
        assert rms_err < 0.03, (ch_key, rms_err)

    tampered = bytearray(blob)
    tampered[200] ^= 0x5A
    with pytest.raises(SystemExit) as exc:
        fmb.unpack_face_pmbank_v1(bytes(tampered))
    assert exc.value.code == 4

    # End-to-end 60 Hz glTF animation baking + TRUE 3D deformed mesh stomion separation measurement!
    rig_glb = tmp_path / "hero_bake_rigged.glb"
    fmr.compile_face_muscle_rig(in_glb, out_glb_path=rig_glb, binding_doc=bdoc, face_tier="tier2_anatomical_32")
    anim_glb = tmp_path / "hero_bake_60hz.glb"
    bake_info = fmb.bake_gltf_facial_animation(rig_glb, anim_glb, sp_warden, fps=60.0)
    assert bake_info["frames"] == 72
    assert abs(bake_info["iod_m"] - 0.074) < 1e-4
    assert bake_info["gltf_channels_written"] == 5

    # Verify non-zero X-component in baked eye quaternion from gaze_pitch_rad = +0.20 rad
    doc_out, bin_out, _ = hfr.read_glb(anim_glb)
    eye_rot_acc = doc_out["animations"][0]["samplers"][3]["output"]
    eye_quats = hfr.read_accessor(doc_out, bin_out, eye_rot_acc)
    assert abs(float(eye_quats[0, 0])) > 0.08  # pitch around local X axis!

    # Measure actual deformed 3D world-space stomion lip separation (vertical, Euclidean, and nearest central rim) + 3D V-C-V path ratio
    stomion_3d = fmb.measure_baked_glb_stomion_aperture_m(anim_glb)
    ap_mm = np.asarray(stomion_3d["aperture_y_m"], dtype=np.float64) * 1000.0
    euc_mm = np.asarray(stomion_3d["aperture_euclidean_m"], dtype=np.float64) * 1000.0
    rim_mm = np.asarray(stomion_3d["min_central_rim_distance_m"], dtype=np.float64) * 1000.0
    rest_mm = float(stomion_3d["rest_gap_y_m"]) * 1000.0
    assert float(ap_mm[aa_frame]) > rest_mm + 6.0, (ap_mm[aa_frame], rest_mm)
    assert float(ap_mm[pbm_frame]) <= rest_mm + 1.5, (ap_mm[pbm_frame], rest_mm)
    assert float(euc_mm[aa_frame]) >= float(ap_mm[aa_frame]) - 1e-6
    assert float(rim_mm[aa_frame]) > float(rim_mm[pbm_frame]) + 4.0
    vcv_3d = fmb.compute_3d_vcv_lip_path_ratio(stomion_3d, start_frame=aa_frame, end_frame=48)
    assert vcv_3d["chord_length_m"] > 0.003
    assert 1.15 < vcv_3d["path_ratio_3d"] < 12.0


def test_t131_captured_performance_cli_neutral_subtraction_and_craniofacial_retarget(tmp_path: Path) -> None:
    in_glb, bdoc = _build_double_wall_hero_glb(tmp_path / "cap_in.glb", double_wall=False)
    rig_glb = tmp_path / "cap_rig.glb"
    fmr.compile_face_muscle_rig(in_glb, out_glb_path=rig_glb, binding_doc=bdoc, face_tier="tier2_anatomical_32")

    # Build a 36-frame captured performance JSON with an elevated actor neutral baseline (frames 0..5)
    # followed by a fast blink (frame 15) and wide jaw opening (frame 26)
    cap_frames = []
    for fi in range(36):
        jaw = 0.08 + (0.62 if 22 <= fi <= 30 else 0.0)
        blink = 0.05 + (0.92 if 13 <= fi <= 17 else 0.0)
        cap_frames.append(
            {
                "blendshapes": {
                    "jawOpen": jaw,
                    "eyeBlinkLeft": blink,
                    "eyeBlinkRight": blink,
                    "mouthSmileLeft": 0.04 + (0.45 if fi >= 20 else 0.0),
                    "mouthSmileRight": 0.04 + (0.45 if fi >= 20 else 0.0),
                    "eyeLookOutLeft": 0.25 if fi >= 18 else 0.0,
                    "eyeLookInRight": 0.25 if fi >= 18 else 0.0,
                    "eyeLookUpLeft": 0.20 if fi >= 18 else 0.0,
                    "eyeLookUpRight": 0.20 if fi >= 18 else 0.0,
                }
            }
        )
    cap_json = tmp_path / "actor_capture.json"
    cap_json.write_text(json.dumps({"fps": 60.0, "frames": cap_frames}), encoding="ascii")

    out_glb = tmp_path / "cap_baked_60hz.glb"
    out_pmbank = tmp_path / "cap_baked.pmbank"
    res = subprocess.run(
        [
            sys.executable,
            "-O",
            str(TOOLS / "face_mocap_bake.py"),
            "--glb",
            str(rig_glb),
            "--capture-json",
            str(cap_json),
            "--neutral-frames",
            "6",
            "--profile",
            "warden",
            "--out-glb",
            str(out_glb),
            "--out-pmbank",
            str(out_pmbank),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert "FACE_MOCAP_BAKE_OK" in res.stdout
    assert "mode=capture" in res.stdout
    assert out_glb.is_file() and out_pmbank.is_file() and out_pmbank.stat().st_size == 1200

    # Verify neutral baseline subtraction zeroed frame 0 in the baked GLB morph track while preserving the jaw peak!
    doc_cap, bin_cap, _ = hfr.read_glb(out_glb)
    hm_cap = [m for m in doc_cap["meshes"] if m.get("name") == "hero_head_mesh"][0]
    tn_cap = hm_cap["extras"]["targetNames"]
    jaw_t_idx = tn_cap.index("jaw_open")
    w_acc_cap = doc_cap["animations"][0]["samplers"][0]["output"]
    w_baked = hfr.read_accessor(doc_cap, bin_cap, w_acc_cap).reshape(36, len(tn_cap))
    assert float(w_baked[0, jaw_t_idx]) < 0.01
    assert float(np.max(w_baked[:, jaw_t_idx])) > 0.45

    unp = fmb.unpack_face_pmbank_v1(out_pmbank.read_bytes())
    assert float(np.max(unp["tracks"]["jaw_open"])) > 0.40

    # When rig-local LiteRT task bundle & portrait fixture are supplied, also exercise --capture-frames-dir image ingestion
    import os
    task_env = os.environ.get("FACET_FACE_LANDMARKER_TASK", "")
    port_env = os.environ.get("FACET_PORTRAIT_FIXTURE", "")
    if task_env and port_env and Path(task_env).is_file() and Path(port_env).is_file():
        from PIL import Image
        frames_dir = tmp_path / "portrait_seq"
        frames_dir.mkdir(parents=True, exist_ok=True)
        base_im = np.asarray(Image.open(port_env).convert("RGB"), dtype=np.uint8)
        for idx_f in range(8):
            gain = 1.0 + 0.015 * math.sin(idx_f)
            arr_f = np.clip(base_im.astype(np.float64) * gain, 0, 255).astype(np.uint8)
            Image.fromarray(arr_f, mode="RGB").save(frames_dir / f"frame_{idx_f:03d}.png")
        out_img_glb = tmp_path / "cap_frames_baked.glb"
        res_img = subprocess.run(
            [
                sys.executable,
                "-O",
                str(TOOLS / "face_mocap_bake.py"),
                "--glb",
                str(rig_glb),
                "--capture-frames-dir",
                str(frames_dir),
                "--task-bundle",
                task_env,
                "--neutral-frames",
                "4",
                "--out-glb",
                str(out_img_glb),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=90,
        )
        assert res_img.returncode == 0, res_img.stderr + res_img.stdout
        assert "FACE_MOCAP_BAKE_OK" in res_img.stdout and out_img_glb.is_file()
