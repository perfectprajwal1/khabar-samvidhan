#!/usr/bin/env python3
"""Footage scanner for the travel reel system: a place in, a licence and credit ledger out.

Source order is Pexels, then Pixabay, then Wikimedia Commons. The first source that yields a usable
clip is the one the run uses; the sources after it are recorded as not needed.

Resolution: the highest the source actually has, tried as 2160p, then 1440p, then 1080p, with the
best bitrate available at that resolution. Nothing below 1080p is used at all, and a source above
the 1080x1920 output is never downscaled: the file is kept at its own resolution. A clip that would
blow the size cap drops to the next resolution down, and the ledger says what it was capped at and
why.

Nothing here posts, and nothing here clears rights. Every clip lands pending item and frame review,
and the ledger says so in those words.

    PEXELS_API_KEY=... PIXABAY_API_KEY=... \
      python3 scripts/footage_scan.py --place "Pokhara" --action walking --out out/footage-scan

Wikimedia Commons needs no key. Its licence is read from the file page's own licence fields and only
CC BY and CC BY-SA are accepted.

Writes, in --out: record.json (the ledger), asset-credits.txt (credit lines), clips/ (downloads and
one contact sheet per clip), cache/ (24h search results, never a key).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import contact_sheet  # noqa: E402
import pexels_clips  # noqa: E402
import pixabay_clips  # noqa: E402
import wikimedia_clips  # noqa: E402

ROOT = HERE.parent
CREDIT_TEMPLATE = ROOT / 'templates' / 'asset-credits.txt'
LICENCES = {'Pixabay': ('Pixabay Content License', pixabay_clips.LICENSE),
            'Pexels': ('Pexels License', pexels_clips.LICENSE)}
SOURCES = ('Pexels', 'Pixabay', 'Wikimedia')
NEEDS_KEY = ('Pexels', 'Pixabay')
MIN_DIM = 1080
TIERS = (2160, 1440, 1080)
MAX_CLIP_BYTES = 80_000_000
PENDING = ('Illustrative footage, not evidence of the place as it is today. '
           'Pending item rights and sampled-frame review before any render.')


def build_query(place, action=None, setting=None):
    """The literal search string. Words are kept as given; nothing is broadened or translated."""
    parts = [' '.join(str(x).split()) for x in (place, action, setting) if str(x or '').strip()]
    if not parts:
        raise ValueError('a place is required')
    q = ' '.join(parts)
    if len(q) > 100:
        raise ValueError('query is %d characters; shorten the place or the setting instead of '
                         'cutting it silently' % len(q))
    return q


def probe(path):
    """Width, height and duration from ffprobe. Never raises: an unreadable clip is recorded, not lost."""
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                            'stream=width,height,duration:format=duration', '-of', 'json', str(path)],
                           capture_output=True, text=True, check=True)
        d = json.loads(r.stdout or '{}')
        st = (d.get('streams') or [{}])[0]
        dur = st.get('duration') or (d.get('format') or {}).get('duration')
        return {'width': int(st['width']) if st.get('width') else None,
                'height': int(st['height']) if st.get('height') else None,
                'duration_s': round(float(dur), 2) if dur else None}
    except Exception as e:
        return {'width': None, 'height': None, 'duration_s': None, 'probe_error': type(e).__name__}


def short_side(width, height):
    if not width or not height:
        return None
    return min(int(width), int(height))


def meets_floor(width, height, min_dim=MIN_DIM):
    side = short_side(width, height)
    return side is not None and side >= min_dim


def tier_of(width, height):
    """2160, 1440 or 1080 for a clip that clears the floor; None below it."""
    side = short_side(width, height)
    if side is None or side < MIN_DIM:
        return None
    return max(t for t in TIERS if side >= t)


def estimated_bitrate(version, duration):
    """Bits per second, from the provider's own size when it gives one."""
    size = version.get('size') or version.get('bytes') or 0
    if size and duration:
        return int(float(size) * 8 / float(duration))
    return version.get('bitrate') or None


def version_key(version, duration):
    """Highest resolution first, then the best bitrate at that resolution, then the longer shot."""
    side = short_side(version.get('width'), version.get('height')) or 0
    return (-side, -(estimated_bitrate(version, duration) or 0), -(duration or 0))


