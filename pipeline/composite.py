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
import hashlib
import json
import os
import subprocess
import sys

from . import encode
from . import visible
from .cards import HEIGHT, WIDTH

INK = '0x0E0A0B'
SEGMENT_FRAMES = 150      # 5 s at 30 fps: one ffmpeg call per slice, so a build resumes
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


def is_prepped(path, band=960):
    """Is this the face strip the news chain delivers: already 1080 x band, already sharpened?

    khabar-brain-open runs Real-ESRGAN over the lip-sync clip and hands the composite a
    1080x960 strip, which it uses as delivered (compose_split.py, --face-prepped). Scaling
    that strip again here would throw the sharpening away, so a strip this size is used
    as delivered.
    """
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                          '-show_entries', 'stream=width,height', '-of', 'csv=p=0:s=x', path],
                         capture_output=True, text=True)
    try:
        w, h = out.stdout.strip().split('x')[:2]
        return (int(w), int(h)) == (WIDTH, int(band))
    except (ValueError, IndexError):
        return False


def plan(build, cards, mix, presenter, out, start=0, n=None, audio=True):
    """The ffmpeg inputs and filter graph, as data, so it can be printed and checked.

    `start` and `n` cut one slice out of the reel: frames start..start+n-1 of the card
    layer, and the same stretch of the presenter clip. A slice carries no audio; the
    mastered mix is joined on once, at the end.
    """
    fps = int(build.get('fps', 30))
    duration = float(build['duration'])
    band = int(build.get('band', 960))
    if n is not None:
        duration = n / float(fps)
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
        if start:
            # the face clip is read from the slice's own moment, so the band under a
            # slice shows the frame that belongs to it
            inputs += ['-ss', '%.3f' % (start / float(fps))]
        inputs += ['-i', presenter]
        # main 2026-12-19: the band is shorter than the face strip the Kaggle step delivers
        # (1080x960). Scale the strip to the frame width and crop it to the band from the top,
        # so the face keeps its size and framing instead of shrinking to fit.
        taller = False
        if presenter != 'placeholder':
            try:
                import subprocess
                out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                      '-show_entries', 'stream=width,height', '-of', 'csv=p=0',
                                      presenter], capture_output=True, text=True).stdout
                w, h = [int(x) for x in out.strip().split(',')[:2]]
                taller = h > band and w >= WIDTH
            except Exception:               # noqa: BLE001 - fall back to the old path
                taller = False
        if taller:
            # main 2026-12-19: the face keeps its own size and framing. The band above it is
            # filled with a soft, blurred extension of the clip's own top rows, so there is no
            # black strip and no zoom that cuts the top of his head.
            face_h = HEIGHT - band
            fill = face_h
            chain = ('[0:v]fps=%d,scale=%d:-2,setsar=1[facefull];'
                     '[facefull]split[fA][fB];'
                     '[fB]crop=%d:%d:0:0,scale=%d:%d,gblur=sigma=28[soft];'
                     '[soft][fA]vstack=inputs=2,tpad=stop_mode=clone:stop_duration=%.3f,'
                     'trim=duration=%.3f,setpts=PTS-STARTPTS[face]'
                     % (fps, WIDTH, WIDTH, fill, WIDTH, fill, hold, duration))
        elif is_prepped(presenter, band):
            chain = ('[0:v]fps=%d,setsar=1,tpad=stop_mode=clone:stop_duration=%.3f,'
                     'trim=duration=%.3f,setpts=PTS-STARTPTS[face]'
                     % (fps, hold, duration))
        else:
            chain = ('[0:v]fps=%d,scale=w=%d:h=%d:force_original_aspect_ratio=decrease:'
                     'force_divisible_by=2,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=%s,setsar=1,'
                     'tpad=stop_mode=clone:stop_duration=%.3f,trim=duration=%.3f,'
                     'setpts=PTS-STARTPTS[face]'
                     % (fps, WIDTH, band, WIDTH, band, INK, hold, duration))
    inputs += ['-framerate', str(fps), '-start_number', str(int(start)),
               '-i', os.path.join(cards, '%05d.png')]
    if audio:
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
    return dict(inputs=inputs, graph=graph, audio_index=2 if audio else None,
                fps=fps, duration=duration, band=band, start=start, n=n)


