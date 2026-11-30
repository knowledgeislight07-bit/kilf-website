# /// script
# requires-python = ">=3.11"
# dependencies = ["uharfbuzz>=0.40", "fonttools>=4.50", "skia-pathops>=0.8"]
# ///
"""Build the KILF logo kit into brand/kit/ from the approved concepts
(round 6: D1a (a) = mark-mihrab, D3b (a) = mark-niche).

  uv run brand/tools/kit.py

Everything is flat filled outlines: letters, the gold dot, the arch, the
gold arch line (stroked to an outline) and the Fraunces name. No fonts,
strokes, gradients or masks are left in the SVGs. SVGs go through svgo
(viewBox kept, ids/classes/data-* removed). Needs rsvg-convert, magick,
svgo on PATH.
"""
import math
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))
import pathops  # noqa: E402
import uharfbuzz as hb  # noqa: E402
from fontTools.pens.statisticsPen import StatisticsPen  # noqa: E402
from fontTools.pens.transformPen import TransformPen  # noqa: E402

from stack import (FONTS, GOLD, INK, INK_DEEP, PAPER, ARCH_LINE, _amiri_dot, _mix,  # noqa: E402
                   _arch_path, _half_arch, _minus, _op, _path, _poly, _xform, mihrab6,
                   niche6, path_d, union)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "kit")
PNG = os.path.join(KIT, "png")
FRAUNCES = f"{FONTS}/latin-ofl/fraunces/Fraunces[SOFT,WONK,opsz,wght].ttf"
WHITE = "#ffffff"
NAME_LINES = ("Knowledge Is Light", "Foundation")
# Fraunces as the site sets it (site.css: weight 500, high optical size,
# SOFT and WONK at their defaults)
NAME_AXES = {"wght": 500, "opsz": 96, "SOFT": 0, "WONK": 0}
# reversed mihrab: the niche one step lighter than the ink-deep ground
NICHE_ON_DARK = _mix(INK, PAPER, 0.08)


# ---------------------------------------------------------------- geometry

def _u(*paths):
    out = pathops.Path()
    pathops.union([p for p in paths if p is not None], out.getPen())
    return out


def _stroke_outline(path, width):
    """the outline of a stroked path, as a fill (no stroke left in the SVG)"""
    p = pathops.Path(path)
    p.stroke(width, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
    return _u(p)


def _area_centroid(path):
    sp = StatisticsPen()
    path.draw(sp)
    return sp.meanX, sp.meanY


def _translate(path, dx, dy):
    return _xform(path, (1, 0, 0, 1, dx, dy))


def _scale(path, k):
    return _xform(path, (k, 0, 0, k, 0, 0))


class Art:
    """Flat artwork: [(path, fill)], an optional background, and a margin
    (clear space) used for the tight viewBox."""

    def __init__(self, layers, margin, bg=None, centre=None, dot_h=None):
        self.layers, self.margin, self.bg = layers, margin, bg
        self.centre = centre          # optical centre (x, y) of the mark, if known
        self.dot_h = dot_h

    @property
    def bounds(self):
        return _u(*[p for p, _ in self.layers]).bounds

    def svg(self, frame=None):
        """frame=None: tight viewBox + margin. frame=(W, H, fraction):
        fixed canvas, the art scaled to fit `fraction` of it and centred."""
        x0, y0, x1, y1 = self.bounds
        if frame is None:
            m = self.margin
            vb = (x0 - m, y0 - m, x1 - x0 + 2 * m, y1 - y0 + 2 * m)
            body = "".join(f'<path fill="{f}" d="{path_d(p)}"/>' for p, f in self.layers)
            W, H = vb[2], vb[3]
        else:
            W, H, frac = frame
            k = min(W * frac / (x1 - x0), H * frac / (y1 - y0))
            tx = (W - (x1 - x0) * k) / 2 - x0 * k
            ty = (H - (y1 - y0) * k) / 2 - y0 * k
            body = "".join(f'<path fill="{f}" d="{path_d(_xform(p, (k, 0, 0, k, tx, ty)))}"/>'
                           for p, f in self.layers)
            vb = (0, 0, W, H)
        bg = (f'<rect x="{vb[0]:.2f}" y="{vb[1]:.2f}" width="{vb[2]:.2f}" height="{vb[3]:.2f}" '
              f'fill="{self.bg}"/>') if self.bg else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb[0]:.2f} {vb[1]:.2f} '
                f'{vb[2]:.2f} {vb[3]:.2f}" width="{vb[2]:.0f}" height="{vb[3]:.0f}">'
                f'{bg}{body}</svg>\n')


# ---------------------------------------------------------------- the marks

