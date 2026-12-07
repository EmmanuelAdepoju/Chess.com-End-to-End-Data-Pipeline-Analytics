# video/ — Chess Wrapped video template (Remotion)

Renders the 9:16 Wrapped video from one contract payload
(`../pipeline/contracts/wrapped_stats.schema.json`). Same look as the
"Chess Wrapped slides" design canvas.

- `Wrapped` composition: demo data = `contracts/examples/full.json` (all 8 slides, ~33 s)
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

## Slides (src/slides/slides.tsx)

| # | Slide | Payload field | Frames |
|---|---|---|---|
| 1 | Games played | `intro` | 120 |
| 2 | Format + W/D/L | `formats`, `record` | 120 |
| 3 | Rating journey (biggest change is the hero) | `rating_journey` | 120 |
| 4 | Openings | `signature_openings`, `best_and_worst_openings` | 135 |
| 5 | When you play | `when_you_play` | 120 |
| 6 | Giant slayer + board | `giant_slayer` | 120 |
| 7 | How you win + clutch | `how_games_end`, `clutch` | 120 |
| 8 | Persona share card | `persona` | 150 |

Not in the video yet: `streaks` (tilt), `rival`, `accuracy`. No music yet.
