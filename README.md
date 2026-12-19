# khabar-samvidhan

Constitution reels for Khabar Minute: one story file in, one 1080 x 1920 reel out, built here from
code alone. The reel is split: the top band is cards drawn with Pillow, the bottom band is the
presenter face, rendered separately and composited under the cards.

Nothing posts from this repository, and there is no social credential in it.

## Build a reel

```bash
python3 -m pipeline.build_reel stories/dhara31/story.json        # cards + mix
python3 -m pipeline.composite --build out/dhara31 --presenter /path/to/face.mp4 \
    --out out/dhara31/reel.mp4                                    # + the face, finished mp4
```

`--presenter placeholder` builds the same reel with a flat block where the face goes, which is how
the test renders are made. A presenter path that is not there stops with a message naming the file;
nothing is encoded.

Needs `python3` with numpy and Pillow, and `ffmpeg` on PATH. Nothing else, no key, no network.

Check a story's timing without rendering, or look at a few frames before committing to a render:

```bash
python3 -m pipeline.timing stories/dhara31/story.json
python3 -m pipeline.build_reel stories/test-citation/story.json --stills 1.0,7.5,13.5
```

## The stories here

| Folder | What it is |
| --- | --- |
| `stories/dhara31/` | the धारा ३१ reel: the whole story and its narration. The reference the pipeline is checked against |
| `stories/test-citation/` | a 15-second story for tests and for a fast end-to-end check |

A story is one JSON file and its voice file. `docs/pipeline.md` has the schema, the card set, the
sound recipe and the loudness target; `docs/motion-reference.md` is where every card pulls its
motion from: the curves, the named moves with their frame counts, the Devanagari rules, and the
sources the numbers came from.

## The house rules every reel inherits

- **One phrase per beat.** Each beat replaces the one before it; phrases never stack. A beat starts
  3 frames before its voice and leaves in 4.
- **Hierarchy by size.** Hero beats (three words or fewer) at about 160 px, normal beats at about
  105 px, nothing under 44 px except the quoted article.
- **A camera on every card**, its ground creeping 1.00 -> 1.07; the type itself is never resampled.
- **A ghost numeral** of the article number behind every card: the series signature.
- **Type, not widgets.** No pill buttons, coin icons, blockquote bars, hairline footers or stickers
  over text, and no red text on red.
- **A continuous sound bed** with a pink floor, whooshes at the hard changes and a tick on each red
  keyword.
- **Full-frame cards** at the turn and the end, where the presenter is seen full-bleed behind the
  type.
- **No silent holds:** the build fails when a card holds more than 30 frames with no visible event.
  `--max-hold-frames N` raises that ceiling only to render an existing cut.

## What is in here

| Path | What it is |
| --- | --- |
| `pipeline/` | the build path: story, timing, cards, compose, motion, frames, audio, encode, composite |
| `stories/` | one folder per reel: `story.json` and its voice file |
| `public/` | the channel logo and the Mukta fonts the card layer draws with |
| `licenses/` | Mukta's OFL 1.1 text |
| `docs/` | `pipeline.md` (the build path), `script-rules.md` (who the script is written for, and the repair loop), `motion-reference.md` (the curves and the named moves), `layout.md` (where things sit), `run-log.md` (what broke) |
| `articles.json` | the article bank: Part 3, what is used, and the clause copied off the Law Commission PDF |
| `assets/source/` | the Law Commission PDF the bank quotes, the reviewed text of it, and the raw OCR behind every correction (`assets/source/README.md`) |
| `scripts/verify_articles.py` | proves the bank before a run uses it: every quote is in the source text character for character, and the law card can set it |
| `scripts/` | the automatic chain: pick, write, voice, join, check, publish |
| `kaggle/` | the lip-sync notebook the join pushes to Kaggle, copied from khabar-brain |
| `tests/` | offline tests: story checks, timing checks, a real render, the band guard, the presenter step |
| `.github/workflows/reel-build.yml` | a manual build of one story, uploaded as an artifact; no secret, posts nothing |

There is no second renderer and no footage tooling: the reel is Pillow frames, numpy sound and
ffmpeg, and every one of those steps is a file you can read.

## The automatic chain

`auto-reel.yml` runs twice a day, 8 AM and 7 PM Nepal time. One run makes one reel:

1. `scripts/pick_article.py` takes the next article off `articles.json` and marks it used,
   so an article never comes round twice.
2. `scripts/write_script.py` has Gemini write the everyday lines and builds the law card
   from the queue, word for word. The model never writes the quote.
3. `pipeline/script.py` checks the class 6 rule and `pipeline/repair.py` repairs it, two
   rounds, then the run stops.
4. `scripts/voice.py` voices it with one Gemini TTS request.
5. `pipeline.build_reel` builds the cards and the mix.
6. `scripts/kaggle_lipsync.py` joins the presenter face on Kaggle, one session at a time.
7. `pipeline.composite` puts the face under the cards.
8. `scripts/check_reel.py` runs every check on the joined file.
9. `scripts/publish.py` posts, and only if `PLATFORMS` is filled in and `PUBLISH_ENABLED`
   is true. It is unarmed until pk picks the platforms.

A reel that fails any check never publishes.

## Tests

```bash
python3 -m pytest tests -q
```

They run offline and need no key, no network and no posting.

## When a run fails

The failure gets diagnosed and fixed here, and the run is repeated without asking. Two failed
attempts on the same failure is the point where it gets reported instead, with the failure and what
was tried. Every fix goes in `docs/run-log.md`.

## Keys

No key, token or secret belongs in this repository; the tree is public. A key that reaches a commit
has to be rotated, not deleted. The pipeline needs none: the voice is a file in the story folder.

## Where this came from

The card system, the motion rules, the sound recipe and the encode settings are the Khabar Minute
reel pipeline, ported from the packaged build of the approved धारा ३१ reel, re-laid for the split
frame and rebuilt to the house rules above. The fonts are Mukta by Ek Type under the SIL Open Font
License 1.1. The logo is pk's own channel mark and is not licensed for reuse elsewhere.
