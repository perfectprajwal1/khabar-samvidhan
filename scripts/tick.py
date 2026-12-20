#!/usr/bin/env python3
"""The chain's tick: start a build when one is due, then hand the next tick to itself.

main 2026-12-20: GitHub's scheduler dropped seven of eleven slots in one night - some fires
never happened, the ones that did were 3 to 108 minutes late - so the chain cannot depend on
it. A tick dispatches the next tick with the workflow's own token, so the chain keeps itself
alive, and the cron in `.github/workflows/tick.yml` only exists to restart the tick when the
loop has died. Two ways in, and the second one is rarely needed.

The guards, because a loop that dispatches itself can run away:

  * one build at a time: a tick that finds a build in progress or queued starts nothing;
  * the join ceiling underneath: a tick asks `chain.py should-start`, so the two-joins-a-day
    rule and the four-attempt limit still decide whether a build may start at all;
  * a minimum gap between ticks: a tick that arrives early waits out the rest of the interval
    before handing over, so the loop cannot become a hot loop;
  * a minimum gap between builds, so a build that dies in its first minute cannot be retried
    on the very next tick;
  * a holding chain costs seconds: with nothing live and the join ceiling spent, the tick
    exits instead of sleeping twenty minutes to hand over to another do-nothing tick;
  * a holding chain still keeps itself alive: a tick that finds the loop quiet for two hours
    hands over once, in seconds, so the chain does not depend on a cron that GitHub drops -
    between 02:57Z and 04:20Z on 2026-12-20 the restarter cron fired on none of its four
    slots, and a holding chain that only exits would have been asleep for the night;
  * one handover: only the newest tick in the list hands over. A queued tick that runs late
    finds a newer one already in the loop and hands nothing over, so a pile-up of ticks cannot
    turn into a pile-up of dispatches;
  * nothing to do costs seconds: the work is one `gh run list`, one `should-start`, one
    dispatch, and then the paced handoff.

    python3 scripts/tick.py decide --repo owner/name      # say what it would do
    python3 scripts/tick.py start --repo owner/name       # start a build if one is due
    python3 scripts/tick.py handoff --repo owner/name     # wait out the interval, dispatch the next tick
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time

BUILD_WORKFLOW = 'auto-reel.yml'
TICK_WORKFLOW = 'tick.yml'
TICK_MINUTES = 20          # how often the loop ticks; the cron restarts it if it dies
MIN_BUILD_GAP_MINUTES = 5  # a build that died in its first minute is not retried at once
KEEPALIVE_MINUTES = 120    # a holding chain still hands over this often, so it cannot die


def _gh(*args, **kw):
    """Run gh and hand back (returncode, stdout, stderr). The first tick crashed on this:
    the callers unpack three values, so this must return three, not the process object."""
    proc = subprocess.run(['gh', *args], capture_output=True, text=True, **kw)
    return proc.returncode, proc.stdout, proc.stderr


def _runs(repo, workflow, limit=8):
    rc, out, err = _gh('run', 'list', '--repo', repo, '--workflow', workflow,
                       '--limit', str(limit), '--json', 'databaseId,status,conclusion,createdAt')
    if rc != 0:
        raise SystemExit('gh run list failed for %s: %s' % (workflow, err.strip()[:200]))
    return json.loads(out or '[]')


def _when(value):
    if not value:
        return None
    text = str(value).replace('Z', '+00:00')
    try:
        at = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)


def live_build(runs):
    """The first build that is in progress or queued, or None. Nothing starts behind it."""
    for run in runs:
        if str(run.get('status')) in ('in_progress', 'queued', 'waiting'):
            return run
    return None


def newest(runs):
    """The most recent run by createdAt, or None."""
    best = None
    for run in runs:
        at = _when(run.get('createdAt'))
        if at and (best is None or at > best[0]):
            best = (at, run)
    return best[1] if best else None


def wait_seconds(last_tick_at, now=None, minutes=TICK_MINUTES):
    """How long this tick waits before handing over, so the loop cannot become a hot loop."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if last_tick_at is None:
        return 0
    due = last_tick_at + datetime.timedelta(minutes=minutes)
    return max(0, int((due - now).total_seconds()))


