from fastapi import Depends, HTTPException, status
from app.models.user import User
from app.models.role import Role
from app.api.v1.auth import current_active_user
from app.services.data_scope_service import DataScopeService


async def require_superuser(user: User = Depends(current_active_user)):
    if not user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="超级用户权限缺失"
        )
    return user


def require_roles(*required_roles: str):
    async def role_dependency(user: User = Depends(current_active_user)):
        if user.is_superuser:
            return user
        user_roles = set(user.roles)
        for rr in required_roles:
            if rr in user_roles:
                return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="角色权限不足"
        )

    return role_dependency


def require_permissions(*required_perms: str):
    async def perm_dependency(user: User = Depends(current_active_user)):
        if user.is_superuser:
            return user
        # 查询所有角色的权限
        permissions = set()
        for role_code in user.roles:
            role = await Role.find_one(Role.code == role_code)
            if role:
                permissions.update(role.permissions)
        for rp in required_perms:
            if rp in permissions:
                return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")

    return perm_dependency


def require_min_data_scope_weight(min_weight: int):
    async def scope_weight_dependency(user: User = Depends(current_active_user)):
        if user.is_superuser:
            return user
        weight = await DataScopeService.resolve_max_data_scope_weight(user)
        if weight >= min_weight:
            return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")

    return scope_weight_dependency


def require_any_permissions(*required_perms: str):
    """任意一个权限通过即可"""
    async def perm_dependency(user: User = Depends(current_active_user)):
        if user.is_superuser:
            return user
        # 查询所有角色的权限
        permissions = set()
        for role_code in user.roles:
            role = await Role.find_one(Role.code == role_code)
            if role:
                permissions.update(role.permissions)
        for rp in required_perms:
            if rp in permissions:
                return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")

    return perm_dependency
