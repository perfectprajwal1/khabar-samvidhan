# -*- coding: utf-8 -*-
"""The script gate: who the reel is written for, and what that forbids.

pk, 2026-12-18: "i cant understand what it is telling", "we are teaching exlaing to 6
class level people", "very basix way". So the reader is a class 6 student, about 12, and
a script is held to that before a frame is drawn.

The rules are in docs/script-rules.md. This module is the half of them a machine can
check; pipeline/repair.py is the half that can fix itself.

    python3 -m pipeline.script stories/dhara36/story.json      # the verdict on one story

Two rules stay with a person, and the doc says so: one idea per card, and every line
something a 12 year old would say out loud to a friend. What is here is what a machine
can decide without taste: a card that ends mid-sentence, a legal word in the narration,
an opening that names the article, the card count, the length, and whether the quoted
article is still the article.
"""
import argparse
import re
import sys
from collections import namedtuple

from . import story as story_mod

READER = 'class 6, about 12 years old'

SPOKEN_CARDS = (7, 8)          # the end card is not counted
SPEECH_SECONDS = (24.0, 36.0)  # "about 30 seconds", with room either side

TERMINATORS = ('।', '॥', '?', '!')
TRAILING = '"\'”’»«'
QUOTE_TYPES = ('law',)
# main 2026-12-18: the card after the quote turns the article's hardest word into
# something a child can picture, in the shape "X भनेको ...".
DEFINITION_MARKERS = ('भनेको', 'मतलब')

# pk via main 2026-12-19: a word a 12 year old would not say gets explained on the card after
# the quote, in the same "X भनेको ..." shape. This is the body vocabulary that needs it: the
# words an article brings with it that a child does not use at the tea shop. The quote card is
# not counted; the article explains itself there.
HARD_WORDS = (
    'छुवाछूत', 'भेदभाव', 'उत्पत्ति', 'आवास', 'उपयुक्त', 'निवारक', 'नजरबन्द',
    'समुदाय', 'व्यवसाय', 'शारीरिक', 'जातीय', 'समानता', 'स्वतन्त्रता', 'गोपनीयता',
)

# The legal vocabulary the narration may not use, and the word it says instead. The
# quote card is exempt from all of it: that card is the article, word for word.
BANNED = (
    ('खाद्य', 'खाना'),
    ('सम्बन्धी', 'को बारेमा'),
    ('नागरिक', 'मान्छे'),
    ('अर्थात्', 'मतलब'),
    ('तथा', 'र'),
    ('बमोजिम', 'अनुसार'),
    ('प्रत्येक', 'हरेक'),
    ('सुनिश्चित', 'पक्का'),
    ('मौलिक', 'आधारभूत'),
    ('प्रदान', 'दिने'),
    # pk via main 2026-12-19: this is awareness content in very basic language, so the words
    # that keep slipping in from newspapers and legal writing are named here with the everyday
    # word that says the same thing out loud.
    ('एवं', 'र'),
    ('द्वारा', 'बाट'),
    ('सम्बन्धमा', 'बारेमा'),
    ('अन्तर्गत', 'भित्र'),
    ('अनुरूप', 'जस्तै'),
    ('निमित्त', 'लागि'),
    ('हेतु', 'लागि'),
    ('प्रावधान', 'नियम'),
    ('व्यवस्था', 'मिलाइ'),
    ('कार्यान्वयन', 'अमल'),
    ('संरक्षण', 'जोगाउने'),
    ('सम्बन्धित', 'सम्बन्धित मान्छे'),
    ('सुविधा', 'सजिलो'),
    ('अधिकार प्राप्त', 'अधिकार पाएको'),
    ('उपलब्ध', 'पाइने'),
    ('आवश्यक', 'चाहिने'),
    ('यसर्थ', 'त्यसैले'),
    ('तसर्थ', 'त्यसैले'),
    ('अतः', 'त्यसैले'),
)

# Written Nepali, not spoken: a line that carries one of these reads like a document, and a
# person says the everyday sentence instead. This is a stop, not a swap: there is no single
# word to put in its place, the line has to be written again.
WRITTEN = (
    'गरिनेछ', 'गरिने', 'हुनेछ', 'हुनेछन्', 'पर्नेछ', 'सकिनेछ', 'रहनेछ', 'दिइनेछ',
    'गर्नुपर्नेछ', 'गरिनुपर्ने', 'छैनन्', 'भएकोले', 'भएकाले', 'गरिएको', 'रहेको छ',
    'उल्लेख्य', 'प्रतिबद्ध', 'सम्बद्ध', 'निहित', 'परिलक्षित', 'सक्षम', 'अनिवार्य',
)

