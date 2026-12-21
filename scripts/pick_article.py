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
import datetime
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / 'articles.json'


def load():
    return json.loads(QUEUE.read_text(encoding='utf-8'))


CLAIM_HOURS = 6          # a claim older than this is stale and the article may be picked again


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def claims(queue):
    """The live claims: {number: {'run': ..., 'at': iso}}. A stale claim is not a claim.

    main 2026-12-19: an article is claimed when it is picked, so a run that dies halfway does
    not hand the same article to the next run, and the claim goes stale after CLAIM_HOURS so a
    dead run cannot hold it forever.
    """
    live = {}
    for number, claim in (queue.get('claims') or {}).items():
        try:
            at = datetime.datetime.fromisoformat(str(claim.get('at')))
        except (TypeError, ValueError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=datetime.timezone.utc)
        if (now() - at).total_seconds() < CLAIM_HOURS * 3600:
            live[number] = claim
    return live


MAX_FAILS = 3          # a run that fails this many times is not picked again


def failures(queue):
    return {str(k): int(v or 0) for k, v in (queue.get('fails') or {}).items()}


def ready(queue):
    used = set(queue.get('used') or [])
    held = set(claims(queue))
    failed = {n for n, count in failures(queue).items() if count >= MAX_FAILS}
    if failed:
        # main 2026-12-21: this line went to stdout, and stdout is the pick itself - the workflow
        # reads it as JSON. One skipped article made every run die at the parse, and each death
        # released the article it had picked and counted a failure against it, so the bug was
        # eating the queue one article per run. Diagnostics go to stderr; stdout is the pick.
        print('skipped %d article(s) that failed %d times: %s'
              % (len(failed), MAX_FAILS, ', '.join(sorted(failed))), file=sys.stderr)
    return [a for a in queue['articles']
            if a['number'] not in used and a['number'] not in held and a.get('quote')
            and a['number'] not in failed]


def save(queue):
    """Write the queue atomically: a run that dies mid-write must not leave half a file."""
    tmp = QUEUE.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, QUEUE)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Pick the next article off the queue.')
    ap.add_argument('--queue', default='',
                    help='the article bank to read (default: articles.json)')
    ap.add_argument('--peek', action='store_true', help='show it without claiming it')
    ap.add_argument('--list', action='store_true', help='list what is left')
    ap.add_argument('--claim-run', default='', help='the run id this pick belongs to')
    ap.add_argument('--article', default='',
                    help='force this article number, used or not (a re-make)')
    ap.add_argument('--mark', default='', help='mark this article used (after the reel is kept)')
    ap.add_argument('--release', default='', help='drop this article\'s claim (the run failed)')
    args = ap.parse_args(argv)

    if args.queue:
        globals()['QUEUE'] = Path(args.queue)
    queue = load()

    if args.mark:
        number = args.mark
        (queue.get('fails') or {}).pop(number, None)
        queue.setdefault('used', [])
        if number not in queue['used']:
            queue['used'].append(number)
        (queue.get('claims') or {}).pop(number, None)
        save(queue)
        print('marked used: %s' % number)
        return 0
    if args.release:
        # main 2026-12-19: a release is a failure. Without a count, an article that can never
        # pass was re-picked every two hours forever, paying for a voice and a GPU each time.
        queue.setdefault('fails', {})
        queue['fails'][args.release] = int(queue['fails'].get(args.release) or 0) + 1
        (queue.get('claims') or {}).pop(args.release, None)
        save(queue)
        print('released: %s' % args.release)
        return 0

    left = ready(queue)
    if args.article:
        # main 2026-12-19: a re-make names the article it re-makes. The dispatch input has
        # promised this since the chain was written; nothing read it.
        forced = next((a for a in queue['articles'] if a['number'] == args.article), None)
        if forced is None:
            print('NO SUCH ARTICLE: %s is not in articles.json' % args.article)
            return 1
        if not forced.get('quote'):
            print('NO QUOTE: article %s has no clause on file' % args.article)
            return 1
        left = [forced]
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
        queue.setdefault('claims', {})[pick['number']] = {
            'run': args.claim_run or 'local', 'at': now().isoformat(timespec='seconds')}
        save(queue)
    print(json.dumps(pick, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
