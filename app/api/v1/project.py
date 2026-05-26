from fastapi import APIRouter, Depends, HTTPException, Query, Path, Body
from app.schemas.project_schema import (
    ProjectCreate,
    ProjectCloseRequest,
    ProjectRead,
    ProjectUpdate,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.project_service import ProjectService
from app.models.project import Project
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from app.core.dal import get_scope_filter, get_tenant_id_or_None
from typing import Optional
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService
from app.services.data_scope_service import DataScopeService

router = APIRouter(prefix="/project", tags=["项目管理"])


@router.post(
    "/",
    summary="新增项目",
    description="新增项目。权限要求：`project:add`",
    response_model=ResponseModel[ProjectRead],
)
async def create_project(
    data: ProjectCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("project:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        project = await ProjectService.create_project(
            data,
            created_by=getattr(user, "email", None),
        )
        return ResponseModel.ok(project)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询项目列表",
    description="支持关键字筛选，返回分页结构。权限要求：`project:list`",
    response_model=ResponseModel[PaginationModel[ProjectRead]],
)
async def list_projects(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    user=Depends(require_permissions("project:list")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        data = await ProjectService.list_projects(
            size=size,
            current=current,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选项目",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`project:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_projects(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配项目名称/需求方/备注"),
    user=Depends(require_permissions("project:filter")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        filter_dict = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        filter_dict = DataScopeService.and_filters(
            filter_dict,
            FilterOptionService.keyword_filter(kw, ["name", "demander", "remark"]),
            scope_filter,
        )
        docs = (
            await Project.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                project,
                label=project.name,
                name=project.name,
                extra={
                    "demander": project.demander,
                    "status": project.status,
                    "tenant_id": project.tenant_id,
                    "delivery_date": project.delivery_date,
                    "expected_delivery_date": project.expected_delivery_date,
                },
            )
            for project in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{project_id}",
    summary="项目详情",
    description="根据指定项目id返回项目所有信息。权限要求：`project:read`",
    response_model=ResponseModel[ProjectRead],
    dependencies=[Depends(require_permissions("project:read"))],
)
async def get_project(
    project_id: PydanticObjectId = Path(
        ...,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        project = await ProjectService.get_project(project_id, scope_filter=scope_filter)
        return ResponseModel.ok(project)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{project_id}",
    summary="修改项目信息",
    description="修改指定项目信息。权限要求：`project:update`",
    response_model=ResponseModel[ProjectRead],
    dependencies=[Depends(require_permissions("project:update"))],
)
async def update_project(
    project_id: PydanticObjectId = Path(
        ...,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: ProjectUpdate = Body(
        ...,
        description="要修改的项目信息",
    ),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        project = await ProjectService.update_project(
            project_id,
            data,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(project)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{project_id}",
    summary="删除项目",
    description="删除指定项目。权限要求：`project:delete`",
    response_model=ResponseModel[str],
)
async def delete_project(
    project_id: PydanticObjectId = Path(
        ...,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("project:delete")),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        r = await ProjectService.delete_project(project_id, scope_filter=scope_filter)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("project not found")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/close/{project_id}",
    summary="关闭项目",
    description="关闭指定项目。权限要求：`project:update`",
    response_model=ResponseModel[str],
)
async def close_project(
    project_id: PydanticObjectId = Path(
        ...,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: ProjectCloseRequest = Body(default_factory=ProjectCloseRequest),
    user=Depends(require_permissions("project:update")),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        r = await ProjectService.close_project(
            project_id,
            data.close_reason,
            scope_filter=scope_filter,
        )
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("project not found")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/reopen/{project_id}",
    summary="重新打开项目",
    description="重新打开指定项目。权限要求：`project:update`",
    response_model=ResponseModel[str],
)
async def reopen_project(
    project_id: PydanticObjectId = Path(
        ...,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("project:update")),
    scope_filter=Depends(get_scope_filter("project")),
):
    try:
        r = await ProjectService.reopen_project(project_id, scope_filter=scope_filter)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("project not found")
    except Exception as e:
        return ResponseModel.err(str(e))
