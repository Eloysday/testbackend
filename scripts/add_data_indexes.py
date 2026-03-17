import os
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]
    col = db.data

    indexes = [
        ("idx_tenant_created_at", [("tenant_id", 1), ("created_at", -1)]),
        ("idx_out_task_tenant", [("out_task_id", 1), ("tenant_id", 1)]),
        ("idx_task_tenant", [("task_id", 1), ("tenant_id", 1)]),
        ("idx_subtask_tenant", [("sub_task_id", 1), ("tenant_id", 1)]),
        ("idx_eval_created_at", [("evaluate_status", 1), ("created_at", -1)]),
        ("idx_urdf_acone_created_at", [("urdf_acone", 1), ("created_at", -1)]),
    ]

    existing = list(col.list_indexes())
    existing_keys = {tuple(idx["key"].items()): idx["name"] for idx in existing}

    print("Creating indexes on data collection...")
    for name, keys in indexes:
        key_tuple = tuple(keys)
        if key_tuple in existing_keys:
            print(f"Skip {name}: already exists as {existing_keys[key_tuple]}")
            continue
        col.create_index(keys, name=name)
        print(f"Created {name}")

    client.close()
    print("Done.")


if __name__ == "__main__":
    main()
