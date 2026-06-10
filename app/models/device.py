from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Device(Document):
    """设备表，存储设备的基本信息、状态和关联的设备型号"""
    tenant_id: str = Field(description="租户ID，用于组织区分")
    sn: str = Field(description="设备序列号需要全局唯一", unique=True, index=True)
    device_name: Optional[str] = Field(None, description="设备名称")
    model_name: Optional[str] = Field(None, description="关联的设备型号名称")
    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    status: str = Field(default="NORMAL", description="设备状态(NORMAL=使用中, SCRAP=报废, DELETE=已删除)")
    scrap_reason: Optional[str] = Field(None, description="报废原因")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    update_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "device"
        indexes = [
            "status",
        ]