import re
from typing import List
from datetime import datetime
from fastapi import HTTPException, status
from beanie import PydanticObjectId
from app.models.tenant import Tenant
from app.schemas.tenant_schema import (
    TenantCreate,
    TenantUpdate,
    TenantRead,
)
from app.schemas.response import PaginationModel


class TenantService:
    @staticmethod
    async def create_tenant(data: TenantCreate) -> Tenant:
        existing = await Tenant.find_one(Tenant.name == data.name)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,  # 或 400
                detail=f"组织名称 '{data.name}' 已存在",
            )
        p = Tenant(**data.model_dump(exclude_none=True))
        await p.insert()
        return p

    @staticmethod
    async def get_tenant(tenant_id: PydanticObjectId) -> Tenant:
        tenant = await Tenant.get(tenant_id)
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="组织未找到"
            )
        return tenant

    @staticmethod
    async def list_tenants(
        size: int = 20, current: int = 1, kw: str = ""
    ) -> PaginationModel[TenantRead]:
        filter_dict: dict = {}
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"remark": {"$regex": keyword, "$options": "i"}},
            ]
        filter_dict["status"] = {"$ne": "DELETE"}

        total = await Tenant.find(filter_dict).count()
        docs = (
            await Tenant.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )
        items: List[TenantRead] = [TenantRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_tenant(tenant_id: PydanticObjectId, data: TenantUpdate) -> Tenant:
        tenant = await Tenant.get(tenant_id)
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="组织未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await tenant.set(update_data)
        return tenant

    @staticmethod
    async def delete_tenant(tenant_id: PydanticObjectId) -> bool:
        tenant = await Tenant.get(tenant_id)
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="组织未找到"
            )
        await tenant.set({"status": "DELETE"})
        return True