# The article as it is printed, so the quote can be checked rather than trusted. Read
# off the Nepal Law Commission's own PDF, page 16, 2026-12-18. A law card whose kicker
# is here has to carry the clause word for word; a repairer may never edit it.
OFFICIAL = {
    'धारा ३६(१)': 'प्रत्येक नागरिकलाई खाद्य सम्बन्धी हक हुनेछ ।',
    'धारा ३६(२)': ('प्रत्येक नागरिकलाई खाद्यवस्तुको अभावमा जीवन जोखिममा पर्ने '
                   'अवस्थाबाट सुरक्षित हुने हक हुनेछ ।'),
}

# Stories written before the rule. Named, with the reason, so a new story cannot slip
# past the gate by saying nothing: anything not in this table is checked.
EXEMPT = {
    'dhara31': 'written 2026-12-16, before the rule; the reference cut, kept as it shipped',
    'test-citation': 'a three-card fixture for the pipeline tests, not a reel',
}

Problem = namedtuple('Problem', 'code card message')


def beats(card):
    return card.get('beats') or card.get('lines') or []


def card_text(card):
    return ' '.join(str(b.get('text', '')).strip() for b in beats(card)).strip()


def spoken(story):
    return [c for c in story['cards'] if c.get('type') != 'end' and card_text(c)]


def ends_sentence(text):
    t = str(text).strip()
    while t and t[-1] in TRAILING:
        t = t[:-1].rstrip()
    return bool(t) and t[-1] in TERMINATORS


def bare(text):
    """The words of a line, with the quote marks and the spacing taken off, so a quoted
    clause can be compared to the printed one. The printed article sets a space before
    its danda and a card does not, and that is not a difference in the words."""
    t = str(text)
    for ch in TRAILING:
        t = t.replace(ch, '')
    t = re.sub(r'\s+([।॥,?!:;])', r'\1', t)
    return ' '.join(t.split())


def _word(word):
    """A Nepali word with its ending still on it: नागरिकलाई is नागरिक, so the match is on
    the stem and the swap keeps whatever ending the line gave it."""
    return re.compile(r'(?<![\u0900-\u097F])' + re.escape(word))


def exempt_reason(story):
    return EXEMPT.get(story.get('id'))


def speech_seconds(story):
    talk = spoken(story)
    if not talk:
        return 0.0
    return float(talk[-1]['out']) - float(talk[0]['in'])


