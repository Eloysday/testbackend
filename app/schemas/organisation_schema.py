from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class OrganisationCreate(BaseModel):
    name: str = Field(..., description="客户名称", example="鹿明机器人")
    parent_id: Optional[str] = Field(None, description="上级客户id(暂不启用)")
    level: Optional[int] = Field(1, description="客户层级(暂不启用)", example="1")


class OrganisationRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="客户id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="客户名称", example="鹿明机器人")
    parent_id: Optional[str] = Field(None, description="上级客户id(暂不启用)")
    level: int = Field(1, description="客户层级(暂不启用)")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")


class OrganisationUpdate(BaseModel):
    name: Optional[str] = Field(None, description="客户名称", example="鹿明机器人")
    parent_id: Optional[str] = Field(None, description="上级客户id(暂不启用)")
    level: Optional[int] = Field(None, description="客户层级(暂不启用)")
