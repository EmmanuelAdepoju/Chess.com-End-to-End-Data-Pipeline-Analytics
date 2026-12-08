# video/ — Chess Wrapped video template (Remotion)

Renders the 9:16 Wrapped video from one contract payload
(`../pipeline/contracts/wrapped_stats.schema.json`). Same look as the
"Chess Wrapped slides" design canvas.

- `Wrapped` composition: demo data = `contracts/examples/full.json` (all 13 slides, 53 s)
- `WrappedCasual`: `casual.json` (null slides skipped, shorter video)

The site plays the same `Wrapped` composition in the browser (`web/`,
`@remotion/player`), so what people watch is what the MP4 will be.

A slide whose payload field is null is skipped and the video gets shorter
(`calculateMetadata`), so one template covers heavy and light players.

```bash
npm install                            # from the repo root (npm workspaces)
npm run studio                         # live preview, scrub frames
npm run render                         # out/wrapped.mp4 from full.json
npx remotion render Wrapped out/me.mp4 --props='{"stats": <payload json>}'
```

In a sandbox without Remotion's own browser download, point it at Chrome:
`REMOTION_BROWSER=/usr/bin/google-chrome npm run render`.

Fonts (Inter, Space Grotesk) are bundled from `@fontsource`, so rendering
needs no network. Remotion is free for individuals and companies of up to
3 people; check its license before that changes.

## Slides (src/slides/slides.tsx, src/slides/insights.tsx)

| # | Slide | Payload field | Frames |
|---|---|---|---|
| 1 | Games played | `intro` | 120 |
| 2 | Format + W/D/L | `formats`, `record` | 120 |
| 3 | Rating journey (biggest change is the hero) | `rating_journey` | 120 |
| 4 | Progress: best month + most improved opening | `progress` | 120 |
| 5, 6 | Openings as White, then as Black: signature + 3 best + 3 worst | `openings_by_color`, `signature_openings` | 120 each |
| (5) | Openings, one page (when `openings_by_color` is null) | `signature_openings`, `best_and_worst_openings` | 120 |
| 7 | When you play | `when_you_play` | 120 |
| 8 | Win streak + tilt | `streaks` | 120 |
| 9 | Opponents + rival head-to-head | `opponents`, `rival` | 120 |
| 10 | Giant slayer + board | `giant_slayer` | 120 |
| 11 | How you win + clutch | `how_games_end`, `clutch` | 120 |
| 12 | Checkmate signature | `checkmate_signature` | 120 |
| 13 | Persona share card | `persona` | 150 |

There's no length cap: every slide with data plays. On a two-part slide each
part hides on its own when its field is null, and the slide is skipped when
there's nothing left to show (`show` in `Wrapped.tsx`, e.g. `streaks` with no
win streak and no tilt).

Not in the video yet: `accuracy`. No music yet.
