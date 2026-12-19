# -*- coding: utf-8 -*-
"""Measure a drawing where it actually lands: in pixels, on the rendered frame.

main 2026-12-18: the drawn layer is placed at x=80, and the first test asserted that
coordinate - so it passed while the object sat 280 px in from the margin on screen. The
coordinate was right and the picture was wrong: the reveal frames carried the design
box's own slack, so the layer's image started at 80 while its ink started much later.
A test that reads the layout variable cannot see that. This module renders the card
twice - once with the drawing, once without - and diffs the two frames, so the box it
reports is the ink the viewer sees, not the number the composer wrote down.
"""
import copy

import numpy as np
from PIL import Image, ImageChops

from . import compose, motion

LANDED = 0.6      # seconds after the drawing starts: the reveal is 26 frames, ~0.87 s at 30 fps
THRESHOLD = 12    # summed RGB difference that counts as ink rather than paper grain


def ink_box(with_drawing, without):
    """The bounding box of what the drawing added to the frame, or None."""
    diff = np.asarray(ImageChops.difference(with_drawing.convert('RGB'),
                                            without.convert('RGB'))).sum(axis=2)
    ys, xs = np.nonzero(diff > THRESHOLD)
    if len(xs) == 0:
        return None
    return {'left': int(xs.min()), 'right': int(xs.max()),
            'top': int(ys.min()), 'bottom': int(ys.max())}


def drawn_edges(story, timeline, after=LANDED):
    """Render each drawn card with and without its drawing and measure the difference.

    Returns one entry per drawn card: the kind, the frame time, and the ink box in frame
    pixels. A card whose drawing produced no visible pixels reports box None, which is a
    failure of the drawing rather than of the measurement.
    """
    comp, layers = compose.build(story, timeline)
    # main 2026-12-19: a drawing that could not reach the readability floor draws nothing,
    # and "nothing" without a reason reads like a broken measurement. The composer's own log
    # carries the reason, in card order, so it travels with the measurement.
    rules = [e.get('rule') for e in comp.drawn_log]
    plain_story = copy.deepcopy(story)
    for card in plain_story['cards']:
        card.pop('drawn', None)
    plain, plain_layers = compose.build(plain_story, timeline)
    out = []
    for card in story['cards']:
        spec = card.get('drawn')
        if not spec:
            continue
        t = float(spec['at']) + after
        if t > card['out'] - 0.05:
            t = card['out'] - 0.05
        a = motion.frame(comp.ground(t), layers, t, card=timeline.card_at(t),
                         fps=timeline.fps)
        b = motion.frame(plain.ground(t), plain_layers, t, card=timeline.card_at(t),
                         fps=timeline.fps)
        index = len(out)
        out.append({'card': card.get('id'), 'kind': spec['kind'], 't': round(t, 2),
                    'box': ink_box(a, b),
                    'rule': rules[index] if index < len(rules) else None})
    return out
