"""Wikimedia Commons adapter: CC BY and CC BY-SA videos only.

The licence is read from the file page's own licence fields, through the Commons API: the same
LicenseShortName, UsageTerms and LicenseUrl values the page displays in its licensing section.
CC BY and CC BY-SA are accepted. NC and ND are rejected. A file whose licence cannot be read, and
any licence that is neither CC BY nor CC BY-SA (public domain and CC0 included), is unusable here.

Search results are cached 24h. Downloads come only from upload.wikimedia.org. No key is needed.
"""
import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = 'https://commons.wikimedia.org/w/api.php'
UA = 'KhabarTravel/1.0 (travel reel footage scan)'
META = 'LicenseShortName|LicenseUrl|UsageTerms|Artist|Credit|ObjectName'
NC_ND = re.compile(r'\bnc\b|\bnd\b|non-?commercial|no-?deriv|-nc\b|-nd\b|\bnc-|\bnd-', re.I)
CC_BY = re.compile(r'\bcc[ -]?by([ -]?sa)?\b', re.I)


def _cache_path(cache, name):
    p = Path(cache)
    p.mkdir(parents=True, exist_ok=True)
    return p / (hashlib.sha256(json.dumps(name).encode()).hexdigest() + '.json')


def strip_html(value):
    """The artist field is HTML. Keep the words, drop the markup."""
    text = re.sub(r'<[^>]+>', ' ', value or '')
    return ' '.join(html.unescape(text).split())


def licence_verdict(short, url=None, usage=None):
    """Accept CC BY and CC BY-SA, reject NC and ND, reject anything unreadable."""
    parts = [x.strip() for x in (short, usage) if x and x.strip()]
    statement = parts[0] if parts else ''
    for part in parts[1:]:
        if part.lower() not in statement.lower() and statement.lower() not in part.lower():
            statement += ' ' + part
    if not statement:
        return {'ok': False, 'reason': 'no licence field on the file page; unusable'}
    if NC_ND.search(statement):
        return {'ok': False, 'reason': 'licence "%s" is NC or ND; unusable' % statement}
    if not CC_BY.search(statement):
        return {'ok': False, 'reason': 'licence "%s" is not CC BY or CC BY-SA; unusable' % statement}
    return {'ok': True, 'licence': (short or usage).strip(), 'licence_url': url or None,
            'licence_statement': statement,
            'reason': 'CC BY or CC BY-SA, read from the file page'}


def search(q, cache, opener=urllib.request.urlopen, clock=time.time, limit=10):
    """One API call: video files on Commons matching the place, with their licence fields."""
    path = _cache_path(cache, ['wikimedia', q, limit])
    if path.exists():
        d = json.loads(path.read_text())
        if clock() - d.get('at', 0) < 86400:
            return d['data']
    url = API + '?' + urllib.parse.urlencode({
        'action': 'query', 'format': 'json', 'generator': 'search',
        'gsrsearch': '%s filetype:video' % q, 'gsrnamespace': 6, 'gsrlimit': limit,
        'prop': 'imageinfo', 'iiprop': 'url|size|mime|mediatype|extmetadata',
        'iiextmetadatafilter': META})
    try:
        with opener(urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'}), timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError('Wikimedia HTTP %d; stopped without retry' % int(e.code)) from None
    except urllib.error.URLError:
        raise RuntimeError('Wikimedia network failure; stopped without retry') from None
    except Exception as e:
        raise RuntimeError('Wikimedia response failure (%s); stopped without retry' % type(e).__name__) from None
    path.write_text(json.dumps(dict(at=clock(), data=data)))
    return data


def files(data):
    """One flat record per video file: page, file url, size, resolution, duration, licence fields."""
    out = []
    for page in ((data.get('query') or {}).get('pages') or {}).values():
        info = (page.get('imageinfo') or [{}])[0]
        if not info.get('url') or (info.get('mediatype') or '').upper() != 'VIDEO':
            continue
        meta = info.get('extmetadata') or {}

        def field(name):
            return (meta.get(name) or {}).get('value')

        short = field('LicenseShortName')
        usage = field('UsageTerms')
        out.append({'id': page.get('pageid') or info.get('url'),
                    'title': strip_html(field('ObjectName')) or (page.get('title') or '').replace('File:', ''),
                    'page_title': page.get('title'),
                    'source_url': info.get('descriptionurl'),
                    'url': info.get('url'),
                    'width': info.get('width'), 'height': info.get('height'),
                    'size': info.get('size'), 'mime': info.get('mime'),
                    'duration_s': round(float(info['duration']), 2) if info.get('duration') else None,
                    'creator': strip_html(field('Artist') or field('Credit')) or 'unknown contributor',
                    'licence_short': short, 'licence_url': field('LicenseUrl'),
                    'usage_terms': usage, 'licence': licence_verdict(short, field('LicenseUrl'), usage)})
    return out


def rank(data, q):
    """Literal words from the query in the title or page name, best match first."""
    tokens = set(w for w in re.findall(r'[a-z0-9]+', q.lower()) if w)
    out = []
    for f in files(data):
        words = set(re.findall(r'[a-z0-9]+', ((f['title'] or '') + ' ' + (f['page_title'] or '')).lower()))
        match = len(tokens & words)
        if match:
            out.append((match, f))
    return [f for _, f in sorted(out, key=lambda x: -x[0])]


def download(entry, outdir, opener=urllib.request.urlopen, max_bytes=80_000_000):
    """Fetch one file from upload.wikimedia.org. Returns {'path': ...}."""
    u = urllib.parse.urlparse(entry['url'])
    if u.scheme != 'https' or u.hostname != 'upload.wikimedia.org':
        raise ValueError('Unexpected video host')
    page = urllib.parse.urlparse(entry.get('source_url') or '')
    if page.scheme != 'https' or page.hostname != 'commons.wikimedia.org':
        raise ValueError('Unexpected source host')
    if entry.get('size') and int(entry['size']) > max_bytes:
        raise ValueError('Clip exceeds %d MB cap' % (max_bytes // 1_000_000))
    ext = Path(u.path).suffix.lower() or '.webm'
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    dest = outdir / ('wikimedia-%s%s' % (entry['id'], ext))
    if dest.exists() and dest.stat().st_size > 0:
        return {'path': str(dest)}
    try:
        with opener(urllib.request.Request(entry['url'], headers={'User-Agent': UA}), timeout=60) as r:
            raw = r.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        raise RuntimeError('Clip download HTTP %d; stopped without retry' % int(e.code)) from None
    except Exception as e:
        raise RuntimeError('Clip download failed (%s); stopped without retry' % type(e).__name__) from None
    if len(raw) > max_bytes:
        raise ValueError('Clip exceeds %d MB cap' % (max_bytes // 1_000_000))
    dest.write_bytes(raw)
    return {'path': str(dest)}
