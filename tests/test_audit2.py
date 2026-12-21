"""GLM's second audit, one test per item."""
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / '.github' / 'workflows' / 'auto-reel.yml'


def steps():
    return yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))['jobs']['reel']['steps']


def test_1_a_queue_entry_that_keeps_failing_is_skipped(tmp_path):
    """An article that fails three times is not picked again, and says why."""
    queue = {
        'source': 'x', 'source_url': 'x', 'source_text': 'x',
        'used': [], 'claims': {}, 'fails': {'२१': 3},
        'articles': [{'number': '२१', 'quote': 'एक ।', 'heading': 'क', 'clause': 'धारा २१'},
                  {'number': '२२', 'quote': 'दुई ।', 'heading': 'ख', 'clause': 'धारा २२'}],
    }
    path = tmp_path / 'articles.json'
    path.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    out = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'pick_article.py'),
                          '--queue', str(path), '--list'],
                         capture_output=True, text=True)
    assert '२२' in out.stdout
    assert '२१' not in out.stdout.split('1 left')[0].splitlines()[-1]
    # main 2026-12-21: the skip line is a diagnostic and goes to stderr, because stdout is the
    # pick itself and the workflow reads it as JSON.
    assert 'failed 3 times' in (out.stdout + out.stderr), out


def test_1_a_release_counts_as_a_failure(tmp_path):
    queue = {'source': 'x', 'source_url': 'x', 'source_text': 'x',
             'used': [], 'claims': {'२१': {'at': '2026-12-19T00:00:00+00:00', 'run': '1'}},
             'articles': [{'number': '२१', 'quote': 'एक ।', 'heading': 'क', 'clause': 'धारा २१'}]}
    path = tmp_path / 'articles.json'
    path.write_text(json.dumps(queue, ensure_ascii=False), encoding='utf-8')
    subprocess.run([sys.executable, str(ROOT / 'scripts' / 'pick_article.py'),
                    '--queue', str(path), '--release', '२१'], check=True,
                   capture_output=True, text=True)
    after = json.loads(path.read_text(encoding='utf-8'))
    assert after['fails']['२१'] == 1
    assert '२१' not in (after.get('claims') or {})


def test_2_used_is_marked_only_when_the_ledger_gained_a_row():
    step = [s for s in steps() if str(s.get('name') or '').startswith('9c.')][0]
    run = step['run']
    assert 'posted.json' in run, 'the mark step does not read the ledger'
    assert run.index('posted.json') < run.index('--mark'), 'the ledger check must run first'


def test_3_a_parsed_answer_with_no_post_is_recorded_as_unknown():
    source = (ROOT / 'scripts' / 'publish.py').read_text(encoding='utf-8')
    at = source.index("no post in the answer")
    tail = source[at:at + 500]
    assert 'record(number, unknown=[service])' in tail


def test_4_a_quiet_watchdog_is_green_and_says_hold(monkeypatch):
    sys.path.insert(0, str(ROOT))
    from scripts import chain
    monkeypatch.setenv('LAST_RUN_STATUS', 'in_progress')
    assert chain.main(['watchdog']) == 0
    monkeypatch.setenv('LAST_RUN_STATUS', 'failure')
    monkeypatch.setenv('LAST_RUN_AT', '2026-12-19T09:00:00Z')
    code = chain.main(['watchdog'])
    assert code == 0, 'a quiet check must not fail the run'


def test_4b_the_watchdog_reads_the_conclusion_not_the_status():
    step = [s for s in steps() if 'watchdog stays quiet' in str(s.get('name') or '')][0]
    assert 'conclusion' in step['run']
    assert 'WATCHDOG start' in step['run']


def test_5_the_reels_push_retries_after_a_rebase():
    source = (ROOT / 'scripts' / 'host_reel.py').read_text(encoding='utf-8')
    at = source.index("HEAD:reels")
    assert 'pull' in source[at:at + 400] and '--rebase' in source[at:at + 400]


def test_6_a_layout_failure_is_not_labelled_quote_size():
    source = (ROOT / 'scripts' / 'check_reel.py').read_text(encoding='utf-8')
    at = source.index('def main') if 'def main' in source else 0
    tail = source[source.index("checks.append(('quote size', False"):][:200] \
        if "checks.append(('quote size', False" in source else ''
    assert not tail, 'a compose failure is still labelled quote size'
    assert "'card layout'" in source
