# /// script
# requires-python = ">=3.11"
# dependencies = ["uharfbuzz>=0.40", "fonttools>=4.50", "skia-pathops>=0.8"]
# ///
"""Build the KILF logo kit into brand/kit/ from the chosen logo, the mihrab
mark (chosen by the family on 2026-12-14).

  uv run brand/tools/kit.py

Everything is flat filled outlines: letters, the dot of nun (the letters'
cream), the arch, the gold arch line (stroked to an outline), the gold moon,
the soft-gold stars and the Andada Pro name. No fonts, strokes, gradients or
masks are left in the SVGs. SVGs go through svgo (viewBox kept,
ids/classes/data-* removed). Needs rsvg-convert, magick, svgo on PATH.

Brand colours come from brand/tokens.json.
"""
import json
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

from stack import (FONTS, ARCH_LINE, _arch_path, _minus, _poly, _xform, mihrab6,  # noqa: E402
                   path_d, union)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "kit")
PNG = os.path.join(KIT, "png")
# the site's heading serif (brand/tokens.json "serif"); from Google Fonts, OFL
NAME_FONT = f"{FONTS}/latin-ofl/andadapro/AndadaPro[wght].ttf"
WHITE = "#ffffff"

# brand colours: brand/tokens.json is the single source (stack.py's own
# constants are not used)
with open(os.path.join(ROOT, "tokens.json")) as _f:
    _T = json.load(_f)["tokens"]
INK, INK_DEEP, GOLD, GOLD_SOFT, PAPER = (_T[k]["value"] for k in
                                         ("ink", "ink-deep", "gold", "gold-soft", "paper"))
NAME_LINES = ("Knowledge Is Light", "Foundation")
# Andada Pro as the site sets its headings (site.css: weight 500)
NAME_AXES = {"wght": 500}
# reversed mihrab: the niche one step lighter than the ink-deep ground
# (ink mixed 8% towards paper; the value is kept in tokens.json)
NICHE_ON_DARK = _T["niche-on-dark"]["value"]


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


def _crescent(cx, cy, R, off=0.42, rin=0.86, ang=-35):
    """outer disc minus a shifted inner disc; the opening faces `ang` degrees"""
    a = math.radians(ang)
    ix, iy, r = cx + off * R * math.cos(a), cy + off * R * math.sin(a), rin * R
    pts = []
    for i in range(720):
        t = 2 * math.pi * i / 720
        x, y = cx + R * math.cos(t), cy + R * math.sin(t)
        if (x - ix) ** 2 + (y - iy) ** 2 > r * r:
            pts.append((t, x, y))
    ts = [p[0] for p in pts]
    gaps = [(ts[(i + 1) % len(ts)] - ts[i]) % (2 * math.pi) for i in range(len(ts))]
    k = max(range(len(gaps)), key=lambda i: gaps[i])
    outer = [(x, y) for _, x, y in pts[k + 1:] + pts[:k + 1]]
    (x0, y0), (x1, y1) = outer[0], outer[-1]
    t0, t1 = math.atan2(y0 - iy, x0 - ix), math.atan2(y1 - iy, x1 - ix)
    inner = []
    for sgn in (1, -1):
        span = (sgn * (t0 - t1)) % (2 * math.pi)
        cand = [(ix + r * math.cos(t1 + sgn * span * j / 200),
                 iy + r * math.sin(t1 + sgn * span * j / 200)) for j in range(201)]
        if (cand[100][0] - cx) ** 2 + (cand[100][1] - cy) ** 2 <= R * R:
            inner = cand
            break
    return _poly(outer + inner)


