from fastapi import Depends, Query, HTTPException
from app.models.user import User
from app.api.v1.auth import current_active_user
from typing import Optional
from beanie import PydanticObjectId


async def get_data_filter(current_user: User = Depends(current_active_user)) -> dict:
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
    team_id = getattr(current_user, "team_id", None)
    if team_id is not None:
        is_team_leader = getattr(current_user, "is_team_leader", None)
        if is_team_leader:
            # 组长, 只限当前组
            filter_query["team_id"] = team_id
        else:
            # 组员, 只限自己
            filter_query["user"] = current_user.email
    else:
        # 未分组, 可看全部
        pass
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


async def get_user_tenant_id_or_None(
    data_filter: dict = Depends(get_data_filter),
) -> PydanticObjectId:
    if "tenant_id" in data_filter:
        return data_filter["tenant_id"]
    return None
