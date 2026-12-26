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
    # main 2026-12-20: this fixture patched the posting ledger but not the build ledger, so these
    # tests read the repo's own assets/builds.json. On the day the real chain spent its two joins
    # the "builds while a slot is close" test failed on real data rather than on the rule.
    builds = tmp_path / 'builds.json'
    builds.write_text(json.dumps({'days': {}}), encoding='utf-8')
    monkeypatch.setattr(chain, 'BUILD_LEDGER', builds)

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


def test_a_youtube_slot_does_not_block_the_general_lane(ledger):
    """main 2026-12-20: YouTube takes one post a day, and those 8 AM slots are its own lane.
    A reel queued for YouTube must not stop the chain building and posting on TikTok, Facebook
    and Instagram - that limit held the chain still with 26 hours of runway."""
    ledger([{'article': '२४', 'posted': ['youtube'], 'due': [],
             'youtube_due': ['2026-12-20T02:15:00Z']}])      # 08:00 NPT, YouTube only
    now = at(19, 23, 45)                                      # 23:45 NPT on the 19th
    assert chain.next_slot(now).strftime('%Y-%m-%d %H:%M') == '2026-12-20 08:00'


def test_youtube_posts_queue_into_the_next_free_8am_however_far_out(ledger):
    ledger([{'article': '२४', 'posted': ['youtube'], 'youtube_due': ['2026-12-20T02:15:00Z']},
            {'article': '२१', 'posted': ['youtube'], 'youtube_due': ['2026-12-21T02:15:00Z']}])
    now = at(19, 23, 45)
    assert chain.next_youtube_slot(now).strftime('%Y-%m-%d %H:%M') == '2026-12-22 08:00'


def test_a_ledger_row_can_carry_both_lanes(ledger):
    """२१ has a 7 PM post for TikTok and Facebook and an 8 AM post for YouTube; only the 7 PM
    one is a general slot."""
    ledger([{'article': '२१', 'posted': ['facebook', 'tiktok', 'youtube'],
             'due': ['2026-12-20T13:15:00Z'], 'youtube_due': ['2026-12-21T02:15:00Z']}])
    now = at(19, 23, 45)
    assert chain.next_slot(now).strftime('%Y-%m-%d %H:%M') == '2026-12-20 08:00'
    assert chain.next_youtube_slot(now).strftime('%Y-%m-%d %H:%M') == '2026-12-20 08:00'


def _today_row(path, started=0, joined=0):
    today = datetime.datetime.now(datetime.timezone.utc).astimezone(NPT).strftime('%Y-%m-%d')
    path.write_text(json.dumps({'days': {today: {'started': started, 'joined': joined}}}),
                    encoding='utf-8')


def test_a_third_kaggle_join_in_a_day_is_allowed_again(tmp_path, monkeypatch, ledger):
    """main 2026-12-26, pk: "we need to keep running samvidhan". The two-joins-a-day ceiling
    went, because it also blocked the retry that a fix is supposed to earn: today it spent both
    joins on builds that died on a bug fixed an hour later, and the channel then sat dark until
    midnight. Two reels a day is held by the posting queue, not by a join count."""
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    ledger([])                       # nothing scheduled, so the queue does not hold it
    _today_row(path, started=2, joined=2)
    assert chain.main(['should-start']) == 0, 'a third join of the day is no longer refused'


def test_three_join_failures_in_a_row_stop_the_gpu_spend(tmp_path, monkeypatch, ledger, capsys):
    """main 2026-12-26: the guard that replaced the ceiling. A join that comes back with no reel
    is the expensive failure, so three in a row mean the join itself is broken and no more GPU
    is spent until a person looks."""
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    ledger([])
    _today_row(path, started=2, joined=2)
    assert chain.main(['should-start']) == 0, 'two join failures in a row still allow a retry'
    for _ in range(chain.MAX_JOIN_FAILURES_IN_A_ROW):
        chain.note_build(datetime.datetime.now(datetime.timezone.utc), 'join-failed')
    assert chain.join_failures_in_a_row() == chain.MAX_JOIN_FAILURES_IN_A_ROW
    assert chain.main(['should-start']) == 1, 'the third join failure in a row stops the chain'
    out = capsys.readouterr().out
    assert 'CHAIN HOLDING' in out and 'no reel' in out


def test_a_reel_that_comes_out_clears_the_join_failures(tmp_path, monkeypatch, ledger):
    """The guard clears itself: one build that gets a reel past every check is enough."""
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    ledger([])
    now = datetime.datetime.now(datetime.timezone.utc)
    _today_row(path, started=2, joined=2)
    for _ in range(chain.MAX_JOIN_FAILURES_IN_A_ROW):
        chain.note_build(now, 'join-failed')
    assert chain.main(['should-start']) == 1, 'the guard holds while the streak stands'
    chain.note_build(now, 'posted')
    assert chain.join_failures_in_a_row() == 0
    assert chain.main(['should-start']) == 0, 'a reel clears the guard'


