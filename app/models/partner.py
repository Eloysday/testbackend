from datetime import datetime
from typing import List
from pydantic import Field
from beanie import Document, Indexed, PydanticObjectId


class Partner(Document):
    organisation_id: PydanticObjectId = None
    client_id: Indexed(str, unique=True)
    client_secret_hash: str  # 存储哈希后的 secret
    name: str  # 企业名称或应用名称
    roles: List[str] = Field(default_factory=list)  # 可与角色／权限模块结合
    permissions: List[str] = Field(default_factory=list)  # 直接权限（可选）
    is_active: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "partner"
