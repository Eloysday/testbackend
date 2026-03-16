import os
import pandas as pd
from pymongo import MongoClient
from bson import ObjectId

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
MAPPING_XLSX = os.environ.get("MAPPING_XLSX", "mapping.xlsx")
TENANT_ID = os.environ.get("TENANT_ID")  # optional
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"

PMAP = {
    "中国电信": "6982f6f4a214d3b693787231",
    "百万数据": "69ad24ddd9684be5177a84d1",
    "模型-张泽豪": "69ae7386d9684be5177a99e8",
    "百万数据(非平动)": "69b2af5ec2f2d5d528879bf9",
    # "Lumos数采库": "69b7cf08938d448a416b5102"
    "Lumos数采库": "69b7d66495a80313a7033baa",
}


def main():
    if not MAPPING_XLSX:
        raise SystemExit("Missing MAPPING_XLSX env var")

    df = pd.read_excel(MAPPING_XLSX, dtype=str).fillna("")
    if "task_id" not in df.columns or "数据归属" not in df.columns:
        raise SystemExit("Excel must contain columns: out_task_id, project_id")

    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    updated = 0
    for _, row in df.iterrows():
        out_task_id = str(row.get("task_id", "")).strip()
        project_name = str(row.get("数据归属", "")).strip()
        if project_name:
            project_id = PMAP.get(project_name)
        if not out_task_id or not project_id:
            print(f"project_id 不存在, {project_name}")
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
