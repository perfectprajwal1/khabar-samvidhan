"""The comment gate: one sentence on the card and in every caption, and the article text.

The reply itself is scripts/comments_bot.py, which another agent owns. This file checks the
side the reel chain owns: gate.json, the article bank and the caption.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINE = 'यो धारा र अब के गर्ने जान्न कमेन्टमा khabarminute लेख्नुस्।'
LINK = 'https://lawcommission.gov.np/content/13437/the-constitution-of-nepal/'


def gate():
    return json.loads((ROOT / 'assets' / 'gate.json').read_text(encoding='utf-8'))


def bank():
    return json.loads((ROOT / 'articles.json').read_text(encoding='utf-8'))['articles']


def test_one_sentence_and_no_promise():
    g = gate()
    assert g['line'] == LINE
    assert g['link'] == LINK
    assert g['enabled'] is False, 'the gate is off until pk says go'
    assert 'promise' not in g, 'nothing may promise a message that no code sends'
    assert 'card' not in g, 'the card line is the same line, not a second one'


def test_publish_appends_the_line_and_nothing_else():
    source = (ROOT / 'scripts' / 'publish.py').read_text(encoding='utf-8')
    assert 'gate_line' in source
    assert 'promises' not in source, 'the per-channel promises are gone'


def test_the_first_clause_is_the_quote():
    for article in bank():
        clauses = article.get('clauses')
        if clauses:
            assert clauses[0] == article['quote'], article['number']


def test_dhara_36_carries_all_three_clauses():
    article = next(a for a in bank() if a['number'] == '३६')
    assert len(article['clauses']) == 3
    assert article['clauses'][0].startswith('प्रत्येक नागरिकलाई खाद्य सम्बन्धी हक')
