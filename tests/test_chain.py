import datetime
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))

import chain  # noqa: E402

NPT = datetime.timezone(datetime.timedelta(hours=5, minutes=45))


def at(day, hour, minute=0):
    return datetime.datetime(2026, 12, day, hour, minute, tzinfo=NPT)


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    path = tmp_path / 'posted.json'
    path.write_text(json.dumps({'posts': []}), encoding='utf-8')
    monkeypatch.setattr(chain, 'LEDGER', path)

    def write(rows):
        path.write_text(json.dumps({'posts': rows}, ensure_ascii=False), encoding='utf-8')

    return write


def test_the_next_slot_is_the_next_of_the_two_that_is_still_ahead(ledger):
    now = at(19, 10)                      # 10 AM Nepal: 8 AM has gone, 7 PM is next
    assert chain.next_slot(now).strftime('%H:%M') == '19:00'
    now = at(19, 20)                      # 8 PM: both gone, so tomorrow 8 AM
    assert chain.next_slot(now).strftime('%Y-%m-%d %H:%M') == '2026-12-20 08:00'


def test_a_slot_already_taken_is_skipped(ledger):
    ledger([{'article': '३७', 'posted': ['tiktok'], 'due': ['2026-12-19T13:15:00Z']}])  # 19:00 NPT
    now = at(19, 10)
    assert chain.next_slot(now).strftime('%Y-%m-%d %H:%M') == '2026-12-20 08:00'


def take_next_slots(ledger, n):
    """Mark the next n free slots as taken, counted from now, so the test is not date-bound."""
    rows = []
    now = datetime.datetime.now(datetime.timezone.utc)
    for i in range(n):
        at = chain.next_slot(now)
        rows.append({'article': str(i + 1), 'posted': ['tiktok'],
                     'due': [at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')]})
        ledger(rows)
        now = at
    return rows


def test_the_chain_builds_while_a_slot_is_close(ledger):
    take_next_slots(ledger, 1)
    assert chain.main(['should-start']) == 0, 'the next slot is within the horizon'


def test_the_chain_holds_when_the_queue_reaches_past_the_horizon(ledger):
    take_next_slots(ledger, 4)          # two days of slots taken, so the next free one is far
    assert chain.main(['should-start']) == 1, 'nothing can post for two days, so it holds'


def test_the_watchdog_is_quiet_while_a_run_is_going(monkeypatch, capsys):
    # main 2026-12-19: a quiet check exits 0 and says hold, so a healthy run is not red.
    monkeypatch.setenv('LAST_RUN_STATUS', 'in_progress')
    assert chain.main(['watchdog']) == 0
    assert 'WATCHDOG hold' in capsys.readouterr().out


def test_the_watchdog_is_quiet_after_a_recent_success(monkeypatch):
    now = datetime.datetime.now(datetime.timezone.utc)
    monkeypatch.setenv('LAST_RUN_STATUS', 'success')
    monkeypatch.setenv('LAST_RUN_AT', (now - datetime.timedelta(minutes=10)).isoformat())
    assert chain.main(['watchdog']) == 0


def test_the_watchdog_starts_an_idle_chain(monkeypatch):
    # the real ledger now has posts scheduled ahead, which would make the chain hold; this
    # test is about the watchdog's own rule, so the ledger is empty here
    monkeypatch.setattr(chain, 'ledger', lambda: {'posts': []})
    now = datetime.datetime.now(datetime.timezone.utc)
    monkeypatch.setenv('LAST_RUN_STATUS', 'failure')
    monkeypatch.setenv('LAST_RUN_AT', (now - datetime.timedelta(hours=3)).isoformat())
    assert chain.main(['watchdog']) == 0
