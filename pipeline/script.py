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
import json
import re
import sys
from collections import namedtuple
from pathlib import Path

from . import story as story_mod

READER = 'class 6, about 12 years old'

# main 2026-12-19: the steps card ("अब के गर्ने?") and the comment close are two more cards,
# so a reel now carries seven to ten spoken cards and runs a little longer.
SPOKEN_CARDS = (7, 10)         # the end card is not counted
SPEECH_SECONDS = (24.0, 44.0)

TERMINATORS = ('।', '॥', '?', '!')
TRAILING = '"\'”’»«'
QUOTE_TYPES = ('law',)
ALL_CODES = ('quote', 'marks', 'lead', 'opening', 'close', 'split', 'banned', 'explain', 'written',
             'steps', 'count', 'duration')
COMMENT_ASK = ('कमेन्ट', 'कमेन्ट')
NEVER_ASK = ('लाइक', 'सेयर', 'फलो', 'like', 'share', 'follow', 'सब्सक्राइब')
# pk's rules for the close: never ask anyone to reveal their caste or a humiliation they
# suffered, and never ask whether they agree.
REVEAL = ('जात', 'जाति', 'अपमान', 'होच्याइ', 'भोगेको', 'भोग्नुभएको')
AGREEMENT = ('सहमत', 'मन पर्यो भने', 'ठिक छ भने')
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
    'नागरिक',       # not swapped, because the swap would change who the right covers
)

# The legal vocabulary the narration may not use, and the word it says instead. The
# quote card is exempt from all of it: that card is the article, word for word.
BANNED = (
    ('खाद्य', 'खाना'),
    ('सम्बन्धी', 'को बारेमा'),
    # नागरिक is NOT swapped: turning it into मान्छे changes who the right covers. It is
    # explained on the explain card instead. pk's guard on the swap table, 2026-12-19.
    ('शिक्षा', 'पढाइ'),
    ('व्यक्ति', 'मान्छे'),
    ('पेशा', 'काम'),
    ('रोजगारी', 'काम पाउनु'),
    ('पारिश्रमिक', 'काम गरेको पैसा'),
    ('वञ्चित गर्नु', 'पाउन नदिनु'),
    ('निषेध गर्नु', 'रोक्नु'),
    ('उल्लङ्घन गर्नु', 'नियम तोड्नु'),
    ('कार्यस्थल', 'काम गर्ने ठाउँ'),
    ('भुक्तानी गर्नु', 'पैसा तिर्नु'),
    ('क्षतिपूर्ति', 'नोक्सानको भरपाई'),
    ('उल्लेख गर्नु', 'भन्नु'),
    ('कार्यान्वयन गर्नु', 'लागू गर्नु'),
    ('उक्त', 'त्यो'),
    ('उपर्युक्त', 'माथि भनिएको'),
    ('अनिवार्य', 'गर्नैपर्ने'),
    ('निःशुल्क', 'पैसा नलाग्ने'),
    ('आवास', 'बस्ने ठाउँ'),
    ('उपयुक्त', 'सुहाउँदो'),
    ('प्राप्त गर्नु', 'पाउनु'),
    ('सुनिश्चित गर्नु', 'पक्का गर्नु'),
    ('प्रदान गर्नु', 'दिनु'),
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
    # main 2026-12-20: धारा २२'s explain line - "शारीरिक भनेको मानिसको शरीरसँग सम्बन्धित
    # कुरा हो।" - is ordinary Nepali, and the bare-word ban demanded "सम्बन्धित मान्छे"
    # inside it, which is not a sentence. The legal phrase the rule was written for is
    # the one about a person, so that is the phrase it names.
    ('सम्बन्धित व्यक्ति', 'सम्बन्धित मान्छे'),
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
    # main 2026-12-19 (GLM audit): "गर्न पाइने छैन" is the written form of "गर्न पाइँदैन".
    # The whole phrase is listed rather than the bare पाइने, because "सूचना पाइने हक" is how
    # a person says the good news and must not be stopped.
    'गर्न पाइने',
)

# The article as it is printed, so the quote can be checked rather than trusted. Read
# off the Nepal Law Commission's own PDF, page 16, 2026-12-18. A law card whose kicker
# is here has to carry the clause word for word; a repairer may never edit it.
OFFICIAL = {
    'धारा ३६(१)': 'प्रत्येक नागरिकलाई खाद्य सम्बन्धी हक हुनेछ ।',
    'धारा ३६(२)': ('प्रत्येक नागरिकलाई खाद्यवस्तुको अभावमा जीवन जोखिममा पर्ने '
                   'अवस्थाबाट सुरक्षित हुने हक हुनेछ ।'),
    'धारा २४(४)': ('जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा कुनै प्रकारको भेदभाव '
                   'गर्न पाइने छैन ।'),
}

