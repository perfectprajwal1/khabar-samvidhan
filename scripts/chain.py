#!/usr/bin/env python3
"""The chain: when to start the next reel, when to hold, and which slot it posts into.

pk via main 2026-12-19: the chain runs continuously, not on two fixed slots. A run that
finishes successfully starts the next one itself, so the next reel begins the moment the
previous one ends; Kaggle is the slow part and the chain must not sit idle. One cron stays
behind it as a watchdog, and it is not the normal way a run starts.

The two ways this shape goes wrong, and the rules that stop them:

* an unbounded chain eating articles and GPU hours while something downstream is broken:
  a run that fails does not dispatch the next one. Nothing else needs to be said; the
  watchdog restarts the chain only when it is actually idle.
* building reels it cannot post: the day has SLOTS_PER_DAY posting slots. A finished reel is
  scheduled into the next free slot, and once QUEUE_HORIZON reels are waiting for a slot
  the chain stops starting new ones. It restarts by itself when a slot frees, because the
  watchdog sees an idle chain and the queue is below the horizon again.

    python3 scripts/chain.py next-slot      # the slot the next finished reel posts into
    python3 scripts/chain.py should-start   # 0 to dispatch the next run, 1 to hold
    python3 scripts/chain.py watchdog       # 0 if a run should start now, 1 to stay quiet
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / 'assets' / 'posted.json'
NPT = datetime.timezone(datetime.timedelta(hours=5, minutes=45))
SLOT_HOURS = (8, 19)          # 8 AM and 7 PM Nepal time, pk's own slots
SLOTS_PER_DAY = len(SLOT_HOURS)
QUEUE_HORIZON = datetime.timedelta(hours=26)   # build only while a slot is within this
# main 2026-12-21: the horizon alone let the chain build all night for a queue that was already
# full. Two reels were waiting for slots a day out, and because a fixed 26-hour horizon shrinks
# as the clock moves, every tick past 00:20Z found the next free slot "within" it and started a
# build that could not post before tomorrow - four failed builds and a burned queue. The rule is
# now a count, not a clock: while the queue already holds a day's worth of reels, nothing is
# built. It restarts by itself when one of them posts.
MAX_WAITING = SLOTS_PER_DAY
# main 2026-12-20: YouTube takes one post a day per channel, and that limit is not the clock
# the whole chain waits on. Its posts go into their own 8 AM lane, as far ahead as they need
# to be; the slots above are TikTok, Facebook and Instagram, and the chain holds only when
# none of those is free within the horizon.
YOUTUBE_HOUR = 8
YOUTUBE_LANE_DAYS = 60
# main 2026-12-26: pk's rule is that the channel keeps running. Two reels a day, and a build
# that died on something already fixed is retried by the next tick instead of waiting for
# midnight, so the per-day join ceiling is gone. What holds the GPU spend now is the queue: the
# chain only builds while a slot is free within the horizon, which is what keeps it at two reels
# a day, and the guard below.
#
# The guard counts failures in a row that spent a Kaggle join and came back with no usable reel.
# Three of those and the chain stops and says so, because at that point the join itself is what
# is broken and another two hours of T4 will not tell anybody anything new. A run that dies
# before the join - the provider, the script, the cards - spends no GPU, so it neither counts
# nor blocks a retry.
#
# The attempts are still capped, generously, so a pipeline that is broken in a way nobody has
# fixed yet cannot spin all day either. It was 4, which a bad hour of provider errors could eat
# before a single reel was built; with the join guard in place the attempts cap is the cheap
# backstop and not the thing that decides the day.
BUILD_LEDGER = ROOT / 'assets' / 'builds.json'
MAX_JOIN_FAILURES_IN_A_ROW = 3
MAX_ATTEMPTS_PER_DAY = 8


def ledger():
    if not LEDGER.is_file():
        return {'posts': []}
    return json.loads(LEDGER.read_text(encoding='utf-8'))


def _when(value):
    if not value:
        return None
    text = str(value).strip()
    if text.endswith('Z'):          # 3.10's fromisoformat does not take Z; the runner's does
        text = text[:-1] + '+00:00'
    try:
        at = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)


def taken_slots(data):
    """Every slot already spoken for on the general lane: a scheduled post, or one that went
    out. YouTube's own 8 AM slots live in `youtube_due` and are not counted here."""
    out = []
    for row in data.get('posts') or []:
        for due in row.get('due') or []:
            at = _when(due)
            if at:
                out.append(at)
    return out


def taken_youtube_days(data):
    """The days YouTube already has a post on. One a day per channel."""
    out = set()
    for row in data.get('posts') or []:
        for due in row.get('youtube_due') or []:
            at = _when(due)
            if at:
                out.add(at.astimezone(NPT).strftime('%Y-%m-%d'))
    return out


