# -*- coding: utf-8 -*-
"""Motion: the layer model and the engine that draws one frame of it.

Every element on a card is a `Layer` with a time window and one of five entrances.
The rules are the approved reel's own, and they are all in `entrance()` below:

    word   24 px rise and fade over 200 ms; words of a line start 40 ms apart
    pop    scale .78 -> 1.06 -> 1 over 260 ms, on a cubic-bezier(.2,.9,.3,1.2) feel
    stamp  drops 140 px from above at -14 deg, scale 1.3, overshoots to .97, settles
    hard   no motion at all (a cut)
    fade   opacity only, eased

Cards cut hard into each other. Nothing scales except a pop or a stamp.
"""
from PIL import Image

from .cards import HEIGHT, WIDTH


class Layer:
    """One drawn element with a window and an entrance."""

    __slots__ = ('img', 'x', 'y', 'tin', 'tout', 'mode', 'fade', 'punch', 'pdur',
                 'slide', 'anchor', 'bleed')

    def __init__(self, img, x, y, tin, tout=999.0, mode='fade', fade=7 / 30.0,
                 punch=1.0, pdur=0.0, slide=(0, 0), anchor=None, bleed=False):
        self.img = img
        self.x = int(x)
        self.y = int(y)
        self.tin = float(tin)
        self.tout = float(tout)
        self.mode = mode
        self.fade = float(fade)
        self.punch = float(punch)
        self.pdur = float(pdur)
        self.slide = slide
        self.anchor = anchor
        self.bleed = bleed


def _ease(u):
    return 1.0 - (1.0 - u) ** 2.4


def entrance(layer, t):
    """Opacity, vertical offset, scale and angle of a layer at time t."""
    dt = t - layer.tin
    mode = layer.mode
    if mode == 'hard':
        return 1.0, 0.0, 1.0, None
    if mode == 'word':
        u = max(0.0, min(1.0, dt / 0.20))
        return min(1.0, dt / 0.10 + 0.15), 24.0 * (1.0 - _ease(u)), 1.0, None
    if mode == 'pop':
        u = max(0.0, min(1.0, dt / 0.26))
        k = 0.78 + (1.06 - 0.78) * (u / 0.70) if u < 0.70 else 1.06 + (1.0 - 1.06) * ((u - 0.70) / 0.30)
        return min(1.0, u / 0.40), 0.0, k, None
    if mode == 'stamp':
        u = max(0.0, min(1.0, dt / 0.30))
        e = 1.0 - (1.0 - u) ** 2.2
        dy = -140.0 * (1.0 - e)
        k = 1.3 + (0.97 - 1.3) * (u / 0.75) if u < 0.75 else 0.97 + (1.0 - 0.97) * ((u - 0.75) / 0.25)
        return min(1.0, u / 0.25), dy, k, -14.0 + 8.0 * e
    u = max(0.0, min(1.0, dt / layer.fade))
    alpha = _ease(u)
    k = 1.0
    if layer.pdur > 0 and dt < layer.pdur:
        u2 = max(0.0, min(1.0, dt / layer.pdur))
        k = 1.0 + (layer.punch - 1.0) * (1.0 - _ease(u2))
    return alpha, 0.0, k, None


def draw(canvas, layer, t):
    if not (layer.tin <= t <= layer.tout):
        return
    alpha, dy, k, ang = entrance(layer, t)
    if alpha <= 0.003:
        return
    img = layer.img
    x, y = layer.x, layer.y
    sx, sy = layer.slide
    if layer.mode == 'fade' and (sx or sy):
        u = max(0.0, min(1.0, (t - layer.tin) / layer.pdur)) if layer.pdur > 0 else 1.0
        e = _ease(u)
        x = int(round(x + sx * (1.0 - e)))
        y = int(round(y + sy * (1.0 - e)))
    if ang is not None and abs(ang + 7.0) > 0.3:
        img = img.rotate(ang + 7.0, expand=True, resample=Image.BICUBIC)
        x = x + (layer.img.width - img.width) // 2
        y = y + (layer.img.height - img.height) // 2
    if abs(k - 1.0) > 0.002:
        nw = max(1, int(round(img.width * k)))
        nh = max(1, int(round(img.height * k)))
        anchor = layer.anchor
        if isinstance(anchor, (tuple, list)):
            ax, ay = anchor
        elif anchor is None:
            ax, ay = img.width // 2, img.height // 2
        else:
            ax, ay = anchor, img.height // 2
        x = int(round(x + ax * (1.0 - k)))
        y = int(round(y + ay * (1.0 - k)))
        img = img.resize((nw, nh), Image.BICUBIC)
    if alpha < 1.0:
        img = img.copy()
        img.putalpha(img.getchannel('A').point(lambda v: int(v * alpha)))
    canvas.alpha_composite(img, (x, y + int(dy)))


def frame(bg, layers, t, band):
    """One card-layer frame: 1080x1920 RGBA, the band drawn, everything under it
    left transparent for the presenter."""
    canvas = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
    canvas.paste(bg, (0, 0))
    for layer in layers:
        draw(canvas, layer, t)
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
