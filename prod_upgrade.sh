#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

echo "[1/4] 强制同步到远端 main（会丢弃本地未提交修改和未跟踪文件）..."
git fetch origin
git checkout -f main
git reset --hard origin/main
git clean -fd

echo "[2/4] 重建生产后端容器web"
docker compose -f compose.yaml build --pull=false web

echo "[3/4] 重启生产后端容器（仅 web 和 scheduler）..."
docker compose -f compose.yaml up -d web scheduler

echo "升级完成"
