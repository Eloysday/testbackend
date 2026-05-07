import re
from typing import List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.api.v1.auth import UserManager
from app.models.role import Role
from app.models.team import Team
from app.models.user import User
from app.schemas.response import PaginationModel
from app.schemas.user_schema import AdminUpdateUserRequest, UserCreate, UserRead
from app.services.role_service import RoleService
from app.services.team_service import TeamService


class UserService:
    MANAGER_ROLE = "manager"
    TEAM_LEADER_ROLE = "team_leader"
    GROUP_LEADER_ROLE = "group_leader"

    @staticmethod
    async def _attach_managed_teams(
        items: List[UserRead], tenant_id: PydanticObjectId = None
    ) -> None:
        # 查询督导员邮箱leader_emails
        leader_emails = [item.email for item in items if item.email]
        if not leader_emails:
            return

        team_filters: dict = {"team_leader_email": {"$in": leader_emails}}
        if tenant_id:
            team_filters["tenant_id"] = tenant_id

        teams = await Team.find(team_filters).sort(-Team.created_at).to_list()
        teams_by_leader: dict[str, List] = {email: [] for email in leader_emails}
        for team in teams:
            team_read = await TeamService._to_read(team, include_members=True)
            if team.team_leader_email:
                teams_by_leader.setdefault(team.team_leader_email, []).append(team_read)

        for item in items:
            item.managed_teams = teams_by_leader.get(item.email, [])

    @staticmethod
    async def assign_roles_to_user(user_id: str, roles: List[str]) -> User:
        user = await User.get(user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在"
            )
        for role_code in roles:
            role = await Role.find_one(Role.code == role_code)
            if not role:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"角色 {role_code} 不存在",
                )

        await user.set({"roles": roles})
        return user

    @staticmethod
    async def admin_create_user(data: UserCreate, user_manager: UserManager) -> User:
        try:
            user = await User.find_one(User.email == data.email)
            if user:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="用户已存在"
                )
            user = await user_manager.create(data, safe=False)
            return user
        except Exception as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    @staticmethod
    async def admin_update_user(
        user_id: str,
        data: AdminUpdateUserRequest,
        user_manager: UserManager,
    ) -> User:
        user = await user_manager.user_db.get(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="用户未找到")

        update_fields = data.model_dump(exclude_unset=True)
        await user_manager.user_db.update(user, update_fields)
        updated = await user_manager.user_db.get(user_id)
        return updated

    @staticmethod
    def _resolve_list_filters(
        current_user: Optional[User],
        role_code: Optional[str] = None,
        team_leader: Optional[str] = None,
        roles: Optional[List[str]] = None,
        used_for_assign: bool = False,
    ) -> tuple[Optional[str], Optional[str], Optional[List[str]]]:
        effective_role_code = role_code
        effective_team_leader = team_leader
        effective_role_list = roles

        if used_for_assign and current_user:
            user_roles = set(getattr(current_user, "roles", []) or [])
            effective_role_code = None
            if UserService.MANAGER_ROLE in user_roles:
                effective_team_leader = None
                effective_role_list = [
                    UserService.TEAM_LEADER_ROLE,
                    UserService.GROUP_LEADER_ROLE,
                ]
            elif UserService.TEAM_LEADER_ROLE in user_roles:
                effective_team_leader = current_user.email
                effective_role_list = [UserService.GROUP_LEADER_ROLE]
            else:
                effective_team_leader = None
                effective_role_list = ["__no_assign_candidate__"]

        return effective_role_code, effective_team_leader, effective_role_list

    @staticmethod
    def _append_self_if_needed(
        data: PaginationModel[UserRead],
        current_user: Optional[User],
        effective_role_list: Optional[List[str]],
        current: int,
        kw: str,
        tenant_id: Optional[PydanticObjectId],
    ) -> PaginationModel[UserRead]:
        if current_user is None:
            return data
        if effective_role_list is None or current != 1 or kw.strip():
            return data
        if (
            tenant_id is not None
            and getattr(current_user, "tenant_id", None) != tenant_id
        ):
            return data

        exists = any(item.id == current_user.id for item in data.items)
        if exists:
            return data

        data.items.insert(0, UserRead.model_validate(current_user))
        data.total += 1
        if len(data.items) > data.size:
            del data.items[data.size :]
        return data

    @staticmethod
    async def list(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        is_superuser: bool = False,
        tenant_id: PydanticObjectId = None,
        role_code: str = None,
        team_leader: str = None,
        roles: List[str] = None,
        current_user: Optional[User] = None,
        used_for_assign: bool = False,
    ) -> PaginationModel[UserRead]:
        (
            effective_role_code,
            effective_team_leader,
            effective_role_list,
        ) = UserService._resolve_list_filters(
            current_user=current_user,
            role_code=role_code,
            team_leader=team_leader,
            roles=roles,
            used_for_assign=used_for_assign,
        )
        normalized_role_code = (
            effective_role_code.strip()
            if effective_role_code and effective_role_code.strip()
            else None
        )
        match_conditions: dict = {}
        if not is_superuser:
            match_conditions["is_superuser"] = False
        if tenant_id:
            match_conditions["tenant_id"] = tenant_id
        if normalized_role_code:
            match_conditions["roles"] = normalized_role_code
        if effective_role_list:
            match_conditions["roles"] = {"$in": effective_role_list}
        if effective_team_leader and effective_team_leader.strip():
            team_filters: dict = {"team_leader_email": effective_team_leader.strip()}
            if tenant_id:
                team_filters["tenant_id"] = tenant_id
            managed_teams = await Team.find(team_filters).to_list()
            team_ids = [team.id for team in managed_teams]
            if not team_ids:
                return UserService._append_self_if_needed(
                    PaginationModel(total=0, current=current, size=size, items=[]),
                    current_user=current_user,
                    effective_role_list=effective_role_list,
                    current=current,
                    kw=kw,
                    tenant_id=tenant_id,
                )
            match_conditions["$or"] = [
                {"team_id": {"$in": team_ids}},
                {"email": effective_team_leader.strip()},
            ]
        if kw.strip():
            keyword = re.escape(kw.strip())
            kw_conditions = [
                {"email": {"$regex": keyword, "$options": "i"}},
                {"nickname": {"$regex": keyword, "$options": "i"}},
            ]
            if "$or" in match_conditions:
                match_conditions["$and"] = [
                    {"$or": match_conditions.pop("$or")},
                    {"$or": kw_conditions},
                ]
            else:
                match_conditions["$or"] = kw_conditions

        pipeline = [
            {"$match": match_conditions},
            {
                "$lookup": {
                    "from": "company",
                    "localField": "company_id",
                    "foreignField": "_id",
                    "as": "company_info",
                }
            },
            {
                "$addFields": {
                    "company_name": {
                        "$ifNull": [{"$arrayElemAt": ["$company_info.name", 0]}, None]
                    }
                }
            },
            {
                "$lookup": {
                    "from": "tenant",
                    "localField": "tenant_id",
                    "foreignField": "_id",
                    "as": "tenant_info",
                }
            },
            {
                "$addFields": {
                    "tenant_name": {
                        "$ifNull": [{"$arrayElemAt": ["$tenant_info.name", 0]}, None]
                    }
                }
            },
            {
                "$lookup": {
                    "from": "team",
                    "localField": "team_id",
                    "foreignField": "_id",
                    "as": "team_info",
                }
            },
            {
                "$addFields": {
                    "team_name": {
                        "$ifNull": [{"$arrayElemAt": ["$team_info.name", 0]}, None]
                    }
                }
            },
            {"$set": {"id": "$_id"}},
            {"$unset": ["company_info", "_id", "tenant_info", "team_info"]},
            {
                "$facet": {
                    "paginated_results": [
                        {"$sort": {"created_at": -1}},
                        {"$skip": size * (current - 1)},
                        {"$limit": size},
                    ],
                    "total_count": [{"$count": "count"}],
                }
            },
        ]
        rr = {}
        rl = await RoleService.list_roles()
        for r in rl.items:
            rr[r.code] = r.name
        aggregation_result = await User.aggregate(pipeline).to_list()
        paginated_docs_data = aggregation_result[0]["paginated_results"]
        total_count_list = aggregation_result[0]["total_count"]
        total = total_count_list[0]["count"] if total_count_list else 0
        items = []
        for doc in paginated_docs_data:
            role_codes = doc.get("roles", [])
            role_names = [rr.get(code, code) for code in role_codes]
            user_data = dict(doc)
            user_data["role_names"] = role_names
            items.append(UserRead.model_validate(user_data))
        if normalized_role_code == UserService.TEAM_LEADER_ROLE:
            await UserService._attach_managed_teams(items, tenant_id)
        return UserService._append_self_if_needed(
            PaginationModel(total=total, current=current, size=size, items=items),
            current_user=current_user,
            effective_role_list=effective_role_list,
            current=current,
            kw=kw,
            tenant_id=tenant_id,
        )
