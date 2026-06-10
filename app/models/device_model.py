from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pymongo import IndexModel
from pydantic import Field


class DeviceModel(Document):
    """设备型号表，存储设备型号的详细配置信息"""
    model_name: str = Field(description="型号名称", index=True)
    type_name: str = Field(description="设备类型")
    accessory_ids: List[PydanticObjectId] = Field(default_factory=list, description="配件ID列表")
    ram_spec: Optional[str] = Field(None, description="内存规格")
    cpu_spec: Optional[str] = Field(None, description="CPU规格")
    disk_spec: Optional[str] = Field(None, description="存储规格")
    mainboard_info: Optional[str] = Field(None, description="主板信息")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    update_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = Field(default="NORMAL", description="状态(NORMAL, DELETE)")

    class Settings:
        name = "device_model"
        indexes = [
            IndexModel(
                [("model_name", 1), ("status", 1)],
                unique=True,
                name="idx_model_name_status_unique",
            ),
        ]


class UrdfOffsetConfig(Document):
    """URDF偏移配置表，存储机器人URDF文件的偏移量配置"""
    model_name: str = Field(description="设备型号名称")
    robot_type: str = Field(description="机器人类型")
    axis: str = Field(description="坐标轴")
    offset_value: float = Field(description="偏移值")

    class Settings:
        name = "urdf_offset_config"