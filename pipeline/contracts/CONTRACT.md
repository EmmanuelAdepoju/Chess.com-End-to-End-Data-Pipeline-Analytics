# Wrapped data contract — v1.0.0

The backend returns one JSON payload per player and year. The web slides and the
video render **only** from it. Design against the examples; build against the schema.

| File | Use it for |
|---|---|
| `wrapped_stats.schema.json` | Source of truth. The backend's output is validated against it in tests. |
| `wrapped-stats.ts` | TypeScript types for the React slides / Remotion video. |
| `examples/full.json` | Heavy player: every slide present (real games, Jan 2024). |
| `examples/casual.json` | 65 games: some slides drop out, tilt is null. |
| `examples/sparse.json` | 6 games: only intro, formats, record. |
| `examples/no_games.json` | `slides: null` → empty-state screen. |

## Three rules for design

1. **`null` means skip the slide.** Never show an empty or "N/A" slide. The
   backend decides; the UI doesn't recalculate thresholds.
2. **`slides: null` means no games that year.** Design one empty-state screen for it.
3. **All times are already local** to `player.timezone`. Don't convert again.

## Slides

| Slide | Can be null? | Shows | Appears when |
|---|---|---|---|
| `intro` | no | Games, hours (live only), days played, busiest day | Always |
| `formats` | no | Split by bullet/blitz/rapid/daily, favourite time control | Always |
| `record` | no | W/D/L overall, as White, as Black | Always |
| `rating_journey` | yes | Start → end rating, peak, line chart per time class | A time class has ≥ 10 rated games |
| `signature_openings` | yes | Most played family as White / as Black | ≥ 10 games total |
| `best_and_worst_openings` | yes | Best and worst family by win rate | ≥ 2 families with ≥ 10 games |
| `when_you_play` | yes | 24-hour and 7-day histograms, night-owl share, best hour | ≥ 10 games; `best_hour` needs an hour with ≥ 20 games |
| `streaks` | yes | Longest win/loss streak; tilt (win rate right after a win vs a loss) | ≥ 10 games; `tilt` needs ≥ 20 games on each side |
| `giant_slayer` | yes | Biggest upset win + board | A win against someone ≥ 50 points higher |
| `rival` | yes | Most played opponent + head-to-head | Someone played ≥ 3 times |
| `how_games_end` | yes | Wins/losses by checkmate, resignation, timeout, abandonment | ≥ 10 games |
| `clutch` | yes | Wins with < 5 s left, closest call, fastest mate, longest game | ≥ 10 games |
| `accuracy` | yes | Average accuracy, best game | ≥ 10 games the player had reviewed |
| `persona` | yes | Closing card: title + tagline | ≥ 10 games |

Below 10 games in total, only `intro`, `formats` and `record` are filled.

## Notes for specific slides

- **Boards:** any game object (`giant_slayer`, `closest_call`, `fastest_checkmate`,
  `longest_game`, `accuracy.best`) has `final_fen` to draw the position, `color` to
  orient the board, and `game_url` to link out.
- **Tilt:** `tilt_gap > 0` means the player does worse right after a loss.
  Negative means they bounce back. Write copy for both. In the full example
  it's −0.09: this player wins *more* after losing.
- **Win rates and shares are 0–1.** Format them as percentages in the UI.
- **Opening names:** `family` is short ("French Defense"); `top_line` is the
  most played full line ("French Defense: Knight Variation"). Long lines can run
  to ~60 characters, so plan for wrapping.
- **Persona:** `key` is stable (use it to pick artwork/colour); `title` and
  `tagline` are copy you can change on the backend. Current rules, first match wins:
  `speed_demon` (≥ 50% bullet), `night_owl` (≥ 40% of games 22:00–04:00),
  `specialist` (≥ 40% of games in one family), `giant_slayer` (≥ 15% of wins
  vs +100 opponents), `grinder` (average ≥ 45 moves), else `all_rounder`.

## Changing the contract

- **Adding a field or a slide** = minor bump (1.1.0). Old frontends ignore it.
- **Renaming, removing, or changing a type** = major bump (2.0.0).
- Change the schema first, then `stats.py`, then regenerate the examples
  (`python contracts/make_examples.py`). The tests fail if they drift.

## Weekly report contract (v1.0.0)

`weekly_report.schema.json`, built by `chess_pipeline/weekly.py` and rendered
by the backend into the Saturday email (`api/app/weekly_email.py`), so it has
no TypeScript mirror. Examples in `examples/weekly/`, one per headline the
sample can produce: `new_peak`, `rating_swing`, `win_streak`, `quiet` (6 games,
no opening comparison) and `no_games`.

- `week` is 7 local days, Saturday to Friday. `summary: null` = no games, no email.
- `by_time_class`: most played first. `rating_start` is the last rating
  *before* the week, so the change counts the first game too. `new_peak` is set
  only when there were ≥ 20 earlier games in that time class to beat.
- `best_opening` / `worst_opening`: families with ≥ 3 games; both null unless
  two of them differ in win rate.
- `insight` is the headline, first match wins: `new_peak`, `rating_swing`
  (main time class moved ≥ 30), `opening_leak` (≥ 5 games at ≤ 35%),
  `win_streak` (≥ 5), else `busiest_day`.

Same versioning rules as above: schema, then `weekly.py`, then the examples.
