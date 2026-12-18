# -*- coding: utf-8 -*-
"""The director: the step that decides how a story is told, and writes it down.

Rules decide almost everything. A model, when one is configured, may break four ties
and nothing else. Every decision lands in the story file, so a human can overrule any
of it by editing JSON.

    python3 -m pipeline.director stories/dhara31/story.json --dry        # what it would change
    python3 -m pipeline.director stories/dhara31/story.json --density    # how dense the cut is
    python3 -m pipeline.director stories/dhara31/story.json --calibrate  # rules vs the author
    python3 -m pipeline.director stories/dhara31/story.json --write      # write the decisions in

Nothing here invents times: every time it writes is a time the story already had.
"""
import argparse
import copy
import json
import sys

from . import moves, story as story_mod, timing as timing_mod

# ---- the closed lexicons --------------------------------------------------

RED = ('शुल्क', 'निःशुल्क', 'हक', 'दण्डनीय', 'अनिवार्य', 'बर्खास्त', 'मृत्युदण्ड',
       'जेल', 'रोक्का', 'जरिवाना', 'कानुन', 'दण्ड')
FEE_WORDS = ('शुल्क', 'महसुल', 'दस्तुर', 'जरिवाना', 'तिर्नु', 'रकम')
FUNCTION = ('र', 'पनि', 'हो', 'छ', 'हुन्छ', 'भने', 'तर', 'तैपनि', 'र?', 'छ?', 'के')
ARTICLE_MARKERS = ('धारा', 'ऐन', 'दफा', 'संविधान')
TURN_OPENERS = ('तर', 'तैपनि')
UNITS = ('दिन', 'वर्ष', 'महिना', 'घण्टा', 'हप्ता')

FULL_FRAME_CAP = 2


def _words(text):
    return str(text).split()


def _red_word(card):
    """The one word that carries the card, from the closed lexicon."""
    best = None
    for beat in card.get('beats') or []:
        for word in _words(beat['text']):
            bare = word.strip('।,?!')
            if bare in FUNCTION:
                continue
            if bare in RED and (best is None or len(bare) > len(best)):
                best = bare
    return best


def _card_type(card, index, total, story):
    beats = card.get('beats') or []
    text = ' '.join(b['text'] for b in beats)
    kicker = card.get('kicker') or ''
    if card.get('amount'):
        return 'fee'
    if card.get('number'):
        return 'count'
    if len(card.get('rows') or []) >= 2:
        return 'struck'
    if not beats:
        return 'end' if index == total - 1 else 'phrase'
    if any(m in kicker for m in ARTICLE_MARKERS) and len(beats) > 1:
        return 'law'
    if sum(1 for w in FEE_WORDS if w in text) >= 2:
        return 'struck'
    if 'रु' in text:
        return 'fee'
    if len(beats) == 1 and len(_words(text)) <= 4 and text.strip().endswith('।'):
        return 'rule'
    return 'phrase'


def _opens_with_turn(card):
    beats = card.get('beats') or []
    return bool(beats) and _words(beats[0]['text'])[0].strip('।,') in TURN_OPENERS


# ---- the rules ------------------------------------------------------------

