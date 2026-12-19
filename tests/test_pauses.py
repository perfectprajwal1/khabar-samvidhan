"""The take must carry a real pause where a card changes.

main 2026-12-19: the धारा २३ build failed the sync gate because the voice read two cards as
one breath (80 ms), the aligner split that dip and the independent detector merged it. The fix
widens short dips at card boundaries; it never loosens the 120 ms limit.
"""
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location('pauses', str(ROOT / 'pipeline' / 'pauses.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def tone(seconds, freq=180.0, sr=16000, amp=0.3):
    t = np.arange(int(seconds * sr)) / sr
    return (np.sin(2 * np.pi * freq * t) * amp * 32767).astype(np.int16)


def write_story(tmp_path, gaps):
    """A three-card story and a take made of tones separated by the given gaps."""
    sr = 16000
    parts = []
    for i, gap in enumerate(gaps):
        parts.append(tone(0.6))
        parts.append(np.zeros(int(gap * sr), np.int16))
    parts.append(tone(0.6))
    x = np.concatenate(parts)
    (tmp_path / 'voice.wav').write_text('', encoding='utf-8')
    w = wave.open(str(tmp_path / 'voice.wav'), 'wb')
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(x.tobytes())
    w.close()
    story = {'id': 't', 'voice': 'voice.wav', 'cards': [
        {'type': 'phrase', 'in': 0.0, 'out': 0.6, 'beats': [{'text': 'एक', 'at': 0.0}]},
        {'type': 'phrase', 'in': 0.7, 'out': 1.3, 'beats': [{'text': 'दुई', 'at': 0.7}]},
        {'type': 'phrase', 'in': 1.4, 'out': 2.0, 'beats': [{'text': 'तीन', 'at': 1.4}]},
        {'type': 'end', 'in': 2.1, 'out': 2.3, 'beats': []}]}
    (tmp_path / 'story.json').write_text(json.dumps(story, ensure_ascii=False), encoding='utf-8')
    return tmp_path


def duration(path):
    w = wave.open(str(path), 'rb')
    n = w.getnframes()
    sr = w.getframerate()
    w.close()
    return n / sr


def test_a_short_dip_at_a_card_boundary_is_widened(tmp_path, monkeypatch):
    m = mod()
    d = write_story(tmp_path, gaps=[0.08, 0.08])
    before = duration(d / 'voice.wav')
    monkeypatch.setattr(m, 'boundaries', lambda story: [(1, 0.6, 0.68), (2, 1.36, 1.44)])
    plan, skipped = m.widen(d, target=0.45)
    after = duration(d / 'voice.wav')
    assert len(plan) == 2 and not skipped
    assert after - before > 0.7, 'both 80 ms dips should have been opened to 450 ms'
    assert (d / 'voice.before-pauses.wav').exists(), 'the take before the edit is kept'


def test_a_boundary_with_no_dip_is_left_alone(tmp_path, monkeypatch):
    m = mod()
    d = write_story(tmp_path, gaps=[0.0])
    before = duration(d / 'voice.wav')
    monkeypatch.setattr(m, 'boundaries', lambda story: [(1, 0.6, 0.6)])
    plan, skipped = m.widen(d, target=0.45)
    assert not plan and len(skipped) == 1
    assert duration(d / 'voice.wav') == before, 'nothing is spliced into running speech'


def test_the_workflow_widens_the_pauses_before_it_asks_for_word_times():
    steps = yaml.safe_load((ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(
        encoding='utf-8'))['jobs']['reel']['steps']
    names = [str(s.get('name') or '') for s in steps]
    pauses = next(i for i, s in enumerate(steps) if 'pipeline.pauses' in str(s.get('run') or ''))
    words = next(i for i, n in enumerate(names) if n.startswith('3b.'))
    voice = next(i for i, n in enumerate(names) if n.startswith('3. Voice'))
    assert voice < pauses < words, 'the pause fix runs after the take and before its word times'


def test_the_voice_path_is_found_however_the_story_writes_it(tmp_path, monkeypatch):
    """main 2026-12-19: on the runner the story's voice was a repo-relative path, joining it
    onto the story dir gave stories/dhara26/stories/dhara26/voice.ogg, and the step died on
    ffmpeg's 'No such file or directory'."""
    m = mod()
    d = write_story(tmp_path, gaps=[0.08])
    story = json.loads((d / 'story.json').read_text(encoding='utf-8'))
    story['voice'] = str(d / 'voice.wav')          # what a repo-relative path looked like
    (d / 'story.json').write_text(json.dumps(story, ensure_ascii=False), encoding='utf-8')
    before = duration(d / 'voice.wav')
    monkeypatch.setattr(m, 'boundaries', lambda s: [(1, 0.6, 0.68)])
    plan, skipped = m.widen(d, target=0.45)
    assert plan and duration(d / 'voice.wav') > before
