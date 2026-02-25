from typing import List, Optional
from datetime import datetime
from app.models.permission import Permission
from app.schemas.permission_schema import (
    PermissionCreate,
    PermissionUpdate,
    PermissionRead,
)
from app.schemas.response import PaginationModel
from fastapi import HTTPException, status


class PermissionService:
    @staticmethod
    async def create_permission(data: PermissionCreate) -> Permission:
        existing = await Permission.find_one(Permission.code == data.code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"权限名 '{data.code}' 已存在",
            )
        permission = Permission(
            code=data.code,
            name=data.name,
            description=data.description,
        )
        await permission.insert()
        return permission

    @staticmethod
    async def get_permission_by_code(code: str) -> Optional[Permission]:
        return await Permission.find_one(Permission.code == code)

    @staticmethod
    async def list_permissions(
        size: int = 20, current: int = 1, kw: str = ""
    ) -> PaginationModel[PermissionRead]:
        filter_dict: dict = {}
        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"code": {"$regex": kw.strip(), "$options": "i"}},
            ]
        total = await Permission.find(filter_dict).count()
        docs = (
            await Permission.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )

        items: List[PermissionRead] = [
            PermissionRead.model_validate(doc) for doc in docs
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_permission(
        code: str, data: PermissionUpdate
    ) -> Optional[Permission]:
        perm = await Permission.find_one(Permission.code == code)
        if not perm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="权限未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await perm.set(update_data)
        return perm

    @staticmethod
    async def delete_permission(code: str) -> bool:
        perm = await Permission.find_one(Permission.code == code)
        if not perm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="权限未找到"
            )
        await perm.delete()
        return True