def decide(story, model=None):
    """Return a copy of the story with the decisions filled in."""
    out = copy.deepcopy(story)
    cards = out['cards']
    total = len(cards)

    # 1. card type from the text
    for i, card in enumerate(cards):
        card['type'] = _card_type(card, i, total, out)

    # 2. the red word, one per card, never twice in a row, never on the red ground
    previous_red = False
    for card in cards:
        for beat in card.get('beats') or []:
            beat.pop('tone', None)
        if card['type'] == 'struck':
            previous_red = False
            continue
        word = _red_word(card)
        if word and not previous_red:
            for beat in card.get('beats') or []:
                if word in _words(beat['text']):
                    beat['tone'] = 'red'
                    break
            previous_red = True
        else:
            previous_red = False

    # 3. full frame: a card that opens on the turn, plus the end card, capped
    full = [i for i, c in enumerate(cards) if c['type'] == 'end' or _opens_with_turn(c)]
    if model and model.get('full_frame_index') in range(total):
        idx = model['full_frame_index']
        if idx not in full and len(full) < FULL_FRAME_CAP:
            full.append(idx)
    full = full[:FULL_FRAME_CAP]
    for i, card in enumerate(cards):
        if i in full:
            card['full_frame'] = True
            card.setdefault('scrim', 130)
        else:
            card.pop('full_frame', None)
            card.pop('scrim', None)

    # 4. moves: red short beat stamps, struck rows are phrases with a drawn strike,
    #    the counter's number counts, everything else takes the type's default, and no
    #    two beats in a row get the same move
    last_move = None
    for i, card in enumerate(cards):
        for j, beat in enumerate(card.get('beats') or []):
            if card['type'] == 'struck':
                move = 'struck_stack'
            elif beat.get('tone') == 'red' and len(_words(beat['text'])) <= 3:
                move = 'stamp_land'
            elif card['type'] == 'count' and j == len(card['beats']) - 1:
                move = 'hero_slam'
            else:
                move = moves.entrance(card['type'], j)
            if move == last_move:
                move = 'rise_settle' if move != 'rise_settle' else 'word_chain'
            beat['move'] = move
            last_move = move

    # 5. sound from the structure
    hits = []
    # main 2026-12-18: a whoosh on every cut is wallpaper. It fires only where the card changes
    # shape - a full-frame card, a struck card, a count, the close - so silence at a minor cut is
    # what makes the whoosh at a major one land.
    WHOOSH_TYPES = ('struck', 'count', 'end')
    for i, card in enumerate(cards):
        if card.get('full_frame') or card['type'] in WHOOSH_TYPES:
            hits.append({'kind': 'whoosh', 'at': round(card['in'], 3), 'gain': 0.06})
        if card.get('full_frame') and i:
            hits.append({'kind': 'subdrop', 'at': round(card['in'], 3), 'gain': 0.4})
        for beat in card.get('beats') or []:
            if beat.get('tone') == 'red':
                hits.append({'kind': 'keytick', 'at': round(beat['at'], 3), 'gain': 0.04})
                if '?' in beat['text']:
                    hits.append({'kind': 'riser', 'at': round(max(card['in'], beat['at'] - 0.4), 3),
                                 'gain': 0.2})
        for row in card.get('rows') or []:
            hits.append({'kind': 'stamp', 'at': round(row['at'], 3), 'gain': 0.3, 'freq': 90})
        if card['type'] == 'fee' and card.get('amount'):
            hits.append({'kind': 'tick', 'at': round(card['amount']['at'], 3), 'gain': 0.2})
        if card['type'] == 'count' and card.get('number'):
            at = round(card['number']['at'], 3)
            hits.append({'kind': 'big', 'at': at, 'gain': 0.7, 'freq': 50})
            hits.append({'kind': 'burst', 'at': at, 'gain': 0.7})
    out.setdefault('sound', {})
    out['sound']['hits'] = sorted(hits, key=lambda h: h['at'])

    # 6. pacing: one lift at the longest quiet pause per card, gaps before a big hit and
    #    before a full-frame turn, and never a lift within 0.5 s of a red beat
    fps = out.get('fps', 30)
    reds = sorted(b['at'] for c in cards for b in (c.get('beats') or [])
                  if b.get('tone') == 'red')
    lifts = []
    for card in cards:
        beats = card.get('beats') or []
        if len(beats) < 2:
            continue
        gaps = [(beats[k + 1]['at'] - beats[k]['at'], beats[k]['at'] + 0.1,
                 beats[k + 1]['at'] - 0.1) for k in range(len(beats) - 1)]
        if not gaps:
            continue
        length, a, b = max(gaps)
        if length > 0.6 and not any(a - 0.5 <= r <= b + 0.5 for r in reds):
            lifts.append([round(a, 2), round(b, 2)])
    gaps = []
    for hit in out['sound']['hits']:
        if hit['kind'] in ('big', 'burst'):
            gaps.append([round(max(0.0, hit['at'] - 0.2), 2), round(hit['at'], 2)])
    for card in cards:
        if card.get('full_frame'):
            gaps.append([round(max(0.0, card['in'] - 0.2), 2), round(card['in'], 2)])
    gaps = sorted({tuple(g) for g in gaps})
    lifts = [l for l in lifts if not any(l[0] < g[1] and g[0] < l[1] for g in gaps)]
    out['sound']['lifts'] = lifts
    out['sound']['gaps'] = [list(g) for g in gaps]

    # 7. a plain-language note per card, for the human reading the file
    for i, card in enumerate(cards):
        beats = card.get('beats') or []
        red = next((b['text'] for b in beats if b.get('tone') == 'red'), None)
        why = ['type %s from the text' % card['type']]
        if red:
            why.append('red on "%s" (closed lexicon)' % red)
        if card.get('full_frame'):
            why.append('full frame: opens on the turn or is the end card')
        if beats:
            why.append('moves: %s' % ', '.join(b.get('move', '') for b in beats))
        card['director'] = {'why': '; '.join(why)}
    out.setdefault('director', {})['rules'] = 'card type, red word, moves, full frame, sound and pacing'
    return out


