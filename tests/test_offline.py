"""Offline tests: no network, no API key, no posting.

Every source is stubbed. The provider adapters take an opener, the YouTube adapter takes a page
opener and a yt-dlp runner, and the ffmpeg steps run against a clip generated on the spot.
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
import youtube_clips  # noqa: E402

HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
needs_ffmpeg = pytest.mark.skipif(not HAVE_FFMPEG, reason='ffmpeg and ffprobe are not installed')


def make_clip(path, w=1080, h=1920, secs=2):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi',
                    '-i', 'color=c=gray:s=%dx%d:d=%d' % (w, h, secs), '-pix_fmt', 'yuv420p', str(path)],
                   check=True)
    return str(path)


def watch_page(licence='Creative Commons Attribution license (reuse allowed)'):
    return ('<html><script>var player={"license":"%s"};</script></html>' % licence).encode()


def bytes_opener(payload):
    return lambda req, timeout=30: io.BytesIO(payload)


# --- query ------------------------------------------------------------------------------------

def test_query_is_literal_and_capped():
    assert footage_scan.build_query('Pokhara', 'walking', 'at sunrise') == 'Pokhara walking at sunrise'
    assert footage_scan.build_query('  Kathmandu   Durbar  ') == 'Kathmandu Durbar'
    with pytest.raises(ValueError):
        footage_scan.build_query('')
    with pytest.raises(ValueError):
        footage_scan.build_query('x' * 101)


# --- YouTube ----------------------------------------------------------------------------------

def test_youtube_iso_duration():
    assert youtube_clips.iso_seconds('PT3M20S') == 200.0
    assert youtube_clips.iso_seconds('PT45S') == 45.0
    assert youtube_clips.iso_seconds('PT1H2M3S') == 3723.0
    assert youtube_clips.iso_seconds('garbage') is None


def test_youtube_rank_keeps_only_creative_commons():
    data = {'items': [
        {'id': 'a', 'title': 'Pokhara walk', 'api_license': 'creativeCommon'},
        {'id': 'b', 'title': 'Pokhara walk', 'api_license': 'youtube'},
        {'id': 'c', 'title': 'Pokhara lake', 'api_license': 'creativeCommon'},
        {'id': 'd', 'title': 'Something else', 'api_license': 'creativeCommon'}]}
    assert [i['id'] for i in youtube_clips.rank(data, 'Pokhara walk')] == ['a', 'c']


def test_youtube_licence_must_read_creative_commons_on_the_page():
    ok = youtube_clips.read_licence('abc123', opener=bytes_opener(watch_page()))
    assert ok['ok'] is True
    assert ok['licence'].startswith('Creative Commons Attribution')
    assert ok['licence_version'] == 'not stated on the page'
    assert ok['licence_url'].startswith('https://')

    standard = youtube_clips.read_licence('abc123', opener=bytes_opener(watch_page('Standard YouTube License')))
    assert standard['ok'] is False and 'Standard YouTube License' in standard['reason']

    blank = youtube_clips.read_licence('abc123', opener=bytes_opener(b'<html>no licence here</html>'))
    assert blank['ok'] is False and 'no licence field' in blank['reason']

    bot = youtube_clips.read_licence('abc123', opener=bytes_opener(
        b'<html>Sign in to confirm you are not a bot</html>'))
    assert bot['ok'] is False and 'bot or consent check' in bot['reason']

    def broken(req, timeout=30):
        raise OSError('no network')

    assert youtube_clips.read_licence('abc123', opener=broken)['ok'] is False


def test_youtube_download_fails_closed(tmp_path):
    def no_ytdlp(cmd, **kw):
        raise FileNotFoundError('yt-dlp')

    with pytest.raises(RuntimeError, match='yt-dlp is not installed'):
        youtube_clips.download('abc123', tmp_path, runner=no_ytdlp)

    def writes_nothing(cmd, **kw):
        class R:
            returncode = 0
            stdout = ''
            stderr = ''
        return R()

    with pytest.raises(RuntimeError, match='wrote no file'):
        youtube_clips.download('abc123', tmp_path, runner=writes_nothing)


# --- contact sheet ----------------------------------------------------------------------------

def test_contact_sheet_command_is_the_house_recipe():
    argv = contact_sheet.command('clip.mp4', 'sheet.jpg')
    assert argv[0] == 'ffmpeg'
    vf = argv[argv.index('-vf') + 1]
    assert vf == 'fps=1/2,scale=320:-2,tile=3x2'
    assert argv[-2:] == ['-frames:v', '1'] or 'sheet.jpg' in argv
    with pytest.raises(ValueError):
        contact_sheet.command('a.mp4', 'b.jpg', width=0)
    with pytest.raises(ValueError):
        contact_sheet.command('a.mp4', 'b.jpg', cols=9, rows=9)


@needs_ffmpeg
def test_contact_sheet_writes_a_jpeg(tmp_path):
    clip = make_clip(tmp_path / 'clip.mp4', 1080, 1920, 6)
    sheet = contact_sheet.make(clip, tmp_path / 'sheet.jpg')
    assert Path(sheet).stat().st_size > 1000


# --- the scanner ------------------------------------------------------------------------------

def youtube_search_opener(definition='hd', title='Pokhara walk'):
    def opener(req, timeout=30):
        url = req.full_url
        if '/search?' in url:
            return io.BytesIO(json.dumps({'items': [{'id': {'videoId': 'abc123'}}]}).encode())
        if '/videos?' in url:
            return io.BytesIO(json.dumps({'items': [{
                'id': 'abc123',
                'snippet': {'title': title, 'channelTitle': 'Himal Films'},
                'contentDetails': {'duration': 'PT3M20S', 'definition': definition},
                'status': {'license': 'creativeCommon'}}]}).encode())
        raise AssertionError('unexpected YouTube URL: %s' % url)
    return opener


def pexels_search_opener():
    def opener(req, timeout=30):
        return io.BytesIO(json.dumps({'videos': [{
            'id': 555, 'url': 'https://www.pexels.com/video/pokhara-walk-555/',
            'user': {'name': 'Ram Shrestha'}, 'duration': 30,
            'video_files': [{'link': 'https://videos.pexels.com/video-files/555/555-hd.mp4',
                             'width': 1080, 'height': 1920, 'file_type': 'video/mp4'}]}]}).encode())
    return opener


def router_opener(definition='hd'):
    """One fake opener for both APIs, routed by host, so a scan test never touches the network."""
    yt = youtube_search_opener(definition)
    px = pexels_search_opener()

    def opener(req, timeout=30):
        if 'googleapis.com' in req.full_url:
            return yt(req, timeout)
        if 'api.pexels.com' in req.full_url:
            return px(req, timeout)
        raise AssertionError('unexpected URL: %s' % req.full_url)
    return opener


KEYS = {'YouTube': 'FAKE-YOUTUBE-KEY', 'Pexels': 'FAKE-PEXELS-KEY', 'Pixabay': 'FAKE-PIXABAY-KEY'}


@needs_ffmpeg
def test_youtube_first_and_the_ledger_records_licence_and_credit(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'youtube-abc123.mp4', 1080, 1920)
    report = footage_scan.scan('Pokhara', out, KEYS, action='walking', contact=False,
                               search_opener=youtube_search_opener(), page_opener=bytes_opener(watch_page()))
    assert report['source_used'] == 'YouTube'
    assert report['sources']['Pexels']['status'] == 'not-needed'
    assert report['sources']['Pixabay']['status'] == 'not-needed'
    assert report['posted'] is False
    clip = report['clips'][0]
    assert clip['provider'] == 'YouTube'
    assert clip['creator'] == 'Himal Films'
    assert clip['resolution'] == '1080x1920'
    assert clip['short_side'] == 1080
    assert clip['duration_s'] == 2.0
    assert clip['licence'].startswith('Creative Commons Attribution')
    assert clip['licence_statement']
    assert clip['rights_reviewed'] is False and clip['frames_reviewed'] is False
    assert len(clip['sha256']) == 64

    ledger = json.loads((out / 'record.json').read_text())
    assert ledger['clips'][0]['id'] == 'youtube-abc123'
    credits = (out / 'asset-credits.txt').read_text()
    assert 'Himal Films' in credits and 'YouTube' in credits and 'Creative Commons Attribution' in credits
    for name in ('record.json', 'asset-credits.txt'):
        text = (out / name).read_text()
        for key in KEYS.values():
            assert key not in text, 'a key reached %s' % name
    for cached in (out / 'cache').glob('*.json'):
        for key in KEYS.values():
            assert key not in cached.read_text(), 'a key reached the search cache'


@needs_ffmpeg
def test_unreadable_youtube_licence_is_skipped_and_pexels_takes_over(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'youtube-abc123.mp4', 1080, 1920)
    make_clip(out / 'clips' / 'pexels-555.mp4', 1080, 1920)
    report = footage_scan.scan('Pokhara', out, KEYS, action='walking', contact=False,
                               search_opener=router_opener(),
                               page_opener=bytes_opener(watch_page('Standard YouTube License')))
    assert report['sources']['YouTube']['status'] == 'no-usable-clip'
    assert any('Standard YouTube License' in s['reason'] for s in report['skipped'])
    assert report['source_used'] == 'Pexels'
    assert report['clips'][0]['provider'] == 'Pexels'
    assert report['clips'][0]['creator'] == 'Ram Shrestha'
    assert report['clips'][0]['licence'] == 'Pexels License'


@needs_ffmpeg
def test_a_clip_below_1080p_is_skipped_whatever_its_source(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'youtube-abc123.mp4', 720, 1280)
    make_clip(out / 'clips' / 'pexels-555.mp4', 1080, 1920)
    report = footage_scan.scan('Pokhara', out, KEYS, action='walking', contact=False,
                               search_opener=router_opener(),
                               page_opener=bytes_opener(watch_page()))
    assert report['sources']['YouTube']['status'] == 'no-usable-clip'
    assert any('below the 1080p floor' in s['reason'] for s in report['skipped'])
    assert report['clips'][0]['provider'] == 'Pexels'


def test_api_field_clears_a_clip_only_when_the_page_cannot_be_read():
    cc = {'id': 'abc123', 'title': 'Dubai walk', 'api_license': 'creativeCommon'}
    other = {'id': 'abc123', 'title': 'Dubai walk', 'api_license': 'youtube'}
    bot = bytes_opener(b'<html>Sign in to confirm you are not a bot</html>')

    cleared = youtube_clips.licence_for(cc, opener=bot)
    assert cleared['ok'] is True and cleared['source'] == 'api'
    assert cleared['licence'].startswith('Creative Commons Attribution')
    assert 'bot or consent' in cleared['page_reason']

    refused = youtube_clips.licence_for(other, opener=bot)
    assert refused['ok'] is False and 'status.license is youtube' in refused['reason']

    # A readable page that names the standard licence is not overridden by a disagreeing API field.
    standard = youtube_clips.licence_for(cc, opener=bytes_opener(watch_page('Standard YouTube License')))
    assert standard['ok'] is False and 'the page is readable and wins' in standard['reason']

    # And the page wins when it does state Creative Commons, whichever way the API field reads.
    page_wins = youtube_clips.licence_for(other, opener=bytes_opener(watch_page()))
    assert page_wins['ok'] is True and page_wins['source'] == 'page'


@needs_ffmpeg
def test_a_bot_checked_youtube_page_still_supplies_a_clip_on_the_api_field(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'youtube-abc123.mp4', 2160, 3840)
    report = footage_scan.scan('Dubai', out, KEYS, contact=False,
                               search_opener=youtube_search_opener(title='Dubai walk'),
                               page_opener=bytes_opener(b'<html>Sign in to confirm you are not a bot</html>'))
    assert report['source_used'] == 'YouTube'
    clip = report['clips'][0]
    assert clip['resolution'] == '2160x3840' and clip['resolution_tier'] == 2160
    assert clip['licence_evidence'] == 'YouTube Data API status.license'
    assert clip['api_license'] == 'creativeCommon'
    assert 'bot or consent' in clip['page_reason']
    credits = (out / 'asset-credits.txt').read_text()
    assert 'Himal Films' in credits and 'https://www.youtube.com/watch?v=abc123' in credits


def test_a_missing_key_is_recorded_not_invented(tmp_path):
    report = footage_scan.scan('Pokhara', tmp_path / 'scan', {'YouTube': '', 'Pexels': '', 'Pixabay': ''},
                               contact=False)
    assert report['clips'] == [] and report['source_used'] is None
    for source in footage_scan.SOURCES:
        assert report['sources'][source]['status'] == 'skipped'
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


def test_download_hosts_are_pinned(tmp_path):
    bad = {'id': 1, 'tags': 'pokhara', 'pageURL': 'https://pixabay.com/videos/id-1/',
           'videos': {'small': {'url': 'https://evil.example/x.mp4', 'width': 1080, 'height': 1920, 'size': 20}}}
    with pytest.raises(ValueError, match='Unexpected video host'):
        pixabay_clips.download(bad, bad['videos']['small'], tmp_path)
    bad_page = {'id': 2, 'url': 'https://evil.example/video/x-2/'}
    with pytest.raises(ValueError, match='Unexpected source host'):
        pexels_clips.download(bad_page, {'url': 'https://videos.pexels.com/x.mp4', 'width': 1080, 'height': 1920},
                              tmp_path)


def test_summary_reads_a_ledger(tmp_path):
    record = tmp_path / 'record.json'
    record.write_text(json.dumps({'query': 'Pokhara walking', 'source_used': 'YouTube', 'min_short_side': 1080,
                                  'sources': {'YouTube': {'status': 'ok'}}, 'clips': [], 'skipped': [],
                                  'posted': False, 'posting': 'none'}))
    out = scan_summary.summary(json.loads(record.read_text()))
    assert out[0] == 'query: Pokhara walking'
    assert any('posted: False' in line for line in out)


# --- the encode stage and the repository itself -----------------------------------------------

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
        if path.suffix.lower() in {'.ttf', '.png', '.jpg', '.lock'}:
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
    for forbidden in ('buffer', 'upload-post', 'webhook', 'tiktok', 'instagram'):
        assert forbidden not in low, 'the workflow mentions %s' % forbidden


# --- resolution preference and the size cap ---------------------------------------------------

def pexels_multi_opener():
    def opener(req, timeout=30):
        return io.BytesIO(json.dumps({'videos': [{
            'id': 777, 'url': 'https://www.pexels.com/video/pokhara-walk-777/',
            'user': {'name': 'Ram Shrestha'}, 'duration': 20,
            'video_files': [
                {'link': 'https://videos.pexels.com/video-files/777/1080.mp4', 'width': 1080, 'height': 1920,
                 'file_type': 'video/mp4', 'quality': 'hd'},
                {'link': 'https://videos.pexels.com/video-files/777/1440.mp4', 'width': 1440, 'height': 2560,
                 'file_type': 'video/mp4', 'quality': 'hd'}]}]}).encode())
    return opener


@needs_ffmpeg
def test_the_highest_resolution_available_wins(tmp_path):
    out = tmp_path / 'scan'
    make_clip(out / 'clips' / 'pexels-777.mp4', 1440, 2560)
    report = footage_scan.scan('Pokhara', out, {'Pexels': 'FAKE-PEXELS-KEY'}, action='walking', contact=False,
                               search_opener=pexels_multi_opener())
    clip = report['clips'][0]
    assert clip['chosen_version'] == {'width': 1440, 'height': 2560, 'size': None}
    assert clip['resolution'] == '1440x2560'
    assert clip['resolution_tier'] == 1440
    assert clip['short_side'] == 1440
    assert clip['bitrate_bps'] > 0 and clip['bytes'] > 0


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


def test_youtube_tiers_stop_at_the_size_cap(tmp_path):
    seen = []

    def runner(cmd, **kw):
        fmt = cmd[cmd.index('-f') + 1]
        tier = 2160 if 'height<=2160' in fmt else 1440 if 'height<=1440' in fmt else 1080
        seen.append(tier)
        size = {2160: 3_000_000, 1440: 400_000, 1080: 100_000}[tier]
        Path(cmd[cmd.index('-o') + 1]).write_bytes(b'x' * size)

        class R:
            returncode = 0
            stdout = ''
            stderr = ''
        return R()

    got = youtube_clips.download('abc123', tmp_path, runner=runner, max_bytes=1_000_000)
    assert seen == [2160, 1440]
    assert got['tier'] == 1440 and got['capped_from'] == 2160
    assert 'cap' in got['capped_reason'] and '1440p instead' in got['capped_reason']
    assert Path(got['path']).stat().st_size == 400_000
