#!/usr/bin/env python3
"""Tiny static-site builder for knowledgeislight.us — no dependencies.

    python3 build.py            # builds into ./dist
    python3 build.py --serve    # builds, then serves dist/ on http://localhost:8000

How it works
------------
* Every page lives in src/pages/ as an HTML fragment. It starts with a
  <!--meta { ...json... } --> block (title, description, URL path, etc.).
* Each fragment is wrapped in src/_layout.html (header, nav, footer, SEO tags).
* {{name}} placeholders are filled from site.json and the page's meta block,
  e.g. {{email}}, {{forms.year1}}, {{academic_year}}.
* {{#if name}} ... {{else}} ... {{/if}} shows a section only when a value is set.
* sitemap.xml and robots.txt are generated automatically.
* Colors and fonts live in brand/tokens.json; every build regenerates
  src/assets/css/tokens.css from it (brand/tools/tokens.py).
* A page whose meta block has "noindex": true is left out of the sitemap and
  the Canva copy. "css": [...] loads extra stylesheets on that page only.
"""
import json
import os
import re
from urllib.parse import urlparse
import shutil
import sys
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "brand" / "tools"))
import tokens as brand_tokens  # noqa: E402  (writes src/assets/css/tokens.css)

SRC = ROOT / "src"
OUT = ROOT / "dist"
KIT = ROOT / "brand" / "kit"
BRAND_FILES = ["favicon.svg", "apple-touch-icon.png", "icon-192.png", "icon-512.png",
               "og-image.png", "mark-mihrab-reversed.svg", "mark-mihrab-color.svg",
               # shown on /brand/
               "mark-mihrab-mono-ink.svg", "mark-mihrab-mono-white.svg",
               "lockup-mihrab-horizontal-color.svg", "lockup-mihrab-horizontal-mono-white.svg",
               "lockup-mihrab-stacked-color.svg", "lockup-mihrab-stacked-mono-white.svg"]

META_RE = re.compile(r"^\s*<!--meta\s*(\{.*?\})\s*-->", re.S)
IF_RE = re.compile(r"\{\{#if ([\w.]+)\}\}(.*?)(?:\{\{else\}\}(.*?))?\{\{/if\}\}", re.S)
VAR_RE = re.compile(r"\{\{([\w.]+)\}\}")
NAV_RE = re.compile(r"\{\{nav:(\w+)\}\}")

# The site's signature: a pointed (mihrab) arch drawn as one gold hairline.
# {{arch_line}} frames an arch image; {{arch_mark}} is the small inline mark.
ARCH_PATH = "M0 500V196C0 104 92 44 200 0c108 44 200 104 200 196v304"
ARCH_LINE = ('<svg class="arch-line" viewBox="0 0 400 500" preserveAspectRatio="none" aria-hidden="true">'
             f'<path d="{ARCH_PATH}"/></svg>')
ARCH_MARK = ('<svg class="arch-mark" viewBox="0 0 14 18" aria-hidden="true">'
             '<path d="M1 17.5V7.4C1 4.3 4 2.2 7 .8c3 1.4 6 3.5 6 6.6v10.1"/></svg>')


def lookup(ctx, key):
    cur = ctx
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def render(text, ctx):
    # conditionals first (non-nested), repeated until none remain
    while True:
        new = IF_RE.sub(lambda m: m.group(2) if lookup(ctx, m.group(1)) else (m.group(3) or ""), text)
        if new == text:
            break
        text = new

    def var(m):
        val = lookup(ctx, m.group(1))
        if val is None:
            raise KeyError(f"Unknown placeholder {{{{{m.group(1)}}}}}")
        return str(val)

    return VAR_RE.sub(var, text)


def asset_hash(rel):
    """Short content hash so browsers re-download CSS/JS whenever they change."""
    import hashlib
    return hashlib.sha1((SRC / rel).read_bytes()).hexdigest()[:8]


