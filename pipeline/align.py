# -*- coding: utf-8 -*-
"""Where each card, and each line, actually lands in the voice.

The story says what is said. It does not get to say when: a card's in and out, and
every line's start, come from the audio the card belongs to. This module reads the
voice, finds the speech, and fits the known words onto it.

How it works, in the order it runs:

1. **Decode** the voice to 16 kHz mono and frame it at 10 ms.
2. **Speechiness** per frame: log energy, normalised between the file's own noise
   floor and its own speech peak, so it does not depend on a recording level.
3. **Islands**: maximal runs of speech, split at a silence valley. A valley is
   where the voice actually stops, so a card that opens on a new sentence opens on
   an island edge. This is the tie-break Khabar Minute uses.
4. **Fit the words**: the story's words, in order, are assigned to the islands in
   order by a dynamic program that minimises the mismatch between how long each
   island lasts and how long its words should take (a character-weighted rate
   measured from this same take). An island that holds no words is skipped at a
   small cost, which is what a breath looks like.
5. **Split inside an island**: words are laid out by the same rate and each
   boundary snaps to the nearest local dip in energy within 60 ms, because a word
   boundary is a syllable boundary.

What this is and is not. It is a forced alignment of known text to the audio, and
every card edge it produces is a real silence edge in the voice. It is not a
phoneme aligner: inside a phrase that the voice runs through without a pause, the
line boundary is placed by the duration model, and the honest error there is about
one syllable (100-200 ms). Khabar Minute does the same job with a Nepali wav2vec2
CTC model on top; see docs/pipeline.md for what that would buy and what it costs.

    python3 -m pipeline.align stories/dhara31/story.json          # the sync table
    python3 -m pipeline.align stories/dhara31/story.json --json
"""
import argparse
import json
import re
import subprocess
import sys
import wave

from pathlib import Path

import numpy as np

from . import ctc as ctc_model
from . import moves as moves_mod
from . import story as story_mod

SR = 16000
HOP = 160                 # 10 ms frames
WIN = 400                 # 25 ms window
SIL_THR = 0.18            # below this a frame is silence
MIN_PAUSE = 0.06          # a valley this long splits one island from the next
SNAP = 0.06               # a word boundary may move this far to land on a dip
MIN_ISLAND = 0.12         # an island shorter than this is a breath, not speech
PLACE_ISLAND = 0.20       # a run shorter than this is not a phrase a card can be cut on
FLOOR_DB = 6.9            # ln(mean square) this far under the take's peak is silence: 30 dB
LEAD_DB = 3.0             # a breath at the head of a take is this far under its speech
SKIP_COST = 0.08          # what it costs to leave an island with no words
VALLEY_SNAP = 0.12         # a card edge this close to a silence edge is put on it
SNAP_REACH = 0.35          # how far an edge may be moved to land on real speech (main 2026-12-21)
VALLEY_SNAP_HEARD = 0.45   # a transcriber's word time is a guess inside its own phrase: the
                           # nearest real silence within this of it is where the card cuts
HEARD_MIN_PROB = 0.35      # a heard word below this confidence is not used for a boundary
SPLIT_PAUSE = 0.30         # a card break needs this much silence, KM's rule
MIN_CARD = 1.2             # no card on screen for less than this
PACING_HOLE = 1.6          # a hole this long inside a read is a pacing flag, not a cut
SD_NOISE, SD_DUR = '-32dB', 0.12   # KM's silencedetect constants
PRIOR = 0.05              # how hard the story's own times pull a card onto a valley
PRIOR_S = 0.80            # ... within this many seconds of the authored start
# main 2026-12-21: the authored `in` is written from a word count before the take exists, so
# it is a guess, and at 0.30 an unbounded pull it beat the audio: धारा २७ card 5 stayed on two
# phrases (164% off the rate) because the guess said it started at 16.47 s. The pull is a
# tie-break now: capped at PRIOR, so a phrase-sized duration mismatch always wins.
RATE_TOLERANCE = 0.45     # a card whose span runs this far off the rate is suspect
RATE_WORDS = 0.09         # fallback seconds per character when the take is short
END_TAIL = 1.2            # the end card holds this long after its line
TAIL = 0.25               # a card cuts this long after its own last word
LEAD = 0.0                # a card opens on its own speech, not before it

DIGITS = {'०': 0, '१': 1, '२': 2, '३': 3, '४': 4, '५': 5, '६': 6, '७': 7, '८': 8, '९': 9}
DIGIT_WORD = {0: 'शून्य', 1: 'एक', 2: 'दुई', 3: 'तीन', 4: 'चार', 5: 'पाँच', 6: 'छ',
              7: 'सात', 8: 'आठ', 9: 'नौ'}
PUNCT = re.compile(r'[।,.?!·\-–—"“”\'()\[\]:;]')


def number_to_words(token):
    """A number as the voice says it: Devanagari or Arabic digits become Nepali
    words. The screen keeps what the story wrote; this is only ever the text the
    alignment reads."""
    digits = ''.join(str(DIGITS[c] if c in DIGITS else c) for c in token
                     if c in DIGITS or c.isdigit())
    if not digits:
        return token
    n = int(digits)
    if n < 10:
        return DIGIT_WORD[n]
    if n < 100:
        tens, ones = divmod(n, 10)
        head = {1: 'दश', 2: 'बीस', 3: 'तीस', 4: 'चालीस', 5: 'पचास', 6: 'साठी',
                7: 'सत्तरी', 8: 'असी', 9: 'नब्बे'}[tens]
        return head if ones == 0 else head + ' ' + DIGIT_WORD[ones]
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = DIGIT_WORD[hundreds] + ' सय'
        return head if rest == 0 else head + ' ' + number_to_words(str(rest))
    thousands, rest = divmod(n, 1000)
    head = number_to_words(str(thousands)) + ' हजार'
    return head if rest == 0 else head + ' ' + number_to_words(str(rest))


def align_text(text):
    """The words the alignment fits: numbers as spoken Nepali, punctuation gone,
    English left as English because the voice says it as English."""
    out = []
    for tok in str(text).split():
        tok = PUNCT.sub('', tok)
        if not tok:
            continue
        if any(c in DIGITS or c.isdigit() for c in tok):
            out.append(number_to_words(tok))
        else:
            out.append(tok)
    return ' '.join(out)


