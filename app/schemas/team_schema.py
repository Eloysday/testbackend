from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class TeamCreate(BaseModel):
    name: str = Field(..., description="小组名称", example="A组")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    leader_id: Optional[PydanticObjectId] = Field(None, description="督导员用户ID")
    member_ids: Optional[List[PydanticObjectId]] = Field(
        default_factory=list, description="组员用户ID列表"
    )

class TeamUpdate(BaseModel):
    name: Optional[str] = Field(None, description="小组名称")
    leader_id: Optional[PydanticObjectId] = Field(None, description="督导员用户ID")


class TeamMemberAction(BaseModel):
    member_ids: List[PydanticObjectId] = Field(
        ..., description="要添加/移除的用户ID列表"
    )


class SetLeaderRequest(BaseModel):
    leader_id: PydanticObjectId = Field(..., description="新督导员用户ID")


class TeamMemberInfo(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="用户ID")
    email: str = Field(..., description="邮箱")
    nickname: Optional[str] = Field(None, description="昵称")
    is_team_leader: bool = Field(default=False, description="是否督导员")
    roles: List[str] = Field(default_factory=list, description="角色列表")


class TeamRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="小组ID")
    name: str = Field(..., description="小组名称")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    leader_id: Optional[PydanticObjectId] = Field(None, description="督导员用户ID")
    leader_name: Optional[str] = Field(None, description="督导员昵称")
    member_count: int = Field(0, description="组员数量")
    members: Optional[List[TeamMemberInfo]] = Field(None, description="组员列表")
    created_at: Optional[datetime] = Field(None, description="创建时间")
    updated_at: Optional[datetime] = Field(None, description="更新时间")
