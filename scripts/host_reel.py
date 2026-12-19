#!/usr/bin/env python3
"""Host one finished reel where Buffer can fetch it, from CI, with the repo's own token.

The news reels are served from a GitHub Pages site fed by a branch (khabar-brain-open's
`reels` branch, scripts/host_reel.sh there). This is the same mechanism on this repo: the mp4
is committed to this repo's `reels` branch under `run-<id>.mp4`, and Pages serves it at
`https://<owner>.github.io/<repo>/run-<id>.mp4`.

    python3 scripts/host_reel.py out/dhara24/reel.mp4 2026121901

Environment: GITHUB_TOKEN (the workflow's own token, contents: write), GITHUB_REPOSITORY.
Prints `url=` and `file=` lines for $GITHUB_OUTPUT. It refuses a non-digit id and a missing
file, and it does not return until the URL serves a file with the same sha256 as the reel, so
Buffer is never handed a URL that is still 404 or still the previous upload.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit('host_reel: %s failed: %s' % (' '.join(cmd[:3]), (r.stderr or r.stdout)[-400:]))
    return r


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    reel, ident = argv
    if not ident.isdigit():
        print('host_reel: the run id must be digits, got %r' % ident)
        return 2
    reel = Path(reel).resolve()
    if not reel.is_file() or reel.stat().st_size == 0:
        print('host_reel: no reel at %s' % reel)
        return 2
    token = os.environ.get('GITHUB_TOKEN', '').strip()
    repo = os.environ.get('GITHUB_REPOSITORY', '').strip()
    if not token or not repo:
        print('host_reel: GITHUB_TOKEN and GITHUB_REPOSITORY must be set')
        return 2
    owner = repo.split('/')[0]
    base = os.environ.get('KSV_PAGES_BASE', '').strip() or ('https://%s.github.io/%s'
                                                            % (owner, repo.split('/')[1]))
    name = 'run-%s.mp4' % ident
    url = '%s/%s' % (base.rstrip('/'), name)

    work = Path(tempfile.mkdtemp())
    clone_url = 'https://x-access-token:%s@github.com/%s.git' % (token, repo)
    try:
        run(['git', 'clone', '-q', '--depth', '1', '--branch', 'reels', clone_url, str(work)])
    except SystemExit:
        # no reels branch yet: start it from an empty orphan so Pages has something to serve
        run(['git', 'init', '-q', '-b', 'reels', str(work)])
        run(['git', 'remote', 'add', 'origin', clone_url], cwd=str(work))
    shutil.copy(reel, work / name)
    (work / 'README.md').write_text('Finished reels, served by GitHub Pages for Buffer to fetch.\n')
    # -f: the branch's .gitignore keeps mp4s out, and the reel is the point of this branch
    run(['git', 'add', '-f', '--', name, 'README.md'], cwd=str(work))
    run(['git', '-c', 'user.name=samvidhan bot',
         '-c', 'user.email=bot@users.noreply.github.com',
         'commit', '-q', '-m', 'Finished reel %s' % name], cwd=str(work))
    # main 2026-12-19: every push to main retries after a rebase; this one did not, so a
    # rejected push here lost the reel with a traceback instead of a retry.
    try:
        run(['git', 'push', '-q', 'origin', 'HEAD:reels'], cwd=str(work))
    except SystemExit:
        run(['git', 'pull', '-q', '--rebase', '--autostash', 'origin', 'reels'], cwd=str(work))
        run(['git', 'push', '-q', 'origin', 'HEAD:reels'], cwd=str(work))

    want = sha256(reel)
    code, got = 0, ''
    for _ in range(40):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'khabar-samvidhan'})
            with urllib.request.urlopen(req, timeout=60) as r:
                code = r.status
                body = r.read()
                got = hashlib.sha256(body).hexdigest()
        except Exception:                   # noqa: BLE001 - a 404 while Pages builds is expected
            code = 0
        if code == 200 and got == want:
            break
        time.sleep(10)
    if not (code == 200 and got == want):
        print('host_reel: %s is not serving the reel yet (status %s, hash match %s)'
              % (url, code or 'no answer', got == want))
        return 1
    print('hosted %s (%d bytes, sha256 %s)' % (url, reel.stat().st_size, want[:12]))
    print('url=%s' % url)
    print('file=%s' % (Path('out') / reel.parent.name / name))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
