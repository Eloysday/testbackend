from typing import Optional

from beanie import PydanticObjectId
from fastapi import Depends, HTTPException, Query

from app.api.v1.auth import current_active_user, current_active_user_optional
from app.models.team import Team
from app.models.user import User
from app.services.data_scope_service import DataScopeService

TEAM_LEADER_ROLE = "team_leader"
DATA_GLOBAL_SCOPE_ROLES = {
    "manager",
    "manager_read",
    "supervisor",
    "delivery_supervisor",
}


def _is_team_leader_user(user: User) -> bool:
    user_roles = set(getattr(user, "roles", []) or [])
    return TEAM_LEADER_ROLE in user_roles


def _has_any_role(user: User, role_codes: set[str]) -> bool:
    user_roles = set(getattr(user, "roles", []) or [])
    return bool(user_roles & role_codes)


def has_global_data_scope(user: User) -> bool:
    if not user:
        return False
    return user.is_superuser or _has_any_role(user, DATA_GLOBAL_SCOPE_ROLES)


async def get_managed_team_member_emails(team_leader_email: str) -> list[str]:
    teams = await Team.find({"team_leader_email": team_leader_email}).to_list()
    team_ids = [team.id for team in teams]
    if not team_ids:
        return [team_leader_email]
    members = await User.find({"team_id": {"$in": team_ids}}).to_list()
    member_emails = list(dict.fromkeys([member.email for member in members]))
    if team_leader_email not in member_emails:
        member_emails.insert(0, team_leader_email)
    return member_emails


async def get_data_filter(current_user: User = Depends(current_active_user)) -> dict:
    if current_user.is_superuser:
        return {}

    filter_query = {}
    user_tenant_id = getattr(current_user, "tenant_id", None)
    if user_tenant_id is not None:
        filter_query["tenant_id"] = user_tenant_id

    if has_global_data_scope(current_user):
        return filter_query

    if _is_team_leader_user(current_user):
        member_emails = await get_managed_team_member_emails(current_user.email)
        filter_query["user"] = {"$in": member_emails}
        return filter_query

    if user_tenant_id is not None:
        filter_query["user"] = current_user.email
    return filter_query


async def get_tenant_id(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID"),
    current_user: User = Depends(current_active_user),
) -> PydanticObjectId:
    user_tenant_id = getattr(current_user, "tenant_id", None)
    if user_tenant_id is not None and not getattr(current_user, "is_superuser", False):
        return user_tenant_id
    if tenant_id:
        return tenant_id
    raise HTTPException(status_code=400, detail="未指定 tenant_id")


async def get_tenant_id_or_None(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID"),
    current_user: User = Depends(current_active_user),
) -> Optional[PydanticObjectId]:
    user_tenant_id = getattr(current_user, "tenant_id", None)
    if user_tenant_id is not None and not getattr(current_user, "is_superuser", False):
        return user_tenant_id
    if tenant_id:
        return tenant_id
    return None


async def get_tenant_id_allow_anonymous(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID"),
    current_user: Optional[User] = Depends(current_active_user_optional),
) -> PydanticObjectId:
    if current_user:
        user_tenant_id = getattr(current_user, "tenant_id", None)
        if user_tenant_id is not None:
            return user_tenant_id
    if tenant_id:
        return tenant_id
    raise HTTPException(status_code=400, detail="未指定 tenant_id")


async def get_user_tenant_id_or_None(
    current_user: User = Depends(current_active_user),
) -> Optional[PydanticObjectId]:
    return getattr(current_user, "tenant_id", None)


async def get_user_filter(
    data_filter: dict = Depends(get_data_filter),
) -> Optional[dict]:
    if "user" in data_filter:
        return data_filter["user"]
    return None


def get_scope_filter(resource_type: str):
    async def dependency(
        tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
        current_user: User = Depends(current_active_user),
    ) -> dict:
        return await DataScopeService.build_compatible_resource_scope_filter(
            resource_type,
            current_user,
            tenant_id,
        )

    return dependency
