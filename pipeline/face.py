# -*- coding: utf-8 -*-
"""The presenter still: is this a face, or is it a frame of somebody else's reel?

The lip-sync animates one still. If that still is a frame of an older reel it carries that
reel's headline and caption, and the joined reel then says two different stories at once.
That happened on 2026-12-18: `assets/face/photo_1080.jpg`, copied from khabar-brain, was a
frame of the electricity-price reel, so the face panel read "किन बर्सेंनि बढ्छ भनेर" under a
reel about housing. Nobody caught it until the frames were looked at, after a GPU session.

This is the cheap check that catches it before the session is spent. It is deliberately not
clever: a caption band is a run of very bright rows in the top third, and a channel mark is a
saturated block in a top corner. A portrait has neither.

    python3 -m pipeline.face assets/face/photo_1080.jpg
"""
import argparse
import sys

from PIL import Image

MIN_SIDE = 512
FACE_BOX = (56, 10, 456, 410)   # 1.28x closer than the portrait: head top, chin, shoulders
CROP_SIDE = 512
TEXT_ROW_BRIGHT = 0.012     # this share of a row at near-white is a line of type, not a face
TEXT_BAND_ROWS = 6          # that many such rows in the top third is a caption band
BRIGHT = 215
MARK_BOX = 0.16             # a corner box this share of the width
MARK_SATURATION = 0.45      # the mark is a solid colour, skin and paper are not


def _bright_rows(image, top_share=0.34):
    """Rows in the top of the picture whose ink is bright enough to be type on a dark ground."""
    w, h = image.size
    grey = image.convert('L')
    rows = []
    for y in range(int(h * top_share)):
        line = grey.crop((0, y, w, y + 1)).tobytes()
        bright = sum(1 for v in line if v >= BRIGHT)
        share = bright / float(len(line))
        ordered = sorted(line)
        dark_ground = ordered[len(ordered) // 10] < 120
        # type or a plate on a dark ground: bright pixels in a row that still has dark in it.
        # A light background is bright edge to edge and a face is mostly midtones, so neither
        # of them is a caption band.
        if share >= TEXT_ROW_BRIGHT and dark_ground:
            rows.append(y)
    return rows


def _saturated_block(image):
    """A solid, saturated colour in a top corner: the channel mark."""
    w, h = image.size
    box = int(w * MARK_BOX)
    for corner in ((0, 0), (w - box, 0)):
        patch = image.crop((corner[0], corner[1], corner[0] + box, corner[1] + box)).convert('HSV')
        data = patch.tobytes()
        sat = data[1::3]
        vivid = sum(1 for s in sat if s >= int(255 * MARK_SATURATION))
        if vivid >= len(sat) * 0.12:
            return True
    return False


def problems(path):
    """Every reason this still is not a clean presenter portrait. Empty means it is one."""
    try:
        image = Image.open(path)
        image.load()
    except Exception as exc:                # noqa: BLE001 - any failure is a refusal
        return ['cannot read %s: %s' % (path, str(exc)[:120])]
    found = []
    w, h = image.size
    if min(w, h) < MIN_SIDE:
        found.append('%dx%d is smaller than %d on its short side' % (w, h, MIN_SIDE))
    rows = _bright_rows(image)
    if len(rows) >= TEXT_BAND_ROWS:
        found.append('a caption band across the top third: %d bright text rows, first at y=%d '
                     '(a presenter still has no type on it)' % (len(rows), rows[0]))
    if _saturated_block(image):
        found.append('a channel mark in a top corner: the still is a frame of a finished reel, '
                     'not a portrait')
    return found


def crop(src, dst, box=FACE_BOX, side=CROP_SIDE):
    """The presenter still, framed closer on the face.

    pk 2026-12-19: the lips read thick. The join renders 512 square and the composite
    scales that into a 1080-wide band; the mouth is the part that moves most, so it is the
    part that upscale thickens. A closer crop gives the mouth more of the 512 pixels. The
    box keeps the top of the head and the top of the shoulders, because the band needs
    enough of him to read as a person rather than a mask.
    """
    image = Image.open(src)
    image.load()
    w, h = image.size
    left, top, right, bottom = box
    if right > w or bottom > h or left < 0 or top < 0:
        raise ValueError('%s is %dx%d, too small for the face box %r' % (src, w, h, box))
    out = image.convert('RGB').crop(box).resize((side, side), Image.LANCZOS)
    out.save(dst)
    return dst


def main(argv=None):
    ap = argparse.ArgumentParser(description='Check a presenter still before the GPU run.')
    ap.add_argument('image')
    ap.add_argument('--crop-to', default=None,
                    help='write the face-framed still here (512x512) before checking it')
    args = ap.parse_args(argv)
    if args.crop_to:
        crop(args.image, args.crop_to)
        print('cropped %s -> %s %r' % (args.image, args.crop_to, FACE_BOX))
        args.image = args.crop_to
    found = problems(args.image)
    if found:
        print('FACE ASSET REFUSED: %s' % args.image)
        for line in found:
            print('  - %s' % line)
        return 1
    print('face asset ok: %s' % args.image)
    return 0


if __name__ == '__main__':
    sys.exit(main())
