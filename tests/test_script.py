"""The class 6 script rule and its repairer: check, repair, check again.

Offline: no key, no network, no model. The repairer has no model by design, so what it
can do is written down in these tests as well as in docs/script-rules.md.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import repair, script  # noqa: E402

FIXTURE = ROOT / 'tests' / 'fixtures' / 'broken-script.json'
DHARA36 = ROOT / 'stories' / 'dhara36' / 'story.json'
DHARA31 = ROOT / 'stories' / 'dhara31' / 'story.json'


GATE_LINE = 'यो धारा र अब के गर्ने जान्न कमेन्टमा khabarminute लेख्नुस्।'


def card(kind, texts, start=0.0, out=3.0):
    return {'type': kind, 'in': start, 'out': out,
            'beats': [{'text': t, 'at': start + 0.2} for t in texts]}


def story(cards, sid='t'):
    return {'id': sid, 'cards': cards}


def seven():
    """Seven spoken cards and an end card: inside the rule on count, and shaped the way the
    2026-12-19 spec asks: the first line speaks to the viewer, the last one asks a question."""
    cards = [card('phrase', ['तिमी यहाँ आयौ।'], i * 4.0, i * 4.0 + 3.5) for i in range(7)]
    cards[0] = card('phrase', ['तिमी काममा गयौ, काम दिएनन्?'], 0.0, 3.5)
    # main 2026-12-19: the gate is on, so a valid close carries the ask and the word
    cards[-1] = card('phrase', ['यस्तो बेला तिमी के गर्छौ? %s' % GATE_LINE], 24.0, 27.5)
    cards.append({'type': 'end', 'in': 28.0, 'out': 29.0})
    return cards


# ---- the check ------------------------------------------------------------

def test_the_approved_dhara36_script_passes():
    loaded = json.loads(DHARA36.read_text(encoding='utf-8'))
    assert script.problems(loaded) == []
    assert 7 <= len(script.spoken(loaded)) <= 8


def test_a_card_that_ends_mid_sentence_fails():
    cards = seven()
    cards[2]['beats'][-1]['text'] = 'अनि उसले'
    found = script.problems(story(cards))
    assert [p.code for p in found] == ['split']
    assert 'card 3 ends mid-sentence' in found[0].message


def test_a_legal_word_outside_the_quote_fails():
    cards = seven()
    cards[1]['beats'][-1]['text'] = 'पढाइ तथा स्वास्थ्य दुवै चाहिन्छ।'
    found = script.problems(story(cards))
    assert [p.code for p in found] == ['banned'], [p.code for p in found]
    assert 'तथा' in found[0].message and 'र' in found[0].message


def _with_quote(cards):
    """The lead line, the quote as one block, and the explanation after it."""
    cards[3] = card('phrase', ['धारा छत्तिस, हाम्रो संविधानमा यस्तो छ।'], 12.0, 13.5)
    cards[4] = card('law', ['"प्रत्येक नागरिकलाई खाद्य सम्बन्धी हक हुनेछ।"'], 13.5, 16.0)
    cards[4]['kicker'] = 'धारा ३६(१)'
    cards[5] = card('phrase', ['हक भनेको तिमीले पाउनैपर्ने कुरा हो।'], 16.0, 19.0)
    return cards


def test_the_same_words_inside_the_quote_card_pass():
    cards = _with_quote(seven())
    story_ = story(cards)
    story_['source_article'] = '३६'
    assert script.problems(story_) == []


def test_a_quote_with_nothing_explaining_it_fails():
    cards = _with_quote(seven())
    cards[5] = card('phrase', ['यो कुरा सबैले जान्नुपर्छ।'], 16.0, 19.0)
    story_ = story(cards)
    story_['source_article'] = '३६'
    found = script.problems(story_)
    assert [p.code for p in found] == ['explain']


def test_an_opening_that_names_the_article_fails():
    cards = seven()
    cards[0]['beats'][-1]['text'] = 'धारा ३६ ले के भन्छ?'
    found = script.problems(story(cards))
    assert [p.code for p in found] == ['opening']


def test_too_many_cards_fail():
    cards = [card('phrase', ['तिमी यहाँ आयौ।'], i * 3.0, i * 3.0 + 2.5) for i in range(11)]
    cards[0] = card('phrase', ['तिमी काममा गयौ, काम दिएनन्?'], 0.0, 2.5)
    cards[-1] = card('phrase', ['यस्तो बेला तिमी के गर्छौ? %s' % GATE_LINE], 30.0, 32.5)
    cards.append({'type': 'end', 'in': 33.0, 'out': 34.0})
    found = script.problems(story(cards))
    assert [p.code for p in found] == ['count'], [p.code for p in found]


def test_a_script_that_is_too_short_fails():
    cards = seven()
    for i, c in enumerate(cards[:-1]):
        c['in'], c['out'] = i * 2.0, i * 2.0 + 1.8
    cards[-1]['in'], cards[-1]['out'] = 14.0, 15.0
    found = script.problems(story(cards))
    assert [p.code for p in found] == ['duration']


def test_a_legacy_story_is_exempt_and_says_why():
    # the waiver is the story's own legacy flag now, not its id
    assert script.exempt_reason({'id': 'dhara31', 'legacy': True})
    assert script.exempt_reason({'id': 'dhara31'}) is None
    assert script.exempt_reason({'id': 'a-new-story'}) is None
    loaded = json.loads(DHARA31.read_text(encoding='utf-8'))
    assert script.problems(loaded) == []


# ---- the repairer ---------------------------------------------------------

def test_the_repairer_makes_the_sentence_whole_and_leaves_the_quote_alone():
    loaded = json.loads(FIXTURE.read_text(encoding='utf-8'))
    before = [script.card_text(c) for c in loaded['cards']]
    quote_before = [c for c in loaded['cards'] if c['type'] == 'law']
    # the fixture's card after the quote says "अर्थात्", which the swap turns into "मतलब".
    # The card also defines a word the quote itself uses, so the explain rule is satisfied
    # from the start (main 2026-12-19: the explanation has to name a word of the article).
    codes = [p.code for p in script.problems(loaded)]
    for code in ('split', 'banned'):
        assert code in codes, codes

    changed = repair.run(loaded, write=False, log=None)
    after = [script.card_text(c) for c in changed['cards']]

    # the fixture was written before the 2026-12-19 opening and close rules, so those two are
    # the only things left; the rules this test is about are all repaired
    assert [p.code for p in script.problems(changed)] in ([], ['opening', 'close'],
                                                          ['close', 'opening'],
                                                          ['opening'], ['close'])
    # the fragment is now the start of the card after it, word for word
    assert after[0] == 'घरको चामल सकियो, अनि तिमीले ऋण गर्नुपर्यो।'
    assert before[0] + ' ' + before[1] == after[0]
    # the legal words are the everyday ones, and nothing else in the line moved
    assert 'हरेक मान्छेलाई खाना चाहिन्छ।' in after
    assert 'मतलब नागरिक भनेको देशको मान्छे हो।' in after
    # the quote card is the same object, field for field
    assert [c for c in changed['cards'] if c['type'] == 'law'] == quote_before


def test_a_quote_that_does_not_match_the_article_stops_the_run():
    loaded = json.loads(FIXTURE.read_text(encoding='utf-8'))
    law = [c for c in loaded['cards'] if c['type'] == 'law'][0]
    law['beats'][-1]['text'] = '"प्रत्येक नागरिकलाई खाना पाउने हक हुनेछ।"'
    with pytest.raises(Exception) as err:
        repair.run(loaded, write=False, log=None)
    assert 'STOP' in str(err.value)
    assert 'does not match the printed article' in str(err.value)
    # and it did not touch the quote on the way out
    assert law['beats'][-1]['text'] == '"प्रत्येक नागरिकलाई खाना पाउने हक हुनेछ।"'


def test_the_repairer_stops_after_two_rounds_and_says_what_is_left():
    cards = seven()
    cards[0]['beats'][-1]['text'] = 'धारा ३६ ले के भन्छ?'   # needs a person to rewrite
    with pytest.raises(Exception) as err:
        repair.run(story(cards), write=False, log=None)
    message = str(err.value)
    assert 'still not written for a class 6' in message
    assert 'opens on the article number' in message


def test_the_repairer_never_adds_a_word_of_its_own():
    """Every word in the repaired script was in the script before it, apart from the
    everyday swaps the rule names."""
    loaded = json.loads(FIXTURE.read_text(encoding='utf-8'))
    before = ' '.join(script.card_text(c) for c in loaded['cards'])
    changed = repair.run(loaded, write=False, log=None)
    after = ' '.join(script.card_text(c) for c in changed['cards'])
    allowed = set()
    for word, plainer in script.BANNED:
        allowed.add(plainer)
    # main 2026-12-19: the gate is on, so the repairer writes the ask onto the close. Those
    # words are the one addition it is allowed to make, and they are the ask's own words.
    allowed |= set(GATE_LINE.replace('।', ' ').split())
    before_words = set(before.replace('।', ' ').replace('?', ' ').split())
    for word in after.replace('।', ' ').replace('?', ' ').split():
        assert word in before_words or any(word.startswith(a) for a in allowed), word


# ---- the explanation card: required, and the one retry that writes it ----------

def test_the_writer_prompt_requires_the_explanation_card():
    """pk via main 2026-12-19: the card after the quote explains the hardest word. The model
    used to skip it and the run stopped, because the repairer has no model."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert 'अनिवार्य' in mod.PROMPT, 'the prompt has to say the card is required'
    assert 'भनेको' in mod.PROMPT, 'the prompt has to show the shape'
    assert 'उपयुक्त भनेको बस्न लायक घर हो' in mod.PROMPT, 'one worked example, pk\'s own line'


