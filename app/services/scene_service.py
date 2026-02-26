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


class SceneService:
    @staticmethod
    async def create_scene(data: SceneCreate) -> Scene:
        existing = await Scene.find_one(Scene.code == data.code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"场景代号 '{data.code}' 已存在",
            )
        scene = Scene(
            code=data.code,
            name=data.name,
        )
        await scene.insert()
        return scene

    @staticmethod
    async def get_scene_by_code(code: str) -> Optional[Scene]:
        return await Scene.find_one(Scene.code == code)

    @staticmethod
    async def list_scenes(
        size: int = 20, current: int = 1, kw: str = ""
    ) -> PaginationModel[SceneRead]:
        filter_dict: dict = {}
        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"code": {"$regex": kw.strip(), "$options": "i"}},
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
    async def update_scene(code: str, data: SceneUpdate) -> Optional[Scene]:
        perm = await Scene.find_one(Scene.code == code)
        if not perm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="场景未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await perm.set(update_data)
        return perm

    @staticmethod
    async def delete_scene(code: str) -> bool:
        perm = await Scene.find_one(Scene.code == code)
        if not perm:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="场景未找到"
            )
        await perm.set({"status": "DELETE"})
        return True
