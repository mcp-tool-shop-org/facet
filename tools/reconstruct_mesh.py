"""RECONSTRUCT MESH - image to 3D through TRELLIS.2, at a CHOSEN seed.

WHY THIS FILE EXISTS. Every reconstruction recorded in this repo ran at seed 42 and
nobody chose it. `pipe.run` takes `seed: int = 42` and applies it with
`torch.manual_seed(seed)` immediately before conditioning and all three samplers
(`trellis2/pipelines/trellis2_image_to_3d.py:489,537`), but the recorded runner
`_mesh_character.py:43` calls `pipe.run(img, pipeline_type=args.ptype)` and never passes
it. The productized sibling `sprite-foundry/3d-prerender/mesh_character.py:87` makes the
same call. So the library has always been able to answer "what does another seed give"
and no runner on this rig could ask it.

E37 Stage A is six seeds on one plate. That is why this exists, and the enumeration above
is why it is a new file rather than a flag somebody forgot: this repo's most-fired law is
*enumerate the resource before commissioning one*, and enumeration here says commission.

WHAT IS DELIBERATELY UNCHANGED. The call path is the recorded one, value for value -
`from_pretrained("microsoft/TRELLIS.2-4B")` -> `.cuda()` -> `pipe.run(...)[0]` ->
`mesh.simplify(16777216)` -> `to_glb_licensefree(...)` (Open3D Embree) -> `export()`.
The recorded defaults are passed EXPLICITLY, as E29's report did, so the pin sits in the
command line rather than in a default a future edit could move. The single addition is
`seed=`.

THE ANCHOR THAT MAKES THAT CLAIM CHECKABLE. E29 Ruling 5 measured three reconstructions of
one input at one seed BIT-IDENTICAL through `pipe.run()` - divergence begins only inside
`to_glb`'s decimation. So at `--seed 42` this runner must reproduce E29's recorded RAW
counts to the digit on E29's own inputs. `--anchor` runs exactly that comparison and
refuses on a mismatch. A runner that claims to be the recorded call path and cannot
reproduce the recorded call path's numbers is not the recorded call path.

WHY THE SEED GATE IS AN ANDON AND NOT A COMMENT. If a future TRELLIS drops or renames the
parameter, `pipe.run(**{"seed": N})` would raise - but a signature that quietly accepts and
ignores it would hand this arc six IDENTICAL meshes wearing six seed labels, and the whole
Stage-A sheet would be a comparison of one thing with itself. That is the failure mode this
tool is gated on, checked by introspection BEFORE the model loads. Ask what the operation
would look like if it went wrong, then check for that.

ASCII prints. Writes exactly two files per run: the GLB and its sidecar.
"""
import argparse
import hashlib
import importlib.abc
import json
import os
import sys
import tempfile
import time
import types


class _LicenceTripwire(types.ModuleType):
    """Inert module stub for unused transitive nvdiffrast imports.

    TRELLIS.2's fdg_vae eagerly imports a postprocess module that imports
    nvdiffrast.torch even though nothing calls it. Accessing any functional
    attribute halts immediately via SystemExit("ANDON: ...").
    """

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        if name == "torch" and "nvdiffrast.torch" in sys.modules:
            return sys.modules["nvdiffrast.torch"]
        raise SystemExit(
            "ANDON: barred non-commercial dependency nvdiffrast.%s invoked" % name
        )


class _NvdiffrastBlocker(importlib.abc.MetaPathFinder):
    """Pre-execution sys.meta_path guard barring disk imports of nvdiffrast."""

    def find_spec(self, fullname, path, target=None):
        if fullname == "nvdiffrast" or fullname.startswith("nvdiffrast."):
            raise SystemExit(
                "ANDON: barred non-commercial dependency nvdiffrast import attempted (%s)"
                % fullname
            )
        return None


def install_nvdiffrast_blocker():
    """Install _NvdiffrastBlocker on sys.meta_path and inert tripwire stubs."""
    if not any(isinstance(f, _NvdiffrastBlocker) for f in sys.meta_path):
        sys.meta_path.insert(0, _NvdiffrastBlocker())
    for mod_name in ("nvdiffrast", "nvdiffrast.torch"):
        if not isinstance(sys.modules.get(mod_name), _LicenceTripwire):
            stub = _LicenceTripwire(mod_name)
            stub.__file__ = "<licence-stub>"
            stub.__path__ = []
            sys.modules[mod_name] = stub


install_nvdiffrast_blocker()

# The recorded invocation, value for value (E29 report S3.1 / E33 premise table).
RECORDED = {
    "ptype": "1024_cascade",
    "decimation": 1000000,
    "texture": 4096,
    "remesh": 1,
    "remesh_project": 0,
}
# The library default that every reconstruction in this record silently ran at.
RECORDED_SEED = 42
RECORDED_ATTN = "sdpa"
MIT_BIREFNET_MODEL = "ZhengPeng7/BiRefNet"
REMBG_POLICIES = ("pre_matted_only", "birefnet_mit", "upstream_default")


class _PreMattedAlphaGuard(object):
    """Zero-weight guard replacing TRELLIS.2's default briaai/RMBG-2.0 loader.

    Intercepts Trellis2ImageTo3DPipeline.from_pretrained() so briaai/RMBG-2.0
    (CC-BY-NC-4.0) weights never download or load, and halts with ANDON if
    TRELLIS.2 attempts fallback background removal on an un-matted image.
    """

    def __init__(self, model_name="", *args, **kwargs):
        self.intercepted_model_name = model_name
        print(
            "[licence-guard] Blocked eager load of rembg_model=%r; "
            "enforcing pre-matted RGBA input." % (model_name,),
            flush=True,
        )

    def to(self, _device):
        return self

    def cuda(self):
        return self

    def cpu(self):
        return self

    def eval(self):
        return self

    def __call__(self, _image):
        raise SystemExit(
            "ANDON: TRELLIS.2 attempted fallback background removal; "
            "supply pre-matted RGBA or pass --rembg-policy birefnet_mit (%s) "
            "so briaai/RMBG-2.0 (CC-BY-NC-4.0) is never loaded"
            % MIT_BIREFNET_MODEL
        )


