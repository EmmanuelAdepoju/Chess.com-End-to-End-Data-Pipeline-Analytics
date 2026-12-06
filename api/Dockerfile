# Wrapped API image. Build from the repo root (it needs pipeline/ too):
#   docker build -f api/Dockerfile -t wrapped-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120

WORKDIR /srv

# Dependencies first so code changes don't reinstall them.
COPY pipeline/requirements.txt pipeline/requirements.txt
COPY api/requirements.txt api/requirements.txt
RUN pip install -r api/requirements.txt

COPY pipeline/chess_pipeline pipeline/chess_pipeline
COPY pipeline/contracts/wrapped_stats.schema.json pipeline/contracts/weekly_report.schema.json pipeline/contracts/
COPY api/app api/app

ENV PYTHONPATH=/srv/api:/srv/pipeline \
    LOG_FORMAT=json \
    BACKEND=firestore

RUN useradd --uid 10001 --no-create-home app
USER app

CMD ["python", "-m", "app.serve"]
