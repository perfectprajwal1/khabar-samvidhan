"""The article bank: every quote is the printed clause, and the law card can set it.

These tests run the check that a run runs (`scripts/verify_articles.py`), and then break
the bank on purpose to prove the check bites: a quote with one wrong character, a quote
that is not in the source at all, and an article marked not usable that still carries one.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'verify_articles.py'
QUEUE = ROOT / 'articles.json'


def verify(queue=None):
    args = [sys.executable, str(SCRIPT)]
    if queue is not None:
        args += ['--queue', str(queue)]
    out = subprocess.run(args, capture_output=True, text=True)
    return out.returncode, out.stdout + out.stderr


def test_the_bank_passes_its_own_check():
    code, out = verify()
    assert code == 0, out
    assert 'VERIFY PASSED' in out


def test_every_usable_quote_is_in_the_source_and_the_card_holds_it():
    queue = json.loads(QUEUE.read_text(encoding='utf-8'))
    usable = [a for a in queue['articles'] if a.get('quote')]
    assert usable, 'the bank has no usable article'
    for art in usable:
        assert art.get('clause'), art['number']
        assert len(art['quote']) > 20, art['number']


def test_a_quote_with_one_wrong_character_fails(tmp_path):
    """The check compares characters, not words: one letter is enough to stop a run."""
    queue = json.loads(QUEUE.read_text(encoding='utf-8'))
    art = next(a for a in queue['articles'] if a.get('quote'))
    quote = art['quote']
    at = quote.index(' ') + 1
    art['quote'] = quote[:at] + ('क' if quote[at] != 'क' else 'ख') + quote[at + 1:]
    bad = tmp_path / 'articles.json'
    bad.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    code, out = verify(bad)
    assert code == 1, out
    assert 'character for character' in out, out


def test_a_quote_that_is_not_in_the_source_fails(tmp_path):
    queue = json.loads(QUEUE.read_text(encoding='utf-8'))
    art = next(a for a in queue['articles'] if a.get('quote'))
    art['quote'] = 'प्रत्येक नागरिकलाई यो संविधानले नदिएको हक हुनेछ ।'
    bad = tmp_path / 'articles.json'
    bad.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    code, out = verify(bad)
    assert code == 1, out
    assert 'not in the source text' in out, out


def test_a_heading_that_is_not_printed_that_way_fails(tmp_path):
    queue = json.loads(QUEUE.read_text(encoding='utf-8'))
    art = next(a for a in queue['articles'] if a.get('quote'))
    art['heading'] = 'केही अरू शीर्षक'
    bad = tmp_path / 'articles.json'
    bad.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    code, out = verify(bad)
    assert code == 1, out
    assert 'heading is not printed' in out, out


def test_an_article_marked_not_usable_must_say_why_and_carry_no_quote(tmp_path):
    queue = json.loads(QUEUE.read_text(encoding='utf-8'))
    # every article in the bank carries a quote now, so this makes one not usable on purpose
    art = queue['articles'][0]
    art['usable'] = False
    art['reason'] = 'marked not usable for this test'
    art['quote'] = 'कुनै पनि नागरिकलाई देश निकाला गरिने छैन ।'
    bad = tmp_path / 'articles.json'
    bad.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    code, out = verify(bad)
    assert code == 1, out
    assert 'marked not usable but carries a quote' in out, out


def test_the_queue_skips_a_not_usable_article_instead_of_stalling(tmp_path, monkeypatch):
    """pick_article only hands over an article that has a quote, so a flagged article is
    passed over and the chain keeps running."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'pick', str(ROOT / 'scripts' / 'pick_article.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    queue = tmp_path / 'articles.json'
    queue.write_text(json.dumps({'used': [], 'articles': [
        {'number': '२७', 'heading': 'h', 'usable': False, 'reason': 'too long'},
        {'number': '२८', 'heading': 'h2', 'clause': 'धारा २८', 'quote': 'q'},
    ]}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(mod, 'QUEUE', queue)
    assert mod.main(['--peek']) == 0
    picked = json.loads(queue.read_text(encoding='utf-8'))
    assert picked['articles'][0].get('quote') is None


def test_the_skip_line_never_touches_stdout(capsys):
    """main 2026-12-21: the picker's "skipped N articles" line went to stdout, which is the pick
    itself - the workflow reads it as JSON. One skipped article made every run die at the parse,
    and each death released the article it had picked, so the bug ate the queue one article per
    run. Diagnostics go to stderr; stdout stays the pick."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    import pick_article as pa
    queue = {'articles': [{'number': '२५', 'quote': 'x'}, {'number': '३३', 'quote': 'y'}],
             'used': [], 'fails': {'२५': 3}, 'claims': {}}
    left = pa.ready(queue)
    out, err = capsys.readouterr()
    assert out == '', 'stdout must be the pick and nothing else'
    assert 'skipped 1 article(s)' in err
    assert [a['number'] for a in left] == ['३३']


def test_a_run_that_died_in_the_pick_releases_nothing():
    """The release step counts a failure against the article it releases, so it must only run for
    a run that actually picked one."""
    import yaml
    steps = yaml.safe_load((ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(
        encoding='utf-8'))['jobs']['reel']['steps']
    release = next(s for s in steps if str(s.get('name') or '').startswith('11. Release'))
    assert "steps.pick.outputs.number != ''" in str(release.get('if')), release.get('if')
