import os
from pymongo import MongoClient, UpdateOne

MONGO_URL = os.environ.get(
    "MONGO_URL", "mongodb://localhost:27017/lumos_fastumi_manager"
)
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "500"))
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))
    orphan_query = {"project_id": {"$ne": None, "$nin": list(project_ids)}}

    total_orphans = db.task.count_documents(orphan_query)
    print(f"Orphan tasks: {total_orphans}")

    updated = 0
    missing_project = 0
    bulk = []

    cursor = db.task.find(orphan_query, {"_id": 1, "project_id": 1, "out_task_id": 1})
    for doc in cursor:
        # 如果项目不存在，直接清空 project_id 或者等待手工修复
        # 这里选择清空 project_id（可改成别的策略）
        new_project_id = None

        if new_project_id is None:
            missing_project += 1
            # 这里不自动修复，因为没有可靠映射
            continue

        bulk.append(
            UpdateOne({"_id": doc["_id"]}, {"$set": {"project_id": new_project_id}})
        )
        updated += 1

        if len(bulk) >= BATCH_SIZE:
            if not DRY_RUN:
                db.task.bulk_write(bulk, ordered=False)
            bulk = []

    if bulk and not DRY_RUN:
        db.task.bulk_write(bulk, ordered=False)

    print(f"Updated tasks: {updated}")
    print(f"Tasks missing valid project_id (no fix applied): {missing_project}")
    if DRY_RUN:
        print("DRY_RUN=1 (no changes written)")

    client.close()


if __name__ == "__main__":
    main()
