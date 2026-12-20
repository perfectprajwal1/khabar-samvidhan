#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build one reel: a story file in, a card layer and a mastered mix out.

    python3 -m pipeline.build_reel stories/dhara31/story.json

Steps, in the order they run, each one readable on its own:

    story.py     read and check the story file
    timing.py    work out every word's start, the frame count and the sound cues
    compose.py   the card set: a story card in, layers out
    frames.py    draw every frame (1080x1920, bottom band transparent)
    audio.py     the bed, the hits and the duck, mixed under the voice
    encode.py    master the mix to -14 LUFS / -1.5 dBTP

The last step is composite.py, which is a separate command because the presenter
clip comes from elsewhere:

    python3 -m pipeline.composite --build out/dhara31 --presenter face.mp4 \
        --out out/dhara31/reel.mp4

Pass --presenter here to run that step too.
"""
import argparse
import json
import re
import os
import sys
from pathlib import Path

from . import align as align_mod
from . import visible as visible_mod
from . import audio, compose, drawn_objects, encode, frames, measure as measure_mod, motion, moves, repair as repair_mod, script as script_mod, story as story_mod, timing

MAX_HOLD_FRAMES = 30


def drop_stale_word_times(story, log=print):
    """The word times belong to the card structure that existed when they were taken.

    main 2026-12-19: a merge after the voice exists leaves heard.json describing cards that no
    longer exist, and the aligner then takes card edges from word times for those cards. When a
    merge happens after the take, the word times are dropped and the edges come from the take's
    own pauses, which is the exception path main asked for.
    """
    voice = Path(story.get('voice') or '')
    heard = voice.with_name('heard.json') if voice.name else None
    if heard is not None and heard.is_file():
        heard.unlink()
        log('  the card structure changed after the take, so the word times beside it describe '
            'cards that no longer exist: dropped, and the edges now come from the take\'s own '
            'pauses')
        return True
    return False


def check_script_rule(story):
    """The class 6 script rule, re-checked after the repairs have had their say.

    main 2026-12-20: a merge fixes timing by joining two cards, and on धारा २६ the merges left
    six spoken cards. The sync gate was satisfied, the reel was drawn, composited and joined on
    Kaggle - forty minutes of GPU - and step 7 refused it: "the script has 6 spoken cards; it
    takes 7 or 10." The rule counts cards, the merge takes one away, and nothing looked again
    between the two. This is that look, and it happens before a frame is drawn.
    """
    rule = script_mod.problems(story)
    if rule:
        raise story_mod.StoryError(
            'the script rule does not hold after the repairs:\n  %s\n'
            'A merge that fixes timing joins two cards into one, and the rule counts cards: '
            'this take cannot be cut on its voice without taking one away.'
            % '\n  '.join(p.message for p in rule))
    return story


def check(story_path, max_hold_frames=MAX_HOLD_FRAMES, align_voice=True, repair=True):
    """The gate every story has to pass before a frame is drawn: the script is written for
    a class 6 reader (and is repaired if it is not), the story loads, its timing holds
    together, every card is cut on the voice it belongs to, and no card sits longer than
    max_hold_frames with no event."""
    story = story_mod.load(story_path)
    # pk 2026-12-18 via main: the rule repairs the script rather than only refusing it.
    # Two rounds, then the story does not build. See pipeline/repair.py.
    if repair:
        story = repair_mod.run(story, write=True)
    if story.get('voice_stale'):
        raise story_mod.StoryError(
            '%s: %s\nThe text in this file is the approved script, so the reel cannot be '
            'built against the old voice. Delete "voice_stale" once the voice says it.'
            % (story['id'], story['voice_stale']))
    # main 2026-12-18: a card the voice cannot fit is merged, twice at most, before the build
    # gives up. The sync gate is unchanged; what changed is that it repairs first.
    for _attempt in range(2):
        tl = timing.Timeline(story, align_voice)
        if tl.aligned is None:
            break
        problems = align_mod.check(story, tl.aligned)
        if not problems:
            break
        named = [int(m.group(1)) - 1 for m in re.finditer(r'card (\d+)', '\n'.join(problems))]
        spoken_now = len(script_mod.spoken(story))
        if not repair_mod.merge_for_timing(story, named, write=True):
            if spoken_now - 1 < script_mod.SPOKEN_CARDS[0]:
                raise story_mod.StoryError(
                    'the reel is out of sync with its voice:\n  %s\n'
                    'The fix for that is a merge, and the merge is refused: the reel has %d '
                    'spoken cards and the script rule takes %d to %d, so joining two of them '
                    'leaves too few. The take has to give every card its own pause - the card '
                    'count is not where this gets fixed.'
                    % ('\n  '.join(problems), spoken_now, script_mod.SPOKEN_CARDS[0],
                       script_mod.SPOKEN_CARDS[1]))
            raise story_mod.StoryError(
                'the reel is out of sync with its voice:\n  %s\n'
                'The card times come from the audio, so this is either a take that does '
                'not say the story, or a line that is not where the words are.'
                % '\n  '.join(problems))
        drop_stale_word_times(story)
        story = story_mod.load(story_path)
    # the story may have been merged and reloaded, so the timeline is rebuilt before the
    # final gate: checking a new story against an old alignment reports a card that is gone.
    tl = timing.Timeline(story, align_voice)
    if tl.aligned is not None:
        problems = align_mod.check(story, tl.aligned)
        if problems:
            raise story_mod.StoryError(
                'the reel is out of sync with its voice:\n  %s\n'
                'The card times come from the audio, so this is either a take that does '
                'not say the story, or a line that is not where the words are.'
                % '\n  '.join(problems))
        word_problems = align_mod.check_words(story, tl.fps)
        if word_problems:
            raise story_mod.StoryError(
                'a word does not start arriving on its own voice:\n  %s\n'
                'The words come in on the times the aligner found, so this is a word list '
                'that cannot be matched to the drawn text, or a merge that pulled a word '
                'too far forward.' % '\n  '.join(word_problems))
    # main 2026-12-20: the card structure is final here, so every whoosh goes on the cut that
    # exists now. apply_alignment re-attaches a whoosh to the boundary the aligner found, and a
    # card's displayed window starts 120 ms before its first word, so the two are not the same
    # time; the धारा २८ build was refused at step 7 for a whoosh 0.37 s off its cut.
    if repair_mod.sound_on_cuts(story):
        tl.hits = sorted((story.get('sound') or {}).get('hits') or [], key=lambda h: h['at'])
    covered = []
    for card in story['cards']:
        covered.extend(moves.hold_spans(card, tl.fps))
        card['events'] = sorted(set((card.get('events') or []) + moves.card_events(card, tl.fps)))
    # main 2026-12-18: the close is a hold by design - it is the article's name and nothing else -
    # and it breathes for its whole window, so the frame-level gate in visible.py still measures
    # real motion there. The declared-event gate is about cuts, so the end card is not its business.
    # main 2026-12-19: the aligner moves the card times in memory. On a clean run nothing
    # wrote them back, so check_reel.py and publish.py judged placeholder times instead
    # of the reel that was actually drawn.
    repair_mod._write(story)
    gaps = [g for g in motion.event_gaps(story['cards'], fps=tl.fps, covered=covered)
            if g[3] > max_hold_frames and g[0] != 'end']
    if gaps:
        worst = max(gaps, key=lambda g: g[3])
        raise story_mod.StoryError(
            '%d hold%s longer than %d frames with no visible event:\n  %s\n'
            'The longest is %d frames (%.2f s) on the %s card, %.2f -> %.2f s.\n'
            'Add a beat, a row, a strike or another timed element in that window.'
            % (len(gaps), '' if len(gaps) == 1 else 's', max_hold_frames,
               '\n  '.join('%-9s %6.2f -> %-6.2f  %3d frames' % (g[0], g[1], g[2], g[3])
                            for g in sorted(gaps, key=lambda g: -g[3])),
               worst[3], worst[3] / float(tl.fps), worst[0], worst[1], worst[2]))
    check_script_rule(story)
    return story, tl


def build(story_path, out_dir=None, presenter=None, still_times=None, limit_frames=None,
          quiet=False, max_hold_frames=MAX_HOLD_FRAMES, align_voice=True, repair=True):
    def say(msg):
        if not quiet:
            print(msg)

    story, tl = check(story_path, max_hold_frames, align_voice, repair)
    # pk 2026-12-18 via main: the object layer is chosen here, by rule, from each card's
    # own words and the word times the voice gave them. One field per card, written before
    # compose builds the layers; the log says which rule decided every card.
    dlog = drawn_objects.assign(story)
    out_dir = out_dir or os.path.join('out', story['id'])
    cards_dir = os.path.join(out_dir, 'cards')
    os.makedirs(cards_dir, exist_ok=True)
    say(tl.table())
    say(drawn_objects.summarise(dlog))
    gaps = drawn_objects.misses(dlog, story)
    if gaps:
        added = drawn_objects.record_misses(story, gaps)
        say('  %d card%s drew nothing; %d new row%s in %s'
            % (len(gaps), '' if len(gaps) == 1 else 's', added,
               '' if added == 1 else 's', drawn_objects.MISS_LOG))

    say('\ncards')
    comp, layers = compose.build(story, tl)
    say('  %d layers over %d cards' % (len(layers), len(story['cards'])))
    # Where each drawing actually lands, in frame pixels, measured from a rendered frame
    # rather than from the coordinate the composer was given. main 2026-12-18: the
    # coordinate was right and the picture was not, so the picture is what gets measured.
    edges = measure_mod.drawn_edges(story, tl)
    by_card = {}
    for e in edges:
        by_card[e['card']] = e
        box = e['box']
        say('  drawn %-8s ink x %s -> %s  y %s -> %s'
            % (e['kind'], box['left'] if box else '-', box['right'] if box else '-',
               box['top'] if box else '-', box['bottom'] if box else '-'))
    for slot in comp.drawn_log:
        slot['ink_left'] = (by_card.get(slot['card']) or {}).get('box', {}).get('left') \
            if by_card.get(slot['card']) and by_card[slot['card']]['box'] else None
    # The picker's decisions and the slot each drawing got, written next to the build, so a
    # drawn card and a clean card are both explainable after the fact.
    with open(os.path.join(out_dir, 'drawn_log.json'), 'w', encoding='utf-8') as fh:
        json.dump({'cards': dlog, 'slots': comp.drawn_log, 'measured': edges}, fh,
                  ensure_ascii=False, indent=1)

    say('frames -> %s' % cards_dir)
    n, secs = frames.render_all(story, tl, cards_dir, max_new=limit_frames)
    say('  %d/%d frames on disk (%.1fs this run)' % (n, tl.frames, secs))
    if n < tl.frames:
        say('  run the same command again to finish the frames')
        return {'frames_pending': tl.frames - n}

    rows = visible_mod.card_motion(cards_dir, story['cards'], tl.fps)
    problems = visible_mod.check(cards_dir, story['cards'], tl.fps)
    if problems:
        raise story_mod.StoryError('a card never draws anything:\n  %s'
                                   % '\n  '.join(problems))
    say('visible change: every card moves (smallest biggest-change %.5f)'
        % min(r['biggest'] for r in rows))

    say('sound')
    raw = os.path.join(out_dir, 'mix_raw.wav')
    info = audio.build(tl, raw)
    say('  bed sits %.1f dB under the voice' % info['bed_under_voice_db'])
    final = os.path.join(out_dir, 'mix_final.wav')
    mastered = encode.master(raw, final)
    say('  mastered -> %s (%s LUFS in, target %s)' % (
        os.path.basename(final), mastered['measured_in']['lufs'], mastered['target']['lufs']))

    manifest = {
        'id': story['id'], 'story': story['path'], 'fps': tl.fps, 'band': tl.band,
        'duration': tl.duration, 'frames': n, 'width': 1080, 'height': 1920,
        'cards_dir': os.path.abspath(cards_dir), 'mix': os.path.abspath(final),
        'voice': story['voice'], 'cards': [
            {'type': c['type'], 'in': c['in'], 'out': c['out']} for c in story['cards']],
    }
    with open(os.path.join(out_dir, 'build.json'), 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    say('build -> %s' % os.path.join(out_dir, 'build.json'))

    if still_times:
        # main 2026-12-18: the stills are not only the authored times. Every card that carries a
        # drawing or a strike also gets the frame half a second after the drawing lands and a
        # tenth of a second after the strike, because those are the moments worth looking at.
        times = set(float(t) for t in still_times)
        for card in story['cards']:
            spec = card.get('drawn')
            if spec:
                times.add(round(float(spec['at']) + 0.5, 2))
            if isinstance(card.get('strike'), (int, float)) and not isinstance(card.get('strike'), bool):
                times.add(round(float(card['strike']) + 0.15, 2))
        still_times = sorted(times)
        written = frames.stills(story, tl, os.path.join(out_dir, 'stills'), still_times)
        log = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'docs', 'run-log.md')
        try:
            with open(log, 'a', encoding='utf-8') as fh:
                fh.write('\n## %s stills\n\n' % story['id'])
                for t in still_times:
                    fh.write('- %.2f s\n' % t)
                fh.write('\n')
        except OSError:
            pass
        say('stills -> %s' % ', '.join(os.path.basename(w) for w in written))

    if presenter:
        from . import composite
        say('composite')
        result = composite.composite(out_dir, presenter, os.path.join(out_dir, 'reel.mp4'))
        say('  wrote %s  %.2f s  %.2f MB  %s LUFS  %s dBTP'
            % (result['path'], result['duration'], result['mb'], result['lufs'], result['true_peak']))
        return result
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build one reel from a story file.')
    ap.add_argument('story', help='stories/<id>/story.json')
    ap.add_argument('--out', default=None, help='build folder, default out/<story id>')
    ap.add_argument('--presenter', default=None,
                    help='a 1080-wide face clip for the bottom band, or "placeholder"')
    ap.add_argument('--stills', default=None, help='comma-separated times for review frames')
    ap.add_argument('--max-hold-frames', type=int, default=MAX_HOLD_FRAMES,
                    help='fail the build when a card holds this many frames with no visible '
                         'event (default %d). Raise it only to render an existing cut.'
                         % MAX_HOLD_FRAMES)
    ap.add_argument('--no-align', action='store_true',
                    help='use the story\'s own times instead of the voice (for tests and '
                         'for a story with no take yet)')
    ap.add_argument('--limit-frames', type=int, default=None,
                    help='render at most N new frames this run, then stop (frames already '
                         'on disk are skipped, so the next run carries on)')
    args = ap.parse_args(argv)
    stills = [float(t) for t in args.stills.split(',')] if args.stills else None
    try:
        build(args.story, args.out, args.presenter, stills, args.limit_frames,
              max_hold_frames=args.max_hold_frames, align_voice=not args.no_align)
    except story_mod.StoryError as exc:
        print('story: %s' % exc, file=sys.stderr)
        return 2
    except (ValueError, encode.EncodeError, OSError) as exc:
        print('build: %s' % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
