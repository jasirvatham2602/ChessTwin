# The web app and API in one container for Azure App Service. Built by .github/workflows/image.yml from the
# repository's root: docker build -f deploy/appservice/Dockerfile .

# 1. The web app. An empty API address means "the same address the page came from".
FROM node:22-slim AS web
WORKDIR /web
COPY apps/mobile/package.json apps/mobile/package-lock.json ./
RUN npm ci
COPY apps/mobile/ ./
RUN EXPO_NO_DOTENV=1 EXPO_PUBLIC_API_URL= npx expo export --platform web --output-dir dist

# 2. The API, with Stockfish.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends stockfish && rm -rf /var/lib/apt/lists/*
# Not under /home: App Service puts its permanent storage there.
RUN useradd --uid 1000 --no-create-home --home-dir /nonexistent app \
 && install -d -o app -g app -m 0750 /var/lib/repertoire
WORKDIR /srv
COPY services/api/requirements.txt services/api/requirements-encoder.txt ./
RUN pip install --no-cache-dir -r requirements-encoder.txt
COPY services/api/alembic.ini ./
COPY services/api/migrations ./migrations
COPY services/api/app ./app
COPY services/api/models ./models
COPY deploy/appservice/start.sh /start.sh
COPY --from=web /web/dist ./web
# The database lives on the container's own disk, because SQLite isn't safe on a network drive; snapshots go to
# the permanent storage under /home and are restored at startup.
ENV PYTHONUNBUFFERED=1 \
    CHESSAPP_STOCKFISH_PATH=/usr/games/stockfish \
    CHESSAPP_ENCODER_PATH=/srv/models/enc-v1/encoder.onnx \
    CHESSAPP_CLUSTERS_PATH=/srv/models/enc-v1/clusters.json \
    CHESSAPP_POLICY_PATH=/srv/models/policy-v2/policy.onnx \
    CHESSAPP_DATABASE_URL=sqlite:////var/lib/repertoire/chessapp.db \
    CHESSAPP_BACKUP_DIR=/home/repertoire/backups \
    CHESSAPP_WEB_DIR=/srv/web \
    CHESSAPP_ACCOUNTS=1 \
    CHESSAPP_REQUIRE_SIGN_IN=1 \
    CHESSAPP_BACKUP_INTERVAL_S=60 \
    CHESSAPP_BEHIND_PROXY=1
EXPOSE 8000
CMD ["sh", "/start.sh"]
