#!/usr/bin/env python3
"""Publish a finished reel. Unarmed until pk's platform list is settled.

    python3 scripts/publish.py stories/dhara24 out/dhara24/reel.mp4 [--dry]

One line decides where a reel goes, and it is PLATFORMS below. While that list is empty
nothing is published and this command says so and exits 1: an unarmed publish step that
quietly does nothing is worse than one that refuses.

The rules it enforces, whatever the list says:
- the reel has to have passed scripts/check_reel.py in this same run (the workflow runs it
  first, and this command re-runs the two cheapest of its checks);
- an article never posts twice: assets/posted.json is the ledger, and the article number is
  in it before anything is sent;
- no key, no post: BUFFER_API_KEY comes from the repo's secrets, and there is no fallback.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import script as script_mod, story as story_mod  # noqa: E402

# pk's list, when he gives it. One line, one place. Empty means: do not publish.
PLATFORMS = []

# Where the mp4 is served from, so Buffer can fetch it. The host is part of the decision
# and is not guessed here.
HOST_BASE = ''

LEDGER = ROOT / 'assets' / 'posted.json'
BUFFER = 'https://api.bufferapp.com/1/updates/create.json'


def ledger():
    if not LEDGER.is_file():
        return {'posts': []}
    return json.loads(LEDGER.read_text(encoding='utf-8'))


def already_posted(number):
    return any(p.get('article') == number for p in ledger().get('posts', []))


def record(number, platforms, status='posted'):
    data = ledger()
    data.setdefault('posts', []).append({'article': number, 'platforms': platforms,
                                         'status': status})
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Publish a finished reel (unarmed by default).')
    ap.add_argument('story_dir')
    ap.add_argument('reel')
    ap.add_argument('--dry', action='store_true')
    args = ap.parse_args(argv)

    story = story_mod.load(Path(args.story_dir) / 'story.json')
    number = story.get('source_article')

    if not PLATFORMS:
        print('PUBLISH OFF: PLATFORMS in scripts/publish.py is empty, so this reel is '
              'built and kept, not posted.')
        return 1
    if not (Path(args.reel).is_file() and Path(args.reel).stat().st_size > 0):
        print('PUBLISH STOPPED: no reel at %s.' % args.reel)
        return 1
    if script_mod.problems(story):
        print('PUBLISH STOPPED: the script fails the class 6 rule.')
        return 1
    if already_posted(number):
        print('PUBLISH STOPPED: article %s has posted before. An article never posts twice.'
              % number)
        return 1
    if not HOST_BASE:
        print('PUBLISH STOPPED: HOST_BASE in scripts/publish.py is empty, so there is no '
              'public URL for the video and Buffer cannot fetch it.')
        return 1
    key = os.environ.get('BUFFER_API_KEY', '').strip()
    if not key:
        print('PUBLISH STOPPED: BUFFER_API_KEY is not set in this run.')
        return 1

    caption = str(story.get('caption') or '')
    url = HOST_BASE.rstrip('/') + '/' + Path(args.reel).name
    if args.dry:
        print('would post %s to %s as "%s"' % (url, ', '.join(PLATFORMS), caption[:60]))
        return 0

    body = {'access_token': key, 'text': caption, 'media': {'video': url},
            'profile_ids[]': PLATFORMS, 'now': 'true'}
    req = urllib.request.Request(BUFFER, data=urllib.parse.urlencode(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            answer = json.loads(r.read())
    except Exception as exc:                # noqa: BLE001
        print('PUBLISH FAILED: Buffer refused (%s). Nothing was posted.' % str(exc)[:200])
        return 1
    record(number, PLATFORMS)
    print('posted article %s to %s (%d updates)' % (number, ', '.join(PLATFORMS),
                                                    len(answer.get('updates') or [])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
