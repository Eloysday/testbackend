from fastapi import APIRouter, Depends, Query, Path, Body
from app.schemas.role_schema import RoleCreate, RoleRead, RoleUpdate
from app.schemas.response import ResponseModel, PaginationModel
from app.services.role_service import RoleService
from app.models.role import Role
from app.core.permissions import require_superuser
from app.core.permissions import require_permissions
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/role", tags=["角色管理"])


@router.post(
    "/",
    summary="新增角色",
    description="创建新角色。权限要求：`superuser`",
    response_model=ResponseModel[RoleRead],
    dependencies=[Depends(require_superuser)],
)
async def create_role(data: RoleCreate):
    try:
        role = await RoleService.create_role(data)
        return ResponseModel.ok(role)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询角色列表",
    description="支持关键字筛选，返回分页结构。权限要求：`role:list`",
    response_model=ResponseModel[PaginationModel[RoleRead]],
    dependencies=[Depends(require_permissions("role:list"))],
)
async def list_roles(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="管理员"),
):
    try:
        roles = await RoleService.list_roles(size=size, current=current, kw=kw)
        return ResponseModel.ok(roles)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选角色",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`role:filter`",
    response_model=ResponseModel[list[FilterOption]],
    dependencies=[Depends(require_permissions("role:filter"))],
)
async def filter_roles(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配角色编码/名称/描述"),
):
    try:
        filter_dict = FilterOptionService.keyword_filter(
            kw, ["code", "name", "description"]
        )
        docs = (
            await Role.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                role,
                label=f"{role.name}({role.code})",
                value=role.code,
                name=role.name,
                code=role.code,
                extra={"description": role.description},
            )
            for role in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{role_code}",
    summary="角色详情",
    description="根据指定角色代号返回权限所有信息。权限要求：`superuser`",
    response_model=ResponseModel[RoleRead],
    dependencies=[Depends(require_superuser)],
)
async def get_role(
    role_code: str = Path(
        ...,
        description="角色代号",
        example="manager",
    ),
):
    try:
        role = await RoleService.get_role_by_code(role_code)
        if not role:
            return ResponseModel.err("角色未找到")
        return ResponseModel.ok(role)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{role_code}",
    summary="修改角色信息",
    description="修改指定角色信息。权限要求：`superuser`",
    response_model=ResponseModel[RoleRead],
    dependencies=[Depends(require_superuser)],
)
async def update_role(
    role_code: str = Path(
        ...,
        description="角色代号",
        example="manager",
    ),
    data: RoleUpdate = Body(
        ...,
        description="要修改的角色信息",
    ),
):
    try:
        updated = await RoleService.update_role(role_code, data)
        if not updated:
            return ResponseModel.err("角色未找到")
        return ResponseModel.ok(updated)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{role_code}",
    summary="删除角色",
    description="删除指定角色。权限要求：`superuser`",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_superuser)],
)
async def delete_role(
    role_code: str = Path(
        ...,
        description="角色代号",
        example="manager",
    ),
):
    try:
        ok = await RoleService.delete_role(role_code)
        if not ok:
            return ResponseModel.err("角色未找到")
        return ResponseModel.ok({"deleted": True})
    except Exception as e:
        return ResponseModel.err(str(e))
