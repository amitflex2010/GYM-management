# Two images from one file. `production` is what gets deployed: runtime dependencies only, no
# test or lint tools, no reloading. `development` (the last stage, so the default) adds them.
FROM python:3.13-slim AS production

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .

RUN useradd --create-home app
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD \
  python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"
# Behind a reverse proxy that terminates TLS; --forwarded-allow-ips is set in docker-compose.prod.yml.
CMD ["uvicorn", "app.main:app", "--host=0.0.0.0", "--port=8000", "--workers=2", "--no-access-log"]


FROM production AS development
USER root
COPY requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
USER app
CMD ["uvicorn", "app.main:app", "--host=0.0.0.0", "--port=8000", "--no-access-log"]
