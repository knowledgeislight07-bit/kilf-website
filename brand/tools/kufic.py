# /// script
# requires-python = ">=3.11"
# dependencies = ["skia-pathops>=0.8", "fonttools>=4.50"]
# ///
"""Hand-drawn monoline geometric (square) Kufic for العلم نور.

  uv run brand/tools/kufic.py [concept ...]     # default: all; "glyphs" = letter test sheet

Everything is drawn on a square grid in *units*. One unit is the stroke width, and
the default gap between strokes is also one unit, so stroke and counter share one
rhythm (the rule the Masjid DarusSalam mark follows). Coordinates are y-up with
the baseline stroke occupying rows y=0..1. Shapes are unioned per colour with
skia-pathops into clean single paths, then written as SVG and rendered to PNG
with rsvg-convert.

Writes brand/concepts/kufic/round2/<name>.svg/.png and round2/sheet.png.
(Round 1 renders in brand/concepts/kufic/ are kept as a snapshot; reproduce
them with AIN = "horns", WAW_REACH = 1, WAW_RA_GAP = 1 and the old lantern().)
"""
import math
import os
import subprocess
import sys

import pathops
from fontTools.pens.svgPathPen import SVGPathPen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "concepts", "kufic", "round2")   # round 1 is a snapshot in kufic/

# Site palette (src/assets/css/site.css)
INK = "#0f4c4a"
INK_DEEP = "#0c2f2e"
GOLD = "#b8862b"
GOLD_SOFT = "#e9d7a8"
PAPER = "#f7f3ea"

K = 0.5523  # cubic circle constant


# ---------------------------------------------------------------- primitives
# A "shape" is a list of closed polygons/contours. Each contour is a list of
# segments: ("L", (x, y)) or ("C", (x1, y1), (x2, y2), (x, y)); the first item
# is the start point ("M", (x, y)). Plain point lists are accepted too.

def rect(x, y, w, h):
    """Axis-aligned bar, grid units, (x, y) = bottom-left."""
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def bar(x, y, w, h, cut=None):
    """Bar with optional 45-degree corner cuts: cut={'tl': 1, 'br': .5, ...}."""
    cut = cut or {}
    bl, br, tr, tl = (cut.get(k, 0) for k in ("bl", "br", "tr", "tl"))
    pts = []
    pts += [(x, y + bl), (x + bl, y)] if bl else [(x, y)]
    pts += [(x + w - br, y), (x + w, y + br)] if br else [(x + w, y)]
    pts += [(x + w, y + h - tr), (x + w - tr, y + h)] if tr else [(x + w, y + h)]
    pts += [(x + tl, y + h), (x, y + h - tl)] if tl else [(x, y + h)]
    return pts


def poly(*pts):
    return list(pts)


def stroke(pts, w=1.0, cap="square"):
    """Monoline polyline through cell centres. Orthogonal or 45-degree legs.

    Each leg becomes a parallelogram of perpendicular width w; joints get a
    square (or round) patch so legs meet cleanly. cap: 'square' extends the
    ends by w/2 (so a stroke from cell centre to cell centre fills whole
    cells), 'butt' stops at the point, 'round' adds a disc.
    """
    out = []
    h = w / 2
    n = len(pts)
    for i in range(n - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        ux, uy = dx / L, dy / L
        e0 = h if (i > 0 or cap == "square") else 0
        e1 = h if (i < n - 2 or cap == "square") else 0
        if i > 0 and abs(ux) > 1e-9 and abs(uy) > 1e-9:
            e0 = 0  # diagonal leg: the joint patch covers it
        if i < n - 2 and abs(ux) > 1e-9 and abs(uy) > 1e-9:
            e1 = 0
        ax, ay = x0 - ux * e0, y0 - uy * e0
        bx, by = x1 + ux * e1, y1 + uy * e1
        nx, ny = -uy * h, ux * h
        out.append([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)])
    for i, (x, y) in enumerate(pts):
        end = i in (0, n - 1)
        if end and cap == "round":
            out.append(disc(x, y, h))
        elif not end:
            out.append(octagon(x, y, h))  # covers both orthogonal and 45 joints
    return out


def octagon(cx, cy, r):
    """Regular octagon with inradius r (a square with 45-degree chamfers)."""
    c = r * math.tan(math.pi / 8)
    return [(cx - c, cy - r), (cx + c, cy - r), (cx + r, cy - c), (cx + r, cy + c),
            (cx + c, cy + r), (cx - c, cy + r), (cx - r, cy + c), (cx - r, cy - c)]


def disc(cx, cy, r):
    k = r * K
    return [("M", (cx + r, cy)),
            ("C", (cx + r, cy + k), (cx + k, cy + r), (cx, cy + r)),
            ("C", (cx - k, cy + r), (cx - r, cy + k), (cx - r, cy)),
            ("C", (cx - r, cy - k), (cx - k, cy - r), (cx, cy - r)),
            ("C", (cx + k, cy - r), (cx + r, cy - k), (cx + r, cy))]


def star8(cx, cy, r, inner=0.765, rot=0.0):
    """Eight-point star (khatam: two overlapping squares)."""
    pts = []
    for k in range(16):
        a = math.radians(rot + k * 22.5 + 90)
        rr = r if k % 2 == 0 else r * inner
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def ring(x, y, w, h, t=1.0):
    """Rectangular ring as four bars (outer box (x, y, w, h), stroke t)."""
    return [rect(x, y, w, t), rect(x, y + h - t, w, t), rect(x, y, t, h), rect(x + w - t, y, t, h)]


