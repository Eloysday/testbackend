from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Workstation(Document):
    sn: str = Field(..., description="工位号", example="1")
    name: Optional[str] = Field(None, description="工位名称", example="数采1组1号工位")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    if_quality_check: bool = Field(default=True, description="是否开启在线及时评估")
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    collector_version: Optional[str] = Field(
        None, description="采集端版本号", example="v1.0.0"
    )
    remark: Optional[str] = Field(None, description="备注", example="产线-3")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")

    class Settings:
        name = "workstation"
