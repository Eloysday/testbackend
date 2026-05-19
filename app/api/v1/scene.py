from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from app.schemas.scene_schema import (
    SceneCreate,
    SceneRead,
    SceneUpdate,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.scene_service import SceneService
from app.models.scene import Scene
from app.core.permissions import require_permissions
from app.core.dal import get_tenant_id, get_tenant_id_or_None
from beanie import PydanticObjectId
from typing import Optional
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/scene", tags=["场景管理"])


@router.post(
    "/",
    summary="新增场景",
    description="创建新场景。场景要求：`scene:add`",
    response_model=ResponseModel[SceneRead],
)
async def create_scene(
    data: SceneCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("scene:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        perm = await SceneService.create_scene(
            data,
            created_by=getattr(user, "email", None),
        )
        return ResponseModel.ok(perm)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询场景列表",
    description="支持关键字筛选，返回分页结构。场景要求：`scene:list`",
    response_model=ResponseModel[PaginationModel[SceneRead]],
    dependencies=[Depends(require_permissions("scene:list"))],
)
async def list_scenes(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="create"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        perms = await SceneService.list_scenes(
            tenant_id=tenant_id, size=size, current=current, kw=kw
        )
        return ResponseModel.ok(perms)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选场景",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`scene:filter`",
    response_model=ResponseModel[list[FilterOption]],
    dependencies=[Depends(require_permissions("scene:filter"))],
)
async def filter_scenes(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配场景代号/名称"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        filter_dict = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        filter_dict.update(FilterOptionService.keyword_filter(kw, ["code", "name"]))
        docs = (
            await Scene.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                scene,
                label=f"{scene.code} {scene.name}",
                value=scene.code,
                name=scene.name,
                code=scene.code,
                extra={"status": scene.status},
            )
            for scene in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{scene_id}",
    summary="场景详情",
    description="根据指定场景代号返回场景所有信息。场景要求：`scene:read`",
    response_model=ResponseModel[SceneRead],
    dependencies=[Depends(require_permissions("scene:read"))],
)
async def get_scene(
    scene_id: PydanticObjectId = Path(
        ...,
        description="场景id",
        example="64b2f9a8d65f9a0012345678",
    ),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        perm = await SceneService.get_scene(scene_id)
        if not perm:
            return ResponseModel.err("场景未找到")
        return ResponseModel.ok(perm)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{scene_id}",
    summary="修改场景信息",
    description="修改指定场景信息。场景要求：`scene:update`",
    response_model=ResponseModel[SceneRead],
    dependencies=[Depends(require_permissions("scene:update"))],
)
async def update_scene(
    scene_id: PydanticObjectId = Path(
        ...,
        description="场景id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: SceneUpdate = Body(
        ...,
        description="要修改的场景信息",
    ),
):
    try:
        updated = await SceneService.update_scene(scene_id, data)
        if not updated:
            return ResponseModel.err("场景未找到")
        return ResponseModel.ok(updated)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{scene_id}",
    summary="删除场景",
    description="删除指定场景。场景要求：`scene:delete`",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("scene:delete"))],
)
async def delete_scene(
    scene_id: PydanticObjectId = Path(
        ...,
        description="场景id",
        example="64b2f9a8d65f9a0012345678",
    ),
):
    try:
        ok = await SceneService.delete_scene(scene_id)
        if not ok:
            return ResponseModel.err("场景未找到")
        return ResponseModel.ok({"deleted": True})
    except Exception as e:
        return ResponseModel.err(str(e))
