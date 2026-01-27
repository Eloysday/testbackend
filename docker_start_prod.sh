#!/usr/bin/env bash

DEBUG=false uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --workers 1 \
  --log-level info \
  --access-log \
  --proxy-headers \
  --loop uvloop \
  --http h11