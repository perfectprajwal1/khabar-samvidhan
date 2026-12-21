# The reel pipeline

One story file in, one 1080 x 1920 reel out. The pipeline is Python: it draws every frame with
Pillow, synthesises the sound with numpy, and masters and encodes with ffmpeg. No footage, no stock,
no music library, no key, no network.

This is the only build path in the repository: Pillow frames, numpy sound, ffmpeg encode. There is
no second renderer here.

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

### The face strip: crop, join, sharpen

Three rules, from pk's verdict on 2026-12-19 that the lips read thick:

1. **The still is the face-framed crop**, not the full portrait:
   `python3 -m pipeline.face assets/face/esrgan_frame.png --crop-to assets/face/presenter_face.png`.
   The join renders 512 square, so the mouth gets more pixels when the face fills the frame.
   `face.FACE_BOX` keeps the top of the head and the top of the shoulders.
2. **The join runs the Real-ESRGAN pass** in the same Kaggle session, at the settings
   khabar-brain-open uses: ESRGAN 2x blended 65/35 with a lanczos resize, grain sigma 5,
   then 1080x1080 centre-cropped to 1080x960. It writes `esrgan_strip_1080x960.mp4`.
3. **The composite uses that strip as delivered.** A presenter clip that is already
   1080x960 is laid into the band without being scaled or padded again; scaling it would
   throw the sharpening away. A 512 clip still works, and is scaled as before, but the
   band then carries the upscale that made the lips thick.

Check a story's timing without rendering anything:

```bash
python3 -m pipeline.timing stories/dhara31/story.json
```

Look at a few frames before committing to the whole render:

```bash
python3 -m pipeline.build_reel stories/test-citation/story.json --stills 1.0,7.5,13.5
```

## The director

`pipeline/director.py` decides how a story is told and writes it into the story file, so a human can
overrule any of it by editing JSON:

    python3 -m pipeline.director stories/dhara31/story.json --dry        # the field-level diff
    python3 -m pipeline.director stories/dhara31/story.json --density    # how dense the cut is
    python3 -m pipeline.director stories/dhara31/story.json --calibrate  # the rules against the author
    python3 -m pipeline.director stories/dhara31/story.json --write      # write the decisions in

Rules carry it: card type from what the card is (an `amount` is a fee, `rows` are struck, a `number`
is a count, a beat-less last card is the end, an article kicker with more than one beat is the law),
one red word per card from a closed lexicon and never on two cards in a row, full frame on a card
that opens on तर or तैपनि plus the end card capped at two, sound hits derived from that structure,
one lift at the longest quiet pause per card, gaps before a big hit and before a full-frame turn,
and the moves assigned by card type and beat position with no move twice in a row.

A model is optional and may only break four ties (the red word, a full-frame turn, a signature move,
a type override). It never returns times. `director.gate()` refuses any answer that rewrites a word,
moves a time, writes outside its whitelist, or breaks a cap, and the story's own gates run again on
the merged file. With no model the director still ships: the rules alone produce a buildable story.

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
when `size` is given), `y` (jump to this height) and `gap`. A field this pipeline does not draw
(`chip`, `reds`, `flash`) is refused at load rather than accepted and ignored.

## House rules (2026-12-16, approved)

These are the defaults every story inherits. They replaced the first port's look, which read as a
slideshow: frozen holds, one 0.2-0.4 s move everywhere, no hierarchy.

**One phrase per beat.** A card is a list of `beats`; each beat replaces the one before it and they
never stack. A beat starts 3 frames before its voice and leaves in 4 frames when the next arrives.
The line breaks in the script are the beats.

**Hierarchy by size.** A hero beat (three words or fewer) is set at about 160 px, a normal beat at
about 105 px, and nothing goes under 44 px; only the quoted article may be smaller. A phrase wraps
to at most two lines.

**Entrance, word by word.** A line is laid out once, as one block, and then cut into its words down
columns that hold no ink; the pieces put back together rebuild the block pixel for pixel, so the
type, size, colour, breaks and position are the block's and only the arrival changes. Each word
starts arriving one frame before its own spoken start, on a 4-frame fade with a 6 px lift; a word
within two frames of the one before it is pulled onto that earlier entrance so a fast phrase reads
as one movement, never more than 120 ms ahead of its own voice. The line then holds with a
continuous 16-frame breath (1.00 -> 1.06 -> 1.00) and leaves 16 px high in 4 frames.

Lines the voice gave no word times for, and everything that is not spoken (kickers, source lines,
counters, the end card), still use the move library's per-beat assignment: 14 frames,
cubic-bezier(0.16, 1, 0.3, 1), opacity 0 -> 1 over the first 5 frames, translateY 40 -> 0, blur
10 -> 0. See `docs/motion-reference.md` for where that table still governs.

