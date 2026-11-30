# Round 4: balancing the lantern against the lettering

To rebuild (earlier rounds are not touched):

    uv run brand/tools/stack.py build round4

Everything below is in `sheet.png`, side by side. Top row: A1, A2, A3, B1. Bottom row: B2, B3, then A3 on the tiers layout. `small_sizes.png` shows each at 180 px and 64 px, plus 64 px enlarged 3×.

All of it is flat. The light pool is drawn in five solid steps of ink blended toward gold-soft, so it is its own flat fallback: no gradients anywhere.

## A: minimalist lamp (plain niche, single-line hanger)

| file | lamp |
|---|---|
| `mihrab_A1_archlamp_star` | The site's arch (`arch.svg`) as the lamp body, solid gold, with one eight-point-star counter |
| `mihrab_A2_globe_flame` | A solid gold flame inside a thin round glass ring (the halo) |
| `mihrab_A3_archlamp_flame` | The arch lamp, with a flame counter instead of the star |
| `tiers_A3_archlamp_flame` | A3 on the paper layout, at 0.85× because a solid lamp weighs more there |

Each lamp has one detail. Each hangs by a 2.2 px gold line from the apex instead of chain links. The lamp body is 2.5× the round-2 star's height.

**Top pick for A: A3, the arch lamp with a flame counter.**
- The lamp repeats the niche's own outline, a small mihrab inside the big one. The flame says "light" without any ornament, so it is as plain as the arch and the letters.
- It survives shrinking best. At 64 px the counter closes, but the solid gold arch silhouette stays a clear, bright mark exactly where the noon's dot belongs.
- **A1** is a close second; its star matches round 2's motif if that matters.
- **A2** is the lightest and most elegant large. Its thin ring fades at 64 px and leaves a small gold speck.

## B: richer lantern, niche raised to match

Each B variant keeps a round-3 fanous on its chain.

| file | what's added |
|---|---|
| `mihrab_B1_pattern_hairline` | Fanous (c) with glow, plus a khatam star-and-cross field in ink-deep #0c2f2e on ink, clipped to the niche, plus an inner gold hairline arch |
| `mihrab_B2_pool_shadow` | Plain fanous (a), plus a stepped light pool cast on the niche wall around the lamp, the inner hairline, and an ink-deep offset shadow under every letter |
| `mihrab_B3_all` | Fanous (c), pattern, pool, hairline and shadow together |

**Top pick for B: B2, light pool + shadow.**
- It gives the letters and the wall the same depth as the lamp. The pool reads as light the lamp actually casts, so the richness has a reason. The shadow lifts the lettering to the lamp's level of finish.
- **B1's pattern** is handsome. It is the busiest at 180 px, though it fades quietly at 64 px.
- **B3** is the richest. Pool plus glow plus pattern starts to compete with the letters again.

**At 64 px:** B2's pool fades to a slight lightening around the lamp, and its plain fanous becomes a small gold dot. If B2 is used small, swap in the glow fanous (c) or the A3 lamp in a separate cut (see round 3's `mihrab_glow_small`).

## Overall

- **A3 is the better logo.** It is balanced, the same at every size, and needs only three colours (ink, paper, gold) with no tints.
- **B2 is the better illustration**, for a hero image, poster or print where the logo sits large.
- **A reasonable system:** A3 as the mark, B2 as a large-format version of the same composition.

## For a native reader

- Does the arch-shaped lamp still read as the dot of ن? It's a lamp shape rather than a lozenge, about 12 px above the tooth.
- In the tiers layout, does it read as hanging from the alif's foot?
- Does the letter shadow in B2 affect legibility? Everything is offset 3.5/4.5 px down-right.
