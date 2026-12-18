#!/usr/bin/env python3
"""Pick the next article from the queue, and mark it used so it can never come round again.

    python3 scripts/pick_article.py                 # the next one, marked used, as JSON
    python3 scripts/pick_article.py --peek          # the next one, nothing written
    python3 scripts/pick_article.py --list          # what is left

The rule the queue enforces: an article is only picked when its clause is copied into
`articles.json` off the Law Commission's own PDF. A reel quotes the article word for
word, and this repo does not let a machine write law.

Exit 1, with one line, when there is nothing left to pick. That is a stop, not a retry:
it means the queue needs another article transcribed.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / 'articles.json'


def load():
    return json.loads(QUEUE.read_text(encoding='utf-8'))


def ready(queue):
    used = set(queue.get('used') or [])
    return [a for a in queue['articles'] if a['number'] not in used and a.get('quote')]


def save(queue):
    QUEUE.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Pick the next article off the queue.')
    ap.add_argument('--peek', action='store_true', help='show it without marking it used')
    ap.add_argument('--list', action='store_true', help='list what is left')
    args = ap.parse_args(argv)

    queue = load()
    left = ready(queue)
    if args.list:
        for a in left:
            print('%s  %s  %s' % (a['number'], a['heading'], a['clause']))
        print('%d left, %d used' % (len(left), len(queue.get('used') or [])))
        return 0
    if not left:
        print('QUEUE EMPTY: every article in articles.json is used or has no clause on '
              'file. Transcribe the next one off the Law Commission PDF before this runs.')
        return 1

    pick = left[0]
    if not args.peek:
        queue.setdefault('used', []).append(pick['number'])
        save(queue)
    print(json.dumps(pick, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