**Camera.** Every card's ground creeps 1.00 -> 1.07 linearly across its life. Only the ground is
resampled; the type is never resized, and the channel mark is not part of the ground at all: it is
its own layer pinned at 84,88 (132 px wide at 0.6 scale, 55% alpha), so it holds the same pixels on
every card while the ground moves under it. Full-frame cards carry no mark, as before. No card
holds still for more than 30 frames without an event; `motion.event_gaps()` reports any that do,
counting the words as they arrive and treating a line that is breathing through a hold as covering
it.

**Grain.** 4% over the whole finished frame, added in the encode pass (`noise=alls=4:allf=t`), so the
reel does not band after a re-encode.

**Type, not widgets.** No pill buttons, no coin icons, no blockquote bars, no hairline-rule footers,
no sticker over text, no dimming text to grey as an "already said" state, no shrinking a line
mid-sentence to fit, and no red text on red. No line of type runs to the column's edge either: a
line that would end closer than 88 px to it steps its size down (`MARGIN`/`CAP` in compose.py),
and a line that cannot fit even at the 44 px floor fails the build by name. The article number sits behind everything as a ghost
numeral: 760 px of ink, 6% cream, bleeding off the bottom corner, creeping 1.00 -> 1.08 across the
reel. That is the series signature.

**Full-frame cards.** A card marked `"full_frame": true` draws over the whole 1080x1920 with a scrim
(`"scrim"`: 0-255), so the presenter is seen full-bleed behind the type. Every other card draws in
the top band only. In धारा ३१ the turn (33.86 s) and the end card are full-frame.

## The card set

| Type | What it is | Fields |
| --- | --- | --- |
| `phrase` | the default: one phrase per beat | `beats`, optional `kicker` |
| `law` | the article verbatim, one clause per beat, source under it | `kicker`, `source`, `beats` |
| `fee` | a number counting up from zero, nothing around it | `kicker`, `amount`, `note` |
| `rule` | one line said plainly, then struck through in red | `kicker`, `beats`, `strike` |
| `struck` | the law's own list, each line struck out as it lands | `source`, `rows`, `closing` |
| `count` | the number the viewer acts on, counting up, then its unit | `kicker`, `beats`, `number` |
| `end` | the article and its subject, held no longer than a beat | none |

A beat is `{"text": "...", "at": 12.34, "move": "rise_settle"}` plus, when it helps: `tone` (`red`),
`size` (px), `y`, `gap`. A `red` tone on any card type, `law` included, is red type, so the promise in
a director note is a thing the renderer actually draws. There is no plate or bar: a line in a box was
a widget, and `"bar"` is now refused by name like `chip`, `reds` and `flash`.

The fee card counts from zero over 20 frames; the १५ on the action card counts over 12 at 360 px and
a struck row is never shown empty (the line and its strike arrive together). A counter's `unit` is
part of the number, not a caption: it is set on the numeral's own ink baseline beside it
(`unit_size`, 84 px by default) and the pair's ink is centred on the frame as one block.

## Timing comes from the voice

A story says what is said; it does not say when. `pipeline/align.py` reads the voice and
puts every card and every line where the audio actually has it:

1. **Speechiness** per 10 ms frame, normalised to the take's own floor and peak.
2. **Islands**: runs of speech split at a silence valley (60 ms or longer). A card opens on
   an island edge, which is the tie-break Khabar Minute cuts on.
3. **Words to islands** by a dynamic program on duration, so a card's own span of speech is
   the speech its words take.
4. **Inside a phrase** the CTC model says where each character is: gagan3012's Nepali
   wav2vec2 (Apache-2.0), the model Khabar Minute uses, exported to ONNX by
   `scripts/make_ctc_onnx.py` and run with onnxruntime. Each island is aligned on its own,
   so a mismatch in one line cannot shift the lines after it.

A card cuts a **quarter of a second after its own last word** (`align.TAIL`), and the
next card opens there rather than after the pause: the air between two lines is slack,
and holding the previous card through it is what left the frames standing still. The
last card keeps its 1.2 s ending. The 0.30 s rule still decides whether two lines are
two cards at all.

Without the ONNX model in `models/`, steps 1-3 still run and the line boundaries inside a
phrase fall back to the speaking rate. Every line in `python3 -m pipeline.align <story>`
says which of the two placed it, and the build refuses a card whose edge is more than
120 ms from the nearest speech edge (`align.check`, tested).

