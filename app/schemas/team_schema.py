from datetime import datetime
from typing import List, Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class TeamCreate(BaseModel):
    name: str = Field(..., description="小组名称", example="A组")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    member_emails: Optional[List[EmailStr]] = Field(None, description="成员邮箱列表")
    team_leader_email: Optional[EmailStr] = Field(None, description="督导员邮箱")
    group_leader_email: Optional[EmailStr] = Field(None, description="组长邮箱")


class TeamUpdate(BaseModel):
    name: Optional[str] = Field(None, description="小组名称")
    team_leader_email: Optional[EmailStr] = Field(None, description="督导员邮箱")
    group_leader_email: Optional[EmailStr] = Field(None, description="组长邮箱")
    member_emails: Optional[List[EmailStr]] = Field(None, description="成员邮箱列表，覆盖更新")


class SetLeaderRequest(BaseModel):
    team_leader_email: EmailStr = Field(..., description="督导员邮箱")


class TeamMemberInfo(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="用户ID")
    email: str = Field(..., description="邮箱")
    nickname: Optional[str] = Field(None, description="昵称")
    is_team_leader: bool = Field(default=False, description="是否督导员")
    is_group_leader: bool = Field(default=False, description="是否组长")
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
    team_leader_id: Optional[PydanticObjectId] = Field(None, description="督导员用户ID")
    team_leader_email: Optional[str] = Field(None, description="督导员邮箱")
    team_leader_name: Optional[str] = Field(None, description="督导员昵称")
    group_leader_id: Optional[PydanticObjectId] = Field(None, description="组长用户ID")
    group_leader_email: Optional[str] = Field(None, description="组长邮箱")
    group_leader_name: Optional[str] = Field(None, description="组长昵称")
    member_count: int = Field(0, description="组员数量")
    members: Optional[List[TeamMemberInfo]] = Field(None, description="组员列表")
    member_emails: Optional[List[str]] = Field(None, description="组员邮箱列表")
    member_names: Optional[List[str]] = Field(None, description="组员昵称列表")
    created_at: Optional[datetime] = Field(None, description="创建时间")
    updated_at: Optional[datetime] = Field(None, description="更新时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
