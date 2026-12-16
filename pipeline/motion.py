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

Each card also carries a camera: the whole card scales 1.00 -> 1.07 across its life
while its glow drifts 24 px the other way. Grain (4% at 12 fps) is laid over every
frame so the reel does not band after a re-encode.
"""
import numpy as np
from PIL import Image, ImageFilter

from .cards import HEIGHT, WIDTH

ENTER_FRAMES = 14
LEAVE_FRAMES = 4
FPS = 30
GRAIN_LEVEL = 0.04
GRAIN_FPS = 12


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
                 'bleed', 'images', 'ease')

    def __init__(self, img, x, y, tin, tout=999.0, mode='phrase', frames=None,
                 grow=(1.0, 1.0), anchor=None, bleed=False, images=None, ease=None):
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
        self.ease = ease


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
    elif layer.mode == 'count':
        idx = min(len(layer.images) - 1, max(0, int(dt * fps)))
        img = layer.images[idx]
    elif layer.mode == 'draw':
        progress = max(0.0, min(1.0, dt / ((layer.frames or 9) / float(fps))))
        w = max(1, int(round(img.width * progress)))
        img = img.crop((0, 0, w, img.height))
    elif layer.mode in ('phrase', 'pop', 'stamp'):
        u = max(0.0, min(1.0, dt / (frame_in / float(fps))))
        e = bezier(u) if layer.mode == 'phrase' else bezier(u, 0.2, 0.9, 0.3, 1.0)
        alpha = min(1.0, (dt * fps) / 5.0)
        dy = 40.0 * (1.0 - e)
        blur = 10.0 * (1.0 - e)
        if layer.mode == 'pop':
            k = 0.94 + 0.06 * e
        elif layer.mode == 'stamp':
            k = 1.06 - 0.06 * e
    if left < frame_out / float(fps):
        out_u = max(0.0, min(1.0, 1.0 - left / (frame_out / float(fps))))
        alpha = min(alpha, 1.0 - out_u)
        dy -= 16.0 * out_u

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
    canvas.alpha_composite(img, (layer.x + ox, layer.y + oy + int(dy)))


def _grain():
    """Grain tiles at 12 fps, made once. 4% of full scale, plus and minus."""
    rng = np.random.default_rng(11)
    return [rng.normal(0, GRAIN_LEVEL * 255, (HEIGHT, WIDTH)).astype(np.int16)
            for _ in range(12)]


_GRAIN = None


def frame(bg, layers, t, band, card=None, fps=FPS, grain=True, camera=True):
    """One card-layer frame: 1080x1920 RGBA, the band drawn, everything under it
    transparent for the presenter."""
    global _GRAIN
    canvas = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
    if bg is not None:
        canvas.paste(bg, (0, 0))
    for layer in layers:
        draw(canvas, layer, t, fps)

    if camera and card is not None:
        span = max(1e-6, card['out'] - card['in'])
        p = max(0.0, min(1.0, (t - card['in']) / span))
        s = 1.0 + 0.07 * p
        cw, ch = int(WIDTH / s), int(HEIGHT / s)
        left = (WIDTH - cw) // 2
        top = (HEIGHT - ch) // 2
        canvas = canvas.crop((left, top, left + cw, top + ch)).resize((WIDTH, HEIGHT), Image.BILINEAR)

    if grain:
        if _GRAIN is None:
            _GRAIN = _grain()
        tile = _GRAIN[int(t * GRAIN_FPS) % len(_GRAIN)]
        arr = np.asarray(canvas, dtype=np.int16)
        rgb = arr[..., :3] + tile[..., None]
        arr[..., :3] = np.clip(rgb, 0, 255)
        canvas = Image.fromarray(arr.astype(np.uint8), 'RGBA')
    return canvas


def band_check(layers, band):
    """Refuse a card that would draw past the band, i.e. under the presenter."""
    for layer in layers:
        if layer.bleed:
            continue
        bottom = layer.y + layer.img.height
        if bottom > band + 1:
            raise ValueError('a layer at y=%d is %d px tall and would reach y=%d, past the '
                             'card band (%d). Shorten the line, lower the size or start it higher.'
                             % (layer.y, layer.img.height, bottom, band))


def event_gaps(cards, fps=FPS, limit=30):
    """The rule: never more than 30 frames without a visible event."""
    gaps = []
    for card in cards:
        times = [card['in']]
        for beat in card.get('beats') or []:
            times.append(beat['at'])
        for extra in card.get('events') or []:
            times.append(extra)
        times.append(card['out'])
        times.sort()
        for a, b in zip(times, times[1:]):
            if (b - a) * fps > limit + 1e-6:
                gaps.append((card['type'], round(a, 2), round(b, 2), int(round((b - a) * fps))))
    return gaps
