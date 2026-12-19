#!/usr/bin/env python3
"""Answer the comment gate: public replies on the channel's Instagram and Facebook posts.

    python3 scripts/comments_bot.py            # live: replies and writes the state file
    python3 scripts/comments_bot.py --dry-run  # logs what it would reply to, writes nothing

main 2026-12-19: the reels close on one line asking for the word khabarminute, so a person who
comments it is asking a question. This answers them in public, under their comment: the clause
and the Law Commission link for a comment carrying the word, the gate's own line for any other
comment. It never sends a private message: that needs Meta's review and is a later step. It
answers nothing at all while assets/gate.json has enabled false, unless --force is passed.

The word and its Devanagari form are read from assets/gate.json, the same file the reel close
uses, so the promise on the card and the bot's match cannot drift apart.

What it will not do: no private messages, no likes, no deletes, no moderation, nothing posted
to the page or the feed. A comment is answered once and never again: the state file records
every id it answered, and before replying it also reads the comment's own replies, so a run
that dies after posting and before saving cannot answer the same person twice.

Secrets come from the environment (repo secrets): IG_TOKEN and FB_PAGE_TOKEN. A missing one is
logged by name and the run ends 0, so a repo without the secrets cannot go red on it. Nothing
here prints a token.
"""
import argparse
import base64
import datetime
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / 'assets' / 'comments_state.json'
GATE = ROOT / 'assets' / 'gate.json'

# main 2026-12-19: one sentence, in assets/gate.json, and it is the same sentence the reel
# card and every caption carry. Nothing here writes its own wording.

GRAPH = 'https://graph.facebook.com'
IG_GRAPH = 'https://graph.instagram.com'   # where an Instagram-login token (IG...) is valid
VERSION = 'v23.0'
PAGE_ID = '1404139492777541'   # the Khabar Minute Page; FB_PAGE_ID overrides it          # bump here when Meta retires it; the app's permissions do not change
TIMEOUT = 30
RECENT_MEDIA = 25          # how many of the newest posts per platform a run looks at
COMMENT_PAGE = 50          # comments read per post
MAX_AGE_DAYS = 7           # older comments are left alone: the promise is for new ones
MAX_REPLIES_PER_RUN = 50   # a burst on an old post cannot turn into a mass reply
DAILY_CAP = 300            # replies per day, counted in the state file (Nepal time)
# Errors that mean "this token may not do this": stop the platform for the run, never retry.
PERMISSION_CODES = {10, 190, 200, 272, 803}

# The host this run's calls go to. An Instagram-login token (it starts with IG) is only valid on
# graph.instagram.com, so that host is chosen once, at the start of the platform's pass.
BASE = [GRAPH]

WORDS = ['khabarminute', 'खबरमिनेट']

ARTICLES = ROOT / 'articles.json'
STORIES = ROOT / 'stories'
NEPALI = '०१२३४५६७८९'

_GATE = None


