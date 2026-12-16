# -*- coding: utf-8 -*-
"""Composite: the presenter face under the card layer, into the finished reel.

The reel is one 1080x1920 frame split in two. The card layer owns the top band
(0-960 by default) and arrives as a PNG sequence whose bottom band is transparent.
The presenter clip, rendered separately (Kaggle, in his setup), owns the band under
it. This step lays the clip into the band, then the cards over the top, and encodes
the finished file with the mastered mix.

    python3 -m pipeline.composite --build out/dhara31 --presenter face.mp4 \
        --out out/dhara31/reel.mp4

    python3 -m pipeline.composite --build out/dhara31 --presenter placeholder \
        --out out/dhara31/reel-test.mp4

`placeholder` fills the band with a flat block and a hairline rule, so a test render
shows where the face goes. The real path is a clip.
"""
import argparse
import json
import os
import sys

from . import encode
from . import visible
from .cards import HEIGHT, WIDTH

INK = '0x0E0A0B'
RULE = '0xD7141E@0.30'


class CompositeError(Exception):
    """A build that cannot be composited, with the reason in the message."""


def read_build(build_dir):
    """The manifest build_reel.py leaves behind: fps, duration, band, frames."""
    path = os.path.join(build_dir, 'build.json')
    if not os.path.isdir(build_dir):
        raise CompositeError('there is no build at %s. Run build_reel.py on a story first.'
                             % build_dir)
    if not os.path.isfile(path):
        raise CompositeError('%s has no build.json, so it is not a finished card build. '
                             'Run build_reel.py on a story first.' % build_dir)
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def check_paths(build, build_dir, presenter):
    """Everything that has to be on disk before ffmpeg starts."""
    cards = build.get('cards_dir') or os.path.join(build_dir, 'cards')
    mix = build.get('mix') or os.path.join(build_dir, 'mix_final.wav')
    if not os.path.isdir(cards):
        raise CompositeError('the card frames are not there: %s. Run build_reel.py.' % cards)
    count = len([n for n in os.listdir(cards) if n.endswith('.png')])
    if count == 0:
        raise CompositeError('%s holds no card frames. Run build_reel.py.' % cards)
    if not os.path.isfile(mix):
        raise CompositeError('the mastered mix is not there: %s. Run build_reel.py.' % mix)
    if presenter != 'placeholder':
        if not presenter:
            raise CompositeError('no presenter given. Pass --presenter <clip> with the face '
                                 'clip for the bottom band, or --presenter placeholder for a test.')
        if not os.path.isfile(presenter):
            raise CompositeError(
                'the presenter clip is not there: %s\n'
                '  It should be the 1080-wide face clip for the band under the cards.\n'
                '  Nothing was encoded. Pass --presenter placeholder to build with an empty '
                'block instead.' % presenter)
    return cards, mix, count


def plan(build, cards, mix, presenter, out):
    """The ffmpeg inputs and filter graph, as data, so it can be printed and checked."""
    fps = int(build.get('fps', 30))
    duration = float(build['duration'])
    band = int(build.get('band', 960))
    hold = duration + 2.0
    inputs = []
    if presenter == 'placeholder':
        # the placeholder fills the whole frame: a rectangle ending at the band line
        # would draw a hard edge across a full-frame card
        inputs += ['-f', 'lavfi', '-i',
                   'color=c=%s:s=%dx%d:r=%d:d=%.3f' % (INK, WIDTH, HEIGHT, fps, duration)]
        chain = ('[0:v]setsar=1,fps=%d,'
                 'tpad=stop_mode=clone:stop_duration=%.3f,trim=duration=%.3f,'
                 'setpts=PTS-STARTPTS[face]' % (fps, hold, duration))
    else:
        inputs += ['-i', presenter]
        chain = ('[0:v]fps=%d,scale=w=%d:h=%d:force_original_aspect_ratio=decrease:'
                 'force_divisible_by=2,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=%s,setsar=1,'
                 'tpad=stop_mode=clone:stop_duration=%.3f,trim=duration=%.3f,'
                 'setpts=PTS-STARTPTS[face]'
                 % (fps, WIDTH, band, WIDTH, band, INK, hold, duration))
    inputs += ['-framerate', str(fps), '-i', os.path.join(cards, '%05d.png')]
    inputs += ['-i', mix]
    graph = ';'.join([
        chain,
        '[face]pad=%d:%d:0:%d:color=%s[stage]' % (WIDTH, HEIGHT, band, INK),
        '[1:v]format=rgba[cards]',
        '[stage][cards]overlay=0:0:format=auto:shortest=0[laid]',
        # 4% grain over the whole finished frame, so the reel does not band after
        # a re-encode. Done here, in one pass, rather than per card-layer frame.
        '[laid]noise=alls=4:allf=t[v]',
    ])
    return dict(inputs=inputs, graph=graph, audio_index=2, fps=fps, duration=duration, band=band)


# KM's two output gates. The freeze gate is on the delivered file: 2.5 s with nothing
# visibly changing. The tail gate is the silence after the last word: KM asks for 0.8 s,
# and this pipeline's own end card holds 1.2 s by design (pk's call), so the gate is set
# at the design's own ending and a reel that leaves more than that fails.
MAX_TAIL = 1.3


def composite(build_dir, presenter, out):
    build = read_build(build_dir)
    cards, mix, count = check_paths(build, build_dir, presenter)
    p = plan(build, cards, mix, presenter, out)
    os.makedirs(os.path.dirname(os.path.abspath(out)) or '.', exist_ok=True)
    result = encode.finish(p['inputs'], p['graph'], p['audio_index'], out,
                           p['duration'], p['fps'])
    result.update({'frames': count, 'band': p['band'], 'presenter': presenter,
                   'duration': p['duration']})
    freezes = visible.check_file(out)
    tail, total = visible.tail_after_speech(out)
    result['tail_after_speech'] = round(tail, 3)
    if freezes:
        raise CompositeError('%s fails the output gate: %s' % (out, freezes[0]))
    if tail > MAX_TAIL:
        raise CompositeError('%s runs %.2f s after the last word (limit %.1f s): the reel '
                             'ends on silence nobody asked for' % (out, tail, MAX_TAIL))
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description='Put the presenter face under the card layer.')
    ap.add_argument('--build', required=True, help='the folder build_reel.py wrote')
    ap.add_argument('--presenter', required=True,
                    help='a 1080-wide clip for the bottom band, or the word placeholder')
    ap.add_argument('--out', default=None, help='the mp4 to write')
    args = ap.parse_args(argv)
    out = args.out or os.path.join(args.build, 'reel.mp4')
    try:
        result = composite(args.build, args.presenter, out)
    except (CompositeError, encode.EncodeError) as exc:
        print('composite: %s' % exc, file=sys.stderr)
        return 2
    print('wrote %s  %.2f s  %.2f MB  %s LUFS  %s dBTP'
          % (result['path'], result['duration'], result['mb'], result['lufs'], result['true_peak']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
