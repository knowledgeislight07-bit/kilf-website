# /// script
# requires-python = ">=3.11"
# dependencies = ["uharfbuzz>=0.40", "fonttools>=4.50"]
# ///
"""Build KILF logo concepts as SVG from real font outlines.

  uv run brand/tools/compose.py [concept ...]     # default: all

Writes brand/concepts/<name>.svg and .png, plus brand/concepts/sheet.png.
"""
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from shape import shape  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "concepts")
FONTS = os.path.expanduser("~/.local/share/fonts")
RUQAA = f"{FONTS}/arabic-ofl/arefruqaa/ArefRuqaa-Regular.ttf"
RUQAA_B = f"{FONTS}/arabic-ofl/arefruqaa/ArefRuqaa-Bold.ttf"
KUFI = f"{FONTS}/arabic-ofl/reemkufi/ReemKufi[wght].ttf"
FRAUNCES = f"{FONTS}/latin-ofl/fraunces/Fraunces[SOFT,WONK,opsz,wght].ttf"

# Site palette (src/assets/css/site.css)
INK = "#0f4c4a"
INK_DEEP = "#0c2f2e"
GOLD = "#b8862b"
GOLD_SOFT = "#e9d7a8"
PAPER = "#f7f3ea"

TEXT = "العلم نور"


# ---------- primitives ----------

def star8(cx, cy, r, inner=0.765, rot=0.0):
    """Eight-point star (two overlapping squares, the khatam)."""
    pts = []
    for k in range(16):
        a = math.radians(rot + k * 22.5 - 90)
        rr = r if k % 2 == 0 else r * inner
        pts.append(f"{cx + rr * math.cos(a):.2f},{cy + rr * math.sin(a):.2f}")
    return "M" + " L".join(pts) + "Z"


def diamond(cx, cy, r):
    return f"M{cx},{cy - r} L{cx + r * .82},{cy} L{cx},{cy + r} L{cx - r * .82},{cy}Z"


def arch(x, y, w, h):
    """The site's pointed mihrab arch (src/assets/img/arch.svg), fitted to a box."""
    sx, sy = w / 400, h / 500
    def p(a, b):
        return f"{x + a * sx:.2f} {y + b * sy:.2f}"
    return (f"M{p(0, 500)} L{p(0, 196)} C{p(0, 104)} {p(92, 44)} {p(200, 0)} "
            f"C{p(308, 44)} {p(400, 104)} {p(400, 196)} L{p(400, 500)}Z")


def arch_y(x, ax, ay, w, h):
    """Top edge y of arch(ax, ay, w, h) at canvas x (None outside the arch)."""
    u = (x - ax) / w * 400
    if not 0 <= u <= 400:
        return None
    if u > 200:
        u = 400 - u
    # left cubic: (0,196) (0,104) (92,44) (200,0); bisect t for x(t) = u
    def bez(t, a, b, c, d):
        m = 1 - t
        return m**3 * a + 3 * m * m * t * b + 3 * m * t * t * c + t**3 * d
    lo, hi = 0.0, 1.0
    for _ in range(50):
        t = (lo + hi) / 2
        if bez(t, 0, 0, 92, 200) < u:
            lo = t
        else:
            hi = t
    return ay + bez(lo, 196, 104, 44, 0) * h / 500


def glyph_paths(data, fill, skip=(), attrs=""):
    return "\n".join(
        f'<path fill="{fill}" {attrs} d="{g["d"]}"/>'
        for g in data["glyphs"] if g["d"] and g["i"] not in skip
    )


