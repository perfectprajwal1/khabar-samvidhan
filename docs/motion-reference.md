# Motion reference

Every card pulls its motion from this page. If a number here and a number in `pipeline/motion.py`
disagree, the code is the truth and this page is the bug. At 30 fps one frame is 33.3 ms.

The engine can express six things, and nothing else: **position**, **opacity**, **scale**,
**rotation**, **blur**, **clip** (how much of an element is drawn) and **tint** (a colour laid over
it). If a move needs something outside that list, it needs code first, not a number here.

## Curves

Solved as cubic-bezier(x1, y1, x2, y2), the same way CSS solves them. `motion.bezier(t, x1, y1, x2, y2)`
is the implementation.

| Name | cubic-bezier | What it does | Use it for |
| --- | --- | --- | --- |
| expo-out | (0.16, 1, 0.3, 1) | almost all the distance in the first third, then a long settle | the default entrance: phrases, kickers, source lines |
| quint-out | (0.22, 1, 0.36, 1) | faster still, less tail | numbers arriving, a strike landing |
| back-out | (0.34, 1.56, 0.64, 1) | overshoots past the target and comes back | only where overshoot reads as weight: a stamp, a chip |
| in-out | (0.65, 0, 0.35, 1) | slow, quick, slow | something that has to cross the frame, or a wipe that is watched |
| linear | (0, 0, 1, 1) | constant rate | the camera creep, a count-up, a drawn rule |
| in | (0.55, 0, 1, 0.45) | slow start, hard arrival | exits only; never an entrance |

Rules that come with the curves:

- Never mix two easing families inside one card. A card is expo-out or it is quint-out.
- Exits are short and simple: 4 frames, linear-ish, no curve of their own. An exit that draws
  attention to itself is a bug.
- A hold longer than 30 frames with nothing arriving in it and nothing moving through it fails
  the build (`motion.event_gaps`). A line that is breathing through the hold covers it, so a long
  pause between two spoken words is not a gap; the rendered frames are the real check
  (`visible.py`, 0.2 s window, 0.0012 bar).

## The named moves

| Move | Numbers at 30 fps | Suits | Must never |
| --- | --- | --- | --- |
| **phrase in** | 14 frames, expo-out. Opacity 0 -> 1 over the first 5. translateY 40 -> 0. Blur 10 -> 0 | `phrase`, `law` beats, `rule` | stack with the phrase before it; be longer than 16 frames |
| **phrase out** | 4 frames: translateY -16, opacity -> 0 | every beat leaving | start before its last word has been spoken |
| **pop** (`hero_slam`, `scale_step`, `number_echo`) | 10-12 frames, back-out. Scale 0.94 -> 1.00 (0.97 for `scale_step`), opacity 0 -> 1 in 5 frames | a hero phrase, a number, a counting total | be used for a body line |
| **stamp** (`stamp_land`) | 14 frames, back-out. Scale 1.06 -> 1.00, opacity 0 -> 1 in 5 | a stamp that lands, a chip | rotate more than 8° (see Devanagari) |
| **draw** | 8-9 frames, linear. Clip from 0 to full width, left to right | a strike through a line, a rule | draw right to left, or draw in more than 12 frames |
| **count** | 20 frames for money, 12 for a number the viewer acts on. Linear | `fee`, `count` | ease the digits; ease the frame around them instead |
| **word arrive** | 4 frames, expo-out. Opacity 0 -> 1 over the first 5, translateY 6 -> 0, no blur. Starts one frame before its own word | every spoken line | change the layout: the line is laid out once and cut, so size, breaks and position are the block's |
| **hold breath** | 16-frame cycle, 1.00 -> 1.06 -> 1.00, continuous, shared by every word of the line about the line's centre | every hold | become a pulse: frames between pulses are literally identical, which reads as a frozen flicker |
| **camera** | 1.00 -> 1.07 linear across the card, on the ground only | every card | touch the type: text is never resampled |
| **full-frame veil** | static gradient, alpha 190 at the top to 120 at the bottom | `full_frame` cards | stop short of an edge, or end at the band line |

## Where the assignment table still governs

`moves.entrance(card_type, index)` still hands out a different entrance per beat, and that is what
runs for everything that is not a spoken line: kickers, source lines, counters, the unit beside a
number, the end card, and any line the voice gave no word times for (a story with no take, or a word
list that cannot be reconciled with the drawn text).

Spoken lines do not use it. Every spoken word arrives on its own voice with `word_arrive`, the same
move every time, because the words are the variation: a line that built itself with a different
curve on every beat would read as decoration. The rule this replaces was "the reel never plays the
same entrance twice in a row", and it now holds only for the non-spoken elements above.

`moves.word_entrances(words, fps)` decides when each word starts arriving. A word arrives one frame
before its own spoken start; a word whose entrance would fall within two frames of the one before it
is pulled onto that earlier entrance, so a fast phrase reads as one movement rather than two pops.
The pull is capped at 120 ms ahead of the word's own voice, and `align.check_words` fails the build
if any drawn word ends up further from its own spoken start than that.

## Devanagari rules

- **Split at spaces only.** Never break a word, never break at a hyphen, never break inside a
  conjunct or a half-form.
- **One baseline per line.** A line is set at one size; a smaller line beside it gets its own
  baseline, not a raised or lowered one.
- **Uniform scale.** Scale a block as a block. Scaling a single line to fit mid-sentence is how a
  reel starts looking cheap, and it is banned.
- **Rotation only on chips and numerals, and under 8°.** Devanagari reads on its शिरोरेखा; past 8°
  the headstroke stops reading as a line of text.
- **Wipes run left to right, along the शिरोरेखा**, because that is the direction the script is read.
  A vertical wipe across Devanagari reads as a glitch.
- **Blur by type size.** 10 px of blur is right for a 160 px hero line and wrong for a 44 px line: at
  small sizes it turns the matras to mush. Halve the blur under 80 px.
- **Strike at 0.52 of the row height**, 10 px thick, so it crosses the body of the letters and not
  the शिरोरेखा.
- **Underline at baseline + 0.18 of the size.** Not at the font's descender, which in Mukta leaves a
  gap that reads as a mistake.

## Sources, reference only

Nothing from these is copied, vendored or added as a dependency. They are where the numbers and the
restraint come from, and each is listed with its licence so a future reader can check them.

| Source | Licence | What was taken from it |
| --- | --- | --- |
| [easings.net](https://easings.net/) | reference, no code copied | the named curve families and their control points |
| [Manim](https://www.manim.community/) | MIT | the idea of a small set of named animations with fixed timing, and its restraint about overshoot |
| [Motion Canvas](https://motioncanvas.io/) | MIT | the separation of a generator of values from the thing being drawn |
| [Revideo](https://re.video/) | Apache-2.0 | frame-exact timing as the unit of authoring |
| [Material Motion](https://m3.material.io/styles/motion/overview) | reference | duration bands: 100-200 ms for small changes, 300-400 ms for a full-frame transition |
| [Apple Human Interface Guidelines: Motion](https://developer.apple.com/design/human-interface-guidelines/motion) | reference | motion should explain a change, not decorate it; and the case for reducing it |

## Adding a move

1. Say which of the six properties it changes and at what frames.
2. Pick a curve from the table. If it needs a curve that is not there, argue for it here first.
3. Put the numbers in `pipeline/motion.py` (`entrance()` or a new mode), not in a story file.
4. Add a test that renders the first, middle and last frame of it.
5. Add a row to the table above, in the same commit.
