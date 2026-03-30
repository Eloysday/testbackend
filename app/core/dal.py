from fastapi import Depends, Query, HTTPException
from app.models.user import User
from app.api.v1.auth import current_active_user, current_active_user_optional
from typing import Optional
from beanie import PydanticObjectId
from app.core.logging_config import logger


async def get_team_member_emails(team_id) -> list[str]:
    """获取小组内所有成员的 email 列表"""
    members = await User.find({"team_id": team_id}).to_list()
    return [m.email for m in members]


async def get_data_filter(current_user: User = Depends(current_active_user)) -> dict:
    # logger.info(
    #     f"[get_data_filter] user={current_user.email}, "
    #     f"is_superuser={current_user.is_superuser}, "
    #     f"tenant_id={getattr(current_user, 'tenant_id', None)}, "
    #     f"team_id={getattr(current_user, 'team_id', None)}, "
    #     f"is_team_leader={getattr(current_user, 'is_team_leader', False)}"
    # )
    if current_user.is_superuser:
        return {}
    filter_query = {}

    tenant_id = getattr(current_user, "tenant_id", None)
    if tenant_id is not None:
        # 有组织，只限当前组织
        filter_query["tenant_id"] = tenant_id
    else:
        # 无组织，不限
        pass
    user_roles = getattr(current_user, "roles", []) or []
    _manager_roles = {"manager", "manager_read", "delivery_manager", "supervisor"}
    if _manager_roles & set(user_roles):
        # 管理类角色可看整个组织数据，不受小组过滤限制
        logger.info(f"[get_data_filter] manager role detected, skip team filter")
        return filter_query

    team_id = getattr(current_user, "team_id", None)
    if team_id is not None:
        is_team_leader = getattr(current_user, "is_team_leader", False)
        if is_team_leader:
            # 督导员：按组内成员 email 过滤
            member_emails = await get_team_member_emails(team_id)
            logger.info(f"[get_data_filter] team_leader member_emails={member_emails}")
            if member_emails:
                filter_query["user"] = {"$in": member_emails}
        else:
            # 组员：只看自己的数据
            filter_query["user"] = current_user.email
    else:
        # 未分组，可看全部（受 tenant_id 限制）
        pass
    # logger.info(f"[get_data_filter] final filter_query={filter_query}")
    return filter_query


async def get_tenant_id(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID"),
    data_filter: dict = Depends(get_data_filter),
) -> PydanticObjectId:
    if "tenant_id" in data_filter:
        return data_filter["tenant_id"]
    if tenant_id:
        return tenant_id
    raise HTTPException(status_code=400, detail="未指定 tenant_id")


async def get_tenant_id_or_None(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID"),
    data_filter: dict = Depends(get_data_filter),
) -> PydanticObjectId:
    if "tenant_id" in data_filter:
        return data_filter["tenant_id"]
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
    data_filter: dict = Depends(get_data_filter),
) -> PydanticObjectId:
    if "tenant_id" in data_filter:
        return data_filter["tenant_id"]
    return None


async def get_user_filter(
    data_filter: dict = Depends(get_data_filter),
) -> Optional[dict]:
    """
    获取用户层面的数据过滤条件（督导员看组内成员，组员看自己）。
    返回 None 表示不限制，否则返回 {"$in": [emails]} 或 email 字符串。
    """
    if "user" in data_filter:
        return data_filter["user"]
    return None
