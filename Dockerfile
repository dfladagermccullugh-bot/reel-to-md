FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    REELMD_DATA_DIR=/data \
    REELMD_OUTPUT_DIR=/output

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY reel_pipeline ./reel_pipeline
COPY prompts ./prompts
RUN pip install ".[ollama]"

RUN useradd --create-home --uid 10001 reelmd \
    && mkdir -p /data /output \
    && chown -R reelmd:reelmd /app /data /output

USER reelmd
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["reelmd", "serve"]
