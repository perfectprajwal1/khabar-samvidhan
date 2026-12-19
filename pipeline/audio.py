# -*- coding: utf-8 -*-
"""The sound build: the bed, the hits, and the duck under the voice.

Everything is synthesised here with numpy. No samples, no music files, no licences
to clear. The recipe is the approved reel's:

  bed   64 BPM, a 55 Hz sub tick on the beat and a soft hat on the offbeat, sitting
        17 dB under the voice RMS, ducking 4 dB under speech with a 150 ms release,
        lifting 4 dB over the spans the story marks in "lifts", with a pink noise
        floor about 30 dB under the voice so a pause never reaches zero
  hits  riser, thump, tick, kick, subdrop, stamp, sweep, big, clock, whoosh; the story
        still carries them, but HITS_GAIN is 0, so none of them reach the mix (main
        2026-12-19: pk asked for voice and bed only, no markers)
  gaps  the story can cut the bed and the hits for a beat of air
"""
import os
import subprocess
import wave

import numpy as np

SR = 48000

# main 2026-12-19: pk listened to the धारा ३७ Instagram post and asked for the sound effects
# off - no whoosh at a card change, no subdrop at the close, no tick, riser, stamp or clock.
# The bed, the pink floor, the duck and the lifts are untouched, and the story keeps writing
# its hits, so this is a level rather than a deletion: a number above zero brings every marker
# back at that fraction of the gain the story gives it.
HITS_GAIN = 0.0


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

    def whoosh(self, dur=0.15):
        """150 ms of noise swept upward, for a hard change of card."""
        n = int(dur * SR)
        tt = np.arange(n) / SR
        noise = self.rng.normal(0, 1, n)
        shape = np.sin(np.pi * tt / dur) ** 1.6
        return _fade(_hp(noise, 1200.0) * shape, 6)

    def keytick(self, dur=0.020, fc=1800.0):
        """20 ms tick on a red keyword."""
        n = int(dur * SR)
        tt = np.arange(n) / SR
        return _fade(np.sin(2 * np.pi * fc * tt) * np.exp(-tt / 0.006), 2)

    def burst(self, dur=0.09, dec=0.02, amp=0.5):
        n = int(dur * SR)
        return self.rng.normal(0, 1, n) * np.exp(-np.arange(n) / SR / dec) * amp


DEFAULT_GAIN = {'riser': 0.30, 'thump': 0.55, 'tick': 0.22, 'kick': 0.50, 'subdrop': 0.55,
                'stamp': 0.42, 'sweep': 0.20, 'big': 0.72, 'clock': 0.18,
                'whoosh': 0.20, 'keytick': 0.04}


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
    if kind == 'whoosh':
        return v.whoosh()
    if kind == 'keytick':
        return v.keytick()
    raise ValueError('unknown sound hit %r' % kind)


VOICE_CHAIN = 'highpass=f=90,equalizer=f=3200:t=q:w=1:g=2.5'


def voice_wav(voice_path, out_wav, duration, voice_end=None):
    """The voice as 48 kHz stereo, cleaned up, padded or cut to the timeline."""
    args = ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', voice_path]
    if voice_end:
        args += ['-t', '%.3f' % float(voice_end)]
    args += ['-af', VOICE_CHAIN, '-ac', '2', '-ar', str(SR), '-c:a', 'pcm_s16le', out_wav]
    subprocess.run(args, check=True)
    w = wave.open(out_wav, 'rb')
    n = w.getnframes()
    v = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
    total = int(duration * SR)
    out = np.zeros((total, 2), np.float32)
    m = min(total, len(v))
    out[:m] = v[:m]
    return out


