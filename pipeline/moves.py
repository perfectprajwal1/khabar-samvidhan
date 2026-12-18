# -*- coding: utf-8 -*-
"""The move library: every entrance, exit, emphasis and build a card can use.

A move is data, not code: the frames, the curve, and what it does to position,
opacity, scale, rotation, blur, clip or tint. `motion.Layer` knows how to draw all
of those, so a new move is a row in MOVES and a line in docs/motion-reference.md.

The assignment at the bottom picks moves by card type and by where a beat sits in
its card, so a reel never plays the same entrance twice in a row.

Nothing here reads the voice. Timing stays in the story.
"""
from . import motion

# name: (mode, frames, curve, extras)
MOVES = {
    # entrances
    'rise_settle':    ('phrase', 14, 'expo-out', {'slide': (0.0, 40.0), 'blur_from': 10.0}),
    'word_chain':     ('phrase', 12, 'expo-out', {'slide': (0.0, 28.0), 'blur_from': 6.0}),
    'hero_slam':      ('pop', 12, 'back-out', {'scale_from': 0.94, 'slide': (0.0, 0.0),
                                               'blur_from': 0.0}),
    'baseline_drop':  ('phrase', 10, 'quint-out', {'slide': (0.0, -22.0), 'blur_from': 4.0}),
    'slide_rule_in':  ('phrase', 12, 'quint-out', {'slide': (-46.0, 0.0), 'blur_from': 0.0}),
    'source_fade':    ('phrase', 10, 'linear', {'slide': (0.0, 0.0), 'blur_from': 0.0}),
    'panel_rise':     ('phrase', 14, 'expo-out', {'slide': (0.0, 52.0), 'blur_from': 8.0}),
    'clip_reveal':    ('clip', 10, 'in-out', {'clip_edge': 'left'}),
    'scale_step':     ('pop', 10, 'quint-out', {'scale_from': 0.97, 'slide': (0.0, 0.0)}),
    'cut_hard':       ('cut', 1, 'linear', {}),
    # a word arriving on its own voice: a short fade with a 6 px lift, so a line builds
    # word by word without any word popping as its own event
    'word_arrive':    ('phrase', 4, 'expo-out', {'slide': (0.0, 6.0), 'blur_from': 0.0}),
    # emphasis
    'red_turn':       ('phrase', 8, 'linear', {'tint': (215, 20, 30, 255)}),
    'underline_draw': ('draw', 8, 'linear', {}),
    'word_pulse':     ('pulse', 12, 'linear', {}),
    'breathe':        ('breathe', 16, 'linear', {}),
    'ghost_double':   ('phrase', 12, 'expo-out', {'slide': (0.0, 30.0), 'blur_from': 6.0}),
    # stamps
    'stamp_land':     ('stamp', 14, 'back-out', {'scale_from': 1.06}),
    # builds
    'struck_stack':   ('phrase', 12, 'quint-out', {'slide': (0.0, 34.0), 'blur_from': 6.0}),
    'number_echo':    ('pop', 10, 'quint-out', {'scale_from': 0.96}),
    # strikes
    'strike_draw':    ('draw', 9, 'linear', {}),
    'strike_slam':    ('draw', 6, 'quint-out', {}),
    'strike_double':  ('draw', 9, 'linear', {}),
    # counters
    'roll_up':        ('count', 20, 'quint-out', {}),
    'unit_slide':     ('phrase', 10, 'quint-out', {'slide': (24.0, 0.0), 'blur_from': 0.0}),
    # wipes and scrims
    'scrim_fall':     ('phrase', 18, 'in-out', {'slide': (0.0, -40.0), 'blur_from': 0.0}),
    'red_wash':       ('phrase', 12, 'in-out', {'slide': (0.0, 0.0), 'blur_from': 0.0}),
    'curtain_exit':   ('phrase', 12, 'in', {'slide': (0.0, 60.0), 'blur_from': 0.0}),
    # frame moves
    'camera_push':    ('cut', 1, 'linear', {}),
    'pull_settle':    ('cut', 1, 'linear', {}),
    'x_shove':        ('cut', 1, 'linear', {}),
}

