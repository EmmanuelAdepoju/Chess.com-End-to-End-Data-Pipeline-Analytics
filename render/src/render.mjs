// Render one Wrapped payload to an MP4 file, from the bundle made by bundle.mjs.
import { renderMedia, selectComposition } from "@remotion/renderer";
import os from "node:os";
import { fileURLToPath } from "node:url";

export const SERVE_URL = fileURLToPath(new URL("../build", import.meta.url));

// A browser on the machine (REMOTION_BROWSER, e.g. local dev) needs Chrome's new
// headless mode; in the image Remotion's own headless shell is used.
const browser = process.env.REMOTION_BROWSER
  ? { browserExecutable: process.env.REMOTION_BROWSER, chromeMode: "chrome-for-testing" }
  : {};

export async function renderWrapped(stats, outputLocation, { onProgress, frameRange, concurrency } = {}) {
  const inputProps = { stats };
  // The composition's length comes from the payload (null slides are skipped).
  const composition = await selectComposition({ serveUrl: SERVE_URL, id: "Wrapped", inputProps, ...browser });
  await renderMedia({
    serveUrl: SERVE_URL,
    composition,
    inputProps,
    codec: "h264",
    crf: 23, // small enough to share in a chat app, still sharp at 1080x1920
    pixelFormat: "yuv420p", // plays everywhere, including iOS and WhatsApp
    imageFormat: "jpeg",
    jpegQuality: 90,
    concurrency: concurrency ?? os.availableParallelism(),
    frameRange,
    outputLocation,
    onProgress,
    ...browser,
  });
  return { frames: composition.durationInFrames, fps: composition.fps };
}
