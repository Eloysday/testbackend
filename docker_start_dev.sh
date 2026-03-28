#!/usr/bin/env bash
set -e

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8001}"
RELOAD="${UVICORN_RELOAD:-true}"
WORKERS="${UVICORN_WORKERS:-2}"
export DEBUG="${DEBUG:-true}"

if [[ "${RELOAD}" == "true" ]]; then
  uvicorn app.main:app \
    --reload \
    --host "${HOST}" \
    --port "${PORT}"
else
  uvicorn app.main:app \
    --host "${HOST}" \
    --port "${PORT}" \
    --workers "${WORKERS}" \
    --log-level info \
    --access-log \
    --proxy-headers \
    --loop uvloop \
    --http h11
fi