# --- the site's pointed arch (src/assets/img/arch.svg, 400 x 500 box)
# Left half curve in arch units, y measured down from the apex.
_ARCH = [(0, 196), (0, 104), (92, 44), (200, 0)]


def _bez(t, p):
    m = 1 - t
    return tuple(m**3 * a + 3 * m * m * t * b + 3 * m * t * t * c + t**3 * d
                 for a, b, c, d in zip(*p))


def arch_curve(cx, y_spring, half, rise, n=48):
    """Sample the pointed-arch centreline: list of points from the left springing
    point (cx-half, y_spring) over the apex (cx, y_spring+rise) to the right."""
    left = []
    for i in range(n + 1):
        u, v = _bez(i / n, _ARCH)
        left.append((cx - half + u / 200 * half, y_spring + (196 - v) / 196 * rise))
    right = [(2 * cx - x, y) for x, y in reversed(left[:-1])]
    return left + right


def offset_polyline(pts, d):
    """Offset an open polyline by d (positive = to the left of travel)."""
    out = []
    n = len(pts)
    for i in range(n):
        if i == 0:
            tx, ty = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            tx, ty = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            ax, ay = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
            bx, by = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            la, lb = math.hypot(ax, ay), math.hypot(bx, by)
            ax, ay, bx, by = ax / la, ay / la, bx / lb, by / lb
            tx, ty = ax + bx, ay + by
            # miter length correction
            lt = math.hypot(tx, ty)
            tx, ty = tx / lt, ty / lt
            cos = tx * ax + ty * ay
            L = d / max(cos, 0.2)
            out.append((pts[i][0] - ty * L, pts[i][1] + tx * L))
            continue
        lt = math.hypot(tx, ty)
        out.append((pts[i][0] - ty / lt * d, pts[i][1] + tx / lt * d))
    return out


def _line_isect(p1, d1, p2, d2):
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-12:
        return p2
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def offset_closed(pts, d):
    """Mitred offset of a closed polygon (counter-clockwise: d > 0 grows it)."""
    n = len(pts)
    out = []
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        d1 = (b[0] - a[0], b[1] - a[1])
        d2 = (c[0] - b[0], c[1] - b[1])
        l1, l2 = math.hypot(*d1), math.hypot(*d2)
        n1 = (d1[1] / l1 * d, -d1[0] / l1 * d)
        n2 = (d2[1] / l2 * d, -d2[0] / l2 * d)
        out.append(_line_isect((a[0] + n1[0], a[1] + n1[1]), d1, (b[0] + n2[0], b[1] + n2[1]), d2))
    return out


class Holed:
    """A filled contour with counters cut out. Behaves like a contour for
    shift/scale/union, so letters can carry their own counters."""

    def __init__(self, outer, holes):
        self.outer, self.holes = outer, list(holes)

    def map(self, f):
        return Holed(f(self.outer), [f(h) for h in self.holes])

    def path(self):
        p = to_path([self.outer])
        for h in self.holes:
            p = subtract(p, to_path([h]))
        return p


def outline(pts, w=1.0):
    """Monoline closed outline centred on polygon pts (CCW), mitred corners."""
    return Holed(offset_closed(pts, w / 2), [offset_closed(pts, -w / 2)])


def arch_band(cx, y_spring, half, rise, w=1.0, n=48):
    """Monoline pointed-arch hood (springing point to springing point), the
    centreline offset by w/2 each side, so it joins cleanly onto bars of width w
    centred on x = cx +/- half."""
    c = arch_curve(cx, y_spring, half, rise, n)
    a = offset_polyline(c, w / 2)
    b = offset_polyline(c, -w / 2)
    # the curve leaves the springing points vertically, so the offsets are
    # already square; pin them exactly to the grid
    a[0], b[0] = (cx - half - w / 2, y_spring), (cx - half + w / 2, y_spring)
    a[-1], b[-1] = (cx + half + w / 2, y_spring), (cx + half - w / 2, y_spring)
    return [a + list(reversed(b))]


def arch_solid(cx, y_spring, half, rise, base, n=48):
    """Filled pointed arch from y=base up (for niches / backgrounds)."""
    c = arch_curve(cx, y_spring, half, rise, n)
    return [[(cx - half, base)] + c + [(cx + half, base)]]


# ---------------------------------------------------------------- path ops

def to_path(contours):
    """List of contours (point lists or segment lists) -> pathops.Path, y flipped."""
    p = pathops.Path()
    for c in contours:
        if not c:
            continue
        if isinstance(c[0], tuple) and isinstance(c[0][0], str):
            for seg in c:
                if seg[0] == "M":
                    p.moveTo(seg[1][0], -seg[1][1])
                elif seg[0] == "L":
                    p.lineTo(seg[1][0], -seg[1][1])
                else:
                    (a, b), (c1, d), (e, f) = seg[1:]
                    p.cubicTo(a, -b, c1, -d, e, -f)
            p.close()
        else:
            p.moveTo(c[0][0], -c[0][1])
            for x, y in c[1:]:
                p.lineTo(x, -y)
            p.close()
    return p