def gate():
    global _GATE
    if _GATE is None:
        try:
            _GATE = json.loads(GATE.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _GATE = {}
    return _GATE


def gate_line():
    return str(gate().get('line') or '').strip()


def gate_link():
    return str(gate().get('link') or '').strip()


def flat(value):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', str(value or ''))).strip()


def number_of(value):
    """The article number in a story's own label: it holds "धारा ३७", the bank holds "३७"."""
    found = re.search(r"[०-९]+", str(value or ""))
    return found.group(0) if found else ""


def articles_by_number():
    try:
        data = json.loads(ARTICLES.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    bank = data.get('articles') if isinstance(data, dict) else data
    return {str(a.get('number')): a for a in (bank or []) if isinstance(a, dict)}


def article_for_caption(caption):
    """The article a post is about, from the caption the reel was posted with.

    A post's caption starts with the story's own line, and stories/ holds every story. A post
    that matches no story answers with the link and no article text: the wrong article under
    someone's comment is worse than a short answer.
    """
    want = flat(caption)
    if not want:
        return ''
    best = ''
    longest = -1
    for path in sorted(STORIES.glob('*/story.json')):
        try:
            story = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        own = flat(story.get('caption'))
        if not own or not want.startswith(own[:40]):
            continue
        if len(own) > longest:
            best = number_of((story.get('article') or {}).get('number'))
            longest = len(own)
    return best


def article_reply(number):
    """What a person who commented the word gets, in public: the clause, then the link."""
    link = gate_link()
    parts = []
    art = articles_by_number().get(number_of(number)) if number else None
    if art:
        lines = art.get('clauses') or ([art.get('quote')] if art.get('quote') else [])
        lines = [str(x).strip() for x in lines if str(x).strip()]
        clause = str(art.get('clause') or '').strip()
        if lines:
            parts.append(('%s — %s' % (clause, lines[0])) if clause else lines[0])
            for i, extra in enumerate(lines[1:], start=2):
                parts.append('(%s) %s' % (NEPALI[i % 10], extra))
    if link:
        parts.append(link)
    return '\n'.join(parts)


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def log(line):
    print(line, flush=True)


def redact(text):
    """Nothing a log line carries may hold a token, whatever the URL it came from."""
    return re.sub(r'(access_token=)[^&\s]+', r'\1<redacted>', str(text))


class ApiError(Exception):
    def __init__(self, code, message, status=None):
        self.code = code
        self.message = message
        self.status = status
        super().__init__('code %s: %s' % (code, message))

    @property
    def permission(self):
        return self.code in PERMISSION_CODES


def api(method, path, params, token):
    """One Graph API call. The token travels in the body or the query, never in a log line."""
    params = dict(params)
    params['access_token'] = token
    url = '%s/%s/%s' % (BASE[0], VERSION, path.lstrip('/'))
    data = None
    if method == 'GET':
        url += '?' + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'User-Agent': 'khabar-samvidhan-comments'})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')
        try:
            err = json.loads(body).get('error') or {}
        except ValueError:
            err = {}
        raise ApiError(err.get('code'), redact(err.get('message') or body[:300]), e.code)
    except (urllib.error.URLError, TimeoutError) as e:
        raise ApiError(None, redact('network: %s' % e))


def diagnose(token):
    """The shape of the Facebook token and what Meta says about it, one line per endpoint.

    Only for a manual run with diagnose=true: this log is public on a public repo, so the
    scheduled run never prints any part of a token.
    """
    bad = [i for i, c in enumerate(token) if not (c.isalnum() or c in '-_')]
    log('DIAG facebook: length %d, first6 %s, last6 %s, bad characters %d, starts EAA %s'
        % (len(token), token[:6], token[-6:], len(bad), token.startswith('EAA')))
    # A token that carries its own claims is dot-separated and its middle segment is
    # base64url JSON. An opaque token has no such segment, and that is a finding too.
    parts = token.split('.')
    log('DIAG facebook: %d dot-separated segment(s)' % len(parts))
    if len(parts) >= 3:
        seg = parts[1]
        try:
            raw = base64.urlsafe_b64decode(seg + '=' * (-len(seg) % 4))
            claims = json.loads(raw)
            for key in ('app_id', 'type', 'application', 'user_id', 'page_id',
                        'expires', 'issued_at', 'scopes', 'sub'):
                if key in claims:
                    log('DIAG claim %s = %s' % (key, claims[key]))
            log('DIAG claims decoded')
        except Exception as e:      # noqa: BLE001 - a broken segment is the answer here
            log('DIAG middle segment does not decode: %s' % e)
    else:
        log('DIAG token is opaque: no claims to read')
    log('DIAG transport: token sent as the access_token query parameter on GET and as a form '
        'field on POST; no appsecret_proof is added')
    for path, params in (('me', {'fields': 'id,name'}),
                         ('me/accounts', {'fields': 'id,name'}),
                         (PAGE_ID, {'fields': 'name'})):
        try:
            res = api('GET', path, params, token)
            log('DIAG %s -> 200 %s' % (path, json.dumps(res, ensure_ascii=False)[:200]))
        except ApiError as e:
            log('DIAG %s -> status %s, code %s: %s' % (path, e.status, e.code, e.message))


