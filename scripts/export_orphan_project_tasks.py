import os
import csv
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
OUT_CSV = os.environ.get("OUT_CSV", "orphan_project_tasks.csv")
LIMIT = int(os.environ.get("LIMIT", "0"))


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))
    orphan_query = {"project_id": {"$ne": None, "$nin": list(project_ids)}}

    cursor = db.task.find(
        orphan_query,
        {
            "_id": 1,
            "project_id": 1,
            "out_task_id": 1,
            "name": 1,
            "tenant_id": 1,
            "created_at": 1,
        },
    )
    if LIMIT > 0:
        cursor = cursor.limit(LIMIT)

    with open(OUT_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "_id",
                "project_id",
                "out_task_id",
                "name",
                "tenant_id",
                "created_at",
            ]
        )
        for d in cursor:
            writer.writerow(
                [
                    d.get("_id"),
                    d.get("project_id"),
                    d.get("out_task_id"),
                    d.get("name"),
                    d.get("tenant_id"),
                    d.get("created_at"),
                ]
            )

    print(f"Exported orphan tasks to {OUT_CSV}")
    client.close()


if __name__ == "__main__":
    main()
