import os
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))
    orphan_ids = db.task.distinct(
        "project_id",
        {"project_id": {"$ne": None, "$nin": list(project_ids)}},
    )

    print("Orphan project_ids in task:")
    for pid in orphan_ids:
        print(pid)

    client.close()


if __name__ == "__main__":
    main()
