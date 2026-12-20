#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Buffer's real queue: what is scheduled, what is in error, and where a retry can go.

main 2026-12-20: २४'s YouTube post sat in Buffer in status "error" from 08:00 with nobody told,
while our own ledger still called it scheduled. Buffer's message was its own rule - "the daily
posting limit for this channel has been reached" - and our lane counted slots in a ledger, not
against the channel that enforces the limit. A channel that quietly drops a post is worse than
one that posts late, so the lane reads Buffer now:

  * a slot is taken when Buffer holds a post in it, not when our ledger says so;
  * a post in "error" is a retry, not a done thing: it is moved to the next free slot on its
    own lane with `editPost`, the same post id, and the move is printed where the run log keeps
    it.

    python3 scripts/buffer_queue.py --show                 # the queue as Buffer has it
    python3 scripts/buffer_queue.py --requeue              # move every error post forward
    python3 scripts/buffer_queue.py --requeue --dry        # say what it would move

The key comes from BUFFER_API_KEY. Nothing here deletes a post: a post that cannot be moved is
reported and left where it is.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

API = 'https://api.buffer.com/graphql'
NPT = datetime.timezone(datetime.timedelta(hours=5, minutes=45))
# YouTube takes one post a day on this channel and says so itself, so its lane is one slot a
# day at 8 AM Nepal. The other channels share the general lane's two slots.
LANE_HOUR = {'youtube': 8}
GENERAL_HOURS = (19, 8)
LEAD_MINUTES = 30          # never move a post into a slot that is about to open
SLOT_DAYS = 30             # how far ahead a retry will look for a free slot

EDIT = ('mutation($input: EditPostInput!) { editPost(input: $input) { '
        '... on PostActionSuccess { post { id status dueAt } } '
        '... on MutationError { message } } }')
POSTS = ('query($o: OrganizationId!){ posts(input:{organizationId:$o}) { edges { node { '
         'id status dueAt sentAt text channelId error { message } } } } }')
CHANNELS = ('query($o: OrganizationId!){channels(input:{organizationId:$o})'
            '{id name service isDisconnected}}')


def gql(key, query, variables=None):
    body = {'query': query}
    if variables is not None:
        body['variables'] = variables
    req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json',
                                          'Authorization': 'Bearer ' + key,
                                          'User-Agent': 'khabar-samvidhan'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return {'errors': [{'message': '%s %s' % (exc.code, exc.read()[:300].decode('utf-8',
                                                                                   'replace'))}]}


def org_id(key):
    """The organization this key posts into. One call; the account has one."""
    out = gql(key, 'query{account{organizations{id name}}}')
    orgs = ((out.get('data') or {}).get('account') or {}).get('organizations') or []
    if not orgs:
        raise SystemExit('BUFFER STOPPED: %s' % json.dumps(out)[:300])
    return orgs[0]['id']


def channels(key, org):
    out = gql(key, CHANNELS, {'o': org})
    if 'errors' in out:
        raise SystemExit('BUFFER STOPPED reading channels: %s' % json.dumps(out['errors'])[:300])
    return out['data']['channels']


def posts(key, org):
    """Every post Buffer holds for this organization, newest dueAt last."""
    out = gql(key, POSTS, {'o': org})
    if 'errors' in out:
        raise SystemExit('BUFFER STOPPED reading posts: %s' % json.dumps(out['errors'])[:300])
    nodes = [e['node'] for e in out['data']['posts']['edges']]
    return sorted(nodes, key=lambda n: str(n.get('dueAt') or ''))


def service_of(channel_id, services):
    return services.get(channel_id, '?')


def in_error(nodes):
    return [n for n in nodes if str(n.get('status')) == 'error']


def stale_errors(nodes):
    """Posts that hold a slot and still carry an old error message on them.

    main 2026-12-21: २४'s YouTube post was moved to the next free morning and its status went
    back to scheduled, but Buffer kept the "daily posting limit" message on it. A post in that
    state is invisible to in_error() - it is not in error, it is waiting - so the only way to
    find it was to read the queue by hand. Nothing here moves it: it has a slot and may well
    post. It is said out loud in the run log so that nobody has to remember to look.
    """
    out = []
    for n in nodes:
        if str(n.get('status')) not in ('scheduled', 'sending'):
            continue
        message = (n.get('error') or {}).get('message')
        if message:
            out.append(n)
    return out


def lane_hours(service):
    return (LANE_HOUR[service],) if service in LANE_HOUR else GENERAL_HOURS


def taken(nodes, channel_id):
    """The slots Buffer already holds for this channel, as 'YYYY-MM-DD HH' in Nepal time.

    Every state that keeps a slot counts: scheduled, sending, sent. A post in error does not,
    because the whole point of reading this is to move it somewhere it can go.
    """
    out = set()
    for n in nodes:
        if n.get('channelId') != channel_id:
            continue
        if str(n.get('status')) not in ('scheduled', 'sending', 'sent'):
            continue
        at = parse(n.get('dueAt'))
        if at:
            out.add(at.astimezone(NPT).strftime('%Y-%m-%d %H'))
    return out


