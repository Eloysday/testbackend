"""
数据迁移脚本：将 urdf_offset_config 独立集合的 URDF 偏移数据
迁移为 DeviceModel.urdf 内嵌 JSON 字段。

迁移逻辑：
  1. 遍历所有 status=NORMAL 的 DeviceModel
  2. 从 accessory_ids 中找到第一个 gripper 类型配件作为 key
  3. 查询该型号在 urdf_offset_config 中的所有记录
  4. 按 robot_type 聚合并转换为 {x, y, z} 结构
  5. 写入 DeviceModel.urdf 字段

使用方式：
  python scripts/migrate_urdf_to_embedded.py

安全特性：
  - 仅处理有 URDF 数据的型号
  - 迁移前打印预览，需确认后执行
  - 支持 --dry-run 仅预览不写入
"""

import asyncio
import sys
from motor.motor_asyncio import AsyncIOMotorClient

# 从环境变量读取 MONGO_URL，或使用默认值
import os
MONGO_URL = os.getenv("MONGO_URL", "mongodb://mongo:27017")
DB_NAME = os.getenv("MONGO_DB", "lumos_fastumi_manager")


async def get_gripper_key(db, accessory_ids: list) -> str:
    """从配件 ID 列表中找到第一个夹爪配件，返回其 _id 字符串作为 URDF key"""
    if not accessory_ids:
        return "default"
    from bson import ObjectId
    for aid in accessory_ids:
        acc = await db.accessory.find_one(
            {"_id": ObjectId(aid) if isinstance(aid, str) else aid, "status": "NORMAL"}
        )
        if acc and acc.get("accessory_type") == "gripper":
            return str(acc["_id"])
    return "default"


async def migrate(dry_run: bool = False):
    client = AsyncIOMotorClient(MONGO_URL, uuidRepresentation="standard")
    db = client[DB_NAME]

    # 1. 查询所有 NORMAL 状态的设备型号
    models_cursor = db.device_model.find({"status": "NORMAL"})
    models = await models_cursor.to_list(length=None)
    print(f"找到 {len(models)} 个活跃设备型号")

    # 2. 统计 urdf_offset_config 中有数据的型号
    pipeline = [
        {"$group": {"_id": "$model_name", "count": {"$sum": 1}}}
    ]
    offset_counts = {
        doc["_id"]: doc["count"]
        for doc in await db.urdf_offset_config.aggregate(pipeline).to_list(length=None)
    }
    print(f"urdf_offset_config 涉及 {len(offset_counts)} 个型号")

    # 3. 构建迁移映射
    migrations = []  # [(model_name, urdf_dict, gripper_key)]
    skipped = []

    for model in models:
        model_name = model["model_name"]
        if model_name not in offset_counts:
            continue

        # 查询该型号的所有 URDF 配置
        offset_records = await db.urdf_offset_config.find(
            {"model_name": model_name}
        ).to_list(length=None)

        if not offset_records:
            continue

        # 找到夹爪 key
        accessory_ids = model.get("accessory_ids", [])
        gripper_key = await get_gripper_key(db, accessory_ids)

        # 按 robot_type 聚合: {robot_type: {axis_lower: offset_value}}
        urdf_dict = {}
        for rec in offset_records:
            robot = rec["robot_type"]
            axis = rec.get("axis", "").lower()
            value = rec.get("offset_value", 0.0)
            if robot not in urdf_dict:
                urdf_dict[robot] = {}
            urdf_dict[robot][axis] = value

        # 包装为顶层 gripper key
        final_urdf = {gripper_key: urdf_dict}

        migrations.append((model, final_urdf, gripper_key))

    # 4. 预览
    print(f"\n{'='*60}")
    print(f"将迁移 {len(migrations)} 个型号的 URDF 数据：")
    print(f"{'='*60}")

    for model, urdf, gk in migrations:
        model_name = model["model_name"]
        robot_count = len(list(urdf.values())[0]) if urdf else 0
        print(f"  {model_name:30s} → gripper_key={gk[:20]}...  robot_types={robot_count}")

    if not migrations:
        print("没有需要迁移的数据。")
        client.close()
        return

    if dry_run:
        print(f"\n[dry-run] 预览完成，未实际写入。")
        client.close()
        return

    # 5. 确认
    answer = input(f"\n确认写入 {len(migrations)} 条？输入 yes 继续: ")
    if answer.strip().lower() != "yes":
        print("已取消。")
        client.close()
        return

    # 6. 执行迁移
    success = 0
    fail = 0
    for model, urdf, gk in migrations:
        try:
            await db.device_model.update_one(
                {"_id": model["_id"]},
                {"$set": {"urdf": urdf}}
            )
            success += 1
        except Exception as e:
            print(f"  [FAIL] {model['model_name']}: {e}")
            fail += 1

    print(f"\n迁移完成: 成功 {success}, 失败 {fail}")

    # 7. 提示清理
    remaining = await db.urdf_offset_config.count_documents({})
    print(f"\nurdf_offset_config 集合仍有 {remaining} 条记录。")
    print("确认迁移无误后，可手动执行: db.urdf_offset_config.drop()")

    client.close()


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    asyncio.run(migrate(dry_run=dry_run))