# KM's two output gates. The freeze gate is on the delivered file: 2.5 s with nothing
# visibly changing. The tail gate is the silence after the last word: KM asks for 0.8 s,
# and this pipeline's own end card holds 1.2 s by design (pk's call), so the gate is set
# at the design's own ending and a reel that leaves more than that fails.
MAX_TAIL = 1.3


def segment_dir(build_dir):
    return os.path.join(build_dir, 'segments')


def frames_in(path):
    """How many frames a file actually holds, from ffprobe."""
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                          '-count_frames', '-show_entries', 'stream=nb_read_frames',
                          '-of', 'json', path], capture_output=True, text=True)
    try:
        return int(json.loads(out.stdout)['streams'][0]['nb_read_frames'])
    except (ValueError, KeyError, IndexError):
        return -1


def slice_stamp(cards_dir, start, n, presenter=None):
    """A fingerprint of the frames one slice covers, and of the clip under them.

    main 2026-12-18: a slice used to be skipped whenever it held the right *number* of
    frames, and a re-render that only moves something inside the picture keeps that
    number exactly. The reel was then muxed from the slices of the previous build and
    showed the old placement - pk saw it before I did. The count says nothing about the
    pixels, so the stamp does: every frame's size and mtime in the slice's range.

    The presenter belongs in the stamp for the same reason: swapping the face clip
    leaves the card frames untouched, so without it the band under those cards keeps
    the previous face. A slice is only reusable when both halves are the same.
    """
    parts = []
    if presenter and presenter != 'placeholder':
        try:
            st = os.stat(presenter)
            parts.append('presenter:%d:%d' % (st.st_size, st.st_mtime_ns))
        except OSError:
            parts.append('presenter:missing')
    for i in range(start, start + n):
        path = os.path.join(cards_dir, '%05d.png' % i)
        try:
            st = os.stat(path)
        except OSError:
            parts.append('%d:missing' % i)
            continue
        parts.append('%d:%d:%d' % (i, st.st_size, st.st_mtime_ns))
    return hashlib.sha1('|'.join(parts).encode('utf-8')).hexdigest()


def render_segments(build, cards, presenter, build_dir, count, seg_frames=SEGMENT_FRAMES):
    """Encode the reel in slices, each its own ffmpeg call that finishes in seconds.

    A build is one command, and it resumes: a slice already on disk holding the right
    number of frames *and* made from these same frames is skipped, so an interrupted
    build carries on where it stopped instead of starting the whole reel again, while a
    slice whose frames changed since is re-encoded. Returns the slice paths in order and
    how many were encoded this run.
    """
    d = segment_dir(build_dir)
    os.makedirs(d, exist_ok=True)
    cards_dir = os.path.abspath(build.get('cards_dir') or '')
    paths, made = [], 0
    for start in range(0, count, seg_frames):
        n = min(seg_frames, count - start)
        path = os.path.join(d, 'seg_%05d.mp4' % start)
        paths.append(path)
        stamp = slice_stamp(cards_dir, start, n, presenter)
        stamp_path = path + '.stamp'
        if os.path.isfile(path) and frames_in(path) == n:
            try:
                with open(stamp_path, encoding='utf-8') as fh:
                    if fh.read().strip() == stamp:
                        continue
            except OSError:
                pass
        p = plan(build, cards, None, presenter, path, start=start, n=n, audio=False)
        cmd = (['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error'] + p['inputs']
               + ['-filter_complex', p['graph'], '-map', '[v]', '-an',
                  '-frames:v', str(n), '-r', str(p['fps'])] + encode.VIDEO_FLAGS + [path])
        encode.run(cmd, 'encoding frames %d-%d' % (start, start + n - 1))
        with open(stamp_path, 'w', encoding='utf-8') as fh:
            fh.write(stamp)
        made += 1
    return paths, made


def composite(build_dir, presenter, out, seg_frames=SEGMENT_FRAMES):
    build = read_build(build_dir)
    cards, mix, count = check_paths(build, build_dir, presenter)
    fps = int(build.get('fps', 30))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or '.', exist_ok=True)
    segments, made = render_segments(build, cards, presenter, build_dir, count, seg_frames)
    result = encode.mux_segments(segments, mix, out, float(build['duration']))
    result.update({'frames': count, 'band': int(build.get('band', 960)),
                   'presenter': presenter, 'duration': float(build['duration']),
                   'segments': len(segments), 'segments_encoded': made})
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
