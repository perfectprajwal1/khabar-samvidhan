# -*- coding: utf-8 -*-
"""The story file: everything the pipeline knows about one reel.

A story is one JSON file beside its voice file. It holds the cards, the words on
each card, when each word is spoken, and the sound cues. Nothing about the reel is
hard-coded in the code, so a new reel is a new folder under `stories/`, not a new
script.

    stories/<id>/story.json
    stories/<id>/voice.ogg      (or .wav / .mp3 / .m4a)

Times are seconds from the first frame. Every `at` is when the word starts in the
voice; `in`/`out` are the card's window on the timeline.
"""
import json
from pathlib import Path

from . import moves

# The types compose.py actually builds. A type that is not here is not a story
# error to be tolerated: it would reach compose.build() and die there.
CARD_TYPES = ('phrase', 'law', 'fee', 'rule', 'struck', 'count', 'end')
RETIRED_CARD_TYPES = ('hook', 'lines', 'panel', 'bubble', 'citation', 'act', 'action')
TONES = ('paper', 'dim', 'faint', 'red')

# Fields a story may carry that this pipeline does not draw. They are refused rather
# than validated and ignored, so nobody writes a knob that does nothing.
UNDRAWN_FIELDS = ('chip', 'reds', 'flash', 'bar')
VOICE_SUFFIXES = ('.ogg', '.wav', '.mp3', '.m4a', '.opus', '.flac')
WHOOSH_WINDOW = 0.06   # a whoosh has to sit on the cut it marks, within this


class StoryError(Exception):
    """A story that cannot be built. The message says which field and why."""


def load(path):
    """Read and validate one story file. Returns a plain dict, with the voice
    file resolved to an absolute path."""
    p = Path(path)
    if p.is_dir():
        p = p / 'story.json'
    if not p.is_file():
        raise StoryError('no story file at %s' % p)
    try:
        story = json.loads(p.read_text('utf-8'))
    except ValueError as exc:
        raise StoryError('%s is not valid JSON: %s' % (p, exc))

    if not isinstance(story, dict):
        raise StoryError('%s must hold one JSON object' % p)
    for key in ('id', 'voice', 'cards'):
        if key not in story:
            raise StoryError('%s: missing "%s"' % (p, key))
    if not isinstance(story['cards'], list) or not story['cards']:
        raise StoryError('%s: "cards" must be a non-empty list' % p)

    story['fps'] = int(story.get('fps', 30))
    if story['fps'] <= 0:
        raise StoryError('%s: "fps" must be a positive whole number' % p)
    story['band'] = int(story.get('band', 960))
    if story['band'] <= 0 or story['band'] > 1920:
        raise StoryError('%s: "band" must be between 1 and 1920' % p)

    voice = Path(story['voice'])
    if not voice.is_absolute():
        voice = p.parent / voice
    if not voice.is_file():
        raise StoryError('%s: the voice file "%s" is not there (looked for %s)'
                         % (p, story['voice'], voice))
    if voice.suffix.lower() not in VOICE_SUFFIXES:
        raise StoryError('%s: the voice file should be audio (%s), found "%s"'
                         % (p, ' '.join(VOICE_SUFFIXES), voice.suffix))
    story['voice'] = str(voice)
    story['path'] = str(p)
    story['dir'] = str(p.parent)

    for i, card in enumerate(story['cards']):
        _check_card(p, i, card)
    _check_windows(p, story['cards'])
    _check_sound(p, story.get('sound') or {}, story['cards'])
    story.setdefault('sound', {})
    return story


def _num(where, card_i, field, value, allow_zero=True):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise StoryError('%s: card %d "%s" must be a number, found %r'
                         % (where, card_i + 1, field, value))
    if value < 0 or (value == 0 and not allow_zero):
        raise StoryError('%s: card %d "%s" cannot be %r'
                         % (where, card_i + 1, field, value))


def _check_card(where, i, card):
    if not isinstance(card, dict):
        raise StoryError('%s: card %d must be an object' % (where, i + 1))
    kind = card.get('type')
    if kind in RETIRED_CARD_TYPES:
        raise StoryError('%s: card %d uses the retired type %r. It is not built any more; '
                         'the types this pipeline builds are %s'
                         % (where, i + 1, kind, ', '.join(CARD_TYPES)))
    if kind not in CARD_TYPES:
        raise StoryError('%s: card %d has type %r; the types this pipeline builds are %s'
                         % (where, i + 1, kind, ', '.join(CARD_TYPES)))
    for field in ('in', 'out'):
        if field not in card:
            raise StoryError('%s: card %d (%s) is missing "%s"'
                             % (where, i + 1, kind, field))
        _num(where, i + 1, field, card[field])
    if card['out'] <= card['in']:
        raise StoryError('%s: card %d (%s) ends at %.2f before it starts at %.2f'
                         % (where, i + 1, kind, card['out'], card['in']))

    lines = card.get('beats') or card.get('lines') or []
    if not isinstance(lines, list):
        raise StoryError('%s: card %d (%s) "lines" must be a list'
                         % (where, i + 1, kind))
    for j, line in enumerate(lines):
        if not isinstance(line, dict) or not str(line.get('text', '')).strip():
            raise StoryError('%s: card %d (%s) line %d needs "text"'
                             % (where, i + 1, kind, j + 1))
        if 'at' not in line:
            raise StoryError('%s: card %d (%s) line %d needs "at"'
                             % (where, i + 1, kind, j + 1))
        _num(where, i + 1, 'at', line['at'])
        if not (card['in'] - 1e-6 <= line['at'] <= card['out'] + 1e-6):
            raise StoryError('%s: card %d (%s) line %d starts at %.2f, outside the card '
                             'window %.2f-%.2f'
                             % (where, i + 1, kind, j + 1, line['at'], card['in'], card['out']))
        if 'move' in line and line['move'] not in moves.MOVES:
            raise StoryError('%s: card %d (%s) line %d has move %r; the moves are %s'
                             % (where, i + 1, kind, j + 1, line['move'],
                                ', '.join(sorted(moves.MOVES))))
        tone = line.get('tone', 'paper')
        if tone not in TONES:
            raise StoryError('%s: card %d (%s) line %d has tone %r; known tones are %s'
                             % (where, i + 1, kind, j + 1, tone, ', '.join(TONES)))

    # a whoosh marks a cut: it is on the cut or it is not doing its job
    for field in UNDRAWN_FIELDS:
        if field in card or any(field in (line or {})
                                for line in (card.get('beats') or card.get('lines') or [])):
            raise StoryError('%s: card %d (%s) uses "%s", which this pipeline does not draw. '
                             'Remove it, or wire it in compose.py first.'
                             % (where, i + 1, kind, field))
    _check_element_times(where, i, card)



