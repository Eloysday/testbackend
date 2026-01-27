#!/usr/bin/env bash
cd "$(dirname "$0")" || exit

PID_FILE="uvicorn.pid"

# 停止已有进程
if [[ -f "${PID_FILE}" ]]; then
  echo "Stopping uvicorn process ..."
  kill -TERM "$( < "${PID_FILE}" )" 2>/dev/null
  sleep 2
  rm -f "${PID_FILE}"
fi
