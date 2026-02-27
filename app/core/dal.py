from fastapi import Depends
from app.models.user import User
from app.api.v1.auth import current_active_user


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
