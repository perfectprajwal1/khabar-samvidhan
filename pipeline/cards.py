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
RED = (215, 20, 30)
HOT = (240, 48, 58)
DEEP = (158, 12, 20)
DIM = (243, 237, 227, 158)
FAINT = (243, 237, 227, 97)
INK = (9, 6, 7)

FONTS = {
    'xb': os.path.join(ASSETS, 'fonts', 'Mukta-ExtraBold.ttf'),
    'b': os.path.join(ASSETS, 'fonts', 'Mukta-Bold.ttf'),
    'sb': os.path.join(ASSETS, 'fonts', 'Mukta-SemiBold.ttf'),
}
LOGO = os.path.join(ASSETS, 'logo.png')

TONES = {'paper': PAPER, 'dim': DIM, 'faint': FAINT, 'red': RED}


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


def make_bg(band=DEFAULT_BAND, logo_scale=1.0, logo_alpha=255):
    """The card ground: red-black with a soft glow behind the upper text, darkening
    toward the band's bottom edge, with the channel mark in the corner."""
    h, w = band, WIDTH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.42, h * 0.42
    r = np.sqrt(((xx - cx) / (w * 0.95)) ** 2 + ((yy - cy) / (h * 0.95)) ** 2)
    glow = np.clip(1.0 - r, 0, 1) ** 2.1
    base = np.zeros((h, w, 3), np.float32)
    base[:] = INK
    top = np.array((58, 16, 18), np.float32)
    img = base + (top - base) * glow[..., None]
    v = np.clip((yy - h * 0.45) / (h * 0.55), 0, 1)[..., None]
    img = img * (1 - 0.45 * v)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), 'RGB').convert('RGBA')
    logo = Image.open(LOGO).convert('RGBA')
    lw = int(132 * logo_scale)
    lh = int(logo.height * lw / logo.width)
    logo = logo.resize((lw, lh), Image.LANCZOS)
    if logo_alpha < 255:
        logo.putalpha(logo.getchannel('A').point(lambda v: int(v * logo_alpha / 255.0)))
    im.alpha_composite(logo, (84, 88))
    return im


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
    """lines = [(text, size, weight, colour, gap_before)] -> tightly cropped RGBA."""
    pad = 8
    metrics = []
    for text, size, weight, colour, gap in lines:
        f = fnt(size, weight)
        asc, desc = f.getmetrics()
        metrics.append((text, size, f, colour, gap, int((asc + desc) * 1.06)))
    total = sum(m[5] + m[4] for m in metrics)
    img = Image.new('RGBA', (width + 2 * pad, max(total, 10) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = pad
    for text, size, f, colour, gap, lh in metrics:
        y += gap
        tw = d.textlength(text, font=f)
        x = pad if align == 'left' else pad + (width - tw) / 2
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


def panel(w, h, r=28, fill=(255, 255, 255, 16), ring=(243, 237, 227, 46)):
    p = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=fill, outline=ring, width=2)
    return p


def pill(text, size=46, pad=(34, 20), fg=PAPER, bg=(255, 255, 255, 18),
         ring=(243, 237, 227, 52), weight='b'):
    f = fnt(size, weight)
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    w = int(tw) + 2 * pad[0]
    h = int(asc + desc) + 2 * pad[1]
    p = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=bg, outline=ring, width=2)
    d.text((pad[0], pad[1]), text, font=f, fill=fg)
    return p


def chip(text, size=52, pad=(30, 14), bg=RED, fg=PAPER, weight='xb'):
    f = fnt(size, weight)
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    w = int(tw) + 2 * pad[0]
    h = int(asc + desc) + 2 * pad[1]
    p = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=14, fill=bg, outline=(255, 120, 120, 90), width=2)
    d.text((pad[0], pad[1]), text, font=f, fill=fg)
    return p


def chip_rot(text, size=78, angle=-7, pad=None, bg=RED, fg=PAPER, glow=44, glowc=(230, 20, 32)):
    """The article chip: a red label, lit from behind, sitting at an angle."""
    if pad is None:
        pad = (int(size * 0.52), int(size * 0.30))
    f = fnt(size, 'xb')
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    w = int(tw) + 2 * pad[0]
    h = int(asc + desc) + 2 * pad[1]
    c = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=16, fill=bg)
    d.text((pad[0], pad[1] - 6), text, font=f, fill=fg)
    m = Image.new('L', (w + 2 * glow, h + 2 * glow), 0)
    m.paste(c.getchannel('A'), (glow, glow))
    m = m.filter(ImageFilter.GaussianBlur(glow * 0.55))
    g = Image.new('RGBA', m.size, glowc + (255,))
    g.putalpha(m.point(lambda v: int(v * 0.9)))
    out = Image.new('RGBA', (w + 2 * glow, h + 2 * glow), (0, 0, 0, 0))
    out.alpha_composite(g, (0, 0))
    out.alpha_composite(c, (glow, glow))
    return out.rotate(angle, expand=True, resample=Image.BICUBIC)


def chip_fit(text, maxw, angle=-8, start=96, **kw):
    for size in range(start, 40, -2):
        c = chip_rot(text, size, angle, **kw)
        if c.width <= maxw:
            return c
    return chip_rot(text, 40, angle, **kw)


def sizefor(text, target, weight='xb'):
    """The size at which `text` is exactly `target` wide. Every line of a card fills
    its column this way, which is what gives the cards their edge-to-edge look."""
    f = fnt(100, weight)
    width = f.getlength(text)
    size = max(10, int(100 * target / width))
    while fnt(size, weight).getlength(text) > target and size > 10:
        size -= 1
    return size


def fitimg(text, target, colour=PAPER, weight='xb', pad=10):
    size = sizefor(text, target, weight)
    f = fnt(size, weight)
    asc, desc = f.getmetrics()
    tw = f.getlength(text)
    img = Image.new('RGBA', (int(tw) + 2 * pad, int(asc + desc) + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((pad, pad), text, font=f, fill=colour)
    return img, size


def wash(band=DEFAULT_BAND, alpha=150):
    """A red wash laid over the whole band, for the card where the reel turns."""
    h, w = band, WIDTH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.42
    r = np.sqrt(((xx - cx) / (w * 1.05)) ** 2 + ((yy - cy) / (h * 0.95)) ** 2)
    glow = np.clip(1.0 - r, 0, 1) ** 1.5
    base = np.zeros((h, w, 3), np.float32)
    base[:] = (96, 8, 16)
    top = np.array((198, 20, 30), np.float32)
    img = np.clip(base + (top - base) * glow[..., None], 0, 255).astype(np.uint8)
    out = Image.fromarray(img, 'RGB').convert('RGBA')
    out.putalpha(alpha)
    return out


def red_bg(band=DEFAULT_BAND):
    """The full-red ground for the fee card."""
    h, w = band, WIDTH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.36
    r = np.sqrt(((xx - cx) / (w * 1.0)) ** 2 + ((yy - cy) / (h * 0.95)) ** 2)
    glow = np.clip(1.0 - r, 0, 1) ** 1.6
    base = np.zeros((h, w, 3), np.float32)
    base[:] = (150, 10, 20)
    top = np.array((224, 22, 32), np.float32)
    img = base + (top - base) * glow[..., None]
    v = np.clip((yy - h * 0.40) / (h * 0.60), 0, 1)[..., None]
    img = img * (1 - 0.34 * v)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), 'RGB').convert('RGBA')
    logo = Image.open(LOGO).convert('RGBA')
    lw = 132
    lh = int(logo.height * lw / logo.width)
    im.alpha_composite(logo.resize((lw, lh), Image.LANCZOS), (84, 88))
    return im
