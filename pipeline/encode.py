# -*- coding: utf-8 -*-
"""Encode: master the mix to the loudness target, and mux the finished reel.

The target is the approved reel's: -14 LUFS integrated, true peak no higher than
-1.5 dBTP. The limiter sits at -2.7 dB (0.73) because two earlier passes came back
at -1.3 and -1.4 dBTP after AAC encoding, over the ceiling.

The encoder strips metadata (`-map_metadata -1` and the bitexact flags) so nothing
about where or how the reel was made travels with the file.
"""
import json
import os
import re
import subprocess

LOUDNESS = 'I=-14:TP=-1.5:LRA=11'
LIMITER = 'alimiter=limit=0.73:level=disabled:attack=5:release=60,aresample=48000'

VIDEO_FLAGS = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '25', '-pix_fmt', 'yuv420p',
               '-profile:v', 'high', '-level', '4.1']
AUDIO_FLAGS = ['-c:a', 'aac', '-b:a', '192k', '-ar', '48000']
CLEAN = ['-map_metadata', '-1', '-fflags', '+bitexact', '-flags:v', '+bitexact',
         '-movflags', '+faststart']


class EncodeError(Exception):
    pass


def run(cmd, what):
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        tail = (out.stderr or out.stdout).strip().splitlines()[-6:]
        raise EncodeError('%s failed:\n  %s\n  %s' % (what, ' '.join(cmd[:6]), '\n  '.join(tail)))
    return out


def measure(path):
    """Integrated loudness and true peak of a file, as ffmpeg's ebur128 reports them."""
    out = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af',
                          'ebur128=peak=true', '-f', 'null', '-'],
                         capture_output=True, text=True)
    tail = out.stderr[out.stderr.rfind('Summary:'):]
    i = re.search(r'I:\s+(-?[\d.]+) LUFS', tail)
    tp = re.search(r'Peak:\s+(-?[\d.]+) dBFS', tail)
    if not i or not tp:
        raise EncodeError('could not read the loudness of %s: ffmpeg printed no usable '
                          'ebur128 summary. Last lines:\n  %s'
                          % (path, '\n  '.join((out.stderr or '').strip().splitlines()[-4:])))
    return {'lufs': float(i.group(1)), 'true_peak': float(tp.group(1))}


def master(raw, final):
    """Two-pass loudnorm, then the limiter. Writes `final` and reports what it measured."""
    p = run(['ffmpeg', '-hide_banner', '-nostats', '-i', raw, '-af',
             'loudnorm=' + LOUDNESS + ':print_format=json', '-f', 'null', '-'],
            'measuring the mix')
    m = json.loads(re.search(r'\{[^{}]*"input_i".*?\}', p.stderr, re.S).group(0))
    linear = ('loudnorm=%s:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:'
              'offset=%s:linear=false' % (LOUDNESS, m['input_i'], m['input_tp'], m['input_lra'],
                                          m['input_thresh'], m['target_offset']))
    tmp = final + '.norm.wav'
    run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', raw, '-af',
         linear + ',aresample=48000', '-c:a', 'pcm_s16le', tmp], 'normalising the mix')
    run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', tmp, '-af', LIMITER,
         '-c:a', 'pcm_s16le', final], 'limiting the mix')
    os.remove(tmp)
    measured = measure(raw)
    return {'measured_in': measured, 'target': {'lufs': -14.0, 'true_peak': -1.5}}


def mux_segments(segments, mix, out, duration):
    """Join the encoded slices and lay the mastered mix under them, without re-encoding."""
    lst = out + '.slices.txt'
    with open(lst, 'w', encoding='utf-8') as fh:
        for path in segments:
            fh.write("file '%s'\n" % os.path.abspath(path).replace("'", "'\\''"))
    cmd = (['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error',
            '-f', 'concat', '-safe', '0', '-i', lst, '-i', mix,
            '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-t', '%.3f' % duration]
           + AUDIO_FLAGS + CLEAN + [out])
    run(cmd, 'joining the slices into %s' % os.path.basename(out))
    os.remove(lst)
    result = measure(out)
    result['path'] = out
    result['mb'] = round(os.path.getsize(out) / 1e6, 2)
    return result


def finish(inputs, filter_complex, audio_index, out, duration, fps=30):
    """The last step of every path: encode, strip metadata, measure what came out."""
    cmd = (['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error'] + inputs
           + ['-filter_complex', filter_complex, '-map', '[v]', '-map', '%d:a' % audio_index,
              '-t', '%.3f' % duration, '-r', str(fps)] + VIDEO_FLAGS + AUDIO_FLAGS + CLEAN + [out])
    run(cmd, 'encoding %s' % os.path.basename(out))
    result = measure(out)
    result['path'] = out
    result['mb'] = round(os.path.getsize(out) / 1e6, 2)
    return result
