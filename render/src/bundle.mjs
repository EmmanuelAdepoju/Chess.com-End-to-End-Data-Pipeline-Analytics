// Build step: bundle the video workspace once, into render/build (a Remotion
// "serve URL" folder). The server renders from it with no bundling at runtime.
import { bundle } from "@remotion/bundler";
import { fileURLToPath } from "node:url";

const entryPoint = fileURLToPath(new URL("../../video/src/index.ts", import.meta.url));
const outDir = fileURLToPath(new URL("../build", import.meta.url));

const started = Date.now();
await bundle({ entryPoint, outDir });
console.log(`bundled ${entryPoint} -> ${outDir} in ${((Date.now() - started) / 1000).toFixed(1)} s`);
