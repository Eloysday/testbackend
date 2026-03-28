#!/usr/bin/env bash

export DEBUG="${DEBUG:-false}"

uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8001 \
  --workers 4 \
  --log-level info \
  --access-log \
  --proxy-headers \
  --loop uvloop \
  --http h11
