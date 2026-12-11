FROM mcr.microsoft.com/playwright/python:v1.65.3-noble

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_BREAK_SYSTEM_PACKAGES=1 \
    SWITCH_DATA_DIR=/data SWITCH_HOST=0.0.0.0

# tzdata so the TZ from the data-dir .env resolves; the base image ships the browsers
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY switch_cart_hunter ./switch_cart_hunter

# the base image's UID 1000 user is `ubuntu` (pwuser is 1001); rename it to app
RUN usermod -l app -d /home/app -m ubuntu && groupmod -n app ubuntu \
    && mkdir /data && chown 1000:1000 /data
USER app
ENV HOME=/home/app

VOLUME /data
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8080/', headers={'Host': 'localhost'}), timeout=4)"

ENTRYPOINT ["python", "-m", "switch_cart_hunter"]
