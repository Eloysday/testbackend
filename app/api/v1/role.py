from fastapi import APIRouter, Depends, Query, Path, Body
from typing import Any
from app.schemas.role_schema import RoleCreate, RoleRead, RoleUpdate
from app.schemas.response import ResponseModel
from app.services.role_service import RoleService
from app.core.permissions import require_superuser
from app.core.permissions import require_permissions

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
    response_model=ResponseModel[Any],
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


# @router.delete(
#     "/{role_code}",
#     summary="删除角色",
#     description="删除指定角色。权限要求：`superuser`",
#     response_model=ResponseModel[dict],
#     dependencies=[Depends(require_superuser)],
# )
# async def delete_role(role_code: str = Path(
#         ...,
#         description="角色代号",
#         example="manager",
#     )):
#     try:
#         ok = await RoleService.delete_role(role_code)
#         if not ok:
#             return ResponseModel.err("角色未找到")
#         return ResponseModel.ok({"deleted": True})
#     except Exception as e:
#         return ResponseModel.err(str(e))
