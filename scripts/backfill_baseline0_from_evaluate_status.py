#!/usr/bin/env python3
import argparse
import os
from typing import Any, Dict
from urllib.parse import urlparse

from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "回填 baseline0：仅处理 baseline0 缺失且 baseline1 也缺失的数据，"
            "使用当前 evaluate_status 作为 baseline0"
        )
    )
    parser.add_argument(
        "--mongo-url",
        default=None,
        help="MongoDB 连接串；默认读取项目 .env 中的 mongo_url",
    )
    parser.add_argument(
        "--tenant-id",
        default=None,
        help="可选，仅回填指定租户的数据",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="批量写入大小，默认 1000",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="可选，最多处理多少条，便于先小范围验证",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅统计和预览，不执行更新",
    )
    return parser.parse_args()


def resolve_db_name(mongo_url: str) -> str:
    parsed = urlparse(mongo_url)
    db_name = parsed.path.lstrip("/")
    if not db_name:
        raise ValueError("mongo_url 未包含数据库名，请显式传入带库名的连接串")
    return db_name


def build_query(args: argparse.Namespace) -> Dict[str, Any]:
    query: Dict[str, Any] = {
        "$and": [
            {
                "$or": [
                    {"baseline0": {"$exists": False}},
                    {"baseline0": None},
                    {"baseline0": ""},
                ]
            },
            {
                "$or": [
                    {"baseline1": {"$exists": False}},
                    {"baseline1": None},
                    {"baseline1": ""},
                ]
            },
            {"evaluate_status": {"$exists": True, "$nin": [None, ""]}},
            {"status": {"$ne": "DELETE"}},
        ]
    }
    if args.tenant_id:
        query["tenant_id"] = ObjectId(args.tenant_id)
    return query


def preview_docs(collection, query: Dict[str, Any]) -> list[Dict[str, Any]]:
    return list(
        collection.find(
            query,
            {
                "_id": 1,
                "tenant_id": 1,
                "out_task_id": 1,
                "task_type": 1,
                "session_path": 1,
                "evaluate_status": 1,
                "baseline0": 1,
                "baseline1": 1,
            },
        ).limit(5)
    )


def main() -> int:
    load_dotenv()
    args = parse_args()
    mongo_url = args.mongo_url or os.environ.get(
        "mongo_url", "mongodb://mongo:27017/lumos_fastumi_manager"
    )
    db_name = resolve_db_name(mongo_url)

    client = MongoClient(mongo_url)
    db = client[db_name]
    collection = db["data"]

    query = build_query(args)
    total = collection.count_documents(query)

    print("回填条件：baseline0 缺失，baseline1 也缺失，且 evaluate_status 有值")
    if args.tenant_id:
        print(f"tenant_id: {args.tenant_id}")
    print(f"匹配数量: {total}")

    samples = preview_docs(collection, query)
    if samples:
        print("样例预览（最多 5 条）:")
        for doc in samples:
            print(
                {
                    "_id": str(doc.get("_id")),
                    "tenant_id": str(doc.get("tenant_id"))
                    if doc.get("tenant_id")
                    else None,
                    "out_task_id": doc.get("out_task_id"),
                    "task_type": doc.get("task_type"),
                    "evaluate_status": doc.get("evaluate_status"),
                    "baseline0": doc.get("baseline0"),
                    "baseline1": doc.get("baseline1"),
                    "session_path": doc.get("session_path"),
                }
            )
    else:
        print("没有匹配数据，无需处理。")
        return 0

    if args.dry_run:
        print("dry-run 模式，不执行更新。")
        return 0

    cursor = collection.find(query, {"_id": 1, "evaluate_status": 1}).sort("_id", 1)
    if args.limit is not None and args.limit > 0:
        cursor = cursor.limit(args.limit)

    updated = 0
    batch: list[UpdateOne] = []
    for doc in cursor:
        batch.append(
            UpdateOne(
                {"_id": doc["_id"]},
                {"$set": {"baseline0": doc["evaluate_status"]}},
            )
        )
        if len(batch) >= args.batch_size:
            result = collection.bulk_write(batch, ordered=False)
            updated += result.modified_count
            batch.clear()

    if batch:
        result = collection.bulk_write(batch, ordered=False)
        updated += result.modified_count

    print(f"回填完成，更新数量: {updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
