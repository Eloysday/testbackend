from typing import List, Optional, Dict
from beanie import PydanticObjectId
from fastapi import HTTPException, status
import re
from datetime import datetime, timezone

from app.models.tag import Tag
from app.schemas.tag_schema import TagCreate, TagUpdate, TagRead, TagTreeNode
from app.schemas.response import PaginationModel


class TagService:
    MAX_LEVEL = 4  # level 从 0 开始，最多 5 层

    @staticmethod
    async def create_tag(data: TagCreate) -> TagRead:
        if data.code:
            existing = await Tag.find_one(
                Tag.code == data.code, Tag.tenant_id == data.tenant_id
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"标签编码 '{data.code}' 已存在",
                )

        parent_level = -1
        parent_path = ""
        if data.parent_id:
            parent = await Tag.get(data.parent_id)
            if not parent:
                raise HTTPException(status_code=404, detail="父级标签不存在")
            parent_level = parent.level
            parent_path = parent.path

        new_level = parent_level + 1
        if new_level > TagService.MAX_LEVEL:
            raise HTTPException(status_code=400, detail="标签层级最多支持 5 层")

        tag_doc = Tag(
            **data.model_dump(exclude_none=True),
            path="",  # 插入后补齐
            level=new_level,
        )
        await tag_doc.insert()

        tag_doc.path = (
            f"{parent_path}/{tag_doc.id}" if parent_path else f"/{tag_doc.id}"
        )
        tag_doc.updated_at = tag_doc.created_at
        await tag_doc.save()

        return TagRead.model_validate(tag_doc)

    @staticmethod
    async def list_tags(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
        parent_id: Optional[PydanticObjectId] = None,
    ) -> PaginationModel[TagRead]:
        filter_dict: Dict = {"tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        if parent_id is not None:
            filter_dict["parent_id"] = parent_id
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"code": {"$regex": keyword, "$options": "i"}},
            ]

        total = await Tag.find(filter_dict).count()
        docs = (
            await Tag.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("level", 1), ("sort", 1), ("created_at", -1)])
            .to_list()
        )
        items = [TagRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def list_tree(tenant_id: PydanticObjectId) -> List[TagTreeNode]:
        docs = (
            await Tag.find({"tenant_id": tenant_id, "status": {"$ne": "DELETE"}})
            .sort([("level", 1), ("sort", 1), ("created_at", -1)])
            .to_list()
        )
        nodes = {d.id: TagTreeNode.model_validate(d) for d in docs}
        roots: List[TagTreeNode] = []
        for node in nodes.values():
            if node.parent_id and node.parent_id in nodes:
                nodes[node.parent_id].children.append(node)
            else:
                roots.append(node)
        return roots

    @staticmethod
    async def update_tag(tag_id: PydanticObjectId, data: TagUpdate) -> TagRead:
        tag = await Tag.get(tag_id)
        if not tag:
            raise HTTPException(404, "标签不存在")

        update_data = data.model_dump(exclude_unset=True)
        if "parent_id" in update_data and update_data["parent_id"] != tag.parent_id:
            raise HTTPException(400, "暂不支持移动标签节点")

        if "code" in update_data and update_data["code"]:
            existing = await Tag.find_one(
                Tag.code == update_data["code"],
                Tag.tenant_id == tag.tenant_id,
                Tag.id != tag.id,
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"标签编码 '{update_data['code']}' 已存在",
                )

        update_data["updated_at"] = datetime.now(timezone.utc)
        await tag.set(update_data)
        tag = await Tag.get(tag_id)
        return TagRead.model_validate(tag)

    @staticmethod
    async def delete_tag(tag_id: PydanticObjectId) -> bool:
        tag = await Tag.get(tag_id)
        if not tag:
            return False
        child_count = await Tag.find(
            {"parent_id": tag_id, "status": {"$ne": "DELETE"}}
        ).count()
        if child_count > 0:
            raise HTTPException(400, "存在子标签，不能删除")
        await tag.set({"status": "DELETE"})
        return True

    @staticmethod
    async def expand_tag_ids(
        tenant_id: PydanticObjectId, tag_ids: List[PydanticObjectId]
    ) -> List[PydanticObjectId]:
        if not tag_ids:
            return []
        tags = await Tag.find(
            {"_id": {"$in": tag_ids}, "tenant_id": tenant_id}
        ).to_list()
        paths = [t.path for t in tags if t.path]
        if not paths:
            return list(tag_ids)

        or_conditions = []
        for p in paths:
            or_conditions.append({"path": {"$regex": f"^{re.escape(p)}"}})

        descendants = await Tag.find(
            {"tenant_id": tenant_id, "status": {"$ne": "DELETE"}, "$or": or_conditions}
        ).to_list()
        return list({d.id for d in descendants})

    @staticmethod
    async def get_tag_path_map(
        tenant_id: PydanticObjectId, tag_ids: List[PydanticObjectId]
    ) -> Dict[str, str]:
        if not tag_ids:
            return {}

        tags = await Tag.find(
            {"tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        ).to_list()
        tag_map = {str(t.id): t for t in tags}
        cache: Dict[str, str] = {}

        def build_path(tag_id: str) -> str:
            if tag_id in cache:
                return cache[tag_id]
            tag = tag_map.get(tag_id)
            if not tag:
                cache[tag_id] = ""
                return ""
            parent_id = str(tag.parent_id) if tag.parent_id else None
            if parent_id and parent_id in tag_map:
                parent_path = build_path(parent_id)
                path = f"{parent_path}/{tag.name}" if parent_path else tag.name
            else:
                path = tag.name
            cache[tag_id] = path
            return path

        for tid in {str(t) for t in tag_ids}:
            build_path(tid)

        return cache
