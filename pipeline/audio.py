# -*- coding: utf-8 -*-
"""The sound build: the bed, the hits, and the duck under the voice.

Everything is synthesised here with numpy. No samples, no music files, no licences
to clear. The recipe is the approved reel's:

  bed   64 BPM, a 55 Hz sub tick on the beat and a soft hat on the offbeat, sitting
        19 dB under the voice RMS, ducking 3.5 dB under speech with a 250 ms release,
        lifting 4 dB in the pauses the story marks
  hits  riser, thump, tick, kick, subdrop, stamp, sweep, big, clock; each one placed
        at the time the story gives it
  gaps  the story can cut the bed and the hits for a beat of air
"""
import os
import subprocess
import wave

import numpy as np

SR = 48000


def _hp(x, fc):
    a = 1.0 / (1.0 + 2 * np.pi * fc / SR)
    y = np.empty_like(x)
    prev = 0.0
    px = 0.0
    for i in range(len(x)):
        prev = a * (prev + x[i] - px)
        px = x[i]
        y[i] = prev
    return y


def _fade(x, ms=3):
    n = int(SR * ms / 1000)
    r = np.ones(len(x))
    r[:n] = np.linspace(0, 1, n)
    r[-n:] = np.linspace(1, 0, n)
    return x * r


def _env_db(x, win=0.01):
    h = int(SR * win)
    k = len(x) // h
    e = np.sqrt((x[:k * h].reshape(k, h, 2) ** 2).mean(axis=(1, 2)))
    return np.repeat(20 * np.log10(e + 1e-9), h)[:len(x)]


class Voices:
    """One hit, as a function of frequency and length. Noise comes from a fixed seed
    so the same story always builds the same mix."""

    def __init__(self, seed=7):
        self.rng = np.random.default_rng(seed)

    def place(self, buf, sig, t, gain=1.0):
        i = int(t * SR)
        j = min(len(buf), i + len(sig))
        if i < len(buf):
            buf[i:j] += sig[:j - i] * gain

    def thump(self, f0, dec=0.30, dur=0.40, click=0.5):
        n = int(dur * SR)
        tt = np.arange(n) / SR
        f = f0 * np.exp(-tt / 0.05) + 38
        s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / dec)
        return _fade(s + self.rng.normal(0, 1, n) * np.exp(-tt / 0.004) * click * 0.5, 2)

    def tick(self, fc=1800, dur=0.03):
        n = int(dur * SR)
        tt = np.arange(n) / SR
        return _fade(np.sin(2 * np.pi * fc * tt) * np.exp(-tt / 0.006)
                     + self.rng.normal(0, 1, n) * np.exp(-tt / 0.002) * 0.6, 1)

    def kick(self, dur=0.28):
        n = int(dur * SR)
        tt = np.arange(n) / SR
        f = 70 * np.exp(-tt / 0.04) + 45
        return _fade(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / 0.10), 2)

    def subdrop(self, dur=0.50):
        n = int(dur * SR)
        tt = np.arange(n) / SR
        f = np.linspace(60, 40, n)
        e = np.minimum(1, tt / 0.02) * np.exp(-np.maximum(0, tt - 0.05) / 0.35)
        return _fade(np.sin(2 * np.pi * np.cumsum(f) / SR) * e, 3)

    def riser(self, dur=0.45):
        n = int(dur * SR)
        tt = np.arange(n) / SR
        f = np.linspace(300, 2400, n)
        return _fade((np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.6
                      + self.rng.normal(0, 1, n) * 0.5) * (tt / dur) ** 2.2, 2)

    def sweep(self, dur=0.20):
        n = int(dur * SR)
        tt = np.arange(n) / SR
        return _fade(_hp(self.rng.normal(0, 1, n), 2500.0) * np.sin(np.pi * tt / dur) ** 1.5, 2)

    def burst(self, dur=0.09, dec=0.02, amp=0.5):
        n = int(dur * SR)
        return self.rng.normal(0, 1, n) * np.exp(-np.arange(n) / SR / dec) * amp


DEFAULT_GAIN = {'riser': 0.30, 'thump': 0.55, 'tick': 0.22, 'kick': 0.50, 'subdrop': 0.55,
                'stamp': 0.42, 'sweep': 0.20, 'big': 0.72, 'clock': 0.18}


