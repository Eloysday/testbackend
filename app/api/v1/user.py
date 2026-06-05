from fastapi import APIRouter, Depends
from fastapi import HTTPException
from typing import List
from app.schemas.user_schema import ChangePasswordRequest, UserProfile
from app.api.v1.auth import get_user_manager, UserManager, current_active_user
from app.schemas.response import ResponseModel
from app.models.user import User
from app.models.role import Role
from app.models.tenant import Tenant
from app.models.team import Team

router = APIRouter(prefix="/user", tags=["用户"])


@router.get(
    "/profile",
    summary="获取当前登录账号信息",
    description="获取当前登录账号信息。权限要求：`登录态`",
    response_model=ResponseModel[UserProfile],
)
async def get_profile(user: User = Depends(current_active_user)):
    try:
        roles: List[str] = user.roles or []

        permissions: List[str] = []
        for role_code in roles:
            role = await Role.find_one(Role.code == role_code)
            if role:
                permissions.extend(role.permissions)
        permissions = list(set(permissions))
        if user.is_superuser:
            roles = ["admin"]
            permissions = ["*:*:*"]
        tenant = None
        if user.tenant_id:
            tenant = await Tenant.get(user.tenant_id)
        team = None
        if user.team_id:
            team = await Team.get(user.team_id)
        profile = UserProfile(
            id=user.id,
            email=user.email,
            nickname=user.nickname,
            avatar=user.avatar,
            roles=roles,
            permissions=permissions,
            created_at=user.created_at,
            is_active=user.is_active,
            is_superuser=user.is_superuser,
            tenant_id=user.tenant_id,
            tenant_name=tenant.name if tenant else None,
            tenant_code=getattr(tenant, "code", None) if tenant else None,
            tenant_logo=getattr(tenant, "logo", None) if tenant else None,
            tenant_theme_color=getattr(tenant, "theme_color", None) if tenant else None,
            team_id=user.team_id,
            team_name=team.name if team else None,
        )
        return ResponseModel.ok(profile)
    except Exception:
        raise


@router.post(
    "/change_password",
    summary="修改密码",
    description="修改密码。权限要求：`登录态`",
)
async def change_password(
    data: ChangePasswordRequest,
    user: User = Depends(current_active_user),
    user_manager: UserManager = Depends(get_user_manager),
):
    try:
        await user_manager.change_password(user, data.old_password, data.new_password)
        return ResponseModel.ok(None, "密码修改成功")
    except HTTPException:
        raise
    except Exception:
        raise