**The freeze gate is measured on the frames, not on the story.** `pipeline/visible.py`
compares each rendered frame with the frame six frames (0.2 s) earlier; a run of more
than 30 frames with nothing above 0.0012 is a freeze and fails the build. The threshold
is calibrated on this render: a held line breathing is 0.0014-0.003, a word entrance
0.01-0.02, a still frame 0.00005. Two output gates run on the delivered file in
`composite.py`: no freeze over 2.5 s, and no more than 1.3 s of silence after the last
word (KM asks for 0.8 s; this pipeline's end card holds 1.2 s by design).

The model is 1.26 GB in fp32 and is not in the repo: run
`python3 scripts/make_ctc_onnx.py` once (needs torch and transformers) and it writes
`models/ctc-ne.onnx`. Inference runs in 3 s windows because a 300M encoder over a whole
take does not fit in a small machine's memory; the encoder is local enough in time that
the windowing does not change the frames.

## Motion

Every number a card moves by comes from `docs/motion-reference.md`: the curve table, the named moves
with their frame counts, and the Devanagari rules. Read it before changing a duration here.

`motion.py` holds the whole engine: `phrase` (the 14-frame entrance), `pop` and `stamp` (number
and stamp variants), `draw` (a rule or strike drawn left to right), `count` (one image per frame),
`cut`. Each layer also carries `grow`, which is how the ghost numeral creeps.

## Sound

Synthesised in `audio.py`, no samples and no music files:

- **Bed** 64 BPM, a 55 Hz sub tick on the beat and a soft hat on the offbeat, 17 dB under the voice
  RMS, ducking 4 dB under speech with a 150 ms release, and **continuous for the whole reel**.
- **Floor** pink noise at about -50 dBFS under everything, so a pause never reads as a dead file.
  (The first port measured -59 dBFS at 7.0 s and -53 at 22.6 s; that is what this fixes.)
- **Hits** the eight the approved reel used (`riser`, `thump`, `tick`, `kick`, `subdrop`, `stamp`,
  `sweep`, `big`), plus a 150 ms `whoosh` on every hard change and a 20 ms 1.8 kHz `keytick` on
  each red keyword. A whoosh has to sit on its cut: `story.py` refuses one more than 60 ms off the
  nearest card or beat change, and the gain has to carry (0.22 in धारा ३१, where 0.06 measured
  -37 dB in its band and could not be heard).
- **Masks.** A stamp is a low thump, so it sits in the band the voice's fundamental uses. The three
  stamps on the struck card were 6 dB over the voice band and are now level with it (-4.9 dB).
- **Voice** high-passed at 90 Hz with +2.5 dB at 3.2 kHz before it is mixed (`VOICE_CHAIN`), and cut
  at `voice_end` when the story sets one, so trailing clicks do not ride under the end card.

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

A build is one command: `python3 -m pipeline.build_reel stories/<id>/story.json --presenter <clip>`
runs the composite step itself. That step encodes in slices of 150 frames (5 s), each its own ffmpeg
call, into `out/<id>/segments/`, and then joins them with the mastered mix in one stream-copy pass.
A slice already on disk holding the right frame count is skipped, so an interrupted build resumes
where it stopped rather than re-encoding the whole reel; the gates still run on the joined file at
the end.

## Publishing

The reel is hosted where the news reels are hosted: khabar-brain-open's `reels` branch on
GitHub Pages (`khabar-brain-open/scripts/host_reel.sh`). The mp4 is committed there under its
own `run-<id>.mp4` name, so the URL is `https://perfectprajwal1.github.io/khabar-brain-open/run-<id>.mp4`,
and the file served must hash the same as the local reel before Buffer is given it.

`scripts/publish.py` posts that URL to the three channels the Buffer account has, with
`shareNow` and the AI label on. Two things Buffer refuses, learned on 2026-12-19:

- **Metadata is per channel.** One `metadata` key only, and it must be the channel's own
  service. The news chain's single `{'tiktok': ...}` shape is refused for YouTube and
  Facebook.
- **YouTube needs a title and a category** (`metadata.youtube.categoryId`, `'25'` is News &
  Politics). A post with neither is refused.

A channel that already took the reel is never posted again: `assets/posted.json` keeps the
services per article, and a run posts only the ones still missing.

## Open issues in the alignment (2026-12-21)

Written down so they are not lost. Neither one is what refused the takes on 2026-12-21: that
was the pull toward the authored card `in`, fixed in dc0cd02.

- **A partial transcript is thrown away.** `heard_words` needs 60% of the script's words
  matched before it will use the take's own word times. धारा २७'s transcriber timed 24 words
  of 68, so the whole transcript was dropped and placement fell back to the speaking rate.
  Partial word times are still evidence: used as anchors with the rate filling the gaps, the
  card boundaries would come from the voice where the voice is known, not from a rate.
- **A merge after the take drops the word times.** When the gate asks for a merge,
  `build_reel` changes the card structure after `voice.ogg` exists, and `heard.json` then
  describes cards that no longer exist, so it is dropped on purpose and the run is rate-only
  from there. The merge is what the gate asked for; the take it invalidates is the cost. A
  re-voice after a merge, or an alignment that can survive one, would close it.
