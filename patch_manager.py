import asyncio
from motor.motor_asyncio import AsyncIOMotorClient

async def main():
    # Use localhost:27018 which is exposed by the docker container
    client = AsyncIOMotorClient("mongodb://localhost:27018/lumos_fastumi_manager")
    db = client["lumos_fastumi_manager"]
    
    result = await db.role.update_one(
        {"code": "manager"},
        {"$addToSet": {"permissions": {"$each": ["team:add", "team:list", "team:read", "team:update", "team:delete"]}}}
    )
    if result.matched_count:
        print(f"成功更新 manager 角色！修改了 {result.modified_count} 个文档。")
    else:
        print("未找到 manager 角色。")
        
    client.close()

if __name__ == "__main__":
    asyncio.run(main())
