# -*- coding: utf-8 -*-
"""Give every card boundary in the take a pause a listener (and a detector) can hear.

main 2026-12-19: the धारा २३ build was refused by the sync gate - "card 8 (phrase) end is
470 ms from the nearest speech edge (limit 120 ms); card 9 (phrase) start is 280 ms from the
nearest speech edge" - and the take was the thing that was wrong. The voice read the last two
cards as one breath: 80 ms between them. The aligner splits an island at a valley that short
(MIN_PAUSE is 60 ms), so it put the card edge in that dip, while the independent detector
merges an 80 ms dip into one island, so it saw no edge there at all. Two honest methods
disagreeing about a boundary that is not really a pause.

The fix is not a looser limit. A card change wants a real break, so this module widens the
short dips the take already has, at the card boundaries, to TARGET seconds of silence. It only
ever inserts silence inside a dip that is already silence: a boundary with no dip at all is left
alone and reported, because splicing silence into a spoken syllable would cut a word.

main 2026-12-20: it ran before the take had word times, so it found its boundaries with the
rate fallback while the build found them with the take's own words - and on धारा २५ it spliced
250 ms of silence into the middle of the law card's speech, at 20.41 s, where the rate path
thought a card ended and the words said one did not. A repair that edits audio it has not
measured is worse than no repair. It now insists on the word times, and when it does insert
silence it moves the word times after the cut by the same amount, so the take and its words
still agree.

    python3 -m pipeline.pauses stories/dhara23            # widen in place, keep the original
    python3 -m pipeline.pauses stories/dhara23 --dry      # say what it would do
"""
import argparse
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from pipeline import story as story_mod

SR = 16000             # the rate the aligner decodes at; a take is resampled to it
TARGET = 0.45          # what a card boundary should sound like: a beat, not a breath
MIN_DIP = 0.03         # shorter than this is not a dip at all, it is a coincidence of levels
MAX_ADD = 1.0          # never splice in more than this at one boundary
QUIET = 0.10           # a dip has to be quiet, not merely the quietest thing nearby


def _read(path):
    """Decode anything ffmpeg reads into a WAV we can edit, and return its samples."""
    tmp = Path(str(path) + '.decoded.wav')
    subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', str(path),
                    '-c:a', 'pcm_s16le', str(tmp)], check=True)
    w = wave.open(str(tmp), 'rb')
    ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    raw = w.readframes(n)
    w.close()
    if sw != 2:
        raise SystemExit('%s is not 16-bit audio' % path)
    x = np.frombuffer(raw, dtype=np.int16)
    if ch > 1:
        x = x.reshape(-1, ch)
    tmp.unlink()
    return x, ch, sr


def _write(path, x, ch, sr):
    w = wave.open(str(path), 'wb')
    w.setnchannels(ch)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(x.astype(np.int16).tobytes())
    w.close()


def heard_path(voice):
    """Where the take's own word times live: beside the voice, written by scripts/hear.py."""
    return Path(str(voice)).with_name('heard.json')


def load_heard(voice):
    import json
    path = heard_path(voice)
    if not path.is_file():
        return None
    try:
        heard = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return heard if isinstance(heard, list) and heard else None


def shift_words(heard, at, add):
    """Move every word that starts after an inserted silence by the same amount.

    The take and its word times are two records of one thing; splicing silence into the take
    without moving the words makes every later word early by the amount spliced in, which is a
    drift the sync gate would then blame on the voice.
    """
    for h in heard:
        for key in ('start', 'end'):
            v = h.get(key)
            if v is None:
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if v >= at:
                h[key] = v + add
    return heard


def boundaries(story):
    """Every card boundary the aligner placed, as (index, start, end) of the silence gap."""
    from pipeline import align as align_mod   # imported here so the module loads on its own
    aligned = align_mod.align(story)
    cards = aligned.cards
    out = []
    for i in range(len(cards) - 1):
        end = float(cards[i].get('speech_end') or cards[i].get('end') or 0.0)
        start = float(cards[i + 1].get('speech_start') or cards[i + 1].get('start') or 0.0)
        if start <= 0 or end <= 0:
            continue
        out.append((i + 1, end, start))
    return out


def audio_dip(runs, mid, reach=0.75, avoid=()):
    """The silence the take actually has nearest to a boundary, as (start, end) of the dip.

    main 2026-12-21: the gap at a boundary was measured from the aligner's own speech bounds, so
    a boundary the aligner had placed 660 ms off the voice read as a wide gap and was never
    widened - while the sync gate, which measures the audio, refused that same boundary. On धारा
    २५ the widener said "6 card boundaries, 0 to widen, 0 with no dip" and the gate then failed
    cards 5, 6 and 7 at 150, 660 and 280 ms. The audio is what a listener hears and what the gate
    measures, so the audio decides here: the nearest real dip to the boundary the words give.
    """
    best = None
    for (a1, b1), (a2, b2) in zip(runs, runs[1:]):
        if a2 - b1 < MIN_DIP:          # a coincidence of levels, not a dip
            continue
        if avoid and any(abs(b1 - off) < 0.02 for off, _on in avoid):
            continue                    # already claimed by another boundary
        centre = (b1 + a2) / 2.0
        away = abs(centre - mid)
        if away <= reach and (best is None or away < best[0]):
            best = (away, b1, a2)
    if best is None:
        return None
    return best[1], best[2]


