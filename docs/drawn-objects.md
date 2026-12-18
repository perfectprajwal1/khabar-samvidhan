# Drawn objects — the vocabulary and the rules

The object layer that draws on a card, picked from the card's own words. Code:
`pipeline/drawn_objects.py` (the picker) and `pipeline/drawn.py` (the drawings). Runs inside
`pipeline/build_reel.py`, after the story is read and timed and before `compose.build`, and writes
`out/<story>/drawn_log.json`. A contact sheet at card size: `python3 -m pipeline.drawn_sheet`.

## Objects and their triggers (37)

Matched at the START of a word, so an inflection still hits (भोक -> भोकमरीमा, जोगाउ -> जोगाउनुपर्छ).
Priority order: a card draws the first object its line names, unless that is the object the card
before it drew, in which case it draws the next one its line names. No stem shorter than three
letters: a bare 'रु' matched रुख, and a bare 'कर' would match करोड.

1. **sack** — चामल, चावल, बोरा, दाना
2. **bubble** — भन्नु, भन्नुहोस्, भनिदिनु
3. **coin** — रुपैयाँ, रुपैया, पैसा, मूल्य, महसुल, दर, कमाइ, तलब, ऋण, खर्च, शुल्क
4. **plate** — पस्क, थाल, भोजन, प्लेट, भात
5. **bowl** — भोक, भोकमरी, भोकै, अनिकाल
6. **shield** — जोगाउ, बचाउ, रक्षा, सुरक्षित
7. **seal** — धारा, संविधान, कानुन, ऐन, हक
8. **quake** — भूकम्प, भुकम्प, कम्पन, भूस्खलन
9. **key** — चाबी, साँचो
10. **house** — घर, भवन, डेरा, जग्गा, जमिन, घडेरी
11. **gavel** — अदालत, न्याय, फैसला, मुद्दा, न्यायाधीश
12. **cuffs** — पक्राउ, हिरासत, अपराध, दोषी, अभियुक्त, प्रहरी
13. **bars** — जेल, कारागार, थुना, थुनुवा
14. **ballot** — चुनाव, निर्वाचन, मतदान, मतदाता, उम्मेदवार
15. **megaphone** — आन्दोलन, विरोध, नारा, माग, घोषणा, धर्ना
16. **idcard** — नागरिकता, नागरिक, परिचयपत्र
17. **gov** — सरकार, राज्य, मन्त्रालय, प्रदेश, वडा, स्थानीय तह, संसद
18. **envelope** — ज्याला, पारिश्रमिक, तलब, बोनस
19. **note** — बजेट, अनुदान, भत्ता, राजस्व, करदाता, सहुलियत, ऋणमोचन
20. **bolt** — बिजुली, विद्युत, करेन्ट, लोडसेडिङ
21. **bulb** — बत्ती, लाइट, ऊर्जा
22. **tap** — टुटी, धारो, नलको, पानीको धारा
23. **drop** — पानी, खानेपानी, मुहान, सिंचाइ
24. **wheat** — गहुँ, धान, बाली, किसान, मकै
25. **seedling** — बीउ, कृषि, रोपाइँ, खेती
26. **tree** — रुख, वन, जंगल, वृक्ष
27. **road** — सडक, बाटो, राजमार्ग, गोरेटो
28. **bus** — यातायात, यात्रु, बसपार्क, गाडी, सार्वजनिक सवारी
29. **bridge** — पुल, पुलेसो
30. **mountain** — हिमाल, पहाड, पर्वत, लेक
31. **cloud** — बादल, वर्षा, मौसम, हिउँ, असिना, खडेरी
32. **book** — किताब, पुस्तक, पाठ्यक्रम, पाठ्यपुस्तक, पुस्तकालय
33. **pencil** — पेन्सिल, कलम, साक्षर, लेख्न
34. **cross** — अस्पताल, स्वास्थ्य, उपचार, बिरामी, स्वास्थ्यकर्मी
35. **pill** — औषधि, ट्याब्लेट, भिटामिन
36. **syringe** — सुई, खोप, भ्याक्सिन
37. **bag** — स्कुल, विद्यालय, बच्चा, छात्र, भर्ना, शिक्षक
## Rules

- one visual per card: a card whose type already draws a shape (`fee`, `count`, `struck`, `rule`) or that
  carries a sticker/clip/video/art/panel draws nothing
