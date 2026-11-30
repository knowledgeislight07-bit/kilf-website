# /// script
# requires-python = ">=3.11"
# dependencies = ["uharfbuzz>=0.40", "fonttools>=4.50", "skia-pathops>=0.8"]
# ///
"""Composition layer for stacked calligraphic layouts built from real font glyphs.

shape.py lays text out on one line. This module takes the glyphs apart so a
composition can:

  * place any glyph (including alternates that shaping never picks) at any
    position / scale / rotation,
  * re-join letters with the font's own GPOS cursive (curs) entry/exit anchors,
    so a word can be broken into pieces, stepped down, swapped to another form
    or stretched with a kashida and still connect where the font designer
    intended,
  * carry marks (dots, tashkeel) along with their base glyph,
  * union every overlapping outline of one colour into one clean path
    (skia-pathops), and
  * drop decorative fill marks into the gaps and report any that collide.

Coordinates: a `Word` is laid out in font units (y up, logical order, the first
letter's right edge at x=0, baseline y=0). It is put on the canvas with
`Word.place(x, y, size)`; canvas units are px, y down.

  uv run brand/tools/stack.py            # self-test: layout vs HarfBuzz
"""
import math
import os
import sys

import pathops
import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

sys.path.insert(0, os.path.dirname(__file__))

FONTS = os.path.expanduser("~/.local/share/fonts")


def _ntos(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- fonts

class Font:
    """A font plus the bits of GDEF/GPOS a composition needs."""

    _cache = {}

    def __new__(cls, path):
        if path not in cls._cache:
            self = super().__new__(cls)
            self._load(path)
            cls._cache[path] = self
        return cls._cache[path]

    def _load(self, path):
        self.path = path
        self.tt = TTFont(path)
        self.names = self.tt.getGlyphOrder()
        self.gid = {n: i for i, n in enumerate(self.names)}
        self.face = hb.Face(hb.Blob.from_file_path(path))
        self.hb = hb.Font(self.face)
        self.upem = self.face.upem
        self.cmap = self.tt.getBestCmap()
        gdef = self.tt["GDEF"].table if "GDEF" in self.tt else None
        self.gclass = gdef.GlyphClassDef.classDefs if gdef and gdef.GlyphClassDef else {}
        self.curs = {}  # name -> (entry, exit), each (x, y) or None
        self.curs_rtl = False  # RightToLeft flag: a run ends on the baseline
        if "GPOS" in self.tt:
            for lk in self.tt["GPOS"].table.LookupList.Lookup:
                for st in lk.SubTable:
                    t, s = lk.LookupType, st
                    if t == 9:
                        t, s = st.ExtensionLookupType, st.ExtSubTable
                    if t != 3:
                        continue
                    self.curs_rtl |= bool(lk.LookupFlag & 1)
                    for g, r in zip(s.Coverage.glyphs, s.EntryExitRecord):
                        if g in self.curs:
                            continue  # first lookup wins, as in shaping
                        a = lambda an: (an.XCoordinate, an.YCoordinate) if an else None
                        self.curs[g] = (a(r.EntryAnchor), a(r.ExitAnchor))

    def g(self, ref):
        """gid from a gid, a glyph name, or a single character (via cmap)."""
        if isinstance(ref, int):
            return ref
        if ref in self.gid:
            return self.gid[ref]
        if len(ref) == 1 and ord(ref) in self.cmap:
            return self.gid[self.cmap[ord(ref)]]
        raise KeyError(ref)

    def name(self, gid):
        return self.names[gid]

    def advance(self, gid):
        return self.hb.get_glyph_h_advance(gid)

    def is_mark(self, gid):
        return self.gclass.get(self.names[gid]) == 3

    def outline(self, gid):
        rec = RecordingPen()
        self.hb.draw_glyph_with_pen(gid, rec)
        return rec

    def anchors(self, gid):
        """(entry, exit) cursive anchors in font units; None where absent."""
        return self.curs.get(self.names[gid], (None, None))

    def shape(self, text, features=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, dict(features or {}))
        out, x = [], 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append(dict(gid=info.codepoint, cluster=info.cluster,
                            x=x + pos.x_offset, y=pos.y_offset, adv=pos.x_advance))
            x += pos.x_advance
        # HarfBuzz returns RTL runs in visual order; we want logical order
        if buf.direction == "rtl":
            out.reverse()
        return out, x


# ---------------------------------------------------------------- words

class Glyph:
    """One base glyph in a Word, with the marks riding on it."""

    def __init__(self, font, gid, char=""):
        self.font, self.gid, self.char = font, gid, char
        self.x = self.y = 0.0          # origin, font units
        self.marks = []                # [gid, dx, dy] relative to this origin
        self.nudge = (0, 0)            # extra offset applied after joining
        self.joins = True              # join to the previous glyph (logical)
        self.sx = 1.0                  # horizontal scale (used for kashida)
        self.role = "ink"
        self.hidden = False
        self.bridge = None             # synthetic kashida: (length, sag)
        self.stretches = []            # [(above_y, dy)]: raise points above y

    @property
    def name(self):
        return self.font.name(self.gid)

    def __repr__(self):
        return f"<{self.char or '?'} {self.name} @{self.x:.0f},{self.y:.0f}>"


class Word:
    """A run of glyphs laid out with cursive anchors instead of a flat line."""

    def __init__(self, font, text, features=None, join_fallback=True):
        """join_fallback: for fonts without curs anchors (Amiri), joined
        letters meet at the baseline: entry=(advance, 0), exit=(0, 0)."""
        self.font = Font(font) if isinstance(font, str) else font
        self.text = text
        self.join_fallback = join_fallback
        shaped, _ = self.font.shape(text, features)
        self.glyphs = []
        hbpos = []
        for s in shaped:
            if self.font.is_mark(s["gid"]):
                continue
            ch = text[s["cluster"]] if s["cluster"] < len(text) else ""
            g = Glyph(self.font, s["gid"], ch)
            if ch.isspace():
                g.hidden = True
            self.glyphs.append(g)
            hbpos.append((s["x"], s["y"]))
        self._attach_marks(shaped, hbpos)
        # joining: a glyph joins its predecessor if HarfBuzz put them touching
        for k in range(1, len(self.glyphs)):
            self.glyphs[k].joins = self._touching(k)
        self.layout()

    def _attach_marks(self, shaped, hbpos):
        for g in self.glyphs:
            g.marks = []
        bases = [s for s in shaped if not self.font.is_mark(s["gid"])]
        # visual order: a mark follows (in logical order) its base cluster
        for s in shaped:
            if not self.font.is_mark(s["gid"]):
                continue
            # base = the non-mark glyph with the same cluster, else nearest
            # earlier cluster
            cands = [i for i, b in enumerate(bases) if b["cluster"] == s["cluster"]]
            if not cands:
                cands = [max((i for i, b in enumerate(bases) if b["cluster"] <= s["cluster"]),
                             default=0)]
            i = cands[0]
            bx, by = hbpos[i]
            self.glyphs[i].marks.append([s["gid"], s["x"] - bx, s["y"] - by])

    def _touching(self, k):
        a, b = self.glyphs[k - 1], self.glyphs[k]
        if a.hidden or b.hidden:
            return False
        ea = self.font.anchors(a.gid)[1]
        eb = self.font.anchors(b.gid)[0]
        if ea and eb:
            return True
        if self.font.name(a.gid) in self.font.curs or self.font.name(b.gid) in self.font.curs:
            return False  # the font says how these join, and it says no
        # no curs at all (Amiri): use Unicode joining of the characters
        return _joins_left(a.char) and _joins_right(b.char)

    # -- editing ---------------------------------------------------------

    def find(self, char, nth=0):
        """index of the nth glyph whose source character is char"""
        hits = [i for i, g in enumerate(self.glyphs) if g.char == char]
        return hits[nth]

    def swap(self, i, ref, keep_marks=True):
        g = self.glyphs[i]
        g.gid = self.font.g(ref)
        if not keep_marks:
            g.marks = []
        return self

    def kashida(self, i, length, sag=0.0, synthetic=None, ref="\u0640", thickness=None):
        """Elongate the join after glyph i (between i and i+1 logically) by
        `length` font units.  Uses the font's own tatweel, stretched, when it
        has a drawn one (Amiri); otherwise (Aref Ruqaa's tatweel is an empty
        mark) draws a synthetic stroke whose thickness is measured from the
        two letters it joins, tapering from one to the other, optionally
        sagging by `sag` units in the middle."""
        gid = self.font.g(ref)
        t = Glyph(self.font, gid, "\u0640")
        adv = self.font.advance(gid)
        if synthetic is None:
            synthetic = adv == 0 or self.font.is_mark(gid)
        if synthetic:
            t.bridge = (length, sag, thickness)
        else:
            t.sx = length / adv
        t.joins = True
        self.glyphs.insert(i + 1, t)
        if i + 2 < len(self.glyphs):
            self.glyphs[i + 2].joins = True
        return self

    def stretch(self, i, above, dy):
        """Lengthen glyph i's ascender: every outline point (and mark) higher
        than `above` font units moves up by `dy`."""
        self.glyphs[i].stretches.append((above, dy))
        return self

    def squash(self, i, below, factor):
        """Scale glyph i's descender: points lower than `below` are pulled
        toward it by `factor` (0.5 = half as long; >1 lengthens)."""
        self.glyphs[i].stretches.append((("below", below), factor))
        return self

    def outline(self, i):
        """Glyph i's outline in its own font units, after edits."""
        g = self.glyphs[i]
        rec = self._bridge(i) if g.bridge else self.font.outline(g.gid)
        if not g.stretches:
            return rec
        out = RecordingPen()
        for op, args in rec.value:
            out.value.append((op, tuple(_lift(p, g.stretches) for p in args)))
        return out

    # -- layout ----------------------------------------------------------

    def _entry(self, g):
        if g.bridge:
            return (g.bridge[0], 0)
        e = self.font.anchors(g.gid)[0]
        if e is None and self.join_fallback:
            e = (self.font.advance(g.gid), 0)
        return None if e is None else (e[0] * g.sx, e[1])

    def _exit(self, g):
        if g.bridge:
            return (0, 0)
        x = self.font.anchors(g.gid)[1]
        if x is None and self.join_fallback:
            x = (0, 0)
        return None if x is None else (x[0] * g.sx, x[1])

    def layout(self):
        """Right-to-left: each glyph's entry anchor meets its predecessor's
        exit anchor; a non-joining glyph starts at the pen (the left edge of
        everything so far) on the baseline. As in HarfBuzz with the
        RightToLeft lookup flag, each joined run is then shifted so its
        *last* letter sits on the baseline. Finally nudges apply: a nudge on
        glyph k moves k and every later glyph still joined to it."""
        pen, prev, runs = 0.0, None, []
        for g in self.glyphs:
            adv = g.bridge[0] if g.bridge else self.font.advance(g.gid) * g.sx
            ent = self._entry(g)
            ex = self._exit(prev) if prev else None
            if prev is not None and g.joins and ent and ex:
                g.x = prev.x + ex[0] - ent[0]
                g.y = prev.y + ex[1] - ent[1]
                runs[-1].append(g)
            else:
                g.x, g.y = pen - adv, 0.0
                runs.append([g])
            pen = min(pen, g.x)
            prev = g
        for run in runs:
            dy = run[-1].y if self.font.curs_rtl else run[0].y
            for g in run:
                g.y -= dy
        for run in runs:
            dx = dy = 0.0
            for g in run:
                dx, dy = dx + g.nudge[0], dy + g.nudge[1]
                g.x += dx
                g.y += dy
        return self

    # -- output ----------------------------------------------------------

    def place(self, x, y, size, rotate=0.0, role=None, skip=(), mark_scale=1.0):
        """Return Pieces on the canvas: the word's origin (right edge of
        the first letter, on the baseline) lands at (x, y) px."""
        s = size / self.font.upem
        out = []
        for i, g in enumerate(self.glyphs):
            if g.hidden or i in skip:
                continue
            out.append(Piece(self.font, g.gid, x, y, s, g.x, g.y, g.sx, rotate,
                             role or g.role, tag=f"{i}:{g.char}", rec=self.outline(i)))
            for j, (mg, dx, dy) in enumerate(g.marks):
                if (i, j) in skip:
                    continue
                dy = _lift((0, dy), g.stretches)[1]
                out.append(Piece(self.font, mg, x, y, s, g.x + dx, g.y + dy, 1.0, rotate,
                                 role or "mark", tag=f"{i}.{j}:mark",
                                 rec=_scaled(self.font.outline(mg), mark_scale)))
        return out

    INSET = 45   # font units: how far inside a letter the kashida starts

    def _band(self, i, at_exit):
        """(ymin, ymax) of glyph i's stroke just inside its exit (or entry)
        anchor, relative to the anchor: probe points up and down from the
        anchor until they leave the outline."""
        from fontTools.pens.pointInsidePen import PointInsidePen
        g = self.glyphs[i]
        anc = self._exit(g) if at_exit else self._entry(g)
        if g.bridge or anc is None:
            return None
        ax, ay = anc[0] / g.sx, anc[1]
        x = ax + self.INSET if at_exit else ax - self.INSET
        rec = self.font.outline(g.gid)
        gs = self.font.tt.getGlyphSet()

        def inside(y):
            pen = PointInsidePen(gs, (x, y))
            rec.replay(pen)
            return pen.getResult()
        start = next((ay + d for d in (0, 4, -4, 8, -8, 12, -12, 16, -16, 24, -24, 32, -32,
                                       48, -48, 64, -64) if inside(ay + d)), None)
        if start is None:
            return None
        def run(y, step):
            # walk until outside; skip numerical seams up to 3 steps wide
            while abs(y - start) < 400:
                nxt = next((y + step * k for k in (1, 2, 3) if inside(y + step * k)), None)
                if nxt is None:
                    return y
                y = nxt
            return y
        return run(start, -2) - ay, run(start, 2) - ay

    def _bridge(self, i):
        """Synthetic kashida outline in glyph-local font units."""
        L, sag, thick = self.glyphs[i].bridge
        right = self._band(i - 1, True) if i > 0 else None
        left = self._band(i + 1, False) if i + 1 < len(self.glyphs) else None
        # an end that can't be measured (anchor outside the outline, e.g.
        # a medial lam joined at its foot) tapers to half and doesn't overlap
        e_r = self.INSET if right else 0
        e_l = self.INSET if left else 0
        right = right or (left and (left[0], left[0] + (left[1] - left[0]) / 2)) or (-40, 40)
        left = left or (right[0], right[0] + (right[1] - right[0]) / 2)
        # a probe can run up into a stem (e.g. a lam's entry): then keep the
        # thinner stroke's thickness, anchored on the thick side's bottom
        tr, tl = right[1] - right[0], left[1] - left[0]
        if not (e_r and e_l):
            pass
        elif tr > 1.6 * tl:
            right = (right[0], right[0] + tl)
        elif tl > 1.6 * tr:
            left = (left[0], left[0] + tr)
        thick_mid = thick or 0
        # the bridge runs from x=L (joins the previous letter) to x=0
        n = 32
        top, bot = [], []
        for k in range(n + 1):
            t = k / n                      # 0 at the right end
            x = (L + e_r) - (L + e_r + e_l) * t  # overlaps measured letters
            sm = t * t * (3 - 2 * t)       # smoothstep taper
            lo = right[0] + (left[0] - right[0]) * sm
            hi = right[1] + (left[1] - right[1]) * sm
            bell = 4 * t * (1 - t)
            if thick_mid and hi - lo < thick_mid:
                # swell toward the middle, like a broad nib pulled sideways
                hi = hi + (lo + thick_mid - hi) * (bell ** 0.6)
            dy = -sag * bell
            top.append((x, hi + dy))
            bot.append((x, lo + dy))
        rec = RecordingPen()
        rec.moveTo(top[0])
        for p_ in top[1:]:
            rec.lineTo(p_)
        for p_ in reversed(bot):
            rec.lineTo(p_)
        rec.closePath()
        return rec

    def base_point(self, i, fx, fy, x, y, size, rotate=0.0):
        """Canvas position of font-unit point (fx, fy) relative to glyph i's
        origin, for a word placed with place(x, y, size, rotate)."""
        g = self.glyphs[i]
        s = size / self.font.upem
        return _xf(x, y, s, rotate, g.x + fx * g.sx, g.y + fy)

    def bbox(self, i=None, marks=True):
        """font-unit bbox (xmin, ymin, xmax, ymax), y up, of glyph i or all"""
        bp = BoundsPen(None)
        for k, g in enumerate(self.glyphs):
            if g.hidden or (i is not None and k != i):
                continue
            self.outline(k).replay(
                TransformPen(bp, (g.sx, 0, 0, 1, g.x, g.y)))
            if marks:
                for mg, dx, dy in g.marks:
                    dy = _lift((0, dy), g.stretches)[1]
                    self.font.outline(mg).replay(TransformPen(bp, (1, 0, 0, 1, g.x + dx, g.y + dy)))
        return bp.bounds

    def dump(self):
        for i, g in enumerate(self.glyphs):
            e, x = self.font.anchors(g.gid)
            print(f"{i:2} {g.char!r:5} {g.name:12} x={g.x:7.0f} y={g.y:6.0f} "
                  f"joins={g.joins!s:5} entry={e} exit={x} marks={len(g.marks)}")


def _scaled(rec, k):
    """outline scaled by k about its bbox centre"""
    if k == 1.0:
        return None
    bp = BoundsPen(None)
    rec.replay(bp)
    if not bp.bounds:
        return None
    cx, cy = (bp.bounds[0] + bp.bounds[2]) / 2, (bp.bounds[1] + bp.bounds[3]) / 2
    out = RecordingPen()
    rec.replay(TransformPen(out, (k, 0, 0, k, cx - k * cx, cy - k * cy)))
    return out


def _lift(p, stretches):
    x, y = p
    for edge, dy in stretches:
        if isinstance(edge, tuple):
            if y < edge[1]:
                y = edge[1] + (y - edge[1]) * dy
        elif y > edge:
            y += dy
    return (x, y)


_RIGHT_ONLY = set("اأإآٱدذرزوؤةى")


def _joins_left(ch):
    """does this letter connect to the following (left) letter"""
    return "ؠ" <= ch <= "ۿ" and ch not in _RIGHT_ONLY and ch != "ء" or ch == "ـ"


def _joins_right(ch):
    return "ؠ" <= ch <= "ۿ" and ch != "ء" or ch == "ـ"


def _xf(x, y, s, rot, fx, fy):
    """font units (y up) -> canvas px (y down), rotated by rot degrees about (x, y)"""
    px, py = fx * s, -fy * s
    if rot:
        c, n = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        px, py = px * c - py * n, px * n + py * c
    return x + px, y + py


# ---------------------------------------------------------------- pieces

class Piece:
    """A glyph outline placed on the canvas."""

    def __init__(self, font, gid, x, y, s, fx=0.0, fy=0.0, sx=1.0, rotate=0.0,
                 role="ink", tag="", rec=None):
        self.font, self.gid, self.role, self.tag = font, gid, role, tag
        c, n = (math.cos(math.radians(rotate)), math.sin(math.radians(rotate))) if rotate else (1, 0)
        # glyph point (u, v): font-unit offset (fx + u*sx, fy + v) -> canvas
        a, b = s * sx * c, s * sx * n
        cc, d = s * n, -s * c
        ox, oy = _xf(x, y, s, rotate, fx, fy)
        self.transform = (a, b, cc, d, ox, oy)
        self.rec = RecordingPen()
        (rec or font.outline(gid)).replay(TransformPen(self.rec, self.transform))

    @property
    def path(self):
        p = pathops.Path()
        self.rec.replay(p.getPen())
        return p

    @property
    def bounds(self):
        bp = BoundsPen(None)
        self.rec.replay(bp)
        return bp.bounds


def glyph(font, ref, x, y, size, rotate=0.0, role="ink", anchor="center", sx=1.0):
    """A single free-standing glyph (an alternate, a mark used as ornament...).
    anchor='center' puts the glyph's bbox centre at (x, y); 'origin' puts its
    origin there."""
    font = Font(font) if isinstance(font, str) else font
    gid = font.g(ref)
    s = size / font.upem
    fx = fy = 0.0
    if anchor == "center":
        bp = BoundsPen(None)
        font.outline(gid).replay(bp)
        if bp.bounds:
            x0, y0, x1, y1 = bp.bounds
            fx, fy = -(x0 + x1) / 2 * sx, -(y0 + y1) / 2
    return Piece(font, gid, x, y, s, fx, fy, sx, rotate, role, tag=f"glyph:{font.name(gid)}")


# ---------------------------------------------------------------- composition

def union(pieces):
    """One clean path (nonzero) for a list of Pieces / pathops.Paths."""
    paths = [p.path if isinstance(p, Piece) else p for p in pieces]
    out = pathops.Path()
    if paths:
        pathops.union(paths, out.getPen())
    return out


def path_d(path):
    pen = SVGPathPen(None, ntos=_ntos)
    path.draw(pen)
    return pen.getCommands()


def area(path):
    return abs(path.area) if hasattr(path, "area") else 0.0


def collisions(pieces, others, tol=0.5):
    """(piece, overlap area px²) for each of `pieces` that touches `others`."""
    other = union(others)
    hits = []
    for p in pieces:
        inter = pathops.op(p.path, other, pathops.PathOp.INTERSECTION)
        a = area(inter)
        if a > tol:
            hits.append((p, a))
    return hits


class Composition:
    def __init__(self, w, h, bg="#f7f3ea"):
        self.w, self.h, self.bg = w, h, bg
        self.pieces = []
        self.extra = []      # raw svg snippets (frames, stars, guides)
        self.colors = {"ink": "#0f4c4a", "mark": "#0f4c4a", "gold": "#b8862b",
                       "ornament": "#b8862b", "glow": "#e9d7a8", "glow2": "#efe2bf"}
        self.under = ["glow2", "glow"]   # roles painted first, behind everything

    def add(self, *items):
        for it in items:
            if isinstance(it, (list, tuple)):
                self.pieces.extend(it)
            else:
                self.pieces.append(it)
        return self

    def svg(self, extra_after=""):
        roles = [r for r in self.under if any(p.role == r for p in self.pieces)]
        for p in self.pieces:
            if p.role not in roles:
                roles.append(p.role)
        body = []
        for r in roles:
            u = union([p for p in self.pieces if p.role == r])
            body.append(f'<path data-role="{r}" fill="{self.colors.get(r, r)}" d="{path_d(u)}"/>')
        bg = f'<rect width="{self.w}" height="{self.h}" fill="{self.bg}"/>' if self.bg else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w:.0f} {self.h:.0f}" '
                f'width="{self.w:.0f}" height="{self.h:.0f}">{bg}\n' + "\n".join(self.extra) + "\n"
                + "\n".join(body) + "\n" + extra_after + "</svg>\n")

    def bounds(self, roles=None):
        bp = BoundsPen(None)
        for p in self.pieces:
            if roles is None or p.role in roles:
                p.rec.replay(bp)
        return bp.bounds

    def transform(self, t):
        """apply an affine (a, b, c, d, e, f) to every piece"""
        for p in self.pieces:
            rec = RecordingPen()
            p.rec.replay(TransformPen(rec, t))
            p.rec = rec

    def rotate(self, deg, cx, cy):
        c, n = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        self.transform((c, n, -n, c, cx - c * cx + n * cy, cy - n * cx - c * cy))

    def fit(self, margin):
        """Shift everything so the content bbox sits `margin` px from each
        edge, resizing the canvas. Returns the shift (dx, dy)."""
        x0, y0, x1, y1 = self.bounds()
        dx, dy = margin - x0, margin - y0
        for p in self.pieces:
            rec = RecordingPen()
            p.rec.replay(TransformPen(rec, (1, 0, 0, 1, dx, dy)))
            p.rec = rec
        self.w, self.h = x1 - x0 + 2 * margin, y1 - y0 + 2 * margin
        return dx, dy


