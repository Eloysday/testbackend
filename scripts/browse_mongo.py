"""
MongoDB 数据浏览脚本 - 完整数据显示版
用法: python scripts/browse_mongo.py [mongo_url]
默认: mongodb://localhost:27018/lumos_fastumi_manager
"""
import sys
import os
import json
from datetime import datetime
from pymongo import MongoClient
from bson import ObjectId

# MongoDB 连接配置
MONGO_URL = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
    "MONGO_URL", "mongodb://localhost:27018/lumos_fastumi_manager"
)

# 字段描述映射（参考 model 定义）
FIELD_DESCRIPTIONS = {
    # Device
    "tenant_id": "租户ID",
    "sn": "设备序列号",
    "device_name": "设备名称",
    "model_name": "设备型号名称",
    "camera_sdk_version": "相机SDK版本",
    "pc_software_version": "PC软件版本",
    "status": "状态(NORMAL=使用中, SCRAP=报废, DELETE=已删除)",
    "scrap_reason": "报废原因",
    "remark": "备注",

    # Accessory
    "accessory_name": "配件名称",
    "accessory_type": "配件类型(camera=相机, gripper=夹爪)",
    "res_horizontal": "水平分辨率",
    "res_vertical": "垂直分辨率",
    "frame_rate": "帧率",
    "fov_d": "对角视场角",
    "fov_v": "垂直视场角",
    "fov_h": "水平视场角",
    "gripper_type": "夹爪类型",
    "gripper_length": "夹爪长度",
    "open_min": "最小开合度",
    "open_max": "最大开合度",
    "visual_sample_freq": "视觉采样频率",
    "visual_resolution": "视觉分辨率",
    "visual_precision": "视觉精度",
    "pressure_sample_freq": "压力采样频率",
    "pressure_array_row": "压力阵列行数",
    "pressure_array_col": "压力阵列列数",

    # DeviceModel
    "type_name": "设备类型",
    "accessory_ids": "配件ID列表",
    "ram_spec": "内存规格",
    "cpu_spec": "CPU规格",
    "disk_spec": "存储规格",
    "mainboard_info": "主板信息",
    "urdf_offsets": "URDF偏移配置",

    # User
    "email": "邮箱",
    "nickname": "昵称",
    "phone": "手机号",
    "avatar": "头像",
    "roles": "角色列表",
    "company_id": "归属外包公司ID",
    "tenant_id": "归属组织ID",
    "team_id": "所属小组ID",
    "is_superuser": "是否超管",
    "is_active": "是否激活",
    "is_verified": "是否验证",

    # Tenant
    "name": "组织名称",
    "code": "组织代号",
    "logo": "组织Logo",
    "theme_color": "组织主题色",

    # 通用字段
    "create_time": "创建时间",
    "update_time": "更新时间",
    "created_at": "创建时间",
    "updated_at": "更新时间",
    "_id": "文档ID",
}


def format_value(value, indent=0):
    """格式化值，处理复杂类型"""
    prefix = "  " * indent

    if value is None:
        return "null"
    elif isinstance(value, ObjectId):
        return f"ObjectId({str(value)})"
    elif isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        items = [format_item(v) for v in value]
        return f"[\n{prefix}  " + f",\n{prefix}  ".join(items) + f"\n{prefix}]"
    elif isinstance(value, dict):
        if not value:
            return "{}"
        pairs = []
        for k, v in value.items():
            pairs.append(f"{k}: {format_item(v)}")
        return f"{{\n{prefix}  " + f",\n{prefix}  ".join(pairs) + f"\n{prefix}}}"
    elif isinstance(value, str):
        if len(value) > 100:
            return f'"{value[:97]}..."'
        return f'"{value}"'
    elif isinstance(value, float):
        return f"{value:.4f}"
    else:
        return str(value)


