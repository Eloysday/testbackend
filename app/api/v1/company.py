from fastapi import APIRouter, Depends, HTTPException, Query, Path, Body
from app.schemas.company_schema import (
    CompanyCreate,
    CompanyRead,
    CompanyUpdate,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.company_service import CompanyService
from app.models.company import Company
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from app.core.dal import get_tenant_id, get_tenant_id_or_None
from typing import Optional
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService


router = APIRouter(prefix="/company", tags=["外包公司管理"])


@router.post(
    "/",
    summary="新增外包公司",
    description="新增外包公司。权限要求：`company:add`",
    response_model=ResponseModel[CompanyRead],
)
async def create_company(
    data: CompanyCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("company:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        company = await CompanyService.create_company(
            data,
            created_by=getattr(user, "email", None),
        )
        return ResponseModel.ok(company)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询外包公司列表",
    description="支持关键字筛选，返回分页结构。权限要求：`company:list`",
    response_model=ResponseModel[PaginationModel[CompanyRead]],
)
async def list_companys(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("company:list")),
):
    try:
        data = await CompanyService.list_companys(
            tenant_id=tenant_id, size=size, current=current, kw=kw
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选外包公司",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`company:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_companys(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配公司名称/备注"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("company:filter")),
):
    try:
        filter_dict = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        filter_dict.update(FilterOptionService.keyword_filter(kw, ["name", "remark"]))
        docs = (
            await Company.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                company,
                label=company.name,
                name=company.name,
                extra={"status": company.status, "remark": company.remark},
            )
            for company in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{company_id}",
    summary="外包公司详情",
    description="根据指定外包公司id返回外包公司所有信息。权限要求：`company:read`",
    response_model=ResponseModel[CompanyRead],
    dependencies=[Depends(require_permissions("company:read"))],
)
async def get_company(
    company_id: PydanticObjectId = Path(
        ...,
        description="外包公司id",
        example="64b2f9a8d65f9a0012345678",
    ),
):
    try:
        company = await CompanyService.get_company(company_id)
        return ResponseModel.ok(company)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{company_id}",
    summary="修改外包公司信息",
    description="修改指定外包公司信息。权限要求：`company:update`",
    response_model=ResponseModel[CompanyRead],
    dependencies=[Depends(require_permissions("company:update"))],
)
async def update_company(
    company_id: PydanticObjectId = Path(
        ...,
        description="外包公司id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: CompanyUpdate = Body(
        ...,
        description="要修改的外包公司信息",
    ),
):
    try:
        company = await CompanyService.update_company(company_id, data)
        return ResponseModel.ok(company)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{company_id}",
    summary="删除外包公司",
    description="删除指定外包公司。权限要求：`company:delete`",
    response_model=ResponseModel[str],
)
async def delete_company(
    company_id: PydanticObjectId = Path(
        ...,
        description="外包公司id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("company:delete")),
):
    try:
        r = await CompanyService.delete_company(company_id)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("company not found")
    except Exception as e:
        return ResponseModel.err(str(e))
