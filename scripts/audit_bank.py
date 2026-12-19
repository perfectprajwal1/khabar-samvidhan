#!/usr/bin/env python3
"""Every article in the bank, through every offline check, in one table.

    python3 scripts/audit_bank.py

No network, no model, no paid call. What it runs, per article:

1. **quote** — the quote is in the source text character for character, and the heading is
   printed the way the bank writes it (`scripts/verify_articles.py`'s own checks).
2. **card** — the law card a run would build, laid by the real composer, with no two
   elements sharing pixels.
3. **lead** — the line before the quote exists in spoken form (a number with no spoken form
   built a blank card).
4. **script** — the class 6 rule (`pipeline/script.py`) on the story saved for that article,
   where one exists.
5. **sync** — the card edges against the saved take, where a take exists.

Exit 0 when nothing fails.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import align as align_mod, script as script_mod, story as story_mod  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


va = load('verify_articles', ROOT / 'scripts' / 'verify_articles.py')
ws = va.load_writer()

DIGITS = str.maketrans('०१२३४५६७८९', '0123456789')


def stories_by_clause():
    """Every saved story, keyed by its article's clause."""
    out = {}
    for path in sorted((ROOT / 'stories').glob('*/story.json')):
        try:
            story = story_mod.load(path)
        except Exception:                    # noqa: BLE001 - a broken story is reported later
            out.setdefault('?', []).append((path, None))
            continue
        art = story.get('article') or {}
        clause = str(art.get('citation') or '').split('·')[-1].strip()
        out.setdefault(clause, []).append((path, story))
    return out


def main(argv=None):
    queue = json.loads((ROOT / 'articles.json').read_text(encoding='utf-8'))
    text = va.TEXT.read_text(encoding='utf-8')
    articles = queue['articles']
    saved = stories_by_clause()

    rows = []
    for art in articles:
        number = art['number']
        clause = str(art.get('clause') or '').strip()
        quote = art.get('quote')
        row = {'number': number, 'clause': clause}

        # 1. quote and heading, the bank's own two checks
        if not art.get('usable', True):
            row['quote'] = ('skip', 'not usable: %s' % str(art.get('reason'))[:60])
        elif not quote:
            row['quote'] = ('FAIL', 'usable with no quote')
        elif quote not in text:
            row['quote'] = ('FAIL', 'not in the source text character for character')
        elif ('%s. %s' % (number, art.get('heading') or '')) not in text:
            row['quote'] = ('FAIL', 'the heading is not printed that way in the source')
        else:
            row['quote'] = ('pass', '')

        # 2. the law card a run would build
        if art.get('usable', True) and quote:
            ok, blocks, detail = va.card_holds(ws, quote)
            row['card'] = ('pass' if ok else 'FAIL', detail)
        else:
            row['card'] = ('skip', 'no quote')

        # 3. the line before the quote
        try:
            line = script_mod.lead_line(clause or number)
            row['lead'] = ('pass', '') if line else ('FAIL', 'blank line')
        except story_mod.StoryError as exc:
            row['lead'] = ('FAIL', str(exc)[:90])

        # 4. the class 6 rule, on the story saved for this clause
        found = saved.get(clause) or []
        if not found:
            row['script'] = ('none', 'no script saved for this article')
        else:
            codes = set()
            for _path, story in found:
                if story is None:
                    codes.add('story will not load')
                    continue
                codes |= {p.code for p in script_mod.problems(story)}
            row['script'] = ('pass', '') if not codes else ('FAIL', ', '.join(sorted(codes)))

        # 5. the saved take, against the cards
        takes = [(p, s) for p, s in found if s is not None
                 and (p.with_name('voice.ogg')).exists()
                 and (p.with_name('voice.ogg')).stat().st_size > 0]
        if not takes:
            row['sync'] = ('none', 'no take saved for this article')
        else:
            problems = []
            for _path, story in takes:
                try:
                    aligned = align_mod.align(story)
                    problems += align_mod.check(story, aligned)
                except story_mod.StoryError as exc:
                    problems.append(str(exc).split('\n')[0][:90])
            row['sync'] = ('pass', '') if not problems else ('FAIL', '; '.join(problems[:2]))
        rows.append(row)

    # the table
    rules = ['quote', 'card', 'lead', 'script', 'sync']
    print('%-6s %-12s %s' % ('article', 'clause', '  '.join('%-7s' % r for r in rules)))
    for row in rows:
        print('%-6s %-12s %s' % (row['number'], row['clause'],
                                 '  '.join('%-7s' % row[r][0] for r in rules)))
    print()
    failed = 0
    for rule in rules:
        ok = sum(1 for r in rows if r[rule][0] == 'pass')
        bad = [r for r in rows if r[rule][0] == 'FAIL']
        none = sum(1 for r in rows if r[rule][0] in ('none', 'skip'))
        print('%-7s pass %-3d fail %-3d not run %-3d' % (rule, ok, len(bad), none))
        for r in bad:
            failed += 1
            print('        %s %s: %s' % (r['number'], r['clause'], r[rule][1]))
    return 0 if not failed else 1


if __name__ == '__main__':
    raise SystemExit(main())