def nepal_day():
    return (now_utc() + datetime.timedelta(hours=5, minutes=45)).strftime('%Y-%m-%d')


def daily_left(state):
    today = nepal_day()
    day = state.get('daily') or {}
    if day.get('day') != today:
        state['daily'] = {'day': today, 'replies': 0}
    return DAILY_CAP - int((state.get('daily') or {}).get('replies') or 0)


def count_reply(state):
    day = state.setdefault('daily', {'day': nepal_day(), 'replies': 0})
    day['replies'] = int(day.get('replies') or 0) + 1


def load_json(path, default):
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except ValueError:
            log('state: %s is not valid JSON, starting from empty' % path.name)
    return default


def save_state(state):
    state['updated'] = iso(now_utc())
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                     encoding='utf-8')


def words():
    gate = load_json(GATE, {})
    got = [w for w in (gate.get('accepts') or []) if isinstance(w, str) and w.strip()]
    return got or WORDS


def has_word(text, accepted):
    low = (text or '').casefold()
    return any(w.casefold() in low for w in accepted)


def emoji_only(text):
    """True when nothing in the comment is a letter or a digit: an emoji, a sticker, a heart."""
    return not any(unicodedata.category(ch)[0] in 'LN' for ch in (text or ''))


def too_old(stamp):
    try:
        when = datetime.datetime.fromisoformat(str(stamp).replace('+0000', '+00:00'))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return (now_utc() - when).days > MAX_AGE_DAYS


def comments_of(comment_id, token, platform):
    """The replies already under a comment, so a dead run cannot answer the same person twice."""
    path = '%s/replies' % comment_id if platform == 'instagram' else '%s/comments' % comment_id
    try:
        res = api('GET', path, {'fields': 'id,from,text,message,username', 'limit': 50}, token)
    except ApiError as e:
        if e.permission:
            raise
        log('  read-back failed on %s (%s); the state file is the only guard here'
            % (comment_id, e))
        return []
    return res.get('data') or []


def reply(comment_id, token, platform, text):
    if platform == 'instagram':
        return api('POST', '%s/replies' % comment_id, {'message': text}, token)
    return api('POST', '%s/comments' % comment_id, {'message': text}, token)


def page_token(page_id, token):
    """The Page's own token, asked for on its own: a bad request here must not fail a read."""
    try:
        res = api('GET', page_id, {'fields': 'access_token'}, token)
    except ApiError as e:
        log('facebook: no Page token for %s (%s)' % (page_id, e))
        return ''
    return str(res.get('access_token') or '')


def page_identity(token):
    """The Page, and a token that may speak as the Page.

    main 2026-12-19: FB_PAGE_TOKEN holds a person's token, so /me answers with the person.
    Requesting `access_token` inside the same read as other fields makes Meta answer 190
    "Cannot parse access token" and lose the whole read, so the Page is found first (id, name)
    and its token is asked for in a call of its own. A reply has to be made as the Page, so
    without a Page token there is nothing this run can do.
    """
    page_id = os.environ.get('FB_PAGE_ID', '').strip() or PAGE_ID
    me = api('GET', 'me', {'fields': 'id,name'}, token)
    if str(me.get('id')) == page_id:
        return {'id': page_id, 'name': str(me.get('name') or ''), 'token': token}
    try:
        acc = api('GET', 'me/accounts', {'fields': 'id,name', 'limit': 100}, token)
    except ApiError as e:
        log('facebook: /me/accounts not readable: %s' % e)
        acc = {}
    pages = acc.get('data') or []
    log('facebook: /me/accounts returned %d page(s)' % len(pages))
    pick = next((p for p in pages if str(p.get('id')) == page_id), None)
    if pick is None and len(pages) == 1:
        pick = pages[0]
    if pick is not None:
        ptok = page_token(str(pick.get('id')), token)
        if not ptok:
            raise ApiError(None, 'Page %s found but no Page token: the token lacks pages '
                                 'permissions' % pick.get('id'))
        return {'id': str(pick.get('id')), 'name': str(pick.get('name') or ''), 'token': ptok}
    res = api('GET', page_id, {'fields': 'name'}, token)
    ptok = page_token(page_id, token)
    if not ptok:
        raise ApiError(None, 'the token reads Page %s (%s) but returns no Page token: it was '
                             'issued without pages permissions'
                       % (page_id, res.get('name') or '?'))
    return {'id': page_id, 'name': str(res.get('name') or ''), 'token': ptok}


