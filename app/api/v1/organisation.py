from fastapi import APIRouter, Depends, HTTPException, Query, Path, Body
from typing import Any
from app.schemas.organisation_schema import (
    OrganisationCreate,
    OrganisationRead,
    OrganisationUpdate,
)
from app.schemas.response import ResponseModel
from app.services.organisation_service import OrganisationService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId

router = APIRouter(prefix="/organisation", tags=["客户管理"])


@router.get(
    "/stats",
    summary="客户统计",
    description="返回客户数",
    response_model=ResponseModel[dict],
)
async def get_organisation_stats(
    user=Depends(require_permissions("organisation:list")),
):
    try:
        stats = await OrganisationService.stats(org_id=user.organisation_id)
        return ResponseModel.ok(stats)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/",
    summary="新增客户",
    description="新增客户。权限要求：`organisation:add`",
    response_model=ResponseModel[OrganisationRead],
    dependencies=[Depends(require_permissions("organisation:add"))],
)
async def create_organisation(data: OrganisationCreate):
    try:
        org = await OrganisationService.create_org(data)
        return ResponseModel.ok(org)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询客户列表",
    description="支持关键字筛选，返回分页结构。权限要求：`organisation:list`",
    response_model=ResponseModel[Any],
)
async def list_organisations(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    user=Depends(require_permissions("organisation:list")),
):
    try:
        data = await OrganisationService.list_orgs(
            size=size, current=current, kw=kw, org_id=user.organisation_id
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{org_id}",
    summary="客户详情",
    description="根据指定客户id返回客户所有信息。权限要求：`organisation:read`",
    response_model=ResponseModel[OrganisationRead],
    dependencies=[Depends(require_permissions("organisation:read"))],
)
async def get_organisation(
    org_id: PydanticObjectId = Path(
        ...,
        description="客户id",
        example="64b2f9a8d65f9a0012345678",
    ),
):
    try:
        org = await OrganisationService.get_org(org_id)
        return ResponseModel.ok(org)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{org_id}",
    summary="修改客户信息",
    description="修改指定客户信息。权限要求：`organisation:update`",
    response_model=ResponseModel[OrganisationRead],
    dependencies=[Depends(require_permissions("organisation:update"))],
)
async def update_organisation(
    org_id: PydanticObjectId = Path(
        ...,
        description="客户id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: OrganisationUpdate = Body(
        ...,
        description="要修改的客户信息",
    ),
):
    try:
        org = await OrganisationService.update_org(org_id, data)
        return ResponseModel.ok(org)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))
