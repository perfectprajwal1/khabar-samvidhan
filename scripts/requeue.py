#!/usr/bin/env python3
"""Put the reels that were pulled on 2026-12-19 back into Buffer, exactly as they were.

    python3 scripts/requeue.py --manifest scheduled/pulled-2026-12-19.json --dry
    python3 scripts/requeue.py --manifest scheduled/pulled-2026-12-19.json

pk via main 2026-12-19: nothing goes out from his account until he says so, so every post was
pulled with scripts/unpost.py before it went live. This puts them back: same caption (with the
gate line), same reel URL, same channel, same due time. Buffer assigns new post ids, so the ids
in the manifest are the deleted ones, kept only as the record of what was there.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import publish  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description='Re-create the pulled Buffer posts.')
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--dry', action='store_true')
    args = ap.parse_args(argv)
    data = json.loads(Path(args.manifest).read_text(encoding='utf-8'))
    key = os.environ.get('BUFFER_API_KEY', '').strip()
    if not key and not args.dry:
        print('STOPPED: BUFFER_API_KEY is not set.')
        return 1
    if args.dry and not key:
        for post in data['posts']:
            print('would re-create %s %s (%s) due %s, caption %d chars, %s'
                  % (post['article'], post['service'], post['channel'], post['due'],
                     len(post['caption']), post['url']))
        return 0
    live, skipped = publish.targets(publish.channels(key))
    for s in skipped:
        print('skipped %s' % s)
    by_service = {s: (i, n) for s, i, n in live}
    done, failed = [], []
    for post in data['posts']:
        svc = post['service']
        if svc not in by_service:
            print('no live %s channel, cannot re-create %s' % (svc, post['slug']))
            failed.append(post)
            continue
        channel_id, name = by_service[svc]
        if args.dry:
            print('would re-create %s %s for %s due %s, caption %d chars'
                  % (post['article'], svc, name, post['due'], len(post['caption'])))
            continue
        inp = publish.post_input(svc, channel_id, post['caption'], post['url'],
                                 post.get('title') or '', due_at=post['due'])
        answer = publish.gql(key, publish.MUTATION, {'input': inp})
        result = (answer.get('data') or {}).get('createPost') or {}
        pid = (result.get('post') or {}).get('id')
        if not pid:
            print('%s %s FAILED: %s' % (post['article'], svc,
                                        str(result.get('message') or answer.get('errors'))[:200]))
            failed.append(post)
            continue
        status = publish.gql(key, publish.READ_BACK, {'id': pid})
        st = str(((status.get('data') or {}).get('post') or {}).get('status') or '')
        print('%s %s (%s): new id %s, status %s, due %s'
              % (post['article'], svc, name, pid, st, post['due']))
        done.append(dict(post, new_id=pid, status=st))
    if done:
        print('re-created %d of %d; write the new ids into scheduled/ with publish.write_report'
              % (len(done), len(data['posts'])))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
