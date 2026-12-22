ARG BUILD_FROM
FROM $BUILD_FROM

ENV DISABLE_AUTOUPDATER=1 \
    USE_BUILTIN_RIPGREP=0 \
    PIP_BREAK_SYSTEM_PACKAGES=1

RUN apk add --no-cache \
        python3 py3-aiohttp py3-pip py3-pillow py3-protobuf \
        bash ttyd nodejs npm git \
        ffmpeg ripgrep libgcc libstdc++ ca-certificates \
    && pip install --no-cache-dir -U yt-dlp chrome-lens-py \
    && npm install -g --omit=dev @anthropic-ai/claude-code \
    && npm cache clean --force \
    && claude --version

COPY app /app
WORKDIR /app

CMD ["python3", "-u", "/app/server.py"]
