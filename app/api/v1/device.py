from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from beanie import PydanticObjectId
from app.services.device_service import DeviceService
from app.core.permissions import require_permissions
from app.core.dal import get_tenant_id_or_None
from app.schemas.response import ResponseModel, PaginationModel
from app.schemas.device_schema import DeviceCreate, DeviceUpdate, DeviceResponse, DeviceStatsResponse

router = APIRouter(prefix="/device", tags=["设备管理"])


@router.post("/", response_model=ResponseModel[DeviceResponse], dependencies=[Depends(require_permissions("device:add"))])
async def create_device(
    data: DeviceCreate = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id_or_None),
):
    # 优先使用数据中的 tenant_id，其次使用用户绑定的租户ID
    if not data.tenant_id:
        data.tenant_id = str(tenant_id) if tenant_id else None

    result = await DeviceService.create_device(data)
    return ResponseModel.ok(data=result)


@router.get("/", response_model=ResponseModel[PaginationModel[DeviceResponse]], dependencies=[Depends(require_permissions("device:list"))])
async def list_devices(
    current: int = Query(1, ge=1, description="页码"),
    size: int = Query(20, ge=1, le=100, description="每页数量"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id_or_None),
    kw: str = Query("", description="搜索关键字，模糊匹配设备序列号和设备名称"),
    model_name: str = Query(None, description="设备型号名称筛选"),
    device_status: str = Query(None, description="设备状态筛选，如：使用中、报废"),
):
    result = await DeviceService.list_devices(
        size=size,
        current=current,
        tenant_id=str(tenant_id) if tenant_id else None,
        kw=kw,
        model_name=model_name,
        device_status=device_status,
    )
    return ResponseModel.ok(data=result)


@router.put("/{device_id}", response_model=ResponseModel[DeviceResponse], dependencies=[Depends(require_permissions("device:update"))])
async def update_device(
    device_id: PydanticObjectId = Path(..., description="设备ID"),
    data: DeviceUpdate = Body(...),
):
    result = await DeviceService.update_device(device_id, data)
    if not result:
        raise HTTPException(status_code=404, detail="设备不存在")
    return ResponseModel.ok(data=result)


@router.delete("/{device_id}", response_model=ResponseModel[str], dependencies=[Depends(require_permissions("device:delete"))])
async def delete_device(
    device_id: PydanticObjectId = Path(..., description="设备ID"),
):
    success = await DeviceService.delete_device(device_id)
    if not success:
        raise HTTPException(status_code=404, detail="设备不存在")
    return ResponseModel.ok(data="删除成功")


@router.get("/stats", response_model=ResponseModel[DeviceStatsResponse], dependencies=[Depends(require_permissions("device:stats"))])
async def get_device_stats(
    tenant_id: PydanticObjectId = Depends(get_tenant_id_or_None),
):
    result = await DeviceService.get_device_stats(
        tenant_id=str(tenant_id) if tenant_id else None
    )
    return ResponseModel.ok(data=result)
