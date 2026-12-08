# Chess Wrapped v2.1: Wrapped metrics (spec)

We're building Chess Wrapped v2.1: four new slides, all from data we already store.
Read CLAUDE.md and docs/HANDOFF.md first, then follow this spec.

## Setup
- Branch from main: `v2.1-wrapped-metrics`.
- First commit: save this spec as `docs/wrapped-metrics-v2.1.md`.
- Show me your plan (files to change, new contract fields, test plan) and wait for my OK before writing code.

## Contract 1.1.0 (minor bump: additive only)
Add three slide keys to `wrapped_stats.schema.json`. Each follows the null rule: below its threshold the field is null and the slide is skipped. Put the thresholds in `stats.THRESHOLDS`. Work in the order CLAUDE.md gives: schema → stats.py → wrapped-stats.ts → `make_examples.py`. Update CONTRACT.md.

1. `progress`
   - `best_month`:
     - Rating gain: for the hero time class (the one with the biggest absolute rating change, same rule as the rating slide), the month with the biggest gain = last rating of the month minus last rating of the month before. For the first month, use the first rating of that month.
     - Win rate: the month with the best win rate among months with ≥20 games.
     - Return month, gain, win rate, games.
     - Null if fewer than 2 months have ≥10 rated games in the hero class.
   - `most_improved_opening`:
     - Split the player's active period at the midpoint between their first and last game of the year (not 1 July).
     - Pick the opening family with the biggest win-rate gain from the first half to the second, needing ≥8 games in each half and a gain of ≥5 points.
     - Return family, top line, win rate in each half, games in each half.
     - Null if no family qualifies.
   - `progress` itself is null when both parts are null.
2. `opponents`
   - Fields: distinct opponents (compare usernames in lowercase), how many were played ≥2 times, and the share of games against someone faced only once.
   - Null under `min_games_total`.
   - The existing `rival` field stays as it is and goes on the same slide.
3. `checkmate_signature`
   - Counts which piece delivered mate in each checkmate win (outcome win and opponent_result_code = 'checkmated').
   - Piece = the piece that moved on the final move in `moves`: strip `+`/`#`; a leading K/Q/R/B/N gives king/queen/rook/bishop/knight; no letter means pawn (promotions count as pawn); castling counts as rook.
   - Return counts per piece, the top piece, and the total.
   - Null if there are fewer than 5 checkmate wins.
   - Check: on the 2024-01 fixture this must give queen 59, rook 24, pawn 1 (84 mates).

`streaks` and `rival` are already in the payload. They only need slides.

## Tests and fixtures
- The 2024-01 fixture covers one month only, so `best_month` and `most_improved_opening` will be null on it.
- Record 3 to 4 more real archive months for `rhythmbear1` with `tests/record_chesscom.py` (one request at a time, honest User-Agent) so the multi-month logic is tested on real data.
- Unit tests for every new metric: the threshold edges, the null cases, and the castling and promotion mate rules.
- All existing tests stay green. Examples are regenerated (full, casual, sparse, no_games).

## Video and web (video/src, shared by web via @remotion/player)
- Add 4 slides in the existing look (theme.ts, same Slide shell, count-ups, Rise animations):
  - Progress: best month and most improved opening.
  - People: opponents faced as the hero number, then the rival head-to-head.
  - Streaks: longest win streak, then the tilt line, with copy for both directions (tilt_gap > 0 means they play worse after a loss; < 0 means they bounce back).
  - Checkmate signature: a bar per piece with the piece glyph; the headline names the top piece, e.g. "Your queen is your closer".
- Each half of a two-part slide hides on its own when its field is null.
- New video order (12 slides, 120 frames each, persona 150): intro, formats, rating_journey, progress, signature_openings, when_you_play, streaks, opponents, giant_slayer, how_games_end, checkmate_signature, persona.
- No length cap: the video and the web player show every non-null slide.
- Update wrapped-stats.ts and keep `npx tsc` clean in video/ and web/.
- Render stills at the busiest frame of each new slide for full.json and casual.json. Show them to me before any full render.

## Done when
- Contract 1.1.0 is merged into the schema, TS types, examples and CONTRACT.md.
- pytest and tsc pass in CI.
- I've seen and approved the stills.
- One full render of full.json is in out/.
- PR opened to main with a summary and the stills. Don't deploy until I approve the PR.
