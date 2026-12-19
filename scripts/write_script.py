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
- पहिलो कार्ड दृश्य वा प्रश्नबाट सुरु हुनुपर्छ, धारा नम्बरबाट होइन।
- जम्मा ७ वा ८ कार्ड, र सबै कार्ड मिलाएर ५५ देखि ६५ शब्द मात्र। एउटा कार्डमा ८ शब्दभन्दा बढी नहोस्। करिब ३० सेकेन्ड, र ३४ सेकेन्डभन्दा बढी कहिल्यै नहोस्।
- कानुनको उद्धरण तपाईंले लेख्नु पर्दैन, त्यो हामी आफैं राख्छौं।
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
            return json.loads(text), model
        except urllib.error.HTTPError as exc:
            last = '%s: %s %s' % (model, exc.code, exc.read()[:200].decode('utf-8', 'replace'))
        except Exception as exc:            # noqa: BLE001 - any failure moves to the next model
            last = '%s: %s' % (model, str(exc)[:200])
    raise SystemExit('SCRIPT WRITER STOPPED: no Gemini model answered (%s)' % last)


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


def write_story(story):
    """Write a loaded story back to its own file.

    story.load() resolves `voice` to a real path, so dumping that dict writes the resolved path
    into the file and the next load joins it twice (stories/dhara24/stories/dhara24/voice.ogg).
    That is how the second proof run died, after the explanation retry had already worked.
    repair._write is the writer that keeps the reference relative.
    """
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
    prompt = EXPLAIN_PROMPT.format(number=article.get('number'), heading=article.get('heading'),
                                   quote=article.get('quote'),
                                   words=', '.join(words) if words else 'सबैभन्दा कठिन शब्द')
    try:
        data, model = ask_fn(prompt, key)
    except SystemExit as exc:
        print('explain retry: no model answered (%s)' % str(exc)[:160])
        return False
    line = str((data or {}).get('line') or '').strip()
    if 'भनेको' not in line or len(line.split()) > 16:
        print('explain retry: the model did not return a usable "X भनेको ..." line: %r' % line[:80])
        return False
    if words and not all(w in line for w in words):
        print('explain retry: the line leaves out %s: %r'
              % (', '.join(w for w in words if w not in line), line[:80]))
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


def build_story(story_id, article, lines, caption):
    law_index = max(1, len(lines) - 2)          # two cards after it: what the word means, then the close
    cards = []
    for i, text in enumerate(lines):
        cards.append({'type': 'phrase', 'in': 0.0, 'out': 1.0,
                      'beats': [{'text': text.strip(), 'at': 0.1}]})
    quote = {'type': 'law', 'in': 0.0, 'out': 1.0, 'kicker': article['clause'],
             'source': 'नेपालको संविधान · भाग ३ · %s' % article['clause'],
             'beats': [{'text': 'संविधानको %s:' % article['clause'].split('(')[0].strip(), 'at': 0.1},
                       ] + [{'text': '"%s"' % part if i == 0 else part, 'at': 1.0 + i}
                            for i, part in enumerate(quote_beats(article['quote']))]}
    cards.insert(law_index, quote)
    cards.append({'type': 'end', 'in': 0.0, 'out': 1.0})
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
                    'citation': 'नेपालको संविधान · भाग ३ · %s' % article['clause']},
        'cards': cards,
        'caption': caption,
        'source_article': article['number'],
        'sound': {'hits': sound_hits(cards)},
    }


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

    out = ask(PROMPT.format(**article), key)
    data, model = out
    lines = [str(x) for x in (data.get('cards') or []) if str(x).strip()]
    caption = str(data.get('caption') or '').strip()
    print('written by %s: %d cards' % (model, len(lines)))

    story_dir = Path(args.story_dir)
    story_dir.mkdir(parents=True, exist_ok=True)
    story = build_story(story_dir.name, article, lines, caption)
    path = story_dir / 'story.json'
    path.write_text(json.dumps(story, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (story_dir / 'voice.ogg').write_bytes(b'')      # the voice step fills this
    print(script_mod.table(story_mod.load(path)))

    loaded = story_mod.load(path)
    try:
        repair.run(loaded, write=True)
    except story_mod.StoryError as exc:
        if 'hardest word' not in str(exc):
            print(exc)
            return 1
        # one card, never the quote, and a second request only for the words still missing
        for attempt in (1, 2):
            if not script_mod.unexplained(loaded):
                break
            if not explain_retry(loaded, article, key):
                break
            write_story(loaded)
            loaded = story_mod.load(path)
            try:
                repair.run(loaded, write=True)
                break
            except story_mod.StoryError as again:
                if attempt == 2 or 'hardest word' not in str(again):
                    print(again)
                    return 1
    print(script_mod.table(story_mod.load(path)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
