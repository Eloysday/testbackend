import re
from typing import List, Optional
from datetime import datetime
from fastapi import HTTPException, status
from beanie import PydanticObjectId
from app.models.company import Company
from app.schemas.response import PaginationModel
from app.schemas.company_schema import (
    CompanyCreate,
    CompanyUpdate,
    CompanyRead,
)


class CompanyService:
    @staticmethod
    async def create_company(
        data: CompanyCreate,
        created_by: Optional[str] = None,
    ) -> Company:
        existing = await Company.find_one(
            Company.name == data.name, Company.tenant_id == data.tenant_id
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,  # 或 400
                detail=f"外包公司名称 '{data.name}' 已存在",
            )
        payload = data.model_dump(exclude_none=True)
        payload["created_by"] = created_by
        p = Company(**payload)
        await p.insert()
        return p

    @staticmethod
    async def get_company(company_id: PydanticObjectId) -> Company:
        company = await Company.get(company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="外包公司未找到"
            )
        return company

    @staticmethod
    async def list_companys(
        tenant_id: PydanticObjectId, size: int = 20, current: int = 1, kw: str = ""
    ) -> PaginationModel[CompanyRead]:
        filter_dict: dict = {}
        filter_dict["tenant_id"] = tenant_id
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
            ]
        filter_dict["status"] = {"$ne": "DELETE"}

        total = await Company.find(filter_dict).count()
        docs = (
            await Company.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )
        items: List[CompanyRead] = [CompanyRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_company(
        company_id: PydanticObjectId, data: CompanyUpdate
    ) -> Company:
        company = await Company.get(company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="外包公司未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await company.set(update_data)
        return company

    @staticmethod
    async def delete_company(company_id: PydanticObjectId) -> bool:
        company = await Company.get(company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="外包公司未找到"
            )
        await company.set({"status": "DELETE"})
        return True