def breadcrumb_ld(site, crumbs):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": site["site_url"] + path}
            for i, (name, path) in enumerate(crumbs)
        ],
    }


def org_ld(site):
    return {
        "@context": "https://schema.org",
        "@type": ["EducationalOrganization", "NGO"],
        "@id": site["site_url"] + "/#organization",
        "name": site["site_name"],
        "alternateName": ["Knowledge Is Light", "KILF"],
        "url": site["site_url"] + "/",
        "logo": site["site_url"] + "/assets/brand/icon-512.png",
        "image": site["site_url"] + "/assets/brand/og-image.png",
        "description": "A Florida 501(c)(3) nonprofit offering online Quran and Islamic Studies "
                       "education, mentoring, and community programs for Muslim women and girls.",
        "email": site["email"],
        "telephone": site["phone_e164"],
        "foundingDate": "2023",
        "nonprofitStatus": "Nonprofit501c3",
        "areaServed": "United States",
        "address": {"@type": "PostalAddress", "addressRegion": "FL", "addressCountry": "US"},
        "founder": {"@type": "Person", "name": "Sabrina Ahmed"},
    }


def _rgb(hexv):
    h = hexv.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def contrast(fg, bg):
    """WCAG 2.x contrast ratio of two #rrggbb colors."""
    def lum(c):
        r, g, b = [v / 255 for v in _rgb(c)]
        f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4  # noqa: E731
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


# tokens whose contrast is shown on /brand/, and the token they sit on
CONTRAST_ON = {"text": "paper", "text-2": "paper", "muted": "paper", "gold-text": "paper", "ink": "mist"}


def brand_colors_html(data):
    """Color swatches for /brand/, generated from brand/tokens.json."""
    toks, out = data["tokens"], []
    for gid, gname in data["groups"].items():
        if gid == "font":
            continue
        out.append(f'<h3>{escape(gname)}</h3>\n<ul class="brand-colors">')
        for k, t in toks.items():
            if t["group"] != gid:
                continue
            extra = ""
            bg = CONTRAST_ON.get(k)
            if bg and t["value"].startswith("#") and toks[bg]["value"].startswith("#"):
                extra = (f'<span class="brand-contrast">{contrast(t["value"], toks[bg]["value"]):.1f}:1 '
                         f'on {escape(toks[bg]["name"].lower())}</span>')
            out.append(
                f'<li><span class="brand-swatch"><span style="background:var(--{k})"></span></span>'
                f'<span class="brand-name"><strong>{escape(t["name"])}</strong><code>--{k}</code></span>'
                f'<code class="brand-value">{escape(t["value"])}</code>'
                f'<span class="brand-role">{escape(t["role"])}{extra}</span></li>')
        out.append("</ul>")
    return "\n".join(out)


def brand_fonts_html(data):
    out = ['<ul class="brand-colors">']
    for k, t in data["tokens"].items():
        if t["group"] != "font":
            continue
        out.append(
            f'<li><span class="brand-swatch brand-aa" style="font-family:var(--{k})" aria-hidden="true">Aa</span>'
            f'<span class="brand-name"><strong>{escape(t["name"])}</strong><code>--{k}</code></span>'
            f'<code class="brand-value">{escape(t["value"])}</code>'
            f'<span class="brand-role">{escape(t["role"])}</span></li>')
    out.append("</ul>")
    return "\n".join(out)


CANVA_ORDER = ["/", "/about/", "/islamic-foundations-program/",
               "/sisters-circles/", "/community-programs/", "/enroll/", "/publications/", "/contact/"]

