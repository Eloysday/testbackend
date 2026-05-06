from typing import Optional, List
from datetime import date
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from beanie import PydanticObjectId

from app.schemas.delivery_schema import (
    DeliveryCreate,
    DeliveryRead,
    DeliveryUpdate,
    DeliveryPreview,
    DeliveryPreviewRequest,
    DeliveryRecordRead,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.core.dal import get_tenant_id, get_tenant_id_or_None
from app.api.v1.auth import current_active_user
from app.models.user import User
from app.services.delivery_service import DeliveryService
from app.services.tos_config_service import TOSConfigService
from app.core.permissions import require_permissions
from app.utils.tos_util2 import tos_delivery2, tos_rename_delivery, tos_delete_delivery
import asyncio

router = APIRouter(prefix="/delivery", tags=["交付管理"])


@router.get(
    "/test",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("xxx:xxx"))],
)
async def test():
    try:
        DELIVERY_ID = "DEL20260305010"
        tenant_id = PydanticObjectId("65e8f8f8b8b8b8b8b8b8b8b8")
        FOLDER_PATHS = [
            "all_raw_data/20260210/task_20260209K039_Add_water_to_the_small_bowl_2/background_01/multi_sessions_20260210_091401/session_010",
            "all_raw_data/20260129/task_20250128O023_Transfer_and_align_the_water_cup/background_01/multi_sessions_20260129_090045/session_002",
            "all_raw_data/20260129/task_20250128O023_Transfer_and_e_water_cup/background_01/multi_sessions_20260129_090045/session_002",
        ]
        products = [
            {
                "out_task_id": "20260209K039",
                "name": "擦杯子",
                "count": 100,
            },
            {
                "out_task_id": "20250128O023",
                "name": "擦杯子",
                "count": 100,
            },
        ]
        tos_config = await TOSConfigService.resolve_secret_config(tenant_id)
        r = await asyncio.to_thread(
            tos_delivery2, DELIVERY_ID, FOLDER_PATHS, tos_config, products, True
        )
        return ResponseModel.ok(r)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/test2",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("xxx:xxx"))],
)
async def test2():
    try:
        DELIVERY_ID = "DEL20260305010"
        tenant_id = PydanticObjectId("65e8f8f8b8b8b8b8b8b8b8b8")
        tos_config = await TOSConfigService.resolve_secret_config(tenant_id)
        r = await asyncio.to_thread(tos_rename_delivery, DELIVERY_ID, tos_config)
        return ResponseModel.ok(r)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/test3",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("xxx:xxx"))],
)
async def test3():
    try:
        DELIVERY_ID = "DEL20260305010"
        tenant_id = PydanticObjectId("65e8f8f8b8b8b8b8b8b8b8b8")
        tos_config = await TOSConfigService.resolve_secret_config(tenant_id)
        r = await asyncio.to_thread(tos_delete_delivery, DELIVERY_ID, tos_config)
        return ResponseModel.ok(r)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/",
    summary="创建交付单",
    description="创建交付单。权限要求：`delivery:add`",
    response_model=ResponseModel[DeliveryRead],
    dependencies=[Depends(require_permissions("delivery:add"))],
)
async def create_delivery(
    data: DeliveryCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    """创建交付订单（仅创建，不执行）"""
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")

        result = await DeliveryService.create_delivery(data)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"创建失败: {str(e)}", code=500)


