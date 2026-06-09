from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from beanie import PydanticObjectId
from app.services.device_service import DeviceService
from app.core.auth_deps import require_admin
from app.schemas.response import ResponseModel, PaginationModel
from app.schemas.device_schema import DeviceCreate, DeviceUpdate, DeviceResponse, DeviceStatsResponse

router = APIRouter(prefix="/device", tags=["设备管理"])


@router.post("/", response_model=ResponseModel[DeviceResponse])
async def create_device(data: DeviceCreate = Body(...)):
    result = await DeviceService.create_device(data)
    return ResponseModel.ok(data=result)


@router.get("/", response_model=ResponseModel[PaginationModel[DeviceResponse]])
async def list_devices(
    current: int = Query(1, ge=1, description="页码"),
    size: int = Query(20, ge=1, le=100, description="每页数量"),
    tenant_id: str = Query(None, description="租户ID"),
    kw: str = Query("", description="搜索关键字，模糊匹配设备序列号和设备名称"),
    model_name: str = Query(None, description="设备型号名称筛选"),
    status: str = Query(None, description="设备状态筛选，如：使用中、报废"),
):
    result = await DeviceService.list_devices(
        size=size,
        current=current,
        tenant_id=tenant_id,
        kw=kw,
        model_name=model_name,
        status=status,
    )
    return ResponseModel.ok(data=result)


@router.put("/{device_id}", response_model=ResponseModel[DeviceResponse])
async def update_device(
    device_id: PydanticObjectId = Path(..., description="设备ID"),
    data: DeviceUpdate = Body(...),
):
    result = await DeviceService.update_device(device_id, data)
    if not result:
        raise HTTPException(status_code=404, detail="设备不存在")
    return ResponseModel.ok(data=result)


@router.delete("/{device_id}", response_model=ResponseModel[str])
async def delete_device(
    device_id: PydanticObjectId = Path(..., description="设备ID"),
    _admin: None = Depends(require_admin),
):
    success = await DeviceService.delete_device(device_id)
    if not success:
        raise HTTPException(status_code=404, detail="设备不存在")
    return ResponseModel.ok(data="删除成功")


@router.get("/stats", response_model=ResponseModel[DeviceStatsResponse])
async def get_device_stats(tenant_id: str = Query(None, description="租户ID")):
    result = await DeviceService.get_device_stats(tenant_id=tenant_id)
    return ResponseModel.ok(data=result)