def test_the_explanation_retry_writes_only_the_card_after_the_quote():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    story = {'cards': [
        {'type': 'phrase', 'beats': [{'text': 'पहिलो', 'at': 0.1}]},
        {'type': 'law', 'beats': [{'text': 'संविधानको धारा ३७(१):', 'at': 0.1},
                                  {'text': '"उपयुक्त आवास"', 'at': 1.0}]},
        {'type': 'phrase', 'beats': [{'text': 'पुरानो कार्ड', 'at': 0.1}]},
        {'type': 'end', 'beats': [{'text': 'अन्त्य', 'at': 0.1}]},
    ]}
    # the retry re-times the story, so the times move; the words are what must not change
    quote_before = [b['text'] for b in story['cards'][1]['beats']]
    first_before = [b['text'] for b in story['cards'][0]['beats']]

    def fake_ask(prompt, key):
        return ({'word': 'उपयुक्त', 'line': 'उपयुक्त भनेको बस्न लायक घर हो।'}, 'fake-model')

    article = {'number': '३७', 'heading': 'आवासको हक', 'quote': 'उपयुक्त आवास'}
    assert mod.explain_retry(story, article, 'k', ask_fn=fake_ask) is True
    assert story['cards'][2]['beats'][0]['text'] == 'उपयुक्त भनेको बस्न लायक घर हो।'
    assert [b['text'] for b in story['cards'][1]['beats']] == quote_before, 'the quote was rewritten'
    assert [b['text'] for b in story['cards'][0]['beats']] == first_before, 'a card before the quote was rewritten'


def test_the_explanation_retry_refuses_a_line_that_does_not_explain():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    story = {'cards': [{'type': 'law', 'beats': []},
                       {'type': 'phrase', 'beats': [{'text': 'पुरानो', 'at': 0.1}]}]}
    before = [b['text'] for b in story['cards'][1]['beats']]
    article = {'number': '३७', 'heading': 'आवासको हक', 'quote': 'x'}
    assert mod.explain_retry(story, article, 'k', ask_fn=lambda p, k: ({'line': 'यो राम्रो छ।'}, 'm')) is False
    assert [b['text'] for b in story['cards'][1]['beats']] == before


def test_writing_a_loaded_story_keeps_the_voice_reference_relative(tmp_path):
    """story.load() resolves `voice`; writing that back nests the path and the next load dies.
    That is what stopped the second proof run, after the explanation retry had worked."""
    import importlib.util
    import json as _json
    from pathlib import Path
    from pipeline import story as story_mod
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    d = tmp_path / 'dhara99'
    d.mkdir()
    (d / 'voice.ogg').write_bytes(b'')
    story = {'id': 'dhara99', 'voice': 'voice.ogg', 'fps': 30, 'band': 960,
             'cards': [{'type': 'phrase', 'in': 0.0, 'out': 1.0,
                        'beats': [{'text': 'एक', 'at': 0.1}]}]}
    (d / 'story.json').write_text(_json.dumps(story, ensure_ascii=False), encoding='utf-8')
    loaded = story_mod.load(str(d / 'story.json'))
    assert loaded['voice'].endswith('voice.ogg')
    mod.write_story(loaded)
    again = _json.loads((d / 'story.json').read_text(encoding='utf-8'))
    assert again['voice'] == 'voice.ogg', again['voice']
    story_mod.load(str(d / 'story.json'))          # and it loads a second time


