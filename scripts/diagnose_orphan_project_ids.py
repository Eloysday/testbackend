import os
from collections import Counter
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    project_ids = set(db.project.distinct("_id"))

    data_project_ids = [
        d["project_id"]
        for d in db.data.find({"project_id": {"$ne": None}}, {"project_id": 1})
    ]

    orphan_ids = [pid for pid in data_project_ids if pid not in project_ids]
    orphan_counts = Counter(orphan_ids)

    print(f"Total distinct project ids in project collection: {len(project_ids)}")
    print(f"Total distinct project ids in data: {len(set(data_project_ids))}")
    print(f"Orphan project ids in data: {len(orphan_counts)}")

    print("\nTop orphan project_ids:")
    for pid, cnt in orphan_counts.most_common(50):
        print(f"{pid}\t{cnt}")

    client.close()


if __name__ == "__main__":
    main()
