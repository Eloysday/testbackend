from __future__ import annotations

import os
import sys
from pathlib import Path

from pymongo import MongoClient
from pymongo.operations import IndexModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
INDEX_NAME = "uniq_normal_session_path"


def index_model_to_kwargs(
    index_model: IndexModel,
) -> tuple[list[tuple[str, int]], dict]:
    document = dict(index_model.document)
    keys = document.pop("key")
    return list(keys.items()), document


def main() -> None:
    from app.models.data import MANUAL_INDEXES

    client = MongoClient(MONGO_URL)
    collection = client[DB_NAME].data

    dup_pipeline = [
        {"$match": {"status": "NORMAL"}},
        {"$group": {"_id": "$session_path", "count": {"$sum": 1}}},
        {"$match": {"_id": {"$ne": None}, "count": {"$gt": 1}}},
        {"$sort": {"count": -1, "_id": 1}},
        {"$limit": 20},
    ]
    duplicates = list(collection.aggregate(dup_pipeline, allowDiskUse=True))
    if duplicates:
        print("仍存在 status=NORMAL 的重复 session_path，不能创建部分唯一索引。")
        for item in duplicates:
            print(f"  session_path={item['_id']} count={item['count']}")
        client.close()
        raise SystemExit(1)

    existing_indexes = list(collection.list_indexes())
    for idx in existing_indexes:
        if idx["name"] == INDEX_NAME:
            print(f"索引已存在: {INDEX_NAME}")
            client.close()
            return

    for idx in existing_indexes:
        key = idx.get("key", {})
        if list(key.items()) == [("session_path", 1)] and idx["name"] != INDEX_NAME:
            print(f"删除旧 session_path 索引: {idx['name']}")
            collection.drop_index(idx["name"])

    print(f"创建索引: {INDEX_NAME}")
    index_keys, index_kwargs = index_model_to_kwargs(MANUAL_INDEXES[INDEX_NAME])
    collection.create_index(index_keys, **index_kwargs)
    print("创建完成")
    client.close()


if __name__ == "__main__":
    main()