def union(contours):
    paths = []
    for c in contours:
        if isinstance(c, Holed):
            paths.append(c.path())
        else:
            paths.append(c if isinstance(c, pathops.Path) else to_path([c]))
    out = pathops.Path()
    for q in paths:
        out = pathops.op(out, q, pathops.PathOp.UNION, fix_winding=True)
    return out


def subtract(a, b):
    return pathops.op(a, b, pathops.PathOp.DIFFERENCE, fix_winding=True)


def round_corners(path, r):
    """Round every corner of all-straight contours with radius r (quadratic)."""
    if r <= 0:
        return path
    out = pathops.Path()
    for contour in _contours(path):
        if any(v != "lineTo" for v, _ in contour[1:]):
            _emit(out, contour)
            continue
        pts = [contour[0][1][0]] + [s[1][0] for s in contour[1:]]
        if len(pts) > 2 and _close(pts[0], pts[-1]):
            pts = pts[:-1]
        n = len(pts)
        corners = []
        for i in range(n):
            p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
            l0 = math.dist(p0, p1)
            l1 = math.dist(p1, p2)
            rr = min(r, l0 / 2, l1 / 2)
            a = (p1[0] + (p0[0] - p1[0]) * rr / l0, p1[1] + (p0[1] - p1[1]) * rr / l0)
            b = (p1[0] + (p2[0] - p1[0]) * rr / l1, p1[1] + (p2[1] - p1[1]) * rr / l1)
            corners.append((a, p1, b))
        out.moveTo(*corners[0][2])
        for i in range(1, n + 1):
            a, p1, b = corners[i % n]
            out.lineTo(*a)
            out.quadTo(*p1, *b)
        out.close()
    return out


def _close(a, b):
    return abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6


def _contours(path):
    cur = []
    for verb, pts in path.segments:
        if verb == "moveTo":
            cur = [(verb, pts)]
        elif verb in ("closePath", "endPath"):
            if cur:
                yield cur
            cur = []
        else:
            cur.append((verb, pts))
    if cur:
        yield cur


def _emit(out, contour):
    for verb, pts in contour:
        if verb == "moveTo":
            out.moveTo(*pts[0])
        elif verb == "lineTo":
            out.lineTo(*pts[0])
        elif verb == "curveTo":
            out.cubicTo(*pts[0], *pts[1], *pts[2])
        elif verb == "qCurveTo":
            out.quadTo(*pts[0], *pts[1])
    out.close()


def path_d(path):
    pen = SVGPathPen(None, ntos=lambda v: f"{v:.3f}".rstrip("0").rstrip("."))
    path.draw(pen)
    return pen.getCommands()


# ---------------------------------------------------------------- letters
# Each letter is drawn in local coordinates: x from 0 (its left edge) to w,
# baseline stroke rows y=0..1. A letter that joins on its left gets the
# baseline connector from the layout, so letters never draw their own links.
#
#   tall stems (alif, lam) : H units high (default 9)
#   teeth (nun)            : 3 units
#   loops (mim, waw)       : 3 x 3 box, 1 x 1 counter, sitting on the baseline
#   descenders (mim, waw, ra): bottom row y = -2 (one clear unit under the baseline)

class G:
    def __init__(self, name, w, draw, joins_left=False, joins_right=False):
        self.name, self.w, self.draw = name, w, draw
        self.joins_left, self.joins_right = joins_left, joins_right


def alif(H=9, cut=None):
    """cut: optional 45-degree top bevel, e.g. {'tl': 1} (a pen-cut terminal)."""
    return G("alif", 1, lambda: [bar(0, 0, 1, H, cut)])


def lam_init(H=9, cut=None):
    return G("lam.init", 1, lambda: [bar(0, 0, 1, H, cut)], joins_left=True)


def lam_med(H=9, cut=None):
    return G("lam.medi", 1, lambda: [bar(0, 0, 1, H, cut)], joins_left=True, joins_right=True)


def holed(outer, *holes):
    """A filled polygon with polygon counters cut out."""
    return Holed(outer, holes)


# Round 2 defaults (round 1 used AIN = "horns" and WAW_REACH = 1).
AIN = "trap"
WAW_REACH = 0


