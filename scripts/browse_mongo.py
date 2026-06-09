"""
MongoDB 数据浏览脚本
用法: python scripts/browse_mongo.py [mongo_url]
默认: mongodb://localhost:27018/lumos_fastumi_manager
"""
import sys
import os
from pymongo import MongoClient

MONGO_URL = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
    "MONGO_URL", "mongodb://localhost:27018/lumos_fastumi_manager"
)

client = MongoClient(MONGO_URL)
db_name = MONGO_URL.rsplit("/", 1)[-1]
db = client[db_name]

while True:
    # ====== 主菜单：选择集合 ======
    collections = sorted(db.list_collection_names())
    print("\n" + "=" * 60)
    print(f"  数据库: {db_name}")
    print("=" * 60)
    print(f"  共 {len(collections)} 个集合:\n")
    for i, col in enumerate(collections, 1):
        count = db[col].count_documents({})
        print(f"  {i:>2}. {col:<35} ({count} docs)")
    print(f"\n  q.  退出")
    print("-" * 60)

    choice = input("  选择集合编号 (1-{}) 或 q: ".format(len(collections))).strip()
    if choice.lower() == "q":
        print("再见!")
        break

    try:
        idx = int(choice) - 1
        col_name = collections[idx]
    except (ValueError, IndexError):
        print("  ❌ 无效选择，请重新输入")
        continue

    # ====== 浏览选定集合 ======
    col = db[col_name]
    total = col.count_documents({})
    page_size = 10
    page = 0
    total_pages = max(1, (total + page_size - 1) // page_size)

    while True:
        skip = page * page_size
        docs = list(col.find().sort("_id", -1).skip(skip).limit(page_size))

        print("\n" + "-" * 60)
        print(f"  集合: {col_name}  |  共 {total} 条  |  第 {page + 1}/{total_pages} 页")
        print("-" * 60)

        if not docs:
            print("  (空)")
        else:
            for doc in docs:
                _id = str(doc["_id"])
                print(f"\n  [{_id[-8:]}] ", end="")
                # 先显示关键识别字段
                fields_shown = set()
                for key in ["accessory_name", "model_name", "device_name",
                            "accessory_type", "type_name", "sn", "robot_type",
                            "username", "email", "name", "title"]:
                    if key in doc:
                        val = doc[key]
                        if isinstance(val, float):
                            val = round(val, 4)
                        print(f"{key}={val}  ", end="")
                        fields_shown.add(key)
                print()

                # 显示其余字段（精简）
                remaining = {k: v for k, v in doc.items()
                            if k not in fields_shown and k != "_id"}
                for k, v in remaining.items():
                    if v is None:
                        continue
                    if isinstance(v, float):
                        v = round(v, 4)
                    elif isinstance(v, str) and len(v) > 60:
                        v = v[:57] + "..."
                    print(f"    {k}: {v}")

        print("\n" + "-" * 60)
        nav = input("  [b]返回  [p]上一页  [n]下一页  [f]首行  [l]末行  [j]跳转页: ").strip().lower()

        if nav == "b":
            break
        elif nav == "n" and page < total_pages - 1:
            page += 1
        elif nav == "p" and page > 0:
            page -= 1
        elif nav == "f":
            page = 0
        elif nav == "l":
            page = total_pages - 1
        elif nav == "j":
            try:
                target = int(input("  跳转到第几页? ").strip())
                if 1 <= target <= total_pages:
                    page = target - 1
                else:
                    print(f"  ❌ 页码范围: 1-{total_pages}")
            except ValueError:
                print("  ❌ 请输入数字")

client.close()
