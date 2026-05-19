from fastapi import APIRouter, Depends, Query, Path, Body
from app.schemas.permission_schema import (
    PermissionCreate,
    PermissionRead,
    PermissionUpdate,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.permission_service import PermissionService
from app.models.permission import Permission
from app.core.permissions import require_superuser
from app.core.permissions import require_permissions
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/permission", tags=["权限管理"])


@router.post(
    "/",
    summary="新增权限",
    description="创建新权限。权限要求：`superuser`",
    response_model=ResponseModel[PermissionRead],
    dependencies=[Depends(require_superuser)],
)
async def create_permission(data: PermissionCreate):
    try:
        perm = await PermissionService.create_permission(data)
        return ResponseModel.ok(perm)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询权限列表",
    description="支持关键字筛选，返回分页结构。权限要求：`superuser`",
    response_model=ResponseModel[PaginationModel[PermissionRead]],
    dependencies=[Depends(require_superuser)],
)
async def list_permissions(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="create"),
):
    try:
        perms = await PermissionService.list_permissions(
            size=size, current=current, kw=kw
        )
        return ResponseModel.ok(perms)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选权限",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`permission:filter`",
    response_model=ResponseModel[list[FilterOption]],
    dependencies=[Depends(require_permissions("permission:filter"))],
)
async def filter_permissions(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配权限编码/名称/描述"),
):
    try:
        filter_dict = FilterOptionService.keyword_filter(
            kw, ["code", "name", "description"]
        )
        docs = (
            await Permission.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                perm,
                label=f"{perm.name}({perm.code})",
                value=perm.code,
                name=perm.name,
                code=perm.code,
                extra={"description": perm.description},
            )
            for perm in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{code}",
    summary="权限详情",
    description="根据指定权限代号返回权限所有信息。权限要求：`superuser`",
    response_model=ResponseModel[PermissionRead],
    dependencies=[Depends(require_superuser)],
)
async def get_permission(
    code: str = Path(
        ...,
        description="权限代号",
        example="workstation:update",
    ),
):
    try:
        perm = await PermissionService.get_permission_by_code(code)
        if not perm:
            return ResponseModel.err("权限未找到")
        return ResponseModel.ok(perm)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{code}",
    summary="修改权限信息",
    description="修改指定权限信息。权限要求：`superuser`",
    response_model=ResponseModel[PermissionRead],
    dependencies=[Depends(require_superuser)],
)
async def update_permission(
    code: str = Path(
        ...,
        description="权限代号",
        example="workstation:update",
    ),
    data: PermissionUpdate = Body(
        ...,
        description="要修改的权限信息",
    ),
):
    try:
        updated = await PermissionService.update_permission(code, data)
        if not updated:
            return ResponseModel.err("权限未找到")
        return ResponseModel.ok(updated)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{code}",
    summary="删除权限",
    description="删除指定权限。权限要求：`superuser`",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_superuser)],
)
async def delete_permission(
    code: str = Path(
        ...,
        description="权限代号",
        example="workstation:update",
    ),
):
    try:
        ok = await PermissionService.delete_permission(code)
        if not ok:
            return ResponseModel.err("权限未找到")
        return ResponseModel.ok({"deleted": True})
    except Exception as e:
        return ResponseModel.err(str(e))
