# /// script
# requires-python = ">=3.11"
# dependencies = ["uharfbuzz>=0.40", "fonttools>=4.50"]
# ///
"""Shape Arabic text with HarfBuzz and emit each glyph as an SVG path.

Usage:
  uv run brand/tools/shape.py FONT "العلم نور" [--wght 700] [--size 200]
         [--features "-liga,+salt"] [--json out.json] [--svg out.svg]

Every glyph becomes its own <path id="g{i}-{glyphname}"> so individual
letters can be moved, recoloured or redrawn later. Coordinates are in px
at --size, y pointing down, baseline at y=0, origin at the left edge.
"""
import argparse
import json
import sys

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


def shape(font_path, text, size, wght=None, features=None, edit=None, variations=None):
    """edit(i, glyphname, x, y) -> (x, y) lets callers reshape outlines,
    e.g. stretch a stem by moving every point above some y upward."""
    blob = hb.Blob.from_file_path(font_path)
    face = hb.Face(blob)
    font = hb.Font(face)
    axes = dict(variations or {})
    if wght is not None:
        axes["wght"] = wght
    if axes:
        font.set_variations(axes)
    upem = face.upem
    scale = size / upem

    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    feats = {}
    for f in (features or "").split(","):
        f = f.strip()
        if f:
            feats[f[1:]] = f[0] == "+"
    hb.shape(font, buf, feats)

    names = TTFont(font_path, lazy=True).getGlyphOrder()
    glyphs, pen_x = [], 0
    for i, (info, pos) in enumerate(zip(buf.glyph_infos, buf.glyph_positions)):
        x = (pen_x + pos.x_offset) * scale
        y = -pos.y_offset * scale
        svgpen = SVGPathPen(None, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
        # font units (y up) -> px (y down), placed at the pen position
        rec = RecordingPen()
        font.draw_glyph_with_pen(info.codepoint, TransformPen(rec, (scale, 0, 0, -scale, x, y)))
        if edit:
            name = names[info.codepoint]
            rec.value = [(op, tuple(edit(i, name, *p) for p in args)) for op, args in rec.value]
        rec.replay(svgpen)
        bp = BoundsPen(None)
        rec.replay(bp)
        # on-curve points: handy for finding stem tops, tails, dot centres
        pts = [tuple(round(v, 2) for v in args[-1]) for op, args in rec.value if args]
        glyphs.append({
            "i": i, "gid": info.codepoint, "name": names[info.codepoint],
            "cluster": info.cluster, "char": text[info.cluster],
            "x": round(x, 2), "y": round(y, 2),
            "advance": round(pos.x_advance * scale, 2),
            "d": svgpen.getCommands(),
            "bbox": [round(v, 2) for v in bp.bounds] if bp.bounds else None,
            "pts": pts,
        })
        pen_x += pos.x_advance
    ext = font.get_font_extents("ltr")
    return {
        "font": font_path, "text": text, "size": size, "wght": wght,
        "width": round(pen_x * scale, 2),
        "ascender": round(ext.ascender * scale, 2),
        "descender": round(ext.descender * scale, 2),
        "glyphs": glyphs,
    }


def to_svg(data, pad=20):
    w = data["width"] + 2 * pad
    top = data["ascender"] + pad
    h = data["ascender"] - data["descender"] + 2 * pad
    paths = "\n".join(
        f'  <path id="g{g["i"]}-{g["name"]}" data-char="{g["char"]}" d="{g["d"]}"/>'
        for g in data["glyphs"] if g["d"]
    )
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}">\n'
            f'<g transform="translate({pad} {top:.2f})">\n{paths}\n</g>\n</svg>\n')


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("font")
    ap.add_argument("text")
    ap.add_argument("--size", type=float, default=200)
    ap.add_argument("--wght", type=float)
    ap.add_argument("--features")
    ap.add_argument("--json")
    ap.add_argument("--svg")
    a = ap.parse_args()
    data = shape(a.font, a.text, a.size, a.wght, a.features)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    if a.svg:
        with open(a.svg, "w") as f:
            f.write(to_svg(data))
    if not (a.json or a.svg):
        for g in data["glyphs"]:
            print(g["i"], g["name"], g["char"], g["x"], g["advance"], sep="\t", file=sys.stderr)
        sys.stdout.write(to_svg(data))