def record_clip(provider, ident, source_url, creator, licence, licence_url, file_path, query,
                contact=None, licence_statement=None, licence_version=None, extra=None):
    """One ledger row: what the clip is, who made it, what licence it carries, and its hash."""
    raw = Path(file_path).read_bytes()
    rec = {'id': '%s-%s' % (provider.lower(), ident), 'provider': provider, 'asset_id': str(ident),
           'source_url': source_url, 'creator': creator, 'licence': licence,
           'licence_url': licence_url, 'licence_statement': licence_statement,
           'licence_version': licence_version,
           'licence_checked_at': time.strftime('%Y-%m-%d', time.gmtime()),
           'downloaded_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'file': str(file_path), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
           'query': query, 'cost': 0, 'commercial_ok': False, 'rights_reviewed': False,
           'frames_reviewed': False, 'illustrative': True, 'note': PENDING,
           'contact_sheet': str(contact) if contact else None}
    rec.update(probe(file_path))
    rec['short_side'] = short_side(rec.get('width'), rec.get('height'))
    rec['resolution'] = ('%sx%s' % (rec['width'], rec['height'])
                         if rec.get('width') and rec.get('height') else None)
    rec['resolution_tier'] = tier_of(rec.get('width'), rec.get('height'))
    rec['bitrate_bps'] = (int(len(raw) * 8 / rec['duration_s']) if rec.get('duration_s') else None)
    rec['megabytes'] = round(len(raw) / 1_000_000, 1)
    if extra:
        rec.update(extra)
    return rec


def _opts(opener):
    return {'opener': opener} if opener else {}


def _sheet(path, clips_dir, want):
    if not want:
        return None
    dest = Path(clips_dir) / (Path(path).stem + '-contact.jpg')
    try:
        return contact_sheet.make(path, dest)
    except Exception:
        return None  # a missing sheet is recorded as null, never fatal


def _provider_candidates(provider, data, q, min_dim):
    """(hit, [versions best first]) per hit, best hit first, for Pexels and Pixabay."""
    # The adapter's rank() hands back the chosen version only, so the raw hit is looked up by id:
    # every version the source has is what the resolution tiers are chosen from.
    if provider == 'Pixabay':
        ranked = pixabay_clips.rank(data, q)
        full = {h.get('id'): h for h in (data.get('hits') or [])}
    else:
        ranked = pexels_clips.rank(data, q)
        full = {h.get('id'): h for h in (data.get('videos') or [])}
    out = []
    for hit, _ in ranked:
        source_hit = full.get(hit.get('id'), hit)
        if provider == 'Pixabay':
            versions = [{'url': v['url'], 'width': v.get('width'), 'height': v.get('height'),
                         'size': v.get('size')}
                        for v in (source_hit.get('videos') or {}).values() if v.get('url')]
        else:
            versions = [{'url': v['link'], 'width': v.get('width'), 'height': v.get('height'),
                         'quality': v.get('quality')}
                        for v in (source_hit.get('video_files') or [])
                        if v.get('link') and v.get('file_type') == 'video/mp4']
        versions = [v for v in versions if meets_floor(v.get('width'), v.get('height'), min_dim)]
        if not versions:
            continue
        duration = hit.get('duration')
        versions.sort(key=lambda v: version_key(v, duration))
        out.append((hit, versions))
    out.sort(key=lambda hv: version_key(hv[1][0], hv[0].get('duration')))
    return out


