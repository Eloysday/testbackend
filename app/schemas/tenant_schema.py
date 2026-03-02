from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class TenantCreate(BaseModel):
    name: str = Field(..., description="组织名称", example="鹿明苏州")
    remark: Optional[str] = Field(None, description="备注", example="鹿明苏州数采厂")


class TenantRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="组织id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="组织名称", example="鹿明苏州")
    remark: Optional[str] = Field(None, description="备注", example="鹿明苏州数采厂")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")


class TenantUpdate(BaseModel):
    remark: Optional[str] = Field(None, description="备注", example="鹿明苏州数采厂")