CANVA_GUIDE = """<section class="canva-page canva-guide" data-document-role="page" data-label="How to suggest changes">
  <div class="wrap">
    <span class="kicker">Knowledge Is Light Foundation website</span>
    <h1>How to suggest changes</h1>
    <p class="lead">Each page after this one is a copy of a page on the website. Edit it like any Canva design.
    Your changes don’t go live on their own: they get applied to the real website afterward.</p>
    <ol class="ruled">
      <li><span><strong>Change the wording</strong> by editing the text right where it is.</span></li>
      <li><span><strong>Swap a photo</strong> by replacing the image with one from your uploads.</span></li>
      <li><span><strong>Move, add or remove things</strong> freely; it’s fine if the layout gets messy.</span></li>
      <li><span><strong>Leave a comment</strong> for anything harder to show, like “make this section shorter” or “add the Ramadan program here”.</span></li>
      <li><span><strong>Say when you’re done</strong> so the changes can be put on the website. Each round gets a fresh copy.</span></li>
    </ol>
    <p class="small" style="margin-top:32px">Fonts and spacing here are close to the website, not exact. Menus and the phone layout aren’t shown.</p>
  </div>
</section>"""


def strip_width_media(css):
    """Remove every `@media (max-width: …)` block (they nest one level of braces)."""
    out, i = [], 0
    while True:
        j = css.find("@media (max-width", i)
        if j < 0:
            return "".join(out) + css[i:]
        out.append(css[i:j])
        depth, k = 0, css.index("{", j)
        while True:
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        i = k + 1


def write_redirect_stubs(site_url, rebase, preview):
    """GitHub Pages cannot send the 301s listed in src/_redirects, so each old
    address also gets a tiny page that forwards at once to the new one. Google
    reads an instant meta refresh plus the canonical link as a permanent move.
    Hosts that do read _redirects (Cloudflare Pages, Netlify) answer with the
    301 first and never serve these pages."""
    n = 0
    for line in (SRC / "_redirects").read_text().splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("#") or "*" in parts[0] or ":" in parts[0]:
            continue
        old, new = parts[0], parts[1]
        target = site_url + new
        robots = '<meta name="robots" content="noindex">\n' if preview else ""
        html = (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f"<title>This page has moved</title>\n{robots}"
            f'<link rel="canonical" href="{target}">\n'
            f'<meta http-equiv="refresh" content="0; url={target}">\n'
            f'<script>location.replace({json.dumps(target)} + location.search + location.hash);</script>\n'
            f'</head>\n<body>\n<p>This page has moved to <a href="{target}">{target}</a>.</p>\n</body>\n</html>\n'
        )
        stem = old.strip("/")
        if not stem:
            continue
        for dest in (OUT / (stem + ".html"), OUT / stem / "index.html"):
            if dest.exists():  # a real page lives here; leave it alone
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(html)
        n += 1
    return n


