# -*- coding: utf-8 -*-
"""Motion: the layer model and the engine that draws one frame.

One phrase per beat. A beat enters over 14 frames and leaves in 4, and the next
phrase replaces it, so the card is never a stack of lines.

    enter   14 frames, cubic-bezier(0.16, 1, 0.3, 1): opacity 0 -> 1 over the first
            5 frames, translateY 40 -> 0, blur 10 -> 0
    leave   4 frames: rise 16 px and fade
    draw    a rule or a strike drawn left to right (frames are chosen per card)
    count   a number counting up, one image per frame
    cut     no motion at all

Each card also carries a camera: its ground creeps 1.00 -> 1.07 across the card's life,
and only the ground is resampled, so the type is never resized. Grain is 4% over the
whole finished frame and is added in the encode pass (see composite.py), not here.
"""
import numpy as np
from PIL import Image, ImageFilter

from .cards import HEIGHT, WIDTH

ENTER_FRAMES = 14
LEAVE_FRAMES = 6   # main 2026-12-18: 6 frames, a 40 px lift, alpha to 0.40
FPS = 30
# The breath a held line takes. It has to be big enough that a viewer sees the frame
# change: measured on the rendered frames, 2% over 6 frames moved the picture by
# 0.0014 mean absolute difference, which is under what reads as motion at phone size.
# 3.5% over 10 frames measures 0.004, and every hold gets one every 0.4 s.
RISE_PX = 72             # how far a block travels up on arrival (km-cloud, pk 12-17)
RISE_FRAMES = 18         # 600 ms at 30 fps
RISE_ALPHA = 1.6         # opacity is front-loaded: solid at 62.5% of the travel
PULSE_SCALE = 0.05
BREATHE_SCALE = 0.06     # a hold's continuous breath: peak scale change, 16-frame cycle


CURVES = {
    'expo-out': (0.16, 1, 0.3, 1),
    'quint-out': (0.22, 1, 0.36, 1),
    'back-out': (0.34, 1.56, 0.64, 1),
    'in-out': (0.65, 0, 0.35, 1),
    'in': (0.55, 0, 1, 0.45),
    'linear': (0, 0, 1, 1),
}


def ease(name, u):
    """A named curve from CURVES applied to u in 0..1."""
    x1, y1, x2, y2 = CURVES.get(name or 'expo-out', CURVES['expo-out'])
    if x1 == 0 and y1 == 0 and x2 == 1 and y2 == 1:
        return max(0.0, min(1.0, u))
    return bezier(u, x1, y1, x2, y2)


def bezier(t, x1=0.16, y1=1.0, x2=0.3, y2=1.0):
    """cubic-bezier(x1, y1, x2, y2) solved for y at x = t, by bisection on x."""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(18):
        mid = (lo + hi) / 2
        x = 3 * (1 - mid) ** 2 * mid * x1 + 3 * (1 - mid) * mid ** 2 * x2 + mid ** 3
        if x < t:
            lo = mid
        else:
            hi = mid
    u = (lo + hi) / 2
    return 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u ** 2 * y2 + u ** 3


class Layer:
    """One drawn element with a window and an entrance."""

    __slots__ = ('img', 'x', 'y', 'tin', 'tout', 'mode', 'frames', 'grow', 'anchor',
                 'bleed', 'images', 'slide', 'scale_from', 'blur_from', 'clip_edge',
                 'tint', 'curve', 'phase', 'dim', 'dim_from', 'hold_to', 'drift')

    def __init__(self, img, x, y, tin, tout=999.0, mode='phrase', frames=None,
                 grow=(1.0, 1.0), anchor=None, bleed=False, images=None,
                 slide=(0.0, 0.0), scale_from=None, blur_from=None, clip_edge=None,
                 tint=None, curve=None, phase=None):
        self.img = img
        self.x = int(x)
        self.y = int(y)
        self.tin = float(tin)
        self.tout = float(tout)
        self.mode = mode
        self.frames = frames
        self.grow = grow
        self.anchor = anchor
        self.bleed = bleed
        self.images = images
        self.slide = slide
        self.scale_from = scale_from
        self.blur_from = blur_from
        self.clip_edge = clip_edge
        self.tint = tint
        self.curve = curve
        self.phase = phase
        self.dim = None          # how far a line dims once its words are done
        self.dim_from = None     # when that dim starts
        self.hold_to = None      # when the fade-out before the next line starts
        self.drift = 0.0         # how far it drifts up while it waits


