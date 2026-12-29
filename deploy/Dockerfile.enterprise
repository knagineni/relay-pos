FROM node:22-slim AS assets
WORKDIR /ui-build
COPY package*.json ./
RUN npm install --no-audit --no-fund
COPY ui ./ui
RUN npm run typecheck && npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 RELAY_DB=/data/relay.sqlite3 RELAY_MODE=postgres
WORKDIR /app
COPY requirements.txt ./
COPY requirements ./requirements
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 relay && mkdir -p /data /home/relay/.cache && chown -R relay:relay /data /home/relay
COPY *.py ./
COPY relay ./relay
COPY ui/*.html ui/style.css ./ui/
COPY --from=assets /ui-build/ui/relay.js ui/relay.js
USER relay
EXPOSE 8018
CMD ["python","-m","uvicorn","webapp:factory","--factory","--host","0.0.0.0","--port","8018","--workers","1"]