def write_canva_mirror(pages, site_url):
    """dist/canva.html: every page as one Canva page, for Canva's "import from URL".

    Sabrina edits and comments in the imported design; changes are applied back
    to src/ by hand (see README, "Suggesting changes in Canva")."""
    head_end = None
    by_path = {p: (label, html) for p, label, html in pages}
    sections = [CANVA_GUIDE]
    for path in CANVA_ORDER:
        if path not in by_path:
            continue
        label, html = by_path[path]
        if head_end is None:
            head_end = html.split("<body")[0]
        header = re.search(r"<header.*?</header>", html, re.S).group(0)
        main = re.search(r"<main[^>]*>(.*)</main>", html, re.S).group(1)
        footer = re.search(r"<footer.*?</footer>", html, re.S).group(0) if path == "/" else ""
        sections.append(f'<section class="canva-page" data-document-role="page" data-label="{escape(label)}">'
                        f"{header}<main>{main}</main>{footer}</section>")
    # Canva's importer turns list items into staggered bullets, so the copy uses
    # divs instead: <li class="x"> becomes <div class="li x">, and the stylesheet's
    # li/ul/ol selectors become .li/.ul/.ol. Only the Canva copy changes.
    tag_re = r"(?<![\w-])(li|ul|ol)(?![\w-])"
    css = re.sub(tag_re, r".\1", (SRC / "assets/css/tokens.css").read_text() + (SRC / "assets/css/site.css").read_text())
    css = css.replace('url("../img/', 'url("' + site_url.rstrip("/") + '/assets/img/')
    css = strip_width_media(css)  # always the desktop layout, whatever the importer's viewport

    def delist(html):
        html = re.sub(r"<(li|ul|ol)\s+class=\"([^\"]*)\"", r'<div class="\1 \2"', html)
        html = re.sub(r"<(li|ul|ol)(?=[\s>])", r'<div class="\1"', html)
        return re.sub(r"</(li|ul|ol)>", "</div>", html)

    sections = [delist(s) for s in sections]
    head_end = re.sub(r'<link rel="stylesheet" href="/assets/css/tokens\.css[^"]*">\n', "", head_end)
    head_end = re.sub(r'<link rel="stylesheet" href="/assets/css/site\.css[^"]*">',
                      "<style>\n" + css + "\n</style>", head_end)
    doc = head_end.replace('content="index, follow, max-image-preview:large"', 'content="noindex"')
    doc = re.sub(r"<title>.*?</title>", "<title>KILF website, Canva copy</title>", doc)
    doc += """<style>
  body { margin: 0; width: 1440px; }
  .canva-page { width: 1440px; background: var(--paper); overflow: hidden; }
  .canva-page .site-header { position: static; }
  .canva-guide { padding: 96px 0; }
  .canva-guide h1 { margin-bottom: 24px; }
  .canva-guide .ruled { max-width: 760px; margin-top: 40px; }
  *, *::before, *::after { animation: none !important; transition: none !important; }
</style>
<body>
""" + "\n".join(sections) + "\n</body>\n</html>\n"
    # absolute URLs so Canva can fetch every asset when it imports
    origin = site_url.rstrip("/")
    doc = re.sub(r'((?:href|src)=")/(?!/)', rf"\g<1>{origin}/", doc)
    doc = re.sub(r'srcset="([^"]*)"', lambda m: 'srcset="' + ", ".join(
        origin + e.strip() if e.strip().startswith("/") else e.strip() for e in m.group(1).split(",")) + '"', doc)
    doc = doc.replace('url("../img/', f'url("{origin}/assets/img/')
    (OUT / "canva.html").write_text(doc)


