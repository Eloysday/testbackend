#!/bin/bash

# 配置
CONTAINER_NAME="mongo"  # MongoDB 容器名
DATABASE="lumos_fastumi_manager"  # 数据库名
TENANT_COLLECTION="tenant"  # 租户表名
TARGET_COLLECTIONS=("company" "data" "project" "scene" "sub_task" "task" "user" "workstation")  # 需要添加 tenant_id 的表

echo "=== MongoDB 租户数据迁移脚本 ==="

# 1. 进入容器创建租户数据并获取 ObjectId
echo "创建租户数据..."

TENANT_ID=$(docker compose exec $CONTAINER_NAME mongosh $DATABASE --quiet --eval '
    const result = db.'$TENANT_COLLECTION'.insertOne({
        name: "鹿明数采厂",
        remark: "鹿明苏州数采厂",
        status: "NORMAL",
        created_at: new Date(),
        updated_at: new Date(),
    });
    print(result.insertedId.toString());
')

echo "创建的租户 ID: $TENANT_ID"

if [ -z "$TENANT_ID" ]; then
    echo "错误：未能获取到租户 ID"
    exit 1
fi

# 2. 删除 scene 集合的 code 字段索引
echo "删除 scene 集合的 code 索引..."
DROP_INDEX_RESULT=$(docker compose exec $CONTAINER_NAME mongosh $DATABASE --quiet --eval '
    try {
        db.scene.dropIndex({ "code": 1 });
        db.workstation.dropIndex({ "sn": 1 });
        print("索引删除成功");
    } catch (e) {
        if (e.codeName === "NamespaceNotFound" || e.message.includes("index not found")) {
            print("索引不存在或已删除");
        } else {
            print("删除索引出错: " + e.message);
        }
    }
')
echo "  结果: $DROP_INDEX_RESULT"

# 3. 为每个目标集合添加 tenant_id 字段
echo "开始更新集合..."

for collection in "${TARGET_COLLECTIONS[@]}"; do
    echo "处理集合: $collection"

    # 检查集合是否存在且有数据
    COUNT=$(docker compose -f compose.dev.yaml exec $CONTAINER_NAME mongosh $DATABASE --quiet --eval '
        db.'$collection'.countDocuments({})
    ')

    if [ "$COUNT" -eq "0" ]; then
        echo "  集合为空，跳过"
        continue
    fi

    echo "  找到 $COUNT 条数据，开始添加 tenant_id..."

    # 用户表特殊处理：跳过 is_superuser: true 的用户
    if [ "$collection" == "user" ]; then
        echo "  注意：跳过 is_superuser: true 的超级管理员用户"

        RESULT=$(docker compose -f compose.dev.yaml exec $CONTAINER_NAME mongosh $DATABASE --quiet --eval '
            const tenantId = ObjectId("'$TENANT_ID'");
            const result = db.'$collection'.updateMany(
                {
                    tenant_id: { $exists: false },
                    $or: [
                        { is_superuser: { $exists: false } },
                        { is_superuser: false }
                    ]
                },
                { $set: { tenant_id: tenantId } }
            );
            print("匹配: " + result.matchedCount + ", 修改: " + result.modifiedCount);
        ')
    else
        # 其他表正常处理
        RESULT=$(docker compose -f compose.dev.yaml exec $CONTAINER_NAME mongosh $DATABASE --quiet --eval '
            const tenantId = ObjectId("'$TENANT_ID'");
            const result = db.'$collection'.updateMany(
                { tenant_id: { $exists: false } },
                { $set: { tenant_id: tenantId } }
            );
            print("匹配: " + result.matchedCount + ", 修改: " + result.modifiedCount);
        ')
    fi

    echo "  更新结果: $RESULT"
done

echo "=== 迁移完成 ==="
echo "租户 ID: $TENANT_ID 已添加到所有集合"
echo "注意：user 集合中的超级管理员(is_super: true)未添加 tenant_id"
