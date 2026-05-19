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
from app.models.user import User
from app.core.permissions import require_permissions
from app.api.v1.auth import get_user_manager, UserManager
from app.schemas.response import ResponseModel, PaginationModel
from typing import List, Optional
from beanie import PydanticObjectId
from app.core.dal import get_user_tenant_id_or_None, get_tenant_id_or_None
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService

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
    team_leader: Optional[str] = Query(
        None, description="督导员邮箱，筛选其组内所有成员"
    ),
    role_code: Optional[str] = Query(None, description="根据角色查询用户"),
    roles: Optional[List[str]] = Query(
        None,
        description="根据角色列表查询用户，支持重复传参，如: roles=collector&roles=group_leader",
    ),
    used_for_assign: bool = Query(
        False,
        description="是否用于分配场景筛选",
    ),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("user:list")),
):
    try:
        role_list = (
            [role.strip() for role in roles if role and role.strip()] if roles else None
        )
        data = await UserService.list(
            size=size,
            current=current,
            kw=kw,
            is_superuser=user.is_superuser,
            tenant_id=tenant_id,
            role_code=role_code,
            team_leader=team_leader,
            roles=role_list,
            current_user=user,
            used_for_assign=used_for_assign,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选账户",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`user:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_users(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配邮箱/姓名/手机号"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("user:filter")),
):
    try:
        filter_dict = {}
        if tenant_id is not None:
            filter_dict["tenant_id"] = tenant_id
        filter_dict.update(
            FilterOptionService.keyword_filter(kw, ["email", "nickname", "phone"])
        )
        docs = await User.find(filter_dict).sort(User.email).limit(limit).to_list()
        items = [
            FilterOptionService.option(
                account,
                label=(
                    f"{account.nickname}({account.email})"
                    if account.nickname
                    else account.email
                ),
                value=account.email,
                name=account.nickname,
                code=account.email,
                extra={
                    "email": account.email,
                    "phone": account.phone,
                    "roles": account.roles,
                    "tenant_id": account.tenant_id,
                    "team_id": account.team_id,
                    "company_id": account.company_id,
                    "is_active": account.is_active,
                },
            )
            for account in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))