def problems(story):
    """Every way this script breaks the rule, in play order. Empty means it passes."""
    if exempt_reason(story):
        return []
    found = []
    cards = story['cards']
    talk = spoken(story)

    # the article, word for word: a stop, never a rewrite
    for i, card in enumerate(cards):
        if card.get('type') not in QUOTE_TYPES:
            continue
        official = OFFICIAL.get(str(card.get('kicker', '')).strip())
        if official is None:
            continue
        if bare(official) not in bare(card_text(card)):
            found.append(Problem(
                'quote', i,
                'card %d is the %s quote and it does not match the article: it says "%s", '
                'the printed clause is "%s". This is not a rewrite; it stops and goes to pk.'
                % (i + 1, card.get('kicker'), card_text(card), official)))

    # the opening is a scene or a question, never the article number
    if talk and 'धारा' in card_text(talk[0]):
        found.append(Problem(
            'opening', cards.index(talk[0]),
            'card %d opens on the article number ("%s"); the opening is a scene or a '
            'question a child recognises.' % (cards.index(talk[0]) + 1, card_text(talk[0]))))

    # no sentence cut in two: every card finishes what it started
    for i, card in enumerate(cards):
        if card.get('type') == 'end':
            continue
        text = card_text(card)
        if text and not ends_sentence(text):
            found.append(Problem(
                'split', i,
                'card %d ends mid-sentence: "%s". One card, one finished sentence.'
                % (i + 1, text)))

    # no legal word outside the quote
    for i, card in enumerate(cards):
        if card.get('type') in QUOTE_TYPES:
            continue
        for j, beat in enumerate(beats(card)):
            for word, plainer in BANNED:
                if _word(word).search(str(beat.get('text', ''))):
                    found.append(Problem(
                        'banned', i,
                        'card %d says "%s"; the narration says "%s".'
                        % (i + 1, word, plainer)))

    # the quote is explained, after it, in words a child can picture
    law_at = next((i for i, c in enumerate(cards) if c.get('type') in QUOTE_TYPES), None)
    if law_at is not None:
        after = [card_text(c) for c in cards[law_at + 1:] if c.get('type') != 'end']
        if not after:
            found.append(Problem(
                'explain', law_at,
                'card %d is the quote and nothing follows it; the hardest word in it has to be '
                'turned into something a child can picture on the card after it.'
                % (law_at + 1)))
        elif not any(any(m in t for m in DEFINITION_MARKERS) for t in after):
            found.append(Problem(
                'explain', law_at,
                'no card after the quote says what its hardest word means; one of them has to '
                'say it in the shape "X भनेको ..." (for example "उपयुक्त भनेको बस्न लायक घर हो")'))
        else:
            # every hard word in the script gets its meaning on that card, not only the quote's
            body = ' '.join(card_text(c) for c in cards if c.get('type') not in QUOTE_TYPES)
            explained = ' '.join(after)
            missing = []
            for word in HARD_WORDS:
                if not _word(word).search(body):
                    continue
                said = re.compile(re.escape(word) + r'[^।]{0,24}(भनेको|मतलब)')
                if not said.search(explained):
                    missing.append(word)
            if missing:
                found.append(Problem(
                    'explain', law_at,
                    'the script uses %s and the card after the quote does not say what %s: a '
                    'word a 12 year old would not say has to be explained in the shape '
                    '"X भनेको ..." on that one card (two explanations fit on the same card).'
                    % (', '.join(missing), 'it means' if len(missing) == 1 else 'they mean')))

    # written Nepali: a stop, not a swap. The card has to be written again in words a person
    # says out loud, and this check says so instead of quietly rewriting law-flavoured prose.
    for i, card in enumerate(cards):
        if card.get('type') in QUOTE_TYPES:
            continue
        text = card_text(card)
        hit = [w for w in WRITTEN if _word(w).search(text)]
        if hit:
            found.append(Problem(
                'written', i,
                'card %d reads like written Nepali, not something a person says out loud: %s. '
                'The line has to be written again in everyday words.'
                % (i + 1, ', '.join(hit))))

    # seven or eight cards, about 30 seconds
    if not (SPOKEN_CARDS[0] <= len(talk) <= SPOKEN_CARDS[1]):
        found.append(Problem(
            'count', None,
            'the script has %d spoken cards; it takes %d or %d.'
            % (len(talk), SPOKEN_CARDS[0], SPOKEN_CARDS[1])))
    seconds = speech_seconds(story)
    if not (SPEECH_SECONDS[0] <= seconds <= SPEECH_SECONDS[1]):
        found.append(Problem(
            'duration', None,
            'the script runs %.1f s; it takes %.0f to %.0f s.'
            % (seconds, SPEECH_SECONDS[0], SPEECH_SECONDS[1])))
    return found


def table(story):
    """The verdict, for a person reading a terminal."""
    lines = []
    why = exempt_reason(story)
    if why:
        lines.append('EXEMPT  %s: %s' % (story.get('id'), why))
        lines.append('        the rule is not applied to this story')
        return '\n'.join(lines)
    found = problems(story)
    talk = spoken(story)
    lines.append('%s: reader %s' % (story.get('id'), READER))
    lines.append('  %d spoken cards, %.1f s of speech (takes %d-%d cards, %.0f-%.0f s)'
                 % (len(talk), speech_seconds(story), SPOKEN_CARDS[0], SPOKEN_CARDS[1],
                    SPEECH_SECONDS[0], SPEECH_SECONDS[1]))
    if not found:
        lines.append('  PASS  every card finishes its sentence, no legal word outside the '
                     'quote, the opening is not the article number')
        return '\n'.join(lines)
    lines.append('  FAIL  %d problem%s' % (len(found), '' if len(found) == 1 else 's'))
    for p in found:
        lines.append('    %-8s %s' % (p.code, p.message))
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Check a story against the class 6 script rule.')
    ap.add_argument('story')
    args = ap.parse_args(argv)
    try:
        story = story_mod.load(args.story)
    except story_mod.StoryError as exc:
        print(exc)
        return 2
    print(table(story))
    return 0 if (exempt_reason(story) or not problems(story)) else 1


if __name__ == '__main__':
    sys.exit(main())
