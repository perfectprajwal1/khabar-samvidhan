# khabar-samvidhan

The production pieces for a travel reel system, plus a footage scanner that searches for clips by
place and writes down the licence and the credit for every one it keeps.

Today the only thing that runs here is the scanner. It posts nowhere: there is no posting step in
this repository and no social credential in it. Publishing comes later, after pk approves it.

## What runs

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

## Running it locally

```bash
export PEXELS_API_KEY=...  PIXABAY_API_KEY=...
python3 scripts/footage_scan.py --place "Pokhara" --action walking --setting "at sunrise" \
    --max-clips 2 --out out/footage-scan
```

Wikimedia Commons needs no key. `ffmpeg` is needed for the probes and the contact sheets.

## Tests

```bash
python3 -m pytest tests -q
```

They run offline: every source is stubbed with a fake opener, and the ffmpeg steps run against a
two-second clip generated on the spot. No key, no network, no posting.

## When a run fails

The failure gets diagnosed and fixed here, and the run is repeated without asking. Two failed
attempts on the same failure is the point where it gets reported instead, with the failure and what
was tried. Every fix goes in `docs/run-log.md`.

## Keys

`PEXELS_API_KEY` and `PIXABAY_API_KEY` exist only as Actions secrets. No key, token or secret belongs
in this repository; the tree is public. A key that reaches a commit has to be rotated, not deleted.

## The tree

| Path | What it is |
| --- | --- |
| `src/` | Remotion renderer: compositions, cards, captions, strips |
| `remotion.config.ts`, `tsconfig.json`, `package.json` | renderer config and its pinned dependencies |
| `scripts/encode.mjs` | the encode stage: two-pass loudnorm to -14 LUFS, video copied, AAC 256k, faststart |
| `scripts/contact_sheet.py` | six frames, two seconds apart, 3x2 grid, one jpg per clip |
| `scripts/footage_scan.py` | the scanner: source order, licence gates, 1080p floor, ledger |
| `scripts/pexels_clips.py`, `scripts/pixabay_clips.py`, `scripts/wikimedia_clips.py` | one adapter per source |
| `scripts/scan_summary.py` | reads a ledger and prints it plainly |
| `public/fonts/`, `assets/fonts/`, `licenses/` | Mukta and Noto Sans Devanagari, both OFL 1.1, with their licence texts |
| `docs/layout.md` | where everything sits in the 1080 x 1920 frame |
| `docs/run-log.md` | what broke on a run and what was changed to fix it |
| `templates/` | the caption and footage-credit templates |
| `tests/` | offline tests for all of the above |

## Rendering a reel

```bash
npm install
npm run studio    # design
npm run render    # src/index.ts -> out/reel.raw.mkv, props from out/props.json
npm run encode    # out/reel.raw.mkv -> out/reel.mp4 at -14 LUFS
```

`out/props.json` carries `{story, timing}` for the `Reel` composition.

`public/logo.png` is a transparent placeholder: the Khabar Minute mark was deliberately not copied
into a travel repo. Drop the travel brand mark in at that path before rendering anything that ships.

## Where this came from

The renderer, the encode stage, the contact-sheet recipe, the fonts and their licence texts, the
layout numbers and the credit-line wording were copied from the public copy of the Khabar Minute
brain, `perfectprajwal1/khabar-brain-open` at commit `996f0a6c38059a716d7a21f870680f2553d2ad17`. The scanner is new: the Pexels
and Pixabay adapters were copied from the same commit, the Wikimedia adapter was written here, and
the source order, licence gates, resolution floor and ledger were written for this repo.

Deliberately **not** copied: the news chain. No research, fact pack, evidence gate, writer, script
repair, voice, TTS, lip-sync, slot clock, chain tick, Buffer upload or posting code is here.
