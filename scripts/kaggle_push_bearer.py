#!/usr/bin/env python3
"""Push the lip-sync kernel, poll it and collect its output, over the Kaggle REST API.

The `kaggle` CLI (1.7.4.5, the newest published) only knows basic auth, and the account's
token is a `kgat_` bearer token, so the CLI answers 401. The REST API takes the same token
as `Authorization: Bearer`, so these three calls are made here instead of through the CLI.

    python3 scripts/kaggle_push_bearer.py push   PHOTO AUDIO OUTDIR
    python3 scripts/kaggle_push_bearer.py status
    python3 scripts/kaggle_push_bearer.py collect OUTDIR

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
        return 0 if collect(argv[1]) else 1
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
