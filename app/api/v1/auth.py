import re

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi_users import FastAPIUsers, BaseUserManager, exceptions
from fastapi_users.authentication import (
    JWTStrategy,
    AuthenticationBackend,
    BearerTransport,
)
from app.models.user import User
from app.models.role import Role
from app.models.tenant import Tenant
from app.models.team import Team
from app.schemas.user_schema import UserCreate, UserUpdate, UserRead
from app.core.user_db import get_user_db
from app.core.config import settings
from fastapi.security import OAuth2PasswordRequestForm
from datetime import datetime, timezone, timedelta
from app.core.logging_config import logger
from app.schemas.response import ResponseModel
from typing import List
from pydantic import BaseModel
from app.core.rate_limit import limiter

PASSWORD_RULE_MESSAGE = "密码格式应为8-18位，数字、大写字母、小写字母、符号至少两种组合"
PASSWORD_REGEX = re.compile(
    r"^(?![0-9]+$)(?![a-z]+$)(?![A-Z]+$)"
    r"(?!([^(0-9a-zA-Z)]|[()])+$)(?!^.*[\u4E00-\u9FA5].*$)"
    r"([^(0-9a-zA-Z)]|[()]|[a-z]|[A-Z]|[0-9]){8,18}$"
)


class UserManager(BaseUserManager[User, PydanticObjectId]):
    user_db_model = User
    reset_password_token_secret = settings.jwt_secret
    verification_token_secret = settings.jwt_secret

    def parse_id(self, id: str | PydanticObjectId) -> PydanticObjectId:
        if isinstance(id, str):
            return PydanticObjectId(id)
        return id

    async def on_after_register(self, user: User, request=None):
        # 注册后回调，例如发送欢迎邮件、日志记录等
        print(f"User {user.id} has registered.")

    async def on_after_forgot_password(self, user: User, token: str, request=None):
        print(f"User {user.id} has forgot their password. Reset token: {token}")

    async def on_after_request_verify(self, user: User, token: str, request=None):
        print(f"Verification requested for user {user.id}. Token: {token}")

    @staticmethod
    def _validate_password_format(password: str) -> None:
        if (
            not password
            or password != password.strip()
            or not PASSWORD_REGEX.fullmatch(password)
        ):
            raise exceptions.InvalidPasswordException(PASSWORD_RULE_MESSAGE)

    async def validate_password(self, password: str, user) -> None:
        self._validate_password_format(password)

    async def change_password(self, user: User, old_password: str, new_password: str):
        valid, new_hash = self.password_helper.verify_and_update(
            old_password, user.hashed_password
        )
        if not valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="旧密码不正确"
            )
        self._validate_password_format(new_password)
        new_hash = self.password_helper.hash(new_password)
        await user.set({"hashed_password": new_hash})
        logger.info(f"User {user.id} changed password")
        return user

    async def admin_reset_password(self, user: User, new_password: str):
        self._validate_password_format(new_password)
        new_hashed = self.password_helper.hash(new_password)
        await user.set({"hashed_password": new_hashed})
        return user


async def get_user_manager(user_db=Depends(get_user_db)):
    yield UserManager(user_db)


jwt_strategy = JWTStrategy(
    secret=settings.jwt_secret, lifetime_seconds=settings.jwt_lifetime
)
refresh_jwt_strategy = JWTStrategy(
    secret=settings.jwt_secret, lifetime_seconds=settings.jwt_refresh_lifetime
)

bearer_transport = BearerTransport(tokenUrl="auth/bearer/login")

auth_backend_bearer = AuthenticationBackend(
    name="bearer",
    transport=bearer_transport,
    get_strategy=lambda: jwt_strategy,
)

fastapi_users = FastAPIUsers[User, PydanticObjectId](
    get_user_manager,
    [auth_backend_bearer],
)

router = APIRouter(prefix="/auth", tags=["auth"])

router.include_router(
    fastapi_users.get_auth_router(auth_backend_bearer), prefix="/bearer", tags=["auth"]
)


async def _get_tenant_info(
    user: User,
) -> tuple[str | None, str | None, str | None, str | None]:
    tenant_id = getattr(user, "tenant_id", None)
    if not tenant_id:
        return None, None, None, None
    tenant = await Tenant.find_one(Tenant.id == tenant_id)
    if not tenant:
        return None, None, None, None
    return (
        tenant.name,
        getattr(tenant, "code", None),
        getattr(tenant, "logo", None),
        getattr(tenant, "theme_color", None),
    )


async def _get_tenant_name(user: User) -> str | None:
    tenant_name, _, _, _ = await _get_tenant_info(user)
    return tenant_name