# ---- the gate -------------------------------------------------------------

WHITELIST_BEAT = ('tone', 'move')
WHITELIST_CARD = ('type', 'full_frame', 'scrim', 'director', 'beats', 'sound')


class GateError(story_mod.StoryError):
    pass


def gate(before, after):
    """Refuse a directed story that changed anything it was not allowed to change."""
    if len(before['cards']) != len(after['cards']):
        raise GateError('the director changed the number of cards (%d -> %d)'
                        % (len(before['cards']), len(after['cards'])))
    for i, (b_card, a_card) in enumerate(zip(before['cards'], after['cards'])):
        b_beats = b_card.get('beats') or []
        a_beats = a_card.get('beats') or []
        if len(b_beats) != len(a_beats):
            raise GateError('card %d: the beat count changed (%d -> %d)'
                            % (i + 1, len(b_beats), len(a_beats)))
        for j, (b_beat, a_beat) in enumerate(zip(b_beats, a_beats)):
            if b_beat['text'] != a_beat['text']:
                raise GateError('card %d beat %d: the words changed. The director may not '
                                'rewrite the script: %r -> %r'
                                % (i + 1, j + 1, b_beat['text'], a_beat['text']))
            if abs(float(b_beat['at']) - float(a_beat['at'])) > 1e-9:
                raise GateError('card %d beat %d: the timing changed (%.2f -> %.2f); the '
                                'director does not invent times'
                                % (i + 1, j + 1, b_beat['at'], a_beat['at']))
            for key in a_beat:
                if key in b_beat or key in ('text', 'at') or key in WHITELIST_BEAT:
                    continue
                if True:
                    raise GateError('card %d beat %d: the director wrote "%s", which is '
                                    'outside its whitelist' % (i + 1, j + 1, key))
        if a_card.get('type') not in story_mod.CARD_TYPES:
            raise GateError('card %d: type %r is not one this pipeline builds'
                            % (i + 1, a_card.get('type')))
        for key in a_card:
            if key in b_card or key in WHITELIST_CARD:
                continue
            if True:
                raise GateError('card %d: the director wrote "%s", outside its whitelist'
                                % (i + 1, key))
        if a_card.get('full_frame') and not a_card.get('scrim'):
            raise GateError('card %d: full frame without a scrim' % (i + 1))
    reds = [i for i, c in enumerate(after['cards'])
            if any(b.get('tone') == 'red' for b in (c.get('beats') or []))]
    for a, b in zip(reds, reds[1:]):
        if b == a + 1:
            raise GateError('cards %d and %d are both red; never two red cards in a row'
                            % (a + 1, b + 1))
    for i, card in enumerate(after['cards']):
        red = [b for b in (card.get('beats') or []) if b.get('tone') == 'red']
        if len(red) > 1:
            raise GateError('card %d has %d red beats; one per card' % (i + 1, len(red)))
        if card.get('type') == 'struck' and red:
            raise GateError('card %d is the struck card and cannot carry red on red' % (i + 1))
    if sum(1 for c in after['cards'] if c.get('full_frame')) > FULL_FRAME_CAP:
        raise GateError('more than %d full-frame cards' % FULL_FRAME_CAP)
    for card in after['cards']:
        for beat in card.get('beats') or []:
            if beat.get('move') not in moves.MOVES:
                raise GateError('card %d: "%s" is not a move in the library'
                                % (after['cards'].index(card) + 1, beat.get('move')))
    return True


