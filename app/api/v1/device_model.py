from typing import Optional
from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from app.schemas.device_model_schema import (
    DeviceModelCreate,
    DeviceModelUpdate,
    DeviceModelResponse,
)
from app.services.device_model_service import DeviceModelService
from app.core.permissions import require_permissions
from app.schemas.response import ResponseModel, PaginationModel
from beanie import PydanticObjectId

router = APIRouter(prefix="/device-model", tags=["设备型号管理"])


@router.post(
    "/",
    summary="创建设备型号",
    description="创建设备型号，支持配置 URDF 偏移参数和配件关联\n\n权限：device_model:add",
    response_model=ResponseModel[DeviceModelResponse],
    dependencies=[Depends(require_permissions("device_model:add"))],
)
async def create_device_model(
    data: DeviceModelCreate = Body(..., description="设备型号信息"),
):
    try:
        device_model = await DeviceModelService.create_device_model(data)
        return ResponseModel.ok(device_model)
    except Exception:
        raise


@router.get(
    "/",
    summary="分页查询设备型号列表",
    description="支持关键字搜索和类型筛选，返回分页结构，列表包含完整信息\n\n权限：device_model:list",
    response_model=ResponseModel[PaginationModel[DeviceModelResponse]],
    dependencies=[Depends(require_permissions("device_model:list"))],
)
async def list_device_models(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配型号名称", example="Pro"),
    type_name: Optional[str] = Query(None, description="设备类型名称筛选", example="Pro 全功能版"),
):
    try:
        data = await DeviceModelService.list_device_models(
            size=size,
            current=current,
            kw=kw,
            type_name=type_name,
        )
        return ResponseModel.ok(data)
    except Exception:
        raise


@router.put(
    "/{device_model_id}",
    summary="修改设备型号信息",
    description="修改指定设备型号信息（model_name 不可修改），支持更新 URDF 偏移配置和配件关联\n\n权限：device_model:update",
    response_model=ResponseModel[DeviceModelResponse],
    dependencies=[Depends(require_permissions("device_model:update"))],
)
async def update_device_model(
    device_model_id: PydanticObjectId = Path(
        ...,
        description="设备型号ID",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: DeviceModelUpdate = Body(
        ...,
        description="要修改的设备型号信息",
    ),
):
    try:
        device_model = await DeviceModelService.update_device_model(
            device_model_id, data
        )
        if not device_model:
            raise HTTPException(status_code=404, detail="DeviceModel not found")
        return ResponseModel.ok(device_model)
    except Exception:
        raise


@router.delete(
    "/{device_model_id}",
    summary="删除设备型号",
    description="删除指定设备型号。如果型号已被设备引用，则无法删除，返回关联信息\n\n权限：device_model:delete",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("device_model:delete"))],
)
async def delete_device_model(
    device_model_id: PydanticObjectId = Path(
        ...,
        description="设备型号ID",
        example="64b2f9a8d65f9a0012345678",
    ),
):
    try:
        result = await DeviceModelService.delete_device_model(device_model_id)
        if not result["success"]:
            if "设备型号不存在" in result["detail"]:
                raise HTTPException(status_code=404, detail=result["detail"])
            else:
                return ResponseModel.ok(result)
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise
