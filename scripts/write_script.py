#!/usr/bin/env python3
"""Write one reel's script, at the class 6 standard, from the article the queue picked.

    python3 scripts/write_script.py stories/dhara24 --article '{"number": "२४", ...}'
    python3 scripts/write_script.py stories/dhara24 --article-file art.json

What the model is allowed to do: write the everyday lines. What it is not allowed to do:
touch the quote. The law card is built here from `articles.json`, word for word, and the
model never sees it as something it can change.

Then the story is held to the rule in pipeline/script.py, and repaired by
pipeline/repair.py, two rounds, before this command returns success.

Free only: the Gemini API, with the key the repo already holds. No other model.
"""
import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import compose, repair, script as script_mod, story as story_mod  # noqa: E402

MODELS = ('gemini-3.5-flash-lite', 'gemini-3.5-flash', 'gemini-flash-latest')

PROMPT = """तपाईं नेपालको संविधानबारे छोटो भिडियोको स्क्रिप्ट लेख्नुहुन्छ।

पाठक कक्षा ६ को विद्यार्थी हो, करिब १२ वर्ष। हरेक वाक्य उसले साथीलाई मुखले भन्न सक्ने हुनुपर्छ।

लेख्ने नियम:
- एउटा कार्डमा एउटै कुरा। एउटा वाक्य कहिल्यै दुई कार्डमा नबाड्नुहोस्, र कुनै कार्ड वाक्य बीचमा नरोक्नुहोस्।
- कानुनी वा औपचारिक शब्द प्रयोग नगर्नुहोस्: खाद्य, सम्बन्धी, नागरिक, अर्थात्, तथा, बमोजिम, प्रत्येक, सुनिश्चित, मौलिक, प्रदान। त्यसको सट्टा खाना, मान्छे, मतलब, हरेक जस्ता सजिलो शब्द लेख्नुहोस्।
- पहिलो कार्ड सिधै हेर्ने मान्छेलाई सम्बोधन गर्नुपर्छ ("तिमी", "तिम्रो") वा प्रश्न हुनुपर्छ। धारा नम्बर, हकको नाम ("...को हक"), वा "आज हामी..." जस्तो वाक्य पहिलो कार्डमा कहिल्यै नलेख्नुहोस्।
- कसैलाई आफ्नो जात वा आफूले भोगेको अपमान खुलाउन नलगाऊ, र "सहमत भए कमेन्ट गर" जस्तो कुरा नलेख्नुहोस्।
- पहिलो कार्डमा "हाम्रो संविधानमा" भन्ने वाक्य पनि नलेख्नुहोस्: त्यो पनि धारा नम्बर सुनाएजस्तै हो।
- अन्तिम कार्ड प्रश्नले सकिनुपर्छ: "तिमीलाई यस्तो भयो भने के गर्छौ?" जस्तो, जसको जवाफ सुन्ने मान्छेले मनमा दिन सक्छ। "कमेन्ट गर्नुहोस्" वा "सहमत हुनुहुन्छ?" जस्तो कुरा नलेख्नुहोस्।
- अन्तिमभन्दा अघिल्लो कार्ड पूरा वाक्य (।) ले सकिनुपर्छ, र त्यसले हकलाई उसको आफ्नै दिनमा फर्काउँछ।
- ठ्याक्कै {write_cards} कार्ड लेख्नुहोस् - न बढी, न कम। रिलमा जम्मा {total_cards} बोलिने कार्ड हुन्छन्, र नियम ७ देखि १० हो। बाँकी तीन कार्ड हामी आफैं थप्छौं: धारा नम्बर भन्ने कार्ड, कानुनको उद्धरणको कार्ड, र "अब के गर्ने?" कार्ड। तपाईंले {write_cards} भन्दा फरक संख्यामा कार्ड लेख्नुभयो भने रिल नियमबाहिर जान्छ र बन्नै पाउँदैन।
- उद्धरणको कार्ड र त्यो भन्ने कार्ड (धारा नम्बर भन्ने कार्ड) दुई छुट्टै कार्ड हुन्, र ती कहिल्यै जोडिँदैनन्। ती दुवै आफ्नै कार्डमा रहन्छन्, त्यसैले ती दुई वाक्य तपाईं लेख्नु पर्दैन, र तिनलाई अरू कार्डसँग जोड्न पनि हुँदैन।
- सबै कार्ड मिलाएर ६० देखि ७२ शब्द। एउटा कार्डमा ६ देखि ८ शब्द, र ८ भन्दा बढी कहिल्यै नहोस्। सबै कार्ड बोल्दा २६ देखि ३६ सेकेन्ड हुनुपर्छ: २४ सेकेन्डभन्दा कम कहिल्यै होइन, र ४४ सेकेन्डभन्दा बढी कहिल्यै होइन। छोटो स्क्रिप्ट भनेको रिल नै बन्द हुनु हो।
- कानुनको उद्धरण तपाईंले लेख्नु पर्दैन, र "धारा चौबीस, हाम्रो संविधानमा यस्तो छ" भन्ने वाक्य पनि लेख्नु पर्दैन: ती दुई कार्ड हामी आफैं राख्छौं। धारा नम्बर कुनै कार्डमा नलेख्नुहोस्।
- उद्धरणपछिको पहिलो कार्ड अनिवार्य छ: त्यस धाराको सबैभन्दा कठिन शब्द कुन हो, त्यो नै भनेर अर्थ लेख्नुहोस्, यसरी: "उपयुक्त भनेको बस्न लायक घर हो।" शब्द नछोप्नुहोस्, र यो कार्ड कहिल्यै नछोड्नुहोस्।

विषय: धारा {number} — {heading}
यो किन साधारण मान्छेको दिनचर्यामा पर्छ: {why}

JSON मात्र फर्काउनुहोस्, अरू केही होइन:
{{"cards": ["पहिलो कार्डको वाक्य।", "दोस्रो कार्डको वाक्य।", "..."], "caption": "पोस्टको क्याप्सन, दुई वाक्यभन्दा बढी होइन"}}
"""


def ask(prompt, key):
    body = {'contents': [{'parts': [{'text': prompt}]}],
            'generationConfig': {'temperature': 0.8, 'responseMimeType': 'application/json'}}
    last = None
    for model in MODELS:
        url = ('https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent'
               % model)
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json',
                                              'x-goog-api-key': key})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                out = json.loads(r.read())
            text = out['candidates'][0]['content']['parts'][0]['text']
            parsed = json.loads(text)
            # main 2026-12-19 (GLM audit): every caller reads keys off an object, and a model
            # that answers with a list crashed one of them. A non-object is a failed model
            # here, so the next model is asked instead and no call site has to guard it.
            if not isinstance(parsed, dict):
                last = ('%s: answered with %s, not an object: %r'
                        % (model, type(parsed).__name__, str(parsed)[:120]))
                continue
            return parsed, model
        except urllib.error.HTTPError as exc:
            last = '%s: %s %s' % (model, exc.code, exc.read()[:200].decode('utf-8', 'replace'))
        except Exception as exc:            # noqa: BLE001 - any failure moves to the next model
            last = '%s: %s' % (model, str(exc)[:200])
    raise SystemExit('SCRIPT WRITER STOPPED: no Gemini model answered (%s)' % last)


WRITTEN_PROMPT = """तपाईं नेपालको संविधानको धारा {number} को रिल बनाउँदै हुनुहुन्छ। पाठक कक्षा ६ को विद्यार्थी हो, करिब १२ वर्ष।

यो लाइन लेखिएको नेपाली जस्तो छ, बोलिने भाषा जस्तो छैन:
"{line}"

यही कुरा बोल्दा भनिने शब्दमा फेरि लेख्नुहोस्। अर्थ उही रहोस्, वाक्य छोटो रहोस्।
यी शब्द प्रयोग नगर्नुहोस्: {banned}

JSON मात्र फर्काउनुहोस्:
{{"line": "<बोलिने लाइन>"}}
"""

EXPLAIN_PROMPT = """तपाईं नेपालको संविधानको धारा {number} पढाउँदै हुनुहुन्छ। पाठक कक्षा ६ को विद्यार्थी हो, करिब १२ वर्ष।

धाराको उद्धरण:
"{quote}"

यी शब्दहरू कक्षा ६ को विद्यार्थीलाई कठिन छन्: {words}

हरेक शब्दको अर्थ एउटै छोटो कार्डमा लेख्नुहोस्, यसरी (दुई शब्द भए दुवै एकै कार्डमा):
"उपयुक्त भनेको बस्न लायक घर हो।"
"भेदभाव भनेको जातको कारणले होच्याउनु हो।"

सोह्र शब्दभन्दा बढी नहोस्। कानुनी शब्द नचलाउनुहोस्। JSON मात्र फर्काउनुहोस्:
{{"line": "X भनेको ... हो।"}}
"""


CLOSE_PROMPT = """तपाईं नेपालको संविधानको धारा {number} बारे छोटो भिडियोको अन्तिम वाक्य लेख्दै हुनुहुन्छ।
पाठक कक्षा ६ को विद्यार्थी हो, करिब १२ वर्ष।

यसअघिको कार्ड: "{before}"

अब अन्तिम कार्ड लेख्नुहोस्: एउटा छोटो प्रश्न, जसले हेर्ने मान्छेलाई आफ्नै दिन सम्झाउँछ र जसको जवाफ उसले मनमा दिन सक्छ।
"तिमी" भन्नुहोस्। आठ शब्दभन्दा बढी नहोस्। "कमेन्ट" वा "सहमत" जस्तो कुरा नलेख्नुहोस्। प्रश्नचिन्ह (?) ले सकिनुपर्छ।
JSON मात्र फर्काउनुहोस्: {{"line": "तिम्रो ... के हो?"}}
"""