def channel_identity(token, platform):
    """Who the run speaks for, and the token the rest of the run should use.

    main 2026-12-19: username is deprecated on /me (error 12), so the account is read by id
    alone. IG_TOKEN holds a person's token too, so the Instagram account is the one linked to
    the Page, found through instagram_business_account; a real Instagram account token is used
    as it is.
    """
    if platform == 'facebook':
        return page_identity(token)
    # Which family the token is, so a wrong paste is named in the log instead of guessed at.
    log('instagram: token family %s' % ('Instagram login (IGAA)' if token.startswith('IG')
                                        else 'Facebook login (EAA)'))
    if token.startswith('IG'):
        BASE[0] = IG_GRAPH
        me = api('GET', 'me', {'fields': 'id,username'}, token)
        return {'id': str(me.get('id')), 'name': str(me.get('username') or ''), 'token': token}
    try:
        me = api('GET', 'me', {'fields': 'id'}, token)
        log('instagram: /me is %s' % me.get('id'))
        api('GET', '%s/media' % me.get('id'), {'fields': 'id', 'limit': 1}, token)
        return {'id': str(me.get('id')), 'name': '', 'token': token}
    except ApiError as e:
        if e.permission:
            raise
        log('instagram: token is not an Instagram account (%s); using the Page\'s linked one' % e)
    page = page_identity(token)
    res = api('GET', page['id'], {'fields': 'instagram_business_account{id}'}, page['token'])
    iga = (res.get('instagram_business_account') or {}).get('id')
    if not iga:
        raise ApiError(None, 'no instagram_business_account on Page %s' % page['id'])
    return {'id': str(iga), 'name': '', 'token': page['token']}


def recent_items(token, platform, self_id):
    """Newest posts per platform, each with its comment count: one call, not one per post."""
    if platform == 'instagram':
        res = api('GET', '%s/media' % self_id,
                  {'fields': 'id,timestamp,comments_count,caption',
                   'limit': RECENT_MEDIA}, token)
    else:
        res = api('GET', '%s/posts' % self_id,
                  {'fields': 'id,created_time,message,comments.summary(true).limit(0){id}',
                   'limit': RECENT_MEDIA}, token)
    items = []
    for it in res.get('data') or []:
        if platform == 'instagram':
            count = it.get('comments_count')
            stamp = it.get('timestamp')
        else:
            count = ((it.get('comments') or {}).get('summary') or {}).get('total_count')
            stamp = it.get('created_time')
        items.append({'id': str(it.get('id')), 'count': count, 'at': stamp,
                      'caption': it.get('caption') or it.get('message') or ''})
    return items


def comments_of_item(token, platform, item_id):
    # Instagram comments carry text and timestamp; Facebook comments carry message and
    # created_time. Asking one platform for the other's fields is an error, not an empty list.
    fields = ('id,text,from,timestamp,username,parent_id' if platform == 'instagram'
              else 'id,message,from,created_time,like_count,parent{id}')
    res = api('GET', '%s/comments' % item_id, {'fields': fields, 'limit': COMMENT_PAGE}, token)
    return res.get('data') or []