def mihrab_parts():
    """D1a (a) from round 6, taken apart into flat layers."""
    comp = mihrab6(nur="optical", ilm="bbox", kash=1300, tag="kit")
    letters = union([p for p in comp.pieces if p.role == "paper"])
    dot = union([p for p in comp.pieces if p.role == "dot"])
    arch = _arch_path(*comp.meta["arch"])
    line = _stroke_outline(_arch_path(*comp.meta["line"]), ARCH_LINE)
    return dict(letters=letters, dot=dot, arch=arch, line=line,
                centre=_area_centroid(arch), dot_h=dot.bounds[3] - dot.bounds[1])


def niche_silhouette(meta):
    """the region the niche's arch encloses (for its optical middle)"""
    ax, half, spring, apex, base = meta["axis"], meta["half"], meta["spring"], meta["apex"], meta["base"]
    right = _half_arch((ax + half, spring), (ax, apex), 48)
    left = _half_arch((ax - half, spring), (ax, apex), 48)
    pts = [(ax + half, base)] + right + left[::-1][1:] + [(ax - half, base)]
    return _poly(pts)


def niche_parts():
    """D3b (a) from round 6, taken apart into flat layers."""
    comp = niche6(nur="optical", kash=1250, tag="kit")
    ink = union([p for p in comp.pieces if p.role == "ink"])
    dot = union([p for p in comp.pieces if p.role == "dot"])
    return dict(ink=ink, dot=dot, centre=_area_centroid(niche_silhouette(comp.meta)),
                dot_h=dot.bounds[3] - dot.bounds[1])


