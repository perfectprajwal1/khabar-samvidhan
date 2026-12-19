#!/usr/bin/env python3
"""Instagram and Threads through the Meta app, beside Buffer, for one finished reel.

    python3 scripts/meta_publish.py stories/dhara24 --url https://.../run-123.mp4
    python3 scripts/meta_publish.py stories/dhara24 --url ... --dry-run

Facebook is not here on purpose: it stays on Buffer, so the schedule a person reads in
Buffer is the whole schedule. This posts the two channels Buffer does not carry.

Ported from km-cloud's scripts/km_meta.py, which has been posting to these accounts since
October. What is kept from it, because each one is why it has not double-posted:
  * a receipt is written before every call that can post, so a lost answer blocks a retry
  * the container is polled a bounded number of times, never forever
  * the account is checked before anything is sent (Instagram id, Threads username)
  * a token is never printed, and never sent to a host it was not meant for

The caption is the reel's own caption with the gate line appended, exactly as publish.py
composes it, so the two paths cannot disagree. The ledger is the same assets/posted.json
under the same article number, so a re-make never reposts a channel that already took it.
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / 'assets' / 'gate.json'

VERSION = os.environ.get('META_API_VERSION', 'v25.0')
IG = 'https://graph.instagram.com/' + VERSION
TH = 'https://graph.threads.com/v1.0'
IG_USERNAME = os.environ.get('IG_USERNAME', 'khabarminutenepal')
THREADS_USERNAME = os.environ.get('THREADS_USERNAME', 'khabarminutenepal')
THREADS_LIMIT = 500
NETWORKS = ('instagram', 'threads')
LEDGER = ROOT / 'assets' / 'posted.json'
RECEIPTS = ROOT / 'assets' / 'meta_receipts'
TIMEOUT = 60
POLL_TRIES = 40
POLL_SLEEP = 15


class MetaError(Exception):
    pass


def redact(text):
    return str(text).replace('\n', ' ')[:300]


def request(url, token, data=None, params=None):
    """One call. The token travels in the body, never in a log line."""
    body = dict(data or {})
    if token:
        body['access_token'] = token
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    payload = urllib.parse.urlencode(body).encode() if body else None
    req = urllib.request.Request(url, data=payload, method='POST' if body else 'GET',
                                 headers={'User-Agent': 'khabar-samvidhan'})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        text = exc.read().decode('utf-8', 'replace')
        try:
            err = json.loads(text).get('error') or {}
        except ValueError:
            err = {}
        raise MetaError(redact(err.get('message') or text)) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise MetaError(redact('network: %s' % exc)) from None


# ---- the ledger, the same file and the same key the Buffer path writes ------------------
def ledger():
    try:
        return json.loads(LEDGER.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'posts': []}


def record(number, posted=(), unknown=(), due=None):
    data = ledger()
    rows = data.setdefault('posts', [])
    for row in rows:
        if row.get('article') == number:
            break
    else:
        row = {'article': number, 'posted': [], 'unknown': [], 'due': []}
        rows.append(row)
    if due:
        row['due'] = sorted(set(row.get('due') or []) | {due})
    row['posted'] = sorted(set(row.get('posted') or []) | set(posted))
    row['unknown'] = sorted(set(row.get('unknown') or []) | set(unknown))
    row['unknown'] = [u for u in row['unknown'] if u not in row['posted']]
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, LEDGER)


def already_posted(number):
    for row in ledger().get('posts') or []:
        if row.get('article') == number:
            return set(row.get('posted') or []) | set(row.get('unknown') or [])
    return set()


def receipt(number, network, **fields):
    """A note written before a call that can post, so a lost answer cannot become a second post."""
    RECEIPTS.mkdir(parents=True, exist_ok=True)
    path = RECEIPTS / ('%s-%s.json' % (number, network))
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except ValueError:
            data = {}
    data.update(fields)
    data['at'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def receipt_says_sent(number, network):
    path = RECEIPTS / ('%s-%s.json' % (number, network))
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return True                     # an unreadable receipt is treated as a possible send
    return str(data.get('stage') or '') in ('before_publish', 'published')


# ---- the caption: the reel's own, with the gate line, as the Buffer path composes it ----
def gate():
    """The gate file on its own: this module must not drag the render pipeline in."""
    try:
        return json.loads(GATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def caption_for(story):
    caption = str(story.get('caption') or '')
    gate_ = gate()
    line = str(gate_.get('line') or '').strip() if gate_.get('enabled') else ''
    if line and line not in caption:
        caption = (caption.rstrip() + ' ' + line).strip()
    return caption


def fit_threads(text, limit=THREADS_LIMIT):
    """Threads cuts a long post; the brand goes first so the cut never takes the name."""
    text = str(text).strip()
    if len(text) <= limit:
        return text
    tag = '#khabarminutenepal'
    room = limit - len(tag) - 2
    return text[:room].rstrip() + ' ' + tag


# ---- the two networks ------------------------------------------------------------------
def instagram_identity(token):
    """The account this token speaks for, asked of Meta.

    main 2026-12-19: the first live run used the Facebook-login account id (17841...) with an
    Instagram-login token, and Meta answered "object ... does not exist, cannot be loaded due
    to missing permissions". An IGAA token's id is the one /me returns (28366...), so it is
    read from the token and checked against the username, never assumed.
    """
    # the same call the comment bot makes, on the same host: fields id,username. Asking
    # for user_id as well made Meta answer "Object with ID 'me' does not exist".
    me = request(IG + '/me', token, params={'fields': 'id,username'})
    if isinstance(me.get('data'), list) and len(me['data']) == 1:
        me = me['data'][0]
    aid = str(me.get('user_id') or me.get('id') or '')
    name = str(me.get('username') or '')
    if not aid:
        raise MetaError('the Instagram token answers no account id')
    if name and name.lower() != IG_USERNAME.lower():
        raise MetaError('the Instagram token belongs to %s, not %s' % (name, IG_USERNAME))
    return aid, name


def publish_instagram(token, aid, caption, url):
    aid, name = instagram_identity(token)
    print('instagram: token speaks for %s (%s)' % (name or '?', aid))
    container = request(IG + '/' + aid + '/media', token,
                        data={'media_type': 'REELS', 'video_url': url,
                              'caption': caption, 'share_to_feed': 'true'})
    cid = str(container.get('id') or '')
    if not cid:
        raise MetaError('no container id in the answer')
    for _ in range(POLL_TRIES):
        state = request(IG + '/' + cid, token, params={'fields': 'status_code'})
        code = str(state.get('status_code') or '')
        if code == 'FINISHED':
            break
        if code in ('ERROR', 'EXPIRED'):
            raise MetaError('container %s' % code)
        time.sleep(POLL_SLEEP)
    else:
        raise MetaError('container still processing after %d checks' % POLL_TRIES)
    done = request(IG + '/' + aid + '/media_publish', token, data={'creation_id': cid})
    return str(done.get('id') or cid)


def publish_threads(token, uid, caption, url):
    account = request(TH + '/me', token, params={'fields': 'id,username'})
    if str(account.get('username', '')).lower() != THREADS_USERNAME.lower():
        raise MetaError('the Threads token belongs to %s' % account.get('username'))
    container = request(TH + '/' + uid + '/threads', token,
                        data={'media_type': 'VIDEO', 'video_url': url,
                              'text': fit_threads(caption)})
    cid = str(container.get('id') or '')
    if not cid:
        raise MetaError('no container id in the answer')
    for _ in range(POLL_TRIES):
        state = request(TH + '/' + cid, token, params={'fields': 'status'})
        code = str(state.get('status') or '')
        if code == 'FINISHED':
            break
        if code in ('ERROR', 'EXPIRED'):
            raise MetaError('container %s' % code)
        time.sleep(POLL_SLEEP)
    else:
        raise MetaError('container still processing after %d checks' % POLL_TRIES)
    done = request(TH + '/' + uid + '/threads_publish', token, data={'creation_id': cid})
    return str(done.get('id') or cid)


def run(story_dir, url, dry=False, networks=NETWORKS):
    story_path = Path(story_dir) / 'story.json'
    story = json.loads(story_path.read_text(encoding='utf-8'))
    number = str((story.get('article') or {}).get('number') or '')
    number = ''.join(ch for ch in number if ch.isdigit() or '\u0966' <= ch <= '\u096f')
    caption = caption_for(story)
    print('article %s, caption %d chars' % (number or '?', len(caption)))
    if not number:
        print('META STOPPED: the story carries no article number')
        return 1
    tokens = {'instagram': os.environ.get('IG_TOKEN', '').strip(),
              'threads': os.environ.get('THREADS_TOKEN', '').strip()}
    done = already_posted(number)
    posted, failed = [], []
    for network in networks:
        if network in done:
            print('%s: already recorded for article %s, not sending again' % (network, number))
            continue
        token = tokens.get(network)
        if not token:
            # Threads has no token yet. Saying so is not a failure: Instagram can go first.
            print('%s: no token in %s, skipped' % (network, 'THREADS_TOKEN' if network == 'threads'
                                                   else 'IG_TOKEN'))
            continue
        if receipt_says_sent(number, network):
            print('%s: a receipt says this was already sent; inspect it before retrying' % network)
            record(number, unknown=[network])
            failed.append(network)
            continue
        if dry:
            print('%s: would post article %s, caption %d chars' % (network, number, len(caption)))
            continue
        receipt(number, network, stage='before_publish', url=url)
        try:
            if network == 'instagram':
                pid = publish_instagram(token, None, caption, url)
            else:
                pid = publish_threads(token, request(TH + '/me', token,
                                                     params={'fields': 'id'})['id'],
                                      caption, url)
        except MetaError as exc:
            print('%s: FAILED, outcome unknown: %s' % (network, exc))
            record(number, unknown=[network])
            failed.append(network)
            continue
        receipt(number, network, stage='published', post_id=pid)
        record(number, posted=[network])
        posted.append(network)
        print('%s: posted, id %s' % (network, pid))
    if failed:
        print('META FAILED on %s' % ', '.join(failed))
        return 1
    if not posted:
        print('nothing to do for article %s' % number)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Post one reel to Instagram and Threads.')
    ap.add_argument('story_dir')
    ap.add_argument('--url', required=True, help='the public https URL of the mp4')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--networks', default=','.join(NETWORKS))
    args = ap.parse_args(argv)
    picked = tuple(n.strip() for n in args.networks.split(',') if n.strip())
    unknown = [n for n in picked if n not in NETWORKS]
    if unknown:
        print('META STOPPED: unknown network %s (Facebook stays on Buffer)' % ', '.join(unknown))
        return 2
    return run(args.story_dir, args.url, args.dry_run, picked)


if __name__ == '__main__':
    sys.exit(main())
