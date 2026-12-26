#!/usr/bin/env python3
"""Selective zero-morph runtime retopology, 3D-reprojected multi-extension bake, sparse morphs & KTX2 packer.

Implements Facet 2027 Slice 5 (E79):
  1. Preserves all morph-bearing facial primitives (HeadSkin 32 FACS targets), two-layer closed
     refractive eye spheres (M_CorneaLeft/Right, M_ScleraLeft/Right), oral/lash/seal meshes, and
     GroomBreakupCards bit-identically (SHA-256 decoded vertex attributes and index buffers).
  2. Decimates zero-morph high-poly surface primitives (> max_prim_tris) via 3D-welded Open3D
     quadric decimation, unwraps consolidated low-poly xatlas UV0 charts with mip-safe gutters,
     locks final-UV OpenGL +Y MikkTSpace TANGENT (VEC4), and transfers 3D surface JOINTS_0 /
     WEIGHTS_0 (exact partition-of-unity), _CLOTH_PIN, _WIND_WEIGHT, and _MATERIAL_DOMAIN.
  3. Transfers all PBR and Khronos Slice 2-4 material extension textures onto the new low-poly UV0
     via Warp CUDA BVH / Open3D Embree 2x2 SSAA double-wall raycast correspondence, reprojecting
     BOTH normalTexture AND anisotropyTexture (RG) through 3D object space so rotated xatlas charts
     never corrupt normal polarity or 90-degree Kajiya-Kay anisotropic flow, while preserving RGBA
     Alpha packing on sheenRoughnessTexture, specularTexture, and diffuseTransmissionTexture.
  4. Re-encodes zero-dominated morph target delta accessors (||delta||_2 <= eps_m) as core glTF 2.0
     accessor.sparse (omitting base bufferView and byteOffset) with zero non-standard extensions.
  5. Applies role-aware linear-light / unit-normal resolution capping, garbage-collects orphaned
     high-poly atlases and bufferViews, and emits dual *_runtime_master.glb (PNG) and
     *_runtime_ktx2.glb (UASTC + RDO + Zstd + mipmaps, binary DFD checked) deliverables.

Pure 7-bit ASCII; zero bare assert statements; all runtime refusals exit 4 with ANDON.
"""

from __future__ import annotations

import argparse
from collections import deque
import copy
import io
import json
import math
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import bake_high_to_low_warp as bhl  # noqa: E402
import dual_glb_pack as dgp  # noqa: E402
import glb_compact as gc  # noqa: E402
import mikktspace_tangents as mkt  # noqa: E402

LOCKED_NAME_TOKENS: tuple[str, ...] = (
    "cornea",
    "sclera",
    "iris",
    "eyelash",
    "lacrimal",
    "eyeocc",
    "eye_occ",
    "teeth",
    "tooth",
    "gum",
    "tongue",
    "collarlining",
    "headskin",
)


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def is_locked_primitive(mesh_name: str, mat_name: str, prim: dict[str, Any]) -> tuple[bool, str]:
    """Classify whether a primitive must remain untouched (0 vertices decimated)."""
    targets = prim.get("targets") or []
    if len(targets) > 0:
        return True, "has_morph_targets"
    ml = mesh_name.lower()
    mtl = mat_name.lower()
    if "groombreakupcards" in ml or "groombreakupcards" in mtl:
        return True, "groom_breakup_cards"
    for tok in LOCKED_NAME_TOKENS:
        if tok in ml or tok in mtl:
            return True, f"protected_token:{tok}"
    return False, "eligible_zero_morph"


def sparsify_glb_morph_targets(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    *,
    eps_m: float = 1.0e-5,
    max_nnz_ratio: float = 0.60,
    max_byte_ratio: float = 0.85,
) -> dict[str, Any]:
    """Re-encode zero-dominated float32 VEC3 morph target accessors as core glTF 2.0 accessor.sparse."""
    if eps_m < 0.0:
        _andon(f"eps_m must be >= 0.0 (got {eps_m})")
    accs = doc.get("accessors") or []
    bvs = doc.setdefault("bufferViews", [])

    target_acc_roles: dict[int, str] = {}
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            for tgt in prim.get("targets") or []:
                if isinstance(tgt, dict):
                    for tk, tai in tgt.items():
                        if tai is not None:
                            target_acc_roles.setdefault(int(tai), str(tk))

    inspected = 0
    sparsified = 0
    dense_bytes_before = 0
    sparse_bytes_after = 0
    max_abs_err_m = 0.0

    for acc_idx in sorted(target_acc_roles.keys()):
        if acc_idx < 0 or acc_idx >= len(accs):
            continue
        acc = accs[acc_idx]
        if int(acc.get("componentType", 0)) != mkt.COMP_FLOAT or str(acc.get("type", "")) != "VEC3":
            continue
        role_k = target_acc_roles[acc_idx]
        arr = mkt.read_accessor_array(doc, bin_bytes, acc_idx).astype(np.float32)
        n_v = len(arr)
        dense_b = n_v * 12
        inspected += 1
        dense_bytes_before += dense_b

        if n_v < 64:
            sparse_bytes_after += dense_b
            continue

        norms = np.linalg.norm(arr.astype(np.float64), axis=1)
        active_mask = norms > float(eps_m)
        nnz_idx = np.flatnonzero(active_mask)
        k_nnz = int(len(nnz_idx))
        idx_comp = mkt.COMP_USHORT if n_v <= 65535 else mkt.COMP_UINT
        idx_item_b = 2 if idx_comp == mkt.COMP_USHORT else 4
        cand_sparse_b = k_nnz * (12 + idx_item_b)

        nnz_ratio = float(k_nnz) / float(max(n_v, 1))
        if nnz_ratio > float(max_nnz_ratio) or cand_sparse_b >= float(max_byte_ratio) * float(dense_b):
            sparse_bytes_after += dense_b
            continue

        if k_nnz < n_v:
            dropped_abs = float(np.max(np.abs(arr[~active_mask])))
            if dropped_abs > max_abs_err_m:
                max_abs_err_m = dropped_abs

        had_minmax = (role_k == "POSITION") or ("min" in acc) or ("max" in acc)
        acc.pop("bufferView", None)
        acc.pop("byteOffset", None)
        acc.pop("sparse", None)

        if k_nnz == 0:
            if had_minmax:
                acc["min"] = [0.0, 0.0, 0.0]
                acc["max"] = [0.0, 0.0, 0.0]
            sparsified += 1
            continue

        idx_dtype = np.uint16 if idx_comp == mkt.COMP_USHORT else np.uint32
        raw_idx = np.ascontiguousarray(nnz_idx, dtype=idx_dtype).tobytes()
        pad_i = (4 - (len(bin_bytes) % 4)) % 4
        if pad_i:
            bin_bytes.extend(b"\x00" * pad_i)
        off_i = len(bin_bytes)
        bin_bytes.extend(raw_idx)
        bv_idx_i = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off_i, "byteLength": len(raw_idx)})

        sp_vals = np.ascontiguousarray(arr[nnz_idx], dtype=np.float32)
        raw_val = sp_vals.tobytes()
        pad_v = (4 - (len(bin_bytes) % 4)) % 4
        if pad_v:
            bin_bytes.extend(b"\x00" * pad_v)
        off_v = len(bin_bytes)
        bin_bytes.extend(raw_val)
        bv_val_i = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off_v, "byteLength": len(raw_val)})

        if had_minmax:
            thresh_full = np.zeros_like(arr)
            thresh_full[nnz_idx] = sp_vals
            acc["min"] = [float(v) for v in thresh_full.min(axis=0)]
            acc["max"] = [float(v) for v in thresh_full.max(axis=0)]

        acc["sparse"] = {
            "count": int(k_nnz),
            "indices": {
                "bufferView": int(bv_idx_i),
                "byteOffset": 0,
                "componentType": int(idx_comp),
            },
            "values": {
                "bufferView": int(bv_val_i),
                "byteOffset": 0,
            },
        }
        sparse_bytes_after += len(raw_idx) + len(raw_val)
        sparsified += 1

    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(bin_bytes)

    red_pct = (
        round(100.0 * (1.0 - float(sparse_bytes_after) / float(max(dense_bytes_before, 1))), 2)
        if dense_bytes_before > 0
        else 0.0
    )
    return {
        "targets_inspected": int(inspected),
        "targets_sparsified": int(sparsified),
        "dense_bytes_before": int(dense_bytes_before),
        "sparse_bytes_after": int(sparse_bytes_after),
        "reduction_pct": float(red_pct),
        "max_abs_err_m": round(float(max_abs_err_m), 9),
    }


