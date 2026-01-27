from datetime import datetime, timezone
from beanie import Document
from pydantic import Field
from app.models.device import SimpleSysInfo, SimpleMotorInfo


class Metrics(Document):
    sn: str = Field(description="序列号", example="SN123456")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    sysinfo: SimpleSysInfo = Field(..., description="系统信息快照")
    motor_info: SimpleMotorInfo = Field(..., description="电机信息快照")

    class Settings:
        name = "metrics"
