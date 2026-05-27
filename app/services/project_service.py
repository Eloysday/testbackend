import re
from datetime import datetime
from typing import List, Optional

from fastapi import HTTPException, status
from beanie import PydanticObjectId

from app.models.project import Project
from app.models.user import User
from app.models.task import Task
from app.models.data import Data
from app.schemas.project_schema import (
    ProjectCreate,
    ProjectUpdate,
    ProjectRead,
)
from app.schemas.response import PaginationModel
from app.services.data_scope_service import DataScopeService


class ProjectService:
    @staticmethod
    def _merge_scope_filter(
        business_filter: dict,
        scope_filter: Optional[dict],
    ) -> dict:
        return DataScopeService.and_filters(business_filter, scope_filter)

    @staticmethod
    async def _find_project_with_scope(
        project_id: PydanticObjectId,
        scope_filter: Optional[dict] = None,
    ) -> Optional[Project]:
        query = ProjectService._merge_scope_filter(
            {"_id": project_id, "status": {"$ne": "DELETE"}},
            scope_filter,
        )
        return await Project.find_one(query)

    @staticmethod
    async def _aggregate_project_progress(
        tenant_id: Optional[PydanticObjectId],
        project_ids: List[PydanticObjectId],
    ) -> dict[PydanticObjectId, dict]:
        if not tenant_id or not project_ids:
            return {}

        task_pipeline = [
            {
                "$match": {
                    "tenant_id": tenant_id,
                    "project_id": {"$in": project_ids},
                    "status": {"$ne": "DELETE"},
                }
            },
            {
                "$group": {
                    "_id": "$project_id",
                    "task_target_total": {"$sum": {"$ifNull": ["$data_count", 0]}},
                }
            },
        ]
        data_pipeline = [
            {
                "$match": {
                    "tenant_id": tenant_id,
                    "project_id": {"$in": project_ids},
                    "status": {"$ne": "DELETE"},
                    "evaluate_status": "PASS",
                }
            },
            {
                "$group": {
                    "_id": "$project_id",
                    "current_pass_data_count": {"$sum": 1},
                }
            },
        ]

        task_rows = await Task.aggregate(task_pipeline).to_list()
        data_rows = await Data.aggregate(data_pipeline).to_list()

        result: dict[PydanticObjectId, dict] = {
            project_id: {
                "task_target_total": 0,
                "current_pass_data_count": 0,
                "completion_progress": 0.0,
            }
            for project_id in project_ids
        }

        for row in task_rows:
            result[row["_id"]]["task_target_total"] = row["task_target_total"]
        for row in data_rows:
            result[row["_id"]]["current_pass_data_count"] = row[
                "current_pass_data_count"
            ]
        for stats in result.values():
            target_total = stats["task_target_total"]
            pass_count = stats["current_pass_data_count"]
            stats["completion_progress"] = (
                round((pass_count / target_total) * 100, 2) if target_total else 0.0
            )

        return result

    @staticmethod
    async def _resolve_owner_names(
        emails: List[str], tenant_id: Optional[PydanticObjectId]
    ) -> List[str]:
        names: List[str] = []
        for email in emails:
            user = await User.find_one(User.email == email, User.tenant_id == tenant_id)
            if user:
                names.append(user.nickname or user.email)
            else:
                names.append(email)
        return names

    @staticmethod
    async def _to_read(
        project: Project, progress_stats: Optional[dict] = None
    ) -> ProjectRead:
        production_owner = project.production_owner or []
        delivery_owner = project.delivery_owner or []
        production_owner_names = await ProjectService._resolve_owner_names(
            production_owner, project.tenant_id
        )
        delivery_owner_names = await ProjectService._resolve_owner_names(
            delivery_owner, project.tenant_id
        )
        progress_stats = progress_stats or {}

        return ProjectRead(
            id=project.id,
            name=project.name,
            remark=project.remark,
            demander=getattr(project, "demander", None),
            delivery_date=project.delivery_date,
            expected_delivery_date=getattr(project, "expected_delivery_date", None),
            status=project.status,
            close_reason=getattr(project, "close_reason", None),
            production_owner=production_owner,
            production_owner_names=production_owner_names,
            delivery_owner=delivery_owner,
            delivery_owner_names=delivery_owner_names,
            created_at=project.created_at,
            updated_at=project.updated_at,
            created_by=getattr(project, "created_by", None),
            tenant_id=project.tenant_id,
            task_target_total=progress_stats.get("task_target_total", 0),
            current_pass_data_count=progress_stats.get("current_pass_data_count", 0),
            completion_progress=progress_stats.get("completion_progress", 0.0),
        )

    @staticmethod
    async def create_project(
        data: ProjectCreate,
        created_by: Optional[str] = None,
    ) -> ProjectRead:
        existing = await Project.find_one(
            Project.name == data.name, Project.tenant_id == data.tenant_id
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,  # 或 400
                detail=f"项目名称 '{data.name}' 已存在",
            )
        create_data = data.model_dump(exclude_none=True)
        create_data["created_by"] = created_by
        p = Project(**create_data)
        await p.insert()
        return await ProjectService._to_read(p)

    @staticmethod
    async def get_project(
        project_id: PydanticObjectId,
        scope_filter: Optional[dict] = None,
    ) -> ProjectRead:
        project = await ProjectService._find_project_with_scope(
            project_id,
            scope_filter,
        )
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="项目未找到"
            )
        progress_map = await ProjectService._aggregate_project_progress(
            project.tenant_id, [project.id]
        )
        return await ProjectService._to_read(project, progress_map.get(project.id))

    @staticmethod
    async def list_projects(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        tenant_id: Optional[PydanticObjectId] = None,
        scope_filter: Optional[dict] = None,
    ) -> PaginationModel[ProjectRead]:
        filter_dict: dict = {}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
            ]
        filter_dict["status"] = {"$ne": "DELETE"}
        filter_dict = ProjectService._merge_scope_filter(filter_dict, scope_filter)

        total = await Project.find(filter_dict).count()
        docs = (
            await Project.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        progress_map = await ProjectService._aggregate_project_progress(
            tenant_id, [doc.id for doc in docs]
        )
        items: List[ProjectRead] = [
            await ProjectService._to_read(doc, progress_map.get(doc.id)) for doc in docs
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_project(
        project_id: PydanticObjectId,
        data: ProjectUpdate,
        scope_filter: Optional[dict] = None,
    ) -> ProjectRead:
        project = await ProjectService._find_project_with_scope(
            project_id,
            scope_filter,
        )
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="项目未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await project.set(update_data)
        refreshed = await ProjectService._find_project_with_scope(
            project_id,
            scope_filter,
        )
        progress_map = await ProjectService._aggregate_project_progress(
            refreshed.tenant_id, [refreshed.id]
        )
        return await ProjectService._to_read(refreshed, progress_map.get(refreshed.id))

    @staticmethod
    async def delete_project(
        project_id: PydanticObjectId,
        scope_filter: Optional[dict] = None,
    ) -> bool:
        project = await ProjectService._find_project_with_scope(
            project_id,
            scope_filter,
        )
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="项目未找到"
            )
        await project.set({"status": "DELETE", "updated_at": datetime.utcnow()})
        return True

    @staticmethod
    async def close_project(
        project_id: PydanticObjectId,
        close_reason: Optional[str] = None,
        scope_filter: Optional[dict] = None,
    ) -> bool:
        project = await ProjectService._find_project_with_scope(
            project_id,
            scope_filter,
        )
        if not project:
            return False

        open_task_count = await Task.find(
            Task.project_id == project_id,
            Task.status != "DELETE",
            Task.status != "CLOSE",
        ).count()
        if open_task_count > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"请先关闭旗下任务，当前还有 {open_task_count} 个未关闭任务",
            )

        await project.set(
            {
                "status": "CLOSE",
                "close_reason": close_reason,
                "updated_at": datetime.utcnow(),
            }
        )
        return True

    @staticmethod
    async def reopen_project(
        project_id: PydanticObjectId,
        scope_filter: Optional[dict] = None,
    ) -> bool:
        project = await ProjectService._find_project_with_scope(
            project_id,
            scope_filter,
        )
        if not project:
            return False

        await project.set(
            {
                "status": "NORMAL",
                "close_reason": None,
                "updated_at": datetime.utcnow(),
            }
        )
        return True
