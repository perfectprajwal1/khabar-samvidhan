# -*- coding: utf-8 -*-
"""Drawn objects: the thing a card names, drawn stroke by stroke.

pk 2026-12-18 via main ("you make changes in km sambhdidhan", "this style in km
sambhidhan"): the object layer he approved on the dhara 36 reel, ported to this
pipeline. A sack whose last grains drop, a coin with रु, a plate, a bowl of rice, a
shield, a speech bubble, the article's seal, a house and a cracked house.

The pen is the one he approved: paper-white strokes, one red accent, every shape drawn
along its own path so it appears as if it is being drawn, and every shape landing on
the word that carries it.

This module only draws. It does not choose: pipeline/drawn_objects.py picks the object
and the time from the card's own words, and compose.py puts the frames on the card as
one layer whose images are the reveal.

Geometry is in a 900 x 350 design box (the same box the approved reel used), rendered
supersampled and downscaled, so a stroke edge is smooth at phone size.
"""
import math

from PIL import Image, ImageDraw

from .cards import PAPER, RED, fnt

SS = 3                     # supersample factor before the downscale
STROKE = 11                # the pen's width, design pixels
DESIGN = (900, 350)


# ---- geometry helpers ------------------------------------------------------
def bez(p0, p1, p2, p3, n=26):
    out = []
    for i in range(n + 1):
        u = i / float(n)
        a = (1 - u) ** 3
        b = 3 * (1 - u) ** 2 * u
        c = 3 * (1 - u) * u ** 2
        d = u ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def quad(p0, p1, p2, n=26):
    out = []
    for i in range(n + 1):
        u = i / float(n)
        a, b, c = (1 - u) ** 2, 2 * (1 - u) * u, u ** 2
        out.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))
    return out


def ellipse_pts(cx, cy, rx, ry, n=72):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n))
            for i in range(n + 1)]