STEPS_PROMPT = """तपाईं नेपालको संविधानको धारा {number} बारे छोटो भिडियो बनाउँदै हुनुहुन्छ।
पाठक कक्षा ६ को विद्यार्थी हो, करिब १२ वर्ष।

धाराको उद्धरण:
"{quote}"

धाराले मान्छेलाई के गर्ने बाटो दिन्छ? पाठकले भोलि नै गर्न सक्ने काम मात्र लेख्नुहोस्: कुनै निकायमा जानु, निवेदन दिनु, माग गर्नु, उजुरी दिनु, वा धाराले भनेको कर्तव्य पालना गर्नु। बढीमा तीन छोटा कदम (आठ शब्दभन्दा कम प्रत्येक)।

हरेक कदम आदेशको रूपमा लेख्नुहोस्, अन्तिम शब्द "दिनु", "गर्नु", "जानु" जस्तो होस्।
धाराको कुरा दोहोर्याउनु कदम होइन: "काममा भेदभाव गर्न पाइँदैन" भन्ने कदम होइन, त्यो त धाराले भनेकै कुरा हो।
हरेक कदमसँगै धाराको त्यो वाक्यांश पनि लेख्नुहोस् जसमा त्यो कदम टेकेको छ ("from"), धाराकै शब्दमा, नबदली।

धाराले कुनै निकाय, उपाय वा गर्न सक्ने काम नभनेको भए कदम नलेख्नुहोस्: खाली सूची फर्काउनुहोस्। धाराले हक मात्र भनेको छ भने पनि खाली सूची नै हो।
आफ्नै सल्लाह, शुल्क, म्याद, फोन नम्बर वा आश्वासन कहिल्यै नथप्नुहोस्।

JSON मात्र फर्काउनुहोस्:
{{"steps": [{{"text": "कदम", "from": "धाराको वाक्यांश"}}]}}
"""


def ask_steps(article, key, ask_fn=None):
    """Up to three steps the article itself gives, each tied to the article's own words.

    pk via main 2026-12-19: the "अब के गर्ने?" card is the thing people save, and it may only
    state what the article provides. An article that names no remedy, office or right gets no
    card at all: nothing is invented, and no outcome is promised.
    """
    ask_fn = ask_fn or ask
    prompt = STEPS_PROMPT.format(number=article.get('clause') or article.get('number'),
                                 quote=article.get('quote'))
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('steps: no model answered (%s)' % str(exc)[:160])
        return []
    steps = []
    for item in (data or {}).get('steps') or []:
        text = str((item or {}).get('text') or '').strip()
        source = str((item or {}).get('from') or '').strip()
        if text and source and len(text.split()) <= 12:
            steps.append({'text': text, 'from': source})
    print('steps (%s): %d' % (model, len(steps)))
    return steps[:3]


OPENING_PROMPT = """तपाईं नेपालको संविधानको धारा {number} बारे छोटो भिडियोको पहिलो वाक्य लेख्दै हुनुहुन्छ।
पाठक कक्षा ६ को विद्यार्थी हो, करिब १२ वर्ष।

पहिलो वाक्यले हेर्ने मान्छेलाई आफ्नै जीवनको त्यो क्षण सम्झाउनुपर्छ, र "तिमी" भन्नुपर्छ।
धारा नम्बर, हकको नाम, वा "हाम्रो संविधानमा" भन्ने वाक्य कहिल्यै नलेख्नुहोस्।
एउटा छोटो वाक्य वा प्रश्न लेख्नुहोस्। दस शब्दभन्दा बढी नहोस्।
JSON मात्र फर्काउनुहोस्: {{"line": "तिमीलाई जात सोधेर काम दिएनन्?"}}
"""


def opening_retry(story, article, key, ask_fn=None):
    """One model request for the first line, when the opening breaks the rule.

    main 2026-12-19: the repairer cannot write an opening, so a script that opened on the
    article number stopped the run. This asks for that one line and replaces that one card,
    the same way close_retry does for the last line.
    """
    ask_fn = ask_fn or ask
    cards = story.get('cards') or []
    talk = [c for c in cards if c.get('type') != 'end' and script_mod.card_text(c)]
    if not talk:
        print('opening retry: there is no spoken card to rewrite')
        return False
    first = talk[0]
    prompt = OPENING_PROMPT.format(number=article.get('number'))
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('opening retry: no model answered (%s)' % str(exc)[:160])
        return False
    line = str((data or {}).get('line') or '').strip()
    refused = ('धारा', 'हाम्रो संविधानमा', 'अधिकार', 'हक')
    if (not line or any(b in line for b in refused) or len(line.split()) > 12
            or not ('तिमी' in line or line.rstrip().endswith('?'))):
        print('opening retry: the model did not return a usable first line: %r' % line[:80])
        return False
    first['beats'] = [{'text': line, 'at': float((first.get('beats') or [{}])[0].get('at') or 0.1)}]
    placeholder_times(cards)
    if story.get('sound') is not None:
        story['sound'] = {'hits': sound_hits(cards)}
    print('opening retry (%s): %s' % (model, line))
    return True


def close_retry(story, article, key, ask_fn=None):
    """One model request for the closing question, when the last line is not one.

    pk via main 2026-12-19: the close is two lines, the right back in the viewer's life and
    then a question worth answering. The repairer has no model, so a script whose last line is
    a statement would stop the run; this asks for that one line and replaces that one card.
    """
    ask_fn = ask_fn or ask
    cards = story.get('cards') or []
    talk = [c for c in cards if c.get('type') != 'end' and script_mod.card_text(c)]
    if len(talk) < 2:
        print('close retry: there are not two spoken cards to work with')
        return False
    last, before = talk[-1], talk[-2]
    prompt = CLOSE_PROMPT.format(number=article.get('number'),
                                 before=script_mod.card_text(before))
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('close retry: no model answered (%s)' % str(exc)[:160])
        return False
    line = str((data or {}).get('line') or '').strip()
    if not line.endswith('?') or len(line.split()) > 12 or 'कमेन्ट' in line:
        print('close retry: the model did not return a usable question: %r' % line[:80])
        return False
    last['beats'] = [{'text': line, 'at': float((last.get('beats') or [{}])[0].get('at') or 0.1)}]
    placeholder_times(cards)
    if story.get('sound') is not None:
        story['sound'] = {'hits': sound_hits(cards)}
    print('close retry (%s): %s' % (model, line))
    return True