def ain_med(h=4, style=None):
    """Medial ʿayn.

    Closed forms (round 2):
      'trap'  inverted-trapezoid loop, 5 wide: flat top, sides closing toward the
              baseline; the counter is an inverted triangle-ish trapezoid. This is
              the medial ʿayn of naskh, squared.
      'reem'  solid 4 x 4 block with an inverted-triangle counter (Reem Kufi's
              medial ʿayn).
      'loop'  4 x 4 closed square loop (2 x 2 counter, so never the 1 x 1 of mim)
              with a 45-degree notch in the middle of its top bar.
    Open forms (round 1): 'horns' (arms kink outward 45 degrees), 'vee', 'cup',
    'bevel', 'notch'.
    """
    style = style or AIN
    if style == "trap":
        def d():
            # centreline inset so the mitred top corners stay inside x = 0..5
            return [outline([(1.5, 0.5), (3.5, 0.5), (4.3, h - 0.5), (0.7, h - 0.5)]), rect(0, 0, 5, 1)]
        return G("ain.medi", 5, d, joins_left=True, joins_right=True)
    if style == "reem":
        def d():
            return [holed(rect(0, 0, 4, h), [(1, h - 1), (3, h - 1), (2, h - 2.6)])]
        return G("ain.medi", 4, d, joins_left=True, joins_right=True)
    if style == "loop":
        def d():
            return [holed(rect(0, 0, 4, h), rect(1, 1, 2, h - 2), [(1.45, h + 0.01), (2.55, h + 0.01), (2, h - 0.55)])]
        return G("ain.medi", 4, d, joins_left=True, joins_right=True)
    if style == "cup":
        return G("ain.medi", 3, lambda: [rect(0, 0, 1, h), rect(2, 0, 1, h), rect(0, 0, 3, 1)],
                 joins_left=True, joins_right=True)
    if style == "bevel":
        # compact: a three-wide cup whose arm tops are bevelled outward (horn points)
        def d():
            return [rect(0, 0, 3, 1), bar(0, 0, 1, h, {"tl": 1}), bar(2, 0, 1, h, {"tr": 1})]
        return G("ain.medi", 3, d, joins_left=True, joins_right=True)
    if style == "vee":
        def d():
            s = [rect(0, 0, 5, 1)]
            s += stroke([(2.0, 0.5), (0.5, h - 0.5)], cap="butt")
            s += stroke([(3.0, 0.5), (4.5, h - 0.5)], cap="butt")
            return s
        return G("ain.medi", 5, d, joins_left=True, joins_right=True)
    if style == "notch":
        def d():
            return [rect(0, 0, 3, 1), rect(0, 0, 1, h), rect(0, h - 1, 2, 1), rect(2, 0, 1, h - 1.5)]
        return G("ain.medi", 3, d, joins_left=True, joins_right=True)

    def d():
        # arms rise h-1 units straight then kink outward by one unit at 45 degrees
        s = []
        s += [rect(0, 0, 5, 1)]
        s += stroke([(1.5, 0.5), (1.5, h - 1.5), (0.5, h - 0.5)], cap="butt")
        s += stroke([(3.5, 0.5), (3.5, h - 1.5), (4.5, h - 0.5)], cap="butt")
        # butt end of a 45 leg: square it off to a horizontal top
        return s
    return G("ain.medi", 5, d, joins_left=True, joins_right=True)


def mim_fin(tail=2):
    def d():
        return ring(0, 0, 3, 3) + [rect(0, -tail - 1, 1, tail + 1)]
    return G("mim.fina", 3, d, joins_right=True)


def nun_init(h=3):
    return G("nun.init", 1, lambda: [rect(0, 0, 1, h)], joins_left=True)


def waw_fin(tail=2, reach=None):
    """Waw: a 3x3 loop on the baseline, tail dropping from its right side and
    returning left underneath (the ra-shape that every waw carries).
    reach: how far the return stroke runs past the loop's left edge. Round 2
    uses 0 so the waw ends flush under its own loop and never runs under the
    following (non-joined) ra."""
    if reach is None:
        reach = WAW_REACH

    def d():
        return ring(0, 0, 3, 3) + [rect(2, -tail - 1, 1, tail + 1), rect(-reach, -tail - 1, 3 + reach, 1)]
    return G("waw.fina", 3, d, joins_right=True)


def ra_iso(h=2, tail=2, reach=2):
    def d():
        return [rect(reach, -tail - 1, 1, tail + 1 + h), rect(0, -tail - 1, reach + 1, 1)]
    return G("ra.isol", reach + 1, d)


def layout(glyphs, x_right=0.0, y=0.0, gap=1.0, gaps=None):
    """Set letters right-to-left. gaps[i] overrides the space after glyph i (to
    its left); kashida = a longer gap on a joining pair. Returns (contours,
    boxes) where boxes[i] = (x0, x1) of glyph i, in drawing coordinates."""
    out, boxes = [], []
    x = x_right
    for i, g in enumerate(glyphs):
        x0 = x - g.w
        out += [_shift(c, x0, y) for c in g.draw()]
        boxes.append((x0, x))
        if i + 1 < len(glyphs):
            gp = (gaps or {}).get(i, gap)
            if g.joins_left and glyphs[i + 1].joins_right:
                out.append(rect(x0 - gp - 0.0, y, gp + 0.0, 1))
            x = x0 - gp
    return out, boxes


def _shift(c, dx, dy):
    if isinstance(c, Holed):
        return c.map(lambda q: _shift(q, dx, dy))
    if c and isinstance(c[0], tuple) and isinstance(c[0][0], str):
        return [(s[0],) + tuple((p[0] + dx, p[1] + dy) for p in s[1:]) for s in c]
    return [(px + dx, py + dy) for px, py in c]


def shift(cs, dx, dy):
    return [_shift(c, dx, dy) for c in cs]


def scale(cs, k, cx=0.0, cy=0.0):
    def f(p):
        return (cx + (p[0] - cx) * k, cy + (p[1] - cy) * k)
    out = []
    for c in cs:
        if isinstance(c, Holed):
            out.append(c.map(lambda q: scale([q], k, cx, cy)[0]))
        elif c and isinstance(c[0], tuple) and isinstance(c[0][0], str):
            out.append([(sg[0],) + tuple(f(p) for p in sg[1:]) for sg in c])
        else:
            out.append([f(p) for p in c])
    return out


