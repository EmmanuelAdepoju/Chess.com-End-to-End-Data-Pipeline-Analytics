import React from "react";
import { Composition } from "remotion";
import type { WrappedStats } from "../../pipeline/contracts/wrapped-stats";
import casual from "../../pipeline/contracts/examples/casual.json";
import full from "../../pipeline/contracts/examples/full.json";
import { VIDEO } from "./theme";
import { Wrapped, durationFor } from "./Wrapped";

// In production the render worker passes the real payload with --props.
// Demo data comes straight from the contract examples, so it can't drift.
export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Wrapped"
      component={Wrapped}
      {...VIDEO}
      durationInFrames={durationFor(full as WrappedStats)}
      defaultProps={{ stats: full as WrappedStats }}
      calculateMetadata={({ props }) => ({ durationInFrames: durationFor(props.stats) })}
    />
    <Composition
      id="WrappedCasual"
      component={Wrapped}
      {...VIDEO}
      durationInFrames={durationFor(casual as WrappedStats)}
      defaultProps={{ stats: casual as WrappedStats }}
      calculateMetadata={({ props }) => ({ durationInFrames: durationFor(props.stats) })}
    />
  </>
);