def _nepali_punct(text):
    """The model sometimes ends a sentence with the ideographic full stop (U+3002) instead of
    the danda. main 2026-12-20: run 50561035964 wrote "पुलिसले पनि तिमीलाई पिट्न मिल्दैन。" on
    every line, the sentence rule did not see a full stop, and the repairer merged four cards
    trying to finish sentences that were already finished."""
    return str(text).replace('\u3002', '\u0964')


def write_story(story):
    """Write a loaded story back to its own file.

    story.load() resolves `voice` to a real path, so dumping that dict writes the resolved path
    into the file and the next load joins it twice (stories/dhara24/stories/dhara24/voice.ogg).
    That is how the second proof run died, after the explanation retry had already worked.
    repair._write is the writer that keeps the reference relative.
    """
    for card in story.get('cards') or []:
        for beat in (card.get('beats') or card.get('lines') or []):
            if isinstance(beat, dict) and 'text' in beat:
                beat['text'] = _nepali_punct(beat['text'])
    repair._write(story)


def explain_retry(story, article, key, ask_fn=None):
    """One model request for the one card the repairer cannot write.

    pk via main 2026-12-19: the repairer has no model, so a script that never explained the
    quote used to stop the run. This asks the model for that one line and nothing else. The
    quote is never touched: the only card this rewrites is the one straight after it.
    """
    ask_fn = ask_fn or ask
    cards = story.get('cards') or []
    law_at = next((i for i, c in enumerate(cards) if c.get('type') in ('law', 'quote')), None)
    if law_at is None or law_at + 1 >= len(cards):
        print('explain retry: there is no card after the quote to write into')
        return False
    slot = cards[law_at + 1]
    if slot.get('type') == 'end':
        print('explain retry: the card after the quote is the end card')
        return False
    words = script_mod.unexplained(story)
    # main 2026-12-19: the explain card must name a word the quoted article itself uses
    # (script.explained_from_quote), and this retry used to ask only for the words the
    # narration left unexplained. धारा २५ died here twice: the model explained a word of its
    # own, the check refused it, and nothing asked again. The quote's own hard words go into
    # the request now, and the answer has to contain one of them.
    quote = script_mod.bare(str(article.get('quote') or ''))
    from_quote = [w for w in script_mod.HARD_WORDS if w in quote]
    if not from_quote:
        from_quote = sorted({w for w in quote.split() if len(w) > 3}, key=len, reverse=True)[:3]
    wanted = list(dict.fromkeys(list(words) + from_quote))
    prompt = EXPLAIN_PROMPT.format(number=article.get('number'), heading=article.get('heading'),
                                   quote=article.get('quote'),
                                   words=', '.join(wanted) if wanted else 'सबैभन्दा कठिन शब्द')
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('explain retry: no model answered (%s)' % str(exc)[:160])
        return False
    if not isinstance(data, dict):
        # main 2026-12-19: a model that answers with a list used to crash the whole build
        # here. The retry is an extra card, never the price of the reel.
        print('explain retry: the model answered with %s, not an object: %r'
              % (type(data).__name__, str(data)[:80]))
        return False
    line = str(data.get('line') or '').strip()
    if 'भनेको' not in line or len(line.split()) > 16:
        print('explain retry: the model did not return a usable "X भनेको ..." line: %r' % line[:80])
        return False
    if words and not all(w in line for w in words):
        print('explain retry: the line leaves out %s: %r'
              % (', '.join(w for w in words if w not in line), line[:80]))
        return False
    if from_quote and not any(w in line for w in from_quote):
        print('explain retry: the line explains no word of the quoted article (%s): %r'
              % (', '.join(from_quote[:4]), line[:80]))
        return False
    slot['beats'] = [{'text': line, 'at': 0.1}]
    # the beat times are absolute, and this card's window is somewhere in the middle of the
    # reel: re-time the story so the new line sits inside its own card (the voice step
    # replaces these times with the aligner's).
    placeholder_times(cards)
    if story.get('sound') is not None:
        story['sound'] = {'hits': sound_hits(cards)}
    print('explain retry (%s): %s' % (model, line))
    return True