def next_youtube_slot(now=None):
    """The first free 8 AM YouTube slot at or after `now`, however far out that is."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    taken = taken_youtube_days(ledger())
    day = now.astimezone(NPT).date()
    for _ in range(YOUTUBE_LANE_DAYS):
        at = datetime.datetime.combine(day, datetime.time(YOUTUBE_HOUR, 0), tzinfo=NPT)
        if at >= now and at.strftime('%Y-%m-%d') not in taken:
            return at
        day = day + datetime.timedelta(days=1)
    raise SystemExit('CHAIN STOPPED: no free YouTube slot in the next %d days.'
                     % YOUTUBE_LANE_DAYS)


def _today(data, now):
    day = now.astimezone(NPT).strftime('%Y-%m-%d')
    days = data.setdefault('days', {})
    row = days.setdefault(day, {})
    if not isinstance(row, dict):          # the first version stored a bare count
        row = days[day] = {'started': int(row or 0), 'joined': 0}
    row.setdefault('started', 0)
    row.setdefault('joined', 0)
    return day, days, row


def builds(now=None):
    """Today's builds, Nepal time: {"started": n, "joined": n}.

    `started` counts the runs that committed to an article; `joined` counts the ones that
    reached the Kaggle join and spent GPU time. The ceiling is on joins.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        data = json.loads(BUILD_LEDGER.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'started': 0, 'joined': 0}
    _day, _days, row = _today(data, now)
    return {'started': int(row.get('started') or 0), 'joined': int(row.get('joined') or 0)}


