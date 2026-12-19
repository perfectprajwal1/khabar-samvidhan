#!/usr/bin/env python3
"""Voice a story: one Gemini TTS request per reel, Sadachbia, free tier.

    python3 scripts/voice.py stories/dhara24

One request per run, and no retry on a rate limit: a 429 is the free tier saying stop,
and the run stops with one line rather than spending the day's quota on attempts. The
take is written as `voice.ogg` beside the story, which is the file the build reads.

The words come from the story's own cards, in order, one line each. Nothing is added:
the voice says the script, so the aligner can put the cards on it.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import script as script_mod, story as story_mod  # noqa: E402

MODELS = ('gemini-2.5-flash-preview-tts', 'gemini-3.1-flash-tts-preview')
VOICE = 'Sadachbia'


def spoken_lines(story):
    return [script_mod.card_text(c) for c in script_mod.spoken(story)]


def synth(text, key, model):
    body = {'contents': [{'parts': [{'text': text}]}],
            'generationConfig': {'responseModalities': ['AUDIO'],
                                 'speechConfig': {'voiceConfig': {
                                     'prebuiltVoiceConfig': {'voiceName': VOICE}}}}}
    url = ('https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent'
           % model)
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json',
                                          'x-goog-api-key': key})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def trim_tail(path, keep=0.30):
    """Cut the silence the take ends on, keeping a short pad.

    The aligner puts the last card on the voice, so a take with eight seconds of tail makes that
    card span the silence instead of its own words: the build then stops on "316% off the
    speaking rate". Trimming the tail changes no word and no timing inside the speech.
    """
    path = Path(path)
    out = path.with_suffix('.trim.ogg')
    try:
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(path), '-af',
                        'areverse,silenceremove=start_periods=1:start_silence=%.2f:'
                        'start_threshold=-40dB,areverse' % keep,
                        '-c:a', 'libvorbis', '-q:a', '4', str(out)], check=True)
    except subprocess.CalledProcessError:
        print('voice: the tail could not be trimmed; keeping the take as it came')
        return False
    if out.is_file() and out.stat().st_size > 0:
        # main 2026-12-19 (GLM audit): -45 dB on a breathy last word can take the syllable with
        # it. If the trim removed more than a sixth of the take, that is not a tail, and it stops.
        before = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                       'format=duration', '-of', 'csv=p=0', str(path)],
                                      capture_output=True, text=True).stdout or 0)
        after = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                      'format=duration', '-of', 'csv=p=0', str(out)],
                                     capture_output=True, text=True).stdout or 0)
        if before > 0 and after < before * 0.85:
            print('VOICE STOPPED: trimming the tail took %.1f s of a %.1f s take, which is more '
                  'than the tail. The take is kept as it came and the run stops rather than '
                  'build on a clipped word.' % (before - after, before))
            out.unlink(missing_ok=True)
            raise SystemExit(1)
        os.replace(out, path)
        return True
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description='Voice a story with one Gemini TTS request.')
    ap.add_argument('story_dir')
    args = ap.parse_args(argv)

    key = os.environ.get('GEMINI_API_KEY', '').strip()
    if not key:
        print('VOICE STOPPED: GEMINI_API_KEY is not set in this run.')
        return 1

    path = Path(args.story_dir) / 'story.json'
    story = story_mod.load(path)
    # main 2026-12-19 (GLM audit): hear.py leaves the last take's word times in place when the
    # transcriber fails, and this step overwrites voice.ogg. A stale heard.json would then cut
    # the new cards on the old take's speech, so it goes before the new voice is asked for.
    heard = path.with_name('heard.json')
    if heard.exists():
        heard.unlink()
        print('voice: dropped the previous take\'s heard.json')
    text = '\n\n'.join(spoken_lines(story))
    print('one request, %d words, voice %s' % (len(text.split()), VOICE))

    last = None
    out_of_quota = []
    for model in MODELS:
        try:
            out = synth(text, key, model)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                # main 2026-12-19: each TTS model has its own free quota. A 429 on one is not
                # the day's quota gone; the next model is asked once. The same model is never
                # asked twice.
                out_of_quota.append(model)
                print('voice: %s answered 429; asking the next voice model once' % model)
                continue
            last = '%s: %s %s' % (model, exc.code, exc.read()[:200].decode('utf-8', 'replace'))
            continue
        except Exception as exc:            # noqa: BLE001
            last = '%s: %s' % (model, str(exc)[:200])
            continue
        cand = out['candidates'][0]
        pcm = None
        for part in cand['content']['parts']:
            if 'inlineData' in part:
                pcm = base64.b64decode(part['inlineData']['data'])
        if not pcm:
            last = '%s: no audio in the answer (%s)' % (model, cand.get('finishReason'))
            continue
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as fh:
            wav_path = fh.name
        with wave.open(wav_path, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(pcm)
        target = Path(args.story_dir) / 'voice.ogg'
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', wav_path,
                        '-c:a', 'libvorbis', '-q:a', '4', str(target)], check=True)
        os.unlink(wav_path)
        seconds = len(pcm) / 48000.0
        # the marker the writer leaves: a story is only buildable once its voice exists
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.pop('voice_stale', None) is not None:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                            encoding='utf-8')
        trimmed = trim_tail(target)
        if trimmed:
            probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                    'format=duration', '-of', 'csv=p=0', str(target)],
                                   capture_output=True, text=True)
            try:
                seconds = float(probe.stdout.strip())
            except ValueError:
                pass
        print('voiced with %s: %.1f s%s -> %s'
              % (model, seconds, ', tail trimmed' if trimmed else '', target))
        return 0

    if out_of_quota:
        print('VOICE STOPPED: the free TTS quota answered 429 on %s. No retry; this reel does '
              'not build today.' % ', '.join(out_of_quota))
        return 1
    print('VOICE STOPPED: no TTS model answered (%s)' % last)
    return 1


if __name__ == '__main__':
    sys.exit(main())
