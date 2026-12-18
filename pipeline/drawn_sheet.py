# -*- coding: utf-8 -*-
"""A contact sheet of every drawn object at the size it actually lands on a card.

    python3 -m pipeline.drawn_sheet out/sheet.png [--tile 540] [--line "..."]

Each tile is a real card band (the same ground the reel uses) with a two-line type block and
the object placed by the same rule compose.py uses: below the type's lowest ink, scaled down
to fit what is left. That is the size a viewer sees, not the size it looks fine at full size.
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw

from . import cards as C
from . import drawn

BAND = 960
LINE = 'यो कार्डको लाइन यहीँ लेखिएको छ'
LABEL = 26


def tile(kind, line=LINE, scale=0.85):
    bg = C.make_bg(BAND).convert('RGBA')
    f = C.fnt(105, 'xb')
    words = line.split()
    rows = [' '.join(words[:len(words) // 2]), ' '.join(words[len(words) // 2:])]
    d = ImageDraw.Draw(bg)
    y = 330
    for row in rows:
        d.text((72, y), row, font=f, fill=C.PAPER)
        y += int(105 * 1.06)
    ink_bottom = y - int(105 * 1.06) + int(105 * 1.02)
    images, w, h = drawn.sequence(kind, scale=1.0)
    floor = BAND - 24
    top = max(int(BAND * 0.52), ink_bottom + 22)
    avail = floor - top
    if avail < 70:
        return bg, {'kind': kind, 'rule': 'no-room', 'ink_bottom': ink_bottom}
    k = min(avail / float(h), 640.0 / float(w), 1.15)
    if abs(k - 1.0) > 0.01:
        k = k
        nw, nh = max(1, int(round(w * k))), max(1, int(round(h * k)))
        images = [im.resize((nw, nh), Image.LANCZOS) for im in images]
        w, h = nw, nh
    x = (C.WIDTH - w) // 2
    bg.alpha_composite(images[-1], (x, top))
    lab = ImageDraw.Draw(bg)
    lab.text((72, 40), kind, font=C.fnt(LABEL, 'b'), fill=(255, 220, 0, 255))
    return bg, {'kind': kind, 'rule': 'ok', 'x': x, 'y': top, 'w': w, 'h': h,
                'ink_bottom': ink_bottom}


def sheet(path, kinds=None, tile_w=540, line=LINE, cols=3):
    kinds = kinds or list(drawn.KINDS)
    tiles = [tile(k, line) for k in kinds]
    h = int(BAND * tile_w / C.WIDTH)
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new('RGB', (tile_w * cols, h * rows), (18, 14, 14))
    info = []
    for i, (img, meta) in enumerate(tiles):
        small = img.convert('RGB').resize((tile_w, h), Image.LANCZOS)
        out.paste(small, ((i % cols) * tile_w, (i // cols) * h))
        info.append(meta)
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    out.save(path)
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description='A contact sheet of the drawn objects at card size.')
    ap.add_argument('out', nargs='?', default='out/drawn-sheet.png')
    ap.add_argument('--tile', type=int, default=540)
    ap.add_argument('--line', default=LINE)
    ap.add_argument('--cols', type=int, default=3)
    args = ap.parse_args(argv)
    info = sheet(args.out, tile_w=args.tile, line=args.line, cols=args.cols)
    for row in info:
        print('%-8s %-7s %s' % (row['kind'], row['rule'],
                                '' if row['rule'] != 'ok' else
                                '%dx%d at y=%d, type ends y=%d' % (row['w'], row['h'], row['y'],
                                                                   row['ink_bottom'])))
    print('-> %s (%d objects)' % (args.out, len(info)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
