from typing import List, Dict
from app.models.user import User
from app.models.role import Role
from app.models.organisation import Organisation
from beanie import PydanticObjectId
from app.schemas.user_schema import UserCreate, UserRead, AdminUpdateUserRequest
from fastapi import HTTPException, status, Depends
from app.api.v1.auth import get_user_manager
from app.services.organisation_service import OrganisationService
from beanie.operators import In


class UserService:
    @staticmethod
    async def assign_roles_to_user(user_id: str, roles: List[str]) -> User:
        user = await User.get(user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在"
            )
        # 验证角色是否存在
        for role_code in roles:
            role = await Role.find_one(Role.code == role_code)
            if not role:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"角色 {role_code} 不存在",
                )

        await user.set({"roles": roles})
        user = await User.get(user_id)
        return user

    @staticmethod
    async def admin_create_user(
        data: UserCreate, user_manager=Depends(get_user_manager)
    ) -> User:
        try:
            user = await User.find_one(User.email == data.email)
            if user:
                raise ValueError("用户已存在")
            user = await user_manager.create(data, safe=False)
            return user
        except Exception as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    @staticmethod
    async def admin_update_user(
        user_id: str,
        data: AdminUpdateUserRequest,
        user_manager=Depends(get_user_manager),
    ) -> User:
        user = await user_manager.user_db.get(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="用户未找到")

        update_fields = data.dict(exclude_unset=True)
        await user_manager.user_db.update(user, update_fields)
        updated = await user_manager.user_db.get(user_id)
        return updated

    @staticmethod
    async def list(
        size: int = 20, current: int = 1, kw: str = "", org_id: PydanticObjectId = None
    ) -> Dict:
        filter_dict: dict = {}
        if kw.strip():
            filter_dict["$or"] = [
                {"email": {"$regex": kw.strip(), "$options": "i"}},
                {"nickname": {"$regex": kw.strip(), "$options": "i"}},
            ]

        if org_id:
            allowed_org_ids = await OrganisationService.get_sub_org_ids(org_id)
            filter_dict["organisation_id"] = {"$in": allowed_org_ids}

        total = await User.find(filter_dict).count()
        docs = (
            await User.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", 1)])
            .to_list()
        )
        org_ids = {
            doc.organisation_id for doc in docs if doc.organisation_id is not None
        }
        orgs = {}
        if org_ids:
            org_list = await Organisation.find(
                In(Organisation.id, list(org_ids))
            ).to_list()
            for o in org_list:
                orgs[o.id] = o.name

        items: List[UserRead] = []
        for doc in docs:
            read = UserRead.from_orm(doc)
            oid = doc.organisation_id
            read.organisation_name = orgs.get(oid) if oid else None
            items.append(read)
        return {"total": total, "current": current, "size": size, "items": items}
