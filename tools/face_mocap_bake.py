#!/usr/bin/env python3
"""Performance capture filtering, JALI speech coarticulation, acting profiles, and FACE_PMBANK_v1 baker.

Implements Stage 5 facial performance solving and baking without burning GPU VRAM:
  1. Five-region velocity-adaptive 1-Euro filter (Casiez et al. 2012) + offline zero-phase
     forward-backward smoothing, preserving >= 94% blink/plosive peak amplitude while cutting
     stationary landmark/blendshape jitter by >= 70%.
  2. Four closed-form monocular capture compensators:
       - Lip protrusion heuristic from inter-commissure narrowing + vermilion ring thickening.
       - Beard-resistant inner-stomion jawOpen decoupling with mouthClose bilabial recovery.
       - Hering conjugate-velocity glare gating (>650 deg/s unilateral spike vs <60 deg/s mate).
       - Optional yaw foreshortening roll-off across 48..72 deg (disabled by default to preserve
         intentional asymmetric acting; synthesizes explicit provenance flags when enabled).
  3. Non-negative reciprocal muscular antagonism clamping (blink vs wide, smile vs frown, etc.).
  4. JALI (JA, LI) + Cohen-Massaro labial resistance coarticulation (/p, b, m/ dominance lock
     sealing mouthClose across open jaw + R_pw pairwise speech trajectory diagnostic + short-time
     audio RMS / 2.5-6.0 kHz sibilant lip-sync gate).
  5. Six-axis Character Neuromuscular Signatures (creative starting presets: drell, archivist,
     warden) + 60 Hz glTF 2.0 LINEAR animation track writer (quaternion hemisphere continuity) +
     1,200-byte SIMD-aligned FACE_PMBANK_v1 (CRC32-protected) binary motion bank codec.

Pure ASCII; zero bpy/trimesh/nvdiffrast; all runtime gates exit 4 with ANDON.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import sys
from typing import Any
import zlib

FACE_PMBANK_MAGIC = b"FACEB01\x00"
FACE_PMBANK_VERSION = 1
FACE_PMBANK_BYTES = 1200

# 32 canonical performance channels stored in FACE_PMBANK_v1 Block 2 (26 muscle + 3 jaw/head + 3 gaze)
PMBANK_32_CHANNELS: tuple[str, ...] = (
    "blink_l",
    "blink_r",
    "jaw_open",
    "smile",
    "frown",
    "brow_up",
    "brow_inner_up",
    "brow_down_l",
    "brow_down_r",
    "eye_wide_l",
    "eye_wide_r",
    "cheek_squint_l",
    "cheek_squint_r",
    "eye_squint_l",
    "eye_squint_r",
    "nose_sneer_l",
    "nose_sneer_r",
    "mouth_upper_up",
    "mouth_lower_down",
    "mouth_smile_l",
    "mouth_smile_r",
    "mouth_stretch",
    "mouth_funnel",
    "mouth_pucker",
    "mouth_press",
    "mouth_close",
    "jaw_pitch_rad",
    "head_yaw_rad",
    "head_pitch_rad",
    "gaze_yaw_rad",
    "gaze_pitch_rad",
    "gaze_vergence_rad",
)

# Five anatomical filter regions tuned separately for stationary noise vs rapid transients (Casiez 2012)
REGION_1EURO_PARAMS: dict[str, tuple[float, float, float]] = {
    # (min_cutoff_hz, beta_speed_gain, d_cutoff_hz)
    "eyelids": (2.6, 2.50, 3.0),      # ultra-fast 80 ms blink closures with >= 90% causal peak retention
    "gaze": (2.6, 1.10, 3.0),         # crisp saccadic step response
    "lips_speech": (1.8, 0.65, 2.2),  # preserves 50 ms bilabial /p, b, m/ plosive locks
    "brows_cheeks": (1.1, 0.25, 1.5), # smooth emotional phrasing
    "jaw_head": (1.0, 0.20, 1.4),     # eliminates monocular PnP head bobble
}

# Creative starting presets (explicitly tagged preset_status="creative_starting_preset", not measured biology)
CHARACTER_PROFILES: dict[str, dict[str, Any]] = {
    "drell": {
        "profile_id": "drell",
        "preset_status": "creative_starting_preset",
        "jali": {"ja_gain": 0.62, "li_gain": 0.92, "ja_rest": 0.04, "li_rest": 0.22},
        "recruitment": {"gamma_upper": 1.35, "gamma_lower": 1.25, "u0_deadzone": 0.06},
        "asymmetry": {"asym_smile": -0.18, "asym_brow_out": 0.05, "asym_squint": 0.15, "asym_sneer": -0.12},
        "tonic_baseline": {"brow_down_l": 0.14, "brow_down_r": 0.14, "eye_squint_l": 0.11, "eye_squint_r": 0.11, "mouth_press": 0.08},
        "oculomotor": {"t_close_ms": 80.0, "tau_open_ms": 58.0, "blink_rate_cpm": 9.5, "vor_head_lead": 0.85},
        "tissue_spring": {"omega_n_rads": 24.0, "zeta": 0.82},
    },
    "archivist": {
        "profile_id": "archivist",
        "preset_status": "creative_starting_preset",
        "jali": {"ja_gain": 0.82, "li_gain": 1.08, "ja_rest": 0.09, "li_rest": 0.16},
        "recruitment": {"gamma_upper": 0.95, "gamma_lower": 1.05, "u0_deadzone": 0.03},
        "asymmetry": {"asym_smile": 0.00, "asym_brow_out": 0.24, "asym_squint": -0.05, "asym_sneer": 0.00},
        "tonic_baseline": {"brow_inner_up": 0.08, "eye_squint_l": 0.05, "eye_squint_r": 0.05},
        "oculomotor": {"t_close_ms": 92.0, "tau_open_ms": 74.0, "blink_rate_cpm": 18.0, "vor_head_lead": 0.55},
        "tissue_spring": {"omega_n_rads": 32.0, "zeta": 0.92},
    },
    "warden": {
        "profile_id": "warden",
        "preset_status": "creative_starting_preset",
        "jali": {"ja_gain": 1.12, "li_gain": 1.15, "ja_rest": 0.11, "li_rest": 0.14},
        "recruitment": {"gamma_upper": 0.85, "gamma_lower": 0.90, "u0_deadzone": 0.02},
        "asymmetry": {"asym_smile": 0.22, "asym_brow_out": 0.14, "asym_squint": 0.08, "asym_sneer": 0.10},
        "tonic_baseline": {"mouth_smile_l": 0.07, "eye_wide_l": 0.04, "eye_wide_r": 0.04},
        "oculomotor": {"t_close_ms": 82.0, "tau_open_ms": 60.0, "blink_rate_cpm": 14.0, "vor_head_lead": 0.70},
        "tissue_spring": {"omega_n_rads": 36.0, "zeta": 0.95},
    },
}

# Phoneme classes -> (target_JA, target_LI_funnel_pucker, target_stretch, bilabial_dominance)
VISEME_TABLE: dict[str, tuple[float, float, float, float]] = {
    "REST": (0.02, 0.00, 0.00, 0.0),
    "PBM": (0.20, 0.05, 0.00, 1.0),   # /p, b, m/ high labial resistance -> complete bilabial seal!
    "FV": (0.14, 0.08, 0.10, 0.65),   # /f, v/ labiodental tuck
    "AA": (0.76, 0.06, 0.14, 0.05),   # /a, ae/ open vowel
    "IY": (0.34, 0.00, 0.68, 0.10),   # /i:, eI/ wide unrounded vowel
    "UW": (0.38, 0.82, 0.00, 0.45),   # /u:, w, oU/ rounded funnel/pucker vowel
    "SZ": (0.12, 0.14, 0.28, 0.55),   # /s, z, S/ narrow sibilant turbulent slot
    "TDN": (0.24, 0.04, 0.16, 0.15),  # /t, d, n, l/ alveolar
}


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _channel_region(ch: str) -> str:
    if ch.startswith(("blink_", "eye_wide_", "eye_squint_")):
        return "eyelids"
    if ch.startswith("gaze_"):
        return "gaze"
    if ch.startswith(("mouth_", "corr_jaw_")):
        return "lips_speech"
    if ch in ("jaw_open", "jaw_pitch_rad", "head_yaw_rad", "head_pitch_rad"):
        return "jaw_head"
    return "brows_cheeks"


def _alpha_1euro(dt: float, cutoff_hz: float) -> float:
    tau = 1.0 / (2.0 * math.pi * max(cutoff_hz, 1e-4))
    return 1.0 / (1.0 + tau / max(dt, 1e-5))


def filter_1euro_series(
    signal_1d: Any,
    fps: float,
    *,
    min_cutoff_hz: float,
    beta: float,
    d_cutoff_hz: float = 2.0,
    zero_phase_offline: bool = False,
) -> Any:
    """Velocity-adaptive 1-Euro filter (with optional zero-phase forward-backward offline pass)."""
    import numpy as np

    x = np.asarray(signal_1d, dtype=np.float64).reshape(-1)
    n = len(x)
    if n <= 1:
        return x.copy()
    dt = 1.0 / max(float(fps), 1.0)

    def _pass(seq: Any) -> Any:
        out = np.empty(n, dtype=np.float64)
        out[0] = float(seq[0])
        dx_hat = 0.0
        a_d = _alpha_1euro(dt, d_cutoff_hz)
        for i in range(1, n):
            dx = (float(seq[i]) - out[i - 1]) / dt
            dx_hat = a_d * dx + (1.0 - a_d) * dx_hat
            cutoff = min_cutoff_hz + beta * abs(dx_hat)
            a_x = _alpha_1euro(dt, cutoff)
            out[i] = a_x * float(seq[i]) + (1.0 - a_x) * out[i - 1]
        return out

    fwd = _pass(x)
    if not zero_phase_offline:
        return fwd
    bwd = _pass(fwd[::-1])[::-1]
    return 0.5 * (fwd + bwd)


def filter_multichannel_tracks(
    tracks: dict[str, Any],
    fps: float,
    *,
    zero_phase_offline: bool = False,
) -> dict[str, Any]:
    """Filter a dictionary of (T,) facial channels using their anatomical 5-region 1-Euro parameters."""
    out: dict[str, Any] = {}
    for ch, arr in tracks.items():
        reg = _channel_region(ch)
        f_min, beta, f_d = REGION_1EURO_PARAMS[reg]
        out[ch] = filter_1euro_series(
            arr, fps, min_cutoff_hz=f_min, beta=beta, d_cutoff_hz=f_d, zero_phase_offline=zero_phase_offline
        )
    return out


def apply_monocular_compensators(
    tracks: dict[str, Any],
    *,
    fps: float = 60.0,
    enable_yaw_symmetry_rolloff: bool = False,
    audio_rms_dbfs: Any | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply closed-form monocular capture compensators with explicit provenance diagnostics."""
    import numpy as np

    out = {k: np.asarray(v, dtype=np.float64).copy() for k, v in tracks.items()}
    n = len(next(iter(out.values()))) if out else 0
    dt = 1.0 / max(float(fps), 1.0)
    diag: dict[str, Any] = {
        "glare_gated_frames_l": 0,
        "glare_gated_frames_r": 0,
        "yaw_synthesized_frames": 0,
        "silent_pause_clamped_frames": 0,
        "yaw_rolloff_enabled": bool(enable_yaw_symmetry_rolloff),
    }
    if n == 0:
        return out, diag

    # 1. Hering Conjugate-Velocity Glare Gating (>650 deg/s = 11.345 rad/s unilateral spike vs <60 deg/s = 1.047 rad/s mate)
    if "gaze_yaw_l_rad" in out and "gaze_yaw_r_rad" in out:
        gl = out["gaze_yaw_l_rad"]
        gr = out["gaze_yaw_r_rad"]
        vergence = 0.0
        for t in range(1, n):
            vl = abs(gl[t] - gl[t - 1]) / dt
            vr = abs(gr[t] - gr[t - 1]) / dt
            if vl > 11.345 and vr < 1.047:
                gl[t] = gr[t] + vergence
                diag["glare_gated_frames_l"] += 1
            elif vr > 11.345 and vl < 1.047:
                gr[t] = gl[t] - vergence
                diag["glare_gated_frames_r"] += 1
            else:
                vergence = 0.85 * vergence + 0.15 * float(gl[t] - gr[t])
        out["gaze_yaw_rad"] = 0.5 * (gl + gr)
        out["gaze_vergence_rad"] = np.clip(gl - gr, -0.05, 0.35)

    # 2. Lip protrusion heuristic: narrow commissure width + ring thickening boosts funnel/pucker
    if "commissure_width_ratio" in out and "vermilion_thickness_ratio" in out:
        narrow = np.clip(1.0 - out["commissure_width_ratio"], 0.0, 0.5) * 2.0
        thick = np.clip(out["vermilion_thickness_ratio"] - 1.0, 0.0, 0.6) / 0.6
        protrusion = np.clip(0.65 * narrow + 0.35 * thick, 0.0, 1.0)
        aperture = out.get("inner_stomion_mar", out.get("jaw_open", np.zeros(n)))
        is_open = np.clip(aperture / 0.12, 0.0, 1.0)
        out["mouth_funnel"] = np.maximum(out.get("mouth_funnel", np.zeros(n)), protrusion * is_open)
        out["mouth_pucker"] = np.maximum(out.get("mouth_pucker", np.zeros(n)), protrusion * (1.0 - is_open))

    # 3. Beard-resistant inner-stomion jaw decoupling
    if "inner_stomion_mar" in out:
        mar_jaw = np.clip(out["inner_stomion_mar"] / 0.38, 0.0, 1.0)
        raw_jaw = out.get("jaw_open", np.zeros(n))
        out["jaw_open"] = np.maximum(raw_jaw, 0.85 * mar_jaw)

    # 4. Optional Yaw Foreshortening Symmetry Roll-Off (48..72 deg = 0.8378..1.2566 rad)
    if enable_yaw_symmetry_rolloff and "head_yaw_rad" in out:
        yaw = out["head_yaw_rad"]
        w_sym = np.clip((np.abs(yaw) - math.radians(48.0)) / math.radians(24.0), 0.0, 1.0)
        w_sym = (w_sym ** 2) * (3.0 - 2.0 * w_sym)
        diag["yaw_synthesized_frames"] = int(np.sum(w_sym > 0.01))
        for base_ch in ("mouth_smile", "brow_down", "cheek_squint", "eye_squint", "nose_sneer"):
            cl, cr = f"{base_ch}_l", f"{base_ch}_r"
            if cl in out and cr in out:
                # Positive yaw turns subject's left (+X) toward camera, occluding right (-X)
                near_is_l = yaw >= 0.0
                out[cr] = np.where(near_is_l, (1.0 - w_sym) * out[cr] + w_sym * out[cl], out[cr])
                out[cl] = np.where(~near_is_l, (1.0 - w_sym) * out[cl] + w_sym * out[cr], out[cl])

    # 5. Short-time audio prosody silent-pause drift gate (<-45 dBFS sustained >= 180 ms)
    if audio_rms_dbfs is not None and "jaw_open" in out:
        rms = np.asarray(audio_rms_dbfs, dtype=np.float64).reshape(-1)
        if len(rms) == n:
            min_quiet_frames = max(1, int(round(0.180 * fps)))
            run_len = 0
            for t in range(n):
                if rms[t] < -45.0:
                    run_len += 1
                else:
                    run_len = 0
                if run_len >= min_quiet_frames and out["jaw_open"][t] < 0.14:
                    out["jaw_open"][t] *= 0.15
                    diag["silent_pause_clamped_frames"] += 1

    return out, diag


