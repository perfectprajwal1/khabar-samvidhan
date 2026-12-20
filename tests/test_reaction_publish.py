"""A reaction reel never reaches a Khabar Minute account.

main 2026-12-20, permanent: a food reaction reel went out on the Khabar Minute accounts tonight
and it must never happen again. The rule is a destination rule, so these tests pin the
destinations: an unnamed account refuses, a Khabar Minute account refuses, and neither ever
reaches a call that can post.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))

import reaction_publish as rp  # noqa: E402


def load():
    return importlib.util.spec_from_file_location(
        'reaction_publish', str(ROOT / 'scripts' / 'reaction_publish.py'))


def with_map(tmp_path, monkeypatch, data):
    path = tmp_path / 'reaction_channels.json'
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(rp, 'MAP', path)
    return data


BASE = json.loads((ROOT / 'assets' / 'reaction_channels.json').read_text(encoding='utf-8'))


def test_the_shipped_map_names_no_destination_so_nothing_publishes(monkeypatch):
    """pk has not named the accounts the food reactions belong on, so every network refuses and
    none of them falls back to the constitution chain's channels."""
    for network in rp.NETWORKS:
        with pytest.raises(rp.Refused) as err:
            rp.destination(network)
        assert 'no %s destination' % network in str(err.value)
        assert 'never published to the constitution chain' in str(err.value)


def test_the_shipped_map_lists_the_khabar_minute_identities(monkeypatch):
    rule = rp.forbidden()
    assert '17841423978484959' in rule['ids'], 'the Instagram user id'
    assert '1404139492777541' in rule['ids'], 'the Facebook page id'
    assert '6b1d321e5ead0a865da7dabe' in rule['ids'], 'Buffer Facebook channel'
    assert '6acd0462778b240e2fe87ac5' in rule['ids'], 'Buffer YouTube channel'
    assert '6acceaa2778b240e2fe7484c' in rule['ids'], 'Buffer TikTok channel'
    assert 'khabarminute' in {n.lower() for n in rule['names']}
    assert 'khabarminutenepal' in {n.lower() for n in rule['names']}


def test_a_khabar_minute_destination_is_refused_by_id(tmp_path, monkeypatch):
    data = json.loads(json.dumps(BASE))
    data['destinations']['instagram'] = {'id': '17841423978484959', 'name': 'Khabar Minute'}
    with_map(tmp_path, monkeypatch, data)
    with pytest.raises(rp.Refused) as err:
        rp.destination('instagram')
    assert 'Khabar Minute account' in str(err.value)


def test_a_khabar_minute_destination_is_refused_by_name(tmp_path, monkeypatch):
    data = json.loads(json.dumps(BASE))
    data['destinations']['tiktok'] = '@khabarminutenepal'
    with_map(tmp_path, monkeypatch, data)
    with pytest.raises(rp.Refused) as err:
        rp.destination('tiktok')
    assert 'Khabar Minute account' in str(err.value)


def test_a_token_that_speaks_for_khabar_minute_is_refused_even_when_the_map_is_clean(tmp_path, monkeypatch):
    """The map can be right and the token can still be wrong. What the platform answers is
    checked too, before anything posts."""
    data = json.loads(json.dumps(BASE))
    data['destinations']['instagram'] = {'id': '9999', 'name': 'food reactions'}
    with_map(tmp_path, monkeypatch, data)
    rp.destination('instagram')                      # the map itself is clean
    with pytest.raises(rp.Refused) as err:
        rp.guard('instagram', {'id': '17841423978484959', 'name': 'Khabar Minute'})
    assert 'Khabar Minute account' in str(err.value)


def test_a_clean_destination_that_does_not_match_what_the_platform_answered_is_refused(tmp_path, monkeypatch):
    data = json.loads(json.dumps(BASE))
    data['destinations']['instagram'] = {'id': '9999', 'name': 'food reactions'}
    with_map(tmp_path, monkeypatch, data)
    with pytest.raises(rp.Refused) as err:
        rp.guard('instagram', {'id': '1234', 'name': 'food reactions'})
    assert 'refusing rather than posting to an account nobody named' in str(err.value)


def test_a_clean_destination_that_matches_passes(tmp_path, monkeypatch):
    data = json.loads(json.dumps(BASE))
    data['destinations']['instagram'] = {'id': '1234', 'name': 'food reactions'}
    with_map(tmp_path, monkeypatch, data)
    assert rp.guard('instagram', {'id': '1234', 'name': 'food reactions'})


def test_a_network_the_map_does_not_cover_is_refused():
    with pytest.raises(rp.Refused) as err:
        rp.destination('threads')
    assert 'is not a reaction destination' in str(err.value)


def test_the_publish_path_refuses_before_it_calls_a_platform(monkeypatch):
    """No destination named: the publish call must stop at the rule, with nothing sent."""
    called = []
    monkeypatch.setitem(sys.modules, 'meta_publish', type(sys)('meta_publish'))
    sys.modules['meta_publish'].instagram_identity = lambda token: called.append('identity')
    with pytest.raises(rp.Refused) as err:
        rp.publish_instagram('https://example.invalid/x.mp4', 'caption', token='tok')
    assert 'no instagram destination' in str(err.value)
    assert not called, 'the account was never even asked for'


def test_the_workflow_goes_through_the_rule_not_around_it():
    steps = yaml.safe_load((ROOT / '.github' / 'workflows' / 'reaction-ig.yml').read_text(
        encoding='utf-8'))['jobs']
    runs = ' '.join(str(s.get('run') or '') for job in steps.values() for s in job['steps'])
    assert 'reaction_publish.py' in runs, 'the reaction workflow publishes through the rule'
    assert 'publish_instagram(who' not in runs, 'it must not call the Meta publisher itself'


def test_the_rule_is_the_first_refusal_even_with_no_key(monkeypatch):
    """With the map empty, the reason must be the missing destination, not a missing token:
    nothing publishes, and the reason says why."""
    monkeypatch.delenv('IG_TOKEN', raising=False)
    with pytest.raises(rp.Refused) as err:
        rp.publish_instagram('https://example.invalid/x.mp4', 'caption', token='')
    assert 'no instagram destination' in str(err.value)
