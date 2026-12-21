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


def test_the_workflow_asks_for_word_times_before_it_widens_pauses():
    """main 2026-12-20: the order was the other way round, so the widener found its boundaries
    with the rate fallback while the build found them with the take's own words. On धारा २५ it
    spliced 250 ms of silence into the middle of the law card's speech at 20.41 s, where the
    rate path guessed a card ended. It cannot widen a boundary it has not measured."""
    steps = yaml.safe_load((ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(
        encoding='utf-8'))['jobs']['reel']['steps']
    names = [str(s.get('name') or '') for s in steps]
    pauses = next(i for i, s in enumerate(steps) if 'pipeline.pauses' in str(s.get('run') or ''))
    words = next(i for i, n in enumerate(names) if n.startswith('3a. Word times'))
    voice = next(i for i, n in enumerate(names) if n.startswith('3. Voice'))
    assert voice < words < pauses, 'the words come first, then the pauses they locate'


def test_the_word_times_move_with_the_silence_that_is_inserted(tmp_path, monkeypatch):
    """The take and its word times are two records of one thing. Splicing silence without
    moving the words makes every later word early by exactly the amount spliced in, and the
    sync gate would blame the voice for a drift the repair created."""
    m = mod()
    d = write_story(tmp_path, gaps=[0.08])
    heard = [{'w': 'एक', 'start': 0.05, 'end': 0.55, 'p': 0.9},
             {'w': 'दुई', 'start': 0.75, 'end': 1.25, 'p': 0.9}]
    (d / 'heard.json').write_text(json.dumps(heard, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(m, 'boundaries', lambda story: [(1, 0.6, 0.68)])
    plan, skipped = m.widen(d, target=0.45)
    assert len(plan) == 1
    add = plan[0][4]
    moved = json.loads((d / 'heard.json').read_text(encoding='utf-8'))
    assert moved[0]['start'] == 0.05 and moved[0]['end'] == 0.55, 'a word before the cut stays put'
    assert abs(moved[1]['start'] - (0.75 + add)) < 1e-6
    assert abs(moved[1]['end'] - (1.25 + add)) < 1e-6


def test_it_refuses_to_widen_without_word_times(tmp_path, monkeypatch):
    """Without heard.json every boundary is a rate guess, and the step that edits audio has no
    business guessing. It says so and leaves the take alone; the sync gate decides."""
    m = mod()
    d = write_story(tmp_path, gaps=[0.08])
    before = duration(d / 'voice.wav')
    monkeypatch.setattr(m, 'boundaries', lambda story: [(1, 0.6, 0.68)])
    plan, skipped = m.widen(d, target=0.45, require_words=True)
    assert plan == [] and skipped == []
    assert duration(d / 'voice.wav') == before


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


def test_the_audio_decides_the_gap_not_the_word_times(tmp_path, monkeypatch):
    """main 2026-12-21: on धारा २५ the widener said "0 to widen" for every boundary while the
    sync gate refused three of them at 150, 660 and 280 ms. It was measuring the gap the word
    times leave, and a boundary the aligner placed 660 ms off the voice reads as a wide gap even
    when the take has 140 ms of silence there. The audio decides."""
    m = mod()
    d = write_story(tmp_path, gaps=[0.14])
    before = duration(d / 'voice.wav')
    # the word times claim a wide gap here; the take has 140 ms
    monkeypatch.setattr(m, 'boundaries', lambda story: [(1, 0.6, 1.4)])
    plan, skipped = m.widen(d, target=0.45)
    after = duration(d / 'voice.wav')
    assert len(plan) == 1, (plan, skipped)
    assert after - before > 0.25, 'the 140 ms dip is opened to 450 ms despite the word times'
    assert abs(plan[0][3] - 0.14) < 0.05, plan


def test_a_failed_run_keeps_the_word_times_it_was_judged_on():
    """main 2026-12-21: २५ failed the sync gate and the artifact kept the voice but not
    heard.json, so the gate could not be re-run against the take that failed it - the diagnosis
    had to be rebuilt from the numbers in the log. A run that fails keeps what it was judged on."""
    steps = yaml.safe_load((ROOT / '.github' / 'workflows' / 'auto-reel.yml').read_text(
        encoding='utf-8'))['jobs']['reel']['steps']
    upload = next(s for s in steps if str(s.get('name') or '') == 'Upload the reel')
    paths = str(upload['with']['path'])
    assert 'heard.json' in paths, paths


def test_the_boundary_is_measured_at_the_takes_own_sample_rate(tmp_path, monkeypatch):
    """main 2026-12-21: the widener decoded a take at 24 kHz but the detector counts frames at a
    fixed 16 kHz, so every time it reported was 1.5x out. On धारा २६ that turned a 540 ms pause
    into a 40 ms blip, spliced 410 ms into silence that was already long enough, and pushed the
    next card's first word late - the gate then refused the card at 930 ms."""
    m = mod()
    d = write_story(tmp_path, gaps=[0.54])
    before = duration(d / 'voice.wav')
    monkeypatch.setattr(m, 'boundaries', lambda story: [(1, 1.14, 1.14)])
    plan, skipped = m.widen(d, target=0.45)
    assert plan == [], 'a 540 ms pause is already a pause; nothing is spliced into it'
    assert duration(d / 'voice.wav') == before


def test_there_is_one_analysis_rate_in_the_pipeline():
    """main 2026-12-21: the widener had its own 16000 while the detector counted frames at the
    aligner's, and a 24 kHz take made every time it reported 1.5x out. Any module that measures
    audio now uses the aligner's rate, and a new literal that drifts fails here."""
    m = mod()
    import importlib.util
    from pipeline import align as a
    spec = importlib.util.spec_from_file_location('ctc', str(ROOT / 'pipeline' / 'ctc.py'))
    ctc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ctc)
    assert m.SR == a.SR, 'the widener measures at the aligner rate'
    assert ctc.SR == a.SR, 'the ctc model reads audio at the aligner rate'