@router.post(
    "/{delivery_id}/execute",
    summary="交付",
    description="交付。权限要求：`delivery:exec`",
    response_model=ResponseModel[DeliveryRead],
)
async def execute_delivery(
    delivery_id: PydanticObjectId,
    background_tasks: BackgroundTasks,
    update_data: DeliveryUpdate,
    is_zip: bool = Query(False, description="是否使用打包交付模式"),
    current_user: User = Depends(require_permissions("delivery:exec")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    """触发交付执行（后台任务）"""
    try:
        if tenant_id:
            update_data.tenant_id = tenant_id
        if not update_data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        # 验证订单归属租户（权限检查）
        delivery = await DeliveryService.get_delivery(delivery_id)
        if str(delivery.tenant_id) != str(update_data.tenant_id):
            raise HTTPException(status_code=403, detail="无权操作此订单")

        await DeliveryService.update_delivery(
            delivery_id, update_data, current_user.email
        )
        result = await DeliveryService.execute_delivery(
            delivery_id, background_tasks, current_user.email, is_zip
        )
        return ResponseModel.ok(result, msg="交付任务已提交后台执行")
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"执行失败: {str(e)}", code=500)


@router.post(
    "/preview",
    summary="去重预览",
    description="去重预览。权限要求：`delivery:preview`",
    response_model=ResponseModel[DeliveryPreview],
    dependencies=[Depends(require_permissions("delivery:preview"))],
)
async def preview_delivery(
    request: DeliveryPreviewRequest,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    """预览交付内容（独立接口，前端指定去重方式）"""
    try:
        if tenant_id:
            request.tenant_id = tenant_id
        if not request.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        result = await DeliveryService.preview_delivery(data=request)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"预览失败: {str(e)}", code=500)


@router.get(
    "/companies",
    summary="获取公司筛选列表",
    description="返回去重的公司名称列表，用于下拉筛选。支持关键字模糊搜索。权限要求：`delivery:list`",
    response_model=ResponseModel[List[str]],
    dependencies=[Depends(require_permissions("delivery:list"))],
)
async def get_company_list(
    limit: int = Query(20, ge=1, le=200, description="返回数量限制"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配公司名称"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        data = await DeliveryService.get_companies(
            tenant_id=tenant_id,
            keyword=kw,
            limit=limit,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/order_ids",
    summary="获取订单ID筛选列表",
    description="返回去重的订单ID列表，用于下拉筛选。支持关键字模糊搜索。权限要求：`delivery:list`",
    response_model=ResponseModel[List[str]],
    dependencies=[Depends(require_permissions("delivery:list"))],
)
async def get_order_id_list(
    limit: int = Query(50, ge=1, le=200, description="返回数量限制"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配订单ID"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        data = await DeliveryService.get_order_ids(
            tenant_id=tenant_id,
            keyword=kw,
            limit=limit,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/mobiles",
    summary="获取手机号筛选列表",
    description="返回去重的手机号列表，用于下拉筛选。支持关键字模糊搜索。权限要求：`delivery:list`",
    response_model=ResponseModel[List[str]],
    dependencies=[Depends(require_permissions("delivery:list"))],
)
async def get_mobile_list(
    limit: int = Query(50, ge=1, le=200, description="返回数量限制"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配手机号"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        data = await DeliveryService.get_mobiles(
            tenant_id=tenant_id,
            keyword=kw,
            limit=limit,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{delivery_id}",
    summary="交付详情",
    description="交付详情。权限要求：`delivery:read`",
    response_model=ResponseModel[DeliveryRead],
    dependencies=[Depends(require_permissions("delivery:read"))],
)
async def get_delivery(
    delivery_id: PydanticObjectId, tenant_id: PydanticObjectId = Depends(get_tenant_id)
):
    """根据ID获取交付详情"""
    try:
        result = await DeliveryService.get_delivery(delivery_id)
        if str(result.tenant_id) != str(tenant_id):
            raise HTTPException(status_code=403, detail="无权查看此订单")
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"查询失败: {str(e)}", code=500)


@router.get(
    "/by-order/{order_id}",
    summary="交付详情",
    description="交付详情。权限要求：`delivery:read`",
    response_model=ResponseModel[DeliveryRead],
    dependencies=[Depends(require_permissions("delivery:read"))],
)
async def get_delivery_by_order(
    order_id: str, tenant_id: PydanticObjectId = Depends(get_tenant_id)
):
    """根据订单ID获取交付详情"""
    try:
        result = await DeliveryService.get_delivery_by_order_id(order_id, tenant_id)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"查询失败: {str(e)}", code=500)


@router.get(
    "/",
    summary="分页查询交付列表",
    description="支持条件查询交付，返回分页结构。权限要求：`delivery:list`",
    response_model=ResponseModel[PaginationModel[DeliveryRead]],
    dependencies=[Depends(require_permissions("delivery:list"))],
)
async def list_deliveries(
    size: int = 20,
    current: int = 1,
    company: Optional[str] = None,
    mobile: Optional[str] = None,
    email: Optional[str] = None,
    delivery_status: Optional[str] = None,  # pending/running/success/failed
    status: Optional[str] = "NORMAL",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    """分页查询交付列表"""
    try:
        result = await DeliveryService.list_deliveries(
            size=size,
            current=current,
            company=company,
            mobile=mobile,
            email=email,
            delivery_status=delivery_status,
            status=status,
            tenant_id=tenant_id,
            start_date=start_date,
            end_date=end_date,
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(f"查询失败: {str(e)}", code=500)


@router.put(
    "/{delivery_id}",
    summary="修改交付",
    description="修改交付。权限要求：`delivery:update`",
    response_model=ResponseModel[DeliveryRead],
    dependencies=[Depends(require_permissions("delivery:update"))],
)
async def update_delivery(
    delivery_id: PydanticObjectId,
    update_data: DeliveryUpdate,
    current_user: User = Depends(current_active_user),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    """更新交付信息"""
    try:
        # 验证权限
        delivery = await DeliveryService.get_delivery(delivery_id)
        if str(delivery.tenant_id) != str(tenant_id):
            raise HTTPException(status_code=403, detail="无权修改此订单")

        result = await DeliveryService.update_delivery(
            delivery_id, update_data, current_user.email
        )
        return ResponseModel.ok(result, msg="更新成功")
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"更新失败: {str(e)}", code=500)


@router.delete(
    "/{delivery_id}",
    summary="删除交付",
    description="删除交付。权限要求：`delivery:delete`",
    response_model=ResponseModel[bool],
    dependencies=[Depends(require_permissions("delivery:delete"))],
)
async def delete_delivery(
    delivery_id: PydanticObjectId,
    current_user: User = Depends(current_active_user),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        delivery = await DeliveryService.get_delivery(delivery_id)
        if str(delivery.tenant_id) != str(tenant_id):
            raise HTTPException(status_code=403, detail="无权删除此订单")

        result = await DeliveryService.delete_delivery(delivery_id)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(f"删除失败: {str(e)}")


@router.get(
    "/{delivery_id}/records",
    summary="数据交付列表",
    description="数据交付列表。权限要求：`delivery:list`",
    response_model=ResponseModel[PaginationModel[DeliveryRecordRead]],
    dependencies=[Depends(require_permissions("delivery:list"))],
)
async def get_delivery_records(
    delivery_id: PydanticObjectId,
    size: int = 50,
    current: int = 1,
    product_id: Optional[str] = None,
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    """查询交付明细（DeliveryRecord列表）"""
    try:
        # 验证权限
        delivery = await DeliveryService.get_delivery(delivery_id)
        if str(delivery.tenant_id) != str(tenant_id):
            raise HTTPException(status_code=403, detail="无权查看此订单")

        result = await DeliveryService.get_delivery_records(
            delivery_id, size, current, product_id
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"查询明细失败: {str(e)}", code=500)


@router.post(
    "/{delivery_id}/retry-tos",
    summary="重试TOS发布",
    description="重试TOS发布。权限要求：`delivery:exec`",
    response_model=ResponseModel[DeliveryRead],
    dependencies=[Depends(require_permissions("delivery:exec"))],
)
async def retry_tos_publish(
    delivery_id: PydanticObjectId,
    background_tasks: BackgroundTasks,
    is_zip: bool = Query(True, description="是否使用打包交付模式"),
    out_task_id: Optional[str] = Query(
        None, description="指定商品ID/任务ID，仅重试该商品失败项"
    ),
    current_user: User = Depends(current_active_user),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    """重试TOS发布（针对之前TOS失败的情况）"""
    try:
        delivery = await DeliveryService.get_delivery(delivery_id)
        if str(delivery.tenant_id) != str(tenant_id):
            raise HTTPException(403, "无权操作此订单")

        result = await DeliveryService.retry_tos_delivery(
            delivery_id, background_tasks, current_user.email, is_zip, out_task_id
        )
        return ResponseModel.ok(result, msg="TOS重试任务已提交")
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(f"重试失败: {str(e)}", code=500)