def _soft_star(cx, cy, R, n=5, ratio=0.46, rot=-90):
    """5-point star with rounded corners, as one filled outline: the polygon
    at radius R - w/2, stroked with width w (round joins) and unioned"""
    w = R * 0.22
    pts = []
    for i in range(2 * n):
        rr = (R - w / 2) * (1 if i % 2 == 0 else ratio)
        t = math.radians(rot + 180 * i / n)
        pts.append((cx + rr * math.cos(t), cy + rr * math.sin(t)))
    poly = _poly(pts)
    st = pathops.Path(poly)
    st.stroke(w, pathops.LineCap.BUTT_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    st.convertConicsToQuads()
    return _u(poly, st)


MOON = (318, 318, 74, 0.42, 0.86, -30)
STARS_MIHRAB = ((470, 222, 30), (500, 352, 19), (250, 180, 16))


def sky(stars):
    """the moon and the stars (each a flat path) in the arch's user space"""
    return _crescent(*MOON), _u(*[_soft_star(*s) for s in stars])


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
    moon, stars = sky(STARS_MIHRAB)
    return dict(letters=letters, dot=dot, arch=arch, line=line, moon=moon, stars=stars,
                centre=_area_centroid(arch), dot_h=dot.bounds[3] - dot.bounds[1])


def mihrab_variant(P, v):
    m = 2 * P["dot_h"]                      # clear space: twice the dot's height
    knock = _u(_minus(P["arch"], P["letters"], P["dot"], P["moon"], P["stars"]), P["line"])
    if v == "color":
        # the dot of nun takes the letters' colour; gold is for the sky and the line
        L = [(P["arch"], INK), (P["letters"], PAPER), (P["dot"], PAPER), (P["line"], GOLD),
             (P["moon"], GOLD), (P["stars"], GOLD_SOFT)]
        return Art(L, m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "mono-ink":
        return Art([(knock, INK)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "mono-white":
        return Art([(knock, WHITE)], m, centre=P["centre"], dot_h=P["dot_h"])
    if v == "reversed":
        # on ink-deep: the niche stays teal (one step lighter than the
        # ground), the letters and the dot of nun cream, the gold line now
        # carries the edge
        L = [(P["arch"], NICHE_ON_DARK), (P["letters"], PAPER), (P["dot"], PAPER), (P["line"], GOLD),
             (P["moon"], GOLD), (P["stars"], GOLD_SOFT)]
        return Art(L, m, bg=INK_DEEP, centre=P["centre"], dot_h=P["dot_h"])
    raise KeyError(v)


# ---------------------------------------------------------------- the name

def latin_line(text, size, axes=NAME_AXES):
    """one line of the name font as a path: left edge x=0, baseline y=0, y down"""
    blob = hb.Blob.from_file_path(NAME_FONT)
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
        size = 0.125 * mh
        block, bw, bh = name_block(size, "left")
        gap = 0.15 * mh
        cy = mark.centre[1]
        layers.append((_translate(block, x1 + gap, cy - bh / 2), text_fill))
    else:
        size = 0.082 * mh
        block, bw, bh = name_block(size, "centre")
        gap = 0.09 * mh
        cx = (x0 + x1) / 2
        layers.append((_translate(block, cx - bw / 2, y1 + gap), text_fill))
    return Art(layers, mark.margin, bg=mark.bg, centre=mark.centre, dot_h=mark.dot_h)


# ---------------------------------------------------------------- icons

# The small mark, in the 400x500 arch: the moon, and the full mark's three
# stars in the same arrangement (small upper left, large upper right, small
# right), drawn about twice as large so they hold from 32 px up.
ICON_MOON = (175, 270, 96)
ICON_STARS = ((300, 170, 40), (318, 300, 26), (120, 130, 22))


def icon_simple(stars=True):
    """the arch with a soft-gold moon and stars: the small-size form of the
    mark, used from 32 px (site header, favicon.svg). stars=False is the
    16 px form, where the stars turn to specks."""
    aw, ah = 400, 500
    arch = _arch_path(0, 0, aw, ah)
    cx, cy, R = ICON_MOON
    layers = [(arch, INK), (_crescent(cx, cy, R, 0.42, 0.86, -30), GOLD_SOFT)]
    if stars:
        layers.append((_u(*[_soft_star(*st) for st in ICON_STARS]), GOLD_SOFT))
    return Art(layers, 0)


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
        if f.endswith((".svg", ".png", ".ico")) and f != "canva-preview.png":  # canva-preview.png is hand-made
            os.remove(os.path.join(KIT, f))
    tmp = tempfile.mkdtemp()
    M = mihrab_parts()
    marks = {}
    for v in ("color", "mono-ink", "mono-white", "reversed"):
        marks[f"mark-mihrab-{v}"] = mihrab_variant(M, v)
    fills = {"color": INK, "mono-ink": INK, "mono-white": WHITE}
    lockups = {}
    for kind in ("horizontal", "stacked"):
        for v, tf in fills.items():
            lockups[f"lockup-mihrab-{kind}-{v}"] = lockup(mihrab_variant(M, v), kind, tf)
    svgs = {}
    for name, art in {**marks, **lockups}.items():
        svgs[name] = write_svg(name, art.svg(), tmp)
        for w in (512, 1024, 2048):
            svg_to_png(svgs[name], os.path.join(PNG, f"{name}-{w}.png"), w=w)
        print("wrote", name)
    build_icons(M, tmp)
    hz = lockups["lockup-mihrab-horizontal-color"]
    build_banner(hz, tmp, "og-image", 1200, 630, 0.62)
    build_banner(hz, tmp, "form-header", 1600, 400, 0.70)   # Google Forms header, 4:1
    build_preview(svgs, tmp)
    shutil.rmtree(tmp)


def build_icons(M, tmp):
    # favicon: the arch + a soft-gold moon and stars (letters don't survive
    # 16-32 px; tested). The 16 px size in the .ico drops the stars.
    fsvg = write_svg("favicon", icon_simple().svg(frame=(512, 512, 0.94)), tmp)
    f16 = os.path.join(tmp, "favicon-16.svg")
    with open(f16, "w") as f:
        f.write(icon_simple(stars=False).svg(frame=(512, 512, 0.94)))
    sizes = []
    for z in (16, 32, 48):
        p = os.path.join(tmp, f"fav{z}.png")
        svg_to_png(f16 if z == 16 else fsvg, p, w=z, h=z)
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


def build_banner(lk, tmp, name, w, h, frac):
    # the horizontal lockup centred on paper, at a fixed pixel size
    art = Art(lk.layers, 0)
    s = os.path.join(tmp, name + ".svg")
    with open(s, "w") as f:
        f.write(art.svg(frame=(w, h, frac)).replace(
            "<path", f'<rect width="{w}" height="{h}" fill="{PAPER}"/><path', 1))
    svg_to_png(s, os.path.join(KIT, name + ".png"), w=w, h=h, bg=PAPER)
    print(f"wrote {name}.png")


def build_preview(svgs, tmp):
    """one board: the marks and lockups on light and dark, plus the icons"""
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
        row([f"lockup-mihrab-horizontal-{v}" for v in ("color", "mono-ink", "mono-white")], 220, dark),
        row([f"lockup-mihrab-stacked-{v}" for v in ("color", "mono-ink", "mono-white")], 360, dark),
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
