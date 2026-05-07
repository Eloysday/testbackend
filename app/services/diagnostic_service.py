import re
from typing import List, Optional
from datetime import datetime, timezone
from beanie import PydanticObjectId
from fastapi import HTTPException, status
from app.models.diagnostic import DiagnosticCategory, DiagnosticProblem
from app.schemas.diagnostic_schema import (
    CategoryCreate,
    CategoryUpdate,
    CategoryTreeNode,
    ProblemCreate,
    ProblemUpdate,
    ProblemRead,
)
from app.schemas.response import PaginationModel


class DiagnosticCategoryService:
    @staticmethod
    async def create(data: CategoryCreate) -> DiagnosticCategory:
        existing = await DiagnosticCategory.find_one(
            DiagnosticCategory.name == data.name,
            DiagnosticCategory.parent_id == data.parent_id,
            DiagnosticCategory.tenant_id == data.tenant_id,
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="同级下已存在同名分类",
            )
        if data.parent_id:
            parent = await DiagnosticCategory.get(data.parent_id)
            if not parent or parent.tenant_id != data.tenant_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="父分类不存在",
                )
        doc = DiagnosticCategory(**data.model_dump(exclude_none=True))
        await doc.insert()
        return doc

    @staticmethod
    async def get(category_id: PydanticObjectId) -> Optional[DiagnosticCategory]:
        return await DiagnosticCategory.get(category_id)

    @staticmethod
    async def list_flat(
        tenant_id: PydanticObjectId,
        parent_id: Optional[PydanticObjectId] = None,
    ) -> List[DiagnosticCategory]:
        filter_dict: dict = {"tenant_id": tenant_id}
        if parent_id is not None:
            filter_dict["parent_id"] = parent_id
        return (
            await DiagnosticCategory.find(filter_dict)
            .sort([("sort_order", 1), ("created_at", 1)])
            .to_list()
        )

    @staticmethod
    async def tree(tenant_id: PydanticObjectId) -> List[CategoryTreeNode]:
        docs = (
            await DiagnosticCategory.find({"tenant_id": tenant_id})
            .sort([("sort_order", 1), ("created_at", 1)])
            .to_list()
        )
        node_map: dict[PydanticObjectId, CategoryTreeNode] = {}
        for d in docs:
            node_map[d.id] = CategoryTreeNode.model_validate(d)

        roots: List[CategoryTreeNode] = []
        for node in node_map.values():
            if node.parent_id and node.parent_id in node_map:
                node_map[node.parent_id].children.append(node)
            else:
                roots.append(node)
        return roots

    @staticmethod
    async def update(
        category_id: PydanticObjectId, data: CategoryUpdate
    ) -> DiagnosticCategory:
        doc = await DiagnosticCategory.get(category_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="分类未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.now(timezone.utc)
        await doc.set(update_data)
        return doc

    @staticmethod
    async def delete(category_id: PydanticObjectId) -> bool:
        doc = await DiagnosticCategory.get(category_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="分类未找到"
            )
        children = await DiagnosticCategory.find(
            DiagnosticCategory.parent_id == category_id
        ).count()
        if children > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="该分类下存在子分类，无法删除",
            )
        problems = await DiagnosticProblem.find(
            DiagnosticProblem.category_id == category_id
        ).count()
        if problems > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="该分类下存在问题条目，无法删除",
            )
        await doc.delete()
        return True


def _build_problem_read(doc: DiagnosticProblem) -> ProblemRead:
    read = ProblemRead.model_validate(doc)
    read.cause_count = len(doc.causes)
    read.solution_count = len(doc.solutions)
    return read


class DiagnosticProblemService:
    @staticmethod
    async def create(
        data: ProblemCreate, created_by: Optional[str] = None
    ) -> DiagnosticProblem:
        category = await DiagnosticCategory.get(data.category_id)
        if not category or category.tenant_id != data.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="问题分类不存在",
            )
        payload = data.model_dump(exclude_none=True)
        payload["created_by"] = created_by
        doc = DiagnosticProblem(**payload)
        await doc.insert()
        return doc

    @staticmethod
    async def get(problem_id: PydanticObjectId) -> Optional[DiagnosticProblem]:
        return await DiagnosticProblem.get(problem_id)

    @staticmethod
    async def list_by_category(
        tenant_id: PydanticObjectId,
        category_id_main: PydanticObjectId,
        category_id_sub: Optional[PydanticObjectId] = None,
    ) -> List[ProblemRead]:
        main = await DiagnosticCategory.get(category_id_main)
        if not main or main.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="主分类未找到",
            )

        category_ids: List[PydanticObjectId]
        if category_id_sub:
            sub = await DiagnosticCategory.get(category_id_sub)
            if not sub or sub.tenant_id != tenant_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="子分类未找到",
                )
            if sub.parent_id != main.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="子分类不属于该主分类",
                )
            category_ids = [main.id, sub.id]
        else:
            children = await DiagnosticCategory.find(
                {
                    "tenant_id": tenant_id,
                    "parent_id": main.id,
                }
            ).to_list()
            category_ids = [main.id, *[c.id for c in children]]

        docs = (
            await DiagnosticProblem.find(
                {
                    "tenant_id": tenant_id,
                    "category_id": {"$in": category_ids},
                    "status": "active",
                }
            )
            .sort([("created_at", -1)])
            .to_list()
        )
        return [_build_problem_read(doc) for doc in docs]

    @staticmethod
    async def list_problems(
        tenant_id: PydanticObjectId,
        category_id: Optional[PydanticObjectId] = None,
        kw: str = "",
        status: Optional[str] = None,
        size: int = 20,
        current: int = 1,
    ) -> PaginationModel[ProblemRead]:
        filter_dict: dict = {"tenant_id": tenant_id}
        if category_id:
            filter_dict["category_id"] = category_id
        if status:
            filter_dict["status"] = status
        if kw.strip():
            pattern = {"$regex": re.escape(kw.strip()), "$options": "i"}
            filter_dict["$or"] = [
                {"title": pattern},
                {"error_code": pattern},
            ]
        total = await DiagnosticProblem.find(filter_dict).count()
        docs = (
            await DiagnosticProblem.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        items = [_build_problem_read(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update(
        problem_id: PydanticObjectId, data: ProblemUpdate
    ) -> DiagnosticProblem:
        doc = await DiagnosticProblem.get(problem_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="问题条目未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.now(timezone.utc)
        await doc.set(update_data)
        return doc

    @staticmethod
    async def set_status(
        problem_id: PydanticObjectId, target: str
    ) -> DiagnosticProblem:
        if target not in ("active", "archived"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="status 只能为 active 或 archived",
            )
        doc = await DiagnosticProblem.get(problem_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="问题条目未找到"
            )
        if doc.status == target:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"已处于 {target} 状态",
            )
        await doc.set({"status": target, "updated_at": datetime.now(timezone.utc)})
        return doc

    @staticmethod
    async def delete(problem_id: PydanticObjectId) -> bool:
        doc = await DiagnosticProblem.get(problem_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="问题条目未找到"
            )
        await doc.delete()
        return True
