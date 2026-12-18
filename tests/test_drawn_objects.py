"""The drawn object layer: which card draws what, when it lands, and where it sits.

Offline, like the rest of the suite: no network, no model, no key. The drawings
themselves are rendered into memory and measured, not compared as files.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import compose, drawn, drawn_objects, story as story_mod, timing  # noqa: E402

DHARA36 = ROOT / 'stories' / 'dhara36' / 'story.json'


def card(text, ctype='phrase', at=0.0, words=None, **kw):
    c = {'type': ctype, 'in': at, 'out': at + 3.0,
         'beats': [{'text': text, 'at': at + 0.1, 'words': words or []}]}
    c.update(kw)
    return c


def story(cards):
    return {'id': 't', 'fps': 30, 'band': 960, 'cards': cards}


class TestPick:
    def test_the_approved_reel_is_reproduced_card_for_card(self):
        """The eight lines of dhara 36, and the drawing pk approved on each."""
        approved = [
            ('घरको चामल सकियो, अनि उसले ऋण गर्नुपर्यो ।', 'sack'),
            ('हामी भन्छौं, खाना आफ्नै कमाइको कुरा हो ।', 'coin'),
            ('धारा ३६ भन्छ, प्रत्येक नागरिकलाई खाद्य सम्बन्धी हक हुनेछ ।', None),
            ('भात पस्किने बेला पनि तपाईंसँग संविधान छ ।', 'plate'),
            ('भोकले ज्यान जाने अवस्थाबाट जोगाउने हक पनि त्यही धारामा छ ।', 'shield'),
            ('भोकमरीमा राज्यले जोगाउनुपर्छ भनेको कानुन हो ।', 'bowl'),
            ('कोही भोकै बस्न लाग्दा भन्नु, धारा ३६ ले खाना हक भनेको छ ।', 'bubble'),
            ('', None),
        ]
        for text, want in approved:
            got = drawn_objects.pick(text)[0]
            if want is None:
                assert got != 'bubble' or 'भन्नु' in text
            else:
                assert got == want, text

    def test_no_trigger_draws_nothing(self):
        assert drawn_objects.pick('आजको मौसम राम्रो छ') == (None, None)
        assert drawn_objects.pick('') == (None, None)

    def test_a_report_is_not_a_call_to_speak(self):
        assert drawn_objects.pick('उनीहरू भन्छन् यो ठीक छ')[0] != 'bubble'

    def test_trigger_matches_at_the_start_of_a_word(self):
        assert drawn_objects.pick('राज्यले जोगाउनुपर्छ')[0] == 'shield'
        assert drawn_objects.pick('अन्जोगाउने कुरा')[0] is None

    def test_hunger_and_a_right_draws_the_shield(self):
        assert drawn_objects.pick('भोकले ज्यान जाने अवस्थाबाट जोगाउने हक पनि')[0] == 'shield'


class TestRules:
    def test_the_law_card_and_the_closing_card_stay_clean(self):
        s = story([card('चामल सकियो'), card('धारा ३६ भन्छ', 'law'), card('अन्त्य', 'end')])
        log = drawn_objects.assign(s)
        assert s['cards'][0]['drawn']['kind'] == 'sack'
        assert 'drawn' not in s['cards'][1]
        assert 'drawn' not in s['cards'][2]
        assert [r['rule'] for r in log] == ['ok', 'law-card', 'close']

    def test_a_card_that_draws_its_own_shape_gets_nothing(self):
        for ctype in ('fee', 'count', 'struck', 'rule'):
            s = story([card('चामल सकियो', ctype), card('अन्त्य', 'end')])
            drawn_objects.assign(s)
            assert 'drawn' not in s['cards'][0], ctype

    def test_never_twice_in_a_row(self):
        s = story([card('भोकमरीमा जोगाउनुपर्छ'), card('भोकले ज्यान जान्छ'),
                   card('चामल सकियो'), card('अन्त्य', 'end')])
        log = drawn_objects.assign(s)
        assert s['cards'][0]['drawn']['kind'] == 'bowl'
        assert 'drawn' not in s['cards'][1]
        assert log[1]['rule'] == 'repeat'

    def test_cap(self):
        titles = ['चामल सकियो', 'खाना पस्किने', 'रुपैयाँ मूल्य', 'भोकमरी',
                  'चामल सकियो', 'खाना पस्किने', 'रुपैयाँ मूल्य', 'अन्त्य']
        s = story([card(t) for t in titles[:-1]] + [card('अन्त्य', 'end')])
        log = drawn_objects.assign(s)
        assert len([r for r in log if r['drawn']]) == drawn_objects.MAX_PER_REEL
        assert 'cap' in [r['rule'] for r in log]

    def test_every_card_gets_a_log_row(self):
        s = story([card('चामल सकियो'), card('अन्त्य', 'end')])
        log = drawn_objects.assign(s)
        assert len(log) == 2
        assert drawn_objects.summarise(log).startswith('Drawn objects:')


class TestLanding:
    def test_lands_on_the_word_that_carries_it(self):
        words = [{'text': 'घरको', 'at': 0.0, 'end': 0.3},
                 {'text': 'चामल', 'at': 1.25, 'end': 1.7},
                 {'text': 'सकियो', 'at': 2.0, 'end': 2.4}]
        c = card('घरको चामल सकियो', words=words)
        assert drawn_objects.landing(c, 'sack') == pytest.approx(1.25)

    def test_falls_back_to_the_card_start(self):
        c = card('भोकमरीमा जोगाउनुपर्छ', at=4.0)
        c['beats'][0].pop('words')
        assert drawn_objects.landing(c, 'bowl') == pytest.approx(4.1)


class TestDrawing:
    def test_every_object_draws_and_settles(self):
        for kind in drawn.KINDS:
            images, w, h = drawn.sequence(kind, scale=0.5, frames=6)
            assert len(images) == 6 and w > 20 and h > 10, kind
            # the last frame has more ink than the first: the object actually drew itself
            first = sum(images[0].getchannel('A').tobytes())
            last = sum(images[-1].getchannel('A').tobytes())
            assert last > first, kind

    def test_unknown_object_is_an_error_not_a_blank(self):
        with pytest.raises(KeyError):
            drawn.sequence('unicorn')


class TestOnTheCard:
    """The dhara 36 story through the real composer: the slot, the layer, the log."""

    @pytest.fixture(scope='class')
    @classmethod
    def built(cls):
        s = story_mod.load(str(DHARA36))
        tl = timing.Timeline(s, True)
        log = drawn_objects.assign(s)
        comp, layers = compose.build(s, tl)
        return s, tl, log, comp, layers

    def test_six_of_eight_cards_draw(self, built):
        s, tl, log, comp, layers = built
        drawn_cards = [c for c in s['cards'] if c.get('drawn')]
        assert [c['drawn']['kind'] for c in drawn_cards] == [
            'sack', 'coin', 'plate', 'shield', 'bowl', 'bubble']

    def test_the_drawing_never_sits_on_the_type(self, built):
        s, tl, log, comp, layers = built
        for entry in comp.drawn_log:
            assert entry['rule'] == 'ok', entry
            assert entry['y'] >= entry['ink_bottom'] + 20, entry
            assert entry['y'] + entry['h'] <= tl.band, entry

    def test_a_card_without_a_drawing_gets_no_drawing_layer(self, built):
        s, tl, log, comp, layers = built
        counted = [l for l in layers if l.mode == 'count' and l.images]
        assert len(counted) == len([c for c in s['cards'] if c.get('drawn')])

    def test_the_layer_holds_after_the_reveal(self, built):
        s, tl, log, comp, layers = built
        first = [c for c in s['cards'] if c.get('drawn')][0]
        layer = [l for l in layers if l.mode == 'count' and abs(l.tin - first['drawn']['at']) < 1e-6][0]
        assert layer.tout == pytest.approx(first['out'])
        assert len(layer.images) > 1