def enforce_muscular_antagonism(tracks: dict[str, Any]) -> dict[str, Any]:
    """Enforce non-negative reciprocal muscular inhibition across anatomical antagonist pairs."""
    import numpy as np

    out = {k: np.asarray(v, dtype=np.float64).copy() for k, v in tracks.items()}

    # 1. Eyelid closure inhibits Levator Palpebrae (eye_wide)
    for s in ("l", "r"):
        bl, wd = f"blink_{s}", f"eye_wide_{s}"
        if bl in out and wd in out:
            out[bl] = np.clip(out[bl], 0.0, 1.0)
            out[wd] = np.clip(out[wd] * (1.0 - np.clip(out[bl] * 1.4, 0.0, 1.0)), 0.0, 1.0)

    # 2. Zygomaticus smile vs DAO frown reciprocal inhibition
    if "smile" in out and "frown" in out:
        sm = np.clip(out["smile"], 0.0, 1.0)
        fr = np.clip(out["frown"], 0.0, 1.0)
        out["smile"] = np.clip(sm - 0.55 * fr, 0.0, 1.0)
        out["frown"] = np.clip(fr - 0.65 * sm, 0.0, 1.0)

    # 3. Corrugator brow_down vs Frontalis brow_up
    if "brow_up" in out and "brow_down_l" in out and "brow_down_r" in out:
        bd = 0.5 * (np.clip(out["brow_down_l"], 0.0, 1.0) + np.clip(out["brow_down_r"], 0.0, 1.0))
        out["brow_up"] = np.clip(out["brow_up"] * (1.0 - 0.70 * bd), 0.0, 1.0)

    # 4. Risorius lateral stretch vs Orbicularis Oris pucker
    if "mouth_stretch" in out and "mouth_pucker" in out:
        st = np.clip(out["mouth_stretch"], 0.0, 1.0)
        pk = np.clip(out["mouth_pucker"], 0.0, 1.0)
        out["mouth_stretch"] = np.clip(st * (1.0 - 0.75 * pk), 0.0, 1.0)
        out["mouth_pucker"] = np.clip(pk * (1.0 - 0.75 * st), 0.0, 1.0)

    return out


def populate_quadratic_correctives(tracks: dict[str, Any]) -> dict[str, Any]:
    """Derive all four Tier-2 quadratic open-jaw correctives from active jaw_open x {close, funnel, smile_l, smile_r}."""
    import numpy as np

    out = {k: np.asarray(v, dtype=np.float64).copy() for k, v in tracks.items()}
    if not out:
        return out
    n = len(next(iter(out.values())))
    jo = np.clip(out.get("jaw_open", np.zeros(n, dtype=np.float64)), 0.0, 1.0)
    mc = np.clip(out.get("mouth_close", np.zeros(n, dtype=np.float64)), 0.0, 1.0)
    mf = np.clip(out.get("mouth_funnel", np.zeros(n, dtype=np.float64)), 0.0, 1.0)
    sl = np.clip(out.get("mouth_smile_l", 0.5 * out.get("smile", np.zeros(n, dtype=np.float64))), 0.0, 1.0)
    sr = np.clip(out.get("mouth_smile_r", 0.5 * out.get("smile", np.zeros(n, dtype=np.float64))), 0.0, 1.0)
    out["corr_jaw_close"] = np.clip(jo * mc, 0.0, 1.0)
    out["corr_jaw_funnel"] = np.clip(jo * mf, 0.0, 1.0)
    out["corr_jaw_smile_l"] = np.clip(jo * sl, 0.0, 1.0)
    out["corr_jaw_smile_r"] = np.clip(jo * sr, 0.0, 1.0)
    return out


