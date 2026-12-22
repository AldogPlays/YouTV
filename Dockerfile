FROM node:22-bookworm-slim AS node
FROM python:3.13-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir 'yt-dlp[default]==2026.12.12'
WORKDIR /app
COPY youtv.py library.py timeline.py broadcast.py .
USER 1000:1000
ENV HOME=/tmp
CMD ["python", "-u", "youtv.py", "--watch"]
