# Round 6: D1a and D3b rebalanced about the arch's centre line

To rebuild (earlier rounds are not touched):

    uv run brand/tools/stack.py build round6

The dot no longer has to sit on the axis. نور is centred instead, and the dot falls where نور puts it.

"Optical" means the area-weighted centroid of the actual ink, measured with fontTools' StatisticsPen with the dot included. نور's optical centre sits **22 px right of its bbox centre**: the noon and waw carry the mass and the ر tail is light. For العلم the gap is 26 px, because the meem's thin tail stretches its bbox to the left. So (a) and (b) really differ.

- `sheet.png`, top row: D1a (a), (b), (c), D3b (a). Bottom row: D3b (b), then the one-colour D1a (a) and D3b (a).
- `debug/axis_sheet.png` (and `debug/*_axis.svg`) shows the dashed centre axis, with ◆ marking the optical centre and ○ the bbox centre (red for العلم, blue for نور).
- `small_sizes.png` shows each at 64 px and 32 px, plus 32 px enlarged 3×.

## D1a (filled niche)

Kashida shortened from 1350 to 1300, so العلم spans the niche evenly.

| file | العلم | نور | wall gaps L/R | court gaps L/R |
|---|---|---|---|---|
| `D1a_a_optical` | bbox-centred | optical | 53 / 53 | 35 / 106 |
| `D1a_b_bbox` | bbox-centred | bbox | 53 / 53 | 57 / 84 |
| `D1a_c_ilm_centred` | optical, centred as a whole under نور | optical | 19 / 86 | 69 / 73 |

**Pick: D1a (a).**
- The alif and the meem tail are equidistant from the walls.
- نور's heavy noon and waw sit on the axis, with the ر tail trailing left, and by eye that balances. In (b) the noon cluster visibly pulls right.
- (c) gives the most even court, but the meem nearly touches the left wall while the alif stands 86 px off the right. Equal wall gaps matter more to the eye than an even court.
- **The court gaps (35 / 106) can't be evened while العلم is centred.** With العلم centred, a longer kashida widens the court equally on both sides, so its offset from the axis is fixed by the glyphs, and نور on the axis sits left of the court's middle. Only a calligrapher redrawing ال or the meem could change that.

## D3b (letters build the niche)

Changes from round 5:
- The jambs are now **mirror-symmetric**. The alif and the second lam are cut at the same height, their centres placed at the axis ±247 px, and from there both jambs are drawn by the same nib at one weight. The font stems are 17.8 and 18.9 px; the drawn jambs are 18.4 px. Both jambs are vertical, both turn at one spring line (360), and the pen is mirrored for the left half so both sides thin identically into the apex.
- At the joints the font stem meets the drawn jamb with a sub-pixel change of angle and no notch (checked at 1600 px).
- **Upper niche reduced:** the jamb is now 400 px (from 436), spring 324 → 360, apex 74 → 118. No letter heads are cut beyond the jamb stems themselves.

| file | نور | court gaps L/R |
|---|---|---|
| `D3b_a_optical` | optical | 61 / 82 |
| `D3b_b_bbox` | bbox | 84 / 58 |

**Pick: D3b (a),** for the same reason as D1a: the mass sits on the axis.

The remaining asymmetry is in the letters themselves. The right jamb ends in the alif's foot on the baseline, while the left jamb flows into lam-meem with the meem dropping below.

## Small sizes

Unchanged from round 5:
- **D1a:** holds at 32 px as the teal arch with a gold fleck.
- **D3b:** its 1 px outline fades at 32 px, so it needs D1a's arch as its favicon.

One-colour versions of both picks are included: `D1a_a_optical_mono` and `D3b_a_optical_mono`.