def install_pre_matted_rembg_guard(rembg_module=None):
    """Monkeypatch trellis2.pipelines.rembg.BiRefNet with _PreMattedAlphaGuard."""
    if rembg_module is None:
        import trellis2.pipelines.rembg as rembg_module
    rembg_module.BiRefNet = _PreMattedAlphaGuard
    return _PreMattedAlphaGuard


def validate_pre_matted_rgba(img):
    """ANDON: require an RGBA image carrying a non-trivial alpha matte."""
    mode = getattr(img, "mode", None)
    if mode != "RGBA":
        raise SystemExit(
            "ANDON: --rembg-policy pre_matted_only requires an RGBA image with a "
            "non-trivial alpha matte (got mode=%r). Pre-matte with MIT %s or pass "
            "--rembg-policy birefnet_mit." % (mode, MIT_BIREFNET_MODEL)
        )
    alpha = img.getchannel("A")
    lo, hi = alpha.getextrema()
    if lo >= 255:
        raise SystemExit(
            "ANDON: --rembg-policy pre_matted_only requires an RGBA image with a "
            "non-trivial alpha matte (alpha is uniformly 255 opaque). Pre-matte "
            "with MIT %s or pass --rembg-policy birefnet_mit." % MIT_BIREFNET_MODEL
        )
    if hi <= 0:
        raise SystemExit(
            "ANDON: --rembg-policy pre_matted_only requires an RGBA image with a "
            "non-trivial alpha matte (alpha is uniformly 0 empty)."
        )
    return True


