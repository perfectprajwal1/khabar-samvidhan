# -*- coding: utf-8 -*-
"""The card set: a story card in, a list of layers out.

The rules the reel follows, in one place:

- **One phrase per beat.** A beat replaces the one before it; phrases never stack.
  Each beat starts 3 frames before its voice and leaves in 4 frames when the next
  one arrives.
- **Hierarchy by size.** A hero beat (three words or fewer) is set at about 160 px,
  a normal beat at about 105 px and never under 44 px; only the quoted article may
  go smaller.
- **Type, not widgets.** No pill buttons, no coin icons, no blockquote bars, no
  hairline footers, no sticker over text. The article number sits behind everything
  as a ghost numeral, which is the series signature.
- **Full-frame cards.** A card marked `full_frame` draws over the whole 1080x1920
  with a scrim, so the presenter is seen full-bleed behind the type; every other
  card draws only in the top band.
"""
from PIL import Image, ImageDraw

import numpy as np

from . import cards as C
from . import moves
from . import motion
from .motion import Layer, band_check
from .story import StoryError

# Safe margins, pk 2026-12-17: 80 px on the left, 140 px on the right, so the column is
# the width between them and nothing needs a second margin test on top.
X, COL = 80, 860
KICKER_Y = 250
MARGIN = 140       # the right-hand safe margin, already taken out of COL
CAP = COL
# Three sizes for the lines of a card, and no more: a story line, the law, and the red
# key line. The law is the point of the reel, so it is larger than a story line, and the
# red line that carries the promise is the largest thing on screen.
# main 2026-12-19: the quote is the centrepiece, so it is never smaller than a body line.
# The law is set at its own size and shrinks only to STORY, never below it; a clause that
# cannot be set at STORY inside LAW_MAX_LINES is too long for a card and stops the build.
STORY, LAW, RED_SIZE = 110, 120, 200
LAW_MAX_LINES = 7
MARK_CLEAR = 170   # the channel mark is pinned at y=88 and is about 66 px tall
HERO, NORMAL, SMALL, CITATION = STORY, STORY, 72, LAW
# The drawn object: the approved pen's size, and the slot it draws in. The type on a
# phrase card ends by about y=560, so the drawing owns the rest of the 960 band.
DRAWN_SCALE = 1.15    # the largest a drawing may scale against its design box
# main 2026-12-18: a drawing is an annotation to the type, never the subject. 420 x 260 is
# the ink box on a card with a body line; only a count or fee card, which has no body line,
# gives it 640.
DRAWN_MAX_W = 520
DRAWN_WIDE_W = 640
DRAWN_MAX_H = 288   # main 2026-12-18: 340 filled the slot to its edge and the shape read as a bowl
# main 2026-12-18: a drawing keeps this much air above the band floor, so nothing is ever
# cropped by the edge and nothing crowds it.
DRAWN_MARGIN = 48
# main 2026-12-18 (pk: "is it right", placement right, size not): an object fills at least this
# much of the column, so a small one grows instead of reading as a bullet point.
DRAWN_FLOOR = 0.45
# and never smaller than this, whatever the slot: 23 percent of the column is about the
# smallest an object can be and still read as a drawing at phone size.
DRAWN_READ_MIN = 0.23
DRAWN_TOP = 0.62
UNIT_SIZE = 84
FLOOR = 44
GHOST = 760
FPS = 30
QUOTE_TYPES = ('law',)      # the cards that carry the article itself



def fit_centred(text, tier, width, max_lines=2, weight='xb', min_size=56):
    """A centred line, wrapped and stepped down until it fits inside `width`.

    main 2026-12-19: the end card drew its heading at a fixed 96 px inside an image of
    exactly the column width, so a long heading was drawn past that image's edges and came
    out clipped on both sides (pk: "runs off both edges"). text_img draws at a fixed size and
    clips at its own canvas; nothing that draws free text may skip this.
    """
    size = int(tier)
    while size > min_size:
        lines = C.wrap(text, size, weight, width - 16)
        if len(lines) <= max_lines:
            return size, lines
        size -= 4
    return int(min_size), C.wrap(text, int(min_size), weight, width - 16)


def wrap(text, size, weight='xb', width=COL - 10):
    return C.wrap(text, size, weight, width)