# ---------------------------------------------------------------- self-test

def _selftest():
    """Our anchor-driven layout must reproduce HarfBuzz for unmodified text."""
    ar = f"{FONTS}/arabic-ofl"
    ok = True
    for path in (f"{ar}/arefruqaa/ArefRuqaa-Regular.ttf", f"{ar}/arefruqaa/ArefRuqaa-Bold.ttf",
                 f"{ar}/amiri/Amiri-Regular.ttf", f"{ar}/amiri/Amiri-Bold.ttf"):
        f = Font(path)
        w = Word(f, "العلم نور")
        shaped, width = f.shape("العلم نور")
        # hb positions are relative to the visual left edge; ours to the right
        bases = [s for s in shaped if not f.is_mark(s["gid"])]
        worst = 0
        for g, s in zip(w.glyphs, bases):
            worst = max(worst, abs(g.x - (s["x"] - width)), abs(g.y - s["y"]))
        print(f"{os.path.basename(path):24} max deviation from HarfBuzz: {worst:.0f} units")
        ok &= worst <= 30  # kerning is ignored on purpose
    return ok


# ================================================================ builds
# Everything below uses the layer above to make the files in
# brand/concepts/stacked/.  `uv run brand/tools/stack.py build [name ...]`

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "concepts", "stacked")
AR = f"{FONTS}/arabic-ofl"
RUQAA = f"{AR}/arefruqaa/ArefRuqaa-Regular.ttf"
RUQAA_B = f"{AR}/arefruqaa/ArefRuqaa-Bold.ttf"
AMIRI = f"{AR}/amiri/Amiri-Regular.ttf"
AMIRI_B = f"{AR}/amiri/Amiri-Bold.ttf"
INK, INK_DEEP, GOLD, GOLD_SOFT, PAPER = "#0f4c4a", "#0c2f2e", "#b8862b", "#e9d7a8", "#f7f3ea"
TEXT = "العلم نور"

from compose import arch, arch_y, star8  # noqa: E402  (the site's arch, khatam)


def render(comp, name, width=900, extra=""):
    import subprocess
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p + ".svg", "w") as f:
        f.write(comp.svg(extra))
    subprocess.run(["rsvg-convert", "-w", str(width), p + ".svg", "-o", p + ".png"], check=True)
    print("wrote", p + ".png")
    return p + ".png"


