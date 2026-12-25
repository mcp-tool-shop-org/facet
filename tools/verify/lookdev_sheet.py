"""Reusable Blender 5.2+ 3x2 lookdev inspection sheet generator (zero top-level bpy).

Synthesizes a deterministic neutral-chromaticity Float32 studio HDRI in pure numpy
(no binary .exr blobs in the repository), probes the EEVEE engine enum dynamically
across Blender 4.x/5.x, removes glTF Icosphere/glTF_not_exported bone-shape helpers,
and composes a 1992x1458 3x2 inspection sheet combining:
  1. Neutral-HDRI PBR (3/4, EEVEE)
  2. Flat Albedo (Front, Workbench FLAT)
  3. Clay Geometry (3/4, Workbench STUDIO SINGLE)
  4. Posed / Mounted (PBR, EEVEE) or Back (Flat Albedo)
  5. Close-Up Detail (PBR, EEVEE)
  6. Concept Plate or Back (Neutral-HDRI PBR, EEVEE)

Pure ASCII; no bare assert statements for runtime gates.
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path


def synthesize_studio_hdri(width=256, height=128):
    """Return deterministic neutral 3-point + horizon equirectangular RGBA float32 dome."""
    import numpy as np

    w = int(width)
    h = int(height)
    if w < 16 or h < 8:
        raise SystemExit("ANDON: HDRI dimensions too small (%dx%d)" % (w, h))

    # Equirectangular unit directions: u in [0, 1) -> azimuth, v in [0, 1) -> elevation.
    us = (np.arange(w, dtype=np.float32) + 0.5) / float(w)
    vs = (np.arange(h, dtype=np.float32) + 0.5) / float(h)
    lon, lat = np.meshgrid(
        (us - 0.5) * (2.0 * math.pi),
        (vs - 0.5) * math.pi,
    )
    cos_lat = np.cos(lat)
    dx = cos_lat * np.sin(lon)
    dy = cos_lat * np.cos(lon)
    dz = np.sin(lat)

    # Neutral mid-light studio ambient (#7D8086 perceptual) so dark stone/chitin silhouettes and holes stand out.
    base = 0.34 + 0.16 * np.exp(-np.square(dz / 0.30)) + 0.12 * np.clip(dz, 0.0, 1.0)

    def _lobe(lx, ly, lz, power, strength):
        norm = math.sqrt(lx * lx + ly * ly + lz * lz)
        dot = np.clip(dx * (lx / norm) + dy * (ly / norm) + dz * (lz / norm), 0.0, 1.0)
        return strength * np.power(dot, power)

    key = _lobe(0.65, -0.55, 0.52, 18.0, 3.2)
    fill = _lobe(-0.72, -0.45, 0.35, 8.0, 1.1)
    rim = _lobe(-0.15, 0.90, 0.42, 22.0, 2.2)
    lum = np.clip(base + key + fill + rim, 0.05, 8.0).astype(np.float32)

    rgba = np.empty((h, w, 4), dtype=np.float32)
    rgba[..., 0] = lum
    rgba[..., 1] = lum
    rgba[..., 2] = lum
    rgba[..., 3] = 1.0
    return rgba


def resolve_eevee_engine(enum_keys):
    """Select EEVEE engine identifier across Blender 4.2-5.x naming changes."""
    keys = set(enum_keys)
    for candidate in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        if candidate in keys:
            return candidate
    raise SystemExit(
        "ANDON: no EEVEE render engine found in Blender enum %s" % sorted(keys)
    )


_UI_FONT_CANDIDATES = {
    False: (
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf",
        "DejaVuSans.ttf",
        "LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/consola.ttf",
    ),
    True: (
        "C:/Windows/Fonts/segoeuib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf",
        "DejaVuSans-Bold.ttf",
        "LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/consolab.ttf",
    ),
}


def _load_ui_font(image_font, size, bold=False):
    """Load a cross-platform sans/mono font while preserving requested size."""
    for candidate in _UI_FONT_CANDIDATES[bool(bold)]:
        try:
            return image_font.truetype(candidate, size)
        except OSError:
            continue
    try:
        return image_font.load_default(size=size)
    except TypeError:
        return image_font.load_default()


def compose_3x2_sheet(panels, out_sheet, title, subtitle="", cell=640):
    """Compose a 3x2 labeled PNG sheet using Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    if len(panels) != 6:
        raise SystemExit("ANDON: compose_3x2_sheet expects exactly 6 panels, got %d" % len(panels))

    pad = 18
    top_h = 68
    lbl_h = 28
    cols = 3
    rows = 2
    w = pad + cols * (cell + pad)
    h = top_h + pad + rows * (cell + lbl_h + pad)
    canvas = Image.new("RGB", (w, h), (22, 24, 28))
    draw = ImageDraw.Draw(canvas)
    font_title = _load_ui_font(ImageFont, 24, bold=False)
    font_sub = _load_ui_font(ImageFont, 15, bold=False)
    font_lbl = _load_ui_font(ImageFont, 14, bold=True)

    draw.text((pad, 10), str(title), fill=(242, 244, 248), font=font_title)
    draw.text((pad, 42), str(subtitle), fill=(170, 178, 190), font=font_sub)

    for idx, (label, img_path) in enumerate(panels):
        if not os.path.isfile(img_path):
            raise SystemExit("ANDON: missing panel image at %s" % img_path)
        r, c = divmod(idx, cols)
        x = pad + c * (cell + pad)
        y = top_h + pad + r * (cell + lbl_h + pad)
        draw.text((x + 4, y + 5), str(label), fill=(215, 222, 232), font=font_lbl)
        im = Image.open(img_path).convert("RGB")
        im.thumbnail((cell, cell), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (cell, cell), (36, 38, 44))
        ox = (cell - im.width) // 2
        oy = (cell - im.height) // 2
        tile.paste(im, (ox, oy))
        canvas.paste(tile, (x, y + lbl_h))

    out_path = Path(out_sheet)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return str(out_path), canvas.width, canvas.height


