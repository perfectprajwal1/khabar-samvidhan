# Layout: where everything sits in the 1080 x 1920 frame

Every position below is in pixels on the 1080 x 1920 canvas, taken from the pipeline's own
constants in `pipeline/cards.py` and `pipeline/compose.py`. That code is the source of truth; this
page is the human-readable copy.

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