def rot(pts, cx, cy, deg):
    """Rotate a polyline about a point. Used where a shape only reads at an angle (a gavel)."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca) for x, y in pts]


def rect(x0, y0, x1, y1, closed=True):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return pts + [pts[0]] if closed else pts


def stroke(pts, w=STROKE, c=PAPER, at=0.0, dur=0.55, fill=None, fill_a=0):
    return {'pts': list(pts), 'w': w, 'c': c, 'at': at, 'dur': dur, 'fill': fill,
            'fill_a': fill_a}


def label(text, size, x, y, c=PAPER, at=0.7, dur=0.3):
    return {'t': text, 'size': size, 'x': x, 'y': y, 'c': c, 'at': at, 'dur': dur}


# ---- the objects -----------------------------------------------------------
def sack():
    """A rice sack, then its last grains falling out."""
    body = (bez((380, 140), (350, 210), (358, 278), (410, 302))
            + bez((410, 302), (470, 328), (560, 328), (620, 302))
            + bez((620, 302), (672, 278), (680, 210), (650, 140)))
    out = [stroke(body, at=0.0, dur=0.40, fill=PAPER, fill_a=26),
           stroke([(380, 140), (414, 92), (586, 92), (650, 140)], at=0.26, dur=0.16),
           stroke([(426, 112), (574, 112)], at=0.36, dur=0.10),
           stroke([(500, 92), (500, 60)], at=0.40, dur=0.08),
           stroke([(478, 66), (500, 60), (522, 66)], at=0.40, dur=0.08)]
    for i, (x, y) in enumerate([(692, 244), (720, 286), (744, 324)]):
        out.append(stroke(ellipse_pts(x, y, 15, 10, 24), w=2, c=PAPER, at=0.66 + 0.08 * i,
                          dur=0.10, fill=PAPER, fill_a=255))
    return out, []


def coin():
    """The money a card is about: a coin with the rupee mark."""
    return ([stroke(ellipse_pts(450, 180, 96, 96), at=0.0, dur=0.42),
             stroke(ellipse_pts(450, 180, 72, 72), w=8, at=0.22, dur=0.30)],
            [label('रु', 96, 450, 214, RED, at=0.52)])


def plate():
    """The serving moment: a plate with rice on it and the red near lip."""
    return ([stroke(ellipse_pts(450, 214, 190, 46), at=0.0, dur=0.40),
             stroke(ellipse_pts(450, 214, 140, 30), w=8, at=0.24, dur=0.28),
             stroke(quad((322, 200), (450, 132), (578, 200)), at=0.40, dur=0.30),
             stroke(quad((260, 214), (450, 252), (640, 214)), c=RED, at=0.56, dur=0.28)],
            [])


def bowl():
    """The approved bowl: heaped rice, a red lip."""
    body = (bez((300, 180), (312, 268), (380, 306), (450, 306))
            + bez((450, 306), (520, 306), (588, 268), (600, 180)))
    return ([stroke(body, at=0.0, dur=0.40, fill=PAPER, fill_a=26),
             stroke(quad((322, 176), (450, 100), (578, 176)), at=0.24, dur=0.32),
             stroke(quad((300, 180), (450, 216), (600, 180)), c=RED, at=0.50, dur=0.28)],
            [])


def shield():
    """Protection, for a line that says the right keeps you alive."""
    pts = ([(450, 96), (566, 134)]
           + bez((566, 134), (566, 234), (522, 292), (450, 322))
           + bez((450, 322), (378, 292), (334, 234), (334, 134))
           + [(450, 96)])
    return ([stroke(pts, w=14, at=0.0, dur=0.50, fill=RED, fill_a=40)], [])


def bubble():
    """'Say it': a speech bubble, drawn on the word that tells you to speak."""
    pts = ([(330, 120), (570, 120)]
           + bez((570, 120), (594, 120), (610, 136), (610, 160))
           + [(610, 230)]
           + bez((610, 230), (610, 254), (594, 270), (570, 270))
           + [(420, 270), (360, 310), (368, 270), (330, 270)]
           + bez((330, 270), (306, 270), (290, 254), (290, 230))
           + [(290, 160)]
           + bez((290, 160), (290, 136), (306, 120), (330, 120)))
    out = [stroke(pts, at=0.0, dur=0.56)]
    for x in (390, 450, 510):
        out.append(stroke(ellipse_pts(x, 196, 12, 12, 20), w=2, c=RED, at=0.52, dur=0.12,
                          fill=RED, fill_a=255))
    return out, []


def seal(num=None):
    """The article's own seal: the number that carries the right.

    The number is the story's, not the library's. It was drawn as ३६ because dhara 36 was
    the only reel; on dhara 31 that seal said the wrong article over the type - a cold run
    caught it (main 2026-12-18). A seal with no number passed in keeps ३६ so an old build
    of dhara 36 renders exactly as it did.
    """
    return ([stroke(ellipse_pts(450, 180, 104, 104), w=13, c=RED, at=0.0, dur=0.42),
             stroke(ellipse_pts(450, 180, 80, 80), w=7, c=RED, at=0.22, dur=0.28)],
            [label(num or '३६', 96, 450, 212, PAPER, at=0.48)])


def house():
    """A two-storey stone-and-wood house."""
    return ([stroke([(300, 152), (450, 62), (600, 152)], at=0.0, dur=0.30),
             stroke([(322, 152), (322, 300), (578, 300), (578, 152)], at=0.24, dur=0.34),
             stroke([(322, 226), (578, 226)], w=8, at=0.44, dur=0.16),
             stroke([(424, 300), (424, 246), (476, 246), (476, 300)], w=8, at=0.50, dur=0.14),
             stroke([(352, 180), (392, 180), (392, 214), (352, 214), (352, 180)], w=8,
                    at=0.56, dur=0.14),
             stroke([(508, 180), (548, 180), (548, 214), (508, 214), (508, 180)], w=8,
                    at=0.60, dur=0.14)],
            [])


def quake():
    """The earthquake, as what it did to the houses the card is about: the house, cracked."""
    return ([stroke([(300, 152), (450, 62), (600, 152)], at=0.0, dur=0.28),
             stroke([(322, 152), (322, 300), (578, 300), (578, 152)], at=0.20, dur=0.30),
             stroke([(470, 62), (438, 128), (486, 168), (446, 218), (488, 260), (452, 300)],
                    w=13, c=RED, at=0.44, dur=0.36)],
            [])


KINDS = {}   # filled at the end of this module from NAMES



# ---- rendering -------------------------------------------------------------
def _bbox(strokes, labels):
    xs, ys = [], []
    for s in strokes:
        for x, y in s['pts']:
            xs.append(x)
            ys.append(y)
    for t in labels:
        xs.extend([t['x'] - t['size'], t['x'] + t['size']])
        ys.extend([t['y'] - t['size'], t['y'] + t['size']])
    pad = 14
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def _progress(t, at, dur):
    if dur <= 0:
        return 1.0 if t >= at else 0.0
    return max(0.0, min(1.0, (t - at) / dur))


def _partial(draw, pts, p, w, colour):
    """The first p of the path, with round caps: the stroke drawing itself."""
    if p <= 0 or len(pts) < 2:
        return
    segs = [(a, b) for a, b in zip(pts, pts[1:])]
    lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs]
    total = sum(lengths)
    if total <= 0:
        return
    target = total * p
    out, acc = [pts[0]], 0.0
    for (a, b), seg in zip(segs, lengths):
        if acc + seg >= target:
            k = (target - acc) / seg if seg else 0.0
            out.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
            break
        out.append(b)
        acc += seg
    if len(out) >= 2:
        draw.line(out, fill=colour, width=int(round(w)), joint='curve')
    r = w / 2.0
    for q in (out[0], out[-1]):
        draw.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=colour)


# The objects that carry text, and so need the story's own value passed in.
TEXT_KINDS = ('seal',)


def sequence(kind, scale=0.62, frames=26, num=None):
    """The reveal as a list of RGBA images, one per frame, plus their size.

    The list is what a motion.Layer with mode='count' consumes: it steps one image per
    frame and holds the last one, so the object draws itself and then stays. `num` is the
    article number a text-bearing object draws; the others ignore it.
    """
    if kind in TEXT_KINDS and num:
        strokes, labels = KINDS[kind](num=num)
    else:
        strokes, labels = KINDS[kind]()
    x0, y0, x1, y1 = _bbox(strokes, labels)
    bw, bh = x1 - x0, y1 - y0
    bigs = []
    for i in range(max(1, frames)):
        t = i / float(max(1, frames - 1))
        big = Image.new('RGBA', (int(round(bw * SS)), int(round(bh * SS))), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        for s in strokes:
            p = _progress(t, s['at'], s['dur'])
            pts = [((x - x0) * SS, (y - y0) * SS) for x, y in s['pts']]
            if s.get('fill') and p >= 0.999:
                d.polygon(pts, fill=s['fill'][:3] + (s['fill_a'],))
            _partial(d, pts, p, s['w'] * SS, s['c'])
        for tx in labels:
            p = _progress(t, tx['at'], tx['dur'])
            if p <= 0:
                continue
            f = fnt(int(tx['size'] * SS), 'xb')
            w = f.getlength(tx['t'])
            asc, desc = f.getmetrics()
            d.text((((tx['x'] - x0) * SS) - w / 2.0, ((tx['y'] - y0) * SS) - asc),
                   tx['t'], font=f, fill=tx['c'][:3] + (int(255 * p),))
        bigs.append(big)
    # The frames are cut to their own ink, not to the design box. The design box has slack
    # around the shape - the pen's margin, the stroke's overshoot - and a layer placed at
    # x=80 lands its *image* there, so every pixel of that slack becomes a visible indent
    # on the card. main 2026-12-18: pk saw the shield floating off the margin ("you moved
    # this animation on the center") and the fix is here, not in the placement. The union
    # of every frame's ink is the crop, not the last frame's alone, so the shape cannot
    # shift under itself while it draws.
    ink = None
    for big in bigs:
        box = big.getbbox()
        if not box:
            continue
        ink = box if ink is None else (min(ink[0], box[0]), min(ink[1], box[1]),
                                       max(ink[2], box[2]), max(ink[3], box[3]))
    if ink is None:
        ink = (0, 0, bigs[0].width, bigs[0].height)
    cw, ch = ink[2] - ink[0], ink[3] - ink[1]
    out_w, out_h = max(1, int(round(cw / float(SS) * scale))), \
                    max(1, int(round(ch / float(SS) * scale)))
    images = [big.crop(ink).resize((out_w, out_h), Image.LANCZOS) for big in bigs]
    return images, out_w, out_h


# ---- batch 2: the objects pk asked for --------------------------------------
def sack():
    """A rice sack: a tall soft body, a gathered neck, a tied top, grains spilling from it.

    main 2026-12-18: the first sack read as a pot with a lid and a handle at card size, so the
    body is taller than it is wide, the neck is gathered rather than squared, and the grains
    leave the open neck instead of dropping past a closed body.
    """
    body = (bez((372, 186), (330, 250), (334, 318), (392, 338))
            + bez((392, 338), (430, 348), (470, 348), (508, 338))
            + bez((508, 338), (566, 318), (570, 250), (528, 186)))
    out = [stroke(body, at=0.0, dur=0.40, fill=PAPER, fill_a=24),
           # the gathered neck: two short curves pulling in to the tie
           stroke(bez((372, 186), (392, 150), (420, 132), (450, 132)), at=0.24, dur=0.14),
           stroke(bez((528, 186), (508, 150), (480, 132), (450, 132)), at=0.24, dur=0.14),
           # the tie band and its knot
           stroke([(408, 140), (492, 140)], at=0.34, dur=0.10),
           stroke([(450, 140), (450, 120)], at=0.38, dur=0.06),
           stroke([(430, 126), (450, 118), (470, 126)], at=0.38, dur=0.06),
           # the folded top, open
           stroke(bez((410, 120), (418, 96), (440, 84), (462, 88)), at=0.42, dur=0.10)]
    for i, (x, y) in enumerate([(556, 214), (582, 254), (600, 296)]):
        out.append(stroke(ellipse_pts(x, y, 14, 10, 24), w=2, c=PAPER, at=0.66 + 0.08 * i,
                          dur=0.10, fill=PAPER, fill_a=255))
    return out, []


def shield():
    """Protection, lying wide: the slot under a type block is wide and shallow, so the shield is too."""
    pts = ([(300, 118), (600, 118)]
           + bez((600, 118), (600, 236), (534, 296), (450, 322))
           + bez((450, 322), (366, 296), (300, 236), (300, 118)))
    return ([stroke(pts, w=14, at=0.0, dur=0.50, fill=RED, fill_a=40)], [])


def bubble():
    """'Say it': a broad speech bubble, because the slot is wide and shallow."""
    pts = ([(300, 132), (600, 132)]
           + bez((600, 132), (624, 132), (640, 148), (640, 172))
           + [(640, 226)]
           + bez((640, 226), (640, 250), (624, 266), (600, 266))
           + [(420, 266), (352, 306), (368, 266), (300, 266)]
           + bez((300, 266), (276, 266), (260, 250), (260, 226))
           + [(260, 172)]
           + bez((260, 172), (260, 148), (276, 132), (300, 132)))
    out = [stroke(pts, at=0.0, dur=0.56)]
    for x in (400, 450, 500):
        out.append(stroke(ellipse_pts(x, 196, 11, 11, 20), w=2, c=RED, at=0.52, dur=0.12,
                          fill=RED, fill_a=255))
    return out, []


def gavel():
    """A court's gavel: a block head on a handle, with the strike under it."""
    head = rot(rect(330, 108, 470, 186), 400, 147, -18)
    return ([stroke(head, w=13, at=0.0, dur=0.34, fill=PAPER, fill_a=28),
             stroke(rot([(470, 147), (610, 147)], 400, 147, -18), w=13, at=0.26, dur=0.20),
             stroke([(316, 250), (470, 250)], w=10, at=0.52, dur=0.18),
             stroke([(316, 274), (400, 274)], w=10, at=0.60, dur=0.14)],
            [])


