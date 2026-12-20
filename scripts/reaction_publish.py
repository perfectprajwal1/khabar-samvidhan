#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The only way a food reaction reel is allowed to publish.

main 2026-12-20, permanent: a reaction reel went to the Khabar Minute accounts tonight and it
must never happen again. That is a rule about destinations, not about care, so it lives in one
place that every reaction publish goes through:

  * `assets/reaction_channels.json` is the reaction reel's own destination mapping. It is empty
    until pk names the accounts the food reactions belong on.
  * a destination that is missing is a refusal, not a fallback to the constitution chain's
    channels;
  * a destination that resolves to any Khabar Minute identity - the Instagram user id, the
    Facebook page id, the TikTok handles, the YouTube channel, or one of Buffer's Khabar Minute
    channel ids - is refused outright, by id and by name, before any call that can post.

    python3 scripts/reaction_publish.py --show
    python3 scripts/reaction_publish.py --network instagram --url URL --caption TEXT --credit LINE
    python3 scripts/reaction_publish.py --network tiktok --url URL --caption TEXT --check-only

Exit codes: 0 published or checked clean, 3 refused by the rule (nothing was sent), 1 failed.
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

MAP = ROOT / 'assets' / 'reaction_channels.json'
NETWORKS = ('instagram', 'facebook', 'tiktok', 'youtube')
REFUSED = 3


class Refused(Exception):
    """The rule said no. Nothing has been sent."""


def mapping():
    try:
        data = json.loads(MAP.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise Refused('the reaction destination map could not be read (%s): nothing publishes'
                      % exc)
    return data


def forbidden(data=None):
    data = data if data is not None else mapping()
    rule = data.get('forbidden') or {}
    return {'ids': {str(rule.get('instagram_user_id') or ''), str(rule.get('facebook_page_id') or '')}
            | set(str(i) for i in (rule.get('buffer_channel_ids') or [])),
            'names': {str(rule.get('instagram_username') or ''),
                      str(rule.get('youtube_channel') or '')}
            | set(str(h) for h in (rule.get('tiktok_handles') or []))}


def _clean(value):
    return str(value or '').strip().lstrip('@').lower()


def is_khabar_minute(ident=None, name=None, rule=None):
    """Does this resolved destination belong to a Khabar Minute account?"""
    rule = rule or forbidden()
    if ident and str(ident).strip() in rule['ids']:
        return True
    if name and _clean(name) in {_clean(n) for n in rule['names'] if n}:
        return True
    return False


def destination(network, data=None):
    """The named destination for this network, or a refusal. There is no default."""
    data = data if data is not None else mapping()
    if network not in NETWORKS:
        raise Refused('%s is not a reaction destination (the reaction map covers %s)'
                      % (network, ', '.join(NETWORKS)))
    got = (data.get('destinations') or {}).get(network)
    if not got:
        raise Refused('no %s destination for reaction reels: pk has not named the account the '
                      'food reactions belong on, and they are never published to the constitution '
                      'chain\'s channels instead' % network)
    if isinstance(got, dict):
        ident = got.get('id') or got.get('channel_id')
        name = got.get('name') or got.get('handle') or got.get('username')
    else:
        ident, name = str(got), str(got)
    if is_khabar_minute(ident, name):
        raise Refused('the %s destination in the reaction map (%s / %s) is a Khabar Minute '
                      'account, and a reaction reel never goes there' % (network, ident, name))
    return {'id': ident, 'name': name}


def guard(network, resolved, data=None):
    """Check what the platform actually answered against the rule before anything posts."""
    data = data if data is not None else mapping()
    wanted = destination(network, data)
    rule = forbidden(data)
    ident = str((resolved or {}).get('id') or '')
    name = (resolved or {}).get('name') or (resolved or {}).get('username') or ''
    if is_khabar_minute(ident, name, rule):
        raise Refused('the %s account this token speaks for is %s (%s), a Khabar Minute account, '
                      'and a reaction reel never goes there' % (network, name or '?', ident))
    if wanted['id'] and ident and str(wanted['id']) != ident:
        raise Refused('the %s destination in the reaction map is %s, but the platform answered '
                      'for %s: refusing rather than posting to an account nobody named'
                      % (network, wanted['id'], ident))
    return True


def caption_text(caption, credit=''):
    caption = str(caption or '').strip()
    credit = str(credit or '').strip()
    if not caption:
        raise Refused('no caption given')
    return caption + ('\n' + credit if credit else '')


def publish_instagram(url, caption, credit='', check_only=False, token=None):
    import meta_publish as mp
    # The rule comes first, before the key and before the platform: with no destination named,
    # nothing publishes whatever else is or is not in the run.
    destination('instagram')
    token = (token or os.environ.get('IG_TOKEN', '')).strip()
    if not token:
        raise Refused('no IG_TOKEN in this run')
    text = caption_text(caption, credit)
    who = mp.instagram_identity(token)
    guard('instagram', {'id': who['id'], 'name': who['name']})
    if check_only:
        print('reaction map: instagram is %s (%s), and it is not Khabar Minute'
              % (who['name'] or '?', who['id']))
        return None
    pid = mp.publish_instagram(who, text, url)
    print('instagram: published, id %s %s' % (pid, mp.permalink(who, pid) or ''))
    return pid


def publish_buffer(network, url, caption, credit='', check_only=False, key=None):
    import buffer_queue as bq
    destination(network)
    key = (key or os.environ.get('BUFFER_API_KEY', '')).strip()
    if not key:
        raise Refused('no BUFFER_API_KEY in this run')
    text = caption_text(caption, credit)
    org = bq.org_id(key)
    channels = {c['service']: c for c in bq.channels(key, org)}
    got = channels.get(network)
    if not got:
        raise Refused('Buffer has no %s channel in this organization' % network)
    guard(network, {'id': got['id'], 'name': got.get('name')})
    if check_only:
        print('reaction map: %s is %s (%s), and it is not Khabar Minute'
              % (network, got.get('name'), got['id']))
        return None
    raise Refused('%s is checked clean, but the Buffer posting call for reaction reels is not '
                  'wired up yet: nothing was sent' % network)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Publish a food reaction reel, or refuse to.')
    ap.add_argument('--network', choices=NETWORKS)
    ap.add_argument('--url')
    ap.add_argument('--caption')
    ap.add_argument('--credit', default='')
    ap.add_argument('--check-only', action='store_true')
    ap.add_argument('--show', action='store_true')
    args = ap.parse_args(argv)
    try:
        if args.show or not args.network:
            data = mapping()
            dests = data.get('destinations') or {}
            print('reaction destinations:')
            for network in NETWORKS:
                print('  %-9s %s' % (network, dests.get(network) or 'NOT NAMED - nothing publishes'))
            rule = forbidden(data)
            print('forbidden ids:   %s' % ', '.join(sorted(i for i in rule['ids'] if i)))
            print('forbidden names: %s' % ', '.join(sorted(n for n in rule['names'] if n)))
            return 0
        if not args.url:
            raise Refused('no --url: Meta and Buffer both fetch the reel from a public URL')
        if args.network == 'instagram':
            publish_instagram(args.url, args.caption, args.credit, args.check_only)
        else:
            publish_buffer(args.network, args.url, args.caption, args.credit, args.check_only)
        return 0
    except Refused as exc:
        print('REACTION PUBLISH REFUSED: %s' % exc)
        return REFUSED


if __name__ == '__main__':
    sys.exit(main())
