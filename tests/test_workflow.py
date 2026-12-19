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


def test_every_step_is_named_and_has_a_body():
    for step in workflow()['jobs']['reel']['steps']:
        assert step.get('name'), step
        assert isinstance(step.get('run') or step.get('uses') or '', str), step
