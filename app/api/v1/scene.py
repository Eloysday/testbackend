from fastapi import APIRouter, Depends, Query, Path, Body
from app.schemas.scene_schema import (
    SceneCreate,
    SceneRead,
    SceneUpdate,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.scene_service import SceneService
from app.core.permissions import require_permissions

router = APIRouter(prefix="/scene", tags=["场景管理"])


@router.post(
    "/",
    summary="新增场景",
    description="创建新场景。场景要求：`scene:add`",
    response_model=ResponseModel[SceneRead],
    dependencies=[Depends(require_permissions("scene:add"))],
)
async def create_scene(data: SceneCreate):
    try:
        perm = await SceneService.create_scene(data)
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
):
    try:
        perms = await SceneService.list_scenes(size=size, current=current, kw=kw)
        return ResponseModel.ok(perms)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{code}",
    summary="场景详情",
    description="根据指定场景代号返回场景所有信息。场景要求：`scene:read`",
    response_model=ResponseModel[SceneRead],
    dependencies=[Depends(require_permissions("scene:read"))],
)
async def get_scene(
    code: str = Path(
        ...,
        description="场景代号",
        example="O",
    ),
):
    try:
        perm = await SceneService.get_scene_by_code(code)
        if not perm:
            return ResponseModel.err("场景未找到")
        return ResponseModel.ok(perm)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{code}",
    summary="修改场景信息",
    description="修改指定场景信息。场景要求：`scene:update`",
    response_model=ResponseModel[SceneRead],
    dependencies=[Depends(require_permissions("scene:update"))],
)
async def update_scene(
    code: str = Path(
        ...,
        description="场景代号",
        example="O",
    ),
    data: SceneUpdate = Body(
        ...,
        description="要修改的场景信息",
    ),
):
    try:
        updated = await SceneService.update_scene(code, data)
        if not updated:
            return ResponseModel.err("场景未找到")
        return ResponseModel.ok(updated)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{code}",
    summary="删除场景",
    description="删除指定场景。场景要求：`scene:delete`",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("scene:delete"))],
)
async def delete_scene(
    code: str = Path(
        ...,
        description="场景代号",
        example="O",
    ),
):
    try:
        ok = await SceneService.delete_scene(code)
        if not ok:
            return ResponseModel.err("场景未找到")
        return ResponseModel.ok({"deleted": True})
    except Exception as e:
        return ResponseModel.err(str(e))
