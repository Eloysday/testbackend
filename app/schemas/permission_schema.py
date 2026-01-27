from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class PermissionBase(BaseModel):
    code: str = Field(..., description="权限代码")
    name: str = Field(..., description="权限名称")
    description: Optional[str] = Field(None, description="权限说明")


class PermissionCreate(PermissionBase):
    pass


class PermissionUpdate(BaseModel):
    name: Optional[str] = Field(None, description="权限名称")
    description: Optional[str] = Field(None, description="权限说明")


class PermissionRead(PermissionBase):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="权限id", example="64b2f9a8d65f9a0012345678"
    )
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