def written_retry(story, article, key, ask_fn=None):
    """One model request to rewrite the one card the style check called written Nepali.

    main 2026-12-21: धारा २७ stopped at the writer because card 1 used "छैनन्", a word the
    written-Nepali check refuses. The repairer cannot write a line, so the run stopped and the
    article was burned - the same shape as the explain retry before it, which is why this asks
    the model for that one line instead. The quote is never touched.
    """
    ask_fn = ask_fn or ask
    cards = story.get('cards') or []
    slot = None
    banned = []
    for card in cards:
        if card.get('type') in script_mod.QUOTE_TYPES:
            continue
        text = script_mod.card_text(card)
        hit = [w for w in script_mod.WRITTEN if script_mod._word(w).search(text)]
        if hit:
            slot, banned = card, hit
            break
    if slot is None:
        print('written retry: no card reads as written Nepali')
        return False
    line = script_mod.card_text(slot)
    prompt = WRITTEN_PROMPT.format(number=article.get('number'), line=line,
                                   banned=', '.join(banned))
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('written retry: no model answered (%s)' % str(exc)[:160])
        return False
    if not isinstance(data, dict):
        print('written retry: the model answered with %s, not an object: %r'
              % (type(data).__name__, str(data)[:80]))
        return False
    new = ' '.join(str(data.get('line') or '').split()).strip()
    if not new or len(new.split()) > 18:
        print('written retry: the model did not return a usable line: %r' % new[:80])
        return False
    still = [w for w in script_mod.WRITTEN if script_mod._word(w).search(new)]
    if still:
        print('written retry: the new line still reads as written Nepali (%s): %r'
              % (', '.join(still), new[:80]))
        return False
    slot['beats'] = [{'text': new, 'at': 0.1}]
    placeholder_times(cards)
    if story.get('sound') is not None:
        story['sound'] = {'hits': sound_hits(cards)}
    print('written retry (%s): %s' % (model, new))
    return True


SHORT_PROMPT = """तपाईं नेपालको संविधानबारे छोटो भिडियोको स्क्रिप्ट लेख्नुहुन्छ।

यो स्क्रिप्ट अहिले धेरै छोटो भयो: {have} कार्ड र {seconds} सेकेन्ड। रिल बन्न {need} कार्ड थप्नुपर्छ।

धारा {number} — {heading}
अहिलेका कार्डहरू:
{existing}

ठ्याक्कै {need} कार्ड लेख्नुहोस्, जुन माथिका कार्डपछि थपिन्छन्:
- हरेक कार्ड एउटा पूरा वाक्य हो, अन्त्यमा "।" अनिवार्य।
- हरेक कार्डमा ६ देखि ८ शब्द।
- कक्षा ६ को विद्यार्थीले साथीलाई मुखले भन्न सक्ने सजिलो नेपाली।
- माथिका कार्डमा भनिएको कुरा दोहोर्याउनु हुँदैन; त्यसलाई अगाडि बढाउनुहोस् - यो हकले उसको दिनमा के फरक पार्छ, एउटा सानो उदाहरण।
- धारा नम्बर, कानुनको उद्धरण, "कमेन्ट गर्नुहोस्", वा अन्तिम प्रश्न नलेख्नुहोस्: ती हामी आफैं राख्छौं।
- कानुनी शब्द नलेख्नुहोस् (खाद्य, सम्बन्धी, नागरिक, अर्थात्, तथा, बमोजिम, प्रत्येक, सुनिश्चित, मौलिक, प्रदान)।

JSON मात्र फर्काउनुहोस्: {{"cards": ["पहिलो वाक्य।", "दोस्रो वाक्य।"]}}
"""


def short_retry(story, article, key, ask_fn=None):
    """Add cards when the script is under the floor.

    main 2026-12-24, main's instruction: the writer has to reach the gate, not the other way
    round, and the deterministic repairer can only merge cards, never add one. So a script that
    comes back short gets one model request for the missing cards and nothing else.
    """
    ask_fn = ask_fn or ask
    cards = story.get('cards') or []
    talk = [c for c in cards if c.get('type') != 'end' and script_mod.card_text(c)]
    have = len(talk)
    seconds = script_mod.speech_seconds(story)
    lo, hi = script_mod.SPOKEN_CARDS
    need = max(lo - have, 0)
    if seconds < script_mod.SPEECH_SECONDS[0]:
        # measured on this writer: 6 to 8 words a card is about 2.6 s of speech once the card
        # gaps are counted, so that is what the shortfall is divided by
        extra = int((script_mod.SPEECH_SECONDS[0] - seconds) / 2.6) + 1
        need = max(need, min(extra, 5))
    if need <= 0:
        print('short retry: nothing to add (%d cards, %.1f s)' % (have, seconds))
        return False
    existing = '\n'.join('- %s' % script_mod.card_text(c) for c in talk)
    prompt = SHORT_PROMPT.format(have=have, seconds=round(seconds, 1), need=need,
                                 number=article.get('number'), heading=article.get('heading'),
                                 existing=existing)
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('short retry: no model answered (%s)' % str(exc)[:160])
        return False
    if not isinstance(data, dict):
        print('short retry: the model answered with %s, not an object' % type(data).__name__)
        return False
    lines = [str(x).strip() for x in (data.get('cards') or []) if str(x).strip()]
    lines = [l for l in lines if l.endswith('।') or l.endswith('?')][:need]
    if not lines:
        print('short retry: the model returned no usable cards')
        return False
    # insert before the last SPOKEN card: that card is the close, and the close has to stay
    # last (the gate checks it asks a question). Inserting before the end card put the new
    # lines after the question and broke the close.
    talk_at = [i for i, c in enumerate(cards)
               if c.get('type') != 'end' and script_mod.card_text(c)]
    at = talk_at[-1] if talk_at else len(cards)
    for line in lines:
        cards.insert(at, {'type': 'talk', 'beats': [{'text': line, 'at': 0.1}]})
        at += 1
    placeholder_times(cards)
    if story.get('sound') is not None:
        story['sound'] = {'hits': sound_hits(cards)}
    print('short retry (%s): added %d cards -> %d spoken'
          % (model, len(lines), len([c for c in cards
                                     if c.get('type') != 'end' and script_mod.card_text(c)])))
    return True


