from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId
from app.models.device import SimpleSysInfo, SimpleMotorInfo
from typing import Optional


# 返回给前端
class MetricsRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="id", example="64b2f9a8d65f9a0012345678"
    )
    sn: str = Field(..., description="设备SN", example="nix_111")
    created_at: datetime = Field(..., description="创建时间")
    sysinfo: SimpleSysInfo = Field(..., description="设备系统信息")
    motor_info: Optional[SimpleMotorInfo] = Field(None, description="电机系统信息")


class MetricsList(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    total: int = Field(..., description="总数", example="100")
    items: list[MetricsRead] = Field(..., description="列表")
