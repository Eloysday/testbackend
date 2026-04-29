from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import MongoClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
DRY_RUN = os.environ.get("DRY_RUN", "true").lower() != "false"
LIMIT_GROUPS = int(os.environ.get("LIMIT_GROUPS", "0"))


def has_value(value: Any) -> bool:
    return value not in (None, "", [], {})


def resolve_database_name(client) -> str:
    default_db = client.get_default_database()
    if default_db is not None:
        return default_db.name
    return DB_NAME


def score_doc(doc: dict) -> tuple:
    status = doc.get("status")
    baseline1 = doc.get("baseline1")
    evaluate_status = doc.get("evaluate_status")
    baseline0 = doc.get("baseline0")
    upload_tos = bool(doc.get("upload_tos"))
    collect_at = doc.get("collect_at")
    created_at = doc.get("created_at")

    # 分值越大越优先保留
    # 1. 非 DELETE 优先保留
    # 2. 最终通过优先
    # 3. 有离线结果优先
    # 4. 有即时结果优先
    # 5. 已上传优先
    # 6. 时间新的优先
    return (
        1 if status != "DELETE" else 0,
        1 if baseline1 == "PASS" and evaluate_status == "PASS" else 0,
        1 if has_value(baseline1) else 0,
        1 if has_value(baseline0) else 0,
        1 if upload_tos else 0,
        collect_at or created_at or datetime.min.replace(tzinfo=timezone.utc),
        str(doc.get("_id")),
    )


def main() -> None:
    client = MongoClient(MONGO_URL)
    db_name = resolve_database_name(client)
    collection = client[db_name].data

    pipeline = [
        {
            "$group": {
                "_id": {
                    "tenant_id": "$tenant_id",
                    "session_path": "$session_path",
                },
                "count": {"$sum": 1},
            }
        },
        {
            "$match": {
                "_id.session_path": {"$ne": None},
                "_id.tenant_id": {"$ne": None},
                "count": {"$gt": 1},
            }
        },
        {"$sort": {"count": -1, "_id.tenant_id": 1, "_id.session_path": 1}},
    ]
    if LIMIT_GROUPS > 0:
        pipeline.append({"$limit": LIMIT_GROUPS})

    duplicate_groups = list(collection.aggregate(pipeline, allowDiskUse=True))

    print(f"命中重复 tenant_id + session_path 组数: {len(duplicate_groups)}")
    print(f"DRY_RUN={DRY_RUN}")

    deleted_docs = 0
    handled_groups = 0

    for idx, group in enumerate(duplicate_groups, start=1):
        tenant_id = group["_id"]["tenant_id"]
        session_path = group["_id"]["session_path"]
        docs = list(
            collection.find(
                {"tenant_id": tenant_id, "session_path": session_path},
                {
                    "_id": 1,
                    "tenant_id": 1,
                    "status": 1,
                    "session_path": 1,
                    "baseline0": 1,
                    "baseline1": 1,
                    "evaluate_status": 1,
                    "upload_tos": 1,
                    "collect_at": 1,
                    "created_at": 1,
                },
            )
        )
        if len(docs) <= 1:
            continue

        sorted_docs = sorted(docs, key=score_doc, reverse=True)
        keep_doc = sorted_docs[0]
        delete_docs = sorted_docs[1:]

        print(f"\n[{idx}] tenant_id={tenant_id} session_path={session_path}")
        print(
            f"  KEEP   id={keep_doc['_id']} status={keep_doc.get('status')} "
            f"baseline0={keep_doc.get('baseline0')} baseline1={keep_doc.get('baseline1')} "
            f"evaluate_status={keep_doc.get('evaluate_status')} upload_tos={keep_doc.get('upload_tos')}"
        )
        for doc in delete_docs:
            print(
                f"  DELETE id={doc['_id']} status={doc.get('status')} "
                f"baseline0={doc.get('baseline0')} baseline1={doc.get('baseline1')} "
                f"evaluate_status={doc.get('evaluate_status')} upload_tos={doc.get('upload_tos')}"
            )

        handled_groups += 1
        if DRY_RUN:
            deleted_docs += len(delete_docs)
            continue

        delete_ids = [doc["_id"] for doc in delete_docs]
        if delete_ids:
            result = collection.delete_many({"_id": {"$in": delete_ids}})
            deleted_docs += result.deleted_count

    print("\n处理完成")
    print(f"数据库: {db_name}")
    print(f"处理组数: {handled_groups}")
    print(f"{'将删除' if DRY_RUN else '已删除'}文档数: {deleted_docs}")
    if DRY_RUN:
        print("当前为 DRY_RUN 模式，未实际写库。正式执行请传 DRY_RUN=false")

    client.close()


if __name__ == "__main__":
    main()
