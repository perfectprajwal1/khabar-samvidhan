"""YouTube adapter: Creative Commons Attribution videos only.

Two gates, and both have to pass:
1. The Data API search is filtered to videoLicense=creativeCommon, so a video published under
   the Standard YouTube licence never enters the candidate list.
2. The video's own watch page must state a Creative Commons Attribution licence. A page that
   states the Standard licence, or states no licence we can read, is unusable and gets skipped.
   A channel calling its own videos "free to use" is not a licence and never counts.

One search, no retries, results cached 24h. The API key is never written into a cache file,
a record or an error message. Downloads are only ever made after the page gate passes.
"""
import hashlib
import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = 'https://www.googleapis.com/youtube/v3/'
UA = 'KhabarTravel/1.0'
LICENCE_FIELD = re.compile(r'"license":"([^"]{0,160})"')
ISO_DURATION = re.compile(r'P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?')
DEEDS = {'3.0': 'https://creativecommons.org/licenses/by/3.0/',
         '4.0': 'https://creativecommons.org/licenses/by/4.0/'}
# YouTube's own licence help page states the licence type, not a CC version, and neither does the
# watch page. When the page names no version the record points at that page rather than assuming
# a deed: a wrong deed link in a credit line is a licensing claim nobody made.
UNSTATED_DEED = 'https://support.google.com/youtube/answer/2797468'


def _cache_path(cache, name):
    p = Path(cache)
    p.mkdir(parents=True, exist_ok=True)
    return p / (hashlib.sha256(json.dumps(name).encode()).hexdigest() + '.json')


def _cached(path, clock):
    if path.exists():
        d = json.loads(path.read_text())
        if clock() - d.get('at', 0) < 86400:
            return d.get('data')
    return None


def _get_json(url, opener, timeout=30):
    try:
        with opener(urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'}), timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError('YouTube API HTTP %d; stopped without retry' % int(e.code)) from None
    except urllib.error.URLError:
        raise RuntimeError('YouTube API network failure; stopped without retry') from None
    except Exception as e:
        raise RuntimeError('YouTube API response failure (%s); stopped without retry' % type(e).__name__) from None


def iso_seconds(text):
    m = ISO_DURATION.match(text or '')
    if not m:
        return None
    d, h, mi, s = m.groups()
    return round(int(d or 0) * 86400 + int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0), 1)


def search(q, key, cache, opener=urllib.request.urlopen, clock=time.time, max_results=10):
    """CC-only search plus the details the ranking needs. Returns {'items': [...]}."""
    path = _cache_path(cache, ['youtube', q, max_results])
    hit = _cached(path, clock)
    if hit is not None:
        return hit
    s_url = API + 'search?' + urllib.parse.urlencode(dict(
        part='snippet', type='video', videoLicense='creativeCommon', maxResults=max_results,
        q=q, key=key, safeSearch='strict'))
    s = _get_json(s_url, opener)
    ids = [i['id']['videoId'] for i in s.get('items', []) if (i.get('id') or {}).get('videoId')]
    items = []
    if ids:
        d = _get_json(API + 'videos?' + urllib.parse.urlencode(dict(
            part='snippet,contentDetails,status', id=','.join(ids), key=key, maxResults=50)), opener)
        for v in d.get('items', []):
            st = v.get('status') or {}
            sn = v.get('snippet') or {}
            items.append({'id': v.get('id'), 'title': sn.get('title', ''),
                          'channel': sn.get('channelTitle', ''),
                          'duration_s': iso_seconds((v.get('contentDetails') or {}).get('duration', '')),
                          'definition': (v.get('contentDetails') or {}).get('definition'),
                          'api_license': st.get('license')})
    data = {'items': items}
    path.write_text(json.dumps(dict(at=clock(), data=data)))
    return data


def rank(data, q):
    """Literal subject words in the title, best first. No entity broadening."""
    tokens = set(w for w in q.lower().split() if w)
    out = []
    for it in data.get('items', []):
        if it.get('api_license') != 'creativeCommon':
            continue
        title = set(re.findall(r'[a-z0-9]+', (it.get('title') or '').lower()))
        match = len(tokens & title)
        if not match:
            continue
        out.append((match, it))
    return [it for _, it in sorted(out, key=lambda x: -x[0])]


BOT_MARKERS = ('sign in to confirm', 'captcha', "before you continue", 'consent.youtube.com')
API_LICENCE = 'Creative Commons Attribution license (reuse allowed)'


