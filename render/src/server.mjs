// Render service (private Cloud Run service `wrapped-render`).
//
//   POST /render  {"object": "videos/<user>_<year>_<hash>.mp4", "stats": <Wrapped payload>}
//   GET  /api/health
//
// Called by Cloud Tasks only (Cloud Run IAM checks the OIDC token; see
// infra/render.tf). Renders the payload with the same Wrapped composition the
// site plays, and uploads the MP4 to VIDEO_BUCKET under `object`. The object
// name carries a hash of the payload, so a repeat or retried task finds the
// file already there and returns at once. A 500 makes Cloud Tasks retry.

import { Storage } from "@google-cloud/storage";
import http from "node:http";
import { rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { renderWrapped } from "./render.mjs";

const PORT = Number(process.env.PORT ?? 8080);
const BUCKET = process.env.VIDEO_BUCKET;
const OBJECT_RE = /^videos\/[a-z0-9_-]{1,50}_\d{4}_[0-9a-f]{12}\.mp4$/;
const MAX_BODY = 2 * 1024 * 1024;

const storage = new Storage();

// One JSON object per line: Cloud Logging reads severity and message.
const log = (severity, message, fields = {}) =>
  console.log(JSON.stringify({ severity, message, ...fields }));

function readJson(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on("data", (c) => {
      size += c.length;
      if (size > MAX_BODY) reject(new Error("body too large"));
      else chunks.push(c);
    });
    req.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")));
      } catch (e) {
        reject(e);
      }
    });
    req.on("error", reject);
  });
}

const send = (res, status, body) => {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(JSON.stringify(body));
};

async function handleRender(body) {
  const { object, stats } = body ?? {};
  if (!OBJECT_RE.test(object ?? "") || !stats?.slides) {
    return { status: 400, body: { result: "bad_request" } }; // a 4xx isn't retried
  }
  const file = storage.bucket(BUCKET).file(object);
  const [exists] = await file.exists();
  if (exists) return { status: 200, body: { result: "exists" } };

  const local = path.join(os.tmpdir(), path.basename(object)); // /tmp is memory on Cloud Run
  const started = Date.now();
  try {
    const { frames } = await renderWrapped(stats, local);
    const renderSeconds = (Date.now() - started) / 1000;
    await storage.bucket(BUCKET).upload(local, {
      destination: object,
      contentType: "video/mp4",
      metadata: { cacheControl: "private, max-age=86400" },
    });
    log("INFO", "rendered", { object, frames, render_seconds: renderSeconds });
    return { status: 200, body: { result: "rendered", render_seconds: renderSeconds } };
  } finally {
    await rm(local, { force: true });
  }
}

const server = http.createServer(async (req, res) => {
  if (req.method === "GET" && req.url === "/api/health") return send(res, 200, { status: "ok" });
  if (req.method !== "POST" || req.url !== "/render") return send(res, 404, { result: "not_found" });
  let body;
  try {
    body = await readJson(req);
  } catch {
    return send(res, 400, { result: "bad_request" });
  }
  try {
    const { status, body: out } = await handleRender(body);
    send(res, status, out);
  } catch (e) {
    log("ERROR", `render failed: ${e?.stack ?? e}`, {
      object: body?.object,
      "@type": "type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent",
    });
    send(res, 500, { result: "error" });
  }
});

if (!BUCKET) {
  log("ERROR", "VIDEO_BUCKET is not set");
  process.exit(1);
}
server.requestTimeout = 0; // a render outlasts Node's default 5 minutes; Cloud Run enforces the limit
server.listen(PORT, () => log("INFO", `render service on :${PORT}`));