def test_a_failure_before_the_join_does_not_count_against_the_guard(tmp_path, monkeypatch, ledger):
    """main 2026-12-26: a provider 503 or a script that never writes spends no GPU, so it must
    not count as a join failure and must not block the retry that follows it."""
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    ledger([])
    now = datetime.datetime.now(datetime.timezone.utc)
    _today_row(path, started=3, joined=0)
    assert chain.join_failures_in_a_row() == 0
    assert chain.main(['should-start']) == 0, 'cheap failures leave the guard alone'


def test_a_cheap_failure_does_not_spend_the_join_budget(tmp_path, monkeypatch, ledger):
    """main 2026-12-20: three runs died at step 2 before any GPU work. Counting attempts would
    have left the channel silent until midnight, so attempts that never reach the join are
    cheap and retryable - up to a limit that stops a broken pipeline spinning all day."""
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    ledger([])
    _today_row(path, started=3, joined=0)
    assert chain.main(['should-start']) == 0, 'three cheap failures leave the join budget alone'
    _today_row(path, started=chain.MAX_ATTEMPTS_PER_DAY, joined=0)
    assert chain.main(['should-start']) == 1, 'the attempt limit still stops a spinning pipeline'


def test_the_counters_are_kept_per_day_in_nepal_time(tmp_path, monkeypatch):
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    at1 = datetime.datetime(2026, 12, 19, 18, 30, tzinfo=datetime.timezone.utc)   # 00:15 NPT
    assert chain.note_build(at1) == {'started': 1, 'joined': 0}
    assert chain.note_build(at1, kind='joined') == {'started': 1, 'joined': 1}
    assert chain.builds(at1) == {'started': 1, 'joined': 1}
    assert chain.builds(at1 + datetime.timedelta(days=1)) == {'started': 0, 'joined': 0}, \
        'a new Nepal day starts again'


def test_a_ledger_from_the_first_version_is_read_as_a_started_count(tmp_path, monkeypatch):
    """The first version stored a bare number per day; an old file must not break the read."""
    path = tmp_path / 'builds.json'
    monkeypatch.setattr(chain, 'BUILD_LEDGER', path)
    at1 = datetime.datetime(2026, 12, 19, 18, 30, tzinfo=datetime.timezone.utc)
    path.write_text(json.dumps({'days': {'2026-12-20': 1}}), encoding='utf-8')
    assert chain.builds(at1) == {'started': 1, 'joined': 0}


def test_the_chain_does_not_build_for_a_queue_that_is_already_full(ledger):
    """main 2026-12-21: two reels waiting for slots a day out, and the tick still dispatched a
    build every twenty minutes because a fixed 26-hour horizon shrinks as the clock moves. A full
    queue now stops the dispatch itself, so no GPU is spent on a reel that cannot post."""
    take_next_slots(ledger, chain.SLOTS_PER_DAY)
    assert chain.main(['should-start']) == 1, 'a full queue builds nothing'
    assert chain.queue_depth() >= chain.MAX_WAITING


def test_the_chain_starts_again_once_a_reel_posts(ledger, capsys):
    """The hold is a count of what is waiting, so it lifts on its own: one post out and the queue
    is no longer full."""
    take_next_slots(ledger, chain.SLOTS_PER_DAY)
    assert chain.main(['should-start']) == 1
    rows = json.loads(chain.LEDGER.read_text(encoding='utf-8'))['posts']
    rows[0]['due'] = []
    chain.LEDGER.write_text(json.dumps({'posts': rows}, ensure_ascii=False), encoding='utf-8')
    assert chain.main(['should-start']) == 0, 'a free slot means the chain may build again'
    assert 'chain may start' in capsys.readouterr().out

def test_a_build_counts_against_the_newest_ledger_not_the_one_it_started_from(tmp_path, monkeypatch):
    # main 2026-12-21: a run counted against the copy it checked out with and its commit
    # overwrote a reset that had landed on origin in between. The count has to be applied to
    # the ledger the caller passes in, which the command line reads from origin.
    ledger = tmp_path / 'builds.json'
    ledger.write_text('{"days": {"2026-12-21": {"started": 4, "joined": 1}}}', encoding='utf-8')
    monkeypatch.setattr(chain, 'BUILD_LEDGER', ledger)
    now = datetime.datetime(2026, 12, 21, 6, 0, tzinfo=datetime.timezone.utc)
    row = chain.note_build(now, 'started', data={'days': {'2026-12-21': {'started': 0, 'joined': 1}}})
    assert row == {'started': 1, 'joined': 1}
    assert json.loads(ledger.read_text(encoding='utf-8'))['days']['2026-12-21'] == {'started': 1, 'joined': 1}
