#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export the Nepali CTC model the aligner uses, once.

    python3 scripts/make_ctc_onnx.py            # writes models/ctc-ne.onnx

Needs torch and transformers for this one step only: the pipeline itself runs the ONNX
model with onnxruntime, which is a 16 MB dependency, not a 1.2 GB one. The model is
gagan3012/wav2vec2-xlsr-nepali (Apache-2.0), the same one Khabar Minute aligns with.

The output is 1.26 GB of fp32 weights in models/ctc-ne.onnx + models/ctc-ne.onnx.data.
It is gitignored: it is a download, not source. Align without it and the line boundaries
inside a phrase fall back to the speaking rate, and the sync table says so per line.
"""
import os
import sys


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(root, 'models', 'ctc-ne.onnx')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    try:
        import torch
        from transformers import Wav2Vec2ForCTC
    except ImportError as exc:
        print('this step needs torch and transformers: pip install torch transformers '
              '(the pipeline itself does not): %s' % exc, file=sys.stderr)
        return 2
    model = Wav2Vec2ForCTC.from_pretrained('gagan3012/wav2vec2-xlsr-nepali').eval()
    dummy = torch.zeros(1, 16000 * 4)
    torch.onnx.export(model, (dummy,), out, input_names=['input_values'],
                      output_names=['logits'],
                      dynamic_axes={'input_values': {1: 'T'}, 'logits': {1: 'T'}},
                      opset_version=17, do_constant_folding=True)
    print('wrote %s (%.0f MB)' % (out, os.path.getsize(out) / 1e6))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
