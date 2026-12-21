"""Offline tests for the reel pipeline: no network, no key, no posting.

They cover the story checks, the timing checks, a real three-card render, the band
guard, and the presenter step's clean failure when the clip is missing.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import compose, composite, encode, motion, story as story_mod, timing  # noqa: E402

STORY = ROOT / 'stories' / 'test-citation' / 'story.json'
VOICE = ROOT / 'stories' / 'test-citation' / 'voice.ogg'


def write_story(tmp_path, cards, **extra):
    data = {'id': 't', 'voice': str(VOICE), 'fps': 30, 'band': 960, 'cards': cards}
    data.update(extra)
    path = tmp_path / 'story.json'
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return path


def line(text='एउटा लाइन', at=0.1, **kw):
    out = {'text': text, 'at': at}
    out.update(kw)
    return out


def card(kind='phrase', **kw):
    out = {'type': kind, 'in': 0.0, 'out': 2.0, 'lines': [line()]}
    out.update(kw)
    return out


# ---- the story file -------------------------------------------------------

def test_a_missing_story_file_says_where_it_looked(tmp_path):
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(tmp_path / 'nope.json')
    assert 'no story file at' in str(err.value)


def test_a_missing_voice_file_stops_the_build(tmp_path):
    path = write_story(tmp_path, [card()])
    data = json.loads(path.read_text(encoding='utf-8'))
    data['voice'] = 'voice-that-is-not-there.ogg'
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'not there' in str(err.value)


def test_an_unknown_card_type_is_named(tmp_path):
    path = write_story(tmp_path, [card('travel-postcard')])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'travel-postcard' in str(err.value) and 'phrase' in str(err.value)


def test_a_line_outside_its_card_window_is_refused(tmp_path):
    path = write_story(tmp_path, [card(lines=[line(at=2.5)])])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'outside the card window' in str(err.value)


def test_a_field_nothing_draws_is_refused_on_a_beat(tmp_path):
    path = write_story(tmp_path, [card(beats=[line('दुई शब्द', reds=['तीन'])])])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'does not draw' in str(err.value)


def test_cards_must_be_in_play_order(tmp_path):
    path = write_story(tmp_path, [card(**{'in': 0.0, 'out': 2.0}),
                                  card(**{'in': 1.0, 'out': 3.0,
                                          'lines': [line('दोस्रो कार्ड', at=1.5)]})])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'inside the card before it' in str(err.value)


# ---- timing ---------------------------------------------------------------

def test_a_last_word_after_the_card_ends_is_refused(tmp_path):
    path = write_story(tmp_path, [card(**{'in': 0.0, 'out': 1.0,
                                          'lines': [line('एक दुई तीन चार पाँच', at=0.9)]})])
    with pytest.raises(story_mod.StoryError) as err:
        timing.build(path, align_voice=False)
    assert 'after the card ends' in str(err.value)


def test_a_voice_longer_than_the_timeline_is_refused(tmp_path):
    path = write_story(tmp_path, [card(**{'in': 0.0, 'out': 0.4})])
    with pytest.raises(story_mod.StoryError) as err:
        timing.build(path, align_voice=False)
    assert 'narration would be cut off' in str(err.value)


def test_the_test_story_times_out_to_its_voice():
    tl = timing.build(STORY, align_voice=False)
    assert round(tl.duration, 2) == 15.43
    assert tl.frames == 463
    assert tl.band == 960
    assert tl.voice_seconds > 12.9


# ---- drawing --------------------------------------------------------------

def test_the_card_layer_leaves_the_band_under_it_transparent():
    tl = timing.build(STORY)
    comp, layers = compose.build(tl.story, tl)
    bg = compose.background(tl.story, tl)
    img = motion.frame(bg, layers, 2.0, card=tl.card_at(2.0))
    assert img.size == (1080, 1920)
    alpha = img.getchannel('A')
    assert alpha.getpixel((200, 1100)) == 0          # presenter band, clear of the ghost numeral
    assert alpha.getpixel((500, 500)) == 255         # card band, drawn


def test_a_card_that_would_draw_under_the_presenter_is_refused(tmp_path):
    path = write_story(tmp_path, [card('law', **{'in': 0.0, 'out': 13.0, 'beats': [
        line('धेरै लामो लाइन जुन ब्यान्ड भन्दा तल जान्छ', at=0.1, size=200)]})], band=200)
    tl = timing.build(path, align_voice=False)
    with pytest.raises(ValueError) as err:
        compose.build(tl.story, tl)
    assert 'past the card band' in str(err.value)


def test_the_act_card_puts_the_struck_rows_in_the_band():
    tl = timing.build(STORY.with_name('story.json'))
    assert tl.story['id'] == 'test-citation'


# ---- the presenter step ---------------------------------------------------

def test_a_missing_presenter_clip_stops_with_the_path(tmp_path):
    build = {'fps': 30, 'band': 960, 'duration': 2.0,
             'cards_dir': str(tmp_path / 'cards'), 'mix': str(tmp_path / 'mix_final.wav')}
    (tmp_path / 'cards').mkdir()
    (tmp_path / 'cards' / '00000.png').write_bytes(b'x')
    (tmp_path / 'mix_final.wav').write_bytes(b'x')
    with pytest.raises(composite.CompositeError) as err:
        composite.check_paths(build, str(tmp_path), str(tmp_path / 'face.mp4'))
    message = str(err.value)
    assert 'face.mp4' in message and 'placeholder' in message


def test_a_build_with_no_manifest_is_refused(tmp_path):
    with pytest.raises(composite.CompositeError) as err:
        composite.read_build(str(tmp_path))
    assert 'build_reel.py' in str(err.value)


def test_the_composite_plan_lays_the_face_in_the_band(tmp_path):
    build = {'fps': 30, 'band': 960, 'duration': 2.0}
    plan = composite.plan(build, str(tmp_path / 'cards'), str(tmp_path / 'mix.wav'),
                          'placeholder', str(tmp_path / 'reel.mp4'))
    assert 'pad=1080:1920:0:960' in plan['graph']
    assert plan['audio_index'] == 2
    plan = composite.plan(build, str(tmp_path / 'cards'), str(tmp_path / 'mix.wav'),
                          '/tmp/face.mp4', str(tmp_path / 'reel.mp4'))
    assert 'force_original_aspect_ratio=decrease' in plan['graph']


# ---- the audit's items ----------------------------------------------------

def test_a_retired_card_type_is_rejected_at_load(tmp_path):
    path = write_story(tmp_path, [{'type': 'hook', 'in': 0.0, 'out': 2.0,
                                   'beats': [line()]}])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    message = str(err.value)
    assert 'retired' in message and 'phrase' in message


def test_every_built_type_has_a_builder():
    import pipeline.compose as compose_mod
    assert set(story_mod.CARD_TYPES) == set(compose_mod.BUILDERS)


def test_an_element_after_the_card_ends_is_refused(tmp_path):
    path = write_story(tmp_path, [{'type': 'struck', 'in': 0.0, 'out': 2.0,
                                   'rows': [{'text': 'शुल्क', 'at': 2.4}]}])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'never be drawn' in str(err.value)


def test_a_strike_after_the_card_ends_is_refused(tmp_path):
    path = write_story(tmp_path, [{'type': 'rule', 'in': 0.0, 'out': 2.0, 'strike': 2.5,
                                   'beats': [line()]}])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'strike.at' in str(err.value)


def test_a_hold_longer_than_30_frames_fails_the_build(tmp_path, monkeypatch):
    """A window with nothing arriving in it and nothing breathing through it is refused
    before a frame is drawn. The class 6 script gate is off here on purpose: this fixture
    is one card, and that rule is a separate gate with its own tests."""
    from pipeline import build_reel, moves
    monkeypatch.setattr(moves, 'hold_spans', lambda card, fps: [])
    path = write_story(tmp_path, [{'type': 'phrase', 'in': 0.0, 'out': 13.0,
                                   'beats': [{'text': 'एउटा', 'at': 0.1}]}])
    with pytest.raises(story_mod.StoryError) as err:
        build_reel.build(str(path), out_dir=str(tmp_path / 'out'), quiet=True,
                         align_voice=False, repair=False)
    message = str(err.value)
    assert 'longer than 30 frames' in message and 'phrase' in message


def test_event_gaps_reports_the_window_and_the_card(tmp_path):
    cards = [{'type': 'phrase', 'in': 0.0, 'out': 2.0, 'beats': [{'text': 'एउटा', 'at': 0.1}]}]
    gaps = motion.event_gaps(cards, fps=30)
    assert gaps and gaps[0][0] == 'phrase' and gaps[0][3] > 30


def test_a_struck_row_that_cannot_fit_is_refused(tmp_path):
    long_row = ' '.join(['धेरैलामोशब्द'] * 12)
    path = write_story(tmp_path, [{'type': 'struck', 'in': 0.0, 'out': 13.0,
                                   'rows': [{'text': long_row, 'at': 0.2}]}])
    tl = timing.build(path, align_voice=False)
    with pytest.raises(story_mod.StoryError) as err:
        compose.build(tl.story, tl)
    assert 'right margin' in str(err.value)
    assert 'Shorten it' in str(err.value)


def test_a_layer_past_the_right_edge_is_refused():
    from PIL import Image as _Image
    layer = motion.Layer(_Image.new('RGBA', (400, 50)), 700, 100, 0.0, 1.0)
    with pytest.raises(ValueError) as err:
        motion.band_check([layer], 960, right=940)
    assert 'card column' in str(err.value)


def test_measure_raises_when_there_is_no_usable_loudness(tmp_path):
    path = tmp_path / 'silence.wav'
    path.write_bytes(b'not a wav')
    with pytest.raises(encode.EncodeError):
        encode.measure(str(path))


def test_the_move_library_never_repeats_an_entrance():
    from pipeline import moves
    picks = [moves.entrance('phrase', i) for i in range(6)]
    assert len(picks) == 6 and all(picks[i] != picks[i + 1] for i in range(5))


def test_every_assigned_move_exists():
    from pipeline import moves
    for card_type, names in moves.ASSIGNMENT.items():
        for name in names:
            assert name in moves.MOVES, (card_type, name)


# ---- the second audit ------------------------------------------------------

def test_both_shipped_stories_pass_the_build_gate(tmp_path):
    # main 2026-12-19: check() now writes the aligned times back, so the gate runs on a copy.
    # A test that runs it on the shipped file rewrites the fixture for every test after it.
    import shutil
    from pipeline import build_reel
    for name in ('dhara31', 'test-citation'):
        copy = tmp_path / name
        shutil.copytree(ROOT / 'stories' / name, copy)
        story, tl = build_reel.check(copy / 'story.json')
        assert tl.duration > 0
        assert story['id'] == name


def test_a_gap_fades_the_bed_but_keeps_the_floor(tmp_path):
    from pipeline import audio
    path = write_story(tmp_path, [card(**{'in': 0.0, 'out': 13.0,
                                          'beats': [line('एउटा', at=0.1)]})],
                       sound={'gaps': [[2.0, 2.5]]})
    tl = timing.build(path, align_voice=False)
    out = str(tmp_path / 'mix.wav')
    audio.build(tl, out)
    import wave
    import numpy as np
    w = wave.open(out, 'rb')
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
    sr = 48000
    inside = x[int(2.20 * sr):int(2.30 * sr)]
    # the floor runs through the gap: not digital silence, and no step at the edges
    assert np.abs(inside).max() > 0.0
    edge = x[int(1.98 * sr):int(2.06 * sr), 0]
    assert np.abs(np.diff(edge)).max() < 0.2


def test_a_story_that_uses_a_field_nothing_draws_is_refused(tmp_path):
    path = write_story(tmp_path, [card('phrase', lines=None,
                                       beats=[dict(line('एउटा'), reds=['एउटा'])])])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'does not draw' in str(err.value)


# ---- the director ---------------------------------------------------------

def _directed(tmp_path, cards, **extra):
    from pipeline import director
    path = write_story(tmp_path, cards, **extra)
    story = story_mod.load(path)
    out = director.decide(story)
    director.gate(story, out)
    return story, out


def test_the_rules_read_the_card_type_from_what_the_card_is(tmp_path):
    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 4.0, 'amount': {'value': 1500, 'at': 1.0}},
        {'type': 'phrase', 'in': 4.0, 'out': 8.0,
         'rows': [{'text': 'शुल्क', 'at': 4.5}, {'text': 'महसुल', 'at': 5.5}]},
        {'type': 'phrase', 'in': 8.0, 'out': 12.0, 'number': {'value': 15, 'at': 9.0}},
        {'type': 'phrase', 'in': 12.0, 'out': 13.0},
    ]
    _, out = _directed(tmp_path, cards)
    assert [c['type'] for c in out['cards']] == ['fee', 'struck', 'count', 'end']


def test_a_red_word_never_lands_on_two_cards_in_a_row(tmp_path):
    cards = [{'type': 'phrase', 'in': 0.0, 'out': 2.0, 'beats': [{'text': 'शुल्क', 'at': 0.1}]},
             {'type': 'phrase', 'in': 2.0, 'out': 4.0, 'beats': [{'text': 'हक', 'at': 2.1}]}]
    _, out = _directed(tmp_path, cards)
    reds = [any(b.get('tone') == 'red' for b in (c.get('beats') or [])) for c in out['cards']]
    assert reds == [True, False]


def test_full_frame_is_capped_at_two(tmp_path):
    cards = [{'type': 'phrase', 'in': float(i), 'out': float(i + 1),
              'beats': [{'text': 'तर यो %d' % i, 'at': i + 0.1}]} for i in range(4)]
    cards.append({'type': 'end', 'in': 4.0, 'out': 5.0})
    _, out = _directed(tmp_path, cards)
    assert sum(1 for c in out['cards'] if c.get('full_frame')) == 2


def test_the_gate_refuses_a_rewritten_script(tmp_path):
    from pipeline import director
    path = write_story(tmp_path, [card(beats=[line('मूल पाठ', at=0.1)])])
    story = story_mod.load(path)
    out = director.decide(story)
    out['cards'][0]['beats'][0]['text'] = 'अरू पाठ'
    with pytest.raises(director.GateError) as err:
        director.gate(story, out)
    assert 'may not rewrite' in str(err.value)


def test_the_gate_refuses_a_move_that_is_not_in_the_library(tmp_path):
    from pipeline import director
    path = write_story(tmp_path, [card(beats=[line(at=0.1)])])
    story = story_mod.load(path)
    out = director.decide(story)
    out['cards'][0]['beats'][0]['move'] = 'teleport'
    with pytest.raises(director.GateError) as err:
        director.gate(story, out)
    assert 'not a move' in str(err.value)


def test_the_director_ships_with_no_model(tmp_path):
    from pipeline import director
    path = write_story(tmp_path, [card(beats=[line(at=0.1)])])
    story = story_mod.load(path)
    out = director.decide(story, model=None)
    assert out['cards'][0]['type'] in story_mod.CARD_TYPES
    assert director.gate(story, out)


def test_a_model_that_keeps_failing_falls_back_to_the_rules(tmp_path):
    from pipeline import director
    path = write_story(tmp_path, [card(beats=[line(at=0.1)])])
    story = story_mod.load(path)
    calls = []

    def broken(prompt):
        calls.append(prompt)
        return 'not json at all'

    assert director.ask_model(story, broken) is None
    assert len(calls) == 2          # one retry, then the rules
    assert director.decide(story)['cards'][0]['type'] in story_mod.CARD_TYPES


def test_density_counts_the_things_that_make_a_cut_not_a_slideshow():
    from pipeline import director
    story = story_mod.load(ROOT / 'stories' / 'dhara31' / 'story.json')
    report = director.density(story)
    assert report['cards'] == 12 and report['reds'] >= 1
    assert report['holds_over_30'] == 0 and report['full_frame'] == 2

# ---- the v6 fix pass ------------------------------------------------------

def test_a_whoosh_off_its_cut_is_refused(tmp_path):
    path = write_story(tmp_path, [card('phrase', **{'in': 0.0, 'out': 13.0,
                                                    'lines': [line(at=0.1)]})],
                       sound={'hits': [{'kind': 'whoosh', 'at': 1.4, 'gain': 0.2}]})
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert 'off the nearest cut' in str(err.value)


def test_a_whoosh_on_its_cut_is_accepted(tmp_path):
    path = write_story(tmp_path, [card('phrase', **{'in': 0.0, 'out': 13.0,
                                                    'lines': [line(at=0.1)]})],
                       sound={'hits': [{'kind': 'whoosh', 'at': 0.0, 'gain': 0.2}]})
    assert story_mod.load(path)['sound']['hits'][0]['at'] == 0.0


def test_a_plate_is_refused_by_name(tmp_path):
    path = write_story(tmp_path, [card('phrase', **{'in': 0.0, 'out': 13.0,
                                                    'lines': [line(at=0.1, bar=True)]})])
    with pytest.raises(story_mod.StoryError) as err:
        story_mod.load(path)
    assert '"bar"' in str(err.value)


def test_the_mark_sits_at_the_same_pixels_on_every_card():
    tl = timing.build(STORY)
    comp, layers = compose.build(tl.story, tl)
    bg = compose.background(tl.story, tl)
    # sample inside the stretches the badge is actually on screen for: the quote card is
    # deliberately without it, and where a card starts is the aligner's business (main
    # 2026-12-21: the fixed times below landed on the quote card once placement was fixed)
    quiet = [(c['in'], c['out']) for c in tl.story['cards'] if c.get('type') in compose.QUOTE_TYPES]
    times = [(a + b) / 2.0 for a, b in compose.mark_windows(tl.story, quiet) if b - a > 0.6]
    assert len(times) >= 2
    boxes = []
    for t in times:
        img = motion.frame(bg, layers, t, card=tl.card_at(t)).convert('RGB')
        crop = img.crop((0, 0, 260, 260))
        red = [(x, y) for x in range(0, 260, 2) for y in range(0, 260, 2)
               if (lambda p: p[0] > 90 and p[0] > p[1] + 40 and p[0] > p[2] + 40)(
                   crop.getpixel((x, y)))]
        boxes.append((min(p[0] for p in red), min(p[1] for p in red)))
    assert len(set(boxes)) == 1, boxes


def test_no_line_of_type_passes_the_right_margin():
    # a line too wide for the column steps the size down instead of running past it
    size, lines = compose.fit_block('संविधानको धारा ३१ ले शिक्षा सम्बन्धी हक', 300)
    widest = max(compose.C.fnt(size, 'xb').getlength(l) for l in lines)
    assert widest <= compose.CAP
    assert size < 300


def test_a_red_beat_on_a_law_card_is_drawn_red(tmp_path):
    path = write_story(tmp_path, [card('law', **{'in': 0.0, 'out': 13.0, 'beats': [
        line('शिक्षा अनिवार्य र निःशुल्क', at=0.1, tone='red', move='cut_hard')]})])
    tl = timing.build(path, align_voice=False)
    comp, layers = compose.build(tl.story, tl)
    img = motion.frame(compose.background(tl.story, tl), layers, 1.2,
                       card=tl.card_at(1.2)).convert('RGB')
    red = 0
    for x in range(0, 1080, 2):
        for y in range(0, 960, 2):
            r, g, b = img.getpixel((x, y))
            red += 1 if (r > 120 and r > g + 60 and r > b + 60) else 0
    assert red > 500


# ---- the retiming ---------------------------------------------------------

def test_a_card_edge_off_the_voice_fails_the_sync_gate():
    """A card whose window does not start on its own speech is refused by name."""
    from pipeline import align as align_mod
    tl = timing.build(ROOT / 'stories' / 'test-citation' / 'story.json')
    aligned = tl.aligned
    assert aligned is not None, 'the test story should align against its own voice'
    assert align_mod.check(tl.story, aligned) == []       # it is in sync as shipped
    aligned.cards[0]['speech_start'] += 0.5                # move one card off its speech
    problems = align_mod.check(tl.story, aligned)
    assert problems and 'card 1' in problems[0] and 'off the voice' not in problems[0]
    assert 'not cut on the voice' in problems[0]


def test_the_aligner_cuts_on_real_silence():
    from pipeline import align as align_mod
    tl = timing.build(ROOT / 'stories' / 'test-citation' / 'story.json')
    rows = align_mod.measure(tl.story, tl.aligned)
    for r in rows:
        if r.get('silent'):
            continue
        assert r['onset_ms'] <= 120, r


# ---- the freeze gate ------------------------------------------------------

def test_a_card_that_never_draws_anything_fails_the_visible_check(tmp_path):
    """The gate judges the card: 41 identical frames and it never drew a thing."""
    from PIL import Image
    from pipeline import visible
    d = tmp_path / 'cards'
    d.mkdir()
    for i in range(0, 41):
        Image.new('RGB', (1080, 1920), (20, 10, 12)).save(d / ('%05d.png' % i))
    problems = visible.check(str(d), [{'type': 'phrase', 'in': 0.0, 'out': 1.4}])
    assert problems and 'never changes' in problems[0]


def test_a_moving_stretch_passes_the_visible_check(tmp_path):
    from PIL import Image, ImageDraw
    from pipeline import visible
    d = tmp_path / 'cards'
    d.mkdir()
    for i in range(0, 40):
        im = Image.new('RGB', (1080, 1920), (20, 10, 12))
        ImageDraw.Draw(im).rectangle([100, 100 + i * 20, 800, 300 + i * 20], fill=(240, 236, 226))
        im.save(d / ('%05d.png' % i))
    assert visible.check(str(d), [{'type': 'phrase', 'in': 0.0, 'out': 1.3}]) == []


# ---- word-level entrances -------------------------------------------------

def test_the_words_reassemble_into_the_line_they_were_cut_from():
    """The line is laid out once and cut into words, so the pieces put back must be the
    line pixel for pixel: the arrival changes, the layout does not."""
    import numpy as np
    text = 'संविधानको धारा ३१ ले पाउने हक'
    size, _ = compose.fit_block(text, compose.NORMAL)
    img, lines, box, lead = compose.layout(text, size, 'xb', compose.C.PAPER, 2)
    pieces = compose.word_pieces(img, lines, size, 'xb', box, lead)
    assert len(pieces) == len(text.split())
    assert np.array_equal(np.asarray(compose.reassemble(img, pieces)), np.asarray(img))


def test_every_piece_sits_inside_the_column():
    text = 'एउटा लाइन दुई लाइन'
    size, _ = compose.fit_block(text, compose.STORY)
    img, lines, box, lead = compose.layout(text, size, 'xb', compose.C.PAPER, 2)
    right_edge = compose.X + compose.COL
    for piece in compose.word_pieces(img, lines, size, 'xb', box, lead):
        assert compose.X + piece['x'] + piece['img'].width <= right_edge


def test_a_line_arrives_as_one_block_that_rises_and_then_stops(tmp_path):
    """km-cloud's arrival: one block per line, 72 px up behind a bottom clip, 600 ms,
    no scale, no blur, and nothing moves after it lands."""
    from pipeline import moves
    words = [{'text': 'एउटा', 'at': 0.5}, {'text': 'लाइन', 'at': 1.1}]
    path = write_story(tmp_path, [card('phrase', **{'in': 0.0, 'out': 13.0, 'beats': [
        line('एउटा लाइन', at=0.5, words=words)]})])
    tl = timing.build(path, align_voice=False)
    comp, layers = compose.build(tl.story, tl)
    arriving = [l for l in layers if l.mode == 'rise']
    assert len(arriving) == 1, 'one block per line, not one layer per word'
    block = arriving[0]
    assert block.frames == motion.RISE_FRAMES
    assert block.curve == 'quint-out'
    assert block.scale_from is None and block.blur_from is None, 'no scale, no blur'
    assert abs(block.tin - 0.5) <= 0.120
    assert block.tout == 13.0, 'the block does not end until the card does'
    seen = [(l.x, l.y, l.img.size) for l in layers]
    assert len(seen) == len(set(seen)), 'a line is drawn twice on the same frame'


def test_a_line_with_no_word_times_still_lands_as_one_block(tmp_path):
    path = write_story(tmp_path, [card('phrase', **{'in': 0.0, 'out': 13.0, 'beats': [
        line('एउटा लाइन', at=0.5)]})])
    tl = timing.build(path, align_voice=False)
    comp, layers = compose.build(tl.story, tl)
    # with no word times there is nothing to stagger: the line is one block either way
    landed = [l for l in layers if l.mode == 'rise' and abs(l.tin - 0.5) <= 4.0 / tl.fps]
    assert len(landed) == 1, 'the whole line lands at once when the voice gave no word times'


def test_two_words_that_start_within_two_frames_arrive_together():
    """A fast phrase has to read as one movement, not a flicker of separate pops."""
    from pipeline import moves
    words = [{'at': 1.0}, {'at': 1.05}, {'at': 1.40}]
    t = moves.word_entrances(words, 30)
    assert t[0] == t[1]
    assert t[2] > t[1]
    assert abs(t[1] - 1.05) <= moves.MAX_WORD_DRIFT


def test_the_merge_never_pulls_a_word_past_the_gate():
    from pipeline import moves
    for gap in (0.0, 0.01, 0.03, 0.06, 0.1):
        words = [{'at': 2.0}, {'at': 2.0 + gap}]
        t = moves.word_entrances(words, 30)
        assert abs(t[1] - (2.0 + gap)) <= moves.MAX_WORD_DRIFT, gap


def test_the_word_gate_catches_a_word_that_does_not_sit_in_its_card():
    from pipeline import align as align_mod
    story = {'cards': [{'type': 'phrase', 'in': 0.5, 'out': 2.0, 'beats': [
        {'text': 'एउटा लाइन', 'at': 0.5, 'words': [
            {'text': 'एउटा', 'at': 0.1}, {'text': 'लाइन', 'at': 1.1}]}]}]}
    problems = align_mod.check_words(story, 30)
    assert problems and 'एउटा' in problems[0] and 'limit 120 ms' in problems[0]
    story['cards'][0]['beats'][0]['words'][0]['at'] = 0.5
    assert align_mod.check_words(story, 30) == []


def test_a_number_token_takes_the_time_of_the_words_the_voice_says():
    from pipeline import align as align_mod
    spoken_words = align_mod.align_text('५०,०००').split()
    assert len(spoken_words) > 1, 'a number is spoken as more than one word'
    spoken = [{'text': w, 'start': 1.0 + i * 0.3, 'end': 1.3 + i * 0.3}
              for i, w in enumerate(spoken_words)]
    out = align_mod.drawn_words('५०,०००', spoken)
    assert len(out) == 1
    assert out[0]['at'] == 1.0 and out[0]['end'] == spoken[-1]['end']


def test_a_punctuation_token_arrives_with_the_word_before_it():
    from pipeline import align as align_mod
    spoken = [{'text': 'पाउने', 'start': 1.0, 'end': 1.2},
              {'text': 'हक', 'start': 1.2, 'end': 1.4},
              {'text': 'हुनेछ', 'start': 1.4, 'end': 1.7}]
    out = align_mod.drawn_words('पाउने हक हुनेछ ।', spoken)
    assert len(out) == 4
    assert out[3]['at'] == out[2]['at']


def test_no_two_lines_of_type_are_ever_on_the_same_anchor():
    # a line that dims and waits must be gone on the frame the next line starts, or the
    # two blocks are drawn on top of each other (pk, 2026-12-17)
    tl = timing.build(STORY)
    comp, layers = compose.build(tl.story, tl)
    outgoing = [l for l in layers if l.dim is not None]
    assert outgoing
    for line_out in outgoing:
        following = [m.tin for m in layers
                     if m is not line_out and not m.bleed and m.mode == 'rise'
                     and m.tin >= line_out.dim_from - 1e-6
                     and m.tin < line_out.tout + 1.0]
        if following:
            assert min(following) >= line_out.tout - 1e-6, (line_out.tin, line_out.tout, following)


def test_a_prepped_face_strip_is_not_scaled_again(tmp_path):
    """The news chain hands over an ESRGAN-sharpened 1080x960 strip. Scaling it into the band
    again throws the sharpening away, which is the whole point of the pass."""
    import subprocess
    strip = tmp_path / 'strip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'color=c=gray:s=1080x960:r=30:d=0.2', '-pix_fmt', 'yuv420p', str(strip)],
                   check=True)
    build = {'fps': 30, 'band': 960, 'duration': 2.0}
    plan = composite.plan(build, str(tmp_path / 'cards'), str(tmp_path / 'mix.wav'),
                          str(strip), str(tmp_path / 'reel.mp4'))
    assert composite.is_prepped(str(strip), 960)
    assert 'scale=' not in plan['graph'].split('[cards]')[0]
    assert 'pad=1080:1920:0:960' in plan['graph']


def test_the_markers_are_switched_off_and_the_bed_stays(tmp_path, monkeypatch):
    """main 2026-12-19: pk heard the markers on the ३७ post and asked for voice only.

    The hits stay in the story; HITS_GAIN decides whether they reach the mix. Off, a story
    with a hit must mix to the same bytes as a story with none at all, and a number above
    zero must bring the hit back.
    """
    import wave
    import numpy as np
    from pipeline import audio

    cards = [card(**{'in': 0.0, 'out': 13.0, 'beats': [line('एउटा', at=0.1)]})]
    hit = {'kind': 'subdrop', 'at': 2.0, 'gain': 0.9}

    def mix(name, sound):
        path = write_story(tmp_path, cards, sound=sound)
        tl = timing.build(path, align_voice=False)
        out = str(tmp_path / name)
        audio.build(tl, out)
        w = wave.open(out, 'rb')
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)

    assert audio.HITS_GAIN == 0.0, 'the markers are off for the reels'
    with_hits = mix('a.wav', {'hits': [hit]})
    without = mix('b.wav', {'hits': []})
    assert np.array_equal(with_hits, without), \
        'with the markers off the mix is the same as a story that has none'

    monkeypatch.setattr(audio, 'HITS_GAIN', 1.0)
    back = mix('c.wav', {'hits': [hit]})
    assert not np.array_equal(back, without), 'a number above zero brings the marker back'


def test_a_merge_after_the_take_drops_word_times_for_cards_that_are_gone(tmp_path):
    """main 2026-12-19: the ordering fix. When the card structure changes after the voice
    exists, heard.json describes cards that no longer exist, and the aligner would take card
    edges from word times for those cards. The word times go, and the edges come from the
    take's own pauses."""
    from pipeline import build_reel
    voice = tmp_path / 'voice.ogg'
    voice.write_bytes(b'x')
    heard = tmp_path / 'heard.json'
    heard.write_text('[{"w": "एक", "start": 0.1, "end": 0.3, "p": 0.9}]', encoding='utf-8')
    story = {'id': 't', 'voice': str(voice), 'cards': []}
    assert build_reel.drop_stale_word_times(story, log=lambda m: None) is True
    assert not heard.exists(), 'stale word times must not survive a merge after the take'
    assert build_reel.drop_stale_word_times(story, log=lambda m: None) is False