def spoken_units(card):
    """What the card says, in order, and which drawn thing each part belongs to.

    A card can speak its beats, or its rows and closing line, or its amount and the
    note under it. Anything a card draws but does not say is not in here.
    """
    units = []
    for i, beat in enumerate(card.get('beats') or []):
        if str(beat.get('text', '')).strip():
            units.append({'kind': 'beat', 'index': i, 'text': beat['text']})
    for i, row in enumerate(card.get('rows') or []):
        if str(row.get('text', '')).strip():
            units.append({'kind': 'row', 'index': i, 'text': row['text']})
    closing = card.get('closing')
    if isinstance(closing, dict) and str(closing.get('text', '')).strip():
        units.append({'kind': 'closing', 'index': None, 'text': closing['text']})
    amount = card.get('amount')
    if isinstance(amount, dict) and amount.get('value') is not None:
        units.append({'kind': 'amount', 'index': None,
                      'text': '%s%s' % (amount.get('prefix', ''), amount['value'])})
    note = card.get('note')
    if isinstance(note, str) and note.strip():
        units.append({'kind': 'note', 'index': None, 'text': note})
    number = card.get('number')
    if isinstance(number, dict) and number.get('value') is not None and number.get('unit'):
        units.append({'kind': 'number', 'index': None,
                      'text': '%s %s' % (number['value'], number['unit'])})
    return units


def decode(path, out='/tmp/samvidhan-align.wav'):
    subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', path,
                    '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_s16le', out], check=True)
    w = wave.open(out, 'rb')
    n = w.getnframes()
    x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    w.close()
    return x


def speechiness(x):
    """Per 10 ms frame: how much of the voice is in it, 0 to 1, normalised to this
    take's own floor and peak."""
    frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP]
    e = np.log((frames ** 2).mean(axis=1) + 1e-10)
    e = np.convolve(e, np.ones(5) / 5.0, mode='same')
    floor, peak = np.percentile(e, 8), np.percentile(e, 92)
    if peak - floor < 1e-6:
        return np.zeros(len(e), np.float32), e
    return (np.clip((e - floor) / (peak - floor), 0, 1) ** 1.2).astype(np.float32), e


def islands(s, min_pause=MIN_PAUSE, thr=SIL_THR):
    """Maximal runs of speech, split at a silence valley: [(first frame, last frame)]."""
    quiet = s < thr
    run, out = None, []
    gap = 0
    for i, q in enumerate(quiet):
        if q:
            gap += 1
            if run is not None and gap >= int(round(min_pause / (HOP / float(SR)))):
                out.append((run, i - gap))
                run = None
        else:
            gap = 0
            if run is None:
                run = i
    if run is not None:
        out.append((run, len(s) - 1))
    return [(a, b) for a, b in out if b > a]


def detect(x, hop=320, win=640, thr_frac=0.35, merge=0.08):
    """Speech runs by a *second*, independent method: a 20 ms hop, a 40 ms window and
    a fixed fraction of this take's own dynamic range. It is only ever used to check
    the alignment, never to place anything, so it has to disagree with the aligner
    when the aligner is wrong."""
    frames = np.lib.stride_tricks.sliding_window_view(x, win)[::hop]
    e = np.log((frames ** 2).mean(axis=1) + 1e-10)
    floor, peak = np.percentile(e, 5), np.percentile(e, 95)
    thr = floor + thr_frac * (peak - floor)
    out, run = [], None
    for i, v in enumerate(e):
        t = i * hop / float(SR)
        if v > thr:
            if run is None:
                run = t
        elif run is not None:
            out.append((run, t))
            run = None
    if run is not None:
        out.append((run, len(e) * hop / float(SR)))
    merged = []
    for a, b in out:
        if merged and a - merged[-1][1] <= merge:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def _ctc_card(story, words, idxs, logp, vocab, blank, t0, t1):
    """CTC-align one card's words inside that card's own stretch of audio.

    Aligning per card rather than over the whole reel is what keeps a mismatch in
    one line from shifting every line after it: the card's edges are already on real
    silence, so only the inside of the card is the model's business.
    """
    from . import ctc
    labels, owner = [], []
    for idx in idxs:
        for ch in words[idx]['w']:
            if ch in vocab:
                labels.append(vocab[ch])
                owner.append(idx)
        if '|' in vocab:
            labels.append(vocab['|'])
            owner.append(idx)
    if not labels:
        return None
    a = max(0, int(np.floor(t0 / ctc.STRIDE)))
    b = min(logp.shape[0], int(np.ceil(t1 / ctc.STRIDE)))
    if b - a < len(labels) + 2:
        return None
    spans = ctc.align_chars(logp[a:b], np.array(labels, np.int64), blank)
    if spans is None:
        return None
    starts, ends, seen = {}, {}, set()
    for (x0, x1), idx in zip(spans, owner):
        s0, s1 = (a + x0) * ctc.STRIDE, (a + x1) * ctc.STRIDE
        if idx not in seen:
            starts[idx] = s0
            seen.add(idx)
        ends[idx] = max(ends.get(idx, 0.0), s1)
    if len(seen) != len(idxs):
        return None
    return starts, ends


def pauses(voice, noise=SD_NOISE, dur=SD_DUR):
    """Silence valleys by ffmpeg's own silencedetect, at the constants KM uses, so a
    card break is measured the same way it is measured there: [(start, end)]."""
    out = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', voice, '-af',
                          'silencedetect=noise=%s:d=%s' % (noise, dur), '-f', 'null', '-'],
                         capture_output=True, text=True)
    starts, ends, spans = [], [], []
    for line in out.stderr.splitlines():
        if 'silence_start:' in line:
            starts.append(float(line.split('silence_start:')[1].split()[0]))
        elif 'silence_end:' in line:
            ends.append(float(line.split('silence_end:')[1].split()[0]))
    for i, a in enumerate(starts):
        b = ends[i] if i < len(ends) else a + dur
        spans.append((a, b))
    return spans


def pacing(aligned, voice):
    """What the pause structure says about the card plan: breaks that are too short to
    be breaks, cards that are too short to be cards, and holes inside a read."""
    pauses_ = pauses(voice)
    notes = []
    cards = aligned.cards
    for i in range(len(cards) - 1):
        a, b = cards[i], cards[i + 1]
        if a['speech_end'] is None or b['speech_start'] is None:
            continue
        gap = b['speech_start'] - a['speech_end']
        if gap < SPLIT_PAUSE:
            notes.append(('split', i, gap,
                          'cards %d and %d are %.2f s apart, under the %.2f s a card break '
                          'needs' % (i + 1, i + 2, gap, SPLIT_PAUSE)))
        if gap > PACING_HOLE:
            notes.append(('hole', i, gap,
                          '%.2f s of silence inside the read after card %d: a pacing flag, '
                          'not a cut' % (gap, i + 1)))
    for i, card in enumerate(cards):
        if card['speech_start'] is None:
            continue
        if card['out'] - card['in'] < MIN_CARD:
            notes.append(('floor', i, card['out'] - card['in'],
                          'card %d is %.2f s on screen, under the %.1f s floor'
                          % (i + 1, card['out'] - card['in'], MIN_CARD)))
    return notes, pauses_