def build_due(build_runs, should_start_rc, now=None, gap_minutes=MIN_BUILD_GAP_MINUTES):
    """(whether to start a build, the reason). All of the guards live here."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    live = live_build(build_runs)
    if live:
        return False, 'a build is %s (run %s), so nothing starts behind it' % (
            live.get('status'), live.get('databaseId'))
    if should_start_rc != 0:
        return False, 'the chain is holding (chain.py should-start said no)'
    last = newest(build_runs)
    at = _when(last.get('createdAt')) if last else None
    if at and (now - at) < datetime.timedelta(minutes=gap_minutes):
        return False, 'the last build started %d min ago, inside the %d-minute gap' % (
            int((now - at).total_seconds() / 60), gap_minutes)
    return True, 'no build is live and the chain may start one'


def handoff_plan(ticks, mine_id, now=None, minutes=TICK_MINUTES, live=False, may_start=True,
                 keepalive=KEEPALIVE_MINUTES):
    """(dispatch the next tick?, seconds to wait first, reason) for this tick's handoff.

    A tick with nothing to do costs seconds: when no build is live and the chain is holding -
    the join ceiling is spent, or the queue already covers the slots - this tick hands nothing
    over and exits, and the cron restarts the loop later. Sleeping twenty minutes to hand over
    to a tick that will also find nothing is not a chain, it is a space heater.

    Only the newest tick in the list hands over. A tick that arrives late and finds a newer one
    already running or queued hands nothing over, so two ticks can never both spawn a successor
    and multiply.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not live and not may_start:
        last = newest([r for r in ticks if str(r.get('databaseId')) != str(mine_id)])
        at = _when(last.get('createdAt')) if last else None
        quiet = (now - at).total_seconds() / 60.0 if at else 1e9
        if quiet < keepalive:
            return False, 0, ('nothing to do: no build is live and the chain is holding, so this '
                              'tick exits and the cron restarts the loop')
        return True, 0, ('nothing to do, but the loop has been quiet for %d minutes: handing over '
                         'in seconds so the chain does not depend on the cron' % int(quiet))
    mine = None
    for run in ticks:
        if str(run.get('databaseId')) == str(mine_id):
            mine = run
    others = [r for r in ticks if str(r.get('databaseId')) != str(mine_id)]
    if mine:
        my_at = _when(mine.get('createdAt'))
        newer = [r for r in others if (_when(r.get('createdAt')) or now) > (my_at or now)]
        if newer:
            return False, 0, 'a newer tick (run %s) is already in the loop, so this one hands nothing over' % (
                newest(newer).get('databaseId'))
    last = newest(others)
    wait = wait_seconds(_when(last.get('createdAt')) if last else None, now=now, minutes=minutes)
    return True, min(wait, minutes * 60), 'the newest tick, so it hands over after the interval'


def should_start_rc():
    return subprocess.run([sys.executable, 'scripts/chain.py', 'should-start'],
                          capture_output=True, text=True).returncode


def decide(repo, now=None):
    """(start?, reason) for this tick. Reads GitHub, runs no build."""
    runs = _runs(repo, BUILD_WORKFLOW)
    ok, why = build_due(runs, should_start_rc(), now=now)
    return ok, why


def main(argv=None):
    ap = argparse.ArgumentParser(description='One tick of the chain.')
    ap.add_argument('what', choices=('decide', 'start', 'handoff'))
    ap.add_argument('--repo', required=True, help='owner/name, from GITHUB_REPOSITORY')
    ap.add_argument('--minutes', type=int, default=TICK_MINUTES)
    args = ap.parse_args(argv)

    if args.what == 'decide':
        ok, why = decide(args.repo)
        print('TICK %s: %s' % ('start' if ok else 'hold', why))
        return 0

    if args.what == 'start':
        ok, why = decide(args.repo)
        print('TICK %s: %s' % ('start' if ok else 'hold', why))
        if not ok:
            return 0
        rc, out, err = _gh('workflow', 'run', BUILD_WORKFLOW, '--repo', args.repo, '-f', 'publish=yes')
        if rc != 0:
            print('TICK dispatch failed: %s' % err.strip()[:200])
            return 1
        print('TICK dispatched %s' % BUILD_WORKFLOW)
        return 0

    if args.what == 'handoff':
        ticks = _runs(args.repo, TICK_WORKFLOW)
        mine = os.environ.get('GITHUB_RUN_ID', '')
        live = live_build(_runs(args.repo, BUILD_WORKFLOW)) is not None
        may_start = should_start_rc() == 0
        ok, wait, why = handoff_plan(ticks, mine, minutes=args.minutes,
                                     live=live, may_start=may_start)
        print('TICK handoff: %s' % why)
        if not ok:
            return 0
        print('TICK handoff: waiting %d s before the next tick' % wait)
        if wait:
            time.sleep(wait)
        rc, out, err = _gh('workflow', 'run', TICK_WORKFLOW, '--repo', args.repo)
        if rc != 0:
            print('TICK handoff failed: %s' % err.strip()[:200])
            return 1
        print('TICK handed over to %s' % TICK_WORKFLOW)
        return 0

    return 2


if __name__ == '__main__':
    sys.exit(main())
