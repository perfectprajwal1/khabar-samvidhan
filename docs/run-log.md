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

## 2026-12-16 - the reel pipeline lands here

1. **The card layer needed a band, not a frame.** The approved reel drew cards over the whole
   1080x1920. The shape now is cards on top, presenter face under. The card layer is a full
   1080x1920 frame whose bottom band is transparent (one frame size everywhere, a straight overlay
   at 0,0, and the band edge cannot drift between steps). `compose.py` refuses a card that would
   draw past the band, so the failure is a build error naming the layer, not a line under the face.

2. **Width-fitted lines made some cards 370 px tall.** Sizing every line to fill the column gives
   wildly different sizes for lines of different length (59 px next to 210 px), which a 960 px band
   cannot hold. Lines now take an explicit `size` from the story and shrink only if they would run
   past the column, so the vertical rhythm is chosen, not computed.

3. **The first loudness pass failed on a filter name.** `encode.master` sent `-af
   'I=-14:TP=-1.5:LRA=11:print_format=json'` without the `loudnorm=` prefix. Fixed; the measure
   pass now reports `-20.0 LUFS` on the धारा ३१ mix, the same number the approved reel measured.

4. **Two overlaps found by looking at frames.** The dark chip on the "त्यो बेग्लै हो।" card sat on
   the tail of the red line, and the १५ numeral ran into "निवेदन दे।". Both moved; the numeral's
   card is laid out with the number at `y = 665` and the two caption lines at 850 and 894.

5. **The sound build matches the approved reel byte for byte.** `mix_raw.wav` and `mix_final.wav`
   from `stories/dhara31` are identical (md5) to the packaged reel's, so the port did not move the
   bed, the hits, the duck or the loudness.

## 2026-12-16 (later) - the house rules

The first port read as a slideshow: 63% of the top half was frozen holds of 0.8 s or more, every
move was the same 0.2-0.4 s, and there was no hierarchy. Rebuilt to the approved rules (see
`docs/pipeline.md`): one phrase per beat, hero/normal sizing, a 14-frame entrance with a blur, a
camera push on every card, a ghost numeral behind everything, no widgets, a continuous bed with a
pink floor, whooshes at the hard changes and a tick on red keywords.

Four things found while rebuilding:

1. **The loudness pass lost its filter name.** `-af 'I=-14:...'` without `loudnorm=`; fixed.
2. **`equalizer=f=3200:type=q` is not valid ffmpeg.** The option is `t=q`; with `type=` ffmpeg exits
   8 and the voice step dies. Fixed in `VOICE_CHAIN`.
3. **Rendering with per-frame grain in Pillow was 171 ms a frame**, too slow to finish in one go. The
   grain moved to the encode pass (`noise=alls=4:allf=t`) and frames now render at about 100 ms, and
   a render resumes from the frames already on disk (`--limit-frames`).
4. **crf 19 with grain made a 70 MB file.** The encode is at crf 25 now: 18 MB for 54 s, and the
   grain still reads.

## dhara36 stills

- 1.13 s
- 1.30 s
- 6.68 s
- 6.90 s
- 13.74 s
- 13.90 s
- 22.44 s
- 22.60 s
- 31.00 s


## dhara36 stills

- 1.13 s
- 1.30 s
- 6.68 s
- 6.90 s
- 13.74 s
- 13.90 s
- 22.44 s
- 22.60 s
- 31.00 s


## dhara31 stills

- 1.00 s
- 1.89 s
- 12.00 s
- 17.70 s
- 25.00 s
- 28.80 s
- 40.00 s
- 51.89 s


## dhara31 stills

- 1.00 s
- 1.89 s
- 12.00 s
- 17.70 s
- 25.00 s
- 28.80 s
- 40.00 s
- 51.89 s

