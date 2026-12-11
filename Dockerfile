FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    SWITCH_DATA_DIR=/data SWITCH_HOST=0.0.0.0

WORKDIR /app
COPY requirements.txt .
# libatomic1 is needed to start the playwright driver itself; tzdata so the TZ from the data-dir .env resolves; full chromium only (the app launches channel="chromium")
RUN pip install -r requirements.txt \
    && apt-get update && apt-get install -y --no-install-recommends tzdata libatomic1 \
    && playwright install --with-deps --no-shell chromium \
    && chmod -R a+rX /ms-playwright \
    && rm -rf /var/lib/apt/lists/*

COPY switch_cart_hunter ./switch_cart_hunter

RUN useradd -m -u 1000 app && mkdir /data && chown 1000:1000 /data
USER app

VOLUME /data
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8080/', headers={'Host': 'localhost'}), timeout=4)"

ENTRYPOINT ["python", "-m", "switch_cart_hunter"]
