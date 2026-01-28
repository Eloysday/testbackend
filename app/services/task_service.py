from typing import List, Optional
from beanie import PydanticObjectId
from app.models.task import (
    Task,
    SubTask,
)
from app.models.project import Project
from app.schemas.task_schema import (
    TaskCreate,
    TaskRead,
    TaskUpdate,
    SubTaskCreate,
    SubTaskUpdate,
)
from datetime import datetime
from beanie.operators import In


class TaskService:
    @staticmethod
    async def create_task(task_data: TaskCreate) -> Task:
        t = Task(**task_data.model_dump(exclude_none=True))
        await t.insert()
        return t

    @staticmethod
    async def get_task(task_id: PydanticObjectId) -> Optional[TaskRead]:
        task = await Task.get(task_id)
        if not task:
            return None

        project = await Project.get(task.project_id)
        sub_tasks = await TaskService.list_subtasks(task_id)

        return TaskRead(
            **task.model_dump(exclude_none=True),
            project_name=project.name if project else None,
            sub_tasks=sub_tasks,
        )

    @staticmethod
    async def list_tasks(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        project_id: PydanticObjectId = None,
    ) -> dict:
        filter_dict: dict = {}
        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"remark": {"$regex": kw.strip(), "$options": "i"}},
            ]
        if project_id:
            filter_dict["project_id"] = project_id
        filter_dict["status"] = {"$ne": "DELETE"}
        total = await Task.find(filter_dict).count()
        docs = (
            await Task.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        project_ids = {doc.project_id for doc in docs if doc.project_id is not None}
        projects = {}
        if project_ids:
            org_list = await Project.find(In(Project.id, list(project_ids))).to_list()
            for o in org_list:
                projects[o.id] = o.name

        items: List[TaskRead] = []
        for doc in docs:
            read = TaskRead.from_orm(doc)
            oid = doc.project_id
            read.project_name = projects.get(oid) if oid else None
            items.append(read)
        return {"total": total, "current": current, "size": size, "items": items}

    @staticmethod
    async def update_task(
        task_id: PydanticObjectId, data: TaskUpdate
    ) -> Optional[Task]:
        task = await Task.get(task_id)
        if not task:
            return None
        update_data = data.dict(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await task.set(update_data)
        task = await Task.get(task.id)
        return task

    @staticmethod
    async def delete_task(task_id: PydanticObjectId) -> bool:
        task = await Task.get(task_id)
        if not task:
            return False
        await task.set({"status": "DELETE"})
        return True

    @staticmethod
    async def create_subtask(task_data: SubTaskCreate) -> SubTask:
        print(task_data.model_dump(exclude_none=True))
        t = SubTask(**task_data.model_dump(exclude_none=True))
        await t.insert()
        return t

    @staticmethod
    async def list_subtasks(task_id: PydanticObjectId) -> list:
        return await Task.find(
            {"task_id": task_id, "status": {"$ne": "DELETE"}}
        ).to_list()

    @staticmethod
    async def update_subtask(
        sub_task_id: PydanticObjectId, data: SubTaskUpdate
    ) -> Optional[SubTask]:
        task = await SubTask.get(sub_task_id)
        if not task:
            return None
        update_data = data.dict(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await SubTask.set(update_data)
        task = await SubTask.get(task.id)
        return task

    @staticmethod
    async def delete_subtask(sub_task_id: PydanticObjectId) -> bool:
        task = await SubTask.get(sub_task_id)
        if not task:
            return False
        await task.set({"status": "DELETE"})
        return True
