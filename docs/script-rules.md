# The script rules

Who a reel is written for, what that forbids, and what the machine can and cannot check.
`pipeline/script.py` is the check, `pipeline/repair.py` is the repair, and both run inside
`pipeline/build_reel.check()`, so a story that cannot pass does not build.

pk, 2026-12-19, from the spec he pasted: this is awareness content, not news, and it has to be
understandable in very basic language. The rules below are his, in order. Where a rule cannot be
checked by a machine, this file says so instead of pretending.

## The reader

**A class 6 student, about 12 years old.** Every line is something a 12 year old would say out
loud to a friend. A difficult article gets simpler words, never a smarter reader.

## 1. The opening

Never open by naming the right, and never open with the article number. Open on the moment the
right is needed, in the second person.

The shapes that work:

- a task that was stopped: "जात सोधेर काम दिएनन् भने?"
- your own experience: "पैसा तिर्यौ, सामान फुटेर आयो?"
- something said to you: "पढ्न पैसा चाहिन्छ भन्ने सुन्यौ?"
- the question in your head: "घर भत्काउनु अघि तिमीलाई सोध्नुपर्ने होइन?"

Refused: "धारा २४ मा के छ थाहा छ?", "आज हामी मौलिक हकको कुरा गर्छौं", "नेपालको संविधानले
विभिन्न अधिकार दिएको छ". They give nobody a reason to keep listening.

**The hook test.** Delete the other seven lines. If the first line alone makes the viewer recall
something from his own life, keep it; if not, the hook is wrong. A machine can hold the shape
(second person, a situation, no article number) but not the recall: **a person still reads the
first line before a reel ships**, and the check says so in its own message.

## 2. By the end, three things are clear

What right I have, when I need it, and what I can do then. A reel that leaves any of the three
out has not done its job, whatever else it gets right.

## 3. The body: one incident, carried forward

One incident only, in three beats: where you are and what you are doing; who did or said what;
the question in your head. For धारा २४:

> तिमी अरूसँगै खान बस्यौ। जात थाहा पाएपछि अलग बस्न भने। त्यो मिल्छ?

No second incident, no second right, no second example.

## 4. The line before the quote, and the quote

Before every quote the script says the article and the constitution out loud, in this exact
shape, with the number spoken and never written:

> धारा चौबीस, हाम्रो संविधानमा यस्तो छ।

Then the clause, and nothing else on that card. The line is generated, not written by the model,
and the check compares the card before the quote to it word for word.

The quote itself: verbatim, checked against the Nepal Law Commission's own text. No word, spelling or meaning is
ever changed. If the clause is too long for the card, **choose a shorter sub-clause that answers
the question the line before it asked**; the voice is never sped up to fit thirty seconds. The
article number is shown on screen.

## 5. The explain card

The hardest word, tied to something visible, in the shape "X भनेको ... हो":

- निःशुल्क भनेको पैसा तिर्नु नपर्ने हो।
- अनिवार्य भनेको गर्नैपर्ने हो।
- भेदभाव भनेको उस्तै अवस्थामा तिमीलाई चाहिँ फरक व्यवहार गर्नु हो।

Never explain a hard word with another hard word. Every hard word the script uses is explained
on that one card, and two explanations fit on the same card rather than adding a card.

## 6. The close: two lines

1. Put the right back into the viewer's life: "तिमीलाई जातकै कारण काममा छुट्याउन पाइँदैन।"
2. Ask a question worth answering: "यस्तो बेला तिमी कसरी साथ दिन सक्छौ?"

Remove "सहमत भए कमेन्ट गर्नु". Never ask anyone to reveal their caste or a humiliation they
suffered.

## 7. Language: the swap table

Use the everyday word before anything else:

| written | spoken |
| --- | --- |
| प्रत्येक | हरेक |
| तथा | र |
| अर्थात् | भन्नाले |
| सम्बन्धी | ...बारे |
| बमोजिम | ...अनुसार |
| प्रदान गर्नु | दिनु |
| प्राप्त गर्नु | पाउनु |
| सुनिश्चित गर्नु | पक्का गर्नु |
| अनिवार्य | गर्नैपर्ने |
| निःशुल्क | पैसा नलाग्ने |
| खाद्य | खाना |
| शिक्षा | पढाइ |
| आवास | बस्ने ठाउँ |
| उपयुक्त | सुहाउँदो |
| व्यक्ति | मान्छे |
| पेशा | काम |
| रोजगारी | काम पाउनु |
| पारिश्रमिक | काम गरेको पैसा |
| वञ्चित गर्नु | पाउन नदिनु |
| निषेध गर्नु | रोक्नु |
| उल्लङ्घन गर्नु | नियम तोड्नु |
| कार्यस्थल | काम गर्ने ठाउँ |
| भुक्तानी गर्नु | पैसा तिर्नु |
| क्षतिपूर्ति | नोक्सानको भरपाई |
| उल्लेख गर्नु | भन्नु |
| कार्यान्वयन गर्नु | लागू गर्नु |
| उक्त | त्यो |
| उपर्युक्त | माथि भनिएको |
| व्यवस्था गरिएको छ | ...भन्ने नियम छ |
| गर्न सकिनेछ | गर्न मिल्छ |
| गरिने छैन | गरिँदैन |
| गर्न पाइने छैन | गर्न पाइँदैन |

**The guard on this table: never swap a word whose legal meaning would change.** नागरिक is the
example. Turning it into मान्छे changes who the right covers, so नागरिक is not swapped; it is
explained on the explain card instead.

## 8. What the check can and cannot do

There is no reliable automatic test that separates spoken Nepali from written Nepali, and this
spec says so plainly. What `pipeline/script.py` does is the best first pass:

- it searches the narration (never the quote card) for the written words and the written verb
  forms, and refuses the card;
- it holds the shape of the opening, the close, the explain card and the card count;
- it checks the quote against the printed article, word for word.

**The final check is reading the line aloud.** A line a person stumbles on gets rewritten. The
automatic check is a first pass and never the last one; a person still reads every script before
it ships.

## 9. The steps card, "अब के गर्ने?"

One card, after the plain meaning, carrying up to three steps: the thing people save. A step
may only state an action the article itself provides - an office to go to, a remedy, a duty to
perform, an application to make. It is written as an instruction ("निवेदन दिनु"), not as a
statement.

Two things fail a step, and either one drops the card:

- a step whose words are not in the quoted article (the check compares the phrase the step
  rests on against the printed text);
- a step that only says the rule again. "काममा जातको आधारमा फरक व्यवहार गर्न पाइँदैन" is the
  article restated, not something the reader does, and it teaches nobody anything.

An article that names a right and no action gets no card at all. Nothing is invented: no fee,
no deadline, no office the text does not name, and no promise of an outcome.