def matte_image_birefnet_mit(img, model_name=MIT_BIREFNET_MODEL):
    """Pre-matte an image to RGBA using MIT BiRefNet before TRELLIS.2 loads."""
    low_name = str(model_name or "").lower()
    if "briaai" in low_name or "rmbg" in low_name:
        raise SystemExit(
            "ANDON: barred non-commercial rembg model requested (%s); "
            "use MIT %s" % (model_name, MIT_BIREFNET_MODEL)
        )
    import numpy as np
    import torch
    from PIL import Image
    from torchvision import transforms
    from transformers import AutoModelForImageSegmentation

    rgb = img.convert("RGB")
    w, h = rgb.size
    print("[birefnet-mit] Loading %s (MIT)..." % model_name, flush=True)
    model = AutoModelForImageSegmentation.from_pretrained(
        model_name,
        trust_remote_code=True,
    )
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.eval().to(device)
    model_dtype = next(model.parameters()).dtype
    tfm = transforms.Compose(
        [
            transforms.Resize((1024, 1024)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )
    inp = tfm(rgb).unsqueeze(0).to(device=device, dtype=model_dtype)
    with torch.no_grad():
        pred = model(inp)[-1].float().sigmoid().cpu()[0].squeeze().numpy()
    del model, inp
    if device == "cuda":
        torch.cuda.empty_cache()
    mask_u8 = (np.clip(pred, 0.0, 1.0) * 255.0).astype(np.uint8)
    mask_pil = Image.fromarray(mask_u8).resize((w, h), Image.Resampling.BILINEAR)
    fg_frac = float(np.mean(np.asarray(mask_pil, dtype=np.uint8) > 128))
    if fg_frac < 0.05 or fg_frac > 0.95:
        raise SystemExit(
            "ANDON: BiRefNet alpha mask foreground fraction %.3f outside "
            "[0.05, 0.95]" % fg_frac
        )
    rgba = rgb.copy()
    rgba.putalpha(mask_pil)
    validate_pre_matted_rgba(rgba)
    return rgba

def _anchor_image_path(filename):
    base = os.environ.get("FACET_ANCHOR_DIR")
    if base:
        return os.path.join(base, filename)
    assets = os.environ.get("FACET_ASSETS")
    if assets:
        return os.path.join(assets, "facet_scratch", "clay_arm", filename)
    return os.path.join(os.path.expanduser("~"), ".facet", "facet_scratch", "clay_arm", filename)


def _default_models_subpath(rel):
    root = os.environ.get("FACET_MODELS")
    return os.path.join(root, rel) if root else None


# E29's inputs and the raw counts they produced, for --anchor. These are the numbers
# E29 Ruling 5 measured bit-identical across three runs through pipe.run().
ANCHORS = {
    "concept": {
        "image": _anchor_image_path("minotaur_concept.png"),
        "sha256": "29fc8b87bf9d759541d418ad94d9004499115ced23f3134af754e3b0ab8962d2",
        "raw_vertices": 2081716, "raw_faces": 4229386,
    },
    "clay": {
        "image": _anchor_image_path("minotaur_clay.png"),
        "sha256": "95f519351b31757c2bc6e1c0e67230c05ae92e865fbf569f14b86632e5ef885a",
        "raw_vertices": 2208416, "raw_faces": 4430096,
    },
}


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                return h.hexdigest()
            h.update(b)


def run_kwargs(args):
    """The kwargs handed to `pipe.run`.

    THIS FUNCTION IS THE WHOLE POINT OF THE TOOL, which is why it is a function rather
    than an inline dict: it is the one place that decides whether the seed reaches the
    sampler, and a test can call it with no GPU and no model. If `seed` ever stops
    appearing here, six candidates become one candidate measured six times.
    """
    return {"pipeline_type": args.ptype, "seed": args.seed}


def check_vram_headroom(free_bytes, total_bytes, min_free_gb):
    """ANDON: refuse to start a reconstruction that cannot fit.

    WHY THIS IS A GATE AND NOT A COMMENT. Twice in one session the rig's VRAM watchdog
    killed a job at ~31.6 GB of a 31.2 GB ceiling, and BOTH times the cause was a
    COLLISION rather than this run's own appetite: another GPU consumer was still resident
    (an Ollama model pinned `keep_alive: -1`; then ComfyUI still holding 26 GB after a
    plate edit). A watchdog kill arrives as a bare exit code with no output - it reads like
    a crash in this tool, and it cost a diagnosis both times.

    So the tool asks the one question that separates the two: is there room right now. A
    refusal here names the number and costs nothing; a kill costs the run, looks like a
    bug, and leaves a half-built tree. Reconstruction's own measured peak on this route is
    3.4 GB (E29), so the default floor is generous and still catches every collision seen.

    This does NOT raise the ceiling and does not free anything - freeing is the caller's
    policy, and CLAUDE.md measures that freeing buys no headroom anyway because ComfyUI
    stages to fill whatever it sees free. It only refuses to walk into a wall.
    """
    free_gb, total_gb = free_bytes / 1e9, total_bytes / 1e9
    if free_gb < min_free_gb:
        raise SystemExit(
            "ANDON: only %.1f GB of %.1f GB VRAM is free; this run wants at least %.1f GB.\n"
            "       Something else is holding the card. Free it and re-run - do NOT raise\n"
            "       the watchdog ceiling. Common holders on this rig: a resident ComfyUI\n"
            "       (it keeps models loaded after a job) and an Ollama model pinned with\n"
            "       keep_alive=-1." % (free_gb, total_gb, min_free_gb))
    print("[gate] VRAM %.1f GB free of %.1f GB (floor %.1f GB)"
          % (free_gb, total_gb, min_free_gb))
    return True


def check_seed_is_honoured(run_callable):
    """ANDON: the pipeline must actually take a `seed` parameter.

    A signature that lost it would make every Stage-A candidate identical while the
    filenames said otherwise. Raises - never asserts - because `python -O` and
    PYTHONOPTIMIZE=1 delete `assert` and this decides whether an expensive run proceeds
    (E21 Ruling 2 / E22 Ruling 9).
    """
    import inspect
    try:
        params = inspect.signature(run_callable).parameters
    except (TypeError, ValueError) as exc:            # pragma: no cover - defensive
        raise SystemExit("ANDON: cannot introspect pipe.run (%s) - refusing to run "
                         "blind, because an ignored seed yields identical candidates"
                         % exc)
    if "seed" not in params:
        raise SystemExit(
            "ANDON: pipe.run has no 'seed' parameter (found: %s). Every candidate this "
            "run produced would be the same mesh under different names."
            % ", ".join(sorted(params)))
    return True


def reconstruct(pipe, image, args):
    """The seam: hand the image and the seed to the pipeline and return the mesh.

    `pipe` is injected so a test can pass a spy and prove the seed traverses CLI ->
    run_kwargs -> pipe.run without loading a 4B model.
    """
    check_seed_is_honoured(pipe.run)
    return pipe.run(image, **run_kwargs(args))[0]


def sidecar(args, image_path, raw_v, raw_f, out_path, wall_s, peaks):
    """Everything needed to re-ask this exact question later. PIN_PER_STEP: a candidate
    with no recorded parameters is not a candidate, it is a file."""
    return {
        "tool": os.path.basename(__file__),
        "tool_sha256": sha256(os.path.abspath(__file__)),
        "image": image_path.replace(os.sep, "/"),
        "image_sha256": sha256(image_path),
        "seed": args.seed,
        "params": {k: getattr(args, k) for k in RECORDED},
        "recorded_defaults_unchanged": {k: getattr(args, k) == v
                                        for k, v in RECORDED.items()},
        "env": {"ATTN_BACKEND": os.environ.get("ATTN_BACKEND"),
                "SPARSE_ATTN_BACKEND": os.environ.get("SPARSE_ATTN_BACKEND"),
                "HF_HOME": os.environ.get("HF_HOME"),
                "python": sys.version.split()[0]},
        "raw_vertices": raw_v, "raw_faces": raw_f,
        "out": out_path.replace(os.sep, "/"),
        "out_bytes": os.path.getsize(out_path),
        "out_sha256": sha256(out_path),
        "uv_rasterizer": "open3d_embree",
        "nvdiffrast_used": False,
        "rembg_policy": getattr(args, "rembg_policy", "pre_matted_only"),
        "flip_v": bool(getattr(args, "flip_v", False)),
        "ao_baked": not bool(getattr(args, "no_ao", False)),
        "wall_seconds": round(wall_s, 1),
        "peak_gb": peaks,
    }


def dilate_uv_gutter(img_u8, valid_mask, max_dist=4):
    """Fill uncovered UV gutter texels via nearest-neighbor EDT dilation."""
    import numpy as np
    from scipy.ndimage import distance_transform_edt

    mask = np.asarray(valid_mask, dtype=bool)
    arr = np.asarray(img_u8).copy()
    if mask.all() or not mask.any():
        return arr
    dists, indices = distance_transform_edt(~mask, return_indices=True)
    fill = (~mask) & (dists <= float(max_dist))
    if np.any(fill):
        src_r = indices[0][fill]
        src_c = indices[1][fill]
        arr[fill] = arr[src_r, src_c]
    return arr


def _rasterize_uv_open3d(vertices_np, faces_np, uvs_np, texture_size, flip_v=False, row_chunk=256, normals_np=None):
    """Rasterize 2D UV triangles on CPU via Apache-2.0 Open3D Embree."""
    import numpy as np
    import open3d as o3d

    t0 = time.time()
    uv_verts_3d = np.column_stack([
        uvs_np[:, 0].astype(np.float32),
        uvs_np[:, 1].astype(np.float32),
        np.zeros(len(uvs_np), dtype=np.float32),
    ])
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(
        o3d.core.Tensor(uv_verts_3d, o3d.core.Dtype.Float32),
        o3d.core.Tensor(faces_np.astype(np.uint32), o3d.core.Dtype.UInt32),
    )

    size = int(texture_size)
    us = (np.arange(size, dtype=np.float32) + 0.5) / float(size)
    mask = np.zeros((size, size), dtype=bool)
    pos_chunks = []
    nrm_chunks = []
    row_chunks = []
    col_chunks = []
    invalid_id = o3d.t.geometry.RaycastingScene.INVALID_ID

    for y0 in range(0, size, row_chunk):
        y1 = min(size, y0 + row_chunk)
        ys = (np.arange(y0, y1, dtype=np.float32) + 0.5) / float(size)
        if flip_v:
            ys = 1.0 - ys
        grid_u, grid_v = np.meshgrid(us, ys)
        rays = np.empty((y1 - y0, size, 6), dtype=np.float32)
        rays[..., 0] = grid_u
        rays[..., 1] = grid_v
        rays[..., 2] = 1.0
        rays[..., 3] = 0.0
        rays[..., 4] = 0.0
        rays[..., 5] = -1.0
        ans = scene.cast_rays(o3d.core.Tensor(rays, o3d.core.Dtype.Float32))
        prim_ids = ans["primitive_ids"].numpy()
        prim_uvs = ans["primitive_uvs"].numpy()
        hit = prim_ids != invalid_id
        if not np.any(hit):
            continue
        hr, hc = np.nonzero(hit)
        pids = prim_ids[hr, hc].astype(np.int64)
        bu = prim_uvs[hr, hc, 0].astype(np.float32)
        bv = prim_uvs[hr, hc, 1].astype(np.float32)
        bw = 1.0 - bu - bv
        tris = faces_np[pids]
        interp = (
            bw[:, None] * vertices_np[tris[:, 0]]
            + bu[:, None] * vertices_np[tris[:, 1]]
            + bv[:, None] * vertices_np[tris[:, 2]]
        ).astype(np.float32)
        if normals_np is not None and len(normals_np) == len(vertices_np):
            fn = (
                bw[:, None] * normals_np[tris[:, 0]]
                + bu[:, None] * normals_np[tris[:, 1]]
                + bv[:, None] * normals_np[tris[:, 2]]
            ).astype(np.float32)
        else:
            v0 = vertices_np[tris[:, 0]]
            fn = np.cross(vertices_np[tris[:, 1]] - v0, vertices_np[tris[:, 2]] - v0).astype(np.float32)
        fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
        fn = np.where(fn_len > 1e-12, fn / np.maximum(fn_len, 1e-12), np.array([0.0, 0.0, 1.0], dtype=np.float32))
        mask[y0 + hr, hc] = True
        row_chunks.append((y0 + hr).astype(np.int32))
        col_chunks.append(hc.astype(np.int32))
        pos_chunks.append(interp)
        nrm_chunks.append(fn)

    if pos_chunks:
        valid_rows = np.concatenate(row_chunks)
        valid_cols = np.concatenate(col_chunks)
        valid_pos = np.concatenate(pos_chunks, axis=0)
        valid_nrm = np.concatenate(nrm_chunks, axis=0)
    else:
        valid_rows = np.zeros((0,), dtype=np.int32)
        valid_cols = np.zeros((0,), dtype=np.int32)
        valid_pos = np.zeros((0, 3), dtype=np.float32)
        valid_nrm = np.zeros((0, 3), dtype=np.float32)

    print(
        "[uv-rast] Open3D Embree %dx%d flip_v=%s: %d valid texels (%.1f%%) in %.1fs"
        % (size, size, flip_v, len(valid_pos), 100.0 * len(valid_pos) / float(size * size), time.time() - t0),
        flush=True,
    )
    return mask, valid_rows, valid_cols, valid_pos, valid_nrm


def bake_hemisphere_ao_open3d(vertices_np, faces_np, valid_pos, valid_nrm, n_rays=16, bias=1e-3, max_dist=0.12, chunk=131072):
    """Compute range-capped backface-ignoring hemisphere AO via Embree (double-wall safe)."""
    import numpy as np
    import open3d as o3d

    n_valid = len(valid_pos)
    if n_valid == 0:
        return np.zeros((0,), dtype=np.uint8)

    v_f32 = vertices_np.astype(np.float32)
    f_u32 = faces_np.astype(np.uint32)
    ext = v_f32.max(axis=0) - v_f32.min(axis=0)
    l_max = max(float(np.max(ext)), 1e-4)
    r_max = max(float(max_dist) * l_max, 1e-4)

    p0 = v_f32[f_u32[:, 0]]
    p1 = v_f32[f_u32[:, 1]]
    p2 = v_f32[f_u32[:, 2]]
    tri_nrm = np.cross(p1 - p0, p2 - p0)
    tri_nrm /= np.maximum(np.linalg.norm(tri_nrm, axis=1, keepdims=True), 1e-12)

    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(
        o3d.core.Tensor(v_f32, o3d.core.Dtype.Float32),
        o3d.core.Tensor(f_u32, o3d.core.Dtype.UInt32),
    )

    # Deterministic Fibonacci hemisphere directions in local tangent space (+Z normal).
    idx = np.arange(n_rays, dtype=np.float32) + 0.5
    phi = np.pi * (3.0 - np.sqrt(5.0)) * idx
    z_local = np.sqrt(idx / float(n_rays))
    r_local = np.sqrt(np.maximum(0.0, 1.0 - z_local * z_local))
    dirs_local = np.stack([r_local * np.cos(phi), r_local * np.sin(phi), z_local], axis=1)

    eff_bias = max(float(bias) * l_max, 1e-4)
    ao_out = np.ones((n_valid,), dtype=np.float32)
    inv_gid = int(o3d.t.geometry.RaycastingScene.INVALID_ID)
    for start in range(0, n_valid, chunk):
        end = min(n_valid, start + chunk)
        p = valid_pos[start:end]
        n = valid_nrm[start:end]
        up_ref = np.where(
            np.abs(n[:, 2:3]) < 0.9,
            np.array([[0.0, 0.0, 1.0]], dtype=np.float32),
            np.array([[1.0, 0.0, 0.0]], dtype=np.float32),
        )
        t1 = np.cross(up_ref, n)
        t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-12)
        t2 = np.cross(n, t1)
        occ = np.zeros((end - start,), dtype=np.float32)
        orig = p + n * eff_bias
        for ri in range(n_rays):
            dl = dirs_local[ri]
            d = dl[0] * t1 + dl[1] * t2 + dl[2] * n
            rays = np.concatenate([orig, d], axis=1).astype(np.float32)
            ans = scene.cast_rays(o3d.core.Tensor(rays, o3d.core.Dtype.Float32))
            t_hit = ans["t_hit"].numpy()
            prim_id = ans["primitive_ids"].numpy()
            hit_mask = (t_hit < r_max) & (prim_id != inv_gid) & (prim_id < len(tri_nrm))
            if np.any(hit_mask):
                hit_idx = np.flatnonzero(hit_mask)
                hn = tri_nrm[prim_id[hit_idx]]
                # Ignore backface hits inside double-walled TRELLIS shells (dot(ray, tri_nrm) > 0).
                front_hit = np.sum(d[hit_idx] * hn, axis=1) <= 0.0
                if np.any(front_hit):
                    fh_idx = hit_idx[front_hit]
                    ratio = t_hit[fh_idx] / r_max
                    occ[fh_idx] += np.maximum(0.0, 1.0 - ratio * ratio)
        ao_raw = 1.0 - (occ / float(n_rays))
        ao_out[start:end] = 0.25 + 0.75 * ao_raw

    return np.clip(ao_out * 255.0, 0.0, 255.0).astype(np.uint8)


def to_glb_licensefree(
    vertices,
    faces,
    attr_volume,
    coords,
    attr_layout,
    aabb,
    voxel_size,
    decimation_target=350000,
    texture_size=2048,
    remesh=True,
    remesh_band=1,
    remesh_project=0.0,
    flip_v=False,
    bake_ao=True,
    bvh_chunk=500000,
    save_highpoly=None,
    verbose=True,
):
    """Export textured PBR GLB using Open3D Embree without any barred dependency."""
    install_nvdiffrast_blocker()
    import cumesh
    import numpy as np
    import torch
    import trimesh
    import trimesh.visual
    from flex_gemm.ops.grid_sample import grid_sample_3d
    from PIL import Image

    aabb_t = torch.tensor(np.asarray(aabb), dtype=torch.float32, device=coords.device)
    voxel_size_list = [float(voxel_size)] * 3 if isinstance(voxel_size, (int, float)) else [float(x) for x in voxel_size]
    voxel_size_t = torch.tensor(voxel_size_list, dtype=torch.float32, device=coords.device)
    grid_size = ((aabb_t[1] - aabb_t[0]) / voxel_size_t).round().int()

    vertices = vertices.cuda()
    faces = faces.cuda()
    mesh = cumesh.CuMesh()
    mesh.init(vertices, faces)
    mesh.fill_holes(max_hole_perimeter=3e-2)
    vertices, faces = mesh.read()
    bvh = cumesh.cuBVH(vertices, faces)

    if not remesh:
        mesh.simplify(decimation_target * 3, verbose=verbose)
        mesh.remove_duplicate_faces()
        mesh.repair_non_manifold_edges()
        mesh.remove_small_connected_components(1e-5)
        mesh.fill_holes(max_hole_perimeter=3e-2)
        mesh.simplify(decimation_target, verbose=verbose)
        mesh.remove_duplicate_faces()
        mesh.repair_non_manifold_edges()
        mesh.remove_small_connected_components(1e-5)
        mesh.fill_holes(max_hole_perimeter=3e-2)
        mesh.unify_face_orientations()
    else:
        center = aabb_t.mean(dim=0)
        scale = (aabb_t[1] - aabb_t[0]).max().item()
        resolution = int(grid_size.max().item())
        mesh.init(
            *cumesh.remeshing.remesh_narrow_band_dc(
                vertices,
                faces,
                center=center,
                scale=(resolution + 3 * remesh_band) / resolution * scale,
                resolution=resolution,
                band=remesh_band,
                project_back=remesh_project,
                verbose=verbose,
                bvh=bvh,
            )
        )
        if save_highpoly:
            mesh.unify_face_orientations()
            mesh.compute_vertex_normals()
            hp_v_t, hp_f_t = mesh.read()
            hp_n_t = mesh.read_vertex_normals()
            hp_v = hp_v_t.detach().cpu().numpy().astype(np.float32)
            hp_f = hp_f_t.detach().cpu().numpy().astype(np.int64)
            hp_n = hp_n_t.detach().cpu().numpy().astype(np.float32)
            del hp_v_t, hp_f_t, hp_n_t
            hp_v_out = hp_v.copy()
            hp_n_out = hp_n.copy()
            hp_v_out[:, 1], hp_v_out[:, 2] = hp_v[:, 2], -hp_v[:, 1]
            hp_n_out[:, 1], hp_n_out[:, 2] = hp_n[:, 2], -hp_n[:, 1]
            hp_abs = os.path.abspath(save_highpoly)
            os.makedirs(os.path.dirname(hp_abs) or ".", exist_ok=True)
            hp_tm = trimesh.Trimesh(vertices=hp_v_out, faces=hp_f, vertex_normals=hp_n_out, process=False)
            hp_tm.export(hp_abs)
            print("[highpoly] %s (%d verts, %d faces)" % (hp_abs, len(hp_v_out), len(hp_f)), flush=True)
        mesh.simplify(decimation_target, verbose=verbose)
        mesh.unify_face_orientations()

    out_vertices, out_faces, out_uvs, out_vmaps = mesh.uv_unwrap(
        compute_charts_kwargs={
            "threshold_cone_half_angle_rad": float(np.radians(90.0)),
            "refine_iterations": 0,
            "global_iterations": 1,
            "smooth_strength": 1,
        },
        return_vmaps=True,
        verbose=verbose,
    )
    out_vertices = out_vertices.cuda()
    out_faces = out_faces.cuda()
    out_uvs = out_uvs.cuda()
    out_vmaps = out_vmaps.cuda()
    mesh.compute_vertex_normals()
    out_normals = mesh.read_vertex_normals()[out_vmaps]

    vertices_np = out_vertices.cpu().numpy().astype(np.float32)
    faces_np = out_faces.cpu().numpy().astype(np.int64)
    uvs_np = out_uvs.cpu().numpy().astype(np.float32)
    normals_np = out_normals.cpu().numpy().astype(np.float32)
    del out_vertices, out_faces, out_uvs, out_vmaps, out_normals, mesh
    torch.cuda.empty_cache()

    mask, valid_rows, valid_cols, valid_pos_cpu, valid_nrm_cpu = _rasterize_uv_open3d(
        vertices_np, faces_np, uvs_np, texture_size, flip_v=flip_v, normals_np=normals_np
    )

    n_valid = len(valid_pos_cpu)
    n_ch = int(attr_volume.shape[1])
    attrs_valid_cpu = np.zeros((n_valid, n_ch), dtype=np.float32)
    coords_cat = torch.cat([torch.zeros_like(coords[:, :1]), coords], dim=-1)
    grid_shape = torch.Size([1, n_ch, *grid_size.tolist()])

    for start in range(0, n_valid, bvh_chunk):
        end = min(n_valid, start + bvh_chunk)
        vp = torch.from_numpy(valid_pos_cpu[start:end]).cuda()
        _, face_id, uvw = bvh.unsigned_distance(vp, return_uvw=True)
        orig_tri_verts = vertices[faces[face_id.long()]]
        snapped = (orig_tri_verts * uvw.unsqueeze(-1)).sum(dim=1)
        sampled = grid_sample_3d(
            attr_volume,
            coords_cat,
            shape=grid_shape,
            grid=((snapped - aabb_t[0]) / voxel_size_t).reshape(1, -1, 3),
            mode="trilinear",
        )
        attrs_valid_cpu[start:end] = sampled.reshape(end - start, n_ch).detach().cpu().numpy()
        del vp, face_id, uvw, orig_tri_verts, snapped, sampled

    size = int(texture_size)
    attrs = np.zeros((size, size, n_ch), dtype=np.float32)
    if n_valid > 0:
        attrs[valid_rows, valid_cols] = attrs_valid_cpu

    base_color = np.clip(attrs[..., attr_layout["base_color"]] * 255.0, 0, 255).astype(np.uint8)
    metallic = np.clip(attrs[..., attr_layout["metallic"]] * 255.0, 0, 255).astype(np.uint8)
    roughness = np.clip(attrs[..., attr_layout["roughness"]] * 255.0, 0, 255).astype(np.uint8)
    alpha = np.clip(attrs[..., attr_layout["alpha"]] * 255.0, 0, 255).astype(np.uint8)

    if metallic.ndim == 2:
        metallic = metallic[..., None]
    if roughness.ndim == 2:
        roughness = roughness[..., None]
    if alpha.ndim == 2:
        alpha = alpha[..., None]

    ao_plane = np.full((size, size, 1), 255, dtype=np.uint8)
    if bake_ao and n_valid > 0:
        ao_vals = bake_hemisphere_ao_open3d(vertices_np, faces_np, valid_pos_cpu, valid_nrm_cpu, n_rays=16)
        ao_plane[valid_rows, valid_cols, 0] = ao_vals

    # 4-pixel EDT dilation eliminates dark mipmap seam cracks on albedo and ORM maps.
    rgba = dilate_uv_gutter(np.concatenate([base_color, alpha], axis=-1), mask, max_dist=4)
    orm = dilate_uv_gutter(np.concatenate([ao_plane, roughness, metallic], axis=-1), mask, max_dist=4)
    orm_img = Image.fromarray(orm)

    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.fromarray(rgba),
        baseColorFactor=np.array([255, 255, 255, 255], dtype=np.uint8),
        metallicRoughnessTexture=orm_img,
        occlusionTexture=orm_img,
        metallicFactor=1.0,
        roughnessFactor=1.0,
        alphaMode="OPAQUE",
        doubleSided=not remesh,
    )

    v_out = vertices_np.copy()
    n_out = normals_np.copy()
    uv_out = uvs_np.copy()
    v_out[:, 1], v_out[:, 2] = vertices_np[:, 2], -vertices_np[:, 1]
    n_out[:, 1], n_out[:, 2] = normals_np[:, 2], -normals_np[:, 1]
    uv_out[:, 1] = 1.0 - uv_out[:, 1]

    return trimesh.Trimesh(
        vertices=v_out,
        faces=faces_np,
        vertex_normals=n_out,
        process=False,
        visual=trimesh.visual.TextureVisuals(uv=uv_out, material=material),
    )


