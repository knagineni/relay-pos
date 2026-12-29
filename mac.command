#!/bin/bash
# Local, single-user demo. Run from Terminal with: bash mac.command
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
MODE="${1:-postgres}"
case "$MODE" in
  postgres|lite|preview) ;;
  *) echo "Usage: bash mac.command [postgres|lite|preview]"; exit 2 ;;
esac
if ! command -v brew >/dev/null; then
  echo "Install Homebrew from https://brew.sh then run this command again."; exit 1
fi
if ! command -v python3.12 >/dev/null; then brew install python@3.12; fi
if [ ! -x .venv/bin/python ]; then python3.12 -m venv .venv; fi
source .venv/bin/activate
if [ "$MODE" = preview ]; then req=requirements/core.txt; else req=requirements.txt; fi
if [ ! -f ".venv/$MODE.ok" ] || [ requirements/core.txt -nt ".venv/$MODE.ok" ] || [ requirements/enterprise.txt -nt ".venv/$MODE.ok" ] || [ "$req" -nt ".venv/$MODE.ok" ]; then
  python -m pip install -r "$req"
  touch ".venv/$MODE.ok"
fi
if [ "${2:-}" != sale ]; then
  if ! command -v npm >/dev/null; then brew install node; fi
  if [ ! -x node_modules/.bin/esbuild ] || [ package.json -nt node_modules/.package-lock.json ]; then
    npm install --no-audit --no-fund
  fi
  npm run build
fi
export RELAY_MODE="$MODE"
STARTED=0
if [ "$MODE" = postgres ] && [ -z "${RETAIL_DATABASE_URL:-}" ]; then
  for pkg in postgresql@18 pgvector; do
    if ! brew list --versions "$pkg" >/dev/null; then brew install "$pkg"; fi
  done
  export PATH="$(brew --prefix postgresql@18)/bin:$PATH"
  export PGDATA="$HOME/.retail-hybrid/pg18" PGPORT=55438
  export PGHOST="/tmp/retail-lab-$(id -u)"
  export PGUSER="$(id -un)"
  mkdir -p "$HOME/.retail-hybrid"
  if [ ! -d "$PGHOST" ]; then mkdir -m 700 "$PGHOST"; fi
  if [ -L "$PGHOST" ] || [ ! -O "$PGHOST" ]; then echo "Unsafe socket directory"; exit 1; fi
  chmod 700 "$PGHOST"
  if [ ! -f "$PGDATA/PG_VERSION" ]; then
    initdb -D "$PGDATA" --encoding=UTF8 --locale=C --auth-local=peer --auth-host=reject
  fi
  if ! pg_ctl -D "$PGDATA" status >/dev/null 2>&1; then
    pg_ctl -D "$PGDATA" -l "$HOME/.retail-hybrid/server.log" \
      -o "-p $PGPORT -k $PGHOST -c listen_addresses='' " -w start
    STARTED=1
    trap 'if [ "$STARTED" = 1 ]; then pg_ctl -D "$PGDATA" -m fast -w stop; fi' EXIT
  fi
  if ! psql -X -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname='retail_lab'" | grep -qx 1; then
    createdb retail_lab
  fi
fi
if [ "${2:-}" = sale ]; then
  shift 2
  python retail_workflow.py --knowledge "$MODE" "$@"
  exit
fi
if [ "${2:-}" = test ]; then
  if [ "$MODE" = postgres ]; then export RETAIL_LIVE_TEST=1; fi
  npm run typecheck
  python retail_workflow.py --test
  python -m unittest discover -s tests -v
  if [ "$MODE" != postgres ]; then python app.py --mode "$MODE" --check; fi
  exit
fi
echo "Checking $MODE retrieval. The first BGE run downloads weights."
echo "When the server is ready, open http://127.0.0.1:8018  ·  Ctrl+C stops it."
if [ "$(uname)" = Darwin ] && [ "${RELAY_NO_OPEN:-0}" != 1 ]; then
  (
    for i in {1..120}; do
      if curl --silent --fail http://127.0.0.1:8018/api/info >/dev/null; then
        open http://127.0.0.1:8018
        break
      fi
      sleep 1
    done
  ) &
  BROWSER_PID=$!
fi
python app.py --mode "$MODE" --check --serve
