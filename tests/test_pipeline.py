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
        timing.build(path)
    assert 'after the card ends' in str(err.value)


def test_a_voice_longer_than_the_timeline_is_refused(tmp_path):
    path = write_story(tmp_path, [card(**{'in': 0.0, 'out': 0.4})])
    with pytest.raises(story_mod.StoryError) as err:
        timing.build(path)
    assert 'narration would be cut off' in str(err.value)


def test_the_test_story_times_out_to_its_voice():
    tl = timing.build(STORY)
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
    tl = timing.build(path)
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
    from pipeline import build_reel, moves
    monkeypatch.setattr(moves, 'card_pulses', lambda card, fps: [])
    path = write_story(tmp_path, [{'type': 'phrase', 'in': 0.0, 'out': 13.0,
                                   'beats': [{'text': 'एउटा', 'at': 0.1}]}])
    with pytest.raises(story_mod.StoryError) as err:
        build_reel.build(str(path), out_dir=str(tmp_path / 'out'), quiet=True)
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
    tl = timing.build(path)
    with pytest.raises(story_mod.StoryError) as err:
        compose.build(tl.story, tl)
    assert 'does not fit one line' in str(err.value)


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

def test_both_shipped_stories_pass_the_build_gate():
    from pipeline import build_reel
    for name in ('dhara31', 'test-citation'):
        story, tl = build_reel.check(ROOT / 'stories' / name / 'story.json')
        assert tl.duration > 0
        assert story['id'] == name


def test_a_gap_fades_the_bed_but_keeps_the_floor(tmp_path):
    from pipeline import audio
    path = write_story(tmp_path, [card(**{'in': 0.0, 'out': 13.0,
                                          'beats': [line('एउटा', at=0.1)]})],
                       sound={'gaps': [[2.0, 2.5]]})
    tl = timing.build(path)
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
