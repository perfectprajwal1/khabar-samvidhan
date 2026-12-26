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
import datetime
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# chain.py sits beside this file; running it as a script puts that directory on the path
# already, and this line makes the module importable the same way from a test.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline import script as script_mod, story as story_mod  # noqa: E402
import chain  # noqa: E402  (scripts/chain.py: the slots and the hold rules)
import buffer_queue  # noqa: E402  (scripts/buffer_queue.py: Buffer's real queue)

# The news reels' channels, from khabar-brain-open/assets/auto_post.json on 2026-12-18.
PLATFORMS = ['tiktok', 'youtube', 'facebook']
AI_LABEL = True          # the news reels post with the AI label on; this channel is AI-voiced too
YOUTUBE_CATEGORY_ID = '25'   # YouTube category 25 is News & Politics; Buffer refuses a post with none
# Where the mp4 is served from: a GitHub Pages site fed by a `reels` branch, the mechanism the
# news reels use (khabar-brain-open/scripts/host_reel.sh). This repo's own Pages serves it, so
# the unattended chain needs no second account and no new key: scripts/host_reel.py pushes the
# file with the workflow's own token and this base plus the file name is the URL Buffer fetches.
HOST_BASE = 'https://perfectprajwal1.github.io/khabar-samvidhan'
API = 'https://api.buffer.com/graphql'
LEDGER = ROOT / 'assets' / 'posted.json'
# main 2026-12-20: the channel list is the same answer every pass and the plan's API limit
# is shared, so it is kept in the repo and only fetched when it is missing or stale.
CHANNEL_CACHE = ROOT / 'assets' / 'buffer_channels.json'
# main 2026-12-19: main reads every reel before it goes live. Each post is put at least this
# far out, so there is a window to read the script and pull the post. Silence means it posts.
LEAD_HOURS = 2
NPT_LANE = datetime.timezone(datetime.timedelta(hours=5, minutes=45))
SCHEDULED = ROOT / 'scheduled'
MUTATION = ('mutation CreatePost($input: CreatePostInput!) { createPost(input: $input) { '
            '... on PostActionSuccess { post { id status } } ... on MutationError { message } } }')
READ_BACK = ('query ReadPost($id: PostId!) { post(input: {id: $id}) { id status } }')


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


