import base64, os, subprocess, sys

PHOTO_B64 = "@@PHOTO@@"
AUDIO_B64 = "@@AUDIO@@"

def sh(c, check=True):
    # No shell pipes: 'pip install ... | tail' made the exit code tail's (0),
    # so failed installs looked successful and the GPU slot died later at import.
    # sh() already captures and prints the tail of the output itself.
    print('+', c.split(' --')[0][:160], flush=True)
    r = subprocess.run(c, shell=True, capture_output=True, text=True)
    print((r.stdout or '')[-2500:], flush=True)
    if r.returncode != 0:
        print('STDERR:', (r.stderr or '')[-2500:], flush=True)
        if check:
            print('KERNEL_FAILED_STAGE=' + c[:80], flush=True)
            sys.exit(1)
    return r

def snapshot(repo, local_dir):
    # One HF hiccup after a long queue wait used to waste the whole session.
    for attempt in range(3):
        r = sh('python -c "from huggingface_hub import snapshot_download; snapshot_download(%r, local_dir=%r)"' % (repo, local_dir), check=False)
        if r.returncode == 0:
            print('SNAPSHOT_OK ' + repo, flush=True)
            return
        print('snapshot attempt %d failed, retrying in 20s' % (attempt + 1), flush=True)
        import time; time.sleep(20)
    print('KERNEL_FAILED_STAGE=download ' + repo, flush=True)
    sys.exit(1)

W = '/kaggle/working'
open(W + '/photo.jpg', 'wb').write(base64.b64decode(PHOTO_B64))
open(W + '/voice.mp3', 'wb').write(base64.b64decode(AUDIO_B64))
sh('nvidia-smi | head -12', check=False)   # nvidia-smi is diagnostic only; pipe rc is fine here
sh('ffmpeg -y -v error -i ' + W + '/voice.mp3 -ar 16000 -ac 1 ' + W + '/voice16k.wav && ffprobe -v error -show_entries format=duration -of csv=p=0 ' + W + '/voice16k.wav')
# pk via main 2026-12-11: the render ramps for its first second (head arrives at a different
# size and slides into place), which is a visible jump at the start of the face panel. Feed
# the model one second of silence and cut that second off the output, so the reel starts
# settled. The pad length below and the -ss offset further down are the same number on
# purpose: scripts/lipsync_pad.py owns it and tests/test_lipsync_pad.py holds them together.
PAD_S = 1.0
sh('ffmpeg -y -v error -f lavfi -t %.3f -i anullsrc=r=16000:cl=mono -i ' % PAD_S + W + '/voice16k.wav -filter_complex "[0:a][1:a]concat=n=2:v=0:a=1[a]" -map "[a]" ' + W + '/voice16k_pad.wav && ffprobe -v error -show_entries format=duration -of csv=p=0 ' + W + '/voice16k_pad.wav')
sh('git clone -q https://github.com/Soul-AILab/SoulX-FlashHead ' + W + '/fh && git -C ' + W + '/fh checkout -q 7859361 && echo CLONED_PINNED_7859361')  # pinned: later commits (11-25) need vllm FP8, absent on Kaggle
os.chdir(W + '/fh')
# Deps: the two known-good pins stay pinned. Unpinned 'diffusers'/'accelerate'/'xfuser'
# let any upstream release break the GPU job; record the full environment on every run so
# a known-good set can be pinned the moment a run succeeds (requirements-frozen.txt in the output).
sh('pip install -q diffusers "transformers==4.57.3" accelerate easydict ftfy imageio imageio-ffmpeg scikit-image loguru pyloudnorm')
sh('pip install -q "mediapipe==0.10.35"', check=False)
sh('pip install -q decord', check=False)
sh('pip install -q "xfuser>=0.4.3"')
sh('pip freeze > ' + W + '/requirements-frozen.txt')
snapshot('Soul-AILab/SoulX-FlashHead-1_3B', 'models/SoulX-FlashHead-1_3B')
snapshot('facebook/wav2vec2-base-960h', 'models/wav2vec2-base-960h')
r = sh('python generate_video.py --ckpt_dir models/SoulX-FlashHead-1_3B --wav2vec_dir models/wav2vec2-base-960h --model_type lite --cond_image ' + W + '/photo.jpg --audio_path ' + W + '/voice16k_pad.wav --save_file ' + W + '/lipsync_pad.mp4 --use_face_crop True', check=False)
sh('ls -la ' + W + '/*.mp4', check=False)
# Cut the silence back off. Re-encode, not a stream copy: a copy seeks to the nearest
# keyframe and can leave part of the ramp in, which is the defect this removes.
if r.returncode == 0 and os.path.exists(W + '/lipsync_pad.mp4'):
    sh('ffmpeg -y -v error -ss %.3f -i ' % PAD_S + W + '/lipsync_pad.mp4 -c:v libx264 -preset veryfast -crf 16 -pix_fmt yuv420p -an ' + W + '/lipsync.mp4')
    sh('ffprobe -v error -show_entries format=duration -of csv=p=0 ' + W + '/lipsync_pad.mp4')
    sh('ffprobe -v error -show_entries format=duration -of csv=p=0 ' + W + '/lipsync.mp4')
    print('PAD_TRIM pad=%.3f (padded render and trimmed render durations printed above)' % PAD_S, flush=True)
else:
    print('PAD_TRIM skipped: the model render did not produce lipsync_pad.mp4', flush=True)
# main 2026-12-10: the amber spoken word needs real word timing, and this GPU is already paid for.
# Runs after the lip-sync so a whisper problem can never cost the video.
sh('pip install -q faster-whisper', check=False)
try:
    import json as _json
    from faster_whisper import WhisperModel
    _m = WhisperModel('small', device='cuda', compute_type='float16')
    # whisper stays on the ORIGINAL wav: word timings are used against the trimmed render,
    # so transcribing the padded audio would shift every word by the pad length.
    _segs, _ = _m.transcribe(W + '/voice16k.wav', language='ne', word_timestamps=True, beam_size=5)
    _w = [{'w': x.word.strip(), 'start': round(x.start, 3), 'end': round(x.end, 3)}
          for _s in _segs for x in _s.words if x.word.strip()]
    _json.dump(_w, open(W + '/heard.json', 'w'), ensure_ascii=False)
    print('HEARD_WORDS ' + str(len(_w)), flush=True)
except Exception as _e:
    print('KERNEL_WHISPER_FAILED ' + type(_e).__name__ + ': ' + str(_e)[:200], flush=True)
print('KERNEL_DONE rc=' + str(r.returncode), flush=True)
open(W + '/lipsync-source.txt', 'w').write('@@AUDIOSHA@@')
sys.exit(r.returncode)
