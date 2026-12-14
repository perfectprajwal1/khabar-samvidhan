"""Offline tests: no network, no API key, no posting.

Every source is stubbed. The provider adapters take an opener, and the ffmpeg steps run against a
clip generated on the spot.
"""
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import contact_sheet  # noqa: E402
import footage_scan  # noqa: E402
import pexels_clips  # noqa: E402
import pixabay_clips  # noqa: E402
import scan_summary  # noqa: E402
import wikimedia_clips  # noqa: E402

HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
needs_ffmpeg = pytest.mark.skipif(not HAVE_FFMPEG, reason='ffmpeg and ffprobe are not installed')


def make_clip(path, w=1080, h=1920, secs=2):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'color=c=gray:s=%dx%d:d=%d' % (w, h, secs), '-pix_fmt', 'yuv420p', str(path)],
                   check=True)
    return str(path)


def bytes_opener(payload):
    return lambda req, timeout=30: io.BytesIO(payload)


def test_query_is_literal_and_capped():
    assert footage_scan.build_query('Pokhara', 'walking', 'at sunrise') == 'Pokhara walking at sunrise'
    assert footage_scan.build_query('  Kathmandu   Durbar  ') == 'Kathmandu Durbar'
    with pytest.raises(ValueError):
        footage_scan.build_query('')
    with pytest.raises(ValueError):
        footage_scan.build_query('x' * 101)


def test_source_order_has_no_youtube():
    assert footage_scan.SOURCES == ('Pexels', 'Pixabay', 'Wikimedia')
    assert not (ROOT / 'scripts' / 'youtube_clips.py').exists()


def test_contact_sheet_command_is_the_house_recipe():
    argv = contact_sheet.command('clip.mp4', 'sheet.jpg')
    assert argv[0] == 'ffmpeg'
    assert argv[argv.index('-vf') + 1] == 'fps=1/2,scale=320:-2,tile=3x2'
    with pytest.raises(ValueError):
        contact_sheet.command('a.mp4', 'b.jpg', width=0)
    with pytest.raises(ValueError):
        contact_sheet.command('a.mp4', 'b.jpg', cols=9, rows=9)


@needs_ffmpeg
def test_contact_sheet_writes_a_jpeg(tmp_path):
    clip = make_clip(tmp_path / 'clip.mp4', 1080, 1920, 6)
    sheet = contact_sheet.make(clip, tmp_path / 'sheet.jpg')
    assert Path(sheet).stat().st_size > 1000


def pexels_opener(video_files=None, duration=20):
    files = video_files or [{'link': 'https://videos.pexels.com/video-files/555/555-hd.mp4',
                             'width': 1080, 'height': 1920, 'file_type': 'video/mp4'}]

    def opener(req, timeout=30):
        return io.BytesIO(json.dumps({'videos': [{
            'id': 555, 'url': 'https://www.pexels.com/video/pokhara-walk-555/',
            'user': {'name': 'Ram Shrestha'}, 'duration': duration, 'video_files': files}]}).encode())
    return opener


KEYS = {'Pexels': 'FAKE-PEXELS-KEY', 'Pixabay': 'FAKE-PIXABAY-KEY'}


@needs_ffmpeg
def test_pexels_first_and_the_ledger_records_licence_and_credit(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'pexels-555.mp4', 1080, 1920)
    report = footage_scan.scan('Pokhara', out, KEYS, action='walking', contact=False,
                               search_opener=pexels_opener())
    assert report['source_used'] == 'Pexels'
    assert report['sources']['Pixabay']['status'] == 'not-needed'
    assert report['sources']['Wikimedia']['status'] == 'not-needed'
    assert report['posted'] is False
    clip = report['clips'][0]
    assert clip['creator'] == 'Ram Shrestha'
    assert clip['resolution'] == '1080x1920' and clip['short_side'] == 1080
    assert clip['duration_s'] == 2.0 and clip['bytes'] > 0
    assert clip['licence'] == 'Pexels License'
    assert clip['rights_reviewed'] is False and clip['frames_reviewed'] is False
    assert len(clip['sha256']) == 64
    credits = (out / 'asset-credits.txt').read_text()
    assert 'Ram Shrestha' in credits and 'Pexels License' in credits
    for name in ('record.json', 'asset-credits.txt'):
        text = (out / name).read_text()
        for key in KEYS.values():
            assert key not in text
    for cached in (out / 'cache').glob('*.json'):
        for key in KEYS.values():
            assert key not in cached.read_text()


