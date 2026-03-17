import os
import re
from bson import ObjectId
from pymongo import MongoClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")
TENANT_ID = os.environ.get("TENANT_ID")  # optional
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"
LIMIT = int(os.environ.get("LIMIT", "0"))  # 0 means no limit


def normalize_session_path(session_path: str) -> str:
    if not session_path:
        return session_path
    if session_path.startswith("all_raw_data"):
        return session_path
    if "/home/lumos/fastumi/DATA/" in session_path:
        session_path = session_path.split("/home/lumos/fastumi/DATA/", 1)[1]
    match = re.search(r"multi_sessions?_(\d{8})", session_path)
    if match:
        datestr = match.group(1)
        return f"all_raw_data/{datestr}/" + session_path
    return session_path


def extract_out_task_id(session_path: str) -> str | None:
    if not session_path:
        return None
    match = re.search(r"task_([A-Za-z0-9]+)_[^/]+", session_path)
    if match:
        return match.group(1)
    match = re.search(r"task_([A-Za-z0-9]+)(?:/|_)", session_path)
    if match:
        return match.group(1)
    return None


def choose_keep_doc(current_doc, existing_doc, candidate_out_task_id: str | None):
    current_out = current_doc.get("out_task_id")
    existing_out = existing_doc.get("out_task_id")
    if not existing_out and candidate_out_task_id:
        return current_doc, existing_doc
    if existing_out and not (current_out or candidate_out_task_id):
        return existing_doc, current_doc
    # Tie-breaker: keep smaller ObjectId (older)
    if current_doc["_id"] < existing_doc["_id"]:
        return current_doc, existing_doc
    return existing_doc, current_doc


def main():
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]

    query = {
        "$or": [
            {"out_task_id": {"$exists": False}},
            {"out_task_id": None},
            {"out_task_id": ""},
        ]
    }
    if TENANT_ID:
        query["tenant_id"] = ObjectId(TENANT_ID)

    cursor = db.data.find(query, {"session_path": 1, "out_task_id": 1, "created_at": 1})
    if LIMIT > 0:
        cursor = cursor.limit(LIMIT)

    scanned = 0
    updated = 0
    deleted = 0
    skipped = 0
    updated_out_task_id = 0
    updated_session_path = 0
    deduped = 0

    for doc in cursor:
        scanned += 1
        session_path = doc.get("session_path", "")
        new_session_path = normalize_session_path(session_path)
        candidate_out_task_id = doc.get("out_task_id") or extract_out_task_id(
            new_session_path
        )

        if not candidate_out_task_id and new_session_path == session_path:
            skipped += 1
            continue

        dup_doc = None
        if new_session_path:
            dup_doc = db.data.find_one(
                {"session_path": new_session_path, "_id": {"$ne": doc["_id"]}},
                {"out_task_id": 1, "created_at": 1, "session_path": 1},
            )

        if dup_doc:
            keep_doc, drop_doc = choose_keep_doc(doc, dup_doc, candidate_out_task_id)
            keep_update = {}
            keep_before_out = keep_doc.get("out_task_id")
            keep_before_path = keep_doc.get("session_path")
            if keep_doc["_id"] == doc["_id"]:
                if new_session_path and new_session_path != session_path:
                    keep_update["session_path"] = new_session_path
                if candidate_out_task_id and not doc.get("out_task_id"):
                    keep_update["out_task_id"] = candidate_out_task_id
            else:
                if new_session_path and new_session_path != dup_doc.get("session_path"):
                    keep_update["session_path"] = new_session_path
                if candidate_out_task_id and not dup_doc.get("out_task_id"):
                    keep_update["out_task_id"] = candidate_out_task_id

            if DRY_RUN:
                if keep_update:
                    after_out = keep_update.get("out_task_id", keep_before_out)
                    after_path = keep_update.get("session_path", keep_before_path)
                    print(
                        f"[DRY_RUN][DEDUP KEEP] out_task_id: {keep_before_out} -> {after_out} | "
                        f"session_path: {keep_before_path} -> {after_path}"
                    )
                deduped += 1
                deleted += 1
                if "out_task_id" in keep_update:
                    updated_out_task_id += 1
                if "session_path" in keep_update:
                    updated_session_path += 1
            else:
                if keep_update:
                    after_out = keep_update.get("out_task_id", keep_before_out)
                    after_path = keep_update.get("session_path", keep_before_path)
                    db.data.update_one({"_id": keep_doc["_id"]}, {"$set": keep_update})
                    print(
                        f"[DEDUP KEEP] out_task_id: {keep_before_out} -> {after_out} | "
                        f"session_path: {keep_before_path} -> {after_path}"
                    )
                    updated += 1
                    if "out_task_id" in keep_update:
                        updated_out_task_id += 1
                    if "session_path" in keep_update:
                        updated_session_path += 1
                db.data.delete_one({"_id": drop_doc["_id"]})
                deleted += 1
                deduped += 1
            continue

        update = {}
        if new_session_path and new_session_path != session_path:
            update["session_path"] = new_session_path
        if candidate_out_task_id and not doc.get("out_task_id"):
            update["out_task_id"] = candidate_out_task_id

        if not update:
            skipped += 1
            continue

        if DRY_RUN:
            before_out = doc.get("out_task_id")
            before_path = session_path
            after_out = update.get("out_task_id", before_out)
            after_path = update.get("session_path", before_path)
            print(
                f"[DRY_RUN] out_task_id: {before_out} -> {after_out} | "
                f"session_path: {before_path} -> {after_path}"
            )
            updated += 1
            if "out_task_id" in update:
                updated_out_task_id += 1
            if "session_path" in update:
                updated_session_path += 1
        else:
            before_out = doc.get("out_task_id")
            before_path = session_path
            after_out = update.get("out_task_id", before_out)
            after_path = update.get("session_path", before_path)
            db.data.update_one({"_id": doc["_id"]}, {"$set": update})
            print(
                f"[UPDATED] out_task_id: {before_out} -> {after_out} | "
                f"session_path: {before_path} -> {after_path}"
            )
            updated += 1
            if "out_task_id" in update:
                updated_out_task_id += 1
            if "session_path" in update:
                updated_session_path += 1

    print(f"Scanned: {scanned}")
    print(f"Updated: {updated}")
    print(f"Updated out_task_id: {updated_out_task_id}")
    print(f"Updated session_path: {updated_session_path}")
    print(f"Deduped (deleted duplicates): {deduped}")
    print(f"Deleted: {deleted}")
    print(f"Skipped: {skipped}")
    if DRY_RUN:
        print("DRY_RUN=1 (no changes written)")

    client.close()


if __name__ == "__main__":
    main()