def _collect_provider(provider, q, key, outdir, max_clips, min_dim, contact, max_bytes,
                      search_opener, download_opener):
    clips_dir = Path(outdir) / 'clips'
    if provider == 'Pixabay':
        data = pixabay_clips.search(q, key, Path(outdir) / 'cache', **_opts(search_opener), min_height=min_dim)
        fetch = pixabay_clips.download
        name, url = LICENCES['Pixabay']
    else:
        data = pexels_clips.search(q, key, Path(outdir) / 'cache', **_opts(search_opener), min_height=min_dim)
        fetch = pexels_clips.download
        name, url = LICENCES['Pexels']
    clips, skipped = [], []
    for hit, versions in _provider_candidates(provider, data, q, min_dim):
        if len(clips) >= max_clips:
            break
        cap_note = None
        for version in versions:
            size = version.get('size')
            if size and size > max_bytes:
                cap_note = ('%dp file is %.0f MB, over the %d MB cap; took the next resolution down'
                            % (tier_of(version.get('width'), version.get('height')) or 0,
                               size / 1_000_000, max_bytes // 1_000_000))
                continue
            try:
                got = fetch(hit, version, clips_dir, **_opts(download_opener))
            except ValueError as e:
                if 'cap' in str(e).lower():
                    cap_note = '%s; took the next resolution down' % e
                    continue
                skipped.append({'id': hit['id'], 'provider': provider, 'reason': '%s: %s' % (type(e).__name__, e)})
                break
            except Exception as e:
                skipped.append({'id': hit['id'], 'provider': provider, 'reason': '%s: %s' % (type(e).__name__, e)})
                break
            path = got['path'] if isinstance(got, dict) else got
            raw = Path(path).stat().st_size
            if raw > max_bytes:
                Path(path).unlink(missing_ok=True)
                cap_note = ('%dp file came to %.0f MB, over the %d MB cap; took the next resolution down'
                            % (tier_of(version.get('width'), version.get('height')) or 0,
                               raw / 1_000_000, max_bytes // 1_000_000))
                continue
            meta = probe(path)
            if not meets_floor(meta.get('width'), meta.get('height'), min_dim):
                skipped.append({'id': hit['id'], 'provider': provider,
                                'reason': 'below the %dp floor after download (%sx%s)'
                                          % (min_dim, meta.get('width'), meta.get('height'))})
                break
            clips.append(record_clip(provider, hit['id'], hit.get('pageURL'),
                                     hit.get('user') or 'unknown contributor', name, url, path, q,
                                     _sheet(path, clips_dir, contact),
                                     extra={'cap_note': cap_note,
                                            'source_bitrate_bps': estimated_bitrate(version, hit.get('duration')),
                                            'chosen_version': {'width': version.get('width'),
                                                               'height': version.get('height'),
                                                               'size': version.get('size')}}))
            break
    status = {'status': 'ok' if clips else 'no-usable-clip',
              'results': len(data.get('hits') or data.get('videos') or []),
              'kept': len(clips), 'skipped': len(skipped)}
    return clips, status, skipped


def _collect_wikimedia(q, key, outdir, max_clips, min_dim, contact, max_bytes,
                        search_opener, download_opener, page_opener, runner):
    """Commons: CC BY and CC BY-SA only, licence read from the file page, 1080p floor, size cap."""
    clips_dir = Path(outdir) / 'clips'
    data = wikimedia_clips.search(q, Path(outdir) / 'cache', **_opts(search_opener))
    candidates = [f for f in wikimedia_clips.rank(data, q)
                  if meets_floor(f.get('width'), f.get('height'), min_dim)]
    candidates.sort(key=lambda f: (-(short_side(f.get('width'), f.get('height')) or 0),
                                   -(f.get('duration_s') or 0), f.get('size') or 0))
    clips, skipped = [], []
    for f in candidates:
        if len(clips) >= max_clips:
            break
        verdict = f.get('licence') or {'ok': False, 'reason': 'licence not read'}
        if not verdict.get('ok'):
            skipped.append({'id': f['id'], 'provider': 'Wikimedia', 'reason': verdict.get('reason'),
                            'source_url': f.get('source_url')})
            continue
        try:
            got = wikimedia_clips.download(f, clips_dir, **({'opener': download_opener} if download_opener else {}),
                                           max_bytes=max_bytes)
        except Exception as e:
            skipped.append({'id': f['id'], 'provider': 'Wikimedia',
                            'reason': '%s: %s' % (type(e).__name__, e), 'source_url': f.get('source_url')})
            continue
        path = got['path']
        meta = probe(path)
        if not meets_floor(meta.get('width'), meta.get('height'), min_dim):
            skipped.append({'id': f['id'], 'provider': 'Wikimedia',
                            'reason': 'below the %dp floor after download (%sx%s)'
                                      % (min_dim, meta.get('width'), meta.get('height')),
                            'source_url': f.get('source_url')})
            continue
        clips.append(record_clip('Wikimedia', f['id'], f.get('source_url'), f.get('creator'),
                                 verdict['licence'], verdict.get('licence_url'), path, q,
                                 _sheet(path, clips_dir, contact),
                                 extra={'title': f.get('title'),
                                        'provider_name': 'Wikimedia Commons',
                                        'licence_evidence': 'file page licence fields (Commons API)',
                                        'licence_short': f.get('licence_short'),
                                        'usage_terms': f.get('usage_terms'),
                                        'mime': f.get('mime'),
                                        'cap_note': None}))
    status = {'status': 'ok' if clips else 'no-usable-clip',
              'results': len(wikimedia_clips.files(data)), 'kept': len(clips), 'skipped': len(skipped)}
    return clips, status, skipped


COLLECTORS = {
    'Pexels': lambda q, key, outdir, mc, md, ct, mb, so, do, po, rn: _collect_provider(
        'Pexels', q, key, outdir, mc, md, ct, mb, so, do),
    'Pixabay': lambda q, key, outdir, mc, md, ct, mb, so, do, po, rn: _collect_provider(
        'Pixabay', q, key, outdir, mc, md, ct, mb, so, do),
    'Wikimedia': _collect_wikimedia,
}


def redact(text, keys):
    """Strip any API key from a message before it reaches the ledger. Belt and braces: adapters never log one."""
    out = str(text)
    for k in (keys or {}).values():
        if k and len(str(k)) >= 8:
            out = out.replace(str(k), '[REDACTED]')
    return out


def credit_lines(clips, template=CREDIT_TEMPLATE):
    """One credit line per clip, from the template's first line that is not a comment."""
    line = None
    if Path(template).exists():
        for row in Path(template).read_text().splitlines():
            if row.strip() and not row.strip().startswith('#'):
                line = row.strip()
                break
    line = line or ('Footage: {creator} / {provider} / {source_url} / {licence} ({licence_url}) '
                    '(illustrative, not event evidence).')
    return [line.format(creator=c.get('creator') or 'unknown contributor',
                        provider=c.get('provider_name') or c['provider'],
                        source_url=c.get('source_url'), licence=c['licence'],
                        licence_url=c.get('licence_url'), id=c['id'], resolution=c.get('resolution'))
            for c in clips]


def write_outputs(outdir, report):
    """record.json plus asset-credits.txt. Returns their paths."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    record = outdir / 'record.json'
    record.write_text(json.dumps(report, indent=2) + '\n')
    credits = outdir / 'asset-credits.txt'
    lines = credit_lines(report['clips'])
    credits.write_text('# Footage credits, generated by scripts/footage_scan.py. Not a rights clearance.\n'
                       + ('\n'.join(lines) + '\n' if lines else '# No clip was kept in this run.\n'))
    return str(record), str(credits)


def scan(place, outdir, keys, action=None, setting=None, max_clips=2, contact=True, min_dim=MIN_DIM,
         max_bytes=MAX_CLIP_BYTES, sources=SOURCES, search_opener=None, download_opener=None,
         page_opener=None, ytdlp_runner=None, clock=time.time):
    """Search in source order, stop at the first source that yields usable clips, write the ledger."""
    q = build_query(place, action, setting)
    outdir = Path(outdir)
    (outdir / 'clips').mkdir(parents=True, exist_ok=True)
    keys = keys or {}
    report = {'query': q, 'place': place, 'action': action, 'setting': setting,
              'started_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
              'min_short_side': min_dim, 'tiers': list(TIERS),
              'max_clip_bytes': max_bytes, 'source_order': list(sources),
              'source_used': None, 'sources': {}, 'clips': [], 'skipped': [],
              'posted': False, 'posting': 'none - this scanner writes a ledger and posts nowhere'}
    for source in sources:
        if report['clips']:
            report['sources'][source] = {'status': 'not-needed',
                                         'reason': 'usable footage came from %s first' % report['source_used']}
            continue
        if source in NEEDS_KEY and not str(keys.get(source) or '').strip():
            report['sources'][source] = {'status': 'skipped', 'reason': 'no API key in the environment'}
            continue
        try:
            clips, status, skipped = COLLECTORS[source](
                q, str(keys.get(source) or '').strip(), outdir, max_clips, min_dim, contact, max_bytes,
                search_opener, download_opener, page_opener, ytdlp_runner)
        except Exception as e:
            report['sources'][source] = {'status': 'failed', 'error': redact('%s: %s' % (type(e).__name__, e), keys)}
            continue
        report['sources'][source] = status
        report['skipped'].extend(skipped)
        if clips:
            report['clips'].extend(clips)
            report['source_used'] = source
    report['finished_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    report = json.loads(redact(json.dumps(report), keys))
    record, credits = write_outputs(outdir, report)
    report['_record'] = record
    report['_credits'] = credits
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description='Search footage for one place and record licence and credit.')
    ap.add_argument('--place', required=True)
    ap.add_argument('--action')
    ap.add_argument('--setting')
    ap.add_argument('--max-clips', type=int, default=2)
    ap.add_argument('--min-short-side', type=int, default=MIN_DIM)
    ap.add_argument('--max-clip-mb', type=int, default=MAX_CLIP_BYTES // 1_000_000)
    ap.add_argument('--out', default='out/footage-scan')
    ap.add_argument('--no-contact-sheet', action='store_true')
    a = ap.parse_args(argv)
    keys = {'Pexels': os.environ.get('PEXELS_API_KEY', ''),
            'Pixabay': os.environ.get('PIXABAY_API_KEY', '')}
    report = scan(a.place, a.out, keys, action=a.action, setting=a.setting, max_clips=a.max_clips,
                  contact=not a.no_contact_sheet, min_dim=a.min_short_side,
                  max_bytes=a.max_clip_mb * 1_000_000)
    for name, st in report['sources'].items():
        print('%-8s %s' % (name, json.dumps(st)))
    for c in report['clips']:
        print('kept %s  %s (%s)  %ss  %s Mbps  %s  %s'
              % (c['id'], c.get('resolution'), c.get('resolution_tier'), c.get('duration_s'),
                 round((c.get('bitrate_bps') or 0) / 1_000_000, 1), c['licence'], c.get('source_url')))
        if c.get('cap_note'):
            print('      capped: %s' % c['cap_note'])
    print('ledger: %s' % report['_record'])
    print('credits: %s' % report['_credits'])
    print('clips kept: %d from %s; posted nowhere' % (len(report['clips']), report['source_used'] or 'no source'))
    return 0 if report['clips'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
