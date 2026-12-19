#!/usr/bin/env python3
"""List every place a quote and its page's raw OCR disagree.

    python3 scripts/check_quotes_against_ocr.py

The OCR is not the page, so a disagreement is not proof that the bank is wrong - most of
them are OCR errors the transcription already fixed. But every error in the bank shows up
here, so this is the short list a person reads at zoom on the page image.

Exit 0 always: this is a reading aid, not a gate. `verify_articles.py` is the gate.
"""
import difflib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / 'articles.json'
OCR = ROOT / 'assets' / 'source' / 'ocr-raw'


def squash(text):
    return re.sub(r'\s+', '', text)


def main():
    queue = json.loads(QUEUE.read_text(encoding='utf-8'))
    pages = {}
    for art in queue['articles']:
        quote = art.get('quote')
        if not quote:
            continue
        page = art.get('page')
        path = OCR / ('page-%02d.txt' % page) if page else None
        if not path or not path.exists():
            print('%s: no OCR on file for its page' % art['number'])
            continue
        if page not in pages:
            pages[page] = squash(path.read_text(encoding='utf-8'))
        ocr = pages[page]
        text = squash(quote)
        best = None
        for start in range(0, max(1, len(ocr) - len(text) + 1)):
            window = ocr[start:start + len(text)]
            ratio = difflib.SequenceMatcher(None, window, text, autojunk=False).ratio()
            if best is None or ratio > best[0]:
                best = (ratio, start)
        ratio, start = best
        window = ocr[start:start + len(text)]
        diffs = []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
                None, window, text, autojunk=False).get_opcodes():
            if tag == 'equal':
                continue
            diffs.append('%s OCR[%s] BANK[%s]' % (tag, window[i1:i2], text[j1:j2]))
        print('%s p%s %.2f  %s' % (art['number'], page, ratio,
                                   ' | '.join(diffs) if diffs else 'identical to the OCR'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