def fit_block(text, tier, max_lines=2, weight='xb', width=COL - 10, min_size=None):
    """The largest size at or under the tier that fits the column in max_lines and
    leaves the right margin. A line that would run to the column's edge steps the
    size down instead of breaking, so a phrase stays one phrase.

    min_size is the floor the size may not go under: the quote is never set smaller than a
    body line, so a clause that will not fit at min_size stops the build instead of shrinking
    quietly."""
    floor = max(FLOOR, int(min_size or FLOOR))
    size = int(tier)
    while size > floor - 2:
        lines = wrap(text, size, weight, width)
        if len(lines) <= max_lines:
            widest = max(C.fnt(size, weight).getlength(l) for l in lines)
            if widest <= CAP:
                return size, lines
        size -= 2
    lines = wrap(text, floor, weight, width)
    widest = max(C.fnt(floor, weight).getlength(l) for l in lines)
    if widest > CAP or len(lines) > max_lines:
        raise StoryError('"%s" cannot be set inside the %d px column with a %d px right '
                         'margin: at %d px it still needs %d px over %d line%s. Shorten it, '
                         'pick a shorter sub-clause, or split it into two beats.'
                         % (text, COL, MARGIN, floor, int(round(widest)),
                            len(lines), '' if len(lines) == 1 else 's'))
    return floor, lines


def layout(text, size, weight, colour, max_lines=2, lead_ratio=1.16):
    """Draw a phrase as one block, at the size and breaks the reel already uses.
    Returns the block image, its lines, where the image was cropped from, and the lead."""
    f = C.fnt(size, weight)
    lines = wrap(text, size, weight)
    # main 2026-12-18: no widows. A last line of one word that is under about 40 percent of the
    # first line's ink width pulls a word down from the line above, so the block ends on at least
    # two words. Only if the line above cannot give one up does the block stay as it was.
    if len(lines) > 1 and len(lines[-1].split()) == 1:
        first_w = f.getlength(lines[0])
        last_w = f.getlength(lines[-1])
        above = lines[-2].split()
        if first_w > 0 and last_w < 0.40 * first_w and len(above) > 2:
            moved = lines[-2].rstrip().rsplit(' ', 1)
            if len(moved) == 2 and f.getlength(moved[0]) <= COL - 10:
                lines = lines[:-2] + [moved[0], moved[1] + ' ' + lines[-1]]
    lead = int(size * lead_ratio)
    w = int(max(f.getlength(l) for l in lines)) + 8
    # the canvas has to hold the font's own ascent and descent, not the line pitch: a
    # Devanagari block is 1.67 x its size tall while the pitch is 1.06 x, so sizing the
    # canvas off the pitch sliced the bottom off every line (commas became dots, the
    # bottom of हामी and खाद्य went flat). pk 2026-12-17.
    asc, desc = f.getmetrics()
    h = 4 + lead * (len(lines) - 1) + asc + desc + 4
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((4, 4 + i * lead), line, font=f, fill=colour)
    box = img.getbbox()
    if box:
        img = img.crop(box)
    else:
        box = (0, 0, w, h)
    return img, lines, (box[0], box[1]), lead


def word_pieces(img, lines, size, weight, box, lead=None):
    """Cut a laid-out block into one image per drawn word, at the pixels it was drawn at.

    The block is laid out once, as one image, so the cut never changes the layout: same
    type, same size, same breaks, same position. The cut runs down a column that holds
    no ink in that word's own line, so no glyph is split, and the pieces put back at
    their own offsets rebuild the block exactly (tests/test_pipeline.py checks that).
    """
    f = C.fnt(size, weight)
    lead = int(lead if lead else size * 1.06)
    a = np.asarray(img)
    h, w = a.shape[:2]
    bx0, by0 = box
    pieces = []
    for i, line in enumerate(lines):
        mid = 4 + i * lead + lead / 2.0 - by0
        y0 = 0 if i == 0 else max(0, int(round(mid - lead / 2.0)))
        y1 = h if i == len(lines) - 1 else min(h, int(round(mid + lead / 2.0)))
        if y1 <= y0:
            y1 = min(h, y0 + 1)
        ink = (a[y0:y1, :, 3] > 0).any(axis=0)
        toks, spans, pos = line.split(), [], 0
        for tok in toks:
            k = line.index(tok, pos)
            spans.append((k, k + len(tok)))
            pos = k + len(tok)
        bounds = [0]
        for k, _ in spans[1:]:
            want = int(round(f.getlength(line[:k]))) + 4 - bx0
            want = min(max(want, 1), w - 1)
            lo, hi = max(1, want - 8), min(w - 1, want + 9)
            clear = [c for c in range(lo, hi) if not ink[c]]
            bounds.append(min(clear, key=lambda c: abs(c - want)) if clear else want)
        bounds.append(w)
        bounds = sorted(bounds)
        for j, tok in enumerate(toks):
            x0, x1 = bounds[j], bounds[j + 1]
            if x1 <= x0:
                continue
            pieces.append({'img': img.crop((x0, y0, x1, y1)), 'x': x0, 'y': y0,
                           'line': i, 'text': tok})
    return pieces


def reassemble(img, pieces):
    """The pieces put back where they were cut from: what the check compares."""
    out = Image.new('RGBA', img.size, (0, 0, 0, 0))
    for piece in pieces:
        out.paste(piece['img'], (piece['x'], piece['y']))
    return out


