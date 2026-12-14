import React from 'react';
import {
  AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, continueRender, delayRender,
  interpolate, staticFile, useCurrentFrame,
} from 'remotion';
import {loadFont} from '@remotion/fonts';
import {K} from '../theme';

const h = delayRender('travel-fonts');
Promise.all([
  loadFont({family: 'Noto Sans Devanagari', url: staticFile('fonts/NotoSansDevanagari-Bold.ttf'), weight: '700'}),
  loadFont({family: 'Mukta', url: staticFile('fonts/Mukta-SemiBold.ttf'), weight: '600'}),
  loadFont({family: 'Mukta', url: staticFile('fonts/Mukta-Bold.ttf'), weight: '700'}),
]).then(() => continueRender(h)).catch((e) => { console.error(e); continueRender(h); });

export type Shot = {kind: 'video' | 'image'; src: string; from: number; frames: number; trim?: number; kb?: number};
export type Caption = {s: number; e: number; text: string};
export type EndCard = {title?: string; lines: string[]; frames: number};
export type TravelProps = {
  intro: {src: string; frames: number};
  narration: {src: string; startFrame: number; frames: number};
  shots: Shot[];
  captions: Caption[];
  endCards: EndCard[];
  fps: number;
};

const FPS = 30;

// One shot, full bleed, cover-cropped. Video is trimmed at its own source; stills get a slow push-in.
const ShotView: React.FC<{shot: Shot; durationInFrames: number}> = ({shot, durationInFrames}) => {
  const f = useCurrentFrame();
  const p = interpolate(f, [0, Math.max(1, durationInFrames)], [0, 1], {extrapolateRight: 'clamp'});
  const zoom = shot.kb === undefined ? 1 : 1.03 + (shot.kb * p);
  return (
    <AbsoluteFill style={{overflow: 'hidden', backgroundColor: K.ink}}>
      {shot.kind === 'video' ? (
        <OffthreadVideo
          src={staticFile(shot.src)}
          startFrom={shot.trim ?? 0}
          muted
          style={{width: '100%', height: '100%', objectFit: 'cover'}}
        />
      ) : (
        <Img
          src={staticFile(shot.src)}
          style={{width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${zoom})`, transformOrigin: 'center 45%', filter: 'brightness(1.05) contrast(1.04) saturate(1.05)'}}
        />
      )}
    </AbsoluteFill>
  );
};

// Bottom scrim + vignette, so white Devanagari stays legible over any frame.
const Scrim: React.FC = () => (
  <AbsoluteFill style={{pointerEvents: 'none'}}>
    <AbsoluteFill style={{background: 'linear-gradient(180deg, rgba(0,0,0,.35) 0%, rgba(0,0,0,0) 18%, rgba(0,0,0,0) 52%, rgba(0,0,0,.55) 82%, rgba(0,0,0,.78) 100%)'}} />
    <AbsoluteFill style={{boxShadow: 'inset 0 0 220px 60px rgba(0,0,0,.45)'}} />
  </AbsoluteFill>
);

const Captions: React.FC<{captions: Caption[]}> = ({captions}) => {
  const f = useCurrentFrame();
  const t = f / FPS;
  const idx = captions.findIndex((c) => t >= c.s && t < c.e);
  if (idx < 0) return null;
  const c = captions[idx];
  const fadeIn = interpolate(t, [c.s, c.s + 0.10], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const fadeOut = interpolate(t, [c.e - 0.10, c.e], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const op = Math.min(fadeIn, fadeOut);
  return (
    <div lang="ne" style={{
      position: 'absolute', left: 84, right: 84, bottom: 420,
      display: 'flex', justifyContent: 'center', opacity: op,
      fontFamily: '"Noto Sans Devanagari"', fontWeight: 700,
      fontSize: 72, lineHeight: 1.44, color: K.paper, textAlign: 'center',
      textShadow: '0 3px 0 rgba(0,0,0,.55), 0 10px 34px rgba(0,0,0,.85)',
      letterSpacing: '-0.2px',
    }}>
      <span style={{maxWidth: 912}}>{c.text}</span>
    </div>
  );
};

const EndCardView: React.FC<{card: EndCard}> = ({card}) => (
  <AbsoluteFill style={{backgroundColor: K.ink, justifyContent: 'center', alignItems: 'center', padding: '0 90px'}}>
    {card.title ? (
      <div lang="ne" style={{fontFamily: '"Noto Sans Devanagari"', fontWeight: 700, fontSize: 56, lineHeight: 1.4,
        color: K.paper, textAlign: 'center', marginBottom: 40}}>{card.title}</div>
    ) : null}
    <div style={{width: 120, height: 6, backgroundColor: K.red, marginBottom: 44, borderRadius: 3}} />
    {card.lines.map((line, i) => (
      <div key={i} style={{fontFamily: 'Mukta', fontWeight: 600, fontSize: 34, lineHeight: 1.5,
        color: i === 0 ? K.paper : K.dim, textAlign: 'center', marginBottom: 14}}>{line}</div>
    ))}
  </AbsoluteFill>
);

export const TravelReel: React.FC<TravelProps> = ({intro, narration, shots, captions, endCards}) => {
  let at = 0;
  const cards: {card: EndCard; from: number}[] = [];
  for (const c of endCards) { cards.push({card: c, from: at}); at += c.frames; }
  const endStart = intro.frames + narration.frames;
  return (
    <AbsoluteFill style={{backgroundColor: K.ink}}>
      <Sequence from={0} durationInFrames={intro.frames} name="intro">
        <AbsoluteFill>
          <OffthreadVideo src={staticFile(intro.src)} muted style={{width: '100%', height: '100%', objectFit: 'cover'}} />
        </AbsoluteFill>
      </Sequence>

      <Sequence from={intro.frames} durationInFrames={narration.frames} name="story">
        <AbsoluteFill>
          {shots.map((s, i) => (
            <Sequence key={i} from={s.from} durationInFrames={s.frames} name={`shot ${i + 1}`}>
              <ShotView shot={s} durationInFrames={s.frames} />
            </Sequence>
          ))}
          <Audio src={staticFile(narration.src)} />
        </AbsoluteFill>
      </Sequence>

      {cards.map(({card, from}, i) => (
        <Sequence key={`end${i}`} from={endStart + from} durationInFrames={card.frames} name={`end ${i + 1}`}>
          <EndCardView card={card} />
        </Sequence>
      ))}

      <Sequence from={intro.frames} durationInFrames={narration.frames} name="scrim">
        <Scrim />
      </Sequence>
      <Sequence from={intro.frames} durationInFrames={narration.frames} name="captions">
        <Captions captions={captions} />
      </Sequence>
    </AbsoluteFill>
  );
};