def alilm(H=9, ain=None, gaps=None, mim_tail=2, H2=None, H3=None):
    """العلم: alif, lam (initial), ʿayn (medial), lam (medial), mim (final)."""
    return [alif(H), lam_init(H2 or H), ain_med(style=ain), lam_med(H3 or H), mim_fin(mim_tail)]


# Space after the waw: waw is a non-joiner, so the ra must stand visibly apart.
WAW_RA_GAP = 2


def nur(tooth=3, tail=2):
    """نور: nun (initial), waw (final), ra (isolated)."""
    return [nun_init(tooth), waw_fin(tail), ra_iso(tail=tail)]


def nur_gaps(kashida=2):
    """layout() gaps for نور: kashida on ن-و, a clear non-joiner gap after و."""
    return {0: kashida, 1: WAW_RA_GAP}


# ---------------------------------------------------------------- lanterns

def lantern(cx, top, s=1.0, chain_from=None, chain_w=0.34):
    """Hanging lantern centred on cx whose cap top is at y=top, scaled by s.

    Built from the site's arch: a pointed cap, a body with an eight-point star
    window cut out, and a small finial drop. Returns (gold_contours, cut_contours).
    """
    gold, cut = [], []
    if chain_from is not None and chain_from > top:
        gold.append(rect(cx - chain_w / 2, top, chain_w, chain_from - top))
    # ring loop at the top
    gold.append(rect(cx - 0.5 * s, top - 0.4 * s, 1.0 * s, 0.4 * s))
    # cap: pointed arch hood
    cap_base = top - 2.0 * s
    gold += arch_solid(cx, cap_base, 1.5 * s, 1.6 * s, cap_base)
    # body
    body_top, body_bot = cap_base, cap_base - 4.2 * s
    gold.append(bar(cx - 1.5 * s, body_bot, 3.0 * s, body_top - body_bot,
                    cut={"bl": 0.9 * s, "br": 0.9 * s}))
    cut.append(star8(cx, (body_top + body_bot) / 2 + 0.15 * s, 1.05 * s))
    # drop finial
    gold.append(poly((cx - 0.6 * s, body_bot + 0.3), (cx + 0.6 * s, body_bot + 0.3), (cx, body_bot - 1.1 * s)))
    return gold, cut


def lamp(cx, bottom, w=3.0, h=4.6, style="solid", hang_from=None, hanger_w=0.4, star_r=None):
    """Minimal lamp (round 2): the site's pointed arch as the lamp body.

    style 'solid'  : gold silhouette with one eight-point-star counter
          'outline': monoline arch outline at the letters' stroke width, empty
          'outline-star': outline with a small solid star inside
    The hanger is one plain line from the apex up to hang_from.
    Returns (gold_contours, cut_contours, top_y).
    """
    rise = h * 196 / 500
    spring = bottom + h - rise
    half = w / 2
    gold, cut = [], []
    shape = [(cx - half, bottom)] + arch_curve(cx, spring, half, rise, 40) + [(cx + half, bottom)]
    ccw = list(reversed(shape))
    if style == "solid":
        gold.append(shape)
        cut.append(star8(cx, bottom + (spring - bottom) * 0.62, star_r or w * 0.27))
    else:
        gold.append(Holed(offset_closed(ccw, 0.5), [offset_closed(ccw, -0.5)]))
        if style == "outline-star":
            gold.append(star8(cx, bottom + (spring - bottom) * 0.6 + 0.2, star_r or (w - 2) * 0.36))
    top = bottom + h + (0.25 if style == "solid" else 0.5)
    if hang_from is not None and hang_from > top:
        gold.append(rect(cx - hanger_w / 2, top - 0.6, hanger_w, hang_from - top + 0.6))
    return gold, cut, top


# ---------------------------------------------------------------- output

class Drawing:
    """Layers of (fill, contours). Each layer is unioned to one path; a layer
    may also carry cut-outs (subtracted after union)."""

    def __init__(self):
        self.layers = []

    def add(self, fill, contours, cut=None, rounded=0.0):
        self.layers.append((fill, list(contours), list(cut or []), rounded))
        return self

    def paths(self):
        res = []
        for fill, cs, cut, rr in self.layers:
            p = union(cs)
            if rr:
                p = round_corners(p, rr)
            if cut:
                p = subtract(p, union(cut))
            res.append((fill, p))
        return res

    def bounds(self):
        xs, ys = [], []
        for _, p in self.paths():
            if not list(p.segments):
                continue
            x0, y0, x1, y1 = p.bounds
            xs += [x0, x1]
            ys += [y0, y1]
        return min(xs), min(ys), max(xs), max(ys)

    def svg(self, pad=2.0, bg=PAPER, square=False, px=None, box=None):
        paths = self.paths()
        x0, y0, x1, y1 = box or self.bounds()
        if box is None:
            x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
        w, h = x1 - x0, y1 - y0
        if square:
            s = max(w, h)
            x0 -= (s - w) / 2
            y0 -= (s - h) / 2
            w = h = s
        scale = (px or 1000) / max(w, h)
        body = "\n".join(f'<path fill="{f}" d="{path_d(p)}"/>' for f, p in paths if list(p.segments))
        bgr = f'<rect x="{x0:.3f}" y="{y0:.3f}" width="{w:.3f}" height="{h:.3f}" fill="{bg}"/>' if bg else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.3f} {y0:.3f} {w:.3f} {h:.3f}" '
                f'width="{w * scale:.0f}" height="{h * scale:.0f}">\n{bgr}\n{body}\n</svg>\n')


