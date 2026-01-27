from typing import Any, Optional
from fastapi import APIRouter, Depends, Query, Path, Body
from app.schemas.device_schema import (
    DeviceCreate,
    DeviceUpdate,
    DeviceRead,
    DeviceMqttCredentials,
)
from app.services.device_service import DeviceService
from beanie import PydanticObjectId
from app.api.v1.auth import current_active_user
from app.schemas.response import ResponseModel
from app.core.permissions import require_permissions

router = APIRouter(prefix="/device", tags=["设备管理"])


@router.get(
    "/stats",
    summary="设备统计",
    description="返回设备总数、在线数、离线数",
    response_model=ResponseModel[dict],
)
async def get_device_stats(user=Depends(current_active_user)):
    try:
        stats = await DeviceService.stats_devices(
            offline_threshold_minutes=3, org_id=user.organisation_id
        )
        return ResponseModel.ok(stats)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/",
    summary="新增设备",
    description="创建新设备。权限要求：`device:add`",
    response_model=ResponseModel[DeviceRead],
)
async def create_device(
    data: DeviceCreate, user=Depends(require_permissions("device:add"))
):
    try:
        device = await DeviceService.create_device(data)
        return ResponseModel.ok(device)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询设备列表",
    description="支持关键字、设备型号筛选，返回分页结构。权限要求：`device:list`",
    response_model=ResponseModel[Any],
)
async def list_devices(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    device_type: Optional[str] = Query(
        None, description="设备型号，精确匹配；不传则查询全部"
    ),
    device_status: Optional[str] = Query(
        None, description="设备状态，精确匹配；不传则查询全部"
    ),
    online: Optional[bool] = Query(
        None, description="设备在线状态，精确匹配；不传则查询全部"
    ),
    user=Depends(require_permissions("device:list")),
):
    try:
        data = await DeviceService.list_devices(
            size=size,
            current=current,
            kw=kw,
            device_type=device_type,
            device_status=device_status,
            online=online,
            org_id=user.organisation_id,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选设备",
    description="支持关键字、设备型号、客户筛选，返回分页结构。权限要求：`device:list`",
    response_model=ResponseModel[Any],
)
async def filter_devices(
    current: int = Query(1, ge=1, description="第几页"),
    size: int = Query(20, ge=1, le=200, description="每页条数"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配 SN/名称等"),
    device_type: Optional[str] = Query(None, description="设备型号"),
    organisation_id: Optional[str] = Query(None, description="所属组织 ID"),
    user=Depends(require_permissions("device:list")),  # 复用权限
):
    """
    根据关键词、设备型号、组织 ID 筛选设备，仅返回 SN 与名称
    """
    try:
        data = await DeviceService.filter_devices(
            current=current,
            size=size,
            kw=kw,
            device_type=device_type,
            organisation_id=organisation_id,
            org_id=user.organisation_id,  # 如果只想看本组织数据，保留这一行
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{device_id}",
    summary="设备详情",
    description="根据指定设备id返回设备所有信息。权限要求：`device:read`",
    response_model=ResponseModel[DeviceRead],
)
async def get_device(
    device_id: PydanticObjectId = Path(
        ...,
        description="设备id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("device:read")),
):
    try:
        device = await DeviceService.get_device(device_id)
        if not device:
            return ResponseModel.err("Device not found")
        return ResponseModel.ok(device)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/mqtt_credential/{device_id}",
    summary="设备mqtt账户",
    description="根据指定设备id返回设备mqtt账户。权限要求：`device:mqtt`",
    response_model=ResponseModel[DeviceMqttCredentials],
)
async def get_device_mqtt_credentials(
    device_id: PydanticObjectId = Path(
        ...,
        description="设备id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("device:mqtt")),
):
    try:
        device = await DeviceService.get_device_mqtt_credential(device_id)
        if not device:
            return ResponseModel.err("Device not found")
        return ResponseModel.ok(device)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{device_id}",
    summary="修改设备信息",
    description="修改指定设备信息。权限要求：`device:update`",
    response_model=ResponseModel[DeviceRead],
)
async def update_device(
    device_id: PydanticObjectId = Path(
        ...,
        description="设备id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: DeviceUpdate = Body(
        ...,
        description="要修改的设备信息",
    ),
    user=Depends(require_permissions("device:update")),
):
    try:
        device = await DeviceService.update_device(device_id, data)
        if not device:
            return ResponseModel.err("Device not found")
        return ResponseModel.ok(device)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{device_id}",
    summary="删除设备",
    description="删除指定设备。权限要求：`device:delete`",
    response_model=ResponseModel[str],
)
async def delete_device(
    device_id: PydanticObjectId = Path(
        ...,
        description="设备id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("device:delete")),
):
    try:
        r = await DeviceService.delete_device(device_id)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("Device not found")
    except Exception as e:
        return ResponseModel.err(str(e))
