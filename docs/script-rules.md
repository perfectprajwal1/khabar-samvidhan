# The script rules

Who a reel is written for, and what that forbids. These are checked before a frame is drawn:
`pipeline/script.py` is the check, `pipeline/repair.py` is the repair, and both run inside
`pipeline/build_reel.check()`, so a story that cannot pass does not build.

pk, 2026-12-18, after reading धारा ३६: "i cant understand what it is telling", "we are teaching
exlaing to 6 class level people", "very basix way". Then, on the same day, after the rewrite:
"the script explains the clause" — it did not, and that became a rule too.

## The reader

**A class 6 student, about 12 years old.** Every line has to be something a 12 year old would
say out loud to a friend. That is the bar for every script on this channel, and it does not
move for a difficult article; a difficult article gets simpler words, not a smarter reader.

## The rules

**One idea per card.** No sentence is split across two cards, and no card ends mid-clause. A
card that starts a sentence finishes it.

**No legal or formal word outside the quote.** खाद्य, सम्बन्धी, नागरिक, अर्थात्, तथा, बमोजिम,
प्रत्येक, सुनिश्चित, मौलिक, प्रदान are refused in the narration; the everyday word takes its
place (खाना, मान्छे, मतलब, हरेक). The quote card is exempt: that card is the article, word for
word, and a machine may never edit it.

**Any unavoidable word is defined in the next line, in the simplest words there are.** The card
after the quote turns the article's hardest word into something a child can picture, in the
shape "X भनेको ...". For धारा ३७ that word is उपयुक्त, and the card says "उपयुक्त भनेको बस्न
लायक, नचुहिने, नछाउने घर हो". It describes the word with things a child can see and adds no
definition the article does not contain.

**The opening is a scene or a question, never the article number.** The first line is something
a child recognises; the article's number arrives once he is already listening.

**The complaint comes before the quote; the explanation comes after it.** The line that says
the situation is unfair is the reason the article matters, so it belongs in the story part.
The plain-language line is the explanation, so it belongs after the quote. धारा ३७'s first cut
had these the wrong way round and pk caught it.

**Seven or eight cards, about 30 seconds.** Fewer is better than padded. The check takes 7 to 8
spoken cards and 24 to 36 seconds of speech; the end card is not counted.

**The quote stays verbatim, and the plain-language line never promises more than the article
does.** धारा ३६(२) protects a citizen whose life is at risk from a lack of food; it is not a
promise that the state hands out food, and the line after it may not say that it is.

## What the check enforces, and what a person still reads

Machine-checked, in `pipeline/script.py`:

- a card that ends mid-sentence (`split`);
- a legal word in the narration (`banned`);
- an opening that names the article (`opening`);
- a quote with no explanation card after it (`explain`);
- the card count and the length of the speech (`count`, `duration`);
- the quote against the printed article, word for word (`quote`) — this one is a STOP, not a
  repair: a quote that does not match the article goes to pk.

Read by a person, and named here so nobody pretends a green check means they are done:

- one idea per card;
- whether a 12 year old would actually say the line out loud;
- whether the plain-language line is true to the article.

## The repair loop

Check, repair only the failing cards, check again, two rounds, then stop. `pipeline/repair.py`
has no model and invents no words:

- a card that ends mid-sentence is joined to the card after it, word for word;
- a legal word is swapped for the everyday word the rule names, in that line only;
- too many cards are cut down by merging the two shortest neighbours;
- a card the voice cannot fit is joined to the card before it (the timing repair), and the
  build re-aligns and checks again, twice.

The quote card and the end card are never merged into, and a banned-word swap never edits a card
that carries a clause of the article, even when a merge has moved that clause into a card that is
no longer typed `law`. Both of those were silent corruption paths found on 2026-12-18.

A script that still fails after two rounds does not build, and the run says which rule and which
card. The repairer cannot write a new sentence, so a failure that needs one is a person's job.

## Stories written before the rule

`EXEMPT` in `pipeline/script.py` names them, with the reason: `dhara31` (written 2026-12-16, the
reference cut) and `test-citation` (a three-card fixture). Anything not named there is checked.
