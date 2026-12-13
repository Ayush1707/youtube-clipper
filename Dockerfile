FROM python:3.12-slim

# ffmpeg cuts the clips; unzip + curl are needed to install deno
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# deno lets yt-dlp solve YouTube's JavaScript challenges
RUN curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh -s -- -y \
    && deno --version

RUN pip install --no-cache-dir -U yt-dlp

WORKDIR /app
COPY server.py index.html ./

# Clips are written here; mount a volume to keep them between restarts
RUN mkdir -p /app/downloads

ENV HOST=0.0.0.0 \
    PORT=8080 \
    PYTHONUNBUFFERED=1

EXPOSE 8080

CMD ["python", "server.py"]
