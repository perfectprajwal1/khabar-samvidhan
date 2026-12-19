# Which script rules the chain enforces, and which stay with a person

`docs/script-rules.md` is pk's own document, verbatim, in his Nepali. This file is the map
from his rules to the code, so a reviewer can see what is guaranteed and what is not.
`docs/script-rules.en.md` is an English reading copy of the same rules.

The check runs twice on every reel: when the script is written (`scripts/write_script.py`,
which repairs and retries) and again in `pipeline/build_reel.py` before a frame is drawn, so
a story that cannot pass does not build. The rules in `docs/script-rules.md` are his; nothing
in the code may loosen them.

Status is one of **enforced** (code refuses the reel), **partly** (code holds the shape, a
person holds the judgement), **review** (no code checks it; a person must).

## The main rule, and the three things the viewer must understand

| rule | status | where |
| --- | --- | --- |
| Never open on the right's name; open on the moment the right is needed | enforced | `script.problems()` code `opening`: the first card may not contain धारा, may not name the right (अधिकार, हक), may not be a line about the video, and must speak to the viewer (तिमी) or be a question |
| The first two seconds make the viewer recognise their own life | review | the four hook shapes are in the prompt, but nothing can test recall |
| By the end: what right, when it is needed, what I can do | partly | the card count and order hold (opening, quote, explain, steps, close); the meaning is review |

## क. The opening

| rule | status | where |
| --- | --- | --- |
| Four hook shapes (a task stopped, your own experience, something said to you, the question in your head) | partly | the shape is checked (second person or a question, no article number, no meta line); which of the four it is, and whether it lands, is review |
| The banned openers (धारा … थाहा छ?, आज हामी … कुरा गर्छौं, संविधानले … व्यवस्था गरेको छ) | enforced | `opening`: धारा, अधिकार/हक, and the meta phrases आज हामी / संविधानले / मौलिक हक / कुरा गर्छौं are refused in the first card |
| The editor's test: drop the other lines and hear the first alone | review | a person reads the first line before a reel ships |

## ख. The body: one incident

| rule | status | where |
| --- | --- | --- |
| One incident only, in three beats (where you are, who did what, the question in your head) | review | no code can tell a second incident from a second sentence |
| No second right, no second example | review | the quote check keeps one article; a second example in the narration is not detectable |

## ग. The article's own text

| rule | status | where |
| --- | --- | --- |
| The clause and sub-clause match the official text | enforced | `scripts/verify_articles.py` runs as step 0b of every run: every quote in `articles.json` must be an exact substring of the reviewed text of the Law Commission PDF, and its heading must be the printed heading. `script.problems()` code `quote` re-checks the three clauses held in `script.OFFICIAL` |
| No word, spelling or meaning changed | enforced | the same two checks; the quote card is never edited by the writer, the repairer or any retry path |
| A long clause: choose a shorter sub-clause rather than a faster voice | partly | there is no tempo or speed change anywhere in the pipeline, so the voice is never sped up; choosing the shorter sub-clause is a person's job and the article bank records it (`usable`, `verified`) |
| The धारा number on screen | enforced | the law card's kicker is drawn from the article's clause (`compose.kicker`) |
| The quoted text answers the question the line before it asked | review | the line before the quote is generated and checked for its shape, not for its fit to the clause |

## घ. The explain line

| rule | status | where |
| --- | --- | --- |
| The hardest word is tied to something visible, in the shape X भनेको … हो | enforced | `explain`: a card must follow the quote and must use भनेको or मतलब; every term in `script.HARD_WORDS` that the narration uses must be explained in that shape on that card |
| Never explain a hard word with another hard word | review | the model is told so; nothing checks the words of the explanation |

## ङ. The ending

| rule | status | where |
| --- | --- | --- |
| The last two lines put the right into the viewer's life, then ask a question | partly | the card before the close must be a finished statement (। or !) and the close must be a question; whether it is *their* life is review |
| "सहमत भए कमेन्ट गर" is removed | enforced | `close`: सहमत, मन पर्यो भने, ठिक छ भने are refused in the close |
| Never ask anyone to reveal their caste or a humiliation they suffered | enforced | `close`: जात, जाति, अपमान, होच्याइ, भोगेको are refused in the close |
| Ask nothing but the question (no like, share, follow, subscribe) | enforced | `close`: `script.NEVER_ASK` |

## च. Language

| rule | status | where |
| --- | --- | --- |
| The written→spoken table | enforced | `banned`: every pair in `script.BANNED` is refused outside the quote card, and the repairer swaps it for the spoken word in that line. `written`: the written verb forms (`गरिनेछ`, `हुनेछ`, `गरिएको`, `भएकोले`, …) are refused and are a stop, not a swap |
| Never swap a word whose legal meaning would change (नागरिक) | enforced for the words named | नागरिक is deliberately absent from `BANNED` and present in `HARD_WORDS`, so it must be explained instead of swapped. A new word of that kind is a review decision |
| Spoken fillers (नि, त, है, अनि) are not forced in | review | nothing checks them; forcing them in is not detectable, and the rule is "do not add them" |

## छ. The check itself

| rule | status | where |
| --- | --- | --- |
| Search the written words in every card except the quote card | enforced | `banned` and `written` skip `script.QUOTE_TYPES` |
| Mark the written phrases (गरिने व्यवस्था, प्रदान गरिनेछ, सम्बन्धमा, कार्यान्वयन गरिनेछ, …) | enforced | `written` covers the verb forms; the noun phrases arrive through `BANNED` (व्यवस्था, सम्बन्धमा, कार्यान्वयन, प्रदान …) |
| No mark is not proof the line is good; read it aloud | review | stated in `docs/script-rules.en.md` §8 and in this file |

## The chain's own additions, which his document does not cover

These are enforced too, and a reviewer should know they exist:

1. **One finished sentence per card** (`split`): a card may not end mid-sentence.
2. **Seven to ten spoken cards, 24 to 44 seconds of speech** (`count`, `duration`).
3. **The line before every quote** is generated, never written by the model: धारा <number in
   words>, हाम्रो संविधानमा यस्तो छ। (`lead`), and a split quote carries one opening mark on
   its first block and one closing mark on its last (`marks`).
4. **The steps card** ("अब के गर्ने?"): at most one card, at most three steps, each written
   as an instruction and each resting on words that are in the quoted article (`steps`). An
   article that names no action gets no card.
5. **The comment gate**: when `assets/gate.json` has `enabled: true`, the close must carry
   the gate word and the reel may ask for a comment once, on the last card (`close`).

## What the repairer may change

`pipeline/repair.py` runs before the build, at most two rounds. It may:

- swap a `BANNED` word for the spoken word the table names, in that line only;
- merge a card that ends mid-sentence into the card after it, without changing a word;
- merge the two shortest neighbours when there are more than ten cards;
- write the gate's one fixed sentence onto the close when the gate is on.

It may not touch the quote card (a quote that does not match is a STOP that goes to pk), and
it cannot write an opening, an explanation or a closing question: those need a model, and the
writer asks for exactly one of them once (`explain_retry`, `close_retry`) instead.

## Stories written before a rule

`script.EXEMPT` names the stories that shipped before a rule and the rule each is waived on:
`dhara31` (the reference cut, all rules), `dhara36` and `dhara37` (opening, close, lead,
marks), `dhara24` (close), `test-citation` (a test fixture). A new story cannot be added to
that table by the pipeline; it is a person's edit with a reason.
