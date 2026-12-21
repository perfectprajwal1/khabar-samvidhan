# -*- coding: utf-8 -*-
"""The transcriber's words against the script's words.

A take is aligned by matching the script's words to the words a transcriber heard in the
same take. The transcriber misspells Nepali and hears extra words, so the match has to
survive both without shifting every word after the one it got wrong.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import align  # noqa: E402


def test_a_misspelled_word_is_still_the_same_word():
    assert align.similar_word('गर्नुस', 'करनोस') >= align.MATCH_MIN
    assert align.similar_word('कमेन्ट', 'कमेंट') >= align.MATCH_MIN


def test_a_two_letter_word_needs_an_exact_match():
    assert align.match_min('छ') == 1.0
    assert align.similar_word('छ', 'हो') < 1.0


def test_an_extra_heard_word_does_not_shift_the_rest():
    want = ['तिमीले', 'कहिल्यै', 'कुटपिट', 'भोगेको', 'न्याय']
    have = ['तिमिले', 'कहिले', 'कुट्पिट', 'हम्', 'भोगेको', 'न्याय']
    pairs = align.match_words(want, have)
    assert [i for i, _ in pairs] == [0, 1, 2, 3, 4]
    assert [j for _, j in pairs] == [0, 1, 2, 4, 5]


def test_a_dropped_heard_word_is_skipped_rather_than_faked():
    want = ['धारा', 'एक्काइस', 'हाम्रो', 'संविधानमा']
    have = ['धारा', 'हाम्रो', 'संविधान']
    pairs = align.match_words(want, have)
    assert pairs == [(0, 0), (2, 1), (3, 2)]


def test_a_card_edge_in_silence_is_moved_onto_the_speech():
    """main 2026-12-21: २६'s third build failed on four card STARTS that sat in the pause before
    their own first word - 240, 330, 550 and 420 ms from where the speech begins. The gate
    measures distance in either direction, so an edge in silence is as wrong as one inside
    speech: a start moves forward to the onset, an end back to the offset."""
    runs = [(1.0, 2.0), (3.0, 4.0)]
    assert align._edge_in_gap(2.4, runs, 'start') == 3.0, 'a start in the pause waits for the speech'
    assert align._edge_in_gap(2.4, runs, 'end') == 2.0, 'an end in the pause stops at the speech'
    assert align._edge_in_gap(3.5, runs, 'start') is None, 'an edge inside speech is not in a gap'
