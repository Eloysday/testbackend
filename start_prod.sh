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

# 启动服务
echo "Starting uvicorn FastAPI application ..."
# 如果你使用虚拟环境，可在这里激活，如：
# source /path/to/venv/bin/activate

DEBUG=false uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8001 \
  --workers 1 \
  --log-level info \
  --access-log \
  --proxy-headers \
  --loop uvloop \
  --http h11 &

# 将主进程 PID 写入文件
echo $! > "${PID_FILE}"
echo "Started with PID $( < "${PID_FILE}" )"