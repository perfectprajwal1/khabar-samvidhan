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

from . import cards as C
from . import moves
from .motion import Layer, band_check
from .story import StoryError

X, COL = 72, 868
KICKER_Y = 250
MARGIN = 88        # no line of type comes closer than this to the column's right edge
CAP = COL - MARGIN
HERO, NORMAL, SMALL, CITATION = 160, 105, 72, 84
UNIT_SIZE = 84
FLOOR = 44
GHOST = 760
FPS = 30


def wrap(text, size, weight='xb', width=COL - 10):
    return C.wrap(text, size, weight, width)


def fit_block(text, tier, max_lines=2, weight='xb', width=COL - 10):
    """The largest size at or under the tier that fits the column in max_lines and
    leaves the right margin. A line that would run to the column's edge steps the
    size down instead of breaking, so a phrase stays one phrase."""
    size = int(tier)
    while size > FLOOR - 2:
        lines = wrap(text, size, weight, width)
        if len(lines) <= max_lines:
            widest = max(C.fnt(size, weight).getlength(l) for l in lines)
            if widest <= CAP:
                return size, lines
        size -= 2
    lines = wrap(text, FLOOR, weight, width)
    widest = max(C.fnt(FLOOR, weight).getlength(l) for l in lines)
    if widest > CAP or len(lines) > max_lines:
        raise StoryError('"%s" cannot be set inside the %d px column with a %d px right '
                         'margin: at %d px it still needs %d px over %d line%s. Shorten it '
                         'or split it into two beats.'
                         % (text, COL, MARGIN, FLOOR, int(round(widest)),
                            len(lines), '' if len(lines) == 1 else 's'))
    return FLOOR, lines


