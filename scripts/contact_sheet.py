#!/usr/bin/env python3
"""Contact sheet for one clip: six frames two seconds apart, in a 3x2 grid.

Same recipe the reel pipeline used inline before (fps=1/2, scale=320:-1, tile=3x2, one frame
out). ffmpeg only, no network, so it runs the same on a laptop and in CI.

    python3 scripts/contact_sheet.py clip.mp4 out/clip-contact.jpg
"""
import shutil
import subprocess
import sys
from pathlib import Path

WIDTH = 320
COLS = 3
ROWS = 2
STEP_S = 2


def command(src, dest, width=WIDTH, cols=COLS, rows=ROWS, step_s=STEP_S):
    """The ffmpeg argv for one contact sheet. Pure, so a test can check it without running it."""
    if not 0 < width <= 1080:
        raise ValueError('cell width must be between 1 and 1080 px')
    if cols < 1 or rows < 1 or cols * rows > 12:
        raise ValueError('a sheet is 1 to 12 cells')
    if not 0 < step_s <= 60:
        raise ValueError('frame step must be between 0 and 60 seconds')
    vf = 'fps=1/%g,scale=%d:-2,tile=%dx%d' % (step_s, width, cols, rows)
    return ['ffmpeg', '-v', 'error', '-y', '-i', str(src), '-vf', vf, '-frames:v', '1', str(dest)]


def make(src, dest, **kw):
    """Write the sheet and return its path. Raises when ffmpeg is missing or the clip cannot be read."""
    if not shutil.which('ffmpeg'):
        raise RuntimeError('ffmpeg is not installed; a contact sheet cannot be made')
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(command(src, dest, **kw), check=True)
    return str(dest)


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print('usage: python3 scripts/contact_sheet.py SRC.mp4 DEST.jpg')
        raise SystemExit(2)
    print(make(sys.argv[1], sys.argv[2]))
