# render/: the MP4 render service

Turns a Wrapped payload into the 9:16 MP4 people download and share. It renders
the `Wrapped` composition from `video/`, the same one the site plays, so the
file is exactly what the user just watched.

```
site -> POST /api/video -> Cloud Tasks (queue "render") -> wrapped-render: POST /render
     <- 202 rendering                                       renderMedia -> GCS videos/...mp4
site -> POST /api/video (poll) -> 200 {url: signed link, 1 h}
```

- **Private Cloud Run service `wrapped-render`** (`infra/render.tf`): internal
  ingress, only Cloud Tasks' identity may invoke it. 4 vCPU / 4 GiB,
  concurrency 1, 0–2 instances, 900 s timeout. The queue runs 2 renders at once
  and retries 3 times.
- **Measured:** a full Wrapped (1,005 frames, 33.5 s) renders in about 37 s on
  Cloud Run; the file is about 1.2 MB (h264, CRF 23). That's ~150 vCPU-seconds,
  so the free tier covers well over a thousand renders a month.
- **Content-addressed files.** The API names the object
  `videos/<user>_<year>_<hash>.mp4`, where the hash covers the payload minus
  `generated_at`. A repeat request is a lookup, and a retried task finds the
  file already there and returns at once. A Wrapped rebuilt with new games gets
  a new file. The bucket deletes videos after 30 days.
- **The browser** is Remotion's chrome-headless-shell, fetched at image build
  (`ensureBrowser()`); the bundle is built at image build too, so a cold start
  does no downloading.

## Files

| File | |
|---|---|
| `src/server.mjs` | The HTTP service: `POST /render {object, stats}`, `GET /api/health` |
| `src/render.mjs` | `renderWrapped(stats, out)`: select the composition, render h264 |
| `src/bundle.mjs` | Bundles `video/src/index.ts` into `build/` (webpack, at image build) |
| `src/render-local.mjs` | Render a contract example on this machine and time it |
| `Dockerfile` | Two stages: bundle, then a slim runtime with only the renderer and the storage client |

## Run locally

```bash
npm install                                         # repo root
npm run bundle -w render                            # once, and after changing video/
npm run render:local -w render -- full /tmp/w.mp4   # an example from pipeline/contracts/examples
npm run render:local -w render -- full /tmp/w.mp4 frames=0-149 concurrency=4
```

Without Remotion's own browser (a sandbox), point it at an installed Chrome:
`REMOTION_BROWSER=/usr/bin/google-chrome`.

The service itself (`VIDEO_BUCKET` is required; it writes there with your ADC):

```bash
docker build -f render/Dockerfile -t wrapped-render .     # from the repo root
docker run --rm -p 8080:8080 -e VIDEO_BUCKET=<bucket> \
  -v ~/.config/gcloud/application_default_credentials.json:/adc.json:ro \
  -e GOOGLE_APPLICATION_CREDENTIALS=/adc.json wrapped-render
```

## Deploy

Pushes to `main` that touch `render/`, `video/` or the contract's TS types
build the image and deploy it (`.github/workflows/deploy-render.yml`).
Terraform owns the service but ignores its image, so a deploy and an apply
don't fight.

The image is about 340 MB compressed; Artifact Registry keeps the last 2.