def merge(before, after):
    """Only the director's fields, laid back onto the original story."""
    out = copy.deepcopy(before)
    for b_card, a_card in zip(out['cards'], after['cards']):
        b_card['type'] = a_card['type']
        for key in ('full_frame', 'scrim', 'director'):
            if key in a_card:
                b_card[key] = a_card[key]
            else:
                b_card.pop(key, None)
        for b_beat, a_beat in zip(b_card.get('beats') or [], a_card.get('beats') or []):
            for key in WHITELIST_BEAT:
                if key in a_beat:
                    b_beat[key] = a_beat[key]
                else:
                    b_beat.pop(key, None)
    out['sound'] = after['sound']
    out['director'] = after.get('director', {})
    return out


# ---- reports --------------------------------------------------------------

def density(story):
    """How much the cut actually does: the number that says whether it is a slideshow."""
    cards = story['cards']
    reds = sum(1 for c in cards for b in (c.get('beats') or []) if b.get('tone') == 'red')
    used = sorted({b.get('move') for c in cards for b in (c.get('beats') or []) if b.get('move')})
    sound = story.get('sound') or {}
    from . import motion
    counted = copy.deepcopy(cards)
    for card in counted:
        pulses = moves.card_pulses(card, story.get('fps', 30))
        if pulses:
            card['events'] = sorted(set((card.get('events') or []) + pulses))
    holds = [g for g in motion.event_gaps(counted, fps=story.get('fps', 30)) if g[3] > 30]
    return {
        'cards': len(cards),
        'reds': reds,
        'distinct_moves': len(used),
        'moves': used,
        'full_frame': sum(1 for c in cards if c.get('full_frame')),
        'lifts': len(sound.get('lifts') or []),
        'gaps': len(sound.get('gaps') or []),
        'hits': len(sound.get('hits') or []),
        'holds_over_30': len(holds),
    }


def strip(story):
    """The script with every authored decision removed: what the rules see."""
    out = copy.deepcopy(story)
    out['sound'] = {}
    out.pop('director', None)
    for card in out['cards']:
        card['type'] = 'phrase'
        card.pop('full_frame', None)
        card.pop('scrim', None)
        card.pop('director', None)
        for beat in card.get('beats') or []:
            beat.pop('tone', None)
            beat.pop('move', None)
    return out


def calibrate(story):
    """Run the rules on the stripped script and compare with what the author chose."""
    authored = story
    directed = decide(strip(story))
    fields = {'card type': [0, 0], 'red beat': [0, 0], 'move': [0, 0], 'full frame': [0, 0]}
    for a_card, d_card in zip(authored['cards'], directed['cards']):
        fields['card type'][1] += 1
        fields['card type'][0] += a_card.get('type') == d_card.get('type')
        a_red = next((b['text'] for b in (a_card.get('beats') or []) if b.get('tone') == 'red'), None)
        d_red = next((b['text'] for b in (d_card.get('beats') or []) if b.get('tone') == 'red'), None)
        fields['red beat'][1] += 1
        fields['red beat'][0] += a_red == d_red
        fields['full frame'][1] += 1
        fields['full frame'][0] += bool(a_card.get('full_frame')) == bool(d_card.get('full_frame'))
        for i, (a_beat, d_beat) in enumerate(zip(a_card.get('beats') or [],
                                                 d_card.get('beats') or [])):
            # what the cut actually plays today is the type's default entrance
            played = a_beat.get('move') or moves.entrance(a_card.get('type', 'phrase'), i)
            fields['move'][1] += 1
            fields['move'][0] += played == d_beat.get('move')
    return {k: (v[0], v[1], round(100.0 * v[0] / v[1], 1) if v[1] else None)
            for k, v in fields.items()}