@needs_ffmpeg
def test_a_clip_below_1080p_is_skipped_whatever_its_source(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'pexels-555.mp4', 720, 1280)
    report = footage_scan.scan('Pokhara', out, {'Pexels': 'FAKE-PEXELS-KEY'}, action='walking',
                               contact=False, search_opener=pexels_opener())
    assert report['sources']['Pexels']['status'] == 'no-usable-clip'
    assert any('below the 1080p floor' in s['reason'] for s in report['skipped'])


@needs_ffmpeg
def test_the_highest_resolution_available_wins(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'pexels-555.mp4', 1440, 2560)
    report = footage_scan.scan('Pokhara', out, {'Pexels': 'FAKE-PEXELS-KEY'}, action='walking', contact=False,
                               search_opener=pexels_opener(video_files=[
                                   {'link': 'https://videos.pexels.com/1080.mp4', 'width': 1080, 'height': 1920,
                                    'file_type': 'video/mp4'},
                                   {'link': 'https://videos.pexels.com/1440.mp4', 'width': 1440, 'height': 2560,
                                    'file_type': 'video/mp4'}]))
    clip = report['clips'][0]
    assert clip['chosen_version'] == {'width': 1440, 'height': 2560, 'size': None}
    assert clip['resolution'] == '1440x2560' and clip['resolution_tier'] == 1440


def pixabay_cap_opener():
    def opener(req, timeout=30):
        return io.BytesIO(json.dumps({'hits': [{
            'id': 9, 'tags': 'pokhara walk', 'pageURL': 'https://pixabay.com/videos/id-9/',
            'user': 'Himal', 'duration': 20,
            'videos': {'uhd': {'url': 'https://cdn.pixabay.com/9-2160.mp4', 'width': 2160, 'height': 3840,
                               'size': 300_000_000},
                       'hd': {'url': 'https://cdn.pixabay.com/9-1440.mp4', 'width': 1440, 'height': 2560,
                              'size': 20_000_000}}}]}).encode())
    return opener


@needs_ffmpeg
def test_a_clip_over_the_size_cap_drops_a_tier_and_says_so(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / '9.mp4', 1440, 2560)
    report = footage_scan.scan('Pokhara', out, {'Pixabay': 'FAKE-PIXABAY-KEY'}, action='walking', contact=False,
                               search_opener=pixabay_cap_opener())
    clip = report['clips'][0]
    assert clip['resolution'] == '1440x2560'
    assert clip['cap_note'] and 'cap' in clip['cap_note']
    assert 'took the next resolution down' in clip['cap_note']


def test_download_hosts_are_pinned(tmp_path):
    bad = {'id': 1, 'tags': 'pokhara', 'pageURL': 'https://pixabay.com/videos/id-1/',
           'videos': {'small': {'url': 'https://evil.example/x.mp4', 'width': 1080, 'height': 1920, 'size': 20}}}
    with pytest.raises(ValueError, match='Unexpected video host'):
        pixabay_clips.download(bad, bad['videos']['small'], tmp_path)
    bad_page = {'id': 2, 'url': 'https://evil.example/video/x-2/'}
    with pytest.raises(ValueError, match='Unexpected source host'):
        pexels_clips.download(bad_page, {'url': 'https://videos.pexels.com/x.mp4', 'width': 1080, 'height': 1920},
                              tmp_path)
    with pytest.raises(ValueError, match='Unexpected video host'):
        wikimedia_clips.download({'id': 3, 'url': 'https://evil.example/x.webm',
                                  'source_url': 'https://commons.wikimedia.org/wiki/File:X.webm'}, tmp_path)


