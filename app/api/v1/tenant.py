from fastapi import APIRouter, Depends, HTTPException, Query, Path, Body
from app.schemas.tenant_schema import (
    TenantCreate,
    TenantRead,
    TenantUpdate,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.tenant_service import TenantService
from app.models.tenant import Tenant
from app.core.permissions import require_permissions
from app.models.user import User
from beanie import PydanticObjectId
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/tenant", tags=["组织管理"])


@router.post(
    "/",
    summary="新增组织",
    description="新增组织。权限要求：`tenant:add`",
    response_model=ResponseModel[TenantRead],
    dependencies=[Depends(require_permissions("tenant:add"))],
)
async def create_tenant(data: TenantCreate):
    try:
        tenant = await TenantService.create_tenant(data)
        return ResponseModel.ok(tenant)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/",
    summary="分页查询组织列表",
    description="支持关键字筛选，返回分页结构。权限要求：`tenant:list`",
    response_model=ResponseModel[PaginationModel[TenantRead]],
)
async def list_tenants(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    user=Depends(require_permissions("tenant:list")),
):
    try:
        data = await TenantService.list_tenants(size=size, current=current, kw=kw)
        return ResponseModel.ok(data)
    except Exception:
        raise


@router.get(
    "/selectable",
    summary="可选组织列表",
    description="供前端组织菜单使用，支持关键字筛选，不分页，最多返回20条。权限要求：`tenant:menu`，且当前用户不能已绑定组织。",
    response_model=ResponseModel[list[FilterOption]],
)
async def selectable_tenants(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配组织名称/代号/备注"),
    user: User = Depends(require_permissions("tenant:menu")),
):
    try:
        if getattr(user, "tenant_id", None) is not None:
            raise HTTPException(status_code=403, detail="当前用户不允许选择组织")
        filter_dict = {"status": {"$ne": "DELETE"}}
        filter_dict.update(
            FilterOptionService.keyword_filter(kw, ["name", "code", "remark"])
        )
        docs = (
            await Tenant.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                tenant,
                label=(f"{tenant.name}({tenant.code})" if tenant.code else tenant.name),
                name=tenant.name,
                code=tenant.code,
                extra={"status": tenant.status, "remark": tenant.remark},
            )
            for tenant in docs
        ]
        return ResponseModel.ok(items)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/filter",
    summary="快速筛选组织",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`tenant:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_tenants(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配组织名称/代号/备注"),
    user=Depends(require_permissions("tenant:filter")),
):
    try:
        filter_dict = {"status": {"$ne": "DELETE"}}
        filter_dict.update(
            FilterOptionService.keyword_filter(kw, ["name", "code", "remark"])
        )
        docs = (
            await Tenant.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                tenant,
                label=(f"{tenant.name}({tenant.code})" if tenant.code else tenant.name),
                name=tenant.name,
                code=tenant.code,
                extra={"status": tenant.status, "remark": tenant.remark},
            )
            for tenant in docs
        ]
        return ResponseModel.ok(items)
    except Exception:
        raise


@router.get(
    "/{tenant_id}",
    summary="组织详情",
    description="根据指定组织id返回组织所有信息。权限要求：`tenant:read`",
    response_model=ResponseModel[TenantRead],
    dependencies=[Depends(require_permissions("tenant:read"))],
)
async def get_tenant(
    tenant_id: PydanticObjectId = Path(
        ...,
        description="组织id",
        example="64b2f9a8d65f9a0012345678",
    ),
):
    try:
        tenant = await TenantService.get_tenant(tenant_id)
        return ResponseModel.ok(tenant)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/{tenant_id}",
    summary="修改组织信息",
    description="修改指定组织信息。权限要求：`tenant:update`",
    response_model=ResponseModel[TenantRead],
    dependencies=[Depends(require_permissions("tenant:update"))],
)
async def update_tenant(
    tenant_id: PydanticObjectId = Path(
        ...,
        description="组织id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: TenantUpdate = Body(
        ...,
        description="要修改的组织信息",
    ),
):
    try:
        tenant = await TenantService.update_tenant(tenant_id, data)
        return ResponseModel.ok(tenant)
    except HTTPException:
        raise
    except Exception:
        raise


@router.delete(
    "/{tenant_id}",
    summary="删除组织",
    description="删除指定组织。权限要求：`tenant:delete`",
    response_model=ResponseModel[str],
)
async def delete_tenant(
    tenant_id: PydanticObjectId = Path(
        ...,
        description="组织id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("tenant:delete")),
):
    try:
        r = await TenantService.delete_tenant(tenant_id)
        if r:
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="tenant not found")
    except Exception:
        raise
