#!/bin/bash
# backup_mongo.sh - 在宿主机执行，备份运行中的 MongoDB 容器

CONTAINER_NAME="mongo"  # 你的 MongoDB 容器名
BACKUP_DIR="/opt/data/backup_mongo"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_NAME="mongo_backup_${DATE}.gz"

mkdir -p ${BACKUP_DIR}

# 执行备份并压缩
docker compose exec ${CONTAINER_NAME} sh -c 'mongodump --archive --gzip --db lumos_fastumi_manager' > ${BACKUP_DIR}/${BACKUP_NAME}

# 检查备份是否成功
if [ $? -eq 0 ] && [ -s ${BACKUP_DIR}/${BACKUP_NAME} ]; then
    echo "[$(date)] 备份成功: ${BACKUP_NAME} ($(du -h ${BACKUP_DIR}/${BACKUP_NAME} | cut -f1))"

else
    echo "[$(date)] 备份失败!" >&2
    rm -f ${BACKUP_DIR}/${BACKUP_NAME}
    exit 1
fi