def build_argparser():
    ap = argparse.ArgumentParser(
        description="image -> 3D through TRELLIS.2 at a chosen seed; the recorded call "
                    "path with `seed=` added")
    ap.add_argument("--image", help="required unless --anchor supplies one")
    ap.add_argument("--out", required=True, help="output .glb; a sidecar .json lands beside it")
    ap.add_argument("--seed", type=int, default=RECORDED_SEED,
                    help="passed to pipe.run; %d is the library default every recorded "
                         "reconstruction in this repo ran at" % RECORDED_SEED)
    ap.add_argument("--ptype", default=RECORDED["ptype"],
                    help="TRELLIS.2 pipeline type (recorded default: %s)"
                         % RECORDED["ptype"])
    ap.add_argument("--decimation", type=int, default=RECORDED["decimation"],
                    help="target triangle count for mesh decimation (recorded default: %d)"
                         % RECORDED["decimation"])
    ap.add_argument("--texture", type=int, default=RECORDED["texture"],
                    help="square PBR texture resolution in pixels (recorded default: %d)"
                         % RECORDED["texture"])
    ap.add_argument("--remesh", type=int, choices=(0, 1), default=RECORDED["remesh"],
                    help="enable narrow-band dual-contouring remesh (1=on, 0=off; "
                         "recorded default: %d)" % RECORDED["remesh"])
    ap.add_argument("--remesh-project", dest="remesh_project", type=int,
                    default=RECORDED["remesh_project"],
                    help="project-back weight for narrow-band remeshing "
                         "(recorded default: %d)" % RECORDED["remesh_project"])
    ap.add_argument("--trellis-repo", default=_default_models_subpath("TRELLIS.2-repo"),
                    help="prepended to sys.path (defaults to $FACET_MODELS/TRELLIS.2-repo; "
                         "refuses with exit 4 REFUSED when unset or missing)")
    ap.add_argument("--hf-home",
                    default=os.environ.get("HF_HOME") or _default_models_subpath("hf-cache"),
                    help="Hugging Face cache directory (defaults to $HF_HOME or "
                         "$FACET_MODELS/hf-cache)")
    ap.add_argument("--anchor", choices=sorted(ANCHORS),
                    help="reproduce E29's recorded RAW counts for this input and refuse "
                         "on a mismatch; implies --image and --seed %d" % RECORDED_SEED)
    ap.add_argument("--flip-v", action="store_true",
                    help="flip V during Embree UV rasterization (default off; trimesh flips on export)")
    ap.add_argument("--no-ao", action="store_true",
                    help="skip 16-ray Embree hemisphere AO bake into ORM R channel")
    ap.add_argument("--save-highpoly", default=None,
                    help="optional path to save pre-decimation high-poly mesh_high .glb "
                         "before game-poly simplification")
    ap.add_argument("--rembg-policy", choices=REMBG_POLICIES,
                    default="pre_matted_only",
                    help="background-removal policy: pre_matted_only (default, requires "
                         "non-trivial RGBA matte and blocks briaai/RMBG-2.0), birefnet_mit "
                         "(pre-mattes via MIT BiRefNet and blocks briaai/RMBG-2.0), or "
                         "upstream_default")
    ap.add_argument("--birefnet-model", default=MIT_BIREFNET_MODEL,
                    help="Hugging Face model id for --rembg-policy birefnet_mit "
                         "(default: %s)" % MIT_BIREFNET_MODEL)
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing --out (refused by default)")
    ap.add_argument("--min-free-gb", type=float, default=8.0,
                    help="refuse to start below this much free VRAM; the measured peak on "
                         "this route is 3.4 GB, so this floor catches a COLLISION with "
                         "another GPU consumer rather than bounding this run")
    return ap