def _scale_about(img, k, anchor):
    if abs(k - 1.0) < 0.002:
        return img, 0, 0
    nw = max(1, int(round(img.width * k)))
    nh = max(1, int(round(img.height * k)))
    if isinstance(anchor, (tuple, list)):
        ax, ay = anchor
    elif anchor is None:
        ax, ay = img.width // 2, img.height // 2
    else:
        ax, ay = anchor, img.height // 2
    return img.resize((nw, nh), Image.BICUBIC), int(round(ax * (1.0 - k))), int(round(ay * (1.0 - k)))


def draw(canvas, layer, t, fps=FPS):
    if not (layer.tin <= t <= layer.tout):
        return
    dt = t - layer.tin
    left = layer.tout - t
    img = layer.img
    alpha, dy, blur = 1.0, 0.0, 0.0
    k = 1.0
    frame_in = layer.frames or ENTER_FRAMES
    frame_out = LEAVE_FRAMES

    if layer.mode == 'cut':
        pass
    elif layer.mode == 'clip':
        u = max(0.0, min(1.0, dt / (frame_in / float(fps))))
        e = ease(layer.curve, u)
        w, h = img.size
        edge = layer.clip_edge or 'left'
        if edge in ('left', 'right'):
            take = max(1, int(round(w * e)))
            img = img.crop((0, 0, take, h)) if edge == 'left' else img.crop((w - take, 0, w, h))
            if edge == 'right':
                pass
        else:
            take = max(1, int(round(h * e)))
            img = img.crop((0, 0, w, take)) if edge == 'top' else img.crop((0, h - take, w, h))
    elif layer.mode == 'pulse':
        u = max(0.0, min(1.0, dt / (frame_in / float(fps))))
        # a breath that moves through its whole window, not a pop and then a still
        # frame: sin gives one smooth rise and fall, so every frame in it changes
        k = 1.0 + PULSE_SCALE * float(np.sin(np.pi * u))
        alpha = 0.85 * (1.0 - u) + 0.15
    elif layer.mode == 'breathe':
        # a hold that is never still and never jumps: one smooth breath from 1.00 to
        # 1.05 and back, shared by every word of the line so the line moves as one
        # piece. A 12-frame pulse with a 12-frame gap between them leaves frames that
        # are literally identical, which is what the freeze gate measures.
        period = max(1e-3, (layer.frames or 16) / float(fps))
        u = (t - (layer.phase if layer.phase is not None else layer.tin)) / period
        k = 1.0 + BREATHE_SCALE * 0.5 * (1.0 - float(np.cos(2.0 * np.pi * u)))
    elif layer.mode == 'count':
        idx = min(len(layer.images) - 1, max(0, int(dt * fps)))
        img = layer.images[idx]
    elif layer.mode == 'draw':
        progress = max(0.0, min(1.0, dt / ((layer.frames or 9) / float(fps))))
        w = max(1, int(round(img.width * progress)))
        img = img.crop((0, 0, w, img.height))
    elif layer.mode == 'rise':
        # the block rises 72 px from behind a clip that cuts its bottom edge, quint-out
        # over 600 ms, and is solid by 62.5% of the travel. No scale, no blur, and
        # nothing moves after it lands.
        u = max(0.0, min(1.0, dt / (frame_in / float(fps))))
        e = ease(layer.curve or 'quint-out', u)
        alpha = min(1.0, u * RISE_ALPHA)
        dy = RISE_PX * (1.0 - e)
        cut = int(round(img.height - dy))
        if cut < img.height:
            img = img.crop((0, 0, img.width, max(1, cut)))
    elif layer.mode == 'fade':
        # one arrival, then still: the word comes up over five frames and holds the
        # same pixels in the same place for the rest of the card
        alpha = min(1.0, (dt * fps) / 5.0)
    elif layer.mode in ('phrase', 'pop', 'stamp'):
        u = max(0.0, min(1.0, dt / (frame_in / float(fps))))
        e = ease(layer.curve or ('expo-out' if layer.mode == 'phrase' else 'quint-out'), u)
        alpha = min(1.0, (dt * fps) / 5.0)
        dy = (layer.slide[1] if layer.slide else 40.0) * (1.0 - e)
        dx = (layer.slide[0] if layer.slide else 0.0) * (1.0 - e)
        blur = (layer.blur_from if layer.blur_from is not None else 10.0) * (1.0 - e)
        if layer.scale_from is not None:
            k = layer.scale_from + (1.0 - layer.scale_from) * e
        elif layer.mode == 'pop':
            k = 0.94 + 0.06 * e
        elif layer.mode == 'stamp':
            k = 1.06 - 0.06 * e
    dx = locals().get('dx', 0.0)
    if layer.dim is not None and layer.hold_to is not None:
        # an outgoing line does not vanish and leave the frame empty: it dims to 35% and
        # drifts up while it waits, then fades over the four frames in which the next
        # line is already arriving
        ramp = 0.20
        if t < layer.hold_to:
            u = max(0.0, min(1.0, (t - layer.dim_from) / ramp))
            alpha = min(alpha, 1.0 - (1.0 - layer.dim) * u)
            dy += layer.drift * u
        else:
            span = max(1e-6, layer.tout - layer.hold_to)
            u = max(0.0, min(1.0, (t - layer.hold_to) / span))
            alpha = min(alpha, layer.dim * (1.0 - u))
            dy += layer.drift
    elif left < frame_out / float(fps):
        out_u = max(0.0, min(1.0, 1.0 - left / (frame_out / float(fps))))
        # main 2026-12-18: the exit is one gesture on every card. 6 frames, a 40 px lift and the
        # card's ink thinning to 0.40 rather than to nothing, so the cut does not flash.
        alpha = min(alpha, 1.0 - 0.60 * out_u)
        dy -= 40.0 * out_u

    if layer.grow[1] != layer.grow[0]:
        span = max(1e-6, layer.tout - layer.tin)
        p = max(0.0, min(1.0, (t - layer.tin) / span))
        k *= layer.grow[0] + (layer.grow[1] - layer.grow[0]) * p
    if k != 1.0:
        img, ox, oy = _scale_about(img, k, layer.anchor)
    else:
        ox = oy = 0
    if blur > 0.4:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if alpha < 1.0:
        img = img.copy()
        img.putalpha(img.getchannel('A').point(lambda v: int(v * max(0.0, alpha))))
    if layer.tint is not None:
        # a coloured copy under the text, its alpha rising as the word is spoken
        u = max(0.0, min(1.0, dt / ((layer.frames or 8) / float(fps))))
        under = Image.new('RGBA', img.size, layer.tint)
        under.putalpha(img.getchannel('A').point(lambda v: int(v * u * layer.tint[3] / 255.0)))
        canvas.alpha_composite(under, (layer.x + ox, layer.y + oy + int(dy)))
    canvas.alpha_composite(img, (layer.x + ox + int(dx), layer.y + oy + int(dy)))