def cuffs():
    """Handcuffs: two rings and the link, for an arrest or a charge."""
    return ([stroke(ellipse_pts(370, 200, 58, 58), w=12, at=0.0, dur=0.30),
             stroke(ellipse_pts(530, 200, 58, 58), w=12, at=0.22, dur=0.30),
             stroke([(428, 200), (472, 200)], w=12, at=0.44, dur=0.12)],
            [])


def bars():
    """A barred window: custody."""
    out = [stroke([(320, 120), (320, 300)], w=11, at=0.0, dur=0.16)]
    for i, x in enumerate((376, 432, 488, 544, 600)):
        out.append(stroke([(x, 120), (x, 300)], w=11, at=0.10 + 0.06 * i, dur=0.16))
    out.append(stroke([(300, 120), (620, 120)], w=11, at=0.44, dur=0.14))
    out.append(stroke([(300, 300), (620, 300)], w=11, at=0.52, dur=0.14))
    return out, []


def note():
    """A banknote: money that moves, as against the coin that sits."""
    return ([stroke(rect(300, 140, 600, 268), w=12, at=0.0, dur=0.36),
             stroke(ellipse_pts(450, 204, 40, 40), w=10, at=0.24, dur=0.24),
             stroke([(330, 204), (372, 204)], w=9, at=0.40, dur=0.10),
             stroke([(528, 204), (570, 204)], w=9, at=0.44, dur=0.10)],
            [])


