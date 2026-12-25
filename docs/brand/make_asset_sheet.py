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

GROUND  = (19, 19, 24, 255)     # #131318 near-black, matches the org's dark landing pages
CARD    = (26, 26, 34, 255)     # #1a1a22 subtle inner quadrant lift for dark silhouettes
BORDER  = (39, 39, 50, 255)     # #272732 1 px card border
RULE    = (58, 58, 70, 255)
WORD    = (233, 233, 240, 255)
SUB     = (138, 138, 155, 255)
CAPTION = (156, 163, 175, 255)  # #9ca3af muted warm grey for quadrant captions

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


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=r"E:\AI\training",
                    help="parent of the export trees (default: %(default)s)")
    ap.add_argument("--size", type=int, default=1060,
                    help="square edge in px; brand minimum is 530 (default: %(default)s)")
    ap.add_argument("--out", default="docs/brand/four-accepted-assets.png")
    ap.add_argument("--font-bold", default=None,
                    help="override path to bold TrueType font for wordmark")
    ap.add_argument("--font-reg", default=None,
                    help="override path to regular TrueType font for subtitle")
    ap.add_argument("--no-wordmark", action="store_true")
    args = ap.parse_args()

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

    with open(out_path, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()[:16]
    print("wrote %s  %dx%d  sha256:%s" % (args.out, img.width, img.height, sha))
    print(json.dumps(prov, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