def resolve_input(args):
    """Decide which image this run reads, and REFUSE rather than pick.

    THIS FUNCTION EXISTS BECAUSE ITS FIRST VERSION WAS WRONG AND T71 CAUGHT IT. `--anchor`
    used to overwrite `args.image`, so `--anchor clay --image <anything-else>` silently
    read the recorded file and reported a passing anchor about an input the caller never
    named. A run that quietly measures a different object than the one on its command
    line is this repo's own recurring defect - *a number that reproduces exactly can
    still be measured against the wrong object* - and the fix is to refuse the ambiguity,
    not to resolve it.
    """
    if args.anchor and args.image:
        raise SystemExit(
            "ANDON: --anchor and --image are mutually exclusive. --anchor %s supplies "
            "its own recorded input (%s); passing both asks this run to measure one "
            "image and report about another."
            % (args.anchor, ANCHORS[args.anchor]["image"]))
    if args.anchor:
        return ANCHORS[args.anchor]["image"], RECORDED_SEED
    if not args.image:
        raise SystemExit("ANDON: one of --image or --anchor is required")
    return args.image, args.seed


def check_anchor_input(anchor, image_path):
    """ANDON: the anchor's input must still be the file whose numbers are recorded.

    Separated from main() so it is testable against a decoy with no model, no GPU and no
    subprocess - the leg that used to need one ran a 4B reconstruction to make its point.
    """
    if not os.path.isfile(image_path):
        raise SystemExit(
            "ANDON: anchor input missing - %s. Set FACET_ANCHOR_DIR or "
            "FACET_ASSETS to the recorded anchor directory, or pass --image "
            "explicitly." % image_path
        )
    got = sha256(image_path)
    want = ANCHORS[anchor]["sha256"]
    if got != want:
        raise SystemExit("ANDON: anchor input moved - %s\n       recorded %s\n"
                         "       actual   %s" % (image_path, want, got))
    return True


