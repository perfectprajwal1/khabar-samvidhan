import React from 'react';
import {Composition} from 'remotion';
import {TravelReel, TravelProps} from './TravelReel';

export const Root: React.FC = () => (
  <Composition
    id="TravelReel"
    component={TravelReel as unknown as React.FC<Record<string, unknown>>}
    fps={30}
    width={1080}
    height={1920}
    durationInFrames={300}
    defaultProps={{
      intro: {src: 'footage/intro.mp4', frames: 120},
      narration: {src: 'audio/dubai-voice.ogg', startFrame: 120, frames: 2440},
      shots: [], captions: [], endCards: [], fps: 30,
    } as unknown as TravelProps}
    calculateMetadata={async ({props}: {props: Record<string, unknown>}) => {
      const p = props as unknown as TravelProps;
      const end = p.endCards.reduce((a, c) => a + c.frames, 0);
      return {durationInFrames: p.intro.frames + p.narration.frames + end};
    }}
  />
);
