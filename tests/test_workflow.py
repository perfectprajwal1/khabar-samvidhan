"""The workflow file has to parse: a broken one is a workflow GitHub will not run at all."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / '.github' / 'workflows' / 'auto-reel.yml'


def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))


def test_the_workflow_parses_and_keeps_its_triggers():
    data = workflow()
    triggers = data.get('on', data.get(True))
    assert 'schedule' in triggers and 'workflow_dispatch' in triggers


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
