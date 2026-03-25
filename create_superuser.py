import argparse
import asyncio

from beanie import init_beanie
from motor.motor_asyncio import AsyncIOMotorClient
from fastapi_users.db import BeanieUserDatabase

from app.api.v1.auth import UserManager
from app.core.config import settings
from app.models.user import User
from app.schemas.user_schema import UserCreate


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="创建或提升超级管理员账号")
    parser.add_argument(
        "--email",
        default="lumos@lumosbot.tech",
        help="管理员邮箱，默认 lumos@lumosbot.tech",
    )
    parser.add_argument(
        "--password",
        default="lumos123",
        help="管理员密码，默认 lumos123",
    )
    parser.add_argument(
        "--nickname",
        default="超管",
        help="管理员昵称，默认 超管",
    )
    return parser.parse_args()


async def main() -> None:
    args = parse_args()

    client = AsyncIOMotorClient(settings.mongo_url, uuidRepresentation="standard")
    database = client.get_database()
    await init_beanie(database=database, document_models=[User])

    user_db = BeanieUserDatabase(User)
    user_manager = UserManager(user_db)

    existing_user = await User.find_one(User.email == args.email)
    if existing_user:
        new_hashed = user_manager.password_helper.hash(args.password)
        await existing_user.set(
            {
                "hashed_password": new_hashed,
                "nickname": args.nickname,
                "is_active": True,
                "is_superuser": True,
                "is_verified": True,
            }
        )
        print(f"已更新现有用户为超级管理员: {args.email}")
        client.close()
        return

    user_create = UserCreate(
        email=args.email,
        password=args.password,
        nickname=args.nickname,
    )
    created_user = await user_manager.create(user_create, safe=False)
    await created_user.set(
        {
            "is_active": True,
            "is_superuser": True,
            "is_verified": True,
        }
    )
    print(f"超级管理员创建成功: {args.email}")
    client.close()


if __name__ == "__main__":
    asyncio.run(main())
