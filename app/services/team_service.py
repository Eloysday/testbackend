from datetime import datetime, timezone
from typing import List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.models.team import Team
from app.models.user import User
from app.schemas.response import PaginationModel
from app.schemas.team_schema import TeamCreate, TeamMemberInfo, TeamRead, TeamUpdate
from app.schemas.user_schema import UserCandidateRead


class TeamService:
    GROUP_LEADER_ROLE = "group_leader"
    TEAM_LEADER_ROLE = "team_leader"
    TEAM_LEADER_GROUP_LIMIT = 3

    @staticmethod
    def _normalize_emails(emails: Optional[List[str]]) -> List[str]:
        normalized = [str(email).strip() for email in (emails or []) if str(email).strip()]
        return list(dict.fromkeys(normalized))

    @staticmethod
    def _is_team_leader_user(user: User) -> bool:
        user_roles = set(getattr(user, "roles", []) or [])
        return bool(
            getattr(user, "is_team_leader", False)
            or TeamService.TEAM_LEADER_ROLE in user_roles
        )

    @staticmethod
    async def _get_users_by_emails(
        tenant_id: PydanticObjectId, emails: List[str]
    ) -> dict[str, User]:
        if not emails:
            return {}
        users = await User.find(
            {"tenant_id": tenant_id, "email": {"$in": emails}}
        ).to_list()
        return {user.email: user for user in users}

    @staticmethod
    async def _validate_team_leader(
        email: str, tenant_id: PydanticObjectId
    ) -> User:
        user = await User.find_one({"tenant_id": tenant_id, "email": email})
        if not user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"用户 {email} 不存在或不属于当前组织",
            )
        if not TeamService._is_team_leader_user(user):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"用户 {email} 不是督导员",
            )
        return user

    @staticmethod
    async def _validate_group_leader(
        email: str,
        tenant_id: PydanticObjectId,
        team_id: Optional[PydanticObjectId] = None,
    ) -> User:
        user = await User.find_one({"tenant_id": tenant_id, "email": email})
        if not user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"用户 {email} 不存在或不属于当前组织",
            )
        if TeamService.GROUP_LEADER_ROLE not in (user.roles or []):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"用户 {email} 不是组长",
            )
        if team_id is not None and user.team_id != team_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="组长必须先是当前小组成员",
            )
        return user

    @staticmethod
    async def _validate_team_leader_capacity(
        tenant_id: PydanticObjectId,
        team_leader_email: str,
        exclude_team_id: Optional[PydanticObjectId] = None,
    ) -> None:
        filters: dict = {
            "tenant_id": tenant_id,
            "team_leader_email": team_leader_email,
            "group_leader_email": {"$ne": None},
        }
        if exclude_team_id is not None:
            filters["_id"] = {"$ne": exclude_team_id}
        count = await Team.find(filters).count()
        if count >= TeamService.TEAM_LEADER_GROUP_LIMIT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前督导员管理组长人数已达到上限(3个)",
            )

    @staticmethod
    async def _build_team_state(
        team: Team,
        tenant_id: PydanticObjectId,
        *,
        team_leader_email: Optional[str],
        group_leader_email: Optional[str],
    ) -> tuple[Optional[str], Optional[str]]:
        normalized_team_leader = (
            str(team_leader_email).strip() if team_leader_email else None
        )
        normalized_group_leader = (
            str(group_leader_email).strip() if group_leader_email else None
        )

        if normalized_team_leader:
            await TeamService._validate_team_leader(normalized_team_leader, tenant_id)

        if normalized_group_leader:
            await TeamService._validate_group_leader(
                normalized_group_leader, tenant_id, team.id
            )

        if normalized_group_leader and not normalized_team_leader:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="设置组长时必须同时设置督导员",
            )

        if normalized_team_leader and normalized_group_leader:
            await TeamService._validate_team_leader_capacity(
                tenant_id=tenant_id,
                team_leader_email=normalized_team_leader,
                exclude_team_id=team.id,
            )

        return normalized_team_leader, normalized_group_leader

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

        member_emails = TeamService._normalize_emails(
            [str(email) for email in (data.member_emails or [])]
        )
        team_leader_email = (
            str(data.team_leader_email).strip() if data.team_leader_email else None
        )
        group_leader_email = (
            str(data.group_leader_email).strip() if data.group_leader_email else None
        )
        if group_leader_email and group_leader_email not in member_emails:
            member_emails.append(group_leader_email)

        if team_leader_email:
            await TeamService._validate_team_leader(team_leader_email, data.tenant_id)
        if group_leader_email:
            await TeamService._validate_group_leader(group_leader_email, data.tenant_id)
        if group_leader_email and not team_leader_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="设置组长时必须同时设置督导员",
            )
        if team_leader_email and group_leader_email:
            await TeamService._validate_team_leader_capacity(
                data.tenant_id, team_leader_email
            )

        users_by_email = await TeamService._get_users_by_emails(
            data.tenant_id, member_emails
        )
        missing_emails = [email for email in member_emails if email not in users_by_email]
        if missing_emails:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"以下用户不存在或不属于当前组织：{', '.join(missing_emails)}",
            )

        new_ids: List[PydanticObjectId] = []
        for email in member_emails:
            user = users_by_email[email]
            if "manager" in (user.roles or []):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"组织管理员 {user.email} 不能加入小组",
                )
            if user.team_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {user.email} 已属于其他小组",
                )
            new_ids.append(user.id)

        team = Team(
            name=data.name,
            tenant_id=data.tenant_id,
            team_leader_email=team_leader_email,
            group_leader_email=group_leader_email,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            created_by=created_by,
        )
        await team.insert()

        if new_ids:
            await User.find({"_id": {"$in": new_ids}}).update_many(
                {"$set": {"team_id": team.id}}
            )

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

        payload = data.model_dump(exclude_unset=True)
        update_fields: dict = {}

        if "name" in payload and payload["name"] is not None:
            existing = await Team.find_one(
                Team.name == payload["name"],
                Team.tenant_id == tenant_id,
                Team.id != team_id,
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"同一组织下已存在名为 '{payload['name']}' 的小组",
                )
            update_fields["name"] = payload["name"]

        next_team_leader_email = (
            payload["team_leader_email"]
            if "team_leader_email" in payload
            else team.team_leader_email
        )
        next_group_leader_email = (
            payload["group_leader_email"]
            if "group_leader_email" in payload
            else team.group_leader_email
        )

        (
            normalized_team_leader_email,
            normalized_group_leader_email,
        ) = await TeamService._build_team_state(
            team,
            tenant_id,
            team_leader_email=next_team_leader_email,
            group_leader_email=next_group_leader_email,
        )

        if "team_leader_email" in payload:
            update_fields["team_leader_email"] = normalized_team_leader_email
        if "group_leader_email" in payload:
            update_fields["group_leader_email"] = normalized_group_leader_email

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

        await User.find({"team_id": team.id}).update_many({"$set": {"team_id": None}})
        await team.delete()
        return True

    @staticmethod
    async def add_members(
        team_id: PydanticObjectId,
        member_emails: List[str],
        tenant_id: PydanticObjectId,
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        unique_emails = TeamService._normalize_emails(member_emails)
        if not unique_emails:
            return await TeamService._to_read(team, include_members=True)

        users_by_email = await TeamService._get_users_by_emails(tenant_id, unique_emails)
        missing_emails = [email for email in unique_emails if email not in users_by_email]
        if missing_emails:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"以下用户不存在或不属于当前组织：{', '.join(missing_emails)}",
            )

        new_ids: List[PydanticObjectId] = []
        for email in unique_emails:
            user = users_by_email[email]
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
                new_ids.append(user.id)

        if new_ids:
            await User.find({"_id": {"$in": new_ids}}).update_many(
                {"$set": {"team_id": team.id}}
            )
            team.updated_at = datetime.now(timezone.utc)
            await team.save()

        return await TeamService._to_read(
            await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        )

    @staticmethod
    async def remove_members(
        team_id: PydanticObjectId,
        member_emails: List[str],
        tenant_id: PydanticObjectId,
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        unique_emails = TeamService._normalize_emails(member_emails)
        if not unique_emails:
            return await TeamService._to_read(team, include_members=True)

        if team.group_leader_email and team.group_leader_email in unique_emails:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能移除组长，请先更换组长",
            )

        result = await User.find(
            {
                "email": {"$in": unique_emails},
                "team_id": team_id,
                "tenant_id": tenant_id,
            }
        ).update_many({"$set": {"team_id": None}})

        if result.modified_count > 0:
            team.updated_at = datetime.now(timezone.utc)
            await team.save()

        return await TeamService._to_read(
            await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        )

    @staticmethod
    async def set_leader(
        team_id: PydanticObjectId,
        team_leader_email: str,
        tenant_id: PydanticObjectId,
    ) -> TeamRead:
        team = await Team.find_one(Team.id == team_id, Team.tenant_id == tenant_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="小组不存在"
            )

        normalized_email = str(team_leader_email).strip()
        await TeamService._validate_team_leader(normalized_email, tenant_id)
        if team.group_leader_email:
            await TeamService._validate_team_leader_capacity(
                tenant_id=tenant_id,
                team_leader_email=normalized_email,
                exclude_team_id=team.id,
            )

        team.team_leader_email = normalized_email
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
        team_leader_email: Optional[str] = None,
    ) -> PaginationModel[TeamRead]:
        match_conditions: dict = {"tenant_id": tenant_id}
        if kw.strip():
            match_conditions["name"] = {"$regex": kw.strip(), "$options": "i"}
        if team_leader_email and team_leader_email.strip():
            match_conditions["team_leader_email"] = team_leader_email.strip()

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
        team = await Team.get(team_id)
        if not team:
            return []
        members = await User.find({"team_id": team_id}).to_list()
        member_emails = [m.email for m in members]
        if team.team_leader_email and team.team_leader_email not in member_emails:
            member_emails.insert(0, team.team_leader_email)
        return member_emails

    @staticmethod
    async def _to_read(team: Team, include_members: bool = False) -> TeamRead:
        member_users = await User.find(
            {"team_id": team.id, "tenant_id": team.tenant_id}
        ).to_list()

        team_leader = None
        if team.team_leader_email:
            team_leader = await User.find_one(
                {"tenant_id": team.tenant_id, "email": team.team_leader_email}
            )

        group_leader = None
        if team.group_leader_email:
            group_leader = next(
                (u for u in member_users if u.email == team.group_leader_email), None
            )
            if group_leader is None:
                group_leader = await User.find_one(
                    {"tenant_id": team.tenant_id, "email": team.group_leader_email}
                )

        display_users = list(member_users)
        if team_leader and all(u.email != team_leader.email for u in display_users):
            display_users.insert(0, team_leader)

        members_list = None
        if include_members:
            members_list = [
                TeamMemberInfo(
                    id=u.id,
                    email=u.email,
                    nickname=u.nickname,
                    is_team_leader=TeamService._is_team_leader_user(u),
                    is_group_leader=bool(
                        team.group_leader_email and u.email == team.group_leader_email
                    ),
                    roles=getattr(u, "roles", []),
                )
                for u in display_users
            ]

        team_leader_id = team_leader.id if team_leader else None
        team_leader_name = (
            (team_leader.nickname or team_leader.email) if team_leader else None
        )
        group_leader_id = group_leader.id if group_leader else None
        group_leader_name = (
            (group_leader.nickname or group_leader.email) if group_leader else None
        )

        return TeamRead(
            id=team.id,
            name=team.name,
            tenant_id=team.tenant_id,
            leader_id=team_leader_id,
            leader_name=team_leader_name,
            team_leader_id=team_leader_id,
            team_leader_email=team.team_leader_email,
            team_leader_name=team_leader_name,
            group_leader_id=group_leader_id,
            group_leader_email=team.group_leader_email,
            group_leader_name=group_leader_name,
            member_count=len(display_users),
            members=members_list,
            created_at=team.created_at,
            updated_at=team.updated_at,
            created_by=getattr(team, "created_by", None),
        )