def _check_element_times(where, i, card):
    """Every timed thing a card draws has to fall inside the card's own window.

    A row, a closing line, a counting number or a strike that lands after the card
    ends gets an empty layer window: motion never draws it, and the content vanishes
    with no error. So they are checked exactly like beats.
    """
    kind = card['type']
    timed = []
    for field in ('rows', 'beats'):
        for j, row in enumerate(card.get(field) or []):
            if isinstance(row, dict) and 'at' in row:
                timed.append(('%s %d' % (field[:-1], j + 1), row['at']))
    for field in ('closing', 'number', 'amount'):
        item = card.get(field)
        if isinstance(item, dict) and 'at' in item:
            timed.append((field, item['at']))
    if isinstance(card.get('strike'), (int, float)) and not isinstance(card.get('strike'), bool):
        timed.append(('strike', card['strike']))
    for label, at in timed:
        _num(where, i + 1, label + '.at', at)
        if not (card['in'] - 1e-6 <= at <= card['out'] + 1e-6):
            raise StoryError('%s: card %d (%s) %s.at is %.2f, outside the card window '
                             '%.2f-%.2f, so it would never be drawn'
                             % (where, i + 1, kind, label, at, card['in'], card['out']))


def _check_windows(where, cards):
    """Cards play one after another: sorted, and none starting inside the one before."""
    last_out = 0.0
    for i, card in enumerate(cards):
        if card['in'] < last_out - 1e-6:
            raise StoryError('%s: card %d (%s) starts at %.2f, inside the card before it '
                             '(which ends at %.2f). Cards are written in play order.'
                             % (where, i + 1, card['type'], card['in'], last_out))
        last_out = card['out']


def _check_sound(where, sound, cards=()):
    hits = sound.get('hits') or []
    if not isinstance(hits, list):
        raise StoryError('%s: "sound.hits" must be a list' % where)
    for i, hit in enumerate(hits):
        if not isinstance(hit, dict) or 'kind' not in hit or 'at' not in hit:
            raise StoryError('%s: sound hit %d needs "kind" and "at"' % (where, i + 1))
        _num(where, 0, 'sound hit at', hit['at'])
        if 'gain' in hit:
            if not isinstance(hit['gain'], (int, float)) or hit['gain'] < 0:
                raise StoryError('%s: sound hit %d has a bad "gain"' % (where, i + 1))
    cuts = set()
    for card in cards:
        cuts.add(round(card['in'], 3))
        for field in ('beats', 'lines', 'rows'):
            for row in card.get(field) or []:
                if isinstance(row, dict) and 'at' in row:
                    cuts.add(round(row['at'], 3))
        for field in ('closing', 'number', 'amount'):
            item = card.get(field)
            if isinstance(item, dict) and 'at' in item:
                cuts.add(round(item['at'], 3))
    for i, hit in enumerate(hits):
        if hit.get('kind') != 'whoosh' or not cuts:
            continue
        nearest = min(cuts, key=lambda c: abs(c - hit['at']))
        if abs(nearest - hit['at']) > WHOOSH_WINDOW + 1e-9:
            raise StoryError(
                '%s: the whoosh at %.2f s is %.2f s off the nearest cut (%.2f s), so it '
                'lands in the middle of a shot instead of on the change. Move it to %.2f.'
                % (where, hit['at'], abs(nearest - hit['at']), nearest, nearest))
    for i, gap in enumerate(sound.get('gaps') or []):
        if (not isinstance(gap, list) or len(gap) != 2
                or not all(isinstance(v, (int, float)) for v in gap) or gap[1] <= gap[0]):
            raise StoryError('%s: sound gap %d must be [start, end] with end > start'
                             % (where, i + 1))
    for i, lift in enumerate(sound.get('lifts') or []):
        if (not isinstance(lift, list) or len(lift) != 2
                or not all(isinstance(v, (int, float)) for v in lift) or lift[1] <= lift[0]):
            raise StoryError('%s: sound lift %d must be [start, end] with end > start'
                             % (where, i + 1))

