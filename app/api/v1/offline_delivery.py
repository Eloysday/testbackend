from typing import Optional

from beanie import PydanticObjectId
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from app.api.v1.auth import current_active_user
from app.core.dal import get_tenant_id, get_tenant_id_or_None
from app.core.permissions import require_permissions
from app.models.user import User
from app.schemas.offline_delivery_schema import (
    OfflineDeliveryCreateRequest,
    OfflineDeliveryHistoryItem,
    OfflineDeliveryPreviewRead,
    OfflineDeliveryRead,
    OfflineDeliveryRecordRead,
    OfflineDeliveryTaskListItem,
)
from app.schemas.response import PaginationModel, ResponseModel
from app.services.offline_delivery_service import OfflineDeliveryService

router = APIRouter(prefix="/offline_delivery", tags=["线下交付"])


@router.get(
    "/tasks",
    response_model=ResponseModel[PaginationModel[OfflineDeliveryTaskListItem]],
    dependencies=[Depends(require_permissions("delivery:list"))],
    summary="评测合格任务数据池",
)
async def list_available_tasks(
    current: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=200),
    out_task_id: Optional[str] = Query(None, description="任务ID"),
    name: Optional[str] = Query(None, description="任务名称"),
    scene_name: Optional[str] = Query(None, description="场景名称"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await OfflineDeliveryService.list_available_tasks(
            tenant_id=tenant_id,
            current=current,
            size=size,
            out_task_id=out_task_id,
            name=name,
            scene_name=scene_name,
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/history_orders",
    response_model=ResponseModel[PaginationModel[OfflineDeliveryHistoryItem]],
    dependencies=[Depends(require_permissions("delivery:list"))],
    summary="历史交付订单列表",
)
async def list_history_orders(
    current: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=200),
    company: Optional[str] = Query(None),
    mobile: Optional[str] = Query(None),
    order_id: Optional[str] = Query(None),
    created_by: Optional[str] = Query(None),
    default_company: Optional[str] = Query(None),
    default_mobile: Optional[str] = Query(None),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await OfflineDeliveryService.list_history_orders(
            tenant_id=tenant_id,
            current=current,
            size=size,
            company=company,
            mobile=mobile,
            order_id=order_id,
            created_by=created_by,
            default_company=default_company,
            default_mobile=default_mobile,
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/preview",
    response_model=ResponseModel[OfflineDeliveryPreviewRead],
    dependencies=[Depends(require_permissions("delivery:preview"))],
    summary="线下交付去重预检查",
)
async def preview_offline_delivery(
    request: OfflineDeliveryCreateRequest,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        request.tenant_id = tenant_id or request.tenant_id
        if not request.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        result = await OfflineDeliveryService.preview(request.tenant_id, request)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e), code=500)


@router.post(
    "/",
    response_model=ResponseModel[OfflineDeliveryRead],
    dependencies=[Depends(require_permissions("delivery:add"))],
    summary="创建线下交付订单",
)
async def create_offline_delivery(
    request: OfflineDeliveryCreateRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(current_active_user),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        request.tenant_id = tenant_id or request.tenant_id
        if not request.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        result = await OfflineDeliveryService.create(
            tenant_id=request.tenant_id,
            request=request,
            created_by=current_user.email,
            background_tasks=background_tasks,
        )
        return ResponseModel.ok(result, msg="线下交付任务已创建，后台正在处理")
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e), code=500)


@router.get(
    "/{delivery_id}",
    response_model=ResponseModel[OfflineDeliveryRead],
    dependencies=[Depends(require_permissions("delivery:read"))],
    summary="线下交付订单详情",
)
async def get_offline_delivery(
    delivery_id: PydanticObjectId,
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await OfflineDeliveryService.get_by_id(delivery_id, tenant_id)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e), code=500)


@router.get(
    "/by-order/{order_id}",
    response_model=ResponseModel[OfflineDeliveryRead],
    dependencies=[Depends(require_permissions("delivery:read"))],
    summary="按订单编号查询线下交付订单",
)
async def get_offline_delivery_by_order_id(
    order_id: str,
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await OfflineDeliveryService.get_by_order_id(order_id, tenant_id)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e), code=500)


@router.get(
    "/",
    response_model=ResponseModel[PaginationModel[OfflineDeliveryRead]],
    dependencies=[Depends(require_permissions("delivery:list"))],
    summary="线下交付订单分页列表",
)
async def list_offline_deliveries(
    current: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    company: Optional[str] = Query(None),
    mobile: Optional[str] = Query(None),
    order_id: Optional[str] = Query(None),
    email: Optional[str] = Query(None),
    created_by: Optional[str] = Query(None),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await OfflineDeliveryService.list_deliveries(
            tenant_id=tenant_id,
            current=current,
            size=size,
            company=company,
            mobile=mobile,
            order_id=order_id,
            email=email,
            created_by=created_by,
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e), code=500)


@router.get(
    "/{delivery_id}/records",
    response_model=ResponseModel[PaginationModel[OfflineDeliveryRecordRead]],
    dependencies=[Depends(require_permissions("delivery:list"))],
    summary="线下交付明细分页列表",
)
async def list_offline_delivery_records(
    delivery_id: PydanticObjectId,
    current: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    out_task_id: Optional[str] = Query(None),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await OfflineDeliveryService.list_records(
            delivery_id=delivery_id,
            tenant_id=tenant_id,
            current=current,
            size=size,
            out_task_id=out_task_id,
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e), code=500)
