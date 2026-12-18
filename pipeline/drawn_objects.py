# -*- coding: utf-8 -*-
"""Which card draws which object, and when. The one place that decision is made.

pk 2026-12-18 via main ("this style in km sambhidhan"): the object layer has to be
produced by the build itself, not composited on afterwards. The vocabulary is the one
he approved on the dhara 36 reel; the drawings live in pipeline/drawn.py.

The picker is deterministic and local. It reads each card's own words and the word
times the voice already gave them, and it writes one field, card['drawn'] =
{'kind': ..., 'at': ...}. No model call, no network, no hand-set field.

House rules, kept from the drawn layer in the other repo:
  * a card that already draws a shape of its own gets nothing (one visual per card);
  * a drawing needs an honest trigger in the card's own line, or the card stays type-only;
  * the same object never appears on two cards in a row, and at most MAX_PER_REEL draw;
  * the closing card stays clean, the way the law card and the closing card did on the
    approved reel;
  * every refusal is logged with the rule that refused it.

The trigger lists are frozen: changing one changes what the reel draws, so a change
needs a test and a note here.
"""
from __future__ import annotations

MAX_PER_REEL = 6

# Frozen Nepali triggers, matched at the START of a word so inflections hit
# (भोक -> भोकमरीमा, जोगाउ -> जोगाउने). Order is priority: a line that names two things
# draws the first, because that is what the card is about.
TRIGGERS = (
    ('sack', ('चामल', 'चावल', 'बोरा', 'गहुँ', 'अन्न', 'दाना')),
    # a call to speak (भन्नु) outranks the subject it names: that is what the card is doing
    ('bubble', ('भन्नु', 'भन्नुहोस्', 'भनिदिनु')),
    ('coin', ('रुपैयाँ', 'रुपैया', 'रु', 'पैसा', 'मूल्य', 'महसुल', 'दर', 'कमाइ', 'तलब', 'ऋण', 'खर्च')),
    ('plate', ('पस्क', 'थाल', 'भोजन', 'प्लेट', 'भात')),
    # hunger, not food in general: "खाना" names the subject of a card about money, which
    # drew the coin on the approved reel
    ('bowl', ('भोक', 'भोकमरी', 'भोकै', 'अनिकाल')),
    ('shield', ('जोगाउ', 'बचाउ', 'रक्षा', 'सुरक्षित')),
    ('seal', ('धारा', 'संविधान', 'कानुन', 'हक')),
    ('quake', ('भूकम्प', 'भुकम्प', 'कम्पन', 'भूस्खलन')),
    ('house', ('घर', 'भवन', 'डेरा')),
)

# Card types that draw a shape of their own: a counting numeral, a red panel under
# struck rows, a strike through a rule, the closing card.
OWN_SHAPE = ('fee', 'count', 'struck', 'rule', 'end')
# The law card stays clean on purpose: pk's approved dhara 36 reel carried no drawing on
# it, because the quote mark, the red rule and the citation already carry the card. Same
# for the closing card. This is the approval, not a preference of mine.
NO_DRAW_TYPES = ('law',)
# Fields that mean the card already carries a visual of some other kind.
VISUAL_KEYS = ('sticker', 'clip', 'stock_video', 'card_video', 'art', 'drawn',
               'primitive', 'panel', 'video', 'full_frame')

_PUNCT = '।॥,;:!?()[]"\'“”‘’…—-–/'


def words(text):
    return [w.strip(_PUNCT) for w in (text or '').split() if w.strip(_PUNCT)]


def card_text(card):
    """Everything the card says, as one string."""
    parts = []
    for key in ('beats', 'rows'):
        for unit in card.get(key) or []:
            if isinstance(unit, dict):
                parts.append(unit.get('text') or '')
    closing = card.get('closing')
    if isinstance(closing, dict):
        parts.append(closing.get('text') or '')
    return ' '.join(p for p in parts if p)


def _first(text_words, stems):
    for w in text_words:
        for stem in stems:
            if w.startswith(stem):
                return w
    return None


def pick(text):
    """(kind, the word that triggered it) for one card's own line, or (None, None)."""
    ws = words(text)
    kind = word = None
    for k, stems in TRIGGERS:
        w = _first(ws, stems)
        if w:
            kind, word = k, w
            break
    # One documented tie-break, from the approved reel: a card that names hunger AND
    # protection AND a right ("भोकले ज्यान जाने अवस्थाबाट जोगाउने हक पनि...") is a card
    # about the right, so it draws the shield; a card that names famine and a duty with no
    # right in it ("भोकमरीमा राज्यले जोगाउनुपर्छ...") draws the bowl. Both lines exist in
    # the dhara 36 reel and pk approved those two drawings on them.
    if kind == 'bowl':
        shield_word = _first(ws, dict(TRIGGERS)['shield'])
        right_word = _first(ws, ('हक', 'अधिकार'))
        if shield_word and right_word:
            return 'shield', shield_word
    return kind, word


def has_visual(card):
    if card.get('type') in OWN_SHAPE:
        return True
    return any(card.get(k) for k in VISUAL_KEYS)


def _spoken(card):
    """[(word, absolute seconds)] in the order the voice says them."""
    out = []
    for beat in card.get('beats') or []:
        text = beat.get('text') or ''
        times = beat.get('words') or []
        if times and len(times) == len(text.split()):
            for tok, w in zip(text.split(), times):
                at = w.get('at') if isinstance(w, dict) else w
                if at is not None:
                    out.append((tok.strip(_PUNCT), float(at)))
        elif beat.get('at') is not None:
            for tok in text.split():
                out.append((tok.strip(_PUNCT), float(beat['at'])))
    return out


def landing(card, kind):
    """When the object's own word is spoken, in seconds. Falls back to the card's start."""
    stems = dict(TRIGGERS).get(kind, ())
    for tok, at in _spoken(card):
        if any(tok.startswith(s) for s in stems):
            return at
    beats = card.get('beats') or []
    if beats and beats[0].get('at') is not None:
        return float(beats[0]['at'])
    return float(card.get('in') or 0.0)


def assign(story):
    """Set card['drawn'] where the rules allow one, and return one log row per card."""
    cards = story['cards']
    prev = None
    placed = 0
    log = []
    for i, card in enumerate(cards):
        kind = word = None
        if i == len(cards) - 1:
            why = 'close'
        elif card.get('type') in NO_DRAW_TYPES:
            why = 'law-card'
        elif has_visual(card):
            why = 'has-visual'
        elif placed >= MAX_PER_REEL:
            why = 'cap'
        else:
            kind, word = pick(card_text(card))
            why = 'ok' if kind else 'no-trigger'
            if kind and kind == prev:
                kind, why = None, 'repeat'
        if kind:
            card['drawn'] = {'kind': kind, 'at': landing(card, kind)}
            prev = kind
            placed += 1
        else:
            card.pop('drawn', None)
        log.append({'card': i, 'type': card.get('type'), 'drawn': kind, 'word': word,
                    'rule': why, 'at': (card.get('drawn') or {}).get('at')})
    return log


def summarise(log):
    drawn = [r for r in log if r['drawn']]
    counts = {}
    for r in drawn:
        counts[r['drawn']] = counts.get(r['drawn'], 0) + 1
    drawn_txt = ', '.join('%s x%d' % (k, v) for k, v in sorted(counts.items())) or 'none'
    refused = ['%d:%s' % (r['card'], r['rule']) for r in log if not r['drawn']]
    return ('Drawn objects: %d of %d cards drawn (%s)'
            % (len(drawn), len(log), drawn_txt)
            + ('; refused ' + ' '.join(refused) if refused else ''))
