# Run log: what broke, and what changed

The rule here: when a workflow run fails, diagnose it, fix it in the repo, re-run it, and write the
fix down below. Two failed attempts on the same failure is where it stops being a fix and gets
reported instead, with what the failure is and what was tried.

## 2026-12-14 - first build

1. **The resolution pick only saw one version per clip.** The Pexels adapter's `rank()` hands back the
   single version it picked for aspect ratio, so a 1440p or 2160p file the source actually had was
   invisible and the scanner settled for 1080p. Fixed in `scripts/footage_scan.py`: the raw hit is
   looked up by id and every version it has is ranked 2160p, then 1440p, then 1080p, with the best
   bitrate at that resolution as the tie-break. Test: `test_the_highest_resolution_available_wins`.

2. **A Pixabay clip already on disk crashed the download.** `pixabay_clips.download` hashed a local
   variable that only existed on the network path, so a re-run in the same workspace raised
   `NameError` instead of reusing the file. Fixed in `scripts/pixabay_clips.py`: an existing file is
   reused and its bytes are hashed, so the record still describes the file. Test:
   `test_a_clip_over_the_size_cap_drops_a_tier_and_says_so`.

3. **A scan test reached the real Pexels API.** The YouTube stub was passed as the only opener, so the
   Pexels half of the test went to the network and the source failed. Fixed in `tests/test_offline.py`:
   one router opener serves both hosts, and any other URL raises. The suite now runs with no network.

4. **A YouTube clip could blow the per-clip size cap silently.** `yt-dlp` has no size limit, so a 4K
   file could land at any size. Fixed in `scripts/youtube_clips.py`: tiers 2160p, 1440p, 1080p are
   tried in order, a file over the cap is deleted, the next tier down is taken, and the ledger records
   the cap note. Test: `test_youtube_tiers_stop_at_the_size_cap`.

5. **Every YouTube clip came back as "licence not readable".** Not a parsing bug: from GitHub's runner
   addresses YouTube answers the watch page with a "Sign in to confirm you're not a bot" / consent
   screen, so the licence text is never on the page. Changed in `scripts/youtube_clips.py`:
   `read_licence` now returns a reason, and the ledger separates "page served a bot or consent check",
   "page states the Standard YouTube licence" and "no licence field on the page". The gate itself is
   unchanged: an unreadable licence still means the clip is skipped. Tests:
   `test_youtube_licence_must_read_creative_commons_on_the_page`.
   Open question for pk: from a runner this makes YouTube contribute nothing, so the run falls back to
   Pexels. Whether the Data API's own `status.license = creativeCommon` field may stand in for the page
   text when the page cannot be read is his call, not a fix to make quietly.

6. **YouTube contributed nothing from a runner, and pk settled the rule.** The watch page cannot be
   read from GitHub's addresses (bot check), so under the old gate every YouTube clip was skipped and
   the run fell through to Pexels. pk, 2026-12-14: when the page cannot be read, YouTube's own Data
   API field `status.license` may stand in, provided it equals `creativeCommon`. Changed in
   `scripts/youtube_clips.py` (`licence_for`): the page text is tried first, the API field is the
   fallback, a page that is readable and names another licence always wins over a disagreeing API
   field, and the ledger records `licence_evidence`, `licence_evidence_note`, `page_reason` and
   `api_license` per clip. Credit stays required either way: channel name plus video URL. Tests:
   `test_api_field_clears_a_clip_only_when_the_page_cannot_be_read`,
   `test_a_bot_checked_youtube_page_still_supplies_a_clip_on_the_api_field`.

7. **YouTube clips cleared the licence gate and were then refused at the download.** After fix 6, the
   Dubai run had ten CC search results, every one cleared on `status.license`, and `yt-dlp` answered
   each with "Sign in to confirm you're not a bot" from the runner. Tried the same fetch with
   `player_client` set to android, tv and web_safari, and with the default client: all four refused,
   which is YouTube blocking the datacentre address, not a code fault. Not fixed here, because the
   only remaining route is a cookie file from a signed-in browser, and that is a credential decision
   for pk. The ledger records the yt-dlp message on each skipped clip, and the run falls back to
   Pexels, which supplied a 3840x2160 and a 2560x1440 Dubai clip.

8. **YouTube removed as a source; Wikimedia Commons added third.** pk, 2026-12-14: YouTube's developer
   policies forbid retrieving video by non-API methods, and a creator's CC BY licence does not
   override YouTube's delivery rules, so the source is gone rather than disabled. `scripts/youtube_clips.py`
   was deleted, `SOURCES` is now Pexels, Pixabay, Wikimedia, the workflow no longer carries a YouTube
   key or installs yt-dlp, and README says why so nobody re-adds it. New adapter
   `scripts/wikimedia_clips.py`: the licence is read from the file page's own licence fields through
   the Commons API, CC BY and CC BY-SA are accepted, NC and ND rejected, an unreadable licence is
   unusable, and public domain and CC0 are rejected under the same rule. Title, creator, source page,
   licence and licence URL go in the ledger. Tests: `test_source_order_has_no_youtube`,
   `test_wikimedia_licence_rules`, `test_wikimedia_takes_over_when_the_stock_libraries_have_nothing`,
   `test_a_wikimedia_file_with_an_unreadable_licence_is_unusable`.

## 2026-12-14 — first travel reel (Dubai), assembled in the Instinct sandbox

- Composition added: `src/travel/` (`TravelReel.tsx`, `Root.tsx`, `index.ts`). Props-driven:
  `{intro, narration, shots[], captions[], endCards[]}`. `npm run render:travel` renders
  `out/reel.raw.mkv` from `out/reel/props.json`. Fonts: Noto Sans Devanagari Bold (captions),
  Mukta (Latin credits).
- Props for the Dubai reel: `out/reel/props.json`; caption chunks with word times:
  `out/reel/captions.json`; alignment script `out/reel/align.py` (whisper word timestamps aligned
  to the locked 18-line script); ASS build + ffmpeg graph builder `out/reel/build2.py`.
- The sandbox that produced this has **1 CPU core**, so the Remotion render is ~0.12x realtime
  (about 35 minutes for 92 s). The delivered cut was rendered with the same composition's design
  in one ffmpeg pass (`out/reel/build2.py` → `out/reel/reel.raw.mkv`) and then run through
  `scripts/encode.mjs`. On a normal machine `npm run render:travel` is the path.
- Footage: Pexels 4K Dubai clips (`public/s1080/`, from `public/footage/`), Ski Dubai stills from
  Wikimedia Commons CC BY-SA (`public/stills/`, 3200 px thumbs in `public/s1350/`).
- Resume: `python3 out/reel/build2.py && python3 out/reel/render.py` rebuilds the cut;
  `node scripts/encode.mjs out/reel/reel.raw.mkv out/reel/reel.mp4` finishes it.
