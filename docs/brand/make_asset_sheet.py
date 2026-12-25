#!/usr/bin/env python
"""Build the four-accepted-assets showcase sheet.

Not an illustration of what the route can do — the route's own output: the four
assets the Director accepted at Gate 1, each cut from the **exact silhouette**
its dense export ships beside it, composited onto a flat ground. So the sheet
makes the same claim the README makes — four subject classes, one route — and a
reader can check it against the record rather than take it on trust.

This is NOT the logo. The logo is the clay wordmark in the org's brand registry
(see README.md beside this file); the sheet's own wordmark is a leftover from
when it was a logo candidate, kept rather than tidied away.

Deterministic by construction: fixed source paths, fixed cameras, fixed layout,
no sampling and no randomness. Re-running it on the same export trees returns
the same bytes, which is the standard this repo holds its own artifacts to
("a recipe that does not reproduce its output is not a recipe").

    python docs/brand/make_asset_sheet.py --out docs/brand/four-accepted-assets.png
    python docs/brand/make_asset_sheet.py --preset social \\
        --from-composite docs/brand/four-accepted-assets.png \\
        --out social-card.png --manifest-out social-card.manifest.json
    python docs/brand/make_asset_sheet.py --check-stale social-card.manifest.json

The export trees live under E:\\AI\\training and are NOT in git — they are the
recorded artifacts of E04/E08/E12/E14. Point --root elsewhere if they move.
"""

import argparse
import hashlib
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# The four accepted assets, each with the camera the sheet uses and the ruling
# that accepted it. Cameras chosen for legibility at sheet scale, not for flattery.
SUBJECTS = [
    ("galleon",   "facet_next/E04_stroke/export/turnaround",  "y+030_e+00", "E04 Ruling 28"),
    ("dragon",    "facet_next/E13_stroke/export/turnaround",  "y+045_e+00", "E12 Ruling 28"),
    ("character", "facet_E08/ARMB/export/turnaround",         "y+030_e+00", "E08 Amendment 35"),
    ("longsword", "facet_next/E14_strokes/export/turnaround", "y+000_e+00", "E14 Ruling 32"),
]

LAYOUT_VERSION = "1.1.0"
SOCIAL_SIZE = (1200, 630)
WORDMARK_BAND_FRAC = 0.168

GROUND  = (19, 19, 24, 255)     # #131318 near-black, matches the org's dark landing pages
CARD    = (26, 26, 34, 255)     # #1a1a22 subtle inner quadrant lift for dark silhouettes
BORDER  = (39, 39, 50, 255)     # #272732 1 px card border
RULE    = (58, 58, 70, 255)
WORD    = (233, 233, 240, 255)
SUB     = (138, 138, 155, 255)
CAPTION = (156, 163, 175, 255)  # #9ca3af muted warm grey for quadrant captions
AMBER   = (245, 158, 11, 255)   # #f59e0b social-card accent
AMBER_LIGHT = (252, 211, 77, 255)
AMBER_DARK  = (180, 83, 9, 255)
TAGLINE = (196, 196, 212, 255)

BADGE_TAGS = {
    "galleon":   "E04",
    "dragon":    "E12",
    "character": "E08",
    "longsword": "E14",
}

LABELS = {
    "galleon":   "Galleon",
    "dragon":    "Dragon",
    "character": "Character (W3)",
    "longsword": "Longsword",
}

