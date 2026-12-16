# -*- coding: utf-8 -*-
"""The card set: a story card in, a list of layers out.

Eight card types cover a Constitution reel. They are the shapes the approved reel
used, laid out for the top band instead of the whole frame:

    hook      the question, one word-group per line, the article chip stamped on
    lines     plain lines of story
    panel     a box that acts out a moment (a counter, a fee, a button)
    bubble    one short quoted line, in a dark speech box
    citation  the article itself, verbatim, with the source under it
    act       the law's own words, then a full-red frame of struck fee heads
    action    what the viewer can do, with the number they need
    end       the article and its subject, and the channel mark line

Each builder returns layers; `build()` collects them for the whole story and
refuses anything that would draw under the presenter.
"""
from PIL import Image, ImageDraw

from . import cards as C
from .motion import Layer, band_check

X, COL = 72, 868          # text column inside the band
KICKER_Y = 254
BODY_TOP = 318
FOOTER_Y = 884


class Composer:
    def __init__(self, story, timeline):
        self.story = story
        self.tl = timeline
        self.L = C.Layout(timeline.band)
        self.band = timeline.band
        self.layers = []
        self.article = story.get('article') or {}

    # ---- primitives -------------------------------------------------------
    def add(self, img, x, y, tin, tout, mode='fade', fade=7 / 30.0, anchor=None, bleed=False,
            punch=1.0, pdur=0.0, slide=(0, 0)):
        self.layers.append(Layer(img, x, y, tin, tout, mode=mode, fade=fade, anchor=anchor,
                                 bleed=bleed, punch=punch, pdur=pdur, slide=slide))

    def line(self, text, x, y, width, colour=C.PAPER, weight='xb', tin=0.0, tout=999.0,
             gap=0.040, size=None, reds=(), lead=None):
        """One line, laid out word by word, each word cropped to its own ink so the
        band check measures what is drawn rather than the font's empty box.

        With `size` the line is set at that size and only shrunk if it would run past
        `width`; without it the line is stretched to fill `width`, which is the look
        the full-frame reel used."""
        target = int(round(width))
        if size:
            size = int(size)
            while C.fnt(size, weight).getlength(text) > target and size > 10:
                size -= 1
        else:
            size = C.sizefor(text, target, weight)
        f = C.fnt(size, weight)
        asc, desc = f.getmetrics()
        space = f.getlength(' ')
        words = str(text).split()
        widths = [f.getlength(w) for w in words]
        total = sum(widths) + space * (len(words) - 1)
        cx = x + max(0, (target - total) / 2.0)
        for i, (word, w) in enumerate(zip(words, widths)):
            img = Image.new('RGBA', (int(w) + 30, asc + desc + 20), (0, 0, 0, 0))
            colour_here = C.RED if word in reds else colour
            ImageDraw.Draw(img).text((10, 10), word, font=f, fill=colour_here, anchor='la')
            box = img.getbbox()
            if box:
                img = img.crop(box)
                self.add(img, cx + box[0] - 0, y + box[1] - 0, tin + i * gap, tout, mode='word')
            cx += w + space
        return size, asc + desc

    def kicker(self, text, ts, tout, y=None, size=44):
        if not text:
            return
        self.add(C.text_img([(text, size, 'b', C.DIM, 0)], width=self.L.cx_w),
                 X, y if y is not None else KICKER_Y, ts, tout, fade=6 / 30.0)

    def footer(self, text, ts, tout, y=None, size=32, colour=C.FAINT, rule=True):
        """The source line under a citation, with a hair rule above it."""
        if not text:
            return
        y = FOOTER_Y if y is None else y
        if rule:
            rule_img = Image.new('RGBA', (self.L.cx_w, 3), (243, 237, 227, 40))
            self.add(rule_img, X, y - 16, ts, tout, fade=6 / 30.0)
        self.add(C.text_img([(text, size, 'b', colour, 0)], width=self.L.cx_w),
                 X, y, ts, tout, fade=8 / 30.0)

    def struck_row(self, text, y, h, ts, tout, width=None, box_at=None):
        """A fee head with a red X through it."""
        width = width or (self.L.panel_w - 8)
        row = Image.new('RGBA', (width, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(row)
        d.rounded_rectangle([0, 0, width - 1, h - 1], radius=24, fill=(26, 4, 8, 236))
        for a, b in [((56, h // 2 - 24), (96, h // 2 + 14)), ((56, h // 2 + 14), (96, h // 2 - 24))]:
            d.line([a, b], fill=C.PAPER, width=10)
        self.add(row, 80, y, box_at if box_at is not None else ts, tout, mode='pop')
        size = 66
        while C.fnt(size, 'xb').getlength(text) > width - 140 and size > 30:
            size -= 2
        txt = Image.new('RGBA', (width, h), (0, 0, 0, 0))
        ImageDraw.Draw(txt).text((136, h // 2), text, font=C.fnt(size, 'xb'), fill=C.PAPER, anchor='lm')
        self.add(txt, 80, y, ts, tout, mode='pop')

    # ---- card types -------------------------------------------------------
    def hook(self, card):
        y = int(card.get('y', BODY_TOP))
        size = 0
        last_y = y
        for line in card['lines']:
            size, height = self.line(
                line['text'], X, y, line.get('width', 1.0) * COL,
                colour=C.TONES[line.get('tone', 'paper')], tin=line['at'], tout=card['out'],
                gap=float(line.get('gap', 0.045)), reds=tuple(line.get('reds') or ()),
                size=line.get('size'))
            last_y = y
            y += int(size * float(line.get('lead', 1.10)))
        chip = card.get('chip')
        if chip:
            img = C.chip_fit(chip['text'], C.WIDTH - (X + COL * 0.64) - 10, angle=-8,
                             start=int(chip.get('size', 96)), glow=int(chip.get('glow', 44)))
            chip_x = chip.get('x')
            chip_x = (C.WIDTH - img.width - 14) if chip_x is None else int(chip_x)
            chip_y = chip.get('y')
            chip_y = (last_y + int(size * 0.62)) if chip_y is None else int(chip_y)
            self.add(img, chip_x, chip_y, chip['at'], card['out'], mode='stamp')

    def lines(self, card):
        y = int(card.get('y', BODY_TOP))
        for line in card['lines']:
            y_here = int(line.get('y', y))
            size, height = self.line(
                line['text'], X, y_here, line.get('width', 1.0) * COL,
                colour=C.TONES[line.get('tone', 'paper')], tin=line['at'], tout=card['out'],
                gap=float(line.get('gap', 0.045)), reds=tuple(line.get('reds') or ()),
                size=line.get('size'))
            y = y_here + int(size * float(line.get('lead', 1.10)))
        chip = card.get('chip')
        if chip:
            style = chip.get('style', 'red')
            glow = int(chip.get('glow', 34 if style == 'dark' else 44))
            kw = ({'bg': (26, 4, 8, 238), 'glow': glow, 'glowc': (0, 0, 0)} if style == 'dark'
                  else {'glow': glow})
            img = C.chip_rot(chip['text'], int(chip.get('size', 58)), float(chip.get('angle', -6)), **kw)
            self.add(img, int(chip.get('x', X)), int(chip.get('y', y + 24)), chip['at'],
                     card['out'], mode='stamp')

    def panel(self, card):
        self.kicker(card.get('kicker'), card['in'] + 0.05, card['out'])
        w = self.L.panel_w
        h = int(card.get('height', 420))
        y = int(card.get('y', self.L.panel_y))
        box = C.panel(w, h, r=34, fill=(255, 255, 255, 18), ring=(243, 237, 227, 54))
        d = ImageDraw.Draw(box)
        unit = card.get('unit') or ''
        title = card.get('title') or ''
        amount = card.get('amount') or ''
        button = card.get('button') or ''
        d.ellipse([46, 40, 154, 148], fill=C.RED)
        if unit:
            d.text((100, 94), unit, font=C.fnt(52, 'xb'), fill=C.PAPER, anchor='mm')
        tx = 182 if unit else 46
        d.text((tx, 40), title, font=C.fnt(66, 'xb'), fill=C.PAPER)
        if amount:
            d.text((tx, 132), amount, font=C.fnt(50, 'b'), fill=C.DIM)
        d.line([46, 200, w - 46, 200], fill=(243, 237, 227, 46), width=2)
        if button:
            d.rounded_rectangle([46, h - 132, w - 46, h - 40], radius=46, fill=C.RED)
            d.text((w / 2, h - 86), button, font=C.fnt(52, 'xb'), fill=C.PAPER, anchor='mm')
        self.add(box, self.L.panel_x, y, card.get('at', card['in'] + 0.4), card['out'], mode='pop')

    def bubble(self, card):
        self.kicker(card.get('kicker'), card['in'] + 0.2, card['out'])
        text = (card.get('lines') or [{}])[0].get('text', '')
        w = self.L.panel_w
        h = 150
        box = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(box)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=30, fill=(26, 4, 8, 225),
                            outline=(243, 237, 227, 60), width=2)
        d.rounded_rectangle([26, 34, 40, 116], radius=7, fill=C.RED)
        size = 74
        while C.fnt(size, 'xb').getlength(text) > w - 120 and size > 30:
            size -= 2
        d.text((76, h // 2), text, font=C.fnt(size, 'xb'), fill=C.PAPER, anchor='lm')
        self.add(box, self.L.panel_x, int(card.get('y', 420)), card['in'] + 0.1, card['out'], mode='pop')

    def citation(self, card):
        self.kicker(card.get('kicker'), card['in'], card['out'])
        y = int(card.get('y', BODY_TOP))
        for line in card['lines']:
            y_here = int(line.get('y', y))
            size, height = self.line(
                line['text'], X, y_here, line.get('width', 1.0) * COL,
                colour=C.TONES[line.get('tone', 'paper')], tin=line['at'], tout=card['out'],
                gap=float(line.get('gap', 0.045)), reds=tuple(line.get('reds') or ()),
                size=line.get('size'))
            y = y_here + int(size * float(line.get('lead', 1.05)))
        self.footer(card.get('source') or self.article.get('citation'), card['in'], card['out'])

    def act(self, card):
        self.kicker(card.get('kicker'), card['in'], card['out'])
        y = int(card.get('y', BODY_TOP))
        for line in card['lines']:
            y_here = int(line.get('y', y))
            size, height = self.line(
                line['text'], X, y_here, line.get('width', 1.0) * COL,
                colour=C.TONES[line.get('tone', 'paper')], tin=line['at'], tout=card['out'],
                gap=float(line.get('gap', 0.045)), reds=tuple(line.get('reds') or ()),
                size=line.get('size'))
            y = y_here + int(size * float(line.get('lead', 1.05)))

        flash = card.get('flash')
        if flash is None:
            return
        red = C.red_bg(self.band)
        self.add(red, 0, 0, flash['at'], card['out'], mode='hard', bleed=True)
        source = flash.get('source') or card.get('kicker')
        if source:
            self.add(C.text_img([(source, 32, 'b', (255, 244, 236, 230), 0)], width=self.L.cx_w),
                     X, 300, flash['at'], card['out'], mode='hard')
        heading = flash.get('heading')
        if heading:
            self.add(C.text_img([(heading, 58, 'xb', C.PAPER, 0)], width=self.L.cx_w),
                     X, 356, flash['at'], card['out'], fade=5 / 30.0)
        rows = flash.get('rows') or []
        y = int(flash.get('rows_y', 462))
        h = int(flash.get('row_height', 96))
        gap = int(flash.get('row_gap', 12))
        for row in rows:
            self.struck_row(row['text'], y, h, row['at'], card['out'],
                            box_at=flash.get('rows_at'))
            y += h + gap
        closing = flash.get('closing')
        if closing:
            self.add(C.text_img([(closing['text'], 42, 'xb', C.PAPER, 0)], width=self.L.cx_w),
                     X, y + 18, closing['at'], card['out'], mode='word')

    def action(self, card):
        wash_at = card.get('wash')
        if wash_at is not None:
            self.add(C.wash(self.band), 0, 0, wash_at, card['out'], fade=4 / 30.0, bleed=True)
        self.kicker(card.get('kicker'), card['in'] + 0.4, card['out'])
        y = int(card.get('y', BODY_TOP))
        for line in card['lines']:
            y_here = int(line.get('y', y))
            size, height = self.line(
                line['text'], X, y_here, line.get('width', 1.0) * COL,
                colour=C.TONES[line.get('tone', 'paper')], tin=line['at'], tout=card['out'],
                gap=float(line.get('gap', 0.045)), reds=tuple(line.get('reds') or ()),
                size=line.get('size'))
            y = y_here + int(size * float(line.get('lead', 1.05)))

        num = card.get('number')
        if num:
            f = C.fnt(int(num.get('size', 180)), 'xb')
            asc, desc = f.getmetrics()
            unit = num.get('unit') or ''
            uf = C.fnt(int(num.get('unit_size', 54)), 'xb')
            digits_w = f.getlength(num['text'])
            img = Image.new('RGBA', (int(digits_w + uf.getlength(unit) + 90), asc + desc + 20),
                            (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            baseline = asc + 10
            d.text((10, baseline), num['text'], font=f, fill=C.PAPER, anchor='ls')
            d.text((10 + digits_w + 28, baseline), unit, font=uf, fill=C.RED, anchor='ls')
            self.add(img, X, int(num.get('y', 620)), num['at'], card['out'], mode='pop',
                     anchor=(10, baseline))
        for i, cap in enumerate(card.get('captions') or []):
            self.add(C.text_img([(cap['text'], int(cap.get('size', 30)), 'b', C.FAINT, 0)],
                                width=int(cap.get('width', self.L.cx_w))),
                     int(cap.get('x', X)), int(cap.get('y', 872 + i * 40)), cap['at'],
                     card['out'], fade=6 / 30.0)

    def end(self, card):
        y = int(card.get('y', 356))
        top = self.article.get('citation')
        if top:
            self.add(C.text_img([(top, 40, 'b', C.DIM, 0)], align='center', width=self.L.cx_w),
                     self.L.cx, y, card['in'], card['out'], fade=8 / 30.0)
        number = self.article.get('number')
        if number:
            self.add(C.text_img([(number, 92, 'xb', C.PAPER, 0)], align='center', width=self.L.cx_w),
                     self.L.cx, y + 64, card['in'], card['out'], fade=8 / 30.0)
        heading = self.article.get('heading')
        if heading:
            self.add(C.text_img([(heading, 92, 'xb', C.PAPER, 0)], align='center', width=self.L.cx_w),
                     self.L.cx, y + 190, card['in'], card['out'], fade=8 / 30.0)
        label = card.get('label')
        if label:
            pill = C.pill(label, 46, bg=C.RED, fg=C.PAPER, ring=(255, 120, 120, 90))
            self.add(pill, int((C.WIDTH - pill.width) / 2), y + 330, card['in'], card['out'],
                     fade=8 / 30.0)


BUILDERS = {
    'hook': Composer.hook, 'lines': Composer.lines, 'panel': Composer.panel,
    'bubble': Composer.bubble, 'citation': Composer.citation, 'act': Composer.act,
    'action': Composer.action, 'end': Composer.end,
}


def build(story, timeline):
    """The whole reel as (background, layers)."""
    comp = Composer(story, timeline)
    for card in story['cards']:
        BUILDERS[card['type']](comp, card)
    band_check(comp.layers, timeline.band)
    return C.make_bg(timeline.band), comp.layers
