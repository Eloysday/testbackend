from datetime import datetime, timezone
from typing import List, Optional
from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.models.team import Team
from app.models.user import User
from app.schemas.team_schema import (
    TeamCreate,
    TeamUpdate,
    TeamRead,
    TeamMemberInfo,
)
from app.schemas.user_schema import UserCandidateRead
from app.schemas.response import PaginationModel


class TeamService:
    @staticmethod
    async def create_team(
        data: TeamCreate,
        created_by: Optional[str] = None,
    ) -> TeamRead:
        existing = await Team.find_one(
            Team.name == data.name, Team.tenant_id == data.tenant_id
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"同一组织下已存在名为 '{data.name}' 的小组",
            )

        team = Team(
            name=data.name,
            tenant_id=data.tenant_id,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            created_by=created_by,
        )
        await team.insert()

        return await TeamService._to_read(team)

    @staticmethod
    async def update_team(
        team_id: PydanticObjectId, data: TeamUpdate, tenant_id: PydanticObjectId
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        update_fields = {}
        if data.name is not None:
            existing = await Team.find_one(
                Team.name == data.name,
                Team.tenant_id == tenant_id,
                Team.id != team_id,
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"同一组织下已存在名为 '{data.name}' 的小组",
                )
            update_fields["name"] = data.name
        if data.leader_id is not None:
            # 新督导员必须是现有成员（通过 User.team_id 反查）
            new_leader = await User.find_one(
                User.id == data.leader_id, {"team_id": team_id, "tenant_id": tenant_id}
            )
            if not new_leader:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="新督导员必须是小组成员",
                )
            # 取消原督导员
            old_leader = await User.find_one(
                {"team_id": team_id, "is_team_leader": True}
            )
            if old_leader:
                await old_leader.update({"$set": {"is_team_leader": False}})
            # 设置新督导员
            await new_leader.update({"$set": {"is_team_leader": True}})

        if update_fields:
            update_fields["updated_at"] = datetime.now(timezone.utc)
            await team.set(update_fields)

        return await TeamService._to_read(
            await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        )

    @staticmethod
    async def delete_team(
        team_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> bool:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 清除所有成员的 team_id 和 is_team_leader
        await User.find({"team_id": team.id}).update_many(
            {"$set": {"team_id": None, "is_team_leader": False}}
        )

        await team.delete()
        return True

    @staticmethod
    async def add_members(
        team_id: PydanticObjectId,
        member_ids: List[PydanticObjectId],
        tenant_id: PydanticObjectId,
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 检查用户是否已属于其他小组
        new_ids = []
        for uid in member_ids:
            user = await User.get(uid)
            if not user:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {uid} 不存在",
                )
            if user.tenant_id != team.tenant_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {user.email} 不属于该组织，无法加入小组",
                )
            if "manager" in (user.roles or []):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"组织管理员 {user.email} 不能加入小组",
                )
            if user.team_id and user.team_id != team_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {user.email} 已属于其他小组",
                )
            if user.team_id != team_id:
                new_ids.append(uid)

        if new_ids:
            await User.find({"_id": {"$in": new_ids}}).update_many(
                {"$set": {"team_id": team.id, "is_team_leader": False}}
            )
            team.updated_at = datetime.now(timezone.utc)
            await team.save()

        return await TeamService._to_read(
            await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        )

    @staticmethod
    async def remove_members(
        team_id: PydanticObjectId,
        member_ids: List[PydanticObjectId],
        tenant_id: PydanticObjectId,
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 不允许移除督导员（通过 User 表查询督导员）
        leader = await User.find_one({"team_id": team_id, "is_team_leader": True})
        if leader and leader.id in member_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能移除督导员，请先更换督导员",
            )

        # 只移除确实属于该小组的用户
        result = await User.find(
            {"_id": {"$in": member_ids}, "team_id": team_id}
        ).update_many({"$set": {"team_id": None, "is_team_leader": False}})

        if result.modified_count > 0:
            team.updated_at = datetime.now(timezone.utc)
            await team.save()

        return await TeamService._to_read(
            await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        )

    @staticmethod
    async def set_leader(
        team_id: PydanticObjectId,
        leader_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 新督导员必须是成员（通过 User.team_id 反查）
        new_leader = await User.find_one(
            User.id == leader_id, {"team_id": team_id, "tenant_id": tenant_id}
        )
        if not new_leader:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="新督导员必须先是小组成员",
            )
        if "manager" in (new_leader.roles or []):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"组织管理员 {new_leader.email} 不能担任督导员",
            )

        # 取消原督导员
        old_leader = await User.find_one({"team_id": team_id, "is_team_leader": True})
        if old_leader:
            await old_leader.update({"$set": {"is_team_leader": False}})

        # 设置新督导员
        await new_leader.update({"$set": {"is_team_leader": True}})
        team.updated_at = datetime.now(timezone.utc)
        await team.save()

        return await TeamService._to_read(
            await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        )

    @staticmethod
    async def get_team(
        team_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )
        return await TeamService._to_read(team, include_members=True)

    @staticmethod
    async def list_teams(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
    ) -> PaginationModel[TeamRead]:
        match_conditions = {"tenant_id": tenant_id}
        if kw.strip():
            match_conditions["name"] = {"$regex": kw.strip(), "$options": "i"}

        total = await Team.find(match_conditions).count()
        teams = (
            await Team.find(match_conditions)
            .sort(-Team.created_at)
            .skip(size * (current - 1))
            .limit(size)
            .to_list()
        )

        items = []
        for team in teams:
            items.append(await TeamService._to_read(team, include_members=True))

        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def search_candidate_members(
        tenant_id: PydanticObjectId,
        kw: str = "",
        size: int = 20,
    ) -> List[UserCandidateRead]:
        match_conditions: dict = {
            "tenant_id": tenant_id,
            "is_superuser": False,
            "is_active": True,
            "roles": {"$nin": ["manager", "supervisor"]},
            "team_id": None,
        }
        if kw.strip():
            match_conditions["$or"] = [
                {"email": {"$regex": kw.strip(), "$options": "i"}},
                {"nickname": {"$regex": kw.strip(), "$options": "i"}},
            ]
        users = await User.find(match_conditions).sort(User.email).limit(size).to_list()
        return [
            UserCandidateRead(
                id=u.id,
                email=u.email,
                nickname=u.nickname,
                roles=u.roles or [],
            )
            for u in users
        ]

    @staticmethod
    async def get_team_member_emails(team_id: PydanticObjectId) -> List[str]:
        """获取指定小组所有成员的 email 列表，用于数据过滤"""
        members = await User.find({"team_id": team_id}).to_list()
        return [m.email for m in members]

    @staticmethod
    async def _to_read(team: Team, include_members: bool = False) -> TeamRead:
        # 通过 User 表反查成员和督导员
        member_users = await User.find(
            {"team_id": team.id, "tenant_id": team.tenant_id}
        ).to_list()
        leader = next((u for u in member_users if u.is_team_leader), None)

        leader_id = leader.id if leader else None
        leader_name = (leader.nickname or leader.email) if leader else None

        members_list = None
        if include_members:
            members_list = [
                TeamMemberInfo(
                    id=u.id,
                    email=u.email,
                    nickname=u.nickname,
                    is_team_leader=u.is_team_leader,
                    roles=getattr(u, "roles", []),
                )
                for u in member_users
            ]

        return TeamRead(
            id=team.id,
            name=team.name,
            tenant_id=team.tenant_id,
            leader_id=leader_id,
            leader_name=leader_name,
            member_count=len(member_users),
            members=members_list,
            created_at=team.created_at,
            updated_at=team.updated_at,
            created_by=getattr(team, "created_by", None),
        )
