from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Device(Document):
    """设备表，存储设备的基本信息、状态和关联的设备型号"""
    tenant_id: str = Field(description="租户ID前端缓存传入做组织区分")
    sn: str = Field(description="设备序列号需要全局唯一", unique=True, index=True)
    device_name: Optional[str] = Field(None, description="设备名称")
    model_name: Optional[str] = Field(None, description="关联的设备型号名称")
    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    device_status: str = Field(default="使用中", description="设备状态只有使用中和报废两种状态")
    scrap_reason: Optional[str] = Field(None, description="报废原因")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    update_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = Field(default="NORMAL", description="状态(NORMAL, DELETE)")

    class Settings:
        name = "device"
        indexes = [
            "status",
        ]