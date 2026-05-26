from typing import Optional

from beanie import PydanticObjectId
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query

from app.core.dal import get_tenant_id, get_tenant_id_or_None
from app.core.permissions import require_permissions
from app.models.team import Team
from app.core.data_scope import DATA_SCOPE_TENANT
from app.schemas.filter_schema import FilterOption
from app.schemas.response import PaginationModel, ResponseModel
from app.schemas.team_schema import (
    SetLeaderRequest,
    TeamCreate,
    TeamRead,
    TeamUpdate,
)
from app.schemas.user_schema import UserCandidateRead
from app.services.data_scope_service import DataScopeService
from app.services.filter_option_service import FilterOptionService
from app.services.team_service import TeamService

router = APIRouter(prefix="/team", tags=["小组管理"])
TEAM_LEADER_ROLE = "team_leader"


def _is_team_leader_user(user) -> bool:
    user_roles = set(getattr(user, "roles", []) or [])
    return TEAM_LEADER_ROLE in user_roles


@router.post(
    "/",
    summary="创建小组",
    description="创建小组。权限要求：`team:add`",
    response_model=ResponseModel[TeamRead],
)
async def create_team(
    data: TeamCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("team:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        team = await TeamService.create_team(
            data,
            created_by=getattr(user, "email", None),
        )
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="小组列表",
    description="分页查询小组列表。权限要求：`team:list`",
    response_model=ResponseModel[PaginationModel[TeamRead]],
)
async def list_teams(
    current: int = Query(1, ge=1, description="第几页", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字", example="A组"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("team:list")),
):
    try:
        has_tenant_scope = await DataScopeService.user_has_scope(user, DATA_SCOPE_TENANT)
        if _is_team_leader_user(user) and not has_tenant_scope:
            data = await TeamService.list_teams(
                tenant_id=tenant_id,
                size=size,
                current=current,
                kw=kw,
                team_leader_email=user.email,
            )
            return ResponseModel.ok(data)

        data = await TeamService.list_teams(
            tenant_id=tenant_id, size=size, current=current, kw=kw
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选小组",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`team:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_teams(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配小组名/督导员/组长"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("team:filter")),
):
    try:
        filter_dict = {"tenant_id": tenant_id}
        has_tenant_scope = await DataScopeService.user_has_scope(user, DATA_SCOPE_TENANT)
        if _is_team_leader_user(user) and not has_tenant_scope:
            filter_dict["team_leader_email"] = user.email
        filter_dict.update(
            FilterOptionService.keyword_filter(
                kw, ["name", "team_leader_email", "group_leader_email"]
            )
        )
        docs = (
            await Team.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                team,
                label=team.name,
                name=team.name,
                extra={
                    "tenant_id": team.tenant_id,
                    "team_leader_email": team.team_leader_email,
                    "group_leader_email": team.group_leader_email,
                },
            )
            for team in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/candidate-members",
    summary="搜索可选组员",
    description="搜索可选组员。权限要求：`team:update`",
    response_model=ResponseModel[list[UserCandidateRead]],
    dependencies=[Depends(require_permissions("team:update"))],
)
async def search_candidate_members(
    kw: str = Query("", description="关键字，模糊匹配邮箱或昵称"),
    size: int = Query(20, ge=1, le=50, description="返回条数上限"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        items = await TeamService.search_candidate_members(
            tenant_id=tenant_id, kw=kw, size=size
        )
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{team_id}",
    summary="小组详情",
    description="获取小组详情。权限要求：`team:read`",
    response_model=ResponseModel[TeamRead],
)
async def get_team(
    team_id: PydanticObjectId = Path(..., description="小组ID"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("team:read")),
):
    try:
        team = await TeamService.get_team(team_id, tenant_id)
        has_tenant_scope = await DataScopeService.user_has_scope(user, DATA_SCOPE_TENANT)
        if (
            _is_team_leader_user(user)
            and not has_tenant_scope
            and team.team_leader_email != user.email
        ):
            return ResponseModel.err("无权查看该小组")
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{team_id}",
    summary="修改小组",
    description="修改小组信息及成员。权限要求：`team:update`",
    response_model=ResponseModel[TeamRead],
    dependencies=[Depends(require_permissions("team:update"))],
)
async def update_team(
    team_id: PydanticObjectId = Path(..., description="小组ID"),
    data: TeamUpdate = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        team = await TeamService.update_team(team_id, data, tenant_id)
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{team_id}",
    summary="删除小组",
    description="删除小组。权限要求：`team:delete`",
    response_model=ResponseModel[str],
    dependencies=[Depends(require_permissions("team:delete"))],
)
async def delete_team(
    team_id: PydanticObjectId = Path(..., description="小组ID"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        await TeamService.delete_team(team_id, tenant_id)
        return ResponseModel.ok()
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{team_id}/leader",
    summary="设置督导员",
    description="设置/更换小组督导员。权限要求：`team:update`",
    response_model=ResponseModel[TeamRead],
    dependencies=[Depends(require_permissions("team:update"))],
)
async def set_leader(
    team_id: PydanticObjectId = Path(..., description="小组ID"),
    data: SetLeaderRequest = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        team = await TeamService.set_leader(team_id, data.team_leader_email, tenant_id)
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))
