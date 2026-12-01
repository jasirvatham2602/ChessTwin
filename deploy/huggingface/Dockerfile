# The web app and the API in one container, for a Hugging Face Docker Space.

# 1. Build the web app. An empty API address means "the same address the page came from".
FROM node:22-slim AS web
WORKDIR /web
COPY mobile/package.json mobile/package-lock.json ./
RUN npm ci
COPY mobile ./
RUN EXPO_PUBLIC_API_URL= npx expo export --platform web --output-dir dist

# 2. The API, with Stockfish.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends stockfish && rm -rf /var/lib/apt/lists/*
# Spaces run the container as user 1000.
RUN useradd -m -u 1000 user
WORKDIR /srv
COPY api/requirements.txt api/requirements-encoder.txt ./
RUN pip install --no-cache-dir -r requirements-encoder.txt
COPY api/alembic.ini ./
COPY api/migrations ./migrations
COPY api/app ./app
COPY api/models ./models
COPY --from=web /web/dist ./web
RUN mkdir -p /home/user/data && chown user:user /home/user/data
ENV PYTHONUNBUFFERED=1 \
    CHESSAPP_STOCKFISH_PATH=/usr/games/stockfish \
    CHESSAPP_ENCODER_PATH=/srv/models/enc-v1/encoder.onnx \
    CHESSAPP_CLUSTERS_PATH=/srv/models/enc-v1/clusters.json \
    CHESSAPP_POLICY_PATH=/srv/models/policy-v2/policy.onnx \
    CHESSAPP_DATABASE_URL=sqlite:////home/user/data/chessapp.db \
    CHESSAPP_WEB_DIR=/srv/web \
    CHESSAPP_BACKUP_DIR=/data
# /data is the attached storage bucket. It is deliberately not created here: without the bucket the app
# stops with a clear message instead of quietly saving backups to a disk that gets wiped.
USER user
EXPOSE 7860
# One process: imports and training status live in memory. The time limit leaves room for a last backup.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--timeout-graceful-shutdown", "5"]
