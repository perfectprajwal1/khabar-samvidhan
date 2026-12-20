"""Buffer's real queue, not our ledger's idea of it.

main 2026-12-20: २४'s YouTube post sat in Buffer in status "error" from 08:00 - the channel's
own one-a-day limit - while our ledger called it scheduled and nobody was told. These tests are
the two rules that came out of it: a slot is taken when Buffer holds a post in it, and a post in
error is a retry rather than a done thing.
"""
import datetime
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))

import buffer_queue as bq  # noqa: E402

NPT = bq.NPT
YT = 'yt-channel'
TT = 'tt-channel'


def at(day, hour, minute=0):
    return datetime.datetime(2026, 12, day, hour, minute, tzinfo=NPT)


def post(status, day, hour, channel=YT, ident='p1', message=''):
    return {'id': ident, 'status': status, 'channelId': channel,
            'dueAt': at(day, hour).astimezone(datetime.timezone.utc).strftime(
                '%Y-%m-%dT%H:%M:%S.000Z'),
            'sentAt': None, 'text': 'धारा २४', 'error': {'message': message}}


def test_only_error_posts_are_picked_up():
    nodes = [post('sent', 19, 8, ident='a'), post('error', 20, 8, ident='b'),
             post('scheduled', 21, 8, ident='c')]
    assert [n['id'] for n in bq.in_error(nodes)] == ['b']


def test_a_slot_buffer_holds_is_taken_and_an_error_does_not_hold_it():
    """The channel's own limit is what stopped २४: 21 and 22 are held by scheduled YouTube posts,
    so the next free 8 AM is the 23rd."""
    nodes = [post('scheduled', 21, 8), post('scheduled', 22, 8)]
    assert bq.next_slot('youtube', YT, nodes, now=at(20, 12)).strftime('%Y-%m-%d %H:%M') \
        == '2026-12-23 08:00'
    errored = nodes + [post('error', 23, 8)]
    assert bq.next_slot('youtube', YT, errored, now=at(20, 12)).strftime('%Y-%m-%d %H:%M') \
        == '2026-12-23 08:00', 'a post in error is not holding the slot it failed in'


def test_a_general_channel_takes_the_evening_slot_first():
    nodes = [post('sent', 20, 19, channel=TT)]
    assert bq.next_slot('tiktok', TT, nodes, now=at(20, 12)).strftime('%Y-%m-%d %H:%M') \
        == '2026-12-21 19:00'


def test_a_slot_that_is_about_to_open_is_not_used():
    """A retry put into a slot that is already passing would fail the same way again."""
    got = bq.next_slot('youtube', YT, [], now=at(20, 7, 50))
    assert got.strftime('%Y-%m-%d %H:%M') == '2026-12-21 08:00'


def test_requeue_moves_the_post_and_says_where(monkeypatch):
    nodes = [post('error', 20, 8, message='The daily posting limit for this channel has been reached!')]
    calls = []

    def fake_gql(key, query, variables=None):
        calls.append(variables)
        return {'data': {'editPost': {'post': {'id': 'p1', 'status': 'scheduled',
                                               'dueAt': variables['input']['dueAt']}}}}

    monkeypatch.setattr(bq, 'gql', fake_gql)
    said = []
    moves = bq.requeue('k', 'o', nodes=nodes, services={YT: 'youtube'}, now=at(20, 12),
                       log=said.append)
    assert len(moves) == 1 and moves[0]['status'] == 'scheduled'
    assert moves[0]['due'].startswith('2026-12-21T02:15:00'), moves[0]['due']
    assert calls[0]['input']['id'] == 'p1', 'the same post moves; nothing is created'
    assert calls[0]['input']['mode'] == 'customScheduled'
    assert any('was in error' in line and 'daily posting limit' in line for line in said), said


def test_a_dry_requeue_moves_nothing(monkeypatch):
    nodes = [post('error', 20, 8)]
    monkeypatch.setattr(bq, 'gql', lambda *a, **k: (_ for _ in ()).throw(AssertionError('called')))
    said = []
    moves = bq.requeue('k', 'o', nodes=nodes, services={YT: 'youtube'}, now=at(20, 12),
                       dry=True, log=said.append)
    assert moves and moves[0]['dry']
    assert any(line.startswith('would move:') for line in said), said