def label(x, y, text, size=15, fill="#666", anchor="start"):
    return (f'<text x="{x}" y="{y}" font-family="monospace" font-size="{size}" '
            f'fill="{fill}" text-anchor="{anchor}">{text}</text>')


def specimens():
    """Row per font x feature setting / kashida placement."""
    rows = []
    for fp, tag in ((RUQAA_B, "Ruqaa Bold"), (AMIRI_B, "Amiri Bold")):
        for feat in [None, "ss01", "ss02", "ss03", "ss04", "ss05", "ss06", "ss07", "ss08", "jalt"]:
            rows.append((fp, f"{tag} {feat or 'default'}", TEXT, {feat: True} if feat else {}, None))
        f = Font(fp)
        for i, desc in ((2, "kashida after ع"), (3, "kashida after ل"), (6, "kashida after ن")):
            rows.append((fp, f"{tag} {desc}", TEXT, {}, i))
    W, rh = 1300, 150
    comp = Composition(W, rh * len(rows) + 20)
    labels = []
    seen = {}
    for k, (fp, desc, text, feats, kash) in enumerate(rows):
        w = Word(fp, text, feats)
        if kash is not None:
            w.kashida(kash, 900).layout()
        names = " ".join(g.name for g in w.glyphs)
        same = seen.get((fp, names))
        seen.setdefault((fp, names), desc)
        y = 20 + k * rh + 105
        comp.add(w.place(W - 40, y, 90))
        labels.append(label(20, y - 40, desc))
        labels.append(label(20, y - 18, "= identical to " + same if same else "", 12, "#a33"))
    return comp, "".join(labels)


def alternates(font, letters="العمنور", contexts=None):
    """Every glyph reachable from the forms these letters take in shaping,
    through GSUB single / multiple / alternate substitutions (including the
    ones nested inside contextual lookups), with the features that reach
    them. Returns {letter: [(glyphname, via_feature_or_None), ...]}.
    Glyph names in these Google Fonts builds are stripped (glyph01234), so
    the lookups are the only map from a letter to its alternates."""
    import collections
    f = Font(font) if isinstance(font, str) else font
    g = f.tt["GSUB"].table
    feats = collections.defaultdict(set)
    for fr in g.FeatureList.FeatureRecord:
        for li in fr.Feature.LookupListIndex:
            feats[li].add(fr.FeatureTag)

    def sub(lk, st):
        return (st.ExtensionLookupType, st.ExtSubTable) if lk.LookupType == 7 else (lk.LookupType, st)

    def nested(t, st):
        out = [r.LookupListIndex for r in getattr(st, "SubstLookupRecord", None) or []]
        for attr in ("ChainSubRuleSet", "SubRuleSet", "ChainSubClassSet", "SubClassSet"):
            for rs in getattr(st, attr, None) or []:
                for r in (rs and (getattr(rs, "ChainSubRule", None) or getattr(rs, "SubRule", None)
                                  or getattr(rs, "ChainSubClassRule", None)
                                  or getattr(rs, "SubClassRule", None))) or []:
                    out += [x.LookupListIndex for x in r.SubstLookupRecord]
        return out
    changed = True
    while changed:                      # nested lookups inherit callers' features
        changed = False
        for i, lk in enumerate(g.LookupList.Lookup):
            for st in lk.SubTable:
                for n in nested(*sub(lk, st)):
                    if not feats[i] <= feats[n]:
                        feats[n] |= feats[i]
                        changed = True
    edges = collections.defaultdict(list)
    for i, lk in enumerate(g.LookupList.Lookup):
        tag = ",".join(sorted(feats[i])) or f"lookup{i}"
        for st in lk.SubTable:
            t, st = sub(lk, st)
            if t == 1:
                for a, b in st.mapping.items():
                    edges[a].append((b, tag))
            elif t == 2:
                for a, bs in st.mapping.items():
                    edges[a] += [(b, tag + "/mult") for b in bs]
            elif t == 3:
                for a, bs in st.alternates.items():
                    edges[a] += [(b, tag + "/alt") for b in bs]
    contexts = contexts or ["العلم نور", "علم", "ال", "لم", "نور", "نو", "ور", "بعب", "بلب",
                            "بمب", "بنب", "لا", "نون", "مم", "عل", "لع", "الله",
                            "ع", "ل", "م", "ن", "و", "ر", "ا"]
    out = {}
    for ch in letters:
        seeds = []
        for t in contexts:
            for s in f.shape(t)[0]:
                if t[s["cluster"]] == ch and f.name(s["gid"]) not in seeds:
                    seeds.append(f.name(s["gid"]))
        found = [(n, None) for n in seeds]
        seen = set(seeds)
        todo = list(seeds)
        while todo:
            a = todo.pop(0)
            for b, tag in edges.get(a, ()):
                if b not in seen and b != "uni0640" and not f.is_mark(f.gid[b]):
                    seen.add(b)
                    todo.append(b)
                    found.append((b, tag))
        out[ch] = found
    return out


