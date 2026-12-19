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
