from fastapi import APIRouter, Depends, HTTPException, Query, Path, Body
from app.schemas.user_schema import (
    UserCreate,
    UserRead,
    AdminResetPasswordRequest,
    UserProfile,
    AdminUpdateUserRequest,
    AdminUpdateUserResponse,
)
from app.services.user_service import UserService
from app.core.permissions import require_permissions
from app.api.v1.auth import get_user_manager, UserManager
from app.schemas.response import ResponseModel, PaginationModel
from typing import List, Optional
from beanie import PydanticObjectId
from app.core.dal import get_user_tenant_id_or_None, get_tenant_id_or_None

router = APIRouter(prefix="/admin/user", tags=["管理员账户管理"])


@router.post(
    "/",
    summary="新增账户",
    description="创建新账户。权限要求：`user:add`",
    response_model=ResponseModel[UserRead],
    dependencies=[Depends(require_permissions("user:add"))],
)
async def admin_create_user(
    data: UserCreate,
    user_manager: UserManager = Depends(get_user_manager),
    tenant_id: Optional[PydanticObjectId] = Depends(get_user_tenant_id_or_None),
):
    if tenant_id:
        data.tenant_id = tenant_id
    user = await UserService.admin_create_user(data, user_manager)
    return ResponseModel.ok(user)


@router.post(
    "/reset_password",
    summary="重置账户密码",
    description="重置账户密码。权限要求：`user:reset_password`",
    dependencies=[Depends(require_permissions("user:reset_password"))],
)
async def admin_reset_password(
    data: AdminResetPasswordRequest,
    user_manager: UserManager = Depends(get_user_manager),
):
    try:
        user = await user_manager.get(data.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        await user_manager.admin_reset_password(user, data.new_password)
        return ResponseModel.ok({"user_id": data.user_id}, "密码已重置")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{user_id}/assign",
    summary="分派角色",
    description="分派角色。权限要求：`user:assign_roles`",
    response_model=ResponseModel[UserProfile],
    dependencies=[Depends(require_permissions("user:assign_roles"))],
)
async def assign_roles(
    user_id: PydanticObjectId = Path(
        ...,
        description="用户id",
        example="64b2f9a8d65f9a0012345678",
    ),
    roles: List[str] = Body(
        ...,
        description="要分派的角色",
    ),
):
    try:
        updated_user = await UserService.assign_roles_to_user(user_id, roles)
        return ResponseModel.ok(updated_user)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{user_id}/",
    summary="修改账户信息",
    description="修改指定账户信息。权限要求：`user:update`",
    response_model=ResponseModel[AdminUpdateUserResponse],
    dependencies=[Depends(require_permissions("user:update"))],
)
async def admin_update_user(
    user_id: PydanticObjectId = Path(
        ...,
        description="账户id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: AdminUpdateUserRequest = Body(
        ...,
        description="要修改的账户信息",
    ),
    tenant_id: Optional[PydanticObjectId] = Depends(get_user_tenant_id_or_None),
    user_manager: UserManager = Depends(get_user_manager),
):
    if tenant_id is not None:
        data.tenant_id = tenant_id
    user = await UserService.admin_update_user(user_id, data, user_manager)
    return ResponseModel.ok(user)


@router.get(
    "/",
    summary="分页查询账户列表",
    description="支持关键字筛选，返回分页结构。权限要求：`user:list`",
    response_model=ResponseModel[PaginationModel[UserRead]],
)
async def list_users(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    is_team_leader: Optional[bool] = Query(None, description="是否督导员"),
    team_leader: Optional[str] = Query(None, description="督导员邮箱，筛选其组内所有成员"),
    role_code: Optional[str] = Query(None, description="根据角色查询用户"),
    roles: Optional[str] = Query(None, description="根据角色列表查询用户，多个角色用逗号分隔，如: team_leader,group_leader"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("user:list")),
):
    try:
        role_list = [r.strip() for r in roles.split(",")] if roles else None
        data = await UserService.list(
            size=size,
            current=current,
            kw=kw,
            is_superuser=user.is_superuser,
            tenant_id=tenant_id,
            role_code=role_code,
            is_team_leader=is_team_leader,
            team_leader=team_leader,
            roles=role_list,
        )
        if (
            is_team_leader is True
            and current == 1
            and not kw.strip()
            and (not role_code or role_code.strip() in (getattr(user, "roles", []) or []))
            and (tenant_id is None or getattr(user, "tenant_id", None) == tenant_id)
        ):
            exists = any(item.id == user.id for item in data.items)
            if not exists:
                data.items.insert(0, UserRead.model_validate(user))
                data.total += 1
                if len(data.items) > data.size:
                    del data.items[data.size :]
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))
