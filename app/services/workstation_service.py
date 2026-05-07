import re
from typing import List, Optional
from beanie import PydanticObjectId
from app.models.workstation import (
    Workstation,
)
from app.schemas.workstation_schema import (
    WorkstationCreate,
    WorkstationUpdate,
    WorkstationRead,
    WorkstationTinyOut,
)
from app.schemas.response import PaginationModel
from datetime import datetime
from app.core.logging_config import logger
from fastapi import HTTPException, status
from natsort import natsorted


class WorkstationService:
    @staticmethod
    async def create_workstation(
        workstation_data: WorkstationCreate,
        created_by: Optional[str] = None,
    ) -> Workstation:
        exist = await Workstation.find_one(
            Workstation.sn == workstation_data.sn,
            Workstation.tenant_id == workstation_data.tenant_id,
        )
        if exist:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"工位号 '{workstation_data.sn}' 已存在",
            )

        payload = workstation_data.model_dump(exclude_none=True)
        payload["created_by"] = created_by
        workstation = Workstation(**payload)

        await workstation.insert()
        logger.info(f"Created workstation {workstation_data.sn}")
        return workstation

    @staticmethod
    async def get_workstation(
        workstation_id: PydanticObjectId,
    ) -> Optional[WorkstationRead]:
        workstation = await Workstation.get(workstation_id)
        if not workstation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="工位未找到"
            )
        return WorkstationRead.model_validate(workstation)

    @staticmethod
    async def get_workstation_by_sn(
        sn: str, tenant_id: PydanticObjectId
    ) -> Optional[Workstation]:
        return await Workstation.find_one(
            Workstation.sn == sn, Workstation.tenant_id == tenant_id
        )

    @staticmethod
    async def list_workstations(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
    ) -> PaginationModel[WorkstationRead]:
        filter_dict: dict = {"tenant_id": tenant_id}
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"sn": {"$regex": keyword, "$options": "i"}},
            ]

        total = await Workstation.find(filter_dict).count()
        docs = (
            await Workstation.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("sn", 1)])
            .to_list()
        )
        sorted_docs = natsorted(docs, key=lambda x: x.sn)
        items: List[WorkstationRead] = [
            WorkstationRead.model_validate(doc) for doc in sorted_docs
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def filter_workstations(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
    ) -> PaginationModel[WorkstationTinyOut]:
        filter_dict: dict = {"tenant_id": tenant_id}

        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"sn": {"$regex": keyword, "$options": "i"}},
            ]

        total = await Workstation.find(filter_dict).count()
        docs = (
            await Workstation.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("sn", 1)])
            .to_list()
        )
        sorted_docs = natsorted(docs, key=lambda x: x.sn)
        items: List[WorkstationTinyOut] = [
            WorkstationTinyOut.model_validate(doc) for doc in sorted_docs
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_workstation(
        workstation_id: PydanticObjectId, data: WorkstationUpdate
    ) -> Optional[Workstation]:
        workstation = await Workstation.get(workstation_id)
        if not workstation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="工位未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await workstation.set(update_data)
        return workstation

    @staticmethod
    async def delete_workstation(workstation_id: PydanticObjectId) -> bool:
        workstation = await Workstation.get(workstation_id)
        if not workstation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="工位未找到"
            )
        await workstation.delete()
        return True
