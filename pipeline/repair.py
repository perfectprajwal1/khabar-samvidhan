# -*- coding: utf-8 -*-
"""The repairer: the script gate's own fix, run before a story is built.

pk asked "will it correct itself", and the answer has to be yes, so this is the loop
that makes it yes:

    check -> if it fails, rewrite only the failing cards -> check again -> stop at two

What it can change, and nothing else:

  * a card that ends mid-sentence is merged into the card after it, so the sentence is
    whole again and not one word of it is rewritten;
  * a legal word in the narration is swapped for the everyday word the rule names
    (खाद्य -> खाना, नागरिक -> मान्छे, ...), in that line only;
  * too many cards are cut down by merging the two shortest neighbours.

What it cannot change, and will not pretend to:

  * the quote card. It is the article, word for word; a quote that does not match the
    printed clause is a STOP that goes to pk, not a rewrite;
  * an opening that names the article number, or a script that is too short. Those need
    a person to write a line, and this repairer has no model and invents no words.

    python3 -m pipeline.repair stories/dhara36/story.json           # what it would change
    python3 -m pipeline.repair stories/dhara36/story.json --write   # change it
"""
import argparse
import copy
import json
import os
import sys

from . import script as script_mod
from . import story as story_mod

MAX_ROUNDS = 2


def _log_say(log, message):
    if log is not None:
        log(message)


def _merge(story, i):
    """Join card i into card i+1: the sentence is made whole, the words are untouched."""
    cards = story['cards']
    a, b = cards[i], cards[i + 1]
    joined = [dict(x) for x in script_mod.beats(a)] + [dict(x) for x in script_mod.beats(b)]
    b.pop('lines', None)
    b['beats'] = joined
    b['in'] = a['in']
    cards.pop(i)
    return a, b


def _swap_unless_defined(pattern, plainer, text):
    """Swap the word everywhere except where the line is defining it.

    main 2026-12-19 (GLM audit): the explain card names the article's own word on purpose
    ("उपयुक्त भनेको सुहाउँदो घर हो।"). Swapping the term being defined left the card explaining
    a word that is no longer the article's, and the explain rule then failed on a line the
    repairer had itself broken.
    """
    out, last = [], 0
    for m in pattern.finditer(text):
        tail = text[m.end():m.end() + 8]
        if tail.startswith(' भनेको') or tail.startswith(' मतलब'):
            continue
        out.append(text[last:m.start()])
        out.append(plainer)
        last = m.end()
    out.append(text[last:])
    return ''.join(out)


def sound_on_cuts(story):
    """Whooshes sit on cuts. Returns whether a whoosh had to be moved.

    main 2026-12-19: after a card is merged the old cuts are gone, so they are put back on
    the cuts that are there now.

    main 2026-12-20: the aligner re-attaches a whoosh to the card boundary it found, and a
    card's displayed window starts 120 ms before its first word, so on a take whose pause
    sits between those two times the whoosh is left in the hole between two cards. The
    धारा २८ build was refused for it - "the whoosh at 3.67 s is 0.37 s off the nearest cut
    (4.04 s)" - and every whoosh in that story was 0.08 to 0.63 s off its cut. Once the
    structure is final, the whooshes go on the cuts that exist now.
    """
    sound = story.setdefault('sound', {})
    before = [(h.get('kind'), float(h.get('at') or 0.0)) for h in (sound.get('hits') or [])]
    hits = [h for h in (sound.get('hits') or []) if h.get('kind') != 'whoosh']
    cards = story['cards']
    for card in cards[1:]:
        hits.append({'kind': 'whoosh', 'at': round(float(card['in']), 3), 'gain': 0.22})
    # a hit that no longer falls inside any card would be mixed into nothing
    inside = []
    for hit in hits:
        at = float(hit['at'])
        if any(float(c['in']) - 1e-6 <= at <= float(c['out']) + 1e-6 for c in cards):
            inside.append(hit)
    sound['hits'] = sorted(inside, key=lambda h: h['at'])
    after = [(h.get('kind'), float(h.get('at') or 0.0)) for h in sound['hits']]
    return before != after


def _sound(story):
    """The old name for sound_on_cuts, for the repair paths that do not use the answer."""
    sound_on_cuts(story)


