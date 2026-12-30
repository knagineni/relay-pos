# Build the React bundle, then serve the lightweight SQLite demo with the core Python dependencies.

FROM node:22-slim AS assets
WORKDIR /ui-build
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY ui ./ui
RUN npm run typecheck && npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 RELAY_MODE=preview RELAY_DB=/data/relay.sqlite3
WORKDIR /app
COPY requirements/core.txt ./requirements/core.txt
RUN pip install --no-cache-dir -r requirements/core.txt \
    && useradd --create-home --uid 10001 relay \
    && mkdir -p /data \
    && chown relay:relay /data
COPY webapp.py ./
COPY relay ./relay
COPY ui/*.html ui/style.css ./ui/
COPY --from=assets /ui-build/ui/relay.js ui/relay.js
USER relay
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn webapp:factory --factory --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
