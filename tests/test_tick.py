"""The chain's tick: it starts a build when one is due and keeps itself alive.

main 2026-12-20: GitHub's scheduler dropped seven of eleven slots in one night, so the tick
dispatches the next tick itself and the cron only restarts the loop. These tests are the
guards, not the happy path: a loop that dispatches itself has to be unable to run away.
"""
import datetime
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import tick  # noqa: E402

NOW = datetime.datetime(2026, 12, 20, 2, 0, tzinfo=datetime.timezone.utc)


def run(status, minutes_ago, run_id=1):
    return {'databaseId': run_id, 'status': status, 'conclusion': '',
            'createdAt': (NOW - datetime.timedelta(minutes=minutes_ago)).isoformat().replace('+00:00', 'Z')}


def test_an_idle_chain_with_no_live_build_may_start():
    ok, why = tick.build_due([run('completed', 90)], should_start_rc=0, now=NOW)
    assert ok, why


def test_a_live_build_stops_the_tick():
    for status in ('in_progress', 'queued', 'waiting'):
        ok, why = tick.build_due([run(status, 5)], should_start_rc=0, now=NOW)
        assert not ok, 'a %s build must not be doubled' % status
        assert 'build is %s' % status in why


def test_the_join_ceiling_is_not_bypassed():
    """chain.py should-start carries the two-joins-a-day rule and the attempt limit. The tick
    asks it and obeys it; it never starts a build on its own authority."""
    ok, why = tick.build_due([run('completed', 90)], should_start_rc=1, now=NOW)
    assert not ok
    assert 'holding' in why


def test_a_build_that_died_in_its_first_minute_is_not_retried_at_once():
    ok, why = tick.build_due([run('completed', 1)], should_start_rc=0, now=NOW)
    assert not ok, 'the gap guard keeps a fast failure from being retried on the next tick'
    assert 'gap' in why
    ok, why = tick.build_due([run('completed', tick.MIN_BUILD_GAP_MINUTES + 1)],
                             should_start_rc=0, now=NOW)
    assert ok, why


def test_the_next_tick_waits_out_the_interval():
    """A tick that arrives early waits before handing over, so the loop cannot become a hot
    loop of tiny runs."""
    last = NOW - datetime.timedelta(minutes=5)
    assert tick.wait_seconds(last, now=NOW, minutes=20) == 15 * 60
    assert tick.wait_seconds(NOW - datetime.timedelta(minutes=25), now=NOW, minutes=20) == 0
    assert tick.wait_seconds(None, now=NOW) == 0, 'the first tick has nothing to wait for'


def test_the_tick_workflow_has_the_token_the_guards_and_a_restarter_cron():
    data = yaml.safe_load((ROOT / '.github' / 'workflows' / 'tick.yml').read_text(encoding='utf-8'))
    assert data['permissions']['actions'] == 'write', 'it dispatches builds and the next tick'
    assert data['concurrency']['group'] == 'samvidhan-tick'
    assert data['concurrency']['cancel-in-progress'] is False, 'a second tick waits, it does not kill'
    triggers = data.get('on', data.get(True))
    crons = [c['cron'] for c in triggers['schedule']]
    assert crons, 'the cron is the restarter when the loop dies'
    assert all(c.split()[0] != '0' for c in crons), 'off the hour: %s' % crons
    steps = data['jobs']['tick']['steps']
    handoff = [s for s in steps if 'hand' in str(s.get('name', '')).lower()]
    assert handoff and handoff[0].get('if') == 'always()', \
        'the handoff must run even when the start step fails, or the loop dies'


def test_a_tick_that_is_not_the_newest_hands_nothing_over():
    """concurrency keeps a second tick waiting rather than killing it, so ticks can pile up.
    Only the newest one hands over; the older ones hand nothing over and the loop cannot
    multiply."""
    ticks = [run('in_progress', 20, run_id=2), run('completed', 25, run_id=1)]
    ok, wait, why = tick.handoff_plan(ticks, mine_id=1, now=NOW)
    assert not ok, why
    assert 'newer tick (run 2)' in why


