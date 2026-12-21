# -*- coding: utf-8 -*-
"""Where the aligner cuts a card: on the voice, not on the story's own guess.

A card's `in` is written before the take exists, from a word count and a rate. Once the
voice is made the audio is the only thing that says where a card really starts, and on
धारा २७ the guess was a whole phrase out: the story said card 5 began at 16.47 s, card 6
at 22.45 s and card 7 at 27.84 s, and the aligner put card 5 across two phrases and left
card 7 with a third of the voice its words need (164% off the speaking rate).

The pull toward the authored time is a tie-break, not an anchor: it cannot outweigh the
duration of the words against the duration of the phrase.
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import align  # noqa: E402

SR = 16000


def tone(seconds, freq=180.0, amp=0.3):
    t = np.arange(int(seconds * SR)) / SR
    return (np.sin(2 * np.pi * freq * t) * amp * 32767).astype(np.int16)


def quiet(seconds):
    return np.zeros(int(seconds * SR), np.int16)


def write_take(tmp_path, phrases, gaps=0.35):
    """A voice of `phrases` seconds of tone, one phrase per gap."""
    parts = []
    for i, dur in enumerate(phrases):
        parts.append(tone(dur))
        if i < len(phrases) - 1:
            parts.append(quiet(gaps))
    x = np.concatenate(parts)
    path = tmp_path / 'voice.wav'
    w = wave.open(str(path), 'wb')
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(x.tobytes())
    w.close()
    return str(path)


def words(n, q=4):
    """`n` words of `q` characters, so the text's own length is known exactly."""
    return ' '.join(['कुरा'[:q]] * n)


def story_for(tmp_path, voice, cards):
    story = {'id': 't', 'voice': voice, 'cards': cards}
    path = tmp_path / 'story.json'
    path.write_text(json.dumps(story, ensure_ascii=False), encoding='utf-8')
    return story


def test_a_card_is_cut_on_its_own_phrase_not_on_the_authored_time(tmp_path):
    # the text needs 22, 55 and 40 characters at the take's own rate; the voice says them
    # as 1.98 s, then two phrases of 2.60 and 2.35 s, then two of 2.00 and 1.60 s
    voice = write_take(tmp_path, [1.98, 2.60, 2.35, 2.00, 1.60])
    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 1.98, 'beats': [{'text': words(5) + ' हो', 'at': 0.0}]},
        # the authored start points at the middle of the second card's own voice
        {'type': 'phrase', 'in': 5.28, 'out': 7.98,
         'beats': [{'text': words(13) + ' छन्', 'at': 5.28}]},
        {'type': 'phrase', 'in': 7.98, 'out': 11.6, 'beats': [{'text': words(10), 'at': 7.98}]},
        {'type': 'end', 'in': 11.6, 'out': 12.8, 'beats': []},
    ]
    story = story_for(tmp_path, voice, cards)
    got = align.align(story, use_ctc=False)
    problems = align.check(story, got, voice)
    assert problems == [], problems
    spans = [(round(c['speech_start'], 1), round(c['speech_end'], 1))
             for c in got.cards if c.get('speech_start') is not None]
    # card 1 is the first phrase alone, card 3 the last two: the grouping the words ask for
    assert spans[0] == (0.0, 2.0), spans
    assert spans[1] == (2.3, 7.6), spans
    assert spans[2] == (8.0, 11.9), spans


def test_the_authored_time_still_breaks_a_tie(tmp_path):
    # two phrases of the same length and one card whose words fit either: the authored
    # time decides, which is what the pull is for
    voice = write_take(tmp_path, [1.0, 1.0])
    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 1.0, 'beats': [{'text': words(5), 'at': 0.0}]},
        {'type': 'phrase', 'in': 1.35, 'out': 2.4, 'beats': [{'text': words(5), 'at': 1.35}]},
        {'type': 'end', 'in': 2.4, 'out': 3.4, 'beats': []},
    ]
    story = story_for(tmp_path, voice, cards)
    got = align.align(story, use_ctc=False)
    spans = [(round(c['speech_start'], 1), round(c['speech_end'], 1))
             for c in got.cards if c.get('speech_start') is not None]
    assert spans[0] == (0.0, 1.0), spans
    assert spans[1] == (1.3, 2.3), spans


def test_a_blip_is_not_a_place_to_cut_a_card(tmp_path):
    # a 160 ms sound between two phrases: the gate's own detector cannot hear it, so a card
    # edge on it sits in what the gate calls silence. धारा २७ card 6 ended on one and the
    # gate measured 600 ms
    voice = write_take(tmp_path, [1.5, 0.16, 1.5], gaps=0.30)
    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 1.5, 'beats': [{'text': words(8), 'at': 0.0}]},
        {'type': 'phrase', 'in': 2.0, 'out': 3.9, 'beats': [{'text': words(8), 'at': 2.0}]},
        {'type': 'end', 'in': 3.9, 'out': 4.6, 'beats': []},
    ]
    story = story_for(tmp_path, voice, cards)
    got = align.align(story, use_ctc=False)
    problems = align.check(story, got, voice)
    assert problems == [], problems


def test_a_transcriber_boundary_in_a_pause_is_put_on_the_silence(tmp_path):
    # धारा २५, 2026-12-22: whisper's word times put card 3 at 6.99 s where the voice stops at
    # 6.98 and starts again at 7.76, so the caption sat on screen for three quarters of a
    # second before anyone spoke and the gate refused it. Where a card begins is the audio's
    # business; the transcript only says where the words are.
    voice = write_take(tmp_path, [1.0, 1.0], gaps=0.8)
    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 1.0, 'beats': [{'text': words(5), 'at': 0.0}]},
        {'type': 'phrase', 'in': 1.8, 'out': 2.8, 'beats': [{'text': words(5), 'at': 1.8}]},
        {'type': 'end', 'in': 2.8, 'out': 3.6, 'beats': []},
    ]
    story = story_for(tmp_path, voice, cards)
    # the transcript is 0.7 s early on the second card's words: it puts them in the pause
    heard = [{'w': w, 'start': t, 'end': t + 0.15, 'p': 0.95} for w, t in
             zip(words(5).split() + words(5).split(),
                 [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8])]
    (tmp_path / 'heard.json').write_text(json.dumps(heard, ensure_ascii=False), encoding='utf-8')
    got = align.align(story, use_ctc=False)
    assert got.method == 'whisper'
    problems = align.check(story, got, voice)
    assert problems == [], problems
    second = [c for c in got.cards if c.get('speech_start') is not None][1]
    assert abs(second['speech_start'] - 1.8) < 0.06, second['speech_start']
