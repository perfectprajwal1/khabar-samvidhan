"""The comment gate: one sentence, one link, and the article text a reply carries."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINE = 'संविधानको धारा पढ्न कमेन्टमा khabarminute लेख्नुस्।'
LINK = 'https://lawcommission.gov.np/content/13437/the-constitution-of-nepal/'


def bot():
    spec = importlib.util.spec_from_file_location(
        'comments_bot', str(ROOT / 'scripts' / 'comments_bot.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def gate():
    return json.loads((ROOT / 'assets' / 'gate.json').read_text(encoding='utf-8'))


def bank():
    return json.loads((ROOT / 'articles.json').read_text(encoding='utf-8'))['articles']


def test_one_sentence_and_no_promise():
    g = gate()
    assert g['line'] == LINE
    assert g['link'] == LINK
    assert g['enabled'] is False, 'the gate is off until pk says go'
    assert 'promise' not in g, 'nothing may promise a message that no code sends'
    assert 'card' not in g, 'the card line is the same line, not a second one'


def test_the_bot_writes_no_wording_of_its_own():
    source = (ROOT / 'scripts' / 'comments_bot.py').read_text(encoding='utf-8')
    assert 'REPLY_TEXT' not in source
    assert LINE not in source, 'the sentence lives in gate.json, not in the bot'


def test_a_word_comment_gets_the_clauses_and_the_link():
    reply = bot().article_reply('३६')
    article = next(a for a in bank() if a['number'] == '३६')
    for clause in article['clauses']:
        assert clause in reply
    assert reply.rstrip().endswith(LINK)
    assert LINE not in reply, 'never ask again for the word they already typed'


def test_the_first_clause_is_the_quote():
    for article in bank():
        clauses = article.get('clauses')
        if clauses:
            assert clauses[0] == article['quote'], article['number']


def test_a_post_finds_its_article_by_its_caption():
    b = bot()
    story = json.loads((ROOT / 'stories' / 'dhara37' / 'story.json').read_text(encoding='utf-8'))
    assert b.article_for_caption(story['caption']) == '३७'
    assert b.article_for_caption('केही अरू कुरा') == ''
    assert b.article_for_caption('') == ''