def _write(story):
    """Put the repaired story back in its own file, so the file and the reel agree."""
    data = {k: v for k, v in story.items() if k not in ('path', 'dir')}
    data['voice'] = os.path.relpath(story['voice'], story['dir'])
    for card in data['cards']:
        card.pop('events', None)
    with open(story['path'], 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def _round(story, found, log):
    """One round of repairs. Returns the changes it made, as sentences for the log."""
    changes = []
    cards = story['cards']

    # the quote is never edited, and a quote that is wrong is a stop
    hard = [p for p in found if p.code == 'quote']
    if hard:
        raise story_mod.StoryError(
            'STOP: the quote card does not match the printed article, and the repairer '
            'does not touch it.\n  %s' % '\n  '.join(p.message for p in hard))

    # a legal word in the narration: the rule names the everyday word
    for p in [p for p in found if p.code == 'banned']:
        card = cards[p.card]
        if card.get('type') in script_mod.QUOTE_TYPES:
            continue
        # main 2026-12-18: the quote is never machine-rewritten, and a merge can carry the
        # quote into a card that is no longer typed law, so the words are checked too.
        whole = script_mod.bare(script_mod.card_text(card))
        if any(script_mod.bare(q) in whole for q in script_mod.OFFICIAL.values()):
            continue
        for beat in script_mod.beats(card):
            text = str(beat.get('text', ''))
            for word, plainer in script_mod.BANNED:
                if script_mod._word(word).search(text):
                    text = _swap_unless_defined(script_mod._word(word), plainer, text)
                    changes.append('card %d: "%s" -> "%s"' % (p.card + 1, word, plainer))
            beat['text'] = text

    # a card that ends mid-sentence: joined to the card after it, so nothing is cut
    for p in sorted([p for p in found if p.code == 'split'], key=lambda p: -p.card):
        if p.card >= len(cards) - 1:
            continue
        if cards[p.card + 1].get('type') == 'end':
            if p.card == 0:
                continue
            before = script_mod.card_text(cards[p.card - 1])
            a, b = _merge(story, p.card - 1)
            changes.append('card %d ended mid-sentence ("%s"); it is now part of card %d: '
                           '"%s"' % (p.card + 1, script_mod.card_text(a), p.card, before))
            continue
        a, b = _merge(story, p.card)
        changes.append('card %d ended mid-sentence ("%s"); it is now the start of the '
                       'card after it: "%s"'
                       % (p.card + 1, script_mod.card_text(a), script_mod.card_text(b)))

    # too many cards: the two shortest neighbours become one
    talk = script_mod.spoken(story)
    while len(talk) > script_mod.SPOKEN_CARDS[1]:
        # main 2026-12-19 (GLM audit): this merge had no law-card guard, so it could join the
        # lead line into the quote. Same guard merge_for_timing already carries.
        pairs = [(len(script_mod.card_text(c).split()) + len(script_mod.card_text(cards[i + 1]).split()), i)
                 for i, c in enumerate(cards[:-1])
                 if cards[i + 1].get('type') != 'end'
                 and cards[i].get('type') not in script_mod.QUOTE_TYPES
                 and cards[i + 1].get('type') not in script_mod.QUOTE_TYPES]
        if not pairs:
            break
        _, i = min(pairs)
        a, b = _merge(story, i)
        changes.append('card %d was one of %d cards; it is now part of the next one: "%s"'
                       % (i + 1, len(talk), script_mod.card_text(b)))
        talk = script_mod.spoken(story)

    # main 2026-12-19: the gate is on and the close does not ask for the word. The ask is one
    # fixed sentence out of gate.json, not a word this file invents, so the repairer may write
    # it; the same sentence is what the card, the caption and the bot carry.
    gate_on = script_mod.gate()
    ask = str(gate_on.get('line') or '').strip()
    if gate_on.get('enabled') and ask:
        for _p in [p for p in found if p.code == 'close']:
            talk = script_mod.spoken(story)
            if not talk:
                continue
            last = talk[-1]
            before = script_mod.card_text(last)
            beats = script_mod.beats(last)
            if not beats:
                continue
            beats[0]['text'] = ask
            # main 2026-12-20: the beats after the ask were blanked, and a blank line is not a
            # line - story.load refuses a card whose line has no text, so the repaired file
            # could not be read back and the run died with a second, unrelated error. The close
            # is the ask and nothing else, so the rest go.
            del beats[1:]
            changes.append('card %d is the close and did not ask for the word ("%s"); it now '
                           'carries the ask: "%s"' % (cards.index(last) + 1, before, ask))

    if changes:
        _sound(story)
    return changes


def merge_for_timing(story, cards, write=True, log=print):
    """A card the voice cannot fit is joined to the card before it.

    main 2026-12-18: this is the fix for a timing failure, not a text one. A one-request take
    runs its sentences together, so a card boundary can land in the middle of speech and the
    sync gate refuses the build. Merging puts the words back in one window instead of guessing
    a boundary the audio does not have. It never touches the quote card.
    """
    merged = []
    for i in sorted(set(cards), reverse=True):
        if i <= 0 or i >= len(story['cards']):
            if i == 0 and len(story['cards']) > 1 and story['cards'][0].get('type') != 'end':
                i = 1
            else:
                continue
        kinds = (story['cards'][i].get('type'), story['cards'][i - 1].get('type'))
        # never the quote card, and never the close: the end card holds the article's
        # name, not a line of the script (main 2026-12-18: a cascade put two cards there).
        if any(k in script_mod.QUOTE_TYPES or k == 'end' for k in kinds):
            continue
        # main 2026-12-20: the line that announces the quote is its own card by rule. Merging
        # it into the card before it made a reel that passed the sync gate and then failed the
        # script rule (धारा ३०, run 50520971840, after a 46-minute Kaggle join). The take has to
        # give that line a real pause; the card structure is not where this gets fixed.
        # main 2026-12-20, main's instruction: a merge fixes timing by taking a card away, and
        # the script rule counts cards. Refusing here means the build fails at step 4 with the
        # count named, instead of passing the gate, spending a Kaggle join, and failing step 7.
        spoken_now = len(script_mod.spoken(story))
        if spoken_now - 1 < script_mod.SPOKEN_CARDS[0]:
            _log_say(log, '  card %d cannot be merged: the reel has %d spoken cards and the rule '
                          'takes %d to %d, so joining it would leave too few'
                      % (i + 1, spoken_now, script_mod.SPOKEN_CARDS[0], script_mod.SPOKEN_CARDS[1]))
            continue
        if (i + 1 < len(story['cards'])
                and story['cards'][i + 1].get('type') in script_mod.QUOTE_TYPES):
            _log_say(log, '  card %d announces the quote and stays its own card, so the take '
                          'has to give it a real pause; it is not merged' % (i + 1))
            continue
        a, b = _merge(story, i - 1)
        merged.append('card %d would not fit its window; it is now part of card %d: "%s"'
                      % (i + 1, i, script_mod.card_text(b)))
    if merged:
        _sound(story)
        if write:
            _write(story)
        for line in merged:
            _log_say(log, '  repaired: %s' % line)
    return merged


def drop_longest(story):
    """Drop the longest body card when the reel is simply too long.

    main 2026-12-19: the writer sometimes answers with nine cards and 41 s of speech, and
    merging two cards cannot shorten what the words themselves take. The card that goes is the
    longest one that is not the quote, not the card straight after it (that one explains the
    quote) and not the close. The previous card keeps the dropped card's window, so the
    timeline stays whole.
    """
    cards = story['cards']
    spoken = [c for c in cards if c.get('type') != 'end' and script_mod.card_text(c)]
    if len(spoken) <= script_mod.SPOKEN_CARDS[0]:
        return None
    law_at = next((i for i, c in enumerate(cards) if c.get('type') in script_mod.QUOTE_TYPES),
                  None)
    keep = set()
    if law_at is not None:
        keep = {law_at, law_at + 1}
    cands = [(len(script_mod.card_text(c).split()), i) for i, c in enumerate(cards)
             if c.get('type') != 'end' and script_mod.card_text(c) and i not in keep]
    if not cands:
        return None
    words, i = max(cands)
    dropped = cards.pop(i)
    if i > 0 and cards[i - 1].get('type') != 'end':
        cards[i - 1]['out'] = dropped['out']
    _sound(story)
    return ('card %d was %d words; it is dropped so the reel fits its length'
            % (i + 1, words))


def run(story, rounds=MAX_ROUNDS, write=True, log=print):
    """Check, repair, check again. Returns the repaired story, or raises with what is
    still wrong after `rounds` repairs."""
    for _ in range(rounds):
        found = script_mod.problems(story)
        if not found:
            return story
        if script_mod.exempt_reason(story):
            return story
        changes = _round(story, found, log)
        # too long, and merging did not make it fit: drop the longest body card
        over = [p for p in script_mod.problems(story) if p.code in ('duration', 'count')]
        if over:
            dropped = drop_longest(story)
            if dropped:
                changes = list(changes) + [dropped]
        if not changes:
            break
        for line in changes:
            _log_say(log, '  repaired: %s' % line)
        if write:
            _write(story)

    left = script_mod.problems(story)
    if left:
        raise story_mod.StoryError(
            'the script is still not written for a %s reader after %d repair%s, so this '
            'story does not build:\n  %s\n'
            'These need a person to write the line; the repairer has no model and invents '
            'no words. The rules are in docs/script-rules.md.'
            % (script_mod.READER, rounds, '' if rounds == 1 else 's',
               '\n  '.join(p.message for p in left)))
    return story


def main(argv=None):
    ap = argparse.ArgumentParser(description='Repair a story to the class 6 script rule.')
    ap.add_argument('story')
    ap.add_argument('--write', action='store_true',
                    help='write the repairs into the story file (default: show them only)')
    args = ap.parse_args(argv)
    try:
        story = story_mod.load(args.story)
    except story_mod.StoryError as exc:
        print(exc)
        return 2
    why = script_mod.exempt_reason(story)
    if why:
        print('EXEMPT  %s: %s' % (story['id'], why))
        return 0
    print(script_mod.table(copy.deepcopy(story)))
    print('')
    try:
        run(story, write=args.write, log=print)
    except story_mod.StoryError as exc:
        print(exc)
        return 1
    print('')
    print(script_mod.table(story))
    if not args.write:
        print('\n(nothing written; add --write to keep the repairs)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