def pink_floor(n, level_db, seed=5):
    """A continuous pink-noise floor, so a pause never reads as a dead file."""
    rng = np.random.default_rng(seed)
    white = rng.normal(0, 1, n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    freqs[0] = freqs[1] if len(freqs) > 1 else 1.0
    spec = spec / np.sqrt(freqs)
    pink = np.fft.irfft(spec, n)
    pink = pink / (np.abs(pink).max() + 1e-9)
    return (pink * (10 ** (level_db / 20.0))).astype(np.float32)


def build(timeline, out_wav, voice_wav_path=None, seed=7):
    """Write mix_raw.wav: voice + bed + hits, continuous under the whole reel."""
    duration = timeline.duration
    N = int(duration * SR)
    v = Voices(seed)
    voice = voice_wav(timeline.voice, voice_wav_path or (out_wav + '.voice.wav'), duration,
                      timeline.story.get('voice_end'))
    vrms = 20 * np.log10(np.sqrt((voice ** 2).mean()) + 1e-9)

    # bed: 64 BPM, 55 Hz sub tick on the beat, soft hat offbeat, 17 dB under the voice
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
    bed *= 10 ** (((vrms - 17.0) - brms) / 20.0)
    floor = pink_floor(N, vrms - 30.0)

    # the story's lifts: 4 dB up over the marked span, ramped in and out. Applied to the
    # bed level BEFORE the duck, and the duck is lifted out of the same window, so the
    # lift is heard as the bed rising rather than as the duck being cancelled.
    lift_mask = np.zeros(N, np.float32)
    for a, b in timeline.lifts:
        i, j = int(a * SR), int(b * SR)
        if j <= i:
            continue
        ramp = min(int(0.35 * SR), (j - i) // 2)
        seg = np.ones(j - i)
        if ramp > 0:
            seg[:ramp] = np.linspace(0, 1, ramp)
            seg[-ramp:] = np.linspace(1, 0, ramp)
        lift_mask[i:j] = np.maximum(lift_mask[i:j], seg)
    bed *= 1.0 + lift_mask * (10 ** (4 / 20) - 1)

    # duck 4 dB under speech, 150 ms release, never to zero
    e = _env_db(voice)
    speech = (e > vrms - 8).astype(np.float32)
    # main 2026-12-19: the bed is sized from the timeline and the envelope from the take, and
    # the take can be a sample shorter than the timeline. The duck then indexed past the end
    # and killed the whole mix (IndexError: index 1633920 out of bounds for size 1633920).
    # The mask is padded to the bed's length, never the bed cut to the mask's.
    if len(speech) < N:
        speech = np.pad(speech, (0, N - len(speech)))
    elif len(speech) > N:
        speech = speech[:N]
    rel = np.exp(-1.0 / (SR * 0.15))
    g = np.ones(N, np.float32)
    cur = 1.0
    for i in range(N):
        target = 0.0 if speech[i] > 0.5 else 1.0
        cur = target if target < cur else cur + (target - cur) * (1 - rel)
        g[i] = cur
    duck = 4.0 * (1.0 - lift_mask)          # no duck inside a lift
    bed *= 10 ** (-(duck * g) / 20.0)

    hits = np.zeros(N, np.float32)
    if HITS_GAIN > 0:
        for hit in timeline.hits:
            gain = hit.get('gain', DEFAULT_GAIN.get(hit['kind'], 0.4)) * HITS_GAIN
            v.place(hits, build_hit(v, hit), hit['at'], gain)

    # the story's gaps: a beat of air. The bed and the hits go quiet, 50 ms down, held,
    # 50 ms back up; the pink floor keeps running, because the floor is what stops a
    # pause reading as a dead file. No discontinuity at either edge.
    for a, b in timeline.gaps:
        i, j = int(a * SR), int(b * SR)
        if j <= i:
            continue
        ramp = min(int(0.05 * SR), (j - i) // 3)
        shape = np.zeros(j - i, np.float32)
        if ramp > 0:
            shape[:ramp] = np.linspace(1, 0, ramp)
            shape[-ramp:] = np.linspace(0, 1, ramp)
        bed[i:j] *= shape
        hits[i:j] *= shape

    mix = voice + np.stack([bed + floor + hits, bed + floor + hits], axis=1)
    mix = mix / np.abs(mix).max() * 0.98
    w = wave.open(out_wav, 'wb')
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
    w.close()
    quiet = float(20 * np.log10(np.sqrt((bed ** 2).mean()) + 1e-9))
    return dict(path=out_wav, bed_under_voice_db=round(quiet - vrms, 1))
