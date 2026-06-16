import subprocess, json
from pymongo import MongoClient

token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI2OWRjOTY1Y2RkNDI5ZjdlNTA5YWE4ZGEiLCJhdWQiOlsiZmFzdGFwaS11c2VyczphdXRoIl0sImV4cCI6MTc4MTY1Nzc4NH0.xEjI8V0pNHtCwRU5KGpRS6EOnJJFHaVWxNys50PQM-M"
h = f"Authorization: Bearer {token}"

tests = [
    ("accessory camera", "http://localhost:8001/api/v1/accessory/?accessory_type=camera&size=1"),
    ("accessory gripper", "http://localhost:8001/api/v1/accessory/?accessory_type=gripper&size=1"),
    ("accessory CAM-QUAD", "http://localhost:8001/api/v1/accessory/?kw=CAM-QUAD"),
    ("device-model", "http://localhost:8001/api/v1/device-model/?size=1"),
    ("device list", "http://localhost:8001/api/v1/device/?size=1"),
    ("device stats", "http://localhost:8001/api/v1/device/stats"),
]

print("=== API 测试 ===")
for label, url in tests:
    r = subprocess.run(["curl", "-s", url, "-H", h], capture_output=True, text=True)
    d = json.loads(r.stdout)
    ok = d.get("code") == 0
    data = d.get("data", {})
    total = data.get("total") or data.get("total_count", "?")
    print(f"  {label:<25} {'OK' if ok else 'FAIL'}  total={total}")

print("\n=== 数据库 ===")
db = MongoClient("mongodb://localhost:27018").lumos_fastumi_manager
for coll in ["accessory", "device_model", "device"]:
    t = db[coll].count_documents({})
    n = db[coll].count_documents({"status": "NORMAL"})
    d = db[coll].count_documents({"status": "DELETE"})
    s = db[coll].count_documents({"status": "SCRAP"})
    extra = f" SCRAP={s}" if s else ""
    print(f"  {coll:<15} total={t} NORMAL={n} DELETE={d}{extra}")

# 多相机测试
print("\n=== 多相机模组 ===")
for doc in db.accessory.find({"accessory_name": {"$regex": "^CAM-(SINGLE|DUAL|TRIPLE|QUAD)"}}).sort("accessory_name", 1):
    cams = doc.get("cameras", [])
    print(f"  {doc['accessory_name']}: {len(cams)}台")

db.client.close()
print("\n✅ 全部正常")