def write(name, drawing, width=1200, **kw):
    os.makedirs(OUT, exist_ok=True)
    svgp = os.path.join(OUT, f"{name}.svg")
    with open(svgp, "w") as f:
        f.write(drawing.svg(**kw))
    png = os.path.join(OUT, f"{name}.png")
    subprocess.run(["rsvg-convert", "-w", str(width), "-o", png, svgp], check=True)
    print("wrote", svgp)
    return svgp, png


# ---------------------------------------------------------------- concepts

CONCEPTS = {}


def concept(fn):
    CONCEPTS[fn.__name__] = fn
    return fn


@concept
def glyphs():
    """Letter test sheet: every form, then the two words, at one size."""
    d = Drawing()
    ink, gold = [], []
    x = 0
    for g in [alif(), lam_init(), ain_med(style="horns"), ain_med(style="vee"), ain_med(style="cup"), ain_med(style="notch"), lam_med(),
              mim_fin(), nun_init(), waw_fin(), ra_iso()]:
        ink += shift(g.draw(), x - g.w, 0)
        x -= g.w + 3
    a, _ = layout(alilm(), x_right=0, y=-16)
    n, bx = layout(nur(), x_right=-24, y=-16, gaps={0: 3})
    ink += a + n
    gold.append(star8(bx[0][0] + 0.5, -16 + 5, 1.1))
    d.add(INK, ink).add(GOLD, gold)
    write("glyphs", d, width=1400)


def minaret(cx, top, shafts=1, gold=None, ink=None, spire=6.0):
    """Balcony + spire on top of one or two shafts whose tops are at y=top.

    shafts=2: two shafts centred on cx with a one-unit gap (the DarusSalam
    twin-shaft minaret). The balcony is a one-unit bar overhanging by one unit
    with 45-degree undercuts; the shafts continue two units above it to a
    capital bar, and a slender pointed spire in the site's arch profile (gold)
    stands on that.
    """
    w = 1 if shafts == 1 else 3
    x0 = cx - w / 2
    ink.append(bar(x0 - 1, top, w + 2, 1, cut={"bl": 1, "br": 1}))
    if shafts == 1:
        ink.append(rect(x0, top + 1, 1, 2))
    else:
        ink += [rect(x0, top + 1, 1, 2), rect(x0 + 2, top + 1, 1, 2), rect(x0, top + 3, 3, 1)]
    base = top + 3 + (0 if shafts == 1 else 1)
    gold += arch_solid(cx, base, 0.9 if shafts == 1 else 1.2, spire, base - 0.01)
    return base + spire


@concept
def b_minarets():
    """Masjid silhouette: alif+lam form a twin-shaft minaret, the second lam a
    single minaret, a pointed dome floats over the ʿayn between them; نور runs
    on as the low hall with its dot as a gold star."""
    d = Drawing()
    ink, gold = [], []
    H = 12
    a, bx = layout(alilm(H=H), 0, 0, gaps={1: 3, 2: 3})
    ink += a
    minaret((bx[0][1] + bx[1][0]) / 2, H, shafts=2, gold=gold, ink=ink)
    minaret((bx[3][0] + bx[3][1]) / 2, H, shafts=1, gold=gold, ink=ink)
    # dome: monoline pointed hood over the ʿayn, one clear unit above its horns
    dc = (bx[2][0] + bx[2][1]) / 2
    half = (bx[1][0] - bx[3][1]) / 2 - 1.5
    spring, rise = 6, half * 1.25
    ink += arch_band(dc, spring, half, rise)
    ink += [rect(dc - half - 0.5, spring - 1, 1, 1), rect(dc + half - 0.5, spring - 1, 1, 1)]
    gold += arch_solid(dc, spring + rise + 0.3, 0.45, 2.2, spring + rise - 0.6)
    n, nb = layout(nur(), bx[4][0] - 4, 0, gaps=nur_gaps(3))
    ink += n
    gold.append(star8((nb[0][0] + nb[0][1]) / 2, 5, 1.15))
    d.add(INK, ink).add(GOLD, gold)
    write("b_minarets", d)


def curve_y_at(pts, x):
    """y of a sampled curve (left-to-right x within one half) at x: max over
    the polyline segments that span x (the top surface)."""
    best = None
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if min(x0, x1) <= x <= max(x0, x1) and x0 != x1:
            y = y0 + (y1 - y0) * (x - x0) / (x1 - x0)
            best = y if best is None else max(best, y)
    return best


