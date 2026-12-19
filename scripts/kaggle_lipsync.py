#!/usr/bin/env python3
"""Run the SoulX-FlashHead lip-sync notebook on the owner's free Kaggle GPU.

Usage: kaggle_lipsync.py PHOTO AUDIO OUTDIR [--max-wait-min 75] [--collect]
  --collect: do not push. Only download the result of the session already running or done.
Needs env KAGGLE_API_TOKEN and the `kaggle` CLI (2.x). One job at a time:
refuses to start if the kernel is already queued or running. Stops on any
error. Never retries a push.
Cancel-safe: a wait timeout or a cancel/SIGTERM exits cleanly (exit 0 / 3), says in the
job summary that the Kaggle session may still be queued and is NOT lost, and
`--collect` (or the collect workflow) can fetch its result later without a new push.
Provenance: the kernel writes lipsync-source.txt with the sha256 of the voice AND of the
kernel template it was pushed with; collect refuses a lipsync.mp4 whose marker is missing
or different
(a stale session from a dropped reel) with exit 4 - the kernel is then free and ONE
fresh push for the current voice is needed.
Exit codes: 0 done or still pending (see output done=true/false), 1 failed, 3 cancelled,
4 stale session output (older voice), needs one fresh push.
"""
import base64, hashlib, json, os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

SLUG = 'prajwalkarkipk/khabar-brain-lipsync'
HERE = Path(__file__).resolve().parent.parent


def kg(*args, check=True):
    # The kaggle console script is not always executable in a plain python env (local runs answered
    # PermissionError: 'kaggle'), so fall back to the same CLI through its module entry point.
    try:
        r = subprocess.run(['kaggle', *args], capture_output=True, text=True)
    except (FileNotFoundError, PermissionError):
        r = subprocess.run([sys.executable, '-c', 'import sys,kaggle.cli; kaggle.cli.main()', *args],
                           capture_output=True, text=True)
    out = (r.stdout or '') + (r.stderr or '')
    if check and r.returncode != 0:
        print('kaggle', ' '.join(args), 'failed:\n', out[-1500:], flush=True)
        sys.exit(1)
    return out


def kernel_code(tpl, photo, audio, marker):
    """Inline photo+audio base64 into the template. Kaggle caps kernel source
    at ~1MB (SaveKernel answers 400 above it), so a long voice is re-encoded
    to mono mp3 at lower bitrates until it fits. This copy only drives the
    lip-sync model; the final reel keeps the original artifact voice."""
    photo64 = base64.b64encode(Path(photo).read_bytes()).decode()
    limit = 950_000
    fixed = len(tpl) - len('@@PHOTO@@') - len('@@AUDIO@@') + len(photo64)
    raw = Path(audio).read_bytes()
    b64 = base64.b64encode(raw).decode()
    if fixed + len(b64) <= limit:
        return tpl.replace('@@PHOTO@@', photo64).replace('@@AUDIO@@', b64).replace('@@AUDIOSHA@@', marker)
    for kbps in (64, 48, 32, 24):
        tmp = Path(tempfile.mkdtemp()) / 'voice-small.mp3'
        subprocess.run(['ffmpeg', '-y', '-i', str(audio), '-ac', '1', '-ar', '16000',
                        '-b:a', f'{kbps}k', str(tmp)], check=True, capture_output=True)
        b64 = base64.b64encode(tmp.read_bytes()).decode()
        if fixed + len(b64) <= limit:
            print(f'voice re-encoded for the kernel only: {len(raw)} -> {len(tmp.read_bytes())} bytes at {kbps}k mono (final reel keeps the original voice)', flush=True)
            return tpl.replace('@@PHOTO@@', photo64).replace('@@AUDIO@@', b64).replace('@@AUDIOSHA@@', marker).replace('@@AUDIOSHA@@', marker)
    print('Voice too large for a Kaggle kernel even at 24k mono; refusing to push.')
    sys.exit(1)