def placeholder_times(cards):
    """Rough times so the story file is valid before the voice exists. The aligner puts
    the real ones in from the audio; these are only the hint it starts from."""
    rate, gap, lead, tail = 0.40, 0.26, 0.13, 0.32
    cursor = 0.11 + lead
    for card in cards[:-1]:
        card['in'] = round(cursor - lead, 2)
        for i, beat in enumerate(card['beats']):
            beat['at'] = round(cursor, 2)
            cursor += len(beat['text'].split()) * rate + (gap if i < len(card['beats']) - 1 else 0)
        card['out'] = round(cursor + tail, 2)
        cursor = card['out'] + gap
    end = cards[-1]
    end['in'] = round(cards[-2]['out'] + 0.2, 2)
    end['out'] = round(end['in'] + 1.2, 2)


def quote_card_beats(text):
    """The quote as law-card beats, with the quotation marks on the outside only.

    main 2026-12-19: a quote split over two blocks is still one quotation. The opening mark
    goes on the first block, the closing mark on the last, and nothing marks the join: no
    ellipsis, no dash, because no word was left out.
    """
    parts = quote_beats(text)
    beats = []
    for i, part in enumerate(parts):
        line = part
        if i == 0:
            line = '"' + line
        if i == len(parts) - 1:
            line = line.rstrip() + '"'
        beats.append({'text': line, 'at': 1.0 + i})
    return beats


def quote_beats(text, fits=None):
    """The clause, set in one block when it fits the law card and in two when it does not.

    Article २४'s clause is 180 characters; at the law card's 44 px floor that is more than two
    lines in the 860 px column, so the build stopped. Splitting it into two blocks changes no
    word: the two joined with a space are the clause, which is what the quote check compares.
    The split is the space nearest the middle for which both halves fit.
    """
    text = ' '.join(str(text).split())
    if fits is None:
        def fits(t):
            try:
                compose.fit_block(t, compose.LAW, max_lines=2)
                return True
            except compose.StoryError:
                return False
    if fits(text):
        return [text]
    cuts = [i for i, ch in enumerate(text) if ch == ' ']
    cuts.sort(key=lambda i: abs(i - len(text) / 2.0))
    for cut in cuts:
        a, b = text[:cut].strip(), text[cut:].strip()
        if a and b and fits(a) and fits(b):
            return [a, b]
    return [text]


def sound_hits(cards):
    """One whoosh on every cut inside the reel, and the subdrop on the end card.

    They carry absolute times, so anything that re-times the cards has to re-make them: a
    whoosh left at an old time lands in the middle of a shot and the story does not load.
    """
    hits = [{'kind': 'whoosh', 'at': c['in'], 'gain': 0.22} for c in cards[1:-1]]
    hits.append({'kind': 'subdrop', 'at': cards[-1]['in'], 'gain': 0.4})
    return sorted(hits, key=lambda h: h['at'])


READABLE = 72          # below this a closing card reads small next to the cards before it


def closing_line(question, line, width=850, max_lines=3, floor=READABLE):
    """The closing card's text: the ask last, the question in front of it only if it fits.

    The size ladder is the renderer's own (pipeline.cards.wrap at the column width), so this
    decision and the card that gets drawn cannot disagree.
    """
    both = ('%s %s' % (str(question).strip(), line)).strip()
    size = 110
    while size >= floor:
        lines = compose.C.wrap(both, size, 'xb', width)
        if len(lines) <= max_lines:
            return both
        size -= 2
    return line


ROOM = 960 - 12 - 24        # the band, less the top and the bottom margin


def block_height(text):
    """How tall this text is as one law block, at the largest size that fits the band."""
    size = compose.LAW
    while size >= compose.STORY:
        img, _lines, _box, _lead = compose.layout(text, size, 'xb', compose.C.PAPER,
                                                  compose.LAW_MAX_LINES)
        if img.height <= ROOM:
            return img.height
        size -= 2
    return 10 ** 6


def quote_parts(text, max_cards=3):
    """The clause cut into as few whole-word parts as fit one card each.

    main 2026-12-19: धारा ४३ is 196 characters, does not fit one card at any readable size,
    and has no shorter sub-clause to choose. The clause is never shortened and never dropped,
    so it is set over more than one card, cut only at a space, and each part has to fit.
    """
    if block_height(text) <= ROOM:
        return [text]
    words = text.split()
    for n in range(2, max_cards + 1):
        step = len(words) / float(n)
        parts, at = [], 0
        for k in range(n - 1):
            nxt = min(len(words) - (n - 1 - k), max(at + 1, int(round(step * (k + 1)))))
            parts.append(' '.join(words[at:nxt]))
            at = nxt
        parts.append(' '.join(words[at:]))
        if all(part and block_height(part) <= ROOM for part in parts):
            return parts
    raise compose.StoryError(
        'the clause does not fit %d law cards: %s' % (max_cards, text[:60]))


