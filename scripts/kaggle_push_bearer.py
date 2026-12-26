#!/usr/bin/env python3
"""Push the lip-sync kernel, poll it and collect its output, over the Kaggle REST API.

The `kaggle` CLI (1.7.4.5, the newest published) only knows basic auth, and the account's
token is a `kgat_` bearer token, so the CLI answers 401. The REST API takes the same token
as `Authorization: Bearer`, so these three calls are made here instead of through the CLI.

    python3 scripts/kaggle_push_bearer.py push   PHOTO AUDIO OUTDIR
    python3 scripts/kaggle_push_bearer.py status
    python3 scripts/kaggle_push_bearer.py collect OUTDIR
    python3 scripts/kaggle_push_bearer.py wait   PHOTO AUDIO OUTDIR [--max-wait-min N]

`wait` is the unattended path: push only when the kernel is free, poll until the session ends,
collect the strip, and check the marker so an output made from another voice is never used.

The kernel, the template and the marker are the ones scripts/kaggle_lipsync.py uses: this
file only changes how the three calls travel, not what they do.
"""
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from pipeline import face as face_mod  # noqa: E402

import kaggle_lipsync as kl  # noqa: E402

API = 'https://www.kaggle.com/api/v1'
OWNER, SLUG = 'prajwalkarkipk', 'khabar-samvidhan-lipsync'


def token():
    tok = os.environ.get('KAGGLE_API_TOKEN', '').strip()
    if not tok:
        raise SystemExit('no KAGGLE_API_TOKEN in the environment')
    return tok


def call(path, method='GET', body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={'Authorization': 'Bearer ' + token(),
                                          'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.status, json.loads(r.read() or b'{}')


def push(photo, audio, outdir):
    # main 2026-12-18: the still is checked before the GPU session is spent. A frame of an
    # older reel carries its headline and caption, and the joined reel then says two stories.
    bad = face_mod.problems(photo)
    if bad:
        print('FACE ASSET REFUSED: %s' % photo)
        for line in bad:
            print('  - %s' % line)
        print('Nothing was pushed and no Kaggle session was started.')
        return False
    template = (ROOT / 'kaggle' / 'lipsync_template.py').read_text(encoding='utf-8')
    marker = kl.source_marker(audio, ROOT / 'kaggle' / 'lipsync_template.py')
    code = kl.kernel_code(template, photo, audio, marker)
    body = {'slug': '%s/%s' % (OWNER, SLUG), 'newTitle': 'Khabar Samvidhan lipsync',
            'text': code, 'language': 'python', 'kernelType': 'script',
            'isPrivate': True, 'enableGpu': True, 'enableTpu': False,
            'enableInternet': True, 'datasetDataSources': [], 'kernelDataSources': [],
            'competitionDataSources': [], 'categoryIds': [],
            'dockerImagePinningType': 'original'}
    status, answer = call('/kernels/push', 'POST', body)
    print('push', status, json.dumps(answer)[:200])
    return status == 200


def status():
    _, answer = call('/kernels/status?username=%s&kernelslug=%s' % (OWNER, SLUG))
    print(json.dumps(answer))
    return answer.get('status')


STRIP_NAME = 'esrgan_strip_1080x960.mp4'
# A real strip is 1080x960 at 25-30 fps for the length of the reel, so megabytes. A header-only
# mp4 out of a crashed encoder is a few hundred bytes. Anything under this is not a video.
STRIP_MIN_BYTES = 50000


def check_strip(outdir):
    """Refuse a presenter strip that cannot hold a frame, and name the stage that made it.

    main 2026-12-26: run 51874239108 collected a 262-byte esrgan_strip_1080x960.mp4 and the
    composite died three steps later on `Stream specifier ':v' ... matches no streams`, which
    names ffmpeg rather than the stage that actually failed. Inside the kernel the ES-RGAN
    strip runs with check=False, so its own failure is silent and the encoder leaves a
    header-only file behind. This is where that failure gets a voice: a failed check never
    uploads and always says why.
    """
    path = Path(outdir) / STRIP_NAME
    size = path.stat().st_size if path.is_file() else 0
    if size >= STRIP_MIN_BYTES:
        return True
    print('JOIN FAILED: %s is %d bytes, too small to hold a single frame, so the ES-RGAN strip '
          'stage produced nothing. The kernel prints NO_FRAMES or KERNEL_FAILED_STAGE when that '
          'happens; the composite was not run. Kernel: https://www.kaggle.com/code/%s/%s'
          % (STRIP_NAME, size, OWNER, SLUG), flush=True)
    return False


def collect(outdir):
    _, answer = call('/kernels/output?username=%s&kernelslug=%s' % (OWNER, SLUG))
    files = answer.get('files') or []
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    got = []
    for f in files:
        name = f.get('fileName') or ''
        if not (name.startswith('lipsync') or name.startswith('heard') or name.startswith('esrgan')):
            continue
        url = f.get('url')
        req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token()})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
        (out / name).write_bytes(data)
        got.append((name, len(data)))
    for name, size in got:
        print('collected %s (%d bytes)' % (name, size))
    return got