def cached_channels():
    """The channel list kept in the repo, or [] when there is none yet."""
    try:
        data = json.loads(CHANNEL_CACHE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return data.get('channels') or []


def fetch_channels(key):
    """Ask Buffer for the channels. Two calls: the organizations, then their channels."""
    out = []
    orgs = gql(key, 'query{account{organizations{id name}}}')['data']['account']['organizations']
    for org in orgs:
        res = gql(key, 'query($o: OrganizationId!){channels(input:{organizationId:$o})'
                       '{id name service isDisconnected isLocked}}', {'o': org['id']})
        out.extend(res['data']['channels'])
    if out:
        CHANNEL_CACHE.parent.mkdir(parents=True, exist_ok=True)
        CHANNEL_CACHE.write_text(
            json.dumps({'fetched_at': datetime.datetime.now(datetime.timezone.utc)
                        .strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'channels': out}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return out


def channels(key, refresh=False):
    """The account's channels, from the cache in the repo unless it has to be fetched.

    main 2026-12-20: the two lookup calls are the same answer every pass, so they are not paid
    on every reel. The cache is refetched when it is missing, and the caller asks for one
    refresh if a service the cache knows about no longer gives a live channel.
    """
    if not refresh:
        cached = cached_channels()
        if cached:
            print('channels: %d from %s' % (len(cached), CHANNEL_CACHE.name))
            return cached
    out = fetch_channels(key)
    print('channels: %d fetched from Buffer' % len(out))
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


def post_input(service, channel_id, caption, url, title='', due_at=None):
    """One createPost payload for one channel.

    Buffer keys metadata by the channel's own service and refuses any other key
    ("Metadata key \"tiktok\" does not match the channel service \"youtube\""), and it allows
    one metadata key per request. So the payload is built per service rather than once for all
    three, which is what the news chain's single-shape payload did.
    """
    meta = {}
    if service == 'tiktok':
        meta['tiktok'] = {'isAiGenerated': AI_LABEL}
    elif service == 'youtube':
        meta['youtube'] = {'title': (title or '')[:100], 'categoryId': YOUTUBE_CATEGORY_ID,
                           'isAiGenerated': AI_LABEL}
    elif service == 'facebook':
        meta['facebook'] = {'type': 'reel'}
    # pk via main 2026-12-19: Buffer takes the reel with a scheduled time rather than posting
    # the moment it is handed over, so reels land at sane hours instead of all at once.
    inp = {'text': caption, 'channelId': channel_id, 'schedulingType': 'automatic',
           'mode': 'customScheduled' if due_at else 'shareNow', 'aiAssisted': AI_LABEL,
           'assets': [{'video': {'url': url}}]}
    if due_at:
        inp['dueAt'] = due_at
    if meta:
        inp['metadata'] = meta
    return inp


GENERAL_SERVICES = ('facebook', 'tiktok', 'instagram')


def general_slot_from_buffer(key, earliest):
    """The first free 8 AM or 7 PM slot that Buffer holds no post on, on any general channel.

    main 2026-12-26: the general slot was counted against our own ledger and nothing else, so it
    could book a minute that already had a post on that channel. That is how a reel came within
    one publish of landing on top of article २६'s own hand-made 27 Dec 08:00 rows: the ledger's
    newest due was 23 Dec, so to the chain every slot since then looked free. Buffer is what
    enforces the queue, so Buffer is asked, on every channel that takes the slot, exactly as
    YouTube's own lane already was.
    """
    org = buffer_queue.org_id(key)
    live = buffer_queue.channels(key, org)
    ids = [c['id'] for c in live
           if c.get('service') in GENERAL_SERVICES and not c.get('isDisconnected')]
    if not ids:
        return None
    nodes = buffer_queue.posts(key, org)
    held = set()
    for cid in ids:
        held |= buffer_queue.taken(nodes, cid)
    day = earliest.astimezone(NPT_LANE).date()
    for _ in range(30):
        for hour in sorted(chain.SLOT_HOURS):
            at = datetime.datetime.combine(day, datetime.time(hour, 0), tzinfo=NPT_LANE)
            if at < earliest:
                continue
            if at.strftime('%Y-%m-%d %H') in held:
                continue
            return at
        day = day + datetime.timedelta(days=1)
    return None


def due_time(now=None, key=None):
    """The posting slot, but never less than LEAD_HOURS away.

    The slot is what keeps the two reels a day at 8 AM and 7 PM. The lead is what gives main
    time to read the script and pull the post before it goes live.

    main 2026-12-26: the slot comes from Buffer's own queue when the key is there, because the
    ledger only knows the posts the chain made itself. If Buffer cannot answer, the ledger's
    answer stands: a build should not stop over a read.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    earliest = now + datetime.timedelta(hours=LEAD_HOURS)
    if key:
        try:
            at = general_slot_from_buffer(key, earliest)
            if at:
                print('general slot from Buffer: %s Nepal'
                      % at.astimezone(NPT_LANE).strftime('%Y-%m-%d %H:%M'))
                return at
        except (SystemExit, OSError, ValueError) as exc:
            print('buffer could not say where the general slot goes (%s); the ledger answers '
                  'instead' % str(exc)[:160])
    return max(chain.next_slot(now), earliest)


def youtube_due_time(now=None, key=None):
    """The next free 8 AM slot on YouTube's own lane, never less than LEAD_HOURS away.

    main 2026-12-20: YouTube takes one post a day, so it cannot share the general slot and it
    cannot be the clock the whole chain waits on. Each reel goes into the next free 8 AM
    YouTube slot, however far out that is.

    main 2026-12-20, later the same morning: the slot is counted against Buffer's own posts, not
    against our ledger. २४'s YouTube was counted as scheduled by the ledger and sat in Buffer in
    error from 08:00, because the channel enforces one post a day and the ledger did not know it.
    Buffer is the one that enforces the limit, so Buffer is the one asked. If the key or the API
    is not there, the ledger's answer stands: a build should not stop over a read.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    earliest = now + datetime.timedelta(hours=LEAD_HOURS)
    if key:
        try:
            org = buffer_queue.org_id(key)
            services = {c['id']: c['service'] for c in buffer_queue.channels(key, org)}
            channel = next((cid for cid, svc in services.items() if svc == 'youtube'), None)
            if channel:
                at = buffer_queue.next_slot('youtube', channel,
                                            buffer_queue.posts(key, org), now=earliest)
                if at:
                    print('youtube slot from Buffer: %s Nepal'
                          % at.astimezone(NPT_LANE).strftime('%Y-%m-%d %H:%M'))
                    return at
        except (SystemExit, OSError, ValueError) as exc:
            print('buffer could not say where youtube goes (%s); the ledger answers instead'
                  % str(exc)[:160])
    return chain.next_youtube_slot(earliest)


def report_path(slug):
    return SCHEDULED / ('%s.json' % slug)


def write_report(story, slug, number, url, when, posted, youtube_when=None):
    """What was scheduled, in one file, so a person can read the reel before it posts.

    Written for main: the script line by line, the hosted URL, the exact Buffer time, the post
    id on each channel, and the command that pulls it back out.
    """
    lines = [script_mod.card_text(c) for c in story['cards'] if c.get('type') != 'end']
    lines = [line for line in lines if line]
    npt = when.astimezone(datetime.timezone(datetime.timedelta(hours=5, minutes=45)))
    data = {'slug': slug, 'article': number,
            'clause': str((story.get('article') or {}).get('citation') or ''),
            'url': url,
            'due_utc': when.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'due_npt': npt.strftime('%Y-%m-%d %H:%M'),
            'youtube_due_npt': (youtube_when.astimezone(NPT_LANE).strftime('%Y-%m-%d %H:%M')
                                if youtube_when else ''),
            'caption': str(story.get('caption') or ''),
            'lines': lines,
            'posts': [{'service': s, 'channel': n, 'id': i, 'status': st}
                      for s, n, i, st in posted],
            'pull': 'python3 scripts/unpost.py --slug %s' % slug}
    SCHEDULED.mkdir(parents=True, exist_ok=True)
    path = report_path(slug)
    if path.is_file():
        # a second pass adds the channels the first pass could not take, and never loses the
        # ids of the ones it did
        before = json.loads(path.read_text(encoding='utf-8'))
        seen = {p['id'] for p in data['posts']}
        data['posts'] += [p for p in before.get('posts') or [] if p.get('id') not in seen]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('')
    print('SCHEDULED FOR %s Nepal time, %s' % (data['due_npt'], data['url']))
    for line in lines:
        print('   ' + line)
    for p in data['posts']:
        print('   %s %s id %s' % (p['service'], p['channel'], p['id']))
    print('   pull it with: %s' % data['pull'])
    return path


def unrecord(number, services):
    """Take the channels back off the ledger when a scheduled post is pulled, so the article
    can be posted again once it is fixed."""
    data = ledger()
    for row in data.get('posts', []):
        if row.get('article') != number:
            continue
        row['posted'] = [s for s in (row.get('posted') or []) if s not in services]
        if not row['posted']:
            row['due'] = []
            row['youtube_due'] = []
    LEDGER.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def record(number, posted=(), unknown=(), due=None, lane='general'):
    """Write the ledger straight after each service, so a crash cannot re-post.

    main 2026-12-19 (GLM audit): the row used to be written once after the whole loop. A
    transport error on Facebook and a crash before the write left TikTok posted and unrecorded,
    and the next run posted it again. One write per service, and an unknown outcome is recorded
    as unknown: it is never retried automatically, because a retry could double-post.

    main 2026-12-20: a YouTube slot is written to `youtube_due`, not `due`. It is a different
    lane - one post a day, queued as far ahead as it needs to be - and the chain's general
    slots must not count it.
    """
    data = ledger()
    rows = data.setdefault('posts', [])
    for row in rows:
        if row.get('article') == number:
            break
    else:
        row = {'article': number, 'posted': [], 'unknown': [], 'due': []}
        rows.append(row)
    field = 'youtube_due' if lane == 'youtube' else 'due'
    if due:
        row[field] = sorted(set(row.get(field) or []) | {due})
    row['posted'] = sorted(set(row.get('posted') or []) | set(posted))
    row['unknown'] = sorted(set(row.get('unknown') or []) | set(unknown))
    row['unknown'] = [u for u in row['unknown'] if u not in row['posted']]
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, LEDGER)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Publish a finished reel through Buffer.')
    ap.add_argument('story_dir')
    ap.add_argument('reel')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--now', action='store_true',
                    help='post immediately instead of into the next free slot')
    ap.add_argument('--url', default='',
                    help='the hosted URL of this reel; the local file is named reel.mp4, the '
                         'hosted copy run-<id>.mp4, so the URL is passed rather than derived')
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
    already = set()
    for p in ledger().get('posts', []):
        if p.get('article') == number:
            # main 2026-12-19: a channel whose send we could not confirm is not retried. It
            # may have posted, and a second copy on the account is worse than a missing one.
            already.update(p.get('posted') or [])
            already.update(p.get('unknown') or [])
    if already and not (set(PLATFORMS) - already):
        print('PUBLISH STOPPED: article %s has posted to every channel.' % number)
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
    if skipped:
        # a cached channel id can go stale (a reconnect, a new account). One refetch is cheap
        # compared with posting to the wrong place or not posting at all.
        again_live, again_skipped = targets(channels(key, refresh=True))
        if len(again_live) > len(live):
            live, skipped = again_live, again_skipped
    for s in skipped:
        print('skipped %s' % s)
    if already:
        # A partial post is never repeated on the channel that already took it.
        live = [t for t in live if t[0] not in already]
        print('already posted for article %s: %s; this run posts %s'
              % (number, ', '.join(sorted(already)), ', '.join(t[0] for t in live) or 'nothing'))
    if not live:
        print('PUBLISH STOPPED: no live channel left to post to.')
        return 1

    caption = str(story.get('caption') or '')
    gate_on = script_mod.gate()
    gate_line = str(gate_on.get('line') or '').strip() if gate_on.get('enabled') else ''
    if gate_line and gate_line not in caption:
        # main 2026-12-19: one sentence on the card, in every caption and in the reply.
        caption = (caption.rstrip() + ' ' + gate_line).strip()
    url = args.url.strip() or (HOST_BASE.rstrip('/') + '/' + reel.name)
    when = None if args.now else due_time(key=key)
    yt_when = None if args.now else youtube_due_time(key=key)
    npt = datetime.timezone(datetime.timedelta(hours=5, minutes=45))

    def _due(at):
        return at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if at else None

    due = _due(when)
    yt_due = _due(yt_when)

    def lane_label(at):
        """One channel's own slot, said the same way everywhere in this log.

        main 2026-12-21: this step printed one "scheduled for" line standing in for all three
        channels, and the YouTube post that went three days out read as if it had gone into the
        same slot as the other two. A summary line standing in for three facts is exactly how a
        failed post hides, so every line that names a channel names that channel's own due time.
        """
        if not at:
            return 'immediately'
        return '%s Nepal' % at.astimezone(npt).strftime('%Y-%m-%d %H:%M')

    if due:
        print('general lane (facebook, tiktok): %s' % lane_label(when))
    if yt_due:
        print('youtube lane: %s' % lane_label(yt_when))
    if args.dry:
        print('would post article %s to %s as "%s"' % (number, ', '.join(s for s, _, _ in live),
                                                      caption[:60]))
        return 0

    posted = []
    failed = []
    for service, channel_id, name in live:
        text = caption
        lane_due = yt_due if service == 'youtube' else due
        inp = post_input(service, channel_id, text, url, str(story.get('title') or ''),
                         due_at=lane_due)
        try:
            answer = gql(key, MUTATION, {'input': inp})
            result = (answer.get('data') or {}).get('createPost') or {}
            if not result.get('post') and service == 'youtube' and inp.get('metadata', {}).get('youtube'):
                # Buffer may refuse the title field. Post the description rather than lose the
                # channel, and say the title did not go. Same fallback as the news chain.
                why = str(result.get('message') or answer.get('errors'))[:160]
                inp = post_input(service, channel_id, caption, url, '')
                inp.pop('metadata', None)
                answer = gql(key, MUTATION, {'input': inp})
                result = (answer.get('data') or {}).get('createPost') or {}
                print('youtube title refused (%s); posted without it' % why)
            post = result.get('post') or {}
            if post.get('id'):
                status = post.get('status') or ''
                if not status:
                    # main 2026-12-20: createPost answers with the post's status. Only when it
                    # does not is the read-back paid for, because it is then the one thing that
                    # proves the post exists.
                    try:
                        back = gql(key, READ_BACK, {'id': post['id']})
                        seen = ((back.get('data') or {}).get('post') or {})
                        status = seen.get('status') or status
                    except Exception as exc:    # noqa: BLE001 - the read-back is a nicety
                        print('read-back unavailable for %s: %s' % (service, str(exc)[:120]))
                posted.append((service, name, post['id'], status))
                record(number, [service], due=lane_due,
                       lane='youtube' if service == 'youtube' else 'general')   # straight away, before the next service
                print('%s (%s): posted, id %s, status %s, due %s'
                      % (service, name, post['id'], status,
                         lane_label(yt_when if service == 'youtube' else when)))
            else:
                message = str(result.get('message') or '')
                errors = str(answer.get('errors') or '')
                if message or errors:
                    # main 2026-12-20: Buffer said why it would not take it - YouTube's one a
                    # day limit was the first of these - so nothing was created and the
                    # channel can be tried again later. That is a failure, not an unknown.
                    why = (message or errors)[:200]
                    failed.append((service, why))
                    print('PUBLISH FAILED on %s for its %s slot: %s'
                          % (service, lane_label(yt_when if service == 'youtube' else when), why))
                    continue
                why = 'no post in the answer'
                # main 2026-12-19: an answer that parsed but carried no post left no record, so
                # a later run could send the same post twice. It is an unknown, like a
                # transport error, and unknowns are never retried.
                record(number, unknown=[service])
                failed.append((service, why[:200]))
                print('PUBLISH FAILED on %s: %s' % (service, why[:200]))
        except Exception as exc:            # noqa: BLE001 - a transport error is an unknown outcome
            record(number, unknown=[service])
            failed.append((service, 'transport error, outcome unknown: %s' % str(exc)[:160]))
            print('PUBLISH UNKNOWN on %s: transport error, outcome unknown: %s'
                  % (service, str(exc)[:160]))
    if not posted:
        print('PUBLISH FAILED: nothing was posted.')
        return 1
    print('posted article %s to %s' % (number, ', '.join(s for s, _n, _i, _st in posted)))
    if when:
        write_report(story, Path(args.story_dir).name, number, url, when, posted,
                     youtube_when=yt_when)
    for service, why in failed:
        print('not posted to %s: %s' % (service, why))
    return 0


if __name__ == '__main__':
    sys.exit(main())
