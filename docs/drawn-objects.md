# Drawn objects — the vocabulary and the rules

The object layer that draws on a card, picked from the card's own words. Code:
`pipeline/drawn_objects.py` (the picker) and `pipeline/drawn.py` (the drawings). Runs inside
`pipeline/build_reel.py`, after the story has been read and timed, before `compose.build`, and writes
`out/<story>/drawn_log.json`.

## Objects and their triggers

Matched at the START of a word, so an inflection still hits (भोक -> भोकमरीमा, जोगाउ -> जोगाउनुपर्छ).

- sack — चामल, चावल, बोरा, गहुँ, अन्न, दाना
- bubble — भन्नु, भन्नुहोस्, भनिदिनु
- coin — रुपैयाँ, रुपैया, रु, पैसा, मूल्य, महसुल, दर, कमाइ, तलब, ऋण, खर्च
- plate — पस्क, थाल, भोजन, प्लेट, भात
- bowl — भोक, भोकमरी, भोकै, अनिकाल
- shield — जोगाउ, बचाउ, रक्षा, सुरक्षित
- seal — धारा, संविधान, कानुन, हक
- quake — भूकम्प, भुकम्प, कम्पन, भूस्खलन
- house — घर, भवन, डेरा

A card draws the first object in that order that its own line triggers.

## Rules

- one visual per card: a card whose type already draws a shape (`fee`, `count`, `struck`, `rule`) or that carries a
  sticker/clip/video/art/panel draws nothing
- the law card stays clean (pk's approved dhara 36 reel drew nothing on it) and so does the closing card
- the same object never appears on two cards in a row
- at most 6 drawn cards per reel (`MAX_PER_REEL`)
- a drawing needs an honest trigger in the card's own line; no trigger, no drawing
- every card gets a log row with the rule that decided it (`ok`, `law-card`, `has-visual`, `no-trigger`, `repeat`,
  `cap`, `close`)

## Timing and the slot

- each object lands on the word that carries it, from the word times the voice gave that beat
  (`beat['words'][i]['at']`); without word times it falls back to the beat's `at`, then the card's `in`
- the slot is measured per card, not fixed: the drawing starts below the lowest ink the card actually drew, is
  scaled down to fit what is left, and is refused (`no-room`) rather than drawn over a word

## Tie-breaks

- hunger + protection + a right (हक/अधिकार) in one line draws the shield, not the bowl
- a call to speak (भन्नु) outranks the subject it names

## Not in this vocabulary

- the brush (रङ, रंग, रङ्ग, लेप, पोत): drawn twice in the other repo, read as a pen nib and then as an arrow at real
  size, dropped 2026-12-18; a card about paint stays clean until a shape that reads is designed
