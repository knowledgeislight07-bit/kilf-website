# Round 3: the dot of نور as a lantern

To rebuild only round 3 (no round-2 file is touched):

    uv run brand/tools/stack.py build round3_explore   # explore/: 4 lanterns x 2 layouts + small_sizes.png
    uv run brand/tools/stack.py build round3           # finals below + small_sizes.png + sheet.png

| file | |
|---|---|
| `tiers_fanous` | `amiri_tiers` with lantern (a) |
| `tiers_glow` | `amiri_tiers` with lantern (c) |
| `mihrab_fanous` | `mihrab` with lantern (a) on a chain |
| `mihrab_glow` | `mihrab` with lantern (c) on a chain |
| `mihrab_glow_small` | A cut for 64 px and below: lantern 1.5× larger, heavier chain and arch line |
| `sheet.png` | The four finals |
| `small_sizes.png` | Each final at 180 px and 64 px (longer side), plus the 64 px version enlarged 3× |
| `explore/` | All four lantern ideas in both layouts, with their own `small_sizes.png` |

## The four lanterns

All four are flat: solid gold #b8862b, with the glow in gold-soft #e9d7a8 and no gradients. Cut-outs are real holes, so they show paper or the ink arch behind them.
- **(a) Fanous:** hanging ring, onion cap, faceted glass body with an eight-point star cut out, base and drop. The body is 2.4× the old star's height.
- **(b) Glass mosque lamp:** a thin gold outline (flared neck, round body, foot) with the star burning inside and six fine rays (24:35, "the glass as if it were a brilliant star"). The first version read as a sun and was reworked.
- **(c) Fanous with glow:** lantern (a) inside a pointed gold-soft glow. The glow is two intersected circles, so its pointed outline echoes the arch. It is drawn as a flat shape, not a blur. In the mihrab it hangs on a chain of alternating links. The lantern is 2.5×, with the glow beyond it.
- **(d) My idea, the nuqta itself:** Amiri's own pen-made dot, extracted as the dotted noon minus the dotless noon, scaled up, with the star cut out. A version with an echoed outline halo looked like an app tile and was dropped.

## Strongest two: (c) glow and (a) fanous

- **(c) is the most pronounced, and the only one that survives shrinking.**
  - At 64 px it is still clearly a lit lamp, because the glow keeps a readable shape where everything else becomes a speck.
  - On the ink arch it is the strongest element after the letters.
- **(a) is the cleanest at medium and large sizes.**
  - It reads as a lantern at 180 px and becomes a solid gold dot at 64 px.
  - The star cut-out closes up below about 100 px, but the silhouette holds.
  - It has one colour fewer than (c), which is useful for embroidery, stamps and foil.
- **(b) is the first to fail.** Its thin glass line and rays vanish at 180 px and are gone at 64 px. It is the prettiest large, and the weakest as a logo.
- **(d) reads as a dot at every size**, but not as a lantern. That makes it a good fallback favicon, but it doesn't answer the brief to make the light pronounced.

## Small sizes (see `small_sizes.png`)

- **At 180 px:** all of the finals work. The mihrab chain is a hairline but visible.
- **At 64 px:**
  - The tiers layout is tall and narrow, so the letters get thin. The lantern survives as a gold blob, and the glow version is better.
  - In the mihrab, the regular chain disappears and the lantern shrinks to a few pixels.
  - **Use `mihrab_glow_small` at 64 px and below.** In it the lamp is unmistakable and the chain still shows. It looks heavy at 180 px, so it is a small-size cut only.
- For a 16–32 px favicon, neither layout's letters will read. Use the lantern alone, (c) or (d), as the icon.

## Proportion changes and checks

- **Mihrab:**
  - نور moved 40 px left within its space above the kashida (`noon_shift` 30 → −10). The whole word is now centred under the apex, with letters at x 108–653 inside an arch spanning 60–700. Margins are 48 and 47 px; in round 2 they were 8 and 87, and the meem hugged the arch.
  - The nested order, نور over العلم's kashida (as in the classic Thuluth basmala), is unchanged.
  - The lantern hangs plumb from the apex and is the noon's dot.
- **Tiers:** نور drops until both it and its lantern clear العلم by 24 px. It never moves right of the alif, which keeps the reading order. That opens the gap between the lines by roughly 45–70 px.
- **Glow lanterns:** these are lifted so the glow's tip, not the lantern body, clears the noon's tooth.
- **Overlap checks:** every build runs `check()` on letters, نور, lantern and chain. All finals pass.

## For a native reader (in addition to round 2's list)

- **Does the lantern still read as the dot of ن?** This matters most in the mihrab, where it hangs on a chain about 12 px above the tooth plus the glow. Or does نور read as dotless ٮور with a separate lamp above it?
- **In the tiers layout**, the lantern sits right under the alif's foot. Does it read as hanging from the alif, and is that a problem?
