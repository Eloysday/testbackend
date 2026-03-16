import os
from collections import Counter
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))

    data_project_ids = set()
    orphan_counts = Counter()
    orphan_out_task_counts = Counter()

    cursor = db.data.find(
        {"project_id": {"$ne": None}},
        {"project_id": 1, "out_task_id": 1},
    )
    for d in cursor:
        project_id = d.get("project_id")
        if project_id is None:
            continue
        data_project_ids.add(project_id)
        if project_id in project_ids:
            continue
        orphan_counts[project_id] += 1
        out_task_id = d.get("out_task_id")
        if out_task_id:
            orphan_out_task_counts[out_task_id] += 1

    print(f"Total distinct project ids in project collection: {len(project_ids)}")
    print(f"Total distinct project ids in data: {len(data_project_ids)}")
    print(f"Orphan project ids in data: {len(orphan_counts)}")

    print("\nTop orphan project_ids:")
    for pid, cnt in orphan_counts.most_common(50):
        print(f"{pid}\t{cnt}")
    print("\nOrphan out_task_ids:")
    for out_task_id, cnt in orphan_out_task_counts.most_common():
        print(f"{out_task_id}\t{cnt}")

    client.close()


if __name__ == "__main__":
    main()
