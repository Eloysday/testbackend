import os
from pymongo import MongoClient, UpdateOne

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "1000"))
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))

    orphan_query = {
        "project_id": {"$ne": None, "$nin": list(project_ids)},
    }

    total_orphans = db.data.count_documents(orphan_query)
    print(f"Orphan data docs: {total_orphans}")

    updated = 0
    missing_task = 0
    no_project = 0
    bulk = []
    sample_missing = []

    cursor = db.data.find(
        orphan_query,
        {
            "_id": 1,
            "task_id": 1,
            "out_task_id": 1,
            "tenant_id": 1,
            "project_id": 1,
        },
    )

    for doc in cursor:
        task = None
        if doc.get("task_id"):
            task = db.task.find_one({"_id": doc["task_id"]})
        elif doc.get("out_task_id"):
            task = db.task.find_one(
                {
                    "out_task_id": doc["out_task_id"],
                    "tenant_id": doc.get("tenant_id"),
                }
            )

        if not task:
            missing_task += 1
            if len(sample_missing) < 10:
                sample_missing.append(str(doc.get("_id")))
            continue

        project_id = task.get("project_id")
        if not project_id:
            no_project += 1
            continue

        if project_id == doc.get("project_id"):
            continue

        bulk.append(
            UpdateOne({"_id": doc["_id"]}, {"$set": {"project_id": project_id}})
        )
        updated += 1

        if len(bulk) >= BATCH_SIZE:
            if not DRY_RUN:
                db.data.bulk_write(bulk, ordered=False)
            bulk = []

    if bulk and not DRY_RUN:
        db.data.bulk_write(bulk, ordered=False)

    print(f"Updated docs: {updated}")
    print(f"Missing task: {missing_task}")
    print(f"Task has no project_id: {no_project}")
    if sample_missing:
        print("Sample missing-task data _id:", ", ".join(sample_missing))

    if DRY_RUN:
        print("DRY_RUN=1 (no changes written)")

    client.close()


if __name__ == "__main__":
    main()
