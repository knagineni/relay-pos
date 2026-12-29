#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/bin:$PATH"
if command -v uv >/dev/null; then
  if [ ! -x .venv/bin/python ]; then uv venv --python 3.12 .venv; fi
  uv pip install --python .venv/bin/python -r requirements/demo.txt
else
  if [ ! -x .venv/bin/python ]; then python3.12 -m venv .venv; fi
  .venv/bin/python -m pip install -r requirements/demo.txt
fi
source .venv/bin/activate
if ! command -v npm >/dev/null; then
  if command -v uv >/dev/null; then uv pip install 'nodejs-wheel>=22,<23'; else brew install node; fi
fi
if [ ! -x node_modules/.bin/esbuild ] || [ package.json -nt node_modules/.package-lock.json ]; then
  npm install --no-audit --no-fund
fi
npm run build
if [ -x .relay/ollama/ollama ] && ! curl -fsS --max-time 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1
  mkdir -p .relay/logs
  .relay/ollama/ollama serve >.relay/logs/ollama.log 2>&1 &
  ollama_pid=$!
  trap 'kill "$ollama_pid" 2>/dev/null || true' EXIT
  python -m relay.demo start
  exit 0
fi
exec python -m relay.demo start
