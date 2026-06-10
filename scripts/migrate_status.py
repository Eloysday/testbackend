"""
MongoDB 数据迁移: 适配新 status 字段
- accessory / device_model: 添加 status: "NORMAL"
- device: status(旧)→device_status + 添加 status: "NORMAL" + 补 create_time/update_time
"""
import sys
from datetime import datetime, timezone
from pymongo import MongoClient

url = sys.argv[1] if len(sys.argv) > 1 else "mongodb://localhost:27018/lumos_fastumi_manager"
db = MongoClient(url)[url.rsplit("/", 1)[-1]]

now = datetime.now(timezone.utc)

# 1. accessory: 添加 status
r1 = db.accessory.update_many({"status": {"$exists": False}}, {"$set": {"status": "NORMAL"}})
print(f"accessory 补 status: {r1.modified_count} 条")

# 2. device_model: 添加 status
r2 = db.device_model.update_many({"status": {"$exists": False}}, {"$set": {"status": "NORMAL"}})
print(f"device_model 补 status: {r2.modified_count} 条")

# 3. device: status → device_status + 补 status:NORMAL + 补 create_time/update_time
r3 = db.device.update_many(
    {"device_status": {"$exists": False}},
    [
        {"$set": {
            "device_status": "$status",
            "status": "NORMAL",
            "create_time": {"$ifNull": ["$create_time", now]},
            "update_time": {"$ifNull": ["$update_time", now]},
        }}
    ]
)
print(f"device 迁移: {r3.modified_count} 台")

# 验证
print("\n--- 验证 ---")
for coll in ["accessory", "device_model", "device"]:
    sample = db[coll].find_one()
    print(f"{coll}: status={sample.get('status')!r}", end="")
    if coll == "device":
        print(f"  device_status={sample.get('device_status')!r}", end="")
        print(f"  create_time={sample.get('create_time')!r}", end="")
    print()

db.client.close()
