from typing import Optional
from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from app.schemas.accessory_schema import (
    AccessoryCreate,
    AccessoryUpdate,
    AccessoryResponse,
)
from app.services.accessory_service import AccessoryService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from app.schemas.response import ResponseModel, PaginationModel

router = APIRouter(prefix="/accessory", tags=["配件管理"])


@router.post(
    "/",
    summary="新增配件",
    description="创建新配件（相机或夹爪）\n\n权限：accessory:add",
    response_model=ResponseModel[AccessoryResponse],
    dependencies=[Depends(require_permissions("accessory:add"))],
)
async def create_accessory(
    data: AccessoryCreate = Body(..., description="配件信息"),
):
    try:
        accessory = await AccessoryService.create_accessory(data)
        return ResponseModel.ok(accessory)
    except Exception:
        raise


@router.get(
    "/",
    summary="分页查询配件列表",
    description="支持关键字和类型筛选，返回分页结构，列表包含完整信息\n\n权限：accessory:list",
    response_model=ResponseModel[PaginationModel[AccessoryResponse]],
    dependencies=[Depends(require_permissions("accessory:list"))],
)
async def list_accessories(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配配件名称和备注", example="相机"),
    accessory_type: Optional[str] = Query(None, description="配件类型：camera=相机，gripper=夹爪", example="camera"),
):
    try:
        data = await AccessoryService.list_accessories(
            size=size,
            current=current,
            kw=kw,
            accessory_type=accessory_type,
        )
        return ResponseModel.ok(data)
    except Exception:
        raise


@router.put(
    "/{accessory_id}",
    summary="修改配件信息",
    description="修改指定配件信息\n\n权限：accessory:update",
    response_model=ResponseModel[AccessoryResponse],
    dependencies=[Depends(require_permissions("accessory:update"))],
)
async def update_accessory(
    accessory_id: PydanticObjectId = Path(
        ...,
        description="配件id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: AccessoryUpdate = Body(
        ...,
        description="要修改的配件信息",
    ),
):
    try:
        accessory = await AccessoryService.update_accessory(accessory_id, data)
        if not accessory:
            raise HTTPException(status_code=404, detail="Accessory not found")
        return ResponseModel.ok(accessory)
    except Exception:
        raise


@router.delete(
    "/{accessory_id}",
    summary="删除配件",
    description="删除指定配件。如果配件已被设备型号引用，则无法删除，返回关联信息\n\n权限：accessory:delete",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("accessory:delete"))],
)
async def delete_accessory(
    accessory_id: PydanticObjectId = Path(
        ...,
        description="配件id",
        example="64b2f9a8d65f9a0012345678",
    ),
):
    try:
        result = await AccessoryService.delete_accessory(accessory_id)
        if not result["success"]:
            if "配件不存在" in result["detail"]:
                raise HTTPException(status_code=404, detail=result["detail"])
            # 被设备型号引用，无法删除
            raise HTTPException(status_code=400, detail=result["detail"])
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise