from typing import List, Dict
from app.models.user import User
from app.models.role import Role
from app.schemas.user_schema import UserCreate, UserRead, AdminUpdateUserRequest
from fastapi import HTTPException, status
from app.api.v1.auth import UserManager


class UserService:
    @staticmethod
    async def assign_roles_to_user(user_id: str, roles: List[str]) -> User:
        user = await User.get(user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在"
            )
        for role_code in roles:
            role = await Role.find_one(Role.code == role_code)
            if not role:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"角色 {role_code} 不存在",
                )

        await user.set({"roles": roles})
        return user

    @staticmethod
    async def admin_create_user(data: UserCreate, user_manager: UserManager) -> User:
        try:
            user = await User.find_one(User.email == data.email)
            if user:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="用户已存在"
                )
            user = await user_manager.create(data, safe=False)
            return user
        except Exception as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    @staticmethod
    async def admin_update_user(
        user_id: str,
        data: AdminUpdateUserRequest,
        user_manager: UserManager,
    ) -> User:
        user = await user_manager.user_db.get(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="用户未找到")

        update_fields = data.model_dump(exclude_unset=True)
        await user_manager.user_db.update(user, update_fields)
        updated = await user_manager.user_db.get(user_id)
        return updated

    @staticmethod
    async def list(
        size: int = 20, current: int = 1, kw: str = "", is_superuser: bool = False
    ) -> Dict:
        filter_dict: dict = {}
        if not is_superuser:
            filter_dict["is_superuser"] = False
        if kw.strip():
            filter_dict["$or"] = [
                {"email": {"$regex": kw.strip(), "$options": "i"}},
                {"nickname": {"$regex": kw.strip(), "$options": "i"}},
            ]

        total = await User.find(filter_dict).count()
        docs = (
            await User.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )

        items: List[UserRead] = []
        for doc in docs:
            read = UserRead.model_validate(doc)
            items.append(read)
        return {"total": total, "current": current, "size": size, "items": items}
