# -*- coding: utf-8 -*-
"""What the viewer can actually see change.

The old hold check counted *events the story declares*: a beat arrives, a pulse is
drawn, the gap closes. That is not the same thing as a frame that changes. dhara31
passed it with a 3.5 s stretch in which consecutive frames differed by one pixel,
because the ambient "breath" is a 2% scale on type that is already moving less than a
pixel a frame.

This module measures the frames themselves: read the rendered card layer, downsample,
and compare each frame with the one before. A run of frames whose change is below the
threshold is a freeze, whatever the story says about it.

    python3 -m pipeline.visible out/dhara31/cards        # the freeze report
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image

# A card counts as showing something when anything on it ever moved. The gate used to
# ask a rolling one-second window for 0.0012 of mean absolute change, which was
# calibrated when every held line breathed: the type itself supplied the motion. pk
# chose still type on 2026-12-17, so after a line lands the only change left on a
# settled card is the camera creep on the ground, and that measures 0.0005-0.0009 over
# six frames, with some settled windows pixel-identical. No threshold above zero can
# pass that, so the window was the wrong shape of question: it kept finding the flattest
# stretch of a card that had already drawn everything it says.
#
# The gate now judges the card. A card fails only when nothing on it ever changed: its
# biggest frame-to-frame change, anywhere in its life, is at or under MIN_CHANGE. A card
# that draws its line and then holds still passes; a card that never drew anything still
# fails. MIN_CHANGE is set below anything a real entrance makes (an arrival measures
# 0.01 to 0.06 a frame) and above a still frame (0.00004), so it means "no change at all"
# and nothing else.
MIN_CHANGE = 0.0002
# The delivered file keeps its own, separate gate: no stretch longer than 2.5 s with
# nothing visibly changing, at the threshold the output gate was calibrated on. It is
# measured on the encoded file, where the grain in the encode pass keeps the floor up.
VISIBLE_FILE = 0.0012
MAX_FREEZE_OUTPUT = 75   # 2.5 s, KM's output gate
WINDOW = 6                # frames looked back for a visible change


def _thumb(path, size=(180, 320)):
    im = Image.open(path).convert('L')
    return np.asarray(im.resize(size, Image.BILINEAR), dtype=np.float32) / 255.0


def _thumbs(cards_dir):
    names = sorted(n for n in os.listdir(cards_dir) if n.endswith('.png'))
    if len(names) < 2:
        return np.zeros((0, 320, 180), np.float32), names
    out = np.zeros((len(names), 320, 180), np.float32)
    for i, name in enumerate(names):
        im = Image.open(os.path.join(cards_dir, name)).convert('L')
        out[i] = np.asarray(im.resize((180, 320), Image.BILINEAR), np.float32) / 255.0
    return out, names


def deltas(cards_dir, window=WINDOW):
    """How much the picture changed over `window` frames, frame by frame.

    A window rather than one frame: a breath that moves 2 px a frame changes almost
    nothing between two consecutive frames, but a sixth of a second of it is motion a
    viewer sees. Comparing frame i with frame i-window is what separates a breath from
    a still frame, and it is the measurement the threshold is calibrated on.
    """
    th, names = _thumbs(cards_dir)
    if len(th) <= window:
        return np.zeros(0), names
    d = np.abs(th[window:] - th[:-window]).mean(axis=(1, 2))
    return d, names


def runs(delta, threshold=VISIBLE_FILE, fps=30, window=WINDOW):
    """Every run of frames in which nothing visible happened: (start s, end s, frames,
    biggest change in the run)."""
    out, start = [], None
    for i, d in enumerate(delta):
        quiet = d < threshold
        if quiet and start is None:
            start = i
        elif not quiet and start is not None:
            seg = delta[start:i]
            out.append(((start + window + 1) / float(fps),
                        (i + window + 1) / float(fps), i - start,
                        float(seg.max()) if len(seg) else 0.0))
            start = None
    if start is not None:
        seg = delta[start:]
        out.append(((start + window + 1) / float(fps),
                    (len(delta) + window + 1) / float(fps), len(delta) - start,
                    float(seg.max()) if len(seg) else 0.0))
    return out


def deltas_file(path, size=(180, 320), fps=30):
    """The same measurement on a finished file, decoded from it rather than from the
    card layer, so the output gate is on what is actually delivered."""
    import subprocess
    w, h = size
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'scale=%d:%d,fps=%d'
                        % (w, h, fps), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                       capture_output=True)
    a = np.frombuffer(p.stdout, dtype=np.uint8)
    if not len(a):
        return np.zeros(0)
    f = a.reshape(-1, h, w).astype(np.float32) / 255.0
    if len(f) <= WINDOW:
        return np.zeros(0)
    return np.abs(f[WINDOW:] - f[:-WINDOW]).mean(axis=(1, 2))


def check_file(path, fps=30, max_frames=MAX_FREEZE_OUTPUT, threshold=VISIBLE_FILE):
    """KM's output gate: no freeze longer than 2.5 s in the delivered file."""
    delta = deltas_file(path, fps=fps)
    bad = [r for r in runs(delta, threshold, fps) if r[2] > max_frames]
    if not bad:
        return []
    worst = max(bad, key=lambda r: r[2])
    return ['the delivered file holds %.2f-%.2f s with nothing visibly changing (%d frames)'
            % (worst[0], worst[1], worst[2])]