NAMES = ['sack', 'coin', 'plate', 'bowl', 'shield', 'bubble', 'seal', 'house', 'quake',
         'gavel', 'cuffs', 'bars', 'note']



def key():
    """A key: property, a door that opens."""
    return ([stroke(ellipse_pts(360, 190, 52, 52), w=12, at=0.0, dur=0.30),
             stroke([(412, 190), (600, 190)], w=12, at=0.22, dur=0.24),
             stroke([(540, 190), (540, 240)], w=12, at=0.42, dur=0.12),
             stroke([(588, 190), (588, 232)], w=12, at=0.48, dur=0.12)],
            [])


def plot():
    """A plot of land: a boundary with its posts, for land and property."""
    out = [stroke(rect(300, 140, 600, 286), w=12, at=0.0, dur=0.40)]
    for i, (x, y) in enumerate(((300, 140), (600, 140), (600, 286), (300, 286))):
        out.append(stroke([(x, y), (x, y - 26)], w=10, at=0.34 + 0.05 * i, dur=0.08))
    out.append(stroke([(380, 213), (520, 213)], w=9, at=0.56, dur=0.14))
    return out, []


def wheat():
    """A grain spike: agriculture, and food before it is a plate."""
    out = [stroke([(450, 320), (450, 120)], w=11, at=0.0, dur=0.30)]
    for i, y in enumerate((150, 190, 230, 270)):
        out.append(stroke([(450, y), (492, y - 26)], w=9, at=0.18 + 0.07 * i, dur=0.10))
        out.append(stroke([(450, y), (408, y - 26)], w=9, at=0.22 + 0.07 * i, dur=0.10))
    return out, []


