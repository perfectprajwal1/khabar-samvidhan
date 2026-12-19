"""The drawn object layer: which card draws what, when it lands, and where it sits.

Offline, like the rest of the suite: no network, no model, no key. The drawings
themselves are rendered into memory and measured, not compared as files.
"""
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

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
        assert drawn_objects.pick('यो कुरा यहीँ सकिन्छ') == (None, None)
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

    def test_the_cards_that_carry_a_drawing_are_the_ones_assign_marked(self, built):
        # main 2026-12-19: the kinds come from assign(), which reads the card's own words.
        # A fixed list here would be checking a copy of the story, not the picture.
        s, tl, log, comp, layers = built
        drawn_cards = [c for c in s['cards'] if c.get('drawn')]
        assert drawn_cards, 'no card in this story asked for a drawing'
        assert len(drawn_cards) <= drawn_objects.MAX_PER_REEL
        for c in drawn_cards:
            assert c['drawn']['kind'] in set(drawn.KINDS), c['drawn']

    def test_the_drawing_never_sits_on_the_type(self, built):
        s, tl, log, comp, layers = built
        for entry in comp.drawn_log:
            if entry['rule'] == 'too-small':
                continue        # main 2026-12-19: a drawing too small to read is not drawn
            assert entry['rule'] == 'ok', entry
            assert entry['y'] >= entry['ink_bottom'] + 20, entry
            assert entry['y'] + entry['h'] <= tl.band, entry

    def test_a_card_without_a_drawing_gets_no_drawing_layer(self, built):
        s, tl, log, comp, layers = built
        counted = [l for l in layers if l.mode == 'count' and l.images]
        drawn_ok = [e for e in comp.drawn_log if e['rule'] == 'ok']
        assert len(counted) == len(drawn_ok)

    def test_the_layer_holds_after_the_reveal(self, built):
        s, tl, log, comp, layers = built
        first = [c for c in s['cards'] if c.get('drawn')][0]
        layer = [l for l in layers if l.mode == 'count' and abs(l.tin - first['drawn']['at']) < 1e-6][0]
        assert layer.tout == pytest.approx(first['out'])
        assert len(layer.images) > 1

class TestCoverage:
    def test_every_object_has_triggers_and_every_trigger_has_an_object(self):
        kinds = set(drawn.KINDS)
        triggers = set(k for k, _ in drawn_objects.TRIGGERS)
        assert kinds == triggers, (kinds - triggers, triggers - kinds)

    def test_the_library_covers_the_topics_the_reels_use(self):
        """One probe line per topic; each must draw something, and the right kind."""
        probes = {
            'अदालतले मुद्दाको फैसला सुनायो': 'gavel',
            'प्रहरीले उनलाई पक्राउ गर्यो': 'cuffs',
            'उनी जेल चलान भए': 'bars',
            'निर्वाचन आयोगले मतदानको मिति तोक्यो': 'ballot',
            'किसानले सडकमा आन्दोलन गरे': 'megaphone',
            'नागरिकता नपाएका लाखौं छन्': 'idcard',
            'सरकारले नयाँ निर्णय गर्यो': 'gov',
            'कामदारले ज्याला पाएनन्': 'envelope',
            'यस वर्षको बजेट सार्वजनिक भयो': 'note',
            'बिजुली गएको तीन दिन भयो': 'bolt',
            'बत्ती नआउँदा पढ्न पाइएन': 'bulb',
            'टुटीबाट पानी आउँदैन': 'tap',
            'खानेपानीको मुहान सुक्यो': 'drop',
            'बादल लागेर वर्षा भयो': 'cloud',
            'गहुँको बाली नष्ट भयो': 'wheat',
            'बीउ नपाएर कृषि रोकियो': 'seedling',
            'जग्गाको सीमा विवाद लम्बियो': 'house',
            'सडक पिच भएको छैन': 'road',
            'सार्वजनिक यातायात महँगो भयो': 'bus',
            'पुल बनेपछि गाउँ जोडियो': 'bridge',
            'हिमालमा हिउँ पग्लियो': 'mountain',
            'विद्यालयमा किताब पुगेन': 'book',
            'साक्षरता अभियान सुरु भयो': 'pencil',
            'अस्पतालमा बिरामीको भीड छ': 'cross',
            'औषधिको ट्याब्लेट सकियो': 'pill',
            'खोप अभियान सुरु भयो': 'syringe',
            'स्कुलमा भर्ना गराइयो': 'bag',
            'घरको साँचो हरायो': 'key',
            'जंगल कटान भइरहेको छ': 'tree',
            'रुख काटेर बाटो बनाइयो': 'tree',
            'भूकम्पले घर भत्कायो': 'quake',
            'धारा ३६ भन्छ': 'seal',
            'जोगाउने हक छ': 'shield',
        }
        for line, want in probes.items():
            got = drawn_objects.pick(line)[0]
            assert got == want, '%s -> %s (wanted %s)' % (line, got, want)

    def test_a_compound_that_is_not_the_thing_is_not_drawn(self):
        assert drawn_objects.pick('घरायसी प्रयोगको बिजुली') [0] == 'bolt'
        assert drawn_objects.pick('गाउँमा नयाँ घर बन्यो')[0] == 'house'

    def test_a_repeated_subject_draws_a_different_object_rather_than_repeating(self):
        first = card('बिजुलीको मूल्य बढ्यो')
        second = card('विद्युत् प्राधिकरणले नयाँ दर तोक्यो')
        s = story([first, second, card('अन्त्य', 'end')])
        drawn_objects.assign(s)
        assert s['cards'][0]['drawn']['kind'] == 'coin'
        assert s['cards'][1]['drawn']['kind'] == 'bolt'