def main():
    brand_tokens.write()
    token_data = brand_tokens.load()
    site = json.loads((ROOT / "site.json").read_text())
    layout = (SRC / "_layout.html").read_text()
    # Preview mode (e.g. GitHub Pages concept): PREVIEW_URL=https://user.github.io/repo
    # serves the site under that URL/subpath and tells search engines not to index it.
    preview_url = os.environ.get("PREVIEW_URL", "").rstrip("/")
    site_url = preview_url or site["site_url"].rstrip("/")
    site["site_url"] = site_url
    base = urlparse(site_url).path.rstrip("/") if preview_url else ""

    def rebase(html):
        if not base:
            return html
        html = re.sub(r'((?:href|src|action)=")/(?!/)', rf"\g<1>{base}/", html)

        def fix_srcset(m):
            entries = [e.strip() for e in m.group(1).split(",")]
            return 'srcset="' + ", ".join(base + e if e.startswith("/") else e for e in entries) + '"'

        return re.sub(r'srcset="([^"]*)"', fix_srcset, html)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()

    # static files
    shutil.copytree(SRC / "assets", OUT / "assets")
    for f in SRC.iterdir():  # _redirects, _headers, etc.
        if f.is_file() and f.name != "_layout.html":
            shutil.copy2(f, OUT / f.name)
    # Logo files come straight from the brand kit (single source: brand/tools/kit.py)
    (OUT / "assets/brand").mkdir(parents=True)
    for name in BRAND_FILES:
        shutil.copy2(KIT / name, OUT / "assets/brand" / name)
    shutil.copy2(KIT / "favicon.ico", OUT / "favicon.ico")

    sitemap = []
    canva_pages = []
    for page_file in sorted((SRC / "pages").rglob("*.html")):
        raw = page_file.read_text()
        m = META_RE.match(raw)
        if not m:
            sys.exit(f"{page_file}: missing <!--meta {{...}} --> header")
        meta = json.loads(m.group(1))
        body = raw[m.end():]
        path = meta["path"]

        ctx = dict(site)
        ctx.update(meta)
        ctx["arch_line"] = ARCH_LINE
        ctx["arch_mark"] = ARCH_MARK
        ctx["brand_colors"] = brand_colors_html(token_data)
        ctx["brand_fonts"] = brand_fonts_html(token_data)
        ctx["today"] = date.today().isoformat()
        ctx["year"] = date.today().year

        canonical = site_url + (path if path != "/404.html" else "/")
        ld = [org_ld(site)] if path == "/" else []
        if path == "/":
            ld.append({
                "@context": "https://schema.org", "@type": "WebSite",
                "name": site["site_name"], "url": site_url + "/",
                "publisher": {"@id": site_url + "/#organization"},
            })
        if meta.get("breadcrumbs"):
            ld.append(breadcrumb_ld(site, [["Home", "/"]] + meta["breadcrumbs"]))
        for extra in meta.get("schema", []):
            extra = json.loads(render(json.dumps(extra), ctx))
            extra.setdefault("@context", "https://schema.org")
            ld.append(extra)

        ctx["content"] = render(body, ctx)
        ctx["canonical"] = canonical
        ctx["page_title"] = escape(meta["title"])
        ctx["page_description"] = escape(meta["description"])
        ctx["og_image"] = site_url + meta.get("image", "/assets/brand/og-image.png")
        ctx["robots"] = "noindex" if meta.get("noindex") or preview_url else "index, follow, max-image-preview:large"
        ctx["json_ld"] = "\n".join(
            '<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False) + "</script>" for x in ld
        )
        ctx["body_class"] = meta.get("body_class", "")

        ctx["css_v"] = asset_hash("assets/css/site.css")
        ctx["tokens_v"] = asset_hash("assets/css/tokens.css")
        ctx["js_v"] = asset_hash("assets/js/site.js")
        html = NAV_RE.sub(lambda m2: 'aria-current="page"' if meta.get("nav") == m2.group(1) else "", layout)
        # render layout; content is already rendered, protect it from a second pass
        html = html.replace("{{content}}", "\x00CONTENT\x00")
        html = render(html, ctx).replace("\x00CONTENT\x00", ctx["content"])
        for css_path in meta.get("css", []):  # page-only stylesheets
            tag = f'<link rel="stylesheet" href="{css_path}?v={asset_hash(css_path.removeprefix("/"))}">\n'
            html = re.sub(r'(<link rel="stylesheet" href="/assets/css/site\.css[^"]*">\n)',
                          lambda m3: m3.group(1) + tag, html, count=1)

        dest = OUT / (path.lstrip("/") + "index.html" if path.endswith("/") else path.lstrip("/"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rebase(html))

        if not meta.get("noindex"):
            sitemap.append((canonical, meta.get("priority", "0.7")))
            canva_pages.append((path, "Home" if path == "/" else meta.get("canva_label") or meta["title"].split(" | ")[0].split(" — ")[0], html))

    write_redirect_stubs(site_url, rebase, bool(preview_url))
    write_canva_mirror(canva_pages, site_url)

    today = date.today().isoformat()
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc><lastmod>{today}</lastmod><priority>{p}</priority></url>\n"
                  for u, p in sitemap)
        + "</urlset>\n"
    )
    (OUT / ".nojekyll").write_text("")
    if preview_url:
        (OUT / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    else:
        (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /canva.html\nDisallow: /brand/\n\nSitemap: {site_url}/sitemap.xml\n")
    print(f"Built {len(sitemap)} pages into {OUT.relative_to(ROOT)}/")

    if "--serve" in sys.argv:
        import http.server
        import functools
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
        print("Serving on http://localhost:8000  (Ctrl+C to stop)")
        http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler).serve_forever()


if __name__ == "__main__":
    main()
