from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Optional
from beanie import Document, Indexed, PydanticObjectId
from pydantic import Field, BaseModel, ConfigDict
from pydantic.json_schema import GenerateJsonSchema


class DeviceType(str, Enum):
    LUS = "LUS"
    NIX = "NIX"
    MOS = "MOS"


class DeviceState(IntEnum):
    NOT_A_STATE = 0
    RESET = 1
    STAND = 2
    RL_WALK = 3
    RL_SITUP = 4
    RL_LIEDOWN = 5
    RL_MIMIC = 6
    STAND_WALK = 7
    RECOVER_RL_WALK = 8
    RECOVER_PREPARE = 9
    DEBUG = 10
    RL_NAV = 11
    RL_WALKARM = 12
    RL_MIMIC1 = 13
    RL_MIMIC2 = 14
    RL_MIMIC3 = 15
    RL_MIMIC4 = 16
    PUSH_UP = 17
    PULL_UP = 18


class DeviceStatus(str, Enum):
    IDLE = "IDLE"
    NORMAL = "NORMAL"
    FAULT = "FAULT"

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: dict, handler: GenerateJsonSchema
    ) -> dict:
        json_schema = handler(schema)
        json_schema.update(
            description="设备运行状态",
            examples=["IDLE(正常)", "NORMAL(正常)", "FAULT(故障)"],
        )
        return json_schema


SOFTWARES = {
    "NIX": [
        {"software_id": "lumos-agent", "type": "pip"},
        {"software_id": "lumos-nix-controller", "type": "deb"},
        {"software_id": "lumos-voice", "type": "pip"},
        {"software_id": "motor_firmware", "type": "bin"},
        {"software_id": "hub_firmware", "type": "bin"},
        {"software_id": "power_firmware", "type": "bin"},
    ],
    "LUS": [],
    "MOS": [],
}


class BaseVersions(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,  # 允许原名/别名同时生效
        extra="ignore",
    )
    lumos_agent: Optional[str] = Field(
        None, alias="lumos-agent", description="代理服务"
    )
    lumos_nix_controller: Optional[str] = Field(
        None, alias="lumos-nix-controller", description="运控"
    )
    lumos_voice: Optional[str] = Field(None, alias="lumos-voice", description="语音")
    motor_firmware: Optional[str] = Field(None, description="电机固件")
    hub_firmware: Optional[str] = Field(None, description="电机hub板固件")
    power_firmware: Optional[str] = Field(None, description="电源板固件")

    def get(self, key: str) -> Optional[str]:
        return getattr(self, key.replace("-", "_"), None)


class CurrentVersions(BaseVersions):
    sync_time: Optional[datetime] = Field(None, description="同步时间")


class PublishVersions(BaseVersions):
    pass


class SimpleSysInfo(BaseModel):
    uptime: Optional[float] = Field(None, description="运行时长（秒）", example=3666.1)
    power_percent: Optional[float] = Field(
        None, description="电量百分比（%）", example=93.1
    )
    cpu_percent: Optional[float] = Field(
        None, description="cpu百分比（%）", example=53.2
    )
    gpu_percent: Optional[float] = Field(
        None, description="gpu百分比（%）", example=13.3
    )
    mem_percent: Optional[float] = Field(
        None, description="内存百分比（%）", example=43.4
    )
    disk_percent: Optional[float] = Field(
        None, description="硬盘百分比（%）", example=53.5
    )
    cpu_temp: Optional[float] = Field(None, description="cpu温度（℃）", example=33.6)
    gpu_temp: Optional[float] = Field(None, description="gpu温度（℃）", example=10.7)


class SysInfo(SimpleSysInfo):
    sync_time: Optional[datetime] = Field(None, description="同步时间")


class BaseMotorInfo(BaseModel):
    errcode: Optional[int] = Field(None, description="错误码", example=3)
    pos: Optional[float] = Field(None, description="位置(弧度)", example=0.52713)
    vol: Optional[float] = Field(None, description="电压(V)", example=0.2)
    vel: Optional[float] = Field(None, description="转速(弧度/秒)", example=0.3)
    cur: Optional[float] = Field(None, description="电流(A)", example=0.434)
    tor: Optional[float] = Field(None, description="扭矩(牛顿・米)", example=0.535)
    temp: Optional[float] = Field(None, description="温度（℃）", example=33.6)


class SimpleMotorInfo(BaseModel):
    ARM_L: Optional[list[BaseMotorInfo]] = Field(None, description="左臂电机数据")
    ARM_R: Optional[list[BaseMotorInfo]] = Field(None, description="右臂电机数据")
    LEG_L: Optional[list[BaseMotorInfo]] = Field(None, description="左腿电机数据")
    LEG_R: Optional[list[BaseMotorInfo]] = Field(None, description="右腿电机数据")
    WAIST: Optional[list[BaseMotorInfo]] = Field(None, description="腰电机数据")


class MotorInfo(SimpleMotorInfo):
    sync_time: Optional[datetime] = Field(None, description="同步时间")


class DiagnosisResult(BaseModel):
    timestamp: datetime = Field(..., description="检测时间")
    component: str = Field(..., description="检测部件")
    status: int = Field(..., description="检测状态码, 0->正常 其他代表不同的故障状态")
    detail: str = Field(..., description="检测详情")


class Device(Document):
    """设备主文档（Beanie）"""

    sn: Indexed(str, unique=True) = Field(description="序列号", example="SN123456")
    device_type: DeviceType = Field(description="设备型号")
    name: Optional[str] = Field(None, description="设备名称", example="小鹿机器人")
    remark: Optional[str] = Field(None, description="备注", example="产线-3")

    heartbeat: Optional[datetime] = Field(None, description="最近一次心跳时间")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    manufactured_at: Optional[datetime] = Field(None, description="生产时间")

    mqtt_username: Optional[str] = None
    mqtt_password: Optional[str] = None
    mqtt_salt: Optional[str] = None
    mqtt_password_hash: Optional[str] = None

    versions: Optional[CurrentVersions] = Field(None, description="软件版本信息")
    organisation_id: PydanticObjectId = Field(description="归属组织")

    sysinfo: Optional[SysInfo] = Field(None, description="系统信息快照")
    motor_info: Optional[MotorInfo] = Field(None, description="电机信息快照")

    device_status: Optional[DeviceStatus] = Field(
        DeviceStatus.NORMAL, description="运行状态"
    )
    device_state: Optional[DeviceState] = Field(
        DeviceState.RESET, description="任务状态"
    )
    device_detail: Optional[str] = Field(None, description="详情/故障说明")

    diagnosis_results: Optional[list[DiagnosisResult]] = Field(
        None, description="自检数据"
    )

    class Settings:
        name = "device"
        indexes = [
            "device_type",
            "organisation_id",
            "device_status",
            "heartbeat",
        ]