def parse(stamp):
    if not stamp:
        return None
    try:
        at = datetime.datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)


def next_slot(service, channel_id, nodes, now=None):
    """The first free slot on this channel's lane, from Buffer's own posts."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    held = taken(nodes, channel_id)
    earliest = now + datetime.timedelta(minutes=LEAD_MINUTES)
    day = earliest.astimezone(NPT).date()
    for _ in range(SLOT_DAYS):
        for hour in lane_hours(service):
            at = datetime.datetime.combine(day, datetime.time(hour, 0), tzinfo=NPT)
            if at < earliest:
                continue
            if at.strftime('%Y-%m-%d %H') in held:
                continue
            return at
        day = day + datetime.timedelta(days=1)
    return None


def requeue(key, org, nodes=None, services=None, now=None, dry=False, log=print):
    """Move every post Buffer holds in error into the next free slot on its own lane.

    The same post id moves; nothing is created and nothing is deleted. Each move is printed with
    the post, the channel, the slot it came from and the slot it went to.
    """
    nodes = list(nodes if nodes is not None else posts(key, org))
    services = services if services is not None else {c['id']: c['service'] for c in channels(key, org)}
    for node in stale_errors(nodes):
        # not moved, only said: a post that holds a slot is left to post. It is here so the run
        # log carries the warning instead of leaving it to someone to read the queue by hand.
        at = parse(node.get('dueAt'))
        log('WARNING post %s on %s holds the %s slot and still carries an old error: %s'
            % (node.get('id'), service_of(node.get('channelId'), services),
               at.astimezone(NPT).strftime('%Y-%m-%d %H:%M') if at else node.get('dueAt'),
               (node.get('error') or {}).get('message')))
    moves = []
    for node in in_error(nodes):
        channel_id = node.get('channelId')
        service = service_of(channel_id, services)
        at = next_slot(service, channel_id, nodes, now=now)
        if at is None:
            log('post %s on %s has been in error since %s and no free slot was found in %d days: '
                'left where it is' % (node.get('id'), service, node.get('dueAt'), SLOT_DAYS))
            continue
        when = at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        line = ('post %s on %s was in error for its %s slot (%s): moved to %s Nepal (%s)'
                % (node.get('id'), service, node.get('dueAt'), (node.get('error') or {}).get('message'),
                   at.strftime('%Y-%m-%d %H:%M'), when))
        if dry:
            log('would move: ' + line)
            node = dict(node, status='scheduled', dueAt=when)      # so the next move skips it
            nodes.append(node)
            moves.append({'id': node.get('id'), 'service': service, 'due': when, 'dry': True})
            continue
        out = gql(key, EDIT, {'input': {'id': node.get('id'), 'dueAt': when,
                                        'mode': 'customScheduled', 'schedulingType': 'automatic'}})
        got = ((out.get('data') or {}).get('editPost') or {})
        if not got.get('post'):
            log('could not move post %s: %s' % (node.get('id'), json.dumps(out)[:300]))
            continue
        log(line + ' -> now %s' % got['post'].get('status'))
        moved = dict(node, status=got['post'].get('status'), dueAt=when)
        nodes.append(moved)
        moves.append({'id': node.get('id'), 'service': service, 'due': when,
                      'status': got['post'].get('status')})
    if not moves:
        log('no post is in error: nothing to requeue')
    return moves


def show(key, org, log=print):
    nodes = posts(key, org)
    services = {c['id']: c['service'] for c in channels(key, org)}
    log('%d posts in Buffer' % len(nodes))
    for n in nodes:
        at = parse(n.get('dueAt'))
        message = (n.get('error') or {}).get('message')
        log('%-9s %-9s due %-16s %s%s'
            % (n.get('status'), service_of(n.get('channelId'), services),
               at.astimezone(NPT).strftime('%Y-%m-%d %H:%M') if at else '-',
               (n.get('text') or '')[:48],
               '  [STALE ERROR: %s]' % message if message and str(n.get('status')) != 'error' else ''))
    return nodes


def main(argv=None):
    ap = argparse.ArgumentParser(description="Buffer's real queue: show it, and requeue errors.")
    ap.add_argument('--show', action='store_true', help='print the queue as Buffer has it')
    ap.add_argument('--requeue', action='store_true', help='move every post in error forward')
    ap.add_argument('--dry', action='store_true', help='say what would move, move nothing')
    args = ap.parse_args(argv)
    key = os.environ.get('BUFFER_API_KEY', '').strip()
    if not key:
        print('BUFFER STOPPED: BUFFER_API_KEY is not set in this run.')
        return 1
    org = org_id(key)
    if args.show:
        show(key, org)
    if args.requeue:
        moves = requeue(key, org, dry=args.dry)
        for move in moves:
            print('MOVED %(service)s %(id)s -> %(due)s' % move)
    if not (args.show or args.requeue):
        show(key, org)
    return 0


if __name__ == '__main__':
    sys.exit(main())