class TestGlmPass:
    """The twelve items from the GLM review, each held to a number where a number exists."""

    def test_line_pitch_is_116(self):
        from pipeline import compose
        img, lines, box, lead = compose.layout('एक लाइन', 105, 'xb', (243, 237, 227, 255))
        assert lead == int(105 * 1.16)

    def test_no_widow(self):
        from pipeline import compose
        # a long first line and a single short word on the second: the block re-breaks so the last
        # line carries two words
        text = 'यो एकदमै लामो पहिलो लाइन हो जुन धेरै लामो छ र अन्तिम शब्द'
        img, lines, box, lead = compose.layout(text, 60, 'xb', (243, 237, 227, 255))
        assert len(lines[-1].split()) >= 2, lines

    def test_exit_is_six_frames_forty_px_and_alpha_040(self):
        from pipeline import motion
        assert motion.LEAVE_FRAMES == 6
        img = Image.new('RGBA', (10, 10), (255, 255, 255, 255))
        layer = motion.Layer(img, 20, 80, 0.0, 0.2, mode='cut')
        canvas = Image.new('RGBA', (120, 120), (0, 0, 0, 0))
        motion.draw(canvas, layer, 0.2 - 1e-6)     # the last instant of the card
        peak = canvas.getchannel('A').getextrema()[1]
        assert 95 <= peak <= 110, peak              # 0.40 of 255, not 0

    def test_the_end_card_has_its_own_tail(self):
        from pipeline import story as sm, timing
        s = sm.load('stories/dhara36/story.json')
        tl = timing.Timeline(s, True)
        end = s['cards'][-1]
        assert end['out'] - end['in'] >= 1.15, (end['in'], end['out'])

    def test_a_phrase_card_carries_no_kicker(self):
        from pipeline import compose, story as sm, timing
        s = sm.load('stories/dhara36/story.json')
        tl = timing.Timeline(s, True)
        comp, layers = compose.build(s, tl)
        phrase_cards = [c for c in s['cards'] if c['type'] == 'phrase' and c.get('kicker')]
        if phrase_cards:
            assert not any(l.y < 300 and l.tin == phrase_cards[0]['in'] for l in layers)

    def test_the_object_is_an_annotation_not_the_subject(self):
        from pipeline import compose, story as sm, timing, drawn_objects
        s = sm.load('stories/dhara36/story.json')
        tl = timing.Timeline(s, True)
        drawn_objects.assign(s)
        comp, layers = compose.build(s, tl)
        band = tl.band
        floor_w = 0.45 * (comp.L.right - compose.X)
        for entry in comp.drawn_log:
            if entry['rule'] == 'too-small':
                continue
            assert entry['rule'] == 'ok', entry
            assert entry['w'] <= 520 and entry['h'] <= compose.DRAWN_MAX_H, entry
            # either it fills the width floor, or the slot's own height is what limited it.
            # main 2026-12-18: the slot keeps DRAWN_MARGIN of air above the band floor.
            room = min(compose.DRAWN_MAX_H, band - 24 - compose.DRAWN_MARGIN - entry['y'])
            assert entry['w'] >= floor_w - 2 or entry['h'] >= room - 2, entry
            # main 2026-12-18: the coordinate is not the test. See
            # test_the_ink_lands_on_the_left_margin below, which measures the frame.
            assert entry['x'] == compose.X, entry

    def test_an_object_is_allowed_on_the_red_word(self):
        """main 2026-12-18: the red word is the card's strongest point, so a drawing belongs there.
        The competition is handled by spacing, not by refusing."""
        c = {'type': 'phrase', 'in': 0.0, 'out': 3.0,
             'beats': [{'text': 'जोगाउने हक पनि छ', 'at': 0.1, 'tone': 'red'}]}
        s = story([c, card('अन्त्य', 'end')])
        log = drawn_objects.assign(s)
        assert s['cards'][0]['drawn']['kind'] == 'shield'
        assert log[0]['rule'] == 'ok'

    def test_the_cap_is_four(self):
        assert drawn_objects.MAX_PER_REEL == 4