def quote_cards(article):
    """The quotation as law cards: one when it fits, more when it does not.

    One quotation still: the opening mark on the first block of the first card, the closing
    mark on the last block of the last, and nothing at the join.
    """
    text = ' '.join(str(article['quote']).split())
    parts = quote_parts(text)
    cards = []
    for n, part in enumerate(parts):
        beat = {'text': part, 'at': 1.0}
        if n == 0:
            beat['text'] = '"' + beat['text']
        if n == len(parts) - 1:
            beat['text'] = beat['text'].rstrip() + '"'
        cards.append({'type': 'law', 'in': 0.0, 'out': 1.0, 'kicker': article['clause'],
                      'source': 'नेपालको संविधान · भाग ३ · %s' % article['clause'],
                      'beats': [beat]})
    return cards


def build_story(story_id, article, lines, caption, steps=None):
    # the quote goes straight before the card that explains its hardest word, because the
    # explanation belongs on the card after the quote; failing that, two from the end.
    law_index = next((i for i, text in enumerate(lines)
                      if 'भनेको' in text or 'मतलब' in text), max(1, len(lines) - 2))
    cards = []
    for i, text in enumerate(lines):
        cards.append({'type': 'phrase', 'in': 0.0, 'out': 1.0,
                      'beats': [{'text': text.strip(), 'at': 0.1}]})
    # pk via main 2026-12-19: before every quote the script says the article and the
    # constitution out loud, with the number in words. The model never writes this line: the
    # number has to be said, not written, and a model gets that wrong.
    lead = {'type': 'phrase', 'in': 0.0, 'out': 1.0,
            'beats': [{'text': script_mod.lead_line(article['number']), 'at': 0.1}]}
    quotes = quote_cards(article)
    cards.insert(law_index, lead)
    for n, quote in enumerate(quotes):
        cards.insert(law_index + 1 + n, quote)
    # pk via main 2026-12-19: the reel closes on a question that invites a comment and asks
    # for nothing else. The invitation is added here so every reel ends the same way.
    last_card = cards[-1]
    if last_card.get('type') != 'phrase' or not last_card.get('beats'):
        raise story_mod.StoryError(
            'the story has no spoken card to close on: the last card is %s. The closing line '
            'is written onto a spoken card and never onto the quote.'
            % (last_card.get('type') or 'untyped'))
    last = last_card['beats'][0]
    gate_on = script_mod.gate()
    if gate_on.get('enabled') and str(gate_on.get('line') or '').strip():
        # main 2026-12-19: the ask is the last thing on screen. The closing question stays in
        # front of it only if the whole line still sets at READABLE px inside the column; at
        # three lines the two sentences only fit at 56 px, half the size of every other card,
        # so the question goes and the ask gets the card to itself.
        last['text'] = closing_line(str(last['text']), str(gate_on['line']).strip())
    elif 'कमेन्ट' not in str(last['text']):
        last['text'] = str(last['text']).rstrip() + ' कमेन्ट गर्नुस।'
    if steps:
        # the card people save: what the article itself gives them to do
        beats = [{'text': 'अब के गर्ने?', 'at': 0.1, 'tone': 'red'}]
        beats += [{'text': step['text'], 'at': 1.0 + i} for i, step in enumerate(steps)]
        cards.insert(law_index + 1 + len(quotes), {'type': 'phrase', 'in': 0.0, 'out': 1.0,
                                     'steps': steps, 'beats': beats})
    cards.append({'type': 'end', 'in': 0.0, 'out': 1.0})
    # main 2026-12-19: when the quote fills the band there is no room for the source line on
    # the card, so the caption names the article instead
    cite = '%s, नेपालको संविधान।' % article['clause']
    caption = (str(caption).strip() + ' ' + cite).strip()
    placeholder_times(cards)
    return {
        'id': story_id,
        'title': '%s - %s' % (article['clause'].split('(')[0].strip(), article['heading']),
        'voice': 'voice.ogg',
        'voice_stale': 'no voice yet: scripts/voice.py has not run for this story',
        'fps': 30,
        'band': 960,
        'article': {'number': article['clause'].split('(')[0].strip(),
                    'ghost': article['number'],
                    'heading': article['heading'],
                    'citation': 'नेपालको संविधान · भाग ३ · %s' % article['clause'],
                    # the clause as the bank holds it, so the story's own check can compare the
                    # law card against the article without the three-clause table in script.py
                    'quote': article['quote']},
        'cards': cards,
        'caption': caption,
        'source_article': article['number'],
        'sound': {'hits': sound_hits(cards)},
    }


def writer_card_count(article, steps):
    """How many cards to ask the writer for, so the reel lands inside the script rule.

    main 2026-12-20, main's instruction: the writer is told the exact number up front. The reel
    is the writer's cards plus the announcement, the quote cards and the steps card, and the
    rule counts all of them, so the number the writer is given depends on the other three.
    """
    lo, hi = script_mod.SPOKEN_CARDS
    try:
        quotes = len(quote_cards(article))
    except Exception:                      # no quote on this article: assume the usual one
        quotes = 1
    fixed = 1 + quotes + (1 if steps else 0)
    # main 2026-12-24: the target used to be eight spoken cards, which is the bottom half of
    # the 7-10 rule, and one mid-sentence merge by the repairer dropped the reel under the
    # floor (article ३० came out at 4 cards and 20.4 s and never built). Aim at nine: the
    # middle of the range, with room for one merge without leaving it.
    want = 9 - fixed
    want = max(lo - fixed, min(hi - fixed, want))
    return max(2, want), max(2, want) + fixed


