from typing import List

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
    TEAM_LEADER_ROLE = "team_leader"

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

        teams = (
            await Team.find(team_filters).sort(-Team.created_at).to_list()
        )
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
    async def list(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        is_superuser: bool = False,
        tenant_id: PydanticObjectId = None,
        role_code: str = None,
        is_team_leader: bool = None,
        team_leader: str = None,
        roles: List[str] = None,
    ) -> PaginationModel[UserRead]:
        normalized_role_code = role_code.strip() if role_code and role_code.strip() else None
        match_conditions: dict = {}
        if not is_superuser:
            match_conditions["is_superuser"] = False
        if tenant_id:
            match_conditions["tenant_id"] = tenant_id
        if normalized_role_code:
            match_conditions["roles"] = normalized_role_code
        if roles:
            match_conditions["roles"] = {"$in": roles}
        if is_team_leader is not None:
            match_conditions["is_team_leader"] = is_team_leader
        if team_leader and team_leader.strip():
            team_filters: dict = {"team_leader_email": team_leader.strip()}
            if tenant_id:
                team_filters["tenant_id"] = tenant_id
            managed_teams = await Team.find(team_filters).to_list()
            team_ids = [team.id for team in managed_teams]
            if not team_ids:
                return PaginationModel(total=0, current=current, size=size, items=[])
            match_conditions["$or"] = [{"team_id": {"$in": team_ids}}, {"email": team_leader.strip()}]
        if kw.strip():
            kw_conditions = [
                {"email": {"$regex": kw.strip(), "$options": "i"}},
                {"nickname": {"$regex": kw.strip(), "$options": "i"}},
            ]
            if "$or" in match_conditions:
                match_conditions["$and"] = [{"$or": match_conditions.pop("$or")}, {"$or": kw_conditions}]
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
        return PaginationModel(total=total, current=current, size=size, items=items)
