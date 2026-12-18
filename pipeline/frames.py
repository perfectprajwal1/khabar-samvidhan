# -*- coding: utf-8 -*-
"""Render the card layer: one PNG per frame, 1080x1920, bottom band transparent."""
import hashlib
import os
import time

from . import compose
from . import motion

STAMP = '.stamp'


def source_stamp(story):
    """A fingerprint of everything a frame is made of: the pipeline's own code and the
    story file.

    main 2026-12-18: frames are skipped when they are already on disk, which is what
    makes a long render resumable - and which also means a change to how a card is
    composed leaves the old frames in place. A rebuild then re-encodes the reel from
    pictures that predate the change. pk caught exactly that on the drawn objects: the
    reel showed the old placement. The stamp is compared before a single frame is
    trusted, and a mismatch re-renders the sequence instead of resuming it.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    parts = []
    for name in sorted(os.listdir(here)):
        if not name.endswith('.py'):
            continue
        st = os.stat(os.path.join(here, name))
        parts.append('%s:%d:%d' % (name, st.st_size, st.st_mtime_ns))
    path = story.get('path') or ''
    try:
        st = os.stat(path)
        parts.append('%s:%d:%d' % (os.path.basename(path), st.st_size, st.st_mtime_ns))
    except OSError:
        parts.append('%s:missing' % os.path.basename(path))
    return hashlib.sha1('|'.join(parts).encode('utf-8')).hexdigest()


def render_all(story, timeline, outdir, frames=None, progress=True, max_new=None):
    """Render every frame, skipping any already on disk, so a long render can be
    finished over more than one run.

    The skip only holds while the frames were made by this same code and story: see
    source_stamp. A build whose sources changed re-renders rather than reusing them.
    """
    comp, layers = compose.build(story, timeline)
    bg = compose.background(story, timeline)
    os.makedirs(outdir, exist_ok=True)
    stamp = source_stamp(story)
    stamp_path = os.path.join(outdir, STAMP)
    fresh = False
    try:
        with open(stamp_path, encoding='utf-8') as fh:
            fresh = fh.read().strip() == stamp
    except OSError:
        fresh = False
    n = timeline.frames if frames is None else int(frames)
    if not fresh:
        # The frames on disk were made by other code. They are derived artifacts and cannot
        # be trusted as a resume point, so the sequence starts again from empty rather than
        # mixing two generations in one reel. Only the numbered frame files are touched.
        for name in os.listdir(outdir):
            if len(name) == 9 and name[:5].isdigit() and name.endswith('.png'):
                os.remove(os.path.join(outdir, name))
    with open(stamp_path, 'w', encoding='utf-8') as fh:
        fh.write(stamp)
    t0 = time.time()
    done = 0
    for i in range(n):
        path = os.path.join(outdir, '%05d.png' % i)
        if fresh and os.path.exists(path):
            continue
        if max_new is not None and done >= max_new:
            break
        t = i / float(timeline.fps)
        img = motion.frame(comp.ground(t), layers, t, card=timeline.card_at(t),
                           fps=timeline.fps)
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
        motion.frame(comp.ground(t), layers, t, card=timeline.card_at(t),
                     fps=timeline.fps).save(path)
        written.append(path)
    return written
