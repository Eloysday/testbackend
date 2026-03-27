#!/usr/bin/env bash
DEBUG=true uvicorn app.main:app --reload --host 0.0.0.0 --port 8001