def tail_after_speech(path):
    """Seconds between the last speech in the file and the end of the file."""
    import subprocess
    out = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af',
                          'silencedetect=noise=-32dB:d=0.12', '-f', 'null', '-'],
                         capture_output=True, text=True)
    last = 0.0
    for line in out.stderr.splitlines():
        if 'silence_start:' in line:
            last = float(line.split('silence_start:')[1].split()[0])
    dur = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'default=nw=1:nk=1', path], capture_output=True, text=True)
    total = float(dur.stdout.strip() or 0.0)
    return max(0.0, total - last), total


def report(cards_dir, fps=30, threshold=VISIBLE_FILE):
    delta, _ = deltas(cards_dir)
    if not len(delta):
        return 'no frames to look at in %s' % cards_dir
    rr = [r for r in runs(delta, threshold, fps)]
    worst = max(rr, key=lambda r: r[2]) if rr else None
    lines = ['visible change in %s' % cards_dir,
             '  %d frame pairs, median delta %.5f, %d below %.4f'
             % (len(delta), float(np.median(delta)), int((delta < threshold).sum()), threshold)]
    if worst:
        lines.append('  worst run: %.2f-%.2f s, %d frames, biggest change in the window '
                     '%.5f' % (worst[0], worst[1], worst[2], worst[3]))
    for a, b, n, d in sorted(rr, key=lambda r: -r[2])[:6]:
        lines.append('  quiet %.2f-%.2f s  %d frames  biggest change %.5f'
                     % (a, b, n, d))
    return '\n'.join(lines)


def card_motion(cards_dir, cards, fps=30):
    """For each card: the biggest change between two frames anywhere in its life.

    Measured on the card's own window, so a line that arrives and then holds still shows
    one big change and a flat tail, and a card that never drew anything shows nothing at
    all. Returns one row per card.
    """
    th, names = _thumbs(cards_dir)
    rows = []
    for i, card in enumerate(cards):
        lo = max(0, int(round(float(card['in']) * fps)))
        hi = min(len(th) - 1, int(round(float(card['out']) * fps)))
        best = 0.0
        for f in range(lo + 1, hi + 1):
            d = float(np.abs(th[f] - th[f - 1]).mean())
            if d > best:
                best = d
        rows.append({'card': i + 1, 'type': card.get('type', '?'),
                     'in': float(card['in']), 'out': float(card['out']),
                     'biggest': best, 'frames': max(0, hi - lo)})
    return rows


def check(cards_dir, cards, fps=30):
    """The gate: a card fails only when nothing on it ever changed."""
    bad = [r for r in card_motion(cards_dir, cards, fps) if r['biggest'] <= MIN_CHANGE]
    if not bad:
        return []
    return ['card %d (%s, %.2f-%.2f s) never changes: its biggest frame-to-frame change '
            'in its whole life is %.5f, under the %.4f that counts as no change at all, '
            'so the card drew nothing.'
            % (r['card'], r['type'], r['in'], r['out'], r['biggest'], MIN_CHANGE)
            for r in bad]


def main(argv=None):
    ap = argparse.ArgumentParser(description='Measure what actually changes on screen.')
    ap.add_argument('cards')
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument("--threshold", type=float, default=VISIBLE_FILE)
    args = ap.parse_args(argv)
    print(report(args.cards, args.fps, args.threshold))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
