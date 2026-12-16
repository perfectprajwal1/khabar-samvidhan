#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build one reel: a story file in, a card layer and a mastered mix out.

    python3 -m pipeline.build_reel stories/dhara31/story.json

Steps, in the order they run, each one readable on its own:

    story.py     read and check the story file
    timing.py    work out every word's start, the frame count and the sound cues
    compose.py   the card set: a story card in, layers out
    frames.py    draw every frame (1080x1920, bottom band transparent)
    audio.py     the bed, the hits and the duck, mixed under the voice
    encode.py    master the mix to -14 LUFS / -1.5 dBTP

The last step is composite.py, which is a separate command because the presenter
clip comes from elsewhere:

    python3 -m pipeline.composite --build out/dhara31 --presenter face.mp4 \
        --out out/dhara31/reel.mp4

Pass --presenter here to run that step too.
"""
import argparse
import json
import os
import sys

from . import audio, compose, encode, frames, story as story_mod, timing


def build(story_path, out_dir=None, presenter=None, still_times=None, limit_frames=None,
          quiet=False):
    def say(msg):
        if not quiet:
            print(msg)

    story = story_mod.load(story_path)
    tl = timing.Timeline(story)
    out_dir = out_dir or os.path.join('out', story['id'])
    cards_dir = os.path.join(out_dir, 'cards')
    os.makedirs(cards_dir, exist_ok=True)
    say(tl.table())

    say('\ncards')
    bg, layers = compose.build(story, tl)
    say('  %d layers over %d cards' % (len(layers), len(story['cards'])))

    say('frames -> %s' % cards_dir)
    n, secs = frames.render_all(story, tl, cards_dir, max_new=limit_frames)
    say('  %d/%d frames on disk (%.1fs this run)' % (n, tl.frames, secs))
    if n < tl.frames:
        say('  run the same command again to finish the frames')
        return {'frames_pending': tl.frames - n}

    say('sound')
    raw = os.path.join(out_dir, 'mix_raw.wav')
    info = audio.build(tl, raw)
    say('  bed sits %.1f dB under the voice' % info['bed_under_voice_db'])
    final = os.path.join(out_dir, 'mix_final.wav')
    mastered = encode.master(raw, final)
    say('  mastered -> %s (%s LUFS in, target %s)' % (
        os.path.basename(final), mastered['measured_in']['lufs'], mastered['target']['lufs']))

    manifest = {
        'id': story['id'], 'story': story['path'], 'fps': tl.fps, 'band': tl.band,
        'duration': tl.duration, 'frames': n, 'width': 1080, 'height': 1920,
        'cards_dir': os.path.abspath(cards_dir), 'mix': os.path.abspath(final),
        'voice': story['voice'], 'cards': [
            {'type': c['type'], 'in': c['in'], 'out': c['out']} for c in story['cards']],
    }
    with open(os.path.join(out_dir, 'build.json'), 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    say('build -> %s' % os.path.join(out_dir, 'build.json'))

    if still_times:
        written = frames.stills(story, tl, os.path.join(out_dir, 'stills'), still_times)
        say('stills -> %s' % ', '.join(os.path.basename(w) for w in written))

    if presenter:
        from . import composite
        say('composite')
        result = composite.composite(out_dir, presenter, os.path.join(out_dir, 'reel.mp4'))
        say('  wrote %s  %.2f s  %.2f MB  %s LUFS  %s dBTP'
            % (result['path'], result['duration'], result['mb'], result['lufs'], result['true_peak']))
        return result
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build one reel from a story file.')
    ap.add_argument('story', help='stories/<id>/story.json')
    ap.add_argument('--out', default=None, help='build folder, default out/<story id>')
    ap.add_argument('--presenter', default=None,
                    help='a 1080-wide face clip for the bottom band, or "placeholder"')
    ap.add_argument('--stills', default=None, help='comma-separated times for review frames')
    ap.add_argument('--limit-frames', type=int, default=None,
                    help='render at most N new frames this run, then stop (frames already '
                         'on disk are skipped, so the next run carries on)')
    args = ap.parse_args(argv)
    stills = [float(t) for t in args.stills.split(',')] if args.stills else None
    try:
        build(args.story, args.out, args.presenter, stills, args.limit_frames)
    except story_mod.StoryError as exc:
        print('story: %s' % exc, file=sys.stderr)
        return 2
    except (ValueError, encode.EncodeError, OSError) as exc:
        print('build: %s' % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
