"""The quote is the centrepiece: it is never set smaller than a body line, and a clause that
will not fit the panel stops the build instead of shrinking."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import compose, story as story_mod, timing  # noqa: E402
from pipeline.story import StoryError  # noqa: E402


def sizes(story):
    comp, _layers = compose.build(story, timing.Timeline(story, False))
    return comp.sizes


def test_the_quote_is_the_largest_text_on_the_card():
    story = story_mod.load(str(ROOT / 'stories' / 'dhara24' / 'story.json'))
    rows = sizes(story)
    law = [size for _t, size, kind in rows if kind == 'law']
    body = [size for _t, size, kind in rows if kind == 'body']
    assert law and body
    assert min(law) >= max(body), (law, body)


def test_a_clause_too_long_for_the_panel_stops_the_build():
    """At the body size a very long clause needs more lines than the panel holds: the reel
    stops and the article needs a shorter sub-clause, rather than the quote shrinking."""
    long_clause = ('प्रत्येक नागरिकलाई कानूनको अधीनमा रही सम्पत्ति आर्जन गर्ने, भोग गर्ने, '
                   'बेचबिखन गर्ने, व्यावसायिक लाभ प्राप्त गर्ने र सम्पत्तिको अन्य कारोबार '
                   'गर्ने हक हुनेछ ।')
    card = {'type': 'law', 'in': 0.0, 'out': 4.0, 'kicker': 'धारा २५(१)',
            'beats': [{'text': '"%s"' % long_clause, 'at': 0.1}]}
    story = {'id': 'x', 'fps': 30, 'band': 960, 'voice': 'voice.ogg',
             'article': {'number': 'धारा २५'},
             'cards': [card, {'type': 'end', 'in': 4.0, 'out': 5.0}]}
    with pytest.raises(StoryError):
        sizes(story)


def test_no_two_elements_share_pixels_on_a_card():
    """main 2026-12-19: the badge sat on the article label. The layout records every box it
    draws, so this is checked once for every card rather than pair by pair."""
    story = story_mod.load(str(ROOT / 'stories' / 'dhara24' / 'story.json'))
    comp, _layers = compose.build(story, timing.Timeline(story, False))
    assert compose.overlaps(comp) == []


def test_a_kicker_on_the_badge_is_caught():
    comp = type('C', (), {'boxes': [('mark', 84, 88, 79, 50, 0.0, 1e9),
                                    ('kicker', 80, 100, 300, 40, 1.0, 3.0)]})()
    assert compose.overlaps(comp) == [('mark', 'kicker')]
    # the same two, but never on screen together, are not a collision
    comp2 = type('C', (), {'boxes': [('mark', 84, 88, 79, 50, 0.0, 1e9),
                                     ('kicker', 80, 100, 300, 40, 0.0, 0.0)]})()
    assert compose.overlaps(comp2) == []


def test_a_94_character_clause_steps_down_to_fit_the_band():
    """धारा २७'s whole clause fits the law card at a smaller size, not by shortening it.

    The size picker chooses by line count, and a line is taller than 1.16 of its size, so
    this clause fitted the line cap and still drew 986 px tall in a 960 px band. It was
    marked unusable in the bank because of it.
    """
    import importlib.util

    from pipeline import timing
    saved = timing.voice_seconds          # verify_articles patches it at import time
    spec = importlib.util.spec_from_file_location(
        'verify_articles', str(ROOT / 'scripts' / 'verify_articles.py'))
    va = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(va)
    quote = ('प्रत्येक नागरिकलाई आफ्नो वा सार्वजनिक सरोकारको कुनै पनि विषयको सूचना माग्ने र '
             'पाउने हक हुनेछ ।')
    try:
        # the card is laid without a take, the way verify_articles lays it
        ok, blocks, detail = va.card_holds(va.load_writer(), quote)
    finally:
        timing.voice_seconds = saved
    assert ok, detail
    assert blocks == 1
