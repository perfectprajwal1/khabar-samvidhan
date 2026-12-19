# -*- coding: utf-8 -*-
"""A clause too long for one law card is set over more than one, never shortened."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import script  # noqa: E402

spec = importlib.util.spec_from_file_location('ws_under_test', str(ROOT / 'scripts' / 'write_script.py'))
ws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ws)

ARTICLE_43 = {
    'number': '४३', 'clause': 'धारा ४३', 'heading': 'सामाजिक सुरक्षाको हक',
    'quote': ('आर्थिक रूपले विपन्न, अशक्त र असहाय अवस्थामा रहेका, असहाय एकल महिला, अपाङ्गता '
              'भएका, बालबालिका, आफ्नो हेरचाह आफैं गर्न नसक्ने तथा लोपोन्मुख जातिका नागरिकलाई '
              'कानून बमोजिम सामाजिक सुरक्षाको हक हुनेछ ।'),
    'why': 'बिरामी परेर काम गर्न नसक्ने मान्छेलाई राज्यले सघाउँछ',
}
ARTICLE_24 = {
    'number': '२४', 'clause': 'धारा २४(४)', 'heading': 'जातीय भेदभाव',
    'quote': 'जातीय आधारमा छुवाछूत गरी वा नगरी कार्यस्थलमा कुनै प्रकारको भेदभाव गर्न पाइने छैन ।',
    'why': 'काममा जात सोधेर फरक व्यवहार गरियो',
}


def story_for(article):
    lines = ['तिमी बिरामी पर्यौ, काम गर्न सकेनौ?', 'राज्यले सघाउँछ भन्ने सुनेको छौ?',
             'यो कुरा सबैले जान्नुपर्छ।', 'तिमीलाई पनि त्यही हक छ।',
             'यस्तो बेला तिमी कसरी साथ दिन सक्छौ?']
    return ws.build_story('t', article, lines, 'क्याप्सन।')


def test_a_long_clause_is_set_over_two_cards():
    story = story_for(ARTICLE_43)
    laws = [c for c in story['cards'] if c.get('type') == 'law']
    assert len(laws) == 2
    joined = ' '.join(script.card_text(c) for c in laws)
    assert script.bare(joined) == script.bare(ARTICLE_43['quote'])
    beats = [b['text'] for c in laws for b in c['beats']]
    assert ''.join(beats).count('"') == 2
    assert beats[0].startswith('"') and beats[-1].endswith('"')


def test_a_short_clause_stays_on_one_card():
    story = story_for(ARTICLE_24)
    assert len([c for c in story['cards'] if c.get('type') == 'law']) == 1


def test_the_quote_check_reads_the_two_cards_as_one_clause():
    story = story_for(ARTICLE_43)
    story['id'] = 'dhara43'
    codes = [p.code for p in script.problems(story)]
    assert 'quote' not in codes, codes
    assert 'marks' not in codes, codes


def test_a_wrong_word_in_the_second_card_is_still_caught():
    story = story_for(ARTICLE_43)
    story['id'] = 'dhara43'
    laws = [c for c in story['cards'] if c.get('type') == 'law']
    laws[1]['beats'][0]['text'] = laws[1]['beats'][0]['text'].replace('सामाजिक', 'सामाजीक')
    codes = [p.code for p in script.problems(story)]
    assert 'quote' in codes, codes
