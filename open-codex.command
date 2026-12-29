#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v codex >/dev/null 2>&1; then
    exec codex app "$PWD"
fi
echo "Open this folder in Codex: $PWD"
open .