FONT_BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONT_REG_CANDIDATES = [
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def load_font(candidates, size, override=None):
    """Load the first available TrueType font, falling back to Pillow's default."""
    if override is not None:
        if not os.path.isfile(override):
            raise SystemExit("ANDON: font file not found: %s" % override)
        return ImageFont.truetype(override, size)
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    print(
        "[warn] no TrueType font found in candidates; falling back to Pillow's default "
        "bitmap font (pass --font-bold / --font-reg to override)",
        file=sys.stderr,
    )
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def cut(root, rel, yaw):
    """Cut one asset out of its render using the export's exact silhouette.

    Not a threshold and not a key: the dense export ships `silhouette.png` per
    camera, which is the raycast silhouette itself. Keying was retired here
    three times (E01, E08, the twins) and there is no reason to re-introduce it
    when geometry already answered the question.
    """
    root_real = os.path.realpath(root)
    if not os.path.isdir(root_real):
        raise SystemExit(
            "ANDON: export root directory not found: %s — the E04/E08/E12/E14 export "
            "trees are external non-git artifacts; pass --root <training-dir> pointing "
            "to them." % root_real
        )
    d = os.path.realpath(os.path.join(root_real, rel, "views", yaw))
    if os.path.commonpath([root_real, d]) != root_real:
        raise SystemExit("ANDON: subject path %s escapes --root %s" % (rel, root))
    if not os.path.isdir(d):
        raise SystemExit(
            "ANDON: subject export directory not found: %s — the E04/E08/E12/E14 export "
            "trees are external non-git artifacts; pass --root <training-dir> pointing "
            "to them." % d
        )
    asset_path = os.path.join(d, "asset.png")
    sil_path = os.path.join(d, "silhouette.png")
    for p in (asset_path, sil_path):
        if not os.path.isfile(p):
            raise SystemExit(
                "ANDON: missing export file %s — the E04/E08/E12/E14 export trees are "
                "external non-git artifacts; pass --root <training-dir> pointing to "
                "them." % p
            )
    asset = Image.open(asset_path).convert("RGB")
    sil = np.array(Image.open(sil_path).convert("L"))
    if sil.shape[:2] != (asset.height, asset.width):
        raise SystemExit("ANDON: silhouette %s does not match asset %s at %s"
                         % (sil.shape[:2], (asset.height, asset.width), d))
    out = Image.new("RGBA", asset.size)
    out.paste(asset, (0, 0))
    out.putalpha(Image.fromarray((sil > 127).astype(np.uint8) * 255))
    bb = out.getbbox()
    if bb is None:
        raise SystemExit("ANDON: silhouette at %s is empty — nothing to cut" % d)
    return out.crop(bb)


def fit(img, box):
    """Scale into `box` preserving aspect. Never upscales past 1:1."""
    w, h = img.size
    s = min(box[0] / w, box[1] / h, 1.0)
    if s < 1.0:
        img = img.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
    return img


def build(root, size, wordmark=True, font_bold=None, font_reg=None):
    W = H = size
    pad = int(size * 0.032)
    band = int(size * 0.168) if wordmark else 0
    cell = ((W - pad * 3) // 2, (H - band - pad * 3) // 2)
    inset = max(10, int(size * 0.014))
    cap_h = max(24, int(size * 0.030))
    radius = max(4, size // 130)

    canvas = Image.new("RGBA", (W, H), GROUND)
    d = ImageDraw.Draw(canvas)
    f_cap = load_font(FONT_REG_CANDIDATES, max(12, int(size * 0.017)), override=font_reg)
    f_cam = load_font(FONT_REG_CANDIDATES, max(10, int(size * 0.014)), override=font_reg)
    prov = []
    for i, (name, rel, yaw, ruling) in enumerate(SUBJECTS):
        qx = pad + (i % 2) * (cell[0] + pad)
        qy = pad + (i // 2) * (cell[1] + pad)
        d.rounded_rectangle(
            [(qx, qy), (qx + cell[0] - 1, qy + cell[1] - 1)],
            radius=radius,
            fill=CARD,
            outline=BORDER,
            width=1,
        )
        art_box = (cell[0] - inset * 2, cell[1] - inset * 2 - cap_h)
        tile = fit(cut(root, rel, yaw), art_box)
        cx = qx + inset + (art_box[0] - tile.width) // 2
        cy = qy + inset + (art_box[1] - tile.height) // 2
        canvas.alpha_composite(tile, (cx, cy))
        cap_y = qy + cell[1] - cap_h // 2 - max(1, size // 530)
        label = LABELS.get(name, name)
        d.text((qx + inset, cap_y), label, font=f_cap, fill=CAPTION, anchor="lm")
        d.text((qx + cell[0] - inset, cap_y), yaw, font=f_cam, fill=SUB, anchor="rm")
        prov.append({"subject": name, "camera": yaw, "tree": rel, "accepted_at": ruling})

    if wordmark:
        y0 = H - band
        d.line([(pad, y0), (W - pad, y0)], fill=RULE, width=max(1, size // 700))
        f1 = load_font(FONT_BOLD_CANDIDATES, int(size * 0.075), override=font_bold)
        f2 = load_font(FONT_REG_CANDIDATES, int(size * 0.032), override=font_reg)
        d.text((W // 2, y0 + int(band * 0.34)), "facet", font=f1, fill=WORD, anchor="mm")
        d.text((W // 2, y0 + int(band * 0.75)),
               "styled 2D concept  \u2192  textured 3D asset",
               font=f2, fill=SUB, anchor="mm")
    return canvas, prov


def _draw_facet_emblem(draw, cx, cy, r):
    """Draw a small geometric cut-facet emblem in amber tones."""
    top = (cx, cy - r)
    right = (cx + int(r * 0.92), cy)
    bottom = (cx, cy + r)
    left = (cx - int(r * 0.92), cy)
    inner_top = (cx, cy - int(r * 0.42))
    inner_right = (cx + int(r * 0.44), cy)
    inner_bottom = (cx, cy + int(r * 0.42))
    inner_left = (cx - int(r * 0.44), cy)
    draw.polygon([top, right, inner_right, inner_top], fill=AMBER_LIGHT)
    draw.polygon([top, inner_top, inner_left, left], fill=AMBER)
    draw.polygon([left, inner_left, inner_bottom, bottom], fill=AMBER_DARK)
    draw.polygon([right, bottom, inner_bottom, inner_right], fill=AMBER)
    draw.polygon([inner_top, inner_right, inner_bottom, inner_left], fill=AMBER_LIGHT)


def _sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _prov_list():
    return [
        {"subject": name, "camera": yaw, "tree": rel, "accepted_at": ruling}
        for name, rel, yaw, ruling in SUBJECTS
    ]


def build_social(root=None, from_composite=None, font_bold=None, font_reg=None):
    """Build the 1200x630 wide OpenGraph/social card layout."""
    W, H = SOCIAL_SIZE
    canvas = Image.new("RGBA", (W, H), GROUND)
    d = ImageDraw.Draw(canvas)

    # Top accent bar.
    d.rectangle([(0, 0), (W - 1, 4)], fill=AMBER)

    # Left branding column.
    lx = 56
    col_w = 438
    f_eye = load_font(FONT_BOLD_CANDIDATES, 13, override=font_bold)
    f_word = load_font(FONT_BOLD_CANDIDATES, 76, override=font_bold)
    f_tag = load_font(FONT_REG_CANDIDATES, 21, override=font_reg)
    f_sub = load_font(FONT_REG_CANDIDATES, 15, override=font_reg)
    f_badge = load_font(FONT_BOLD_CANDIDATES, 14, override=font_bold)
    f_badge_tag = load_font(FONT_REG_CANDIDATES, 12, override=font_reg)
    f_foot = load_font(FONT_REG_CANDIDATES, 13, override=font_reg)

    d.text((lx, 78), "LOCAL-FIRST 3D PIPELINE", font=f_eye, fill=AMBER, anchor="lm")

    # Amber emblem + white wordmark with amber period accent.
    _draw_facet_emblem(d, lx + 26, 150, 26)
    d.text((lx + 68, 148), "facet", font=f_word, fill=WORD, anchor="lm")
    w_box = d.textbbox((lx + 68, 148), "facet", font=f_word, anchor="lm")
    d.ellipse([(w_box[2] + 6, w_box[3] - 18), (w_box[2] + 18, w_box[3] - 6)], fill=AMBER)

    d.rounded_rectangle([(lx, 206), (lx + 64, 210)], radius=2, fill=AMBER)

    d.text(
        (lx, 246),
        "styled 2D concept  \u2192  textured 3D asset",
        font=f_tag,
        fill=TAGLINE,
        anchor="lm",
    )
    d.text(
        (lx, 282),
        "Four subject classes, one repeatable route.",
        font=f_sub,
        fill=SUB,
        anchor="lm",
    )

    d.line([(lx, 324), (lx + col_w, 324)], fill=RULE, width=1)

    # 2x2 subject badges.
    bw = (col_w - 14) // 2
    bh = 44
    for i, (name, _rel, _yaw, _ruling) in enumerate(SUBJECTS):
        bx = lx + (i % 2) * (bw + 14)
        by = 352 + (i // 2) * (bh + 14)
        d.rounded_rectangle(
            [(bx, by), (bx + bw - 1, by + bh - 1)],
            radius=9,
            fill=CARD,
            outline=BORDER,
            width=1,
        )
        d.ellipse([(bx + 14, by + bh // 2 - 4), (bx + 22, by + bh // 2 + 4)], fill=AMBER)
        d.text(
            (bx + 32, by + bh // 2),
            LABELS.get(name, name),
            font=f_badge,
            fill=WORD,
            anchor="lm",
        )
        d.text(
            (bx + bw - 14, by + bh // 2),
            BADGE_TAGS.get(name, ""),
            font=f_badge_tag,
            fill=SUB,
            anchor="rm",
        )

    d.text(
        (lx, 560),
        "facet-mcp  \u00b7  @mcptoolshop/facet  \u00b7  MIT",
        font=f_foot,
        fill=SUB,
        anchor="lm",
    )

    # Right framed 4-asset panel.
    px0, py0, px1, py1 = 532, 46, 1164, 584
    d.rounded_rectangle(
        [(px0, py0), (px1, py1)],
        radius=16,
        fill=CARD,
        outline=BORDER,
        width=1,
    )
    inner_pad = 14
    inner_box = (px1 - px0 - inner_pad * 2, py1 - py0 - inner_pad * 2)
    composite_sha = None
    if from_composite is not None:
        comp_path = os.path.abspath(from_composite)
        if not os.path.isfile(comp_path):
            raise SystemExit("ANDON: --from-composite file not found: %s" % from_composite)
        composite_sha = _sha256_file(comp_path)
        try:
            comp = Image.open(comp_path).convert("RGBA")
        except (OSError, ValueError) as exc:
            raise SystemExit("ANDON: could not open --from-composite %s: %s" % (from_composite, exc))
        # Crop the bottom wordmark band off square showcase sheets so the social
        # card does not display a duplicate wordmark on the right side.
        if abs(comp.width - comp.height) <= 2:
            grid_h = max(1, int(comp.height * (1.0 - WORDMARK_BAND_FRAC)))
            comp = comp.crop((0, 0, comp.width, grid_h))
        tile = fit(comp, inner_box)
        tx = px0 + inner_pad + (inner_box[0] - tile.width) // 2
        ty = py0 + inner_pad + (inner_box[1] - tile.height) // 2
        canvas.alpha_composite(tile, (tx, ty))
        prov = _prov_list()
    else:
        f_cap = load_font(FONT_REG_CANDIDATES, 13, override=font_reg)
        gap = 12
        cw = (inner_box[0] - gap) // 2
        ch = (inner_box[1] - gap) // 2
        prov = []
        for i, (name, rel, yaw, ruling) in enumerate(SUBJECTS):
            qx = px0 + inner_pad + (i % 2) * (cw + gap)
            qy = py0 + inner_pad + (i // 2) * (ch + gap)
            d.rounded_rectangle(
                [(qx, qy), (qx + cw - 1, qy + ch - 1)],
                radius=10,
                fill=GROUND,
                outline=BORDER,
                width=1,
            )
            art_box = (cw - 20, ch - 42)
            tile = fit(cut(root, rel, yaw), art_box)
            tx = qx + 10 + (art_box[0] - tile.width) // 2
            ty = qy + 8 + (art_box[1] - tile.height) // 2
            canvas.alpha_composite(tile, (tx, ty))
            d.text((qx + 12, qy + ch - 16), LABELS.get(name, name),
                   font=f_cap, fill=CAPTION, anchor="lm")
            prov.append({"subject": name, "camera": yaw, "tree": rel, "accepted_at": ruling})

    return canvas, prov, composite_sha


def _check_stale(manifest_path, generator_sha):
    """Compare committed manifest metadata against this generator without external trees."""
    mp = os.path.abspath(manifest_path)
    if not os.path.isfile(mp):
        sys.stderr.write("ANDON: manifest not found: %s\n" % manifest_path)
        return 1
    try:
        with open(mp, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        sys.stderr.write("ANDON: could not read manifest %s: %s\n" % (manifest_path, exc))
        return 1
    issues = []
    if data.get("layout_version") != LAYOUT_VERSION:
        issues.append(
            "layout_version %r != %r" % (data.get("layout_version"), LAYOUT_VERSION)
        )
    if data.get("generator_sha256") != generator_sha:
        issues.append(
            "generator_sha256 %s != %s"
            % (str(data.get("generator_sha256"))[:16], generator_sha[:16])
        )
    if issues:
        sys.stderr.write(
            "ANDON: manifest %s is stale (%s). Re-run make_asset_sheet.py and commit "
            "both the PNG and manifest.\n" % (manifest_path, "; ".join(issues))
        )
        return 1
    print("ok  %s  layout_version=%s  generator_sha256=%s"
          % (manifest_path, LAYOUT_VERSION, generator_sha[:16]))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=r"E:\AI\training",
                    help="parent of the export trees (default: %(default)s)")
    ap.add_argument("--preset", choices=("square", "social"), default="square",
                    help="layout preset: square (default) or social (1200x630)")
    ap.add_argument("--from-composite", default=None,
                    help="compose social card from an existing 4-asset composite PNG "
                         "instead of external export trees")
    ap.add_argument("--size", type=int, default=1060,
                    help="square edge in px for --preset square; brand minimum is 530 "
                         "(default: %(default)s)")
    ap.add_argument("--out", default="docs/brand/four-accepted-assets.png")
    ap.add_argument("--manifest-out", default=None,
                    help="optional path to write a JSON manifest sidecar")
    ap.add_argument("--check-stale", default=None,
                    help="check a manifest JSON against current generator SHA-256 and "
                         "layout_version without reading export trees")
    ap.add_argument("--font-bold", default=None,
                    help="override path to bold TrueType font for wordmark")
    ap.add_argument("--font-reg", default=None,
                    help="override path to regular TrueType font for subtitle")
    ap.add_argument("--no-wordmark", action="store_true")
    args = ap.parse_args()

    generator_sha = _sha256_file(os.path.abspath(__file__))

    if args.check_stale is not None:
        return _check_stale(args.check_stale, generator_sha)

    if args.from_composite is not None and args.preset != "social":
        raise SystemExit(
            "ANDON: --from-composite requires --preset social (got --preset %s)"
            % args.preset
        )

    composite_sha = None
    if args.preset == "social":
        img, prov, composite_sha = build_social(
            root=args.root,
            from_composite=args.from_composite,
            font_bold=args.font_bold,
            font_reg=args.font_reg,
        )
    else:
        if args.size < 530:
            raise SystemExit("ANDON: brand minimum is 530x530; asked for %d" % args.size)
        img, prov = build(
            args.root,
            args.size,
            wordmark=not args.no_wordmark,
            font_bold=args.font_bold,
            font_reg=args.font_reg,
        )

    out_path = os.path.abspath(args.out)
    if os.path.isdir(out_path):
        raise SystemExit(
            "ANDON: --out %s is a directory; pass an image file path (e.g. .png)."
            % args.out
        )
    try:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        img.convert("RGB").save(out_path)
    except (OSError, ValueError) as exc:
        raise SystemExit("ANDON: could not save output image to %s: %s" % (args.out, exc))

    full_sha = _sha256_file(out_path)
    sha = full_sha[:16]
    if args.manifest_out is not None:
        mp = os.path.abspath(args.manifest_out)
        manifest = {
            "schema": "facet-asset-sheet-manifest/1",
            "layout_version": LAYOUT_VERSION,
            "preset": args.preset,
            "width": img.width,
            "height": img.height,
            "size": "%dx%d" % (img.width, img.height),
            "out": os.path.basename(out_path),
            "output_sha256": full_sha,
            "generator_sha256": generator_sha,
            "source_mode": "composite" if args.from_composite is not None else "export_trees",
            "composite_sha256": composite_sha,
            "subjects": prov,
        }
        try:
            os.makedirs(os.path.dirname(mp) or ".", exist_ok=True)
            with open(mp, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(manifest, fh, indent=2)
                fh.write("\n")
        except OSError as exc:
            raise SystemExit("ANDON: could not write --manifest-out %s: %s" % (args.manifest_out, exc))

    print("wrote %s  %dx%d  sha256:%s" % (args.out, img.width, img.height, sha))
    print(json.dumps(prov, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