def test_wikimedia_licence_rules():
    ok = wikimedia_clips.licence_verdict('CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0',
                                         'Creative Commons Attribution 4.0')
    assert ok['ok'] is True and ok['licence'] == 'CC BY 4.0'
    sa = wikimedia_clips.licence_verdict('CC BY-SA 4.0', None, 'Creative Commons Attribution-Share Alike 4.0')
    assert sa['ok'] is True and sa['licence'] == 'CC BY-SA 4.0'
    assert wikimedia_clips.licence_verdict('CC BY-SA 3.0', None, None)['ok'] is True
    for rejected in ('CC BY-NC 4.0', 'CC BY-ND 4.0', 'CC BY-NC-SA 4.0', 'Public domain', 'CC0',
                     'All rights reserved', '', None):
        assert wikimedia_clips.licence_verdict(rejected, None, None)['ok'] is False, rejected
    assert 'NC or ND' in wikimedia_clips.licence_verdict('CC BY-NC 4.0')['reason']
    assert 'not CC BY or CC BY-SA' in wikimedia_clips.licence_verdict('Public domain')['reason']


def wikimedia_page(licence='CC BY-SA 4.0', usage='Creative Commons Attribution-Share Alike 4.0',
                   width=1920, height=1080, size=12345, title='Dubai skyline'):
    name = title.replace(' ', '_')
    return {'query': {'pages': {'7': {
        'pageid': 7, 'title': 'File:%s.webm' % name,
        'imageinfo': [{'url': 'https://upload.wikimedia.org/wikipedia/commons/1/19/%s.webm' % name,
                       'descriptionurl': 'https://commons.wikimedia.org/wiki/File:%s.webm' % name,
                       'width': width, 'height': height, 'size': size, 'mime': 'video/webm',
                       'mediatype': 'VIDEO', 'duration': '20.0',
                       'extmetadata': {
                           'LicenseShortName': {'value': licence},
                           'LicenseUrl': {'value': 'https://creativecommons.org/licenses/by-sa/4.0'},
                           'UsageTerms': {'value': usage},
                           'Artist': {'value': '<a href="//commons.wikimedia.org/wiki/User:Jane">Jane Doe</a>'},
                           'ObjectName': {'value': title}}}]}}}}


def test_wikimedia_files_strip_html_and_read_the_licence():
    data = wikimedia_page()
    files = wikimedia_clips.files(data)
    assert len(files) == 1
    f = files[0]
    assert f['creator'] == 'Jane Doe'
    assert f['title'] == 'Dubai skyline'
    assert f['source_url'].startswith('https://commons.wikimedia.org/wiki/File:')
    assert f['licence']['ok'] is True and f['licence']['licence'] == 'CC BY-SA 4.0'
    assert wikimedia_clips.rank(data, 'Dubai') and not wikimedia_clips.rank(data, 'Kathmandu')


@needs_ffmpeg
def test_wikimedia_takes_over_when_the_stock_libraries_have_nothing(tmp_path):
    out = tmp_path / 'scan'
    clip = make_clip(tmp_path / 'src.webm', 1920, 1080, 2)
    raw = Path(clip).read_bytes()

    def api(req, timeout=30):
        return io.BytesIO(json.dumps(wikimedia_page()).encode())

    report = footage_scan.scan('Dubai', out, {}, contact=False, search_opener=api,
                               download_opener=bytes_opener(raw))
    assert report['sources']['Pexels']['status'] == 'skipped'
    assert report['sources']['Pixabay']['status'] == 'skipped'
    assert report['source_used'] == 'Wikimedia'
    c = report['clips'][0]
    assert c['provider'] == 'Wikimedia' and c['provider_name'] == 'Wikimedia Commons'
    assert c['creator'] == 'Jane Doe' and c['title'] == 'Dubai skyline'
    assert c['licence'] == 'CC BY-SA 4.0'
    assert c['licence_url'] == 'https://creativecommons.org/licenses/by-sa/4.0'
    assert c['licence_evidence'].startswith('file page')
    assert c['resolution'] == '1920x1080' and c['rights_reviewed'] is False
    credits = (out / 'asset-credits.txt').read_text()
    assert 'Jane Doe' in credits and 'Wikimedia Commons' in credits and 'CC BY-SA 4.0' in credits