def tap():
    """A water tap with a drop under it."""
    return ([stroke([(360, 130), (360, 250)], w=12, at=0.0, dur=0.24),
             stroke([(360, 130), (520, 130)], w=12, at=0.16, dur=0.18),
             stroke([(520, 130), (520, 186)], w=12, at=0.28, dur=0.14),
             stroke([(360, 96), (360, 130)], w=14, at=0.34, dur=0.08),
             stroke([(430, 96), (490, 96)], w=10, at=0.38, dur=0.10),
             stroke(quad((520, 206), (500, 240), (520, 250)) + quad((520, 250), (540, 240), (520, 206)),
                    w=10, at=0.52, dur=0.16)],
            [])


def drop():
    """A single drop, and the ring where it lands."""
    return ([stroke(bez((450, 110), (500, 180), (516, 214), (450, 240))
                    + bez((450, 240), (384, 214), (400, 180), (450, 110)), w=13, at=0.0, dur=0.40),
             stroke(quad((330, 292), (450, 268), (570, 292)), w=10, at=0.42, dur=0.22)],
            [])


def bulb():
    """A lit bulb: power, and an idea."""
    return ([stroke(ellipse_pts(450, 168, 84, 84), w=13, at=0.0, dur=0.36),
             stroke([(414, 250), (414, 286)], w=11, at=0.30, dur=0.10),
             stroke([(486, 250), (486, 286)], w=11, at=0.34, dur=0.10),
             stroke([(414, 286), (486, 286)], w=11, at=0.40, dur=0.08),
             stroke([(450, 60), (450, 34)], w=9, at=0.46, dur=0.08),
             stroke([(348, 96), (330, 78)], w=9, at=0.50, dur=0.08),
             stroke([(552, 96), (570, 78)], w=9, at=0.54, dur=0.08)],
            [])


NAMES = NAMES + ['key', 'plot', 'wheat', 'tap', 'drop', 'bulb']



def bolt():
    """A lightning bolt: electricity, and a cut."""
    pts = [(474, 96), (382, 206), (444, 206), (416, 300), (520, 178), (456, 178), (492, 96),
           (474, 96)]
    return ([stroke(pts, w=12, c=RED, at=0.0, dur=0.46, fill=RED, fill_a=46)], [])


def plug():
    """A plug and its cord: power into a house."""
    return ([stroke(rect(370, 120, 530, 232), w=12, at=0.0, dur=0.34),
             stroke([(412, 120), (412, 88)], w=12, at=0.28, dur=0.10),
             stroke([(488, 120), (488, 88)], w=12, at=0.34, dur=0.10),
             stroke(bez((450, 232), (450, 286), (520, 286), (560, 258)), w=11, at=0.44, dur=0.24)],
            [])


def meter():
    """An electricity meter: the box that says what you used."""
    return ([stroke(rect(330, 110, 570, 290), w=12, at=0.0, dur=0.36),
             stroke(ellipse_pts(450, 180, 62, 52), w=10, at=0.26, dur=0.24),
             stroke([(450, 180), (486, 150)], w=9, c=RED, at=0.48, dur=0.12),
             stroke([(370, 258), (530, 258)], w=9, at=0.56, dur=0.12)],
            [])


def road():
    """A road with its centre line: roads, and the way to somewhere."""
    out = [stroke([(240, 300), (330, 120)], w=12, at=0.0, dur=0.20),
           stroke([(660, 300), (570, 120)], w=12, at=0.10, dur=0.20)]
    for i, (x, y) in enumerate(((340, 250), (356, 200), (372, 150))):
        out.append(stroke([(x, y), (x + 14, y - 30)], w=9, at=0.30 + 0.07 * i, dur=0.10))
        out.append(stroke([(560 - (x - 340), y), (546 - (x - 340), y - 30)], w=9,
                          at=0.30 + 0.07 * i, dur=0.10))
    return out, []


def bus():
    """A bus: public transport, and the trip nobody can afford."""
    return ([stroke(rect(300, 130, 600, 274), w=12, at=0.0, dur=0.34),
             stroke(rect(330, 156, 570, 216), w=9, at=0.26, dur=0.20),
             stroke(ellipse_pts(368, 292, 26, 26), w=10, at=0.46, dur=0.12),
             stroke(ellipse_pts(532, 292, 26, 26), w=10, at=0.52, dur=0.12)],
            [])


def bridge():
    """A bridge: the infrastructure a place is waiting for."""
    return ([stroke([(250, 150), (650, 150)], w=12, at=0.0, dur=0.30),
             stroke(quad((250, 150), (450, 300), (650, 150)), w=12, at=0.24, dur=0.34),
             stroke([(300, 150), (300, 218)], w=10, at=0.44, dur=0.10),
             stroke([(600, 150), (600, 218)], w=10, at=0.50, dur=0.10)],
            [])


NAMES = NAMES + ['bolt', 'plug', 'meter', 'road', 'bus', 'bridge']