def join_failures_in_a_row(data=None):
    """How many builds in a row spent a join and came back with no usable reel.

    main 2026-12-26: this replaced the two-joins-a-day ceiling. It reads the ledger the caller
    passes (the command line reads origin's copy, see newest_ledger), so a run cannot decide on
    a count that has moved under it.
    """
    if data is None:
        try:
            data = json.loads(BUILD_LEDGER.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return 0
    try:
        return int(data.get('join_fail_streak') or 0)
    except (AttributeError, TypeError, ValueError):
        return 0


def newest_ledger():
    """The build ledger as origin has it now, or None when this is not a checkout.

    main 2026-12-21: a run counts its build against the ledger it checked out with, and its
    commit then overwrote a reset that had landed on origin in between: the day read
    `started: 4` again minutes after the count was set back to 0. The count has to be applied
    to the newest row, not to the one the run started from.
    """
    try:
        subprocess.run(['git', 'fetch', '-q', 'origin', 'main'], cwd=str(ROOT),
                       check=True, timeout=30,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        raw = subprocess.run(['git', 'show', 'origin/main:assets/builds.json'], cwd=str(ROOT),
                             check=True, timeout=30, capture_output=True, text=True).stdout
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def note_build(now=None, kind='started', data=None):
    """Count a started build, or a join, against today. Returns today's row.

    `data` is the ledger to count against; the command line passes the newest one on origin
    (see newest_ledger), so a run cannot overwrite a count that changed while it was running.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if data is None:
        try:
            data = json.loads(BUILD_LEDGER.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
    _day, days, row = _today(data, now)
    if kind not in ('started', 'joined', 'join-failed', 'posted'):
        raise SystemExit('note-build takes "started", "joined", "join-failed" or "posted", '
                         'not %r' % kind)
    if kind == 'join-failed':
        # main 2026-12-26: the streak is the guard. It lives at the top of the file, not inside
        # the day, because the rule is about the join being broken, not about how late it is.
        data['join_fail_streak'] = int(data.get('join_fail_streak') or 0) + 1
        data['last_join_failure'] = now.astimezone(NPT).strftime('%Y-%m-%d %H:%M')
    elif kind == 'posted':
        data['join_fail_streak'] = 0
    else:
        row[kind] = int(row.get(kind) or 0) + 1
    for old_day in sorted(days)[:-31]:
        days.pop(old_day, None)
    BUILD_LEDGER.parent.mkdir(parents=True, exist_ok=True)
    BUILD_LEDGER.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return row


def next_slot(now=None):
    """The first slot that is free, counting from now. Never in the past."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    taken = {at.astimezone(NPT).strftime('%Y-%m-%d %H') for at in taken_slots(ledger())}
    day = now.astimezone(NPT).date()
    for _ in range(30):
        for hour in SLOT_HOURS:
            at = datetime.datetime.combine(day, datetime.time(hour, 0), tzinfo=NPT)
            if at <= now:
                continue
            if at.strftime('%Y-%m-%d %H') in taken:
                continue
            return at
        day = day + datetime.timedelta(days=1)
    raise SystemExit('CHAIN STOPPED: no free posting slot in the next 30 days.')


def queue_depth(now=None):
    """How many posting slots ahead the chain is already committed to.

    pk via main 2026-12-19: the day has two slots, and a reel that cannot post today waits for
    tomorrow rather than being dropped. The stop is on how far ahead that queue reaches: while
    a slot is free within QUEUE_HORIZON the chain builds, and when the queue reaches past it
    the chain holds, so a broken or slow posting side cannot burn articles and GPU hours.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return len([at for at in taken_slots(ledger()) if at > now])


def main(argv=None):
    ap = argparse.ArgumentParser(description='The chain\'s start and hold rules.')
    ap.add_argument('what', choices=('next-slot', 'next-youtube-slot', 'should-start',
                                     'watchdog', 'waiting', 'note-build', 'builds'))
    ap.add_argument('--kind', default='started', help='for note-build: started or joined')
    args = ap.parse_args(argv)

    if args.what == 'next-slot':
        at = next_slot()
        print(at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
        return 0
    if args.what == 'next-youtube-slot':
        at = next_youtube_slot()
        print(at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
        return 0
    if args.what == 'waiting':
        print(queue_depth())
        return 0
    if args.what == 'builds':
        print(json.dumps(builds(), ensure_ascii=False))
        return 0
    if args.what == 'note-build':
        row = note_build(kind=getattr(args, 'kind', 'started'), data=newest_ledger())
        print(json.dumps(row, ensure_ascii=False))
        return 0
    if args.what == 'should-start':
        now = datetime.datetime.now(datetime.timezone.utc)
        today = builds(now)
        streak = join_failures_in_a_row()
        if streak >= MAX_JOIN_FAILURES_IN_A_ROW:
            print('CHAIN HOLDING: %d builds in a row spent a Kaggle join and came back with no '
                  'reel, and the guard is %d. No more GPU is spent until a person looks at the '
                  'join; the count clears itself on the next build that produces a reel.'
                  % (streak, MAX_JOIN_FAILURES_IN_A_ROW))
            return 1
        if today['started'] >= MAX_ATTEMPTS_PER_DAY:
            print('CHAIN HOLDING: %d attempts today and the limit is %d, so the chain is not '
                  'spinning on a pipeline nobody has fixed yet. It starts again after midnight '
                  'Nepal time.' % (today['started'], MAX_ATTEMPTS_PER_DAY))
            return 1
        at = next_slot(now)
        waiting = queue_depth(now)
        if waiting >= MAX_WAITING:
            print('CHAIN HOLDING: %d reel%s already waiting for a slot (the limit is %d) and the '
                  'next free one is %s (%s Nepal, %.1f hours away), so nothing is built for a '
                  'queue that is already full. It starts again when one of them posts.'
                  % (waiting, '' if waiting == 1 else 's', MAX_WAITING,
                     at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
                     at.strftime('%Y-%m-%d %H:%M'), (at - now).total_seconds() / 3600))
            return 1
        if at - now > QUEUE_HORIZON:
            print('CHAIN HOLDING: the next free slot is %s (%s Nepal), more than %d hours away, so '
                  'the reels already built cannot post soon enough. No new reel is built until '
                  'one goes out.' % (at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
                                     at.strftime('%Y-%m-%d %H:%M'), QUEUE_HORIZON.total_seconds() / 3600))
            return 1
        print('chain may start: next slot %s, %d waiting' % (at.strftime('%Y-%m-%d %H:%M %Z'), waiting))
        return 0
    if args.what == 'watchdog':
        # The watchdog is not the normal start. It looks at whether the chain is idle: a run in
        # progress means quiet, and a recent success means the next run was already dispatched.
        last = os.environ.get('LAST_RUN_STATUS', '')
        when = _when(os.environ.get('LAST_RUN_AT', ''))
        now = datetime.datetime.now(datetime.timezone.utc)
        # main 2026-12-19: a healthy quiet check is not a failure. The decision is the last
        # line, "WATCHDOG start" or "WATCHDOG hold: <why>", and the exit code is always 0, so a
        # quiet run is green and the workflow reads the line rather than the status.
        if last in ('in_progress', 'queued'):
            print('WATCHDOG hold: a run is %s' % last)
            return 0
        if last == 'success' and when and (now - when) < datetime.timedelta(minutes=90):
            print('WATCHDOG hold: the last run succeeded %d min ago and dispatched the next one'
                  % int((now - when).total_seconds() / 60))
            return 0
        today = builds(now)
        streak = join_failures_in_a_row()
        if streak >= MAX_JOIN_FAILURES_IN_A_ROW:
            print('WATCHDOG hold: %d builds in a row spent a join and made no reel (guard %d)'
                  % (streak, MAX_JOIN_FAILURES_IN_A_ROW))
            return 0
        if today['started'] >= MAX_ATTEMPTS_PER_DAY:
            print('WATCHDOG hold: %d attempts today (limit %d)'
                  % (today['started'], MAX_ATTEMPTS_PER_DAY))
            return 0
        at = next_slot(now)
        if queue_depth(now) >= MAX_WAITING:
            print('WATCHDOG hold: %d reels are already waiting for a slot (limit %d)'
                  % (queue_depth(now), MAX_WAITING))
            return 0
        if at - now > QUEUE_HORIZON:
            print('WATCHDOG hold: the next free slot is more than %d hours away'
                  % (QUEUE_HORIZON.total_seconds() / 3600))
            return 0
        print('WATCHDOG start: the chain is idle (last run %s)' % (last or 'unknown'))
        return 0
    return 2


if __name__ == '__main__':
    sys.exit(main())