@needs_ffmpeg
def test_a_wikimedia_file_with_an_unreadable_licence_is_unusable(tmp_path):
    out = tmp_path / 'scan'
    make_clip(tmp_path / 'src.webm', 1920, 1080, 2)

    def api(req, timeout=30):
        return io.BytesIO(json.dumps(wikimedia_page(licence='', usage='')).encode())

    report = footage_scan.scan('Dubai', out, {}, contact=False, search_opener=api)
    assert report['clips'] == []
    assert any('no licence field' in s['reason'] for s in report['skipped'])


def test_a_missing_key_is_recorded_not_invented(tmp_path):
    def api(req, timeout=30):
        return io.BytesIO(json.dumps({'query': {'pages': {}}}).encode())

    report = footage_scan.scan('Pokhara', tmp_path / 'scan', {}, contact=False, search_opener=api)
    assert report['clips'] == [] and report['source_used'] is None
    assert report['sources']['Pexels']['status'] == 'skipped'
    assert report['sources']['Wikimedia']['status'] == 'no-usable-clip'
    assert (tmp_path / 'scan' / 'record.json').exists()
    assert 'No clip was kept' in (tmp_path / 'scan' / 'asset-credits.txt').read_text()


def test_a_provider_failure_never_leaks_the_key(tmp_path):
    def failing(req, timeout=30):
        raise ValueError('boom with FAKE-PEXELS-KEY inside')

    report = footage_scan.scan('Pokhara', tmp_path / 'scan', {'Pexels': 'FAKE-PEXELS-KEY'}, contact=False,
                               search_opener=failing)
    assert 'FAKE-PEXELS-KEY' not in json.dumps(report)
    assert report['sources']['Pexels']['status'] == 'failed'
    assert footage_scan.redact('x FAKE-PEXELS-KEY y', {'Pexels': 'FAKE-PEXELS-KEY'}) == 'x [REDACTED] y'


def test_summary_reads_a_ledger(tmp_path):
    record = tmp_path / 'record.json'
    record.write_text(json.dumps({'query': 'Pokhara walking', 'source_used': 'Pexels', 'min_short_side': 1080,
                                  'sources': {'Pexels': {'status': 'ok'}}, 'clips': [], 'skipped': [],
                                  'posted': False, 'posting': 'none'}))
    out = scan_summary.summary(json.loads(record.read_text()))
    assert out[0] == 'query: Pokhara walking'
    assert any('posted: False' in line for line in out)


def test_encode_script_keeps_the_delivery_contract():
    text = (ROOT / 'scripts' / 'encode.mjs').read_text()
    for needle in ('loudnorm', "'-c:v', 'copy'", "'-b:a', '256k'", "'+faststart'", 'bt709',
                   'ebur128=peak=true', 'print_format=json'):
        assert needle in text, 'encode.mjs lost %s' % needle


SECRET_SHAPES = [re.compile(r'github_pat_[A-Za-z0-9_]{20,}'),
                 re.compile(r'ghp_[A-Za-z0-9]{30,}'),
                 re.compile(r'AIza[0-9A-Za-z_\-]{30,}'),
                 re.compile(r'\bsk-[A-Za-z0-9]{24,}')]


def test_no_secret_shaped_string_is_committed():
    offenders = []
    for path in ROOT.rglob('*'):
        if not path.is_file() or '.git/' in str(path) or 'node_modules' in str(path):
            continue
        if path.suffix.lower() in {'.ttf', '.png', '.jpg', '.lock', '.pyc'}:
            continue
        text = path.read_text(errors='ignore')
        for shape in SECRET_SHAPES:
            if shape.search(text):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_workflow_is_manual_and_posts_nowhere():
    text = (ROOT / '.github' / 'workflows' / 'footage-scan.yml').read_text()
    assert 'workflow_dispatch' in text
    assert 'contents: read' in text
    low = text.lower()
    for forbidden in ('buffer', 'webhook', 'tiktok', 'instagram', 'youtube'):
        assert forbidden not in low, 'the workflow mentions %s' % forbidden
