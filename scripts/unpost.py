#!/usr/bin/env python3
"""Pull a scheduled reel back out of Buffer before it goes live.

    python3 scripts/unpost.py --slug dhara24          # every channel that story is scheduled on
    python3 scripts/unpost.py --id 6b2602cda35e6e409d9c7250   # one post, by id

main 2026-12-19: main reads every reel before it posts. A scheduled post is deleted in Buffer
(the deletePost mutation on api.buffer.com), and the ledger is written back so the article can
be posted again once the script is fixed. A post that has already gone live cannot be pulled
here: deletePost removes a queued post, not a published one. Say so and stop.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import publish  # noqa: E402  (scripts/publish.py: the same API, key and ledger)

PULL = ('mutation DeletePost($input: DeletePostInput!) { deletePost(input: $input) { '
        '... on DeletePostSuccess { id } ... on MutationError { message } } }')
READ = 'query ReadPost($id: PostId!) { post(input: {id: $id}) { id status } }'


def pull(key, post_id):
    answer = publish.gql(key, PULL, {'input': {'id': post_id}})
    result = (answer.get('data') or {}).get('deletePost') or {}
    if result.get('id'):
        return True, 'deleted'
    return False, str(result.get('message') or answer.get('errors') or 'no answer')[:200]


def status(key, post_id):
    try:
        answer = publish.gql(key, READ, {'id': post_id})
        return str(((answer.get('data') or {}).get('post') or {}).get('status') or '')
    except Exception as exc:            # noqa: BLE001 - a read-back is a nicety
        return 'unknown (%s)' % str(exc)[:80]


def main(argv=None):
    ap = argparse.ArgumentParser(description='Pull a scheduled post back out of Buffer.')
    ap.add_argument('--slug', help='the story slug, as in scheduled/<slug>.json')
    ap.add_argument('--id', help='one Buffer post id')
    args = ap.parse_args(argv)

    key = os.environ.get('BUFFER_API_KEY', '').strip()
    if not key:
        print('STOPPED: BUFFER_API_KEY is not set.')
        return 1

    posts = []
    number = None
    if args.id:
        posts = [{'service': '', 'channel': '', 'id': args.id, 'status': ''}]
    elif args.slug:
        path = publish.report_path(args.slug)
        if not path.is_file():
            print('STOPPED: no scheduled report at %s, so there is nothing to pull.' % path)
            return 1
        data = json.loads(path.read_text(encoding='utf-8'))
        posts = data.get('posts') or []
        number = data.get('article')
    else:
        print('STOPPED: give --slug or --id.')
        return 1

    pulled = []
    for post in posts:
        before = status(key, post['id'])
        ok, why = pull(key, post['id'])
        after = status(key, post['id']) if ok else before
        print('%s %s id %s: was %s, pull %s, now %s'
              % (post.get('service') or 'post', post.get('channel') or '', post['id'],
                 before or '?', why, after or 'gone'))
        if ok:
            pulled.append(post.get('service'))

    if pulled and number:
        publish.unrecord(number, [s for s in pulled if s])
        path = publish.report_path(args.slug)
        if path.is_file():
            data = json.loads(path.read_text(encoding='utf-8'))
            data['pulled'] = pulled
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                            encoding='utf-8')
    return 0 if pulled else 1


if __name__ == '__main__':
    sys.exit(main())