def run_platform(platform, token, state, accepted, dry):
    """One platform's pass. Returns (answered, skipped, stopped_because)."""
    answered = skipped = seen_comments = 0
    # The host is chosen per platform: an Instagram-login token stays on graph.instagram.com,
    # and every Facebook call goes back to graph.facebook.com after an Instagram pass.
    BASE[0] = IG_GRAPH if (platform == 'instagram' and token.startswith('IG')) else GRAPH
    try:
        me = channel_identity(token, platform)
    except ApiError as e:
        log('%s: cannot read the account: %s' % (platform, e))
        return 0, 0, 'account read failed'

    log('%s: account %s (%s)' % (platform, me['id'], me['name']))
    token = me['token']      # a Page token when FB_PAGE_TOKEN is a person's token
    try:
        items = recent_items(token, platform, me['id'])
    except ApiError as e:
        log('%s: cannot list posts: %s' % (platform, e))
        return 0, 0, 'post list failed'

    log('%s: %d post(s) read' % (platform, len(items)))
    seen = state.setdefault('seen', {})
    for item in items:
        key = item['id']
        known = (seen.get(key) or {}).get('comments')
        if item['count'] is not None and known == item['count']:
            continue          # nothing new on this post since the last run
        try:
            comments = comments_of_item(token, platform, key)
        except ApiError as e:
            if e.permission:
                log('%s: permission error on %s: %s' % (platform, key, e))
                return answered, skipped, 'permission error %s' % e.code
            log('%s: could not read comments on %s: %s' % (platform, key, e))
            skipped += 1
            continue

        seen_comments += len(comments)
        for c in comments:
            cid = str(c.get('id'))
            text = c.get('text') or c.get('message') or ''
            sender = (c.get('from') or {}).get('id')
            sender = str(sender) if sender is not None else ''
            who = c.get('username') or (c.get('from') or {}).get('name') or ''

            answered_map = state.get('answered') or {}
            parent = c.get('parent_id') or (c.get('parent') or {}).get('id')
            parent = str(parent) if parent is not None else ''
            our_replies = {str(v.get('reply_id')) for v in answered_map.values() if v.get('reply_id')}
            if answered_map.get(cid):
                continue      # already answered
            if parent and (parent in answered_map or parent in our_replies):
                continue      # a reply to our own reply, not a fresh ask
            if sender == me['id'] or (me['name'] and who and str(who).casefold()
                                      == str(me['name']).casefold()):
                continue      # the channel's own comment
            if not text.strip() or emoji_only(text):
                continue      # an emoji, a sticker, a heart: nothing to answer
            wants = has_word(text, accepted)
            body = ''
            if wants:
                # they already asked: the answer is the clause and the link, never the ask
                body = article_reply(article_for_caption(item.get('caption')))
            if not body:
                body = gate_line()
            if not body:
                log('  no line in assets/gate.json, nothing to say to %s' % cid)
                continue
            if too_old(c.get('timestamp') or c.get('created_time')):
                skipped += 1
                log('  old comment, left alone: %s' % cid)
                continue
            if daily_left(state) <= 0:
                log('  daily cap reached (%d), nothing more today' % DAILY_CAP)
                break
            if answered >= MAX_REPLIES_PER_RUN:
                log('  run cap reached (%d), the rest waits for the next run'
                    % MAX_REPLIES_PER_RUN)
                break

            try:
                existing = comments_of(cid, token, platform)
            except ApiError as e:
                log('%s: permission error reading replies on %s: %s' % (platform, cid, e))
                return answered, skipped, 'permission error %s' % e.code
            mine = [r for r in existing
                    if str((r.get('from') or {}).get('id')) == me['id']]
            if mine:
                state.setdefault('answered', {})[cid] = {
                    'platform': platform, 'at': iso(now_utc()),
                    'reply_id': str(mine[0].get('id')), 'note': 'found already replied'}
                continue

            if dry:
                log('  would reply to %s (%s) with %r' % (cid, who or 'unknown', body[:120]))
                answered += 1
                continue
            try:
                res = reply(cid, token, platform, body)
            except ApiError as e:
                if e.permission:
                    log('%s: permission error replying to %s: %s' % (platform, cid, e))
                    return answered, skipped, 'permission error %s' % e.code
                skipped += 1
                log('%s: reply failed on %s, continuing: %s' % (platform, cid, e))
                continue
            state.setdefault('answered', {})[cid] = {
                'platform': platform, 'at': iso(now_utc()),
                'reply_id': str((res or {}).get('id') or '')}
            answered += 1
            count_reply(state)
            log('  replied: %s %s (%s)' % (platform, cid, who or 'unknown'))

        if not dry and item['count'] is not None:
            seen[key] = {'comments': item['count'], 'at': iso(now_utc())}
    log('%s: %d comment(s) read in all' % (platform, seen_comments))
    return answered, skipped, None


