// Render a contract example locally and time it:
//   npm run render:local -w render -- full out.mp4 [frames=0-149] [concurrency=4]
import { readFileSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderWrapped } from "./render.mjs";

const [example = "full", out = "/tmp/wrapped.mp4", ...opts] = process.argv.slice(2);
const opt = Object.fromEntries(opts.map((o) => o.split("=")));
const frameRange = opt.frames ? opt.frames.split("-").map(Number) : undefined;
const concurrency = opt.concurrency ? Number(opt.concurrency) : undefined;
const path = fileURLToPath(new URL(`../../pipeline/contracts/examples/${example}.json`, import.meta.url));
const stats = JSON.parse(readFileSync(path, "utf8"));

const started = Date.now();
const { frames: total } = await renderWrapped(stats, out, { frameRange, concurrency });
const frames = frameRange ? frameRange[1] - frameRange[0] + 1 : total;
const seconds = (Date.now() - started) / 1000;
const mb = statSync(out).size / 1e6;
console.log(`${example}: ${frames} frames in ${seconds.toFixed(1)} s (${(frames / seconds).toFixed(1)} fps), ${mb.toFixed(1)} MB -> ${out}`);