def alternates_sheet(font, name):
    alts = alternates(font)
    f = Font(font)
    cell, cols = 130, 12
    comp = Composition(40 + cols * cell, 10)
    labels, y = [], 0
    txt = []
    for ch, items in alts.items():
        labels.append(label(8, y + 26, ch, 22, GOLD))
        txt.append(f"{ch}: " + ", ".join(n + (f" [{t}]" if t else "") for n, t in items))
        for k, (n, tag) in enumerate(items):
            cx, cy = 40 + (k % cols) * cell, y + (k // cols) * cell
            b = BoundsPen(None)
            f.outline(f.gid[n]).replay(b)
            if not b.bounds:
                continue
            ext = max(b.bounds[2] - b.bounds[0], b.bounds[3] - b.bounds[1])
            comp.add(glyph(f, n, cx + cell / 2, cy + 62, min(80, 110 * f.upem / ext)))
            labels.append(f'<rect x="{cx + 2}" y="{cy + 2}" width="{cell - 4}" height="{cell - 4}" '
                          f'fill="none" stroke="#ddd"/>')
            labels.append(label(cx + 6, cy + cell - 8, n.replace("glyph", "g") + " " + (tag or ""), 11))
        y += -(-len(items) // cols) * cell + 10
    comp.h = y
    render(comp, f"specimens/{name}", 1600, "".join(labels))
    with open(os.path.join(OUT, "specimens", name + ".txt"), "w") as fh:
        fh.write("\n".join(txt) + "\n")


def build_specimens():
    alternates_sheet(RUQAA_B, "ruqaa_alternates")
    alternates_sheet(AMIRI_B, "amiri_alternates")
    comp, extra = specimens()
    render(comp, "specimens/phrase_features", 1300, extra)


def star_piece(cx, cy, r, role="gold", inner=0.765, rot=0.0):
    """star8 as a Piece so it unions / collision-checks like a glyph."""
    rec = RecordingPen()
    pts = []
    for k in range(16):
        a = math.radians(rot + k * 22.5 - 90)
        rr = r if k % 2 == 0 else r * inner
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    rec.moveTo(pts[0])
    for p_ in pts[1:]:
        rec.lineTo(p_)
    rec.closePath()
    pc = Piece.__new__(Piece)
    pc.font, pc.gid, pc.role, pc.tag, pc.rec = None, None, role, "star", rec
    return pc


def harakah(font, ch, x, y, size, rotate=0.0, role="mark"):
    """A vowel mark used as a free-standing piece (centred at x, y)."""
    return glyph(font, ch, x, y, size, rotate, role)


# ---- 1. Amiri, Thuluth-flavoured: نور nested in a court opened in العلم

def _px(word, i, fx, fy, x, y, S):
    return word.base_point(i, fx, fy, x, y, S)


def bounds_of(pieces, tag_prefix):
    """bbox of the placed pieces whose tag starts with tag_prefix"""
    bp = BoundsPen(None)
    for p in pieces:
        if p.tag.startswith(tag_prefix):
            p.rec.replay(bp)
    return bp.bounds


def check(comp, groups, gap=0.0):
    """Print overlaps between groups of pieces that must stay apart, e.g.
    two words, or a vowel and the letters. gap>0 grows the test (px)."""
    names = list(groups)
    bad = 0
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            for p, ar in collisions(groups[a], groups[b]):
                print(f"  ! {a} {p.tag} touches {b} ({ar:.0f} px²)")
                bad += 1
    return bad


def amiri_thuluth():
    S = 300                     # px per em for العلم
    A = Word(AMIRI_B, "العلم")
    A.kashida(2, 1000)          # ع ـــــ ل : opens the court for نور
    A.layout()
    for i in (0, 1, 4):         # alif, lam of al-, lam of ilm
        A.stretch(i, 300, 330)
    B = Word(AMIRI_B, "ٮور")    # dotless noon: its dot becomes the star
    k = 0.84
    ax0, base = 1000, 800
    comp = Composition(1200, 1100)
    pa = A.place(ax0, base, S)
    lam1, lam4, ain, kash, meem = (bounds_of(pa, t) for t in ("1:", "4:", "2:", "3:", "5:"))
    Sb = S * k
    bx0, by0, bx1, by1 = B.bbox(marks=False)
    bw = (bx1 - bx0) * Sb / 1000
    # نور: ر tail toward lam 4, floor just clear of the kashida's top
    bx = lam4[2] + 26 + bw - bx1 * Sb / 1000
    bby = kash[1] - 30 + by0 * Sb / 1000
    pb = B.place(bx, bby, Sb)
    noon = bounds_of(pb, "0:")
    ra = bounds_of(pb, "2:")
    star = ((noon[0] + noon[2]) / 2 + 4, noon[1] - 42)
    ps = [star_piece(*star, 26)]
    m, hs = AMIRI_B, 200
    hv = [
        harakah(m, "\u0652", (lam1[0] + lam1[2]) / 2 - 8, lam1[1] - 50, hs),   # sukun on ل of al-
        harakah(m, "\u0650", (ain[0] + ain[2]) / 2 + 6, ain[3] + 40, hs, -6),  # kasra under ع
        harakah(m, "\u0652", (lam4[0] + lam4[2]) / 2 + 4, lam4[1] - 50, hs),   # sukun on ل of ilm
        harakah(m, "\u064F", lam4[0] - 52, meem[1] - 20, hs),                  # damma on م
        harakah(m, "\u064F", star[0] + 6, star[1] - 72, hs * .9),              # damma on ن
        harakah(m, "\u064C", (ra[0] + ra[2]) / 2 + 10, ra[1] - 64, hs * .9),   # tanween on ر
    ]
    comp.add(pa, pb, ps, hv)
    print("amiri_thuluth checks:")
    check(comp, {"العلم": pa, "نور": pb, "star": ps, "harakat": hv})
    return comp


def build_amiri_thuluth():
    comp = amiri_thuluth()
    comp.fit(70)
    render(comp, "amiri_thuluth")


# ---- 2. Aref Ruqaa with a swash kashida: نور rests in the bowl of العلم

def ruqaa_swash(L=1550, sag=180, k=0.84, tilt=5.0, lift=14, shift=-12):
    S = 260
    A = Word(RUQAA_B, "العلم")
    A.kashida(2, L, sag=sag, thickness=100).layout()
    B = Word(RUQAA_B, "نور")
    ax0, base = 1150, 700
    comp = Composition(1300, 1000)
    pa = A.place(ax0, base, S)
    bowl = bounds_of(pa, "3:")
    Sb = S * k
    bx0, by0, bx1, by1 = B.bbox(marks=False)
    bw = (bx1 - bx0) * Sb / 1000
    cx = (bowl[0] + bowl[2]) / 2
    # bottom of نور's tails just above the bowl's lowest point
    bby = bowl[3] - (bowl[3] - bowl[1]) - lift + by0 * Sb / 1000
    bx = cx + bw / 2 - bx1 * Sb / 1000 + shift
    pb = B.place(bx, bby, Sb, skip={(0, 0)})          # drop the noon's dot...
    dot = B.place(bx, bby, Sb)
    dot = [p for p in dot if p.tag == "0.0:mark"][0].bounds
    ps = [star_piece((dot[0] + dot[2]) / 2, (dot[1] + dot[3]) / 2 - 8, 25)]  # ...it is the star
    comp.add(pa, pb, ps)
    comp.rotate(tilt, ax0, base)
    print("ruqaa_swash checks:")
    check(comp, {"العلم": pa, "نور": pb, "star": ps})
    return comp


def build_ruqaa_swash():
    comp = ruqaa_swash()
    comp.fit(70)
    render(comp, "ruqaa_swash")


# ---- 3. Amiri two-tier: نور tucked under العلم, framed by the meem's tail

def clear(a, b, gap):
    """True if pieces b stay at least ~gap px away from pieces a (tested by
    nudging b in 8 directions)."""
    ua = union(a)
    ub = union(b)
    for dx, dy in ((gap, 0), (-gap, 0), (0, gap), (0, -gap),
                   (gap * .7, gap * .7), (-gap * .7, gap * .7),
                   (gap * .7, -gap * .7), (-gap * .7, -gap * .7)):
        moved = pathops.Path()
        ub.draw(TransformPen(moved.getPen(), (1, 0, 0, 1, dx, dy)))
        if area(pathops.op(ua, moved, pathops.PathOp.INTERSECTION)) > 0.5:
            return False
    return True


def amiri_tiers(k=0.9, kash=160, gap=24, star_r=24, tail=0.55, lift=0):
    S = 300
    A = Word(AMIRI_B, "العلم")
    for i in (0, 1, 3):
        A.stretch(i, 300, 200)
    A.squash(4, -240, tail)                # shorten the meem's tail
    B = Word(AMIRI_B, "ٮور")
    B.kashida(0, kash).layout()
    ax0, base = 1000, 500
    comp = Composition(1200, 1100)
    pa = A.place(ax0, base, S)
    alif = bounds_of(pa, "0:")
    Sb = S * k
    bx0, by0, bx1, by1 = B.bbox(marks=False)
    # نور hangs from العلم: right edge under the alif's foot (reading order:
    # it must never start right of the alif); slide it up until it would
    # touch, shrinking only if it can't fit at all.
    while True:
        bx = alif[2] - 6 - bx1 * Sb / 1000
        y = base + 600
        pb = B.place(bx, y, Sb)
        if not clear(pa, pb, gap):
            Sb *= 0.97
            continue
        while clear(pa, B.place(bx, y - 6, Sb), gap) and y > base:
            y -= 6
        pb = B.place(bx, y + lift, Sb)
        break
    print(f"  نور at {Sb / S:.2f} of العلم")
    noon = bounds_of(pb, "0:")
    star = ((noon[0] + noon[2]) / 2 - 2, noon[1] - 40)
    ps = [star_piece(*star, star_r)]
    comp.add(pa, pb, ps)
    print("amiri_tiers checks:")
    check(comp, {"العلم": pa, "نور": pb, "star": ps})
    return comp


def build_amiri_tiers():
    comp = amiri_tiers()
    comp.fit(70)
    render(comp, "amiri_tiers")


# ---- 4. Mihrab: the court composition inside the site's arch; the dot of
#      نور hangs from the apex as the lamp of the niche (24:35)

def mihrab(aw=640, ah=820, gap=64, S=220, kash=1350, k=0.98, tail=0.5, floor=130, noon_shift=30):
    W, H = aw + 120, ah + 110
    ax, ay = 60, 50
    apex = (ax + aw / 2, ay)
    base = ay + ah - floor
    s = S / 1000
    comp = Composition(W, H)
    comp.colors["paper"] = PAPER

    def build(x0):
        A = Word(AMIRI_B, "العلم")
        A.kashida(2, kash).layout()
        A.squash(5, -240, tail)              # keep the meem's tail inside
        for i in (0, 1, 4):                  # stems rise to `gap` under the arch
            b = A.bbox(i, marks=False)
            cx = x0 + (b[0] + b[2]) / 2 * s
            target = arch_y(cx, ax, ay, aw, ah) + gap
            A.stretch(i, 300, (base - b[3] * s - target) / s)
        pa = A.place(x0, base, S, role="paper")
        B = Word(AMIRI_B, "ٮور")
        lam1, lam4, kashp = bounds_of(pa, "1:"), bounds_of(pa, "4:"), bounds_of(pa, "3:")
        Sb = S * k
        c0, cy0, c1, cy1 = B.bbox(marks=False)
        bw = (c1 - c0) * Sb / 1000
        # the noon (and so the star) at the centre of the court
        nb = B.bbox(0, marks=False)
        court_c = (lam1[0] + lam4[2]) / 2
        bx = court_c - (nb[0] + nb[2]) / 2 * Sb / 1000 + noon_shift
        bby = kashp[1] - 26 + cy0 * Sb / 1000
        pb = B.place(bx, bby, Sb, role="paper")
        noon = bounds_of(pb, "0:")
        star = ((noon[0] + noon[2]) / 2 - 2, noon[1] - 46)
        return pa, pb, star

    # place so the star (the noon's dot) hangs straight under the apex
    bx0, _, bx1, _ = Word(AMIRI_B, "العلم").kashida(2, kash).layout().bbox(marks=False)
    x0 = ax + aw / 2 - (bx0 + bx1) / 2 * s
    for _ in range(3):
        pa, pb, star = build(x0)
        x0 += apex[0] - star[0]
    pa, pb, star = build(x0)
    ps = [star_piece(*star, 24)]
    comp.extra += [
        f'<path fill="{INK}" d="{arch(ax, ay, aw, ah)}"/>',
        f'<path fill="none" stroke="{GOLD}" stroke-width="2" d="{arch(ax - 16, ay - 20, aw + 32, ah + 20)}"/>',
    ]
    chain = (f'<path fill="none" stroke="{GOLD}" stroke-width="2.2" '
             f'd="M{apex[0]:.1f} {apex[1] + 22:.1f} V{star[1] - 24:.1f}"/>')
    comp.add(pa, pb, ps)
    print("mihrab checks:")
    check(comp, {"العلم": pa, "نور": pb, "star": ps})
    x0_, y0_, x1_, y1_ = comp.bounds(roles=["paper"])
    print(f"  letters span x {x0_:.0f}-{x1_:.0f} (arch {ax}-{ax + aw}, centre {apex[0]:.0f}, "
          f"letters centre {(x0_ + x1_) / 2:.0f}), bottom {y1_:.0f} (arch {ay + ah})")
    return comp, chain


def build_mihrab():
    comp, chain = mihrab()
    render(comp, "mihrab", extra=chain)


# ================================================================ round 3
# The dot of نور as a lantern.  Every lantern is flat: solid gold #b8862b,
# optionally a gold-soft #e9d7a8 glow shape behind; holes are real holes
# (path difference), so they show whatever is behind (paper or the arch).

def _path(draw):
    p = pathops.Path()
    draw(p.getPen())
    return p


def _poly(pts):
    def d(pen):
        pen.moveTo(pts[0])
        for q in pts[1:]:
            pen.lineTo(q)
        pen.closePath()
    return _path(d)


def _circle(cx, cy, r):
    k = 0.5523 * r

    def d(pen):
        pen.moveTo((cx + r, cy))
        pen.curveTo((cx + r, cy + k), (cx + k, cy + r), (cx, cy + r))
        pen.curveTo((cx - k, cy + r), (cx - r, cy + k), (cx - r, cy))
        pen.curveTo((cx - r, cy - k), (cx - k, cy - r), (cx, cy - r))
        pen.curveTo((cx + k, cy - r), (cx + r, cy - k), (cx + r, cy))
        pen.closePath()
    return _path(d)


def _star(cx, cy, r, inner=0.765, rot=0.0):
    pts = []
    for k in range(16):
        a = math.radians(rot + k * 22.5 - 90)
        rr = r if k % 2 == 0 else r * inner
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return _poly(pts)


def _op(a, b, op):
    return pathops.op(a, b, op)


def _minus(a, *bs):
    for b in bs:
        a = _op(a, b, pathops.PathOp.DIFFERENCE)
    return a


def _xform(path, t):
    return _path(lambda pen: path.draw(TransformPen(pen, t)))


def _piece(path, role, tag):
    pc = Piece.__new__(Piece)
    pc.font, pc.gid, pc.role, pc.tag = None, None, role, tag
    pc.rec = RecordingPen()
    path.draw(pc.rec)
    return pc


class Lantern:
    """A dot-lantern: pieces plus its geometry. `top` is where a chain
    attaches; `centre` is the optical centre (what must sit over the tooth)."""

    def __init__(self, pieces, top, bottom, centre):
        self.pieces, self.top, self.bottom, self.centre = pieces, top, bottom, centre


def _fanous_paths(cx, y0, h):
    """Fanous / mishkat silhouette, top at y0, height h: finial ring, onion
    cap, faceted glass body with an eight-point star cut out, base, drop."""
    u = h
    X = lambda a: cx + a * u            # noqa: E731
    Y = lambda b: y0 + b * u            # noqa: E731
    ring = _minus(_circle(X(0), Y(0.055), 0.055 * u), _circle(X(0), Y(0.055), 0.026 * u))
    cap = _path(lambda pen: (pen.moveTo((X(-0.27), Y(0.305))),
                             pen.curveTo((X(-0.29), Y(0.215)), (X(-0.07), Y(0.19)), (X(0), Y(0.118))),
                             pen.curveTo((X(0.07), Y(0.19)), (X(0.29), Y(0.215)), (X(0.27), Y(0.305))),
                             pen.closePath()))
    band = _poly([(X(-0.31), Y(0.32)), (X(0.31), Y(0.32)), (X(0.29), Y(0.36)), (X(-0.29), Y(0.36))])
    body = _poly([(X(-0.23), Y(0.385)), (X(0.23), Y(0.385)), (X(0.335), Y(0.575)),
                  (X(0.23), Y(0.79)), (X(-0.23), Y(0.79)), (X(-0.335), Y(0.575))])
    star = _star(X(0), Y(0.5875), 0.165 * u)
    body = _minus(body, star)
    base = _poly([(X(-0.27), Y(0.815)), (X(0.27), Y(0.815)), (X(0.25), Y(0.855)), (X(-0.25), Y(0.855))])
    drop = _path(lambda pen: (pen.moveTo((X(-0.15), Y(0.875))), pen.lineTo((X(0.15), Y(0.875))),
                              pen.curveTo((X(0.12), Y(0.93)), (X(0.03), Y(0.96)), (X(0), Y(1.0))),
                              pen.curveTo((X(-0.03), Y(0.96)), (X(-0.12), Y(0.93)), (X(-0.15), Y(0.875))),
                              pen.closePath()))
    return [ring, cap, band, body, base, drop], (X(0), Y(0.5875))


def lantern_fanous(cx, bottom, h, glow=False):
    """(a) fanous silhouette with the star cut out of its glass. With glow,
    the whole thing is lifted so the glow's tip, not the lantern, ends at
    `bottom` (the glow must clear the letter too)."""
    y0 = bottom - h - (0.11 * h if glow else 0)
    paths, c = _fanous_paths(cx, y0, h)
    pieces = []
    if glow:
        # a pointed (vesica) glow, echoing the arch: two circles intersected
        gh, gw = 1.18 * h, 0.92 * h
        r = (gh * gh / 4 + gw * gw / 4) / gw
        gc = (c[0], y0 + 0.5 * h + 0.02 * h)
        ves = _op(_circle(gc[0] - (r - gw / 2), gc[1], r), _circle(gc[0] + (r - gw / 2), gc[1], r),
                  pathops.PathOp.INTERSECTION)
        pieces.append(_piece(ves, "glow", "glow"))
    pieces += [_piece(p, "gold", "lantern") for p in paths]
    return Lantern(pieces, y0, bottom, c)


def lantern_glass(cx, bottom, h, rays=True):
    """(b) a glass mosque lamp (flared neck, round body, foot) drawn as a
    thin gold outline, with the star burning inside it and a few fine rays
    (24:35: 'the lamp is in a glass, the glass as if a brilliant star')."""
    u = h
    y0 = bottom - h
    X = lambda a: cx + a * u            # noqa: E731
    Y = lambda b: y0 + b * u            # noqa: E731
    t = 0.05 * u                        # glass line weight

    def lamp(i):
        # i = inset (0 = outer edge); symmetric outline built right half first
        r = [(0.31 - i, 0.10 + i * 0.6), (0.24 - i, 0.22), (0.15 - i, 0.36),
             (0.30 - i, 0.47), (0.36 - i, 0.62), (0.30 - i, 0.78 - i * 0.3),
             (0.16 - i, 0.86 - i), (0.12 - i, 0.90 - i)]
        pts = [(X(x), Y(y)) for x, y in r] + [(X(-x), Y(y)) for x, y in reversed(r)]
        return pts

    def smooth(pts):
        def d(pen):
            n = len(pts)
            pen.moveTo(((pts[-1][0] + pts[0][0]) / 2, (pts[-1][1] + pts[0][1]) / 2))
            for k in range(n):
                p0, p1 = pts[k], pts[(k + 1) % n]
                pen.qCurveTo(p0, ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2))
            pen.closePath()
        return _path(d)
    outer = smooth(lamp(0))
    inner = smooth(lamp(t / u))
    glass = _minus(outer, inner)
    rim = _poly([(X(-0.33), Y(0.085)), (X(0.33), Y(0.085)), (X(0.31), Y(0.115)), (X(-0.31), Y(0.115))])
    foot = _poly([(X(-0.17), Y(0.955)), (X(0.17), Y(0.955)), (X(0.19), Y(1.0)), (X(-0.19), Y(1.0))])
    # hanging cords from the rim to a ring above
    ring = _minus(_circle(X(0), Y(0.02), 0.025 * u), _circle(X(0), Y(0.02), 0.011 * u))
    cords = [_poly([(X(sx * 0.30), Y(0.09)), (X(sx * 0.30 - sx * 0.012), Y(0.09)),
                    (X(0), Y(0.04)), (X(sx * 0.012), Y(0.04))]) for sx in (-1, 1)]
    star_c = (X(0), Y(0.625))
    star = _star(*star_c, 0.165 * u)
    ps = [_piece(x, "gold", "lamp") for x in [glass, rim, foot, ring, *cords, star]]
    if rays:
        for sx in (-1, 1):
            for deg, ln in ((-28, 0.11), (0, 0.15), (28, 0.11)):
                a = math.radians(deg)
                r0 = 0.44 * u
                dx, dy = sx * math.cos(a), math.sin(a)
                w = 0.013 * u
                p0 = (star_c[0] + dx * r0, star_c[1] + dy * r0)
                p1 = (star_c[0] + dx * (r0 + ln * u), star_c[1] + dy * (r0 + ln * u))
                n = (-dy, dx)
                ps.append(_piece(_poly([(p0[0] + n[0] * w, p0[1] + n[1] * w), p1,
                                        (p0[0] - n[0] * w, p0[1] - n[1] * w)]), "gold", "ray"))
    return Lantern(ps, y0, bottom, star_c)


def _amiri_dot():
    """The dot of Amiri Bold's initial noon, as a path in font units: the
    dotted glyph minus its dotless twin."""
    f = Font(AMIRI_B)
    dotted = f.shape("نو")[0][0]["gid"]
    dotless = f.shape("ٮو")[0][0]["gid"]
    a, b = pathops.Path(), pathops.Path()
    f.outline(dotted).replay(a.getPen())
    f.outline(dotless).replay(b.getPen())
    return _minus(a, b)


def lantern_nuqta(cx, bottom, h, halo=True):
    """(d) the noon's own dot (Amiri's pen-made nuqta), scaled up, with the
    star cut out of it; an echo of the same nuqta outline as its halo."""
    dot = _amiri_dot()
    x0, y0, x1, y1 = dot.bounds
    dh = y1 - y0
    outer = 1.5 if halo else 1.0
    k = h / (dh * outer)

    def place(scale):
        # centre the nuqta at (cx, cy) with font y up -> canvas y down
        cy = bottom - h / 2
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        return _xform(dot, (k * scale, 0, 0, -k * scale, cx - mx * k * scale, cy + my * k * scale))
    cy = bottom - h / 2
    body = place(1.0)
    star_r = 0.30 * dh * k
    ps = [_piece(_minus(body, _star(cx, cy, star_r)), "gold", "nuqta")]
    if halo:
        ring = _minus(place(1.5), place(1.36))
        ps.append(_piece(ring, "gold", "halo"))
    return Lantern(ps, bottom - h, bottom, (cx, cy))


def chain_pieces(x, y_top, y_bottom, link=12.0, w=2.4, role="gold"):
    """A hanging chain of alternating oval and edge-on links."""
    ps = []
    y = y_top
    k = 0
    while y + link <= y_bottom + 0.5:
        if k % 2 == 0:
            o = _minus(_xform(_circle(0, 0, 1), (link * 0.32, 0, 0, link * 0.62, x, y + link / 2)),
                       _xform(_circle(0, 0, 1), (link * 0.32 - w, 0, 0, link * 0.62 - w, x, y + link / 2)))
        else:
            o = _poly([(x - w / 2, y - 1), (x + w / 2, y - 1), (x + w / 2, y + link + 1), (x - w / 2, y + link + 1)])
        ps.append(_piece(o, role, "chain"))
        y += link * 0.82
        k += 1
    if y < y_bottom:
        ps.append(_piece(_poly([(x - w / 2, y), (x + w / 2, y), (x + w / 2, y_bottom), (x - w / 2, y_bottom)]),
                         role, "chain"))
    return ps


def make_lantern(kind, cx, bottom, scale):
    """kind in a/b/c/d; scale = the round-2 star's diameter (px) it replaces."""
    if kind == "a":
        return lantern_fanous(cx, bottom, 2.3 * scale)
    if kind == "b":
        return lantern_glass(cx, bottom, 2.5 * scale)
    if kind == "c":
        return lantern_fanous(cx, bottom, 2.6 * scale, glow=True)
    if kind == "d":
        return lantern_nuqta(cx, bottom, 1.55 * scale, halo=False)
    raise KeyError(kind)


LANTERNS = {"a": "fanous, star cut out", "b": "star in a glass mosque lamp, fine rays",
            "c": "bigger fanous with a pointed glow", "d": "the nuqta itself, star cut out"}


R3 = os.path.join(OUT, "round3")
STAR_D = 48        # the round-2 star's diameter, px: lanterns are sized from it


def tiers3(kind, k=0.9, kash=160, gap=24, tail=0.55, shift=0, dot_gap=12, verbose=True, size=1.0):
    """amiri_tiers with the dot of نور as lantern `kind`. نور drops (never
    moves right: reading order) until both it and its lantern clear العلم."""
    S = 300
    A = Word(AMIRI_B, "العلم")
    for i in (0, 1, 3):
        A.stretch(i, 300, 200)
    A.squash(4, -240, tail)
    B = Word(AMIRI_B, "ٮور")
    B.kashida(0, kash).layout()
    ax0, base = 1000, 500
    comp = Composition(1200, 1300)
    pa = A.place(ax0, base, S)
    alif = bounds_of(pa, "0:")
    Sb = S * k
    bx1 = B.bbox(marks=False)[2]
    bx = alif[2] - 6 - shift - bx1 * Sb / 1000

    def at(y):
        pb = B.place(bx, y, Sb)
        noon = bounds_of(pb, "0:")
        L = make_lantern(kind, (noon[0] + noon[2]) / 2 - 2, noon[1] - dot_gap, STAR_D * size)
        return pb, L
    y = base + 150
    while True:
        pb, L = at(y)
        if clear(pa, pb, gap) and clear(pa, L.pieces, gap):
            break
        y += 4
    comp.add(L.pieces, pa, pb)
    if verbose:
        print(f"tiers3/{kind}: نور baseline {y - base:.0f}px below العلم's")
        check(comp, {"العلم": pa, "نور": pb, "lantern": L.pieces})
    return comp


def mihrab3(kind, aw=640, ah=820, gap=64, S=220, kash=1350, k=0.98, tail=0.5, floor=130,
            noon_shift=-10, dot_gap=12, chain=True, verbose=True, size=1.0, chain_w=2.4,
            arch_line=2.0):
    """mihrab with the dot of نور as lantern `kind`, hung from the apex."""
    W, H = aw + 120, ah + 110
    ax, ay = 60, 50
    apex = (ax + aw / 2, ay)
    base = ay + ah - floor
    s = S / 1000
    comp = Composition(W, H)
    comp.colors["paper"] = PAPER

    def build(x0):
        A = Word(AMIRI_B, "العلم")
        A.kashida(2, kash).layout()
        A.squash(5, -240, tail)
        for i in (0, 1, 4):
            b = A.bbox(i, marks=False)
            cx = x0 + (b[0] + b[2]) / 2 * s
            target = arch_y(cx, ax, ay, aw, ah) + gap
            A.stretch(i, 300, (base - b[3] * s - target) / s)
        pa = A.place(x0, base, S, role="paper")
        B = Word(AMIRI_B, "ٮور")
        lam1, lam4, kashp = bounds_of(pa, "1:"), bounds_of(pa, "4:"), bounds_of(pa, "3:")
        Sb = S * k
        cy0 = B.bbox(marks=False)[1]
        nb = B.bbox(0, marks=False)
        court_c = (lam1[0] + lam4[2]) / 2
        bx = court_c - (nb[0] + nb[2]) / 2 * Sb / 1000 + noon_shift
        bby = kashp[1] - 26 + cy0 * Sb / 1000
        pb = B.place(bx, bby, Sb, role="paper")
        noon = bounds_of(pb, "0:")
        L = make_lantern(kind, (noon[0] + noon[2]) / 2 - 2, noon[1] - dot_gap, STAR_D * size)
        return pa, pb, L

    bx0, _, bx1, _ = Word(AMIRI_B, "العلم").kashida(2, kash).layout().bbox(marks=False)
    x0 = ax + aw / 2 - (bx0 + bx1) / 2 * s
    for _ in range(4):
        pa, pb, L = build(x0)
        x0 += apex[0] - L.centre[0]
    pa, pb, L = build(x0)
    comp.extra += [
        f'<path fill="{INK}" d="{arch(ax, ay, aw, ah)}"/>',
        f'<path fill="none" stroke="{GOLD}" stroke-width="{arch_line}" d="{arch(ax - 16, ay - 20, aw + 32, ah + 20)}"/>',
    ]
    ch = chain_pieces(apex[0], apex[1] + 22, L.top + 2, link=12 * chain_w / 2.4, w=chain_w) if chain else []
    comp.add(L.pieces, ch, pa, pb)
    if verbose:
        x0_, _, x1_, y1_ = comp.bounds(roles=["paper"])
        print(f"mihrab3/{kind}: letters x {x0_:.0f}-{x1_:.0f} (centre {(x0_ + x1_) / 2:.0f} vs apex "
              f"{apex[0]:.0f}), bottom {y1_:.0f} (arch {ay + ah})")
        check(comp, {"العلم": pa, "نور": pb, "lantern": L.pieces + ch})
    return comp


def render3(comp, name, width=900):
    import subprocess
    os.makedirs(R3, exist_ok=True)
    p = os.path.join(R3, name)
    with open(p + ".svg", "w") as f:
        f.write(comp.svg())
    subprocess.run(["rsvg-convert", "-w", str(width), p + ".svg", "-o", p + ".png"], check=True)
    return p


def small_sizes(names, out, sizes=(180, 64), root=None):
    """Render each SVG so its longer side is each of `sizes` px, and lay them
    out at 1:1 (plus the smallest enlarged 3x, pixelated, for inspection)."""
    import subprocess
    import tempfile
    tmp = tempfile.mkdtemp()
    root = root or R3
    rows = []
    for n in names:
        svg = os.path.join(root, n + ".svg")
        tiles = []
        for z in sizes:
            t = os.path.join(tmp, f"{os.path.basename(n)}_{z}.png")
            subprocess.run(["rsvg-convert", "-w", str(z), "-h", str(z), "--keep-aspect-ratio",
                            svg, "-o", t], check=True)
            tiles.append(t)
        big = os.path.join(tmp, f"{os.path.basename(n)}_x3.png")
        subprocess.run(["magick", tiles[-1], "-filter", "point", "-resize", "300%", big], check=True)
        row = os.path.join(tmp, f"{os.path.basename(n)}_row.png")
        subprocess.run(["magick", "-background", "#ddd", "-bordercolor", "#ddd", *tiles, big,
                        "-border", "10", "-gravity", "center", "+append", row], check=True)
        rows.append(row)
    subprocess.run(["magick", "-background", "#ddd", *rows, "-gravity", "west", "-append",
                    "-bordercolor", "#ddd", "-border", "12", os.path.join(root, out)], check=True)
    print("wrote", os.path.join(root, out))


FINALS3 = {
    # name: (builder, kind, kwargs)
    "tiers_fanous": (tiers3, "a", dict(size=1.05)),     # lantern 2.4x the old star's height
    "tiers_glow": (tiers3, "c", dict(size=0.95)),       # lantern 2.5x, glow beyond
    "mihrab_fanous": (mihrab3, "a", dict(size=1.05)),
    "mihrab_glow": (mihrab3, "c", dict(size=0.95)),
    # a cut for <= 64 px: bigger lantern, heavier chain and arch line
    "mihrab_glow_small": (mihrab3, "c", dict(size=1.5, chain_w=7, arch_line=6)),
}


def build_round3():
    import subprocess
    for name, (fn, kind, kw) in FINALS3.items():
        c = fn(kind, **kw)
        if fn is tiers3:
            c.fit(70)
        render3(c, name)
    small_sizes(list(FINALS3), "small_sizes.png")
    pngs = [os.path.join(R3, n + ".png") for n in ("tiers_fanous", "tiers_glow", "mihrab_fanous", "mihrab_glow")]
    subprocess.run(["magick", "montage", *pngs, "-tile", "4x", "-geometry", "520x720+14+14",
                    "-background", "#ddd", os.path.join(R3, "sheet.png")], check=True)
    print("wrote", os.path.join(R3, "sheet.png"))


def build_round3_explore():
    for kind in "abcd":
        c = tiers3(kind)
        c.fit(70)
        render3(c, f"explore/tiers_{kind}")
        render3(mihrab3(kind), f"explore/mihrab_{kind}")
    small_sizes([f"explore/{c}_{k}" for c in ("tiers", "mihrab") for k in "abcd"],
                "explore/small_sizes.png")


# ================================================================ round 4
# Balance: (A) a minimal lamp with one detail and a plain hanger, or
# (B) the richer lantern with the niche raised to match (pattern, hairline,
# light pool, letter shadow). Everything stays flat; the "pool" is stepped.

R4 = os.path.join(OUT, "round4")


def _arch_path(x, y, w, h):
    """compose.arch() as a pathops path (for clipping and cut-outs)."""
    sx, sy = w / 400, h / 500
    P = lambda a, b: (x + a * sx, y + b * sy)     # noqa: E731

    def d(pen):
        pen.moveTo(P(0, 500))
        pen.lineTo(P(0, 196))
        pen.curveTo(P(0, 104), P(92, 44), P(200, 0))
        pen.curveTo(P(308, 44), P(400, 104), P(400, 196))
        pen.lineTo(P(400, 500))
        pen.closePath()
    return _path(d)


def _flame(cx, top, h):
    """A plain flame / teardrop, tip up, `h` tall."""
    X = lambda a: cx + a * h     # noqa: E731
    Y = lambda b: top + b * h    # noqa: E731

    def d(pen):
        pen.moveTo((X(0), Y(0)))
        pen.curveTo((X(0.10), Y(0.25)), (X(0.31), Y(0.42)), (X(0.29), Y(0.68)))
        pen.curveTo((X(0.27), Y(0.89)), (X(0.14), Y(1.0)), (X(0), Y(1.0)))
        pen.curveTo((X(-0.14), Y(1.0)), (X(-0.27), Y(0.89)), (X(-0.29), Y(0.68)))
        pen.curveTo((X(-0.31), Y(0.42)), (X(-0.10), Y(0.25)), (X(0), Y(0)))
        pen.closePath()
    return _path(d)


def lantern_archlamp(cx, bottom, h, counter="star"):
    """(A1/A3) the site's arch as the lamp body, one counter cut out of it:
    an eight-point star (A1) or a flame (A3)."""
    w = 0.8 * h
    body = _arch_path(cx - w / 2, bottom - h, w, h)
    cy = bottom - 0.40 * h
    if counter == "star":
        hole = _star(cx, cy, 0.2 * h)
    else:
        fh = 0.46 * h
        hole = _flame(cx, cy - fh * 0.62, fh)
    return Lantern([_piece(_minus(body, hole), "gold", "lamp")], bottom - h, bottom, (cx, cy))


def lantern_globe(cx, bottom, h, ring=0.035):
    """(A2) a solid flame hanging in a thin round glass (its halo); the
    flame is the dot's weight, the ring the only extra line."""
    R = h / 2
    cy = bottom - R
    glass = _minus(_circle(cx, cy, R), _circle(cx, cy, R * (1 - 2 * ring)))
    fh = 1.38 * R
    flame = _flame(cx, cy - 0.60 * fh, fh)
    return Lantern([_piece(glass, "gold", "glass"), _piece(flame, "gold", "flame")],
                   bottom - h, bottom, (cx, cy))


def make_lantern4(kind, cx, bottom, d):
    """round-4 kinds; d = the round-2 star's diameter, px"""
    if kind == "A1":
        return lantern_archlamp(cx, bottom, 2.5 * d, "star")
    if kind == "A2":
        return lantern_globe(cx, bottom, 2.5 * d)
    if kind == "A3":
        return lantern_archlamp(cx, bottom, 2.5 * d, "flame")
    return make_lantern(kind, cx, bottom, d)


def hanger_line(x, y0, y1, w=2.2):
    return [_piece(_poly([(x - w / 2, y0), (x + w / 2, y0), (x + w / 2, y1), (x - w / 2, y1)]),
                   "gold", "hanger")]


def _mix(a, b, t):
    a = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def girih(clip, s=46.0, t=1.6):
    """A khatam star-and-cross field: eight-point star outlines on a square
    lattice whose points touch, clipped to `clip`. Returns one path."""
    x0, y0, x1, y1 = clip.bounds
    r = s / 2 / math.cos(math.radians(22.5)) * 0.92
    rings = []
    yy = y0 - s
    while yy < y1 + s:
        xx = x0 - s
        while xx < x1 + s:
            outer = _star(xx, yy, r)
            inner = _star(xx, yy, r - t * 1.9)
            rings.append(_minus(outer, inner))
            xx += s
        yy += s
    out = pathops.Path()
    pathops.union(rings, out.getPen())
    return _op(out, clip, pathops.PathOp.INTERSECTION)


def mihrab4(kind, decor=(), hanger="line", size=1.0, aw=640, ah=820, gap=64, S=220, kash=1350,
            k=0.98, tail=0.5, floor=130, noon_shift=-10, dot_gap=12, verbose=True, tag="",
            pool_r=(270, 225, 180, 135, 90), pool_t=(0.035, 0.065, 0.095, 0.125, 0.155),
            pattern_s=46.0):
    """mihrab with a round-4 lantern and optional niche decor:
    'pattern' (ink-deep khatam field), 'hairline' (inner gold arch),
    'pool' (stepped flat light pool around the lamp), 'shadow' (ink-deep
    offset under the letters)."""
    W, H = aw + 120, ah + 110
    ax, ay = 60, 50
    apex = (ax + aw / 2, ay)
    base = ay + ah - floor
    s = S / 1000
    comp = Composition(W, H)
    pools = [f"pool{i}" for i in range(len(pool_r))]
    comp.colors.update({"paper": PAPER, "pattern": INK_DEEP, "shadow": INK_DEEP})
    comp.colors.update({r: _mix(INK, GOLD_SOFT, t) for r, t in zip(pools, pool_t)})
    comp.under = pools + ["pattern", "glow2", "glow", "shadow"]

    def build(x0):
        A = Word(AMIRI_B, "العلم")
        A.kashida(2, kash).layout()
        A.squash(5, -240, tail)
        for i in (0, 1, 4):
            b = A.bbox(i, marks=False)
            cx = x0 + (b[0] + b[2]) / 2 * s
            target = arch_y(cx, ax, ay, aw, ah) + gap
            A.stretch(i, 300, (base - b[3] * s - target) / s)
        pa = A.place(x0, base, S, role="paper")
        B = Word(AMIRI_B, "ٮور")
        lam1, lam4, kashp = bounds_of(pa, "1:"), bounds_of(pa, "4:"), bounds_of(pa, "3:")
        Sb = S * k
        cy0 = B.bbox(marks=False)[1]
        nb = B.bbox(0, marks=False)
        bx = (lam1[0] + lam4[2]) / 2 - (nb[0] + nb[2]) / 2 * Sb / 1000 + noon_shift
        bby = kashp[1] - 26 + cy0 * Sb / 1000
        pb = B.place(bx, bby, Sb, role="paper")
        noon = bounds_of(pb, "0:")
        L = make_lantern4(kind, (noon[0] + noon[2]) / 2 - 2, noon[1] - dot_gap, STAR_D * size)
        return pa, pb, L

    bx0, _, bx1, _ = Word(AMIRI_B, "العلم").kashida(2, kash).layout().bbox(marks=False)
    x0 = ax + aw / 2 - (bx0 + bx1) / 2 * s
    for _ in range(4):
        pa, pb, L = build(x0)
        x0 += apex[0] - L.centre[0]
    pa, pb, L = build(x0)
    niche = _arch_path(ax, ay, aw, ah)
    comp.extra += [
        f'<path fill="{INK}" d="{arch(ax, ay, aw, ah)}"/>',
        f'<path fill="none" stroke="{GOLD}" stroke-width="2" d="{arch(ax - 16, ay - 20, aw + 32, ah + 20)}"/>',
    ]
    deco = []
    if "pool" in decor:
        c = L.centre
        for role, r in zip(pools, pool_r):
            deco.append(_piece(_op(_circle(c[0], c[1] + 20, r), niche, pathops.PathOp.INTERSECTION),
                               role, role))
    if "pattern" in decor:
        deco.append(_piece(girih(niche, pattern_s), "pattern", "pattern"))
    if "hairline" in decor:
        inset = 14
        ring = _minus(_arch_path(ax + inset, ay + inset * 1.25, aw - 2 * inset, ah - inset * 1.25),
                      _arch_path(ax + inset + 1.4, ay + (inset + 1.4) * 1.25, aw - 2 * inset - 2.8,
                                 ah - (inset + 1.4) * 1.25))
        deco.append(_piece(ring, "gold", "hairline"))
    if "shadow" in decor:
        sh = []
        for p in pa + pb:
            q = _xform(p.path, (1, 0, 0, 1, 3.5, 4.5))
            sh.append(_piece(q, "shadow", "shadow"))
        deco += sh
    if hanger == "chain":
        hang = chain_pieces(apex[0], apex[1] + 22, L.top + 2)
    elif hanger == "line":
        hang = hanger_line(apex[0], apex[1] + 22, L.top + 1)
    else:
        hang = []
    comp.add(deco, L.pieces, hang, pa, pb)
    if verbose:
        print(f"mihrab4/{tag or kind}:")
        check(comp, {"العلم": pa, "نور": pb, "lantern": L.pieces + hang})
    return comp


def tiers4(kind, size=1.0, **kw):
    """amiri_tiers with a round-4 lantern (no hanger on paper)."""
    global make_lantern
    orig = make_lantern
    try:
        make_lantern = lambda k_, cx, b, d: make_lantern4(k_, cx, b, d)   # noqa: E731
        return tiers3(kind, size=size, **kw)
    finally:
        make_lantern = orig


def render4(comp, name, width=900):
    import subprocess
    os.makedirs(os.path.dirname(os.path.join(R4, name)), exist_ok=True)
    p = os.path.join(R4, name)
    with open(p + ".svg", "w") as f:
        f.write(comp.svg())
    subprocess.run(["rsvg-convert", "-w", str(width), p + ".svg", "-o", p + ".png"], check=True)
    return p


FINALS4 = {
    # A: minimal lamp, plain hanger, plain niche
    "A1_archlamp_star": ("m", "A1", dict(hanger="line")),
    "A2_globe_flame": ("m", "A2", dict(hanger="line")),
    "A3_archlamp_flame": ("m", "A3", dict(hanger="line")),
    # B: the round-3 lantern, with the niche raised to match
    "B1_pattern_hairline": ("m", "c", dict(hanger="chain", decor=("pattern", "hairline"), size=0.95)),
    "B2_pool_shadow": ("m", "a", dict(hanger="chain", decor=("pool", "hairline", "shadow"), size=1.05)),
    "B3_all": ("m", "c", dict(hanger="chain", decor=("pattern", "pool", "hairline", "shadow"),
                              size=0.95)),
}


def build_round4():
    import subprocess
    for name, (where, kind, kw) in FINALS4.items():
        render4(mihrab4(kind, tag=name, **kw), "mihrab_" + name)
    names = ["mihrab_" + n for n in FINALS4]
    c = tiers4("A3", size=0.85)      # the A pick on the paper layout (solid, so smaller)
    c.fit(70)
    render4(c, "tiers_A3_archlamp_flame")
    names.append("tiers_A3_archlamp_flame")
    small_sizes(names, "small_sizes.png", root=R4)
    pngs = [os.path.join(R4, n + ".png") for n in names]
    subprocess.run(["magick", "montage", *pngs, "-tile", "4x", "-geometry", "520x640+14+14",
                    "-background", "#ddd", os.path.join(R4, "sheet.png")], check=True)
    print("wrote", os.path.join(R4, "sheet.png"))


# ================================================================ round 5
# After brand/research/REPORT.md: no added lamp. Gold only on parts the mark
# already has (the dot of نور, the arch line); any hanger is the frame's own
# line. Direction 3 draws the niche with the letters' pen.

R5 = os.path.join(OUT, "round5")
ARCH_LINE = 2.0          # the gold outer arch line, px (viewBox units)


def _noon_dot(pb, Bword, f=1.0, dy=0.0):
    """The Amiri dot of the noon, in place over a word placed dotless (ٮ):
    (dotted noon - dotless noon) in font units, through the noon piece's
    transform, then scaled by f about its centre and moved dy px."""
    font = Bword.font
    noon = next(p for p in pb if p.tag.startswith("0:"))
    dotted = font.shape("نور")[0][0]["gid"]
    a, b = pathops.Path(), pathops.Path()
    font.outline(dotted).replay(a.getPen())
    font.outline(noon.gid).replay(b.getPen())
    dot = _xform(_minus(a, b), noon.transform)
    x0, y0, x1, y1 = dot.bounds
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return _xform(dot, (f, 0, 0, f, cx - f * cx, cy - f * cy + dy))


def _mihrab_letters(x0, base, S, s, ax, ay, aw, ah, gap, kash, tail, k, noon_shift,
                    stem_target=None, role="paper"):
    """العلم with نور nested above its kashida (round 3/4 geometry).
    stem_target(i, cx) -> canvas y each stem top should reach."""
    A = Word(AMIRI_B, "العلم")
    A.kashida(2, kash).layout()
    A.squash(5, -240, tail)
    for i in (0, 1, 4):
        b = A.bbox(i, marks=False)
        cx = x0 + (b[0] + b[2]) / 2 * s
        target = stem_target(i, cx) if stem_target else arch_y(cx, ax, ay, aw, ah) + gap
        A.stretch(i, 300, (base - b[3] * s - target) / s)
    pa = A.place(x0, base, S, role=role)
    B = Word(AMIRI_B, "ٮور")
    lam1, lam4, kashp = bounds_of(pa, "1:"), bounds_of(pa, "4:"), bounds_of(pa, "3:")
    Sb = S * k
    cy0 = B.bbox(marks=False)[1]
    nb = B.bbox(0, marks=False)
    bx = (lam1[0] + lam4[2]) / 2 - (nb[0] + nb[2]) / 2 * Sb / 1000 + noon_shift
    bby = kashp[1] - 26 + cy0 * Sb / 1000
    pb = B.place(bx, bby, Sb, role=role)
    return A, pa, B, pb


def mihrab5(dot_f=1.0, dot_dy=0.0, gold_line=True, hairline=False, mono=False,
            aw=640, ah=820, gap=64, S=220, kash=1350, k=0.98, tail=0.5, floor=130,
            noon_shift=-10, tag=""):
    """Directions 1 and 2: the round-4 mihrab with no lamp. The dot of نور
    is Amiri's own dot in gold (dot_f x size, moved dot_dy px); optionally
    hung on one hairline exactly as wide as the gold arch line."""
    W, H = aw + 120, ah + 110
    ax, ay = 60, 50
    apex = (ax + aw / 2, ay)
    base = ay + ah - floor
    s = S / 1000
    comp = Composition(W, H)
    gold_in = PAPER if mono else GOLD      # gold inside the niche
    gold_out = INK if mono else GOLD       # gold on the cream page
    comp.colors.update({"paper": PAPER, "dot": gold_in, "hang_in": gold_in, "hang_out": gold_out})

    def build(x0):
        A, pa, B, pb = _mihrab_letters(x0, base, S, s, ax, ay, aw, ah, gap, kash, tail, k, noon_shift)
        return pa, pb, _noon_dot(pb, B, dot_f, dot_dy)
    bx0, _, bx1, _ = Word(AMIRI_B, "العلم").kashida(2, kash).layout().bbox(marks=False)
    x0 = ax + aw / 2 - (bx0 + bx1) / 2 * s
    for _ in range(4):
        pa, pb, dot = build(x0)
        b = dot.bounds
        x0 += apex[0] - (b[0] + b[2]) / 2
    pa, pb, dot = build(x0)
    comp.extra.append(f'<path fill="{INK}" d="{arch(ax, ay, aw, ah)}"/>')
    if gold_line:
        comp.extra.append(f'<path fill="none" stroke="{gold_out}" stroke-width="{ARCH_LINE}" '
                          f'd="{arch(ax - 16, ay - 20, aw + 32, ah + 20)}"/>')
    hang = []
    if hairline:
        top = ay - 20 if gold_line else ay
        bot = dot.bounds[1] + 1
        w = ARCH_LINE / 2
        hang.append(_piece(_poly([(apex[0] - w, top), (apex[0] + w, top), (apex[0] + w, ay),
                                  (apex[0] - w, ay)]), "hang_out", "hairline"))
        hang.append(_piece(_poly([(apex[0] - w, ay), (apex[0] + w, ay), (apex[0] + w, bot),
                                  (apex[0] - w, bot)]), "hang_in", "hairline"))
    d = [_piece(dot, "dot", "dot")]
    comp.add(pa, pb, d, hang)
    print(f"mihrab5/{tag}: dot {dot.bounds[2] - dot.bounds[0]:.0f}x{dot.bounds[3] - dot.bounds[1]:.0f}px")
    check(comp, {"العلم": pa, "نور": pb, "dot": d + hang})
    return comp


# ---- Direction 3: the letters build the niche ------------------------------

def nib_stroke(pts, width, angle=20.0, taper=None):
    """Sweep a broad nib (a segment `width` long at `angle` degrees from the
    horizontal) along a polyline: the union of the quads between successive
    nib positions. This gives the calligraphic thick/thin of a reed pen."""
    a = math.radians(angle)
    n = len(pts)
    ws = [width * (taper(i / (n - 1)) if taper else 1.0) for i in range(n)]
    quads = []
    for i in range(n - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        h0 = (math.cos(a) * ws[i] / 2, -math.sin(a) * ws[i] / 2)
        h1 = (math.cos(a) * ws[i + 1] / 2, -math.sin(a) * ws[i + 1] / 2)
        quads.append(_poly([(x0 - h0[0], y0 - h0[1]), (x0 + h0[0], y0 + h0[1]),
                            (x1 + h1[0], y1 + h1[1]), (x1 - h1[0], y1 - h1[1])]))
    out = pathops.Path()
    pathops.union(quads, out.getPen())
    return out


def _bez(p0, p1, p2, p3, n=48):
    out = []
    for i in range(n + 1):
        t = i / n
        m = 1 - t
        out.append((m ** 3 * p0[0] + 3 * m * m * t * p1[0] + 3 * m * t * t * p2[0] + t ** 3 * p3[0],
                    m ** 3 * p0[1] + 3 * m * m * t * p1[1] + 3 * m * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def _half_arch(spring, apex, n=48):
    """One side of the site's pointed arch, from a spring point (vertical
    tangent) to the apex, in the same proportions as arch.svg."""
    (xs, ys), (xa, ya) = spring, apex
    dx, dy = xa - xs, ya - ys          # dy < 0 (up)
    # arch.svg left half: (0,196) (0,104) (92,44) (200,0), over 200 x 196
    return _bez((xs, ys), (xs, ys + dy * 92 / 196), (xs + dx * 92 / 200, ys + dy * 152 / 196),
                (xa, ya), n)


def _rec_path(piece):
    p = pathops.Path()
    piece.rec.replay(p.getPen())
    return p


def _stem_width(piece, y):
    """width of a placed stem at canvas height y (horizontal slice)"""
    b = piece.bounds
    strip = _poly([(b[0] - 5, y - 1), (b[2] + 5, y - 1), (b[2] + 5, y + 1), (b[0] - 5, y + 1)])
    cut = _op(piece.path, strip, pathops.PathOp.INTERSECTION)
    if not cut.bounds:
        return None, None
    cb = cut.bounds
    return cb[2] - cb[0], (cb[0] + cb[2]) / 2


def niche5(style="pen", gold_dot=True, mono=False, gap_apex=0.0, mid_lam=None,
           S=240, kash=1350, k=0.98, tail=0.5, noon_shift=-10, rise=0.98, spring_up=0.0, jamb=None,
           W=760, H=930, base=760, tag=""):
    """Direction 3. Teal letters on cream; the alif and the second lam of
    العلم grow into the jambs and an arch springs from their tops.
      style='mono' : the arch is a constant-width line at stem weight (a)
      style='pen'  : the arch is swept by a broad nib, so it thins and
                     swells like Amiri's own strokes; the two halves meet in
                     a point at the apex (b)
      gap_apex>0   : the two halves stop short of the apex, leaving the light
                     as a void there (c)
    mid_lam: canvas y for the first lam's top (default: left at its height)."""
    s = S / 1000
    comp = Composition(W, H)
    comp.colors.update({"ink": INK, "dot": INK if mono else GOLD})
    spring = None

    def target(i, cx):
        if i == 1:
            return mid_lam if mid_lam is not None else base - 0.55 * (base - spring)
        return spring

    # first pass: where are the jambs (alif, second lam), how wide is the arch
    probe = Word(AMIRI_B, "العلم").kashida(2, kash).layout()
    b0, b4 = probe.bbox(0, marks=False), probe.bbox(4, marks=False)
    bx0, _, bx1, _ = probe.bbox(marks=False)
    x0 = W / 2 - ((b0[0] + b0[2]) / 2 + (b4[0] + b4[2]) / 2) / 2 * s   # centre on the jambs
    half = ((b0[0] + b0[2]) / 2 - (b4[0] + b4[2]) / 2) / 2 * s
    if jamb is not None:          # jamb = spring height above the baseline, px
        spring = base - jamb
        apex_y = spring - rise * half
    else:
        apex_y = 60 + 14
        spring = apex_y + rise * half + spring_up
    A, pa, B, pb = _mihrab_letters(x0, base, S, s, 0, 0, 1, 1, 0, kash, tail, k, noon_shift,
                                   stem_target=target, role="ink")
    alif = next(p for p in pa if p.tag.startswith("0:"))
    lam4 = next(p for p in pa if p.tag.startswith("4:"))
    # the jambs: cut the alif and lam flat below their heads, so the arch
    # grows out of the stroke itself rather than sitting on a serif
    # cut low enough that what remains is straight shaft (the heads flare)
    y_cut = spring + 140
    keep = _poly([(-1e4, y_cut), (1e4, y_cut), (1e4, 1e4), (-1e4, 1e4)])
    for p in (alif, lam4):
        trimmed = _op(_rec_path(p), keep, pathops.PathOp.INTERSECTION)
        p.rec = RecordingPen()
        trimmed.draw(p.rec)
    wa, xa = _stem_width(alif, y_cut + 4)
    wl, xl = _stem_width(lam4, y_cut + 4)
    _, xa2 = _stem_width(alif, y_cut + 90)
    _, xl2 = _stem_width(lam4, y_cut + 90)
    wstem = (wa + wl) / 2

    def jamb(x1, x2):
        """the stem's own line, from inside the stem up to the spring"""
        slope = (x1 - x2) / 86.0                 # dx per px going up
        ys = [y_cut + 30 - k * 6 for k in range(int((y_cut + 30 - spring) / 6) + 1)]
        return [(x1 + slope * (y_cut + 4 - y), y) for y in ys]
    jr, jl = jamb(xa, xa2), jamb(xl, xl2)
    apex = ((jr[-1][0] + jl[-1][0]) / 2, apex_y)
    right = jr + _half_arch(jr[-1], apex, 96)[1:]
    left = jl + _half_arch(jl[-1], apex, 96)[1:]
    taper = None
    if gap_apex:
        cut = lambda pts: [p for p in pts if p[1] > apex_y + gap_apex]   # noqa: E731
        right, left = cut(right), cut(left)
        # a pen lift: each half thins to a point before the keystone
        taper = lambda t: 1.0 if t < 0.8 else max(0.12, 1 - (t - 0.8) / 0.2 * 0.88)  # noqa: E731
    if style == "mono":
        arc = pathops.Path()
        pathops.union([_mono_stroke(right, wstem), _mono_stroke(left, wstem)], arc.getPen())
    else:
        # the nib is the stem's own width, held nearly flat: verticals come
        # out at full weight and the curve thins as it turns toward the apex
        arc = pathops.Path()
        pathops.union([nib_stroke(right, wstem * 1.02, 8, taper),
                       nib_stroke(left, wstem * 1.02, 8, taper)], arc.getPen())
    arcp = [_piece(arc, "ink", "arch")]
    dot = [_piece(_noon_dot(pb, B), "dot", "dot")] if gold_dot else []
    comp.add(pa, pb, arcp, dot)
    print(f"niche5/{tag}: stem {wstem:.1f}px, arch {xl:.0f}-{xa:.0f}, spring {spring:.0f}, apex {apex_y:.0f}")
    check(comp, {"العلم": pa, "نور": pb})
    return comp


def _mono_stroke(pts, w):
    """constant-width stroke along a polyline: offset both sides by w/2
    (normals averaged at each vertex) and close; round cap at the end."""
    n = len(pts)
    left, right = [], []
    for i in range(n):
        x0, y0 = pts[max(i - 1, 0)]
        x1, y1 = pts[min(i + 1, n - 1)]
        L = math.hypot(x1 - x0, y1 - y0) or 1
        nx, ny = -(y1 - y0) / L * w / 2, (x1 - x0) / L * w / 2
        left.append((pts[i][0] + nx, pts[i][1] + ny))
        right.append((pts[i][0] - nx, pts[i][1] - ny))
    return _op(_poly(left + right[::-1]), _circle(*pts[-1], w / 2), pathops.PathOp.UNION)


def render5(comp, name, width=900):
    import subprocess
    os.makedirs(R5, exist_ok=True)
    p = os.path.join(R5, name)
    with open(p + ".svg", "w") as f:
        f.write(comp.svg())
    subprocess.run(["rsvg-convert", "-w", str(width), p + ".svg", "-o", p + ".png"], check=True)
    return p


FINALS5 = {
    "D1a_dot": lambda **m: mihrab5(dot_f=1.0, tag="D1a", **m),
    "D1b_dot_large_noline": lambda **m: mihrab5(dot_f=1.3, gold_line=False, tag="D1b", **m),
    "D2a_hairline": lambda **m: mihrab5(dot_f=1.45, hairline=True, tag="D2a", **m),
    "D2b_raised": lambda **m: mihrab5(dot_f=1.45, dot_dy=-34, tag="D2b", **m),
    "D3a_monoline": lambda **m: niche5(style="mono", tag="D3a", **m),
    "D3b_pen": lambda **m: niche5(style="pen", tag="D3b", **m),
    "D3c_pen_lift": lambda **m: niche5(style="pen", gap_apex=10, tag="D3c", **m),
}
MONO5 = {"D1a_dot": "D1a_dot_mono", "D2a_hairline": "D2a_hairline_mono", "D3b_pen": "D3b_pen_mono"}


def build_round5():
    import subprocess
    names = []
    for name, fn in FINALS5.items():
        c = fn()
        if name.startswith("D3"):
            c.fit(60)
        render5(c, name)
        names.append(name)
    for src, name in MONO5.items():
        c = FINALS5[src](mono=True) if not src.startswith("D3") else FINALS5[src](mono=True, gold_dot=True)
        if src.startswith("D3"):
            c.fit(60)
        render5(c, name)
    small_sizes(names + list(MONO5.values()), "small_sizes.png", sizes=(64, 32), root=R5)
    pngs = [os.path.join(R5, n + ".png") for n in names + list(MONO5.values())]
    subprocess.run(["magick", "montage", *pngs, "-tile", "5x", "-geometry", "420x520+12+12",
                    "-background", "#ddd", os.path.join(R5, "sheet.png")], check=True)
    print("wrote", os.path.join(R5, "sheet.png"))


# ================================================================ round 6
# Symmetry about the arch's centre line. No hanger, so the dot of نور no
# longer has to sit on the axis: نور is centred (by optical mass or by
# bbox), العلم spans the niche evenly, and the dot falls where نور puts it.

R6 = os.path.join(OUT, "round6")


def centroid(pieces):
    """Optical centre = area-weighted centroid of the union of the ink."""
    from fontTools.pens.statisticsPen import StatisticsPen
    u = union(pieces)
    sp = StatisticsPen()
    u.draw(sp)
    return sp.meanX, sp.meanY


def bbox_centre(pieces):
    b = union(pieces).bounds
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def shift(pieces, dx, dy=0.0):
    for p in pieces:
        rec = RecordingPen()
        p.rec.replay(TransformPen(rec, (1, 0, 0, 1, dx, dy)))
        p.rec = rec
    return pieces


def _hgap(a, b):
    """horizontal clearance between two piece groups (b left of a > 0)"""
    ua, ub = union(a).bounds, union(b).bounds
    return ua[0] - ub[2]


def _min_gap(a, b, limit=80.0):
    """smallest uniform clearance (px, 1px steps) between groups a and b"""
    for g in range(1, int(limit)):
        if not clear(a, b, g):
            return g - 1
    return limit


def _centre(pieces, mode):
    return centroid(pieces)[0] if mode == "optical" else bbox_centre(pieces)[0]


def mihrab6(nur="optical", ilm="bbox", kash=1150, k=0.98, aw=640, ah=820, gap=64, S=220,
            tail=0.5, floor=130, mono=False, debug=False, tag=""):
    """D1a, balanced: العلم centred in the niche (by bbox = equal wall
    gaps, or by optical mass), نور centred on the axis (optical or bbox,
    the dot included), the gold dot wherever نور puts it."""
    W, H = aw + 120, ah + 110
    ax, ay = 60, 50
    axis = ax + aw / 2
    base = ay + ah - floor
    s = S / 1000
    comp = Composition(W, H)
    comp.colors.update({"paper": PAPER, "dot": PAPER if mono else GOLD})
    bx0, _, bx1, _ = Word(AMIRI_B, "العلم").kashida(2, kash).layout().bbox(marks=False)
    x0 = axis - (bx0 + bx1) / 2 * s
    for _ in range(4):        # stems follow the arch, so re-centre after each fit
        A, pa, B, pb = _mihrab_letters(x0, base, S, s, ax, ay, aw, ah, gap, kash, tail, k, 0)
        x0 += axis - _centre(pa, ilm)
    A, pa, B, pb = _mihrab_letters(x0, base, S, s, ax, ay, aw, ah, gap, kash, tail, k, 0)
    dot = [_piece(_noon_dot(pb, B), "dot", "dot")]
    nur_all = pb + dot
    shift(nur_all, axis - _centre(nur_all, nur))
    comp.extra.append(f'<path fill="{INK}" d="{arch(ax, ay, aw, ah)}"/>')
    comp.extra.append(f'<path fill="none" stroke="{INK if mono else GOLD}" stroke-width="{ARCH_LINE}" '
                      f'd="{arch(ax - 16, ay - 20, aw + 32, ah + 20)}"/>')
    comp.add(pa, pb, dot)
    comp.meta = dict(arch=(ax, ay, aw, ah), line=(ax - 16, ay - 20, aw + 32, ah + 20), axis=axis)
    b = union(pa).bounds
    lam1 = [p for p in pa if p.tag.startswith("1:")]
    lam4 = [p for p in pa if p.tag.startswith("4:")]
    info = dict(wall_l=b[0] - ax, wall_r=ax + aw - b[2],
                court_r=_hgap(lam1, pb), court_l=_hgap(pb, lam4),
                ilm_opt=centroid(pa)[0] - axis, ilm_box=bbox_centre(pa)[0] - axis,
                nur_opt=centroid(nur_all)[0] - axis, nur_box=bbox_centre(nur_all)[0] - axis)
    print(f"mihrab6/{tag}: walls L{info['wall_l']:.0f} R{info['wall_r']:.0f}  court L{info['court_l']:.0f} "
          f"R{info['court_r']:.0f}  العلم opt{info['ilm_opt']:+.0f} box{info['ilm_box']:+.0f}  "
          f"نور opt{info['nur_opt']:+.0f} box{info['nur_box']:+.0f}")
    check(comp, {"العلم": pa, "نور": pb, "dot": dot})
    if debug:
        comp.debug = _axis_debug(axis, ay - 30, ay + ah + 10, pa, nur_all)
    return comp


def _axis_debug(axis, y0, y1, pa, nur_all):
    """faint centre axis + markers: ◆ optical centre, ○ bbox centre"""
    out = [f'<line x1="{axis}" y1="{y0}" x2="{axis}" y2="{y1}" stroke="#d33" stroke-width="1" '
           f'stroke-dasharray="6 5" opacity="0.7"/>']
    for grp, col in ((pa, "#d33"), (nur_all, "#36c")):
        ox, oy = centroid(grp)
        bx_, by_ = bbox_centre(grp)
        out.append(f'<path d="M{ox} {oy - 7}L{ox + 7} {oy}L{ox} {oy + 7}L{ox - 7} {oy}Z" fill="{col}"/>')
        out.append(f'<circle cx="{bx_}" cy="{by_}" r="6" fill="none" stroke="{col}" stroke-width="2"/>')
    return "".join(out)


def niche6(nur="optical", kash=1250, k=0.98, S=240, tail=0.5, jamb=400, rise=0.98, W=760,
           base=760, mono=False, debug=False, tag=""):
    """D3b, mirrored: the alif and the second lam are cut at the same height,
    their centres placed symmetrically about the axis; from there both
    jambs are drawn by the same nib (equal weight), vertical, up to one
    spring line, and the arch turns from both. نور is centred on the axis."""
    s = S / 1000
    H = base + 200
    comp = Composition(W, H)
    comp.colors.update({"ink": INK, "dot": INK if mono else GOLD})
    axis = W / 2
    spring = base - jamb
    y_cut = None

    def target(i, cx):
        if i == 1:
            return base - 0.55 * jamb
        return spring           # stems reach the spring; the heads are cut off below

    probe = Word(AMIRI_B, "العلم").kashida(2, kash).layout()
    b0, b4 = probe.bbox(0, marks=False), probe.bbox(4, marks=False)
    x0 = axis - ((b0[0] + b0[2]) / 2 + (b4[0] + b4[2]) / 2) / 2 * s
    y_cut = spring + 140
    for _ in range(3):        # centre the two stems (at the cut) on the axis
        A, pa, B, pb = _mihrab_letters(x0, base, S, s, 0, 0, 1, 1, 0, kash, tail, k, 0,
                                       stem_target=target, role="ink")
        alif = next(p for p in pa if p.tag.startswith("0:"))
        lam4 = next(p for p in pa if p.tag.startswith("4:"))
        _, xa = _stem_width(alif, y_cut + 4)
        _, xl = _stem_width(lam4, y_cut + 4)
        x0 += axis - (xa + xl) / 2
    A, pa, B, pb = _mihrab_letters(x0, base, S, s, 0, 0, 1, 1, 0, kash, tail, k, 0,
                                   stem_target=target, role="ink")
    alif = next(p for p in pa if p.tag.startswith("0:"))
    lam4 = next(p for p in pa if p.tag.startswith("4:"))
    keep = _poly([(-1e4, y_cut), (1e4, y_cut), (1e4, 1e4), (-1e4, 1e4)])
    for p in (alif, lam4):
        trimmed = _op(_rec_path(p), keep, pathops.PathOp.INTERSECTION)
        p.rec = RecordingPen()
        trimmed.draw(p.rec)
    wa, xa = _stem_width(alif, y_cut + 4)
    wl, xl = _stem_width(lam4, y_cut + 4)
    half = (xa - xl) / 2
    w = (wa + wl) / 2                       # one weight for both jambs
    apex_y = spring - rise * half
    ys = [y_cut + 24 - j * 6 for j in range(int((y_cut + 24 - spring) / 6) + 1)] + [spring]
    jr = [(axis + half, y) for y in ys]
    jl = [(axis - half, y) for y in ys]
    apex = (axis, apex_y)
    right = jr + _half_arch(jr[-1], apex, 96)[1:]
    left = jl + _half_arch(jl[-1], apex, 96)[1:]
    arc = pathops.Path()
    # mirror the nib for the left half, so both sides thin the same way
    pathops.union([nib_stroke(right, w * 1.02, 8), nib_stroke(left, w * 1.02, -8)], arc.getPen())
    arcp = [_piece(arc, "ink", "arch")]
    dot = [_piece(_noon_dot(pb, B), "dot", "dot")]
    nur_all = pb + dot
    shift(nur_all, axis - _centre(nur_all, nur))
    comp.add(pa, pb, arcp, dot)
    comp.meta = dict(axis=axis, half=half, spring=spring, apex=apex_y, base=base, rise=rise, w=w)
    lam1 = [p for p in pa if p.tag.startswith("1:")]
    print(f"niche6/{tag}: stems {wl:.1f}/{wa:.1f}px -> {w:.1f}, jambs at axis±{half:.0f}, "
          f"spring {spring:.0f}, apex {apex_y:.0f}, court L{_hgap(pb, [lam4]):.0f} R{_hgap(lam1, pb):.0f}, "
          f"نور opt{centroid(nur_all)[0] - axis:+.0f} box{bbox_centre(nur_all)[0] - axis:+.0f}")
    check(comp, {"العلم": pa, "نور": pb, "dot": dot})
    if debug:
        comp.debug = _axis_debug(axis, apex_y - 30, base + 140, pa + arcp, nur_all)
    return comp


def render6(comp, name, width=900, fit=None):
    import subprocess
    os.makedirs(os.path.join(R6, "debug"), exist_ok=True)
    if fit is not None:
        dx, dy = comp.fit(fit)
        if getattr(comp, "debug", None):
            comp.debug = f'<g transform="translate({dx:.2f} {dy:.2f})">{comp.debug}</g>'
    p = os.path.join(R6, name)
    with open(p + ".svg", "w") as f:
        f.write(comp.svg(getattr(comp, "debug", "") or ""))
    subprocess.run(["rsvg-convert", "-w", str(width), p + ".svg", "-o", p + ".png"], check=True)
    return p


FINALS6 = {
    "D1a_a_optical": (mihrab6, dict(nur="optical", ilm="bbox", kash=1300)),
    "D1a_b_bbox": (mihrab6, dict(nur="bbox", ilm="bbox", kash=1300)),
    "D1a_c_ilm_centred": (mihrab6, dict(nur="optical", ilm="optical", kash=1300)),
    "D3b_a_optical": (niche6, dict(nur="optical", kash=1250)),
    "D3b_b_bbox": (niche6, dict(nur="bbox", kash=1250)),
}
MONO6 = {"D1a_a_optical": "D1a_a_optical_mono", "D3b_a_optical": "D3b_a_optical_mono"}


def build_round6():
    import subprocess
    names = []
    for name, (fn, kw) in FINALS6.items():
        fit = 60 if fn is niche6 else None
        render6(fn(tag=name, **kw), name, fit=fit)
        render6(fn(tag=name + "+debug", debug=True, **kw), "debug/" + name + "_axis", fit=fit)
        names.append(name)
    for src, name in MONO6.items():
        fn, kw = FINALS6[src]
        render6(fn(tag=name, mono=True, **kw), name, fit=60 if fn is niche6 else None)
        names.append(name)
    small_sizes(names, "small_sizes.png", sizes=(64, 32), root=R6)
    pngs = [os.path.join(R6, n + ".png") for n in names]
    subprocess.run(["magick", "montage", *pngs, "-tile", f"{min(len(pngs), 4)}x", "-geometry",
                    "420x520+12+12", "-background", "#ddd", os.path.join(R6, "sheet.png")], check=True)
    dbg = [os.path.join(R6, "debug", n + "_axis.png") for n in FINALS6]
    subprocess.run(["magick", "montage", *dbg, "-tile", "5x", "-geometry", "420x520+12+12",
                    "-background", "#ddd", os.path.join(R6, "debug", "axis_sheet.png")], check=True)
    print("wrote sheets")


BUILDS = {"specimens": build_specimens, "amiri_thuluth": build_amiri_thuluth,
          "amiri_tiers": build_amiri_tiers, "mihrab": build_mihrab,
          "ruqaa_swash": build_ruqaa_swash, "round3_explore": build_round3_explore,
          "round3": build_round3, "round4": build_round4,
          "round5": build_round5, "round6": build_round6}


PIECES = ["amiri_thuluth", "ruqaa_swash", "amiri_tiers", "mihrab"]


def sheet():
    import subprocess
    pngs = [os.path.join(OUT, n + ".png") for n in PIECES]
    subprocess.run(["magick", "montage", *pngs, "-tile", "2x", "-geometry", "700x700+14+14",
                    "-background", "#ddd", os.path.join(OUT, "sheet.png")], check=True)
    print("wrote", os.path.join(OUT, "sheet.png"))


def main(argv):
    if argv and argv[0] == "build":
        names = argv[1:] or list(BUILDS)
        for n in names:
            BUILDS[n]()
        if not argv[1:]:
            sheet()
    else:
        sys.exit(0 if _selftest() else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