def format_item(value):
    """格式化单个值（用于数组/字典内部）"""
    if value is None:
        return "null"
    elif isinstance(value, ObjectId):
        return f"ObjectId({str(value)[-8:]})"
    elif isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        return "[" + ", ".join(format_item(v) for v in value) + "]"
    elif isinstance(value, dict):
        if not value:
            return "{}"
        return "{" + ", ".join(f"{k}: {format_item(v)}" for k, v in value.items()) + "}"
    elif isinstance(value, str):
        if len(value) > 50:
            return f'"{value[:47]}..."'
        return f'"{value}"'
    elif isinstance(value, float):
        return f"{value:.4f}"
    else:
        return str(value)


def get_field_description(field_name):
    """获取字段描述"""
    return FIELD_DESCRIPTIONS.get(field_name, "")


def display_document(doc, show_all=True):
    """显示单个文档"""
    _id = str(doc.get("_id", ""))[-8:]
    print(f"\n{'='*70}")
    print(f"  文档ID: ...{_id}")
    print(f"{'='*70}")

    if show_all:
        # 显示所有字段
        for key, value in doc.items():
            desc = get_field_description(key)
            desc_str = f"  # {desc}" if desc else ""
            formatted_value = format_value(value)
            print(f"\n  {key}:{desc_str}")
            print(f"  {formatted_value}")
    else:
        # 显示关键字段
        key_fields = ["_id", "sn", "device_name", "model_name", "accessory_name",
                     "email", "nickname", "name", "title", "status"]
        for key in key_fields:
            if key in doc:
                desc = get_field_description(key)
                desc_str = f"  # {desc}" if desc else ""
                formatted_value = format_value(doc[key])
                print(f"\n  {key}:{desc_str}")
                print(f"  {formatted_value}")

        # 显示其余字段
        other_fields = {k: v for k, v in doc.items() if k not in key_fields}
        if other_fields:
            print(f"\n  其他字段 ({len(other_fields)}):")
            for key, value in other_fields.items():
                desc = get_field_description(key)
                desc_str = f"  # {desc}" if desc else ""
                formatted_value = format_item(value)
                print(f"    {key}: {formatted_value}{desc_str}")


def main():
    try:
        client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=5000)
        # 测试连接
        client.server_info()
        print(f"✅ 成功连接到 MongoDB: {MONGO_URL}")
    except Exception as e:
        print(f"❌ 无法连接到 MongoDB: {MONGO_URL}")
        print(f"   错误: {e}")
        print("\n💡 提示:")
        print("   1. 检查 MongoDB 服务是否启动")
        print("   2. 检查连接字符串是否正确")
        print("   3. 尝试: python scripts/browse_mongo.py mongodb://localhost:27017/lumos_fastumi_manager")
        return

    db_name = MONGO_URL.rsplit("/", 1)[-1]
    db = client[db_name]

    while True:
        # ====== 主菜单：选择集合 ======
        collections = sorted(db.list_collection_names())
        print("\n" + "=" * 70)
        print(f"  数据库: {db_name}")
        print("=" * 70)
        print(f"  共 {len(collections)} 个集合:\n")
        for i, col in enumerate(collections, 1):
            count = db[col].count_documents({})
            print(f"  {i:>2}. {col:<35} ({count:>4} docs)")
        print(f"\n  q.  退出")
        print("-" * 70)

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
        page_size = 5  # 减少每页数量，因为显示完整数据
        page = 0
        total_pages = max(1, (total + page_size - 1) // page_size)

        while True:
            skip = page * page_size
            docs = list(col.find().sort("_id", -1).skip(skip).limit(page_size))

            print("\n" + "-" * 70)
            print(f"  集合: {col_name}  |  共 {total} 条  |  第 {page + 1}/{total_pages} 页")
            print("-" * 70)

            if not docs:
                print("  (空)")
            else:
                for doc in docs:
                    display_document(doc, show_all=True)

            print("\n" + "-" * 70)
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


if __name__ == "__main__":
    main()