def transfer_vertex_attributes_3d(
    hi_pos: np.ndarray,
    lo_pos: np.ndarray,
    *,
    hi_nrm: np.ndarray | None = None,
    lo_nrm: np.ndarray | None = None,
    hi_joints: np.ndarray | None = None,
    hi_weights: np.ndarray | None = None,
    hi_custom: dict[str, tuple[np.ndarray, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Transfer skinning (top-4 normalized) and custom vertex attributes from high-poly to low-poly 3D vertices."""
    hp = np.asarray(hi_pos, dtype=np.float64)
    lp = np.asarray(lo_pos, dtype=np.float64)
    n_lo = len(lp)
    if len(hp) == 0 or n_lo == 0:
        _andon("transfer_vertex_attributes_3d requires non-empty high and low vertex arrays")

    use_nrm = (
        hi_nrm is not None
        and lo_nrm is not None
        and len(hi_nrm) == len(hp)
        and len(lo_nrm) == n_lo
    )
    k_nn = min(12 if use_nrm else 4, len(hp))
    tree = cKDTree(hp)
    dists, nn_idx = tree.query(lp, k=k_nn)
    if k_nn == 1:
        dists = dists[:, None]
        nn_idx = nn_idx[:, None]

    exact_m = dists[:, 0] <= 1.0e-6
    inv_w = 1.0 / np.maximum(dists, 1.0e-6)
    if use_nrm:
        hn_f = np.asarray(hi_nrm, dtype=np.float64)
        ln_f = np.asarray(lo_nrm, dtype=np.float64)
        dots_n = np.einsum("mki,mi->mk", hn_f[nn_idx], ln_f)
        nrm_gate = np.where(dots_n > 0.0, 0.25 + 0.75 * dots_n, 1.0e-4)
        inv_w = inv_w * nrm_gate
        exact_m = exact_m & (dots_n[:, 0] >= 0.25)
    inv_w /= np.maximum(np.sum(inv_w, axis=1, keepdims=True), 1.0e-12)
    if np.any(exact_m):
        inv_w[exact_m] = 0.0
        inv_w[exact_m, 0] = 1.0

    out_joints: np.ndarray | None = None
    out_weights: np.ndarray | None = None
    max_weight_sum_err = 0.0

    if hi_joints is not None and hi_weights is not None:
        hj = np.asarray(hi_joints, dtype=np.int64)
        hw = np.asarray(hi_weights, dtype=np.float64)
        cand_j = hj[nn_idx].reshape(n_lo, k_nn * 4)
        cand_w = (hw[nn_idx] * inv_w[:, :, None]).reshape(n_lo, k_nn * 4)
        max_j = max(int(np.max(cand_j)), 3)
        if max_j < 512:
            dense_w = np.zeros((n_lo, max_j + 1), dtype=np.float64)
            rows_rep = np.broadcast_to(np.arange(n_lo, dtype=np.int64)[:, None], cand_j.shape)
            np.add.at(dense_w, (rows_rep, cand_j), cand_w)
            top4_j = np.argpartition(dense_w, -4, axis=1)[:, -4:]
            top4_w = np.take_along_axis(dense_w, top4_j, axis=1)
            order = np.argsort(-top4_w, axis=1)
            top4_j = np.take_along_axis(top4_j, order, axis=1)
            top4_w = np.take_along_axis(top4_w, order, axis=1)
        else:
            top4_j = np.zeros((n_lo, 4), dtype=np.int64)
            top4_w = np.zeros((n_lo, 4), dtype=np.float64)
            for vi in range(n_lo):
                acc_d: dict[int, float] = {}
                for si in range(cand_j.shape[1]):
                    wv = float(cand_w[vi, si])
                    if wv > 1.0e-9:
                        jid = int(cand_j[vi, si])
                        acc_d[jid] = acc_d.get(jid, 0.0) + wv
                ranked = sorted(acc_d.items(), key=lambda kv: kv[1], reverse=True)[:4]
                for slot_i, (jid, wv) in enumerate(ranked):
                    top4_j[vi, slot_i] = jid
                    top4_w[vi, slot_i] = wv

        small_m = top4_w < 1.0e-7
        top4_w[small_m] = 0.0
        top4_j[small_m] = 0
        w_sum = np.sum(top4_w, axis=1, keepdims=True)
        zero_rows = w_sum[:, 0] <= 1.0e-12
        if np.any(zero_rows):
            top4_j[zero_rows] = 0
            top4_w[zero_rows] = 0.0
            top4_w[zero_rows, 0] = 1.0
            w_sum = np.sum(top4_w, axis=1, keepdims=True)
        top4_w /= w_sum
        out_joints = top4_j.astype(np.uint16 if max_j > 255 else hi_joints.dtype)
        out_weights = top4_w.astype(np.float32)
        max_weight_sum_err = float(np.max(np.abs(np.sum(out_weights.astype(np.float64), axis=1) - 1.0)))

    out_custom: dict[str, tuple[np.ndarray, dict[str, Any]]] = {}
    if hi_custom:
        for ak, (h_arr, meta) in hi_custom.items():
            comp_t = int(meta["componentType"])
            if comp_t == mkt.COMP_FLOAT:
                gathered = h_arr.astype(np.float64)[nn_idx]
                if h_arr.ndim == 1:
                    interp = np.sum(gathered * inv_w, axis=1)
                else:
                    interp = np.sum(gathered * inv_w[:, :, None], axis=1)
                if ak in ("_CLOTH_PIN", "_WIND_WEIGHT"):
                    interp = np.clip(interp, 0.0, 1.0)
                out_custom[ak] = (interp.astype(np.float32), meta)
            else:
                # Nearest-vertex discrete transfer for integer / domain ID / normalized u8 attributes
                nearest_vals = h_arr[nn_idx[:, 0]].copy()
                out_custom[ak] = (nearest_vals, meta)

    return {
        "joints": out_joints,
        "weights": out_weights,
        "max_weight_sum_err": float(max_weight_sum_err),
        "custom": out_custom,
    }


def transfer_skin_weights_to_attachment_meshes(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    *,
    mesh_name_substr: str = "GroomBreakupCards",
) -> dict[str, Any]:
    """Attach unskinned accessory/groom-card meshes to the character skin via nearest-3D-surface weight transfer."""
    skins = doc.get("skins") or []
    if not skins:
        return {"attached_meshes": 0, "vertices_skinned": 0}

    meshes = doc.get("meshes") or []
    nodes = doc.get("nodes") or []

    # Locate primary skin index from nodes carrying both "mesh" and "skin"
    skin_idx = 0
    for nd in nodes:
        if nd.get("skin") is not None:
            skin_idx = int(nd["skin"])
            break

    donor_pos_l: list[np.ndarray] = []
    donor_j_l: list[np.ndarray] = []
    donor_w_l: list[np.ndarray] = []
    joint_comp = mkt.COMP_USHORT

    for mi, mesh in enumerate(meshes):
        mname = str(mesh.get("name") or f"mesh_{mi}")
        if mesh_name_substr.lower() in mname.lower():
            continue
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" in attrs and "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
                p_arr = mkt.read_accessor_array(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float32)
                j_acc_i = int(attrs["JOINTS_0"])
                joint_comp = int(doc["accessors"][j_acc_i]["componentType"])
                j_arr = mkt.read_accessor_array(doc, bin_bytes, j_acc_i)
                w_acc_i = int(attrs["WEIGHTS_0"])
                w_acc = doc["accessors"][w_acc_i]
                w_arr = mkt.read_accessor_array(doc, bin_bytes, w_acc_i).astype(np.float32)
                if bool(w_acc.get("normalized", False)) and int(w_acc["componentType"]) == mkt.COMP_UBYTE:
                    w_arr = w_arr / 255.0
                elif bool(w_acc.get("normalized", False)) and int(w_acc["componentType"]) == mkt.COMP_USHORT:
                    w_arr = w_arr / 65535.0
                donor_pos_l.append(p_arr)
                donor_j_l.append(j_arr.astype(np.uint16))
                donor_w_l.append(w_arr)

    if not donor_pos_l:
        return {"attached_meshes": 0, "vertices_skinned": 0}

    donor_pos = np.vstack(donor_pos_l)
    donor_j = np.vstack(donor_j_l)
    donor_w = np.vstack(donor_w_l)

    attached_mesh_ids: set[int] = set()
    verts_skinned = 0

    for mi, mesh in enumerate(meshes):
        mname = str(mesh.get("name") or f"mesh_{mi}")
        if mesh_name_substr.lower() not in mname.lower():
            continue
        touched_m = False
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or ("JOINTS_0" in attrs and "WEIGHTS_0" in attrs):
                continue
            lo_p = mkt.read_accessor_array(doc, bin_bytes, int(attrs["POSITION"])).astype(np.float32)
            if "groombreakupcards" in mname.lower() and len(lo_p) >= 8 and (len(lo_p) % 8) == 0:
                # Lock all 8 vertices of each 3-segment groom card to its card-root midpoint so cards never stretch
                card_roots = (0.5 * (lo_p[0::8] + lo_p[1::8])).astype(np.float32)
                tr_r = transfer_vertex_attributes_3d(donor_pos, card_roots, hi_joints=donor_j, hi_weights=donor_w)
                j_out = np.repeat(tr_r["joints"], 8, axis=0) if tr_r["joints"] is not None else None
                w_out = np.repeat(tr_r["weights"], 8, axis=0) if tr_r["weights"] is not None else None
            else:
                tr = transfer_vertex_attributes_3d(donor_pos, lo_p, hi_joints=donor_j, hi_weights=donor_w)
                j_out = tr["joints"]
                w_out = tr["weights"]
            if j_out is None or w_out is None:
                continue
            use_comp = mkt.COMP_UBYTE if (joint_comp == mkt.COMP_UBYTE and int(np.max(j_out)) <= 255) else mkt.COMP_USHORT
            j_enc = j_out.astype(np.uint8 if use_comp == mkt.COMP_UBYTE else np.uint16)
            attrs["JOINTS_0"] = mkt.append_accessor_array(doc, bin_bytes, j_enc, "VEC4", use_comp, target=34962)
            attrs["WEIGHTS_0"] = mkt.append_accessor_array(doc, bin_bytes, w_out, "VEC4", mkt.COMP_FLOAT, target=34962)
            verts_skinned += len(lo_p)
            touched_m = True
        if touched_m:
            attached_mesh_ids.add(mi)

    for nd in nodes:
        if "mesh" in nd and int(nd["mesh"]) in attached_mesh_ids:
            nd["skin"] = int(skin_idx)

    return {
        "attached_meshes": len(attached_mesh_ids),
        "vertices_skinned": int(verts_skinned),
        "skin_index": int(skin_idx),
    }


def _decode_gltf_image_f32(
    doc: dict[str, Any],
    bin_bytes: bytes | bytearray,
    tex_info: Any,
    mode: str,
) -> np.ndarray | None:
    """Decode a glTF textureInfo image into float32 [0, 1] array with shape (H, W, C)."""
    if not isinstance(tex_info, dict):
        return None
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    bvs = doc.get("bufferViews") or []
    ti = tex_info.get("index")
    if ti is None or not (0 <= int(ti) < len(textures)):
        return None
    tx = textures[int(ti)]
    si = tx.get("source")
    if si is None:
        for ext_k in ("EXT_texture_webp", "KHR_texture_basisu"):
            ed = (tx.get("extensions") or {}).get(ext_k)
            if isinstance(ed, dict) and ed.get("source") is not None:
                si = ed["source"]
                break
    if si is None or not (0 <= int(si) < len(images)):
        return None
    im_d = images[int(si)]
    if im_d.get("bufferView") is None:
        return None
    bv = bvs[int(im_d["bufferView"])]
    off = int(bv.get("byteOffset", 0))
    ln = int(bv["byteLength"])
    with Image.open(io.BytesIO(bytes(bin_bytes[off : off + ln]))) as im:
        return np.asarray(im.convert(mode), dtype=np.float32) / 255.0


def _embed_png_texture(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    arr_u8: np.ndarray,
    name: str,
) -> int:
    """Encode an RGB or RGBA uint8 array as PNG and appendbufferView + image + texture."""
    raw_png = bhl._encode_png_u8(arr_u8)
    bvs = doc.setdefault("bufferViews", [])
    images = doc.setdefault("images", [])
    textures = doc.setdefault("textures", [])
    pad = (4 - (len(bin_bytes) % 4)) % 4
    if pad:
        bin_bytes.extend(b"\x00" * pad)
    off = len(bin_bytes)
    bin_bytes.extend(raw_png)
    bv_i = len(bvs)
    bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_png)})
    im_i = len(images)
    images.append({"bufferView": bv_i, "mimeType": "image/png", "name": name})
    tx_i = len(textures)
    textures.append({"source": im_i, "name": name})
    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(bin_bytes)
    return tx_i


def reproject_multi_extension_material_high_to_low(
    doc_hi: dict[str, Any],
    bin_hi: bytes | bytearray,
    hi_geom: dict[str, np.ndarray],
    doc_out: dict[str, Any],
    bin_out: bytearray,
    lo_geom: dict[str, np.ndarray],
    mat_obj: dict[str, Any],
    *,
    resolution: int = 2048,
    ext_resolution: int | None = None,
    ssaa: int = 2,
    backend: str = "auto",
    ao_rays: int = 16,
    cage_frac: float = 0.0035,
    gutter_px: int | None = None,
    naive_tangent_copy: bool = False,
) -> dict[str, Any]:
    """Transfer all PBR + Slice 2-4 extension maps from high-poly UV0 to low-poly UV0 with 3D vector reprojection."""
    res = int(resolution)
    ext_res = int(ext_resolution) if ext_resolution is not None else min(res, 1024)
    eff_gutter = int(gutter_px) if gutter_px is not None else (16 if res >= 4096 else (12 if res >= 2048 else 8))

    hi_pos = hi_geom["positions"].astype(np.float32)
    hi_nrm = hi_geom["normals"].astype(np.float32)
    hi_tan = hi_geom["tangents"].astype(np.float32)
    hi_uv = hi_geom["uv0"].astype(np.float32)
    hi_faces = hi_geom["faces"].astype(np.int64)

    lo_pos = lo_geom["positions"].astype(np.float32)
    lo_nrm = lo_geom["normals"].astype(np.float32)
    lo_tan = lo_geom["tangents"].astype(np.float32)
    lo_uv = lo_geom["uv0"].astype(np.float32)
    lo_faces = lo_geom["faces"].astype(np.int64)

    l_max = float(np.max(hi_pos.max(axis=0) - hi_pos.min(axis=0)))
    if l_max <= 1.0e-7:
        _andon("degenerate high-poly primitive bounding box in reproject_multi_extension_material_high_to_low")
    weld_tol = max(1.0e-7, 1.0e-6 * l_max)

    hi_geo_nrm, hi_shade_nrm = bhl.compute_welded_smooth_normals(hi_pos, hi_faces, weld_tol)
    lo_geo_nrm, lo_cage_nrm = bhl.compute_welded_smooth_normals(lo_pos, lo_faces, weld_tol)
    manifold_info = bhl.check_closed_2_manifold(lo_pos, lo_faces, weld_tol)

    rast = bhl.rasterize_lowpoly_uv_samples(
        lo_pos, lo_nrm, lo_tan, lo_cage_nrm, lo_uv, lo_faces, resolution=res, ssaa=ssaa
    )
    p_low_s = rast["p_low"]
    n_low_s = rast["n_low"]
    t_low_s = rast["t_low"]
    b_low_s = rast["b_low"]
    n_cage_s = rast["n_cage"]
    rows_s = rast["rows_s"]
    cols_s = rast["cols_s"]

    import open3d as o3d

    low_scene = o3d.t.geometry.RaycastingScene()
    low_scene.add_triangles(
        o3d.core.Tensor(lo_pos, dtype=o3d.core.Dtype.Float32),
        o3d.core.Tensor(lo_faces.astype(np.uint32), dtype=o3d.core.Dtype.UInt32),
    )
    base_cage = max(float(cage_frac) * l_max, 4.0 * weld_tol)
    cage_d = bhl._compute_adaptive_cage_distances_open3d(
        low_scene, lo_geo_nrm, p_low_s, n_cage_s, base_cage, max(l_max * 2.0e-4, 1.0e-5)
    )

    wp_mod = bhl._try_init_warp(require_cuda=(backend == "warp")) if backend in ("auto", "warp") else None
    if wp_mod is not None:
        solved = bhl._correspondence_and_ao_warp(
            wp_mod,
            hi_pos,
            hi_faces,
            hi_geo_nrm,
            hi_shade_nrm,
            p_low_s,
            n_cage_s,
            cage_d,
            rows_s,
            cols_s,
            l_max,
            ao_rays,
            0,
            0.08,
            False,
        )
    else:
        solved = bhl._correspondence_and_ao_open3d(
            hi_pos,
            hi_faces,
            hi_geo_nrm,
            hi_shade_nrm,
            p_low_s,
            n_cage_s,
            cage_d,
            rows_s,
            cols_s,
            l_max,
            ao_rays,
            0,
            0.08,
            False,
        )

    hit_f = solved["hit_face"].copy()
    res_m = hit_f >= 0
    hw0 = solved["hit_w0"].copy()
    hw1 = solved["hit_w1"].copy()
    hw2 = solved["hit_w2"].copy()
    unresolved_ray_samples = int(solved["unresolved_texels"])
    front_kdtree_fallback_samples = 0

    if np.any(~res_m) and len(hi_faces) > 0:
        # Thin double-walled shells (e.g. 3-5 mm DC garment coats) can straddle decimated chords;
        # recover misses via front-facing normal-filtered cKDTree nearest high-poly triangle projection
        miss_idx = np.flatnonzero(~res_m)
        hi_tri_cent = (
            (hi_pos[hi_faces[:, 0]] + hi_pos[hi_faces[:, 1]] + hi_pos[hi_faces[:, 2]]) / 3.0
        ).astype(np.float64)
        tri_tree = cKDTree(hi_tri_cent)
        k_cand = min(24, len(hi_faces))
        d_cand, f_cand = tri_tree.query(p_low_s[miss_idx].astype(np.float64), k=k_cand)
        if k_cand == 1:
            d_cand = d_cand[:, None]
            f_cand = f_cand[:, None]
        dots_fb = np.einsum("mki,mi->mk", hi_geo_nrm[f_cand], n_low_s[miss_idx])
        max_fb_dist = max(0.015 * l_max, 0.006)
        front_ok = (dots_fb > 0.05) & (d_cand <= max_fb_dist)
        score_fb = np.where(
            front_ok,
            d_cand,
            np.where(d_cand <= max_fb_dist, d_cand + 0.25 * l_max * (1.0 - dots_fb), 1.0e9),
        )
        best_slot = np.argmin(score_fb, axis=1)
        best_score = score_fb[np.arange(len(miss_idx)), best_slot]
        accept_fb = best_score < 1.0e8
        if np.any(accept_fb):
            acc_m = miss_idx[accept_fb]
            chosen_f = f_cand[accept_fb, best_slot[accept_fb]].astype(np.int32)
            pa = hi_pos[hi_faces[chosen_f, 0]].astype(np.float64)
            pb = hi_pos[hi_faces[chosen_f, 1]].astype(np.float64)
            pc = hi_pos[hi_faces[chosen_f, 2]].astype(np.float64)
            pp = p_low_s[acc_m].astype(np.float64)
            v0 = pb - pa
            v1 = pc - pa
            v2 = pp - pa
            d00 = np.sum(v0 * v0, axis=1)
            d01 = np.sum(v0 * v1, axis=1)
            d11 = np.sum(v1 * v1, axis=1)
            d20 = np.sum(v2 * v0, axis=1)
            d21 = np.sum(v2 * v1, axis=1)
            denom = np.maximum(d00 * d11 - d01 * d01, 1.0e-18)
            bw1 = np.clip((d11 * d20 - d01 * d21) / denom, 0.0, 1.0)
            bw2 = np.clip((d00 * d21 - d01 * d20) / denom, 0.0, 1.0)
            over = (bw1 + bw2) > 1.0
            if np.any(over):
                s_ov = bw1[over] + bw2[over]
                bw1[over] /= s_ov
                bw2[over] /= s_ov
            bw0 = 1.0 - bw1 - bw2
            hit_f[acc_m] = chosen_f
            hw0[acc_m] = bw0.astype(np.float32)
            hw1[acc_m] = bw1.astype(np.float32)
            hw2[acc_m] = bw2.astype(np.float32)
            res_m[acc_m] = True
            front_kdtree_fallback_samples = int(len(acc_m))

    safe_f = np.where(res_m, hit_f, 0)
    htri = hi_faces[safe_f]

    uv_hit = (
        hw0[:, None] * hi_uv[htri[:, 0]]
        + hw1[:, None] * hi_uv[htri[:, 1]]
        + hw2[:, None] * hi_uv[htri[:, 2]]
    ).astype(np.float32)

    # Interpolate high-poly MikkTSpace frame (T_hi, B_hi, N_hi) at matched barycentrics
    nh_interp = (
        hw0[:, None] * hi_nrm[htri[:, 0]]
        + hw1[:, None] * hi_nrm[htri[:, 1]]
        + hw2[:, None] * hi_nrm[htri[:, 2]]
    )
    nh_interp /= np.maximum(np.linalg.norm(nh_interp, axis=1, keepdims=True), 1.0e-12)

    th_interp = (
        hw0[:, None] * hi_tan[htri[:, 0], :3]
        + hw1[:, None] * hi_tan[htri[:, 1], :3]
        + hw2[:, None] * hi_tan[htri[:, 2], :3]
    )
    th_interp = th_interp - np.sum(th_interp * nh_interp, axis=1, keepdims=True) * nh_interp
    th_len = np.linalg.norm(th_interp, axis=1, keepdims=True)
    fb_th = mkt._fallback_orthonormal_tangent(nh_interp).astype(np.float32)
    th_interp = np.where(th_len > 1.0e-8, th_interp / np.maximum(th_len, 1.0e-12), fb_th)
    sh_vote = (
        hw0 * hi_tan[htri[:, 0], 3]
        + hw1 * hi_tan[htri[:, 1], 3]
        + hw2 * hi_tan[htri[:, 2], 3]
    )
    sh_sign = np.where(sh_vote < 0.0, -1.0, 1.0).astype(np.float32)
    bh_interp = np.cross(nh_interp, th_interp) * sh_sign[:, None]

    mat_name = str(mat_obj.get("name") or "M_RuntimeBaked")
    pbr_d = mat_obj.setdefault("pbrMetallicRoughness", {})
    exts = mat_obj.get("extensions") or {}

    def _resize_u8_role(arr_u8: np.ndarray, target_r: int, role: str) -> np.ndarray:
        if arr_u8.shape[0] == target_r and arr_u8.shape[1] == target_r:
            return arr_u8.copy()
        if role == "srgb_color":
            f = arr_u8.astype(np.float32) / 255.0
            f[..., :3] = gc.srgb_to_linear(f[..., :3]).astype(np.float32)
            ch = f.shape[2]
            out_f = np.stack(
                [
                    np.asarray(
                        Image.fromarray(f[:, :, c], mode="F").resize((target_r, target_r), Image.Resampling.BILINEAR),
                        dtype=np.float32,
                    )
                    for c in range(ch)
                ],
                axis=-1,
            )
            out_f[..., :3] = gc.linear_to_srgb(np.clip(out_f[..., :3], 0.0, 1.0)).astype(np.float32)
            return np.round(np.clip(out_f, 0.0, 1.0) * 255.0).astype(np.uint8)
        mode = "RGBA" if arr_u8.shape[2] == 4 else "RGB"
        ds = np.asarray(
            Image.fromarray(arr_u8, mode=mode).resize((target_r, target_r), Image.Resampling.BILINEAR),
            dtype=np.uint8,
        ).copy()
        if role == "linear_normal":
            nf = ds.astype(np.float32) / 255.0 * 2.0 - 1.0
            nf /= np.maximum(np.linalg.norm(nf, axis=-1, keepdims=True), 1.0e-12)
            ds = np.round(np.clip(nf * 0.5 + 0.5, 0.0, 1.0) * 255.0).astype(np.uint8)
        return ds.copy()

    def _transfer_srgb_tex(tex_info: Any, out_suffix: str, keep_alpha: bool, target_r: int) -> int | None:
        src = _decode_gltf_image_f32(doc_hi, bin_hi, tex_info, "RGBA" if keep_alpha else "RGB")
        if src is None:
            return None
        lin = src.copy()
        lin[..., :3] = gc.srgb_to_linear(lin[..., :3]).astype(np.float32)
        sub = bhl._sample_bilinear_rgba(lin, uv_hit)
        neutral = (0.214041, 0.214041, 0.214041, 1.0) if keep_alpha else (0.214041, 0.214041, 0.214041)
        if np.any(~res_m):
            sub[~res_m] = np.asarray(neutral, dtype=np.float32)
        ds_lin, vmask = bhl._downsample_ssaa_masked(sub, rows_s, cols_s, res, ssaa, neutral)
        out_f = ds_lin.copy()
        out_f[..., :3] = gc.linear_to_srgb(np.clip(ds_lin[..., :3], 0.0, 1.0)).astype(np.float32)
        u8 = bhl.dilate_uv_gutter_edt(np.round(np.clip(out_f, 0.0, 1.0) * 255.0).astype(np.uint8), vmask, eff_gutter)
        u8 = _resize_u8_role(u8, target_r, "srgb_color")
        return _embed_png_texture(doc_out, bin_out, u8, f"{mat_name}_{out_suffix}")

    def _transfer_linear_tex(
        tex_info: Any,
        out_suffix: str,
        mode: str,
        neutral: tuple[float, ...],
        target_r: int,
    ) -> int | None:
        src = _decode_gltf_image_f32(doc_hi, bin_hi, tex_info, mode)
        if src is None:
            return None
        sub = bhl._sample_bilinear_rgba(src, uv_hit)
        if np.any(~res_m):
            sub[~res_m] = np.asarray(neutral, dtype=np.float32)
        ds, vmask = bhl._downsample_ssaa_masked(sub, rows_s, cols_s, res, ssaa, neutral)
        u8 = bhl.dilate_uv_gutter_edt(np.round(np.clip(ds, 0.0, 1.0) * 255.0).astype(np.uint8), vmask, eff_gutter)
        u8 = _resize_u8_role(u8, target_r, "linear_data")
        return _embed_png_texture(doc_out, bin_out, u8, f"{mat_name}_{out_suffix}")

    def _reproject_normal_tex(tex_info: Any, out_suffix: str, target_r: int) -> tuple[int, np.ndarray]:
        src_n = _decode_gltf_image_f32(doc_hi, bin_hi, tex_info, "RGB")
        if src_n is not None:
            ts_hi = bhl._sample_bilinear_rgba(src_n, uv_hit) * 2.0 - 1.0
            ts_hi /= np.maximum(np.linalg.norm(ts_hi, axis=1, keepdims=True), 1.0e-12)
            if naive_tangent_copy:
                nt_sub = ts_hi.copy()
            else:
                n_obj = (
                    ts_hi[:, 0:1] * th_interp
                    + ts_hi[:, 1:2] * bh_interp
                    + ts_hi[:, 2:3] * nh_interp
                )
                n_obj /= np.maximum(np.linalg.norm(n_obj, axis=1, keepdims=True), 1.0e-12)
                nx = np.sum(n_obj * t_low_s, axis=1)
                ny = np.sum(n_obj * b_low_s, axis=1)
                nz = np.maximum(np.sum(n_obj * n_low_s, axis=1), 0.05)
                nt_sub = np.stack([nx, ny, nz], axis=-1)
                nt_sub /= np.maximum(np.linalg.norm(nt_sub, axis=1, keepdims=True), 1.0e-12)
        else:
            n_obj = solved["n_high"]
            nx = np.sum(n_obj * t_low_s, axis=1)
            ny = np.sum(n_obj * b_low_s, axis=1)
            nz = np.maximum(np.sum(n_obj * n_low_s, axis=1), 0.05)
            nt_sub = np.stack([nx, ny, nz], axis=-1)
            nt_sub /= np.maximum(np.linalg.norm(nt_sub, axis=1, keepdims=True), 1.0e-12)

        if np.any(~res_m):
            nt_sub[~res_m] = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        nrm_f32, vmask = bhl._downsample_ssaa_masked(
            nt_sub, rows_s, cols_s, res, ssaa, (0.0, 0.0, 1.0), normalize_vec3=True
        )
        nrm_u8 = bhl.dilate_uv_gutter_edt(bhl._quantize_normal_u8_dithered(nrm_f32, vmask), vmask, eff_gutter)
        nrm_u8 = _resize_u8_role(nrm_u8, target_r, "linear_normal")
        return _embed_png_texture(doc_out, bin_out, nrm_u8, f"{mat_name}_{out_suffix}"), vmask

    transferred_slots: list[str] = []

    # 1. BaseColor (keep alpha on MASK/BLEND materials)
    keep_bc_alpha = str(mat_obj.get("alphaMode", "OPAQUE")) != "OPAQUE"
    bc_tx = _transfer_srgb_tex(pbr_d.get("baseColorTexture"), "lod_bc", keep_bc_alpha, res)
    if bc_tx is not None:
        pbr_d["baseColorTexture"] = {"index": bc_tx}
        transferred_slots.append("baseColorTexture")

    # 2. Normal (3D object-space reprojected)
    nrm_tx, valid_tex = _reproject_normal_tex(mat_obj.get("normalTexture"), "lod_nrm", res)
    mat_obj["normalTexture"] = {"index": nrm_tx, "scale": 1.0}
    transferred_slots.append("normalTexture")

    # 3. ORM + baked multi-ray AO fusion
    ao_f32, _ = bhl._downsample_ssaa_masked(solved["ao"], rows_s, cols_s, res, ssaa, (1.0,))
    hi_orm = _decode_gltf_image_f32(doc_hi, bin_hi, pbr_d.get("metallicRoughnessTexture"), "RGB")
    if hi_orm is not None:
        orm_sub = bhl._sample_bilinear_rgba(hi_orm, uv_hit)
        if np.any(~res_m):
            orm_sub[~res_m] = np.array([1.0, 0.75, 0.0], dtype=np.float32)
        orm_ds, _ = bhl._downsample_ssaa_masked(orm_sub, rows_s, cols_s, res, ssaa, (1.0, 0.75, 0.0))
        hi_occ = _decode_gltf_image_f32(doc_hi, bin_hi, mat_obj.get("occlusionTexture"), "RGB")
        if hi_occ is not None and (mat_obj.get("occlusionTexture") or {}).get("index") != (pbr_d.get("metallicRoughnessTexture") or {}).get("index"):
            occ_sub = bhl._sample_bilinear_rgba(hi_occ, uv_hit)
            occ_ds, _ = bhl._downsample_ssaa_masked(occ_sub, rows_s, cols_s, res, ssaa, (1.0, 1.0, 1.0))
            src_ao = occ_ds[:, :, 0]
        else:
            src_ao = orm_ds[:, :, 0]
        has_baked_hi_ao = bool(np.any(valid_tex) and float(np.std(src_ao[valid_tex])) > 0.015)
        ao_comb = src_ao if has_baked_hi_ao else np.minimum(ao_f32, np.where(src_ao > 0.02, src_ao, 1.0))
        orm_comb = np.stack([ao_comb, orm_ds[:, :, 1], orm_ds[:, :, 2]], axis=-1)
    else:
        r_f = float(pbr_d.get("roughnessFactor", 0.75))
        m_f = float(pbr_d.get("metallicFactor", 0.0))
        orm_comb = np.stack(
            [ao_f32, np.full((res, res), r_f, dtype=np.float32), np.full((res, res), m_f, dtype=np.float32)],
            axis=-1,
        )
    orm_u8 = bhl.dilate_uv_gutter_edt(np.round(np.clip(orm_comb, 0.0, 1.0) * 255.0).astype(np.uint8), valid_tex, eff_gutter)
    orm_tx = _embed_png_texture(doc_out, bin_out, orm_u8, f"{mat_name}_lod_orm")
    pbr_d["metallicRoughnessTexture"] = {"index": orm_tx}
    mat_obj["occlusionTexture"] = {"index": orm_tx, "strength": 1.0}
    transferred_slots.append("metallicRoughnessTexture")

    # 4. Emissive
    em_tx = _transfer_srgb_tex(mat_obj.get("emissiveTexture"), "lod_emissive", False, ext_res)
    if em_tx is not None:
        mat_obj["emissiveTexture"] = {"index": em_tx}
        transferred_slots.append("emissiveTexture")

    # 5. KHR_materials_anisotropy (3D object-space tangent reprojection + channel B mask)
    if isinstance(exts.get("KHR_materials_anisotropy"), dict):
        an_d = exts["KHR_materials_anisotropy"]
        src_an = _decode_gltf_image_f32(doc_hi, bin_hi, an_d.get("anisotropyTexture"), "RGB")
        if src_an is not None:
            src_an_work = src_an.copy()
            act_hi = src_an_work[:, :, 2] > (1.5 / 255.0)
            if np.any(act_hi) and not np.all(act_hi):
                h_a, w_a = act_hi.shape
                # Dilate active (R, G) tangent directions into B==0 pixels so active seam samples never mix with (1.0, 0.5)
                rg_pad_u8 = np.zeros((h_a, w_a, 3), dtype=np.uint8)
                rg_pad_u8[:, :, :2] = np.round(np.clip(src_an_work[:, :, :2], 0.0, 1.0) * 255.0).astype(np.uint8)
                rg_dil_u8 = bhl.dilate_uv_gutter_edt(rg_pad_u8, act_hi, 8)
                src_an_work[:, :, :2] = rg_dil_u8[:, :, :2].astype(np.float32) / 255.0
                # If >= 85% of valid surface ray hits land on active B > 0 texels, B==0 in src_an is unrasterized UV gutter
                if np.any(res_m):
                    uv_v = uv_hit[res_m]
                    c_nn = np.clip(np.floor(np.mod(uv_v[:, 0], 1.0) * float(w_a)).astype(np.int32), 0, w_a - 1)
                    r_nn = np.clip(np.floor(np.mod(uv_v[:, 1], 1.0) * float(h_a)).astype(np.int32), 0, h_a - 1)
                    if ("hair" in mat_name.lower()) or (float(np.mean(act_hi[r_nn, c_nn])) >= 0.40):
                        b_plateau = float(np.median(src_an_work[:, :, 2][act_hi]))
                        src_an_work[:, :, 2] = b_plateau

            an_sub = bhl._sample_bilinear_rgba(src_an_work, uv_hit)
            rot0 = float(an_d.get("anisotropyRotation", 0.0))
            d_raw_x = an_sub[:, 0] * 2.0 - 1.0
            d_raw_y = an_sub[:, 1] * 2.0 - 1.0
            if abs(rot0) > 1.0e-7:
                cr, sr = math.cos(rot0), math.sin(rot0)
                dx_hi = cr * d_raw_x - sr * d_raw_y
                dy_hi = sr * d_raw_x + cr * d_raw_y
            else:
                dx_hi, dy_hi = d_raw_x, d_raw_y

            if naive_tangent_copy:
                an_lo_sub = np.stack([dx_hi * 0.5 + 0.5, dy_hi * 0.5 + 0.5, an_sub[:, 2]], axis=-1).astype(np.float32)
            else:
                d_obj = dx_hi[:, None] * th_interp + dy_hi[:, None] * bh_interp
                dx_lo = np.sum(d_obj * t_low_s, axis=1)
                dy_lo = np.sum(d_obj * b_low_s, axis=1)
                d_len = np.hypot(dx_lo, dy_lo)
                valid_d = d_len > 1.0e-4
                dx_n = np.where(valid_d, dx_lo / np.maximum(d_len, 1.0e-12), 1.0)
                dy_n = np.where(valid_d, dy_lo / np.maximum(d_len, 1.0e-12), 0.0)
                an_lo_sub = np.stack([dx_n * 0.5 + 0.5, dy_n * 0.5 + 0.5, an_sub[:, 2]], axis=-1).astype(np.float32)
                inactive_sub = an_sub[:, 2] <= (1.5 / 255.0)
                if np.any(inactive_sub):
                    an_lo_sub[inactive_sub] = np.array([1.0, 0.5, 0.0], dtype=np.float32)

            if np.any(~res_m):
                an_lo_sub[~res_m] = np.array([1.0, 0.5, 0.0], dtype=np.float32)
            an_ds, _ = bhl._downsample_ssaa_masked(an_lo_sub, rows_s, cols_s, res, ssaa, (1.0, 0.5, 0.0))
            # Re-normalize 2D direction on active B > 0 texels; clamp inactive B == 0 texels to neutral +T (255, 128, 0)
            fx_ds = an_ds[:, :, 0] * 2.0 - 1.0
            fy_ds = an_ds[:, :, 1] * 2.0 - 1.0
            fl_ds = np.hypot(fx_ds, fy_ds)
            ok_ds = fl_ds > 1.0e-4
            an_ds[:, :, 0] = np.where(ok_ds, (fx_ds / np.maximum(fl_ds, 1.0e-12)) * 0.5 + 0.5, 1.0)
            an_ds[:, :, 1] = np.where(ok_ds, (fy_ds / np.maximum(fl_ds, 1.0e-12)) * 0.5 + 0.5, 0.5)
            inactive_ds = an_ds[:, :, 2] <= (1.5 / 255.0)
            if np.any(inactive_ds):
                an_ds[inactive_ds, 0] = 1.0
                an_ds[inactive_ds, 1] = 0.5
                an_ds[inactive_ds, 2] = 0.0
            an_u8 = bhl.dilate_uv_gutter_edt(
                np.round(np.clip(an_ds, 0.0, 1.0) * 255.0).astype(np.uint8), valid_tex, eff_gutter
            )
            an_u8 = _resize_u8_role(an_u8, ext_res, "linear_data")
            inact_u8 = an_u8[:, :, 2] <= 1
            act_u8 = ~inact_u8
            if np.any(act_u8):
                ax = an_u8[act_u8, 0].astype(np.float32) / 255.0 * 2.0 - 1.0
                ay = an_u8[act_u8, 1].astype(np.float32) / 255.0 * 2.0 - 1.0
                al = np.hypot(ax, ay)
                ok_a = al > 1.0e-4
                an_u8[act_u8, 0] = np.round(
                    np.clip(np.where(ok_a, (ax / np.maximum(al, 1.0e-12)) * 0.5 + 0.5, 1.0), 0.0, 1.0) * 255.0
                ).astype(np.uint8)
                an_u8[act_u8, 1] = np.round(
                    np.clip(np.where(ok_a, (ay / np.maximum(al, 1.0e-12)) * 0.5 + 0.5, 0.5), 0.0, 1.0) * 255.0
                ).astype(np.uint8)
            if np.any(inact_u8):
                an_u8[inact_u8, 0] = 255
                an_u8[inact_u8, 1] = 128
                an_u8[inact_u8, 2] = 0
            an_tx = _embed_png_texture(doc_out, bin_out, an_u8, f"{mat_name}_lod_aniso")
            an_d["anisotropyTexture"] = {"index": an_tx}
            if not naive_tangent_copy:
                an_d["anisotropyRotation"] = 0.0
            transferred_slots.append("KHR_materials_anisotropy.anisotropyTexture")

    # 6. KHR_materials_sheen (RGB sheenColorTexture + RGBA Alpha sheenRoughnessTexture)
    if isinstance(exts.get("KHR_materials_sheen"), dict):
        sh_d = exts["KHR_materials_sheen"]
        sh_c = _transfer_srgb_tex(sh_d.get("sheenColorTexture"), "lod_sheen_col", False, ext_res)
        if sh_c is not None:
            sh_d["sheenColorTexture"] = {"index": sh_c}
            transferred_slots.append("KHR_materials_sheen.sheenColorTexture")
        sh_r = _transfer_linear_tex(sh_d.get("sheenRoughnessTexture"), "lod_sheen_rgh", "RGBA", (1.0, 1.0, 1.0, 0.5), ext_res)
        if sh_r is not None:
            sh_d["sheenRoughnessTexture"] = {"index": sh_r}
            transferred_slots.append("KHR_materials_sheen.sheenRoughnessTexture")

    # 7. KHR_materials_specular (RGBA Alpha specularTexture + RGB specularColorTexture)
    if isinstance(exts.get("KHR_materials_specular"), dict):
        sp_d = exts["KHR_materials_specular"]
        sp_f = _transfer_linear_tex(sp_d.get("specularTexture"), "lod_spec", "RGBA", (1.0, 1.0, 1.0, 1.0), ext_res)
        if sp_f is not None:
            sp_d["specularTexture"] = {"index": sp_f}
            transferred_slots.append("KHR_materials_specular.specularTexture")
        sp_c = _transfer_srgb_tex(sp_d.get("specularColorTexture"), "lod_spec_col", False, ext_res)
        if sp_c is not None:
            sp_d["specularColorTexture"] = {"index": sp_c}
            transferred_slots.append("KHR_materials_specular.specularColorTexture")

    # 8. KHR_materials_iridescence (RG iridescenceTexture + G iridescenceThicknessTexture)
    if isinstance(exts.get("KHR_materials_iridescence"), dict):
        ir_d = exts["KHR_materials_iridescence"]
        ir_t = _transfer_linear_tex(ir_d.get("iridescenceTexture"), "lod_irid", "RGB", (0.0, 0.5, 0.0), ext_res)
        if ir_t is not None:
            ir_d["iridescenceTexture"] = {"index": ir_t}
            transferred_slots.append("KHR_materials_iridescence.iridescenceTexture")
        ir_th = _transfer_linear_tex(ir_d.get("iridescenceThicknessTexture"), "lod_irid_thick", "RGB", (0.0, 0.5, 0.0), ext_res)
        if ir_th is not None:
            ir_d["iridescenceThicknessTexture"] = {"index": ir_th}
            transferred_slots.append("KHR_materials_iridescence.iridescenceThicknessTexture")

    # 9. KHR_materials_clearcoat
    if isinstance(exts.get("KHR_materials_clearcoat"), dict):
        cc_d = exts["KHR_materials_clearcoat"]
        cc_t = _transfer_linear_tex(cc_d.get("clearcoatTexture"), "lod_cc", "RGB", (1.0, 1.0, 1.0), ext_res)
        if cc_t is not None:
            cc_d["clearcoatTexture"] = {"index": cc_t}
            transferred_slots.append("KHR_materials_clearcoat.clearcoatTexture")
        cc_r = _transfer_linear_tex(cc_d.get("clearcoatRoughnessTexture"), "lod_cc_rgh", "RGB", (1.0, 0.25, 1.0), ext_res)
        if cc_r is not None:
            cc_d["clearcoatRoughnessTexture"] = {"index": cc_r}
            transferred_slots.append("KHR_materials_clearcoat.clearcoatRoughnessTexture")
        if cc_d.get("clearcoatNormalTexture") is not None:
            cc_n, _ = _reproject_normal_tex(cc_d.get("clearcoatNormalTexture"), "lod_cc_nrm", ext_res)
            cc_d["clearcoatNormalTexture"] = {"index": cc_n, "scale": 1.0}
            transferred_slots.append("KHR_materials_clearcoat.clearcoatNormalTexture")

    # 10. KHR_materials_diffuse_transmission (RGBA Alpha factor + sRGB color)
    if isinstance(exts.get("KHR_materials_diffuse_transmission"), dict):
        dt_d = exts["KHR_materials_diffuse_transmission"]
        dt_t = _transfer_linear_tex(dt_d.get("diffuseTransmissionTexture"), "lod_dt", "RGBA", (1.0, 1.0, 1.0, 0.0), ext_res)
        if dt_t is not None:
            dt_d["diffuseTransmissionTexture"] = {"index": dt_t}
            transferred_slots.append("KHR_materials_diffuse_transmission.diffuseTransmissionTexture")
        dt_c = _transfer_srgb_tex(dt_d.get("diffuseTransmissionColorTexture"), "lod_dt_col", False, ext_res)
        if dt_c is not None:
            dt_d["diffuseTransmissionColorTexture"] = {"index": dt_c}
            transferred_slots.append("KHR_materials_diffuse_transmission.diffuseTransmissionColorTexture")

    # 11. KHR_materials_transmission & closed-manifold KHR_materials_volume guard
    if isinstance(exts.get("KHR_materials_transmission"), dict):
        tr_d = exts["KHR_materials_transmission"]
        tr_t = _transfer_linear_tex(tr_d.get("transmissionTexture"), "lod_trans", "RGB", (0.0, 0.0, 0.0), ext_res)
        if tr_t is not None:
            tr_d["transmissionTexture"] = {"index": tr_t}
            transferred_slots.append("KHR_materials_transmission.transmissionTexture")

    if "KHR_materials_volume" in exts:
        if not bool(manifold_info["closed_2_manifold"]):
            exts.pop("KHR_materials_volume", None)
        elif isinstance(exts.get("KHR_materials_volume"), dict):
            vl_d = exts["KHR_materials_volume"]
            vl_t = _transfer_linear_tex(vl_d.get("thicknessTexture"), "lod_thick", "RGB", (1.0, 1.0, 1.0), ext_res)
            if vl_t is not None:
                vl_d["thicknessTexture"] = {"index": vl_t}
                transferred_slots.append("KHR_materials_volume.thicknessTexture")

    n_samples = max(len(p_low_s), 1)
    return {
        "material_name": mat_name,
        "backend_used": str(solved["backend_used"]),
        "resolution": res,
        "ext_resolution": ext_res,
        "valid_texels": int(np.sum(valid_tex)),
        "direct_or_probe_hit_fraction": round(
            float(int(solved["direct_inward_hits"]) + int(solved["outward_probe_hits"])) / float(n_samples), 6
        ),
        "unresolved_ray_samples": int(unresolved_ray_samples),
        "front_kdtree_fallback_samples": int(front_kdtree_fallback_samples),
        "unresolved_samples": int(np.sum(~res_m)),
        "closed_manifold": bool(manifold_info["closed_2_manifold"]),
        "transferred_slots": transferred_slots,
    }


def _unwrap_box6_charts_fallback(
    d_pos: np.ndarray,
    d_faces: np.ndarray,
    d_nrm: np.ndarray,
    bake_res: int,
    gutter_px: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Deterministic isometric non-overlapping connected-heightfield chart UV0 unwrapper when xatlas is absent."""
    p0 = d_pos[d_faces[:, 0]]
    p1 = d_pos[d_faces[:, 1]]
    p2 = d_pos[d_faces[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    abs_fn = np.abs(fn)
    dom_ax = np.argmax(abs_fn, axis=1)
    dom_sgn = np.take_along_axis(fn, dom_ax[:, None], axis=1)[:, 0] >= 0.0
    ax_id = (dom_ax * 2 + np.where(dom_sgn, 0, 1)).astype(np.int32)  # 0..5

    n_f = len(d_faces)
    ext_p = float(np.max(d_pos.max(axis=0) - d_pos.min(axis=0))) if len(d_pos) > 0 else 1.0
    wtol = max(1.0e-5, 1.0e-5 * ext_p)
    _, w_inv = bhl._weld_vertices_3d(d_pos, wtol)
    wf = w_inv[d_faces]

    # Build welded-edge adjacency among faces sharing the same dominant signed projection axis
    edge_owners: dict[tuple[int, int], list[int]] = {}
    for fi in range(n_f):
        a, b, c = int(wf[fi, 0]), int(wf[fi, 1]), int(wf[fi, 2])
        for u_e, v_e in ((a, b), (b, c), (c, a)):
            ek = (u_e, v_e) if u_e < v_e else (v_e, u_e)
            edge_owners.setdefault(ek, []).append(fi)

    face_adj: list[list[int]] = [[] for _ in range(n_f)]
    for owners in edge_owners.values():
        if len(owners) < 2:
            continue
        for i_o in range(len(owners)):
            fa = owners[i_o]
            axa = int(ax_id[fa])
            for j_o in range(i_o + 1, len(owners)):
                fb = owners[j_o]
                if int(ax_id[fb]) == axa:
                    face_adj[fa].append(fb)
                    face_adj[fb].append(fa)

    # Precompute 2D planar triangle coordinates (F, 3, 2) in meters and integer occupancy-grid bounds
    plane_axes = ((1, 2), (1, 2), (0, 2), (0, 2), (0, 1), (0, 1))
    tri_uv_m = np.zeros((n_f, 3, 2), dtype=np.float64)
    tri_pos = d_pos[d_faces].astype(np.float64)
    for cid in range(6):
        cm = ax_id == cid
        if not np.any(cm):
            continue
        ax_u, ax_v = plane_axes[cid]
        u_c = tri_pos[cm, :, ax_u]
        v_c = tri_pos[cm, :, ax_v]
        if cid % 2 == 1:
            u_c = -u_c
        tri_uv_m[cm, :, 0] = u_c
        tri_uv_m[cm, :, 1] = v_c

    g_min = tri_uv_m.reshape(-1, 2).min(axis=0)
    cell_m = max(ext_p / 160.0, 1.0e-4)
    iu0_a = np.floor((tri_uv_m[:, :, 0].min(axis=1) - g_min[0]) / cell_m).astype(np.int32)
    iu1_a = np.floor((tri_uv_m[:, :, 0].max(axis=1) - g_min[0]) / cell_m).astype(np.int32)
    iv0_a = np.floor((tri_uv_m[:, :, 1].min(axis=1) - g_min[1]) / cell_m).astype(np.int32)
    iv1_a = np.floor((tri_uv_m[:, :, 1].max(axis=1) - g_min[1]) / cell_m).astype(np.int32)
    wf_list = wf.tolist()

    # Grow connected smooth heightfield charts, splitting whenever an overlapping fold collides with a non-neighbor face
    visited = [False] * n_f
    charts: list[list[int]] = []
    for seed in range(n_f):
        if visited[seed]:
            continue
        visited[seed] = True
        comp = [seed]
        occ: dict[tuple[int, int], int] = {}
        for cu in range(int(iu0_a[seed]), min(int(iu1_a[seed]), int(iu0_a[seed]) + 16) + 1):
            for cv in range(int(iv0_a[seed]), min(int(iv1_a[seed]), int(iv0_a[seed]) + 16) + 1):
                occ[(cu, cv)] = seed
        q = deque([seed])
        while q:
            cur = q.popleft()
            for nb in face_adj[cur]:
                if visited[nb]:
                    continue
                nb_v0, nb_v1, nb_v2 = wf_list[nb]
                u0_i, u1_i = int(iu0_a[nb]), min(int(iu1_a[nb]), int(iu0_a[nb]) + 16)
                v0_i, v1_i = int(iv0_a[nb]), min(int(iv1_a[nb]), int(iv0_a[nb]) + 16)
                collides = False
                for cu in range(u0_i, u1_i + 1):
                    for cv in range(v0_i, v1_i + 1):
                        prev_f = occ.get((cu, cv), -1)
                        if prev_f >= 0:
                            pv0, pv1, pv2 = wf_list[prev_f]
                            if (
                                nb_v0 != pv0 and nb_v0 != pv1 and nb_v0 != pv2
                                and nb_v1 != pv0 and nb_v1 != pv1 and nb_v1 != pv2
                                and nb_v2 != pv0 and nb_v2 != pv1 and nb_v2 != pv2
                            ):
                                collides = True
                                break
                    if collides:
                        break
                if collides:
                    continue
                visited[nb] = True
                comp.append(nb)
                for cu in range(u0_i, u1_i + 1):
                    for cv in range(v0_i, v1_i + 1):
                        if (cu, cv) not in occ:
                            occ[(cu, cv)] = nb
                q.append(nb)
        charts.append(comp)

    pad_uv = float(max(gutter_px, 4)) / float(max(bake_res, 64))
    min_dim_m = max(1.0e-4 * ext_p, 1.0e-6)
    chart_records: list[tuple[float, float, float, float, int, list[int]]] = []
    for ci_idx, comp in enumerate(charts):
        f_arr = np.asarray(comp, dtype=np.int64)
        pts2 = tri_uv_m[f_arr].reshape(-1, 2)
        umin, vmin = float(pts2[:, 0].min()), float(pts2[:, 1].min())
        umax, vmax = float(pts2[:, 0].max()), float(pts2[:, 1].max())
        wm = max(umax - umin, min_dim_m)
        hm = max(vmax - vmin, min_dim_m)
        chart_records.append((hm, wm, umin, vmin, int(ax_id[comp[0]]), comp))

    chart_records.sort(key=lambda r: (r[0], r[1]), reverse=True)
    max_w_m = max(r[1] for r in chart_records)
    tot_area_m2 = sum(r[0] * r[1] for r in chart_records)
    avail_span = max(1.0 - 2.0 * pad_uv, 0.25)

    def _try_shelf_pack(scale_s: float) -> list[tuple[float, float]] | None:
        cur_u = pad_uv
        cur_v = pad_uv
        row_h = 0.0
        placements: list[tuple[float, float]] = []
        limit_u = 1.0 - pad_uv
        limit_v = 1.0 - pad_uv
        for hm, wm, _, _, _, _ in chart_records:
            bw = wm * scale_s
            bh = hm * scale_s
            if bw > (limit_u - pad_uv + 1.0e-9):
                return None
            if cur_u + bw > limit_u and cur_u > pad_uv + 1.0e-9:
                cur_u = pad_uv
                cur_v += row_h + pad_uv
                row_h = 0.0
            if cur_v + bh > limit_v:
                return None
            placements.append((cur_u, cur_v))
            cur_u += bw + pad_uv
            if bh > row_h:
                row_h = bh
        return placements

    hi_s = min(avail_span / max(max_w_m, 1.0e-9), math.sqrt(max(avail_span * avail_span, 1.0e-6) / max(tot_area_m2, 1.0e-12)) * 1.15)
    lo_s = 1.0e-6
    best_s = lo_s
    best_pl = _try_shelf_pack(lo_s)
    for _ in range(30):
        mid_s = 0.5 * (lo_s + hi_s)
        pl = _try_shelf_pack(mid_s)
        if pl is not None:
            best_s = mid_s
            best_pl = pl
            lo_s = mid_s
        else:
            hi_s = mid_s

    if best_pl is None:
        # Ultra-dense chart count fallback: shrink inter-chart gutter proportionally so all charts pack cleanly
        eff_pad = min(pad_uv, 0.25 / float(max(int(math.ceil(math.sqrt(len(chart_records)))) + 1, 2)))
        pad_uv = eff_pad
        lo_s = 1.0e-6
        hi_s = (1.0 - 2.0 * pad_uv) / max(max_w_m, 1.0e-9)
        for _ in range(30):
            mid_s = 0.5 * (lo_s + hi_s)
            pl = _try_shelf_pack(mid_s)
            if pl is not None:
                best_s = mid_s
                best_pl = pl
                lo_s = mid_s
            else:
                hi_s = mid_s

    if best_pl is None:
        _andon("shelf UV chart packer failed to fit charts into [0, 1]^2")

    out_pos_l: list[np.ndarray] = []
    out_nrm_l: list[np.ndarray] = []
    out_uv_l: list[np.ndarray] = []
    out_f_l: list[np.ndarray] = []
    v_off = 0

    for (hm, _wm, umin, vmin, cid, comp), (u0, v0) in zip(chart_records, best_pl):
        f_arr = np.asarray(comp, dtype=np.int64)
        c_faces = d_faces[f_arr]
        used_v, rem_f = np.unique(c_faces.reshape(-1), return_inverse=True)
        c_pos = d_pos[used_v]
        c_nrm = d_nrm[used_v]
        ax_u, ax_v = plane_axes[cid]
        u_raw = c_pos[:, ax_u].astype(np.float64)
        v_raw = c_pos[:, ax_v].astype(np.float64)
        if cid % 2 == 1:
            u_raw = -u_raw
        u_p = u0 + (u_raw - umin) * best_s
        v_p = v0 + (hm - (v_raw - vmin)) * best_s
        c_uv = np.clip(np.stack([u_p, v_p], axis=-1), 0.0, 1.0).astype(np.float32)

        out_pos_l.append(c_pos)
        out_nrm_l.append(c_nrm)
        out_uv_l.append(c_uv)
        out_f_l.append(rem_f.reshape(-1, 3).astype(np.uint32) + v_off)
        v_off += len(c_pos)

    return (
        np.vstack(out_pos_l).astype(np.float32),
        np.vstack(out_nrm_l).astype(np.float32),
        np.vstack(out_uv_l).astype(np.float32),
        np.vstack(out_f_l).astype(np.uint32),
        len(chart_records),
    )


def filter_hidden_inner_shells(
    hi_pos: np.ndarray,
    hi_faces: np.ndarray,
    *,
    min_faces: int = 25000,
    n_hemi: int = 32,
    dilate_rings: int = 0,
    min_cull_tris: int = 120,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Cull sealed 0%-sky-visible interior Dual-Contouring cavity walls prior to decimation and baking.

    Hollow 3-5 mm double-walled TRELLIS Dual-Contouring shells carry ~40-57% sealed interior cavity
    triangles facing inward. Under 15-25x quadric decimation, coarse inner-wall chords poke outward
    through convex outer garments (interpenetration) and trap hemisphere AO rays at 0.0 occlusion.
    This filter traces `n_hemi` Fibonacci hemisphere rays per triangle along +gn, keeps every face
    with >= 1 escaping sky ray, dilates across `dilate_rings` welded 3D topological neighbor rings
    guarded against 180-deg razor-rim inversions (`dot(gn_cand, gn_vis) > -0.10`), and restores any
    disconnected unhit exterior crease pocket smaller than `min_cull_tris` triangles.
    """
    n_f = int(len(hi_faces))
    if n_f < int(min_faces) or len(hi_pos) < 3:
        return np.ones(n_f, dtype=bool), {
            "applied": False,
            "total_faces": n_f,
            "kept_faces": n_f,
            "culled_faces": 0,
            "culled_pct": 0.0,
            "restored_pocket_faces": 0,
        }

    try:
        import open3d as o3d
    except ImportError:
        return np.ones(n_f, dtype=bool), {
            "applied": False,
            "total_faces": n_f,
            "kept_faces": n_f,
            "culled_faces": 0,
            "culled_pct": 0.0,
            "restored_pocket_faces": 0,
        }

    pos = np.asarray(hi_pos, dtype=np.float32)
    faces = np.asarray(hi_faces, dtype=np.uint32)
    ext_p = float(np.max(pos.max(axis=0) - pos.min(axis=0)))
    if ext_p <= 1.0e-7:
        return np.ones(n_f, dtype=bool), {
            "applied": False,
            "total_faces": n_f,
            "kept_faces": n_f,
            "culled_faces": 0,
            "culled_pct": 0.0,
            "restored_pocket_faces": 0,
        }
    eps = max(1.5e-4 * ext_p, 1.0e-4)

    p0, p1, p2 = pos[faces[:, 0]], pos[faces[:, 1]], pos[faces[:, 2]]
    cent = (p0 + p1 + p2) * (1.0 / 3.0)
    gn = np.cross(p1 - p0, p2 - p0)
    gn /= np.maximum(np.linalg.norm(gn, axis=1, keepdims=True), 1.0e-12)

    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(
        o3d.core.Tensor(pos, dtype=o3d.core.Dtype.Float32),
        o3d.core.Tensor(faces, dtype=o3d.core.Dtype.UInt32),
    )

    idx_h = np.arange(int(n_hemi), dtype=np.float32)
    phi = float(math.pi * (3.0 - math.sqrt(5.0))) * idx_h
    cos_t = 1.0 - (idx_h + 0.5) / (float(n_hemi) * 1.06)
    sin_t = np.sqrt(np.maximum(0.0, 1.0 - cos_t * cos_t))
    lx = np.cos(phi) * sin_t
    ly = np.sin(phi) * sin_t
    lz = cos_t

    up = np.where(
        np.abs(gn[:, 1:2]) < 0.9,
        np.array([[0.0, 1.0, 0.0]], dtype=np.float32),
        np.array([[1.0, 0.0, 0.0]], dtype=np.float32),
    )
    t1 = np.cross(up, gn)
    t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1.0e-12)
    t2 = np.cross(gn, t1)

    vis = np.zeros(n_f, dtype=bool)
    esc_cnt = np.zeros(n_f, dtype=np.int32)
    origins = (cent + eps * gn).astype(np.float32)
    # Direct normal ray (+gn) measures immediate sub-layer occlusion thickness t_fwd
    rays_n = np.hstack([origins, gn.astype(np.float32)])
    t_fwd = scene.cast_rays(o3d.core.Tensor(rays_n, dtype=o3d.core.Dtype.Float32))["t_hit"].numpy()

    for hi in range(int(n_hemi)):
        d = (lx[hi] * t1 + ly[hi] * t2 + lz[hi] * gn).astype(np.float32)
        rays_h = np.hstack([origins, d])
        th = scene.cast_rays(o3d.core.Tensor(rays_h, dtype=o3d.core.Dtype.Float32))["t_hit"].numpy()
        esc_cnt += np.isinf(th).astype(np.int32)

    sky_frac = esc_cnt.astype(np.float32) / float(max(int(n_hemi), 1))
    thin_sublayer = np.isfinite(t_fwd) & (t_fwd < (0.0085 * ext_p)) & (sky_frac < 0.16)
    vis = (esc_cnt >= 1) & (~thin_sublayer)

    if float(np.mean(vis)) < 0.15:
        return np.ones(n_f, dtype=bool), {
            "applied": False,
            "total_faces": n_f,
            "kept_faces": n_f,
            "culled_faces": 0,
            "culled_pct": 0.0,
            "restored_pocket_faces": 0,
        }

    wtol = max(1.0e-5, 1.0e-5 * ext_p)
    _, w_inv = bhl._weld_vertices_3d(pos, wtol)
    wf = w_inv[faces]
    n_wv = int(np.max(wf)) + 1

    keep = vis.copy()
    for _ in range(int(dilate_rings)):
        vis_idx = np.flatnonzero(keep)
        if len(vis_idx) == 0:
            break
        v_nsum = np.zeros((n_wv, 3), dtype=np.float32)
        for c_i in range(3):
            np.add.at(v_nsum, wf[vis_idx, c_i], gn[vis_idx])
        v_nlen = np.linalg.norm(v_nsum, axis=1, keepdims=True)
        v_has = v_nlen[:, 0] > 1.0e-6
        v_nrm = np.where(v_nlen > 1.0e-6, v_nsum / np.maximum(v_nlen, 1.0e-12), 0.0)

        cand = np.flatnonzero(~keep)
        if len(cand) == 0:
            break
        promote = np.zeros(len(cand), dtype=bool)
        for c_i in range(3):
            vv = wf[cand, c_i]
            ok_v = v_has[vv] & (np.sum(gn[cand] * v_nrm[vv], axis=1) > -0.10)
            promote |= ok_v
        keep[cand[promote]] = True

    cand_cull = np.flatnonzero(~keep)
    restored_pockets = 0
    if len(cand_cull) > 0 and int(min_cull_tris) > 1:
        v_to_cf: list[list[int]] = [[] for _ in range(n_wv)]
        for fi in cand_cull:
            a, b, c = int(wf[fi, 0]), int(wf[fi, 1]), int(wf[fi, 2])
            v_to_cf[a].append(int(fi))
            v_to_cf[b].append(int(fi))
            v_to_cf[c].append(int(fi))
        visited = np.ones(n_f, dtype=bool)
        visited[cand_cull] = False
        for seed in cand_cull:
            s_i = int(seed)
            if visited[s_i]:
                continue
            comp = [s_i]
            visited[s_i] = True
            q = deque([s_i])
            while q:
                cur = q.popleft()
                for vv in (int(wf[cur, 0]), int(wf[cur, 1]), int(wf[cur, 2])):
                    for nb in v_to_cf[vv]:
                        if not visited[nb]:
                            visited[nb] = True
                            comp.append(nb)
                            q.append(nb)
            if len(comp) < int(min_cull_tris):
                keep[np.asarray(comp, dtype=np.int64)] = True
                restored_pockets += len(comp)

    if int(np.sum(keep)) < max(64, int(0.15 * n_f)):
        return np.ones(n_f, dtype=bool), {
            "applied": False,
            "total_faces": n_f,
            "kept_faces": n_f,
            "culled_faces": 0,
            "culled_pct": 0.0,
            "restored_pocket_faces": 0,
        }

    culled_cnt = int(np.sum(~keep))
    return keep, {
        "applied": culled_cnt > 0,
        "total_faces": n_f,
        "kept_faces": int(np.sum(keep)),
        "culled_faces": culled_cnt,
        "culled_pct": round(100.0 * float(culled_cnt) / float(max(n_f, 1)), 2),
        "restored_pocket_faces": int(restored_pockets),
    }


def _decimate_unwrap_and_tangent_primitive(
    hi_pos: np.ndarray,
    hi_faces: np.ndarray,
    target_tris: int,
    bake_res: int,
    gutter_px: int,
    *,
    boundary_weight: float = 2.0,
) -> dict[str, Any]:
    """Weld 3D vertices, run Open3D quadric decimation, unwrap xatlas UV0, and lock MikkTSpace tangents."""
    try:
        import open3d as o3d
    except ImportError as exc:
        _andon(f"runtime_lod_pack decimation requires open3d: {exc}")

    ext_p = float(np.max(hi_pos.max(axis=0) - hi_pos.min(axis=0))) if len(hi_pos) > 0 else 1.0
    wtol = max(1.0e-5, 1.0e-5 * ext_p)
    u_pos, w_inv = bhl._weld_vertices_3d(hi_pos, wtol)
    w_faces = w_inv[hi_faces].astype(np.int32)
    non_deg = (w_faces[:, 0] != w_faces[:, 1]) & (w_faces[:, 1] != w_faces[:, 2]) & (w_faces[:, 2] != w_faces[:, 0])
    w_faces = w_faces[non_deg]

    o3d_m = o3d.geometry.TriangleMesh(
        o3d.utility.Vector3dVector(u_pos.astype(np.float64)),
        o3d.utility.Vector3iVector(w_faces.astype(np.int32)),
    )
    o3d_m.remove_duplicated_triangles()
    o3d_m.remove_degenerate_triangles()
    o3d_m.remove_non_manifold_edges()
    o3d_m.remove_unreferenced_vertices()

    if len(o3d_m.triangles) > int(target_tris):
        dec_m = o3d_m.simplify_quadric_decimation(
            target_number_of_triangles=int(target_tris),
            maximum_error=float("inf"),
            boundary_weight=float(boundary_weight),
        )
    else:
        dec_m = o3d_m
    dec_m.remove_degenerate_triangles()
    dec_m.remove_duplicated_triangles()
    dec_m.remove_non_manifold_edges()
    dec_m.remove_unreferenced_vertices()

    d_pos = np.asarray(dec_m.vertices, dtype=np.float32)
    d_faces = np.asarray(dec_m.triangles, dtype=np.uint32)
    if len(d_pos) < 3 or len(d_faces) < 1:
        _andon("quadric decimation collapsed primitive below 1 valid triangle")
    d_nrm = mkt.compute_smooth_area_weighted_normals(d_pos, d_faces)

    try:
        import xatlas  # type: ignore[import-not-found]

        atlas = xatlas.Atlas()
        atlas.add_mesh(d_pos, d_faces, normals=d_nrm)
        c_opts = xatlas.ChartOptions()
        p_opts = xatlas.PackOptions()
        p_opts.resolution = int(bake_res)
        p_opts.padding = int(gutter_px)
        p_opts.bilinear = True
        p_opts.blockAlign = True
        atlas.generate(c_opts, p_opts)
        vmapping, xa_indices, xa_uvs = atlas[0]
        vmap_i = np.asarray(vmapping, dtype=np.int64)

        uv_pos = d_pos[vmap_i]
        uv_nrm = d_nrm[vmap_i]
        uv_gltf = np.asarray(xa_uvs, dtype=np.float32).copy()
        uv_gltf[:, 1] = 1.0 - uv_gltf[:, 1]
        uv_faces = np.asarray(xa_indices, dtype=np.uint32).reshape(-1, 3)
        chart_cnt = int(atlas.chart_count)
        uv_backend = "xatlas"
    except ImportError:
        uv_pos, uv_nrm, uv_gltf, uv_faces, chart_cnt = _unwrap_box6_charts_fallback(
            d_pos, d_faces, d_nrm, int(bake_res), int(gutter_px)
        )
        uv_backend = "box6_fallback"

    tan_v4, final_faces, t_remap = mkt.compute_mikktspace_tangents(
        uv_pos, uv_nrm, uv_gltf, uv_faces, split_mirrored_seams=True
    )
    final_pos = uv_pos[t_remap].astype(np.float32)
    final_nrm = uv_nrm[t_remap].astype(np.float32)
    final_uv = uv_gltf[t_remap].astype(np.float32)

    return {
        "positions": final_pos,
        "normals": final_nrm,
        "tangents": tan_v4.astype(np.float32),
        "uv0": final_uv,
        "faces": final_faces.astype(np.uint32),
        "chart_count": int(chart_cnt),
        "uv_backend": uv_backend,
    }


def downsample_glb_textures_role_aware(
    doc: dict[str, Any],
    bin_bytes: bytearray,
    *,
    max_primary_res: int = 2048,
    max_extension_res: int = 1024,
    max_aux_res: int = 1024,
    aux_tri_threshold: int = 2500,
) -> dict[str, Any]:
    """Cap embedded PNG/WebP dimensions by material role and referencing triangle count."""
    roles = dgp.classify_image_roles(doc)
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    mats = doc.get("materials") or []
    bvs = doc.setdefault("bufferViews", [])

    def _img_idx(tex_info: Any) -> int | None:
        if not isinstance(tex_info, dict) or tex_info.get("index") is None:
            return None
        ti = int(tex_info["index"])
        if not (0 <= ti < len(textures)):
            return None
        tx = textures[ti]
        if tx.get("source") is not None:
            return int(tx["source"])
        for ek in ("EXT_texture_webp", "KHR_texture_basisu"):
            ed = (tx.get("extensions") or {}).get(ek)
            if isinstance(ed, dict) and ed.get("source") is not None:
                return int(ed["source"])
        return None

    primary_imgs: set[int] = set()
    beauty_bc_nrm_imgs: set[int] = set()
    focal_face_beauty_imgs: set[int] = set()
    aniso_imgs: set[int] = set()
    mat_imgs: dict[int, set[int]] = {}
    img_mat_names: dict[int, list[str]] = {i: [] for i in range(len(images))}
    for mi, mat in enumerate(mats):
        mset: set[int] = set()
        mname_l = str(mat.get("name") or f"mat_{mi}").lower()
        is_focal_face = ("face" in mname_l) and ("backhead" not in mname_l)
        pbr = mat.get("pbrMetallicRoughness") or {}
        an_ext = (mat.get("extensions") or {}).get("KHR_materials_anisotropy")
        if isinstance(an_ext, dict):
            ii_an = _img_idx(an_ext.get("anisotropyTexture"))
            if ii_an is not None:
                aniso_imgs.add(ii_an)
        ii_face_bc = _img_idx(pbr.get("baseColorTexture"))
        if is_focal_face and ii_face_bc is not None:
            focal_face_beauty_imgs.add(ii_face_bc)
        for p_ti in (pbr.get("baseColorTexture"), mat.get("normalTexture")):
            ii_b = _img_idx(p_ti)
            if ii_b is not None:
                beauty_bc_nrm_imgs.add(ii_b)
        for p_ti in (pbr.get("baseColorTexture"), pbr.get("metallicRoughnessTexture"), mat.get("normalTexture"), mat.get("occlusionTexture")):
            ii = _img_idx(p_ti)
            if ii is not None:
                primary_imgs.add(ii)
                mset.add(ii)
        for ti_any in gc._walk_material_texture_infos(mat):
            ii2 = _img_idx(ti_any)
            if ii2 is not None:
                mset.add(ii2)
                img_mat_names.setdefault(ii2, []).append(mname_l)
        mat_imgs[mi] = mset

    img_ref_tris: dict[int, int] = {i: 0 for i in range(len(images))}
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            if int(prim.get("mode", 4)) != 4 or prim.get("material") is None:
                continue
            mat_i = int(prim["material"])
            if prim.get("indices") is not None:
                n_tri = int(doc["accessors"][int(prim["indices"])]["count"]) // 3
            elif "POSITION" in (prim.get("attributes") or {}):
                n_tri = int(doc["accessors"][int(prim["attributes"]["POSITION"])]["count"]) // 3
            else:
                n_tri = 0
            for ii in mat_imgs.get(mat_i, set()):
                img_ref_tris[ii] = img_ref_tris.get(ii, 0) + n_tri

    multi_material_dense = len(images) >= 20
    aux_tokens = ("gums", "teeth", "tongue", "sclera", "cornea", "lash", "lacrimal", "eye", "backhead", "hair", "groom", "seal")

    resized_count = 0
    for im_i, im_d in enumerate(images):
        bv_idx = im_d.get("bufferView")
        mime = str(im_d.get("mimeType") or "")
        if bv_idx is None or mime == "image/ktx2":
            continue
        bv = bvs[int(bv_idx)]
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        raw = bytes(bin_bytes[off : off + ln])
        with Image.open(io.BytesIO(raw)) as pil_im:
            has_a = pil_im.mode in ("RGBA", "LA") or ("transparency" in pil_im.info)
            mode = "RGBA" if has_a else "RGB"
            arr = np.asarray(pil_im.convert(mode), dtype=np.uint8)
        h, w = arr.shape[:2]

        ref_t = img_ref_tris.get(im_i, 0)
        im_name_l = str(im_d.get("name") or "").lower()
        mat_toks = " ".join(img_mat_names.get(im_i, [])) + " " + im_name_l
        is_aux_domain = any(tok in mat_toks for tok in aux_tokens)

        if multi_material_dense:
            if im_i in focal_face_beauty_imgs:
                cap = int(max_primary_res)
            elif (im_i in aniso_imgs) or (roles.get(im_i) == "linear_normal" and ref_t >= 10000):
                cap = min(int(max_extension_res), 1024)
            elif (im_i in primary_imgs) and (not is_aux_domain):
                cap = min(int(max_primary_res), 1024)
            elif "face" in mat_toks and "backhead" not in mat_toks and (im_i in primary_imgs):
                cap = min(int(max_primary_res), 1024)
            else:
                cap = min(int(max_extension_res), 512)
        else:
            if 0 < ref_t <= int(aux_tri_threshold):
                cap = int(max_aux_res)
            elif im_i in primary_imgs:
                cap = int(max_primary_res)
            else:
                cap = int(max_extension_res)

        scale = min(1.0, float(cap) / float(max(w, h, 1)))
        nw = max(4, int(round((w * scale) / 4.0)) * 4)
        nh = max(4, int(round((h * scale) / 4.0)) * 4)
        if nw == w and nh == h:
            continue

        role = roles.get(im_i, "srgb_color")
        if role == "srgb_color":
            f = arr.astype(np.float32) / 255.0
            f[..., :3] = gc.srgb_to_linear(f[..., :3]).astype(np.float32)
            out_f = np.stack(
                [
                    np.asarray(
                        Image.fromarray(f[:, :, c], mode="F").resize((nw, nh), Image.Resampling.BILINEAR),
                        dtype=np.float32,
                    )
                    for c in range(f.shape[2])
                ],
                axis=-1,
            )
            out_f[..., :3] = gc.linear_to_srgb(np.clip(out_f[..., :3], 0.0, 1.0)).astype(np.float32)
            out_u8 = np.round(np.clip(out_f, 0.0, 1.0) * 255.0).astype(np.uint8)
        elif role == "linear_normal":
            nf = arr.astype(np.float32) / 255.0 * 2.0 - 1.0
            out_nf = np.stack(
                [
                    np.asarray(
                        Image.fromarray(nf[:, :, c], mode="F").resize((nw, nh), Image.Resampling.BILINEAR),
                        dtype=np.float32,
                    )
                    for c in range(3)
                ],
                axis=-1,
            )
            out_nf /= np.maximum(np.linalg.norm(out_nf, axis=-1, keepdims=True), 1.0e-12)
            out_u8 = np.round(np.clip(out_nf * 0.5 + 0.5, 0.0, 1.0) * 255.0).astype(np.uint8)
        elif im_i in aniso_imgs and arr.ndim == 3 and arr.shape[2] >= 3:
            out_u8 = np.asarray(
                Image.fromarray(arr, mode=mode).resize((nw, nh), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            ).copy()
            inact_a = out_u8[:, :, 2] <= 1
            act_a = ~inact_a
            if np.any(act_a):
                ax_r = out_u8[act_a, 0].astype(np.float32) / 255.0 * 2.0 - 1.0
                ay_r = out_u8[act_a, 1].astype(np.float32) / 255.0 * 2.0 - 1.0
                al_r = np.hypot(ax_r, ay_r)
                ok_r = al_r > 1.0e-4
                out_u8[act_a, 0] = np.round(
                    np.clip(np.where(ok_r, (ax_r / np.maximum(al_r, 1.0e-12)) * 0.5 + 0.5, 1.0), 0.0, 1.0) * 255.0
                ).astype(np.uint8)
                out_u8[act_a, 1] = np.round(
                    np.clip(np.where(ok_r, (ay_r / np.maximum(al_r, 1.0e-12)) * 0.5 + 0.5, 0.5), 0.0, 1.0) * 255.0
                ).astype(np.uint8)
            if np.any(inact_a):
                out_u8[inact_a, 0] = 255
                out_u8[inact_a, 1] = 128
                out_u8[inact_a, 2] = 0
        else:
            out_u8 = np.asarray(
                Image.fromarray(arr, mode=mode).resize((nw, nh), Image.Resampling.BILINEAR),
                dtype=np.uint8,
            )

        png_blob = bhl._encode_png_u8(out_u8)
        pad = (4 - (len(bin_bytes) % 4)) % 4
        if pad:
            bin_bytes.extend(b"\x00" * pad)
        noff = len(bin_bytes)
        bin_bytes.extend(png_blob)
        nbv = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": noff, "byteLength": len(png_blob)})
        im_d["bufferView"] = nbv
        im_d["mimeType"] = "image/png"
        resized_count += 1

    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(bin_bytes)
    return {"images_resized": int(resized_count)}


def pack_runtime_lod_deliverables(
    in_glb_path: str | Path,
    out_runtime_master_path: str | Path,
    out_runtime_ktx2_path: str | Path | None = None,
    *,
    max_prim_tris: int = 32000,
    target_total_decimated_tris: int = 44000,
    bake_res: int = 2048,
    aux_bake_res: int = 1024,
    max_primary_res: int = 2048,
    max_extension_res: int = 1024,
    max_aux_res: int = 1024,
    ssaa: int = 2,
    ao_rays: int = 16,
    backend: str = "auto",
    sparse_eps_m: float = 1.0e-5,
    zstd_level: int = 18,
    min_psnr_db: float = 32.0,
    ktx_bin: str | Path | None = None,
) -> dict[str, Any]:
    """Build <25 MB runtime Master (PNG) and KTX2 (UASTC+Zstd) deliverables from a Slice 4 GLB."""
    t0 = time.perf_counter()
    in_p = Path(in_glb_path)
    if not in_p.is_file():
        _andon(f"input GLB not found: {in_p}")
    if max_prim_tris < 32:
        _andon(f"--max-prim-tris {max_prim_tris} must be >= 32")

    doc_hi, bin_hi = gc.read_glb_raw(in_p)
    in_bytes = in_p.stat().st_size
    in_snap = dgp._snapshot_custom_attributes(doc_hi, bin_hi)

    doc_out = copy.deepcopy(doc_hi)
    bin_out = bytearray(bin_hi)
    meshes = doc_out.get("meshes") or []
    mats = doc_out.setdefault("materials", [])

    # 1. Classify locked vs decimation-eligible primitives
    eligible: list[tuple[int, int, int]] = []
    locked_keys: dict[str, str] = {}
    mat_ref_prims: dict[int, list[str]] = {}

    for mi, mesh in enumerate(meshes):
        mname = str(mesh.get("name") or f"mesh_{mi}")
        for pi, prim in enumerate(mesh.get("primitives") or []):
            pk = f"{mi}:{pi}"
            if int(prim.get("mode", 4)) != 4 or "POSITION" not in (prim.get("attributes") or {}):
                locked_keys[pk] = "non_triangle_primitive"
                continue
            mat_i = int(prim["material"]) if prim.get("material") is not None else -1
            if mat_i >= 0:
                mat_ref_prims.setdefault(mat_i, []).append(pk)
            mat_name = str(mats[mat_i].get("name") or f"mat_{mat_i}") if 0 <= mat_i < len(mats) else ""
            is_lck, reason = is_locked_primitive(mname, mat_name, prim)
            if prim.get("indices") is not None:
                n_tri = int(doc_out["accessors"][int(prim["indices"])]["count"]) // 3
            else:
                n_tri = int(doc_out["accessors"][int(prim["attributes"]["POSITION"])]["count"]) // 3

            if is_lck:
                locked_keys[pk] = reason
            elif n_tri > int(max_prim_tris):
                eligible.append((mi, pi, n_tri))
            else:
                locked_keys[pk] = f"within_budget:{n_tri}_tris"

    total_elig_tris = sum(nt for _, _, nt in eligible)
    decimated_receipts: list[dict[str, Any]] = []
    decimated_pks = {f"{mi}:{pi}" for mi, pi, _ in eligible}

    # 2. Decimate, xatlas-unwrap, MikkTSpace-lock, transfer attributes, and 3D-reproject multi-extension maps
    for mi, pi, n_tri in eligible:
        pk = f"{mi}:{pi}"
        mesh = meshes[mi]
        mname = str(mesh.get("name") or f"mesh_{mi}")
        prim = mesh["primitives"][pi]
        attrs = prim["attributes"]

        # Proportional triangle budget across eligible high-poly primitives
        share = float(n_tri) / float(max(total_elig_tris, 1))
        is_hair_sub = "hair" in mname.lower() and len(eligible) > 1
        if is_hair_sub:
            share = min(share, 0.22)
        elif len(eligible) == 2 and any("hair" in str(meshes[omi].get("name") or "").lower() for omi, _, _ in eligible if omi != mi):
            share = max(share, 0.78)
        prim_budget = max(32, min(int(max_prim_tris), int(round(share * float(target_total_decimated_tris)))))
        mat_i_pre = int(prim["material"]) if prim.get("material") is not None else -1
        has_aniso_pre = (
            0 <= mat_i_pre < len(mats)
            and isinstance((mats[mat_i_pre].get("extensions") or {}).get("KHR_materials_anisotropy"), dict)
        )
        prim_bake_res = (max(int(aux_bake_res), 1024) if has_aniso_pre else int(aux_bake_res)) if is_hair_sub else int(bake_res)
        prim_gutter = 12 if prim_bake_res >= 2048 else (4 if prim_bake_res <= 512 else 6)
        prim_bweight = 0.25 if is_hair_sub else 2.0

        hi_pos = mkt.read_accessor_array(doc_hi, bin_hi, int(attrs["POSITION"])).astype(np.float32)
        if prim.get("indices") is not None:
            hi_faces = mkt.read_accessor_array(doc_hi, bin_hi, int(prim["indices"])).reshape(-1, 3).astype(np.uint32)
        else:
            hi_faces = np.arange(len(hi_pos), dtype=np.uint32).reshape(-1, 3)
        if "NORMAL" in attrs:
            hi_nrm = mkt.read_accessor_array(doc_hi, bin_hi, int(attrs["NORMAL"])).astype(np.float32)
        else:
            hi_nrm = mkt.compute_smooth_area_weighted_normals(hi_pos, hi_faces)
        if "TEXCOORD_0" in attrs:
            hi_uv = mkt.read_accessor_array(doc_hi, bin_hi, int(attrs["TEXCOORD_0"])).astype(np.float32)
        else:
            hi_uv = np.zeros((len(hi_pos), 2), dtype=np.float32)
        hi_tan_raw: np.ndarray | None = None
        if "TANGENT" in attrs:
            hi_tan_raw = mkt.read_accessor_array(doc_hi, bin_hi, int(attrs["TANGENT"])).astype(np.float32)

        hi_joints = None
        hi_weights = None
        joint_comp = mkt.COMP_USHORT
        if "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
            j_acc_i = int(attrs["JOINTS_0"])
            joint_comp = int(doc_hi["accessors"][j_acc_i]["componentType"])
            hi_joints = mkt.read_accessor_array(doc_hi, bin_hi, j_acc_i)
            w_acc_i = int(attrs["WEIGHTS_0"])
            w_acc = doc_hi["accessors"][w_acc_i]
            hi_weights = mkt.read_accessor_array(doc_hi, bin_hi, w_acc_i).astype(np.float32)
            if bool(w_acc.get("normalized", False)) and int(w_acc["componentType"]) == mkt.COMP_UBYTE:
                hi_weights = hi_weights / 255.0
            elif bool(w_acc.get("normalized", False)) and int(w_acc["componentType"]) == mkt.COMP_USHORT:
                hi_weights = hi_weights / 65535.0

        hi_custom: dict[str, tuple[np.ndarray, dict[str, Any]]] = {}
        for ak, ai in attrs.items():
            if ak in ("POSITION", "NORMAL", "TANGENT", "TEXCOORD_0", "JOINTS_0", "WEIGHTS_0") or ak.startswith("TEXCOORD_"):
                continue
            acc_meta = copy.deepcopy(doc_hi["accessors"][int(ai)])
            hi_custom[ak] = (mkt.read_accessor_array(doc_hi, bin_hi, int(ai)), acc_meta)

        keep_shell, shell_rec = filter_hidden_inner_shells(hi_pos, hi_faces)
        if int(shell_rec.get("culled_faces", 0)) > 0:
            kept_f = hi_faces[keep_shell]
            used_hv, rem_hf = np.unique(kept_f.reshape(-1), return_inverse=True)
            hi_pos = hi_pos[used_hv]
            hi_nrm = hi_nrm[used_hv]
            hi_uv = hi_uv[used_hv]
            if hi_tan_raw is not None:
                hi_tan_raw = hi_tan_raw[used_hv]
            if hi_joints is not None:
                hi_joints = hi_joints[used_hv]
            if hi_weights is not None:
                hi_weights = hi_weights[used_hv]
            hi_custom = {ak: (arr[used_hv], meta) for ak, (arr, meta) in hi_custom.items()}
            hi_faces = rem_hf.reshape(-1, 3).astype(np.uint32)

        if hi_tan_raw is not None:
            hi_geom = {
                "positions": hi_pos,
                "normals": hi_nrm,
                "tangents": hi_tan_raw,
                "uv0": hi_uv,
                "faces": hi_faces,
            }
        else:
            tan_h, faces_h, remap_h = mkt.compute_mikktspace_tangents(
                hi_pos, hi_nrm, hi_uv, hi_faces, split_mirrored_seams=True
            )
            hi_geom = {
                "positions": hi_pos[remap_h],
                "normals": hi_nrm[remap_h],
                "tangents": tan_h,
                "uv0": hi_uv[remap_h],
                "faces": faces_h,
            }

        lo_geom = _decimate_unwrap_and_tangent_primitive(
            hi_pos,
            hi_faces,
            target_tris=prim_budget,
            bake_res=prim_bake_res,
            gutter_px=prim_gutter,
            boundary_weight=prim_bweight,
        )
        tr_attrs = transfer_vertex_attributes_3d(
            hi_pos,
            lo_geom["positions"],
            hi_nrm=hi_nrm,
            lo_nrm=lo_geom["normals"],
            hi_joints=hi_joints,
            hi_weights=hi_weights,
            hi_custom=hi_custom,
        )

        # Write new low-poly accessors onto primitive
        new_attrs: dict[str, int] = {
            "POSITION": mkt.append_accessor_array(
                doc_out, bin_out, lo_geom["positions"], "VEC3", mkt.COMP_FLOAT, target=34962, include_minmax=True
            ),
            "NORMAL": mkt.append_accessor_array(
                doc_out, bin_out, lo_geom["normals"], "VEC3", mkt.COMP_FLOAT, target=34962
            ),
            "TANGENT": mkt.append_accessor_array(
                doc_out, bin_out, lo_geom["tangents"], "VEC4", mkt.COMP_FLOAT, target=34962
            ),
            "TEXCOORD_0": mkt.append_accessor_array(
                doc_out, bin_out, lo_geom["uv0"], "VEC2", mkt.COMP_FLOAT, target=34962, include_minmax=True
            ),
        }
        if tr_attrs["joints"] is not None and tr_attrs["weights"] is not None:
            j_arr_lo = tr_attrs["joints"]
            use_j_comp = (
                mkt.COMP_UBYTE
                if (joint_comp == mkt.COMP_UBYTE and int(np.max(j_arr_lo)) <= 255)
                else mkt.COMP_USHORT
            )
            j_enc_lo = j_arr_lo.astype(np.uint8 if use_j_comp == mkt.COMP_UBYTE else np.uint16)
            new_attrs["JOINTS_0"] = mkt.append_accessor_array(doc_out, bin_out, j_enc_lo, "VEC4", use_j_comp, target=34962)
            new_attrs["WEIGHTS_0"] = mkt.append_accessor_array(
                doc_out, bin_out, tr_attrs["weights"], "VEC4", mkt.COMP_FLOAT, target=34962
            )
        for ak, (c_arr, c_meta) in tr_attrs["custom"].items():
            new_attrs[ak] = mkt.append_accessor_array(
                doc_out,
                bin_out,
                c_arr,
                str(c_meta["type"]),
                int(c_meta["componentType"]),
                target=34962,
                include_minmax=("min" in c_meta),
                normalized=bool(c_meta.get("normalized", False)),
            )

        prim["attributes"] = new_attrs
        use_u32 = len(lo_geom["positions"]) > 65535
        idx_lo = lo_geom["faces"].reshape(-1).astype(np.uint32 if use_u32 else np.uint16)
        prim["indices"] = mkt.append_accessor_array(
            doc_out,
            bin_out,
            idx_lo,
            "SCALAR",
            mkt.COMP_UINT if use_u32 else mkt.COMP_USHORT,
            target=34963,
        )

        # Clone material if shared with any non-decimated primitive or another decimated primitive
        old_mat_i = int(prim["material"]) if prim.get("material") is not None else -1
        if 0 <= old_mat_i < len(mats):
            sharing = [other_pk for other_pk in mat_ref_prims.get(old_mat_i, []) if other_pk != pk]
            if sharing:
                cloned_mat = copy.deepcopy(mats[old_mat_i])
                cloned_mat["name"] = f"{cloned_mat.get('name', f'mat_{old_mat_i}')}_{mname}_lod"
                new_mat_i = len(mats)
                mats.append(cloned_mat)
                prim["material"] = new_mat_i
                target_mat = cloned_mat
            else:
                target_mat = mats[old_mat_i]
        else:
            target_mat = {
                "name": f"{mname}_lod_mat",
                "alphaMode": "OPAQUE",
                "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.8},
            }
            prim["material"] = len(mats)
            mats.append(target_mat)

        bake_rec = reproject_multi_extension_material_high_to_low(
            doc_hi,
            bin_hi,
            hi_geom,
            doc_out,
            bin_out,
            lo_geom,
            target_mat,
            resolution=prim_bake_res,
            ext_resolution=min(prim_bake_res, int(max_extension_res)),
            ssaa=ssaa,
            backend=backend,
            ao_rays=ao_rays,
            gutter_px=prim_gutter,
        )
        decimated_receipts.append(
            {
                "primitive": pk,
                "mesh_name": mname,
                "tris_before": int(n_tri),
                "inner_shell_filter": shell_rec,
                "tris_after": int(len(lo_geom["faces"])),
                "verts_after": int(len(lo_geom["positions"])),
                "xatlas_charts": int(lo_geom["chart_count"]),
                "max_weight_sum_err": round(float(tr_attrs["max_weight_sum_err"]), 8),
                "bake": bake_rec,
            }
        )

    # 3. Sparsify morph target accessors via core glTF 2.0 accessor.sparse
    sparse_rec = sparsify_glb_morph_targets(doc_out, bin_out, eps_m=sparse_eps_m)

    # 4. Prune orphaned high-poly textures/accessors/bufferViews BEFORE role-aware texture capping
    doc_out, bin_out, _ = gc.compact_glb_bin(doc_out, bin_out, prune_unused=True)
    tex_cap_rec = downsample_glb_textures_role_aware(
        doc_out,
        bin_out,
        max_primary_res=max_primary_res,
        max_extension_res=max_extension_res,
        max_aux_res=max_aux_res,
    )
    doc_out, bin_out, _ = gc.compact_glb_bin(doc_out, bin_out, prune_unused=True)

    # 5. Enforce cryptographic SHA-256 attribute & index lock on ALL untouched primitives
    out_snap = dgp._snapshot_custom_attributes(doc_out, bin_out)
    locked_checked = 0
    for pk, lck_reason in sorted(locked_keys.items()):
        if pk in decimated_pks:
            continue
        s_in = in_snap[pk]
        s_out = out_snap[pk]
        if s_in["indices"] != s_out["indices"]:
            _andon(f"locked primitive {pk} ({lck_reason}) index buffer SHA-256 drifted")
        # Locked primitives without TANGENT initially may gain TANGENT during ensure_tangents later,
        # so compare all input attributes present on s_in
        for ak, av in s_in["attributes"].items():
            if s_out["attributes"].get(ak) != av:
                _andon(f"locked primitive {pk} ({lck_reason}) attribute {ak} SHA-256 drifted")
        if s_in["target_count"] != s_out["target_count"]:
            _andon(f"locked primitive {pk} ({lck_reason}) morph target count drifted")
        locked_checked += 1

    asset_extras = doc_out.setdefault("asset", {"version": "2.0"}).setdefault("extras", {})
    stages = list(asset_extras.get("facet_stages") or [])
    if "runtime_lod_pack_slice5" not in stages:
        stages.append("runtime_lod_pack_slice5")
    asset_extras["facet_stages"] = stages

    # Write staged master and run dual_glb_pack for MikkTSpace check + binary DFD KTX2 UASTC+Zstd encoding
    out_m_p = Path(out_runtime_master_path)
    gc.write_glb_raw(out_m_p, doc_out, bin_out)
    pack_rec = dgp.pack_dual_deliverable_glbs(
        out_m_p,
        out_m_p,
        out_runtime_ktx2_path,
        ktx_bin=ktx_bin,
        zstd_level=zstd_level,
        min_psnr_db=min_psnr_db,
        ensure_tangents=True,
    )

    # Re-count total triangles before vs after
    tris_before = 0
    for mesh_h in doc_hi.get("meshes") or []:
        for pr_h in mesh_h.get("primitives") or []:
            if int(pr_h.get("mode", 4)) == 4 and pr_h.get("indices") is not None:
                tris_before += int(doc_hi["accessors"][int(pr_h["indices"])]["count"]) // 3
    doc_final, _ = gc.read_glb_raw(out_m_p)
    tris_after = 0
    for mesh_f in doc_final.get("meshes") or []:
        for pr_f in mesh_f.get("primitives") or []:
            if int(pr_f.get("mode", 4)) == 4 and pr_f.get("indices") is not None:
                tris_after += int(doc_final["accessors"][int(pr_f["indices"])]["count"]) // 3

    elapsed_s = time.perf_counter() - t0
    return {
        "input_glb": str(in_p),
        "input_size_bytes": int(in_bytes),
        "tris_before": int(tris_before),
        "tris_after": int(tris_after),
        "locked_primitives_sha256_checked": int(locked_checked),
        "locked_primitives": locked_keys,
        "decimated_primitives": decimated_receipts,
        "sparse_morphs": sparse_rec,
        "texture_downsampling": tex_cap_rec,
        "dual_pack": pack_rec,
        "elapsed_seconds": round(elapsed_s, 3),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Pack Facet 2027 high-poly GLBs into <25 MB runtime Master (PNG) and KTX2 (UASTC+Zstd) deliverables."
    )
    ap.add_argument("--glb", required=True, help="Input high-poly Facet 2027 GLB path.")
    ap.add_argument("--out-master", required=True, help="Output runtime lossless PNG *_runtime_master.glb path.")
    ap.add_argument("--out-ktx2", default=None, help="Optional output runtime UASTC+Zstd *_runtime_ktx2.glb path.")
    ap.add_argument("--max-prim-tris", type=int, default=32000, help="Decimate zero-morph primitives above this triangle count.")
    ap.add_argument("--target-decimated-tris", type=int, default=44000, help="Combined triangle budget for decimated primitives.")
    ap.add_argument("--bake-res", type=int, default=2048, help="Primary baked atlas resolution (default: 2048).")
    ap.add_argument("--aux-bake-res", type=int, default=1024, help="Secondary hair/sub-mesh baked atlas resolution (default: 1024).")
    ap.add_argument("--max-primary-res", type=int, default=2048, help="Max resolution for primary baseColor/normal/ORM maps.")
    ap.add_argument("--max-extension-res", type=int, default=1024, help="Max resolution for extension maps.")
    ap.add_argument("--ssaa", type=int, default=2, choices=(1, 2, 4), help="Raycast bake UV supersampling factor.")
    ap.add_argument("--ao-rays", type=int, default=16, help="Hemisphere AO rays per SSAA sample.")
    ap.add_argument("--backend", default="auto", choices=("auto", "warp", "open3d"), help="Raycast BVH backend.")
    ap.add_argument("--sparse-eps-m", type=float, default=1.0e-5, help="Morph delta L2 zero threshold in meters (default: 1e-5).")
    ap.add_argument("--zstd-level", type=int, default=18, help="KTX2 Zstd supercompression level [1..22].")
    ap.add_argument("--min-psnr-db", type=float, default=32.0, help="Minimum UASTC transcode PSNR in dB.")
    ap.add_argument("--ktx-bin", default=None, help="Optional explicit Khronos `ktx` v4+ CLI binary path.")
    ap.add_argument("--json-out", default=None, help="Optional JSON receipt path.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.zstd_level < 1 or args.zstd_level > 22:
        _andon(f"--zstd-level {args.zstd_level} outside [1, 22]")
    receipt = pack_runtime_lod_deliverables(
        args.glb,
        args.out_master,
        args.out_ktx2,
        max_prim_tris=args.max_prim_tris,
        target_total_decimated_tris=args.target_decimated_tris,
        bake_res=args.bake_res,
        aux_bake_res=args.aux_bake_res,
        max_primary_res=args.max_primary_res,
        max_extension_res=args.max_extension_res,
        ssaa=args.ssaa,
        ao_rays=args.ao_rays,
        backend=args.backend,
        sparse_eps_m=args.sparse_eps_m,
        zstd_level=args.zstd_level,
        min_psnr_db=args.min_psnr_db,
        ktx_bin=args.ktx_bin,
    )
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="ascii")
    ktx_sz = receipt["dual_pack"].get("ktx2_size_bytes")
    print(
        "RUNTIME LOD PACK OK: "
        + json.dumps(
            {
                "tris_before": receipt["tris_before"],
                "tris_after": receipt["tris_after"],
                "master_bytes": receipt["dual_pack"]["master_size_bytes"],
                "ktx2_bytes": ktx_sz,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
