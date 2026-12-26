"""The posting side: the lead that gives main time to read a reel, and the report it reads."""
import datetime
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load_publish():
    spec = importlib.util.spec_from_file_location('publish', str(ROOT / 'scripts' / 'publish.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_post_is_never_scheduled_sooner_than_the_lead(monkeypatch):
    """main 2026-12-19: main reads every reel, so a post always has a window before it is live."""
    publish = load_publish()
    now = datetime.datetime(2026, 12, 19, 2, 0, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(publish.chain, 'next_slot',
                        lambda now=None: now + datetime.timedelta(minutes=20))
    assert publish.due_time(now) == now + datetime.timedelta(hours=publish.LEAD_HOURS)


def test_the_slot_is_kept_when_it_is_further_out_than_the_lead(monkeypatch):
    publish = load_publish()
    now = datetime.datetime(2026, 12, 19, 2, 0, tzinfo=datetime.timezone.utc)
    slot = now + datetime.timedelta(hours=7)
    monkeypatch.setattr(publish.chain, 'next_slot', lambda now=None: slot)
    assert publish.due_time(now) == slot


def _fake_buffer(monkeypatch, publish, nodes, channels=None):
    monkeypatch.setattr(publish.buffer_queue, 'org_id', lambda key: 'org')
    monkeypatch.setattr(publish.buffer_queue, 'channels', lambda key, org: channels or [
        {'id': 'fb', 'service': 'facebook', 'isDisconnected': False},
        {'id': 'tt', 'service': 'tiktok', 'isDisconnected': False},
        {'id': 'ig', 'service': 'instagram', 'isDisconnected': False},
        {'id': 'yt', 'service': 'youtube', 'isDisconnected': False}])
    monkeypatch.setattr(publish.buffer_queue, 'posts', lambda key, org: nodes)


def test_the_general_slot_is_read_from_buffers_queue(monkeypatch):
    """main 2026-12-26: the ledger's newest due was 23 Dec, so every slot since then looked free
    and a reel came within one publish of landing on top of article 26's own 27 Dec 08:00 rows.
    The slot is counted against Buffer now, on every channel that takes it."""
    publish = load_publish()
    now = datetime.datetime(2026, 12, 26, 11, 40, tzinfo=datetime.timezone.utc)   # 17:25 NPT
    nodes = [{'channelId': cid, 'status': 'scheduled', 'dueAt': '2026-12-27T02:15:00.000Z'}
             for cid in ('fb', 'tt')]
    _fake_buffer(monkeypatch, publish, nodes)
    at = publish.due_time(now, key='k')
    assert at.astimezone(publish.NPT_LANE).strftime('%Y-%m-%d %H:%M') == '2026-12-27 19:00'


def test_a_slot_free_on_one_channel_but_taken_on_another_is_skipped(monkeypatch):
    """The general slot is shared by Facebook, TikTok and Instagram, so it is free only when none
    of them holds it. A YouTube post does not block it: YouTube has its own lane."""
    publish = load_publish()
    now = datetime.datetime(2026, 12, 26, 11, 40, tzinfo=datetime.timezone.utc)
    nodes = [{'channelId': 'ig', 'status': 'sent', 'dueAt': '2026-12-27T02:15:00.000Z'},
             {'channelId': 'yt', 'status': 'scheduled', 'dueAt': '2026-12-27T13:15:00.000Z'}]
    _fake_buffer(monkeypatch, publish, nodes)
    at = publish.due_time(now, key='k')
    assert at.astimezone(publish.NPT_LANE).strftime('%Y-%m-%d %H:%M') == '2026-12-27 19:00'


def test_a_buffer_that_cannot_answer_leaves_the_ledger_in_charge(monkeypatch):
    """A build must not stop over a read: if Buffer will not answer, the ledger's slot stands."""
    publish = load_publish()
    now = datetime.datetime(2026, 12, 26, 11, 40, tzinfo=datetime.timezone.utc)
    slot = now + datetime.timedelta(hours=7)
    monkeypatch.setattr(publish.chain, 'next_slot', lambda now=None: slot)

    def boom(key):
        raise OSError('buffer is down')

    monkeypatch.setattr(publish.buffer_queue, 'org_id', boom)
    assert publish.due_time(now, key='k') == slot


def test_the_report_carries_every_line_and_the_way_to_pull_it(tmp_path, monkeypatch):
    publish = load_publish()
    monkeypatch.setattr(publish, 'SCHEDULED', tmp_path)
    story = {'caption': 'क्याप्सन', 'article': {'citation': 'धारा २४(४)'},
             'cards': [{'type': 'phrase', 'beats': [{'text': 'पहिलो लाइन।'}]},
                       {'type': 'law', 'beats': [{'text': 'उद्धरण।'}]},
                       {'type': 'phrase', 'beats': [{'text': 'तिमी के गर्छौ?'}]},
                       {'type': 'end', 'in': 9.0, 'out': 10.0}]}
    when = datetime.datetime(2026, 12, 19, 6, 15, tzinfo=datetime.timezone.utc)
    path = publish.write_report(story, 'dhara24', '२४', 'https://example.test/reel.mp4', when,
                                [('tiktok', 'TikTok', 'post-1', 'scheduled')])
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['lines'] == ['पहिलो लाइन।', 'उद्धरण।', 'तिमी के गर्छौ?']
    assert data['due_utc'] == '2026-12-19T06:15:00Z'
    assert data['due_npt'] == '2026-12-19 12:00'
    assert data['posts'][0]['id'] == 'post-1'
    assert data['pull'] == 'python3 scripts/unpost.py --slug dhara24'


def test_pulling_a_post_takes_the_channel_back_off_the_ledger(tmp_path, monkeypatch):
    publish = load_publish()
    ledger = tmp_path / 'posted.json'
    ledger.write_text(json.dumps({'posts': [{'article': '२४', 'posted': ['tiktok', 'youtube'],
                                             'unknown': [], 'due': ['2026-12-19T13:15:00Z']}]}),
                      encoding='utf-8')
    monkeypatch.setattr(publish, 'LEDGER', ledger)
    publish.unrecord('२४', ['tiktok', 'youtube'])
    row = json.loads(ledger.read_text(encoding='utf-8'))['posts'][0]
    assert row['posted'] == []
    assert row['due'] == []


def test_the_close_retry_replaces_a_statement_with_a_question():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'write_script', str(ROOT / 'scripts' / 'write_script.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    story = {'cards': [
        {'type': 'phrase', 'in': 0.0, 'out': 2.0, 'beats': [{'text': 'तिम्रो काममा के भयो?', 'at': 0.1}]},
        {'type': 'phrase', 'in': 2.0, 'out': 4.0, 'beats': [{'text': 'यो नियम सबैको लागि हो।', 'at': 2.1}]},
        {'type': 'end', 'in': 4.0, 'out': 5.0}]}
    article = {'number': 'धारा २४', 'heading': 'h'}
    assert mod.close_retry(story, article, 'k',
                           ask_fn=lambda p, k: ({'line': 'तिमी के गर्छौ?'}, 'm'))
    assert story['cards'][1]['beats'][0]['text'] == 'तिमी के गर्छौ?'
    # a statement back from the model is refused, and the card is left alone
    story2 = {'cards': [dict(c) for c in story['cards']]}
    story2['cards'][1]['beats'] = [{'text': 'यो नियम सबैको लागि हो।', 'at': 2.1}]
    assert not mod.close_retry(story2, article, 'k',
                               ask_fn=lambda p, k: ({'line': 'यो नियम सबैको लागि हो।'}, 'm'))
    assert story2['cards'][1]['beats'][0]['text'] == 'यो नियम सबैको लागि हो।'


def test_youtube_goes_to_the_next_free_8am_not_the_general_slot(monkeypatch):
    """main 2026-12-20: one YouTube post a day, queued as far out as it needs to be, so the
    reel is not lost and the chain is not held by it."""
    publish = load_publish()
    now = datetime.datetime(2026, 12, 19, 18, 0, tzinfo=datetime.timezone.utc)   # 23:45 NPT
    seen = {}

    def fake_youtube(now=None):
        seen['asked'] = now
        return datetime.datetime(2026, 12, 22, 2, 15, tzinfo=datetime.timezone.utc)

    monkeypatch.setattr(publish.chain, 'next_youtube_slot', fake_youtube)
    npt = datetime.timezone(datetime.timedelta(hours=5, minutes=45))
    assert publish.youtube_due_time(now).astimezone(npt).strftime('%Y-%m-%d %H:%M') \
        == '2026-12-22 08:00'
    assert seen['asked'] == now + datetime.timedelta(hours=publish.LEAD_HOURS), \
        'the slot has to be at least the lead away, so main can pull it'


def test_the_channel_list_comes_from_the_repo_not_a_call(tmp_path, monkeypatch):
    """main 2026-12-20: the two lookup calls answer the same thing every pass, so the answer
    lives in the repo and a normal pass pays nothing for it."""
    publish = load_publish()
    cache = tmp_path / 'buffer_channels.json'
    cache.write_text(json.dumps({'channels': [
        {'id': 'c1', 'name': 'Khabar Minute', 'service': 'facebook'}]}), encoding='utf-8')
    monkeypatch.setattr(publish, 'CHANNEL_CACHE', cache)

    def boom(*_a, **_k):
        raise AssertionError('the cache had the channels, so no call should be made')

    monkeypatch.setattr(publish, 'gql', boom)
    out = publish.channels('key')
    assert [c['id'] for c in out] == ['c1']


def test_a_fetch_writes_the_cache_so_the_next_pass_does_not_pay(tmp_path, monkeypatch):
    publish = load_publish()
    cache = tmp_path / 'buffer_channels.json'
    monkeypatch.setattr(publish, 'CHANNEL_CACHE', cache)

    def fake_gql(key, query, variables=None):
        if 'organizations' in query:
            return {'data': {'account': {'organizations': [{'id': 'o1', 'name': 'org'}]}}}
        return {'data': {'channels': [
            {'id': 'c1', 'service': 'tiktok', 'name': 'khabarminute'}]}}

    monkeypatch.setattr(publish, 'gql', fake_gql)
    out = publish.channels('key')
    assert out[0]['id'] == 'c1'
    saved = json.loads(cache.read_text(encoding='utf-8'))
    assert saved['channels'][0]['id'] == 'c1'
    assert saved['fetched_at'].endswith('Z')


def _run_one_pass(monkeypatch, tmp_path, create_post):
    """Run publish.main once over a one-channel account and return the GraphQL calls it made."""
    import types

    publish = load_publish()
    calls = []

    def fake_gql(key, query, variables=None):
        calls.append(query)
        if 'organizations' in query:
            return {'data': {'account': {'organizations': [{'id': 'o1', 'name': 'org'}]}}}
        if 'channels(' in query:
            return {'data': {'channels': [
                {'id': 'c1', 'service': 'tiktok', 'name': 'khabarminute'}]}}
        if 'createPost' in query:
            return {'data': {'createPost': create_post}}
        if 'ReadPost' in query:
            return {'data': {'post': {'id': 'p1', 'status': 'scheduled'}}}
        raise AssertionError(query)

    monkeypatch.setattr(publish, 'gql', fake_gql)
    monkeypatch.setattr(publish, 'CHANNEL_CACHE', tmp_path / 'ch.json')
    monkeypatch.setattr(publish, 'LEDGER', tmp_path / 'posted.json')
    monkeypatch.setattr(publish, 'SCHEDULED', tmp_path / 'scheduled')
    monkeypatch.setattr(publish, 'PLATFORMS', ['tiktok'])
    monkeypatch.setattr(publish, 'story_mod', types.SimpleNamespace(load=lambda p: {
        'caption': 'क्याप्सन', 'article': {'citation': 'धारा २४(४)'}, 'cards': [],
        'source_article': '२४'}))
    monkeypatch.setattr(publish, 'script_mod', types.SimpleNamespace(
        problems=lambda story: [], gate=lambda: {'enabled': False}))
    monkeypatch.setenv('BUFFER_API_KEY', 'key')
    story_dir = tmp_path / 'stories' / 'dhara24'
    story_dir.mkdir(parents=True)
    reel = tmp_path / 'reel.mp4'
    reel.write_bytes(b'x' * 32)
    assert publish.main([str(story_dir), str(reel), '--url', 'https://example.invalid/r.mp4']) == 0
    return calls


def test_the_read_back_is_skipped_when_create_post_already_says_the_status(monkeypatch, tmp_path):
    """main 2026-12-20: createPost answers with the post's status, so the read-back is only
    paid for when it does not - that is 3 of the 8 calls a pass used to make."""
    calls = _run_one_pass(monkeypatch, tmp_path,
                          {'post': {'id': 'p1', 'status': 'scheduled'}})
    assert not [q for q in calls if 'ReadPost' in q], 'no read-back when the status came back'


def test_the_read_back_is_used_when_create_post_does_not_say_the_status(monkeypatch, tmp_path):
    """Without a status from createPost the read-back is the only proof the post exists, so it
    is kept."""
    calls = _run_one_pass(monkeypatch, tmp_path, {'post': {'id': 'p1'}})
    assert [q for q in calls if 'ReadPost' in q], 'the read-back is the proof, so it is paid for'


def test_every_channel_line_carries_its_own_due_time(monkeypatch, tmp_path, capsys):
    """main 2026-12-21: one "scheduled for" line stood in for all three channels, so २२'s
    YouTube post, which went three days out, read as if it had gone into the same slot as the
    other two. A summary standing in for three facts is how a failed post hides, so every line
    that names a channel names that channel's own slot."""
    import types

    publish = load_publish()
    general = datetime.datetime(2026, 12, 21, 2, 15, tzinfo=datetime.timezone.utc)
    youtube = datetime.datetime(2026, 12, 24, 2, 15, tzinfo=datetime.timezone.utc)
    # the two lanes are fixed here, so the test is about which slot each line names and not
    # about what time the suite happens to run at
    monkeypatch.setattr(publish, 'due_time', lambda now=None, key=None: general)
    monkeypatch.setattr(publish, 'youtube_due_time', lambda now=None, key=None: youtube)

    def fake_gql(key, query, variables=None):
        if 'organizations' in query:
            return {'data': {'account': {'organizations': [{'id': 'o1', 'name': 'org'}]}}}
        if 'channels(' in query:
            return {'data': {'channels': [
                {'id': 'c1', 'service': 'tiktok', 'name': 'khabarminute'},
                {'id': 'c2', 'service': 'youtube', 'name': 'Khabar Minute'}]}}
        if 'createPost' in query:
            return {'data': {'createPost': {'post': {
                'id': 'p-' + str(variables['input']['channelId']), 'status': 'scheduled'}}}}
        raise AssertionError(query)

    monkeypatch.setattr(publish, 'gql', fake_gql)
    monkeypatch.setattr(publish, 'CHANNEL_CACHE', tmp_path / 'ch.json')
    monkeypatch.setattr(publish, 'LEDGER', tmp_path / 'posted.json')
    monkeypatch.setattr(publish, 'SCHEDULED', tmp_path / 'scheduled')
    monkeypatch.setattr(publish, 'PLATFORMS', ['tiktok', 'youtube'])
    monkeypatch.setattr(publish, 'story_mod', types.SimpleNamespace(load=lambda p: {
        'caption': 'क्याप्सन', 'article': {'citation': 'धारा २४(४)'}, 'cards': [],
        'source_article': '२४'}))
    monkeypatch.setattr(publish, 'script_mod', types.SimpleNamespace(
        problems=lambda story: [], gate=lambda: {'enabled': False}))
    monkeypatch.setenv('BUFFER_API_KEY', 'key')
    story_dir = tmp_path / 'stories' / 'dhara24'
    story_dir.mkdir(parents=True)
    reel = tmp_path / 'reel.mp4'
    reel.write_bytes(b'x' * 32)
    assert publish.main([str(story_dir), str(reel), '--url', 'https://example.invalid/r.mp4']) == 0

    out = capsys.readouterr().out
    assert 'general lane (facebook, tiktok): 2026-12-21 08:00 Nepal' in out, out
    assert 'youtube lane: 2026-12-24 08:00 Nepal' in out, out
    assert ('tiktok (khabarminute): posted, id p-c1, status scheduled, due 2026-12-21 08:00 Nepal'
            in out), out
    assert ('youtube (Khabar Minute): posted, id p-c2, status scheduled, due 2026-12-24 08:00 Nepal'
            in out), out
