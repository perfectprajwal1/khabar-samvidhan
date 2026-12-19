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

import os

MAX_PER_REEL = 4   # main 2026-12-18: six of eight alternated like a metronome

# Frozen Nepali triggers, matched at the START of a word so inflections hit
# (भोक -> भोकमरीमा, जोगाउ -> जोगाउने). Order is priority: a line that names two things
# draws the first, because that is what the card is about.
TRIGGERS = (
    # ---- the nine from the approved dhara 36 reel, in the order that reproduces it ----
    # rice in the house, not grain in the field: गहुँ and अन्न belong to the wheat spike, which is
    # what a card about a crop is about
    ('sack', ('चामल', 'चावल', 'बोरा', 'दाना')),
    # a call to speak (भन्नु) outranks the subject it names: that is what the card is doing
    ('bubble', ('भन्नु', 'भन्नुहोस्', 'भनिदिनु')),
    ('coin', ('रुपैयाँ', 'रुपैया', 'पैसा', 'मूल्य', 'महसुल', 'दर', 'कमाइ', 'तलब', 'ऋण', 'खर्च', 'शुल्क')),
    ('plate', ('पस्क', 'थाल', 'भोजन', 'प्लेट', 'भात')),
    # hunger, not food in general: "खाना" names the subject of a card about money, which
    # drew the coin on the approved reel
    ('bowl', ('भोक', 'भोकमरी', 'भोकै', 'अनिकाल')),
    ('shield', ('जोगाउ', 'बचाउ', 'रक्षा', 'सुरक्षित')),
    ('seal', ('धारा', 'संविधान', 'कानुन', 'ऐन', 'हक')),
    ('quake', ('भूकम्प', 'भुकम्प', 'कम्पन', 'भूस्खलन')),
    # the key before the house: "घरको साँचो हरायो" is a card about the key
    ('key', ('चाबी', 'साँचो')),
    # जग्गा / जमिन fall back to the house: main 2026-12-18, after the fence was dropped
    ('house', ('घर', 'भवन', 'डेरा', 'जग्गा', 'जमिन', 'घडेरी')),

    # ---- courts and police ----
    ('gavel', ('अदालत', 'न्याय', 'फैसला', 'मुद्दा', 'न्यायाधीश')),
    ('cuffs', ('पक्राउ', 'हिरासत', 'अपराध', 'दोषी', 'अभियुक्त', 'प्रहरी')),
    ('bars', ('जेल', 'कारागार', 'थुना', 'थुनुवा')),

    # ---- elections, the state, citizenship ----
    ('ballot', ('चुनाव', 'निर्वाचन', 'मतदान', 'मतदाता', 'उम्मेदवार')),
    ('megaphone', ('आन्दोलन', 'विरोध', 'नारा', 'माग', 'घोषणा', 'धर्ना')),
    ('idcard', ('नागरिकता', 'नागरिक', 'परिचयपत्र')),
    ('gov', ('सरकार', 'राज्य', 'मन्त्रालय', 'प्रदेश', 'वडा', 'स्थानीय तह', 'संसद')),

    # ---- money, tax, wages ----
    ('envelope', ('ज्याला', 'पारिश्रमिक', 'तलब', 'बोनस')),
    ('note', ('बजेट', 'अनुदान', 'भत्ता', 'राजस्व', 'करदाता', 'सहुलियत', 'ऋणमोचन')),

    # ---- power and water ----
    ('bolt', ('बिजुली', 'विद्युत', 'करेन्ट', 'लोडसेडिङ')),
    ('bulb', ('बत्ती', 'लाइट', 'ऊर्जा')),
    ('tap', ('टुटी', 'धारो', 'नलको', 'पानीको धारा')),
    ('drop', ('पानी', 'खानेपानी', 'मुहान', 'सिंचाइ')),

    # ---- weather, land, farming ----
    ('wheat', ('गहुँ', 'धान', 'बाली', 'किसान', 'मकै')),
    ('seedling', ('बीउ', 'कृषि', 'रोपाइँ', 'खेती')),
    ('tree', ('रुख', 'वन', 'जंगल', 'वृक्ष')),

    # ---- roads and transport ----
    ('road', ('सडक', 'बाटो', 'राजमार्ग', 'गोरेटो')),
    ('bus', ('यातायात', 'यात्रु', 'बसपार्क', 'गाडी', 'सार्वजनिक सवारी')),
    ('bridge', ('पुल', 'पुलेसो')),
    # the mountain before the weather: "हिमालमा हिउँ पग्लियो" is a card about the mountain
    ('mountain', ('हिमाल', 'पहाड', 'पर्वत', 'लेक')),
    ('cloud', ('बादल', 'वर्षा', 'मौसम', 'हिउँ', 'असिना', 'खडेरी')),

    # ---- school, health, work, children ----
    ('book', ('किताब', 'पुस्तक', 'पाठ्यक्रम', 'पाठ्यपुस्तक', 'पुस्तकालय')),
    ('pencil', ('पेन्सिल', 'कलम', 'साक्षर', 'लेख्न')),
    ('cross', ('अस्पताल', 'स्वास्थ्य', 'उपचार', 'बिरामी', 'स्वास्थ्यकर्मी')),
    ('pill', ('औषधि', 'ट्याब्लेट', 'भिटामिन')),
    ('syringe', ('सुई', 'खोप', 'भ्याक्सिन')),
    ('bag', ('स्कुल', 'विद्यालय', 'बच्चा', 'छात्र', 'भर्ना', 'शिक्षक')),

    # ---- property ----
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

# A stem that starts a word it does not mean. "घरायसी" (household) starts with घर (house) and a
# house on a card about a household electricity bill is the wrong object. Matched as a prefix of
# the word, so the whole family of compounds is excluded at once.
NOT = {'house': ('घरायसी', 'घरबाट'), 'coin': ('दरिलो',), 'bag': ('बच्चाबच्चा',)}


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


def _first(text_words, stems, kind=None):
    for w in text_words:
        for stem in stems:
            if w.startswith(stem) and not any(w.startswith(no) for no in NOT.get(kind, ())):
                return w
    return None


# a place the line names: where it happens, never what it is about
SETTING = {'house'}


def matches(text):
    """Every object this card's own line names, in priority order: [(kind, word), ...].

    One documented tie-break, from the approved reel: a card that names hunger AND protection
    AND a right ("भोकले ज्यान जाने अवस्थाबाट जोगाउने हक पनि...") is a card about the right, so
    it draws the shield; a card that names famine and a duty with no right in it
    ("भोकमरीमा राज्यले जोगाउनुपर्छ...") draws the bowl. Both lines are in dhara 36 and pk
    approved those two drawings on them.
    """
    ws = words(text)
    out = []
    for k, stems in TRIGGERS:
        w = _first(ws, stems, k)
        if w:
            out.append((k, w))
    # main 2026-12-19 (GLM audit): a place the line names is where the story happens, not what
    # it is about, so it never outranks a thing: "पानीले घर बगायो" draws the water. The rest of
    # TRIGGERS' order is curated and documented card by card on the approved dhara 36 reel, so
    # it is left alone. Sorting everything by word order drew a house on "घरको चामल सकियो",
    # where the picture is the sack.
    if out and out[0][0] in SETTING:
        first_thing = next((i for i, pair in enumerate(out) if pair[0] not in SETTING), None)
        if first_thing:
            out.insert(0, out.pop(first_thing))
    kinds = [k for k, _ in out]
    if out and out[0][0] == 'bowl' and 'shield' in kinds and _first(ws, ('हक', 'अधिकार')):
        shield = [pair for pair in out if pair[0] == 'shield'][0]
        out = [shield] + [pair for pair in out if pair[0] != 'shield']
    return out


def pick(text, avoid=None):
    """(kind, the word that triggered it) for one card's own line, or (None, None).

    `avoid` is the object the card before it drew. A card that names a second object picks
    that one rather than repeating the drawing next door: a story that says "बिजुली" on
    every card can still draw a bolt, then a meter, then a coin, all from its own words.
    """
    found = matches(text)
    for k, w in found:
        if k != avoid:
            return k, w
    if found:
        return None, found[0][1]
    return None, None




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


def article_number(story):
    """The article number a text-bearing object should carry: the story's own.

    The seal draws the number that carries the right, so it comes from the story and never
    from the library. `article.ghost` is the numeral the reel already uses behind the type;
    `article.number` is the fallback, with everything but the Devanagari digits dropped.
    """
    art = story.get('article') or {}
    ghost = art.get('ghost')
    if ghost:
        return str(ghost)
    digits = ''.join(ch for ch in str(art.get('number') or '') if ch in '०१२३४५६७८९')
    return digits or None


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
            kind, word = pick(card_text(card), avoid=prev)
            why = 'ok' if kind else ('repeat' if word else 'no-trigger')
        if kind:
            card['drawn'] = {'kind': kind, 'at': landing(card, kind)}
            if kind in ('seal',):
                num = article_number(story)
                if num:
                    card['drawn']['num'] = num
            prev = kind
            placed += 1
        else:
            card.pop('drawn', None)
        log.append({'card': i, 'type': card.get('type'), 'drawn': kind, 'word': word,
                    'rule': why, 'at': (card.get('drawn') or {}).get('at')})
    return log


MISS_LOG = 'docs/drawn-misses.md'


def misses(log, story):
    """The cards that got no drawing because the library had nothing for them.

    main 2026-12-18 (pk: "ok now wire it"): the layer is the default path now, so a card
    that draws nothing is a gap in the library rather than a decision someone made. The
    build writes every gap down with the card's own line, so the next object is added from
    a real story instead of from a guess about what stories say.
    """
    out = []
    for row in log:
        if row['drawn'] or row['rule'] not in ('no-trigger', 'repeat'):
            continue
        card = story['cards'][row['card']]
        out.append({'card': row['card'], 'type': row['type'], 'rule': row['rule'],
                    'word': row['word'], 'text': card_text(card)})
    return out


def record_misses(story, miss_rows, path=None):
    """Append this build's gaps to the library log, once each. Returns how many were new."""
    if not miss_rows:
        return 0
    path = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                MISS_LOG)
    seen = set()
    try:
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                if line.startswith('| '):
                    cells = [c.strip() for c in line.strip().strip('|').split('|')]
                    if len(cells) >= 3:
                        seen.add((cells[0], cells[2]))
    except OSError:
        pass
    new = [m for m in miss_rows if (story['id'], m['text']) not in seen]
    if not new:
        return 0
    fresh = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8') as fh:
        if fresh:
            fh.write('# Drawn objects: the cards the library could not draw\n\n'
                     'One row per card that the picker left as type only, written by the\n'
                     'build itself. A row here is a request for an object (or a trigger) in\n'
                     'the library, from a story that really ran, not from a guess.\n\n'
                     '| story | card | line | why |\n| --- | --- | --- | --- |\n')
        for m in new:
            why = 'no object for these words' if m['rule'] == 'no-trigger' \
                else 'the object next door already drew (%s)' % (m['word'] or '')
            fh.write('| %s | %d (%s) | %s | %s |\n'
                     % (story['id'], m['card'], m['type'], m['text'].replace('|', '/'), why))
    return len(new)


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
