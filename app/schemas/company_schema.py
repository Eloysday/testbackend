from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class CompanyCreate(BaseModel):
    name: str = Field(..., description="外包公司名称", example="XXX公司")
    remark: Optional[str] = Field(None, description="电信项目1")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class CompanyRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="外包公司id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="外包公司名称", example="XXX公司")
    remark: Optional[str] = Field(None, description="电信项目1")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class CompanyUpdate(BaseModel):
    name: Optional[str] = Field(None, description="外包公司名称", example="XXX公司")
    remark: Optional[str] = Field(None, description="电信项目1")
