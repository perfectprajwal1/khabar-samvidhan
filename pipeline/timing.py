# -*- coding: utf-8 -*-
"""Timing: the story's numbers turned into a timeline the renderer can use.

The story gives the card windows and the moment each line starts. This module
works out the rest: every word's start (words inside a line are spaced 40 ms
apart, as in the approved reel), the frame count, the sound cues, and whether the
voice fits the timeline. It also checks the timeline before anything is rendered,
so a mistyped time fails here instead of showing up as a late word on screen.

    python3 -m pipeline.timing stories/dhara31/story.json      # print the timeline
"""
import json
import subprocess
import sys
from pathlib import Path

from . import story as story_mod

WORD_GAP = 0.040          # the gap between the words of one line, in seconds
# 2026-12-17 (pk via main): km-cloud's card formula, measured against our voice. The word
# arrival is centred on its own spoken start instead of leading it.
CARD_LEAD = 0.120         # card in = first spoken word - 120 ms
CARD_TAIL = 0.350         # card out = last spoken word end + 350 ms
END_TAIL = 0.600          # main 2026-12-18: the close gets its own, longer tail. The global stays 350.
CARD_FLOOR = 1.600        # no card is shorter than this


class TimelineError(story_mod.StoryError):
    pass


def voice_seconds(path):
    """Length of the voice file, from ffprobe."""
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'json', path], capture_output=True, text=True)
    if out.returncode != 0:
        raise TimelineError('could not read the voice file %s: %s'
                            % (path, out.stderr.strip().splitlines()[-1:] or 'ffprobe failed'))
    return float(json.loads(out.stdout)['format']['duration'])


def apply_alignment(story, aligned):
    """Put the times the voice gave us into the story, in place.

    A card's window and every line's start come from the audio; the story's own
    numbers are only a hint the aligner uses to pick between two silence valleys.
    The sound cues are re-attached to the events they were written on, so a whoosh
    still lands on the cut it marks after the cut has moved.
    """
    moves = []
    from . import align as align_mod
    for ci, card in enumerate(story['cards']):
        aligned_card = aligned.cards[ci]
        moves.append((float(card['in']), float(aligned_card['in'])))
        for bi, beat in enumerate(card.get('beats') or []):
            for unit in aligned_card['units']:
                if unit['kind'] == 'beat' and unit['index'] == bi:
                    moves.append((float(beat['at']), float(unit['at'])))
                    beat['at'] = unit['at']
                    times = align_mod.drawn_words(beat['text'], unit.get('words') or [])
                    if times:
                        beat['words'] = times
                    break
        for ri, row in enumerate(card.get('rows') or []):
            for unit in aligned_card['units']:
                if unit['kind'] == 'row' and unit['index'] == ri:
                    moves.append((float(row['at']), float(unit['at'])))
                    row['at'] = unit['at']
                    times = align_mod.drawn_words(row['text'], unit.get('words') or [])
                    if times:
                        row['words'] = times
                    break
        closing = card.get('closing')
        if isinstance(closing, dict) and 'at' in closing:
            for unit in aligned_card['units']:
                if unit['kind'] == 'closing':
                    times = align_mod.drawn_words(closing['text'], unit.get('words') or [])
                    if times:
                        closing['words'] = times
                    break
        for field in ('closing', 'number', 'amount'):
            item = card.get(field)
            if not isinstance(item, dict) or 'at' not in item:
                continue
            for unit in aligned_card['units']:
                if unit['kind'] == field:
                    moves.append((float(item['at']), float(unit['at'])))
                    item['at'] = unit['at']
                    break
        # 2026-12-17 (pk via main): the card's window is the voice's, not the story's. In is the
        # first spoken word less 120 ms, out is the last spoken word end plus 350 ms, and a card
        # is never shorter than 1600 ms. Where the aligner measured nothing the authored window
        # still wins and the sync table says so.
        spoken = [u for u in aligned_card['units'] if u.get('words')]
        if spoken:
            first = float(spoken[0]['words'][0]['start'])
            last = float(spoken[-1]['words'][-1]['end'])
            # the end card holds longer than any other: its tail is 600 ms, not the global 350
            tail = END_TAIL if (card.get('type') == 'end' or ci == len(story['cards']) - 1) else CARD_TAIL
            start, end = first - CARD_LEAD, last + tail
            if end - start < CARD_FLOOR:
                end = start + CARD_FLOOR
            card['in'] = round(max(0.0, start), 3)
            card['out'] = round(end, 3)
            card['window_source'] = 'voice'
        else:
            card['in'] = aligned_card['in']
            card['out'] = aligned_card['out']
            card['window_source'] = 'authored'
            # main 2026-12-18: the close has no spoken words, so it keeps its authored hold plus the
            # difference the longer end tail buys (600 ms against the global 350).
            if ci == len(story['cards']) - 1:
                card['out'] = round(float(card['out']) + (END_TAIL - CARD_TAIL), 3)
    # 2026-12-17 (pk via main): a card never runs past the next card's opening. The lead stays at
    # 120 ms because that is the rule that fixed the sync; when a pause is too short for both the
    # 350 ms tail and the next lead, the tail gives way, not the lead. A card that sits behind the
    # next one is a card nobody sees.
    for ci in range(len(story['cards']) - 1):
        this_card, next_card = story['cards'][ci], story['cards'][ci + 1]
        if float(this_card['out']) > float(next_card['in']):
            this_card['out'] = round(float(next_card['in']), 3)
            this_card['tail_clamped'] = True
    sound = story.get('sound') or {}
    hits = sorted(sound.get('hits') or [], key=lambda h: h['at'])
    # a hit keeps its place relative to the event it was written against. Hits written
    # close together are one gesture (the clock ticks under a number), so they move by
    # the same amount and keep their spacing.
    shift, group = None, []

    def flush(group, shift):
        for hit in group:
            hit['at'] = round(max(0.0, hit['at'] + shift), 3)

    for hit in hits:
        if group and hit['at'] - group[-1]['at'] > 0.35:
            flush(group, shift)
            group, shift = [], None
        group.append(hit)
        if shift is not None:
            continue
        best = None
        for was, now in moves:
            d = abs(was - float(hit['at']))
            if d <= 1.5 and (best is None or d < best[0]):
                best = (d, was, now)
        if best:
            shift = best[2] - best[1] if best[0] > 0.15 else best[2] - float(hit['at'])
        else:
            shift = 0.0
    if group:
        flush(group, shift if shift is not None else 0.0)
    return story