Problem = namedtuple('Problem', 'code card message')


def beats(card):
    return card.get('beats') or card.get('lines') or []


def card_text(card):
    return ' '.join(str(b.get('text', '')).strip() for b in beats(card)).strip()


def spoken(story):
    return [c for c in story['cards'] if c.get('type') != 'end' and card_text(c)]


def quote_runs(cards):
    """The runs of consecutive law cards: one quotation may run over more than one card.

    main 2026-12-19: a clause too long for one card is set over two rather than shortened or
    dropped. The quotation is still one quotation, so every check reads the run as a whole.
    """
    runs, cur = [], []
    for i, card in enumerate(cards):
        if card.get('type') in QUOTE_TYPES:
            cur.append((i, card))
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return runs


def quote_span(cards):
    """(first index, last index) of the first quotation, or (None, None)."""
    runs = quote_runs(cards)
    if not runs:
        return None, None
    return runs[0][0][0], runs[0][-1][0]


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


SPOKEN_NUMBERS = {
    '१': 'एक', '२': 'दुई', '३': 'तीन', '४': 'चार', '५': 'पाँच', '६': 'छ', '७': 'सात',
    '८': 'आठ', '९': 'नौ', '१०': 'दस', '११': 'एघार', '१२': 'बाह्र', '१३': 'तेह्र',
    '१४': 'चौध', '१५': 'पन्ध्र', '१६': 'सोह्र', '१७': 'सत्र', '१८': 'अठार', '१९': 'उन्नाइस',
    '२०': 'बीस', '२१': 'एक्काइस', '२२': 'बाइस', '२३': 'तेइस', '२४': 'चौबीस', '२५': 'पच्चीस',
    '२६': 'छब्बीस', '२७': 'सत्ताइस', '२८': 'अठ्ठाइस', '२९': 'उनन्तिस', '३०': 'तीस',
    '३१': 'एकत्तिस', '३२': 'बत्तिस', '३३': 'तेत्तिस', '३४': 'चौँतिस', '३५': 'पैँतिस',
    '३६': 'छत्तिस', '३७': 'सैँतिस', '३८': 'अठतिस', '३९': 'उनन्चालिस', '४०': 'चालीस',
    '४१': 'एकचालीस', '४२': 'बयालिस', '४३': 'त्रिचालिस', '४४': 'चवालिस', '४५': 'पैँतालिस',
    '४६': 'छयालिस',
}


def spoken_number(number):
    """The article number the way it is said out loud: धारा चौबीस, never धारा २४."""
    found = re.search(r'[०-९0-9]+', str(number))
    if not found:
        return ''
    digits = found.group(0).translate(str.maketrans('0123456789', '०१२३४५६७८९'))
    return SPOKEN_NUMBERS.get(digits, '')


def gate():
    """The comment gate, if pk has turned it on. Off by default, and the reel is complete
    without it: the gate is extra, never the price of the information."""
    path = Path(__file__).resolve().parent.parent / 'assets' / 'gate.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:                       # noqa: BLE001 - a missing file is simply off
        return {'enabled': False}
    return data if data.get('enabled') else {'enabled': False}


def lead_line(number):
    """The line that comes straight before every quote.

    pk via main 2026-12-19: before every quote the script says the article and the constitution
    out loud, in this shape, with the number in words: धारा चौबीस, हाम्रो संविधानमा यस्तो छ।
    """
    spoken = spoken_number(number)
    if not spoken:
        # main 2026-12-19 (GLM audit): this returned an empty line, which built a blank card
        # that passed every gate. A number with no spoken form stops here instead.
        raise story_mod.StoryError(
            'the article number %r has no spoken form in script.SPOKEN_NUMBERS, so the line '
            'before the quote would be a blank card. Add its spoken form before this article '
            'can be used.' % str(number))
    return 'धारा %s, हाम्रो संविधानमा यस्तो छ।' % spoken


def _word(word):
    """A Nepali word with its ending still on it: नागरिकलाई is नागरिक, so the match is on
    the stem and the swap keeps whatever ending the line gave it."""
    return re.compile(r'(?<![\u0900-\u097F])' + re.escape(word))


