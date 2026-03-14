from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class TagBase(BaseModel):
    name: str = Field(..., description="标签名称")
    code: Optional[str] = Field(None, description="标签编码")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父级标签ID")
    sort: int = Field(default=0, description="排序")
    status: str = Field(default="NORMAL", description="状态")


class TagCreate(TagBase):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class TagUpdate(BaseModel):
    name: Optional[str] = Field(None, description="标签名称")
    code: Optional[str] = Field(None, description="标签编码")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父级标签ID")
    sort: Optional[int] = Field(None, description="排序")
    status: Optional[str] = Field(None, description="状态")


class TagRead(TagBase):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="标签ID")
    path: str = Field(..., description="路径")
    level: int = Field(..., description="层级")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")


class TagTreeNode(TagRead):
    children: List["TagTreeNode"] = Field(default_factory=list)


TagTreeNode.model_rebuild()