def mihrab_frame(cx, floor, spring, half, rise, w=1.0):
    """Monoline mihrab: two pillars from floor to spring + pointed hood."""
    out = arch_band(cx, spring, half, rise, w)
    out += [rect(cx - half - w / 2, floor, w, spring - floor), rect(cx + half - w / 2, floor, w, spring - floor)]
    return out


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def under_hood(cx, spring, half, rise, x, w=1.0, gap=1.0, bevel=0.0):
    """Highest y a stem centred at x may reach while its top stays `gap` clear
    (perpendicular) of the hood's inner edge. bevel: a 45-degree cut of that
    size on the top corner facing the nearer arch side."""
    c = arch_curve(cx, spring, half, rise, 160)
    outer = -1 if x < cx else 1

    def clear(top):
        pts = [(x - outer * w / 2, top)]
        if bevel:
            pts += [(x + outer * (w / 2 - bevel * t / 4), top - bevel * (1 - t / 4)) for t in range(5)]
        else:
            pts.append((x + outer * w / 2, top))
        for px, py in pts:
            d = min(_seg_dist((px, py), a, b) for a, b in zip(c, c[1:]))
            if d < w / 2 + gap - 1e-6:
                return False
        return True
    lo, hi = spring - 5, cx and spring + rise
    hi = spring + rise
    for _ in range(40):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if clear(m) else (lo, m)
    return lo


@concept
def a_mihrab():
    """Mihrab: العلم is the inscription in the hood, its alif and lams rising
    to trace the pointed arch; the hood rests on a lintel; below, in the niche,
    the dot of نور is a lantern hanging on its chain over the nun."""
    d = Drawing()
    ink, gold, glow = [], [], []
    # العلم centred on the ʿayn: right side ا g ل g3 | ع | g ل g م
    base = 0
    glyphs_ = alilm(H=9, mim_tail=1)
    _, bx = layout(glyphs_, 0, base, gaps={1: 3, 2: 1})
    xr, xl = bx[0][1], bx[4][0]
    mid = (xr + xl) / 2
    half = (xr - xl) / 2 + 1.5          # pillar centre: one clear unit from the text
    rise = 0.49 * (2 * half + 1)        # the site arch's proportion
    spring = base + 8
    # fit each tall stem's height to the hood; bevel the corner that faces it
    tall, cuts = {}, {}
    for i in (0, 1, 3):
        cxs = (bx[i][0] + bx[i][1]) / 2
        tall[i] = under_hood(mid, spring, half, rise, cxs, bevel=1) - base
        cuts[i] = {"tl": 1} if cxs < mid else {"tr": 1}
    glyphs_ = [alif(tall[0], cuts[0]), lam_init(tall[1], cuts[1]), ain_med(),
               lam_med(tall[3], cuts[3]), mim_fin(1)]
    a, bx = layout(glyphs_, 0, base, gaps={1: 3, 2: 1})
    ink += a
    # lintel under the inscription, one clear unit below the mim's tail
    lintel = base - 4
    ink.append(rect(mid - half, lintel, 2 * half, 1))
    # niche below: lantern on a chain from the lintel, نور on the floor under it
    lw, lh = 3.4, 5.2                         # lamp: the site arch, small
    l_bot = lintel - 3 - lh
    n_base = math.floor(l_bot - 1) - 3        # nun tooth top >= 1 unit under the lamp
    floor = n_base - 4                        # descenders + one clear unit
    ink += mihrab_frame(mid, floor, spring, half, rise)
    ink.append(rect(mid - half - 2.5, floor - 1, 2 * half + 5, 1))   # step / plinth
    # centre نور in the niche; the lantern hangs where the nun's dot belongs
    nur_w = 1 + 2 + 3 + WAW_RA_GAP + 3
    n, nb = layout(nur(), mid + nur_w / 2, n_base, gaps=nur_gaps(2))
    ink += n
    nun_x = (nb[0][0] + nb[0][1]) / 2
    lg, lc, _ = lamp(nun_x, l_bot, lw, lh, "solid", hang_from=lintel)
    gold += lg
    # niche glow (soft gold), behind everything
    glow += [rect(mid - half + 0.5, floor, 2 * half - 1, lintel - floor)]
    d.add(GOLD_SOFT, glow).add(INK, ink).add(GOLD, gold, cut=lc)
    write("a_mihrab", d, width=1000)


def emblem_block(b1=8, star_r=1.0, H=6, star_dx=-0.35):
    """15 x 14 unit block: العلم over نور, flush both sides by kashida.
    Returns (ink, gold) with the block's bottom-left at (0, 0)."""
    ink, gold = [], []
    # b1: العلم baseline (نور descenders occupy y = 0..2, its baseline is y = 2)
    a, bx = layout([alif(H), lam_init(H), ain_med(h=4), lam_med(H), mim_fin(1)], 15, b1)
    ink += a
    n, nb = layout([nun_init(3), waw_fin(tail=1), ra_iso(h=2, tail=1, reach=2)], 15, 2,
                   gaps={0: 15 - (1 + 3 + WAW_RA_GAP + 3), 1: WAW_RA_GAP})
    ink += n
    cx = (nb[0][0] + nb[0][1]) / 2
    # the dot sits over the nun, nudged in so it stays inside the 16-unit tile
    gold.append(star8(cx + star_dx, (5 + b1) / 2, star_r))
    return ink, gold


