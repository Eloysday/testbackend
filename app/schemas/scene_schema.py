from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class SceneBase(BaseModel):
    code: str = Field(..., description="场景代码")
    name: str = Field(..., description="场景名称")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class SceneCreate(SceneBase):
    pass


class SceneUpdate(BaseModel):
    name: Optional[str] = Field(None, description="场景名称")


class SceneRead(SceneBase):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="场景id", example="64b2f9a8d65f9a0012345678"
    )
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