def test_the_explanation_retry_re_times_the_story():
    """The retry writes a line into a card in the middle of the reel. Its beat has to land
    inside that card's window, or the story does not load (that stopped the third run)."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    article = {'number': '३७', 'clause': 'धारा ३७(१)', 'heading': 'आवासको हक',
               'quote': 'प्रत्येक नागरिकलाई उपयुक्त आवासको हक हुनेछ।'}
    lines = ['एक', 'दुई', 'तीन', 'चार', 'पाँच', 'छ']
    story = mod.build_story('dhara99', article, lines, 'क्याप्सन')
    assert mod.explain_retry(story, article, 'k',
                             ask_fn=lambda p, k: ({'line': 'उपयुक्त भनेको बस्न लायक घर हो।'}, 'm'))
    for card in story['cards']:
        for beat in card.get('beats') or []:
            assert card['in'] - 0.01 <= beat['at'] <= card['out'] + 0.01, (card, beat)


def test_the_explanation_retry_moves_the_sound_hits_with_the_cards():
    """A whoosh carries an absolute time. Left at the old time it lands mid-shot and the story
    does not load, which is what stopped the fourth run."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    article = {'number': '३७', 'clause': 'धारा ३७(१)', 'heading': 'आवासको हक',
               'quote': 'प्रत्येक नागरिकलाई उपयुक्त आवासको हक हुनेछ।'}
    story = mod.build_story('dhara99', article, ['एक', 'दुई', 'तीन', 'चार', 'पाँच', 'छ'], 'क')
    mod.explain_retry(story, article, 'k',
                      ask_fn=lambda p, k: ({'line': 'उपयुक्त भनेको बस्न लायक घर हो।'}, 'm'))
    cuts = [c['in'] for c in story['cards']]
    for hit in story['sound']['hits']:
        assert min(abs(hit['at'] - cut) for cut in cuts) < 0.01, (hit, cuts)


