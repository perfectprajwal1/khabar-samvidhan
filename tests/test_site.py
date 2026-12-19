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


def test_a_step_that_only_says_the_rule_again_fails():
    """main 2026-12-19: a step tells someone what to do next; restating the right is not a step."""
    from pipeline import script
    cards = [
        {'type': 'phrase', 'in': 0.0, 'out': 2.0, 'beats': [{'text': 'तिम्रो काममा के भयो?', 'at': 0.1}]},
        {'type': 'law', 'in': 2.0, 'out': 5.0, 'kicker': 'धारा २४(४)',
         'beats': [{'text': '"जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा कुनै प्रकारको भेदभाव '
                            'गर्न पाइने छैन ।"', 'at': 2.1}]},
        {'type': 'phrase', 'in': 5.0, 'out': 7.0,
         'beats': [{'text': 'भेदभाव भनेको फरक व्यवहार हो।', 'at': 5.1}]},
        {'type': 'phrase', 'in': 7.0, 'out': 10.0,
         'steps': [{'text': 'काममा जातको आधारमा फरक व्यवहार गर्न पाइँदैन।',
                    'from': 'कार्यस्थलमा कुनै प्रकारको भेदभाव गर्न पाइने छैन'}],
         'beats': [{'text': 'अब के गर्ने?', 'at': 7.1},
                   {'text': 'काममा जातको आधारमा फरक व्यवहार गर्न पाइँदैन।', 'at': 8.0}]},
        {'type': 'phrase', 'in': 10.0, 'out': 12.0,
         'beats': [{'text': 'तिमी के गर्छौ? कमेन्ट गर्नुस।', 'at': 10.1}]},
        {'type': 'end', 'in': 12.0, 'out': 13.0}]
    story = {'id': 't', 'source_article': '२४', 'article': {'number': 'धारा २४'},
             'cards': cards}
    probs = [p for p in script.problems(story) if p.code == 'steps']
    assert probs and 'does not tell the reader to do anything' in probs[0].message