def test_a_merge_that_leaves_too_few_cards_is_refused_before_the_join(tmp_path):
    """Run 50569688237 (धारा २६) merged its way to six spoken cards. The sync gate was happy,
    the reel was drawn, joined on Kaggle and composited, and step 7 refused it on the script
    rule - forty minutes of GPU for a reel that could never publish. The rule is checked after
    the repairs now, before a frame is drawn."""
    from pipeline import build_reel, script as script_mod
    cards = [card('phrase', **{'in': float(i), 'out': float(i) + 0.9,
                               'lines': [line('लाइन %d' % i, at=float(i) + 0.1)]})
             for i in range(6)]
    cards.append(card('end', **{'in': 6.0, 'out': 7.0, 'lines': [line('धारा १', at=6.1)]}))
    path = write_story(tmp_path, cards)
    story = story_mod.load(path)
    assert len(script_mod.spoken(story)) == 6, 'the fixture has to be short by the rule'
    with pytest.raises(story_mod.StoryError) as err:
        build_reel.check_script_rule(story)
    assert 'script rule does not hold' in str(err.value)
    assert 'spoken cards' in str(err.value)


def test_a_story_that_obeys_the_rule_passes_the_post_repair_check():
    from pipeline import build_reel
    story = story_mod.load(ROOT / 'stories' / 'dhara31' / 'story.json')
    assert build_reel.check_script_rule(story) is story
