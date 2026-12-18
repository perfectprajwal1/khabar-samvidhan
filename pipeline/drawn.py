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


def seal():
    """The article's own seal: the number that carries the right."""
    return ([stroke(ellipse_pts(450, 180, 104, 104), w=13, c=RED, at=0.0, dur=0.42),
             stroke(ellipse_pts(450, 180, 80, 80), w=7, c=RED, at=0.22, dur=0.28)],
            [label('३६', 96, 450, 212, PAPER, at=0.48)])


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


KINDS = {'sack': sack, 'coin': coin, 'plate': plate, 'bowl': bowl, 'shield': shield,
         'bubble': bubble, 'seal': seal, 'house': house, 'quake': quake}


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


def sequence(kind, scale=0.62, frames=26):
    """The reveal as a list of RGBA images, one per frame, plus their size.

    The list is what a motion.Layer with mode='count' consumes: it steps one image per
    frame and holds the last one, so the object draws itself and then stays.
    """
    strokes, labels = KINDS[kind]()
    x0, y0, x1, y1 = _bbox(strokes, labels)
    bw, bh = x1 - x0, y1 - y0
    out_w, out_h = max(1, int(round(bw * scale))), max(1, int(round(bh * scale)))
    images = []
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
        images.append(big.resize((out_w, out_h), Image.LANCZOS))
    return images, out_w, out_h