def test_the_newest_tick_hands_over_after_the_interval():
    ticks = [run('in_progress', 5, run_id=2), run('completed', 5, run_id=1)]
    ok, wait, why = tick.handoff_plan(ticks, mine_id=2, now=NOW)
    assert ok, why
    assert wait == 15 * 60, 'the interval is measured from the last tick, not from nothing'


def test_the_handoff_never_sleeps_past_the_interval():
    ticks = [run('in_progress', 0, run_id=2)]
    ok, wait, why = tick.handoff_plan(ticks, mine_id=2, now=NOW, minutes=20)
    assert ok and wait == 0, why


class FakeProc:
    def __init__(self, rc=0, out='', err=''):
        self.returncode, self.stdout, self.stderr = rc, out, err


def test_gh_hands_back_three_values(monkeypatch):
    """The first live tick (run 50569547489) died with TypeError: cannot unpack non-iterable
    CompletedProcess, in both steps, so nothing started and nothing handed over. The callers
    unpack (rc, out, err); _gh must return that."""
    monkeypatch.setattr(tick.subprocess, 'run', lambda *a, **k: FakeProc(0, '[]', ''))
    assert tick._gh('run', 'list') == (0, '[]', '')


def test_runs_reads_the_list_gh_prints(monkeypatch):
    payload = '[{"databaseId": 7, "status": "completed", "createdAt": "2026-12-20T01:40:00Z"}]'
    monkeypatch.setattr(tick.subprocess, 'run', lambda *a, **k: FakeProc(0, payload, ''))
    runs = tick._runs('o/r', tick.BUILD_WORKFLOW)
    assert runs[0]['databaseId'] == 7


def test_a_live_build_makes_a_whole_tick_cost_a_hold(monkeypatch, capsys):
    """The end-to-end shape of the cheap path: one run list, one should-start, no dispatch."""
    live = '[{"databaseId": 50569166592, "status": "in_progress", "createdAt": "2026-12-20T02:13:45Z"}]'
    calls = []

    def fake_run(argv, **kw):
        calls.append(argv)
        return FakeProc(0, live, '')

    monkeypatch.setattr(tick.subprocess, 'run', fake_run)
    assert tick.main(['start', '--repo', 'o/r']) == 0
    out = capsys.readouterr().out
    assert 'TICK hold' in out and 'in_progress' in out
    assert not [c for c in calls if c[:3] == ['gh', 'workflow', 'run']], 'nothing may be dispatched behind a live build'


def test_a_holding_chain_costs_seconds_not_a_twenty_minute_sleep():
    """The join ceiling is spent and nothing is live: there is nothing for this tick to hand
    over to, so it exits and leaves the restart to the cron."""
    ticks = [run('in_progress', 1, run_id=9), run('completed', 5, run_id=8)]
    ok, wait, why = tick.handoff_plan(ticks, mine_id=9, now=NOW, live=False, may_start=False)
    assert not ok and wait == 0, why
    assert 'nothing to do' in why


def test_a_holding_chain_keeps_itself_alive_when_the_cron_goes_quiet():
    """Between 02:57Z and 04:20Z on 2026-12-20 GitHub's restarter cron fired on none of its
    four slots. A holding chain that only ever exits would have slept through the night, so a
    tick that finds the loop quiet for KEEPALIVE_MINUTES hands over once - in seconds."""
    ticks = [run('in_progress', 1, run_id=9), run('completed', tick.KEEPALIVE_MINUTES + 5, run_id=8)]
    ok, wait, why = tick.handoff_plan(ticks, mine_id=9, now=NOW, live=False, may_start=False)
    assert ok and wait == 0, why
    assert 'quiet for' in why
    assert 'does not depend on the cron' in why


def test_a_live_build_still_hands_over_so_a_tick_waits_for_it():
    ticks = [run('in_progress', 1, run_id=9)]
    ok, wait, why = tick.handoff_plan(ticks, mine_id=9, now=NOW, live=True, may_start=False)
    assert ok, why
