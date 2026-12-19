"""Instagram and Threads beside Buffer: no double post, no post without a receipt."""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORKFLOW = ROOT / '.github' / 'workflows' / 'auto-reel.yml'


def mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'meta_publish', str(ROOT / 'scripts' / 'meta_publish.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def story_dir(tmp_path, number='३६', caption='धारा ३६ को कथा।'):
    d = tmp_path / 'dhara36'
    d.mkdir()
    (d / 'story.json').write_text(json.dumps(
        {'id': 'dhara36', 'caption': caption,
         'article': {'number': 'धारा %s' % number, 'heading': 'खाद्य सम्बन्धी हक'}},
        ensure_ascii=False), encoding='utf-8')
    return d


def test_facebook_is_not_in_the_meta_path():
    assert mod().NETWORKS == ('instagram', 'threads')
    source = (ROOT / 'scripts' / 'meta_publish.py').read_text(encoding='utf-8')
    assert 'video_reels' not in source, 'Facebook posting must stay on Buffer'


def test_the_caption_is_the_storys_own_with_the_gate_line():
    m = mod()
    story = {'caption': 'धारा ३६ को कथा।'}
    got = m.caption_for(story)
    gate = json.loads((ROOT / 'assets' / 'gate.json').read_text(encoding='utf-8'))
    assert got.startswith('धारा ३६ को कथा।')
    assert gate['line'] in got
    assert m.caption_for({'caption': got}) == got, 'the line is never appended twice'


def test_threads_caption_is_cut_inside_the_limit_and_keeps_the_brand():
    m = mod()
    long = 'क ' * 400
    out = m.fit_threads(long)
    assert len(out) <= m.THREADS_LIMIT
    assert '#khabarminutenepal' in out
    assert m.fit_threads('छोटो') == 'छोटो'


def test_a_missing_threads_token_skips_and_says_so(tmp_path, monkeypatch, capsys):
    m = mod()
    monkeypatch.setattr(m, 'LEDGER', tmp_path / 'posted.json')
    monkeypatch.setattr(m, 'RECEIPTS', tmp_path / 'receipts')
    monkeypatch.setenv('IG_TOKEN', '')
    monkeypatch.delenv('THREADS_TOKEN', raising=False)
    code = m.run(str(story_dir(tmp_path)), 'https://example.invalid/x.mp4')
    out = capsys.readouterr().out
    assert code == 0, 'a missing token is not a failure'
    assert 'no token in THREADS_TOKEN, skipped' in out


def test_a_channel_already_in_the_ledger_is_not_sent_again(tmp_path, monkeypatch, capsys):
    m = mod()
    ledger = tmp_path / 'posted.json'
    ledger.write_text(json.dumps({'posts': [{'article': '३६', 'posted': ['instagram'],
                                             'unknown': [], 'due': []}]}, ensure_ascii=False),
                      encoding='utf-8')
    monkeypatch.setattr(m, 'LEDGER', ledger)
    monkeypatch.setattr(m, 'RECEIPTS', tmp_path / 'receipts')
    monkeypatch.setenv('IG_TOKEN', 'token')
    monkeypatch.delenv('THREADS_TOKEN', raising=False)
    code = m.run(str(story_dir(tmp_path)), 'https://example.invalid/x.mp4')
    assert code == 0
    assert 'already recorded for article ३६' in capsys.readouterr().out


def test_a_receipt_that_says_sent_blocks_a_retry(tmp_path, monkeypatch, capsys):
    m = mod()
    monkeypatch.setattr(m, 'LEDGER', tmp_path / 'posted.json')
    monkeypatch.setattr(m, 'RECEIPTS', tmp_path / 'receipts')
    monkeypatch.setenv('IG_TOKEN', 'token')
    monkeypatch.delenv('THREADS_TOKEN', raising=False)
    d = story_dir(tmp_path)
    m.receipt('३६', 'instagram', stage='before_publish')
    code = m.run(str(d), 'https://example.invalid/x.mp4')
    out = capsys.readouterr().out
    assert 'a receipt says this was already sent' in out
    assert code == 1
    row = [r for r in json.loads((tmp_path / 'posted.json').read_text(encoding='utf-8'))['posts']
           if r['article'] == '३६'][0]
    assert 'instagram' in row['unknown'], 'an unsure send is recorded as unknown, never as posted'


def test_the_workflow_runs_it_after_the_buffer_publish():
    steps = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))['jobs']['reel']['steps']
    names = [str(s.get('name') or '') for s in steps]
    meta = [i for i, n in enumerate(names) if 'meta_publish' in str(steps[i].get('run') or '')]
    assert meta, 'the workflow never calls meta_publish.py'
    publish = [i for i, n in enumerate(names) if n.startswith('9. Publish')]
    assert publish and meta[0] > publish[0], 'the Meta path runs after the Buffer path'
    assert 'THREADS_TOKEN' in str(steps[meta[0]].get('env') or {})