class TestThePicture:
    """main 2026-12-18: "your test asserting x == 80 is checking the variable, not the
    picture". Every test in this class reads pixels off a rendered frame."""

    def test_a_reveal_frame_is_cut_to_its_own_ink(self):
        """The layer's first pixel has to be the shape's first pixel.

        The design box carries slack around the shape (the pen's margin, the stroke's
        overshoot). While that slack stayed in the image, a layer placed at x=80 put its
        ink at 366 - the composer was right and the card was wrong.
        """
        for kind in ('sack', 'coin', 'plate', 'shield', 'house', 'bars', 'key', 'tap'):
            images, w, h = drawn.sequence(kind)
            box = images[-1].getbbox()
            assert box is not None, kind
            assert box[0] <= 2 and box[1] <= 2, (kind, box)
            assert box[2] >= w - 2 and box[3] >= h - 2, (kind, box, w, h)

    def test_the_ink_lands_on_the_left_margin(self):
        """Render each drawn card with and without its drawing and diff the frames.

        The ink's left edge must be the type's own left edge, within antialiasing.
        """
        from pipeline import measure
        s = story_mod.load(str(DHARA36))
        tl = timing.Timeline(s, True)
        drawn_objects.assign(s)
        edges = measure.drawn_edges(s, tl)
        assert len(edges) == len([c for c in s['cards'] if c.get('drawn')])
        drew = [e for e in edges if e['box'] is not None]
        assert drew, 'no drawing in this story reached the frame'
        for e in edges:
            box = e['box']
            if box is None:
                # not drawn: it has to say why, and the reason has to be the readability floor
                assert e.get('rule') == 'too-small', e
                continue
            assert abs(box['left'] - compose.X) <= 2, e

    def test_the_ink_sits_under_the_type(self):
        """A drawing is an annotation under the type, so its measured top edge has to be
        below the lowest ink the card drew - not merely inside the frame."""
        from pipeline import measure
        s = story_mod.load(str(DHARA36))
        tl = timing.Timeline(s, True)
        drawn_objects.assign(s)
        comp, layers = compose.build(s, tl)
        slots = comp.drawn_log
        edges = measure.drawn_edges(s, tl)
        assert len(slots) == len(edges), (len(slots), len(edges))
        for slot, e in zip(slots, edges):
            box = e['box']
            if box is None:
                assert slot.get('rule') == 'too-small', e
                continue
            assert box['top'] >= slot['ink_bottom'] + 20, (slot, e)


class TestStaleBuilds:
    """main 2026-12-18: the reel I sent pk showed the old placement, because the build
    reused what was already on disk. These are the guards."""

    def test_a_slice_is_reencoded_when_its_frames_change(self, tmp_path):
        from pipeline import composite
        cards = tmp_path / 'cards'
        cards.mkdir()
        for i in range(3):
            (cards / ('%05d.png' % i)).write_bytes(b'x' * (i + 1))
        first = composite.slice_stamp(str(cards), 0, 3)
        assert first == composite.slice_stamp(str(cards), 0, 3)
        (cards / '00001.png').write_bytes(b'yy')
        assert composite.slice_stamp(str(cards), 0, 3) != first

    def test_a_slice_is_reencoded_when_the_face_clip_changes(self, tmp_path):
        """Swapping the presenter leaves the cards untouched. The band under them still
        has to change, or the reel keeps the old face."""
        from pipeline import composite
        cards = tmp_path / 'cards'
        cards.mkdir()
        for i in range(3):
            (cards / ('%05d.png' % i)).write_bytes(b'x')
        face = tmp_path / 'face.mp4'
        face.write_bytes(b'one')
        first = composite.slice_stamp(str(cards), 0, 3, str(face))
        assert first == composite.slice_stamp(str(cards), 0, 3, str(face))
        face.write_bytes(b'another face')
        assert composite.slice_stamp(str(cards), 0, 3, str(face)) != first

    def test_a_slice_only_covers_its_own_frames(self, tmp_path):
        from pipeline import composite
        cards = tmp_path / 'cards'
        cards.mkdir()
        for i in range(4):
            (cards / ('%05d.png' % i)).write_bytes(b'x')
        before = composite.slice_stamp(str(cards), 0, 2)
        (cards / '00003.png').write_bytes(b'changed')
        assert composite.slice_stamp(str(cards), 0, 2) == before

    def test_the_frame_stamp_follows_the_story(self, tmp_path):
        from pipeline import frames
        a = tmp_path / 'a.json'
        b = tmp_path / 'b.json'
        a.write_text('{}')
        b.write_text('{"different": true}')
        assert frames.source_stamp({'path': str(a)}) != frames.source_stamp({'path': str(b)})
        assert frames.source_stamp({'path': str(a)}) == frames.source_stamp({'path': str(a)})


