from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pydantic import Field
from fastapi_users.db import BeanieBaseUser


class User(BeanieBaseUser, Document):
    nickname: Optional[str] = Field(None, description="昵称", example="张三")
    phone: Optional[str] = Field(None, description="手机号", example="13666666666")
    avatar: Optional[str] = Field(None, description="头像", example="ossid")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    roles: List[str] = Field(default_factory=list, description="拥有的角色列表")
    company_id: Optional[PydanticObjectId] = Field(None, description="归属外包公司id")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    team_id: Optional[PydanticObjectId] = Field(None, description="所属小组id")
    is_team_leader: bool = Field(default=False, description="是否督导员")

    class Settings(BeanieBaseUser.Settings):
        name = "user"
