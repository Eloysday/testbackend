from datetime import datetime
from typing import List, Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, Field

from app.core.data_scope import DATA_SCOPE_SELF, get_default_data_scope_weight


class RoleBase(BaseModel):
    code: str = Field(..., description="角色代号")
    name: str = Field(..., description="角色名称")
    description: Optional[str] = Field(None, description="角色说明")
    permissions: List[str] = Field(default_factory=list, description="角色权限")
    data_scope: str = Field(default=DATA_SCOPE_SELF, description="数据范围")
    data_scope_weight: int = Field(
        default_factory=lambda: get_default_data_scope_weight(DATA_SCOPE_SELF),
        description="数据范围权重",
    )


class RoleCreate(RoleBase):
    pass


class RoleUpdate(BaseModel):
    name: Optional[str] = Field(None, description="角色名称")
    description: Optional[str] = Field(None, description="角色说明")
    permissions: Optional[List[str]] = Field(None, description="角色权限")
    data_scope: Optional[str] = Field(None, description="数据范围")
    data_scope_weight: Optional[int] = Field(None, description="数据范围权重")


class RoleRead(RoleBase):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="角色id", example="64b2f9a8d65f9a0012345678"
    )
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
