# The API plus the web app, which deploy.sh builds on your own computer: a 1 GB server is too small for that.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends stockfish && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
WORKDIR /srv
COPY api/requirements.txt api/requirements-encoder.txt ./
RUN pip install --no-cache-dir -r requirements-encoder.txt
COPY api/alembic.ini ./
COPY api/migrations ./migrations
COPY api/app ./app
COPY api/models ./models
COPY web ./web
ENV PYTHONUNBUFFERED=1 \
    CHESSAPP_STOCKFISH_PATH=/usr/games/stockfish \
    CHESSAPP_ENCODER_PATH=/srv/models/enc-v1/encoder.onnx \
    CHESSAPP_CLUSTERS_PATH=/srv/models/enc-v1/clusters.json \
    CHESSAPP_POLICY_PATH=/srv/models/policy-v2/policy.onnx \
    CHESSAPP_DATABASE_URL=sqlite:////data/chessapp.db \
    CHESSAPP_BACKUP_DIR=/backups \
    CHESSAPP_BACKUP_INTERVAL_S=3600 \
    CHESSAPP_WEB_DIR=/srv/web \
    CHESSAPP_REQUIRE_SIGN_IN=1
USER user
EXPOSE 8000
# One process: imports and training status live in memory. Only Caddy can reach this port (it isn't published), so
# its forwarding headers can be trusted: they give the visitor's address and whether the visit was over HTTPS.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "5", "--proxy-headers", "--forwarded-allow-ips", "*"]
