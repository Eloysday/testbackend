#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
URL批量下载脚本
每行一个URL，自动按URL路径创建本地目录结构
"""

import os
import sys
import time
import requests
from urllib.parse import urlparse, unquote
from pathlib import Path


def get_local_path(url):
    """从URL提取本地相对路径（保留URL中的空格和特殊字符）"""
    parsed = urlparse(url.strip())
    # 去掉开头的/，并URL解码（处理%20等编码）
    path = unquote(parsed.path.lstrip("/"))
    return path


def download(url, session, index, total):
    """下载单个文件，返回状态"""
    local_path_str = get_local_path(url)
    if not local_path_str:
        print(f"[{index}/{total}] ❌ URL解析失败: {url[:50]}...")
        return "error"

    file_path = Path(local_path_str)

    # 检查文件是否已存在且非空
    if file_path.exists() and file_path.stat().st_size > 0:
        print(f"[{index}/{total}] ⏭️  跳过(已存在): {file_path}")
        return "skipped"

    # 创建目录（自动处理多级目录）
    try:
        file_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"[{index}/{total}] ❌ 创建目录失败: {file_path.parent} - {e}")
        return "error"

    # 使用临时文件下载，完成后重命名（防止中断产生不完整文件）
    temp_file = file_path.with_suffix(file_path.suffix + ".tmp")

    try:
        response = session.get(url, stream=True, timeout=120)
        response.raise_for_status()

        total_size = int(response.headers.get("content-length", 0))
        desc = f"[{index}/{total}] {file_path.name[:40]:<40}"

        # 下载并显示简单进度
        downloaded = 0
        with open(temp_file, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)

                    # 每下载10%显示一次进度
                    if (
                        total_size > 0
                        and downloaded % (max(total_size // 10, 8192)) < 8192
                    ):
                        percent = min(100, int(downloaded / total_size * 100))
                        print(f"\r{desc} {percent:3d}%", end="", flush=True)

        print()  # 换行
        temp_file.rename(file_path)
        print(f"[{index}/{total}] ✅ 完成: {file_path}")
        return "success"

    except Exception as e:
        print(f"\n[{index}/{total}] ❌ 失败: {file_path.name} - {str(e)[:80]}")
        # 清理临时文件
        if temp_file.exists():
            temp_file.unlink(missing_ok=True)
        return "error"


def main():
    if len(sys.argv) < 2:
        print(f"用法: python {os.path.basename(__file__)} <url_list.txt>")
        print("注意: URL列表文件每行一个下载地址")
        sys.exit(1)

    input_file = sys.argv[1]
    if not os.path.exists(input_file):
        print(f"❌ 找不到输入文件: {input_file}")
        sys.exit(1)

    # 读取URL列表（跳过空行）
    with open(input_file, "r", encoding="utf-8", errors="ignore") as f:
        urls = [line.strip() for line in f if line.strip()]

    total = len(urls)
    if total == 0:
        print("⚠️  没有找到有效的URL")
        sys.exit(1)

    print(f"📦 共发现 {total} 个文件待下载")
    print("💾 保存目录结构: delivery/.../task_.../...")
    print("-" * 60)

    # 创建会话复用TCP连接，提升下载速度
    session = requests.Session()
    session.headers.update(
        {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    )

    stats = {"success": 0, "skipped": 0, "error": 0}

    for i, url in enumerate(urls, 1):
        result = download(url, session, i, total)
        stats[result] += 1

        # 每下载5个文件暂停0.5秒，避免请求过快被封
        if i % 5 == 0:
            time.sleep(0.5)

    # 最终统计
    print("-" * 60)
    print("📊 下载统计:")
    print(f"   ✅ 成功: {stats['success']}")
    print(f"   ⏭️  跳过: {stats['skipped']}")
    print(f"   ❌ 失败: {stats['error']}")
    print("-" * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  用户中断下载")
        sys.exit(0)
