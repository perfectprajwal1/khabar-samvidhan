// Encode script: a rendered video in, the delivered mp4 out.
//
// This is the last stage of the reel pipeline, lifted out unchanged: two-pass loudnorm to
// -14 LUFS / -1 dBTP, the video stream copied untouched, AAC 256k at 48 kHz stereo, faststart,
// bt709 tags, container metadata stripped.
//
//   node scripts/encode.mjs out/reel.raw.mkv out/reel.mp4 [--lufs=-14] [--tp=-1.0]
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';

const args = process.argv.slice(2);
const flag = (name, fallback) => (args.find((a) => a.startsWith(`--${name}=`)) || `--${name}=${fallback}`).split('=')[1];
const [src, dest] = args.filter((a) => !a.startsWith('--'));
if (!src || !dest) {
  console.error('usage: node scripts/encode.mjs IN.mkv OUT.mp4 [--lufs=-14] [--tp=-1.0]');
  process.exit(2);
}
if (!fs.existsSync(src)) {
  console.error(`input not found: ${src}`);
  process.exit(2);
}
const LUFS = flag('lufs', '-14');
const TP = flag('tp', '-1.0');

const run = (cmd, a, capture = false) => {
  console.log('>', cmd, a.join(' '));
  const r = spawnSync(cmd, a, {encoding: 'utf8', stdio: capture ? 'pipe' : 'inherit'});
  if (r.error) throw new Error(`${cmd} could not run: ${r.error.message}`);
  if (r.status !== 0) throw new Error(`${cmd} exited ${r.status}${capture ? `: ${(r.stderr || '').trim().split('\n').pop()}` : ''}`);
  return r;
};

// Pass 1 measures the programme; pass 2 applies that measurement so the gain is linear, not a limiter.
const p1 = run('ffmpeg', ['-hide_banner', '-i', src, '-af', `loudnorm=I=${LUFS}:TP=${TP}:LRA=9:print_format=json`, '-f', 'null', '-'], true);
const measured = JSON.parse((p1.stderr.match(/\{[\s\S]*?\}/g) || []).pop());
const af = `aformat=channel_layouts=stereo,loudnorm=I=${LUFS}:TP=${TP}:LRA=9:measured_I=${measured.input_i}:measured_TP=${measured.input_tp}:measured_LRA=${measured.input_lra}:measured_thresh=${measured.input_thresh}:offset=${measured.target_offset}:linear=true,aresample=48000,aformat=channel_layouts=stereo`;

run('ffmpeg', ['-y', '-hide_banner', '-i', src, '-c:v', 'copy', '-af', af, '-c:a', 'aac', '-b:a', '256k',
  '-ar', '48000', '-ac', '2', '-map_metadata', '-1', '-fflags', '+bitexact', '-flags:a', '+bitexact',
  '-metadata:s:v', 'handler_name=', '-metadata:s:a', 'handler_name=', '-movflags', '+faststart',
  '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', dest]);

const chk = run('ffmpeg', ['-hide_banner', '-i', dest, '-af', 'ebur128=peak=true', '-f', 'null', '-'], true);
const line = (chk.stderr.match(/Integrated loudness:[\s\S]*?LUFS/) || [''])[0].replace(/\s+/g, ' ');
const peak = (chk.stderr.match(/True peak:[\s\S]*?dBFS/) || [''])[0].replace(/\s+/g, ' ');
console.log(`${line} | ${peak} | target ${LUFS} LUFS / ${TP} dBTP`);
console.log('✓', dest);
