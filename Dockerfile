FROM python:3.13-slim-trixie

ARG CLIO_BUILD_VOICE=OFF

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        alsa-utils tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system clio \
    && useradd --system --gid clio --home-dir /app --no-create-home clio \
    && install -d -o clio -g clio /app/data

WORKDIR /app
COPY requirements-voice.txt requirements-roarm.txt ./
RUN pip install --no-cache-dir -r requirements-roarm.txt \
    && if [ "$CLIO_BUILD_VOICE" = ON ]; then \
        pip install --no-cache-dir -r requirements-voice.txt; \
    fi

# Das Dashboard braucht weder Kamera noch MediaPipe, nur diese Teile des Pakets.
COPY clio/*.py ./clio/
COPY clio/server/ ./clio/server/
COPY public/ ./public/

ENV CLIO_HOST=0.0.0.0 \
    CLIO_PORT=8080 \
    CLIO_PUBLIC_DIR=/app/public \
    CLIO_DATA_DIR=/app/data \
    PYTHONUNBUFFERED=1

USER clio
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['CLIO_PORT'] + '/api/health', timeout=2)"
CMD ["python", "-m", "clio.server"]
