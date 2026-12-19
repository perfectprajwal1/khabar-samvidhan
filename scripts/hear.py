#!/usr/bin/env python3
"""Write the take's own word times beside the story.

    python3 scripts/hear.py stories/dhara24

`pipeline/align.py` fits the cards to the voice. Energy valleys say where somebody stopped;
they do not say where a word is, and a take that runs a long quote into the next line without
a pause leaves the aligner guessing. A transcriber does say where each word is, so this writes
`heard.json` next to the take and the aligner uses it first.

This is the same pass the Kaggle kernel runs for the spoken word (`faster-whisper`, `small`,
Nepali, word timestamps), moved to the runner so the build has it before it starts.

It never fails the run: if the model cannot be installed or the take cannot be read, it says
so and exits 0, and the aligner falls back to the rate path it used before.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import story as story_mod  # noqa: E402

MODEL = 'small'


def transcribe(voice):
    from faster_whisper import WhisperModel
    model = WhisperModel(MODEL, device='cpu', compute_type='int8')
    segments, _info = model.transcribe(str(voice), language='ne', word_timestamps=True,
                                       beam_size=5)
    out = []
    for seg in segments:
        for word in seg.words or []:
            text = str(word.word or '').strip()
            if text:
                item = {'w': text, 'start': round(float(word.start), 3),
                        'end': round(float(word.end), 3)}
                prob = getattr(word, 'probability', None)
                if prob is not None:
                    item['p'] = round(float(prob), 3)
                out.append(item)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='Write word times for one take.')
    ap.add_argument('story_dir')
    args = ap.parse_args(argv)
    story = story_mod.load(str(Path(args.story_dir) / 'story.json'))
    voice = Path(story['voice'])
    try:
        words = transcribe(voice)
    except Exception as exc:                     # noqa: BLE001 - the build falls back
        print('hear: no word times this run (%s: %s). The aligner uses its rate path.'
              % (type(exc).__name__, str(exc)[:160]))
        # the message alone hid which library broke: print where it came from as well
        import traceback
        traceback.print_exc()
        return 0
    if not words:
        print('hear: the transcriber heard no words in %s. The aligner uses its rate path.'
              % voice.name)
        return 0
    out = voice.with_name('heard.json')
    out.write_text(json.dumps(words, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('hear: %d words timed -> %s' % (len(words), out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