def centre(bbox):
    return (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2


def english(text, size, wght=500, opsz=72, soft=50, tracking=0):
    d = shape(FRAUNCES, text, size, variations={"wght": wght, "opsz": opsz, "SOFT": soft, "WONK": 0})
    if tracking:
        for k, g in enumerate(d["glyphs"]):
            g["shift"] = k * tracking
        d["width"] += tracking * (len(d["glyphs"]) - 1)
    return d


def english_paths(d, fill):
    return "\n".join(
        f'<path fill="{fill}" transform="translate({g.get("shift", 0):.2f} 0)" d="{g["d"]}"/>'
        for g in d["glyphs"] if g["d"]
    )


def svg(w, h, body, bg=None):
    rect = f'<rect width="{w}" height="{h}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" '
            f'width="{w:.0f}" height="{h:.0f}">{rect}\n{body}\n</svg>\n')


def stretch(targets, above):
    """edit() callback: move every point of glyph i that sits above y=above up by targets[i]."""
    def edit(i, name, x, y):
        if i in targets and y < above:
            return x, y - targets[i]
        return x, y
    return edit


# ---------- concepts ----------

def ruqaa_star():
    """Ruqaa wordmark; the dot of نور becomes a gold eight-point star."""
    a = shape(RUQAA, TEXT, 200)
    dot = next(g for g in a["glyphs"] if g["i"] == 2)
    cx, cy = centre(dot["bbox"])
    s = 1.6
    w_ar = a["width"] * s
    en = english("Knowledge Is Light Foundation", 44)
    W = max(w_ar, en["width"]) + 160
    H = 620
    ax = (W - w_ar) / 2
    body = f'''<g transform="translate({ax:.2f} 360) scale({s})">
{glyph_paths(a, INK, skip={2})}
<path fill="{GOLD}" d="{star8(cx, cy - 4, 17)}"/>
</g>
<g transform="translate({(W - en["width"]) / 2:.2f} 520)">{english_paths(en, INK)}</g>'''
    return W, H, body


def ruqaa_mishkat():
    """Ruqaa in the site's arch; a lamp hangs from the apex (the niche and lamp of 24:35)."""
    a = shape(RUQAA, TEXT, 200)
    dot = next(g for g in a["glyphs"] if g["i"] == 2)
    s = 0.78
    W, H = 760, 900
    aw, ah = 560, 700
    ax, ay = (W - aw) / 2, 60
    word_w = a["width"] * s
    wx = (W - word_w) / 2
    base = ay + ah - 170
    lamp_y = ay + 250
    body = f'''<path fill="none" stroke="{GOLD}" stroke-width="3" d="{arch(ax, ay, aw, ah)}"/>
<path fill="none" stroke="{GOLD}" stroke-width="1.2" d="{arch(ax + 16, ay + 20, aw - 32, ah - 20)}"/>
<line x1="{W / 2}" y1="{ay + 24}" x2="{W / 2}" y2="{lamp_y - 34}" stroke="{GOLD}" stroke-width="2"/>
<path fill="{GOLD}" d="{star8(W / 2, lamp_y, 30)}"/>
<path fill="{PAPER}" d="{star8(W / 2, lamp_y, 11)}"/>
<g transform="translate({wx:.2f} {base:.2f}) scale({s})">{glyph_paths(a, INK)}</g>'''
    return W, H, body


def kufi_rays():
    """Kufi wordmark; alef and both lams rise as rays, the dot of نور is gold."""
    lift = {9: 150, 8: 110, 6: 70}
    k = shape(KUFI, TEXT, 200, wght=500, edit=stretch(lift, -100))
    dot = next(g for g in k["glyphs"] if g["name"] == "dotabove-ar")
    cx, cy = centre(dot["bbox"])
    s = 1.5
    en = english("Knowledge Is Light Foundation", 44)
    W = max(k["width"] * s, en["width"]) + 160
    H = 760
    body = f'''<g transform="translate({(W - k["width"] * s) / 2:.2f} 520) scale({s})">
{glyph_paths(k, INK, skip={dot["i"]})}
<path fill="{GOLD}" d="{star8(cx, cy, 17)}"/>
</g>
<g transform="translate({(W - en["width"]) / 2:.2f} 660)">{english_paths(en, INK)}</g>'''
    return W, H, body


