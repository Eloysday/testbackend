from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class ProjectCreate(BaseModel):
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class ProjectRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="项目id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
