#!/usr/bin/env python3
"""Put the channel's page on the same GitHub Pages site that serves the reels.

    python3 scripts/host_page.py site/index.html

The reels branch is what Pages serves, so the page is committed there as index.html and the
bio link is the site root: https://<owner>.github.io/<repo>/

Environment: GITHUB_TOKEN (contents: write), GITHUB_REPOSITORY. Prints `page=` with the URL.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit('host_page: %s failed: %s'
                         % (' '.join(cmd[:3]), (r.stderr or r.stdout)[-400:]))
    return r


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    page = Path(argv[0]).resolve()
    if not page.is_file() or page.stat().st_size == 0:
        print('host_page: no page at %s' % page)
        return 2
    token = os.environ.get('GITHUB_TOKEN', '').strip()
    repo = os.environ.get('GITHUB_REPOSITORY', '').strip()
    if not token or not repo:
        print('host_page: GITHUB_TOKEN and GITHUB_REPOSITORY must be set')
        return 2
    owner, name = repo.split('/')
    url = 'https://%s.github.io/%s/' % (owner, name)

    work = Path(tempfile.mkdtemp())
    clone_url = 'https://x-access-token:%s@github.com/%s.git' % (token, repo)
    try:
        run(['git', 'clone', '-q', '--depth', '1', '--branch', 'reels', clone_url, str(work)])
    except SystemExit:
        run(['git', 'init', '-q', '-b', 'reels', str(work)])
        run(['git', 'remote', 'add', 'origin', clone_url], cwd=str(work))
    shutil.copy(page, work / 'index.html')
    run(['git', 'add', '-f', '--', 'index.html'], cwd=str(work))
    run(['git', '-c', 'user.name=samvidhan bot',
         '-c', 'user.email=bot@users.noreply.github.com',
         'commit', '-q', '-m', 'page: every article covered so far'], cwd=str(work))
    run(['git', 'push', '-q', 'origin', 'HEAD:reels'], cwd=str(work))

    body = ''
    for _ in range(30):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'khabar-samvidhan'})
            with urllib.request.urlopen(req, timeout=60) as r:
                if r.status == 200:
                    body = r.read().decode('utf-8', 'replace')
                    break
        except Exception:                   # noqa: BLE001 - a 404 while Pages builds is expected
            pass
        time.sleep(10)
    if 'हरेक दिन दुई' not in body:
        print('host_page: %s is not serving the new page yet' % url)
        return 1
    print('page=%s' % url)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
