"""The nine audit items, each pinned by something that would have caught it."""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / '.github' / 'workflows' / 'auto-reel.yml'


def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))


def steps():
    return workflow()['jobs']['reel']['steps']


def named(fragment):
    return [s for s in steps() if fragment in str(s.get('name') or '')]


def test_1_the_claim_is_pushed_at_the_pick_and_released_on_failure():
    claim = named('Push the claim now')
    assert claim, 'no step pushes articles.json after the pick'
    assert 'articles.json' in claim[0]['run']
    # main 2026-12-20: it is called "11. Release the claim if this run failed anywhere" now and
    # it sits at the end of the job. Beside the claim, `if: failure()` was already decided when
    # the failure happened later, and run 50569166592 left २५ claimed after failing in step 4.
    release = named('Release the claim')
    assert release, 'no failure step releases the claim'
    # main 2026-12-21: and it only runs for a run that got as far as picking, because a release
    # counts a failure against the article and a run that died in the pick never touched one.
    assert str(release[0]['if']).startswith('failure()'), release[0]['if']
    assert "steps.pick.outputs.number != ''" in str(release[0]['if']), release[0]['if']
    assert '--release' in release[0]['run']
    at = steps().index(release[0])
    build = next(i for i, s in enumerate(steps())
                 if str(s.get('name') or '').startswith('4. Build the cards'))
    assert at > build, 'a release beside the claim cannot see a failure that happens later'


def test_2_the_article_is_marked_after_the_post():
    names = [str(s.get('name') or '') for s in steps()]
    mark = [i for i, s in enumerate(steps()) if '--mark' in str(s.get('run') or '')]
    assert mark, 'nothing marks the article used'
    at = mark[0]
    assert '9c.' in names[at], 'the mark must sit after the publish step: %s' % names[at]
    host = [i for i, s in enumerate(steps()) if 'host' in names[i].lower()]
    publish = [i for i, s in enumerate(steps()) if names[i].startswith('9. Publish')]
    assert host and publish and at > max(host + publish)


def test_3_no_push_is_allowed_to_fail_quietly():
    for s in steps():
        run = str(s.get('run') or '')
        for line in run.splitlines():
            if 'git push origin main' in line:
                assert '|| true' not in line, 'a rejected push would read as success: %r' % line
                assert 'git pull --rebase' in run, 'no retry after a rejected push'


def test_4_the_watchdog_never_reads_itself():
    wd = named('watchdog stays quiet')
    run = wd[0]['run']
    assert 'GITHUB_RUN_ID' in run and 'databaseId' in run


def test_8_secrets_sit_on_the_steps_that_use_them():
    assert not workflow()['jobs']['reel'].get('env'), 'the job still carries secrets'
    assert 'GEMINI_API_KEY' in named('Write the script')[0]['env']
    assert 'GEMINI_API_KEY' in named('Voice it')[0]['env']
    assert 'KAGGLE_API_TOKEN' in named('Join the presenter face')[0]['env']
    assert 'BUFFER_API_KEY' in named('Publish, only when it is armed')[0]['env']


def test_9_the_chain_docstring_names_the_constant_the_code_uses():
    sys.path.insert(0, str(ROOT))
    from scripts import chain  # noqa: F401
    source = (ROOT / 'scripts' / 'chain.py').read_text(encoding='utf-8')
    assert 'QUEUE_HORIZON' in source
    assert 'QUEUE_CAP' not in source.split('"""')[1], 'the docstring still promises QUEUE_CAP'


def test_7_a_place_never_outranks_a_thing():
    """The audit's case. A place the line names is where the story happens, not its subject."""
    sys.path.insert(0, str(ROOT))
    from pipeline import drawn_objects
    assert drawn_objects.matches('पानीले घर बगायो')[0][0] == 'drop'
    # the curated order still holds where it was decided card by card: the approved dhara 36
    # card draws the sack, not the house the rice is kept in
    assert drawn_objects.matches(
        'घरको चामल सकियो, अनि उसले ऋण गर्नुपर्यो ।')[0][0] == 'sack'
