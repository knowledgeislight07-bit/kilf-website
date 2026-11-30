# /// script
# requires-python = ">=3.11"
# dependencies = ["svgelements>=1.9"]
# ///
"""Convert kit SVGs into Canva-native shape data.

Canva's insert_shape accepts only M/L/H/V/C/S/A/Z path commands, so every
quadratic segment (Q/T, as in TrueType glyph outlines) is raised to a cubic.
Each <path> stays a separate shape so its colour stays editable in Canva.

  uv run brand/tools/canva_paths.py brand/kit/mark-mihrab-color.svg [...] > out.json

Output: {file: {"viewBox": [x, y, w, h], "shapes": [{"fill", "d", "bbox"}]}}
with each shape's path translated so its own bbox starts at 0,0 (Canva places
shapes by top/left + width/height of their own viewBox).
"""
import json
import sys

from svgelements import SVG, Close, CubicBezier, Line, Move, Path, QuadraticBezier


def f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def to_cubic_d(path, dx, dy):
    out = []
    for seg in path:
        if isinstance(seg, Move):
            out.append(f"M{f(seg.end.x - dx)} {f(seg.end.y - dy)}")
        elif isinstance(seg, Line):
            out.append(f"L{f(seg.end.x - dx)} {f(seg.end.y - dy)}")
        elif isinstance(seg, QuadraticBezier):
            p0, c, p1 = seg.start, seg.control, seg.end
            c1 = (p0.x + 2 / 3 * (c.x - p0.x), p0.y + 2 / 3 * (c.y - p0.y))
            c2 = (p1.x + 2 / 3 * (c.x - p1.x), p1.y + 2 / 3 * (c.y - p1.y))
            out.append(f"C{f(c1[0] - dx)} {f(c1[1] - dy)} {f(c2[0] - dx)} {f(c2[1] - dy)} "
                       f"{f(p1.x - dx)} {f(p1.y - dy)}")
        elif isinstance(seg, CubicBezier):
            out.append(f"C{f(seg.control1.x - dx)} {f(seg.control1.y - dy)} "
                       f"{f(seg.control2.x - dx)} {f(seg.control2.y - dy)} "
                       f"{f(seg.end.x - dx)} {f(seg.end.y - dy)}")
        elif isinstance(seg, Close):
            out.append("Z")
        else:
            raise ValueError(f"unsupported segment {type(seg).__name__}")
    return "".join(out)


def convert(fn):
    svg = SVG.parse(fn, reify=True)
    vb = svg.viewbox
    shapes = []
    for el in svg.elements():
        if not isinstance(el, Path):
            continue
        x0, y0, x1, y1 = el.bbox()
        shapes.append({
            "fill": str(el.fill).lower() if el.fill is not None else None,
            # svgelements already maps coordinates through the viewBox, so this
            # bbox is in viewport units with the viewBox origin at 0,0
            "bbox": [round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)],
            "d": to_cubic_d(el, x0, y0),
        })
    return {"viewBox": [vb.x, vb.y, vb.width, vb.height], "shapes": shapes}


if __name__ == "__main__":
    json.dump({fn: convert(fn) for fn in sys.argv[1:]}, sys.stdout, indent=1)