def mihrab_variant(P, v):
    m = 2 * P["dot_h"]                      # clear space: twice the dot's height
    knock = _u(_minus(P["arch"], P["letters"], P["dot"]), P["line"])
    if v == "color":
        L = [(P["arch"], INK), (P["letters"], PAPER), (P["dot"], GOLD), (P["line"], GOLD)]
        return Art(L, m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "mono-ink":
        return Art([(knock, INK)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "mono-white":
        return Art([(knock, WHITE)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "reversed":
        # on ink-deep: the niche stays teal (one step lighter than the
        # ground), the letters cream, the gold line now carries the edge
        L = [(P["arch"], NICHE_ON_DARK), (P["letters"], PAPER), (P["dot"], GOLD), (P["line"], GOLD)]
        return Art(L, m, bg=INK_DEEP, centre=P["centre"], dot_h=P["dot_h"])
    raise KeyError(v)


def niche_variant(P, v):
    m = 2 * P["dot_h"]
    if v == "color":
        return Art([(P["ink"], INK), (P["dot"], GOLD)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "mono-ink":
        return Art([(_u(P["ink"], P["dot"]), INK)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "mono-white":
        return Art([(_u(P["ink"], P["dot"]), WHITE)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "reversed":
        return Art([(P["ink"], PAPER), (P["dot"], GOLD)], m, bg=INK_DEEP, centre=P["centre"],
                   dot_h=P["dot_h"])
    raise KeyError(v)


# ---------------------------------------------------------------- the name

def latin_line(text, size, axes=NAME_AXES):
    """one line of Fraunces as a path: left edge x=0, baseline y=0, y down"""
    blob = hb.Blob.from_file_path(FRAUNCES)
    font = hb.Font(hb.Face(blob))
    font.set_variations(axes)
    upem = font.face.upem
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})
    s = size / upem
    out = pathops.Path()
    pen = out.getPen()
    x = 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        font.draw_glyph_with_pen(info.codepoint, TransformPen(pen, (s, 0, 0, -s, (x + pos.x_offset) * s,
                                                                    -pos.y_offset * s)))
        x += pos.x_advance
    # cap height from 'H'
    hgid = font.get_nominal_glyph(ord("H"))
    cap = font.get_glyph_extents(hgid).y_bearing * s
    return _u(out), x * s, cap


def name_block(size, align="left", lines=NAME_LINES, leading=1.18):
    """the name as one path; (0, 0) = top-left of the first line's cap
    height. Returns (path, width, height) measured cap-top to last baseline."""
    parts, widths = [], []
    cap = None
    for i, t in enumerate(lines):
        p, w, cap = latin_line(t, size)
        parts.append((p, i * size * leading))
        widths.append(w)
    W = max(widths)
    out = []
    for (p, dy), w in zip(parts, widths):
        dx = 0 if align == "left" else (W - w) / 2
        out.append(_translate(p, dx, dy + cap))
    H = cap + (len(lines) - 1) * size * leading
    return _u(*out), W, H


def lockup(mark, kind, text_fill):
    """horizontal: name right of the mark, the name block's middle on the
    arch's optical middle. stacked: name centred under the mark."""
    x0, y0, x1, y1 = mark.bounds
    mh = y1 - y0
    layers = list(mark.layers)
    if kind == "horizontal":
        size = 0.14 * mh
        block, bw, bh = name_block(size, "left")
        gap = 0.15 * mh
        cy = mark.centre[1]
        layers.append((_translate(block, x1 + gap, cy - bh / 2), text_fill))
    else:
        size = 0.092 * mh
        block, bw, bh = name_block(size, "centre")
        gap = 0.09 * mh
        cx = (x0 + x1) / 2
        layers.append((_translate(block, cx - bw / 2, y1 + gap), text_fill))
    return Art(layers, mark.margin, bg=mark.bg, centre=mark.centre, dot_h=mark.dot_h)


# ---------------------------------------------------------------- icons

def icon_simple(P, size=512, fill_frac=0.92, dot_scale=None):
    """the arch alone with the gold dot on its axis: what survives 16-32 px"""
    ax, ay, aw, ah = 0, 0, 400, 500
    arch = _arch_path(ax, ay, aw, ah)
    dot = _amiri_dot()
    b = dot.bounds
    dh = b[3] - b[1]
    k = (dot_scale or 0.2) * ah / dh
    dot = _xform(dot, (k, 0, 0, -k, -(b[0] + b[2]) / 2 * k + aw / 2, (b[1] + b[3]) / 2 * k + 0.56 * ah))
    return Art([(arch, INK), (dot, GOLD)], 0)


def svg_to_png(svg, png, w=None, h=None, bg=None):
    cmd = ["rsvg-convert"]
    if w:
        cmd += ["-w", str(w)]
    if h:
        cmd += ["-h", str(h)]
    if bg:
        cmd += ["-b", bg]
    subprocess.run(cmd + [svg, "-o", png], check=True)


# ---------------------------------------------------------------- output

SVGO_CONFIG = """export default {
  multipass: true,
  floatPrecision: 2,
  plugins: [
    { name: 'preset-default', params: { overrides: { removeViewBox: false } } },
    'removeDimensions',
    { name: 'removeAttrs', params: { attrs: '(id|class|data-.*)' } },
  ],
};
"""


def write_svg(name, svg_text, tmpdir):
    raw = os.path.join(tmpdir, name + ".raw.svg")
    out = os.path.join(KIT, name + ".svg")
    with open(raw, "w") as f:
        f.write(svg_text)
    cfg = os.path.join(tmpdir, "svgo.config.mjs")
    if not os.path.exists(cfg):
        with open(cfg, "w") as f:
            f.write(SVGO_CONFIG)
    subprocess.run(["svgo", "--config", cfg, "-q", raw, "-o", out], check=True)
    return out


def main():
    # clear previous outputs, but keep hand-written files (README.md)
    if os.path.isdir(PNG):
        shutil.rmtree(PNG)
    os.makedirs(PNG)
    for f in os.listdir(KIT):
        if f.endswith((".svg", ".png", ".ico")):
            os.remove(os.path.join(KIT, f))
    tmp = tempfile.mkdtemp()
    M, N = mihrab_parts(), niche_parts()
    marks = {}
    for v in ("color", "mono-ink", "mono-white", "reversed"):
        marks[f"mark-mihrab-{v}"] = mihrab_variant(M, v)
        marks[f"mark-niche-{v}"] = niche_variant(N, v)
    fills = {"color": INK, "mono-ink": INK, "mono-white": WHITE}
    lockups = {}
    for fam, P, fn in (("mihrab", M, mihrab_variant), ("niche", N, niche_variant)):
        for kind in ("horizontal", "stacked"):
            for v, tf in fills.items():
                lockups[f"lockup-{fam}-{kind}-{v}"] = lockup(fn(P, v), kind, tf)
    svgs = {}
    for name, art in {**marks, **lockups}.items():
        svgs[name] = write_svg(name, art.svg(), tmp)
        for w in (512, 1024, 2048):
            svg_to_png(svgs[name], os.path.join(PNG, f"{name}-{w}.png"), w=w)
        print("wrote", name)
    build_icons(M, tmp)
    build_og(lockups["lockup-mihrab-horizontal-color"], tmp)
    build_preview(svgs, tmp)
    shutil.rmtree(tmp)


def build_icons(M, tmp):
    # favicon: the arch + gold dot (letters don't survive 16-32 px; tested)
    fav = icon_simple(M)
    fsvg = write_svg("favicon", fav.svg(frame=(512, 512, 0.94)), tmp)
    sizes = []
    for z in (16, 32, 48):
        p = os.path.join(tmp, f"fav{z}.png")
        svg_to_png(fsvg, p, w=z, h=z)
        sizes.append(p)
    subprocess.run(["magick", *sizes, os.path.join(KIT, "favicon.ico")], check=True)
    # app icons: the full colour mark (letters read from ~150 px up) on paper
    full = mihrab_variant(M, "color")
    full.bg = PAPER
    for name, z, frac in (("apple-touch-icon", 180, 0.80), ("icon-192", 192, 0.80),
                          ("icon-512", 512, 0.80), ("icon-maskable-512", 512, 0.58)):
        s = os.path.join(tmp, name + ".svg")
        with open(s, "w") as f:
            f.write(full.svg(frame=(z, z, frac)).replace(
                "<path", f'<rect width="{z}" height="{z}" fill="{PAPER}"/><path', 1))
        svg_to_png(s, os.path.join(KIT, name + ".png"), w=z, h=z, bg=PAPER)
    print("wrote icons")


def build_og(lk, tmp):
    art = Art(lk.layers, 0)
    s = os.path.join(tmp, "og.svg")
    with open(s, "w") as f:
        f.write(art.svg(frame=(1200, 630, 0.62)).replace(
            "<path", f'<rect width="1200" height="630" fill="{PAPER}"/><path', 1))
    svg_to_png(s, os.path.join(KIT, "og-image.png"), w=1200, h=630, bg=PAPER)
    print("wrote og-image.png")


def build_preview(svgs, tmp):
    """one board: marks and lockups on light and dark, plus the icons"""
    def tile(name, h, bg):
        p = os.path.join(tmp, f"pv-{name}-{h}.png")
        svg_to_png(svgs[name], p, h=h)
        out = os.path.join(tmp, f"pt-{name}-{h}.png")
        subprocess.run(["magick", p, "-background", bg, "-gravity", "center", "-extent",
                        f"%[fx:w+80]x{h + 80}", "-flatten", out], check=True)
        return out

    def row(names, h, bgfn):
        tiles = [tile(n, h, bgfn(n)) for n in names]
        out = os.path.join(tmp, f"row-{len(os.listdir(tmp))}.png")
        subprocess.run(["magick", *tiles, "-bordercolor", "#d8d4cb", "-border", "8",
                        "-background", "#d8d4cb", "-gravity", "center", "+append", out], check=True)
        return out
    dark = lambda n: INK_DEEP if ("white" in n or "reversed" in n) else PAPER   # noqa: E731
    rows = [
        row([f"mark-mihrab-{v}" for v in ("color", "mono-ink", "mono-white", "reversed")], 340, dark),
        row([f"mark-niche-{v}" for v in ("color", "mono-ink", "mono-white", "reversed")], 340, dark),
        row([f"lockup-mihrab-horizontal-{v}" for v in ("color", "mono-white")], 220, dark),
        row([f"lockup-niche-horizontal-{v}" for v in ("color", "mono-white")], 220, dark),
        row([f"lockup-mihrab-stacked-{v}" for v in ("color", "mono-ink", "mono-white")]
            + [f"lockup-niche-stacked-{v}" for v in ("color", "mono-white")], 360, dark),
    ]
    # icons at actual size on light and dark, plus the app icons
    icons = []
    for z in (16, 32, 48):
        for bg in (PAPER, INK_DEEP):
            p = os.path.join(tmp, f"fav{z}.png")
            o = os.path.join(tmp, f"ico{z}{bg[1:]}.png")
            subprocess.run(["magick", p, "-background", bg, "-gravity", "center", "-extent", "96x96",
                            "-flatten", o], check=True)
            icons.append(o)
    for n in ("apple-touch-icon", "icon-192", "icon-maskable-512"):
        o = os.path.join(tmp, f"app-{n}.png")
        subprocess.run(["magick", os.path.join(KIT, n + ".png"), "-resize", "180x180", o], check=True)
        icons.append(o)
    og = os.path.join(tmp, "og-small.png")
    subprocess.run(["magick", os.path.join(KIT, "og-image.png"), "-resize", "x180", og], check=True)
    icons.append(og)
    irow = os.path.join(tmp, "row-icons.png")
    subprocess.run(["magick", *icons, "-bordercolor", "#d8d4cb", "-border", "8",
                    "-background", "#d8d4cb", "-gravity", "center", "+append", irow], check=True)
    rows.append(irow)
    subprocess.run(["magick", *rows, "-background", "#d8d4cb", "-gravity", "west",
                    "-append", "-bordercolor", "#d8d4cb", "-border", "24",
                    os.path.join(KIT, "preview.png")], check=True)
    print("wrote preview.png")


if __name__ == "__main__":
    main()