def check_model_env(args):
    """ANDON: refuse with exit 4 (REFUSED) when TRELLIS.2-repo is unset or absent."""
    if not args.trellis_repo:
        sys.stderr.write(
            "ANDON: --trellis-repo was not supplied and FACET_MODELS is unset; "
            "refusing with exit 4 (REFUSED). Set FACET_MODELS=/path/to/models or "
            "pass --trellis-repo DIR.\n"
        )
        raise SystemExit(4)
    if not os.path.isdir(args.trellis_repo):
        sys.stderr.write(
            "ANDON: --trellis-repo directory does not exist: %s. Set "
            "FACET_MODELS=/path/to/models or pass --trellis-repo DIR.\n"
            % args.trellis_repo
        )
        raise SystemExit(4)
    return True


def main(argv=None):
    args = build_argparser().parse_args(argv)
    args.image, args.seed = resolve_input(args)

    if not os.path.isfile(args.image):
        raise SystemExit("ANDON: --image does not exist: %s" % args.image)
    if os.path.exists(args.out) and not args.force:
        raise SystemExit("ANDON: --out already exists and --force was not given: %s\n"
                         "       a silently overwritten candidate is an unrecoverable "
                         "one; this arc's candidates are the record." % args.out)
    if args.anchor:
        check_anchor_input(args.anchor, args.image)
    check_model_env(args)

    from PIL import Image
    with Image.open(args.image) as _src_img:
        img = _src_img.copy()
    if args.rembg_policy == "pre_matted_only":
        validate_pre_matted_rgba(img)
    elif args.rembg_policy == "birefnet_mit":
        low_model = str(args.birefnet_model or "").lower()
        if "briaai" in low_model or "rmbg" in low_model:
            raise SystemExit(
                "ANDON: barred non-commercial rembg model requested (%s); "
                "use MIT %s" % (args.birefnet_model, MIT_BIREFNET_MODEL)
            )

    # Scripts must create their own output directories - two runs in this repo died here.
    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)

    # HEAVY IMPORTS LIVE HERE, NOT AT MODULE LEVEL. `restylize_views` imports cv2 at
    # module level and CI's pinned install never had it, so no test could reach any of
    # twelve tools until the first one tried (E23's fired CI gate). Everything above this
    # line is importable with no torch, no trellis2, no GPU - which is what lets T71 test
    # the seam.
    os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    os.environ.setdefault("ATTN_BACKEND", RECORDED_ATTN)
    if args.hf_home:
        os.environ.setdefault("HF_HOME", args.hf_home)
    if args.trellis_repo not in sys.path:
        sys.path.insert(0, args.trellis_repo)

    install_nvdiffrast_blocker()
    import torch
    from trellis2.pipelines import Trellis2ImageTo3DPipeline

    t0 = time.time()
    print("=== reconstruct: image=%s seed=%d ptype=%s remesh=%s decim=%d rembg=%s ==="
          % (args.image, args.seed, args.ptype, bool(args.remesh), args.decimation,
             args.rembg_policy),
          flush=True)

    if not torch.cuda.is_available():
        sys.stderr.write(
            "ANDON: CUDA is not available on this host; TRELLIS.2 reconstruction "
            "requires a CUDA GPU with active drivers. Check nvidia-smi and your "
            "PyTorch CUDA install.\n"
        )
        raise SystemExit(4)

    # Before the 4B model loads, and before anything expensive: is there room.
    check_vram_headroom(*torch.cuda.mem_get_info(), min_free_gb=args.min_free_gb)

    # The gate runs on the CLASS before the 4B model loads: fail fast and free.
    check_seed_is_honoured(Trellis2ImageTo3DPipeline.run)
    print("[gate] pipe.run accepts seed - candidates can differ", flush=True)

    if args.rembg_policy == "birefnet_mit":
        img = matte_image_birefnet_mit(img, model_name=args.birefnet_model)
    if args.rembg_policy in ("pre_matted_only", "birefnet_mit"):
        install_pre_matted_rembg_guard()

    pipe = Trellis2ImageTo3DPipeline.from_pretrained("microsoft/TRELLIS.2-4B")
    # Compatibility alias for transformers 5.27+ DINOv3ViTModel attribute rename.
    for attr_name in ("image_cond_model", "cond_model"):
        cond = getattr(pipe, attr_name, None)
        inner = getattr(cond, "model", cond) if cond is not None else None
        if inner is not None and not hasattr(inner, "rope_embeddings") and hasattr(inner, "rotary_emb"):
            inner.rope_embeddings = inner.rotary_emb
    pipe.cuda()
    print("[load] %ds | VRAM %.1f GB" % (time.time() - t0,
                                         torch.cuda.memory_allocated() / 1e9), flush=True)

    torch.cuda.reset_peak_memory_stats()
    t1 = time.time()
    mesh = reconstruct(pipe, img, args)
    torch.cuda.synchronize()
    gen_peak = torch.cuda.max_memory_allocated() / 1e9
    raw_v, raw_f = len(mesh.vertices), len(mesh.faces)
    print("[mesh] %ds | GEN PEAK %.1f GB | verts %d faces %d"
          % (time.time() - t1, gen_peak, raw_v, raw_f), flush=True)

    if args.anchor:
        a = ANCHORS[args.anchor]
        ok = (raw_v == a["raw_vertices"] and raw_f == a["raw_faces"])
        print("[anchor] recorded %d v / %d f   measured %d v / %d f   %s"
              % (a["raw_vertices"], a["raw_faces"], raw_v, raw_f,
                 "IDENTICAL" if ok else "DIFFER"), flush=True)
        if not ok:
            raise SystemExit(
                "ANDON: the anchor did not reproduce. E29 Ruling 5 measured pipe.run "
                "bit-identical across three runs of this input at this seed, so a "
                "difference here means this runner's call path is NOT the recorded one. "
                "Halt and report; do not adjust a parameter and re-run.")

    mesh.simplify(16777216)
    m_vertices = mesh.vertices.detach().clone()
    m_faces = mesh.faces.detach().clone()
    m_attrs = mesh.attrs.detach().clone()
    m_coords = mesh.coords.detach().clone()
    m_layout = dict(mesh.layout)
    m_voxel_size = mesh.voxel_size
    del mesh, pipe
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    t2 = time.time()
    glb = to_glb_licensefree(
        vertices=m_vertices, faces=m_faces, attr_volume=m_attrs,
        coords=m_coords, attr_layout=m_layout, voxel_size=m_voxel_size,
        aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
        decimation_target=args.decimation, texture_size=args.texture,
        remesh=bool(args.remesh), remesh_band=1, remesh_project=args.remesh_project,
        flip_v=bool(args.flip_v), bake_ao=not bool(args.no_ao),
        save_highpoly=args.save_highpoly,
        verbose=True)
    glb_peak = torch.cuda.max_memory_allocated() / 1e9
    out_abs = os.path.abspath(args.out)
    tmp_glb = None
    try:
        fd, tmp_glb = tempfile.mkstemp(prefix=".reconstruct_", suffix=".glb", dir=outdir)
        os.close(fd)
        glb.export(tmp_glb)
        os.replace(tmp_glb, out_abs)
    except BaseException:
        if tmp_glb and os.path.exists(tmp_glb):
            try:
                os.unlink(tmp_glb)
            except OSError:
                pass
        raise
    print("[GLB] %s (%.1f MB) | to_glb %ds | OVERALL PEAK %.1f GB | TOTAL %ds"
          % (args.out, os.path.getsize(args.out) / 1e6, time.time() - t2,
             max(gen_peak, glb_peak), time.time() - t0), flush=True)

    side = os.path.splitext(args.out)[0] + ".json"
    payload = sidecar(args, args.image, raw_v, raw_f, args.out, time.time() - t0,
                      {"gen": round(gen_peak, 1), "to_glb": round(glb_peak, 1)})
    side_abs = os.path.abspath(side)
    tmp_side = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=os.path.dirname(side_abs) or ".",
            prefix=".sidecar_",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_side = fh.name
            json.dump(payload, fh, indent=1)
            fh.write("\n")
            fh.flush()
        os.replace(tmp_side, side_abs)
    except BaseException:
        if tmp_side and os.path.exists(tmp_side):
            try:
                os.unlink(tmp_side)
            except OSError:
                pass
        raise
    print("[sidecar] %s" % side, flush=True)
    print("=== MESH RUN COMPLETE ===", flush=True)


if __name__ == "__main__":
    main()
