#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export RCLONE_SFTP_PASS=BOiR6JaBwWJArIqST7kPTMr-dM1K   # 加密后的密码
export RCLONE_SFTP_USER=lumos
export RCLONE_SFTP_HOST=192.168.1.106
export RCLONE_SFTP_PORT=22

rclone sync -P \
  --exclude 'logs/**' \
  --transfers=4 \
  --checkers=8 \
  --sftp-chunk-size=256k \
  "$SCRIPT_DIR/app/" \
  :sftp:~/lumos_robot_manager/app/