def book():
    """A book: education, and the law as a text."""
    return ([stroke([(300, 140), (300, 286), (600, 286), (600, 140)], w=12, at=0.0, dur=0.34),
             stroke([(372, 140), (372, 286)], w=10, at=0.26, dur=0.14),
             stroke([(404, 180), (556, 180)], w=9, at=0.42, dur=0.12),
             stroke([(404, 216), (556, 216)], w=9, at=0.48, dur=0.12)],
            [])


def pencil():
    """A pencil: school, and a thing written down."""
    return ([stroke([(320, 260), (560, 100)], w=13, at=0.0, dur=0.34),
             stroke([(300, 300), (320, 260)], w=13, at=0.26, dur=0.10),
             stroke([(520, 84), (582, 126)], w=13, at=0.34, dur=0.10)],
            [])


def gradcap():
    """A mortarboard: a level of education finished."""
    return ([stroke([(300, 170), (450, 110), (600, 170), (450, 230), (300, 170)], w=12,
                    at=0.0, dur=0.38, fill=PAPER, fill_a=26),
             stroke([(600, 170), (600, 260)], w=10, at=0.36, dur=0.12),
             stroke([(600, 260), (600, 286)], w=14, at=0.46, dur=0.08)],
            [])


def cross():
    """A medical cross: health, and a hospital."""
    pts = [(414, 110), (486, 110), (486, 178), (554, 178), (554, 250), (486, 250), (486, 318),
           (414, 318), (414, 250), (346, 250), (346, 178), (414, 178), (414, 110)]
    return ([stroke(pts, w=12, c=RED, at=0.0, dur=0.48, fill=RED, fill_a=60)], [])


def pill():
    """A capsule: medicine, and a bill for it."""
    body = rot(rect(352, 168, 548, 244), 450, 206, -30)
    return ([stroke(body, w=13, at=0.0, dur=0.40, fill=PAPER, fill_a=26),
             stroke(rot([(450, 168), (450, 244)], 450, 206, -30), w=10, at=0.30, dur=0.14)],
            [])


def syringe():
    """A syringe: a shot, and what a clinic charges for it."""
    return ([stroke([(330, 220), (520, 220)], w=14, at=0.0, dur=0.30),
             stroke([(520, 220), (600, 220)], w=7, at=0.24, dur=0.14),
             stroke([(330, 220), (300, 220)], w=12, at=0.30, dur=0.08),
             stroke([(370, 220), (370, 176)], w=10, at=0.36, dur=0.10),
             stroke([(330, 160), (330, 280)], w=10, at=0.40, dur=0.10)],
            [])


NAMES = NAMES + ['book', 'pencil', 'gradcap', 'cross', 'pill', 'syringe']



# ---- revised after looking at the first contact sheet ------------------------
def wheat():
    """Three grain spikes, not one: a single stem was too thin to read at card size."""
    out = [stroke([(280, 320), (620, 320)], w=9, at=0.0, dur=0.18)]
    for i, x in enumerate((370, 450, 530)):
        out.append(stroke([(x, 316), (x, 120)], w=11, at=0.10 + 0.05 * i, dur=0.24))
        for k, y in enumerate((150, 190, 230, 270)):
            out.append(stroke([(x, y), (x + 40, y - 24)], w=9, at=0.30 + 0.05 * k, dur=0.08))
            out.append(stroke([(x, y), (x - 40, y - 24)], w=9, at=0.32 + 0.05 * k, dur=0.08))
    return out, []


def tap():
    """A tap on its wall plate, with the drop: the plate gives it something to hang on."""
    return ([stroke([(320, 110), (320, 286)], w=12, at=0.0, dur=0.26),
             stroke([(320, 150), (500, 150)], w=13, at=0.18, dur=0.20),
             stroke([(500, 150), (500, 210)], w=13, at=0.30, dur=0.12),
             stroke([(372, 150), (372, 110)], w=12, at=0.36, dur=0.08),
             stroke([(348, 96), (452, 96)], w=11, at=0.40, dur=0.10),
             stroke(quad((500, 232), (478, 266), (500, 276)) + quad((500, 276), (522, 266), (500, 232)),
                    w=10, at=0.54, dur=0.16)],
            [])


def plug():
    """A plug with its cord, drawn large enough to read."""
    return ([stroke(rect(360, 130, 540, 246), w=13, at=0.0, dur=0.34),
             stroke([(404, 130), (404, 92)], w=13, at=0.28, dur=0.10),
             stroke([(496, 130), (496, 92)], w=13, at=0.34, dur=0.10),
             stroke(bez((450, 246), (450, 300), (520, 302), (566, 268)), w=12, at=0.44, dur=0.24)],
            [])


def pencil():
    """A pencil, thick enough to read, over the line it wrote."""
    return ([stroke([(320, 280), (556, 120)], w=20, at=0.0, dur=0.34),
             stroke([(296, 318), (320, 280)], w=20, at=0.26, dur=0.10),
             stroke([(536, 106), (592, 144)], w=14, at=0.34, dur=0.10),
             stroke([(250, 318), (520, 318)], w=9, at=0.44, dur=0.20)],
            [])


