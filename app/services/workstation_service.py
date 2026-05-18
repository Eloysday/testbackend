import re
from typing import List, Optional
from beanie import PydanticObjectId
from app.models.workstation import (
    Workstation,
)
from app.schemas.workstation_schema import (
    WorkstationCreate,
    WorkstationUpdate,
    WorkstationVersionReport,
    WorkstationRead,
    WorkstationTinyOut,
)
from app.schemas.response import PaginationModel
from datetime import datetime
from app.core.logging_config import logger
from fastapi import HTTPException, status


class WorkstationService:
    @staticmethod
    def _natural_sort_pipeline(
        filter_dict: dict,
        size: int,
        current: int,
    ) -> list[dict]:
        return [
            {"$match": filter_dict},
            {
                "$addFields": {
                    "id": "$_id",
                    "sn_sort_text": {
                        "$convert": {
                            "input": "$sn",
                            "to": "string",
                            "onError": "",
                            "onNull": "",
                        }
                    },
                }
            },
            {
                "$addFields": {
                    "sn_is_number": {
                        "$regexMatch": {
                            "input": "$sn_sort_text",
                            "regex": r"^[0-9]+$",
                        }
                    },
                    "sn_num": {
                        "$convert": {
                            "input": "$sn_sort_text",
                            "to": "int",
                            "onError": None,
                            "onNull": None,
                        }
                    },
                }
            },
            {
                "$sort": {
                    "sn_is_number": -1,
                    "sn_num": 1,
                    "sn_sort_text": 1,
                    "_id": 1,
                }
            },
            {"$skip": size * (current - 1)},
            {"$limit": size},
            {"$unset": ["sn_sort_text", "sn_is_number", "sn_num"]},
        ]

    @staticmethod
    def _normalize_optional_version(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None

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
        docs = await Workstation.aggregate(
            WorkstationService._natural_sort_pipeline(filter_dict, size, current)
        ).to_list()
        items: List[WorkstationRead] = [
            WorkstationRead.model_validate(doc) for doc in docs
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
        docs = await Workstation.aggregate(
            WorkstationService._natural_sort_pipeline(filter_dict, size, current)
        ).to_list()
        items: List[WorkstationTinyOut] = [
            WorkstationTinyOut.model_validate(doc) for doc in docs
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
    async def update_workstation_versions(
        tenant_id: PydanticObjectId, data: WorkstationVersionReport
    ) -> WorkstationRead:
        workstation_sn = data.workstation.strip()
        if not workstation_sn:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="工位号不能为空",
            )

        workstation = await Workstation.find_one(
            Workstation.sn == workstation_sn, Workstation.tenant_id == tenant_id
        )
        if not workstation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="工位未找到"
            )

        update_data = data.model_dump(exclude={"workstation"}, exclude_unset=True)
        if "baseline0_version" in update_data:
            update_data["baseline0_version"] = (
                WorkstationService._normalize_optional_version(
                    update_data["baseline0_version"]
                )
            )
        if "collector_version" in update_data:
            update_data["collector_version"] = (
                WorkstationService._normalize_optional_version(
                    update_data["collector_version"]
                )
            )
        if not update_data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="未提交版本号",
            )

        update_data["updated_at"] = datetime.utcnow()
        await workstation.set(update_data)
        for key, value in update_data.items():
            setattr(workstation, key, value)
        return WorkstationRead.model_validate(workstation)

    @staticmethod
    async def delete_workstation(workstation_id: PydanticObjectId) -> bool:
        workstation = await Workstation.get(workstation_id)
        if not workstation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="工位未找到"
            )
        await workstation.delete()
        return True
