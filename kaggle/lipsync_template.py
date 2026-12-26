import base64, os, subprocess, sys

PHOTO_B64 = "@@PHOTO@@"
AUDIO_B64 = "@@AUDIO@@"

# main 2026-12-23, pk's standing rule: every GPU render stops itself at two hours of wall clock,
# no exceptions, even when it looks like it is progressing. The chain's join samples on Kaggle,
# so the wall lives here as well as in the presenter kernel.
import threading, time
WALL_MIN = 120
_T0 = time.time()


def _wall():
    while time.time() - _T0 < WALL_MIN * 60:
        time.sleep(15)
    print('KERNEL_WALL min=%d s=%.1f' % (WALL_MIN, time.time() - _T0), flush=True)
    sys.stdout.flush()
    os._exit(9)


threading.Thread(target=_wall, daemon=True).start()
print('KERNEL_WALL_ARMED min=%d' % WALL_MIN, flush=True)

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
# main 2026-12-19: pk saw thick lips. The render is 512 square and the composite scales it
# into a 1080-wide band, so the mouth - the part that moves most - is what the upscale
# thickens. khabar-brain-open answers this with a Real-ESRGAN pass over the joined clip:
# ESRGAN 2x blended 65/35 with lanczos, fine grain, resized to 1080x1080 and centre-cropped
# to the 1080x960 strip the composite eats as delivered. Same recipe, same settings, run
# here while the GPU is already paid for.
sh('pip install -q spandrel', check=False)
sh('wget -q https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth -O ' + W + '/x2.pth && ls -la ' + W + '/x2.pth', check=False)
STRIP = r'''
import json, subprocess, sys, time

# main 2026-12-26: this template is written out as its own script (run_strip.py) and run in a
# separate process, so the wall's _T0 and WALL_MIN from the kernel above do not exist here.
# The check below reads them on the first frame, and without these two lines it died with
# NameError: name '_T0' is not defined on every run, leaving a 262-byte header-only mp4 that
# the composite then failed on three steps later.
_T0 = time.time()
WALL_MIN = 120
import numpy as np, torch, cv2
from PIL import Image
from spandrel import ModelLoader

SRC = "__SRC__"
OUT = "/kaggle/working/esrgan_strip_1080x960.mp4"
W = "/kaggle/working"
STRIP_W, STRIP_H = 1080, 960

desc = ModelLoader().load_from_file(W + "/x2.pth")
print("MODEL", desc.architecture.name, "scale", desc.scale, flush=True)
model = desc.model.eval().cuda().half()

cap = cv2.VideoCapture(SRC)
n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
fps = cap.get(cv2.CAP_PROP_FPS) or 25
print("FRAMES", n, "FPS", fps, flush=True)

enc = subprocess.Popen(
    ["ffmpeg", "-y", "-v", "error",
     "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (STRIP_W, STRIP_H), "-r", str(fps), "-i", "-",
     "-i", SRC, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
     "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", OUT],
    stdin=subprocess.PIPE)

t0 = time.time()
i = 0
with torch.no_grad():
    while True:
        if time.time() - _T0 >= WALL_MIN * 60:
            print('KERNEL_WALL min=%d s=%.1f at frame %d of %d'
                  % (WALL_MIN, time.time() - _T0, i, n), flush=True)
            sys.stdout.flush()
            os._exit(9)
        ok, frame = cap.read()
        if not ok:
            break
        x = torch.from_numpy(frame[:, :, ::-1].copy()).float().div(255).permute(2, 0, 1)[None].cuda().half()
        y = model(x).clamp(0, 1)
        esr = (y[0].permute(1, 2, 0).float().cpu().numpy() * 255.0)
        esr_im = Image.fromarray(esr.round().astype(np.uint8))
        lanc = Image.fromarray(frame[:, :, ::-1]).resize((1024, 1024), Image.LANCZOS)
        a = np.asarray(esr_im, dtype=np.float32)
        b = np.asarray(lanc, dtype=np.float32)
        blend = 0.65 * a + 0.35 * b
        rng = np.random.default_rng(7 + i)
        blend = blend + rng.normal(0, 5.0, blend.shape).astype(np.float32)
        strip = Image.fromarray(np.clip(blend, 0, 255).astype(np.uint8))
        strip = strip.resize((STRIP_W, STRIP_W), Image.LANCZOS).crop((0, 60, STRIP_W, 60 + STRIP_H))
        enc.stdin.write(strip.tobytes())
        i += 1
        if i % 100 == 0:
            print("frame %d/%d %.1fs" % (i, n, time.time() - t0), flush=True)

cap.release()
enc.stdin.close()
rc = enc.wait()
print("ENCODED", i, "frames rc", rc, flush=True)
if i == 0:
    print("NO_FRAMES: the clip produced no frame, so there is no strip", flush=True)
    sys.exit(1)
print("ESRGAN_FRAMES " + json.dumps({"frames": i, "fps": fps, "out": OUT}), flush=True)
'''
open(W + '/run_strip.py', 'w').write(STRIP.replace('__SRC__', W + '/lipsync.mp4'))
if r.returncode == 0 and os.path.exists(W + '/lipsync.mp4'):
    sh('python ' + W + '/run_strip.py', check=False)
    sh('ls -la ' + W + '/esrgan_strip_1080x960.mp4', check=False)
    sh('ffprobe -v error -show_entries stream=width,height,nb_frames:format=duration -of default=nw=1 ' + W + '/esrgan_strip_1080x960.mp4', check=False)
else:
    print('ESRGAN skipped: no lipsync.mp4 to sharpen', flush=True)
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
