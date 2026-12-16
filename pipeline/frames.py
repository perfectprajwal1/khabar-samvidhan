# -*- coding: utf-8 -*-
"""Render the card layer: one PNG per frame, 1080x1920, bottom band transparent."""
import os
import time

from . import compose
from . import motion


def render_all(story, timeline, outdir, frames=None, progress=True):
    bg, layers = compose.build(story, timeline)
    os.makedirs(outdir, exist_ok=True)
    n = timeline.frames if frames is None else int(frames)
    t0 = time.time()
    for i in range(n):
        img = motion.frame(bg, layers, i / float(timeline.fps), timeline.band)
        img.save(os.path.join(outdir, '%05d.png' % i))
        if progress and i and i % 200 == 0:
            print('  %d/%d frames  %.0fs' % (i, n, time.time() - t0))
    return n, time.time() - t0


def stills(story, timeline, outdir, times):
    """A handful of named frames, for looking at a card before rendering all of it."""
    bg, layers = compose.build(story, timeline)
    os.makedirs(outdir, exist_ok=True)
    written = []
    for t in times:
        path = os.path.join(outdir, 't%05.2f.png' % t)
        motion.frame(bg, layers, t, timeline.band).save(path)
        written.append(path)
    return written
