# Kufic round 2

Round 2 changes two letterforms and simplifies the lantern, based on feedback on
round 1. The round 1 files in `../` are kept as they were.

To regenerate everything:

```bash
uv run brand/tools/kufic.py
uv run brand/tools/kufic.py glyphs compare
```

![before / after](compare.png)

`compare.png`: the top row shows ع in العلم and the bottom row shows ور in نور,
round 1 on the left and round 2 on the right.

## 1. ور: the waw no longer touches the ra

In round 1, the waw's return stroke ran one unit past its loop and met the base
of the ra. The two read as one joined bar, which is wrong because و is a
non-joiner.

Now:
- The waw's tail ends flush under its own loop (`WAW_REACH = 0`).
- There is a 2-unit gap after the waw (`WAW_RA_GAP = 2`). Two units are needed
  because both tails sit on the same row. With only one unit, the two tails
  still looked like a broken bar.

نور is now set as nun, a kashida on ن‑و, the waw, the 2-unit gap, then the ra,
using `nur_gaps()`. The emblem (c) shortens the ن‑و kashida from 7 to 6 so the
total width stays at 15.

## 2. ʿayn: a closed form replaces the open horns

I drew three closed options in context, next to the mim:

| option | verdict |
| --- | --- |
| **`trap`**: an inverted-trapezoid loop, 5 wide by 4 tall. Its top is flat and its sides close in toward the baseline, leaving a trapezoid or triangle counter. | **Picked.** It is the familiar medial ʿayn shape (the inverted triangle of naskh, squared off). It can't be mistaken for the mim, which is a square loop, 3 by 3, with a 1-by-1 counter. Its flat top and slanted sides are also unlike the round loops of medial ف and ق. |
| `reem`: a solid 4-by-4 block with an inverted-triangle counter (Reem Kufi's medial ʿayn) | Too heavy next to the monoline strokes, and its counter is the first thing lost at small sizes. |
| `loop`: a closed 4-by-4 square loop with a 45° notch in the top | Reads like a square ص or a medial هـ, and is too close to the mim. |

The other styles are still in the code as `ain_med(style=...)`, and the
module-level `AIN` setting picks the default.

The bottom of the counter is two units wide on the centreline, so it stays open
at 64 px. At 32 px it softens but is still visible as a light wedge; see
`c_emblem_sizes.png`.

## 3. Lantern: minimal and monoline

There's a new `lamp()` helper. The lamp body is the site's pointed arch
silhouette, scaled small and solid gold. Its only detail is an eight-point star
cut out of it. It hangs on one plain gold line, with no chain, cap or finial.

I compared four variants: solid and outline, each with and without a star. The
empty outline is the purest form, but it reads as an object rather than the dot
of ن. The solid silhouette reads as a large dot, so I went with that.

Concept d has the same treatment. The lantern is now a single hexagonal fanous
outline at the letters' stroke width, on one hanger line. Its only detail is the
star, which doubles as the nun's dot. The cap, rail, tapered base and finial are
gone.

## Files

| file | what |
| --- | --- |
| `a_mihrab` | Mihrab with the new ʿayn, the ور spacing and the small arch-silhouette lamp over the nun |
| `b_minarets` | Rebuilt for consistency, letter changes only |
| `c_emblem`, `c_emblem_icon` | The emblem and its app-icon tile |
| `c_emblem_32/64/180` | Size tests (`c_emblem_sizes.png` shows them zoomed) |
| `d_lantern` | Hexagonal fanous lantern |
| `glyphs` | Letter test sheet |
| `compare` | The before/after crops |
| `sheet.png` | a, b, c and d together |

## Still for a native reader to check

- Does the trapezoid ʿayn read naturally as ـعـ in العلم, at both full size and
  32 px?
- With the 2-unit gap, does نور read as one word rather than نو + ر?
- In b, the dome's gold finial still sits above the ʿayn. Please confirm it
  can't be read as a dot (which would make the ʿayn a غ).

My ranking is the same as round 1: **a** as the primary mark, **c** as the
favicon, and **d** as the lantern alternative.