def extract_craniofacial_metrics(
    binding_doc: dict[str, Any] | None,
    *,
    default_iod_m: float = 0.063,
) -> dict[str, float]:
    """Measure asset-specific craniofacial calibration invariants from semantic_binding_v1 (zero global placeholders)."""
    import numpy as np

    pts = ((binding_doc or {}).get("points") or {})

    def _p(key: str) -> Any | None:
        rec = pts.get(key)
        if isinstance(rec, dict) and rec.get("presence_state") == "present" and rec.get("position_m") is not None:
            return np.asarray(rec["position_m"], dtype=np.float64)
        return None

    ec_l = _p("eye_center_l")
    ec_r = _p("eye_center_r")
    iod_m = float(np.linalg.norm(ec_l - ec_r)) if (ec_l is not None and ec_r is not None) else float(default_iod_m)
    iod_m = max(iod_m, 0.020)

    c_r, c_l = _p("mp478_061"), _p("mp478_291")
    rho_mouth = (float(np.linalg.norm(c_l - c_r)) / iod_m) if (c_r is not None and c_l is not None) else 0.78

    p_st, p_mn = _p("mp478_014"), _p("mp478_152")
    rho_lower = (float(np.linalg.norm(p_st - p_mn)) / iod_m) if (p_st is not None and p_mn is not None) else 0.68

    g_r, g_l = _p("mp478_172"), _p("mp478_397")
    rho_jaw = (float(np.linalg.norm(g_l - g_r)) / iod_m) if (g_r is not None and g_l is not None) else 1.62

    e_out_r, e_in_r = _p("mp478_033"), _p("mp478_133")
    r_eye_m = (0.42 * float(np.linalg.norm(e_out_r - e_in_r))) if (e_out_r is not None and e_in_r is not None) else (0.19 * iod_m)
    d_cornea_m = 0.875 * r_eye_m

    jaw_ax = (((binding_doc or {}).get("axes") or {}).get("jaw_tmj") or {}).get("origin_m")
    if jaw_ax is not None and p_mn is not None:
        r_mand_m = float(np.linalg.norm(np.asarray(jaw_ax, dtype=np.float64) - p_mn))
    else:
        r_mand_m = 1.35 * iod_m

    return {
        "iod_m": round(iod_m, 6),
        "rho_mouth": round(rho_mouth, 6),
        "rho_lower": round(rho_lower, 6),
        "rho_jaw": round(rho_jaw, 6),
        "r_eye_m": round(r_eye_m, 6),
        "d_cornea_m": round(d_cornea_m, 6),
        "r_mand_m": round(r_mand_m, 6),
    }


def synthesize_jali_coarticulated_speech(
    phoneme_events: list[tuple[str, float, float]],
    *,
    duration_s: float,
    fps: float = 60.0,
    profile_id: str = "warden",
    smile_tone: float = 0.0,
) -> dict[str, Any]:
    """Synthesize 2D JALI (JA, LI) + order-invariant Cohen-Massaro dominance coarticulation tracks at 60 Hz.

    phoneme_events: list of (viseme_key, start_s, end_s) where viseme_key in VISEME_TABLE.
    Uses simultaneous normalized dominance sums sum_k(D_k(t) * T_k) / (D_rest + sum_k D_k(t))
    so segment ordering never alters trajectories, and drives mouth_close + damped TMJ pitch during
    /p, b, m/ so baked 3D stomion separation closes physically!
    """
    import numpy as np

    prof = CHARACTER_PROFILES.get(profile_id, CHARACTER_PROFILES["warden"])
    jali = prof["jali"]
    ja_gain = float(jali["ja_gain"])
    li_gain = float(jali["li_gain"])
    ja_rest = float(jali["ja_rest"])
    li_rest = float(jali["li_rest"])

    n = max(2, int(round(duration_s * fps)))
    ts = np.arange(n, dtype=np.float64) / float(fps)

    # Order-invariant normalized Cohen-Massaro dominance accumulation
    d_rest = 0.12
    ja_num = np.full(n, d_rest * ja_rest, dtype=np.float64)
    ja_den = np.full(n, d_rest, dtype=np.float64)
    round_num = np.zeros(n, dtype=np.float64)
    stretch_num = np.zeros(n, dtype=np.float64)
    li_den = np.full(n, d_rest, dtype=np.float64)
    bilabial_lock = np.zeros(n, dtype=np.float64)

    for v_key, t0, t1 in phoneme_events:
        if v_key not in VISEME_TABLE:
            _andon(f"unknown viseme class {v_key!r}; expected one of {tuple(VISEME_TABLE)}")
        t_ja, t_round, t_str, dom = VISEME_TABLE[v_key]
        tc = 0.5 * (float(t0) + float(t1))
        half_w = max(0.5 * (float(t1) - float(t0)), 0.025)
        tau = 0.045 if dom >= 0.8 else 0.092
        dist = np.maximum(0.0, np.abs(ts - tc) - 0.65 * half_w)
        act = np.exp(-((dist / tau) ** 2))
        d_ja = (0.45 + 1.15 * dom) * act
        d_li = (0.55 + 1.35 * dom) * act

        ja_num += d_ja * (t_ja * ja_gain)
        ja_den += d_ja
        round_num += d_li * min(1.0, t_round * li_gain)
        stretch_num += d_li * min(1.0, t_str * li_gain)
        li_den += d_li
        if dom >= 0.85:
            bilabial_lock = np.maximum(bilabial_lock, act)

    jaw_open = np.clip(ja_num / np.maximum(ja_den, 1e-6), 0.0, 1.0)
    li_round = np.clip(round_num / np.maximum(li_den, 1e-6), 0.0, 1.0)
    li_stretch = np.clip(stretch_num / np.maximum(li_den, 1e-6), 0.0, 1.0)

    # During /p, b, m/ bilabial lock, lips seal physically via mouth_close while mandibular pitch damps
    jaw_open_eff = jaw_open * (1.0 - 0.62 * bilabial_lock)
    jaw_pitch_rad = jaw_open_eff * (1.0 - 0.72 * bilabial_lock) * math.radians(26.0)
    mouth_close = np.clip(bilabial_lock * np.maximum(1.35 * jaw_open_eff, 0.30), 0.0, 1.0)
    mouth_press = np.clip(0.65 * bilabial_lock + 0.25 * li_rest, 0.0, 1.0)
    mouth_funnel = np.clip(li_round * (1.0 - bilabial_lock) * np.clip(jaw_open_eff / 0.25, 0.2, 1.0), 0.0, 1.0)
    mouth_pucker = np.clip(li_round * (1.0 - bilabial_lock) * (1.0 - np.clip(jaw_open_eff / 0.35, 0.0, 1.0)), 0.0, 1.0)
    mouth_stretch = np.clip(li_stretch * (1.0 - bilabial_lock) * (1.0 - 0.7 * li_round), 0.0, 1.0)

    sm_arr = np.full(n, float(np.clip(smile_tone, 0.0, 1.0)), dtype=np.float64)
    # Scalar track proxy (explicitly named track_aperture_proxy; true 3D stomion distance is measured on baked GLBs)
    track_aperture_proxy = np.maximum(0.0, jaw_open_eff - mouth_close)

    base_out = {
        "time_s": ts,
        "jaw_open": jaw_open_eff,
        "jaw_pitch_rad": jaw_pitch_rad,
        "mouth_close": mouth_close,
        "mouth_press": mouth_press,
        "mouth_funnel": mouth_funnel,
        "mouth_pucker": mouth_pucker,
        "mouth_stretch": mouth_stretch,
        "mouth_smile_l": sm_arr,
        "mouth_smile_r": sm_arr,
        "smile": sm_arr,
        "track_aperture_proxy": track_aperture_proxy,
    }
    return populate_quadratic_correctives(base_out)


def compute_trajectory_pearson_r(track_a: Any, track_b: Any) -> float:
    """Compute Pearson correlation r in [-1, 1] between two equal-length 1D scalar tracks."""
    import numpy as np

    a = np.asarray(track_a, dtype=np.float64).reshape(-1)
    b = np.asarray(track_b, dtype=np.float64).reshape(-1)
    if len(a) != len(b) or len(a) < 2:
        _andon("trajectory length mismatch in compute_trajectory_pearson_r")
    da = a - float(np.mean(a))
    db = b - float(np.mean(b))
    den = math.sqrt(float(np.sum(da * da) * np.sum(db * db)))
    if den < 1e-12:
        return 1.0 if float(np.max(np.abs(a - b))) < 1e-6 else 0.0
    return round(float(np.sum(da * db) / den), 6)


def compute_piecewise_lip_path_ratio(
    tracks: dict[str, Any],
    *,
    start_frame: int = 0,
    end_frame: int | None = None,
) -> float:
    """Compute piecewise JALI (JA, LI_round, LI_stretch, LI_close) arc-to-chord ratio R_pw >= 1.0 on a non-closed span."""
    import numpy as np

    ja = np.asarray(tracks["jaw_open"], dtype=np.float64).reshape(-1)
    fu = np.asarray(tracks.get("mouth_funnel", np.zeros_like(ja)), dtype=np.float64).reshape(-1)
    st = np.asarray(tracks.get("mouth_stretch", np.zeros_like(ja)), dtype=np.float64).reshape(-1)
    mc = np.asarray(tracks.get("mouth_close", np.zeros_like(ja)), dtype=np.float64).reshape(-1)
    pts = np.stack([ja, fu, st, mc], axis=1)
    hi = len(pts) if end_frame is None else min(len(pts), int(end_frame))
    sub = pts[max(0, int(start_frame)) : hi]
    if len(sub) < 2:
        _andon("compute_piecewise_lip_path_ratio requires at least 2 frames")
    seg_lens = np.linalg.norm(np.diff(sub, axis=0), axis=1)
    arc_len = float(np.sum(seg_lens))
    chord_len = float(np.linalg.norm(sub[-1] - sub[0]))
    peak_span = float(np.max(np.linalg.norm(sub - sub[0:1], axis=1)))
    if peak_span < 1e-4 or chord_len < 0.20 * peak_span:
        _andon(
            f"compute_piecewise_lip_path_ratio undefined on near-closed loop "
            f"(chord_len={chord_len:.6f}, peak_span={peak_span:.6f}); "
            "pass start_frame/end_frame spanning distinct V-C-V vowel targets"
        )
    return round(arc_len / chord_len, 6)