def test_two_errors_do_not_land_in_the_same_slot(monkeypatch):
    nodes = [post('error', 20, 8, ident='p1'), post('error', 20, 8, ident='p2')]
    monkeypatch.setattr(bq, 'gql', lambda key, query, variables=None: {
        'data': {'editPost': {'post': {'id': variables['input']['id'], 'status': 'scheduled',
                                       'dueAt': variables['input']['dueAt']}}}})
    moves = bq.requeue('k', 'o', nodes=nodes, services={YT: 'youtube'}, now=at(20, 12),
                       log=lambda m: None)
    assert [m['due'][:10] for m in moves] == ['2026-12-21', '2026-12-22']


def test_the_run_requeues_before_it_publishes():
    steps = yaml.safe_load((ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(
        encoding='utf-8'))['jobs']['reel']['steps']
    names = [str(s.get('name') or '') for s in steps]
    requeue = next(i for i, s in enumerate(steps)
                   if 'buffer_queue.py' in str(s.get('run') or ''))
    publish = next(i for i, n in enumerate(names) if n.startswith('9. Publish'))
    assert requeue < publish, 'a post in error is picked up before the next one is scheduled'


def test_a_scheduled_post_that_still_carries_an_old_error_is_said_out_loud(monkeypatch):
    """main 2026-12-21: २४'s YouTube post was moved to a new morning and went back to scheduled,
    but Buffer kept the old "daily posting limit" message on it. in_error() cannot see a post
    like that - it is waiting, not failed - so the queue read is the only thing that finds it.
    It is left where it is and warned about, not moved."""
    nodes = [post('scheduled', 23, 8,
                  message='The daily posting limit for this channel has been reached!')]
    monkeypatch.setattr(bq, 'gql',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('called')))
    said = []
    moves = bq.requeue('k', 'o', nodes=nodes, services={YT: 'youtube'}, now=at(20, 12),
                       log=said.append)
    assert moves == [], 'a post that holds a slot is not moved'
    assert any(line.startswith('WARNING post p1 on youtube') and 'daily posting limit' in line
               for line in said), said


def test_the_show_marks_a_stale_error_and_leaves_a_real_one_alone(monkeypatch):
    nodes = [post('scheduled', 23, 8, message='old message'),
             post('error', 24, 8, ident='p2', message='live message')]
    monkeypatch.setattr(bq, 'posts', lambda key, org: nodes)
    monkeypatch.setattr(bq, 'channels', lambda key, org: [
        {'id': YT, 'service': 'youtube', 'name': 'Khabar Minute'}])
    said = []
    bq.show('k', 'o', log=said.append)
    stale = [line for line in said if 'STALE ERROR: old message' in line]
    assert len(stale) == 1 and stale[0].startswith('scheduled'), said
    assert not [line for line in said if 'STALE ERROR: live message' in line], \
        'a post actually in error is already the thing requeue acts on'


def test_every_page_of_the_queue_is_read(monkeypatch):
    """main 2026-12-21: Buffer's page is ten posts and the queue holds two hundred, so a one-page
    read hid २४'s YouTube post twice. The read follows the cursor to the end."""
    pages = {
        None: {'edges': [{'node': post('scheduled', 21, 8, ident='a')}],
               'pageInfo': {'hasNextPage': True, 'endCursor': 'c1'}},
        'c1': {'edges': [{'node': post('scheduled', 24, 8, ident='b')}],
               'pageInfo': {'hasNextPage': False, 'endCursor': None}},
    }
    asked = []

    def fake_gql(key, query, variables=None):
        asked.append(variables['a'])
        return {'data': {'posts': pages[variables['a']]}}

    monkeypatch.setattr(bq, 'gql', fake_gql)
    nodes = bq.posts('k', 'o')
    assert [n['id'] for n in nodes] == ['a', 'b'], nodes
    assert asked == [None, 'c1'], 'the second page is asked for by its cursor'


def test_an_old_error_is_reported_and_left_alone(monkeypatch):
    """main 2026-12-21: a two-month-old error post on the YouTube channel was moved to the next
    free morning by a plain requeue. A slot that old is history, not a retry: reviving it is a
    person's decision, so the queue step says it out loud and moves nothing."""
    nodes = [post('error', 2, 8, ident='old',
                  message='It looks like Buffer has lost authorization to post on your behalf.')]
    monkeypatch.setattr(bq, 'gql',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('called')))
    said = []
    moves = bq.requeue('k', 'o', nodes=nodes, services={YT: 'youtube'},
                       now=datetime.datetime(2026, 12, 21, 1, 0, tzinfo=NPT), log=said.append)
    assert moves == [], 'a post whose slot is two months old is not requeued'
    assert any(line.startswith('post old on youtube') and 'days old' in line
               and 'not retried' in line for line in said), said