def waived(story):
    """The rule codes this story is not held to, from its own `legacy` flag.

    main 2026-12-19 (GLM audit): the waiver used to be keyed by story id, so a forced re-make
    of an old article shipped with the old article's waiver. It lives in the story file now,
    and build_story never writes it: a re-make has no `legacy` and is held to every rule.
    """
    legacy = story.get('legacy')
    if not legacy:
        return frozenset()
    if legacy is True or legacy == '*':
        return frozenset(ALL_CODES)
    return frozenset(legacy)


def exempt_reason(story):
    """The reason, when the whole rule is waived for this story."""
    legacy = story.get('legacy')
    if legacy is True or legacy == '*':
        return str(story.get('legacy_reason') or 'a story written before the rule')
    return None


def waiver_reason(story):
    legacy = story.get('legacy')
    if not legacy or legacy is True or legacy == '*':
        return None
    return str(story.get('legacy_reason') or 'a story written before the rule')


def speech_seconds(story):
    talk = spoken(story)
    if not talk:
        return 0.0
    return float(talk[-1]['out']) - float(talk[0]['in'])


def unexplained(story):
    """The hard words the narration uses that the card after the quote does not explain.

    The quote itself is exempt: it is the article, word for word. A word counts as explained
    when the card after the quote says "X भनेको ... हो" or "X मतलब ... हो" for it, and two
    explanations fit on the same card.
    """
    cards = story['cards']
    law_at, law_end = quote_span(cards)
    if law_at is None:
        return []
    after = [card_text(c) for c in cards[law_end + 1:] if c.get('type') != 'end']
    body = ' '.join(card_text(c) for c in cards if c.get('type') not in QUOTE_TYPES)
    explained = ' '.join(after)
    missing = []
    for word in HARD_WORDS:
        if not _word(word).search(body):
            continue
        said = re.compile(re.escape(word) + r'[^।]{0,40}(भनेको|मतलब)[^।]*हो')
        if not said.search(explained):
            missing.append(word)
    return missing


def explained_from_quote(story):
    """Whether the explain card defines at least one word of the quoted article itself.

    main 2026-12-19 (GLM audit): the card only had to use "भनेको", so a card that explained
    an easy word and left the article's own hardest word standing passed the check.
    """
    cards = story['cards']
    law_at, law_end = quote_span(cards)
    if law_at is None:
        return True
    quote = bare(' '.join(card_text(cards[j]) for j in range(law_at, law_end + 1)))
    after = ' '.join(card_text(c) for c in cards[law_end + 1:] if c.get('type') != 'end')
    for m in re.finditer(r'([^\s,।"\']+)\s*(?:भनेको|मतलब)', after):
        word = m.group(1).strip()
        if len(word) > 1 and word in quote:
            return True
    return False