def gh_out(done):
    f = os.environ.get('GITHUB_OUTPUT')
    if f:
        open(f, 'a').write(f'done={"true" if done else "false"}\n')


def note(text):
    print(text, flush=True)
    f = os.environ.get('GITHUB_STEP_SUMMARY')
    if f:
        open(f, 'a').write(text + '\n')


def on_signal(signum, frame):
    gh_out(False)
    note(f'Run was cancelled (signal {signum}). The Kaggle session `{SLUG}` may STILL be queued or running and is not lost. '
         f'Check https://www.kaggle.com/code/{SLUG} . Fetch its result later with the collect workflow, do not start a second job.')
    sys.exit(3)


def status():
    out = kg('kernels', 'status', SLUG, check=False)
    for s in ('QUEUED', 'RUNNING', 'COMPLETE', 'ERROR', 'CANCEL'):
        if 'KernelWorkerStatus.' + s in out:
            return s
    return 'NONE' if ('Cannot access kernel' in out or '404' in out or 'Not Found' in out) else 'UNKNOWN:' + out.strip()[-200:]


def plan(st):
    """What push mode should do for a kernel status.

    'wait'  a session is already queued or running: never push a second job.
    'reuse' the session is COMPLETE: download its output before spending a GPU session, because a
            failure after the collect (join, compose, a gate) leaves a usable output behind.
    'stop'  the status could not be read.
    'push'  nothing to reuse (no session, or the last one ended ERROR/CANCEL).
    """
    if st in ('QUEUED', 'RUNNING'):
        return 'wait'
    if st == 'COMPLETE':
        return 'reuse'
    if st.startswith('UNKNOWN'):
        return 'stop'
    return 'push'


def pending_ok(force, st):
    """A --force collect poll of a session that is still queued or running has no output yet, and that
    means 'not yet', not a failure: the poll stays green so a watchdog can dispatch it freely."""
    return bool(force) and st in ('QUEUED', 'RUNNING')


def stale(outdir, marker):
    # The voice is baked into the kernel source at push time, so a session started for an older
    # (e.g. dropped) reel lipsyncs THAT voice, and a template change (the silence pad) only
    # takes effect on a fresh push. The kernel writes the voice+template marker; a missing
    # marker (pre-marker session) or a different one means this output is not the current build.
    f = Path(outdir) / 'lipsync-source.txt'
    if not f.exists():
        return True
    try:
        return f.read_text().strip() != marker
    except Exception:
        return True


def finish(outdir, marker):
    Path(outdir).mkdir(parents=True, exist_ok=True)
    print(kg('kernels', 'output', SLUG, '-p', outdir, '--file-pattern', r'(lipsync(-source)?\.(mp4|txt)|heard\.json)$'), flush=True)
    mp4 = Path(outdir) / 'lipsync.mp4'
    if not mp4.exists() or mp4.stat().st_size < 10000:
        print('No lipsync.mp4 in output:', list(Path(outdir).iterdir()))
        sys.exit(1)
    if stale(outdir, marker):
        note('STALE session output: this lipsync was made by an OLDER voice or an OLDER kernel template (marker missing or different), '
             'not the current one. The kernel is finished, so the GPU is free: dispatch ONE fresh join with '
             'push=push for this top run. Nothing composed, nothing lost, no second job started.')
        sys.exit(4)
    gh_out(True)
    print('OK', mp4, mp4.stat().st_size)


def source_marker(audio, template):
    """Identity of what produced a session's output: the voice AND the kernel template.

    The voice alone was not enough. A finished session made by an older template still
    matched on the voice, so the reuse path downloaded it and skipped the push, which
    would have handed back a render without the current fix and looked like the fix
    had done nothing. Both halves now have to match.
    """
    return (hashlib.sha256(Path(audio).read_bytes()).hexdigest() + ':' +
            hashlib.sha256(Path(template).read_bytes()).hexdigest())