@concept
def c_emblem():
    """Compact block for favicon / app icon, on a 16-unit grid so that a 32 px
    render puts every stroke on exactly two pixels."""
    ink, gold = emblem_block()
    ink, gold = shift(ink, 0.5, 1), shift(gold, 0.5, 1)
    d = Drawing().add(INK, ink).add(GOLD, gold)
    # y-up content spans 0..16; svg box is in flipped (y-down) coordinates
    write("c_emblem", d, width=900, box=(0, -16, 16, 0))
    # app-icon tile: ink rounded square, paper letters, gold star; the block is
    # scaled down to leave the platform's safe margin (no pixel-grid claim here)
    k = 0.74
    t = Drawing()
    t.layers = [(INK, [rect(0, 0, 16, 16)], [], 3.2),
                (PAPER, scale(ink, k, 8, 8), [], 0), (GOLD, scale(gold, k, 8, 8), [], 0)]
    svgp, _ = write("c_emblem_icon", t, width=900, box=(0, -16, 16, 0), bg=None)
    for px in (32, 64, 180):
        for nm in ("c_emblem", "c_emblem_icon"):
            subprocess.run(["rsvg-convert", "-w", str(px), "-h", str(px), "-o",
                            os.path.join(OUT, f"{nm}_{px}.png"), os.path.join(OUT, f"{nm}.svg")], check=True)
    # one preview: each size at 1:1 and the 32/64 renders blown up 4x/2x (nearest neighbour)
    tmp = []
    for nm in ("c_emblem", "c_emblem_icon"):
        for px, z in ((32, 8), (64, 4), (180, 1)):
            src = os.path.join(OUT, f"{nm}_{px}.png")
            dst = os.path.join(OUT, f".prev_{nm}_{px}.png")
            subprocess.run(["magick", src, "-background", PAPER, "-flatten", "-filter", "point",
                            "-resize", f"{px * z}x{px * z}", dst], check=True)
            tmp.append(dst)
    subprocess.run(["magick", "montage", *tmp, "-tile", "3x", "-geometry", "+16+16",
                    "-background", "#e8e2d4", os.path.join(OUT, "c_emblem_sizes.png")], check=True)
    for f in tmp:
        os.remove(f)


@concept
def d_lantern():
    """The lantern is the mark: a hexagonal fanous outline at the letters'
    stroke width, hung on one plain line; its pane holds العلم over نور and the
    nun's dot is the flame, a gold star (the lamp's single detail). The emblem
    block (concept c) is its core."""
    ink, gold = emblem_block(b1=10, star_r=1.9, H=7, star_dx=0)   # 15 x 17, bottom-left (0, 0)
    W, Ht = 15, 17
    pad = 2.5
    x0, x1 = -pad, W + pad                 # frame centrelines
    y_bot, y_top = -pad + 0.5, Ht + pad
    cx = W / 2
    peak = 0.42 * (x1 - x0) / 2            # shallow (about 23 degree) shoulders, top and bottom
    fanous = [(cx, y_bot - peak), (x1, y_bot), (x1, y_top), (cx, y_top + peak), (x0, y_top), (x0, y_bot)]
    frame = [outline(fanous)]
    hang = [rect(cx - 0.25, y_top + peak, 0.5, 4.5)]
    glow = [offset_closed(fanous, -0.5)]
    d = Drawing().add(GOLD_SOFT, glow).add(INK, ink + frame).add(GOLD, gold + hang)
    write("d_lantern", d, width=900)


EXTRAS = ("glyphs", "compare")


@concept
def compare():
    """Before/after crops for the round-2 letter fixes: ع in العلم and ور in نور."""
    global AIN, WAW_REACH, WAW_RA_GAP
    saved = AIN, WAW_REACH, WAW_RA_GAP
    out = []
    for tag, st in (("before", ("horns", 1, 1)), ("after", saved)):
        AIN, WAW_REACH, WAW_RA_GAP = st
        for word, gl, gp in (("ain", alilm(H=8), {}), ("waw_ra", nur(), nur_gaps(2))):
            ink, bx = layout(gl, 0, 0, gaps=gp)
            gold = [star8((bx[0][0] + bx[0][1]) / 2, 5, 1.0)] if word == "waw_ra" else []
            d = Drawing().add(INK, ink).add(GOLD, gold)
            box = (-24, -10, 1.5, 4.5) if word == "ain" else (-14, -7, 1.5, 4.5)
            name = f"compare_{word}_{tag}"
            write(name, d, width=520 if word == "ain" else 320, box=box)
            out.append(os.path.join(OUT, name + ".png"))
    AIN, WAW_REACH, WAW_RA_GAP = saved
    # rows: ع before | after, then ور before | after
    subprocess.run(["magick", "montage", out[0], out[2], out[1], out[3], "-tile", "2x",
                    "-geometry", "+20+20", "-background", "#e8e2d4",
                    os.path.join(OUT, "compare.png")], check=True)
    for f in out:
        os.remove(f)
        os.remove(f[:-4] + ".svg")


def main():
    names = sys.argv[1:] or [n for n in CONCEPTS if n not in EXTRAS]
    for n in sorted(names):
        CONCEPTS[n]()
    if not sys.argv[1:]:
        sheet()


def sheet():
    pngs = [os.path.join(OUT, f"{n}.png") for n in sorted(CONCEPTS) if n not in EXTRAS]
    pngs = [p for p in pngs if os.path.exists(p)]
    subprocess.run(["magick", "montage", *pngs, "-tile", "2x", "-geometry", "700x700+24+24",
                    "-background", "#e8e2d4", os.path.join(OUT, "sheet.png")], check=True)
    print("wrote sheet.png")


if __name__ == "__main__":
    main()
