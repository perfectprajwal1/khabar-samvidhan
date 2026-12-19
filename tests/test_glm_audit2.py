# -*- coding: utf-8 -*-
"""GLM's second audit: one offline test per item."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import repair, script  # noqa: E402

QUEUE = json.loads((ROOT / 'articles.json').read_text(encoding='utf-8'))


def phrase(text, a, b):
    return {'type': 'phrase', 'in': a, 'out': b, 'beats': [{'text': text, 'at': a + 0.1}]}


def one(cards, sid='x'):
    return {'id': sid, 'fps': 30, 'band': 960, 'voice': 'v.ogg',
            'article': {'number': '२४', 'heading': 'h', 'citation': 'c'}, 'cards': cards}


def test_every_usable_article_has_a_why_line():
    """The writer's prompt needs "why"; without it the pick crashed and re-picked forever."""
    missing = [a['number'] for a in QUEUE['articles']
               if a.get('usable', True) and not str(a.get('why') or '').strip()]
    assert missing == []


def test_verify_articles_refuses_a_usable_entry_without_a_why(tmp_path):
    from pipeline import timing
    saved = timing.voice_seconds          # verify_articles patches it at import time
    spec = importlib.util.spec_from_file_location(
        'verify_articles', str(ROOT / 'scripts' / 'verify_articles.py'))
    va = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(va)
    timing.voice_seconds = saved
    queue = json.loads(json.dumps(QUEUE))
    queue['articles'] = [a for a in queue['articles'] if a.get('usable', True)][:1]
    queue['articles'][0].pop('why', None)
    path = tmp_path / 'bank.json'
    path.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    assert va.main(['--queue', str(path)]) == 1


def test_a_re_made_old_article_loses_the_waiver():
    """The waiver is the story's own legacy flag, and build_story never writes it."""
    old = json.loads((ROOT / 'stories' / 'dhara24' / 'story.json').read_text(encoding='utf-8'))
    assert old.get('legacy'), 'the shipped story keeps its waiver in its own file'
    remade = dict(old)
    remade.pop('legacy', None)
    remade.pop('legacy_reason', None)
    assert script.waived(remade) == frozenset()
    assert script.waived(old)


def test_the_card_count_merge_never_touches_the_law_card():
    cards = [phrase('कसैले दुख दियो भने के गर्छौ?', 0.0, 2.0),
             phrase('धारा एक्काइस, हाम्रो संविधानमा यस्तो छ।', 2.0, 4.0),
             {'type': 'law', 'in': 4.0, 'out': 7.0, 'kicker': 'धारा २१(१)',
              'beats': [{'text': '"अपराध पीडितलाई जानकारी पाउने हक हुनेछ ।"', 'at': 4.1}]}]
    for i in range(9):
        cards.append(phrase('यो कुरा सबैले जान्नुपर्छ।', 7.0 + i, 8.0 + i))
    cards.append({'type': 'end', 'in': 20.0, 'out': 21.0})
    story = one(cards)
    repair._round(story, script.problems(story), None)
    laws = [c for c in story['cards'] if c.get('type') == 'law']
    assert len(laws) == 1
    assert 'अपराध पीडितलाई जानकारी पाउने हक हुनेछ ।' in script.card_text(laws[0])


def test_a_word_that_only_looks_like_हक_is_not_the_right():
    """सहकर्मी contains हक; the opening check matches the word, not the substring."""
    cards = [phrase('सहकर्मीसँग काम गर्दा दुख पाइयो?', 0.0, 2.0),
             phrase('धारा एक्काइस, हाम्रो संविधानमा यस्तो छ।', 2.0, 4.0),
             {'type': 'law', 'in': 4.0, 'out': 7.0, 'kicker': 'धारा २१(१)',
              'beats': [{'text': '"अपराध पीडितलाई जानकारी पाउने हक हुनेछ ।"', 'at': 4.1}]}]
    codes = [p.code for p in script.problems(one(cards))]
    assert 'opening' not in codes, codes


def test_गर्न_पाइने_is_a_stop():
    cards = [phrase('तिमी काममा गयौ, काम दिएनन्?', 0.0, 2.0),
             phrase('धारा एक्काइस, हाम्रो संविधानमा यस्तो छ।', 2.0, 4.0),
             {'type': 'law', 'in': 4.0, 'out': 7.0, 'kicker': 'धारा २१(१)',
              'beats': [{'text': '"अपराध पीडितलाई जानकारी पाउने हक हुनेछ ।"', 'at': 4.1}]},
             phrase('कसैलाई पनि यसो गर्न पाइने छैन।', 7.0, 9.0)]
    codes = [p.code for p in script.problems(one(cards))]
    assert 'written' in codes, codes


def test_the_explanation_has_to_name_a_word_of_the_article():
    cards = [phrase('तिमी काममा गयौ, काम दिएनन्?', 0.0, 2.0),
             phrase('धारा एक्काइस, हाम्रो संविधानमा यस्तो छ।', 2.0, 4.0),
             {'type': 'law', 'in': 4.0, 'out': 7.0, 'kicker': 'धारा २१(१)',
              'beats': [{'text': '"अपराध पीडितलाई जानकारी पाउने हक हुनेछ ।"', 'at': 4.1}]},
             phrase('दया भनेको अरूको दुखमा सघाउनु हो।', 7.0, 9.0)]
    probs = [p for p in script.problems(one(cards)) if p.code == 'explain']
    assert probs, 'a card that explains a word the article never uses must be refused'

    cards[3] = phrase('पीडित भनेको दुख पाएको मान्छे हो।', 7.0, 9.0)
    probs = [p for p in script.problems(one(cards)) if p.code == 'explain']
    assert probs == [], [p.message for p in probs]
