"""
认证相关 FastAPI 依赖注入
"""
from fastapi import Depends, HTTPException, status
from app.models.user import User
from app.api.v1.auth import current_active_user


async def require_admin(user: User = Depends(current_active_user)) -> User:
    """要求当前用户为管理员（superuser 或拥有 admin 角色）

    用法:
        @router.delete("/{id}")
        async def delete_xxx(id, _admin=Depends(require_admin)):
            ...
    """
    if user.is_superuser:
        return user
    if "admin" in getattr(user, "roles", []):
        return user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="需要管理员权限"
    )
