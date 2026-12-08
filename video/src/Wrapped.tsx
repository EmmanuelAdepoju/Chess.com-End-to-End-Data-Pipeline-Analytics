import React from "react";
import { AbsoluteFill, Series } from "remotion";
import type { Slides, WrappedStats } from "../../pipeline/contracts/wrapped-stats";
import { theme } from "./theme";

export { VIDEO } from "./theme"; // the web player uses the same size and fps
import {
  CheckmateSlide, OpponentsSlide, ProgressSlide, StreaksSlide, showStreaks,
} from "./slides/insights";
import {
  EndingsSlide, FormatsSlide, GiantSlayerSlide, IntroSlide, OpeningsSlide,
  PersonaSlide, RatingSlide, WhenSlide,
} from "./slides/slides";

type Entry = {
  key: keyof Slides;
  frames: number;
  Comp: React.FC<any>;
  /** For two-part slides: false when every part is null, so there's nothing to show. */
  show?: (data: any) => boolean;
};

// Video order. A slide whose payload field is null is skipped (contract rule 1).
// No length cap: every slide with data plays.
const ORDER: Entry[] = [
  { key: "intro", frames: 120, Comp: IntroSlide },
  { key: "formats", frames: 120, Comp: FormatsSlide },
  { key: "rating_journey", frames: 120, Comp: RatingSlide },
  { key: "progress", frames: 120, Comp: ProgressSlide },
  { key: "signature_openings", frames: 120, Comp: OpeningsSlide },
  { key: "when_you_play", frames: 120, Comp: WhenSlide },
  { key: "streaks", frames: 120, Comp: StreaksSlide, show: showStreaks },
  { key: "opponents", frames: 120, Comp: OpponentsSlide },
  { key: "giant_slayer", frames: 120, Comp: GiantSlayerSlide },
  { key: "how_games_end", frames: 120, Comp: EndingsSlide },
  { key: "checkmate_signature", frames: 120, Comp: CheckmateSlide },
  { key: "persona", frames: 150, Comp: PersonaSlide },
];

// `!= null` also skips fields a cached pre-1.1.0 payload doesn't have.
export const slidesFor = (stats: WrappedStats): Entry[] =>
  stats.slides
    ? ORDER.filter((e) => stats.slides![e.key] != null && (e.show?.(stats.slides![e.key]) ?? true))
    : [];

export const durationFor = (stats: WrappedStats) =>
  Math.max(slidesFor(stats).reduce((n, e) => n + e.frames, 0), 90);

export const Wrapped: React.FC<{ stats: WrappedStats }> = ({ stats }) => {
  const entries = slidesFor(stats);
  if (!stats.slides || entries.length === 0) {
    // slides: null -> the app shows its empty state; the video is never offered.
    return (
      <AbsoluteFill style={{ background: theme.bg, color: theme.text, alignItems: "center", justifyContent: "center", fontFamily: theme.display, fontSize: 80 }}>
        No games in {stats.player.year}
      </AbsoluteFill>
    );
  }
  return (
    <Series>
      {entries.map((e, i) => (
        <Series.Sequence key={e.key} durationInFrames={e.frames}>
          <e.Comp data={stats.slides![e.key]} all={stats.slides} player={stats.player} index={i} total={entries.length} />
        </Series.Sequence>
      ))}
    </Series>
  );
};