def prune(state):
    """Keep the file small: the newest 300 answered ids and 60 post counts are enough."""
    answered = state.get('answered') or {}
    if len(answered) > 300:
        keep = sorted(answered.items(), key=lambda kv: kv[1].get('at') or '', reverse=True)[:300]
        state['answered'] = dict(keep)
    seen = state.get('seen') or {}
    if len(seen) > 60:
        keep = sorted(seen.items(), key=lambda kv: kv[1].get('at') or '', reverse=True)[:60]
        state['seen'] = dict(keep)


def main():
    ap = argparse.ArgumentParser(description='Reply publicly to comment-gate comments.')
    ap.add_argument('--dry-run', action='store_true',
                    help='log what would be replied to and write nothing')
    ap.add_argument('--force', action='store_true',
                    help='reply even when assets/gate.json has enabled false')
    args = ap.parse_args()

    if not gate_line():
        log('SUMMARY nothing done: assets/gate.json has no line')
        return 0
    if not gate().get('enabled') and not args.force:
        # main 2026-12-19: the gate is off until pk says go, and the bot is not the way
        # around that. A scheduled run logs what it would say and writes nothing.
        if not args.dry_run:
            log('gate: enabled is false in assets/gate.json, so this run only logs '
                '(pass --force to reply anyway)')
        args.dry_run = True

    accepted = words()
    state = load_json(STATE, {'answered': {}, 'seen': {}})
    state.setdefault('answered', {})
    state.setdefault('seen', {})
    before = json.dumps(state.get('answered') or {}, sort_keys=True)

    tokens = {'instagram': os.environ.get('IG_TOKEN', '').strip(),
              'facebook': os.environ.get('FB_PAGE_TOKEN', '').strip()}
    missing = [name for name, tok in (('IG_TOKEN', tokens['instagram']),
                                      ('FB_PAGE_TOKEN', tokens['facebook'])) if not tok]
    if missing:
        log('SUMMARY nothing done: missing secret %s' % ', '.join(missing))
        return 0

    if os.environ.get('DIAG', '').strip().lower() in ('1', 'true', 'yes'):
        diagnose(tokens['facebook'])

    total_answered = total_skipped = 0
    stopped = []
    for platform in ('instagram', 'facebook'):
        answered, skipped, why = run_platform(platform, tokens[platform], state, accepted,
                                              args.dry_run)
        total_answered += answered
        total_skipped += skipped
        if why:
            stopped.append('%s: %s' % (platform, why))

    if not args.dry_run:
        prune(state)
        # main 2026-12-19: an answer is committed at once. The post counts are saved at most
        # once an hour: they keep a quiet run from re-reading every post's comments, which
        # would spend the account's 200-calls-an-hour allowance for nothing.
        saved_at = state.get('seen_saved')
        stale = True
        if saved_at:
            try:
                stale = (now_utc() - datetime.datetime.fromisoformat(saved_at)).total_seconds() > 3600
            except ValueError:
                stale = True
        if json.dumps(state.get('answered') or {}, sort_keys=True) != before \
                or (stale and state.get('seen')):
            state['seen_saved'] = iso(now_utc())
            save_state(state)
            log('state: written, %d answered id(s) on file' % len(state['answered']))
        else:
            log('state: unchanged, nothing to commit')

    log('SUMMARY %s: %d repl%s, %d skipped, %d on file%s'
        % ('dry run' if args.dry_run else 'run',
           total_answered, 'y' if total_answered == 1 else 'ies', total_skipped,
           len(state['answered']),
           ('; stopped: ' + '; '.join(stopped)) if stopped else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
