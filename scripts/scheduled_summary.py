#!/usr/bin/env python3
"""Print one scheduled/<slug>.json for the run page, and skip a file that is not a record.

main 2026-12-19: the loop in step 9b read every file in scheduled/ and died with
KeyError: 'article' the moment a file that is not a per-article record lived there (the
pulled-posts manifest), failing a step on a run that had posted nothing.
"""
import json
import sys


def main(argv):
    if len(argv) != 2:
        print('usage: scheduled_summary.py scheduled/<slug>.json')
        return 2
    data = json.load(open(argv[1], encoding='utf-8'))
    if 'article' not in data or 'posts' not in data:
        print('- %s: not a per-article record, skipped' % argv[1])
        return 0
    print('- article %s, %s' % (data['article'], data.get('url') or ''))
    print('- posts at %s Nepal time (%s)' % (data.get('due_npt') or '', data.get('due_utc') or ''))
    for post in data['posts']:
        print('  - %s %s id %s' % (post.get('service'), post.get('channel'), post.get('id')))
    print('- pull: %s' % (data.get('pull') or ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
