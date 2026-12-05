ARG CLIO_BUILD_PUSH_TO_TALK=OFF
FROM debian:trixie-slim AS build

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential cmake libcpp-httplib-dev nlohmann-json3-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*

ARG CLIO_BUILD_PUSH_TO_TALK
RUN if [ "$CLIO_BUILD_PUSH_TO_TALK" = ON ]; then \
        apt-get update \
        && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
            libcurl4-openssl-dev libgpiod-dev \
        && rm -rf /var/lib/apt/lists/*; \
    fi

WORKDIR /src
COPY CMakeLists.txt ./
COPY src/ ./src/
RUN cmake -S . -B /build -DCMAKE_BUILD_TYPE=Release -DCLIO_BUILD_PUSH_TO_TALK="$CLIO_BUILD_PUSH_TO_TALK" \
    && cmake --build /build --parallel 2

FROM debian:trixie-slim

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        alsa-utils curl libcpp-httplib0.18 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system clio \
    && useradd --system --gid clio --home-dir /app --no-create-home clio \
    && install -d -o clio -g clio /app/data

ARG CLIO_BUILD_PUSH_TO_TALK
RUN if [ "$CLIO_BUILD_PUSH_TO_TALK" = ON ]; then \
        apt-get update \
        && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
            ca-certificates libcurl4t64 libgpiod3 \
        && rm -rf /var/lib/apt/lists/*; \
    fi

WORKDIR /app
COPY --from=build /build/clio /usr/local/bin/clio
COPY public/ /app/public/

ENV CLIO_HOST=0.0.0.0 \
    CLIO_PORT=8080 \
    CLIO_PUBLIC_DIR=/app/public \
    CLIO_DATA_DIR=/app/data

USER clio
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${CLIO_PORT}/api/health" || exit 1
CMD ["clio"]
