import re
from typing import List, Optional
from datetime import datetime
from app.models.role import Role
from app.schemas.role_schema import RoleCreate, RoleUpdate, RoleRead
from fastapi import HTTPException, status
from app.schemas.response import PaginationModel
from app.core.permissions import clear_role_permission_cache


class RoleService:
    @staticmethod
    async def create_role(data: RoleCreate) -> Role:
        existing = await Role.find_one(Role.code == data.code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"角色名 '{data.code}' 已存在",
            )
        role = Role(**data.model_dump(exclude_none=True))
        await role.insert()
        clear_role_permission_cache(role.code)
        return role

    @staticmethod
    async def get_role_by_code(code: str) -> Optional[Role]:
        return await Role.find_one(Role.code == code)

    @staticmethod
    async def list_roles(
        size: int = 20, current: int = 1, kw: str = ""
    ) -> PaginationModel[RoleRead]:
        filter_dict: dict = {}
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"code": {"$regex": keyword, "$options": "i"}},
            ]
        total = await Role.find(filter_dict).count()
        docs = (
            await Role.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )

        items: List[RoleRead] = [RoleRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_role(code: str, data: RoleUpdate) -> Optional[Role]:
        role = await Role.find_one(Role.code == code)
        if not role:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="角色未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await role.set(update_data)
        clear_role_permission_cache(code)
        return role

    @staticmethod
    async def delete_role(code: str) -> bool:
        role = await Role.find_one(Role.code == code)
        if not role:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="角色未找到"
            )
        await role.delete()
        clear_role_permission_cache(code)
        return True
