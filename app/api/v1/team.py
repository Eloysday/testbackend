from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from typing import Optional
from beanie import PydanticObjectId
from app.schemas.team_schema import (
    TeamCreate,
    TeamUpdate,
    TeamRead,
    TeamMemberAction,
    SetLeaderRequest,
)
from app.schemas.user_schema import UserCandidateRead
from app.schemas.response import ResponseModel, PaginationModel
from app.services.team_service import TeamService
from app.core.permissions import require_permissions
from app.core.dal import get_tenant_id, get_tenant_id_or_None

router = APIRouter(prefix="/team", tags=["小组管理"])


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
        # 督导员只能查看自己所在的小组
        if getattr(user, "is_team_leader", False) and not user.is_superuser:
            team_id = getattr(user, "team_id", None)
            if team_id:
                team = await TeamService.get_team(team_id, tenant_id)
                if team and (not kw.strip() or kw.strip().lower() in team.name.lower()):
                    items = [team]
                else:
                    items = []
                return ResponseModel.ok(
                    PaginationModel(
                        total=len(items), current=current, size=size, items=items
                    )
                )
            return ResponseModel.ok(
                PaginationModel(total=0, current=current, size=size, items=[])
            )
        data = await TeamService.list_teams(
            tenant_id=tenant_id, size=size, current=current, kw=kw
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/candidate-members",
    summary="搜索可选组员",
    description="按关键字搜索当前组织内可加入小组的用户（远程搜索）。权限要求：`team:update`",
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
        # 督导员只能查看自己所在的小组
        if getattr(user, "is_team_leader", False) and not user.is_superuser:
            user_team_id = getattr(user, "team_id", None)
            if user_team_id != team_id:
                return ResponseModel.err("无权查看该小组")
        team = await TeamService.get_team(team_id, tenant_id)
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{team_id}",
    summary="修改小组",
    description="修改小组信息。权限要求：`team:update`",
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


@router.post(
    "/{team_id}/members",
    summary="添加组员",
    description="为小组添加组员。权限要求：`team:update`",
    response_model=ResponseModel[TeamRead],
    dependencies=[Depends(require_permissions("team:update"))],
)
async def add_members(
    team_id: PydanticObjectId = Path(..., description="小组ID"),
    data: TeamMemberAction = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        team = await TeamService.add_members(team_id, data.member_ids, tenant_id)
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{team_id}/members",
    summary="移除组员",
    description="从小组移除组员。权限要求：`team:update`",
    response_model=ResponseModel[TeamRead],
    dependencies=[Depends(require_permissions("team:update"))],
)
async def remove_members(
    team_id: PydanticObjectId = Path(..., description="小组ID"),
    data: TeamMemberAction = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        team = await TeamService.remove_members(team_id, data.member_ids, tenant_id)
        return ResponseModel.ok(team)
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
        team = await TeamService.set_leader(team_id, data.leader_id, tenant_id)
        return ResponseModel.ok(team)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))