def wait(photo, audio, outdir, argv=()):
    """The unattended join: one session, polled to the end, then collected and checked.

    Kaggle runs one free-GPU session at a time, so a kernel that is still working is waited on
    rather than pushed again. The marker is checked after the download: a session made from a
    different voice or an older template is refused instead of being composited.
    """
    import time

    max_wait = 100
    if '--max-wait-min' in argv:
        max_wait = int(argv[argv.index('--max-wait-min') + 1])

    st = status()
    print('kernel status before push: %s' % st, flush=True)
    if st in ('running', 'queued'):
        print('a session is already %s; waiting on it rather than pushing a second one' % st,
              flush=True)
    else:
        if st == 'error':
            print('the last session ended in error; pushing a fresh one', flush=True)
        if not push(photo, audio, outdir):
            return 1

    t0 = time.time()
    last = ''
    while True:
        st = status()
        if st != last:
            print('[%d min] status: %s' % (int((time.time() - t0) / 60), st), flush=True)
            last = st
        if st == 'complete':
            break
        if st in ('error', 'cancelled') or st.startswith('unknown'):
            print('KAGGLE FAILED: the session ended as %s. https://www.kaggle.com/code/%s/%s'
                  % (st, OWNER, SLUG), flush=True)
            return 1
        if time.time() - t0 > max_wait * 60:
            print('KAGGLE WAIT TIMEOUT: still %s after %d min; the session is not lost, it is at '
                  'https://www.kaggle.com/code/%s/%s. Nothing was collected.'
                  % (st, max_wait, OWNER, SLUG), flush=True)
            return 1
        time.sleep(45)

    got = collect(outdir)
    if not got:
        print('KAGGLE COLLECT FAILED: the session finished but produced no lipsync files.', flush=True)
        return 1
    want = kl.source_marker(audio, ROOT / 'kaggle' / 'lipsync_template.py')
    marker_path = Path(outdir) / 'lipsync-source.txt'
    have = marker_path.read_text(encoding='utf-8').strip() if marker_path.is_file() else ''
    if have != want:
        print('KAGGLE MARKER MISMATCH: the output was made from a different voice or an older '
              'template (got %s..., wanted %s...). Nothing was composited.'
              % (have[:16], want[:16]), flush=True)
        return 1
    if not check_strip(outdir):
        return 1
    print('collected %s' % ', '.join('%s (%d bytes)' % (n, s) for n, s in got), flush=True)
    return 0


def main(argv=None):
    argv = argv or sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == 'push':
        return 0 if push(argv[1], argv[2], argv[3]) else 1
    if argv[0] == 'status':
        print('status:', status())
        return 0
    if argv[0] == 'collect':
        got = collect(argv[1])
        return 0 if got and check_strip(argv[1]) else 1
    if argv[0] == 'wait':
        return wait(argv[1], argv[2], argv[3], argv)
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