# ---- the optional model ---------------------------------------------------

MODEL_FIELDS = ('red_beat', 'full_frame_index', 'signature_move', 'type_override')
MODEL_PROMPT = """You are choosing how a Nepali news reel is told. You do not write and you
do not time anything. Answer with JSON only:
{"red_beat": <beat index for the one red word, or null>,
 "full_frame_index": <card index for a full-frame turn, or null>,
 "signature_move": <one move name from the list, or null>,
 "type_override": {<card index>: <card type>} }
Beats in order: %s
Card types: %s
Moves: %s
"""


def ask_model(story, call):
    """Ask a model for the four tie-breaks. `call` takes a prompt and returns text."""
    beats = ['%d:%s' % (i, b['text']) for i, b in enumerate(
        b for c in story['cards'] for b in (c.get('beats') or []))]
    prompt = MODEL_PROMPT % ('\n'.join(beats), ', '.join(story_mod.CARD_TYPES),
                             ', '.join(sorted(moves.MOVES)))
    for attempt in (1, 2):
        try:
            raw = call(prompt)
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('not an object')
            return {k: data.get(k) for k in MODEL_FIELDS if k in data}
        except (ValueError, TypeError, json.JSONDecodeError):
            if attempt == 2:
                return None
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description='Decide how a story is told, and write it down.')
    ap.add_argument('story')
    ap.add_argument('--dry', action='store_true', help='print the diff, change nothing')
    ap.add_argument('--write', action='store_true', help='write the decisions into the story')
    ap.add_argument('--only-moves', action='store_true',
                    help='write only the moves and the director notes, leaving the authored '
                         'types, reds and sound as they are')
    ap.add_argument('--density', action='store_true', help='report decision density')
    ap.add_argument('--calibrate', action='store_true', help='rules against the author')
    args = ap.parse_args(argv)

    with open(args.story, 'r', encoding='utf-8') as fh:
        voice_field = json.load(fh).get('voice')
    story = story_mod.load(args.story)
    if args.density:
        print(json.dumps(density(story), ensure_ascii=False, indent=2))
        return 0
    if args.calibrate:
        for field, (same, total, pct) in calibrate(story).items():
            print('%-12s %3d/%-3d  %s%%' % (field, same, total, pct))
        return 0

    directed = decide(story)
    gate(story, directed)
    merged = merge(story, directed)
    if args.dry or not args.write:
        for key in ('type', 'full_frame'):
            for i, (b, a) in enumerate(zip(story['cards'], merged['cards'])):
                if b.get(key) != a.get(key):
                    print('card %d %-10s %r -> %r' % (i + 1, key, b.get(key), a.get(key)))
        for i, (b_card, a_card) in enumerate(zip(story['cards'], merged['cards'])):
            for b, a in zip(b_card.get('beats') or [], a_card.get('beats') or []):
                for key in ('tone', 'move'):
                    if b.get(key) != a.get(key):
                        print('card %d beat %-24s %-5s %r -> %r'
                              % (i + 1, b['text'][:24], key, b.get(key), a.get(key)))
        for key in ('lifts', 'gaps'):
            if (story.get('sound') or {}).get(key) != merged['sound'].get(key):
                print('sound.%-6s %r -> %r' % (key, (story.get('sound') or {}).get(key),
                                               merged['sound'].get(key)))
        if len((story.get('sound') or {}).get('hits') or []) != len(merged['sound']['hits']):
            print('sound.hits %d -> %d' % (len((story.get('sound') or {}).get('hits') or []),
                                           len(merged['sound']['hits'])))
        return 0
    merged['voice'] = voice_field
    if args.only_moves:
        for b_card, a_card in zip(story['cards'], merged['cards']):
            b_card['director'] = a_card['director']
            for b_beat, a_beat in zip(b_card.get('beats') or [], a_card.get('beats') or []):
                b_beat['move'] = a_beat['move']
        merged = story
    with open(args.story, 'w', encoding='utf-8') as fh:
        json.dump(merged, fh, ensure_ascii=False, indent=2)
        fh.write('\n')
    print('wrote the decisions into %s' % args.story)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
