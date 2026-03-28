#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

echo "[1/4] 备份 MongoDB ..."
"${SCRIPT_DIR}/backup_mongo.sh"

echo "[2/4] 强制同步到远端 main（会丢弃本地未提交修改和未跟踪文件）..."
git fetch origin
git checkout -f main
git reset --hard origin/main
git clean -fd

echo "[3/4] 重建并启动生产容器 ..."
docker compose -f compose.yaml up -d --build

echo "[4/4] 同步前端静态文件到宿主机目录 ..."
cp -r "${SCRIPT_DIR}/"* /var/www/lumos_fastumi_manager/

echo "升级完成"
