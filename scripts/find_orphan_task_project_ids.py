import os
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
LIMIT = int(os.environ.get("LIMIT", "50"))


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))
    orphan_query = {"project_id": {"$ne": None, "$nin": list(project_ids)}}

    total = db.task.count_documents(orphan_query)
    print(f"Orphan tasks (project_id not in project): {total}")

    cursor = db.task.find(
        orphan_query,
        {"_id": 1, "project_id": 1, "out_task_id": 1, "name": 1, "tenant_id": 1},
    )
    if LIMIT > 0:
        cursor = cursor.limit(LIMIT)

    print("\nSample rows:")
    for doc in cursor:
        print(
            f"task_id={doc.get('_id')}  project_id={doc.get('project_id')}  "
            f"out_task_id={doc.get('out_task_id')}  name={doc.get('name')}  "
            f"tenant_id={doc.get('tenant_id')}"
        )

    client.close()


if __name__ == "__main__":
    main()
