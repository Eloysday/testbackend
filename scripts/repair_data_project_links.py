import os
from typing import Optional
from datetime import datetime

from bson import ObjectId
from pymongo import MongoClient, UpdateOne

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "1000"))
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"
TENANT_ID = "69b001bb14ab30eb5f9dc29d"


def flush_bulk(collection, bulk, dry_run: bool) -> None:
    if bulk and not dry_run:
        collection.bulk_write(bulk, ordered=False)
    bulk.clear()


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    tenant_filter = {}
    tenant_obj_id: Optional[ObjectId] = None
    if TENANT_ID:
        tenant_obj_id = ObjectId(TENANT_ID)
        tenant_filter["tenant_id"] = tenant_obj_id

    project_status_cache = {}
    task_cache = {}

    def get_project_status(project_id):
        if not project_id:
            return None
        if project_id not in project_status_cache:
            project_doc = db.project.find_one(
                {"_id": project_id},
                {"_id": 1, "status": 1},
            )
            project_status_cache[project_id] = (
                project_doc.get("status") if project_doc else None
            )
        return project_status_cache[project_id]

    def get_task_for_doc(doc):
        task_id = doc.get("task_id")
        out_task_id = doc.get("out_task_id")
        tenant_id = doc.get("tenant_id")

        if task_id:
            cache_key = ("task_id", task_id)
            if cache_key not in task_cache:
                task_cache[cache_key] = db.task.find_one(
                    {"_id": task_id},
                    {"_id": 1, "project_id": 1, "out_task_id": 1, "tenant_id": 1},
                )
            if task_cache[cache_key]:
                return task_cache[cache_key]

        if out_task_id and tenant_id:
            cache_key = ("out_task_id", tenant_id, out_task_id)
            if cache_key not in task_cache:
                task_cache[cache_key] = db.task.find_one(
                    {"out_task_id": out_task_id, "tenant_id": tenant_id},
                    {"_id": 1, "project_id": 1, "out_task_id": 1, "tenant_id": 1},
                )
            return task_cache[cache_key]

        return None

    def mark_data_delete(doc_id):
        return UpdateOne(
            {"_id": doc_id},
            {"$set": {"status": "DELETE", "updated_at": datetime.utcnow()}},
        )

    # 1. restore deleted projects that are still referenced by task/data
    referenced_project_ids = set()
    for doc in db.task.find(
        {**tenant_filter, "project_id": {"$ne": None}},
        {"project_id": 1},
    ):
        if doc.get("project_id"):
            referenced_project_ids.add(doc["project_id"])
    for doc in db.data.find(
        {**tenant_filter, "status": {"$ne": "DELETE"}, "project_id": {"$ne": None}},
        {"project_id": 1},
    ):
        if doc.get("project_id"):
            referenced_project_ids.add(doc["project_id"])

    restore_bulk = []
    restored_projects = 0
    for project_id in referenced_project_ids:
        if get_project_status(project_id) == "DELETE":
            restore_bulk.append(
                UpdateOne(
                    {"_id": project_id},
                    {"$set": {"status": "NORMAL", "updated_at": datetime.utcnow()}},
                )
            )
            project_status_cache[project_id] = "NORMAL"
            restored_projects += 1
            if len(restore_bulk) >= BATCH_SIZE:
                flush_bulk(db.project, restore_bulk, DRY_RUN)
    flush_bulk(db.project, restore_bulk, DRY_RUN)

    # 2. fill missing data.project_id from task.project_id
    missing_query = {
        **tenant_filter,
        "status": {"$ne": "DELETE"},
        "project_id": None,
    }
    missing_total = db.data.count_documents(missing_query)
    missing_updated = 0
    missing_deleted = 0
    missing_bulk = []

    for doc in db.data.find(
        missing_query,
        {"_id": 1, "task_id": 1, "out_task_id": 1, "tenant_id": 1, "project_id": 1},
    ):
        task = get_task_for_doc(doc)
        if not task or not task.get("project_id"):
            missing_bulk.append(mark_data_delete(doc["_id"]))
            missing_deleted += 1
            if len(missing_bulk) >= BATCH_SIZE:
                flush_bulk(db.data, missing_bulk, DRY_RUN)
            continue

        task_project_id = task["project_id"]
        project_status = get_project_status(task_project_id)
        if project_status is None:
            missing_bulk.append(mark_data_delete(doc["_id"]))
            missing_deleted += 1
            if len(missing_bulk) >= BATCH_SIZE:
                flush_bulk(db.data, missing_bulk, DRY_RUN)
            continue

        missing_bulk.append(
            UpdateOne(
                {"_id": doc["_id"]},
                {"$set": {"project_id": task_project_id}},
            )
        )
        missing_updated += 1
        if len(missing_bulk) >= BATCH_SIZE:
            flush_bulk(db.data, missing_bulk, DRY_RUN)
    flush_bulk(db.data, missing_bulk, DRY_RUN)

    # 3. repair data linked to nonexistent/deleted project using task.project_id
    existing_project_ids = set(db.project.distinct("_id"))
    invalid_query = {
        **tenant_filter,
        "status": {"$ne": "DELETE"},
        "project_id": {"$ne": None},
    }
    invalid_total = 0
    invalid_updated = 0
    invalid_deleted = 0
    invalid_bulk = []

    cursor = db.data.find(
        invalid_query,
        {"_id": 1, "task_id": 1, "out_task_id": 1, "tenant_id": 1, "project_id": 1},
    )
    for doc in cursor:
        current_project_id = doc.get("project_id")
        current_status = get_project_status(current_project_id)
        if current_project_id in existing_project_ids and current_status != "DELETE":
            continue

        invalid_total += 1
        task = get_task_for_doc(doc)
        if not task or not task.get("project_id"):
            invalid_bulk.append(mark_data_delete(doc["_id"]))
            invalid_deleted += 1
            if len(invalid_bulk) >= BATCH_SIZE:
                flush_bulk(db.data, invalid_bulk, DRY_RUN)
            continue

        task_project_id = task["project_id"]
        project_status = get_project_status(task_project_id)
        if project_status is None:
            invalid_bulk.append(mark_data_delete(doc["_id"]))
            invalid_deleted += 1
            if len(invalid_bulk) >= BATCH_SIZE:
                flush_bulk(db.data, invalid_bulk, DRY_RUN)
            continue

        if task_project_id == current_project_id:
            if project_status == "DELETE":
                invalid_bulk.append(mark_data_delete(doc["_id"]))
                invalid_deleted += 1
                if len(invalid_bulk) >= BATCH_SIZE:
                    flush_bulk(db.data, invalid_bulk, DRY_RUN)
            continue

        invalid_bulk.append(
            UpdateOne(
                {"_id": doc["_id"]},
                {"$set": {"project_id": task_project_id}},
            )
        )
        invalid_updated += 1
        if len(invalid_bulk) >= BATCH_SIZE:
            flush_bulk(db.data, invalid_bulk, DRY_RUN)
    flush_bulk(db.data, invalid_bulk, DRY_RUN)

    print(f"Tenant filter: {TENANT_ID or 'ALL'}")
    print(f"Restored deleted projects: {restored_projects}")
    print(f"Missing project_id docs: {missing_total}")
    print(f"Missing project_id repaired: {missing_updated}")
    print(f"Missing project_id marked DELETE: {missing_deleted}")
    print(f"Invalid/deleted project link docs: {invalid_total}")
    print(f"Invalid/deleted project link repaired: {invalid_updated}")
    print(f"Invalid/deleted project link marked DELETE: {invalid_deleted}")
    if DRY_RUN:
        print("DRY_RUN=1 (no changes written)")

    client.close()


if __name__ == "__main__":
    main()
