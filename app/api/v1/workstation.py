from typing import Optional
from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from app.schemas.workstation_schema import (
    WorkstationCreate,
    WorkstationUpdate,
    WorkstationVersionReport,
    WorkstationRead,
)
from app.services.workstation_service import WorkstationService
from app.models.workstation import Workstation
from beanie import PydanticObjectId
from app.schemas.response import ResponseModel, PaginationModel
from app.schemas.filter_schema import FilterOption
from app.core.permissions import require_permissions
from app.core.dal import (
    get_tenant_id,
    get_tenant_id_or_None,
    get_tenant_id_allow_anonymous,
)
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/workstation", tags=["工位管理"])


@router.post(
    "/",
    summary="新增工位",
    description="创建新工位。权限要求：`workstation:add`",
    response_model=ResponseModel[WorkstationRead],
)
async def create_workstation(
    data: WorkstationCreate,
    user=Depends(require_permissions("workstation:add")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        workstation = await WorkstationService.create_workstation(
            data,
            created_by=getattr(user, "email", None),
        )
        return ResponseModel.ok(workstation)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询工位列表",
    description="支持关键字筛选，返回分页结构",
    response_model=ResponseModel[PaginationModel[WorkstationRead]],
)
async def list_workstations(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id_allow_anonymous),
):
    try:
        data = await WorkstationService.list_workstations(
            tenant_id=tenant_id,
            size=size,
            current=current,
            kw=kw,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选工位",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`workstation:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_workstations(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配 SN/名称等"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id_allow_anonymous),
    user=Depends(require_permissions("workstation:filter")),
):
    try:
        filter_dict = {"tenant_id": tenant_id}
        filter_dict.update(
            FilterOptionService.keyword_filter(kw, ["sn", "name", "computer_sn"])
        )
        docs = (
            await Workstation.find(filter_dict).sort([("sn", 1)]).limit(limit).to_list()
        )
        items = [
            FilterOptionService.option(
                workstation,
                label=workstation.name or workstation.sn,
                value=workstation.sn,
                name=workstation.name,
                code=workstation.sn,
                extra={
                    "sn": workstation.sn,
                    "computer_sn": workstation.computer_sn,
                    "if_quality_check": workstation.if_quality_check,
                },
            )
            for workstation in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/version",
    summary="上报工位版本号",
    description="登录态接口，按当前用户组织更新工位的即时评估版本号和采集端版本号。",
    response_model=ResponseModel[WorkstationRead],
)
async def report_workstation_version(
    data: WorkstationVersionReport = Body(
        ...,
        description="工位号、即时评估版本号、采集端版本号",
    ),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        workstation = await WorkstationService.update_workstation_versions(
            tenant_id=tenant_id,
            data=data,
        )
        return ResponseModel.ok(workstation)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{workstation_id}",
    summary="工位详情",
    description="根据指定工位id返回工位所有信息。权限要求：`workstation:read`",
    response_model=ResponseModel[WorkstationRead],
)
async def get_workstation(
    workstation_id: PydanticObjectId = Path(
        ...,
        description="工位id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("workstation:read")),
):
    try:
        workstation = await WorkstationService.get_workstation(workstation_id)
        if not workstation:
            return ResponseModel.err("Workstation not found")
        return ResponseModel.ok(workstation)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{workstation_id}",
    summary="修改工位信息",
    description="修改指定工位信息。权限要求：`workstation:update`",
    response_model=ResponseModel[WorkstationRead],
)
async def update_workstation(
    workstation_id: PydanticObjectId = Path(
        ...,
        description="工位id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: WorkstationUpdate = Body(
        ...,
        description="要修改的工位信息",
    ),
    user=Depends(require_permissions("workstation:update")),
):
    try:
        workstation = await WorkstationService.update_workstation(workstation_id, data)
        if not workstation:
            return ResponseModel.err("Workstation not found")
        return ResponseModel.ok(workstation)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{workstation_id}",
    summary="删除工位",
    description="删除指定工位。权限要求：`workstation:delete`",
    response_model=ResponseModel[str],
)
async def delete_workstation(
    workstation_id: PydanticObjectId = Path(
        ...,
        description="工位id(非sn)",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("workstation:delete")),
):
    try:
        r = await WorkstationService.delete_workstation(workstation_id)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("Workstation not found")
    except Exception as e:
        return ResponseModel.err(str(e))