class Composer:
    def __init__(self, story, timeline):
        self.story = story
        self.tl = timeline
        self.L = C.Layout(timeline.band)
        self.band = timeline.band
        self.fps = timeline.fps
        self.layers = []
        self.drawn_log = []
        self.sizes = []          # (card in-time, font size, 'law' or 'body'), for the check
        self.boxes = []          # (name, x, y, w, h) of everything drawn, for the overlap check
        self.article = story.get('article') or {}
        self.duration = timeline.duration
        self.bg = None
        self.full_frame_cards = [c for c in story['cards'] if c.get('full_frame')]

    # ---- primitives -------------------------------------------------------
    def ground(self, t):
        """The ground for the frame at t: the band ground on a band card, nothing at
        all on a full-frame card (the scrim covers the whole frame instead, so the
        presenter is seen full-bleed with no edge at the band line)."""
        for card in self.full_frame_cards:
            if card['in'] - 1e-6 <= t <= card['out'] + 1e-6:
                return None
        return self.bg

    def add(self, img, x, y, tin, tout, mode='phrase', **kw):
        self.layers.append(Layer(img, x, y, tin, tout, mode=mode, **kw))

    def block(self, text, tier, y=None, weight='xb', colour=C.PAPER, max_lines=2,
              max_size=None, top_floor=None, min_size=None, centre_at=None):
        """A phrase laid out as one block: at most max_lines, centred in the band."""
        # main 2026-12-19: the size picker respects the band, not only the line count. A block
        # is capped at the number of lines the smallest allowed size can set inside the panel,
        # so a long clause steps down or stops instead of overflowing the band.
        floor_y = int(top_floor) if top_floor is not None else KICKER_Y + 70
        floor_size = int(min_size or FLOOR)
        room = self.band - floor_y - 24
        want_lines = int(max_lines)
        max_lines = max(1, min(want_lines, int(room / (floor_size * 1.16))))
        try:
            size, _ = fit_block(text, max_size or tier, max_lines, weight, min_size=min_size)
        except StoryError:
            # the panel cannot hold it even at the smallest size: lay it out as asked and let
            # the band guard below refuse it with the message that says why
            max_lines = want_lines
            size, _ = fit_block(text, max_size or tier, max_lines, weight, min_size=min_size)
        img, lines, box, lead = layout(text, size, weight, colour, max_lines)
        h = img.height
        # main 2026-12-19: the picker chooses the size by line count, and a line is taller than
        # 1.16 of its size, so a block that fits the line cap can still be taller than the band.
        # The size steps down until the drawn block fits; the text is never shortened.
        floor = int(min_size or FLOOR)
        while h > self.band - 12 - 24 and size > floor:
            size = max(floor, size - 2)
            img, lines, box, lead = layout(text, size, weight, colour, max_lines)
            h = img.height
        if h > self.band - floor_y - 40:
            # too tall to sit under the kicker: start below the channel mark instead, so
            # the mark stays on every card (pk, 2026-12-17). Only if it cannot fit even
            # there does the card give up the whole band.
            floor_y = MARK_CLEAR
        if h > self.band - floor_y - 40:
            floor_y = 12
        # main 2026-12-19: the block is centred in the space it actually has, so the panel
        # does not read as small type at the top of a big dark box.
        if y is not None:
            top = int(y)
        elif centre_at is not None:
            top = int(centre_at - h / 2)      # a drawn card keeps its type high
        else:
            top = int((self.band - h) / 2)    # centred in the band: the gap is split
        top = max(floor_y, min(top, self.band - h - 24))
        return img, top, size, lines, box, lead

    def block_top(self, text, tier, max_lines=2, weight='xb', min_size=None, top_floor=None):
        """Where the block for a line would sit, without drawing it: the kicker hangs off this.

        It runs the same placement as block(), so a kicker can never land on the type.
        """
        _img, top, _size, _lines, _box, _lead = self.block(text, tier, colour=C.PAPER,
                                                          max_lines=max_lines,
                                                          min_size=min_size,
                                                          top_floor=top_floor)
        return top

    def kicker(self, text, tin, tout, size=38, colour=C.DIM, above=None):
        # main 2026-12-18: the kicker is not pinned to y=250. It sits 48 px above the block it
        # belongs to, so it moves when the block moves; and a phrase card does not carry one.
        if not text:
            return
        # main 2026-12-19: the mark owns the top-left corner, so the kicker starts below it
        y = KICKER_Y if above is None else max(MARK_CLEAR, int(above) - 48)
        img = C.text_img([(text, size, 'b', colour, 0)], width=self.L.cx_w)
        self.boxes.append(('kicker', X, y, img.width, img.height, tin, tout))
        self.add(img, X, y, tin, tout, mode='rise', frames=motion.RISE_FRAMES,
                 curve='quint-out')

    def ghost_numeral(self, tin, tout):
        """The article number, 760 px of ink, 6% cream, bleeding off the corner and
        creeping 1.00 -> 1.08 across the reel."""
        text = self.article.get('ghost') or self.article.get('number')
        if not text:
            return
        f = C.fnt(GHOST, 'xb')
        asc, desc = f.getmetrics()
        img = Image.new('RGBA', (int(f.getlength(text)) + 40, asc + desc + 40), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((20, 20), text, font=f, fill=(243, 237, 227, 15))
        start = max(0.0, (tin / max(self.duration, 1e-6))) * 0.08
        end = max(0.0, (tout / max(self.duration, 1e-6))) * 0.08
        # pk 2026-12-18 via main ("this transpreanet 36 cant we move to the top section"): the ghost
        # numeral sits in the top section, bleeding off the top-right corner, instead of being cut in
        # half by the band edge at the bottom. Same size, same fill, same layer order (it is added
        # before the type, so it stays behind it). Right of the type column, clear of the channel mark
        # and of the kicker, and never over a drawing's slot, which owns the band under the type.
        x = C.WIDTH - img.width + int(img.width * 0.18)
        # place it by its INK, not by its image box: the numeral sits low inside its ascender space,
        # so the ink's top is what has to clear the frame edge. 20 percent of the ink above the top.
        ink = img.getbbox() or (0, 0, img.width, img.height)
        y = -(ink[1] + int((ink[3] - ink[1]) * 0.20))
        self.add(img, x, y, tin, tout, mode='cut', grow=(1.0 + start, 1.0 + end), bleed=True)

    def breathe(self, img, x, y, tin, tout, anchor=None, phase=None):
        """One continuous breath from tin to tout: the line is never a still frame."""
        layer = Layer(img, x, y, tin, tout, mode='breathe', frames=16, anchor=anchor,
                      phase=phase)
        self.layers.append(layer)
        return layer

    def add_words(self, img, lines, size, weight, top, box, times, start, end, card_in,
                  fallback_move, lead=None):
        """A line arrives as one block, not word by word.

        It rises 72 px from behind a clip on its bottom edge over 600 ms, quint-out,
        and is solid by 62.5% of the travel. No scale, no blur, and nothing moves after
        it lands. This is km-cloud's arrival, chosen by pk on 2026-12-17; it replaced
        the word-by-word entrance and the breathing hold that came before it.
        """
        self.layers.append(Layer(img, X, top, start, end, mode='rise',
                                 frames=motion.RISE_FRAMES, curve='quint-out'))
        return start

    def last_word_time(self, unit, start, card_in):
        """When the last word of a line has started arriving: the point a line's breath
        can begin, because before it the line is still building."""
        times = unit.get('words')
        if not times:
            return start
        return max([start] + [max(float(card_in), start, t)
                              for t in moves.word_entrances(times, self.fps)])

    def beat_words(self, beat, start, end, card_in, tier, colour=C.PAPER, weight='xb',
                   max_lines=2, fallback_move='rise_settle', next_start=None,
                   card_out=None, min_size=None, top_floor=None, centre_at=None):
        """A spoken beat: one block, one masked rise, then still.

        The block stays on screen until the next one is four frames into its own rise:
        it dims to 50% and drifts up 24 px the moment its own words are done, so the
        frame is never empty between two lines (pk, 2026-12-17: 35% read as empty on the
        dark ground, 50% is the floor)."""
        img, top, size, lines, box, lead = self.block(beat['text'], beat.get('size') or tier,
                                                     y=beat.get('y'), colour=colour,
                                                     weight=weight, max_lines=max_lines,
                                                     min_size=min_size, top_floor=top_floor,
                                                     centre_at=centre_at)
        self.sizes.append((card_in, size, 'law' if tier in (LAW, RED_SIZE) else 'body'))
        self.boxes.append(('type', X, top, img.width, img.height, start, end))
        # the line stays on screen through the pause after its own words: it dims to 50%
        # and holds, then lifts and fades out over the four frames before the next line
        # starts, so it is gone on the frame the next line lands and two lines of type are
        # never on the same anchor (pk, 2026-12-17)
        out_frames = 4.0 / self.fps
        if next_start is None:
            tout = end
        else:
            tout = next_start
        layer = Layer(img, X, top, start, tout, mode='rise',
                      frames=motion.RISE_FRAMES, curve='quint-out')
        if next_start is not None:
            words = beat.get('words') or []
            said = max([w['end'] for w in words] or [start + 1.2])
            layer.dim, layer.dim_from = 0.50, min(said, next_start - out_frames)
            layer.hold_to, layer.drift = next_start - out_frames, -24.0
        self.layers.append(layer)
        return start

    # ---- beats ------------------------------------------------------------
    def beats(self, card):
        return moves.beat_windows(card, self.fps)

    def _next_card_beat_start(self, card):
        """When the next card's first line starts, so this card's last line can hold
        through the gap between the two cards instead of leaving the frame empty."""
        cards = self.story['cards']
        i = cards.index(card)
        for nxt in cards[i + 1:]:
            beats = nxt.get('beats') or []
            if beats:
                # the next card's own line starts rising at the card's in, which can be
                # before its first beat: this card's last line must be gone by then, so
                # two blocks of type are never on the same anchor (pk, 2026-12-17)
                return min(float(nxt['in']), float(beats[0]['at']))
        return None

    def _band_is_full(self, beats):
        """True when a red block is tall enough to need the whole band."""
        for beat in beats:
            if beat.get('tone') != 'red':
                continue
            img, _, _, _, _, _ = self.block(beat['text'], RED_SIZE, max_lines=3)
            if img.height > self.band - (KICKER_Y + 70) - 40:
                return True
        return False

    def phrase(self, card):
        # main 2026-12-18: a phrase card carries no kicker. The line is the card.
        self.ghost_numeral(card['in'], card['out'])
        beats = self.beats(card)
        for i, (beat, start, end) in enumerate(beats):
            red = beat.get('tone') == 'red'
            tier = RED_SIZE if red else STORY
            colour = C.RED if red else C.PAPER
            self.beat_words(beat, start, end, card['in'], tier, colour=colour,
                            # a card with a drawing keeps two lines, so the object still owns
                            # the band under the type; a plain card may use three
                            max_lines=3 if (red or not card.get('drawn')) else 2,
                            fallback_move=beat.get('move')
                            or moves.entrance(card['type'], i),
                            next_start=(beats[i + 1][1] if i + 1 < len(beats)
                                        else self._next_card_beat_start(card)),
                            card_out=card['out'])

    def law(self, card):
        """The article itself: verbatim, one clause per beat, its source under it."""
        self.ghost_numeral(card['in'], card['out'])
        if not self._band_is_full(card.get('beats') or []):
            first = (card.get('beats') or [{}])[0]
            above = self.block_top(first.get('text', ''), LAW, LAW_MAX_LINES,
                                   min_size=STORY, top_floor=20) if first.get('text') else None
            # no room between the mark and a tall quote: the source line carries the article
            # a card split into two beats puts its second beat where the kicker sits, and the
            # source line names the article anyway
            if (above is not None and above >= MARK_CLEAR + 48
                    and len(card.get('beats') or []) == 1):
                self.kicker(card.get('kicker'), card['in'], card['out'], above=above)
        beats = self.beats(card)
        for i, (beat, start, end) in enumerate(beats):
            red = beat.get('tone') == 'red'
            colour = C.RED if red else C.PAPER
            self.beat_words(beat, start, end, card['in'], RED_SIZE if red else LAW,
                            colour=colour, max_lines=3 if red else LAW_MAX_LINES,
                            min_size=None if red else STORY,
                            top_floor=None if red else 20,
                            fallback_move=beat.get('move')
                            or ('clip_reveal' if i == 0 else 'rise_settle'),
                            next_start=(beats[i + 1][1] if i + 1 < len(beats)
                                        else self._next_card_beat_start(card)),
                            card_out=card['out'])
        source = card.get('source') or self.article.get('citation')
        # the source line only goes on when the type leaves room for it; the article is named
        # in the caption and the ghost numeral either way
        lowest = max([y + h for name, x, y, w, h, tin, tout in self.boxes
                      if name == 'type' and min(tout, card['out']) > max(tin, card['in'])]
                     or [0])
        src_y = None
        if source:
            src = C.text_img([(source, 24, 'b', C.FAINT, 0)], width=self.L.cx_w)
            src_y = self.band - 28 - src.height
            if lowest > src_y - 16:
                src_y = None          # no room: the caption carries the article instead
        if source and src_y is not None:
            self.boxes.append(('source', X, src_y, src.width, src.height,
                               card['in'], card['out']))
            layer = Layer(src, X, src_y, card['in'], card['out'],
                          mode='rise', frames=motion.RISE_FRAMES, curve='quint-out')
            self.layers.append(moves.apply(layer, 'source_fade'))

    def fee(self, card):
        """A number counting up, nothing around it."""
        self.ghost_numeral(card['in'], card['out'])
        self.kicker(card.get('kicker'), card['in'], card['out'])
        amount = card['amount']
        target = amount['value']
        frames = int(amount.get('frames', 20))
        images = []
        for i in range(frames + 1):
            value = int(round(target * i / float(frames)))
            text = amount.get('prefix', '') + self._nepali(value)
            images.append(self._big_text(text, 220))
        img = images[-1]
        x = X
        y = int(self.band * 0.44 - img.height / 2)
        layer = Layer(images[0], x, y, amount['at'], card['out'], mode='count', images=images)
        self.layers.append(layer)
        self.breathe(images[-1], x, y, amount['at'] + frames / float(self.fps), card['out'])
        note = card.get('note')
        if note:
            self.add(C.text_img([(note, 44, 'b', C.DIM, 0)], width=self.L.cx_w),
                     X, y + img.height + 24, amount['at'] + frames / float(self.fps),
                     card['out'], mode='phrase')

    @staticmethod
    def _nepali(n):
        digits = '०१२३४५६७८९'
        return ''.join(digits[int(c)] for c in str(int(n)))

    def _big_text(self, text, size):
        f = C.fnt(size, 'xb')
        asc, desc = f.getmetrics()
        img = Image.new('RGBA', (int(f.getlength(text)) + 20, asc + desc + 20), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((10, 10), text, font=f, fill=C.PAPER)
        return img

    def rule(self, card):
        """A line said plainly, then struck through in red as it lands."""
        self.ghost_numeral(card['in'], card['out'])
        self.kicker(card.get('kicker'), card['in'], card['out'])
        beat = (card.get('beats') or [{}])[0]
        text = beat.get('text', '')
        size, lines = fit_block(text, card.get('size') or 80, 2, weight='sb')
        img, lines, box, lead = layout(text, size, 'sb', (243, 237, 227, 153), 2, 1.16)
        w, h = img.size
        top = int(self.band * 0.44 - h / 2)
        start = beat['at'] - 3.0 / self.fps
        self.add_words(img, lines, size, 'sb', top, box, beat.get('words'), start,
                       card['out'], card['in'], 'rise_settle', lead)
        strike = Image.new('RGBA', (w, 8), (215, 20, 30, 255))
        layer = Layer(strike, X, top + h // 2 - 4, card['strike'], card['out'])
        self.layers.append(moves.apply(layer, 'strike_slam'))
        # the line holds from the moment it lands to the end of the card: it breathes
        # like every other line, before the strike and after it
        last = max(start, self.last_word_time(beat, start, card['in']))
        self.breathe(img, X, top, last + 4.0 / self.fps, card['out'])

    def struck(self, card):
        """The law's own list, each line struck out. A row is never shown empty."""
        self.ghost_numeral(card['in'], card['out'])
        red = C.red_bg(self.band)
        self.add(red, 0, 0, card['in'], card['out'], mode='cut', bleed=True)
        source = card.get('source')
        if source:
            self.add(C.text_img([(source, 30, 'b', (255, 244, 236, 230), 0)], width=self.L.cx_w),
                     X, KICKER_Y, card['in'], card['out'], mode='phrase', frames=10)
        y = int(self.band * 0.36)
        closing = card.get('closing')
        for i, row in enumerate(card['rows']):
            size, lines = fit_block(row['text'], 120, 1)
            if len(lines) > 1:
                raise StoryError('the struck row "%s" does not fit one line at 44 px or more '
                                 'in the 868 px column; shorten it or split it into two rows'
                                 % row['text'])
            img, lines, box, lead = layout(row['text'], size, 'xb', C.PAPER, 1)
            h = img.height
            start = row['at'] - 3.0 / self.fps
            self.add_words(img, lines, size, 'xb', y, box, row.get('words'), start,
                           card['out'], card['in'], 'struck_stack', lead)
            f = C.fnt(size, 'xb')
            width = int(f.getlength(lines[0]))
            strike = Image.new('RGBA', (max(8, width), 10), (243, 237, 227, 235))
            strike_layer = Layer(strike, X, y + int(h * 0.52), row['at'] + 4.0 / self.fps,
                                 card['out'])
            self.layers.append(moves.apply(strike_layer, 'strike_double'))
            # a row that is still on screen when the voice has not reached the next one
            # breathes, so the card is never a still frame
            row_end = (card['rows'][i + 1]['at'] - 4.0 / self.fps if i + 1 < len(card['rows'])
                       else (card['closing']['at'] - 3.0 / self.fps if closing
                             else card['out']))
            last = max(start, self.last_word_time(row, start, card['in']))
            self.breathe(img, X, y, last + 4.0 / self.fps, row_end)
            y += h + 30
        if closing:
            img, top, size, lines, box, lead = self.block(closing['text'], 72, y=y + 10,
                                                         max_lines=1)
            start = closing['at'] - 3.0 / self.fps
            self.add_words(img, lines, size, 'xb', top, box, closing.get('words'),
                           start, card['out'], card['in'], 'struck_stack', lead)

    def count(self, card):
        """The number the viewer acts on: counts up, then the line under it."""
        self.ghost_numeral(card['in'], card['out'])
        first = (card.get('beats') or [{}])[0]
        above = self.block_top(first.get('text', ''), NORMAL) if first.get('text') else None
        self.kicker(card.get('kicker'), card['in'], card['out'], above=above)
        for i, (beat, start, end) in enumerate(self.beats(card)):
            self.beat_words(beat, start, end, card['in'], NORMAL,
                            fallback_move=beat.get('move')
                            or moves.entrance(card['type'], i))
        num = card.get('number')
        if not num:
            return
        frames = int(num.get('frames', 12))
        size = int(num.get('size', 360))
        images = [self._big_text(self._nepali(int(round(num['value'] * i / float(frames)))),
                                 size) for i in range(frames + 1)]
        img = images[-1]
        ink = img.getbbox() or (0, 0, img.width, img.height)
        unit = num.get('unit')
        unit_size = int(num.get('unit_size', UNIT_SIZE))
        gap = max(24, int(round(size * 0.09)))
        unit_img = None
        if unit:
            uf = C.fnt(unit_size, 'xb')
            unit_img = C.text_img([(unit, unit_size, 'xb', C.RED, 0)],
                                  width=int(uf.getlength(unit)) + 16)
        # the number and its unit are one block: the visible ink of the pair is
        # centred on the frame, and the unit sits on the numeral's own baseline
        uink = unit_img.getbbox() if unit_img else None
        ink_w = ink[2] - ink[0] + (gap + uink[2] - uink[0] if unit_img else 0)
        x_ink = (C.WIDTH - ink_w) / 2.0
        x = int(round(x_ink - ink[0]))
        y = int(self.band - img.height - 70)
        self.layers.append(Layer(images[0], x, y, num['at'], card['out'], mode='count',
                                 images=images))
        self.breathe(images[-1], x, y, num['at'] + frames / float(self.fps), card['out'])
        if unit_img:
            ux = int(round(x_ink + (ink[2] - ink[0]) + gap - uink[0]))
            uy = y + ink[3] - uink[3]
            layer = Layer(unit_img, ux, uy, num['at'] + frames / float(self.fps),
                          card['out'])
            self.layers.append(moves.apply(layer, 'unit_slide'))

    def end(self, card):
        """The article, held for no more than a beat, with the mark small."""
        number = self.article.get('number')
        heading = self.article.get('heading')
        top = self.article.get('citation')
        y = int(self.band * 0.5) - 190
        if top:
            self.add(C.text_img([(top, 34, 'b', C.DIM, 0)], align='center', width=self.L.cx_w),
                     self.L.cx, y, card['in'], card['out'], mode='rise',
                     frames=motion.RISE_FRAMES, curve='quint-out')
        if number:
            nsize, nlines = fit_centred(number, 96, self.L.cx_w, max_lines=1)
            self.add(C.text_img([(ln, nsize, 'xb', C.PAPER, 0) for ln in nlines],
                                align='center', width=self.L.cx_w),
                     self.L.cx, y + 70, card['in'], card['out'], mode='rise',
                     frames=motion.RISE_FRAMES, curve='quint-out')
        if heading:
            size, lines = fit_centred(heading, 96, self.L.cx_w, max_lines=2)
            self.layers.append(Layer(C.text_img([(ln, size, 'xb', C.PAPER, 0) for ln in lines],
                                                align='center', width=self.L.cx_w),
                                     self.L.cx, y + 200, card['in'], card['out'],
                                     mode='rise', frames=motion.RISE_FRAMES,
                                     curve='quint-out'))


    def drawn(self, card, since=0):
        """The object this card's own line names, drawn stroke by stroke on its word.

        The frames come from pipeline/drawn.py as a reveal sequence; a motion.Layer with
        mode='count' steps one image per frame and holds the last, so the object draws
        itself and then stays for the rest of the card. Chosen by pipeline/drawn_objects.py,
        never here: no card['drawn'] means the card renders exactly as it did before.

        The slot is measured, not assumed. A card's type block is bottom-anchored by its own
        content, so a two-line beat can reach further down than a one-line one; the drawing
        therefore starts below the lowest ink this card actually drew, and if what is left is
        too short for the object it is scaled to fit, and refused outright when there is no
        room. A drawing never sits on a word.
        """
        spec = card.get('drawn')
        if not spec:
            return
        from . import drawn as drawn_mod
        images, w, h = drawn_mod.sequence(spec['kind'], scale=1.0, num=spec.get('num'))
        bottom = 0
        for layer in self.layers[since:]:
            if layer.bleed:
                continue
            box = layer.img.getbbox()
            if box:
                bottom = max(bottom, layer.y + box[3])
        floor = self.band - (96 if card.get('type') == 'law' else 24) - DRAWN_MARGIN
        top = max(int(self.band * 0.52), bottom + 22)
        avail = floor - top
        if avail < 70:
            self.drawn_log.append({'card': card.get('id'), 'kind': spec['kind'],
                                   'rule': 'no-room', 'ink_bottom': bottom})
            return
        # The object fills the slot it is given: the largest scale that keeps it inside both the
        # height left under the type and the widest a drawing should be on the card. Without this
        # a narrow drawing (a wheat spike, a pencil) lands at half the size of a wide one for no
        # reason but its own bounding box.
        max_w = DRAWN_WIDE_W if card.get('type') in ('count', 'fee') else DRAWN_MAX_W
        k = min(avail / float(h), max_w / float(w), DRAWN_MAX_H / float(h))
        # the floor: a small object grows to fill at least DRAWN_FLOOR of the column, but never past
        # the height the slot has - a shallow slot scales the object down rather than overlapping.
        floor_w = DRAWN_FLOOR * (self.L.right - X)
        if w * k < floor_w:
            k = min(floor_w / float(w), avail / float(h), DRAWN_MAX_H / float(h),
                    max_w / float(w))
        # A drawing that cannot reach a readable size is not drawn. The floor above grows an
        # object into the column, but a short slot caps it: on dhara 31 a coin came out 113 px
        # and a seal 89 px, and at card size a ring that small reads as a bullet, not as a
        # drawing (main 2026-12-18, the cold run). pk's rule is that a drawing must read at
        # phone size, so below this it is refused and the card stays type only.
        if w * k < DRAWN_READ_MIN * (self.L.right - X):
            self.drawn_log.append({'card': card.get('id'), 'kind': spec['kind'],
                                   'rule': 'too-small', 'ink_bottom': bottom,
                                   'w': int(round(w * k)), 'h': int(round(h * k))})
            return
        if abs(k - 1.0) > 0.01:
            nw, nh = max(1, int(round(w * k))), max(1, int(round(h * k)))
            images = [im.resize((nw, nh), Image.LANCZOS) for im in images]
            w, h = nw, nh
        # left-aligned with the type at x=80 (main 2026-12-18: pk sent the shield back centred -
        # "you moved this animation on the center". The card is a left margin with a right edge, and
        # everything on it hangs off that margin, the drawing included.)
        x = X
        self.layers.append(Layer(images[0], x, top, float(spec['at']), card['out'],
                                 mode='count', images=images))
        self.drawn_log.append({'card': card.get('id'), 'kind': spec['kind'], 'rule': 'ok',
                               'x': x, 'y': top, 'w': w, 'h': h, 'ink_bottom': bottom})


BUILDERS = {
    'phrase': Composer.phrase, 'law': Composer.law, 'fee': Composer.fee,
    'rule': Composer.rule, 'struck': Composer.struck, 'count': Composer.count,
    'end': Composer.end,
}


def overlaps(comp):
    """Every pair of drawn elements that share pixels, as (name_a, name_b).

    main 2026-12-19: the badge sat on top of the article label on the quote card. A check
    that reads the boxes the layout actually used catches that class of mistake once, for
    every card, instead of one pair at a time.
    """
    found = []
    boxes = [b for b in comp.boxes if b[2] is not None]
    for i in range(len(boxes)):
        name_a, ax, ay, aw, ah, ain, aout = boxes[i]
        for j in range(i + 1, len(boxes)):
            name_b, bx, by, bw, bh, bin_, bout = boxes[j]
            if min(aout, bout) <= max(ain, bin_):
                continue                      # never on screen together
            if ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
                found.append((name_a, name_b))
    return found


def mark_windows(story, quiet):
    """The stretches of the reel the badge is on screen: everything but the quote cards."""
    end = max((c.get('out') or 0.0) for c in story['cards']) + 2.0
    windows = []
    at = 0.0
    for tin, tout in sorted(quiet):
        if tin > at:
            windows.append((at, tin))
        at = max(at, tout)
    if at < end:
        windows.append((at, end))
    return windows


def build(story, timeline):
    """The whole reel as (background, layers, composer)."""
    comp = Composer(story, timeline)
    for card in story['cards']:
        comp.band = 1920 if card.get('full_frame') else timeline.band
        if card.get('full_frame'):
            comp.layers.append(Layer(C.scrim(card.get('scrim', 150)), 0, 0,
                                     card['in'], card['out'], mode='cut', bleed=True))
        before = len(comp.layers)
        BUILDERS[card['type']](comp, card)
        comp.drawn(card, since=before)
        band_check([l for l in comp.layers[before:] if not l.bleed], comp.band,
                   right=comp.L.right)
    comp.band = timeline.band
    # the mark is pinned: fixed pixels, drawn over the card, never part of the ground the
    # camera resamples. One layer for the whole reel, so it never blinks off in the gap
    # between two cards (pk, 2026-12-17).
    mark, mx, my = C.mark()
    # main 2026-12-19: the badge stays off the quote card. On that card the source line under
    # the quote names the article, so the badge would only repeat it, and the card needs the
    # room for the type.
    quiet = [(c['in'], c['out']) for c in story['cards'] if c.get('type') in QUOTE_TYPES]
    for tin, tout in mark_windows(story, quiet):
        comp.boxes.append(('mark', mx, my, mark.width, mark.height, tin, tout))
        comp.layers.append(Layer(mark, mx, my, tin, tout, mode='cut', bleed=True))
    comp.bg = background(story, timeline)
    return comp, comp.layers


def background(story, timeline):
    """The card ground for the whole reel: band-sized, or full-frame with a scrim
    when the story marks full-frame cards."""
    band = timeline.band
    return C.make_bg(band)