def _is_helper_object(name):
    return (
        name.startswith("Icosphere")
        or name.startswith("glTF_not_exported")
        or name.endswith("_COL")
        or "_COL_" in name
    )


def render_sheet_blender(args):
    """Render all panels inside Blender 5.2+ and write sheet_manifest.json."""
    import bpy
    from mathutils import Vector

    if not os.path.isfile(args.glb):
        raise SystemExit("ANDON: missing --glb file at %s" % args.glb)

    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)

    engine_prop = bpy.types.RenderSettings.bl_rna.properties["engine"]
    eevee_id = resolve_eevee_engine(engine_prop.enum_items.keys())
    hdri_rgba = synthesize_studio_hdri(256, 128)

    def clear_and_load(glb_path):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=glb_path)
        scene = bpy.context.scene
        for obj in list(scene.objects):
            if _is_helper_object(obj.name):
                bpy.data.objects.remove(obj, do_unlink=True)
        meshes = [o for o in scene.objects if o.type == "MESH"]
        if not meshes:
            raise SystemExit("ANDON: no mesh objects found in %s" % glb_path)
        lo = Vector((1e9, 1e9, 1e9))
        hi = Vector((-1e9, -1e9, -1e9))
        for obj in meshes:
            for corner in obj.bound_box:
                wc = obj.matrix_world @ Vector(corner)
                lo.x = min(lo.x, wc.x)
                lo.y = min(lo.y, wc.y)
                lo.z = min(lo.z, wc.z)
                hi.x = max(hi.x, wc.x)
                hi.y = max(hi.y, wc.y)
                hi.z = max(hi.z, wc.z)
        return scene, lo, hi, (lo + hi) * 0.5, hi - lo

    def configure_render(scene, mode):
        scene.render.resolution_x = int(args.res)
        scene.render.resolution_y = int(args.res)
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.view_settings.look = "None"
        scene.view_settings.exposure = 0.0
        world = bpy.data.worlds.new("StudioWorld")
        scene.world = world
        if mode == "pbr":
            scene.render.engine = eevee_id
            scene.view_settings.view_transform = "Standard"
            if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
                scene.eevee.taa_render_samples = 16
            if hasattr(scene, "eevee") and hasattr(scene.eevee, "use_gtao"):
                scene.eevee.use_gtao = True
            scene.render.film_transparent = False
            world.use_nodes = True
            nt = world.node_tree
            nt.nodes.clear()
            env_img = bpy.data.images.new(
                "StudioHDRI", width=256, height=128, alpha=True, float_buffer=True
            )
            env_img.colorspace_settings.name = "Linear Rec.709" if "Linear Rec.709" in [
                it.identifier for it in env_img.colorspace_settings.bl_rna.properties["name"].enum_items
            ] else "Non-Color"
            env_img.pixels.foreach_set(hdri_rgba.ravel())
            tex = nt.nodes.new("ShaderNodeTexEnvironment")
            tex.image = env_img
            bg = nt.nodes.new("ShaderNodeBackground")
            bg.inputs["Strength"].default_value = 1.0
            out = nt.nodes.new("ShaderNodeOutputWorld")
            nt.links.new(tex.outputs["Color"], bg.inputs["Color"])
            nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
        else:
            scene.render.engine = "BLENDER_WORKBENCH"
            scene.view_settings.view_transform = "Standard"
            world.use_nodes = False
            world.color = (0.26, 0.27, 0.30)
            sh = scene.display.shading
            sh.background_type = "WORLD"
            sh.show_object_outline = False
            sh.show_shadows = False
            if hasattr(sh, "show_backface_culling"):
                sh.show_backface_culling = False
            if mode == "clay":
                sh.light = "STUDIO"
                sh.studio_light = "Default"
                sh.color_type = "SINGLE"
                sh.single_color = (0.72, 0.70, 0.67)
                if hasattr(sh, "show_cavity"):
                    sh.show_cavity = True
            else:
                sh.light = "FLAT"
                sh.color_type = "TEXTURE"

    def render_views(glb_path, prefix, views):
        scene, lo, hi, center, size = clear_and_load(glb_path)
        dist = max(size.x, size.y, size.z, 1e-4) * 2.15
        out_items = []
        for name, yaw_deg, pitch_deg, d_scale, z_frac, mode in views:
            configure_render(scene, mode)
            tgt = Vector((center.x, center.y, lo.z + size.z * z_frac))
            cam_data = bpy.data.cameras.new("Cam")
            cam_data.lens = 50.0
            cam_data.clip_start = 0.01
            cam_data.clip_end = 100.0
            cam_obj = bpy.data.objects.new("Cam", cam_data)
            scene.collection.objects.link(cam_obj)
            yaw = math.radians(yaw_deg)
            pitch = math.radians(pitch_deg)
            dx = (dist * d_scale) * math.cos(pitch) * math.sin(yaw)
            dy = -(dist * d_scale) * math.cos(pitch) * math.cos(yaw)
            dz = (dist * d_scale) * math.sin(pitch)
            cam_obj.location = tgt + Vector((dx, dy, dz))
            cam_obj.rotation_euler = (tgt - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
            scene.camera = cam_obj
            out_png = str(work / ("%s_%s.png" % (prefix, name)))
            scene.render.filepath = out_png
            bpy.ops.render.render(write_still=True)
            bpy.data.objects.remove(cam_obj, do_unlink=True)
            out_items.append(out_png)
        return out_items

    base_views = [
        ("pbr_qtr", 34.0, 12.0, 1.0, 0.50, "pbr"),
        ("flat_front", 0.0, 4.0, 1.0, 0.50, "flat"),
        ("clay_qtr", 35.0, 14.0, 1.0, 0.50, "clay"),
        (
            "detail_pbr",
            float(args.detail_yaw_deg),
            float(args.detail_pitch_deg),
            float(args.detail_dist_scale),
            float(args.detail_z_frac),
            "pbr",
        ),
    ]
    if not (args.posed_glb and os.path.isfile(args.posed_glb)):
        base_views.append(("flat_back", 180.0, 8.0, 1.0, 0.50, "flat"))
    if not (args.concept and os.path.isfile(args.concept)):
        base_views.append(("pbr_back", 180.0, 10.0, 1.0, 0.50, "pbr"))

    rendered = render_views(args.glb, "base", base_views)
    pbr_qtr, flat_front, clay_qtr, detail_pbr = rendered[:4]
    if args.closeup_out:
        import shutil

        cp_out = Path(args.closeup_out)
        cp_out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(detail_pbr, cp_out)
    cursor = 4

    if args.posed_glb and os.path.isfile(args.posed_glb):
        posed_pbr = render_views(args.posed_glb, "posed", [("posed_pbr", 24.0, 10.0, 1.02, 0.50, "pbr")])[0]
        panel4 = ("Posed / Mounted (PBR)", posed_pbr)
    else:
        panel4 = ("Back (Flat Albedo)", rendered[cursor])
        cursor += 1

    if args.concept and os.path.isfile(args.concept):
        panel6 = ("Concept Plate", args.concept)
    else:
        panel6 = ("Back (Neutral-HDRI PBR)", rendered[cursor])

    panels = [
        ("Neutral-HDRI PBR (3/4)", pbr_qtr),
        ("Flat Albedo (Front)", flat_front),
        ("Clay Geometry (3/4)", clay_qtr),
        panel4,
        ("Close-Up Detail (PBR)", detail_pbr),
        panel6,
    ]

    manifest = {
        "title": args.title,
        "subtitle": args.subtitle,
        "out_sheet": args.out_sheet,
        "eevee_engine": eevee_id,
        "panels": panels,
    }
    manifest_path = work / "sheet_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    try:
        out_path, w, h = compose_3x2_sheet(
            panels, args.out_sheet, args.title, args.subtitle, cell=int(args.res)
        )
        print("LOOKDEV SHEET OK: %s (%dx%d, engine=%s)" % (out_path, w, h, eevee_id))
    except ImportError:
        print("LOOKDEV MANIFEST OK (Pillow absent in Blender): %s" % manifest_path)


def build_argparser():
    ap = argparse.ArgumentParser(
        description="Render a 3x2 Neutral-HDRI PBR + Flat + Clay inspection sheet."
    )
    ap.add_argument("--glb", default=None, help="Input GLB path")
    ap.add_argument("--out-sheet", default=None, help="Output composite PNG path")
    ap.add_argument("--title", default="Charter Worlds Lookdev Sheet")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--concept", default=None, help="Optional reference concept PNG")
    ap.add_argument("--posed-glb", default=None, help="Optional posed/mounted GLB")
    ap.add_argument("--work-dir", default=None, help="Scratch directory for panel PNGs")
    ap.add_argument("--res", type=int, default=640)
    ap.add_argument("--detail-z-frac", type=float, default=0.72)
    ap.add_argument("--detail-dist-scale", type=float, default=0.52)
    ap.add_argument("--detail-yaw-deg", type=float, default=18.0)
    ap.add_argument("--detail-pitch-deg", type=float, default=8.0)
    ap.add_argument("--closeup-out", default=None, help="Optional native 1:1 full-res close-up PNG path")
    ap.add_argument("--compose-manifest", default=None, help="Compose an existing manifest PNG via host Pillow")
    return ap


def main(argv=None):
    raw = list(sys.argv if argv is None else argv)
    if argv is None:
        if "--" in raw:
            raw = raw[raw.index("--") + 1 :]
        else:
            raw = raw[1:]
    ap = build_argparser()
    args = ap.parse_args(raw)
    if args.compose_manifest:
        data = json.loads(Path(args.compose_manifest).read_text(encoding="utf-8"))
        out_sheet = args.out_sheet or data["out_sheet"]
        out_path, w, h = compose_3x2_sheet(
            data["panels"], out_sheet, data["title"], data.get("subtitle", ""), cell=int(args.res)
        )
        print("LOOKDEV SHEET OK: %s (%dx%d)" % (out_path, w, h))
        return
    if not args.glb or not args.out_sheet:
        raise SystemExit("ANDON: --glb and --out-sheet are required unless --compose-manifest is set")
    if not os.path.isfile(args.glb):
        raise SystemExit("ANDON: missing --glb file at %s" % args.glb)
    if not args.work_dir:
        args.work_dir = str(Path(args.out_sheet).resolve().parent / (Path(args.out_sheet).stem + "_panels"))
    render_sheet_blender(args)


if __name__ == "__main__":
    main()