- the law card stays clean (pk's approved dhara 36 reel drew nothing on it) and so does the closing card
- the same object never appears on two cards in a row; a card that names a second object draws that instead
- at most 6 drawn cards per reel (`MAX_PER_REEL`)
- a drawing needs an honest trigger in the card's own line; no trigger, no drawing
- a stem that starts a word it does not mean is excluded (`NOT`): घरायसी is a household, not a house
- every card gets a log row with the rule that decided it (`ok`, `law-card`, `has-visual`, `no-trigger`,
  `repeat`, `cap`, `close`)

## Timing and the slot

- each object lands on the word that carries it, from the word times the voice gave that beat
  (`beat['words'][i]['at']`); without word times it falls back to the beat's `at`, then the card's `in`
- the slot is measured per card: the drawing starts below the lowest ink the card actually drew, fills what
  is left up to 640 px wide, and is refused (`no-room`) rather than drawn over a word

## Tie-breaks, each one from a real line

- hunger + protection + a right (हक/अधिकार) draws the shield, not the bowl (dhara 36 card 5)
- a call to speak (भन्नु) outranks the subject it names (dhara 36 card 7)
- the key before the house ("घरको साँचो हरायो"), the mountain before the weather ("हिमालमा हिउँ पग्लियो")
- गहुँ belongs to the wheat spike, not the rice sack: a crop card is about the crop

## Redrawn after the sheet, because the redraw read

- **road**: two converging lines read as an open V; now a road across the frame with centre dashes.
- **tree**: a blob on a stick read as a lollipop; now a canopy with a trunk and roots.

## Dropped after looking at the contact sheet at card size

- **brush** (रङ, रंग, लेप): drawn twice, read as a pen nib and then as an arrow. Dropped.
- **plug**: a box on a cord read as a box. Dropped.
- **gradcap**: a diamond on a stem read as a kite. Dropped.
- **meter** (मिटर, युनिट, रिडिङ): a rounded box with a circle could be a meter, a socket or a card
  reader; power is already carried by bolt and bulb. Dropped on main's prune, 2026-12-18.
- **fence** (जग्गा, जमिन, घडेरी, सीमा, जग्गाधनी): drawn three ways — two rails and four posts (read the same
  as bars at card size), pointed pickets (read as arrows on a rail), plain post-and-rail (read as a
  tic-tac-toe grid beside the window). Dropped 2026-12-18; जग्गा and जमिन now fall back to the house, and a
  land card with neither word draws nothing.

## Not covered, on purpose

- people: no figures for women, men or children. A drawn person at card size is a stick figure or a
  caricature, and the reel does not caricature its subjects. `bag` covers children through school.
- English stories: every trigger is Nepali, so an English script draws nothing.

## Measured

- dhara 36 (the approved reel): 6 of 8 cards, the same six objects pk approved.
- four past news scripts (25 cards): 10 of 25, 40 percent. Before this pass it was 5 of 25.

## It is the default path, not a switch

main 2026-12-18, pk: "ok now wire it". `pipeline/build_reel.py` runs
`drawn_objects.assign()` on every story before `compose.build`, so a story that goes in
comes out drawn with no per-reel flag and no hand placement. Nothing turns it on; the
rules above decide card by card, and a card they have nothing for renders exactly as it
did before the layer existed - type only, no slot, no error.

What a miss leaves behind: `docs/drawn-misses.md`, one row per card the picker could not
draw, written by the build itself with the card's own line. That file is the worklist for
the library - a new object is added because a real story asked for one, and adding a
trigger is a change to `TRIGGERS` with a test, never a per-story special case.

The picker keys on the story's own Nepali words, not on the story's id: the trigger list
is matched at the start of a word against the card's line, so a story nobody has seen
before draws from the same vocabulary. Two things a new story can still hit: an English
script (no triggers match) and a subject the library has no object for yet. Both show up
as rows in the miss log rather than as a silent blank card.

## Two things the first cold run found (2026-12-18)

The layer was wired in and run on a story it had never seen, dhara 31. Two faults showed
up that dhara 36 could not show, because dhara 36 was the reel the library was built on:

- **The seal said ३६ on the धारा ३१ reel.** The numeral was baked into the drawing. An
  object that carries text now carries the story's own value: `drawn_objects.assign()`
  writes `card['drawn']['num']` from `article.ghost` (falling back to the digits of
  `article.number`), and `drawn.sequence('seal', num=...)` draws that. A seal built with no
  number keeps ३६, so an older dhara 36 build renders byte for byte as it did.
- **A drawing that cannot read is not drawn.** A card with three lines of type leaves a
  slot ~130 px tall, and the floor rule cannot grow an object into a column that is not
  there: the coin came out 113 px and the seal 89 px, which reads as a bullet beside the
  type. `compose.DRAWN_READ_MIN` refuses anything under 23 percent of the column (198 px)
  and logs the refusal as `too-small`. The card stays type only, which is the honest
  outcome; a slot that tight is a story problem, not a library problem.
