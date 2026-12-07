// Loaded on demand (React.lazy): Remotion and the slides stay out of the landing page bundle.
import { Player } from "@remotion/player";
import { VIDEO, Wrapped, durationFor } from "chess-wrapped-video";
import type { WrappedStats } from "../../pipeline/contracts/wrapped-stats";

// The same composition the MP4 render uses (video/src/Root.tsx), so the
// browser shows exactly what the downloadable video will be.

export default function WrappedPlayer({ stats }: { stats: WrappedStats }) {
  return (
    <Player
      component={Wrapped}
      inputProps={{ stats }}
      durationInFrames={durationFor(stats)}
      compositionWidth={VIDEO.width}
      compositionHeight={VIDEO.height}
      fps={VIDEO.fps}
      style={{ width: "100%", height: "100%" }}
      controls
      autoPlay
      clickToPlay
      spaceKeyToPlayOrPause
      allowFullscreen
      showVolumeControls={false}
      renderLoading={() => <div className="player-loading" />}
    />
  );
}