def build_hit(v, hit):
    kind = hit['kind']
    freq = hit.get('freq')
    if kind == 'riser':
        return v.riser()
    if kind == 'thump':
        return v.thump(freq or 80)
    if kind == 'tick':
        return v.tick(freq or 1800)
    if kind == 'kick':
        return v.kick()
    if kind == 'subdrop':
        return v.subdrop()
    if kind == 'stamp':
        return v.thump(freq or 95, 0.22, 0.32, 0.35)
    if kind == 'sweep':
        return v.sweep()
    if kind == 'big':
        return v.thump(freq or 50, 0.55, 0.75, 0.7)
    if kind == 'clock':
        return v.tick(freq or 1200, 0.02)
    if kind == 'burst':
        return v.burst()
    raise ValueError('unknown sound hit %r' % kind)


def voice_wav(voice_path, out_wav, duration):
    """The voice as 48 kHz stereo, padded or cut to the timeline."""
    subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', voice_path,
                    '-ac', '2', '-ar', str(SR), '-c:a', 'pcm_s16le', out_wav], check=True)
    w = wave.open(out_wav, 'rb')
    n = w.getnframes()
    v = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
    total = int(duration * SR)
    out = np.zeros((total, 2), np.float32)
    m = min(total, len(v))
    out[:m] = v[:m]
    return out


def build(timeline, out_wav, voice_wav_path=None, seed=7):
    """Write mix_raw.wav: voice + bed + hits. Returns the path."""
    duration = timeline.duration
    N = int(duration * SR)
    v = Voices(seed)
    voice = voice_wav(timeline.voice, voice_wav_path or (out_wav + '.voice.wav'), duration)
    vrms = 20 * np.log10(np.sqrt((voice ** 2).mean()) + 1e-9)

    # bed
    bed = np.zeros(N, np.float32)
    beat = 60 / 64.0
    t = 0.0
    while t < duration:
        n = int(0.13 * SR)
        tt = np.arange(n) / SR
        v.place(bed, _fade(np.sin(2 * np.pi * 55 * tt) * np.exp(-tt / 0.045), 4) * 0.9, t)
        nh = int(0.030 * SR)
        hat = _hp(v.rng.normal(0, 1, nh), 6000.0) * np.exp(-np.arange(nh) / SR / 0.008)
        v.place(bed, _fade(hat, 2) * 0.16, t + beat / 2)
        t += beat
    brms = 20 * np.log10(np.sqrt((bed ** 2).mean()) + 1e-9)
    bed *= 10 ** (((vrms - 19.0) - brms) / 20.0)

    for a, b in timeline.lifts:
        i, j = int(a * SR), int(b * SR)
        ramp = int(0.35 * SR)
        seg = np.ones(j - i)
        seg[:ramp] = np.linspace(0, 1, ramp)
        seg[-ramp:] = np.linspace(1, 0, ramp)
        bed[i:j] *= 1.0 + seg * (10 ** (4 / 20) - 1)

    e = _env_db(voice)
    speech = (e > vrms - 8).astype(np.float32)
    rel = np.exp(-1.0 / (SR * 0.25))
    g = np.ones(N, np.float32)
    cur = 1.0
    for i in range(N):
        target = 0.0 if speech[i] > 0.5 else 1.0
        cur = target if target < cur else cur + (target - cur) * (1 - rel)
        g[i] = cur
    bed *= 10 ** (-(3.5 * g) / 20.0)

    # hits
    hits = np.zeros(N, np.float32)
    for hit in timeline.hits:
        gain = hit.get('gain', DEFAULT_GAIN.get(hit['kind'], 0.4))
        v.place(hits, build_hit(v, hit), hit['at'], gain)

    for a, b in timeline.gaps:
        i, j = int(a * SR), int(b * SR)
        bed[i:j] *= np.linspace(1, 0, j - i)
        hits[i:j] = 0.0

    mix = voice + np.stack([bed + hits, bed + hits], axis=1)
    mix = mix / np.abs(mix).max() * 0.98
    w = wave.open(out_wav, 'wb')
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
    w.close()
    return dict(path=out_wav, bed_under_voice_db=round(
        20 * np.log10(np.sqrt((bed ** 2).mean()) + 1e-9) - vrms, 1))
