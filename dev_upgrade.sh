#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"

echo "[1/3] 更新当前分支代码: ${CURRENT_BRANCH}"
git fetch origin
git pull --ff-only origin "${CURRENT_BRANCH}"

echo "[2/3] 重建并启动 dev 容器"
docker compose -f compose.dev.yaml up -d --build

echo "[3/3] 升级完成"