def kufi_rays_even():
    """As kufi_rays, but the three stems rise to one height (more classical, less chart-like)."""
    lift = {9: 130, 8: 130, 6: 130}
    k = shape(KUFI, TEXT, 200, wght=500, edit=stretch(lift, -100))
    dot = next(g for g in k["glyphs"] if g["name"] == "dotabove-ar")
    cx, cy = centre(dot["bbox"])
    s = 1.5
    en = english("Knowledge Is Light Foundation", 44)
    W = max(k["width"] * s, en["width"]) + 160
    H = 760
    body = f'''<g transform="translate({(W - k["width"] * s) / 2:.2f} 520) scale({s})">
{glyph_paths(k, INK, skip={dot["i"]})}
<path fill="{GOLD}" d="{star8(cx, cy - 12, 20)}"/>
</g>
<g transform="translate({(W - en["width"]) / 2:.2f} 660)">{english_paths(en, INK)}</g>'''
    return W, H, body


def kufi_mihrab():
    """Badge: teal arch. Each stem rises to a fixed gap below the arch, so the
    letters trace the niche; the dot of نور is lifted into a large gold lamp
    that balances the stems on the other side."""
    W, H = 760, 900
    aw, ah = 640, 800
    ax, ay = (W - aw) / 2, 50
    s = 1.0
    base = ay + ah - 110
    gap = 58
    plain = shape(KUFI, TEXT, 200, wght=500)
    wx = (W - plain["width"] * s) / 2
    lift = {}
    for g in plain["glyphs"]:
        if g["i"] in (9, 8, 6):
            # stem centre = the two highest on-curve points
            top = sorted(g["pts"], key=lambda p: p[1])[:2]
            sx_ = wx + s * (top[0][0] + top[1][0]) / 2
            target = arch_y(sx_, ax, ay, aw, ah) + gap
            lift[g["i"]] = g["bbox"][1] - (target - base) / s
    k = shape(KUFI, TEXT, 200, wght=500, edit=stretch(lift, -100))
    dot = next(g for g in k["glyphs"] if g["name"] == "dotabove-ar")
    cx, _ = centre(dot["bbox"])
    lamp_y = -150  # close enough to the noon to still read as its dot
    r = 28
    # chain from the arch edge straight above the noon down to the lamp
    chain_top = (arch_y(wx + s * cx, ax, ay, aw, ah) - base) / s
    body = f'''<path fill="{INK}" d="{arch(ax, ay, aw, ah)}"/>
<path fill="none" stroke="{GOLD}" stroke-width="2" d="{arch(ax - 16, ay - 20, aw + 32, ah + 20)}"/>
<g transform="translate({wx:.2f} {base:.2f}) scale({s})">
{glyph_paths(k, PAPER, skip={dot["i"]})}
<line x1="{cx:.2f}" y1="{chain_top:.2f}" x2="{cx:.2f}" y2="{lamp_y - r:.2f}" stroke="{GOLD}" stroke-width="2.5"/>
<path fill="{GOLD}" d="{star8(cx, lamp_y, r)}"/>
</g>'''
    return W, H, body


CONCEPTS = {f.__name__: f for f in (ruqaa_star, ruqaa_mishkat, kufi_rays, kufi_rays_even, kufi_mihrab)}


def main(names):
    os.makedirs(OUT, exist_ok=True)
    pngs = []
    for n in names:
        W, H, body = CONCEPTS[n]()
        p = os.path.join(OUT, n)
        with open(p + ".svg", "w") as f:
            f.write(svg(W, H, body))
        subprocess.run(["rsvg-convert", "-w", "700", "-b", PAPER, p + ".svg", "-o", p + ".png"], check=True)
        pngs.append(p + ".png")
        print("wrote", p + ".svg")
    if len(pngs) > 1:
        subprocess.run(["magick", "montage", *pngs, "-tile", "2x", "-geometry", "700x700+12+12",
                        "-background", "#ddd", os.path.join(OUT, "sheet.png")], check=True)


if __name__ == "__main__":
    main(sys.argv[1:] or list(CONCEPTS))
