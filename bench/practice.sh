#!/usr/bin/env bash
# Practice run only. Set NAME, TEAM_NAME and EMAIL first. Logs hold the private run handle and stay out of git.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p bench/logs
stamp=$(date +%m%d-%H%M%S)
export MODE=practice ENGINE_NAME="${ENGINE_NAME:-Slice}" PORT=8787
export ENGINE_CMD=".venv/Scripts/python -m engine.api --port 8787 --trace bench/logs/$stamp.jsonl"
echo "trace: bench/logs/$stamp.jsonl"
bash bench/run-benchmark.sh 2>&1 | tee "bench/logs/$stamp.txt"