def _level_at(level, sr, at, half=0.01):
    """How loud the take is at one instant: RMS over a 20 ms window."""
    a = max(0, int((at - half) * sr))
    b = min(len(level), int((at + half) * sr))
    if b <= a:
        return 0.0
    return float(np.sqrt(np.mean(level[a:b] ** 2)))


def widen(story_path, target=TARGET, dry=False, require_words=False):
    story_path = Path(story_path)
    story = story_mod.load(story_path / 'story.json')
    # main 2026-12-19: the story's voice field can be a bare file name, a path relative to the
    # repo root, or absolute. Joining a repo-relative path onto the story dir gave
    # stories/dhara26/stories/dhara26/voice.ogg and killed the step on the runner.
    raw = Path(str(story.get('voice') or 'voice.ogg'))
    tries = [raw] if raw.is_absolute() else [story_path / raw, raw, story_path / raw.name]
    voice = next((p for p in tries if p.is_file()), story_path / raw.name)
    heard = load_heard(voice)
    if require_words and heard is None:
        print('%s: no heard.json beside the voice, so no boundary here can be trusted - '
              'not widening. The word times are written before this step runs.' % story_path.name)
        return [], []
    gaps = boundaries(story)
    x, ch, sr = _read(voice)
    from pipeline import align as align_mod
    # the detector takes audio in [-1, 1]; _read hands back 16-bit samples, and squaring those
    # overflows int16 into negative numbers, which is why the first version of this found no dip
    # anywhere. One conversion, then the same detector the gate uses.
    level = x.astype(np.float32) / 32768.0
    if level.ndim > 1:
        level = level.mean(axis=1)
    # no merging here: the gate's detector merges dips shorter than 80 ms, which is exactly the
    # dip this has to find and open. Asking the unmerged detector is asking the audio where the
    # quiet is; the gate then sees the pause once it is long enough to count.
    runs = align_mod.detect(level, merge=0.0)
    loud = float(np.percentile(np.abs(level), 99)) if len(level) else 0.0
    plan, skipped = [], []
    for number, end, start in gaps:
        words_gap = start - end
        dip = audio_dip(runs, (end + start) / 2.0, avoid=[(p[1], p[2]) for p in plan])
        if dip is None:
            skipped.append((number, words_gap, 'the audio runs through it, there is no dip here'))
            continue
        off, on = dip
        gap = on - off
        if gap >= target:
            continue
        if loud and _level_at(level, sr, (off + on) / 2.0) > QUIET * loud:
            # main 2026-12-21: a dip in a level envelope is not the same as silence. Splicing
            # into sound that merely dips is how the 12-20 bug cut a word in half, so the audio
            # at the middle of the dip has to be quiet before anything is inserted there.
            skipped.append((number, gap, 'the audio is not quiet at this boundary'))
            continue
        if gap < MIN_DIP:
            skipped.append((number, gap, 'the audio dip is too short to open'))
            continue
        add = min(target - gap, MAX_ADD)
        plan.append((number, off, on, gap, add))
        if words_gap >= target and gap < target:
            print('  card %d: the word times leave %.3f s here but the audio has %.3f s of '
                  'silence, and the audio decides' % (number, words_gap, gap))
    print('%s: %d card boundaries, %d to widen, %d with no dip to widen'
          % (story_path.name, len(gaps), len(plan), len(skipped)))
    for number, off, on, gap, add in plan:
        print('  card %d: %.3f s of silence -> %.3f s (insert %.3f s at %.3f s)'
              % (number, gap, gap + add, add, (off + on) / 2))
    for number, gap, why in skipped:
        print('  card %d: %.3f s, not widened: %s' % (number, gap, why))
    if dry or not plan:
        return plan, skipped
    if not (story_path / 'voice.before-pauses.wav').exists():
        shutil.copy(voice, story_path / 'voice.before-pauses.wav')
    # last boundary first, so the earlier sample positions stay valid
    for number, off, on, gap, add in sorted(plan, key=lambda p: p[1], reverse=True):
        at = int(round(((off + on) / 2) * sr))
        at = max(1, min(at, len(x) - 1))
        n = int(round(add * sr))
        silence = np.zeros(n, dtype=np.int16) if x.ndim == 1 else np.zeros((n, ch), dtype=np.int16)
        x = np.concatenate([x[:at], silence, x[at:]])
        if heard:
            shift_words(heard, at / float(sr), add)
    tmp = voice.with_suffix('.pauses.wav')
    _write(tmp, x, ch, sr)
    # the take is written back as the format the pipeline reads, through ffmpeg, so the story's
    # own voice file keeps its extension and codec
    codec = ['-c:a', 'libvorbis', '-q:a', '4'] if voice.suffix.lower() == '.ogg' else []
    subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', str(tmp),
                    *codec, str(voice)], check=True)
    tmp.unlink()
    if heard:
        import json
        heard_path(voice).write_text(json.dumps(heard, ensure_ascii=False), encoding='utf-8')
        print('moved %d word times by the silence inserted' % len(heard))
    print('wrote %s (%d boundaries widened)' % (voice, len(plan)))
    return plan, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description='Widen short dips at card boundaries in the take.')
    ap.add_argument('story_dir')
    ap.add_argument('--target', type=float, default=TARGET)
    ap.add_argument('--dry', action='store_true')
    args = ap.parse_args(argv)
    widen(args.story_dir, target=args.target, dry=args.dry, require_words=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
