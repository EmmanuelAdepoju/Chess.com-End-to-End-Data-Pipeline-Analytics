import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In production Firebase Hosting rewrites /api/** to Cloud Run (same origin, no CORS).
// In dev, Vite does the same: API_TARGET=http://localhost:8000 for a local API.
const apiTarget = process.env.API_TARGET ?? "https://wrapped-api-4pwkd3nyfa-uc.a.run.app";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
  preview: {
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
});
