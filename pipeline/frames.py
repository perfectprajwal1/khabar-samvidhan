# -*- coding: utf-8 -*-
"""Render the card layer: one PNG per frame, 1080x1920, bottom band transparent."""
import os
import time

from . import compose
from . import motion


def render_all(story, timeline, outdir, frames=None, progress=True, max_new=None):
    """Render every frame, skipping any already on disk, so a long render can be
    finished over more than one run."""
    comp, layers = compose.build(story, timeline)
    bg = compose.background(story, timeline)
    os.makedirs(outdir, exist_ok=True)
    n = timeline.frames if frames is None else int(frames)
    t0 = time.time()
    done = 0
    for i in range(n):
        path = os.path.join(outdir, '%05d.png' % i)
        if os.path.exists(path):
            continue
        if max_new is not None and done >= max_new:
            break
        t = i / float(timeline.fps)
        img = motion.frame(comp.ground(t), layers, t, timeline.band,
                           card=timeline.card_at(t), fps=timeline.fps, grain=False)
        img.save(path)
        done += 1
        if progress and done % 200 == 0:
            print('  %d frames this run, at %d/%d  %.0fs' % (done, i, n, time.time() - t0))
    on_disk = len([f for f in os.listdir(outdir) if f.endswith('.png')])
    return on_disk, time.time() - t0


def stills(story, timeline, outdir, times):
    """A handful of named frames, for looking at a card before rendering all of it."""
    comp, layers = compose.build(story, timeline)
    bg = compose.background(story, timeline)
    os.makedirs(outdir, exist_ok=True)
    written = []
    for t in times:
        path = os.path.join(outdir, 't%05.2f.png' % t)
        motion.frame(comp.ground(t), layers, t, timeline.band, card=timeline.card_at(t),
                     fps=timeline.fps).save(path)
        written.append(path)
    return written
