from typing import List
from datetime import datetime
from fastapi import HTTPException, status
from beanie import PydanticObjectId
from app.models.project import Project
from app.schemas.project_schema import (
    ProjectCreate,
    ProjectUpdate,
    ProjectRead,
)
from app.schemas.response import PaginationModel
from typing import Optional


class ProjectService:
    @staticmethod
    async def create_project(data: ProjectCreate) -> Project:
        existing = await Project.find_one(
            Project.name == data.name, Project.tenant_id == data.tenant_id
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,  # 或 400
                detail=f"项目名称 '{data.name}' 已存在",
            )
        p = Project(**data.model_dump(exclude_none=True))
        await p.insert()
        return p

    @staticmethod
    async def get_project(project_id: PydanticObjectId) -> Project:
        project = await Project.get(project_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="项目未找到"
            )
        return project

    @staticmethod
    async def list_projects(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> PaginationModel[ProjectRead]:
        filter_dict: dict = {}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
            ]
        filter_dict["status"] = {"$ne": "DELETE"}

        total = await Project.find(filter_dict).count()
        docs = (
            await Project.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )
        items: List[ProjectRead] = [ProjectRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_project(
        project_id: PydanticObjectId, data: ProjectUpdate
    ) -> Project:
        project = await Project.get(project_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="项目未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await project.set(update_data)
        return project

    @staticmethod
    async def delete_project(project_id: PydanticObjectId) -> bool:
        project = await Project.get(project_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="项目未找到"
            )
        await project.set({"status": "DELETE"})
        return True
