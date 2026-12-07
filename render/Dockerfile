# Render service image. Build from the repo root (it needs video/ and the contract):
#   docker build -f render/Dockerfile -t wrapped-render .

# ---- 1. Bundle the video workspace (webpack and friends stay in this stage).
FROM node:22-bookworm-slim AS bundle
WORKDIR /srv
ENV NPM_CONFIG_UPDATE_NOTIFIER=false
COPY package.json package-lock.json ./
COPY video/package.json video/package.json
COPY render/package.json render/package.json
COPY web/package.json web/package.json
RUN npm ci --no-audit --no-fund -w video -w render
COPY pipeline/contracts pipeline/contracts
COPY video video
COPY render/src render/src
RUN npm run bundle -w render

# ---- 2. Runtime: the renderer, the storage client, Remotion's headless Chrome, the bundle.
FROM node:22-bookworm-slim

# What headless Chrome needs on Debian, plus a font with the chess glyphs (♚♛♞).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libnss3 libdbus-1-3 libatk1.0-0 libgbm1 libasound2 libxrandr2 libxkbcommon0 libxfixes3 \
      libxcomposite1 libxdamage1 libatk-bridge2.0-0 libpango-1.0-0 libcairo2 libcups2 \
      fonts-dejavu-core ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/render
ENV NODE_ENV=production NPM_CONFIG_UPDATE_NOTIFIER=false
RUN echo '{"name":"render-runtime","private":true,"type":"module"}' > package.json \
 && npm install --no-audit --no-fund --omit=dev @remotion/renderer@4.0.548 @google-cloud/storage@^9.0.0 \
 && node -e "import('@remotion/renderer').then(r => r.ensureBrowser())" \
 && npm cache clean --force

COPY --from=bundle /srv/render/build build
COPY render/src/server.mjs render/src/render.mjs src/

RUN useradd --uid 10001 --no-create-home app && chown -R app node_modules/.remotion
USER app
CMD ["node", "src/server.mjs"]
