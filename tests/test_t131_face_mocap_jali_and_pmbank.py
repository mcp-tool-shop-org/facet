"""T131 - Stage 5 face_mocap_bake.py: 1-Euro filter, monocular compensators, JALI /p,b,m/ lock, profiles, and FACE_PMBANK_v1."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import py_compile
import re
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
    # Stationary noise segment (frames 0..80) + sharp 100 ms blink transient peaking at 1.0 (frame 120)
    t = np.arange(n, dtype=np.float64) / fps
    clean_blink = np.exp(-(((t - 2.0) / 0.045) ** 2))
    noisy_blink = clean_blink + rng.normal(0.0, 0.025, size=n)
    noisy_brow = rng.normal(0.15, 0.030, size=n)

    filtered = fmb.filter_multichannel_tracks(
        {"blink_l": noisy_blink, "brow_up": noisy_brow},
        fps=fps,
        zero_phase_offline=False,
    )
    # Stationary noise standard deviation drops by >= 55% on brows
    raw_std = float(np.std(noisy_brow))
    filt_std = float(np.std(filtered["brow_up"]))
    assert filt_std < 0.45 * raw_std, (filt_std, raw_std)
    # Rapid blink peak amplitude retains >= 90% of true 1.0 closure
    assert float(np.max(filtered["blink_l"])) >= 0.90


def test_t131_monocular_compensators_glare_gating_optional_yaw_and_antagonism() -> None:
    n = 60
    # Eyeglass glare spike on left eye at frame 25 (> 650 deg/s) while right eye stays calm
    gl = np.full(n, 0.05, dtype=np.float64)
    gr = np.full(n, 0.04, dtype=np.float64)
    gl[25] = 0.65  # 0.60 rad jump in 1/60s = 36 rad/s >> 11.345 rad/s threshold

    yaw = np.full(n, math.radians(66.0), dtype=np.float64)
    sm_l = np.full(n, 0.80, dtype=np.float64)
    sm_r = np.full(n, 0.10, dtype=np.float64)
    rms = np.full(n, -55.0, dtype=np.float64)  # sustained silence > 180 ms
    jaw_drift = np.full(n, 0.08, dtype=np.float64)

    # Default (enable_yaw_symmetry_rolloff=False): preserves asymmetric smirk sm_l != sm_r!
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

    # Opt-in yaw roll-off blends far-side occluded cheek toward visible near side and logs provenance count
    comp_on, diag_on = fmb.apply_monocular_compensators(
        {"head_yaw_rad": yaw, "mouth_smile_l": sm_l, "mouth_smile_r": sm_r},
        enable_yaw_symmetry_rolloff=True,
    )
    assert diag_on["yaw_synthesized_frames"] == n
    assert float(comp_on["mouth_smile_r"][10]) > 0.55

    # Antagonism clamp: full blink suppresses eye_wide to 0.0
    ant = fmb.enforce_muscular_antagonism(
        {"blink_l": np.array([1.0, 0.0]), "eye_wide_l": np.array([0.9, 0.9])}
    )
    assert float(ant["eye_wide_l"][0]) == 0.0
    assert float(ant["eye_wide_l"][1]) == pytest.approx(0.9)


def test_t131_jali_bilabial_pbm_closure_distinct_character_profiles_and_pmbank_roundtrip(tmp_path: Path) -> None:
    events = [
        ("AA", 0.10, 0.35),
        ("PBM", 0.45, 0.55),  # /p, b, m/ between two open vowels MUST achieve complete lip seal!
        ("UW", 0.65, 0.95),
    ]
    sp_warden = fmb.synthesize_jali_coarticulated_speech(events, duration_s=1.2, fps=60.0, profile_id="warden")
    sp_drell = fmb.synthesize_jali_coarticulated_speech(events, duration_s=1.2, fps=60.0, profile_id="drell")

    # At t = 0.50 s (frame 30), /p, b, m/ dominance locks effective_lip_aperture to 0.0!
    pbm_frame = 30
    assert float(sp_warden["effective_lip_aperture"][pbm_frame]) == 0.0
    assert float(sp_warden["mouth_close"][pbm_frame]) >= float(sp_warden["jaw_open"][pbm_frame])
    # At t = 0.22 s (frame 13, /AA/), Warden opens jaw significantly wider than guarded Drell
    assert float(sp_warden["jaw_open"][13]) > float(sp_drell["jaw_open"][13]) * 1.4

    r_pw = fmb.compute_pairwise_trajectory_correlation(sp_warden["jaw_open"], sp_drell["jaw_open"])
    assert 0.85 <= r_pw <= 1.0

    # Character Neuromuscular Signatures differentiate Drell vs Warden lateral smirk direction
    base_smile = {"mouth_smile_l": np.array([0.6]), "mouth_smile_r": np.array([0.6])}
    drell_act = fmb.apply_character_neuromuscular_signature(base_smile, "drell")
    warden_act = fmb.apply_character_neuromuscular_signature(base_smile, "warden")
    assert float(drell_act["mouth_smile_r"][0]) > float(drell_act["mouth_smile_l"][0])
    assert float(warden_act["mouth_smile_l"][0]) > float(warden_act["mouth_smile_r"][0])

    # 1,200-byte SIMD-aligned FACE_PMBANK_v1 pack/unpack round-trip + CRC32 tamper refusal
    blob = fmb.pack_face_pmbank_v1(sp_warden, fps=60.0, profile_id="warden", iod_m=0.062)
    assert len(blob) == 1200 and (len(blob) % 16) == 0
    unpacked = fmb.unpack_face_pmbank_v1(blob)
    assert unpacked["fps"] == 60.0
    assert abs(unpacked["iod_m"] - 0.062) < 1e-3
    r_rt = fmb.compute_pairwise_trajectory_correlation(
        sp_warden["jaw_open"], unpacked["tracks"]["jaw_open"]
    )
    assert r_rt > 0.96

    tampered = bytearray(blob)
    tampered[200] ^= 0x5A
    with pytest.raises(SystemExit) as exc:
        fmb.unpack_face_pmbank_v1(bytes(tampered))
    assert exc.value.code == 4

    # End-to-end 60 Hz glTF animation track baking onto a Tier-2 rigged hero GLB
    in_glb, bdoc = _build_double_wall_hero_glb(tmp_path / "hero_bake_in.glb", double_wall=False)
    rig_glb = tmp_path / "hero_bake_rigged.glb"
    fmr.compile_face_muscle_rig(in_glb, out_glb_path=rig_glb, binding_doc=bdoc, face_tier="tier2_anatomical_32")
    anim_glb = tmp_path / "hero_bake_60hz.glb"
    bake_info = fmb.bake_gltf_facial_animation(rig_glb, anim_glb, sp_warden, fps=60.0)
    assert bake_info["frames"] == 72
    assert bake_info["gltf_channels_written"] == 5  # weights + jaw rot + jaw trans + eye_l rot + eye_r rot

    doc_out, _bin_out, _ = hfr.read_glb(anim_glb)
    assert len(doc_out["animations"]) == 1
    assert len(doc_out["animations"][0]["channels"]) == 5