def test_a_long_clause_is_split_into_two_blocks_without_changing_a_word():
    """Article २४'s clause does not fit the law card in one block at the 44 px floor, and the
    build stopped there. It is set as two blocks; the words are the same words."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    quote = ('कुनै पनि व्यक्तिलाई निजको उत्पत्ति, जात, जाति, समुदाय, पेशा, व्यवसाय वा शारीरिक '
             'अवस्थाको आधारमा कुनै पनि निजी तथा सार्वजनिक स्थानमा कुनै प्रकारको छुवाछूत वा '
             'भेदभाव गरिने छैन ।')
    parts = mod.quote_beats(quote, fits=lambda t: len(t) <= 100)
    assert len(parts) == 2, parts
    assert ' '.join(parts) == ' '.join(quote.split()), 'a word changed'
    assert all(len(p) <= 100 for p in parts)


def test_a_short_clause_stays_one_block():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    quote = 'प्रत्येक नागरिकलाई खाद्य सम्बन्धी हक हुनेछ ।'
    assert mod.quote_beats(quote, fits=lambda t: True) == [quote]


def test_the_take_loses_its_tail_of_silence(tmp_path):
    """The aligner puts the last card on the voice. A take that ends on eight seconds of silence
    makes that card span the silence, and the build stops on "316% off the speaking rate"."""
    import importlib.util
    import subprocess
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'voice', str(Path(__file__).resolve().parent.parent / 'scripts' / 'voice.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # a real take: speech, then a short tail of silence (not mostly silence)
    src = tmp_path / 'take.ogg'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'sine=frequency=300:duration=6.0', '-f', 'lavfi', '-i',
                    'anullsrc=r=24000:cl=mono:d=0.9', '-filter_complex',
                    '[0:a][1:a]concat=n=2:v=0:a=1[a]', '-map', '[a]', '-c:a', 'libvorbis',
                    str(src)], check=True)
    before = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                   'format=duration', '-of', 'csv=p=0', str(src)],
                                  capture_output=True, text=True).stdout)
    assert mod.trim_tail(src) is True
    after = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                  'format=duration', '-of', 'csv=p=0', str(src)],
                                 capture_output=True, text=True).stdout)
    assert before - after > 0.4, (before, after)
    assert after > 5.9, after


def test_word_times_beside_the_take_are_used_in_order(tmp_path):
    """The take's own word times are what card boundaries need. A word the transcriber dropped
    takes the time between its neighbours, and the order never changes."""
    import json as _json
    from pipeline import align

    (tmp_path / 'voice.ogg').write_bytes(b'')
    story = {'voice': str(tmp_path / 'voice.ogg'),
             'cards': [
                 {'type': 'phrase', 'beats': [{'text': 'साथीसँग चिया पसलमा सँगै बस्न पाइएन?', 'at': 0.1}]},
                 {'type': 'phrase', 'beats': [{'text': 'एउटै ग्लासमा पानी पिउन रोकियो?', 'at': 2.0}]},
             ]}
    heard = [
        {'w': 'साथीसँग', 'start': 0.20, 'end': 0.62},
        {'w': 'चिया', 'start': 0.66, 'end': 0.95},
        {'w': 'पसलमा', 'start': 0.99, 'end': 1.38},
        {'w': 'सँगै', 'start': 1.42, 'end': 1.70},
        {'w': 'बस्न', 'start': 1.74, 'end': 2.02},
        {'w': 'पाइएन', 'start': 2.06, 'end': 2.50},
        # "एउटै" is missing from the transcript on purpose
        {'w': 'ग्लासमा', 'start': 2.70, 'end': 3.10},
        {'w': 'पानी', 'start': 3.14, 'end': 3.44},
        {'w': 'पिउन', 'start': 3.48, 'end': 3.80},
        {'w': 'रोकियो', 'start': 3.84, 'end': 4.30},
    ]
    (tmp_path / 'heard.json').write_text(_json.dumps(heard, ensure_ascii=False), encoding='utf-8')
    got = align.heard_words(story)
    assert got is not None
    starts, ends = got
    assert len(starts) == 11, starts          # six words then five, the dropped one included
    assert starts == sorted(starts) and ends == sorted(ends)
    assert abs(starts[0] - 0.20) < 1e-6
    assert abs(ends[-1] - 4.30) < 1e-6
    # the word with no transcript time sits between its neighbours
    assert 2.50 <= starts[6] <= 2.70, starts[6]


def test_no_word_times_means_the_aligner_keeps_its_own_path(tmp_path):
    from pipeline import align
    (tmp_path / 'voice.ogg').write_bytes(b'')
    story = {'voice': str(tmp_path / 'voice.ogg'),
             'cards': [{'type': 'phrase', 'beats': [{'text': 'एक दुई', 'at': 0.1}]}]}
    assert align.heard_words(story) is None


def test_a_script_that_is_too_long_loses_its_longest_body_card():
    """The writer answered with nine cards and 41 s. Merging cannot shorten the words, so the
    longest body card goes; the quote and the card after it stay, and so does the close."""
    from pipeline import repair

    def phrase(text, a, b):
        return {'type': 'phrase', 'in': a, 'out': b, 'beats': [{'text': text, 'at': a + 0.1}]}

    long_line = ('चियापसलमा साथीसँग एउटै ग्लासमा पानी खान पाएनौ के कसैले तिमीलाई अलग्गै बस भनेर '
                 'टोक्यो र तिमीले केही भन्न सकेनौ')
    story = {'id': 'x', 'cards': [
        phrase('साथीसँग चिया पसलमा सँगै बस्न पाइएन?', 0.0, 2.0),
        phrase(long_line, 2.0, 8.0),
        phrase('एउटै ग्लासमा पानी पिउन रोकियो?', 8.0, 10.0),
        {'type': 'law', 'in': 10.0, 'out': 20.0, 'kicker': 'धारा २४(१)',
         'beats': [{'text': 'संविधानको धारा २४:', 'at': 10.1},
                   {'text': '"कुनै पनि व्यक्तिलाई भेदभाव गरिने छैन ।"', 'at': 11.0}]},
        phrase('उत्पत्ति भनेको जन्मिएको ठाउँ हो।', 20.0, 22.0),
        phrase('हामी सबै मिलेर बस्नुपर्छ।', 22.0, 24.0),
        phrase('यो हाम्रो अधिकार हो।', 24.0, 26.0),
        phrase('अरूलाई पनि त्यही अधिकार छ।', 26.0, 28.0),
        {'type': 'end', 'in': 28.0, 'out': 29.2},
    ]}
    quote_before = [b['text'] for b in story['cards'][3]['beats']]
    dropped = repair.drop_longest(story)
    assert dropped and 'dropped' in dropped
    assert len(story['cards']) == 8
    texts = [b['text'] for c in story['cards'] if c.get('type') == 'law' for b in c['beats']]
    assert texts == quote_before, 'the quote was touched'
    kinds = [c['type'] for c in story['cards']]
    assert kinds[-1] == 'end'
    assert 'उत्पत्ति भनेको जन्मिएको ठाउँ हो।' in [b['text'] for c in story['cards']
                                                for b in c.get('beats') or []]


def test_a_picked_article_is_claimed_and_the_next_pick_gets_it_too(tmp_path, monkeypatch):
    """A run that dies must not hand the same article to the next run, and it must not burn the
    article either: the claim goes stale after a few hours."""
    import importlib.util
    import json as _json
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'pick', str(Path(__file__).resolve().parent.parent / 'scripts' / 'pick_article.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    queue = tmp_path / 'articles.json'
    queue.write_text(_json.dumps({'used': [], 'articles': [
        {'number': '२४', 'heading': 'h', 'clause': 'धारा २४(१)', 'quote': 'q'},
        {'number': '२५', 'heading': 'h2', 'clause': 'धारा २५(१)', 'quote': 'q2'},
    ]}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(mod, 'QUEUE', queue)

    assert mod.main(['--claim-run', 'r1']) == 0
    first = _json.loads(queue.read_text(encoding='utf-8'))
    assert first['claims']['२४']['run'] == 'r1'
    assert first['used'] == [], 'a pick must not mark used'

    # a second pick inside the claim window must not take the claimed one again
    assert mod.main(['--claim-run', 'r2']) == 0
    second = _json.loads(queue.read_text(encoding='utf-8'))
    assert '२५' in second['claims']

    # marking used clears the claim
    assert mod.main(['--mark', '२४']) == 0
    third = _json.loads(queue.read_text(encoding='utf-8'))
    assert '२४' in third['used'] and '२४' not in (third.get('claims') or {})


def test_a_truncated_queue_raises_instead_of_looking_empty(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'pick', str(Path(__file__).resolve().parent.parent / 'scripts' / 'pick_article.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    queue = tmp_path / 'articles.json'
    queue.write_text('{"used": [], "articles": [{"number": "२४",', encoding='utf-8')
    monkeypatch.setattr(mod, 'QUEUE', queue)
    try:
        mod.main(['--list'])
    except ValueError:
        return
    raise AssertionError('a truncated queue must raise, not print an empty list')


# ---- the golden chain: writer, repair, explain, build, checks, all offline ---------------

def test_the_chain_from_a_model_answer_to_a_built_card_layer(tmp_path):
    """One offline pass of the chain the schedule runs: the model's answer becomes a story, the
    class 6 rule repairs it, the explanation retry fills the one card it cannot, and the card
    layer builds. The model and the voice are stubbed, so this runs on a push."""
    import importlib.util
    import json as _json
    from pathlib import Path
    from pipeline import compose, repair, script as script_rules, story as story_mod, timing

    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    article = {'number': '३७', 'clause': 'धारा ३७(१)', 'heading': 'आवासको हक',
               'quote': 'प्रत्येक नागरिकलाई उपयुक्त आवासको हक हुनेछ ।',
               'why': 'भाडाको घर चुहिन्छ'}
    # the model's answer: a known-good class 6 script, without the explanation card
    answer = {'cards': ['साथी, हामीलाई बस्न सुरक्षित घर चाहिन्छ कि पर्दैन?',
                        'पानी चुहिने कोठामा हरेक महिना भाडा तिर्नु पर्छ।',
                        'घर मालिक भन्छ, बस्ने भए यस्तै हो।',
                        'हरेक महिना भाडा तिर्दा पनि यस्तै अन्याय सहनु पर्ने?',
                        'कसैले पनि यस्तो अन्याय गर्न पाउँदैन।',
                        'सुरक्षित घर पाउनु त हामी सबैको हक हो नि, कसैको दया होइन!'],
              'caption': 'सुरक्षित घर सबैको हक हो।'}
    story = mod.build_story('dhara37', article, answer['cards'], answer['caption'])
    d = tmp_path / 'dhara37'
    d.mkdir()
    import subprocess
    seconds = float(story['cards'][-1]['out']) - 1.0
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'anullsrc=r=24000:cl=mono:d=%.2f' % seconds,
                    str(d / 'voice.wav')], check=True)
    story['voice'] = 'voice.wav'
    path = d / 'story.json'
    path.write_text(_json.dumps(story, ensure_ascii=False), encoding='utf-8')

    loaded = story_mod.load(str(path))
    problems = [p for p in script_rules.problems(loaded)]
    assert any(p.code == 'explain' for p in problems), problems

    assert mod.explain_retry(loaded, article, 'k',
                             ask_fn=lambda p, k: ({'line': 'उपयुक्त भनेको बस्न लायक घर हो।'}, 'm'))
    mod.write_story(loaded)
    repair.run(story_mod.load(str(path)), write=True)

    final = story_mod.load(str(path))
    assert not script_rules.problems(final), script_rules.table(final)
    # and the card layer builds from it without a render
    tl = timing.Timeline(final, False)
    comp, layers = compose.build(final, tl)
    assert layers, 'the card layer built nothing'


# ---- very basic language: the tighter vocabulary check -----------------------------------

def _one(cards, article=None):
    story = {'id': 'x', 'fps': 30, 'band': 960, 'voice': 'v.ogg',
             'article': article or {'number': '२४', 'ghost': '२४', 'heading': 'h',
                                    'citation': 'c'},
             'cards': cards}
    return story


def test_a_written_nepali_line_is_a_stop():
    """pk via main 2026-12-19: a line that reads like a document is not repaired, it is refused."""
    from pipeline import script
    cards = [{'type': 'phrase', 'in': 0.0, 'out': 2.0, 'beats': [{'text': 'यो काम गरिनेछ।', 'at': 0.1}]}]
    probs = script.problems(_one(cards))
    assert any(p.code == 'written' for p in probs), [p.code for p in probs]


def test_a_newspaper_word_is_swapped_for_the_everyday_one():
    from pipeline import repair, script
    from pipeline import story as story_mod
    cards = [{'type': 'phrase', 'in': 0.0, 'out': 2.0,
              'beats': [{'text': 'राम तथा सीता आए।', 'at': 0.1}]}]
    story = _one(cards)
    probs = script.problems(story)
    assert any(p.code == 'banned' for p in probs), [p.code for p in probs]
    # the fixture is one card, so the run still stops on the card count afterwards; the swap
    # itself happens before that, which is what this test is about
    try:
        repair.run(story, write=False, log=lambda *a, **k: None)
    except story_mod.StoryError:
        pass
    assert 'तथा' not in script.card_text(story['cards'][0])
    assert 'र' in script.card_text(story['cards'][0])


def test_the_quote_card_is_exempt_from_the_written_check():
    """The quote is the article, word for word. It may carry हुनेछ; the narration may not."""
    from pipeline import script
    cards = [{'type': 'law', 'in': 0.0, 'out': 2.0, 'kicker': 'धारा २४(१)',
              'beats': [{'text': '"कुनै पनि व्यक्तिलाई भेदभाव गरिनेछैन ।"', 'at': 0.1}]}]
    probs = script.problems(_one(cards))
    assert not any(p.code == 'written' for p in probs), [p.message for p in probs]


def test_a_hard_body_word_gets_explained_on_the_card_after_the_quote():
    """pk via main 2026-12-19: any word a 12 year old would not say is explained, not only the
    quote's hardest one, and two explanations fit on the same card."""
    from pipeline import script

    def phrase(text, a, b):
        return {'type': 'phrase', 'in': a, 'out': b, 'beats': [{'text': text, 'at': a + 0.1}]}

    cards = [
        phrase('साथीसँग चिया पसलमा बस्न पाइएन?', 0.0, 2.0),
        {'type': 'law', 'in': 2.0, 'out': 4.0, 'kicker': 'धारा २४(१)',
         'beats': [{'text': '"कुनै पनि व्यक्तिलाई उत्पत्ति वा भेदभावको आधारमा भेदभाव '
                             'गरिने छैन ।"', 'at': 2.1}]},
        phrase('उत्पत्ति भनेको जन्मिएको ठाउँ हो।', 4.0, 6.0),
        phrase('हामी सबै मिलेर बस्नुपर्छ।', 6.0, 8.0),
    ]
    probs = script.problems(_one(cards))
    assert not any(p.code == 'explain' for p in probs), [p.message for p in probs]

    # now a card that uses a hard word the explanation does not cover
    cards[3] = phrase('यो हाम्रो आवासको अधिकार हो।', 6.0, 8.0)
    probs = script.problems(_one(cards))
    assert any(p.code == 'explain' and 'आवास' in p.message for p in probs), \
        [p.message for p in probs]

    # and both words explained on the one card is enough
    cards[2] = phrase('उत्पत्ति भनेको जन्मिएको ठाउँ हो, आवास भनेको बस्ने घर हो।', 4.0, 6.0)
    probs = script.problems(_one(cards))
    assert not any(p.code == 'explain' for p in probs), [p.message for p in probs]