def merge_short_breaks(story, aligned):
    """A card break that is not a real pause is not a card break.

    Two neighbouring cards of the same type, less than SPLIT_PAUSE apart, become one
    card with the second one's lines as extra beats. Cards of different types are left
    alone and reported by pacing(): merging a struck-line card into a law card would
    throw away the strike, which is a design decision, not a mechanical one.
    """
    cards = story['cards']
    out, i = [], 0
    while i < len(cards):
        card = cards[i]
        while i + 1 < len(cards):
            nxt = cards[i + 1]
            if card.get('type') != nxt.get('type'):
                break
            if not (card.get('beats') and nxt.get('beats')):
                break
            a, b = aligned.cards[i], aligned.cards[i + 1]
            if a['speech_end'] is None or b['speech_start'] is None:
                break
            gap = b['speech_start'] - a['speech_end']
            if gap >= SPLIT_PAUSE and (card['out'] - card['in']) >= MIN_CARD:
                break
            card = dict(card)
            card['beats'] = list(card['beats']) + list(nxt['beats'])
            card['out'] = nxt['out']
            cards[i] = card
            i += 1
        out.append(card)
        i += 1
    story['cards'] = out
    return out


def _dips(s, fps=100):
    return [i for i in range(1, len(s) - 1) if s[i] <= s[i - 1] and s[i] <= s[i + 1]]


class Aligned:
    """The result: card windows, line times, and the evidence behind them."""

    def __init__(self, cards, islands_, rate, speech, method, note=None):
        self.note = note
        self.cards = cards
        self.islands = islands_
        self.rate = rate
        self.speech = speech
        self.method = method

    def as_dict(self):
        return {'method': self.method, 'rate': round(self.rate, 4),
                'speech': [round(self.speech[0], 3), round(self.speech[1], 3)],
                'islands': [[round(a, 3), round(b, 3)] for a, b in self.islands],
                'cards': self.cards}


def _norm_word(text):
    """A word as it is compared: no punctuation, no danda, no case."""
    t = str(text or '').strip()
    while t and t[-1] in '।॥,.!?"\u2019\u201d\u2018\u201c\u00ab\u00bb:;':
        t = t[:-1]
    while t and t[0] in '"\u2019\u201d\u2018\u201c\u00ab\u00bb(\'':
        t = t[1:]
    return t


MATCH_MIN = 0.55          # two long words this alike are the same word, spelled differently
GAP_WANT = -0.55          # what it costs to drop a script word the transcriber missed
GAP_HEARD = -0.30         # ... and to skip a word the transcriber heard twice


SKELETON_SKIP = set('\u093e\u093f\u0940\u0941\u0942\u0943\u0947\u0948\u094b\u094c\u0902\u0903\u094d\u0901\u094d')


def skeleton(word):
    """The consonants of a Devanagari word: what is left when the vowels go.

    A transcriber that mishears a vowel writes "करनोस" for "गर्नुस"; the consonants are
    still the same word, so the skeleton is a second chance at a match.
    """
    return ''.join(ch for ch in str(word) if ch not in SKELETON_SKIP)


def similar_word(a, b):
    """How alike two words are, 0..1.

    The transcriber writes Nepali its own way ("तिमिले" for "तिमीले", "कुट्पिट" for
    "कुटपिट"), so a word is matched on its shape rather than on equality, and a word of
    four letters or more is also matched on its consonants alone.
    """
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    import difflib
    best = difflib.SequenceMatcher(a=a, b=b, autojunk=False).ratio()
    if len(a) >= 4 and len(b) >= 4:
        sa, sb = skeleton(a), skeleton(b)
        if sa and sb:
            best = max(best, difflib.SequenceMatcher(a=sa, b=sb, autojunk=False).ratio())
    return best


def match_min(word):
    """How alike two words must be to be the same word.

    A long word survives a transcriber's misspelling ("गर्नुस" against "करनोस"); a short
    one does not, because a two-letter word is close to every other two-letter word.
    """
    n = len(word)
    if n <= 2:
        return 1.0
    if n == 3:
        return 0.80
    return MATCH_MIN


