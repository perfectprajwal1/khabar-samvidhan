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


def test_an_instagram_login_token_is_read_from_its_own_me(monkeypatch):
    m = mod()
    calls = []

    def fake(url, token, data=None, params=None):
        calls.append(url)
        assert url.startswith(m.IG), 'an IGAA token goes to graph.instagram.com, nowhere else'
        return {'id': '28366796876348956', 'username': 'khabarminutenepal'}

    monkeypatch.setattr(m, 'request', fake)
    who = m.instagram_identity('IGAAexample')
    assert who['id'] == '28366796876348956'
    assert who['host'] == m.IG and who['token'] == 'IGAAexample'
    assert len(calls) == 1


def test_a_facebook_login_token_is_published_through_the_page(monkeypatch):
    """The token in this repo is EAA: its Instagram account is the Page's, with the Page token."""
    m = mod()

    def fake(url, token, data=None, params=None):
        assert url.startswith(m.FB), 'an EAA token is never sent to graph.instagram.com'
        fields = str((params or {}).get('fields') or '')
        if url.endswith('/me'):
            return {'id': '99001', 'name': 'Prajwal Karki'}
        if '/99001/media' in url:
            raise m.MetaError('Object with ID \'me\' does not exist')
        if '/me/accounts' in url:
            return {'data': [{'id': m.PAGE_ID, 'name': 'Khabar Minute'}]}
        if fields == 'access_token':
            return {'access_token': 'PAGETOKEN'}
        if 'instagram_business_account' in fields:
            return {'instagram_business_account': {'id': '17841400000000001'}}
        raise AssertionError('unexpected call %s %s' % (url, params))

    monkeypatch.setattr(m, 'request', fake)
    who = m.instagram_identity('EAAexample')
    assert who['id'] == '17841400000000001'
    assert who['host'] == m.FB
    assert who['token'] == 'PAGETOKEN', 'the post is made with the Page token, not the person\'s'
    assert 'Page' in who['via']


def test_a_failure_before_any_post_leaves_no_receipt_and_no_unknown(tmp_path, monkeypatch, capsys):
    m = mod()
    monkeypatch.setattr(m, 'LEDGER', tmp_path / 'posted.json')
    monkeypatch.setattr(m, 'RECEIPTS', tmp_path / 'receipts')
    monkeypatch.setenv('IG_TOKEN', 'EAAexample')
    monkeypatch.delenv('THREADS_TOKEN', raising=False)

    def fake(url, token, data=None, params=None):
        raise m.MetaError("Object with ID 'me' does not exist")

    monkeypatch.setattr(m, 'request', fake)
    code = m.run(str(story_dir(tmp_path)), 'https://example.invalid/x.mp4')
    out = capsys.readouterr().out
    assert code == 1
    assert 'nothing was sent' in out, 'an account that cannot be resolved has posted nothing'
    assert not (tmp_path / 'receipts').exists() or not list((tmp_path / 'receipts').iterdir())
    ledger = tmp_path / 'posted.json'
    rows = json.loads(ledger.read_text(encoding='utf-8'))['posts'] if ledger.exists() else []
    assert all('instagram' not in (r.get('unknown') or []) for r in rows)


def test_the_receipt_commit_step_runs_after_a_failure():
    steps = yaml.safe_load(
        (ROOT / '.github' / 'workflows' / 'meta-publish.yml').read_text(encoding='utf-8'))['jobs'][
            'post']['steps']
    keep = [s for s in steps if str(s.get('name') or '').startswith('Keep the ledger')]
    assert keep, 'the receipts are never committed'
    assert 'always()' in str(keep[0].get('if')), \
        'a failed run must still commit its receipt, or the next run cannot tell what it did'


def test_a_read_is_a_get_with_the_token_in_the_query(monkeypatch):
    """A token in the body made every read a POST; Meta refuses a POST to /me."""
    import urllib.request as urlreq
    m = mod()
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"id": "1"}'

    def fake_urlopen(req, timeout=None):
        seen['method'] = req.get_method()
        seen['url'] = req.full_url
        seen['body'] = req.data
        return Resp()

    monkeypatch.setattr(urlreq, 'urlopen', fake_urlopen)
    m.request(m.FB + '/me', 'TOKEN', params={'fields': 'id'})
    assert seen['method'] == 'GET'
    assert 'access_token=TOKEN' in seen['url'] and 'fields=id' in seen['url']
    assert seen['body'] is None

    m.request(m.FB + '/123/media', 'TOKEN', data={'media_type': 'REELS'})
    assert seen['method'] == 'POST'
    assert b'access_token=TOKEN' in seen['body'], 'a write carries the token in the body'
    assert 'access_token' not in seen['url']


def test_a_posted_reel_reports_its_own_url(monkeypatch, capsys):
    m = mod()

    def fake(url, token, data=None, params=None):
        if url.endswith('/media'):
            return {'id': 'CONTAINER1'}
        if 'status_code' in str(params or {}):
            return {'status_code': 'FINISHED'}
        if url.endswith('/media_publish'):
            return {'id': 'MEDIA9'}
        if url.endswith('/MEDIA9'):
            return {'permalink': 'https://www.instagram.com/reel/ABC123/'}
        raise AssertionError(url)

    monkeypatch.setattr(m, 'request', fake)
    who = {'host': m.IG, 'id': '28366', 'name': 'khabarminutenepal', 'token': 'IGAA', 'via': 'x'}
    assert m.publish_instagram(who, 'caption', 'https://example.invalid/x.mp4') == 'MEDIA9'
    out = capsys.readouterr().out
    assert 'container CONTAINER1' in out, 'the container is named, so a stuck poll can be read'
    assert 'https://www.instagram.com/reel/ABC123/' in out
