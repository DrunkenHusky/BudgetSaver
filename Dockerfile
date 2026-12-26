FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.source="https://github.com/DrunkenHusky/BudgetSaver" \
      org.opencontainers.image.title="BudgetSaver" \
      org.opencontainers.image.description="Privater Schweizer Preisvergleich mit Weboberfläche und MCP"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RAPPEN_DATA=/data

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates poppler-utils tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng \
      tzdata util-linux \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 rappen \
 && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /data --shell /usr/sbin/nologin rappen \
 && install -d -m 0700 -o 10001 -g 10001 /data

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt \
 && python -m pip check

COPY *.py ./
COPY sources/ ./sources/
COPY static/ ./static/
# Local checkouts can have mode 0600. Keep the code readable but owned by root.
RUN chmod -R a+rX,go-w /app

VOLUME ["/data"]
USER 10001:10001
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import http.client; c=http.client.HTTPConnection('127.0.0.1',3000,timeout=3); c.request('GET','/healthz'); raise SystemExit(c.getresponse().status != 200)"]

CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "3000", "--no-access-log", "--no-proxy-headers"]