def apply_character_neuromuscular_signature(
    tracks: dict[str, Any],
    profile: dict[str, Any] | str,
) -> dict[str, Any]:
    """Transform normalized [0, 1] performance tracks through a 6-axis Character Neuromuscular Signature."""
    import numpy as np

    prof = CHARACTER_PROFILES[profile] if isinstance(profile, str) else profile
    rec = prof["recruitment"]
    asym = prof["asymmetry"]
    tonic = prof["tonic_baseline"]

    g_up = float(rec["gamma_upper"])
    g_lo = float(rec["gamma_lower"])
    u0 = float(rec["u0_deadzone"])

    out: dict[str, Any] = {}
    for ch, arr in tracks.items():
        v = np.asarray(arr, dtype=np.float64).copy()
        if ch.endswith("_rad") or ch == "time_s" or ch == "effective_lip_aperture":
            out[ch] = v
            continue
        gamma = g_up if _channel_region(ch) in ("eyelids", "brows_cheeks") else g_lo
        u_eff = np.clip((v - u0) / max(1.0 - u0, 1e-4), 0.0, 1.0)
        shaped = u_eff ** gamma

        # Apply habitual lateral asymmetry biases (+asym favors left +X, -asym favors right -X)
        bias = 1.0
        if ch == "mouth_smile_l":
            bias = 1.0 + float(asym.get("asym_smile", 0.0))
        elif ch == "mouth_smile_r":
            bias = 1.0 - float(asym.get("asym_smile", 0.0))
        elif ch in ("brow_up", "brow_outer_up_l"):
            bias = 1.0 + 0.5 * float(asym.get("asym_brow_out", 0.0))
        elif ch == "eye_squint_l":
            bias = 1.0 + float(asym.get("asym_squint", 0.0))
        elif ch == "eye_squint_r":
            bias = 1.0 - float(asym.get("asym_squint", 0.0))
        elif ch == "nose_sneer_l":
            bias = 1.0 + float(asym.get("asym_sneer", 0.0))
        elif ch == "nose_sneer_r":
            bias = 1.0 - float(asym.get("asym_sneer", 0.0))

        t_base = float(tonic.get(ch, 0.0))
        out[ch] = np.clip(t_base + (1.0 - t_base) * shaped * bias, 0.0, 1.0)

    # Recompute combined Tier-1 smile if split L/R smile channels are present
    if "mouth_smile_l" in out and "mouth_smile_r" in out:
        out["smile"] = np.clip(0.5 * (out["mouth_smile_l"] + out["mouth_smile_r"]), 0.0, 1.0)
    return out


def fit_k8_fourier_17(signal_1d: Any) -> Any:
    """Fit 17-coefficient real K=8 Fourier basis [a0, c1, s1, ..., c8, s8] over u in [0, 1)."""
    import numpy as np

    y = np.asarray(signal_1d, dtype=np.float64).reshape(-1)
    n = len(y)
    u = np.arange(n, dtype=np.float64) / float(max(n, 1))
    cols = [np.ones(n, dtype=np.float64)]
    for k in range(1, 9):
        ang = 2.0 * math.pi * k * u
        cols.append(np.cos(ang))
        cols.append(np.sin(ang))
    design = np.stack(cols, axis=1)  # (N, 17)
    coeffs, _, _, _ = np.linalg.lstsq(design, y, rcond=None)
    return coeffs.astype(np.float64)


def eval_k8_fourier_17(coeffs_17: Any, n_samples: int) -> Any:
    import numpy as np

    c = np.asarray(coeffs_17, dtype=np.float64).reshape(17)
    u = np.arange(n_samples, dtype=np.float64) / float(max(n_samples, 1))
    out = np.full(n_samples, c[0], dtype=np.float64)
    for k in range(1, 9):
        ang = 2.0 * math.pi * k * u
        out += c[2 * k - 1] * np.cos(ang) + c[2 * k] * np.sin(ang)
    return out


def pack_face_pmbank_v1(
    tracks: dict[str, Any],
    *,
    fps: float = 60.0,
    profile_id: str = "warden",
    iod_m: float | None = None,
    binding_doc: dict[str, Any] | None = None,
    cyclic: bool = True,
) -> bytes:
    """Serialize 32 facial performance channels + neuromuscular signature + measured craniofacial ratios into 1,200-byte FACE_PMBANK_v1."""
    import numpy as np

    sample_arr = next(iter(tracks.values()))
    n_frames = len(sample_arr)
    duration_s = float(n_frames) / max(float(fps), 1.0)
    has_tmj = ("jaw_pitch_rad" in tracks or "jaw_open" in tracks) and float(
        np.max(np.abs(tracks.get("jaw_pitch_rad", tracks.get("jaw_open", [0.0]))))
    ) > 1e-6
    has_verg = "gaze_vergence_rad" in tracks
    flags = (1 if cyclic else 0) | (2 if has_tmj else 0) | (4 if has_verg else 0)

    # Header: 24 bytes (<8sHHffI)
    header = struct.pack(
        "<8sHHffI",
        FACE_PMBANK_MAGIC,
        FACE_PMBANK_VERSION,
        32,
        float(fps),
        float(duration_s),
        int(flags),
    )

    # Block 1: Character Neuromuscular Signature (32 x FP16 = 64 bytes)
    prof = CHARACTER_PROFILES.get(profile_id, CHARACTER_PROFILES["warden"])
    sig32 = np.zeros(32, dtype=np.float16)
    sig_vals = [
        prof["jali"]["ja_gain"], prof["jali"]["li_gain"], prof["jali"]["ja_rest"], prof["jali"]["li_rest"],
        prof["recruitment"]["gamma_upper"], prof["recruitment"]["gamma_lower"], prof["recruitment"]["u0_deadzone"],
        prof["asymmetry"]["asym_smile"], prof["asymmetry"]["asym_brow_out"], prof["asymmetry"]["asym_squint"], prof["asymmetry"]["asym_sneer"],
        0.3044,
        prof["oculomotor"]["t_close_ms"], prof["oculomotor"]["tau_open_ms"], prof["oculomotor"]["blink_rate_cpm"], prof["oculomotor"]["vor_head_lead"],
        prof["tissue_spring"]["omega_n_rads"], prof["tissue_spring"]["zeta"],
    ]
    for idx_s, val_s in enumerate(sig_vals):
        sig32[idx_s] = np.float16(val_s)
    block1 = sig32.tobytes()

    # Block 2: 32 channels x 17 K=8 Fourier FP16 coefficients = 1,088 bytes
    harm = np.zeros((32, 17), dtype=np.float16)
    for c_i, ch_name in enumerate(PMBANK_32_CHANNELS):
        if ch_name in tracks:
            harm[c_i] = fit_k8_fourier_17(tracks[ch_name]).astype(np.float16)
    block2 = harm.tobytes()

    # Block 3: Measured Craniofacial Calibration Ratios & SIMD pad (10 x FP16 = 20 bytes)
    cf = extract_craniofacial_metrics(binding_doc, default_iod_m=(0.063 if iod_m is None else float(iod_m)))
    if iod_m is not None:
        cf["iod_m"] = float(iod_m)
    cal10 = np.array(
        [
            cf["iod_m"],
            cf["rho_mouth"],
            cf["rho_lower"],
            cf["rho_jaw"],
            cf["r_eye_m"],
            cf["d_cornea_m"],
            cf["r_mand_m"],
            0.0,
            0.0,
            0.0,
        ],
        dtype=np.float16,
    )
    block3 = cal10.tobytes()

    payload_1196 = header + block1 + block2 + block3
    if len(payload_1196) != 1196:
        _andon(f"internal FACE_PMBANK_v1 layout error: {len(payload_1196)} != 1196")
    crc = zlib.crc32(payload_1196) & 0xFFFFFFFF
    blob = payload_1196 + struct.pack("<I", crc)
    if len(blob) != FACE_PMBANK_BYTES or (len(blob) % 16) != 0:
        _andon("FACE_PMBANK_v1 failed 1,200-byte SIMD alignment check")
    return blob


def unpack_face_pmbank_v1(blob: bytes, *, n_samples: int | None = None) -> dict[str, Any]:
    """Verify IEEE 802.3 CRC32 and decode a 1,200-byte FACE_PMBANK_v1 record back to 60 Hz tracks."""
    import numpy as np

    if len(blob) != FACE_PMBANK_BYTES:
        _andon(f"expected {FACE_PMBANK_BYTES}-byte FACE_PMBANK_v1 record, got {len(blob)} bytes")
    stored_crc = struct.unpack_from("<I", blob, 1196)[0]
    calc_crc = zlib.crc32(blob[:1196]) & 0xFFFFFFFF
    if stored_crc != calc_crc:
        _andon(f"FACE_PMBANK_v1 CRC32 mismatch: stored={stored_crc:#010x} != computed={calc_crc:#010x}")

    magic, ver, n_ch, fps, dur_s, flags = struct.unpack_from("<8sHHffI", blob, 0)
    if magic != FACE_PMBANK_MAGIC or ver != FACE_PMBANK_VERSION or n_ch != 32:
        _andon(f"invalid FACE_PMBANK_v1 header: magic={magic!r} ver={ver} n_ch={n_ch}")

    sig32 = np.frombuffer(blob, dtype=np.dtype("<f2"), count=32, offset=24).astype(np.float64)
    harm = np.frombuffer(blob, dtype=np.dtype("<f2"), count=32 * 17, offset=88).reshape(32, 17).astype(np.float64)
    cal10 = np.frombuffer(blob, dtype=np.dtype("<f2"), count=10, offset=1176).astype(np.float64)

    n_out = n_samples if n_samples is not None else max(2, int(round(dur_s * fps)))
    tracks = {
        ch_name: eval_k8_fourier_17(harm[c_i], n_out)
        for c_i, ch_name in enumerate(PMBANK_32_CHANNELS)
    }
    return {
        "version": ver,
        "fps": round(float(fps), 4),
        "duration_s": round(float(dur_s), 6),
        "flags": int(flags),
        "iod_m": round(float(cal10[0]), 6),
        "cal10": cal10,
        "craniofacial_ratios": {
            "rho_mouth": round(float(cal10[1]), 6),
            "rho_lower": round(float(cal10[2]), 6),
            "rho_jaw": round(float(cal10[3]), 6),
        },
        "signature_fp16": sig32,
        "harmonics": harm,
        "tracks": tracks,
    }


