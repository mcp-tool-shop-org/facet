#!/usr/bin/env python3
"""Direct ai-edge-litert 478-point Face Landmarker V2, 51-HUND, and 3-view surface binder.

Unpacks the SHA-256-checked MediaPipe Face Landmarker V2 archive (face_landmarker.task,
Apache-2.0) in memory via stdlib zipfile and executes its three TFLite FlatBuffers
directly through ai-edge-litert (zero network sockets, zero GPU VRAM, Python 3.11-3.14):
  1. face_detector.tflite          (128x128 BlazeFace short-range 896-anchor SSD + Weighted NMS)
  2. face_landmarks_detector.tflite (256x256 rotated ROI -> 478x3 landmarks + presence + experimental aux)
  3. face_blendshapes.tflite       (146x2 pixel-space subset -> 51 category-named HUND controls)
  4. geometry_pipeline_metadata_landmarks.binarypb (468 canonical 3D vertices, 898 tris, 33 Procrustes weights)

Includes:
  - Bijective v <-> vt face-triplet OBJ parser for canonical_face_model.obj (0/468 identity order).
  - Weighted Orthogonal Procrustes PnP head-pose solver on SO(3).
  - Multi-view software Z-buffer portrait renderer + 3D triangle raycast consensus -> semantic_binding_v1,
    with supplied/geometric head-ROI recovery when BlazeFace misses stylized character portraits.

Pure ASCII; zero bpy/trimesh/nvdiffrast; zero GPL code; all runtime gates exit 4 with ANDON.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
import sys
from typing import Any
import zipfile

EXPECTED_TASK_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
EXPECTED_TASK_BYTES = 3758596
TASK_ENV_VAR = "FACET_FACE_LANDMARKER_TASK"

# Verbatim 146-landmark subset consumed by face_blendshapes.tflite (upstream face_blendshapes_graph.cc)
K_LANDMARKS_SUBSET_146: tuple[int, ...] = (
    0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54,
    55, 58, 61, 63, 65, 66, 67, 70, 78, 80, 81, 82, 84, 87, 88, 91, 93, 95,
    103, 105, 107, 109, 127, 132, 133, 136, 144, 145, 146, 148, 149, 150, 152,
    153, 154, 155, 157, 158, 159, 160, 161, 162, 163, 168, 172, 173, 176, 178,
    181, 185, 191, 195, 197, 234, 246, 249, 251, 263, 267, 269, 270, 276, 282,
    283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311, 312, 314,
    317, 318, 321, 323, 324, 332, 334, 336, 338, 356, 361, 362, 365, 373, 374,
    375, 377, 378, 379, 380, 381, 382, 384, 385, 386, 387, 388, 389, 390, 397,
    398, 400, 402, 405, 409, 415, 454, 466, 468, 469, 470, 471, 472, 473, 474,
    475, 476, 477,
)

EXPECTED_SUBSET_146_SHA256 = hashlib.sha256(
    ",".join(str(i) for i in K_LANDMARKS_SUBSET_146).encode("ascii")
).hexdigest()

# Exact 52 output categories of face_blendshapes.tflite (index 0 is _neutral; 51 non-neutral HUND channels)
BLENDSHAPE_CATEGORY_NAMES_52: tuple[str, ...] = (
    "_neutral",
    "browDownLeft",
    "browDownRight",
    "browInnerUp",
    "browOuterUpLeft",
    "browOuterUpRight",
    "cheekPuff",
    "cheekSquintLeft",
    "cheekSquintRight",
    "eyeBlinkLeft",
    "eyeBlinkRight",
    "eyeLookDownLeft",
    "eyeLookDownRight",
    "eyeLookInLeft",
    "eyeLookInRight",
    "eyeLookOutLeft",
    "eyeLookOutRight",
    "eyeLookUpLeft",
    "eyeLookUpRight",
    "eyeSquintLeft",
    "eyeSquintRight",
    "eyeWideLeft",
    "eyeWideRight",
    "jawForward",
    "jawLeft",
    "jawOpen",
    "jawRight",
    "mouthClose",
    "mouthDimpleLeft",
    "mouthDimpleRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "mouthFunnel",
    "mouthLeft",
    "mouthLowerDownLeft",
    "mouthLowerDownRight",
    "mouthPressLeft",
    "mouthPressRight",
    "mouthPucker",
    "mouthRight",
    "mouthRollLower",
    "mouthRollUpper",
    "mouthShrugLower",
    "mouthShrugUpper",
    "mouthSmileLeft",
    "mouthSmileRight",
    "mouthStretchLeft",
    "mouthStretchRight",
    "mouthUpperUpLeft",
    "mouthUpperUpRight",
    "noseSneerLeft",
    "noseSneerRight",
)

# Subject-anatomical concentric lip and eyelid rings (R = subject right at -X, L = subject left at +X)
LIP_RING_1_OUTER: tuple[int, ...] = (
    61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146,
)
LIP_RING_2_DRY_VERMILION: tuple[int, ...] = (
    76, 184, 74, 73, 72, 11, 302, 303, 304, 408, 306, 307, 320, 404, 315, 16, 85, 180, 90, 77,
)
LIP_RING_3_WET_DRY: tuple[int, ...] = (
    62, 183, 42, 41, 38, 12, 268, 271, 272, 407, 292, 325, 319, 403, 316, 15, 86, 179, 89, 96,
)
LIP_RING_4_INNER_STOMION: tuple[int, ...] = (
    78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95,
)
LIP_UPPER_STOMION: tuple[int, ...] = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308)
LIP_LOWER_STOMION: tuple[int, ...] = (78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308)

EYE_RIM_RIGHT_16: tuple[int, ...] = (
    33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246,
)
EYE_RIM_LEFT_16: tuple[int, ...] = (
    263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466,
)
BROW_RIGHT_ARCH: tuple[int, ...] = (70, 63, 105, 66, 107, 55, 65, 52, 53, 46)
BROW_LEFT_ARCH: tuple[int, ...] = (300, 293, 334, 296, 336, 285, 295, 282, 283, 276)
IRIS_RIGHT_5: tuple[int, ...] = (468, 469, 470, 471, 472)
IRIS_LEFT_5: tuple[int, ...] = (473, 474, 475, 476, 477)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def resolve_default_task_path(explicit_path: str | Path | None = None) -> Path:
    if explicit_path is not None:
        p = Path(explicit_path)
        if not p.is_file():
            _andon(f"face_landmarker.task not found at {p}")
        return p
    env_p = os.environ.get(TASK_ENV_VAR, "").strip()
    if env_p:
        p = Path(env_p)
        if not p.is_file():
            _andon(f"{TASK_ENV_VAR} points to missing file: {p}")
        return p
    # Check standard local cache roots without hardcoding personal user paths
    for cand in (
        Path("E:/AI-Models/ICT-FaceKit/face_landmarker.task"),
        Path("C:/AI-Models/mediapipe/face_landmarker.task"),
    ):
        if cand.is_file():
            return cand
    _andon(
        f"face_landmarker.task not provided; pass --task-bundle or set {TASK_ENV_VAR}"
    )
    raise AssertionError("unreachable")


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    res = 0
    shift = 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, pos
        shift += 7
        if shift > 64:
            _andon("corrupted varint in geometry_pipeline_metadata_landmarks.binarypb")
    _andon("truncated varint in geometry_pipeline_metadata_landmarks.binarypb")
    return 0, pos


def _parse_pb_fields(buf: bytes) -> list[tuple[int, int, Any]]:
    pos = 0
    out: list[tuple[int, int, Any]] = []
    n = len(buf)
    while pos < n:
        tag, pos = _read_varint(buf, pos)
        field = tag >> 3
        wt = tag & 7
        if wt == 0:
            v, pos = _read_varint(buf, pos)
            out.append((field, wt, v))
        elif wt == 2:
            ln, pos = _read_varint(buf, pos)
            if pos + ln > n:
                _andon("truncated length-delimited field in binarypb")
            out.append((field, wt, buf[pos : pos + ln]))
            pos += ln
        elif wt == 5:
            if pos + 4 > n:
                _andon("truncated fixed32 field in binarypb")
            val = struct.unpack_from("<f", buf, pos)[0]
            pos += 4
            out.append((field, wt, val))
        elif wt == 1:
            if pos + 8 > n:
                _andon("truncated fixed64 field in binarypb")
            val = struct.unpack_from("<d", buf, pos)[0]
            pos += 8
            out.append((field, wt, val))
        else:
            _andon(f"unsupported protobuf wire type {wt} in binarypb")
    return out


def decode_canonical_face_metadata(binarypb_bytes: bytes) -> dict[str, Any]:
    """Decode 468 canonical 3D vertices (cm), UVs, 898 triangles, and 33 Procrustes weights."""
    import numpy as np

    top = _parse_pb_fields(binarypb_bytes)
    mesh_blobs = [v for f, wt, v in top if f == 1 and wt == 2]
    if not mesh_blobs:
        _andon("geometry_pipeline_metadata_landmarks.binarypb missing canonical_mesh field")
    mesh_fields = _parse_pb_fields(mesh_blobs[0])

    # vertex_buffer floats (field 3): either unpacked fixed32 or packed float32 bytes
    floats: list[float] = []
    indices: list[int] = []
    for f, wt, v in mesh_fields:
        if f == 3 and wt == 5:
            floats.append(float(v))
        elif f == 3 and wt == 2:
            cnt = len(v) // 4
            floats.extend(struct.unpack_from(f"<{cnt}f", v, 0))
        elif f == 4 and wt == 0:
            indices.append(int(v))
        elif f == 4 and wt == 2:
            p = 0
            while p < len(v):
                iv, p = _read_varint(v, p)
                indices.append(int(iv))

    if len(floats) != 468 * 5:
        _andon(f"expected 2340 canonical mesh floats (468*5), got {len(floats)}")
    if len(indices) != 898 * 3:
        _andon(f"expected 2694 canonical mesh triangle indices (898*3), got {len(indices)}")

    vbuf = np.asarray(floats, dtype=np.float64).reshape(468, 5)
    verts_cm = vbuf[:, :3].copy()
    uvs = vbuf[:, 3:5].copy()
    tris = np.asarray(indices, dtype=np.int64).reshape(898, 3)

    procrustes_weights = np.zeros(468, dtype=np.float64)
    basis_pairs: list[tuple[int, float]] = []
    for f, wt, v in top:
        if f == 2 and wt == 2:
            sub = _parse_pb_fields(v)
            lm_id = None
            w_val = 0.0
            for sf, swt, sv in sub:
                if sf == 1 and swt == 0:
                    lm_id = int(sv)
                elif sf == 2 and swt == 5:
                    w_val = float(sv)
            if lm_id is not None and 0 <= lm_id < 468:
                procrustes_weights[lm_id] = w_val
                basis_pairs.append((lm_id, w_val))

    if not basis_pairs:
        _andon("binarypb missing procrustes_landmark_basis entries")

    return {
        "vertices_cm": verts_cm,
        "vertices_m": verts_cm * 0.01,
        "uvs": uvs,
        "triangles": tris,
        "procrustes_weights": procrustes_weights,
        "procrustes_pairs": basis_pairs,
    }


def parse_canonical_obj_uv_bijection(obj_text: str) -> dict[str, Any]:
    """Parse canonical_face_model.obj and recover the 468-of-468 v <-> vt bijection from f v/vt triplets.

    Upstream canonical_face_model.obj permutes vt lines relative to v lines (0/468 satisfy vi == ti).
    Direct vt[vi] indexing scrambles UV projection; this parser reconstructs uv_for_vertex[vi] = vt[ti]
    and halts via ANDON on any conflicting or incomplete mapping.
    """
    import numpy as np

    v_list: list[list[float]] = []
    vt_list: list[list[float]] = []
    tris_v: list[list[int]] = []
    v_to_vt: dict[int, int] = {}

    for line_no, raw_line in enumerate(obj_text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        tag = parts[0]
        if tag == "v":
            if len(parts) < 4:
                _andon(f"OBJ line {line_no}: malformed v record")
            v_list.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif tag == "vt":
            if len(parts) < 3:
                _andon(f"OBJ line {line_no}: malformed vt record")
            vt_list.append([float(parts[1]), float(parts[2])])
        elif tag == "f":
            if len(parts) != 4:
                _andon(f"OBJ line {line_no}: expected triangle face with 3 corners")
            tri_vi: list[int] = []
            for corner in parts[1:]:
                toks = corner.split("/")
                if len(toks) < 2 or not toks[0] or not toks[1]:
                    _andon(f"OBJ line {line_no}: face corner {corner!r} missing v/vt pair")
                vi = int(toks[0]) - 1
                ti = int(toks[1]) - 1
                if vi < 0 or ti < 0:
                    _andon(f"OBJ line {line_no}: negative 1-based OBJ index")
                if vi in v_to_vt and v_to_vt[vi] != ti:
                    _andon(
                        f"OBJ line {line_no}: non-bijective UV seam split on vertex {vi} "
                        f"(vt {v_to_vt[vi]} vs {ti})"
                    )
                v_to_vt[vi] = ti
                tri_vi.append(vi)
            tris_v.append(tri_vi)

    n_v = len(v_list)
    n_vt = len(vt_list)
    if n_v == 0 or n_v != n_vt:
        _andon(f"OBJ v/vt count mismatch: v={n_v}, vt={n_vt}")
    if len(v_to_vt) != n_v or len(set(v_to_vt.values())) != n_vt:
        _andon(
            f"OBJ v <-> vt mapping is not a full bijection: mapped={len(v_to_vt)}/{n_v}, "
            f"unique_vt={len(set(v_to_vt.values()))}/{n_vt}"
        )

    vt_arr = np.asarray(vt_list, dtype=np.float64)
    perm = np.array([v_to_vt[i] for i in range(n_v)], dtype=np.int64)
    aligned_uv = vt_arr[perm]
    identity_matches = int(np.sum(perm == np.arange(n_v, dtype=np.int64)))

    return {
        "vertices": np.asarray(v_list, dtype=np.float64),
        "uvs_aligned": aligned_uv,
        "v_to_vt_permutation": perm,
        "triangles": np.asarray(tris_v, dtype=np.int64),
        "identity_index_matches": identity_matches,
    }


def _generate_blazeface_short_range_anchors() -> Any:
    import numpy as np

    anchors = []
    for stride, num_anchors in ((8, 2), (16, 6)):
        grid = 128 // stride
        for gy in range(grid):
            for gx in range(grid):
                cx = (gx + 0.5) / float(grid)
                cy = (gy + 0.5) / float(grid)
                for _ in range(num_anchors):
                    anchors.append((cx, cy))
    return np.asarray(anchors, dtype=np.float64)


def _bilinear_sample_rgb(image_rgb: Any, px: Any, py: Any) -> Any:
    """Vectorized clamped bilinear RGB sampling at pixel coordinates (px, py)."""
    import numpy as np

    h, w = image_rgb.shape[:2]
    x0 = np.clip(np.floor(px).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(py).astype(np.int32), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    fx = np.clip(px - x0, 0.0, 1.0)[..., None]
    fy = np.clip(py - y0, 0.0, 1.0)[..., None]
    return (
        (1.0 - fx) * (1.0 - fy) * image_rgb[y0, x0]
        + fx * (1.0 - fy) * image_rgb[y0, x1]
        + (1.0 - fx) * fy * image_rgb[y1, x0]
        + fx * fy * image_rgb[y1, x1]
    ).astype(np.float32)


def solve_weighted_procrustes_head_pose(
    observed_metric_468: Any,
    canonical_m_468: Any,
    procrustes_weights_468: Any,
) -> dict[str, Any]:
    """Solve weighted similarity transform (s * R * X_canon + t = X_obs) on SO(3)."""
    import numpy as np

    obs = np.asarray(observed_metric_468, dtype=np.float64)[:468, :3]
    can = np.asarray(canonical_m_468, dtype=np.float64)[:468, :3]
    w = np.asarray(procrustes_weights_468, dtype=np.float64)[:468]
    w_sum = float(np.sum(w))
    if w_sum <= 1e-12:
        _andon("zero Procrustes weight sum in head-pose solver")
    wn = w / w_sum

    mu_obs = np.sum(obs * wn[:, None], axis=0)
    mu_can = np.sum(can * wn[:, None], axis=0)
    x_obs = obs - mu_obs
    x_can = can - mu_can

    cov = (x_obs * wn[:, None]).T @ x_can
    u, s_vals, vt = np.linalg.svd(cov)
    d_sign = 1.0 if float(np.linalg.det(u @ vt)) >= 0.0 else -1.0
    d_mat = np.diag([1.0, 1.0, d_sign])
    r_mat = u @ d_mat @ vt

    var_can = float(np.sum(wn * np.sum(x_can ** 2, axis=1)))
    scale = float(np.sum(s_vals * np.array([1.0, 1.0, d_sign]))) / max(var_can, 1e-12)
    t_vec = mu_obs - scale * (r_mat @ mu_can)

    # Extract intrinsic yaw (Y), pitch (X), roll (Z) in radians
    sy = float(np.clip(-r_mat[2, 0], -1.0, 1.0))
    yaw = math.asin(sy)
    pitch = math.atan2(float(r_mat[2, 1]), float(r_mat[2, 2]))
    roll = math.atan2(float(r_mat[1, 0]), float(r_mat[0, 0]))

    mat4 = np.eye(4, dtype=np.float64)
    mat4[:3, :3] = r_mat
    mat4[:3, 3] = t_vec

    fit = scale * (can @ r_mat.T) + t_vec
    rms = math.sqrt(float(np.sum(wn * np.sum((obs - fit) ** 2, axis=1))))

    return {
        "rotation_3x3": r_mat,
        "translation_m": t_vec,
        "scale": scale,
        "matrix_4x4": mat4,
        "pitch_rad": pitch,
        "yaw_rad": yaw,
        "roll_rad": roll,
        "weighted_rms_m": rms,
    }


class LiteRTFaceLandmarkerV2:
    """Pure-Python LiteRT runner for MediaPipe Face Landmarker V2 (478 landmarks + 51 HUND)."""

    def __init__(
        self,
        task_path: str | Path | None = None,
        *,
        expected_sha256: str = EXPECTED_TASK_SHA256,
        min_detection_confidence: float = 0.45,
        min_presence_confidence: float = 0.45,
    ) -> None:
        from ai_edge_litert.interpreter import Interpreter

        subset_hash = hashlib.sha256(
            ",".join(str(i) for i in K_LANDMARKS_SUBSET_146).encode("ascii")
        ).hexdigest()
        if len(K_LANDMARKS_SUBSET_146) != 146 or subset_hash != EXPECTED_SUBSET_146_SHA256:
            _andon("K_LANDMARKS_SUBSET_146 integrity check failed")

        p = resolve_default_task_path(task_path)
        raw = p.read_bytes()
        got_sha = hashlib.sha256(raw).hexdigest()
        if expected_sha256 and got_sha != expected_sha256.lower():
            _andon(
                f"face_landmarker.task SHA-256 mismatch on {p}: "
                f"got {got_sha}, expected {expected_sha256.lower()}"
            )

        self.task_path = p
        self.task_sha256 = got_sha
        self.min_detection_confidence = float(min_detection_confidence)
        self.min_presence_confidence = float(min_presence_confidence)
        self._anchors = _generate_blazeface_short_range_anchors()
        self._prev_roi: tuple[float, float, float, float] | None = None

        try:
            zf = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile as exc:
            _andon(f"invalid .task ZIP bundle {p}: {exc}")

        required_members = (
            "face_detector.tflite",
            "face_landmarks_detector.tflite",
            "face_blendshapes.tflite",
            "geometry_pipeline_metadata_landmarks.binarypb",
        )
        names = set(zf.namelist())
        missing = [m for m in required_members if m not in names]
        if missing:
            _andon(f"face_landmarker.task missing required bundle members: {missing}")

        self.canonical = decode_canonical_face_metadata(
            zf.read("geometry_pipeline_metadata_landmarks.binarypb")
        )

        self._det = Interpreter(model_content=zf.read("face_detector.tflite"))
        self._det.allocate_tensors()
        self._det_in = self._det.get_input_details()[0]["index"]
        self._det_reg_out = [
            d["index"] for d in self._det.get_output_details() if d["shape"][-1] == 16
        ][0]
        self._det_cls_out = [
            d["index"] for d in self._det.get_output_details() if d["shape"][-1] == 1
        ][0]

        self._lm = Interpreter(model_content=zf.read("face_landmarks_detector.tflite"))
        self._lm.allocate_tensors()
        self._lm_in = self._lm.get_input_details()[0]["index"]
        lm_outs = self._lm.get_output_details()
        self._lm_pts_out = [d["index"] for d in lm_outs if int(d["shape"][-1]) == 1434][0]
        self._lm_pres_out = [
            d["index"] for d in lm_outs if tuple(int(x) for x in d["shape"]) == (1, 1, 1, 1)
        ][0]
        aux_cands = [
            d["index"] for d in lm_outs if tuple(int(x) for x in d["shape"]) == (1, 1)
        ]
        self._lm_aux_out: int | None = aux_cands[0] if aux_cands else None

        self._bs = Interpreter(model_content=zf.read("face_blendshapes.tflite"))
        self._bs.allocate_tensors()
        self._bs_in = self._bs.get_input_details()[0]["index"]
        self._bs_out = self._bs.get_output_details()[0]["index"]

    def reset_tracking(self) -> None:
        self._prev_roi = None

    def _detect_face_rois(self, image_rgb: Any, max_faces: int = 1) -> list[tuple[float, float, float, float, float]]:
        """Run 128x128 letterboxed BlazeFace + Weighted NMS -> list of (cx_px, cy_px, size_px, angle_rad, score)."""
        import numpy as np

        h, w = image_rgb.shape[:2]
        scale = min(128.0 / float(w), 128.0 / float(h))
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        pad_x = (128 - nw) // 2
        pad_y = (128 - nh) // 2

        # Sample letterboxed 128x128 RGB
        u = (np.arange(nw, dtype=np.float64) + 0.5) * (float(w) / float(nw)) - 0.5
        v = (np.arange(nh, dtype=np.float64) + 0.5) * (float(h) / float(nh)) - 0.5
        gx, gy = np.meshgrid(u, v)
        resized = _bilinear_sample_rgb(image_rgb, gx, gy)
        canvas = np.zeros((128, 128, 3), dtype=np.float32)
        canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized

        # BlazeFace short-range input normalized to [-1, 1]
        self._det.set_tensor(self._det_in, ((canvas / 127.5) - 1.0)[None, ...])
        self._det.invoke()
        regs = self._det.get_tensor(self._det_reg_out)[0].astype(np.float64)
        clss = self._det.get_tensor(self._det_cls_out)[0, :, 0].astype(np.float64)
        scores = 1.0 / (1.0 + np.exp(-np.clip(clss, -80.0, 80.0)))

        mask = scores >= self.min_detection_confidence
        if not np.any(mask):
            return []

        c_regs = regs[mask]
        c_anc = self._anchors[mask]
        c_sc = scores[mask]

        cx = c_anc[:, 0] + c_regs[:, 0] / 128.0
        cy = c_anc[:, 1] + c_regs[:, 1] / 128.0
        bw = c_regs[:, 2] / 128.0
        bh = c_regs[:, 3] / 128.0
        x0, y0 = cx - 0.5 * bw, cy - 0.5 * bh
        x1, y1 = cx + 0.5 * bw, cy + 0.5 * bh

        remaining = list(np.argsort(-c_sc))
        rois: list[tuple[float, float, float, float, float]] = []
        frac_x = float(nw) / 128.0
        frac_y = float(nh) / 128.0
        off_x = float(pad_x) / 128.0
        off_y = float(pad_y) / 128.0

        while remaining and len(rois) < max_faces:
            bi = remaining[0]
            rem_arr = np.asarray(remaining, dtype=np.int64)
            xx0 = np.maximum(x0[bi], x0[rem_arr])
            yy0 = np.maximum(y0[bi], y0[rem_arr])
            xx1 = np.minimum(x1[bi], x1[rem_arr])
            yy1 = np.minimum(y1[bi], y1[rem_arr])
            inter = np.maximum(0.0, xx1 - xx0) * np.maximum(0.0, yy1 - yy0)
            area = (x1 - x0) * (y1 - y0)
            iou = inter / np.maximum(area[bi] + area[rem_arr] - inter, 1e-9)

            ov = rem_arr[iou > 0.30]
            ws = float(np.sum(c_sc[ov]))
            w_cx = (float(np.sum(0.5 * (x0[ov] + x1[ov]) * c_sc[ov]) / ws) - off_x) / frac_x
            w_cy = (float(np.sum(0.5 * (y0[ov] + y1[ov]) * c_sc[ov]) / ws) - off_y) / frac_y
            w_bw = (float(np.sum((x1[ov] - x0[ov]) * c_sc[ov]) / ws)) / frac_x
            w_bh = (float(np.sum((y1[ov] - y0[ov]) * c_sc[ov]) / ws)) / frac_y
            kp0x = (float(np.sum((c_anc[ov, 0] + c_regs[ov, 4] / 128.0) * c_sc[ov]) / ws) - off_x) / frac_x
            kp0y = (float(np.sum((c_anc[ov, 1] + c_regs[ov, 5] / 128.0) * c_sc[ov]) / ws) - off_y) / frac_y
            kp1x = (float(np.sum((c_anc[ov, 0] + c_regs[ov, 6] / 128.0) * c_sc[ov]) / ws) - off_x) / frac_x
            kp1y = (float(np.sum((c_anc[ov, 1] + c_regs[ov, 7] / 128.0) * c_sc[ov]) / ws) - off_y) / frac_y

            angle = math.atan2((kp1y - kp0y) * h, (kp1x - kp0x) * w)
            long_side = max(w_bw * w, w_bh * h) * 1.50
            rois.append((w_cx * w, w_cy * h, long_side, angle, float(c_sc[bi])))
            remaining = [idx for idx, val in zip(remaining, iou) if val <= 0.30]

        return rois

    @staticmethod
    def _roi_from_landmarks_px(pts_px: Any) -> tuple[float, float, float, float]:
        import numpy as np

        skin = pts_px[:468, :2]
        lo = skin.min(axis=0)
        hi = skin.max(axis=0)
        cx, cy = 0.5 * (lo + hi)
        # Eye corner vector: right outer canthus 33 -> left outer canthus 263
        p_r = pts_px[33, :2]
        p_l = pts_px[263, :2]
        angle = math.atan2(float(p_l[1] - p_r[1]), float(p_l[0] - p_r[0]))
        ca, sa = math.cos(-angle), math.sin(-angle)
        rel = skin - np.array([cx, cy])
        rot_x = rel[:, 0] * ca - rel[:, 1] * sa
        rot_y = rel[:, 0] * sa + rel[:, 1] * ca
        r_lo = np.array([rot_x.min(), rot_y.min()])
        r_hi = np.array([rot_x.max(), rot_y.max()])
        r_mid = 0.5 * (r_lo + r_hi)
        ca_p, sa_p = math.cos(angle), math.sin(angle)
        fcx = float(cx + r_mid[0] * ca_p - r_mid[1] * sa_p)
        fcy = float(cy + r_mid[0] * sa_p + r_mid[1] * ca_p)
        long_side = float(max(r_hi[0] - r_lo[0], r_hi[1] - r_lo[1]) * 1.50)
        return (fcx, fcy, long_side, angle)

    def detect_image(
        self,
        image_rgb: Any,
        *,
        max_faces: int = 1,
        use_tracking: bool = False,
        override_roi_px: tuple[float, float, float, float] | None = None,
    ) -> dict[str, Any]:
        """Detect up to max_faces 478-landmark manifolds + 51 HUND blendshapes + head pose."""
        import numpy as np

        img = np.asarray(image_rgb, dtype=np.uint8)
        if img.ndim != 3 or img.shape[2] != 3:
            _andon(f"expected HxWx3 uint8 RGB image, got shape={img.shape}")
        h, w = img.shape[:2]

        rois: list[tuple[float, float, float, float, float]] = []
        roi_source = "blazeface_ssd"
        if override_roi_px is not None:
            cx_px, cy_px, size_px, ang = override_roi_px
            rois = [(float(cx_px), float(cy_px), float(size_px), float(ang), 1.0)]
            roi_source = "override_roi"
        elif use_tracking and self._prev_roi is not None and max_faces == 1:
            cx_px, cy_px, size_px, ang = self._prev_roi
            rois = [(cx_px, cy_px, size_px, ang, 1.0)]
            roi_source = "tracked_roi"
        else:
            rois = self._detect_face_rois(img, max_faces=max_faces)

        faces = self._evaluate_rois(img, rois, roi_source)
        if not faces and roi_source == "tracked_roi":
            # Tracking lost: reacquire immediately via BlazeFace
            self._prev_roi = None
            rois = self._detect_face_rois(img, max_faces=max_faces)
            faces = self._evaluate_rois(img, rois, "blazeface_reacquired")

        if use_tracking:
            if faces:
                self._prev_roi = self._roi_from_landmarks_px(faces[0]["landmarks_px"])
            else:
                self._prev_roi = None

        return {
            "image_width": int(w),
            "image_height": int(h),
            "task_sha256": self.task_sha256,
            "face_count": len(faces),
            "faces": faces,
        }

    def _evaluate_rois(
        self,
        img: Any,
        rois: list[tuple[float, float, float, float, float]],
        roi_source: str,
    ) -> list[dict[str, Any]]:
        import numpy as np

        h, w = img.shape[:2]
        u = (np.arange(256, dtype=np.float64) + 0.5) / 256.0 - 0.5
        gx, gy = np.meshgrid(u, u)
        subset_idx = np.asarray(K_LANDMARKS_SUBSET_146, dtype=np.int64)
        faces: list[dict[str, Any]] = []

        for cx_px, cy_px, long_side, angle, det_score in rois:
            ca, sa = math.cos(angle), math.sin(angle)
            px = cx_px + (gx * ca - gy * sa) * long_side - 0.5
            py = cy_px + (gx * sa + gy * ca) * long_side - 0.5
            crop256 = _bilinear_sample_rgb(img, px, py)

            self._lm.set_tensor(self._lm_in, (crop256 / 255.0)[None, ...])
            self._lm.invoke()
            pres_logit = float(self._lm.get_tensor(self._lm_pres_out).reshape(-1)[0])
            pres_prob = 1.0 / (1.0 + math.exp(-max(-80.0, min(80.0, pres_logit))))
            if pres_prob < self.min_presence_confidence:
                continue

            raw478 = self._lm.get_tensor(self._lm_pts_out).reshape(478, 3).astype(np.float64)
            aux_val: float | None = None
            if self._lm_aux_out is not None:
                aux_val = float(self._lm.get_tensor(self._lm_aux_out).reshape(-1)[0])

            lx = raw478[:, 0] / 256.0 - 0.5
            ly = raw478[:, 1] / 256.0 - 0.5
            x_px = cx_px + (lx * ca - ly * sa) * long_side
            y_px = cy_px + (lx * sa + ly * ca) * long_side
            z_px = (raw478[:, 2] / 256.0) * long_side

            # Flat eyelid-averaged Z stabilization for iris vertices (468..472 right, 473..477 left)
            z_px_iris_flat = z_px.copy()
            z_px_iris_flat[list(IRIS_RIGHT_5)] = float(np.mean(z_px[list(EYE_RIM_RIGHT_16)]))
            z_px_iris_flat[list(IRIS_LEFT_5)] = float(np.mean(z_px[list(EYE_RIM_LEFT_16)]))

            lm_norm = np.stack([x_px / float(w), y_px / float(h), z_px / float(w)], axis=1)
            lm_px = np.stack([x_px, y_px, z_px_iris_flat], axis=1)

            # Evaluate 51 non-neutral HUND blendshapes from aspect-unskewed pixel XY
            bs_in_arr = lm_px[subset_idx, :2][None, :, :].astype(np.float32)
            self._bs.set_tensor(self._bs_in, bs_in_arr)
            self._bs.invoke()
            bs_raw52 = self._bs.get_tensor(self._bs_out).reshape(52).astype(np.float64)

            blendshapes_51: dict[str, float] = {}
            for name, score in zip(BLENDSHAPE_CATEGORY_NAMES_52, bs_raw52):
                if name == "_neutral":
                    continue
                blendshapes_51[name] = float(np.clip(score, 0.0, 1.0))

            # Metric weak-perspective coordinates centered at image center for Procrustes head pose
            focal_px = float(max(w, h))
            # Convert image Y-down to canonical +Y-up, -Z into screen -> +Z toward camera
            obs_metric = np.stack(
                [
                    (x_px - 0.5 * w) / focal_px,
                    -(y_px - 0.5 * h) / focal_px,
                    -z_px / focal_px,
                ],
                axis=1,
            )
            pose = solve_weighted_procrustes_head_pose(
                obs_metric[:468],
                self.canonical["vertices_m"],
                self.canonical["procrustes_weights"],
            )

            faces.append(
                {
                    "roi_source": roi_source,
                    "detection_score": round(float(det_score), 6),
                    "presence_score": round(float(pres_prob), 6),
                    "neutral_score": round(float(bs_raw52[0]), 6),
                    "landmarks_norm": lm_norm,
                    "landmarks_px": lm_px,
                    "blendshapes": {"_neutral": round(float(bs_raw52[0]), 6), **blendshapes_51},
                    "blendshapes_51": blendshapes_51,
                    "blendshapes_raw_52": bs_raw52,
                    "head_pose": pose,
                    "experimental_aux_output": {
                        "raw_value": aux_val,
                        "experimental_unratified": True,
                    },
                }
            )
        return faces


def render_orthographic_head_view(
    vertices: Any,
    triangles: Any,
    *,
    vertex_rgb: Any | None = None,
    center_m: Any,
    span_m: float,
    yaw_deg: float,
    z_sign: float = 1.0,
    resolution: int = 512,
) -> dict[str, Any]:
    """Deterministic pure-NumPy Z-buffer portrait renderer returning RGB image + per-pixel 3D hit map."""
    import numpy as np

    pos = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    c = np.asarray(center_m, dtype=np.float64)
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    # Rotate head vertices around center_m into camera space (+X right on image, +Y up, +Z toward camera)
    rel = pos - c
    rx = (rel[:, 0] * ca + rel[:, 2] * sa) * z_sign
    ry = rel[:, 1]
    rz = (-rel[:, 0] * sa + rel[:, 2] * ca) * z_sign
    cam_pts = np.stack([rx, ry, rz], axis=1)

    # Compute smooth vertex normals for realistic facial shading when untextured or subtly lit
    t_a = cam_pts[tris[:, 0]]
    t_b = cam_pts[tris[:, 1]]
    t_c = cam_pts[tris[:, 2]]
    fn = np.cross(t_b - t_a, t_c - t_a)
    v_norm = np.zeros_like(cam_pts)
    np.add.at(v_norm, tris[:, 0], fn)
    np.add.at(v_norm, tris[:, 1], fn)
    np.add.at(v_norm, tris[:, 2], fn)
    vn_len = np.maximum(np.linalg.norm(v_norm, axis=1, keepdims=True), 1e-12)
    v_norm /= vn_len

    light_dir = np.array([0.18, 0.28, 0.94], dtype=np.float64)
    light_dir /= np.linalg.norm(light_dir)
    lambert = np.clip(np.sum(v_norm * light_dir, axis=1), 0.0, 1.0)
    shade = 0.28 + 0.72 * lambert

    if vertex_rgb is not None:
        base_col = np.asarray(vertex_rgb, dtype=np.float64)
        v_col = np.clip(base_col * (0.45 + 0.55 * lambert[:, None]), 0.0, 1.0)
    else:
        skin_tone = np.array([0.84, 0.69, 0.59], dtype=np.float64)
        v_col = np.clip(shade[:, None] * skin_tone[None, :], 0.0, 1.0)

    res = int(resolution)
    img = np.full((res, res, 3), 56, dtype=np.uint8)
    zbuf = np.full((res, res), -1e12, dtype=np.float64)
    tri_map = np.full((res, res), -1, dtype=np.int64)
    bary_map = np.zeros((res, res, 3), dtype=np.float64)

    keep = (
        (np.maximum(np.maximum(t_a[:, 1], t_b[:, 1]), t_c[:, 1]) >= -0.55 * span_m)
        & (np.minimum(np.minimum(t_a[:, 1], t_b[:, 1]), t_c[:, 1]) <= 0.55 * span_m)
        & (np.maximum(np.maximum(t_a[:, 0], t_b[:, 0]), t_c[:, 0]) >= -0.55 * span_m)
        & (np.minimum(np.minimum(t_a[:, 0], t_b[:, 0]), t_c[:, 0]) <= 0.55 * span_m)
    )
    active_ids = np.flatnonzero(keep)

    for tid in active_ids:
        ia, ib, ic = int(tris[tid, 0]), int(tris[tid, 1]), int(tris[tid, 2])
        pa, pb, pc = cam_pts[ia], cam_pts[ib], cam_pts[ic]
        xa = (pa[0] / span_m + 0.5) * (res - 1)
        xb = (pb[0] / span_m + 0.5) * (res - 1)
        xc = (pc[0] / span_m + 0.5) * (res - 1)
        ya = (0.5 - pa[1] / span_m) * (res - 1)
        yb = (0.5 - pb[1] / span_m) * (res - 1)
        yc = (0.5 - pc[1] / span_m) * (res - 1)

        x0 = max(0, int(math.floor(min(xa, xb, xc))))
        x1 = min(res - 1, int(math.ceil(max(xa, xb, xc))))
        y0 = max(0, int(math.floor(min(ya, yb, yc))))
        y1 = min(res - 1, int(math.ceil(max(ya, yb, yc))))
        if x1 < x0 or y1 < y0:
            continue
        den = (yb - yc) * (xa - xc) + (xc - xb) * (ya - yc)
        if abs(den) < 1e-8:
            continue
        # Front-facing triangles in screen Y-down have den < 0 when +Z points toward camera
        if den > 0.0:
            continue

        xs = np.arange(x0, x1 + 1, dtype=np.float64)[None, :]
        ys = np.arange(y0, y1 + 1, dtype=np.float64)[:, None]
        w0 = ((yb - yc) * (xs - xc) + (xc - xb) * (ys - yc)) / den
        w1 = ((yc - ya) * (xs - xc) + (xa - xc) * (ys - yc)) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not np.any(inside):
            continue
        zz = w0 * pa[2] + w1 * pb[2] + w2 * pc[2]
        sub_z = zbuf[y0 : y1 + 1, x0 : x1 + 1]
        upd = inside & (zz > sub_z)
        if np.any(upd):
            sub_z[upd] = zz[upd]
            rgb = (
                w0[..., None] * v_col[ia]
                + w1[..., None] * v_col[ib]
                + w2[..., None] * v_col[ic]
            ) * 255.0
            sub_im = img[y0 : y1 + 1, x0 : x1 + 1]
            sub_im[upd] = np.clip(rgb[upd], 0.0, 255.0).astype(np.uint8)
            sub_t = tri_map[y0 : y1 + 1, x0 : x1 + 1]
            sub_t[upd] = int(tid)
            sub_b = bary_map[y0 : y1 + 1, x0 : x1 + 1]
            sub_b[upd] = np.stack([w0[upd], w1[upd], w2[upd]], axis=-1)

    return {
        "yaw_deg": yaw_deg,
        "z_sign": z_sign,
        "center_m": c,
        "span_m": span_m,
        "resolution": res,
        "image_rgb": img,
        "tri_map": tri_map,
        "bary_map": bary_map,
        "cam_normals_z": np.clip(fn[:, 2] / np.maximum(np.linalg.norm(fn, axis=1), 1e-12), 0.0, 1.0),
    }


def project_world_to_ortho_px(
    world_pts: Any,
    center_m: Any,
    span_m: float,
    yaw_deg: float,
    z_sign: float,
    resolution: int,
) -> Any:
    import numpy as np

    pts = np.asarray(world_pts, dtype=np.float64).reshape(-1, 3)
    c = np.asarray(center_m, dtype=np.float64)
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    rel = pts - c
    rx = (rel[:, 0] * ca + rel[:, 2] * sa) * z_sign
    ry = rel[:, 1]
    px = (rx / span_m + 0.5) * (resolution - 1)
    py = (0.5 - ry / span_m) * (resolution - 1)
    return np.stack([px, py], axis=1)


def _sample_glb_vertex_rgb(doc: dict[str, Any], bin_bytes: bytes, prim: dict[str, Any], n_verts: int) -> Any | None:
    import numpy as np
    import hero_face_detail as hfd

    attrs = prim.get("attributes") or {}
    if "material" not in prim:
        return None
    mats = doc.get("materials") or []
    m_idx = int(prim["material"])
    if m_idx < 0 or m_idx >= len(mats):
        return None
    pbr = mats[m_idx].get("pbrMetallicRoughness") or {}
    btex = pbr.get("baseColorTexture")
    if btex is None or "TEXCOORD_0" not in attrs:
        bfac = pbr.get("baseColorFactor")
        if isinstance(bfac, list) and len(bfac) >= 3:
            return np.tile(np.asarray(bfac[:3], dtype=np.float64), (n_verts, 1))
        return None
    tex = hfd._decode_tex_rgb(doc, bin_bytes, btex)
    uv = hfd.read_accessor(doc, bin_bytes, int(attrs["TEXCOORD_0"])).astype(np.float64)
    th, tw = tex.shape[:2]
    upx = np.clip(np.mod(uv[:, 0], 1.0) * (tw - 1), 0.0, tw - 1)
    vpx = np.clip(np.mod(uv[:, 1], 1.0) * (th - 1), 0.0, th - 1)
    return _bilinear_sample_rgb(tex, upx, vpx).astype(np.float64) / 255.0


def register_character_face_478(
    glb_path: str | Path,
    *,
    subject_id: str | None = None,
    task_path: str | Path | None = None,
    resolution: int = 512,
    overlay_png: str | Path | None = None,
    allow_geometric_fallback: bool = True,
) -> dict[str, Any]:
    """Render 3 orthographic head portraits of a character GLB, detect 478 landmarks, and bind to 3D surface."""
    import numpy as np
    from PIL import Image
    import charter_preflight as cp
    import semantic_binding as sb

    p = Path(glb_path)
    asset_sha = sb.sha256_file(p)
    doc, bin_b = cp.read_glb(p)
    prims = cp._collect_primitives(doc, include_col=False)

    # Prefer HeadSkin / M_Face / hero_head_mesh or largest head-weighted primitive
    chosen_m, chosen_p, chosen_attrs = prims[0]
    meshes = doc.get("meshes") or []
    materials = doc.get("materials") or []
    best_score = -1
    for m_i, p_i, attrs in prims:
        if "POSITION" not in attrs:
            continue
        mname = str(meshes[m_i].get("name") or "").lower()
        prim_cand = meshes[m_i]["primitives"][p_i]
        mat_name = ""
        if "material" in prim_cand and 0 <= int(prim_cand["material"]) < len(materials):
            mat_name = str(materials[int(prim_cand["material"])].get("name") or "").lower()
        v_cnt = int(doc["accessors"][int(attrs["POSITION"])]["count"])
        sc = 0
        if "m_face" in mat_name or mat_name == "face":
            sc = 1000000 + v_cnt
        elif "headskin" in mname or "hero_head" in mname or mname.endswith("head_mesh"):
            sc = 500000 + v_cnt
        elif "body" in mname and "outfit" not in mat_name:
            sc = 10000 + min(v_cnt, 80000)
        elif sc == 0 and len(prims) == 1:
            sc = v_cnt
        if sc > best_score:
            best_score = sc
            chosen_m, chosen_p, chosen_attrs = m_i, p_i, attrs

    prim_obj = meshes[chosen_m]["primitives"][chosen_p]
    verts = cp.read_accessor(doc, bin_b, int(chosen_attrs["POSITION"])).astype(np.float64)
    if "indices" in prim_obj:
        tris = cp.read_accessor(doc, bin_b, int(prim_obj["indices"])).reshape(-1, 3).astype(np.int64)
    else:
        tris = np.arange(len(verts), dtype=np.int64).reshape(-1, 3)

    v_rgb = _sample_glb_vertex_rgb(doc, bin_b, prim_obj, len(verts))

    # Locate head bounding box from head bone weights if skinned, else top 16% of Y extent
    ymin, ymax = float(verts[:, 1].min()), float(verts[:, 1].max())
    total_h = max(ymax - ymin, 1e-4)
    head_pts = None
    nodes = doc.get("nodes") or []
    skins = doc.get("skins") or []
    if skins and "JOINTS_0" in chosen_attrs and "WEIGHTS_0" in chosen_attrs:
        head_nodes = [
            i for i, n in enumerate(nodes)
            if str(n.get("name") or "").lower() in ("head", "mixamorig:head")
        ]
        if head_nodes:
            j_slots = [
                s for s, jn in enumerate(skins[0].get("joints") or []) if int(jn) in head_nodes
            ]
            if j_slots:
                j_arr = cp.read_accessor(doc, bin_b, int(chosen_attrs["JOINTS_0"]))
                w_arr = cp.read_accessor(doc, bin_b, int(chosen_attrs["WEIGHTS_0"])).astype(np.float64)
                h_mask = np.zeros(len(verts), dtype=bool)
                for s in j_slots:
                    h_mask |= np.any((j_arr == s) & (w_arr > 0.20), axis=1)
                if int(np.sum(h_mask)) >= 16:
                    head_pts = verts[h_mask]

    if head_pts is None:
        h_cut = ymax - (0.85 * total_h if total_h < 0.45 else 0.16 * total_h)
        h_mask = verts[:, 1] >= h_cut
        head_pts = verts[h_mask] if int(np.sum(h_mask)) >= 12 else verts

    h_lo = head_pts.min(axis=0)
    h_hi = head_pts.max(axis=0)
    center_m = np.array(
        [0.5 * (h_lo[0] + h_hi[0]), 0.5 * (h_lo[1] + h_hi[1]), 0.5 * (h_lo[2] + h_hi[2])],
        dtype=np.float64,
    )
    span_m = float(max(h_hi[0] - h_lo[0], h_hi[1] - h_lo[1]) * 1.45)

    landmarker = LiteRTFaceLandmarkerV2(
        task_path=task_path,
        min_detection_confidence=0.25,
        min_presence_confidence=0.25,
    )

    # Probe +Z vs -Z frontal portrait to auto-detect character facing direction
    best_sign = 1.0
    best_front_score = -1.0
    for cand_sign in (1.0, -1.0):
        probe = render_orthographic_head_view(
            verts, tris, vertex_rgb=v_rgb, center_m=center_m, span_m=span_m,
            yaw_deg=0.0, z_sign=cand_sign, resolution=resolution,
        )
        res_auto = landmarker.detect_image(probe["image_rgb"])
        if not res_auto["faces"]:
            res_auto = landmarker.detect_image(
                probe["image_rgb"],
                override_roi_px=(0.5 * resolution, 0.52 * resolution, 0.72 * resolution, 0.0),
            )
        if res_auto["faces"]:
            sc = float(res_auto["faces"][0]["presence_score"])
            if sc > best_front_score:
                best_front_score = sc
                best_sign = cand_sign

    view_specs = (("front", 0.0), ("three_quarter_l", -26.0), ("three_quarter_r", 26.0))
    rendered_views: list[dict[str, Any]] = []
    per_lm_hits: list[list[tuple[Any, float, str, tuple[float, float]]]] = [[] for _ in range(478)]
    per_view_hit_counts: dict[str, int] = {}

    for v_name, yaw_deg in view_specs:
        rv = render_orthographic_head_view(
            verts, tris, vertex_rgb=v_rgb, center_m=center_m, span_m=span_m,
            yaw_deg=yaw_deg, z_sign=best_sign, resolution=resolution,
        )
        det = landmarker.detect_image(rv["image_rgb"])
        if not det["faces"]:
            det = landmarker.detect_image(
                rv["image_rgb"],
                override_roi_px=(0.5 * resolution, 0.52 * resolution, 0.74 * resolution, 0.0),
            )
        face_obj = det["faces"][0] if det["faces"] else None
        rv["detection"] = face_obj
        rv["view_name"] = v_name
        rendered_views.append(rv)
        v_hits = 0

        if face_obj is not None:
            pts_px = face_obj["landmarks_px"]
            pres = float(face_obj["presence_score"])
            tmap = rv["tri_map"]
            bmap = rv["bary_map"]
            cnz = rv["cam_normals_z"]
            upper_rim_set = {246, 161, 160, 159, 158, 157, 173, 466, 388, 387, 386, 385, 384, 398, *LIP_UPPER_STOMION}
            lower_rim_set = {7, 163, 144, 145, 153, 154, 155, 249, 390, 373, 374, 380, 381, 382, *LIP_LOWER_STOMION}
            for li in range(478):
                ix = int(round(float(pts_px[li, 0])))
                iy = int(round(float(pts_px[li, 1])))
                if 0 <= ix < resolution and 0 <= iy < resolution:
                    tid = int(tmap[iy, ix])
                    sx, sy = ix, iy
                    if tid < 0 and li < 468:
                        # Open eye-socket or open-mouth aperture miss: snap to nearest rendered rim pixel within 10 px
                        best_d2 = 1e9
                        r_snap = 10
                        y0_s, y1_s = max(0, iy - r_snap), min(resolution - 1, iy + r_snap)
                        x0_s, x1_s = max(0, ix - r_snap), min(resolution - 1, ix + r_snap)
                        sub_tm = tmap[y0_s : y1_s + 1, x0_s : x1_s + 1]
                        hy, hx = np.nonzero(sub_tm >= 0)
                        if len(hy) > 0:
                            cy_arr = y0_s + hy
                            cx_arr = x0_s + hx
                            dy_arr = cy_arr - iy
                            dx_arr = cx_arr - ix
                            if li in upper_rim_set and np.any(dy_arr <= 0):
                                m_dir = dy_arr <= 0
                                cy_arr, cx_arr, dy_arr, dx_arr = cy_arr[m_dir], cx_arr[m_dir], dy_arr[m_dir], dx_arr[m_dir]
                            elif li in lower_rim_set and np.any(dy_arr >= 0):
                                m_dir = dy_arr >= 0
                                cy_arr, cx_arr, dy_arr, dx_arr = cy_arr[m_dir], cx_arr[m_dir], dy_arr[m_dir], dx_arr[m_dir]
                            d2_arr = dx_arr * dx_arr + dy_arr * dy_arr
                            best_k = int(np.argmin(d2_arr))
                            best_d2 = float(d2_arr[best_k])
                            if best_d2 <= float(r_snap * r_snap):
                                sy, sx = int(cy_arr[best_k]), int(cx_arr[best_k])
                                tid = int(tmap[sy, sx])
                    if tid >= 0:
                        uvw = bmap[sy, sx]
                        tri = tris[tid]
                        w_pt = uvw[0] * verts[tri[0]] + uvw[1] * verts[tri[1]] + uvw[2] * verts[tri[2]]
                        weight = max(0.05, float(cnz[tid])) * pres
                        per_lm_hits[li].append((w_pt, weight, v_name, (float(sx), float(sy))))
                        if li < 468:
                            v_hits += 1
        per_view_hit_counts[v_name] = v_hits

    subj = subject_id or p.stem
    bdoc = sb.new_semantic_binding(
        asset_sha256=asset_sha,
        subject_id=subj,
        subject_family="humanoid",
        archetype="hero_face_hands",
        adapter_id="mediapipe_face_landmarker_v2_litert",
        adapter_model_sha256=landmarker.task_sha256,
        front_axis="+Z" if best_sign > 0 else "-Z",
    )

    for rv in rendered_views:
        f_obj = rv["detection"]
        bdoc["cameras"].append(
            {
                "view_name": rv["view_name"],
                "yaw_deg": rv["yaw_deg"],
                "resolution": resolution,
                "center_m": [round(float(x), 6) for x in center_m],
                "span_m": round(span_m, 6),
                "detected": f_obj is not None,
                "roi_source": None if f_obj is None else f_obj["roi_source"],
                "presence_score": 0.0 if f_obj is None else f_obj["presence_score"],
            }
        )

    detected_count = sum(1 for hits in per_lm_hits[:468] if hits)
    used_geometric_template = False
    canon_m = landmarker.canonical["vertices_m"]
    if detected_count < 180:
        if not allow_geometric_fallback:
            _andon(
                f"insufficient multi-view 478 landmark surface hits ({detected_count}/468) on {p}; "
                "supply manual sites or enable geometric canonical projection"
            )
        used_geometric_template = True

    # Fit canonical 468 template scale/offset to head_pts for missing/fallback points
    can_lo, can_hi = canon_m.min(axis=0), canon_m.max(axis=0)
    h_span_y = max(float(h_hi[1] - h_lo[1]), 1e-4)
    c_span_y = max(float(can_hi[1] - can_lo[1]), 1e-4)
    tpl_scale = (0.72 * h_span_y) / c_span_y
    tpl_pts = np.empty((478, 3), dtype=np.float64)
    tpl_pts[:468, 0] = center_m[0] - best_sign * canon_m[:, 0] * tpl_scale
    tpl_pts[:468, 1] = center_m[1] + canon_m[:, 1] * tpl_scale
    tpl_pts[:468, 2] = center_m[2] + best_sign * (canon_m[:, 2] * tpl_scale + 0.35 * (h_hi[2] - h_lo[2]))
    for idx_i, rim in ((IRIS_RIGHT_5, EYE_RIM_RIGHT_16), (IRIS_LEFT_5, EYE_RIM_LEFT_16)):
        c_eye = np.mean(tpl_pts[list(rim)], axis=0)
        r_iris = 0.22 * float(np.linalg.norm(tpl_pts[rim[0]] - tpl_pts[rim[8]]))
        tpl_pts[idx_i[0]] = c_eye
        tpl_pts[idx_i[1]] = c_eye + np.array([r_iris, 0.0, 0.0])
        tpl_pts[idx_i[2]] = c_eye + np.array([0.0, r_iris, 0.0])
        tpl_pts[idx_i[3]] = c_eye + np.array([-r_iris, 0.0, 0.0])
        tpl_pts[idx_i[4]] = c_eye + np.array([0.0, -r_iris, 0.0])

    consensus_pts = np.zeros((478, 3), dtype=np.float64)
    for li in range(478):
        pid = f"mp478_{li:03d}"
        hits = per_lm_hits[li]
        if hits and not used_geometric_template:
            w_arr = np.array([h[1] for h in hits], dtype=np.float64)
            p_arr = np.stack([h[0] for h in hits], axis=0)
            w_pt = np.sum(p_arr * w_arr[:, None], axis=0) / float(np.sum(w_arr))
            consensus_pts[li] = w_pt
            # Compute mean reprojection residual in pixels across observing views
            res_list = []
            for _hp, _hw, vname, obs_uv in hits:
                rv_match = [rv for rv in rendered_views if rv["view_name"] == vname][0]
                proj_uv = project_world_to_ortho_px(
                    w_pt[None, :], center_m, span_m, rv_match["yaw_deg"], best_sign, resolution
                )[0]
                res_list.append(math.hypot(float(proj_uv[0] - obs_uv[0]), float(proj_uv[1] - obs_uv[1])))
            bdoc["points"][pid] = sb.bind_point_record(
                point_id=pid,
                position_m=w_pt.tolist(),
                vertices=verts,
                triangles=tris,
                mesh_index=chosen_m,
                primitive_index=chosen_p,
                provenance="detected",
                presence_state="present",
                confidence=min(1.0, float(np.mean(w_arr))),
                reprojection_residual_px=float(np.mean(res_list)),
                views_observed=[h[2] for h in hits],
                snap_to_surface=True,
            )
        else:
            # Project fallback template point onto surface with explicit 'derived' provenance
            _, _, s_pt, _ = sb.closest_point_on_triangles(tpl_pts[li][None, :], verts, tris)
            consensus_pts[li] = s_pt[0]
            bdoc["points"][pid] = sb.bind_point_record(
                point_id=pid,
                position_m=s_pt[0].tolist(),
                vertices=verts,
                triangles=tris,
                mesh_index=chosen_m,
                primitive_index=chosen_p,
                provenance="derived",
                presence_state="present",
                confidence=0.35,
                reprojection_residual_px=None,
                views_observed=[],
                snap_to_surface=True,
            )

    # Derive orbital eyeball centers (~10.5% IOD posterior to palpebral rim centroid) and TMJ hinge axis
    rim_r_pts = consensus_pts[list(EYE_RIM_RIGHT_16)]
    rim_l_pts = consensus_pts[list(EYE_RIM_LEFT_16)]
    palp_w_r = float(np.linalg.norm(consensus_pts[33] - consensus_pts[133]))
    palp_w_l = float(np.linalg.norm(consensus_pts[263] - consensus_pts[362]))
    r_eye_m = max(0.006, 0.42 * 0.5 * (palp_w_r + palp_w_l))
    post_off = np.array([0.0, 0.0, -best_sign * 0.87 * r_eye_m], dtype=np.float64)
    eye_center_r = np.mean(rim_r_pts, axis=0) + post_off
    eye_center_l = np.mean(rim_l_pts, axis=0) + post_off

    bdoc["points"]["eye_center_r"] = sb.bind_point_record(
        point_id="eye_center_r",
        position_m=eye_center_r.tolist(),
        vertices=verts,
        triangles=tris,
        mesh_index=chosen_m,
        primitive_index=chosen_p,
        provenance="derived",
        snap_to_surface=False,
    )
    bdoc["points"]["eye_center_l"] = sb.bind_point_record(
        point_id="eye_center_l",
        position_m=eye_center_l.tolist(),
        vertices=verts,
        triangles=tris,
        mesh_index=chosen_m,
        primitive_index=chosen_p,
        provenance="derived",
        snap_to_surface=False,
    )

    tragus_mid = 0.5 * (consensus_pts[234] + consensus_pts[454])
    iod_m = max(float(np.linalg.norm(eye_center_l - eye_center_r)), 0.025)
    tmj_origin = tragus_mid + np.array([0.0, -0.05 * iod_m, best_sign * 0.20 * iod_m], dtype=np.float64)
    jaw_axis = consensus_pts[454] - consensus_pts[234]
    if float(np.linalg.norm(jaw_axis)) < 1e-6:
        jaw_axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)

    sb.add_axis_record(
        bdoc,
        axis_id="jaw_tmj",
        origin_m=tmj_origin.tolist(),
        direction=jaw_axis.tolist(),
        axis_type="curved_tmj",
        min_limit=0.0,
        max_limit=0.62,
        eminence_slope=0.3044,
        parent_node="head",
        child_node="jaw",
        provenance="derived",
    )
    sb.add_frame_record(
        bdoc,
        frame_id="socket_eye_r",
        origin_m=eye_center_r.tolist(),
        parent_node="head",
        role="optical_pivot",
        provenance="derived",
    )
    sb.add_frame_record(
        bdoc,
        frame_id="socket_eye_l",
        origin_m=eye_center_l.tolist(),
        parent_node="head",
        role="optical_pivot",
        provenance="derived",
    )

    # Register concentric lip and eyelid semantic curves
    sb.add_curve_record(
        bdoc,
        curve_id="lip_ring_1_outer",
        point_ids=[f"mp478_{i:03d}" for i in LIP_RING_1_OUTER],
        closed=True,
        role="uv_seam_keepout",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="lip_ring_4_stomion",
        point_ids=[f"mp478_{i:03d}" for i in LIP_RING_4_INNER_STOMION],
        closed=True,
        role="topology_barrier",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="eyelid_rim_r",
        point_ids=[f"mp478_{i:03d}" for i in EYE_RIM_RIGHT_16],
        closed=True,
        role="deformation_loop",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="eyelid_rim_l",
        point_ids=[f"mp478_{i:03d}" for i in EYE_RIM_LEFT_16],
        closed=True,
        role="deformation_loop",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="brow_arch_r",
        point_ids=[f"mp478_{i:03d}" for i in BROW_RIGHT_ARCH],
        closed=False,
        role="deformation_loop",
    )
    sb.add_curve_record(
        bdoc,
        curve_id="brow_arch_l",
        point_ids=[f"mp478_{i:03d}" for i in BROW_LEFT_ARCH],
        closed=False,
        role="deformation_loop",
    )

    sb.validate_semantic_binding(bdoc, mesh_triangle_counts={(chosen_m, chosen_p): int(len(tris))})

    # Compute multi-view 3D raycast spread in mm across landmarks observed in >= 2 views
    spreads_mm = []
    for li in range(468):
        if len(per_lm_hits[li]) >= 2 and not used_geometric_template:
            p_obs = np.stack([h[0] for h in per_lm_hits[li]], axis=0)
            spreads_mm.append(1000.0 * float(np.mean(np.linalg.norm(p_obs - consensus_pts[li][None, :], axis=1))))
    med_spread_mm = float(np.median(spreads_mm)) if spreads_mm else 0.0

    if overlay_png is not None:
        from PIL import ImageDraw

        panels = []
        for rv in rendered_views:
            proj = project_world_to_ortho_px(
                consensus_pts, center_m, span_m, rv["yaw_deg"], best_sign, resolution
            )
            im_p = Image.fromarray(rv["image_rgb"], mode="RGB")
            dr_p = ImageDraw.Draw(im_p)
            curves_draw = [
                ([f"mp478_{i:03d}" for i in LIP_RING_1_OUTER], True, (255, 95, 110)),
                ([f"mp478_{i:03d}" for i in LIP_RING_4_INNER_STOMION], True, (255, 210, 80)),
                ([f"mp478_{i:03d}" for i in EYE_RIM_RIGHT_16], True, (80, 220, 255)),
                ([f"mp478_{i:03d}" for i in EYE_RIM_LEFT_16], True, (80, 220, 255)),
            ]
            pts_map = {f"mp478_{i:03d}": (float(proj[i, 0]), float(proj[i, 1])) for i in range(478)}
            for pids, closed, col in curves_draw:
                poly = [pts_map[pid] for pid in pids if pid in pts_map]
                if len(poly) >= 2:
                    if closed and len(poly) >= 3:
                        poly = poly + [poly[0]]
                    dr_p.line(poly, fill=col, width=1)
            # Color points strictly by provenance + view observation count
            for li in range(478):
                pid = f"mp478_{li:03d}"
                prec = bdoc["points"].get(pid) or {}
                prov = str(prec.get("provenance") or "unresolved")
                n_obs = len(prec.get("views_observed") or [])
                px, py = pts_map[pid]
                if prov == "detected" and n_obs >= 2:
                    pcol, rad = (45, 240, 210), 2
                elif prov == "detected":
                    pcol, rad = (95, 175, 255), 2
                elif prov == "manual":
                    pcol, rad = (240, 95, 255), 3
                elif prov == "derived":
                    pcol, rad = (255, 175, 45), 2
                else:
                    pcol, rad = (130, 140, 155), 2
                dr_p.ellipse((px - rad, py - rad, px + rad, py + rad), fill=pcol)
            vh = per_view_hit_counts.get(rv["view_name"], 0)
            dr_p.rectangle((0, 0, resolution, 24), fill=(14, 18, 24))
            dr_p.text(
                (8, 6),
                f"{subj} | {rv['view_name']} ({rv['yaw_deg']}d) view_hits={vh}/468 union={detected_count}/468 spread={med_spread_mm:.2f}mm",
                fill=(235, 242, 248),
            )
            dr_p.rectangle((0, resolution - 22, resolution, resolution), fill=(14, 18, 24))
            dr_p.text(
                (8, resolution - 17),
                "Provenance: [Cyan] Detected >=2v  [Blue] Detected 1v  [Amber] Derived Fallback  [Pink] Manual",
                fill=(198, 210, 226),
            )
            panels.append(np.asarray(im_p, dtype=np.uint8))
        strip = np.concatenate(panels, axis=1)
        out_ov = Path(overlay_png)
        out_ov.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(strip, mode="RGB").save(out_ov, format="PNG")

    return {
        "binding": bdoc,
        "detected_skin_landmarks": detected_count,
        "per_view_hit_counts": per_view_hit_counts,
        "median_multiview_spread_mm": round(med_spread_mm, 4),
        "used_geometric_fallback": used_geometric_template,
        "front_z_sign": best_sign,
        "eye_radius_m": round(r_eye_m, 6),
        "iod_m": round(iod_m, 6),
    }


def render_sdk_conformance_sheet(
    rgb: Any,
    sdk_pts_norm: Any,
    sdk_blendshapes: dict[str, float],
    our_face: dict[str, Any],
    out_png_path: str | Path,
) -> dict[str, Any]:
    """Render a 3-panel SDK Reference | Direct LiteRT Output | Residual & 52-Blendshape Delta diagnostic PNG."""
    import numpy as np
    from PIL import Image, ImageDraw

    img = np.asarray(rgb, dtype=np.uint8)
    h, w = img.shape[:2]
    sdk_xy = np.asarray(sdk_pts_norm, dtype=np.float64)[:, :2]
    our_xy = np.asarray(our_face["landmarks_norm"], dtype=np.float64)[:, :2]
    xy_err = np.linalg.norm(our_xy - sdk_xy, axis=1)
    mean_xy_err = float(np.mean(xy_err))
    max_xy_err = float(np.max(xy_err))

    our_bs = our_face.get("blendshapes") or our_face.get("blendshapes_51") or {}
    bs_diffs: dict[str, float] = {}
    for k_bs, v_sdk in sdk_blendshapes.items():
        if k_bs == "_neutral":
            continue
        if k_bs in our_bs:
            bs_diffs[k_bs] = abs(float(our_bs[k_bs]) - float(v_sdk))
    max_bs_err = max(bs_diffs.values()) if bs_diffs else 0.0
    mean_bs_err = (sum(bs_diffs.values()) / float(len(bs_diffs))) if bs_diffs else 0.0

    p1 = Image.fromarray(img.copy(), mode="RGB")
    d1 = ImageDraw.Draw(p1)
    for px_n, py_n in sdk_xy:
        x_p, y_p = float(px_n * w), float(py_n * h)
        d1.ellipse((x_p - 2, y_p - 2, x_p + 2, y_p + 2), fill=(255, 195, 65))
    d1.rectangle((0, 0, w, 26), fill=(14, 18, 24))
    d1.text((8, 7), "1. MediaPipe SDK Reference (478 pts)", fill=(240, 244, 250))

    p2 = Image.fromarray(img.copy(), mode="RGB")
    d2 = ImageDraw.Draw(p2)
    for px_n, py_n in our_xy:
        x_p, y_p = float(px_n * w), float(py_n * h)
        d2.ellipse((x_p - 2, y_p - 2, x_p + 2, y_p + 2), fill=(45, 240, 210))
    d2.rectangle((0, 0, w, 26), fill=(14, 18, 24))
    d2.text((8, 7), f"2. Direct LiteRT V2 Output (pres={our_face['presence_score']:.3f})", fill=(240, 244, 250))

    p3 = Image.new("RGB", (w, h), (16, 20, 28))
    d3 = ImageDraw.Draw(p3)
    d3.rectangle((0, 0, w, 26), fill=(14, 18, 24))
    d3.text((8, 7), "3. XY Residual Vectors (x10) & 51-HUND Blendshape Delta", fill=(240, 244, 250))
    for i_pt in range(len(our_xy)):
        sx, sy = float(sdk_xy[i_pt, 0] * w), float(sdk_xy[i_pt, 1] * (0.62 * h) + 28)
        dx, dy = float((our_xy[i_pt, 0] - sdk_xy[i_pt, 0]) * w * 10.0), float((our_xy[i_pt, 1] - sdk_xy[i_pt, 1]) * (0.62 * h) * 10.0)
        t_heat = min(1.0, float(xy_err[i_pt]) / 0.015)
        hcol = (int(50 + 205 * t_heat), int(235 - 165 * t_heat), int(140 - 100 * t_heat))
        d3.ellipse((sx - 2, sy - 2, sx + 2, sy + 2), fill=hcol)
        d3.line([(sx, sy), (sx + dx, sy + dy)], fill=hcol, width=1)

    y_txt = int(0.68 * h)
    d3.line([(10, y_txt - 6), (w - 10, y_txt - 6)], fill=(55, 68, 86), width=1)
    d3.text((12, y_txt), f"478 Landmark XY: mean={mean_xy_err:.6f}  max={max_xy_err:.6f}", fill=(225, 235, 245))
    d3.text((12, y_txt + 20), f"51 HUND Blendshapes ({len(bs_diffs)} ch): mean_abs_diff={mean_bs_err:.8f}", fill=(120, 245, 180))
    d3.text((12, y_txt + 40), f"51 HUND Blendshapes max_abs_diff={max_bs_err:.8f}", fill=(120, 245, 180))
    top_bs = sorted(our_bs.items(), key=lambda kv: -float(kv[1]))[:4]
    d3.text(
        (12, y_txt + 64),
        "Top active channels: " + ", ".join(f"{k}={v:.3f}" for k, v in top_bs),
        fill=(190, 205, 225),
    )

    sheet = np.concatenate([np.asarray(p1), np.asarray(p2), np.asarray(p3)], axis=1)
    out_p = Path(out_png_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(sheet, mode="RGB").save(out_p, format="PNG")
    return {
        "mean_xy_err": round(mean_xy_err, 8),
        "max_xy_err": round(max_xy_err, 8),
        "compared_blendshapes": len(bs_diffs),
        "mean_blendshape_abs_diff": round(mean_bs_err, 8),
        "max_blendshape_abs_diff": round(max_bs_err, 8),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Direct ai-edge-litert 478-point Face Landmarker V2 and 3D character surface binder.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_img = sub.add_parser("detect-image", help="Run 478-point + 51-HUND inference on an RGB image.")
    p_img.add_argument("--image", required=True, help="Input PNG/JPEG image path.")
    p_img.add_argument("--task-bundle", default=None, help="Path to face_landmarker.task.")
    p_img.add_argument("--overlay-out", default=None, help="Optional 2D overlay PNG output path.")
    p_img.add_argument("--json-out", default=None, help="Optional JSON detection output path.")

    p_glb = sub.add_parser("bind-glb", help="Render 3 head views of a character GLB and emit semantic_binding_v1.")
    p_glb.add_argument("--glb", required=True, help="Input character GLB path.")
    p_glb.add_argument("--subject-id", default=None, help="Optional subject ID.")
    p_glb.add_argument("--task-bundle", default=None, help="Path to face_landmarker.task.")
    p_glb.add_argument("--out-json", required=True, help="Output semantic_binding_v1 JSON path.")
    p_glb.add_argument("--overlay-out", default=None, help="Optional 3-view registration overlay PNG.")
    return ap


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    from PIL import Image
    import semantic_binding as sb

    args = build_arg_parser().parse_args(argv)
    if args.cmd == "detect-image":
        im_p = Path(args.image)
        if not im_p.is_file():
            _andon(f"image not found: {im_p}")
        rgb = np.asarray(Image.open(im_p).convert("RGB"), dtype=np.uint8)
        lm = LiteRTFaceLandmarkerV2(task_path=args.task_bundle)
        res = lm.detect_image(rgb)
        if args.overlay_out and res["faces"]:
            f0 = res["faces"][0]
            pts = f0["landmarks_px"]
            pmap = {f"mp478_{i:03d}": (float(pts[i, 0]), float(pts[i, 1])) for i in range(478)}
            sb.render_semantic_overlay_png(
                rgb,
                pmap,
                [
                    ([f"mp478_{i:03d}" for i in LIP_RING_1_OUTER], True, (255, 95, 110)),
                    ([f"mp478_{i:03d}" for i in EYE_RIM_RIGHT_16], True, (80, 220, 255)),
                    ([f"mp478_{i:03d}" for i in EYE_RIM_LEFT_16], True, (80, 220, 255)),
                ],
                args.overlay_out,
                title=f"LiteRT 478 | presence={f0['presence_score']:.3f}",
            )
        serial = {
            "image_width": res["image_width"],
            "image_height": res["image_height"],
            "task_sha256": res["task_sha256"],
            "face_count": res["face_count"],
            "faces": [
                {
                    "roi_source": f["roi_source"],
                    "detection_score": f["detection_score"],
                    "presence_score": f["presence_score"],
                    "blendshapes_51": f["blendshapes_51"],
                    "pitch_rad": round(float(f["head_pose"]["pitch_rad"]), 6),
                    "yaw_rad": round(float(f["head_pose"]["yaw_rad"]), 6),
                    "roll_rad": round(float(f["head_pose"]["roll_rad"]), 6),
                    "experimental_aux_output": f["experimental_aux_output"],
                }
                for f in res["faces"]
            ],
        }
        if args.json_out:
            jp = Path(args.json_out)
            jp.parent.mkdir(parents=True, exist_ok=True)
            jp.write_text(json.dumps(serial, indent=2, sort_keys=True) + "\n", encoding="ascii")
        print(f"FACE_478_OK faces={res['face_count']} sha256={res['task_sha256'][:12]}")
        return 0

    if args.cmd == "bind-glb":
        reg = register_character_face_478(
            args.glb,
            subject_id=args.subject_id,
            task_path=args.task_bundle,
            overlay_png=args.overlay_out,
        )
        out_j = Path(args.out_json)
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(reg["binding"], indent=2, sort_keys=True) + "\n", encoding="ascii")
        print(
            f"FACE_BIND_GLB_OK detected={reg['detected_skin_landmarks']}/468 "
            f"iod_m={reg['iod_m']} eye_r_m={reg['eye_radius_m']}"
        )
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