def syringe():
    """A syringe with a barrel you can see, not a single line."""
    return ([stroke(rect(330, 176, 512, 264), w=12, at=0.0, dur=0.32),
             stroke([(512, 220), (620, 220)], w=8, at=0.26, dur=0.14),
             stroke([(330, 220), (286, 220)], w=12, at=0.32, dur=0.10),
             stroke([(286, 176), (286, 264)], w=12, at=0.38, dur=0.10),
             stroke([(370, 176), (370, 206)], w=9, at=0.44, dur=0.08),
             stroke([(410, 176), (410, 206)], w=9, at=0.48, dur=0.08),
             stroke([(450, 176), (450, 206)], w=9, at=0.52, dur=0.08)],
            [])


def cuffs():
    """Handcuffs, with the keyholes: without them two rings read as spectacles."""
    out = [stroke(ellipse_pts(370, 200, 58, 58), w=12, at=0.0, dur=0.30),
           stroke(ellipse_pts(530, 200, 58, 58), w=12, at=0.22, dur=0.30),
           stroke([(428, 200), (472, 200)], w=12, at=0.44, dur=0.12)]
    for x in (370, 530):
        out.append(stroke([(x - 14, 200), (x + 14, 200)], w=9, at=0.56, dur=0.10))
        out.append(stroke([(x, 200), (x, 220)], w=9, at=0.60, dur=0.08))
    return out, []


def fence():
    """A plain post-and-rail fence: two rails, four posts, nothing pointed.

    main 2026-12-18: pickets with chevron tops read as a row of arrows on a rail. Plain posts and
    rails read as a fence because the posts run past both rails and the rails run past the posts,
    which is what separates it from bars (a window, where the verticals stop at the horizontals).
    """
    out = [stroke([(236, 206), (664, 206)], w=11, at=0.0, dur=0.22),
           stroke([(236, 272), (664, 272)], w=11, at=0.14, dur=0.22)]
    for i, x in enumerate((300, 400, 500, 600)):
        out.append(stroke([(x, 152), (x, 320)], w=12, at=0.26 + 0.06 * i, dur=0.12))
    return out, []


def envelope():
    """A wage envelope: money that arrives, and a demand that arrives with it."""
    return ([stroke(rect(300, 140, 600, 280), w=12, at=0.0, dur=0.36),
             stroke([(300, 140), (450, 230), (600, 140)], w=11, at=0.30, dur=0.24)],
            [])


def ballot():
    """A ballot box with the paper going in: elections."""
    return ([stroke(rect(310, 190, 590, 310), w=12, at=0.0, dur=0.34),
             stroke([(390, 190), (510, 190)], w=9, at=0.26, dur=0.10),
             stroke(rect(396, 96, 504, 196), w=10, at=0.34, dur=0.24),
             stroke([(424, 140), (448, 166), (486, 118)], w=11, c=RED, at=0.56, dur=0.16)],
            [])


def megaphone():
    """A megaphone: a demand, said out loud."""
    return ([stroke([(320, 176), (470, 128), (470, 272), (320, 224), (320, 176)], w=12,
                    at=0.0, dur=0.38, fill=PAPER, fill_a=26),
             stroke([(320, 224), (320, 286)], w=11, at=0.30, dur=0.12),
             stroke(bez((510, 150), (556, 168), (556, 232), (510, 250)), w=10, at=0.46, dur=0.20),
             stroke(bez((546, 120), (610, 150), (610, 250), (546, 280)), w=10, at=0.56, dur=0.20)],
            [])


def idcard():
    """An identity card: citizenship, and the paper that proves it."""
    return ([stroke(rect(300, 140, 600, 280), w=12, at=0.0, dur=0.36),
             stroke(ellipse_pts(372, 190, 28, 28), w=10, at=0.28, dur=0.16),
             stroke([(330, 250), (416, 250)], w=9, at=0.44, dur=0.12),
             stroke([(452, 176), (566, 176)], w=9, at=0.48, dur=0.12),
             stroke([(452, 216), (546, 216)], w=9, at=0.54, dur=0.12)],
            [])


def tree():
    """A tree: forest, and what a road takes out."""
    return ([stroke([(450, 320), (450, 240)], w=14, at=0.0, dur=0.18),
             stroke(bez((450, 240), (360, 236), (330, 170), (368, 128))
                    + bez((368, 128), (404, 88), (496, 88), (532, 128))
                    + bez((532, 128), (570, 170), (540, 236), (450, 240)), w=12, at=0.14,
                    dur=0.40, fill=PAPER, fill_a=22)],
            [])