# ---- the queue's quote and the printed clause are the same words -------------------------

def test_the_queue_hands_over_the_printed_clause():
    """pk's example: article 24 is the workplace line, 24(4), copied off the Law Commission
    page. Every article the queue hands over with a clause the check knows is compared word
    for word, so a quote cannot drift from the printed text."""
    import json as _json
    from pathlib import Path
    from pipeline import script
    queue = _json.loads((Path(__file__).resolve().parent.parent / 'articles.json')
                        .read_text(encoding='utf-8'))
    art24 = [a for a in queue['articles'] if a['number'] == '२४'][0]
    assert art24['clause'] == 'धारा २४(४)', art24['clause']
    assert script.bare(art24['quote']) == script.bare(script.OFFICIAL['धारा २४(४)'])
    for art in queue['articles']:
        official = script.OFFICIAL.get(art.get('clause', ''))
        if official is None:
            continue
        assert script.bare(art['quote']) == script.bare(official), art['number']


def test_the_wrong_sub_clause_of_24_stops_the_run():
    from pipeline import script
    cards = [{'type': 'law', 'in': 0.0, 'out': 4.0, 'kicker': 'धारा २४(४)',
              'beats': [{'text': '"कुनै पनि व्यक्तिलाई निजको उत्पत्ति, जात, जाति, समुदाय, पेशा, '
                                'व्यवसाय वा शारीरिक अवस्थाको आधारमा कुनै पनि निजी तथा सार्वजनिक '
                                'स्थानमा कुनै प्रकारको छुवाछूत वा भेदभाव गरिने छैन ।"', 'at': 0.1}]}]
    probs = script.problems(_one(cards))
    assert any(p.code == 'quote' for p in probs), [p.code for p in probs]


# ---- the explanation retry covers every hard word the check named ------------------------

def _hard_word_story():
    """A card list that uses two hard words outside the quote and explains neither."""
    law = {'type': 'law', 'in': 4.0, 'out': 8.0, 'kicker': 'धारा २४(४)',
           'beats': [{'text': '"जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा कुनै प्रकारको '
                              'भेदभाव गर्न पाइने छैन ।"', 'at': 4.1}]}
    cards = [{'type': 'phrase', 'in': 0.0, 'out': 2.0,
              'beats': [{'text': 'तिम्रो काममा जातीय भेदभाव भयो भने?', 'at': 0.1}]},
             {'type': 'phrase', 'in': 2.0, 'out': 4.0,
              'beats': [{'text': 'यो कुरा सबैले जान्नुपर्छ।', 'at': 2.1}]},
             law,
             {'type': 'phrase', 'in': 8.0, 'out': 10.0,
              'beats': [{'text': 'कसैले पनि यस्तो गर्न पाउँदैन।', 'at': 8.1}]},
             {'type': 'phrase', 'in': 10.0, 'out': 12.0,
              'beats': [{'text': 'तिमीलाई यस्तो भयो भने के गर्छौ?', 'at': 10.1}]},
             {'type': 'end', 'in': 12.0, 'out': 13.0}]
    story = _one(cards, {'number': 'धारा २४', 'ghost': '२४', 'heading': 'h', 'citation': 'c'})
    return story


def test_the_explanation_retry_names_every_missing_word():
    from pipeline import script
    story = _hard_word_story()
    missing = script.unexplained(story)
    assert 'भेदभाव' in missing and 'जातीय' in missing, missing


def test_the_explanation_retry_takes_one_line_for_two_words():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    article = {'number': 'धारा २४', 'heading': 'h', 'quote': 'q'}
    story = _hard_word_story()
    line = 'भेदभाव भनेको जातको कारणले होच्याउनु हो, जातीय भनेको जातसँग जोडिएको कुरा हो।'
    assert mod.explain_retry(story, article, 'k', ask_fn=lambda p, k: ({'line': line}, 'm'))
    assert not [w for w in ('भेदभाव', 'जातीय') if w not in script_text(story)]