class Composer:
    def __init__(self, story, timeline):
        self.story = story
        self.tl = timeline
        self.L = C.Layout(timeline.band)
        self.band = timeline.band
        self.fps = timeline.fps
        self.layers = []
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
              max_size=None):
        """A phrase laid out as one block: at most two lines, centred in the band."""
        size, lines = fit_block(text, max_size or tier, max_lines, weight)
        f = C.fnt(size, weight)
        asc, desc = f.getmetrics()
        lead = int(size * 1.06)
        widths = [f.getlength(l) for l in lines]
        w = int(max(widths)) + 8
        h = lead * len(lines) + 8
        img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            d.text((4, 4 + i * lead), line, font=f, fill=colour)
        box = img.getbbox()
        if box:
            img = img.crop(box)
            w, h = img.size
        top = int(self.band * 0.46 - h / 2) if y is None else int(y)
        top = max(KICKER_Y + 70, min(top, self.band - h - 40))
        return img, top, size

    def kicker(self, text, tin, tout, size=38, colour=C.DIM):
        if not text:
            return
        self.add(C.text_img([(text, size, 'b', colour, 0)], width=self.L.cx_w),
                 X, KICKER_Y, tin, tout, mode='phrase', frames=10)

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
        x = C.WIDTH - img.width + int(img.width * 0.18)
        y = self.band - int(img.height * 0.62)
        self.add(img, x, y, tin, tout, mode='cut', grow=(1.0 + start, 1.0 + end), bleed=True)

    # ---- beats ------------------------------------------------------------
    def beats(self, card):
        return moves.beat_windows(card, self.fps)

    def phrase(self, card):
        self.ghost_numeral(card['in'], card['out'])
        self.kicker(card.get('kicker'), card['in'], card['out'])
        for i, (beat, start, end) in enumerate(self.beats(card)):
            tier = HERO if len(beat['text'].split()) <= 3 else NORMAL
            colour = C.RED if beat.get('tone') == 'red' else C.PAPER
            img, top, size = self.block(beat['text'], beat.get('size') or tier,
                                        y=beat.get('y'), colour=colour)
            layer = Layer(img, X, top, start, end)
            self.layers.append(moves.apply(layer, beat.get('move')
                                           or moves.entrance(card['type'], i)))
            for t in moves.pulse_times(start, end, self.fps):
                pulse = Layer(img, X, top, t, min(end, t + 6.0 / self.fps))
                self.layers.append(moves.apply(pulse, 'word_pulse'))

    def law(self, card):
        """The article itself: verbatim, one clause per beat, its source under it."""
        self.ghost_numeral(card['in'], card['out'])
        self.kicker(card.get('kicker'), card['in'], card['out'])
        for i, (beat, start, end) in enumerate(self.beats(card)):
            colour = C.RED if beat.get('tone') == 'red' else C.PAPER
            img, top, size = self.block(beat['text'], beat.get('size') or CITATION,
                                        y=beat.get('y'), colour=colour, max_lines=2)
            layer = Layer(img, X, top, start, end)
            self.layers.append(moves.apply(layer, beat.get('move')
                                           or ('clip_reveal' if i == 0 else 'rise_settle')))
            for t in moves.pulse_times(start, end, self.fps):
                pulse = Layer(img, X, top, t, min(end, t + 6.0 / self.fps))
                self.layers.append(moves.apply(pulse, 'word_pulse'))
        source = card.get('source') or self.article.get('citation')
        if source:
            layer = Layer(C.text_img([(source, 30, 'b', C.FAINT, 0)], width=self.L.cx_w),
                          X, self.band - 76, card['in'], card['out'])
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
        for t in moves.pulse_times(amount['at'] + frames / float(self.fps), card['out'], self.fps):
            pulse = Layer(images[-1], x, y, t, min(card['out'], t + 6.0 / self.fps))
            self.layers.append(moves.apply(pulse, 'word_pulse'))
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
        f = C.fnt(size, 'sb')
        asc, desc = f.getmetrics()
        lead = int(size * 1.08)
        w = int(max(f.getlength(l) for l in lines)) + 8
        h = lead * len(lines) + 8
        img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            d.text((4, 4 + i * lead), line, font=f, fill=(243, 237, 227, 153))
        top = int(self.band * 0.44 - h / 2)
        self.add(img, X, top, beat['at'] - 3.0 / self.fps, card['out'], mode='phrase')
        strike = Image.new('RGBA', (w, 8), (215, 20, 30, 255))
        layer = Layer(strike, X, top + h // 2 - 4, card['strike'], card['out'])
        self.layers.append(moves.apply(layer, 'strike_slam'))
        # the line holds from the moment it lands to the end of the card: it breathes
        # like every other line, before the strike and after it
        for t in moves.pulse_times(beat['at'] - 3.0 / self.fps, card['out'], self.fps):
            pulse = Layer(img, X, top, t, min(card['out'], t + 10.0 / self.fps))
            self.layers.append(moves.apply(pulse, 'word_pulse'))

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
            f = C.fnt(size, 'xb')
            asc, desc = f.getmetrics()
            h = asc + desc
            img = Image.new('RGBA', (COL, h + 12), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((4, 6), lines[0], font=f, fill=C.PAPER)
            box = img.getbbox()
            if box:
                img = img.crop(box)
                h = img.height
            row_layer = Layer(img, X, y, row['at'] - 3.0 / self.fps, card['out'])
            self.layers.append(moves.apply(row_layer, 'struck_stack'))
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
            for t in moves.pulse_times(row_layer.tin, row_end, self.fps):
                pulse = Layer(img, X, y, t, min(row_end, t + 6.0 / self.fps))
                self.layers.append(moves.apply(pulse, 'word_pulse'))
            y += h + 30
        if closing:
            img, top, _ = self.block(closing['text'], 72, y=y + 10, max_lines=1)
            start = closing['at'] - 3.0 / self.fps
            layer = Layer(img, X, top, start, card['out'])
            self.layers.append(moves.apply(layer, 'struck_stack'))
            for t in moves.pulse_times(start, card['out'], self.fps):
                pulse = Layer(img, X, top, t, min(card['out'], t + 6.0 / self.fps))
                self.layers.append(moves.apply(pulse, 'word_pulse'))

    def count(self, card):
        """The number the viewer acts on: counts up, then the line under it."""
        self.ghost_numeral(card['in'], card['out'])
        self.kicker(card.get('kicker'), card['in'], card['out'])
        for i, (beat, start, end) in enumerate(self.beats(card)):
            img, top, _ = self.block(beat['text'], beat.get('size') or NORMAL,
                                     y=beat.get('y'))
            layer = Layer(img, X, top, start, end)
            self.layers.append(moves.apply(layer, beat.get('move')
                                           or moves.entrance(card['type'], i)))
            for t in moves.pulse_times(start, end, self.fps):
                pulse = Layer(img, X, top, t, min(end, t + 6.0 / self.fps))
                self.layers.append(moves.apply(pulse, 'word_pulse'))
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
        for t in moves.pulse_times(num['at'] + frames / float(self.fps), card['out'], self.fps):
            pulse = Layer(images[-1], x, y, t, min(card['out'], t + 6.0 / self.fps))
            self.layers.append(moves.apply(pulse, 'word_pulse'))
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
                     self.L.cx, y, card['in'], card['out'], mode='phrase')
        if number:
            self.add(C.text_img([(number, 96, 'xb', C.PAPER, 0)], align='center', width=self.L.cx_w),
                     self.L.cx, y + 70, card['in'], card['out'], mode='phrase')
        if heading:
            layer = Layer(C.text_img([(heading, 96, 'xb', C.PAPER, 0)], align='center',
                                     width=self.L.cx_w), self.L.cx, y + 200,
                          card['in'], card['out'])
            self.layers.append(moves.apply(layer, 'stamp_land'))
            for t in moves.pulse_times(card['in'] + 12.0 / self.fps, card['out'], self.fps):
                pulse = Layer(layer.img, self.L.cx, y + 200, t, min(card['out'], t + 6.0 / self.fps))
                self.layers.append(moves.apply(pulse, 'word_pulse'))


BUILDERS = {
    'phrase': Composer.phrase, 'law': Composer.law, 'fee': Composer.fee,
    'rule': Composer.rule, 'struck': Composer.struck, 'count': Composer.count,
    'end': Composer.end,
}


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
        if not card.get('full_frame'):
            # the mark is pinned: fixed pixels, drawn over the card, never part of the
            # ground the camera resamples
            mark, mx, my = C.mark()
            comp.layers.append(Layer(mark, mx, my, card['in'], card['out'], mode='cut',
                                     bleed=True))
        band_check([l for l in comp.layers[before:] if not l.bleed], comp.band,
                   right=comp.L.right)
    comp.band = timeline.band
    comp.bg = background(story, timeline)
    return comp, comp.layers


def background(story, timeline):
    """The card ground for the whole reel: band-sized, or full-frame with a scrim
    when the story marks full-frame cards."""
    band = timeline.band
    return C.make_bg(band)
