# The reel pipeline

One story file in, one 1080 x 1920 reel out. The pipeline is Python: it draws every frame with
Pillow, synthesises the sound with numpy, and masters and encodes with ffmpeg. No footage, no stock,
no music library, no key, no network.

This is the path the approved धारा ३१ reel was built with. The Remotion renderer in `src/` is the
older design surface from this repo's travel past; it is kept and unchanged, and nothing in the
build path goes through it.

## The frame is split in two

| Band | Who draws it |
| --- | --- |
| `y = 0 .. 960` | the card layer, this repo |
| `y = 960 .. 1920` | the presenter face, rendered separately on Kaggle |

The card layer is rendered as a full 1080 x 1920 frame whose bottom band is **transparent**, not as
a cropped 1080 x 960 image. One frame size everywhere means the compositing step is a straight
overlay at `(0, 0)` with no scaling and no arithmetic to get wrong, the card layer can be opened and
looked at as an ordinary frame, and the band edge can never drift between the two steps. The cost is
a transparent half in each PNG, which compresses to almost nothing.

`band` is a story field (960 by default). `compose.py` refuses to draw a card past it, so a line
that would run under the face fails the build with the layer's position instead of shipping.

## Steps

    pipeline/story.py      read and check the story file
    pipeline/timing.py     every word's start, the frame count, the sound cues, and the checks
    pipeline/cards.py      the card system: colours, type, background, logo, shapes, band geometry
    pipeline/compose.py    the card set: a story card in, layers out
    pipeline/motion.py     the layer model and the engine that draws one frame
    pipeline/frames.py     every frame of the card layer
    pipeline/audio.py      the bed, the hits, the duck, mixed under the voice
    pipeline/encode.py     loudness master and the final encode
    pipeline/composite.py  the presenter clip under the card layer
    pipeline/build_reel.py the entry point that runs the steps above

## Commands

Build the card layer and the mastered mix (this is the step that runs every time):

```bash
python3 -m pipeline.build_reel stories/dhara31/story.json
```

Put the presenter face under it (this is the step that finishes the reel):

```bash
python3 -m pipeline.composite --build out/dhara31 --presenter /path/to/face.mp4 \
    --out out/dhara31/reel.mp4
```

`--presenter placeholder` fills the band with a flat block and a hairline rule, for a test render
with no face yet. Every other value is a path, and a path that is not there stops with a message
naming the file and what was expected; nothing is encoded.

Check a story's timing without rendering anything:

```bash
python3 -m pipeline.timing stories/dhara31/story.json
```

Look at a few frames before committing to the whole render:

```bash
python3 -m pipeline.build_reel stories/test-citation/story.json --stills 1.0,7.5,13.5
```

## The story file

One folder per reel, `stories/<id>/`, holding `story.json` and its voice file:

```json
{
  "id": "dhara31",
  "voice": "voice.ogg",
  "fps": 30,
  "band": 960,
  "article": {"number": "धारा ३१", "heading": "शिक्षा सम्बन्धी हक",
              "citation": "नेपालको संविधान · भाग ३ · धारा ३१(२)"},
  "cards": [
    {"type": "citation", "in": 18.13, "out": 25.14, "kicker": "धारा ३१(२)",
     "source": "नेपालको संविधान · भाग ३ · धारा ३१(२)", "y": 330,
     "lines": [{"text": "धारा ३१ भन्छ,", "at": 18.29, "size": 100, "lead": 1.15}]}
  ],
  "sound": {"hits": [{"kind": "subdrop", "at": 28.4, "gain": 0.55}],
            "lifts": [[28.6, 29.9]], "gaps": [[47.1, 47.2]]}
}
```

Every time is in seconds from the first frame. `in`/`out` are the card's window; a line's `at` is
when its first word starts in the voice; the words after it follow 40 ms apart (a line can override
that with `gap`). Nothing is inferred from the audio, so what the timeline says is what the reel
does, and `timing.py` checks every line starts inside its card and its last word lands before the
card ends.

A line takes `text`, `at`, `size` (px), `tone` (`paper`, `dim`, `faint`, `red`), `lead` (how far the
next line starts, as a multiple of this line's size), `width` (a fraction of the column, a maximum
when `size` is given), `reds` (words drawn red), `y` (jump to this height) and `gap`.

## The card set

| Type | What it is | Fields |
| --- | --- | --- |
| `hook` | the question, and the article chip stamped on | `lines`, `chip` |
| `lines` | plain lines of story | `lines`, optional `chip` |
| `panel` | a box that acts out a moment (a counter, a fee, a button) | `kicker`, `unit`, `title`, `amount`, `button`, `y`, `height` |
| `bubble` | one short quoted line in a dark speech box | `kicker`, `lines[0]`, `y` |
| `citation` | the article verbatim, with its source under a rule | `kicker`, `source`, `lines` |
| `act` | the law's own words, then a full-red frame of struck rows | `lines`, `flash` |
| `action` | what the viewer can do, with the number they need | `lines`, `number`, `captions`, `wash` |
| `end` | the article and its subject, and the channel line | `label`, `y` |

The article chip is the red label that drops in at an angle with a glow behind it (`chip` on a
`hook`, `x`/`y`/`size`/`glow` place it). The kicker is the small line above the body. The citation
card is the one card that always carries its source line at the bottom of the band.

`act.flash` is the turn of the reel: a red ground over the band at `at`, the source line, the
heading, then one struck row per fee head (`rows`, `rows_at`, `rows_y`, `row_height`, `row_gap`)
and an optional `closing` line.

## Motion

Five entrances, all from the approved reel's card spec (`motion.py`):

| Mode | Motion |
| --- | --- |
| `word` | 24 px rise and fade over 200 ms; words 40 ms apart |
| `pop` | scale .78 -> 1.06 -> 1 over 260 ms |
| `stamp` | drops 140 px from above at -14°, scale 1.3, overshoots to .97, settles |
| `hard` | no motion (a cut) |
| `fade` | opacity only, eased |

Cards cut hard into each other. Nothing scales except a pop or a stamp.

## Sound

Synthesised in `audio.py`, no samples and no music files:

- **Bed** 64 BPM, a 55 Hz sub tick on the beat and a soft hat on the offbeat, sitting 19 dB under
  the voice RMS, ducking 3.5 dB under speech with a 250 ms release, lifting 4 dB in the pauses the
  story marks (`lifts`).
- **Hits** `riser`, `thump`, `tick`, `kick`, `subdrop`, `stamp`, `sweep`, `big`, `burst`, `clock`,
  each placed at the time the story gives it. Noise comes from a fixed seed, so a story always
  builds the same mix.
- **Gaps** cut the bed and the hits for a beat of air (`gaps`).

The धारा ३१ story builds a `mix_raw.wav` that is byte-identical to the approved reel's.

## Loudness and encode

-14 LUFS integrated, true peak no higher than -1.5 dBTP, two-pass `loudnorm` then a limiter at
-2.7 dB (0.73), because two earlier passes came back at -1.3 and -1.4 dBTP after AAC. The encoder
strips metadata (`-map_metadata -1`, bitexact flags), so nothing about where or how the reel was
made travels with the file.

## What a build writes

    out/<id>/cards/00000.png ...   the card layer, one 1080x1920 PNG per frame
    out/<id>/mix_raw.wav           voice + bed + hits
    out/<id>/mix_final.wav         the same mix mastered to -14 LUFS
    out/<id>/build.json            fps, duration, band, frame count, card windows
    out/<id>/reel.mp4              only after composite.py runs

`build.json` is what `composite.py` reads; it is why the two commands can be run hours apart, and
on different machines.
