# web/: the Chess Wrapped site (Vite + React + TS)

Type a Chess.com username, watch the year as a 9:16 story. Mobile first, works
on desktop. Look and copy from the design canvas (`design/canvas/`).

```bash
npm install                 # from the repo root (npm workspaces: video + web)
npm run dev                 # http://localhost:5173, /api proxied to the deployed API
API_TARGET=http://localhost:8000 npm run dev   # against a local API instead
npm run build               # typecheck + web/dist
```

## Screens

| Screen | File | When |
|---|---|---|
| Landing | `screens/Landing.tsx` | Start. Username, "Wrap my year", optional weekly-email sign-up. API errors show inline with the API's own copy |
| Loading | `screens/Loading.tsx` | While `POST /api/wrapped` runs (1–15 s): a knight touring the board, rotating status lines |
| Result | `screens/Result.tsx` | The Wrapped in `@remotion/player`, plus the weekly-review card |
| Empty | `screens/Empty.tsx` | `slides: null`; offers last year's Wrapped (`year` in the request) |

The email-link pages (confirm, unsubscribe, delete) are served by the API
(`api/app/pages.py`); Firebase Hosting will route `/api/**` there.

## How it fits together

- **One set of slides.** `WrappedPlayer.tsx` plays the `Wrapped` composition from
  the `video` workspace, the same one the MP4 render uses. The player and slides
  load on demand (about 120 KB gzipped), fetched while the API works, so the
  landing page is about 75 KB.
- **The address bar carries the username** (`?u=rhythmbear1`, `&y=2025` for last
  year): refreshing or sharing the link opens the same Wrapped. A failed lookup
  clears it so a refresh doesn't repeat the failure.
- **Same rules as the API** (`rules.ts`): username and email checks before any
  request, and the January rule for which year to wrap. The API stays the
  authority; its `player.year` is what the screens show.
- **Sign-up waits for a real username:** with the box ticked, `POST /api/subscribe`
  is sent only after the Wrapped succeeds.
- The timezone is the browser's (`Intl`), so every time in the Wrapped is local.