def script_text(story):
    from pipeline import script
    return ' '.join(script.card_text(c) for c in story['cards'])


# ---- the line before every quote --------------------------------------------------------

def test_the_article_is_announced_out_loud_before_the_quote():
    from pipeline import script
    assert script.lead_line('२४') == 'धारा चौबीस, हाम्रो संविधानमा यस्तो छ।'
    assert script.lead_line('३६') == 'धारा छत्तिस, हाम्रो संविधानमा यस्तो छ।'
    assert script.lead_line('धारा ३७(१)') == 'धारा सैँतिस, हाम्रो संविधानमा यस्तो छ।'


def _quote_story(lead):
    cards = [{'type': 'phrase', 'in': 0.0, 'out': 2.0,
              'beats': [{'text': 'तिम्रो काममा जातीय भेदभाव भयो भने?', 'at': 0.1}]}]
    if lead is not None:
        cards.append({'type': 'phrase', 'in': 2.0, 'out': 4.0, 'beats': [{'text': lead, 'at': 2.1}]})
    cards.append({'type': 'law', 'in': 4.0, 'out': 8.0, 'kicker': 'धारा २४(४)',
                  'beats': [{'text': '"जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा कुनै प्रकारको '
                                    'भेदभाव गर्न पाइने छैन ।"', 'at': 4.1}]})
    cards += [{'type': 'phrase', 'in': 8.0, 'out': 10.0,
               'beats': [{'text': 'भेदभाव भनेको जातको कारणले होच्याउनु हो।', 'at': 8.1}]},
              {'type': 'phrase', 'in': 10.0, 'out': 12.0,
               'beats': [{'text': 'तिमी के गर्छौ?', 'at': 10.1}]},
              {'type': 'end', 'in': 12.0, 'out': 13.0}]
    story = _one(cards, {'number': 'धारा २४', 'ghost': '२४', 'heading': 'h', 'citation': 'c'})
    story['source_article'] = '२४'
    return story


def test_the_line_before_the_quote_is_the_one_rule():
    from pipeline import script
    assert not [p for p in script.problems(_quote_story('धारा चौबीस, हाम्रो संविधानमा यस्तो छ।'))
                if p.code == 'lead']
    for wrong in (None, 'धारा २४, हाम्रो संविधानमा यस्तो छ।', 'धारा छत्तिस, हाम्रो संविधानमा यस्तो छ।',
                  'हाम्रो संविधानमा यस्तो छ।'):
        probs = script.problems(_quote_story(wrong))
        assert [p.code for p in probs if p.code == 'lead'], (wrong, [p.code for p in probs])


# ---- the close invites a comment, and the steps card only says what the article says ------

def test_the_close_asks_a_question_and_invites_a_comment():
    from pipeline import script
    cards = seven()
    probs = [p.code for p in script.problems(story(cards))]
    assert 'close' not in probs, probs
    # no comment ask at all
    cards2 = seven()
    cards2[-2]['beats'][0]['text'] = 'यस्तो बेला तिमी के गर्छौ?'
    assert 'close' in [p.code for p in script.problems(story(cards2))]   # no ask at all
    # asking for a like or a share is not the close
    cards3 = seven()
    cards3[-2]['beats'][0]['text'] = ('यस्तो बेला तिमी के गर्छौ? लाइक गर्नुस। '
                                      'यो धारा र अब के गर्ने जान्न कमेन्टमा khabarminute लेख्नुस्।')
    assert 'close' in [p.code for p in script.problems(story(cards3))]


def _steps_story(steps):
    cards = seven()
    card_ = {'type': 'phrase', 'in': 20.0, 'out': 24.0, 'steps': steps,
             'beats': [{'text': 'अब के गर्ने?', 'at': 20.1}] + [{'text': s['text'], 'at': 21.0 + i}
                                                              for i, s in enumerate(steps)]}
    cards.insert(3, card_)
    story_ = story(cards)
    story_['cards'].append({'type': 'law', 'in': 30.0, 'out': 33.0, 'kicker': 'धारा २४(४)',
                            'beats': [{'text': '"जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा '
                                               'कुनै प्रकारको भेदभाव गर्न पाइने छैन ।"',
                                       'at': 30.1}]})
    return story_


def test_a_step_that_rests_on_the_articles_words_passes():
    from pipeline import script
    steps = [{'text': 'भेदभाव भएको ठाउँमा काम गर्न नदिनु।',
              'from': 'कार्यस्थलमा कुनै प्रकारको भेदभाव गर्न पाइने छैन'}]
    probs = [p for p in script.problems(_steps_story(steps)) if p.code == 'steps']
    assert probs == [], [p.message for p in probs]


def test_a_step_that_is_not_in_the_article_fails():
    from pipeline import script
    steps = [{'text': 'नजिकको श्रम कार्यालयमा उजुरी दिनु।', 'from': 'श्रम कार्यालयमा उजुरी'}]
    probs = [p for p in script.problems(_steps_story(steps)) if p.code == 'steps']
    assert probs and 'not traceable' in probs[0].message


# ---- the comment gate, behind its switch ------------------------------------------------

def test_the_gate_is_on_and_the_close_must_carry_the_word():
    # main 2026-12-19: pk turned the gate on. A close that does not ask for the word now
    # stops the build; one that does passes.
    from pipeline import script
    assert script.gate().get('enabled') is True
    cards = seven()
    probs = [p.code for p in script.problems(story(cards))]
    assert 'close' not in probs, probs          # the close carries the ask
    cards2 = seven()
    cards2[-2]['beats'][0]['text'] = 'यस्तो बेला तिमी के गर्छौ? कुन धारा अर्को? कमेन्ट गर्नुस।'
    assert 'close' in [p.code for p in script.problems(story(cards2))]


def test_the_gate_card_is_one_ask_with_the_word(monkeypatch):
    import json as _json
    from pipeline import script
    import importlib
    gate_on = {'enabled': True, 'word': 'khabarminute',
               'card': 'यो धारा र अब के गर्ने जान्न कमेन्टमा khabarminute लेख्नुस्।',
               'accepts': ['khabarminute', 'खबरमिनेट']}
    monkeypatch.setattr(script, 'gate', lambda: gate_on)
    cards = seven()
    cards[-2]['beats'][0]['text'] = gate_on['card']
    assert [p.code for p in script.problems(story(cards))] == []
    # without the word it fails, and it fails when the reel asks twice
    cards2 = seven()
    cards2[-2]['beats'][0]['text'] = 'यो धारा जान्न कमेन्ट गर्नुस।'
    assert 'close' in [p.code for p in script.problems(story(cards2))]
    cards3 = seven()
    cards3[2]['beats'][0]['text'] = 'यहाँ कमेन्ट गर्नुस।'
    cards3[-2]['beats'][0]['text'] = gate_on['card']
    assert 'close' in [p.code for p in script.problems(story(cards3))]


# ---- pk's two rules for the close (2026-12-19) -----------------------------