def main():
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    gh_out(False)
    photo, audio, outdir = sys.argv[1:4]
    marker = source_marker(audio, HERE / 'kaggle' / 'lipsync_template.py')
    if '--collect' in sys.argv:
        st = status()
        print('collect: kernel status', st, flush=True)
        if st == 'COMPLETE' or '--force' in sys.argv:   # --force: try the output download even if the status call lags (read-only)
            try:
                finish(outdir, marker)
                return
            except SystemExit as e:
                # --force is also how the watchdog polls a session that is still running. There is no
                # output to download yet, so that is a pending poll and not a failure (exit 4 still
                # means a stale session and is handled by the caller).
                if e.code == 4 or not pending_ok('--force' in sys.argv, st):
                    raise
                note(f'Kaggle session `{SLUG}` is still {st}: no output to download yet. Run collect again later.')
                return
        if st in ('QUEUED', 'RUNNING'):
            note(f'Kaggle session `{SLUG}` is still {st}. Nothing downloaded yet. Run collect again later.')
            return
        note(f'Kaggle session ended as {st}. Check the logs on Kaggle.')
        sys.exit(1)
    max_wait = 75
    if '--max-wait-min' in sys.argv:
        max_wait = int(sys.argv[sys.argv.index('--max-wait-min') + 1])
    st = status()
    print('kernel status before push:', st, flush=True)
    what = plan(st)
    if what == 'wait':
        note(f'A lip-sync job is already {st.lower()} on the free Kaggle GPU (one job at a time). '
             'This run did NOT push a second one and nothing is lost. The collector retries; '
             'if the active session turns out stale (older voice), collect says so and one fresh push '
             'is needed once the kernel is free.')
        return
    if what == 'stop':
        print('Could not read kernel status, stopping.')
        sys.exit(1)
    if what == 'reuse':
        # pk via main 2026-12-11: a failure AFTER the collect (join, compose, a gate) must not cost a fresh
        # GPU session for an output that is already on Kaggle and already matches this voice. Download the
        # finished session first; push only when its marker says a different voice made it.
        print('kernel already COMPLETE: reusing its output before spending a GPU session', flush=True)
        try:
            finish(outdir, marker)
            return
        except SystemExit as e:
            if e.code != 4:
                raise
        print('existing output was made from an older voice; pushing one fresh session', flush=True)
    tpl = (HERE / 'kaggle' / 'lipsync_template.py').read_text()
    code = kernel_code(tpl, photo, audio, marker)
    d = Path(tempfile.mkdtemp())
    (d / 'khabar-brain-lipsync.py').write_text(code)
    (d / 'kernel-metadata.json').write_text(json.dumps({
        'id': SLUG, 'title': 'khabar-brain-lipsync',
        'code_file': 'khabar-brain-lipsync.py', 'language': 'python',
        'kernel_type': 'script', 'is_private': True, 'enable_gpu': True,
        'enable_internet': True, 'dataset_sources': [], 'kernel_sources': [],
        'competition_sources': [], 'model_sources': []}, indent=2))
    print(kg('kernels', 'push', '-p', str(d)), flush=True)
    t0 = time.time()
    last = ''
    while True:
        time.sleep(60)
        st = status()
        if st != last:
            print(f'[{int((time.time()-t0)/60)} min] status: {st}', flush=True)
            last = st
        if st == 'COMPLETE':
            break
        if st in ('ERROR', 'CANCEL') or st.startswith('UNKNOWN'):
            print(kg('kernels', 'logs', SLUG, check=False)[-3000:])
            sys.exit(1)
        if time.time() - t0 > max_wait * 60:
            note(f'Stopped waiting after {max_wait} min, Kaggle status is still {st}. The session `{SLUG}` is NOT cancelled and is not lost: https://www.kaggle.com/code/{SLUG} . '
                 'Run the collect workflow later to download the result. Do not start a second job.')
            # main 2026-12-19 (GLM audit): this used to return None, which is exit 0, and a step
            # gating on success() then walked into the composite with no lipsync.mp4.
            sys.exit(5)
    finish(outdir, marker)


if __name__ == '__main__':
    main()
