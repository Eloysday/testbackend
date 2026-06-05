from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator
from beanie import PydanticObjectId
from fastapi_users.schemas import BaseUser, BaseUserCreate, BaseUserUpdate
from app.schemas.team_schema import TeamRead


class UserCreate(BaseUserCreate):
    email: EmailStr = Field(..., description="用户邮箱")
    password: str = Field(..., description="用户密码")
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")
    company_id: Optional[PydanticObjectId] = Field(None, description="所属外包公司")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    roles: Optional[List[str]] = Field(None, description="拥有的角色列表")


class UserUpdate(BaseUserUpdate):
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")


class UserRead(BaseUser[PydanticObjectId]):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="用户id", example="64b2f9a8d65f9a0012345678"
    )
    email: EmailStr = Field(..., description="用户邮箱")
    is_active: Optional[bool] = Field(None, description="是否激活")
    is_superuser: Optional[bool] = Field(None, description="是否超级管理员")
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")
    created_at: Optional[datetime] = Field(None, description="创建时间")
    roles: List[str] = Field([], description="角色code")
    role_names: Optional[List[str]] = Field(None, description="角色名称")
    company_id: Optional[PydanticObjectId] = Field(None, description="所属外包公司id")
    company_name: Optional[str] = Field(None, description="所属外包公司名称")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    tenant_name: Optional[str] = Field(None, description="归属组织名字")
    tenant_code: Optional[str] = Field(None, description="归属组织代号")
    team_id: Optional[PydanticObjectId] = Field(None, description="所属小组id")
    team_name: Optional[str] = Field(None, description="所属小组名称")
    managed_teams: Optional[List[TeamRead]] = Field(
        None, description="督导员管理的小组和成员列表"
    )


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., description="原密码")
    new_password: str = Field(..., description="新密码")


class AdminResetPasswordRequest(BaseModel):
    user_id: str = Field(..., description="用户id")
    new_password: str = Field(..., description="用户新密码")


class UserProfile(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="id", example="64b2f9a8d65f9a0012345678"
    )
    email: EmailStr = Field(..., description="用户邮箱")
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")
    avatar: Optional[str] = Field(None, description="头像")
    roles: List[str] = Field([], description="角色")
    permissions: List[str] = Field([], description="权限")
    created_at: datetime = Field(..., description="创建时间")
    is_active: bool = Field(..., description="是否激活")
    is_superuser: bool = Field(..., description="是否超级管理员")
    company_id: Optional[PydanticObjectId] = Field(None, description="所属外包公司id")
    company_name: Optional[str] = Field(None, description="所属外包公司名称")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    tenant_name: Optional[str] = Field(None, description="归属组织名称")
    tenant_code: Optional[str] = Field(None, description="归属组织代号")
    tenant_logo: Optional[str] = Field(None, description="归属组织Logo")
    tenant_theme_color: Optional[str] = Field(None, description="归属组织主题色")
    team_id: Optional[PydanticObjectId] = Field(None, description="所属小组id")
    team_name: Optional[str] = Field(None, description="所属小组名称")


class UserCandidateRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="用户id")
    email: EmailStr = Field(..., description="邮箱")
    nickname: Optional[str] = Field(None, description="昵称")
    roles: List[str] = Field([], description="角色code")


class AdminUpdateUserRequest(BaseModel):
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="头像")
    is_active: Optional[bool] = Field(None, description="是否激活")
    company_id: Optional[PydanticObjectId] = Field(None, description="所属外包公司")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    team_id: Optional[PydanticObjectId] = Field(None, description="所属小组id")
    roles: Optional[List[str]] = Field(None, description="拥有的角色列表")

    @field_validator("*", mode="before")
    @classmethod
    def empty_to_none(cls, v):
        if v == "":
            return None
        return v


class AdminUpdateUserResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="id", example="64b2f9a8d65f9a0012345678"
    )
    email: EmailStr = Field(..., description="用户邮箱")
    nickname: Optional[str] = Field(None, description="昵称")
    phone: Optional[str] = Field(None, description="手机号")
    is_active: bool = Field(..., description="是否激活")
    is_superuser: bool = Field(..., description="是否超级管理员")
    company_id: Optional[PydanticObjectId] = Field(None, description="所属外包公司")
    roles: Optional[List[str]] = Field(None, description="拥有的角色列表")