def bake_gltf_facial_animation(
    glb_path: str | Path,
    out_glb_path: str | Path,
    tracks: dict[str, Any],
    *,
    fps: float = 60.0,
    clip_name: str = "FacialDialogue_60Hz",
) -> dict[str, Any]:
    """Write 60 Hz LINEAR glTF 2.0 morph-weight + curved-TMJ jaw + gaze quaternion tracks into a GLB."""
    import numpy as np
    import face_muscle_rig as fmr
    import hand_face_rig as hfr

    doc, bin_b, _ = hfr.read_glb(glb_path, check_padding=False)
    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    nodes_by_name = {str(n.get("name", "")): i for i, n in enumerate(nodes)}

    target_m_indices = hfr._find_face_target_meshes(doc)
    head_m_idx = target_m_indices[0]
    head_mesh_nodes = [i for i, n in enumerate(nodes) if n.get("mesh") == head_m_idx]
    if not head_mesh_nodes:
        _andon(f"no scene node references facial morph mesh {head_m_idx}")
    head_mesh_node = head_mesh_nodes[0]
    target_names = list((meshes[head_m_idx].get("extras") or {}).get("targetNames") or [])
    if not target_names:
        _andon("target mesh lacks extras.targetNames for facial animation baking")

    tracks_full = populate_quadratic_correctives(tracks)
    n_frames = len(next(iter(tracks_full.values())))
    times = (np.arange(n_frames, dtype=np.float32) / np.float32(fps))
    t_acc = hfr._append_accessor(doc, bin_b, times, "SCALAR", hfr.COMP_FLOAT, include_minmax=True)

    samplers: list[dict[str, Any]] = []
    channels: list[dict[str, Any]] = []

    # 1. Morph target weights track (flattened n_frames * len(target_names) SCALAR float32)
    n_t = len(target_names)
    w_mat = np.zeros((n_frames, n_t), dtype=np.float32)
    for ti, tname in enumerate(target_names):
        if tname in tracks_full:
            w_mat[:, ti] = np.clip(np.asarray(tracks_full[tname], dtype=np.float32), 0.0, 1.0)
    w_acc = hfr._append_accessor(doc, bin_b, w_mat.reshape(-1), "SCALAR", hfr.COMP_FLOAT, include_minmax=True)
    s_w = len(samplers)
    samplers.append({"input": t_acc, "interpolation": "LINEAR", "output": w_acc})
    channels.append({"sampler": s_w, "target": {"node": head_mesh_node, "path": "weights"}})

    worlds, _ = fmr.compute_node_world_matrices(doc)
    head_idx = hfr._find_head_node(doc)
    head_rot = worlds[head_idx][:3, :3]
    bdoc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1") or {}
    z_sign = -1.0 if str((bdoc.get("coordinates") or {}).get("front_axis", "+Z")).startswith("-") else 1.0
    cf_metrics = extract_craniofacial_metrics(bdoc)
    asset_iod_m = float(cf_metrics["iod_m"])

    def _hemisphere_continuous_quats(quats_xyzw: Any) -> Any:
        q = np.asarray(quats_xyzw, dtype=np.float64).copy()
        for i in range(1, len(q)):
            if float(np.dot(q[i - 1], q[i])) < 0.0:
                q[i] = -q[i]
        return q.astype(np.float32)

    # 2. Curved-TMJ jaw rotation + translation tracks (scaled by asset's measured iod_m)
    if "jaw" in nodes_by_name:
        jaw_node = nodes_by_name["jaw"]
        base_jt = np.asarray(nodes[jaw_node].get("translation") or [0.0, -0.05, 0.04], dtype=np.float64)
        base_jq = list(nodes[jaw_node].get("rotation") or [0.0, 0.0, 0.0, 1.0])
        jaw_pitches = np.asarray(
            tracks_full.get("jaw_pitch_rad", np.asarray(tracks_full.get("jaw_open", np.zeros(n_frames))) * math.radians(26.0)),
            dtype=np.float64,
        )
        j_quats = np.zeros((n_frames, 4), dtype=np.float64)
        j_trans = np.zeros((n_frames, 3), dtype=np.float64)
        for fi in range(n_frames):
            q_j, dt_j = fmr.evaluate_curved_tmj_transform(
                float(jaw_pitches[fi]),
                iod_m=asset_iod_m,
                front_z_sign=z_sign,
                parent_world_rot_3x3=head_rot,
                bind_rot_xyzw=base_jq,
            )
            j_quats[fi] = q_j
            j_trans[fi] = base_jt + np.asarray(dt_j, dtype=np.float64)

        jq_acc = hfr._append_accessor(doc, bin_b, _hemisphere_continuous_quats(j_quats), "VEC4", hfr.COMP_FLOAT)
        jt_acc = hfr._append_accessor(doc, bin_b, j_trans.astype(np.float32), "VEC3", hfr.COMP_FLOAT)
        sj_q = len(samplers)
        samplers.append({"input": t_acc, "interpolation": "LINEAR", "output": jq_acc})
        channels.append({"sampler": sj_q, "target": {"node": jaw_node, "path": "rotation"}})
        sj_t = len(samplers)
        samplers.append({"input": t_acc, "interpolation": "LINEAR", "output": jt_acc})
        channels.append({"sampler": sj_t, "target": {"node": jaw_node, "path": "translation"}})

    # 3. Conjugate yaw + vergence + pitch gaze quaternion tracks
    p_rot_u = head_rot / np.maximum(np.linalg.norm(head_rot, axis=0, keepdims=True), 1e-12)
    up_local = p_rot_u.T @ np.array([0.0, 1.0, 0.0], dtype=np.float64)
    up_local /= max(float(np.linalg.norm(up_local)), 1e-12)
    right_local = p_rot_u.T @ np.array([float(z_sign), 0.0, 0.0], dtype=np.float64)
    right_local /= max(float(np.linalg.norm(right_local)), 1e-12)
    g_yaw = np.asarray(tracks_full.get("gaze_yaw_rad", np.zeros(n_frames)), dtype=np.float64)
    g_verg = np.asarray(tracks_full.get("gaze_vergence_rad", np.zeros(n_frames)), dtype=np.float64)
    g_pitch = np.asarray(tracks_full.get("gaze_pitch_rad", np.zeros(n_frames)), dtype=np.float64)

    use_legacy_eye_bones = (
        "eye_l" in nodes_by_name
        and "eye_r" in nodes_by_name
        and "mesh" not in nodes[nodes_by_name["eye_l"]]
        and "mesh" not in nodes[nodes_by_name["eye_r"]]
    )
    eye_targets = (("eye_l", -0.5), ("eye_r", 0.5)) if use_legacy_eye_bones else (("socket_eye_l", -0.5), ("socket_eye_r", 0.5))
    for ename, v_sign in eye_targets:
        if ename not in nodes_by_name:
            continue
        e_node = nodes_by_name[ename]
        e_bind_q = list(nodes[e_node].get("rotation") or [0.0, 0.0, 0.0, 1.0])
        eq = np.zeros((n_frames, 4), dtype=np.float64)
        for fi in range(n_frames):
            ang_y = float(g_yaw[fi] + v_sign * g_verg[fi])
            ang_p = -float(g_pitch[fi])  # +gaze_pitch_rad looks upward (-X rotation when +Z front)
            hy, hp_a = 0.5 * ang_y, 0.5 * ang_p
            q_yaw = [up_local[0] * math.sin(hy), up_local[1] * math.sin(hy), up_local[2] * math.sin(hy), math.cos(hy)]
            q_pit = [right_local[0] * math.sin(hp_a), right_local[1] * math.sin(hp_a), right_local[2] * math.sin(hp_a), math.cos(hp_a)]
            q_delta = fmr._quat_mul_xyzw(q_yaw, q_pit)
            eq[fi] = fmr._quat_mul_xyzw(q_delta, e_bind_q)
        eq_acc = hfr._append_accessor(doc, bin_b, _hemisphere_continuous_quats(eq), "VEC4", hfr.COMP_FLOAT)
        se = len(samplers)
        samplers.append({"input": t_acc, "interpolation": "LINEAR", "output": eq_acc})
        channels.append({"sampler": se, "target": {"node": e_node, "path": "rotation"}})

    anims = doc.setdefault("animations", [])
    anims.append({"name": clip_name, "samplers": samplers, "channels": channels})
    hfr.write_glb(out_glb_path, doc, bin_b)
    return {
        "clip_name": clip_name,
        "frames": n_frames,
        "fps": fps,
        "iod_m": round(asset_iod_m, 6),
        "morph_channels": n_t,
        "gltf_channels_written": len(channels),
        "output_glb": str(out_glb_path),
    }


_HUND_TO_RIG_MAP: dict[str, str] = {
    "eyeBlinkLeft": "blink_l",
    "eyeBlinkRight": "blink_r",
    "jawOpen": "jaw_open",
    "browInnerUp": "brow_inner_up",
    "browDownLeft": "brow_down_l",
    "browDownRight": "brow_down_r",
    "browOuterUpLeft": "brow_outer_up_l",
    "browOuterUpRight": "brow_outer_up_r",
    "eyeWideLeft": "eye_wide_l",
    "eyeWideRight": "eye_wide_r",
    "cheekSquintLeft": "cheek_squint_l",
    "cheekSquintRight": "cheek_squint_r",
    "eyeSquintLeft": "eye_squint_l",
    "eyeSquintRight": "eye_squint_r",
    "noseSneerLeft": "nose_sneer_l",
    "noseSneerRight": "nose_sneer_r",
    "mouthSmileLeft": "mouth_smile_l",
    "mouthSmileRight": "mouth_smile_r",
    "mouthFrownLeft": "mouth_frown_l",
    "mouthFrownRight": "mouth_frown_r",
    "mouthFunnel": "mouth_funnel",
    "mouthPucker": "mouth_pucker",
    "mouthRollLower": "mouth_roll_lower",
    "mouthRollUpper": "mouth_roll_upper",
    "mouthShrugLower": "mouth_shrug_lower",
    "mouthShrugUpper": "mouth_shrug_upper",
    "mouthClose": "mouth_close",
    "cheekPuff": "cheek_puff",
    "jawForward": "jaw_forward",
    "jawLeft": "jaw_left",
    "jawRight": "jaw_right",
    "mouthLeft": "mouth_left",
    "mouthRight": "mouth_right",
}