# card type -> the moves it uses, in the order its beats take them
ASSIGNMENT = {
    'phrase': ['hero_slam', 'rise_settle', 'word_chain', 'cut_hard', 'baseline_drop',
               'slide_rule_in', 'scale_step'],
    'law': ['clip_reveal', 'clip_reveal', 'rise_settle'],
    'fee': ['roll_up'],
    'rule': ['rise_settle'],
    'struck': ['struck_stack'],
    'count': ['rise_settle', 'word_chain', 'hero_slam'],
    'end': ['stamp_land'],
}

PULSE_EVERY = 12     # frames between ambient pulses inside a long hold
BEAT_LEAD = 0.120    # a line starts this long before its own first spoken word (the card's lead)
WORD_LEAD = 2        # a word starts arriving this many frames before its own voice, so the
                     # 4-frame arrival completes 2 frames after it and the bias is zero-mean
WORD_MERGE = 2       # entrances this close are one movement, not two
MAX_WORD_DRIFT = 0.120   # the word gate: never further than this from its own voice


def word_entrances(words, fps, lead=WORD_LEAD, merge=WORD_MERGE):
    """When each drawn word starts arriving, from the times the voice gave it.

    A word arrives one frame before its own spoken start, so the picture and the voice
    land together. Two words whose entrances would fall within two frames of each other
    are pulled onto the earlier entrance, so a fast phrase reads as one movement rather
    than a flicker of separate pops; the pull never puts a word further than 120 ms
    ahead of its own voice, which is the same limit the card edges are held to.
    """
    out, prev = [], None
    for w in words:
        at = float(w['at'])
        t = round(at - lead / float(fps), 3)
        if prev is not None and t - prev < merge / float(fps) \
                and at - prev <= MAX_WORD_DRIFT:
            t = prev
        out.append(t)
        prev = t
    return out


def apply(layer, name):
    """Give a layer the properties of a named move."""
    mode, frames, curve, extras = MOVES[name]
    layer.mode = mode
    layer.frames = frames
    layer.curve = curve
    layer.slide = extras.get('slide', layer.slide)
    layer.scale_from = extras.get('scale_from', layer.scale_from)
    layer.blur_from = extras.get('blur_from', layer.blur_from)
    layer.clip_edge = extras.get('clip_edge', layer.clip_edge)
    layer.tint = extras.get('tint', layer.tint)
    return layer


def entrance(card_type, index):
    """The entrance a beat takes: by card type, then position, so it never repeats."""
    options = ASSIGNMENT.get(card_type) or ASSIGNMENT['phrase']
    if card_type == 'phrase':
        return options[index % len(options)]
    return options[min(index, len(options) - 1)]


def beat_windows(card, fps):
    """A beat starts BEAT_LEAD before its own first spoken word and leaves 4 frames before the next.

    2026-12-17 (pk via main): a line's entrance comes from its own first spoken word, with the same
    120 ms lead the card uses, not from 3 frames of an authored number. Where two lines share a card
    each lands on its own words, so the card no longer opens and then shows the rest of its lines
    early. The card's own opening still wins where it is later, which only happens on a card the
    aligner merged.
    """
    beats = card.get('beats') or []
    out = []
    for i, beat in enumerate(beats):
        start = max(card['in'], beat['at'] - BEAT_LEAD)
        end = beats[i + 1]['at'] - 4.0 / fps if i + 1 < len(beats) else card['out']
        out.append((beat, start, max(start + 1.0 / fps, end)))
    return out


def tail_start(card, fps):
    """When the last timed element of a card has finished arriving: after it, the card
    still breathes until it cuts."""
    last = card['in']
    for row in card.get('rows') or []:
        last = max(last, row['at'])
    for field in ('closing', 'amount', 'number'):
        item = card.get(field)
        if isinstance(item, dict) and 'at' in item:
            frames = int(item.get('frames', 20)) / float(fps)
            last = max(last, item['at'] + frames)
    return last


