#!/usr/bin/env bash
# One command to run BotRanch on real local models (macOS or Linux).
#   ./run_real_models.sh                       # qwen2.5:7b at the edge, qwen3:30b in the cloud tier
#   ./run_real_models.sh --skip-cloud          # only the 7B-class stages (about 5 GB of model)
#   EDGE_MODEL=... CLOUD_MODEL=... ./run_real_models.sh
# Installs Ollama with Homebrew on macOS if it is missing, starts the server if it is not running,
# pulls the models (about 5 GB and 19 GB), runs the stages and writes real_model_report.json.
set -euo pipefail
cd "$(dirname "$0")"
EDGE_MODEL="${EDGE_MODEL:-qwen2.5:7b}"
CLOUD_MODEL="${CLOUD_MODEL:-qwen3:30b}"
URL="${OLLAMA_HOST_URL:-http://127.0.0.1:11434}"
log() { echo "[$(date +%H:%M:%S)] $*"; }

PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "python3 is required"; exit 1; }
if ! "$PY" -c "import numpy" 2>/dev/null; then
  log "numpy missing: creating .venv-real"
  "$PY" -m venv .venv-real
  ./.venv-real/bin/pip install -q "numpy>=1.26,<3"
  PY="./.venv-real/bin/python"
fi

if ! command -v ollama >/dev/null 2>&1; then
  if [ "$(uname)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    log "installing Ollama with Homebrew"
    brew install ollama
  else
    echo "Ollama is not installed. Install it from https://ollama.com/download and run this script again."
    exit 1
  fi
fi

if ! curl -fsS -m 3 "$URL/api/version" >/dev/null 2>&1; then
  log "starting the Ollama server"
  nohup ollama serve >ollama_server.log 2>&1 &
  for _ in $(seq 1 30); do
    curl -fsS -m 2 "$URL/api/version" >/dev/null 2>&1 && break
    sleep 1
  done
  curl -fsS -m 3 "$URL/api/version" >/dev/null || { echo "Ollama server did not start; see ollama_server.log"; exit 1; }
fi

FREE_GB=$(df -Pk "$HOME" | awk 'NR==2{printf "%d", $4/1048576}')
log "free disk under \$HOME: ${FREE_GB} GB (the default models need about 24 GB)"

exec "$PY" run_real_models.py --edge-model "$EDGE_MODEL" --cloud-model "$CLOUD_MODEL" "$@"