def main(argv=None):
    ap = argparse.ArgumentParser(description='Write one reel script at the class 6 standard.')
    ap.add_argument('story_dir')
    ap.add_argument('--article', help='the picked article, as JSON')
    ap.add_argument('--article-file', help='the same, from a file')
    args = ap.parse_args(argv)

    key = os.environ.get('GEMINI_API_KEY', '').strip()
    if not key:
        print('SCRIPT WRITER STOPPED: GEMINI_API_KEY is not set in this run.')
        return 1
    raw = args.article or (Path(args.article_file).read_text(encoding='utf-8')
                           if args.article_file else None)
    if not raw:
        print('SCRIPT WRITER STOPPED: no article given.')
        return 1
    article = json.loads(raw)

    approved = [str(x) for x in (article.get('approved') or []) if str(x).strip()]
    if approved:
        data, model = {'cards': approved, 'caption': article.get('caption') or ''}, \
            'approved by pk'
    else:
        # main 2026-12-19 (GLM audit): an entry with no "why" made this a KeyError, the
        # claim was released and the same article was picked again forever. Every field the
        # prompt needs has a fallback now.
        filled = dict(article)
        filled.setdefault('why', article.get('heading') or '')
        filled.setdefault('heading', '')
        filled.setdefault('number', '')
        # main 2026-12-20, main's instruction: the writer is told the card rule up front, as an
        # exact number it can obey, instead of the rule being discovered at step 7 after a join.
        # The steps card is asked for first so the count handed to the writer is the real one:
        # the reel is the writer's cards plus the announcement, the quote and the steps card.
        steps = article.get('steps')
        if steps is None:
            steps = ask_steps(article, key)
        want, total = writer_card_count(filled, steps)
        filled['write_cards'] = want
        filled['total_cards'] = total
        data, model = ask(PROMPT.format(**filled), key)
        print('the writer was asked for %d cards; with the three we add, the reel has %d '
              '(the rule takes %d to %d)'
              % (want, total, script_mod.SPOKEN_CARDS[0], script_mod.SPOKEN_CARDS[1]))
    lines = [str(x) for x in (data.get('cards') or []) if str(x).strip()]
    caption = str(data.get('caption') or '').strip()
    # main 2026-12-19 (GLM audit): with no cards the story is [lead, quote], and the closing
    # line was appended to the quote card's own first beat. The quote is never machine-edited,
    # so an empty answer is a stop here.
    if not lines:
        print('SCRIPT WRITER STOPPED: the model returned no cards (%s). Nothing is written: '
              'with no lines the closing line would land on the quote card.' % model)
        return 1
    print('written by %s: %d cards' % (model, len(lines)))

    story_dir = Path(args.story_dir)
    story_dir.mkdir(parents=True, exist_ok=True)
    if approved:
        steps = article.get('steps') or []
    story = build_story(story_dir.name, article, lines, caption, steps=steps)
    path = story_dir / 'story.json'
    path.write_text(json.dumps(story, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (story_dir / 'voice.ogg').write_bytes(b'')      # the voice step fills this
    print(script_mod.table(story_mod.load(path)))

    # a step that cannot be traced back to the article is dropped, never shipped
    loaded = story_mod.load(path)
    bad = [p for p in script_mod.problems(loaded) if p.code == 'steps']
    if bad:
        print('steps card left out: %s' % bad[0].message)
        story = build_story(story_dir.name, article, lines, caption, steps=[])
        path.write_text(json.dumps(story, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        loaded = story_mod.load(path)
    last_error = None
    for attempt in (1, 2, 3):
        try:
            repair.run(loaded, write=True)
            last_error = None
            break
        except story_mod.StoryError as exc:
            last_error = exc
            codes = {p.code for p in script_mod.problems(loaded)}
            fixed = False
            # one card at a time, and never the quote: the explanation line the repairer cannot
            # write, or the closing question when the last card is a statement
            if 'opening' in codes:
                fixed = opening_retry(loaded, article, key)
            elif 'explain' in codes and (script_mod.unexplained(loaded)
                                         or not script_mod.explained_from_quote(loaded)):
                fixed = explain_retry(loaded, article, key)
            elif 'count' in codes or 'duration' in codes:
                # main 2026-12-24: a short script had no retry at all, because the repairer
                # cannot invent a line. This asks the model for the missing cards.
                fixed = short_retry(loaded, article, key)
            elif 'written' in codes:
                fixed = written_retry(loaded, article, key)
            elif 'close' in codes:
                fixed = close_retry(loaded, article, key)
            if not fixed:
                break
            write_story(loaded)
            try:
                loaded = story_mod.load(path)
            except story_mod.StoryError as exc:
                # main 2026-12-20: the file the repairer wrote could not be read back, and that
                # error replaced the real one. Say both, and stop.
                print(last_error)
                print('and the repaired file could not be read back: %s' % exc)
                return 1
    if last_error is not None:
        print(last_error)
        return 1
    print(script_mod.table(story_mod.load(path)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
