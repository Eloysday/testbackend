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
from app.schemas.response import PaginationModel


class TeamService:
    @staticmethod
    async def create_team(data: TeamCreate) -> TeamRead:
        existing = await Team.find_one(
            Team.name == data.name, Team.tenant_id == data.tenant_id
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"同一组织下已存在名为 '{data.name}' 的小组",
            )

        member_ids = list(data.member_ids or [])
        leader_id = data.leader_id

        # 如果指定了组长，确保组长也在成员列表中
        if leader_id and leader_id not in member_ids:
            member_ids.insert(0, leader_id)

        team = Team(
            name=data.name,
            tenant_id=data.tenant_id,
            leader_id=leader_id,
            member_ids=member_ids,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        await team.insert()

        # 更新成员的 team_id
        if member_ids:
            await User.find({"_id": {"$in": member_ids}}).update_many(
                {"$set": {"team_id": team.id, "is_team_leader": False}}
            )

        # 设置组长标记
        if leader_id:
            await User.find_one(User.id == leader_id).update(
                {"$set": {"is_team_leader": True}}
            )

        return await TeamService._to_read(team)

    @staticmethod
    async def update_team(team_id: PydanticObjectId, data: TeamUpdate, tenant_id: PydanticObjectId) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        update_fields = {}
        if data.name is not None:
            update_fields["name"] = data.name
        if data.leader_id is not None:
            # 新组长必须是现有成员
            if data.leader_id not in team.member_ids:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="新组长必须是小组成员",
                )
            # 取消原组长
            if team.leader_id:
                await User.find_one(User.id == team.leader_id).update(
                    {"$set": {"is_team_leader": False}}
                )
            # 设置新组长
            await User.find_one(User.id == data.leader_id).update(
                {"$set": {"is_team_leader": True}}
            )
            update_fields["leader_id"] = data.leader_id

        if update_fields:
            update_fields["updated_at"] = datetime.now(timezone.utc)
            await team.set(update_fields)

        return await TeamService._to_read(await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id))

    @staticmethod
    async def delete_team(team_id: PydanticObjectId, tenant_id: PydanticObjectId) -> bool:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 清除所有成员的 team_id 和 is_team_leader
        if team.member_ids:
            await User.find({"_id": {"$in": team.member_ids}}).update_many(
                {"$set": {"team_id": None, "is_team_leader": False}}
            )

        await team.delete()
        return True

    @staticmethod
    async def add_members(
        team_id: PydanticObjectId, member_ids: List[PydanticObjectId], tenant_id: PydanticObjectId
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 检查用户是否已属于其他小组
        for uid in member_ids:
            user = await User.get(uid)
            if not user:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {uid} 不存在",
                )
            if user.team_id and user.team_id != team_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {user.email} 已属于其他小组",
                )

        new_ids = [uid for uid in member_ids if uid not in team.member_ids]
        if new_ids:
            team.member_ids.extend(new_ids)
            team.updated_at = datetime.now(timezone.utc)
            await team.save()

            await User.find({"_id": {"$in": new_ids}}).update_many(
                {"$set": {"team_id": team.id, "is_team_leader": False}}
            )

        return await TeamService._to_read(await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id))

    @staticmethod
    async def remove_members(
        team_id: PydanticObjectId, member_ids: List[PydanticObjectId], tenant_id: PydanticObjectId
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 不允许移除组长
        if team.leader_id in member_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能移除组长，请先更换组长",
            )

        removed = [uid for uid in member_ids if uid in team.member_ids]
        if removed:
            team.member_ids = [
                uid for uid in team.member_ids if uid not in member_ids
            ]
            team.updated_at = datetime.now(timezone.utc)
            await team.save()

            await User.find({"_id": {"$in": removed}}).update_many(
                {"$set": {"team_id": None, "is_team_leader": False}}
            )

        return await TeamService._to_read(await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id))

    @staticmethod
    async def set_leader(
        team_id: PydanticObjectId, leader_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        # 新组长必须是成员
        if leader_id not in team.member_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="新组长必须先是小组成员",
            )

        # 取消原组长
        if team.leader_id:
            await User.find_one(User.id == team.leader_id).update(
                {"$set": {"is_team_leader": False}}
            )

        # 设置新组长
        await User.find_one(User.id == leader_id).update(
            {"$set": {"is_team_leader": True}}
        )
        team.leader_id = leader_id
        team.updated_at = datetime.now(timezone.utc)
        await team.save()

        return await TeamService._to_read(await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id))

    @staticmethod
    async def get_team(team_id: PydanticObjectId, tenant_id: PydanticObjectId) -> TeamRead:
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
    async def get_team_member_emails(team_id: PydanticObjectId) -> List[str]:
        """获取指定小组所有成员的 email 列表，用于数据过滤"""
        team = await Team.get(team_id)
        if not team or not team.member_ids:
            return []
        members = await User.find({"_id": {"$in": team.member_ids}}).to_list()
        return [m.email for m in members]

    @staticmethod
    async def _to_read(team: Team, include_members: bool = False) -> TeamRead:
        leader_name = None
        if team.leader_id:
            leader = await User.get(team.leader_id)
            if leader:
                leader_name = leader.nickname or leader.email

        members_list = None
        if include_members and team.member_ids:
            member_users = await User.find(
                {"_id": {"$in": team.member_ids}}
            ).to_list()
            members_list = [
                TeamMemberInfo(
                    id=u.id,
                    email=u.email,
                    nickname=u.nickname,
                    is_team_leader=(u.id == team.leader_id),
                    roles=getattr(u, "roles", []),
                )
                for u in member_users
            ]

        return TeamRead(
            id=team.id,
            name=team.name,
            tenant_id=team.tenant_id,
            leader_id=team.leader_id,
            leader_name=leader_name,
            member_count=len(team.member_ids),
            members=members_list,
            created_at=team.created_at,
            updated_at=team.updated_at,
        )
