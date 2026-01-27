from typing import List, Dict
from datetime import datetime
from fastapi import HTTPException, status
from beanie import PydanticObjectId
from app.models.organisation import Organisation
from app.schemas.organisation_schema import (
    OrganisationCreate,
    OrganisationUpdate,
    OrganisationRead,
)


class OrganisationService:
    @staticmethod
    async def create_org(data: OrganisationCreate) -> Organisation:
        existing = await Organisation.find_one(Organisation.name == data.name)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"组织名称 '{data.name}' 已存在",
            )

        parent_id = None
        level = 1
        if data.parent_id:
            parent_id = PydanticObjectId(data.parent_id)
            parent = await Organisation.get(parent_id)
            if not parent:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="指定的 parent_id 不存在",
                )
            level = parent.level + 1

        org = Organisation(
            name=data.name,
            parent_id=parent_id,
            level=level,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await org.insert()
        return org

    @staticmethod
    async def get_org(org_id: PydanticObjectId) -> Organisation:
        org = await Organisation.get(org_id)
        if not org:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="组织未找到"
            )
        return org

    @staticmethod
    async def list_orgs(
        size: int = 20, current: int = 1, kw: str = "", org_id: PydanticObjectId = None
    ) -> Dict:
        filter_dict: dict = {}
        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
            ]

        if org_id:
            allowed_org_ids = await OrganisationService.get_sub_org_ids(org_id)
            filter_dict["_id"] = {"$in": allowed_org_ids}

        total = await Organisation.find(filter_dict).count()
        docs = (
            await Organisation.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )
        items: List[OrganisationRead] = [OrganisationRead.from_orm(doc) for doc in docs]
        return {"total": total, "current": current, "size": size, "items": items}

    @staticmethod
    async def update_org(
        org_id: PydanticObjectId, data: OrganisationUpdate
    ) -> Organisation:
        org = await Organisation.get(org_id)
        update_data = data.dict(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await org.set(update_data)
        org = await Organisation.get(org_id)
        return org

    @staticmethod
    async def get_sub_org_ids(
        org_id: PydanticObjectId | None,
    ) -> List[PydanticObjectId]:
        """
        获取给定 organisation_id 所在组织及其所有子组织的 ID 列表。
        """
        # 先确认本身存在且未删除
        org = await Organisation.get(org_id)
        if not org:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="组织未找到"
            )

        # 广度优先查询子组织
        result_ids: List[PydanticObjectId] = [org_id]
        queue: List[PydanticObjectId] = [org_id]

        while queue:
            parent = queue.pop(0)
            children = await Organisation.find(
                Organisation.parent_id == parent
            ).to_list()
            for child in children:
                result_ids.append(child.id)
                queue.append(child.id)

        return result_ids

    @staticmethod
    async def stats(org_id: PydanticObjectId = None):
        filter_dict: dict = {}
        if org_id:
            allowed_org_ids = await OrganisationService.get_sub_org_ids(org_id)
            filter_dict["_id"] = {"$in": allowed_org_ids}
        total = await Organisation.find(filter_dict).count()
        return {"total": total}
