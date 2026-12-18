# -*- coding: utf-8 -*-
"""CTC forced alignment: the Khabar Minute method, on the same model.

KM cuts a reel's voice by aligning the known card text against a free Nepali
wav2vec2 CTC model (gagan3012, Apache-2.0) and using the silence valleys as the
tie-break. This module is that half: the model, its log-probabilities, and the
Viterbi pass that puts every character of the script on the frames that say it.

    gagan3012/wav2vec2-xlsr-nepali  ->  ONNX (scripts/make_ctc_onnx.py)

The ONNX export is 1.26 GB in fp32. It is not in the repo; `scripts/make_ctc_onnx.py`
writes it once into models/, and this module looks for it there. Without it the
pipeline still builds, but line boundaries inside a phrase fall back to the speaking
rate, and align.py says so in the table.

Inference runs in short chunks: a 300M-parameter encoder over 53 s of audio in one
pass needs more memory than a small machine has, and the encoder is local enough in
time that 4 s windows with a 0.5 s overlap give the same frames as one pass.
"""
import json
import os

import numpy as np

SR = 16000
STRIDE = 0.020                 # one encoder frame per 20 ms of audio
VOCAB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     'public', 'ctc-vocab-ne.json')
MODEL_ENV = 'SAMVIDHAN_CTC'
DEFAULT_PATHS = ('models/ctc-ne.onnx', 'models/wav2vec2-nepali.onnx',
                 'models/ctc-nepali.onnx')


class CTCMissing(Exception):
    """No ONNX model on this machine, so the pipeline cannot align inside a phrase."""


def load_vocab(path=None):
    """The model's 65-token character vocabulary: {token: id}. Blank is [PAD]."""
    with open(path or VOCAB, encoding='utf-8') as fh:
        return json.load(fh)


def labels_for(text, vocab, sep='|'):
    """The character ids the model knows for this text. Anything the model has no
    token for is dropped, which is why numbers are read out as words first."""
    ids = []
    for ch in text:
        if ch in vocab:
            ids.append(vocab[ch])
    if sep in vocab:
        ids.append(vocab[sep])
    return ids


def find_model(root=None):
    """The ONNX model path, from the environment or the repo's models/ folder."""
    here = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = os.environ.get(MODEL_ENV)
    if env and os.path.isfile(env):
        return env
    for rel in DEFAULT_PATHS:
        p = os.path.join(here, rel)
        if os.path.isfile(p):
            return p
    return None


def _session(model_path):
    try:
        import onnxruntime as ort
    except ImportError:
        raise CTCMissing('onnxruntime is not installed, so the CTC model cannot run. '
                         'pip install onnxruntime, or run scripts/make_ctc_onnx.py.')
    opts = ort.SessionOptions()
    # a 300M model plus its activations will not fit in a small machine's RAM with the
    # arena on
    opts.enable_cpu_mem_arena = False
    opts.enable_mem_pattern = False
    return ort.InferenceSession(model_path, opts, providers=['CPUExecutionProvider'])


def logprobs(x, model_path, chunk=3.0, overlap=0.4):
    """Log-softmax over the CTC head, one row per 20 ms frame, for the whole take."""
    sess = _session(model_path)
    n_chunk, n_over = int(chunk * SR), int(overlap * SR)
    out, i = [], 0
    while i < len(x):
        seg = x[i:i + n_chunk]
        seg = (seg - seg.mean()) / (seg.std() + 1e-7)
        logits = sess.run(None, {'input_values': seg[None, :].astype(np.float32)})[0][0]
        if i + n_chunk >= len(x):
            out.append(logits)
        else:
            keep = int(round(len(logits) * (n_chunk - n_over) / float(n_chunk)))
            out.append(logits[:keep])
        i += n_chunk - n_over
    del sess
    logits = np.concatenate(out, 0).astype(np.float32)
    m = logits.max(axis=1, keepdims=True)
    return logits - m - np.log(np.exp(logits - m).sum(axis=1, keepdims=True))


def align_chars(logp, labels, blank):
    """Viterbi: the most likely frame for each label, in order, with blanks between.

    `labels` is the character sequence the script says. Returns (start, end) frame
    pairs, one per label, or None when the sequence cannot be laid on the audio.
    """
    T = logp.shape[0]
    n = len(labels)
    if n == 0 or T < n:
        return None
    ext = np.full(2 * n + 1, blank, np.int64)
    ext[1::2] = labels
    S = len(ext)
    dp = np.full(S, -np.inf, np.float64)
    dp[0] = logp[0, blank]
    if S > 1:
        dp[1] = logp[0, ext[1]]
    back = np.zeros((T, S), np.int8)
    for t in range(1, T):
        stay = dp
        step = np.concatenate([[-np.inf], dp[:-1]])
        skip = np.full(S, -np.inf)
        ok = np.zeros(S, bool)
        ok[2:] = (ext[2:] != blank) & (ext[2:] != ext[:-2])
        skip[ok] = dp[:-2][ok[2:]]
        stack = np.vstack([stay, step, skip])
        arg = stack.argmax(axis=0)
        best = stack[arg, np.arange(S)]
        dp = best + logp[t, ext]
        back[t] = arg
    end = int(np.argmax(dp[-2:])) + S - 2 if S > 1 else 0
    if not np.isfinite(dp[end]):
        return None
    path = np.empty(T, np.int64)
    s = end
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    spans = []
    for k in range(n):
        frames = np.nonzero(path == 2 * k + 1)[0]
        if len(frames) == 0:
            return None
        spans.append((int(frames[0]), int(frames[-1]) + 1))
    return spans