class Timeline:
    """Everything the renderer needs, in seconds and frames."""

    def __init__(self, story, align_voice=True):
        self.story = story
        self.aligned = None
        if align_voice:
            from . import align as align_mod
            self.aligned = align_mod.align(story)
            apply_alignment(story, self.aligned)
            # a card break that is not a real pause is not a card break
            align_mod.merge_short_breaks(story, self.aligned)
        self.fps = story['fps']
        self.band = story['band']
        self.voice = story['voice']
        self.cards = story['cards']
        self.duration = round(max(c['out'] for c in self.cards) + float(story.get('pad', 0.0)), 3)
        if self.duration <= 0:
            raise TimelineError('the timeline is %.2f s long' % self.duration)
        self.frames = int(round(self.duration * self.fps))
        self.voice_seconds = voice_seconds(self.voice)
        self.lines = []
        for i, card in enumerate(self.cards):
            for line in card.get('beats') or card.get('lines') or []:
                words = str(line['text']).split()
                if line.get('words') and len(line['words']) == len(words):
                    # the voice gave every word its own time; the fixed spacing is only
                    # for a story with no take, or a word list that cannot be reconciled
                    starts = [float(w['at']) for w in line['words']]
                else:
                    starts = [line['at'] + k * float(line.get('gap', WORD_GAP))
                              for k in range(len(words))]
                self.lines.append(dict(card=i, text=line['text'], words=words,
                                       starts=starts, card_out=card['out']))
        self.hits = sorted((story.get('sound') or {}).get('hits') or [],
                           key=lambda h: h['at'])
        self.gaps = (story.get('sound') or {}).get('gaps') or []
        self.lifts = (story.get('sound') or {}).get('lifts') or []
        self.check()

    def check(self):
        """Fail on the timing mistakes that would show on screen."""
        for i, card in enumerate(self.cards):
            for line in card.get('beats') or card.get('lines') or []:
                if line.get('words') and len(line['words']) == len(str(line['text']).split()):
                    last_word = float(line['words'][-1]['at'])
                else:
                    last_word = (line['at']
                                 + (len(str(line['text']).split()) - 1)
                                 * float(line.get('gap', WORD_GAP)))
                if last_word > card['out']:
                    raise TimelineError(
                        'card %d (%s): the line "%s" starts its last word at %.2f, after the '
                        'card ends at %.2f. Either the line starts earlier or the card runs longer.'
                        % (i + 1, card['type'], line['text'], last_word, card['out']))
        late = [h for h in self.hits if h['at'] > self.duration]
        if late:
            raise TimelineError('a sound hit at %.2f s is after the end of the reel (%.2f s)'
                                % (late[0]['at'], self.duration))
        if self.voice_seconds > self.duration + 0.05:
            raise TimelineError('the voice runs %.2f s but the timeline ends at %.2f s; the '
                                'narration would be cut off. Move the last card out or add "pad".'
                                % (self.voice_seconds, self.duration))

    def card_at(self, t):
        for card in self.cards:
            if card['in'] <= t <= card['out']:
                return card
        return None

    def table(self):
        rows = ['reel %s' % self.story['id'],
                '  %.2f s, %d frames at %d fps, card band 1080x%d of 1080x1920'
                % (self.duration, self.frames, self.fps, self.band),
                '  voice %.2f s' % self.voice_seconds,
                '  %d sound hits, %d lifts, %d gaps' % (len(self.hits), len(self.lifts), len(self.gaps)),
                '',
                '  #  type      window        beats']
        for i, card in enumerate(self.cards):
            rows.append('  %-2d %-9s %5.2f-%-5.2f  %d beats' % (
                i + 1, card['type'], card['in'], card['out'],
                len(card.get('beats') or card.get('lines') or [])))
        rows.append('')
        for hit in self.hits:
            rows.append('  hit %-8s at %5.2f  gain %s' % (hit['kind'], hit['at'], hit.get('gain', '')))
        return '\n'.join(rows)


def build(path, align_voice=True):
    return Timeline(story_mod.load(path), align_voice)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print('usage: python3 -m pipeline.timing <story.json>')
        return 2
    try:
        tl = build(argv[0])
    except story_mod.StoryError as exc:
        print('story error: %s' % exc)
        return 2
    print(tl.table())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
