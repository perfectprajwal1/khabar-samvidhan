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

# A frame counts as showing something when the biggest change in the last second is at
# least this much (mean absolute difference over the frame, 0-1). Calibrated on
# dhara31's own render: a held line with the old 2% breath peaks at 0.0008, a word
# entrance at 0.01-0.02, a truly static stretch at 0.00004. One second is the window
# because that is roughly what a viewer notices as "nothing is happening".
VISIBLE = 0.0012
MAX_FREEZE = 30          # frames, one second at 30 fps
MAX_FREEZE_OUTPUT = 75   # 2.5 s, KM's output gate
WINDOW = 6                # frames looked back for a visible change


def _thumb(path, size=(180, 320)):
    im = Image.open(path).convert('L')
    return np.asarray(im.resize(size, Image.BILINEAR), dtype=np.float32) / 255.0


def deltas(cards_dir, step=1):
    """Per-frame visible change, frame i vs frame i-1, for the whole render."""
    names = sorted(n for n in os.listdir(cards_dir) if n.endswith('.png'))
    if len(names) < 2:
        return np.zeros(0), []
    prev = _thumb(os.path.join(cards_dir, names[0]))
    out = []
    for name in names[1:]:
        cur = _thumb(os.path.join(cards_dir, name))
        out.append(float(np.abs(cur - prev).mean()))
        prev = cur
    return np.array(out), names


def alive(delta, threshold=VISIBLE, window=WINDOW):
    """Frame by frame: did anything visible happen in the last `window` frames?"""
    out = np.zeros(len(delta), bool)
    for i in range(len(delta)):
        lo = max(0, i - window)
        out[i] = float(delta[lo:i].max()) >= threshold if i > lo else True
    return out


def runs(delta, threshold=VISIBLE, fps=30, window=WINDOW):
    """Every run of frames in which nothing visible happened: (start s, end s, frames,
    biggest change in the window)."""
    live = alive(delta, threshold, window)
    out, start = [], None
    for i, ok in enumerate(live):
        if not ok and start is None:
            start = i
        elif ok and start is not None:
            seg = delta[max(0, start - window):i]
            out.append(((start + 1) / float(fps), (i + 1) / float(fps), i - start,
                        float(seg.max()) if len(seg) else 0.0))
            start = None
    if start is not None:
        seg = delta[max(0, start - window):]
        out.append(((start + 1) / float(fps), (len(delta) + 1) / float(fps),
                    len(delta) - start, float(seg.max()) if len(seg) else 0.0))
    return out


def report(cards_dir, fps=30, threshold=VISIBLE):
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
        if n >= MAX_FREEZE:
            lines.append('  freeze %.2f-%.2f s  %d frames  biggest change %.5f'
                         % (a, b, n, d))
    return '\n'.join(lines)


def check(cards_dir, fps=30, max_frames=MAX_FREEZE, threshold=VISIBLE):
    """The gate: a run of frames with nothing visible in it, longer than max_frames."""
    delta, _ = deltas(cards_dir)
    bad = [r for r in runs(delta, threshold, fps) if r[2] > max_frames]
    if not bad:
        return []
    worst = max(bad, key=lambda r: r[2])
    return ['%d frame%s in a row show no visible change, the longest %.2f-%.2f s '
            '(%d frames, biggest change in that window %.5f). The story declares events '
            'there; the frames do not show them.'
            % (worst[2], '' if worst[2] == 1 else 's', worst[0], worst[1], worst[2],
               worst[3])]


def main(argv=None):
    ap = argparse.ArgumentParser(description='Measure what actually changes on screen.')
    ap.add_argument('cards')
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--threshold', type=float, default=VISIBLE)
    args = ap.parse_args(argv)
    print(report(args.cards, args.fps, args.threshold))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
