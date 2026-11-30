# Stacked compositions of العلم نور from free fonts: round 2 notes

Rebuild everything with:

    uv run brand/tools/stack.py            # self-test: anchor layout == HarfBuzz
    uv run brand/tools/stack.py build      # all files below + sheet.png
    uv run brand/tools/stack.py build mihrab   # just one

| file | what it is |
|---|---|
| `amiri_thuluth` | Amiri Bold. A kashida opens a "court" in العلم. نور sits in it. Tall alif and lams, full vocalisation الْعِلْمُ نُورٌ placed by hand as fill. |
| `ruqaa_swash` | Aref Ruqaa Bold. A swelling, sagging kashida (ع to ل) forms a bowl that holds نور. The whole piece rises 5° to the left, a nod to Diwani. |
| `amiri_tiers` | Amiri Bold, two tiers. نور hangs under العلم, framed by the alif's foot and a shortened meem tail. The ر is tucked under the meem. |
| `mihrab` | The court layout in paper on an ink arch (the site's `arch()`). The stems rise to a fixed gap below the arch. The noon's dot is a gold star hung on a chain from the apex, the lamp in the niche (24:35). |
| `sheet.png` | The four pieces side by side. |
| `specimens/phrase_features.png` | The phrase in both fonts under the default features, ss01–ss08 and `jalt`, plus three kashida positions. |
| `specimens/*_alternates.{png,txt}` | Every glyph reachable from each letter of the phrase through GSUB, labelled with the feature that reaches it. |

In every piece the dot of نور is the gold star. Amiri is shaped with dotless ٮ so that no second dot appears. In Ruqaa the dot is a separate mark glyph, which is simply dropped.

## Step 1: what the fonts actually contain for this phrase

**Stylistic sets and `jalt` do nothing to العلم نور.** In both fonts, all ten settings shape to exactly the same glyphs as the default (marked in red on `phrase_features.png`).
- **Amiri:** ss02 and ss04 reach a few alternates of ا, ل, م and ن, but only in contexts this phrase doesn't have. ss06 only touches the lam of the الله ligature.
- **Aref Ruqaa:** ss03 is a decorative final noon. `jalt` gives the big-bowl *isolated* ل and ن (g00408, g00417, g00409). None of our letters is isolated.

**Glyph names are stripped** in these Google Fonts builds (`glyph01234`), and Amiri Bold's IDs differ from Regular's. The only way to find alternates is to walk the GSUB lookups. `stack.alternates()` does this.

**Aref Ruqaa** has 24–32 contextual `calt` forms each for ل, ع, م and ن. Most are height or width variants keyed to the next letter.
- It also has a family of descending forms: ع g00352/g00364, ل g00355/g00367, م g00356/g00368 and the tooth g00347/g00359. These are the forms the font uses before a medial ه (e.g. لهب), which in Ruqaa is joined from above.
- I tried them as stacking forms for this phrase. Their exit anchor sits at the bottom of the tail, so before ل or م the tail hangs in mid-air. **Not usable** (rejected; not shipped).
- Ruqaa does stack ل over م by itself: medial ل exits at y=171 and final م enters at y=404. That step comes for free in every Ruqaa piece.

**Amiri** reaches about 150 alternates for these seven letters, almost all through `rlig`: ل 54, ن 44, م 37, ع 11, ر 10, ا 8, و 3.
- These are Naskh contextual forms and pieces of its stacked ligatures. They are useful for Naskh, but none of them is a Thuluth form.
- Amiri has no cursive anchors on these letters. It joins at the baseline edges.

**Kashida**
- **Amiri** has a real, drawn tatweel, and ligatures that turn runs of 2–7 tatweels into single long strokes. Stretched, it is clean. There are ~3 px bumps at 1800 px wide where it meets the letters, which is the font's own design.
- **Aref Ruqaa's tatweel is an empty, zero-width mark.** The font cannot elongate at all.
- `stack.py` therefore draws a synthetic kashida:
  - It probes the outline to measure the stroke at both joins.
  - It overlaps both letters so the union is seamless.
  - It tapers from one thickness to the other, with optional swell (`thickness`) and sag.

## Step 2: the composition layer (`brand/tools/stack.py`)

Glyphs come from `Font` / `Word` / `glyph()` and are placed as `Piece`s on a `Composition`. `shape.py` is not modified.

- **`Word(font, text)`** shapes with HarfBuzz, then re-lays the glyphs itself in logical order:
  - Each entry anchor is joined to the previous glyph's exit anchor (GPOS `curs`). Each joined run is shifted so its last letter sits on the baseline, which is HarfBuzz's RightToLeft behaviour.
  - Marks travel with their base.
  - The self-test checks that, for unedited text, this reproduces HarfBuzz to 0 units in all four fonts.
- **Editing a word** (re-run `layout()` after these):
  - `swap(i, glyphname)` uses any alternate, not just the one shaping picks.
  - `kashida(i, length, sag, thickness)` elongates a join.
  - `stretch(i, above, dy)` raises an ascender.
  - `squash(i, below, factor)` shortens or lengthens a descender.
  - A glyph's `nudge` moves it, and the rest of its joined run follows.
- **Placing loose pieces:** `glyph(font, ref, x, y, size, rotate)` places any glyph (an alternate, a harakah, an ornament). `star_piece()` makes the khatam as a Piece.
- **Clean output:** `Composition.svg()` unions every piece of one role (ink, mark, gold, paper) into a single path with skia-pathops, so overlapping glyphs become one clean outline.
- **Overlap checks:** `check()` and `clear()` use path intersection to report pieces that touch, or that come within a gap. Every build prints its checks, and all four pieces pass.
- **Specimens:** `alternates()` and `alternates_sheet()` produce the specimen sheets.

## How close does it get? (honest version)

These are good layout studies. They are not calligraphy.

- **What reads well:**
  - The two-word structure: a word nested in a court or bowl, or hung on a second tier.
  - The light motif.
  - The letters, which join correctly. Every join is the font designer's own anchor, or a measured kashida.
- **What a trained eye sees:** typeset Naskh and Ruqaa, rearranged.
  - At logo size on a website the effect carries. At poster size the gap is obvious.
  - Roughly: a convincing title-composition silhouette at a glance, but not the letterforms.

### What the free fonts could not do

1. **No Thuluth or Diwani letterforms.**
   - Amiri is Naskh. Stretching its alif and lam gives long, straight shafts of even width. A Thuluth shaft has the *tarwīs* head, a slight bow and nib modulation.
   - The ain, meem and noon are Naskh shapes. There is no open Thuluth ʿayn, no *mursal* meem tail sweeping under the line, and no big Thuluth noon bowl.
2. **No vertical ligatures for this phrase.**
   - Jali compositions stack letters *within* a word: لم as ل over م with a hooked join, a raised ع, ر and و tails swept under the next word.
   - The fonts have such stacks only for other letter pairs (Amiri: لمح-type contexts; Ruqaa: before ه). Forcing them breaks the joins (see the Ruqaa descending forms above).
3. **Swash.** Ruqaa's only swashes are for isolated ل and ن. The bowl in `ruqaa_swash` is synthetic: geometrically clean, but its swell is not a real pen stroke.
4. **Harakat and fill.**
   - The fonts' marks are Naskh-proportioned and upright. Thuluth harakat are slimmer, slanted and sized to the composition.
   - Real Thuluth also uses purely decorative fillers (small ع, ط, ح and miniature harakat). I deliberately used only the correct vowels of الْعِلْمُ نُورٌ as fill. A misplaced filler can read as a letter, and that needs a calligrapher's judgement.
5. **Stroke crossings.** Thuluth lets one word's tail pass over another's stroke. With a single-colour union, any crossing merges into a blob, so every piece keeps the words apart.

## What a native Arabic reader or calligrapher must check

- **Reading order** (all of them, especially the three nested pieces): does the eye read العلم first, then نور?
  - Watch for "نور العلم" ("the light of knowledge"), a real phrase with a different meaning. That is the main risk of putting نور *inside* العلم.
  - `amiri_tiers` is the safest: it reads top line, then bottom line. نور never extends right of the alif (the code enforces this).
- **The star as the dot:** is it unmistakably the dot of ن? In `mihrab` it hangs ~46 px above the tooth on a chain. In `amiri_tiers` it sits next to the alif's foot.
- **`amiri_thuluth` vocalisation:** الْعِلْمُ نُورٌ — check each mark:
  - Sukun on the lām of al-, which is correct for a moon letter.
  - Kasra under ع, sukun on ل and damma on م.
  - Damma on ن (placed above the star) and tanwīn ḍamm on ر. No mark on و.
  - The alif carries no waṣla. Is ٱ wanted?
  - The damma of م sits left of the second lam's stem: does it read as belonging to م?
  - The sukuns sit above very tall stems.
- **Kashida placement:**
  - العـــلم (after ع) is used in three pieces. Is that an acceptable place to elongate, and is the length acceptable?
  - Ruqaa normally avoids kashida. Is the bowl in `ruqaa_swash` acceptable, or too foreign to the hand? There is a small notch where the ain's flat-cut tail meets it.
- **Edited letters:**
  - The meem tail is shortened to 0.55 in `amiri_tiers` and 0.5 in `mihrab`.
  - Stems are stretched by 200–600 units.
  - Are any of these proportions wrong to a trained eye?
- **The 5° tilt** of `ruqaa_swash`: does it read as Diwani-like movement, or just as crooked?

## Paid font or calligrapher?

- **A paid Thuluth or Diwani font is only a half-measure.**
  - It would fix point 1: real letterforms, and `stack.py` would drive it unchanged.
  - It would not fix points 2–5, because a font gives you a line of text. The vertical stacks, swept tails and fillers that make a title composition are drawn per phrase, not typed.
  - Check the licence before using any OS-bundled calligraphic font in a logo; those are often restricted.
- **A commissioned calligrapher looks worth it** for the master mark. A two-word phrase, plus the dot-as-light idea, is a small, well-defined brief.
  - Use these four layouts as the brief: "this structure, in Thuluth jali (or Diwani), with the dot of نور as the light".
  - Ask for a high-resolution scan of the inked original, or vector artwork.
  - The pipeline here (potrace to outlines, union, palette, arch, star) can then turn their work into the finished SVG set.
- **Either way, have a native reader sign off** on reading order and vocalisation before anything ships.