_GROUND_CACHE = {}


def _scaled_ground(bg, k):
    """The ground at camera scale k, cached in steps of 0.005 so a 1636-frame render
    resizes a few dozen times rather than every frame."""
    step = round(k * 200) / 200.0
    if not hasattr(bg, '_cache_key'):
        import hashlib
        bg._cache_key = hashlib.md5(bg.tobytes()).hexdigest()
    key = (bg._cache_key, step)
    hit = _GROUND_CACHE.get(key)
    if hit is not None:
        return hit
    w, h = bg.size
    nw, nh = int(round(w * step)), int(round(h * step))
    scaled = bg.resize((nw, nh), Image.BILINEAR)
    # keep the frame centred on the same point: crop back to the frame size
    left = max(0, (nw - WIDTH) // 2)
    top = max(0, (nh - h) // 2)
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    out.paste(scaled.crop((left, top, left + w, top + h)), (0, 0))
    if len(_GROUND_CACHE) > 64:
        _GROUND_CACHE.clear()
    _GROUND_CACHE[key] = out
    return out


def frame(bg, layers, t, card=None, fps=FPS, camera=True):
    """One card-layer frame: 1080x1920 RGBA, the band drawn, everything under it
    transparent for the presenter."""
    global _GRAIN
    canvas = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
    if bg is not None:
        # the camera: the ground creeps 1.00 -> 1.07 across a card. Only the ground is
        # resampled, so type stays crisp at its own size the whole way through.
        if camera and card is not None:
            span = max(1e-6, card['out'] - card['in'])
            p = max(0.0, min(1.0, (t - card['in']) / span))
            ground = _scaled_ground(bg, 1.0 + 0.07 * p)
            canvas.paste(ground, (0, 0))
        else:
            canvas.paste(bg, (0, 0))
    for layer in layers:
        draw(canvas, layer, t, fps)


    return canvas


def band_check(layers, band, right=None):
    """Refuse a card that would draw past the band (under the presenter) or past the
    column's right edge (under the Reels rail)."""
    for layer in layers:
        if layer.bleed:
            continue
        widest = max((layer.images or [layer.img]), key=lambda im: im.width)
        tallest = max((layer.images or [layer.img]), key=lambda im: im.height)
        bottom = layer.y + tallest.height
        if bottom > band + 1:
            raise ValueError('a layer at y=%d is %d px tall and would reach y=%d, past the '
                             'card band (%d). Shorten the line, lower the size or start it higher.'
                             % (layer.y, tallest.height, bottom, band))
        if right is not None and layer.x + widest.width > right + 1:
            raise ValueError('a layer at x=%d is %d px wide and would reach x=%d, past the '
                             'card column (%d). Shorten the line, lower the size or start it '
                             'further left.' % (layer.x, widest.width,
                                                layer.x + widest.width, right))


def event_gaps(cards, fps=FPS, limit=30, covered=None):
    """The rule: never more than 30 frames without a visible event.

    `covered` holds the windows a line breathes through: a hold that is moving the
    whole time is not a gap, however long it is between two arrivals."""
    spans = []
    for s0, s1 in sorted(covered or []):
        if spans and s0 - spans[-1][1] <= 3.0 / fps:
            spans[-1] = (spans[-1][0], max(spans[-1][1], s1))
        else:
            spans.append((s0, s1))
    gaps = []
    for card in cards:
        times = [card['in']]
        for field in ('beats', 'rows'):
            for row in card.get(field) or []:
                if isinstance(row, dict) and 'at' in row:
                    times.append(row['at'])
        for field in ('closing', 'number', 'amount', 'flash'):
            item = card.get(field)
            if isinstance(item, dict) and 'at' in item:
                times.append(item['at'])
        if isinstance(card.get('strike'), (int, float)) and not isinstance(card.get('strike'), bool):
            times.append(card['strike'])
        for extra in card.get('events') or []:
            times.append(extra)
        times.append(card['out'])
        times.sort()
        for a, b in zip(times, times[1:]):
            if (b - a) * fps <= limit + 1e-6:
                continue
            if any(s0 - 1e-6 <= a and b <= s1 + 1e-6 for s0, s1 in spans):
                continue
            gaps.append((card['type'], round(a, 2), round(b, 2), int(round((b - a) * fps))))
    return gaps
