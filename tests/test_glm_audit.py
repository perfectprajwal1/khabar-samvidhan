# -*- coding: utf-8 -*-
"""The four defects GLM's audit of the chain found, one test each.

1. ask() accepted any JSON the model returned; a list crashed the call sites that read keys.
2. A zero-card answer turned the quote card into the closing card.
3. A failed transcriber left the last take's heard.json to be used against a new voice.
4. An article number with no spoken form built a blank card that passed every gate.
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import script as script_mod, story as story_mod  # noqa: E402


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


write_script = load_script('write_script_under_test', ROOT / 'scripts' / 'write_script.py')
voice = load_script('voice_under_test', ROOT / 'scripts' / 'voice.py')

ARTICLE = {
    'number': '२४', 'clause': 'धारा २४(४)', 'heading': 'जातीय भेदभाव',
    'quote': 'जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा कुनै प्रकारको भेदभाव गर्न पाइने छैन ।',
}


class FakeResponse:
    def __init__(self, text):
        self._body = json.dumps({'candidates': [{'content': {'parts': [{'text': text}]}}]})

    def read(self):
        return self._body.encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_model_that_answers_with_a_list_is_a_failed_model(monkeypatch):
    """ask() moves to the next model instead of handing a list to the caller."""
    answers = ['[{"line": "x"}]', '{"cards": ["क"], "caption": "c"}']

    def fake_urlopen(req, timeout=None):
        return FakeResponse(answers.pop(0))

    monkeypatch.setattr(write_script.urllib.request, 'urlopen', fake_urlopen)
    data, model = write_script.ask('prompt', 'key')
    assert data == {'cards': ['क'], 'caption': 'c'}
    assert model == write_script.MODELS[1]


def test_an_empty_answer_never_touches_the_quote_card(monkeypatch, tmp_path):
    """No cards means a stop, not a closing line on the article's own words."""
    monkeypatch.setenv('GEMINI_API_KEY', 'key')
    monkeypatch.setattr(write_script, 'ask', lambda prompt, key: ({'cards': []}, 'model'))
    rc = write_script.main([str(tmp_path / 'story')])
    assert rc == 1
    assert not (tmp_path / 'story' / 'story.json').exists()


def test_build_story_refuses_to_close_on_the_quote_card():
    with pytest.raises(story_mod.StoryError) as exc:
        write_script.build_story('t', ARTICLE, [], 'caption')
    assert 'quote' in str(exc.value)


def test_a_new_take_drops_the_old_word_times(monkeypatch, tmp_path):
    """A stale heard.json belongs to the old take and would cut the new cards on it."""
    story_dir = tmp_path / 'story'
    story_dir.mkdir()
    shutil.copy(ROOT / 'stories' / 'dhara37' / 'story.json', story_dir / 'story.json')
    (story_dir / 'voice.ogg').write_bytes(b'')
    (story_dir / 'heard.json').write_text('[]', encoding='utf-8')
    monkeypatch.setenv('GEMINI_API_KEY', 'key')

    def boom(text, key, model):
        raise RuntimeError('no audio this run')

    monkeypatch.setattr(voice, 'synth', boom)
    assert voice.main([str(story_dir)]) == 1
    assert not (story_dir / 'heard.json').exists()


def test_an_article_number_with_no_spoken_form_stops_instead_of_blank():
    assert script_mod.lead_line('२४') == 'धारा चौबीस, हाम्रो संविधानमा यस्तो छ।'
    with pytest.raises(story_mod.StoryError):
        script_mod.lead_line('४७')


def test_the_writer_repairs_an_opening_that_names_the_article(monkeypatch, tmp_path):
    """Forced bad opening: the writer asks for a new first line and writes it into the story."""
    monkeypatch.setenv('GEMINI_API_KEY', 'key')
    article = dict(ARTICLE, why='काममा भेदभाव')
    bad = ['धारा चौबीस, हाम्रो संविधानमा यस्तो छ।',
           'तिमी काममा गयौ, तिमीलाई पर बस्न भने।',
           'यसो गर्न पाइन्छ त?',
           'भेदभाव भनेको उस्तै अवस्थामा फरक व्यवहार गर्नु हो।',
           'तिमीलाई जातकै कारण काममा छुट्याउन पाइँदैन।',
           'यो कुरा सबैले जान्नुपर्छ।',
           'तिमीलाई पनि त्यही हक छ।',
           'यस्तो बेला तिमी कसरी साथ दिन सक्छौ?']

    def fake_ask(prompt, key):
        if 'पहिलो वाक्य' in prompt:                  # the opening retry
            return {'line': 'तिमीलाई जात सोधेर काम दिएनन्?'}, 'model'
        return {'cards': bad, 'caption': 'क्याप्सन।'}, 'model'

    monkeypatch.setattr(write_script, 'ask', fake_ask)
    monkeypatch.setattr(write_script, 'ask_steps', lambda art, key: [])
    out = tmp_path / 'dhara24'
    write_script.main([str(out), '--article', json.dumps(article, ensure_ascii=False)])
    story = json.loads((out / 'story.json').read_text(encoding='utf-8'))
    first = story['cards'][0]['beats'][0]['text']
    assert 'धारा' not in first and 'हाम्रो संविधानमा' not in first, first
    assert first == 'तिमीलाई जात सोधेर काम दिएनन्?'
