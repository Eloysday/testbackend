import re
from typing import List, Optional
from datetime import datetime
from app.models.scene import Scene
from app.schemas.scene_schema import (
    SceneCreate,
    SceneUpdate,
    SceneRead,
)
from fastapi import HTTPException, status
from app.schemas.response import PaginationModel
from beanie import PydanticObjectId


class SceneService:
    @staticmethod
    async def create_scene(
        data: SceneCreate,
        created_by: Optional[str] = None,
    ) -> Scene:
        existing = await Scene.find_one(
            Scene.code == data.code, Scene.tenant_id == data.tenant_id
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"场景代号 '{data.code}' 已存在",
            )
        payload = data.model_dump(exclude_none=True)
        payload["created_by"] = created_by
        scene = Scene(**payload)
        await scene.insert()
        return scene

    @staticmethod
    async def get_scene_by_code(
        code: str, tenant_id: PydanticObjectId
    ) -> Optional[Scene]:
        return await Scene.find_one(Scene.code == code, Scene.tenant_id == tenant_id)

    @staticmethod
    async def get_scene(scene_id: PydanticObjectId) -> Optional[Scene]:
        return await Scene.get(scene_id)

    @staticmethod
    async def list_scenes(
        tenant_id: PydanticObjectId, size: int = 20, current: int = 1, kw: str = ""
    ) -> PaginationModel[SceneRead]:
        filter_dict: dict = {}
        filter_dict["tenant_id"] = tenant_id
        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"code": {"$regex": keyword, "$options": "i"}},
            ]
        filter_dict["status"] = {"$ne": "DELETE"}
        total = await Scene.find(filter_dict).count()
        docs = (
            await Scene.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )

        items: List[SceneRead] = [SceneRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_scene(
        scene_id: PydanticObjectId, data: SceneUpdate
    ) -> Optional[Scene]:
        perm = await Scene.get(scene_id)
        if not perm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="场景未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await perm.set(update_data)
        return perm

    @staticmethod
    async def delete_scene(scene_id: PydanticObjectId) -> bool:
        perm = await Scene.get(scene_id)
        if not perm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="场景未找到"
            )
        await perm.set({"status": "DELETE"})
        return True
