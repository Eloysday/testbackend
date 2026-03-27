#!/usr/bin/env python3
import argparse
import csv
from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from bson import ObjectId
from pymongo import MongoClient


DEFAULT_MONGO_URL = "mongodb://mongo:27017/lumos_fastumi_manager"
SESSION_PATH_PREFIX = "all_raw_data/20260323/"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "将 baseline0 评估 CSV 导入 data 集合，"
            "按固定前缀补全 session_path 后逐条更新 "
            "baseline0/layout/merged_status/left_fusion/right_fusion。"
        )
    )
    parser.add_argument(
        "--csv-path",
        required=True,
        help="CSV 文件路径，例如 /Users/chen/Downloads/baseline0_evaluation_summary.csv",
    )
    parser.add_argument(
        "--mongo-url",
        default=DEFAULT_MONGO_URL,
        help=f"MongoDB 连接串；默认 {DEFAULT_MONGO_URL}",
    )
    parser.add_argument(
        "--tenant-id",
        default=None,
        help="可选，仅更新指定 tenant_id 下的数据",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="可选，仅处理前 N 行，便于先验证",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅匹配和预览，不执行更新",
    )
    return parser.parse_args()


def resolve_db_name(mongo_url: str) -> str:
    parsed = urlparse(mongo_url)
    db_name = parsed.path.lstrip("/")
    if not db_name:
        raise ValueError("mongo_url 未包含数据库名，请显式传入带库名的连接串")
    return db_name


def normalize_status(value: str) -> Optional[str]:
    raw = (value or "").strip().upper()
    if not raw:
        return None
    mapping = {
        "PASS": "PASS",
        "FAIL": "FAIL",
        "UNKNOW": "UNKNOW",
        "UNKNOWN": "UNKNOW",
    }
    return mapping.get(raw, raw)


def normalize_layout(value: str) -> Optional[str]:
    raw = (value or "").strip().lower()
    if not raw:
        return None
    return raw


def normalize_float(value: str) -> Optional[float]:
    raw = (value or "").strip()
    if not raw:
        return None
    return float(raw)


def normalize_session_path(session_path: str) -> str:
    raw = (session_path or "").strip().lstrip("/")
    if not raw:
        return ""
    if raw.startswith("all_raw_data/"):
        return raw
    return f"{SESSION_PATH_PREFIX}{raw}"


def build_base_query(args: argparse.Namespace) -> Dict[str, Any]:
    query: Dict[str, Any] = {"status": {"$ne": "DELETE"}}
    if args.tenant_id:
        query["tenant_id"] = ObjectId(args.tenant_id)
    return query


def build_update_data(row: Dict[str, str]) -> Dict[str, Any]:
    update_data: Dict[str, Any] = {"updated_at": datetime.utcnow()}

    baseline0 = normalize_status(row.get("baseline0", ""))
    if baseline0 is not None:
        update_data["baseline0"] = baseline0

    merged_status = normalize_status(row.get("Merged Status", ""))
    if merged_status is not None:
        update_data["merged_status"] = merged_status

    layout = normalize_layout(row.get("layout", ""))
    if layout is not None:
        update_data["layout"] = layout

    left_fusion = normalize_float(row.get("left_fusion", ""))
    if left_fusion is not None:
        update_data["left_fusion"] = left_fusion

    right_fusion = normalize_float(row.get("right_fusion", ""))
    if right_fusion is not None:
        update_data["right_fusion"] = right_fusion

    return update_data


def diff_update_data(
    existing: Dict[str, Any], update_data: Dict[str, Any]
) -> Dict[str, Any]:
    changed: Dict[str, Any] = {}
    for key, value in update_data.items():
        if key == "updated_at":
            continue
        if existing.get(key) != value:
            changed[key] = value
    if changed:
        changed["updated_at"] = update_data["updated_at"]
    return changed


def main() -> int:
    args = parse_args()
    mongo_url = args.mongo_url
    db_name = resolve_db_name(mongo_url)
    client = MongoClient(mongo_url)
    db = client[db_name]
    collection = db["data"]

    base_query = build_base_query(args)
    stats = {
        "rows": 0,
        "matched": 0,
        "not_found": 0,
        "no_changes": 0,
        "updated": 0,
    }
    samples: list[Dict[str, Any]] = []

    with open(args.csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            stats["rows"] += 1
            if args.limit and stats["rows"] > args.limit:
                break

            session_path = (row.get("session_path") or "").strip()
            if not session_path:
                stats["not_found"] += 1
                continue

            db_session_path = normalize_session_path(session_path)
            found = collection.find_one({**base_query, "session_path": db_session_path})
            if not found:
                stats["not_found"] += 1
                if len(samples) < 5:
                    samples.append(
                        {
                            "type": "not_found",
                            "csv_session_path": session_path,
                            "db_session_path": db_session_path,
                        }
                    )
                continue

            stats["matched"] += 1
            update_data = build_update_data(row)
            changed_data = diff_update_data(found, update_data)
            if not changed_data:
                stats["no_changes"] += 1
                continue

            if len(samples) < 5:
                samples.append(
                    {
                        "type": "update_preview",
                        "csv_session_path": session_path,
                        "db_session_path": db_session_path,
                        "changes": {
                            key: changed_data[key]
                            for key in changed_data
                            if key != "updated_at"
                        },
                    }
                )

            if not args.dry_run:
                result = collection.update_one(
                    {"_id": found["_id"]}, {"$set": changed_data}
                )
                stats["updated"] += result.modified_count

    if args.dry_run:
        print("dry-run 模式，不执行更新。")

    print("导入完成，统计如下：")
    for key, value in stats.items():
        print(f"{key}: {value}")

    if samples:
        print("\n样例预览（最多 5 条）：")
        for item in samples:
            print(item)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
