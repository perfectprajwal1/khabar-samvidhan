#!/usr/bin/env python3
"""Prove the article bank before any run uses it.

    python3 scripts/verify_articles.py

Every quote in `articles.json` is checked three ways, and the run stops if any of them
fails:

1. **The heading is the printed heading.** `<number>. <heading>` must appear in the
   source text, so a heading cannot be retyped or invented.
2. **The quote is in the source, character for character.** The quote must be an exact
   substring of `assets/source/constitution-2081-bhadra.nep.txt`, the reviewed text of the
   Law Commission PDF the reel quotes from. No whitespace folding, no normalisation: if a
   character differs the check fails and says which one.
3. **The law card holds it.** The story is built the way a run builds it
   (`scripts/write_script.build_story`), and `pipeline.compose` must lay the law card
   inside the 960 px band with no two elements sharing pixels - the same gate a run passes.
   A quote that fails here would stop the reel after the voice had been paid for.

An article marked `usable: false` must carry no quote and must say why. It is skipped by
`scripts/pick_article.py`, so the queue moves past it instead of stalling on it.

Exit 0 when every entry passes, 1 with one line per failure.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import compose, timing  # noqa: E402

QUEUE = ROOT / 'articles.json'
TEXT = ROOT / 'assets' / 'source' / 'constitution-2081-bhadra.nep.txt'
VOICE = ROOT / 'stories' / 'dhara24' / 'voice.ogg'

# The take has nothing to do with whether the card holds the type, and the check must run
# with no audio and no network, so the voice length is not read here.
timing.voice_seconds = lambda path: 0.0

LINES = ['तिम्रो साथीलाई काममा भेदभाव भयो भने?', 'यो कुरा सबैले जान्नुपर्छ।',
         'भेदभाव भनेको उस्तै अवस्थामा फरक व्यवहार गर्नु हो।', 'तिमीलाई पनि त्यही हक छ।']


def load_writer():
    spec = importlib.util.spec_from_file_location(
        'write_script', str(ROOT / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def card_holds(ws, quote):
    """(ok, blocks, detail): the law card a run would build, laid by the real composer."""
    article = {'number': '१', 'heading': 'हक', 'clause': 'धारा १(१)', 'quote': quote}
    story = ws.build_story('verify', article, LINES, 'क्याप्सन।')
    story['voice'] = str(VOICE)
    # a clause too long for one card is set over more than one (main 2026-12-19), so every
    # law card the quotation produced is checked
    law_cards = [c for c in story['cards'] if c.get('type') == 'law']
    blocks = sum(len(card['beats']) for card in law_cards)
    try:
        comp, _layers = compose.build(story, timing.Timeline(story, False))
    except Exception as exc:                 # noqa: BLE001 - a refusal is a failure
        return False, blocks, '%s: %s' % (type(exc).__name__,
                                          str(exc).split('\n')[0][:120])
    hits = compose.overlaps(comp)
    if hits:
        return False, blocks, '%s and %s share pixels on the card' % hits[0]
    return True, blocks, '%d block%s' % (blocks, '' if blocks == 1 else 's')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Prove the article bank against the source text.')
    ap.add_argument('--queue', default=str(QUEUE),
                    help='the article bank to check (default: articles.json)')
    args = ap.parse_args(argv)
    queue = json.loads(Path(args.queue).read_text(encoding='utf-8'))
    text = TEXT.read_text(encoding='utf-8')
    ws = load_writer()
    articles = queue['articles']
    used = set(queue.get('used') or [])

    failures = []
    lines = []
    numbers = [a['number'] for a in articles]
    if len(set(numbers)) != len(numbers):
        failures.append('a number appears twice in the bank')
    if numbers != sorted(numbers, key=lambda n: int(n.translate(str.maketrans(
            '०१२३४५६७८९', '0123456789')))):
        failures.append('the articles are not in ascending order')

    for art in articles:
        number = art['number']
        heading = str(art.get('heading') or '')
        if not heading:
            failures.append('%s: no heading' % number)
        elif ('%s. %s' % (number, heading)) not in text:
            failures.append('%s: the heading is not printed that way in the source' % number)

        quote = art.get('quote')
        if not art.get('usable', True):
            if quote:
                failures.append('%s: marked not usable but carries a quote' % number)
            if not str(art.get('reason') or '').strip():
                failures.append('%s: marked not usable with no reason' % number)
            lines.append('%s  not usable  %s' % (number, str(art.get('reason'))[:100]))
            continue
        if not quote:
            failures.append('%s: usable but has no quote' % number)
            continue
        if quote not in text:
            at = next((i for i, ch in enumerate(quote)
                       if i >= len(text) or text[i] != ch), 0)
            failures.append('%s: the quote is not in the source text character for '
                            'character (first difference at character %d)' % (number, at))
            continue
        if not str(art.get('clause') or '').strip():
            failures.append('%s: no clause label' % number)
        if not str(art.get('why') or '').strip():
            # main 2026-12-19 (GLM audit): the writer's prompt needs "why"; without it the
            # pick crashed, the claim was released and the same article was picked forever
            failures.append('%s: usable but has no "why" line for the writer' % number)
            continue
        # main 2026-12-19: the gate answers a comment with every clause of the article, so
        # every one of them has to be in the source text too, and the first is the quote.
        clauses = art.get('clauses')
        if clauses is not None:
            if not isinstance(clauses, list) or not clauses:
                failures.append('%s: clauses is not a non-empty list' % number)
                continue
            if str(clauses[0]) != quote:
                failures.append('%s: the first clause is not the quote' % number)
                continue
            missing = [c for c in clauses if str(c) not in text]
            if missing:
                failures.append('%s: a clause is not in the source text: %r'
                                % (number, str(missing[0])[:40]))
                continue
        ok, blocks, detail = card_holds(ws, quote)
        if not ok:
            failures.append('%s: the law card cannot set the clause (%s)' % (number, detail))
            continue
        lines.append('%s  %-11s %3d chars, %s' % (number, art['clause'], len(quote), detail))

    for number in used:
        if number not in numbers:
            failures.append('%s is marked used but is not in the bank' % number)

    for line in lines:
        print(line)
    usable = sum(1 for a in articles if a.get('quote'))
    print('%d articles: %d usable, %d not usable, %d already used'
          % (len(articles), usable, len(articles) - usable, len(used & set(numbers))))
    if failures:
        print('')
        for failure in failures:
            print('FAIL %s' % failure)
        print('VERIFY FAILED: %d problem%s. A run must not use this bank.'
              % (len(failures), '' if len(failures) == 1 else 's'))
        return 1
    print('VERIFY PASSED: every quote is in the source text and every law card holds it.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
