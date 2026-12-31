---
title: Getting started
description: Install facet-mcp or @mcptoolshop/facet in seconds, check what you need on the machine, and learn the order the stages run in.
sidebar:
  order: 1
---

<div class="fa-backlink-row">
  <a class="fa-home-link" href="../../">← facet Home</a>
</div>

Every tool in facet is a script you invoke directly against explicit paths. Install the
published MCP servers and CLI first to query the decision record or measure assets, or
set up the full local repository checkout to run the pipeline stages yourself.

[Inspect a character in motion](../crossing/) before choosing a rig and a target scale.

## Install & Charter Worlds lanes (v0.14.1)

Install the published MCP servers and CLI directly from PyPI or npm:

```bash
pip install "facet-mcp[measure-full]"   # facet-mcp, facet-index, facet-measure
npx -y @mcptoolshop/facet               # zero-Python launcher
facet-measure --self-check --json       # confirm 8/8 Open3D tool readiness
facet-mcp --self-check --json           # confirm four-leg index certificate
```

Add both stdio servers to your MCP client configuration (`mcpServers`):

```json
{
  "mcpServers": {
    "facet-record": {
      "command": "npx",
      "args": ["-y", "@mcptoolshop/facet"],
      "env": { "FACET_INDEX_DB": "/path/to/facet/docs/index/facet.db" }
    },
    "facet-measure": {
      "command": "facet-measure"
    }
  }
}
```

For the local `$0.00` Charter Worlds pipeline (Blender `5.2.x / 5.3.x`, MIT `TRELLIS.2`,
and MIT `VAST-AI/UniRig` across `architecture_kit`, `environment_prop`/`foliage`,
`vehicle_ship`, `multi_limb_exotic`, `hero_face_hands`,
`wearable_modular`/`transparent_pbr`, and `pbr_lookdev`), see
[Props and rigs](../props-and-rigs/) and [Tool reference](../reference/).

## What you need

| Component | Requirement |
|---|---|
| **Python** | 3.11+, with `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch` |
| **Blender** | 5.x, reachable on `PATH` or by absolute path |
| **GPU** | developed against an RTX 5090; VRAM headroom matters more than raw speed |
| **ComfyUI** | local install, needed **only** for the inpainting brush stage |

Generation runs on metered cloud GPU; geometry and every measurement run locally.

**There are two interpreters here, and the split is deliberate.** The suite and the
served MCP tools run under the environment that carries the CI pins (3.12); the
reconstruction stage runs under a second one pinned to 3.10, because the TRELLIS wheels
it needs are built for it. Everything in this handbook that is not a reconstruction runs
under the first. A tool that fails to import on one is usually being asked from the other.

```bash
git clone https://github.com/mcp-tool-shop-org/facet
cd facet
# On Linux, install Open3D 0.20.0 headless runtime libraries first:
# sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1
uv sync --frozen --all-extras --dev
uv run --frozen --all-extras pytest -m "not artifacts"   # the 1584 hermetic tests CI reproduces.
```

The full suite is 1641 tests. The 57 it deselects are the *artifacts* tier — they replay
recorded trees that are not in git, so they pass locally and are skipped in CI by
design.

## The order the stages run in

Each stage exists for a measured reason, and
[the handbook's front page](/facet/handbook/) gives the reasoning for every one. This is
the sequence:

1. **Form-exaggerated clay concept.** Sculpt-like, exaggerated planes, zero surface noise — reconstructors misread painted grime as *geometry*.
2. **Image-to-3D reconstruction + styled twin.** Generate the styled twin from the same control so it anchors downstream colour and identity.
3. **Weld, then decimate.** glTF splits vertices at UV seams into per-triangle shells; merge by distance before collapse decimation or meshes tear.
4. **Allocate density where measured.** Spend polygons on form — a bust crop is a per-subject decision driven by head evidence, never universal.
5. **Cull unseen faces from the atlas, never the mesh.** Exclusion cuts interpolation without needing a perfect deletion gate forever.
6. **Generate twins from this mesh and project.** A twin inherits the silhouette of the mesh it was rendered from; never reuse twins across meshes.
7. **Brush holes outward from painted regions.** Spiral from anchored texels so strokes extend the character instead of inventing a new one.
8. **Finalize with surface-aware dilation.** Fill residual holes from the nearest painted texel *on the 3D surface*, never across atlas gutters.

## Before you trust any number you produce

Three habits, each of which this repo paid for:

<div class="fa-habit-grid">
  <div class="fa-habit-card">
    <h3>1. Flat light for textures, clay for geometry</h3>
    <p>A Workbench STUDIO render is not a texture readout — chalky facet mosaics are specular highlights on flat normals and vanish under <code>--flat</code>. Two debugging rounds were lost to this.</p>
  </div>
  <div class="fa-habit-card">
    <h3>2. Compare beside reference &amp; provenance at full size</h3>
    <p>The cheapest diagnostic is a <code>reference | asset | provenance | error</code> sheet, and it did not exist for the first seven experiments. Once built, the whole thesis read off one panel.</p>
  </div>
  <div class="fa-habit-card">
    <h3>3. Gate the failure mode, not the success mode</h3>
    <p>A gate written against the success mode passes broken artifacts confidently: a silhouette-IoU cull gate scored <code>1.00000</code> on a mesh with a hole clean through the torso.</p>
  </div>
</div>

## Reading the record

Every non-trivial change here ran as a numbered experiment, with its predictions written
before the measurement:

```text
spec written BEFORE the work  →  report written AFTER  →  advisor ruling LAST
```

Seventy-nine experiments are in
[docs/experiments](https://github.com/mcp-tool-shop-org/facet/tree/main/docs/experiments).
You do not have to read them linearly — the record is indexed:

```bash
python tools/facet_index.py build      # regenerate the SQLite + FTS5 index
python tools/facet_index.py verify     # four legs, all must pass
python tools/facet_index.py q "blade band"
python tools/facet_index.py claims     # staleness sweep over the current-state docs
```

`q` answers in roughly forty lines what reading the record takes six hundred to answer
(and the same indexed corpus is served over stdio MCP by `facet-mcp` — see
[Tool reference](../reference/)).
`verify` is the gate: byte-identical determinism across interpreters, counts against
independent greps, zero dangling pointers, and a seeded question set that grows with the
record.
