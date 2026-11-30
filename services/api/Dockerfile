FROM python:3.12-slim
# Stockfish for engine analysis of games without evals.
RUN apt-get update && apt-get install -y --no-install-recommends stockfish && rm -rf /var/lib/apt/lists/*
ENV CHESSAPP_STOCKFISH_PATH=/usr/games/stockfish
WORKDIR /srv
COPY requirements.txt requirements-encoder.txt ./
RUN pip install --no-cache-dir -r requirements-encoder.txt
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
# The trained position encoder (see ml/): powers the "vs. players at your rating" findings and learned position types.
COPY models ./models
ENV CHESSAPP_ENCODER_PATH=/srv/models/enc-v1/encoder.onnx
ENV CHESSAPP_CLUSTERS_PATH=/srv/models/enc-v1/clusters.json
ENV CHESSAPP_POLICY_PATH=/srv/models/policy-v2/policy.onnx
EXPOSE 8000
# Migrations run on startup (see app/main.py). PORT is set by most hosts; default 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
