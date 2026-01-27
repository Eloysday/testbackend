from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document
from pydantic import Field
from app.models.device import DeviceType, PublishVersions


class Release(Document):
    device_type: DeviceType = Field(..., description="设备类型", example="NIX")
    remark: Optional[str] = Field(None, description="版本描述信息", example="1月通用版")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    sn_list: List[str] = Field(default_factory=list, description="发布的设备sn列表")
    versions: PublishVersions = Field(..., description="软件版本详情")

    class Settings:
        name = "release"
        indexes = [[("device_type", 1), ("sn_list", 1), ("created_at", -1)]]