def test_a_close_that_asks_for_agreement_is_refused():
    cards = seven()
    cards[-1] = card('phrase', ['तिमी सहमत छौ? %s' % GATE_LINE], 24.0, 27.5)
    found = [p for p in script.problems(story(cards)) if p.code == 'close']
    assert any('सहमत' in p.message for p in found), found


def test_a_close_that_asks_for_caste_or_a_humiliation_is_refused():
    cards = seven()
    cards[-1] = card('phrase', ['तिमीलाई कुन जातले होच्यायो? %s' % GATE_LINE], 24.0, 27.5)
    found = [p for p in script.problems(story(cards)) if p.code == 'close']
    assert any('caste or a humiliation' in p.message for p in found), found


def test_the_close_the_spec_asks_for_passes_both_of_those():
    cards = seven()
    found = [p for p in script.problems(story(cards)) if p.code == 'close']
    assert found == [], found


def test_the_explain_retry_must_name_a_word_the_quote_uses(tmp_path, monkeypatch):
    """main 2026-12-19: धारा २५ died twice on "the card after the quote explains a word that
    is not in the quoted article". The retry asked only for the narration's unexplained words,
    so the model explained one of its own and the check refused it again, with nothing left to
    ask. The retry now carries the quote's own hard words and refuses a line without one."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    import write_script as ws
    from pipeline import script as script_mod

    article = {'number': '२५', 'heading': 'नजरबन्द', 'quote':
               'कसैलाई पनि निवारक नजरबन्दमा राखिएको आधार र कारण जानकारी बिना थुनामा राख्ने छैन ।'}
    story = {'id': 't', 'cards': [
        {'type': 'phrase', 'in': 0, 'out': 2, 'beats': [{'text': 'एउटा कथा।', 'at': 0.1}]},
        {'type': 'law', 'in': 2, 'out': 6,
         'beats': [{'text': '"%s"' % article['quote'], 'at': 2.1}]},
        {'type': 'phrase', 'in': 6, 'out': 9,
         'beats': [{'text': 'सहकर्मी भनेको सँगै काम गर्ने मान्छे हो।', 'at': 6.1}]},
        {'type': 'end', 'in': 9, 'out': 10, 'beats': []}]}
    assert not script_mod.explained_from_quote(story), 'the fixture must fail the rule first'

    asked = {}

    def wrong(prompt, key):
        asked['prompt'] = prompt
        return {'line': 'सहकर्मी भनेको सँगै काम गर्ने मान्छे हो।'}, 'fake'

    assert ws.explain_retry(story, article, 'k', ask_fn=wrong) is False
    assert 'नजरबन्द' in asked['prompt'] or 'निवारक' in asked['prompt'], \
        'the quote’s own words go into the request'

    def right(prompt, key):
        return {'line': 'नजरबन्द भनेको थुनामा राख्नु हो।'}, 'fake'

    assert ws.explain_retry(story, article, 'k', ask_fn=right) is True
    assert script_mod.explained_from_quote(story)


def test_a_whoosh_left_in_the_hole_between_two_cards_is_put_back_on_the_cut():
    """धारा २८, run 50514277677: the aligner re-attached every whoosh to the card boundary it
    found (3.67 s) while the card's displayed window starts at 4.04 s, so step 7 refused the
    reel with "the whoosh at 3.67 s is 0.37 s off the nearest cut". Once the structure is
    final the whooshes go on the cuts that exist now, and a second pass changes nothing."""
    from pipeline import story as story_mod

    cards = [
        {'type': 'phrase', 'in': 0.28, 'out': 3.77, 'beats': [{'text': 'क', 'at': 0.4}]},
        {'type': 'phrase', 'in': 4.04, 'out': 7.26, 'beats': [{'text': 'ख', 'at': 4.16}]},
        {'type': 'end', 'in': 7.26, 'out': 8.4, 'beats': []},
    ]
    story = {'cards': cards,
             'sound': {'hits': [{'kind': 'whoosh', 'at': 3.67, 'gain': 0.22},
                                {'kind': 'subdrop', 'at': 7.26, 'gain': 0.4}]}}
    with pytest.raises(story_mod.StoryError):
        story_mod._check_sound('test', story['sound'], cards)
    assert repair.sound_on_cuts(story)
    whooshes = [h['at'] for h in story['sound']['hits'] if h['kind'] == 'whoosh']
    assert whooshes == [4.04, 7.26], whooshes
    assert any(h['kind'] == 'subdrop' for h in story['sound']['hits']), 'the subdrop was lost'
    story_mod._check_sound('test', story['sound'], cards)
    assert not repair.sound_on_cuts(story), 'a second pass should move nothing'


def test_the_line_that_announces_the_quote_is_never_merged_away():
    """धारा ३०, run 50520971840: the sync gate merged the announcement into the card before it,
    the reel rendered, and step 7 refused it because the card before the quote no longer said
    the announcement. The take has to give that line a pause; a merge is not the fix."""
    from pipeline import script as script_mod

    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 3.0,
         'beats': [{'text': 'घर नजिकैको नदीमा फोहोर फाल्यो भने के हुन्छ?', 'at': 0.2}]},
        {'type': 'phrase', 'in': 3.0, 'out': 6.0,
         'beats': [{'text': script_mod.lead_line('३०'), 'at': 3.2}]},
        {'type': 'law', 'in': 6.0, 'out': 10.0,
         'beats': [{'text': '"हरेक नागरिकलाई सफा वातावरणको हक हुनेछ ।"', 'at': 6.2}]},
        {'type': 'end', 'in': 10.0, 'out': 11.0, 'beats': []},
    ]
    story = {'id': 'dhara99', 'article': {'number': '३०'}, 'cards': cards, 'sound': {'hits': []}}
    before = [script_mod.card_text(c) for c in cards]
    assert repair.merge_for_timing(story, [1], write=False, log=lambda m: None) == []
    assert [script_mod.card_text(c) for c in story['cards']] == before


def test_the_relation_ban_names_the_phrase_about_a_person_not_the_bare_word():
    """धारा २२, run 50546888883: the explain line "शारीरिक भनेको मानिसको शरीरसँग सम्बन्धित कुरा
    हो।" is ordinary Nepali, but the bare-word ban demanded "सम्बन्धित मान्छे" inside it, so the
    repairer wrote "शरीरसँग सम्बन्धित मान्छे कुरा हो", which is not a sentence. The phrase the
    rule was written for - सम्बन्धित व्यक्ति - is still caught and still swapped."""
    from pipeline import script as script_mod

    pattern = script_mod._word('सम्बन्धित व्यक्ति')
    assert pattern.search('सम्बन्धित व्यक्तिले निवेदन दिन सक्छ।')
    assert not pattern.search('शरीरसँग सम्बन्धित कुरा हो।')

    swapped = repair._swap_unless_defined(pattern, 'सम्बन्धित मान्छे',
                                          'सम्बन्धित व्यक्तिले निवेदन दिन सक्छ।')
    assert swapped == 'सम्बन्धित मान्छेले निवेदन दिन सक्छ।', swapped

    line = 'शारीरिक भनेको मानिसको शरीरसँग सम्बन्धित कुरा हो।'
    assert repair._swap_unless_defined(pattern, 'सम्बन्धित मान्छे', line) == line


def test_the_close_repair_leaves_one_line_so_the_file_can_be_read_back():
    """धारा २२, run 50561035964: the close repair blanked the lines after the ask, a blank line
    is not a line, and the file the repairer wrote could not be loaded again - the run died
    with "card 5 (phrase) line 2 needs text" instead of the real reason."""
    from pipeline import script as script_mod
    from pipeline import story as story_mod

    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 3.0,
         'beats': [{'text': 'पहिलो लाइन।', 'at': 0.2}]},
        {'type': 'phrase', 'in': 3.0, 'out': 8.0,
         'beats': [{'text': 'यो नियम सबै मान्छेका लागि हो।', 'at': 3.2},
                   {'text': 'दोस्रो लाइन।', 'at': 5.0}]},
    ]
    story = {'id': 'dhara99', 'article': {'number': '३०'}, 'cards': cards,
             'sound': {'hits': []}, 'gate': {'enabled': True, 'line': 'कमेन्टमा लेख्नुस्।'}}
    story_mod._check_card('t', 1, cards[1])
    # what the close repair does now: the ask is the only line left
    beats = script_mod.beats(cards[1])
    beats[0]['text'] = 'कमेन्टमा लेख्नुस्।'
    del beats[1:]
    story_mod._check_card('t', 1, cards[1])
    assert [b['text'] for b in cards[1]['beats']] == ['कमेन्टमा लेख्नुस्।']


def test_the_ideographic_full_stop_becomes_the_danda_when_the_story_is_written():
    """धारा २२, run 50561035964: the model ended four lines with 。 (U+3002) instead of the
    danda, the sentence rule saw no full stop, and the repairer merged cards to finish
    sentences that were already finished."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        'write_script', str(ROOT / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._nepali_punct('पुलिसले तिमीलाई पिट्न मिल्दैन\u3002') == 'पुलिसले तिमीलाई पिट्न मिल्दैन\u0964'
    assert mod._nepali_punct('पहिलो\u0964 दोस्रो\u0964') == 'पहिलो\u0964 दोस्रो\u0964', 'a danda is left alone'