def match_words(want, have, thresh=None):
    """Pair the script's words with the heard ones, in order, by how alike they are.

    Equality alone throws away every word the transcriber misspelled, and one dropped
    word shifts every time after it. Here a word matches when it is alike, and the
    alignment may skip a word on either side instead of forcing a false pair.
    """
    n, m = len(want), len(have)
    NEG = float('-inf')
    score = [[NEG] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    score[0][0] = 0.0
    for i in range(1, n + 1):
        score[i][0] = score[i - 1][0] + GAP_WANT
        back[i][0] = 'w'
    for j in range(1, m + 1):
        score[0][j] = score[0][j - 1] + GAP_HEARD
        back[0][j] = 'h'
    for i in range(1, n + 1):
        wi = want[i - 1]
        need = match_min(wi) if thresh is None else thresh
        for j in range(1, m + 1):
            sim = similar_word(wi, have[j - 1])
            diag = score[i - 1][j - 1] + (sim - 0.45 if sim >= need else NEG)
            up = score[i - 1][j] + GAP_WANT
            left = score[i][j - 1] + GAP_HEARD
            best, step = diag, 'm'
            if up > best:
                best, step = up, 'w'
            if left > best:
                best, step = left, 'h'
            score[i][j], back[i][j] = best, step
    pairs = []
    i, j = n, m
    while i > 0 or j > 0:
        step = back[i][j]
        if step == 'm':
            pairs.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif step == 'w':
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    return pairs


def heard_words(story):
    """The take's own word times, when a transcriber has written them beside the story.

    scripts/hear.py writes heard.json with [{'w', 'start', 'end'}, ...] from the take. Word
    times are what the card boundaries actually need: an energy valley says where somebody
    stopped, a word time says where the word is. The story's words and the heard words are
    the same words in the same order, so they are matched in order and a word the transcriber
    dropped takes the time between its neighbours.
    """
    import difflib
    import json
    import os
    voice = Path(story['voice'])
    path = voice.with_name('heard.json')
    if not path.is_file():
        return None
    try:
        heard = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    heard = [h for h in heard if str(h.get('w') or '').strip()]
    # main 2026-12-19 (GLM audit): a low-confidence transcript produces plausible times that pass
    # the rate checks and drift silently. Words the transcriber was not sure of are dropped; if
    # too few words are left, the file is not used at all and the aligner keeps its own path.
    kept = [h for h in heard if float(h.get('p', 1.0)) >= HEARD_MIN_PROB]
    if len(kept) < max(3, int(0.75 * len(heard))):
        return None
    heard = kept
    want, card_of = [], []
    for ci, card in enumerate(story['cards']):
        for ui, unit in enumerate(spoken_units(card)):
            for w in align_text(unit['text']).split():
                want.append(_norm_word(w))
                card_of.append(ci)
    have = [_norm_word(h['w']) for h in heard]
    pairs = match_words(want, have)
    times = {i: (float(heard[j]['start']), float(heard[j]['end'])) for i, j in pairs}
    if len(times) < max(1, int(0.6 * len(want))):
        return None
    starts, ends = [], []
    for i in range(len(want)):
        if i in times:
            starts.append(times[i][0])
            ends.append(times[i][1])
        else:
            # between the nearest known neighbours
            prev = max((j for j in times if j < i), default=None)
            nxt = min((j for j in times if j > i), default=None)
            # a word with no match of its own belongs inside its own card: taking its time
            # from the next card's first word put a trailing word half way into the pause,
            # and the card then ended 200 ms past the silence it should have cut on
            if prev is not None and card_of[prev] != card_of[i]:
                prev = None
            if nxt is not None and card_of[nxt] != card_of[i]:
                nxt = None
            if prev is None and nxt is None:
                return None
            if prev is None:
                starts.append(times[nxt][0])
                ends.append(times[nxt][0])
            elif nxt is None:
                starts.append(times[prev][1])
                ends.append(times[prev][1])
            else:
                span = times[nxt][0] - times[prev][1]
                share = (i - prev) / float(nxt - prev)
                t = times[prev][1] + span * share
                starts.append(t)
                ends.append(t)
    return starts, ends


def align(story, min_pause=MIN_PAUSE, model_path=None, use_ctc=True):
    """Fit the story's words to its voice. Returns an Aligned.

    The line times come from the CTC model when it is on this machine, because only
    an acoustic model can say where one line ends inside a phrase the voice runs
    through without pausing. Without the model the speaking rate places those lines
    and every one of them is marked `rate` in the table.
    """
    x = decode(story['voice'])
    s, e = speechiness(x)
    isl = islands(s, min_pause)
    # main 2026-12-21: a run of 0.16 s is a breath or a soft onset, not a phrase. The gate's
    # own 40 ms detector cannot hear one, so a card cut on it sits in what the gate calls
    # silence: धारा २७ card 6 ended on a 160 ms blip and the gate measured 600 ms. A blip is
    # not a place a card can be cut, so it is not an island for placement.
    step = HOP / float(SR)
    isl = [(a, b) for a, b in isl if (b - a) * step >= PLACE_ISLAND]
    if not isl:
        raise story_mod.StoryError('the voice in %s has no speech in it' % story['voice'])
    T = np.arange(len(s)) * HOP / float(SR)
    # where the take's own voice first reaches the level it keeps: a breath at the head of
    # the file is not the first word, and a card that opened on it opened on nothing
    loud = e >= float(np.percentile(e, 95)) - LEAD_DB
    lead = float(T[int(np.argmax(loud))]) if loud.any() else None

    words = []
    for ci, card in enumerate(story['cards']):
        for ui, unit in enumerate(spoken_units(card)):
            for w in align_text(unit['text']).split():
                words.append({'card': ci, 'unit': ui, 'w': w, 'q': max(2, len(w))})
    if not words:
        raise story_mod.StoryError('the story has no words to align; every card is silent')

    starts, ends, island_of = _rate_times(story, words, s, T, isl)
    source = np.array(['rate'] * len(words), dtype=object)
    base = _build(story, words, starts, ends, isl, T, 'rate', lead=lead)
    windows = [(c['speech_start'], c['speech_end']) for c in base.cards]
    method, note = 'rate', None

    # main 2026-12-19: the take's own word times come first. They are the only thing that says
    # where a card ends inside a phrase the voice runs through without pausing, which is how a
    # 42 s take with a long quote after it put the last card on the silence.
    heard = heard_words(story)
    if heard is not None:
        starts, ends = heard
        source = np.array(['whisper'] * len(words), dtype=object)
        built = _build(story, words, starts, ends, isl, T, 'whisper', None, None, source, lead=lead)
        return snap_to_detector(snap_cards_to_islands(built, isl, T), story)

    model = (model_path or ctc_model.find_model()) if use_ctc else None
    if model:
        try:
            from . import ctc as ctc_mod
            vocab = ctc_mod.load_vocab()
            blank = vocab.get('[PAD]', len(vocab) - 1)
            logp = ctc_mod.logprobs(x, model)
            refined = 0
            for k, (ia, ib) in enumerate(isl):
                idxs = [i for i in range(len(words)) if island_of[i] == k]
                if not idxs:
                    continue
                t0 = float(T[ia])
                t1 = float(T[ib]) + HOP / float(SR)
                got = _ctc_card(story, words, idxs, logp, vocab, blank, t0, t1)
                if got is None:
                    continue
                for idx in idxs:
                    starts[idx], ends[idx] = got[0][idx], got[1][idx]
                    source[idx] = 'ctc'
                refined += 1
            del logp
            import gc
            gc.collect()          # the model's session is 1.3 GB; the sound pass needs it back
            method = 'ctc' if refined else 'rate'
            if not refined:
                note = 'the model could not lay any card on its own audio'
        except Exception as exc:                      # a model that will not load
            note = '%s: %s' % (type(exc).__name__, exc)
            method = 'rate'

    aligned = _build(story, words, starts, ends, isl, T, method, note, windows, source, lead=lead)
    return snap_to_detector(aligned, story)


def snap_cards_to_islands(aligned, isl, T, reach=1.2):
    """Put a card boundary on the silence the voice actually has.

    main 2026-12-22: when the transcriber's word times place a card, a boundary can land in
    the middle of a pause - धारा २५ card 3 started at 6.99 s where the voice stops at 6.98 and
    starts again at 7.76, so the caption sat on screen for three quarters of a second before
    anyone spoke. The word times are evidence for where lines sit inside a card; where a card
    BEGINS and ENDS is the audio's business, so each boundary is moved onto the nearest island
    edge of its own kind, never past its neighbour and never more than `reach` seconds. The
    gate still measures against its own independent detector afterwards, so a boundary put on
    an edge the detector cannot hear still fails.
    """
    starts = [float(T[a]) for a, b in isl]
    ends = [float(T[b]) + HOP / float(SR) for a, b in isl]
    cards = aligned.cards
    moved = []
    for ci, card in enumerate(cards):
        if card.get('type') == 'end' or card.get('speech_start') is None:
            continue
        prev = cards[ci - 1] if ci else None
        nxt = cards[ci + 1] if ci + 1 < len(cards) else None
        low = prev.get('speech_end') if prev and prev.get('speech_end') is not None else 0.0
        high = nxt.get('speech_start') if nxt and nxt.get('speech_start') is not None else None
        t0 = card['speech_start']
        cand = [v for v in starts if v > low + 1e-6 and (high is None or v < high - 1e-6)]
        if cand:
            near = min(cand, key=lambda v: abs(v - t0))
            if 1e-6 < abs(near - t0) <= reach:
                moved.append((ci + 1, 'start', t0, near))
                card['speech_start'] = round(near, 3)
                card['in'] = round(max(0.0, near - LEAD), 3)
                card['edge_source'] = 'island'
        t1 = card['speech_end']
        cand = [v for v in ends if v > card['speech_start'] + 1e-6 and
                (high is None or v <= high + 1e-6)]
        if cand:
            near = min(cand, key=lambda v: abs(v - t1))
            if 1e-6 < abs(near - t1) <= reach:
                moved.append((ci + 1, 'end', t1, near))
                card['speech_end'] = round(near, 3)
                card['edge_source'] = 'island'
    if moved:
        print('  %d card edge%s moved onto the voice\'s own silence:'
              % (len(moved), '' if len(moved) == 1 else 's'))
        for number, side, was, now in moved:
            print('    card %d %-5s %.2f s -> %.2f s' % (number, side, was, now))
    return aligned


def snap_to_detector(aligned, story, reach=SNAP_REACH):
    """Put every card edge on the speech edge the gate will measure it against.

    main 2026-12-21: the aligner placed धारा २६ card 5's edge at 20.99 s inside speech that the
    detector hears from 20.70 s, and card 7's at 29.81 s inside speech from 29.22 s. The gate
    measures exactly that distance, so an edge that the audio says is inside speech is moved to
    the nearest edge of that speech, never past its neighbour and never more than `reach` s.

    main 2026-12-21: the reach is 350 ms on purpose. At 1.5 s every edge could be snapped onto
    speech and the gate could never refuse a reel, which is not a gate. A card edge half a second
    into silence means the caption sits there while nobody speaks, and that is what pk sees, so a
    take that is that far out still fails and still gets a proper fix.
    """
    try:
        x = decode(story['voice'])
    except Exception:                                  # no audio to measure: leave it alone
        return aligned
    runs = detect(x)
    if not runs:
        return aligned
    moved = []
    cards = aligned.cards
    for ci, card in enumerate(cards):
        if card.get('type') == 'end' or card.get('speech_start') is None:
            continue
        prev = cards[ci - 1] if ci else None
        nxt = cards[ci + 1] if ci + 1 < len(cards) else None
        for side in ('start', 'end'):
            t = card['speech_start'] if side == 'start' else card['speech_end']
            if t is None:
                continue
            low = prev['speech_end'] if prev and prev.get('speech_end') is not None else 0.0
            high = nxt['speech_start'] if nxt and nxt.get('speech_start') is not None else None
            edge = _edge_inside(t, runs, side) or _edge_in_gap(t, runs, side)
            if edge is None or abs(edge - t) > reach:
                continue
            if edge <= low + 1e-6 or (high is not None and edge >= high - 1e-6):
                continue
            moved.append((ci + 1, side, t, edge))
            if side == 'start':
                card['speech_start'] = round(edge, 3)
                card['in'] = round(max(0.0, edge - LEAD), 3)
            else:
                card['speech_end'] = round(edge, 3)
            card['edge_source'] = 'audio'
    if moved:
        print('  %d card edge%s put on the audio\'s own speech edge:'
              % (len(moved), '' if len(moved) == 1 else 's'))
        for number, side, was, now in moved:
            print('    card %d %-5s %.2f s -> %.2f s' % (number, side, was, now))
    return aligned


def _edge_inside(t, runs, side):
    """The speech edge `t` should sit on, when `t` sits inside a run of speech."""
    for a, b in runs:
        if a + 1e-6 < t < b - 1e-6:
            return a if side == 'start' else b
    return None


def _edge_in_gap(t, runs, side):
    """The speech edge `t` should sit on, when `t` sits in silence.

    main 2026-12-21: the other half of the same fault. A card that starts in the pause before its
    own first word, or ends in the pause after its last one, is the same distance from speech as a
    card cut inside it - the gate measures either way. A start moves forward to where the speech
    begins, an end moves back to where it stopped.
    """
    for (a1, b1), (a2, b2) in zip(runs, runs[1:]):
        if b1 - 1e-6 <= t <= a2 + 1e-6:
            return a2 if side == 'start' else b1
    return None


def _rate_times(story, words, s, T, isl):
    """The fallback: the speaking rate, island by island."""
    rate = max(RATE_WORDS * 0.5,
               sum(T[b] - T[a] + HOP / float(SR) for a, b in isl)
               / float(sum(w['q'] for w in words)))
    d = np.array([w['q'] * rate for w in words], np.float64)
    n_w, n_i = len(words), len(isl)
    D = np.array([T[b] - T[a] + HOP / float(SR) for a, b in isl], np.float64)
    cum = np.concatenate([[0.0], np.cumsum(d)])

    card_words = {}
    for idx, w in enumerate(words):
        card_words.setdefault(w['card'], []).append(idx)
    speaking = [ci for ci in range(len(story['cards'])) if ci in card_words]

    BIG = 1e12
    C, K = len(speaking), n_i
    g = np.full((C + 1, K + 1), BIG)
    g[0][0] = 0.0
    back = np.zeros((C + 1, K + 1), int)
    for c in range(1, C + 1):
        want = float(cum[card_words[speaking[c - 1]][-1] + 1]
                     - cum[card_words[speaking[c - 1]][0]])
        authored = float(story['cards'][speaking[c - 1]].get('in', 0.0))
        for k in range(1, K + 1):
            best, arg = BIG, -1
            for j in range(0, k):
                if g[c - 1][j] >= BIG:
                    continue
                dur = float(D[j:k].sum())
                prior = PRIOR * min(1.0, ((float(T[isl[j][0]]) - authored) / PRIOR_S) ** 2)
                cost = g[c - 1][j] + ((want - dur) / max(want, dur, 0.2)) ** 2 + prior
                if cost < best:
                    best, arg = cost, j
            g[c][k], back[c][k] = best, arg
    if g[C][K] >= BIG:
        raise story_mod.StoryError('the words and the voice cannot be matched end to end; '
                                   'the take may be missing a line or saying something else')
    k, spans = K, {}
    for c in range(C, 0, -1):
        j = int(back[c][k])
        spans[speaking[c - 1]] = (j, k)
        k = j

    starts = np.zeros(n_w)
    ends = np.zeros(n_w)
    island_of = np.full(n_w, -1, int)
    for ci, (a, b) in spans.items():
        idxs = card_words[ci]
        m = len(idxs)
        span_islands = list(range(a, b))
        n_s = len(span_islands)
        want = np.array([d[i] for i in idxs])
        cw = np.concatenate([[0.0], np.cumsum(want)])
        f = np.full((n_s + 1, m + 1), BIG)
        bk = np.zeros((n_s + 1, m + 1), int)
        f[0][0] = 0.0
        for si in range(1, n_s + 1):
            dur = float(D[span_islands[si - 1]])
            for j in range(m + 1):
                best, arg = (f[si - 1][j] + SKIP_COST, j) if dur < MIN_ISLAND else (BIG, -1)
                for i in range(0, j):
                    w = cw[j] - cw[i]
                    cost = f[si - 1][i] + ((w - dur) / max(w, dur, 0.2)) ** 2
                    if cost < best:
                        best, arg = cost, i
                f[si][j], bk[si][j] = best, arg
        j, si = m, n_s
        assign = {}
        while si > 0:
            i = int(bk[si][j])
            if j > i:
                assign[span_islands[si - 1]] = (i, j)
            j, si = i, si - 1
        for kk, (i, j) in assign.items():
            isl_a, isl_b = isl[kk]
            t0 = float(T[isl_a])
            t1 = float(T[isl_b]) + HOP / float(SR)
            want_k = float(cw[j] - cw[i])
            t = t0
            for pos in range(i, j):
                share = d[idxs[pos]] / want_k if want_k > 0 else 1.0 / (j - i)
                starts[idxs[pos]] = t
                island_of[idxs[pos]] = kk
                t = t + (t1 - t0) * share
                ends[idxs[pos]] = t
    dip_arr = np.array(_dips(s), int)
    if len(dip_arr):
        for idx in range(1, n_w):
            if island_of[idx] != island_of[idx - 1]:
                continue
            want_t = starts[idx]
            fr = int(round(want_t * SR / HOP))
            near = dip_arr[np.abs(dip_arr - fr) <= int(SNAP * SR / HOP)]
            if len(near):
                shift = float(T[near[np.argmin(s[near])]]) - want_t
                starts[idx] += shift
                ends[idx - 1] += shift
    return starts, ends, island_of


def script_text(card):
    """The words on a card, however the card keeps them."""
    return ' '.join(str(u.get('text', '')).strip() for u in spoken_units(card)).strip()


def _build(story, words, starts, ends, isl, T, method, note=None, windows=None, source=None,
           lead=None):
    """Card windows and line times from the per-word times, whichever method made them."""
    cards = [dict(c) for c in story['cards']]
    for card in cards:
        card['units'] = []
    last_unit = {}
    for idx, w in enumerate(words):
        units = cards[w['card']]['units']
        if last_unit.get(w['card']) != w['unit']:
            u = dict(spoken_units(cards[w['card']])[w['unit']])
            u['start'] = float(starts[idx])
            u['end'] = float(ends[idx])
            u['source'] = source[idx] if source is not None else method
            u['_w'] = [idx]
            units.append(u)
            last_unit[w['card']] = w['unit']
        else:
            units[-1]['end'] = float(ends[idx])
            units[-1]['_w'].append(idx)
            if source is not None and source[idx] != 'rate':
                units[-1]['source'] = source[idx]

    # a card edge is a silence valley when one is close, which is the tie-break
    valleys = []
    for a, b in isl:
        valleys.append(float(T[a]))
        valleys.append(float(T[b]) + HOP / float(SR))

    for ci, card in enumerate(cards):
        if windows and windows[ci]:
            # the card's edges are the silence edges the words sit between, not
            # wherever the model put the last phoneme
            card['speech_start'], card['speech_end'] = windows[ci]
        elif card['units']:
            card['speech_start'] = round(card['units'][0]['start'], 3)
            card['speech_end'] = round(card['units'][-1]['end'], 3)
        else:
            card['speech_start'] = card['speech_end'] = None
    # main 2026-12-19 (GLM audit): a card with text that got no words at all used to pass with a
    # printed note, and the card then played against the voice with nothing measured. That is a
    # build stop: the reel would look in sync and not be.
    unaligned = [i + 1 for i, c in enumerate(cards)
                 if c.get('type') != 'end' and script_text(c) and not c['units']]
    if unaligned:
        raise story_mod.StoryError(
            'card%s %s could not be aligned to the voice: no word of %s was placed in the take. '
            'The reel would play that line against nothing, so it does not build.'
            % ('' if len(unaligned) == 1 else 's', ', '.join(str(i) for i in unaligned),
               'it' if len(unaligned) == 1 else 'them'))
    prev_end = 0.0
    for ci, card in enumerate(cards):
        if card['speech_start'] is None:
            card['in'] = round(prev_end, 3)
        else:
            edge = min(valleys, key=lambda v: abs(v - card['speech_start'])) \
                if valleys else card['speech_start']
            snap = VALLEY_SNAP if method != 'whisper' else VALLEY_SNAP_HEARD
            snapped = edge if abs(edge - card['speech_start']) <= snap else card['speech_start']
            if abs(snapped - card['speech_start']) > 1e-6:
                card['edge_source'] = 'valley'
                shift = snapped - card['speech_start']
                card['speech_start'] = round(snapped, 3)
                card['units'][0]['start'] = round(card['units'][0]['start'] + shift, 3)
                card['units'][0]['at'] = card['units'][0]['start']
                # the word carries the same shift, so the first word of a card is never
                # left behind the edge the card was moved onto
                first = card['units'][0]['_w'][0]
                starts[first] += shift
                ends[first] += shift
            else:
                card['edge_source'] = 'ctc' if method == 'ctc' else 'rate'
            card['in'] = round(max(0.0, card['speech_start'] - LEAD), 3)
        # the closing edge is the same tie-break as the opening one: a word time ends
        # somewhere inside the last syllable, and the silence just after it is where the
        # card really cuts. Without this a card ended 140-520 ms off the voice it belongs to.
        if card['speech_end'] is not None and valleys:
            snap = VALLEY_SNAP if method != 'whisper' else VALLEY_SNAP_HEARD
            edge = min(valleys, key=lambda v: abs(v - card['speech_end']))
            # never drag the edge back into the last word it is meant to follow
            last_w = card['units'][-1]['_w'][-1]
            if (abs(edge - card['speech_end']) <= snap
                    and edge > float(starts[last_w])
                    and edge > (card['speech_start'] or 0) + 0.2):
                shift = edge - card['speech_end']
                card['speech_end'] = round(edge, 3)
                card['units'][-1]['end'] = round(card['units'][-1]['end'] + shift, 3)
                last = card['units'][-1]['_w'][-1]
                ends[last] += shift
        if (lead is not None and ci == 0 and card['speech_start'] is not None
                and card['speech_start'] < lead <= card['speech_start'] + 0.5):
            # the take opens on a breath before the first word: the card opens on the word
            shift = lead - card['speech_start']
            card['speech_start'] = round(lead, 3)
            card['units'][0]['start'] = round(card['units'][0]['start'] + shift, 3)
            card['units'][0]['at'] = card['units'][0]['start']
            first = card['units'][0]['_w'][0]
            starts[first] += shift
            ends[first] += shift
            card['in'] = round(max(0.0, card['speech_start'] - LEAD), 3)
        prev_end = card['speech_end'] if card['speech_end'] is not None else card['in']
    # main 2026-12-21: a card edge is supposed to sit on silence, and a word time is a guess
    # inside its own phrase. On धारा २६ the matcher placed card 1's edge at 2.26 s while the take
    # kept speaking to 3.04 s, so the sync gate saw a card cut 800 ms inside the voice and refused
    # the reel - after the widener had already widened the real pause 0.8 s further on. The rule
    # here is the plain one: an edge that lands inside speech moves to the edge of the speech it
    # landed in. It never crosses the neighbouring card, and every move is printed.
    def _island_edge(t, side, low=0.0, high=None):
        for a, b in isl:
            s0 = float(T[a])
            s1 = float(T[b]) + HOP / float(SR)
            if s0 + 1e-6 < t < s1 - 1e-6:
                edge = s0 if side == 'start' else s1
                if edge > low + 1e-6 and (high is None or edge < high - 1e-6):
                    return edge
        return None

    moved = []
    for ci, card in enumerate(cards):
        if card.get('type') == 'end' or not card['units']:
            continue
        prev = cards[ci - 1] if ci else None
        nxt = cards[ci + 1] if ci + 1 < len(cards) else None
        if card['speech_start'] is not None:
            low = prev['speech_end'] if prev and prev.get('speech_end') is not None else 0.0
            edge = _island_edge(card['speech_start'], 'start', low=low,
                                high=card['speech_end'])
            if edge is not None and abs(edge - card['speech_start']) > SNAP_REACH:
                edge = None
            if edge is not None:
                moved.append((ci + 1, 'start', card['speech_start'], edge))
                shift = edge - card['speech_start']
                card['speech_start'] = round(edge, 3)
                card['units'][0]['start'] = round(card['units'][0]['start'] + shift, 3)
                card['units'][0]['at'] = card['units'][0]['start']
                card['in'] = round(max(0.0, card['speech_start'] - LEAD), 3)
                card['edge_source'] = 'audio'
        if card['speech_end'] is not None:
            high = nxt['speech_start'] if nxt and nxt.get('speech_start') is not None else None
            edge = _island_edge(card['speech_end'], 'end', low=card['speech_start'] or 0.0,
                                high=high)
            if edge is not None and abs(edge - card['speech_end']) > SNAP_REACH:
                edge = None
            if edge is not None:
                moved.append((ci + 1, 'end', card['speech_end'], edge))
                shift = edge - card['speech_end']
                card['speech_end'] = round(edge, 3)
                card['units'][-1]['end'] = round(card['units'][-1]['end'] + shift, 3)
                card['edge_source'] = 'audio'
    if moved:
        print('  %d card edge%s sat inside running speech and %s moved onto the audio\'s own '
              'silence:' % (len(moved), '' if len(moved) == 1 else 's',
                            'was' if len(moved) == 1 else 'were'))
        for number, side, was, now in moved:
            print('    card %d %-5s %.2f s -> %.2f s' % (number, side, was, now))
    # a card cuts a short tail after its own last word, and the next card starts there
    # rather than after the pause: the air between two lines is slack, and holding the
    # previous card through it is what left the frames standing still
    for ci, card in enumerate(cards):
        nxt = cards[ci + 1] if ci + 1 < len(cards) else None
        if card['speech_end'] is not None:
            cut = card['speech_end'] + (END_TAIL if nxt is None else TAIL)
            if nxt is not None and nxt['speech_start'] is not None:
                cut = min(cut, nxt['speech_start'])
            card['out'] = round(max(cut, card['in'] + 0.4), 3)
        elif nxt is not None:
            card['out'] = nxt['in']
        else:
            # a silent card with nothing after it is the end card: it holds the ending
            card['out'] = round(card['in'] + END_TAIL, 3)
    for ci, card in enumerate(cards):
        if ci + 1 < len(cards):
            cards[ci + 1]['in'] = card['out']
    for card in cards:
        for unit in card['units']:
            unit['at'] = round(unit['start'], 3)
            # every word of the line keeps the time the voice gave it, so the renderer
            # can bring a line in word by word instead of spacing it at a fixed rate
            idxs = unit.pop('_w')
            unit['words'] = [{'text': words[i]['w'],
                              'start': round(float(starts[i]), 3),
                              'end': round(float(ends[i]), 3),
                              'source': source[i] if source is not None else method}
                             for i in idxs]
    rate = (sum(T[b] - T[a] + HOP / float(SR) for a, b in isl)
            / float(sum(w['q'] for w in words)))
    speech = (float(T[isl[0][0]]), float(T[isl[-1][1]] + HOP / float(SR)))
    return Aligned(cards, [(float(T[a]), float(T[b] + HOP / float(SR))) for a, b in isl],
                   rate, speech, method, note)


def drawn_words(text, words):
    """The times of the words as they are drawn, from the times of the words as they
    are spoken.

    The aligner fits the spoken form: a number is expanded to the Nepali words the
    voice says, and punctuation is dropped. The screen draws the story's own tokens.
    Each drawn token owns the run of spoken words its expansion produced, so a token
    starts when its first spoken word starts and ends when its last one ends. Returns
    an empty list when the two counts cannot be reconciled, and the renderer then
    falls back to the story's own spacing.
    """
    drawn = str(text).split()
    out, pos = [], 0
    for tok in drawn:
        n = len(align_text(tok).split())
        if n == 0:
            # a token with no voice of its own (a full stop drawn as its own word)
            # arrives with the word before it
            if out:
                out.append({'text': tok, 'at': out[-1]['at'], 'end': out[-1]['end']})
                continue
            n = 1
        chunk = words[pos:pos + n]
        if len(chunk) < n:
            return []
        out.append({'text': tok, 'at': round(float(chunk[0]['start']), 3),
                    'end': round(float(chunk[-1]['end']), 3)})
        pos += n
    if pos != len(words):
        return []
    return out


def check_words(story, fps=30, max_drift_ms=120.0):
    """The word gate: every drawn word has to start arriving within the same 120 ms of
    its own spoken start that a card edge has to sit inside.

    It checks the times the renderer actually uses - the entrance list, merge and
    all - rather than the times the aligner found, so a word cannot drift out from
    under the gate by being pulled onto the word before it.
    """
    problems = []
    for ci, card in enumerate(story['cards']):
        for unit in (card.get('beats') or []) + (card.get('rows') or []):
            if not isinstance(unit, dict) or not unit.get('words'):
                continue
            entrances = moves_mod.word_entrances(unit['words'], fps)
            for w, t in zip(unit['words'], entrances):
                t = max(float(card['in']), t)
                drift = abs(t - float(w['at'])) * 1000.0
                if drift > max_drift_ms:
                    problems.append(
                        'card %d (%s): the word "%s" starts arriving at %.2f s, %.0f ms from '
                        'its own spoken start at %.2f s (limit %.0f ms)'
                        % (ci + 1, card['type'], w['text'], t, drift, float(w['at']),
                           max_drift_ms))
    return problems


def measure(story, aligned, voice=None):
    """How far each card edge sits from an independent speech detector, and how far
    each card's span is from the speaking rate. Returns a list of dicts."""
    x = decode(voice or story['voice'])
    runs = detect(x)
    onsets = [a for a, b in runs]
    offsets = [b for a, b in runs]
    out = []
    for ci, card in enumerate(aligned.cards):
        s0, s1 = card['speech_start'], card['speech_end']
        if s0 is None:
            out.append({'card': ci + 1, 'type': card['type'], 'silent': True})
            continue
        q = sum(max(2, len(w)) for unit in card['units']
                for w in align_text(unit['text']).split())
        rate = card.get('island_time', s1 - s0) / float(q) if q else 0.0
        out.append({'card': ci + 1, 'type': card['type'], 'in': card['in'],
                    'out': card['out'], 'speech': [s0, s1],
                    'onset_ms': min((abs(v - s0) for v in onsets), default=0.0) * 1000,
                    'lead_ms': (s0 - card['in']) * 1000,
                    'offset_ms': min((abs(v - s1) for v in offsets), default=0.0) * 1000,
                    'rate': rate,
                    'rate_dev': (abs(rate - aligned.rate) / aligned.rate) if aligned.rate else 0.0,
                    'units': card['units']})
    return out


def table(story, aligned, voice=None):
    """The sync table: every card edge against an independent speech detector, and
    the rate each card's own span implies."""
    rows = measure(story, aligned, voice)
    x = decode(voice or story['voice'])
    onsets = [a for a, b in detect(x)]
    lines = ['sync: %s' % story['id'],
             '  method %s, %.3f s per character, %d islands, speech %.2f-%.2f s'
             % (aligned.method, aligned.rate, len(aligned.islands), aligned.speech[0],
                aligned.speech[1]),
             '  drift is the card edge against an independent 20 ms speech detector',
             '',
             '  #  type      in     out    speech          window  onset   offset   rate']
    worst_on = worst_off = worst_rate = 0.0
    for r in rows:
        if r.get('silent'):
            lines.append('  %-2d %-9s %6.2f %6.2f  (silent card)'
                         % (r['card'], r['type'], aligned.cards[r['card'] - 1]['in'],
                            aligned.cards[r['card'] - 1]['out']))
            continue
        worst_on = max(worst_on, r['onset_ms'])
        worst_off = max(worst_off, r['offset_ms'])
        worst_rate = max(worst_rate, r['rate_dev'])
        lines.append('  %-2d %-9s %6.2f %6.2f  %6.2f-%6.2f  %6.2f  %5.0fms %6.0fms  %5.1f%%%s'
                     % (r['card'], r['type'], r['in'], r['out'], r['speech'][0],
                        r['speech'][1], r['out'] - r['in'], r['onset_ms'], r['offset_ms'],
                        r['rate_dev'] * 100.0,
                        '  <-- check' if r['rate_dev'] > RATE_TOLERANCE else ''))
    lines += ['',
              '  worst onset drift %.0f ms, worst offset drift %.0f ms, worst rate '
              'deviation %.1f%%' % (worst_on, worst_off, worst_rate * 100),
              '', '  lines: boundary, where it came from, and the drift against an '
              'independent speech edge']
    tally = {}
    for r in rows:
        if r.get('silent'):
            continue
        for unit in r['units']:
            near = min((abs(v - unit['at']) for v in onsets), default=0.0)
            src = unit.get('source', 'rate')
            tally[src] = tally.get(src, 0) + 1
            if src == 'ctc':
                where = 'ctc'
            elif near <= 0.05:
                where = 'audio edge'
            else:
                where = 'rate fallback'
            lines.append('  c%-2d %-7s %6.2f  %-13s %s  %s'
                         % (r['card'], unit['kind'], unit['at'], where,
                            '%5.0f ms from the nearest edge' % (near * 1000)
                            if where == 'audio edge' else '                      ',
                            unit['text'][:30]))
    lines.append('')
    lines.append('  %d lines: %s' % (sum(tally.values()),
                 ', '.join('%d from %s' % (v, k) for k, v in sorted(tally.items()))))
    return '\n'.join(lines)


def check(story, aligned, voice=None, max_drift_ms=120.0, rate_tolerance=1.0):
    """The sync gate. Every card edge has to sit on real speech, and every card's own
    span has to imply a believable speaking rate. Returns a list of problems."""
    problems = []
    for r in measure(story, aligned, voice):
        if r.get('silent'):
            continue
        for edge, key in (('start', 'onset_ms'), ('end', 'offset_ms')):
            if r[key] > max_drift_ms:
                problems.append(
                    'card %d (%s) %s is %.0f ms from the nearest speech edge (limit %.0f ms): '
                    'the card is not cut on the voice it belongs to'
                    % (r['card'], r['type'], edge, r[key], max_drift_ms))
        if r['rate_dev'] > rate_tolerance:
            problems.append(
                'card %d (%s) covers %.2f-%.2f s, which is %.0f%% off the speaking rate: its '
                'words do not fit that stretch of voice, so it is probably cut on the wrong '
                'valley' % (r['card'], r['type'], r['speech'][0], r['speech'][1],
                            r['rate_dev'] * 100))
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description='Fit a story to its voice.')
    ap.add_argument('story')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--min-pause', type=float, default=MIN_PAUSE)
    args = ap.parse_args(argv)
    story = story_mod.load(args.story)
    aligned = align(story, args.min_pause)
    if args.json:
        print(json.dumps(aligned.as_dict(), ensure_ascii=False, indent=2))
    else:
        print(table(story, aligned))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