def card_pulses(card, fps):
    """Every ambient pulse a card will actually draw, for the hold check.

    The same windows compose.py draws in: a beat holds until the next beat, a struck
    row until the next row or its closing line, and a counter holds from the moment
    it stops counting.
    """
    times = []
    for beat, start, end in beat_windows(card, fps):
        times.extend(pulse_times(start, end, fps))
    rows = card.get('rows') or []
    closing = card.get('closing') if isinstance(card.get('closing'), dict) else None
    for i, row in enumerate(rows):
        if i + 1 < len(rows):
            end = rows[i + 1]['at'] - 4.0 / fps
        elif closing:
            end = closing['at'] - 3.0 / fps
        else:
            end = card['out']
        times.extend(pulse_times(row['at'] - 3.0 / fps, end, fps))
    if closing:
        times.extend(pulse_times(closing['at'] - 3.0 / fps, card['out'], fps))
    for field in ('number', 'amount'):
        item = card.get(field)
        if isinstance(item, dict) and 'at' in item:
            start = item['at'] + int(item.get('frames', 0)) / float(fps)
            times.extend(pulse_times(start, card['out'], fps))
    # the tail of a card still breathes until it cuts, which is what end() and the
    # counters draw
    times.extend(pulse_times(tail_start(card, fps), card['out'], fps))
    return sorted(set(times))


def hold_spans(card, fps):
    """The windows a line breathes through, from its arrival to where it leaves."""
    spans = [(start, end) for _beat, start, end in beat_windows(card, fps)]
    rows = card.get('rows') or []
    closing = card.get('closing') if isinstance(card.get('closing'), dict) else None
    for i, row in enumerate(rows):
        if i + 1 < len(rows):
            end = rows[i + 1]['at'] - 4.0 / fps
        elif closing:
            end = closing['at'] - 3.0 / fps
        else:
            end = card['out']
        spans.append((row['at'] - 3.0 / fps, end))
    if closing:
        spans.append((closing['at'] - 3.0 / fps, card['out']))
    for field in ('number', 'amount'):
        item = card.get(field)
        if isinstance(item, dict) and 'at' in item:
            # a counter is moving from the moment it starts counting
            spans.append((item['at'], card['out']))
    return spans


def card_events(card, fps):
    """Every moment something starts arriving on this card, in the order it arrives:
    each word of each line where the voice gave word times, each line where it did not."""
    times = []
    for unit in (card.get('beats') or []) + (card.get('rows') or []):
        if not isinstance(unit, dict):
            continue
        if unit.get('words'):
            times.extend(word_entrances(unit['words'], fps))
        elif 'at' in unit:
            times.append(float(unit['at']))
    closing = card.get('closing')
    if isinstance(closing, dict) and 'at' in closing:
        if closing.get('words'):
            times.extend(word_entrances(closing['words'], fps))
        else:
            times.append(float(closing['at']))
    for field in ('number', 'amount'):
        item = card.get(field)
        if isinstance(item, dict) and 'at' in item:
            times.append(float(item['at']))
    if isinstance(card.get('strike'), (int, float)) and not isinstance(card.get('strike'), bool):
        times.append(float(card['strike']))
    for extra in card.get('events') or []:
        times.append(float(extra))
    return sorted(times)


def pulse_times(start, end, fps):
    """Ambient pulses: a phrase breathes every PULSE_EVERY frames while it holds, so a
    long pause is never a frozen frame. These are real drawn events, and the build's
    hold check counts them because they come from here."""
    step = PULSE_EVERY / float(fps)
    out = []
    t = start + 8.0 / fps          # the first breath comes soon after the phrase lands
    while t < end - 0.10:
        out.append(round(t, 3))
        t += step
    return out
