import time

from fastapi import Depends, HTTPException, status
from app.models.user import User
from app.models.role import Role
from app.api.v1.auth import current_active_user
from app.services.data_scope_service import DataScopeService

ROLE_PERMISSION_CACHE_TTL_SECONDS = 60
_role_permission_cache: dict[str, tuple[float, set[str]]] = {}


def clear_role_permission_cache(role_code: str | None = None) -> None:
    if role_code is None:
        _role_permission_cache.clear()
        return
    _role_permission_cache.pop(role_code, None)


async def get_role_permissions(role_code: str) -> set[str]:
    now = time.monotonic()
    cached = _role_permission_cache.get(role_code)
    if cached:
        expires_at, permissions = cached
        if expires_at > now:
            return set(permissions)

    role = await Role.find_one(Role.code == role_code)
    permissions = set(role.permissions) if role else set()
    _role_permission_cache[role_code] = (
        now + ROLE_PERMISSION_CACHE_TTL_SECONDS,
        permissions,
    )
    return set(permissions)


async def get_user_permissions(user: User) -> set[str]:
    permissions: set[str] = set()
    for role_code in getattr(user, "roles", []) or []:
        permissions.update(await get_role_permissions(role_code))
    return permissions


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
        permissions = await get_user_permissions(user)
        for rp in required_perms:
            if rp in permissions:
                return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")

    perm_dependency.__doc__ = f"Required permissions: {', '.join(required_perms)}"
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
        permissions = await get_user_permissions(user)
        for rp in required_perms:
            if rp in permissions:
                return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")

    return perm_dependency