def read_licence(video_id, opener=urllib.request.urlopen, timeout=30):
    """What the video's own page states about its licence.

    Always returns a dict: {'ok': bool, 'source': 'page'|None, 'reason': str, ...licence fields}.
    The reason separates the ways a video can fail the gate, because they mean different things: a
    page that will not load at all (a bot check on a datacentre IP), a page that states the Standard
    YouTube licence, and a page with no licence field.
    """
    url = 'https://www.youtube.com/watch?' + urllib.parse.urlencode({'v': video_id, 'hl': 'en'})
    try:
        with opener(urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en-US,en'}), timeout=timeout) as r:
            page = r.read(4_000_000).decode('utf-8', 'replace')
    except Exception as e:
        return {'ok': False, 'source': None,
                'reason': 'video page could not be read (%s); licence unknown' % type(e).__name__}
    low = page.lower()
    if any(m in low for m in BOT_MARKERS):
        return {'ok': False, 'source': None,
                'reason': 'video page served a bot or consent check with no licence text'}
    m = LICENCE_FIELD.search(page)
    if not m:
        return {'ok': False, 'source': None, 'reason': 'no licence field on the video page'}
    statement = ' '.join(m.group(1).split())
    if not statement.lower().startswith('creative commons attribution'):
        return {'ok': False, 'source': None, 'explicit': True,
                'reason': 'video page states "%s"; not usable' % statement}
    version = next((v for v in ('4.0', '3.0') if v in statement), None)
    return {'ok': True, 'source': 'page', 'reason': 'Creative Commons Attribution, as stated on the video page',
            'licence': 'Creative Commons Attribution (CC BY)',
            'licence_statement': statement,
            'licence_version': version or 'not stated on the page',
            'licence_url': DEEDS.get(version, UNSTATED_DEED)}


def licence_for(item, opener=urllib.request.urlopen, timeout=30):
    """The licence gate for one search hit: the page text first, the Data API field as the fallback.

    pk, 2026-12-14: when the watch page cannot be read, YouTube's own Data API field may stand in.
    status.license has to equal creativeCommon; anything else stays unusable. The result always says
    which of the two cleared the clip, so a ledger row is never ambiguous about its evidence.
    """
    page = read_licence(item['id'], opener=opener, timeout=timeout)
    if page.get('ok'):
        page['page_reason'] = None
        return page
    if page.get('explicit'):
        # The page named a licence and it was not Creative Commons. A readable page wins over the
        # API field: the fallback exists for pages that cannot be read, not for ones that disagree.
        return {'ok': False, 'source': None,
                'reason': '%s; the API field status.license is %s but the page is readable and wins, '
                          'so it stays unusable' % (page.get('reason'), item.get('api_license') or 'missing'),
                'page_reason': page.get('reason')}
    if item.get('api_license') == 'creativeCommon':
        return {'ok': True, 'source': 'api',
                'reason': 'cleared on the YouTube Data API field status.license = creativeCommon',
                'page_reason': page.get('reason'),
                'licence': 'Creative Commons Attribution (CC BY)',
                'licence_statement': API_LICENCE,
                'licence_version': 'not stated by the API',
                'licence_url': UNSTATED_DEED}
    return {'ok': False, 'source': None,
            'reason': '%s; and the API field status.license is %s, so it stays unusable'
                      % (page.get('reason'), item.get('api_license') or 'missing'),
            'page_reason': page.get('reason')}

MAX_BYTES = 80_000_000
TIERS = (2160, 1440, 1080)


def download(video_id, outdir, runner=subprocess.run, tiers=TIERS, max_bytes=MAX_BYTES):
    """Fetch one clip at the highest resolution that fits the size cap.

    Tiers are tried in order, 2160p then 1440p then 1080p, and each one asks for the best bitrate at
    that resolution. A file over `max_bytes` is deleted and the next tier down is tried, so the
    ledger can say what it was capped at and why. Raises when yt-dlp is missing or no tier lands.
    """
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    dest = outdir / ('youtube-%s.mp4' % video_id)
    if dest.exists() and dest.stat().st_size > 0:
        return {'path': str(dest), 'tier': None, 'capped_from': None, 'capped_reason': None}
    url = 'https://www.youtube.com/watch?v=' + video_id
    capped_from, notes = None, []
    for tier in tiers:
        fmt = 'bv*[height<=%d]+ba/b[height<=%d]/bv*+ba/b' % (tier, tier)
        cmd = ['yt-dlp', '--no-playlist', '--no-warnings', '--quiet', '-f', fmt,
               '-S', 'res:%d,br' % tier, '--merge-output-format', 'mp4', '-o', str(dest), url]
        try:
            runner(cmd, check=True, capture_output=True, text=True)
        except FileNotFoundError:
            raise RuntimeError('yt-dlp is not installed; a YouTube clip cannot be downloaded') from None
        except subprocess.CalledProcessError as e:
            tail = ((e.stderr or '').strip().splitlines() or ['unknown error'])[-1]
            notes.append('%dp: %s' % (tier, tail[:160]))
            continue
        if not dest.exists() or dest.stat().st_size == 0:
            notes.append('%dp: yt-dlp reported success but wrote no file' % tier)
            continue
        size = dest.stat().st_size
        if size > max_bytes:
            dest.unlink()
            capped_from = tier
            notes.append('%dp file came to %.0f MB, over the %d MB cap'
                         % (tier, size / 1_000_000, max_bytes // 1_000_000))
            continue
        return {'path': str(dest), 'tier': tier, 'capped_from': capped_from,
                'capped_reason': ('; '.join(notes) + '; took %dp instead' % tier) if capped_from else None}
    raise RuntimeError('no tier downloaded within the cap: ' + '; '.join(notes[-3:]) if notes
                       else 'no tier produced a file')
