"""The workflow file has to parse: a broken one is a workflow GitHub will not run at all."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / '.github' / 'workflows' / 'auto-reel.yml'


def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))


def test_the_workflow_parses_and_keeps_its_triggers():
    """main 2026-12-20: the build workflow is started by dispatch now - by the tick, by step 10
    after a green build, or by hand. The schedule lives in tick.yml."""
    data = workflow()
    triggers = data.get('on', data.get(True))
    assert 'workflow_dispatch' in triggers
    tick = yaml.safe_load((ROOT / '.github' / 'workflows' / 'tick.yml').read_text(encoding='utf-8'))
    tick_triggers = tick.get('on', tick.get(True))
    assert 'schedule' in tick_triggers and 'workflow_dispatch' in tick_triggers


def test_every_step_has_a_body():
    for step in workflow()['jobs']['reel']['steps']:
        assert isinstance(step.get('run') or step.get('uses') or '', str), step


def test_the_watchdog_does_not_pass_jq_flags_to_gh():
    """main 2026-12-19: `gh run list --jq --arg me ...` made gh answer
    'unknown command "me"' and failed the step on every scheduled run, so the two-hourly
    watchdog never once read the chain."""
    text = (ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(encoding='utf-8')
    step = text.split('0. The watchdog stays quiet unless the chain is idle', 1)[1].split('- name:', 1)[0]
    assert 'gh run list' in step
    assert '--arg' not in step, 'gh run list --jq does not take jq flags'
    assert 'GITHUB_RUN_ID' in step, 'the watchdog must not count itself as the previous run'


def test_the_scheduled_record_loop_survives_a_file_without_an_article():
    """main 2026-12-19: scheduled/ holds the pulled-posts manifest too, and the loop that
    prints each record died with KeyError: 'article' on a run that had posted nothing."""
    text = (ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(encoding='utf-8')
    step = text.split('9b. Record what was scheduled', 1)[1].split('- name:', 1)[0]
    assert 'scheduled_summary.py' in step, 'the loop must use the helper that skips non-records'
    import json
    import subprocess
    import sys
    manifest = json.loads((ROOT / 'assets' / 'pulled-2026-12-19.json').read_text(encoding='utf-8'))
    assert 'article' not in manifest, 'the manifest is the file that broke the loop'
    out = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'scheduled_summary.py'),
                          str(ROOT / 'assets' / 'pulled-2026-12-19.json')],
                         capture_output=True, text=True)
    assert out.returncode == 0 and 'skipped' in out.stdout


def test_the_cron_fires_off_the_hour_and_often_enough_to_cover_a_dropped_slot():
    """main 2026-12-20: round-hour crons are the busiest slots GitHub has and this one was being
    dropped - four of eight slots in a night produced no run. The fires are off the hour, off the
    same minute, and close enough together that a dropped one is covered within the hour."""
    # main 2026-12-20: the schedule moved to tick.yml, where a tick keeps itself alive and the
    # cron only restarts it. The build workflow is started by dispatch now.
    tick = yaml.safe_load((ROOT / '.github' / 'workflows' / 'tick.yml').read_text(encoding='utf-8'))
    triggers = tick.get('on', tick.get(True))
    crons = [c['cron'] for c in triggers['schedule']]
    minutes = [c.split()[0] for c in crons]
    assert all(m != '0' for m in minutes), 'a fire on the hour is the slot that gets dropped: %s' % minutes
    assert len(set(minutes)) == len(minutes), 'two crons share a minute: %s' % minutes
    fires = 0
    for c in crons:
        hours = c.split()[1]
        assert c.split()[2:] == ['*', '*', '*'], 'only the minute and hour may vary: %s' % c
        fires += 24 if hours == '*' else len(hours.split(','))
    assert fires >= 24, 'at most an hour between fires, so a dropped slot is covered: %d' % fires


def test_two_runs_can_never_overlap_and_a_repeat_fire_finds_the_work_done():
    """main 2026-12-20: more slots are only free if the chain is idempotent."""
    data = workflow()
    conc = data['concurrency']
    assert conc['group'] == 'samvidhan-auto-reel'
    assert conc['cancel-in-progress'] is False, 'a queued run waits, it does not kill the live one'
    steps = data['jobs']['reel']['steps']
    guard = [s for s in steps if str(s.get('name', '')).startswith('0.')]
    assert guard, 'the watchdog guard step is what makes a repeat fire a no-op'
    assert 'chain.py watchdog' in guard[0]['run']


def test_the_claim_is_released_at_the_end_of_the_job_not_beside_the_claim():
    """Run 50569166592 failed in step 4 and left २५ claimed: the release step sat right after
    the claim, so `if: failure()` had already been decided when the failure happened later.
    A claimed article that never gets built is an exclusion by accident, which the gate rule
    forbids."""
    data = workflow()
    steps = list(data['jobs'].values())[0]['steps']
    names = [str(s.get('name') or '') for s in steps]
    assert not any(n.startswith('1c.') for n in names), 'the release cannot sit beside the claim'
    release = [i for i, n in enumerate(names) if 'Release the claim' in n]
    assert len(release) == 1, names
    build = next(i for i, n in enumerate(names) if n.startswith('4. Build the cards'))
    assert release[0] > build, 'it has to run after the steps that can fail'
    # main 2026-12-21: failure() and a picked number. A run that died in the pick has nothing to
    # release, and releasing it counted a failure against an article it never touched.
    assert str(steps[release[0]].get('if')).startswith('failure()')
    assert "steps.pick.outputs.number != ''" in str(steps[release[0]].get('if'))
