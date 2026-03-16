import os
import pandas as pd
from pymongo import MongoClient
from bson import ObjectId

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
MAPPING_XLSX = os.environ.get("MAPPING_XLSX", "mapping.xlsx")
TENANT_ID = os.environ.get("TENANT_ID")  # optional
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"


def main():
    if not MAPPING_XLSX:
        raise SystemExit("Missing MAPPING_XLSX env var")

    df = pd.read_excel(MAPPING_XLSX, dtype=str).fillna("")
    if "out_task_id" not in df.columns or "project_id" not in df.columns:
        raise SystemExit("Excel must contain columns: out_task_id, project_id")

    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    updated = 0
    for _, row in df.iterrows():
        out_task_id = str(row.get("out_task_id", "")).strip()
        project_id = str(row.get("project_id", "")).strip()
        if not out_task_id or not project_id:
            continue

        query = {"out_task_id": out_task_id}
        if TENANT_ID:
            query["tenant_id"] = ObjectId(TENANT_ID)

        update = {"$set": {"project_id": ObjectId(project_id)}}
        if DRY_RUN:
            matched = db.task.count_documents(query)
            if matched:
                updated += matched
        else:
            res = db.task.update_many(query, update)
            updated += res.modified_count

    print(f"Tasks updated: {updated}")
    if DRY_RUN:
        print("DRY_RUN=1 (no changes written)")

    client.close()


if __name__ == "__main__":
    main()
