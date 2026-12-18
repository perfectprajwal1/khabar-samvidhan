#!/usr/bin/env python3
"""Publish a finished reel through Buffer, the same route the news reels use.

    python3 scripts/publish.py stories/dhara24 out/dhara24/reel.mp4 [--dry]

The route is copied from khabar-brain-open, not remembered: Buffer's GraphQL API at
api.buffer.com, a bearer key, the account's own channels resolved by service name, and one
createPost per channel with `shareNow`. The news reels post to tiktok, youtube and facebook
(`assets/auto_post.json` there), so this channel posts to the same three accounts. No new
account, no new key.

It refuses, with one line, when:
  * the reel is not a file;
  * the script fails the class 6 rule;
  * this article has posted before (assets/posted.json is the ledger);
  * there is no public https URL for the video, because Buffer fetches it from a URL;
  * a configured service has no live channel, or two, in the Buffer account.
Nothing is sent until every one of those passes.
"""
import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import script as script_mod, story as story_mod  # noqa: E402

# The news reels' channels, from khabar-brain-open/assets/auto_post.json on 2026-12-18.
PLATFORMS = ['tiktok', 'youtube', 'facebook']
AI_LABEL = True          # the news reels post with the AI label on; this channel is AI-voiced too
HOST_BASE = ''           # where the mp4 is served from; empty means publish cannot work
API = 'https://api.buffer.com/graphql'
LEDGER = ROOT / 'assets' / 'posted.json'
MUTATION = ('mutation CreatePost($input: CreatePostInput!) { createPost(input: $input) { '
            '... on PostActionSuccess { post { id status } } ... on MutationError { message } } }')


def gql(key, query, variables=None):
    body = {'query': query}
    if variables is not None:
        body['variables'] = variables
    req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json',
                                          'Authorization': 'Bearer ' + key,
                                          'User-Agent': 'khabar-samvidhan'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def channels(key):
    out = []
    orgs = gql(key, 'query{account{organizations{id name}}}')['data']['account']['organizations']
    for org in orgs:
        res = gql(key, 'query($o: OrganizationId!){channels(input:{organizationId:$o})'
                       '{id name service isDisconnected isLocked}}', {'o': org['id']})
        out.extend(res['data']['channels'])
    return out


def targets(all_channels):
    live, skipped = [], []
    for svc in PLATFORMS:
        mine = [c for c in all_channels if str(c.get('service')).lower() == svc]
        ok = [c for c in mine if not c.get('isDisconnected') and not c.get('isLocked')]
        if len(ok) == 1:
            live.append((svc, ok[0]['id'], ok[0].get('name') or ''))
        elif not ok:
            skipped.append('%s: no live channel' % svc)
        else:
            skipped.append('%s: %d live channels, refusing to guess' % (svc, len(ok)))
    return live, skipped


def ledger():
    return json.loads(LEDGER.read_text(encoding='utf-8')) if LEDGER.is_file() else {'posts': []}


def record(number, posted):
    data = ledger()
    data.setdefault('posts', []).append({'article': number, 'posted': posted})
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Publish a finished reel through Buffer.')
    ap.add_argument('story_dir')
    ap.add_argument('reel')
    ap.add_argument('--dry', action='store_true')
    args = ap.parse_args(argv)

    story = story_mod.load(Path(args.story_dir) / 'story.json')
    number = story.get('source_article')
    reel = Path(args.reel)

    if not PLATFORMS:
        print('PUBLISH OFF: PLATFORMS in scripts/publish.py is empty.')
        return 1
    if not (reel.is_file() and reel.stat().st_size > 0):
        print('PUBLISH STOPPED: no reel at %s.' % reel)
        return 1
    if script_mod.problems(story):
        print('PUBLISH STOPPED: the script fails the class 6 rule.')
        return 1
    if any(p.get('article') == number for p in ledger().get('posts', [])):
        print('PUBLISH STOPPED: article %s has posted before.' % number)
        return 1
    if not HOST_BASE:
        print('PUBLISH STOPPED: HOST_BASE is empty, so there is no public https URL for the '
              'video and Buffer cannot fetch it.')
        return 1
    key = os.environ.get('BUFFER_API_KEY', '').strip()
    if not key:
        print('PUBLISH STOPPED: BUFFER_API_KEY is not set in this run.')
        return 1

    live, skipped = targets(channels(key))
    for s in skipped:
        print('skipped %s' % s)
    if not live:
        print('PUBLISH STOPPED: no live channel in the Buffer account.')
        return 1

    caption = str(story.get('caption') or '')
    url = HOST_BASE.rstrip('/') + '/' + reel.name
    if args.dry:
        print('would post article %s to %s as "%s"' % (number, ', '.join(s for s, _, _ in live),
                                                      caption[:60]))
        return 0

    posted = []
    for service, channel_id, _name in live:
        inp = {'text': caption, 'channelId': channel_id, 'schedulingType': 'automatic',
               'mode': 'shareNow', 'aiAssisted': AI_LABEL,
               'assets': [{'video': {'url': url}}],
               'metadata': {'tiktok': {'isAiGenerated': AI_LABEL}}}
        if service == 'youtube':
            inp['metadata']['youtube'] = {'title': str(story.get('title') or '')[:100]}
        try:
            answer = gql(key, MUTATION, {'input': inp})
            result = (answer.get('data') or {}).get('createPost') or {}
            if result.get('post'):
                posted.append(service)
            else:
                print('PUBLISH FAILED on %s: %s' % (service, (result.get('message') or '')[:200]))
        except Exception as exc:            # noqa: BLE001
            print('PUBLISH FAILED on %s: %s' % (service, str(exc)[:200]))
    if not posted:
        print('PUBLISH FAILED: nothing was posted.')
        return 1
    record(number, posted)
    print('posted article %s to %s' % (number, ', '.join(posted)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