async def _get_team_name(user: User) -> str | None:
    team_id = getattr(user, "team_id", None)
    if not team_id:
        return None
    team = await Team.find_one(Team.id == team_id)
    return team.name if team else None


@router.post(
    "/login", summary="登录", description="登录接口", response_model=ResponseModel[dict]
)
@limiter.limit("120/minute")
async def login_with_profile(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    user_manager: UserManager = Depends(get_user_manager),
):
    try:
        form.username = (form.username or "").strip()
        form.password = (form.password or "").strip()
        if not form.password:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Invalid email or password"
            )
        user = await user_manager.authenticate(form)
        if not user:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Invalid email or password"
            )
        if not user.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Inactive user")
        access_token = await jwt_strategy.write_token(user)

        expires_utc = datetime.now(timezone.utc) + timedelta(
            seconds=settings.jwt_lifetime
        )
        expires_str = expires_utc.isoformat(timespec="seconds")
        roles: List[str] = getattr(user, "roles", [])
        permissions = []
        for role_code in roles:
            role = await Role.find_one(Role.code == role_code)
            if role:
                permissions.extend(role.permissions)
        permissions = list(set(permissions))
        if user.is_superuser:
            roles = ["admin"]
            permissions = ["*:*:*"]
        (
            tenant_name,
            tenant_code,
            tenant_logo,
            tenant_theme_color,
        ) = await _get_tenant_info(user)
        team_name = await _get_team_name(user)
        return ResponseModel.ok(
            {
                "accessToken": access_token,
                "tokenType": "bearer",
                "refreshToken": await refresh_jwt_strategy.write_token(user),
                "expires": expires_str,
                "tenant_id": str(getattr(user, "tenant_id", "") or "") or None,
                "tenant_name": tenant_name,
                "tenant_code": tenant_code,
                "tenant_logo": tenant_logo,
                "tenant_theme_color": tenant_theme_color,
                "team_id": str(getattr(user, "team_id", "") or "") or None,
                "team_name": team_name,
                "avatar": getattr(user, "avatar", ""),
                "username": user.email,
                "nickname": getattr(user, "nickname", user.email),
                "roles": roles,
                "permissions": permissions,
            }
        )
    except Exception:
        raise


if settings.debug:
    router.include_router(fastapi_users.get_register_router(UserRead, UserCreate))
router.include_router(fastapi_users.get_users_router(UserRead, UserUpdate))

current_active_user = fastapi_users.current_user(active=True)
current_active_user_optional = fastapi_users.current_user(active=True, optional=True)


class RefreshRequest(BaseModel):
    refresh_token: str


@router.post(
    "/refresh",
    summary="刷新令牌",
    description="使用刷新令牌获取新的 accessToken。",
    response_model=ResponseModel[dict],
)
@limiter.limit("240/minute")
async def refresh_token(
    request: Request,
    data: RefreshRequest,
    user_manager: UserManager = Depends(get_user_manager),
):
    try:
        user = await refresh_jwt_strategy.read_token(data.refresh_token, user_manager)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user"
            )
        access_token = await jwt_strategy.write_token(user)
        refresh_token_value = await refresh_jwt_strategy.write_token(user)
        expires_utc = datetime.now(timezone.utc) + timedelta(
            seconds=settings.jwt_lifetime
        )
        expires_str = expires_utc.isoformat(timespec="seconds")
        roles: List[str] = getattr(user, "roles", [])
        permissions = []
        for role_code in roles:
            role = await Role.find_one(Role.code == role_code)
            if role:
                permissions.extend(role.permissions)
        permissions = list(set(permissions))
        if user.is_superuser:
            roles = ["admin"]
            permissions = ["*:*:*"]
        (
            tenant_name,
            tenant_code,
            tenant_logo,
            tenant_theme_color,
        ) = await _get_tenant_info(user)
        team_name = await _get_team_name(user)
        return ResponseModel.ok(
            {
                "accessToken": access_token,
                "tokenType": "bearer",
                "refreshToken": refresh_token_value,
                "expires": expires_str,
                "tenant_id": str(getattr(user, "tenant_id", "") or "") or None,
                "tenant_name": tenant_name,
                "tenant_code": tenant_code,
                "tenant_logo": tenant_logo,
                "tenant_theme_color": tenant_theme_color,
                "team_id": str(getattr(user, "team_id", "") or "") or None,
                "team_name": team_name,
                "avatar": getattr(user, "avatar", ""),
                "username": user.email,
                "nickname": getattr(user, "nickname", user.email),
                "roles": roles,
                "permissions": permissions,
            }
        )
    except HTTPException:
        raise
    except Exception:
        raise
