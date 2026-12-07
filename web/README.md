# web/: the Chess Wrapped site (Vite + React + TS)

Type a Chess.com username, watch the year as a 9:16 story. Mobile first, works
on desktop. Look and copy from the design canvas (`design/canvas/`).

```bash
npm install                 # from the repo root (npm workspaces: video, web, render)
npm run dev                 # http://localhost:5173, /api proxied to the deployed API
API_TARGET=http://localhost:8000 npm run dev   # against a local API instead
npm run build               # typecheck + web/dist
```

## Screens

| Screen | File | When |
|---|---|---|
| Landing | `screens/Landing.tsx` | Start. Username, "Wrap my year", optional weekly-email sign-up. API errors show inline with the API's own copy |
| Loading | `screens/Loading.tsx` | While `POST /api/wrapped` runs (1–15 s): a knight touring the board, rotating status lines |
| Result | `screens/Result.tsx` | The Wrapped in `@remotion/player`, the video download and share buttons, the weekly-review card |
| Empty | `screens/Empty.tsx` | `slides: null`; offers last year's Wrapped (`year` in the request) |
| Privacy | `screens/Privacy.tsx` | `/privacy`: what's kept and for how long. **Update it when what we store changes** (subscriber fields, TTLs, processors) |

The email-link pages (confirm, unsubscribe, delete) are served by the API
(`api/app/pages.py`); Firebase Hosting routes `/api/**` there.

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
- **Download and share** (`components/VideoActions.tsx`). "Download the video"
  calls `POST /api/video` and polls it every 4 s while it answers 202 (about 40 s
  for a new video; instant if it's already made), with an estimated progress bar.
  Then:
  - phones that can share files (`navigator.canShare`) fetch the MP4 straight
    away and offer **Share video**, which opens the share sheet with the file
    (a share needs a fresh tap, and a tap can't wait for a download);
  - everywhere else, **Download MP4** is the signed link (it downloads as
    `chess-wrapped-<user>-<year>.mp4`). After 50 minutes the link has nearly
    expired, so a click asks for a new one.
  - **Share the link** shares or copies the `?u=` page link.
- **Credit** (`components/Credit.tsx`): "Built by Emmanuel Adepoju" (links to LinkedIn) and "Not
  affiliated with Chess.com" at the foot of each screen.

## Hosting

Firebase Hosting, site `chess-wrapped` (chess-wrapped.web.app), configured in
`firebase.json` at the repo root: `web/dist` is served, `/api/**` is rewritten
to the `wrapped-api` Cloud Run service (same origin, so no CORS), every other
path falls back to `index.html`, and hashed assets are cached for a year. The
site itself is created by `infra/hosting.tf`.

```bash
npm run build
firebase deploy --only hosting     # firebase-tools, logged in or with ADC
```

Pages and `index.html` are sent with `Cache-Control: no-cache` and the hashed
`/assets/**` as immutable, so a deploy shows up on the next load and never
leaves a cached page pointing at scripts that are gone.

`.github/workflows/deploy-web.yml` builds and deploys on pushes to `main` that
touch `web/`, `video/`, the contract's TS types or `firebase.json`.
