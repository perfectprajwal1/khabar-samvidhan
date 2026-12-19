#!/usr/bin/env python3
"""Every check the finished reel has to pass before it can be published.

    python3 scripts/check_reel.py stories/dhara24 out/dhara24/reel.mp4

Run on the joined file, not on the card layer and not on the face clip: duration and
loudness are properties of the reel a viewer actually gets.

Prints one line per check and one final line. Exit 1 if any check failed, and the line
names the check and the number, so the failure can be reported as one sentence.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import compose, script as script_mod, story as story_mod, timing  # noqa: E402

DURATION_BAND = (20.0, 45.0)      # a reel, not a short and not a long one
LOUDNESS_TARGET = -14.0           # LUFS, the same master the card layer is built to
LOUDNESS_TOLERANCE = 2.0
MIN_FPS = 24
SIZE = (1080, 1920)


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format',
                          '-of', 'json', str(path)], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit('CHECK FAILED: ffprobe cannot read %s' % path)
    data = json.loads(out.stdout)
    video = [s for s in data['streams'] if s['codec_type'] == 'video']
    audio = [s for s in data['streams'] if s['codec_type'] == 'audio']
    return data, video, audio


def loudness(path):
    out = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(path),
                          '-af', 'ebur128', '-f', 'null', '-'],
                         capture_output=True, text=True)
    found = re.findall(r'I:\s+(-?\d+\.\d+)\s+LUFS', out.stderr)
    return float(found[-1]) if found else None


def main(argv=None):
    ap = argparse.ArgumentParser(description='Check a finished reel.')
    ap.add_argument('story_dir')
    ap.add_argument('reel')
    args = ap.parse_args(argv)

    checks = []
    story_path = Path(args.story_dir) / 'story.json'
    story = story_mod.load(story_path)
    reel = Path(args.reel)

    problems = script_mod.problems(story)
    checks.append(('script rule', not problems,
                   'fails: %s' % problems[0].message if problems else
                   '%d cards' % len(script_mod.spoken(story))))

    data, video, audio = probe(reel)
    if not video or not audio:
        checks.append(('streams', False, 'the reel needs a video and an audio stream'))
    else:
        width, height = video[0]['width'], video[0]['height']
        fps = video[0].get('r_frame_rate', '0/1')
        num, _, den = fps.partition('/')
        rate = float(num) / float(den or 1)
        duration = float(data['format']['duration'])
        checks.append(('size', (width, height) == SIZE, '%dx%d' % (width, height)))
        checks.append(('frame rate', rate >= MIN_FPS - 0.01, '%.2f fps' % rate))
        checks.append(('duration', DURATION_BAND[0] <= duration <= DURATION_BAND[1],
                       '%.1f s (takes %.0f-%.0f)' % (duration, *DURATION_BAND)))
        lufs = loudness(reel)
        checks.append(('loudness', lufs is not None and
                       abs(lufs - LOUDNESS_TARGET) <= LOUDNESS_TOLERANCE,
                       'no measurable loudness' if lufs is None else
                       '%.1f LUFS (takes %.1f +/- %.1f)' % (lufs, LOUDNESS_TARGET,
                                                            LOUDNESS_TOLERANCE)))

    # main 2026-12-19: the quote is the centrepiece, so it is never set smaller than a body
    # line. The sizes come from the same layout the reel was drawn with.
    try:
        comp, _layers = compose.build(story, timing.Timeline(story, False))
        law_sizes = [size for _t, size, kind in comp.sizes if kind == 'law']
        body_sizes = [size for _t, size, kind in comp.sizes if kind == 'body']
        biggest_body = max(body_sizes) if body_sizes else 0
        smallest_law = min(law_sizes) if law_sizes else 0
        checks.append(('quote size', bool(law_sizes) and smallest_law >= biggest_body,
                       'quote %d px, body up to %d px' % (smallest_law, biggest_body)))
        hits = compose.overlaps(comp)
        checks.append(('layout', not hits,
                       'no two elements share pixels' if not hits else
                       '%s overlaps %s on a card' % hits[0]))
    except Exception as exc:                 # noqa: BLE001 - a layout failure is a failed check
        # main 2026-12-19: this catch reported every layout failure as "quote size", which
        # sent a reader looking at the wrong thing. It says what failed.
        checks.append(('card layout', False, '%s: %s' % (type(exc).__name__, str(exc)[:140])))

    caption = str(story.get('caption') or '').strip()
    checks.append(('caption', bool(caption), '%d characters' % len(caption)))

    # the quote in the reel is the quote in the queue, character for character
    queue = json.loads((ROOT / 'articles.json').read_text(encoding='utf-8'))
    number = story.get('source_article')
    entry = next((a for a in queue['articles'] if a['number'] == number), None)
    law = [c for c in story['cards'] if c.get('type') == 'law']
    same = bool(entry and law and script_mod.bare(entry['quote']) in
                script_mod.bare(script_mod.card_text(law[0])))
    checks.append(('quote', same, 'article %s' % number if same else
                   'the law card does not match the queue for article %s' % number))

    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print('%-10s %-4s %s' % (name, 'PASS' if ok else 'FAIL', detail))
    if failed:
        name, _, detail = failed[0]
        print('CHECK FAILED: %s (%s). This reel does not publish.' % (name, detail))
        return 1
    print('ALL CHECKS PASSED (%d)' % len(checks))
    return 0


if __name__ == '__main__':
    sys.exit(main())
