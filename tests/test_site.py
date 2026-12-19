"""The channel page: newest first, every article's own text, and nothing typed by hand."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / 'scripts' / path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_page_is_newest_first_and_carries_the_articles_own_text():
    site = load('site', 'site.py')
    data = {'entries': [
        {'number': '३१', 'clause': 'धारा ३१(२)', 'heading': 'शिक्षा', 'quote': 'पुरानो उद्धरण ।',
         'meaning': 'अर्थ।', 'steps': [], 'reel': '', 'date': '2026-12-16'},
        {'number': '२४', 'clause': 'धारा २४(४)', 'heading': 'भेदभाव', 'quote': 'नयाँ उद्धरण ।',
         'meaning': 'अर्थ।', 'date': '2026-12-19',
         'steps': [{'text': 'काममा भेदभाव गर्न पाइँदैन।', 'from': 'भेदभाव गर्न पाइने छैन'}],
         'reel': 'https://example.test/run-1.mp4'}]}
    page = site.render(data)
    assert page.index('नयाँ उद्धरण') < page.index('पुरानो उद्धरण')
    assert 'अब के गर्ने?' in page and 'काममा भेदभाव गर्न पाइँदैन।' in page
    assert 'class="reel"' in page
    assert 'हरेक दिन दुई' in page


def test_an_article_without_steps_gets_no_steps_block():
    site = load('site', 'site.py')
    page = site.render({'entries': [{'number': '३१', 'clause': 'c', 'heading': 'h',
                                     'quote': 'q', 'meaning': 'm', 'steps': [], 'reel': '',
                                     'date': '2026-12-16'}]})
    assert 'अब के गर्ने?' not in page


def test_a_covered_entry_is_made_from_the_story_itself():
    cover = load('cover', 'cover.py')
    story = {'source_article': '२४', 'article': {'citation': 'नेपालको संविधान · भाग ३ · धारा २४(४)',
                                                 'heading': 'भेदभाव'},
             'cards': [{'type': 'law', 'beats': [{'text': '"जातीय आधारमा भेदभाव गर्न पाइने छैन ।"'}]},
                       {'type': 'phrase', 'beats': [{'text': 'भेदभाव भनेको फरक व्यवहार हो।'}]},
                       {'type': 'phrase', 'steps': [{'text': 'काममा भेदभाव गर्न पाइँदैन।',
                                                     'from': 'भेदभाव गर्न पाइने छैन'}],
                        'beats': [{'text': 'अब के गर्ने?'}]},
                       {'type': 'end', 'in': 9.0, 'out': 10.0}]}
    entry = cover.entry_from(story, reel='https://example.test/r.mp4')
    assert entry['quote'] == 'जातीय आधारमा भेदभाव गर्न पाइने छैन ।'
    assert entry['meaning'] == 'भेदभाव भनेको फरक व्यवहार हो।'
    assert entry['steps'][0]['from'] == 'भेदभाव गर्न पाइने छैन'
    assert entry['reel'].endswith('r.mp4')
