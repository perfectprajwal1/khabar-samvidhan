"""The presenter still: a portrait is accepted, a frame of a finished reel is refused.

The asset that cost a GPU session on 2026-12-18 was a frame of the electricity-price reel:
a headline across the top third and the channel mark in the corner. These tests build both
shapes synthetically so the check is held to them without shipping the bad asset.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import face  # noqa: E402


def portrait(path, background=(232, 228, 222)):
    im = Image.new('RGB', (900, 1200), background)
    d = ImageDraw.Draw(im)
    d.ellipse((250, 250, 650, 800), fill=(214, 178, 148))
    d.rectangle((180, 800, 720, 1200), fill=(60, 70, 90))
    im.save(path, quality=95)
    return path


def reel_frame(path):
    im = Image.new('RGB', (1080, 1920), (26, 10, 12))
    d = ImageDraw.Draw(im)
    for i in range(6):                       # a headline block across the top third
        d.rectangle((90, 120 + i * 70, 900, 160 + i * 70), fill=(245, 242, 235))
    d.rectangle((60, 60, 190, 190), fill=(220, 40, 40))   # the channel mark
    d.ellipse((300, 900, 780, 1500), fill=(214, 178, 148))
    im.save(path, quality=95)
    return path


def test_a_clean_portrait_passes(tmp_path):
    assert face.problems(str(portrait(tmp_path / 'p.jpg'))) == []


def test_a_frame_of_a_finished_reel_is_refused(tmp_path):
    found = face.problems(str(reel_frame(tmp_path / 'r.jpg')))
    assert any('caption band' in f for f in found), found
    assert any('channel mark' in f for f in found), found


def test_a_still_too_small_for_the_model_is_refused(tmp_path):
    im = Image.new('RGB', (300, 400), (200, 200, 200))
    p = tmp_path / 'small.jpg'
    im.save(p)
    assert any('smaller than' in f for f in face.problems(str(p)))


def test_a_missing_file_is_a_refusal_not_a_crash(tmp_path):
    found = face.problems(str(tmp_path / 'nope.jpg'))
    assert found and 'cannot read' in found[0]


def test_the_shipped_portrait_passes():
    """main 2026-12-18: this is the presenter still the join uses - face and shoulders, no text."""
    assert face.problems(str(ROOT / 'assets' / 'face' / 'esrgan_frame.png')) == []


def test_a_captioned_reel_frame_is_refused(tmp_path):
    """The asset that cost an evening was a frame of the electricity reel. Nothing like it may
    pass again, whether or not it is the one on disk."""
    found = face.problems(str(reel_frame(tmp_path / 'frame.jpg')))
    assert any('caption band' in f or 'channel mark' in f for f in found), found
