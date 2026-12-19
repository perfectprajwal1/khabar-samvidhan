#!/usr/bin/env python3
"""Add one covered article to the channel's page.

    python3 scripts/cover.py stories/dhara24 --reel https://.../run-123.mp4

main 2026-12-19: every reel the chain makes becomes an entry on the one page, without a hand
touching the HTML. The entry carries the article's own text, the plain meaning the reel gave
it, the steps the article provides where it provides any, and the reel's link when one is
hosted. Newest first is the page's job, not this script's.
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import script as script_mod, story as story_mod  # noqa: E402

COVERED = ROOT / 'assets' / 'covered.json'
NPT = datetime.timezone(datetime.timedelta(hours=5, minutes=45))


def entry_from(story, reel=None, day=None):
    cards = story['cards']
    quote = ''
    for card in cards:
        if card.get('type') in script_mod.QUOTE_TYPES:
            quote = script_mod.card_text(card).strip().strip('"“”')
            break
    law_at = next((i for i, c in enumerate(cards) if c.get('type') in script_mod.QUOTE_TYPES),
                  None)
    meaning = ''
    if law_at is not None:
        after = [script_mod.card_text(c) for c in cards[law_at + 1:] if c.get('type') != 'end']
        # main 2026-12-19: the page says what it means for a person in their own life. A line
        # that speaks to the viewer comes first; the "X भनेको ..." gloss is the fallback.
        spoken_to = [t for t in after if 'तिमी' in t or 'तपाईं' in t]
        gloss = [t for t in after if 'भनेको' in t or 'मतलब' in t]
        meaning = (spoken_to or gloss or after or [''])[0]
    steps = []
    for card in cards:
        if card.get('steps'):
            steps = [{'text': s['text'], 'from': s['from']} for s in card['steps']]
    article = story.get('article') or {}
    return {
        'number': story.get('source_article') or article.get('ghost') or '',
        'clause': article.get('citation') or article.get('number') or '',
        'heading': article.get('heading') or '',
        'quote': quote,
        'meaning': meaning,
        'steps': steps,
        'reel': reel or '',
        'date': (day or datetime.datetime.now(NPT)).strftime('%Y-%m-%d'),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='Add a covered article to the page.')
    ap.add_argument('story_dir')
    ap.add_argument('--reel', default='', help='the hosted reel URL, when there is one')
    args = ap.parse_args(argv)

    story = story_mod.load(Path(args.story_dir) / 'story.json')
    entry = entry_from(story, reel=args.reel)
    if not entry['quote']:
        print('cover: %s has no quote card, so it is not added' % args.story_dir)
        return 1
    data = {'entries': []}
    if COVERED.is_file():
        data = json.loads(COVERED.read_text(encoding='utf-8'))
    rows = [r for r in data.get('entries') or [] if str(r.get('number')) != str(entry['number'])]
    rows.append(entry)
    data['entries'] = rows
    COVERED.parent.mkdir(parents=True, exist_ok=True)
    COVERED.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('covered: %s %s (%d entries)' % (entry['clause'], entry['number'], len(rows)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