def problems(story):
    """Every way this script breaks the rule, in play order. Empty means it passes."""
    if exempt_reason(story):
        return []
    found = []
    cards = story['cards']
    talk = spoken(story)

    # the article, word for word: a stop, never a rewrite. A quotation set over two cards is
    # read as one run, because together they are the clause.
    for run in quote_runs(cards):
        i, first = run[0]
        kicker = str(first.get('kicker', '')).strip()
        official = OFFICIAL.get(kicker)
        if official is None:
            # the bank's own clause, carried in the story file: the three-clause table above is
            # only the cross-check for the articles whose printed text is held in code
            art = story.get('article') or {}
            if str(art.get('citation') or '').endswith(kicker):
                official = art.get('quote')
        if official is None:
            continue
        whole = ' '.join(card_text(card) for _i, card in run)
        if bare(official) not in bare(whole):
            found.append(Problem(
                'quote', i,
                'card %d is the %s quote and it does not match the article: it says "%s", '
                'the printed clause is "%s". This is not a rewrite; it stops and goes to pk.'
                % (i + 1, first.get('kicker'), whole, official)))

    # a quote split over two blocks (or two cards) is one quotation: the marks are outside
    for run in quote_runs(cards):
        i = run[0][0]
        parts = [str(b.get('text', '')) for _i, card in run for b in beats(card)]
        marks = ''.join(parts).count('"')
        opens = bool(parts) and parts[0].lstrip().startswith('"')
        closes = bool(parts) and parts[-1].rstrip().endswith('"')
        if marks != 2 or not opens or not closes:
            found.append(Problem(
                'marks', i,
                'card %d is the quote and its quotation marks are wrong: %d mark%s across %d '
                'block%s. One opening mark on the first block and one closing mark on the last, '
                'and nothing at the join.' % (i + 1, marks, '' if marks == 1 else 's',
                                              len(parts), '' if len(parts) == 1 else 's')))

    # the line before every quote names the article and the constitution, in spoken form
    for run in quote_runs(cards):
        i, card = run[0]
        number = (story.get('source_article')
                  or str((story.get('article') or {}).get('number') or ''))
        before = card_text(cards[i - 1]) if i else ''
        if not number:
            continue                      # a fixture with no article: nothing to announce
        try:
            want = lead_line(number)
        except story_mod.StoryError as exc:
            # an article whose number has no spoken form would build a blank card; the check
            # says so instead of the build dying later
            found.append(Problem('lead', i, str(exc)))
            continue
        if bare(before) != bare(want):
            found.append(Problem(
                'lead', i,
                'card %d is the quote and the card before it says "%s"; every quote is announced '
                'in this exact shape, with the article number spoken and not written: "%s"'
                % (i + 1, before or 'nothing', want)))

    # the opening is the moment the right is needed, in the second person. Never the article
    # number, never the name of the right, never a meta line about the constitution.
    if talk:
        first = card_text(talk[0])
        if 'धारा' in first:
            found.append(Problem(
                'opening', cards.index(talk[0]),
                'card %d opens on the article number ("%s"); the opening is the moment the right '
                'is needed, in the second person.' % (cards.index(talk[0]) + 1, first)))
        elif _word('अधिकार').search(first) or _word('हक').search(first):
            found.append(Problem(
                'opening', cards.index(talk[0]),
                'card %d opens by naming the right ("%s"). The opening is the moment it is '
                'needed; the right is what the viewer ends up understanding, not where the reel '
                'starts.' % (cards.index(talk[0]) + 1, first)))
        elif any(meta in first for meta in ('आज हामी', 'संविधानले', 'मौलिक हक', 'कुरा गर्छौं',
                                            'हाम्रो संविधानमा')):
            found.append(Problem(
                'opening', cards.index(talk[0]),
                'card %d is a line about the video, not a moment from the viewer\'s day ("%s").'
                % (cards.index(talk[0]) + 1, first)))
        elif not ('तिमी' in first or first.strip().endswith('?')):
            found.append(Problem(
                'opening', cards.index(talk[0]),
                'card %d does not speak to the viewer and is not a question ("%s"). The opening '
                'is in the second person: a task stopped, your own experience, something said to '
                'you, or the question in your head.' % (cards.index(talk[0]) + 1, first)))

    # the close is two lines: the right put back into the viewer's life, then a question.
    if len(talk) >= 2:
        last, before = card_text(talk[-1]), card_text(talk[-2])
        gate_on = gate()
        # pk's rule, 2026-12-19: never ask anyone to reveal their caste or a humiliation
        # they suffered. The close is where it would happen, so the close is where it stops.
        if any(w in last for w in REVEAL):
            found.append(Problem(
                'close', cards.index(talk[-1]),
                'card %d asks the viewer to say their caste or a humiliation they lived '
                'through ("%s"). The reel never asks for that: the close asks a question '
                'about what someone would do, not what was done to them.'
                % (cards.index(talk[-1]) + 1, last)))
        # pk's rule: "सहमत भए कमेन्ट गर्नु" is not a close. It asks for agreement, not a reply.
        if any(w in last for w in AGREEMENT):
            found.append(Problem(
                'close', cards.index(talk[-1]),
                'card %d asks whether the viewer agrees ("%s"). The close asks a question '
                'whose answer is their own, never agreement with the reel.'
                % (cards.index(talk[-1]) + 1, last)))
        if any(bad in last.lower() for bad in NEVER_ASK):
            found.append(Problem(
                'close', cards.index(talk[-1]),
                'card %d asks for a like, a share or a follow ("%s"). The close asks one '
                'question and invites a comment, and asks for nothing else.'
                % (cards.index(talk[-1]) + 1, last)))
        if gate_on.get('enabled'):
            word = str(gate_on.get('word') or '')
            if word and ('"%s"' % word) not in last and word not in last:
                found.append(Problem(
                    'close', cards.index(talk[-1]),
                    'card %d is the close and it does not ask for the gate word "%s" ("%s").'
                    % (cards.index(talk[-1]) + 1, word, last)))
            asks = sum(card_text(c).count('कमेन्ट') for c in talk)
            if asks > 1:
                found.append(Problem(
                    'close', cards.index(talk[-1]),
                    'the reel asks for a comment %d times; it asks once, on the last card, and '
                    'never before the explanation.' % asks))
        elif not any(ask in last for ask in COMMENT_ASK):
            found.append(Problem(
                'close', cards.index(talk[-1]),
                'card %d does not invite a comment ("%s"). Every reel closes with a question '
                'and an invitation to comment: "कुन धारा अर्को? कमेन्ट गर्नुस।"'
                % (cards.index(talk[-1]) + 1, last)))
        # with the gate on, the close is the ask itself, not a question
        if '?' not in last and not (gate_on.get('enabled')
                                    and str(gate_on.get('word') or '') in last):
            found.append(Problem(
                'close', cards.index(talk[-1]),
                'card %d is the last line and it does not ask a question ("%s"). The close asks '
                'the viewer something and then invites a comment.'
                % (cards.index(talk[-1]) + 1, last)))
        if not (before.strip().endswith('।') or before.strip().endswith('!')):
            found.append(Problem(
                'close', cards.index(talk[-2]),
                'card %d is the line before the close and it is not a finished statement ("%s").'
                % (cards.index(talk[-2]) + 1, before)))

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
            text = str(beat.get('text', ''))
            for word, plainer in BANNED:
                hit = _word(word).search(text)
                if not hit:
                    continue
                # main 2026-12-19 (GLM audit): the explain card names the article's own word on
                # purpose ("उपयुक्त भनेको सुहाउँदो घर हो।"), so a word that is being defined is
                # the one place the narration is meant to use it.
                tail = text[hit.end():hit.end() + 8]
                if tail.startswith(' भनेको') or tail.startswith(' मतलब'):
                    continue
                if True:
                    found.append(Problem(
                        'banned', i,
                        'card %d says "%s"; the narration says "%s".'
                        % (i + 1, word, plainer)))

    # the quote is explained, after it, in words a child can picture
    law_at, law_end = quote_span(cards)
    if law_at is not None:
        after = [card_text(c) for c in cards[law_end + 1:] if c.get('type') != 'end']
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
            if not explained_from_quote(story):
                found.append(Problem(
                    'explain', law_at,
                    'the card after the quote explains a word that is not in the quoted article. '
                    'The hardest word of the article itself is the one that has to be turned '
                    'into something a child can picture.'))
            # every hard word in the script gets its meaning on that card, not only the quote's
            missing = unexplained(story)
            if missing:
                found.append(Problem(
                    'explain', law_at,
                    'the script uses %s and the card after the quote does not say what %s: a '
                    'word a 12 year old would not say has to be explained in the shape '
                    '"X भनेको ..." on that one card (two explanations fit on the same card).'
                    % (', '.join(missing), 'it means' if len(missing) == 1 else 'they mean')))

    # "अब के गर्ने?": every step rests on words the article itself uses. A step that cannot be
    # traced back to the text is general advice, and general advice is not the article's.
    quote = next((bare(card_text(c)) for c in cards if c.get('type') in QUOTE_TYPES), '')
    steps = [c for c in cards if c.get('steps')]
    if len(steps) > 1:
        found.append(Problem('steps', cards.index(steps[1]),
                             'there is more than one steps card; the reel has one at most.'))
    for card in steps:
        if len(card.get('steps') or []) > 3:
            found.append(Problem('steps', cards.index(card),
                                 'the steps card has %d steps; it carries at most three.'
                                 % len(card['steps'])))
        for step in card.get('steps') or []:
            text = str(step.get('text') or '')
            source = bare(str(step.get('from') or ''))
            # main 2026-12-19: a step is something the reader does next, so it is written as an
            # instruction. Saying the rule again ("काममा भेदभाव गर्न पाइँदैन") is not a step.
            words = text.strip().rstrip('।').split()
            last = words[-1] if words else ''
            if not (last.endswith('नु') or last.endswith('नुहोस्') or last.endswith('होस्')):
                found.append(Problem(
                    'steps', cards.index(card),
                    'the step "%s" does not tell the reader to do anything: it is written as a '
                    'statement, not an instruction. A step is an action a person can take, in '
                    'the words "दिनु", "गर्नु", "जानु". Restating the right is not a step.'
                    % text))
            if not source or source not in quote:
                found.append(Problem(
                    'steps', cards.index(card),
                    'the step "%s" is not traceable to the article: it rests on "%s", and those '
                    'words are not in the quoted text. A step may only state what the article '
                    'gives, in the article\'s own words.' % (text, source or 'nothing')))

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
    skip = waived(story)
    return [p for p in found if p.code not in skip]


def table(story):
    """The verdict, for a person reading a terminal."""
    lines = []
    why = exempt_reason(story)
    if why:
        lines.append('EXEMPT  %s: %s' % (story.get('id'), why))
        lines.append('        the rule is not applied to this story')
        return '\n'.join(lines)
    skipped = waiver_reason(story)
    if skipped:
        lines.append('WAIVED  %s (%s): %s'
                     % (story.get('id'), ', '.join(sorted(waived(story))), skipped))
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
