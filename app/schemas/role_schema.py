from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class RoleBase(BaseModel):
    code: str = Field(..., description="角色代号")
    name: str = Field(..., description="角色名称")
    description: Optional[str] = Field(None, description="角色说明")
    permissions: List[str] = Field([], description="角色权限")


class RoleCreate(RoleBase):
    pass


class RoleUpdate(BaseModel):
    name: Optional[str] = Field(None, description="角色名称")
    description: Optional[str] = Field(None, description="角色说明")
    permissions: Optional[List[str]] = Field(None, description="角色权限")


class RoleRead(RoleBase):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="角色id", example="64b2f9a8d65f9a0012345678"
    )
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
