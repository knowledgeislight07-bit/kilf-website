# Knowledge Is Light Foundation — website

Static site for **knowledgeislight.us**. No Wix, no Squarespace, no monthly fee.

## Editing

| To change… | Edit |
|---|---|
| Email, phone, academic year, Google Form links | `site.json` |
| The current Sisters’ Circle (topic, day and time, blurb) | `current_circle` in `site.json`. It shows on the Sisters’ Circles page and the home page. Empty the `title` to hide it between circles. |
| The Request a Program form | `forms.request_program` in `site.json`. The Request a Program buttons on the home and Community Programs pages open it. |
| Page text | `src/pages/*.html` (plain HTML; the `<!--meta {...} -->` block at the top sets the Google title and description) |
| Header, menu, footer | `src/_layout.html` |
| Colors and fonts | `brand/tokens.json` (run `python3 build.py`; `/brand/` shows the result) |
| Images | `src/assets/img/` (logo and icons are copied from `brand/kit/` at build time) |

Build and preview locally:

```bash
python3 build.py --serve
```

Then open http://localhost:8000. The output goes to `dist/`. Python 3 is the only requirement.

### The contact form (`site.json`)
- **`web3forms_key`**: the access key of the form "Website contact form" in the Web3Forms account for `knowledgeislight07@gmail.com` (https://app.web3forms.com, free plan). The contact form posts to Web3Forms, which emails each message to that inbox. The key is public by design. If it is emptied, the form falls back to opening the visitor's email app with the message pre-filled.

## Publications

`src/pages/publications.html` presents *The Sought & The Promised*. Its text, chapter list and facts come from the book's files in the `kilf-press` project (`books/the-sought-and-the-promised/`), copied by hand. The cover is `out/cover-front.jpg` from there, converted to WebP:

```bash
cwebp -q 82 -resize 800 0 ~/Projects/kilf-press/books/the-sought-and-the-promised/out/cover-front.jpg -o src/assets/img/book-sought-promised-800.webp
```

When the book is out, replace the "Coming soon" wording and the email button with the links to buy and download it.

## Suggesting changes in Canva

Sabrina suggests website changes in Canva, without git. Each build writes `dist/canva.html`: every page at desktop width, each tagged as a Canva page, after a "How to suggest changes" page. It isn't linked anywhere, it's `noindex`, and `robots.txt` disallows it.

A round:

1. Deploy the site so `https://www.knowledgeislight.us/canva.html` is current.
2. Import that URL into Canva (Canva connector `import-design-from-url`, design type `website`) as **"KILF Website — suggestions (round N)"**. File it in the Canva folder **KILF Website — suggestions** (`FAHcbMB6alM`), and move the previous round into **Old rounds (ignore)** (`FAHcbL8G_Zs`).
3. Sabrina edits the text, swaps photos and leaves comments, then says she's done.
4. Read the design (`read-design` for text and page previews, `list-comments` for comments). Compare it with the site and apply the changes in `src/`. Reply to each comment with what was done.
5. Deploy, then start the next round with a fresh import.

Nothing flows back automatically: the code in `src/` stays the source of truth.

Known import limits: arch photos come in as plain rectangles (Canva doesn't import CSS masks), the small arch marks and list numbers are missing, and Canva substitutes the body font. These don't matter for suggestions.

## Hosting: GitHub Pages at www.knowledgeislight.us

The site is free to host on GitHub Pages. Every push to `main` rebuilds and deploys it (`.github/workflows/pages.yml`).

- **Domain:** `knowledgeislight.us` is registered at **Squarespace Domains**, and its DNS records are managed there (*Domains* → `knowledgeislight.us` → *DNS*). Until 2026-12-29 the nameservers pointed at Wix.
- **Website records:** four `A` and four `AAAA` records on `@` for GitHub Pages, and a `CNAME` from `www` to `knowledgeislight07-bit.github.io`. GitHub redirects the bare domain to `www.`, which is the address Google has indexed.
- **Email records:** the five Google `MX` records, plus the SPF and DKIM `TXT` records. Leave these alone, or mail to `@knowledgeislight.us` stops.
- **Custom domain:** set to `www.knowledgeislight.us` in the repository's *Settings* → *Pages*, with *Enforce HTTPS* on.
- **Preview builds:** set `PREVIEW_URL` when running `build.py` to build a copy that lives under another address and tells search engines not to index it.

## Keeping the #1 Google ranking

Her ranking comes mainly from the **domain name**, its age, and the links pointing to it, not from Wix. Keeping the same domain carries all of that over. The steps below cover the rest:

1. **Same domain, same `www.` host**: every canonical URL in the build uses `https://www.knowledgeislight.us`.
2. **Every old Wix URL forwards to its new page** (`src/_redirects`). For example, `/copy-of-about-us` goes to `/about/` and `/general-7` goes to `/islamic-foundations-program/`. GitHub Pages cannot send a real 301, so the build writes a small forwarding page at each old address: an instant refresh plus a canonical link, which Google treats as a permanent move. Old links and QR-code flyers keep working. If the site ever moves to a host that reads `_redirects` (Cloudflare Pages, Netlify), the same file gives real 301s.
3. **Same core title**: the homepage title still leads with "Online Islamic Education … Knowledge Is Light Foundation".
4. **Better on-page SEO than the Wix site:** each page has its own title and description, plus Open Graph tags for link previews. The build also adds structured data (`EducationalOrganization`/`NGO`, `Course` for the program, and breadcrumbs), an auto-generated `sitemap.xml` and `robots.txt`, and descriptive alt text. The pages are small and load fast, which Google rewards.
5. **After switching DNS (important):**
   - Set up **Google Search Console** for `knowledgeislight.us` (verify with a DNS TXT record at Squarespace) and submit `https://www.knowledgeislight.us/sitemap.xml`.
   - Use *URL Inspection* → *Request indexing* on the homepage.
   - Check the *Pages* report over the next 2–4 weeks for 404s. A brief ranking wobble during that time is normal.
   - Keep `_redirects` in place permanently.
6. **Google Business Profile** (free) for "Knowledge Is Light Foundation" strongly helps branded and local searches.

## Image licensing note
The Wix site's geometric backgrounds and illustrations are **Adobe Stock images licensed through Wix**. That license generally covers use only on a Wix site, so they were deliberately **not** reused here. This site uses the foundation's own logo and flyers, Unsplash photos (free license), and an original arch shape drawn in code (`src/assets/img/arch.svg`).