def test_the_writer_is_told_the_exact_card_count_and_the_two_cards_that_never_merge():
    """main 2026-12-20, main's instruction: ३०, २५ and २६ all died on the same shape - a card
    count the rule would not accept. The writer is told the number up front now, and that the
    quote card and the card announcing it are each their own card."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('write_script', str(ROOT / 'scripts' / 'write_script.py'))
    ws = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ws)
    from pipeline import script as script_mod
    assert '{write_cards}' in ws.PROMPT and '{total_cards}' in ws.PROMPT
    assert 'उद्धरणको कार्ड र त्यो भन्ने कार्ड' in ws.PROMPT
    article = {'clause': 'धारा २५(१)', 'number': '२५',
               'quote': 'प्रत्येक नागरिकलाई कानूनको अधीनमा रही सम्पत्ति आर्जन गर्ने हक हुनेछ।'}
    for steps in ([], [{'text': 'निवेदन दिनु', 'from': 'कानूनको अधीनमा'}]):
        want, total = ws.writer_card_count(article, steps)
        lo, hi = script_mod.SPOKEN_CARDS
        assert lo <= total <= hi, (steps, want, total)
        assert want >= 2
    text = ws.PROMPT.format(write_cards=5, total_cards=8, number='२५', heading='सम्पत्ति',
                            why='जग्गा')
    assert 'ठ्याक्कै 5 कार्ड' in text and 'जम्मा 8 बोलिने कार्ड' in text


def test_a_merge_that_would_leave_too_few_cards_is_refused():
    """main 2026-12-20, main's instruction: the merge must refuse to cross the minimum rather
    than do it and let the check fail afterwards. धारा २६ merged from seven spoken cards to
    six and the reel spent a Kaggle join before step 7 refused it."""
    from pipeline import script as script_mod
    cards = [{'type': 'phrase', 'in': float(i), 'out': float(i) + 1.0,
              'beats': [{'text': 'लाइन %d हो।' % i, 'at': float(i) + 0.1}]} for i in range(6)]
    cards.insert(3, {'type': 'law', 'in': 3.5, 'out': 4.5,
                     'beats': [{'text': '"धारा"', 'at': 3.6}]})
    cards.append({'type': 'end', 'in': 9.0, 'out': 10.0, 'beats': []})
    story = {'id': 'dhara98', 'article': {'number': '२८'}, 'cards': cards, 'sound': {'hits': []}}
    assert len(script_mod.spoken(story)) == script_mod.SPOKEN_CARDS[0], 'the fixture sits on the floor'
    said = []
    assert repair.merge_for_timing(story, [1], write=False, log=said.append) == []
    assert len(script_mod.spoken(story)) == script_mod.SPOKEN_CARDS[0], 'nothing was merged away'
    assert any('cannot be merged' in line for line in said), said


def _writer():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        'write_script', str(Path(__file__).resolve().parent.parent / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_written_retry_rewrites_only_the_card_that_reads_like_a_law():
    """main 2026-12-21: धारा २७ stopped because card 1 used "छैनन्". The repairer cannot write a
    line, so the run stopped and the article was burned; the model is asked for that one line."""
    mod = _writer()
    story = {'cards': [
        {'type': 'phrase', 'beats': [{'text': 'यहाँ पुजा गर्ने अधिकार छैनन्।', 'at': 0.1}]},
        {'type': 'law', 'beats': [{'text': '"धारा २७"', 'at': 0.1}]},
        {'type': 'end', 'beats': [{'text': 'के गर्ने?', 'at': 0.1}]},
    ]}
    quote_before = [b['text'] for b in story['cards'][1]['beats']]

    def fake_ask(prompt, key):
        return ({'line': 'यहाँ पुजा गर्न पाइँदैन।'}, 'fake-model')

    assert mod.written_retry(story, {'number': '२७'}, 'k', ask_fn=fake_ask) is True
    assert story['cards'][0]['beats'][0]['text'] == 'यहाँ पुजा गर्न पाइँदैन।'
    assert [b['text'] for b in story['cards'][1]['beats']] == quote_before, 'the quote was rewritten'


def test_the_written_retry_refuses_a_line_that_is_still_written_nepali():
    mod = _writer()
    story = {'cards': [{'type': 'phrase', 'beats': [{'text': 'गर्न पाइने छैनन्।', 'at': 0.1}]}]}
    before = [b['text'] for b in story['cards'][0]['beats']]
    got = mod.written_retry(story, {'number': '२७'}, 'k',
                            ask_fn=lambda p, k: ({'line': 'त्यहाँ पुजा गर्ने अधिकार छैनन्।'}, 'm'))
    assert got is False
    assert [b['text'] for b in story['cards'][0]['beats']] == before, 'a refused line is not written'