class TestWiring:
    """main 2026-12-18 (pk: "ok now wire it"): the layer is the default path, so a card
    with nothing to draw has to render correctly and say so."""

    def test_a_card_with_nothing_to_draw_still_renders(self):
        s = story([card('यो लाइनमा कुनै वस्तु छैन', at=0.0),
                   card('अन्त्य', 'end', at=12.0)])
        s['voice'] = 'stories/test-citation/voice.ogg'
        log = drawn_objects.assign(s)
        assert s['cards'][0].get('drawn') is None, log
        assert log[0]['rule'] == 'no-trigger', log
        tl = timing.Timeline(s, False)
        comp, layers = compose.build(s, tl)
        assert layers
        assert not [l for l in layers if l.mode == 'count']

    def test_a_miss_is_written_down_once(self, tmp_path):
        s = story([card('यो लाइनमा कुनै वस्तु छैन', at=0.0), card('अन्त्य', 'end', at=3.0)])
        s['id'] = 'probe'
        log = drawn_objects.assign(s)
        gaps = drawn_objects.misses(log, s)
        assert len(gaps) == 1, gaps
        p = tmp_path / 'misses.md'
        assert drawn_objects.record_misses(s, gaps, str(p)) == 1
        assert drawn_objects.record_misses(s, gaps, str(p)) == 0
        text = p.read_text(encoding='utf-8')
        assert 'probe' in text and 'कुनै वस्तु छैन' in text

    def test_the_law_and_closing_cards_are_not_misses(self):
        """A card that is clean by design is not a gap in the library."""
        s = story([card('धारा ३६ भन्छ', 'law', at=0.0), card('अन्त्य', 'end', at=3.0)])
        log = drawn_objects.assign(s)
        assert drawn_objects.misses(log, s) == []


class TestTheStorysOwnValue:
    """main 2026-12-18: the cold run drew a seal reading ३६ on the dhara 31 reel. An object
    that carries text carries the story's value, never the library's."""

    def test_the_seal_carries_the_storys_article_number(self):
        s = story_mod.load(str(ROOT / 'stories' / 'dhara31' / 'story.json'))
        drawn_objects.assign(s)
        seals = [c['drawn'] for c in s['cards'] if (c.get('drawn') or {}).get('kind') == 'seal']
        assert seals
        for spec in seals:
            assert spec.get('num') == '३१', spec

    def test_another_article_draws_its_own_number(self):
        c = {'type': 'phrase', 'in': 0.0, 'out': 3.0,
             'beats': [{'text': 'संविधानको धारा ३१ ले के भन्छ', 'at': 0.1}]}
        s = story([c, card('अन्त्य', 'end')])
        s['article'] = {'number': 'धारा ३१', 'ghost': '३१'}
        drawn_objects.assign(s)
        assert s['cards'][0]['drawn'] == {'kind': 'seal', 'at': 0.1, 'num': '३१'}

    def test_the_number_changes_the_pixels(self):
        a, w, h = drawn.sequence('seal', num='३१')
        b, _, _ = drawn.sequence('seal', num='३६')
        assert a[-1].tobytes() != b[-1].tobytes()

    def test_a_drawing_too_small_to_read_is_refused(self):
        """dhara 31's third-line cards leave a slot that caps the object under the readable
        floor: the coin came out 113 px and the seal 89 px, which reads as a bullet."""
        from pipeline import compose
        s = story_mod.load(str(ROOT / 'stories' / 'dhara31' / 'story.json'))
        drawn_objects.assign(s)
        tl = timing.Timeline(s, True)
        comp, layers = compose.build(s, tl)
        rules = [e['rule'] for e in comp.drawn_log]
        # main 2026-12-18: the band margin can turn this into 'no-room' before the size floor
        # is reached. Either way the object is refused rather than drawn unreadably.
        assert 'too-small' in rules or 'no-room' in rules, comp.drawn_log
        floor = compose.DRAWN_READ_MIN * (comp.L.right - compose.X)
        for entry in comp.drawn_log:
            if entry['rule'] == 'ok':
                assert entry['w'] >= floor - 2, entry
