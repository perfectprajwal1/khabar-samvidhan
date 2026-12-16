# khabar-samvidhan

Constitution reels for Khabar Minute: one story file in, one 1080 x 1920 reel out, built here from
code alone. The reel is split: the top band is cards drawn with Pillow, the bottom band is the
presenter face, rendered separately and composited under the cards.

Nothing posts from this repository, and there is no social credential in it. Publishing comes later,
after pk approves it.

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

`stories/dhara31/` is the धारा ३१ reel that was made and approved, and it is the reference the
pipeline is checked against: its mix is byte-identical to that reel's. `stories/test-citation/` is a
15-second story that shows the hook with the article chip, the citation card and the end card.

`docs/pipeline.md` is the whole path: the story schema, the eight card types, the motion rules, the
sound recipe, the loudness target, and what a build writes.

## What runs here

| Path | What it is |
| --- | --- |
| `pipeline/` | **the build path.** Story in, card layer and mastered mix out, then the composited mp4 |
| `stories/` | one folder per reel: `story.json` and its voice file |
| `src/` | the older Remotion renderer, kept unchanged: compositions, cards, captions, strips |
| `scripts/` | the footage scanner (Pexels, Pixabay, Wikimedia) and its contact sheets |
| `public/` | the channel logo and the Mukta fonts the card layer draws with |
| `assets/fonts/`, `licenses/` | Mukta and Noto Sans Devanagari, both OFL 1.1, with their licence texts |
| `docs/` | `pipeline.md` (the build path), `layout.md` (where things sit), `run-log.md` (what broke) |
| `templates/` | the caption and footage-credit templates |
| `tests/` | offline tests: the scanner, and the pipeline's story checks, timing and frames |

The Remotion renderer is not in the build path. It was this repo's renderer before the split frame
and the Python pipeline; it stays because its cards and strips are still the design surface, and
because nothing in it is broken. `npm install && npm run studio` still works if you want to look at
the older cards.

## Footage scanner

`.github/workflows/footage-scan.yml` runs by hand (`workflow_dispatch`) with a place name, plus an
optional action and setting. Sources are tried in order, and the first one that yields a usable clip
is the one the run uses:

1. **Pexels**, then **Pixabay**. Both licences allow commercial use with no attribution required. We
   credit the creator and link the licence anyway, and every ledger row says so.
2. **Wikimedia Commons**, for landmarks the stock libraries do not have. The licence is read from the
   file page's own licence fields: CC BY and CC BY-SA are accepted, NC and ND are rejected, and a file
   whose licence cannot be read is unusable. The ledger records the title, creator, source page,
   licence and licence URL for each file.

YouTube is not a source, and was removed on purpose: its developer policies forbid retrieving video by
non-API methods, and a creator's CC BY licence does not override YouTube's delivery rules. Do not add
it back.

A clip is kept only when its licence reads clean and its short side is at least **1080 px**. The
highest resolution the source actually has wins: 2160p, then 1440p, then 1080p, with the best
bitrate available at that resolution, and a source above the 1080x1920 output is never downscaled.
A file that would go over the **80 MB per-clip cap** drops to the next resolution down, and the
ledger records what it was capped at and why. Every kept clip gets a row in the ledger with its
source, page URL, creator, licence, licence evidence, resolution, bitrate, duration, file hash, and
its credit line.

A missing key never crashes a run: that source is recorded as skipped and the scanner falls through
to the next one.

The run writes `out/footage-scan/record.json` (the ledger), `asset-credits.txt`, the downloaded clips
and one contact sheet per clip, and uploads all of it as a workflow artifact. Nothing is committed
back to the repo, and nothing is posted.

```bash
export PEXELS_API_KEY=...  PIXABAY_API_KEY=...
python3 scripts/footage_scan.py --place "Pokhara" --action walking --setting "at sunrise" \
    --max-clips 2 --out out/footage-scan
```

Wikimedia Commons needs no key. `ffmpeg` is needed for the probes and the contact sheets.

## Reel build workflow

`.github/workflows/reel-build.yml` runs by hand with a story folder: it builds that story's card
layer and mix, composites with a placeholder presenter, and uploads the frames, the mix and the mp4
as an artifact. It uses no secret and posts nothing.

## Tests

```bash
python3 -m pytest tests -q
```

They run offline. The scanner tests stub every source with a fake opener and run ffmpeg against a
two-second clip generated on the spot. The pipeline tests cover the story checks, the timing checks,
a real three-card render, the band guard, and the presenter step's clean failure when the clip is
missing. No key, no network, no posting.

## When a run fails

The failure gets diagnosed and fixed here, and the run is repeated without asking. Two failed
attempts on the same failure is the point where it gets reported instead, with the failure and what
was tried. Every fix goes in `docs/run-log.md`.

## Keys

`PEXELS_API_KEY` and `PIXABAY_API_KEY` exist only as Actions secrets. No key, token or secret belongs
in this repository; the tree is public. A key that reaches a commit has to be rotated, not deleted.
The reel pipeline needs no key at all: the voice is a file in the story folder.

## Where this came from

The card system, the motion rules, the sound recipe and the encode settings are the Khabar Minute
reel pipeline, ported from the packaged build of the approved धारा ३१ reel (`reel4-dhara31`), and
re-laid for the top band of the split frame. The Remotion renderer, the contact-sheet recipe, the
fonts and their licence texts, the layout numbers and the credit-line wording came from the public
copy of the Khabar Minute brain, `perfectprajwal1/khabar-brain-open` at commit
`996f0a6c38059a716d7a21f870680f2553d2ad17`. The scanner's Wikimedia adapter, the source order, the
licence gates, the resolution floor and the ledger were written for this repo.

Deliberately **not** copied: the news chain. No research, fact pack, evidence gate, writer, script
repair, voice synthesis, lip-sync, slot clock, chain tick, Buffer upload or posting code is here.
