# ---- Resume Builder image ----
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# WeasyPrint (HTML -> PDF) needs Pango + HarfBuzz, plus some fonts for the resumes.
# curl is used by the HEALTHCHECK.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      fonts-liberation fonts-dejavu-core curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first so Docker can cache this layer between code changes
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY wsgi.py .

# Version shown in the footer and /healthz (CI passes the git commit)
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    PORT=8000

# Don't run as root
RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${PORT}/healthz" || exit 1

# --preload: create DB tables once before the workers start
CMD gunicorn wsgi:app --preload --workers 2 --threads 4 --timeout 120 \
    --bind "0.0.0.0:${PORT}" --access-logfile -
