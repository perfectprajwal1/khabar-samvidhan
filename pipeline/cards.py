# -*- coding: utf-8 -*-
"""The card system: colours, type, background, logo, and the shapes cards are made of.

Everything visual comes from here, so a change to the look is a change to this one
file. The look is the Khabar Minute look from the approved reel: warm paper type on
a deep red-black ground, Mukta, one red accent, nothing else.

The frame is split. The card layer owns the top band (1080 x band, 960 by default)
and the presenter face owns everything under it. `Layout` below is the whole
geometry of that band, and `band_check` refuses a card that would draw past its
bottom edge.
"""
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, 'public')

WIDTH, HEIGHT = 1080, 1920
DEFAULT_BAND = 960

PAPER = (243, 237, 227)
RED = (250, 95, 85)     # 6.3:1 on the ground; the old (215,20,30) was 3.7:1 (pk 12-17)
DEEP = (158, 12, 20)     # the struck card's ground only (main 2026-12-18)
DIM = (243, 237, 227, 158)
FAINT = (243, 237, 227, 97)
INK = (9, 6, 7)

FONTS = {
    'xb': os.path.join(ASSETS, 'fonts', 'Mukta-ExtraBold.ttf'),
    'b': os.path.join(ASSETS, 'fonts', 'Mukta-Bold.ttf'),
    'sb': os.path.join(ASSETS, 'fonts', 'Mukta-SemiBold.ttf'),
}
LOGO = os.path.join(ASSETS, 'logo.png')

def fnt(size, weight='xb'):
    return ImageFont.truetype(FONTS[weight], size)


class Layout:
    """Where things sit inside the card band. Numbers are pixels."""

    def __init__(self, band=DEFAULT_BAND):
        self.band = band
        self.width = WIDTH
        # text column: full width of the frame, stopping 140 px short of the right
        # edge so the Reels/Shorts rail never covers a word
        self.x = 72
        self.col_w = 868
        # centred blocks use the same safe right edge
        self.cx = 84
        self.cx_w = 856
        self.logo_x, self.logo_y, self.logo_w = 84, 88, 132
        self.kicker_y = 254
        self.body_top = 318
        self.body_bottom = band - 68
        self.source_y = band - 60
        self.panel_x = 80
        self.panel_y = 330
        self.panel_w = 920

    @property
    def right(self):
        return self.x + self.col_w


def make_bg(band=DEFAULT_BAND):
    """The card ground: red-black with a soft glow behind the upper text, darkening
    toward the band's bottom edge. The channel mark is not part of it: the ground is
    what the camera resamples, so anything drawn into it would creep with the push.
    The mark is its own layer, at fixed pixels (see mark())."""
    h, w = band, WIDTH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.42, h * 0.42
    r = np.sqrt(((xx - cx) / (w * 0.95)) ** 2 + ((yy - cy) / (h * 0.95)) ** 2)
    glow = np.clip(1.0 - r, 0, 1) ** 2.1
    base = np.zeros((h, w, 3), np.float32)
    base[:] = INK
    top = np.array((58, 16, 18), np.float32)
    img = base + (top - base) * glow[..., None]
    # main 2026-12-18: 0.45 -> 0.62, so the face emerges from dark instead of butting
    # against the card ground at the band line. No hairline, no divider.
    v = np.clip((yy - h * 0.45) / (h * 0.55), 0, 1)[..., None]
    img = img * (1 - 0.62 * v)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), 'RGB').convert('RGBA')


def mark(scale=0.6, alpha=140):
    """The channel mark as a layer of its own: (image, x, y) at fixed pixels, so it
    sits in the same corner on every card instead of riding the camera push."""
    layout = Layout()
    logo = Image.open(LOGO).convert('RGBA')
    lw = max(1, int(round(layout.logo_w * scale)))
    lh = max(1, int(round(logo.height * lw / float(logo.width))))
    logo = logo.resize((lw, lh), Image.LANCZOS)
    if alpha < 255:
        logo.putalpha(logo.getchannel('A').point(lambda v: int(v * alpha / 255.0)))
    return logo, layout.logo_x, layout.logo_y


def scrim(alpha=150):
    """A full-frame veil of ink for a full-bleed card: darker where the type sits,
    lighter toward the bottom, and reaching every edge so there is no step anywhere
    in the frame."""
    h, w = HEIGHT, WIDTH
    yy = np.mgrid[0:h, 0:w][0].astype(np.float32) / float(h)
    top = float(alpha) + 40.0
    bottom = max(0.0, float(alpha) - 30.0)
    a = top + (bottom - top) * yy
    img = Image.new('RGBA', (w, h), INK + (0,))
    img.putalpha(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'L'))
    return img


def text_img(lines, align='left', width=856):
    """lines = [(text, size, weight, colour, gap_before)] -> RGBA of exactly `width`,
    with an 8 px pad inside it, so the caller's column maths is the frame's."""
    pad = 8
    metrics = []
    for text, size, weight, colour, gap in lines:
        f = fnt(size, weight)
        asc, desc = f.getmetrics()
        metrics.append((text, size, f, colour, gap, int((asc + desc) * 1.06)))
    total = sum(m[5] + m[4] for m in metrics)
    img = Image.new('RGBA', (width, max(total, 10) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = pad
    inner = width - 2 * pad
    for text, size, f, colour, gap, lh in metrics:
        y += gap
        tw = d.textlength(text, font=f)
        x = pad if align == 'left' else pad + (inner - tw) / 2
        d.text((x, y), text, font=f, fill=colour)
        y += lh
    return img


def wrap(text, size, weight='xb', width=856):
    f = fnt(size, weight)
    out, cur = [], ''
    for word in text.split():
        trial = (cur + ' ' + word).strip()
        if f.getlength(trial) <= width or not cur:
            cur = trial
        else:
            out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out


def fit(text, sizes, weight='xb', width=856, maxlines=4):
    for size in sizes:
        lines = wrap(text, size, weight, width)
        if len(lines) <= maxlines:
            return size, lines
    return sizes[-1], wrap(text, sizes[-1], weight, width)


def para(text, size, colour, weight='xb', width=856, gap=0, align='left'):
    return [(line, size, weight, colour, gap if i == 0 else 0)
            for i, line in enumerate(wrap(text, size, weight, width))]


def red_bg(band=DEFAULT_BAND):
    """The full-red ground for the struck card. Deep red rather than bright: cream
    type on the bright panel measured 4.9:1, the weakest read in the reel, and this
    pair measures 7.5:1."""
    h, w = band, WIDTH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.36
    r = np.sqrt(((xx - cx) / (w * 1.0)) ** 2 + ((yy - cy) / (h * 0.95)) ** 2)
    glow = np.clip(1.0 - r, 0, 1) ** 1.6
    base = np.zeros((h, w, 3), np.float32)
    # main 2026-12-18: one red family. DEEP is this ground and nothing else.
    base[:] = tuple(int(c * 0.5) for c in DEEP)
    top = np.array(DEEP, np.float32)
    img = base + (top - base) * glow[..., None]
    v = np.clip((yy - h * 0.40) / (h * 0.60), 0, 1)[..., None]
    img = img * (1 - 0.30 * v)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), 'RGB').convert('RGBA')
