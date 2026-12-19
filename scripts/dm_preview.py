#!/usr/bin/env python3
"""Print the DM the comment bot would send, without sending anything.

    python3 scripts/dm_preview.py cases.json

cases.json is a list of {"comment": "...", "caption": "..."}. For each case it prints the
comment, whether it carries the trigger word, and the exact private reply text. It reads
assets/gate.json and articles.json the same way the bot does and makes no network call, so it
can be run on a laptop with no token at all.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comments_bot as cb


def main(path):
    cases = json.loads(Path(path).read_text(encoding='utf-8'))
    accepted = cb.words()
    for case in cases:
        comment = str(case.get('comment') or '')
        caption = str(case.get('caption') or '')
        print('comment: %s' % comment)
        if not cb.has_word(comment, accepted):
            print('  no trigger word: public gate line only, no DM')
            print()
            continue
        number = cb.article_for_caption(caption)
        print('  article: %s' % (number or 'none'))
        print('  step 1, the DM right after the comment, verbatim:')
        for line in cb.dm_ask().split('\n'):
            print('    | %s' % line)
        print('  step 2, sent only after they answer the DM, verbatim:')
        for line in cb.dm_clause(number).split('\n'):
            print('    | %s' % line)
        print()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 'dm_cases.json'))
