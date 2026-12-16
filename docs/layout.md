# Layout: where everything sits in the 1080 x 1920 frame

Every position below is in pixels on the 1080 x 1920 canvas, taken from the renderer's own
constants in `src/theme.ts`. That file is the source of truth; this page is the human-readable
copy, so changing a number here without the same change in `theme.ts` is a bug.

## Story frame (`G` in `src/theme.ts`)

| Element | Position |
| --- | --- |
| Canvas | 1080 x 1920 |
| Text column | left `x = 80`, width `860`, right edge `940` (the last 140 px stay clear for the Reels/Shorts rail) |
| Logo | `x = 80`, `y = 168`, width `176` |
| Story card mount | `x = 0`, `y = 0` (full canvas) |
| Text block top | `y = 400` |
| Card deck bottom anchor | `y = 1040` |
| Red end rule | `y = 1066` |
| Caption capsule | `y = 1140`, height `100`, inner padding `40`, max width `860` |
| Strip (photo/clip panel) | `y = 1270`, height `650` |

## Legacy frame (`L`, kept for the outro and older callers)

| Element | Position |
| --- | --- |
| Canvas | 1080 x 1920 |
| Text column | left `x = 90`, `top = 430`, column `720`, wide `900` |
| Safe bottom | `y = 1110` |
| Logo | `x = 90`, `y = 200`, width `184` |
| Caption band | `y = 1130`, height `120` |
| Strip | `y = 1270`, height `650` |

## Type sizes (`T`)

| Role | Size (px) | Line height |
| --- | --- | --- |
| Hook | 104 | 1.30 |
| Highlight | 84 | 1.32 |
| Big number | 320 | - |
| Section | 48 | - |
| Caption | 52 | - |
| Minimum | 44 | - |
| Family | Mukta | - |

## Type ladders (`TS`)

The first rung whose line budget fits wins. Line height stays at or above 1.28 em so matras and
conjuncts stay inside their masks.

| Ladder | Rungs (size / line height / max lines) |
| --- | --- |
| display | 112/144/2, 100/130/3, 92/120/3, 84/108/4, 76/100/4 |
| headline | 76/100/2, 68/90/3, 60/80/4 |
| quote | 72/98/3, 64/88/4, 56/78/5, 52/72/5 |
| body | 52/68/2, 46/62/2, 42/56/3 |

## Palette (`K` in `src/theme.ts`)

| Token | Value |
| --- | --- |
| ink | `#110F0F` |
| paper | `#F3EDE3` |
| red | `#D7141E` |
| hot | `#F0303A` |
| deep | `#9E0C14` |
| icon | `#FFDC00` |
| icon badge | `#080501` |

## Card band (the reel pipeline, `pipeline/`)

The reel pipeline draws the top band of the split frame. These numbers live in `pipeline/cards.py`
(`Layout`) and `pipeline/compose.py`; that code is the source of truth.

| Element | Position (px) |
| --- | --- |
| Frame | 1080 x 1920, split at `y = band` (960) |
| Card band | `y = 0 .. 960`, everything under it is the presenter and stays transparent in the card layer |
| Text column | left `x = 72`, width `868`, right edge `940` |
| Centred blocks | left `x = 84`, width `856` |
| Logo | `x = 84`, `y = 88`, width `132` |
| Kicker | `y = 254`, size 44, dim |
| Body top | `y = 318` |
| Body bottom (soft) | `y = 892` |
| Citation source line | `y = 884`, size 32, with a hair rule 16 px above it |
| Fee rows (`act`) | `x = 80`, width 912, height 96, 12 px apart from `y = 462` |
| Panel (`panel`) | `x = 80`, `y = 330`, width 920, height 380 by default |

A line's size comes from the story (`size`), and it is shrunk only if it would run past the column.
`lead` is how far the next line starts, as a multiple of this line's size, which is how the vertical
rhythm of a card stays proportional when a line is set larger.

The `G` and `L` frames above belong to the Remotion renderer in `src/` and are unchanged; they are
not used by the reel pipeline.
