#!/usr/bin/env bash

export DEBUG="${DEBUG:-false}"
export ENABLE_SCHEDULER="${ENABLE_SCHEDULER:-true}"

uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8001 \
  --workers 1 \
  --log-level info \
  --access-log \
  --proxy-headers \
  --loop uvloop \
  --http h11
