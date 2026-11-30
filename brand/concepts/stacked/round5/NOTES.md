# Round 5: no lamp object (after `brand/research/REPORT.md`, sections 2, 3 and 5)

To rebuild (earlier rounds are not touched):

    uv run brand/tools/stack.py build round5

## Ground rules for this round

- No added lamp, chain, glow, gradient or pattern.
- Gold sits only on parts the mark already has: the dot of نور and the outer arch line.
- The dot is always **Amiri Bold's own dot of the noon**. It is cut from the font as the dotted noon minus the dotless noon, so it has the pen's own shape and angle.
- Kept from round 4: the teal niche, cream Amiri, نور nested above العلم's kashida, and the thin outer arch line (2 px in the 760-wide viewBox).

`sheet.png`, top row: D1a, D1b, D2a, D2b, D3a. Bottom row: D3b, D3c, then the one-colour versions D1a, D2a and D3b.

`small_sizes.png` shows every file at 64 px and 32 px (longer side), plus 32 px enlarged 3×.

## Direction 1: the letters are the light

| file | |
|---|---|
| `D1a_dot` | Dot at natural size (≈32 px), gold. Gold outer line kept. |
| `D1b_dot_large_noline` | Dot 1.3× (≈41 px), gold. No outer line. |
| `D1a_dot_mono` | One colour: teal on cream. The outer line is teal and the dot is knocked out in cream with the letters. |

**Top pick: D1a.**
- It is the calmest mark of the round. Cream letters in the dark niche are the light, and the single gold rhombus is the one accent, exactly where a reader expects the dot.
- D1b's larger dot shows more at 64 px. Without the outer line, though, the niche loses its finish, and 1.3× starts to look like emphasis rather than a dot.
- **At 32 px:** only the teal arch silhouette survives, with the dot as a 1–2 px gold fleck. That matches the report: the frame carries the identity at small sizes.

## Direction 2: the dot is the lamp, same pen

| file | |
|---|---|
| `D2a_hairline` | Dot 1.45× (≈46 px), gold, hung on one hairline. The hairline is exactly the outer arch line's width (2.0) and starts at that line's apex, so frame and hanger are one drawing. |
| `D2b_raised` | Same dot, no hairline, raised 34 px toward the apex. |
| `D2a_hairline_mono` | One colour. The hairline is teal on the cream page and cream inside the niche, as is the dot. |

**Top pick: D2a.**
- The shared line width is what makes it work. At full size the hanger reads as the frame continuing down to its lamp, and the dot needs no cap or window to read as hung. By the brief's test, it did not turn back into a lamp.
- D2b is weaker in both directions. Without the line it is just D1 with a big dot, and raising the dot weakens its tie to the noon's tooth (a reading risk).
- **At 32 px:** the hairline disappears and D2a falls back to the D1 favicon, which is fine.

## Direction 3: the letters build the mihrab

Teal letters on cream. There is no separate teal shape: the frame is drawn by the letters.

**How it's built:**
- The alif and the second lam of العلم (the leftmost stem) become the jambs.
- The first lam stays inside at about half height, so ال is still visible as alif + lam.
- Each jamb stem is cut on its straight shaft, below the flaring head. The same line, at the stem's own slant, runs on up to the spring point and then into a pointed arch in the site's arch proportions (arch.svg). Stems and arch are therefore one continuous stroke with no visible joint, checked at 1800 px.

| file | construction |
|---|---|
| `D3a_monoline` | (a) The arch at constant stem width: a geometric line, Masnoon-style. |
| `D3b_pen` | (b) The arch swept by a broad nib, the stem's own width held nearly flat (8°), along the arch curve. The verticals come out at full letter weight and the curve thins as it turns toward the apex, like Amiri's own strokes. The two halves meet in a point. |
| `D3c_pen_lift` | (c) My variant of (b): each half tapers to a point and stops just short of the apex. The keystone is a hairline gap, the light shown as a void (Louvre Abu Dhabi, Da'wah), with the gold dot of نور directly below it on the axis. |
| `D3b_pen_mono` | One colour: (b) all teal. |

**Top pick: D3b.**
- The modulated arch matches the modulated Naskh. D3a's constant line is a second, geometric system (it fails the report's pattern 1 more than it seems at first).
- D3c is the most poetic: the light enters at the keystone. But the gap is invisible at 64 px and can read as unfinished. Keep it as an idea for a calligrapher, not as a mark.
- I also tried a shorter, more compact niche. The stems get cut near their heads, the joints fail, and the proportion loses the niche feel. The tall niche (Umm al-Qura-like) is kept. Its empty upper half is the *mishkāt*.
- **At 64 px:** the outline arch still reads.
- **At 32 px:** the 1 px line fades and the letters smudge. As the report predicts, D3 needs its own favicon. Use D1's solid teal arch with the gold dot.

## Does Direction 3 need a calligrapher? Honest answer: yes, for the final

**What the code proves:**
- The construction works. The arch can grow out of the letters with no joint, and the reading order (العلم, then نور nested above the kashida) survives.
- D3b is a good **brief**, and usable as an interim mark.

**What it can't do:**
1. **The alif loses its head.** Cutting the stem to grow the arch removes the alif's head serif, so the right jamb is identified as an alif only by context. A calligrapher would keep a head or find a calligraphic way for the stroke to turn. *A native reader must check whether ال still reads.*
2. **The modulation is simulated.** It is a fixed nib on a geometric curve (the site's arch path). A real reed changes pressure and angle through the turn. The apex join in particular would be a pen lift and re-entry with a proper overlap, not two halves meeting.
3. **Stretched Naskh stems are even and straight.** Drawn by hand, the jambs would breathe (slight taper and swell over their length), and the arch would set its own proportions rather than borrowing the site's arch.
4. **Rhythm.** The spacing of alif-jamb, short lam and lam-jamb, and the size of نور in the court, are font-driven. A calligrapher would rebalance them by eye.

D1 and D2 need only the native-reader sign-off already listed in earlier rounds (reading order, the dot as the noon's dot).

## Recommendation

- **D1a as the primary mark**, with D1's teal arch plus gold dot as the favicon.
- **D2a** if the user still wants the lamp to be explicit: it is the most lamp you can have without drawing an object.
- **D3b** goes to a calligrapher as the brief, with this note and the report's references 2, 7, 8 and 10.