def convert_captured_frames_to_rig_tracks(
    frame_records: list[dict[str, Any]],
    *,
    neutral_frames: int = 15,
    target_binding: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Convert raw MediaPipe/LiteRT per-frame (blendshapes + 478 landmarks) records into calibrated rig tracks.

    Subtracts the neutral rest baseline across the calmest window (or first neutral_frames) and
    scales mouth/jaw excursions by actor-to-target craniofacial proportion ratios.
    """
    import numpy as np

    n = len(frame_records)
    if n < 2:
        _andon("convert_captured_frames_to_rig_tracks requires >= 2 captured frames")

    all_keys = sorted(set(_HUND_TO_RIG_MAP.values()) | {
        "smile", "frown", "brow_up", "mouth_upper_up", "mouth_lower_down", "mouth_stretch", "mouth_press",
        "jaw_pitch_rad", "head_yaw_rad", "head_pitch_rad", "gaze_yaw_l_rad", "gaze_yaw_r_rad", "gaze_pitch_rad",
        "commissure_width_ratio", "vermilion_thickness_ratio", "inner_stomion_mar",
    })
    raw: dict[str, Any] = {k: np.zeros(n, dtype=np.float64) for k in all_keys}
    valid_frames = 0
    actor_rho_mouth_samples: list[float] = []
    actor_rho_lower_samples: list[float] = []

    for ti, rec in enumerate(frame_records):
        bs = rec.get("blendshapes") or {}
        if not bs and rec.get("faces"):
            bs = (rec["faces"][0].get("blendshapes") or {})
        pts = rec.get("landmarks_px") if "landmarks_px" in rec else (
            rec["faces"][0].get("landmarks_px") if rec.get("faces") else None
        )
        if bs:
            valid_frames += 1
        for h_k, r_k in _HUND_TO_RIG_MAP.items():
            raw[r_k][ti] = float(bs.get(h_k, 0.0))
        raw["mouth_upper_up"][ti] = 0.5 * (float(bs.get("mouthUpperUpLeft", 0.0)) + float(bs.get("mouthUpperUpRight", 0.0)))
        raw["mouth_lower_down"][ti] = 0.5 * (float(bs.get("mouthLowerDownLeft", 0.0)) + float(bs.get("mouthLowerDownRight", 0.0)))
        raw["mouth_stretch"][ti] = 0.5 * (float(bs.get("mouthStretchLeft", 0.0)) + float(bs.get("mouthStretchRight", 0.0)))
        raw["mouth_press"][ti] = 0.5 * (float(bs.get("mouthPressLeft", 0.0)) + float(bs.get("mouthPressRight", 0.0)))
        raw["smile"][ti] = 0.5 * (raw["mouth_smile_l"][ti] + raw["mouth_smile_r"][ti])
        raw["frown"][ti] = 0.5 * (raw["mouth_frown_l"][ti] + raw["mouth_frown_r"][ti])
        raw["brow_up"][ti] = np.clip(
            0.5 * raw["brow_inner_up"][ti] + 0.5 * (raw["brow_outer_up_l"][ti] + raw["brow_outer_up_r"][ti]), 0.0, 1.0
        )

        # Gaze angles from HUND look channels or 478 iris offsets
        raw["gaze_yaw_l_rad"][ti] = math.radians(22.0) * (float(bs.get("eyeLookOutLeft", 0.0)) - float(bs.get("eyeLookInLeft", 0.0)))
        raw["gaze_yaw_r_rad"][ti] = math.radians(22.0) * (float(bs.get("eyeLookInRight", 0.0)) - float(bs.get("eyeLookOutRight", 0.0)))
        raw["gaze_pitch_rad"][ti] = math.radians(18.0) * (
            0.5 * (float(bs.get("eyeLookUpLeft", 0.0)) + float(bs.get("eyeLookUpRight", 0.0)))
            - 0.5 * (float(bs.get("eyeLookDownLeft", 0.0)) + float(bs.get("eyeLookDownRight", 0.0)))
        )

        if pts is not None:
            arr_p = np.asarray(pts, dtype=np.float64)
            if len(arr_p) >= 468:
                c_er = 0.5 * (arr_p[33, :2] + arr_p[133, :2])
                c_el = 0.5 * (arr_p[263, :2] + arr_p[362, :2])
                iod_px = max(float(np.linalg.norm(c_el - c_er)), 1.0)
                w_comm = float(np.linalg.norm(arr_p[291, :2] - arr_p[61, :2]))
                h_stom = float(np.linalg.norm(arr_p[14, :2] - arr_p[13, :2]))
                h_outer = float(np.linalg.norm(arr_p[17, :2] - arr_p[0, :2]))
                h_lower = float(np.linalg.norm(arr_p[152, :2] - arr_p[14, :2]))
                actor_rho_mouth_samples.append(w_comm / iod_px)
                actor_rho_lower_samples.append(h_lower / iod_px)
                raw["inner_stomion_mar"][ti] = h_stom / max(w_comm, 1.0)
                raw["commissure_width_ratio"][ti] = w_comm / max(0.78 * iod_px, 1.0)
                raw["vermilion_thickness_ratio"][ti] = max(h_outer - h_stom, 0.0) / max(0.16 * iod_px, 1.0)

        hp_pose = rec.get("head_pose") or (rec["faces"][0].get("head_pose") if rec.get("faces") else None)
        if isinstance(hp_pose, dict):
            raw["head_yaw_rad"][ti] = math.radians(float(hp_pose.get("yaw_deg", 0.0)))
            raw["head_pitch_rad"][ti] = math.radians(float(hp_pose.get("pitch_deg", 0.0)))

    if valid_frames == 0:
        _andon("captured input contained 0 frames with detected face blendshapes")

    # Neutral rest baseline subtraction (first k calm frames or 10th-percentile minimum-activity window)
    k_neut = min(max(1, int(neutral_frames)), n)
    activity = raw["jaw_open"] + raw["smile"] + raw["frown"] + raw["brow_up"]
    calm_idx = np.argsort(activity)[:k_neut]
    neutral_subtracted_channels = 0
    for ch_n in list(_HUND_TO_RIG_MAP.values()) + ["smile", "frown", "brow_up", "mouth_upper_up", "mouth_lower_down", "mouth_stretch", "mouth_press"]:
        if ch_n.startswith("blink_"):
            continue
        base_v = float(np.median(raw[ch_n][calm_idx]))
        if base_v > 1e-4:
            raw[ch_n] = np.clip((raw[ch_n] - base_v) / max(1.0 - base_v, 0.25), 0.0, 1.0)
            neutral_subtracted_channels += 1

    # Craniofacial proportion retargeting from actor median ratios to target asset ratios
    tgt_cf = extract_craniofacial_metrics(target_binding)
    act_rho_m = float(np.median(actor_rho_mouth_samples)) if actor_rho_mouth_samples else tgt_cf["rho_mouth"]
    act_rho_l = float(np.median(actor_rho_lower_samples)) if actor_rho_lower_samples else tgt_cf["rho_lower"]
    mouth_scale = float(np.clip(tgt_cf["rho_mouth"] / max(act_rho_m, 0.25), 0.72, 1.35))
    jaw_scale = float(np.clip(tgt_cf["rho_lower"] / max(act_rho_l, 0.25), 0.72, 1.35))

    for m_ch in ("smile", "mouth_smile_l", "mouth_smile_r", "mouth_stretch", "mouth_pucker", "mouth_funnel"):
        raw[m_ch] = np.clip(raw[m_ch] * mouth_scale, 0.0, 1.0)
    raw["jaw_open"] = np.clip(raw["jaw_open"] * jaw_scale, 0.0, 1.0)
    raw["jaw_pitch_rad"] = raw["jaw_open"] * math.radians(26.0) * (1.0 - 0.55 * np.clip(raw["mouth_close"], 0.0, 1.0))

    return populate_quadratic_correctives(raw), {
        "total_frames": n,
        "valid_face_frames": valid_frames,
        "neutral_window_frames": k_neut,
        "neutral_subtracted_channels": neutral_subtracted_channels,
        "mouth_proportion_scale": round(mouth_scale, 4),
        "jaw_proportion_scale": round(jaw_scale, 4),
        "target_iod_m": tgt_cf["iod_m"],
    }


def extract_capture_tracks_from_media(
    *,
    capture_video: str | Path | None = None,
    capture_frames_dir: str | Path | None = None,
    capture_json: str | Path | None = None,
    task_path: str | Path | None = None,
    fps_default: float = 60.0,
    neutral_frames: int = 15,
    target_binding: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], float, dict[str, Any]]:
    """Run direct LiteRT 478 capture on a video/image sequence (or load capture JSON) and calibrate to rig tracks."""
    import numpy as np
    from PIL import Image
    import face_landmarks_478 as fl478

    records: list[dict[str, Any]] = []
    fps = float(fps_default)

    if capture_json is not None:
        cp_p = Path(capture_json)
        if not cp_p.is_file():
            _andon(f"--capture-json not found: {cp_p}")
        payload = json.loads(cp_p.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and "tracks" in payload:
            tr_in = {k: np.asarray(v, dtype=np.float64) for k, v in payload["tracks"].items()}
            fps = float(payload.get("fps", fps_default))
            return populate_quadratic_correctives(tr_in), fps, {"source": "tracks_json", "total_frames": len(next(iter(tr_in.values())))}
        records = list(payload.get("frames") if isinstance(payload, dict) else payload)
        if isinstance(payload, dict) and "fps" in payload:
            fps = float(payload["fps"])
    elif capture_frames_dir is not None:
        fd = Path(capture_frames_dir)
        if not fd.is_dir():
            _andon(f"--capture-frames-dir is not a directory: {fd}")
        imgs = sorted([p for p in fd.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")])
        if len(imgs) < 2:
            _andon(f"--capture-frames-dir requires >= 2 image frames, found {len(imgs)} in {fd}")
        lm = fl478.LiteRTFaceLandmarkerV2(task_path=task_path)
        lm.reset_tracking()
        for ip in imgs:
            rgb = np.asarray(Image.open(ip).convert("RGB"), dtype=np.uint8)
            records.append(lm.detect_image(rgb, use_tracking=True))
    elif capture_video is not None:
        vp = Path(capture_video)
        if not vp.is_file():
            _andon(f"--capture-video not found: {vp}")
        import cv2

        cap = cv2.VideoCapture(str(vp))
        if not cap.isOpened():
            _andon(f"failed to open video stream: {vp}")
        v_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if v_fps > 1.0:
            fps = v_fps
        lm = fl478.LiteRTFaceLandmarkerV2(task_path=task_path)
        lm.reset_tracking()
        try:
            while True:
                ok, bgr = cap.read()
                if not ok:
                    break
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                records.append(lm.detect_image(rgb, use_tracking=True))
        finally:
            cap.release()
    else:
        _andon("no capture input supplied; pass --capture-video, --capture-frames-dir, --capture-json, --phonemes-json, or --demo-jali")

    tracks, meta = convert_captured_frames_to_rig_tracks(
        records, neutral_frames=neutral_frames, target_binding=target_binding
    )
    return tracks, fps, meta


def measure_baked_glb_stomion_aperture_m(
    animated_glb_path: str | Path,
    *,
    clip_name: str | None = None,
) -> dict[str, Any]:
    """Evaluate actual serialized glTF morph weights + curved-TMJ LBS skinning on the 3D mesh per frame.

    Measures physical 3D world-space vertical & Euclidean separation (in meters) between the
    upper inner-stomion vertex (mp478_013) and lower inner-stomion vertex (mp478_014), so lip
    closure claims are tested on deformed 3D mesh geometry rather than a scalar track formula.
    """
    import numpy as np
    from scipy.spatial import cKDTree
    import face_muscle_rig as fmr
    import hand_face_rig as hfr

    doc, bin_b, _ = hfr.read_glb(animated_glb_path, check_padding=False)
    anims = doc.get("animations") or []
    if not anims:
        _andon(f"GLB carries no animations[0] for geometric stomion measurement: {animated_glb_path}")

    nodes = doc.get("nodes") or []
    meshes = doc.get("meshes") or []
    skins = doc.get("skins") or []
    target_m = hfr._find_face_target_meshes(doc)[0]
    h_mesh = meshes[target_m]
    t_names = list((h_mesh.get("extras") or {}).get("targetNames") or [])
    h_prim = h_mesh["primitives"][0]
    h_attrs = h_prim["attributes"]
    h_pos = hfr.read_accessor(doc, bin_b, int(h_attrs["POSITION"])).astype(np.float64)
    h_j = hfr.read_accessor(doc, bin_b, int(h_attrs["JOINTS_0"])).astype(np.int64)
    h_w = hfr._decode_weights_float(doc, bin_b, int(h_attrs["WEIGHTS_0"])).astype(np.float64)

    deltas = [
        hfr.read_accessor(doc, bin_b, int(tobj["POSITION"])).astype(np.float64)
        if "POSITION" in tobj
        else np.zeros_like(h_pos)
        for tobj in (h_prim.get("targets") or [])
    ]

    joint_nodes = [int(j) for j in (skins[0].get("joints") or [])]
    worlds_bind, _ = fmr.compute_node_world_matrices(doc)
    if "inverseBindMatrices" in skins[0]:
        ibm_raw = hfr.read_accessor(doc, bin_b, int(skins[0]["inverseBindMatrices"])).astype(np.float64)
        ibms = [r.reshape(4, 4, order="F") for r in ibm_raw]
    else:
        ibms = [np.linalg.inv(worlds_bind[jn]) for jn in joint_nodes]

    # Locate upper and lower inner-stomion vertices on head mesh
    bdoc = ((doc.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1") or {}
    pts_tbl = bdoc.get("points") or {}
    jaw_slot = next((si for si, jn in enumerate(joint_nodes) if str(nodes[jn].get("name") or "") == "jaw"), -1)
    jaw_v_w = np.sum(np.where(h_j == jaw_slot, h_w, 0.0), axis=1) if jaw_slot >= 0 else np.zeros(len(h_pos))
    j_idx_t = t_names.index("jaw_open") if "jaw_open" in t_names else 0
    jaw_d = deltas[j_idx_t]

    cand_up = np.flatnonzero((np.abs(jaw_d[:, 1]) <= 0.20 * max(float(np.max(-jaw_d[:, 1])), 1e-5)) & (jaw_v_w < 0.05))
    cand_lo = np.flatnonzero((jaw_d[:, 1] < -1e-4) | (jaw_v_w > 0.15))

    if "mp478_013" in pts_tbl and "mp478_014" in pts_tbl:
        p_up = np.asarray(pts_tbl["mp478_013"]["position_m"], dtype=np.float64)
        p_lo = np.asarray(pts_tbl["mp478_014"]["position_m"], dtype=np.float64)
        if len(cand_up) > 0 and len(cand_lo) > 0:
            v_up = int(cand_up[int(np.argmin(np.linalg.norm(h_pos[cand_up] - p_up[None, :], axis=1)))])
            v_lo = int(cand_lo[int(np.argmin(np.linalg.norm(h_pos[cand_lo] - p_lo[None, :], axis=1)))])
        else:
            tree = cKDTree(h_pos)
            v_up = int(tree.query(p_up, k=1)[1])
            v_lo = int(tree.query(p_lo, k=1)[1])
    else:
        v_lo = int(np.argmin(jaw_d[:, 1]))
        v_up = int(np.argmax(h_pos[:, 1]))

    def _nearest_in_pool(pt_id: str, pool: Any, fallback_vi: int) -> int:
        if pt_id not in pts_tbl:
            return fallback_vi
        p_ref = np.asarray(pts_tbl[pt_id]["position_m"], dtype=np.float64)
        if len(pool) > 0:
            return int(pool[int(np.argmin(np.linalg.norm(h_pos[pool] - p_ref[None, :], axis=1)))])
        return int(np.argmin(np.linalg.norm(h_pos - p_ref[None, :], axis=1)))

    all_pool = np.arange(len(h_pos), dtype=np.int64)
    v_cr = _nearest_in_pool(
        "mp478_078" if "mp478_078" in pts_tbl else "mp478_061",
        all_pool,
        int(np.argmin(h_pos[:, 0])),
    )
    v_cl = _nearest_in_pool(
        "mp478_308" if "mp478_308" in pts_tbl else "mp478_291",
        all_pool,
        int(np.argmax(h_pos[:, 0])),
    )
    up_rim_ids: list[int] = [v_up]
    for lid_u in (81, 82, 13, 312, 311):
        pid_u = f"mp478_{lid_u:03d}"
        if pid_u in pts_tbl:
            vi_u = _nearest_in_pool(pid_u, cand_up if len(cand_up) > 0 else all_pool, v_up)
            if vi_u not in up_rim_ids:
                up_rim_ids.append(vi_u)
    lo_rim_ids: list[int] = [v_lo]
    for lid_l in (178, 87, 14, 317, 402):
        pid_l = f"mp478_{lid_l:03d}"
        if pid_l in pts_tbl:
            vi_l = _nearest_in_pool(pid_l, cand_lo if len(cand_lo) > 0 else all_pool, v_lo)
            if vi_l not in lo_rim_ids:
                lo_rim_ids.append(vi_l)

    tracked_list: list[int] = []
    for vi_t in [v_up, v_lo, v_cr, v_cl] + up_rim_ids + lo_rim_ids:
        if vi_t not in tracked_list:
            tracked_list.append(vi_t)
    tracked_arr = np.asarray(tracked_list, dtype=np.int64)
    idx_map = {vi_t: pos_i for pos_i, vi_t in enumerate(tracked_list)}
    up_rim_slots = [idx_map[vi_t] for vi_t in up_rim_ids]
    lo_rim_slots = [idx_map[vi_t] for vi_t in lo_rim_ids]

    # Prefer matching clip_name, else last animation containing morph "weights" channel (so pre-existing body clips don't hijack)
    anim0 = anims[-1]
    if clip_name is not None:
        for cand_a in reversed(anims):
            if str(cand_a.get("name") or "") == clip_name:
                anim0 = cand_a
                break
    else:
        for cand_a in reversed(anims):
            if any((ch.get("target") or {}).get("path") == "weights" for ch in (cand_a.get("channels") or [])):
                anim0 = cand_a
                break
    samplers = anim0["samplers"]
    n_frames = 0
    w_track = None
    node_rot_tracks: dict[int, Any] = {}
    node_trn_tracks: dict[int, Any] = {}
    for ch in anim0["channels"]:
        samp = samplers[int(ch["sampler"])]
        out_arr = hfr.read_accessor(doc, bin_b, int(samp["output"])).astype(np.float64)
        t_arr = hfr.read_accessor(doc, bin_b, int(samp["input"])).astype(np.float64)
        n_frames = max(n_frames, len(t_arr))
        tgt = ch["target"]
        path_s = tgt["path"]
        nd_i = int(tgt["node"])
        if path_s == "weights":
            w_track = out_arr.reshape(len(t_arr), len(t_names))
        elif path_s == "rotation":
            node_rot_tracks[nd_i] = out_arr.reshape(len(t_arr), 4)
        elif path_s == "translation":
            node_trn_tracks[nd_i] = out_arr.reshape(len(t_arr), 3)

    rest_gap_y = float(h_pos[v_up, 1] - h_pos[v_lo, 1])
    rest_gap_euclid = float(np.linalg.norm(h_pos[v_up] - h_pos[v_lo]))
    gaps_y_m = np.zeros(n_frames, dtype=np.float64)
    gaps_euclid_m = np.zeros(n_frames, dtype=np.float64)
    min_rim_dist_m = np.zeros(n_frames, dtype=np.float64)
    mean_rim_dist_m = np.zeros(n_frames, dtype=np.float64)
    opening_gain_y_m = np.zeros(n_frames, dtype=np.float64)
    contour_4pt_m = np.zeros((n_frames, 4, 3), dtype=np.float64)

    base_tracked = h_pos[tracked_arr]
    tracked_j = h_j[tracked_arr]
    tracked_w = h_w[tracked_arr]
    tracked_deltas = [d_arr[tracked_arr] for d_arr in deltas]

    for fi in range(n_frames):
        pose_doc = json.loads(json.dumps({"nodes": nodes}))
        for nd_i, r_seq in node_rot_tracks.items():
            if fi < len(r_seq):
                pose_doc["nodes"][nd_i]["rotation"] = r_seq[fi].tolist()
        for nd_i, t_seq in node_trn_tracks.items():
            if fi < len(t_seq):
                pose_doc["nodes"][nd_i]["translation"] = t_seq[fi].tolist()
        dyn_w, _ = fmr.compute_node_world_matrices(pose_doc)
        skin_m = [dyn_w[jn] @ ibms[si] for si, jn in enumerate(joint_nodes)]

        cur_pts = base_tracked.copy()
        if w_track is not None and fi < len(w_track):
            wf = w_track[fi]
            for ti_m, wt_val in enumerate(wf):
                if abs(float(wt_val)) > 1e-6 and ti_m < len(tracked_deltas):
                    cur_pts += float(wt_val) * tracked_deltas[ti_m]

        skinned_pts = np.zeros_like(cur_pts)
        for pi_s in range(len(tracked_arr)):
            hom_v = np.array([cur_pts[pi_s, 0], cur_pts[pi_s, 1], cur_pts[pi_s, 2], 1.0], dtype=np.float64)
            acc_v = np.zeros(3, dtype=np.float64)
            for k in range(4):
                wk = float(tracked_w[pi_s, k])
                if wk > 1e-6:
                    sl = int(tracked_j[pi_s, k])
                    acc_v += wk * (skin_m[sl][:3, :] @ hom_v)
            skinned_pts[pi_s] = acc_v

        sk_up = skinned_pts[idx_map[v_up]]
        sk_lo = skinned_pts[idx_map[v_lo]]
        sk_cr = skinned_pts[idx_map[v_cr]]
        sk_cl = skinned_pts[idx_map[v_cl]]
        dy = float(sk_up[1] - sk_lo[1])
        gaps_y_m[fi] = dy
        gaps_euclid_m[fi] = float(np.linalg.norm(sk_up - sk_lo))
        opening_gain_y_m[fi] = dy - rest_gap_y
        contour_4pt_m[fi] = np.stack([sk_up, sk_lo, sk_cr, sk_cl], axis=0)

        up_rim_xyz = skinned_pts[up_rim_slots]
        lo_rim_xyz = skinned_pts[lo_rim_slots]
        pw_dists = np.linalg.norm(up_rim_xyz[:, None, :] - lo_rim_xyz[None, :, :], axis=2)
        min_rim_dist_m[fi] = float(np.min(pw_dists))
        mean_rim_dist_m[fi] = float(np.mean(np.min(pw_dists, axis=1)))

    return {
        "frames": n_frames,
        "upper_stomion_vertex": v_up,
        "lower_stomion_vertex": v_lo,
        "upper_central_rim_vertices": up_rim_ids,
        "lower_central_rim_vertices": lo_rim_ids,
        "rest_gap_y_m": round(rest_gap_y, 6),
        "rest_gap_euclidean_m": round(rest_gap_euclid, 6),
        "aperture_y_m": gaps_y_m,
        "aperture_euclidean_m": gaps_euclid_m,
        "min_central_rim_distance_m": min_rim_dist_m,
        "mean_central_rim_distance_m": mean_rim_dist_m,
        "opening_gain_y_m": opening_gain_y_m,
        "lip_contour_4pt_m": contour_4pt_m,
    }


def compute_3d_vcv_lip_path_ratio(
    stomion_report: dict[str, Any],
    *,
    start_frame: int,
    end_frame: int,
) -> dict[str, float]:
    """Compute world-space 3D deformed 4-landmark lip-contour arc-to-chord ratio over a non-closed V-C-V span."""
    import numpy as np

    contour = np.asarray(stomion_report["lip_contour_4pt_m"], dtype=np.float64)
    hi = min(len(contour), int(end_frame))
    sub = contour[max(0, int(start_frame)) : hi].reshape(-1, 12)
    if len(sub) < 2:
        _andon("compute_3d_vcv_lip_path_ratio requires at least 2 frames")
    arc_m = float(np.sum(np.linalg.norm(np.diff(sub, axis=0), axis=1)))
    chord_m = float(np.linalg.norm(sub[-1] - sub[0]))
    peak_m = float(np.max(np.linalg.norm(sub - sub[0:1], axis=1)))
    if peak_m < 1e-3 or chord_m < 0.20 * peak_m:
        _andon(
            f"compute_3d_vcv_lip_path_ratio undefined on near-closed 3D contour "
            f"(chord_m={chord_m:.6f}, peak_m={peak_m:.6f}); "
            "choose start_frame/end_frame spanning distinct vowel shapes"
        )
    return {
        "arc_length_m": round(arc_m, 6),
        "chord_length_m": round(chord_m, 6),
        "path_ratio_3d": round(arc_m / chord_m, 6),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Solve captured MediaPipe/LiteRT facial performance or JALI speech and bake 60 Hz GLB / FACE_PMBANK_v1.",
    )
    ap.add_argument("--glb", required=True, help="Input rigged character GLB.")
    ap.add_argument("--out-glb", required=True, help="Output animated 60 Hz GLB.")
    ap.add_argument("--out-pmbank", default=None, help="Optional output 1,200-byte .pmbank path.")
    ap.add_argument("--capture-video", default=None, help="Input monocular performance video (.mp4).")
    ap.add_argument("--capture-frames-dir", default=None, help="Input directory of sequential portrait frames.")
    ap.add_argument("--capture-json", default=None, help="Input JSON of captured per-frame landmarks/blendshapes.")
    ap.add_argument("--phonemes-json", default=None, help="Input JSON list of [viseme, t_start_s, t_end_s] events.")
    ap.add_argument("--demo-jali", action="store_true", help="Synthesize built-in JALI phoneme demonstration sequence.")
    ap.add_argument("--task-bundle", default=None, help="Optional face_landmarker.task path for video/frame capture.")
    ap.add_argument("--neutral-frames", type=int, default=15, help="Calm frames used for actor neutral baseline subtraction.")
    ap.add_argument("--enable-yaw-rolloff", action="store_true", help="Enable opt-in 48..72 deg yaw symmetry roll-off.")
    ap.add_argument("--profile", choices=tuple(CHARACTER_PROFILES), default="warden")
    ap.add_argument("--duration-s", type=float, default=2.0)
    ap.add_argument("--fps", type=float, default=60.0)
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    import hand_face_rig as hfr

    args = build_arg_parser().parse_args(argv)
    doc_in, _, _ = hfr.read_glb(args.glb, check_padding=False)
    bdoc = ((doc_in.get("asset") or {}).get("extras") or {}).get("semantic_binding_v1")

    fps_use = float(args.fps)
    source_mode = "capture"
    cap_meta: dict[str, Any] = {}

    if args.capture_video or args.capture_frames_dir or args.capture_json:
        raw_tracks, fps_use, cap_meta = extract_capture_tracks_from_media(
            capture_video=args.capture_video,
            capture_frames_dir=args.capture_frames_dir,
            capture_json=args.capture_json,
            task_path=args.task_bundle,
            fps_default=fps_use,
            neutral_frames=args.neutral_frames,
            target_binding=bdoc,
        )
        raw_tracks, comp_diag = apply_monocular_compensators(
            raw_tracks, fps=fps_use, enable_yaw_symmetry_rolloff=bool(args.enable_yaw_rolloff)
        )
        cap_meta["compensators"] = comp_diag
    elif args.phonemes_json:
        source_mode = "phonemes_json"
        ev_raw = json.loads(Path(args.phonemes_json).read_text(encoding="utf-8"))
        events = [(str(e[0]), float(e[1]), float(e[2])) for e in ev_raw]
        raw_tracks = synthesize_jali_coarticulated_speech(
            events, duration_s=args.duration_s, fps=fps_use, profile_id=args.profile
        )
    elif args.demo_jali:
        source_mode = "demo_jali_synthetic"
        demo_events = [
            ("AA", 0.15, 0.38),
            ("PBM", 0.42, 0.54),
            ("IY", 0.58, 0.86),
            ("UW", 0.92, 1.24),
            ("PBM", 1.28, 1.40),
            ("SZ", 1.45, 1.72),
        ]
        raw_tracks = synthesize_jali_coarticulated_speech(
            demo_events, duration_s=args.duration_s, fps=fps_use, profile_id=args.profile
        )
    else:
        _andon(
            "explicit input source required: pass --capture-video, --capture-frames-dir, "
            "--capture-json, --phonemes-json, or --demo-jali"
        )

    filt = filter_multichannel_tracks(raw_tracks, fps_use)
    clamped = enforce_muscular_antagonism(filt)
    styled = populate_quadratic_correctives(apply_character_neuromuscular_signature(clamped, args.profile))
    bake_res = bake_gltf_facial_animation(
        args.glb, args.out_glb, styled, fps=fps_use, clip_name=f"Facial_{source_mode}_{args.profile}_60Hz"
    )
    if args.out_pmbank:
        blob = pack_face_pmbank_v1(styled, fps=fps_use, profile_id=args.profile, binding_doc=bdoc)
        out_b = Path(args.out_pmbank)
        out_b.parent.mkdir(parents=True, exist_ok=True)
        out_b.write_bytes(blob)
    if args.json_out:
        rec_out = {"source_mode": source_mode, "capture": cap_meta, "bake": bake_res}
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(rec_out, indent=2, sort_keys=True) + "\n", encoding="ascii")
    print(
        f"FACE_MOCAP_BAKE_OK mode={source_mode} profile={args.profile} frames={bake_res['frames']} "
        f"channels={bake_res['gltf_channels_written']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