def mountain():
    """A mountain with its snow line: the geography a road has to cross."""
    return ([stroke([(260, 300), (420, 110), (560, 300)], w=13, at=0.0, dur=0.34),
             stroke([(460, 300), (580, 170), (700, 300)], w=13, at=0.24, dur=0.28),
             stroke([(368, 180), (420, 150), (472, 180)], w=9, at=0.52, dur=0.16)],
            [])


def cloud():
    """A cloud with rain: weather, and a season that has moved."""
    return ([stroke(bez((320, 220), (300, 180), (340, 150), (378, 160))
                    + bez((378, 160), (392, 116), (470, 104), (500, 144))
                    + bez((500, 144), (560, 138), (596, 176), (580, 214))
                    + bez((580, 214), (560, 246), (360, 246), (320, 220)), w=12, at=0.0,
                    dur=0.46, fill=PAPER, fill_a=20),
             stroke([(370, 272), (356, 306)], w=10, c=RED, at=0.50, dur=0.10),
             stroke([(450, 272), (436, 306)], w=10, c=RED, at=0.56, dur=0.10),
             stroke([(530, 272), (516, 306)], w=10, c=RED, at=0.62, dur=0.10)],
            [])


def gov():
    """The state itself: a building with a pediment, columns and steps."""
    return ([stroke([(280, 170), (450, 96), (620, 170)], w=13, at=0.0, dur=0.28),
             stroke([(280, 170), (620, 170)], w=12, at=0.22, dur=0.14)]
            + [stroke([(x, 178), (x, 288)], w=12, at=0.30 + 0.05 * i, dur=0.12)
               for i, x in enumerate((312, 404, 496, 588))]
            + [stroke([(268, 300), (632, 300)], w=12, at=0.52, dur=0.14)],
            [])


def bag():
    """A school bag: children, and the cost of sending them."""
    return ([stroke(rect(320, 170, 580, 316), w=12, at=0.0, dur=0.34),
             stroke(bez((396, 170), (396, 116), (504, 116), (504, 170)), w=12, at=0.28,
                    dur=0.20),
             stroke([(320, 236), (580, 236)], w=10, at=0.46, dur=0.14),
             stroke([(430, 276), (470, 276)], w=10, at=0.54, dur=0.10)],
            [])


def seedling():
    """A seedling in soil: agriculture, and what a policy is supposed to grow."""
    return ([stroke([(280, 300), (620, 300)], w=11, at=0.0, dur=0.20),
             stroke([(450, 300), (450, 150)], w=12, at=0.14, dur=0.24),
             stroke(quad((450, 190), (368, 168), (350, 108)), w=12, at=0.34, dur=0.24,
                    fill=PAPER, fill_a=20),
             stroke(quad((450, 210), (534, 186), (552, 126)), w=12, at=0.44, dur=0.24,
                    fill=PAPER, fill_a=20)],
            [])


# Dropped after looking at the contact sheet at phone size, kept out of NAMES on purpose:
#   road    two converging lines with dashes read as an open V, not a road
#   plug    a box on a cord read as a box, not a plug
#   gradcap a diamond on a stem read as a kite
#   tree    a blob on a stick read as a lollipop
NAMES = NAMES + ['envelope', 'ballot', 'megaphone', 'idcard', 'mountain', 'cloud', 'gov',
                 'bag', 'seedling']



def road():
    """A road across the frame: two edges and the centre dashes. Wide and shallow, like the slot.

    main 2026-12-18: the first road was two converging lines in perspective, which read as an
    open V at card size. Drawn across the frame instead, it reads as a road at a glance.
    """
    out = [stroke([(250, 150), (650, 150)], w=13, at=0.0, dur=0.24),
           stroke([(250, 290), (650, 290)], w=13, at=0.14, dur=0.24)]
    for i, x in enumerate((300, 390, 480, 570)):
        out.append(stroke([(x, 220), (x + 50, 220)], w=11, at=0.28 + 0.07 * i, dur=0.10))
    return out, []


def tree():
    """A tree with a canopy wide enough to read as a tree, not a lollipop."""
    canopy = (bez((340, 200), (330, 140), (390, 100), (450, 104))
              + bez((450, 104), (510, 100), (570, 140), (560, 200))
              + bez((560, 200), (556, 248), (500, 272), (450, 272))
              + bez((450, 272), (400, 272), (344, 248), (340, 200)))
    return ([stroke([(450, 318), (450, 250)], w=16, at=0.0, dur=0.18),
             stroke([(450, 318), (408, 318)], w=12, at=0.12, dur=0.08),
             stroke([(450, 318), (492, 318)], w=12, at=0.16, dur=0.08),
             stroke(canopy, w=13, at=0.20, dur=0.44, fill=PAPER, fill_a=20)],
            [])


NAMES = [n for n in NAMES if n != 'plot'] + ['tree']
DROP = ('plug', 'gradcap', 'meter', 'fence')
NAMES = [n for n in NAMES if n not in DROP]
KINDS = {name: globals()[name] for name in NAMES}
