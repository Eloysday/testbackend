from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId
from app.models.device import (
    DeviceType,
    CurrentVersions,
    DeviceStatus,
    SysInfo,
    DeviceState,
    MotorInfo,
    DiagnosisResult,
)


# 新建设备
class DeviceCreate(BaseModel):
    sn: str = Field(..., description="设备SN", example="nix_111")
    device_type: DeviceType = Field(..., description="目标设备型号", example="NIX")
    name: Optional[str] = Field(None, description="设备昵称", example="小鹿")
    remark: Optional[str] = Field(None, description="设备备注")
    organisation_id: PydanticObjectId = Field(..., description="所属客户")
    manufactured_at: Optional[datetime] = Field(
        None, description="生产时间, ISO-8601 字符串"
    )


# 更新设备信息
class DeviceUpdate(BaseModel):
    name: Optional[str] = Field(None, description="设备昵称", example="小鹿")
    device_type: Optional[DeviceType] = Field(
        None, description="设备型号", example="NIX"
    )
    remark: Optional[str] = Field(None, description="设备备注")
    organisation_id: Optional[PydanticObjectId] = Field(None, description="所属客户")
    manufactured_at: Optional[datetime] = Field(None, description="生产时间")


# 返回给前端
class DeviceRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="id", example="64b2f9a8d65f9a0012345678"
    )
    sn: str = Field(..., description="设备SN", example="nix_111")
    device_type: DeviceType = Field(..., description="目标设备型号", example="NIX")
    name: Optional[str] = Field(None, description="设备昵称", example="小鹿")
    heartbeat: Optional[datetime] = Field(None, description="最新心跳")
    created_at: datetime = Field(..., description="创建时间")
    manufactured_at: Optional[datetime] = Field(
        None, description="生产时间, ISO-8601 字符串"
    )
    remark: Optional[str] = Field(None, description="设备备注")
    versions: Optional[CurrentVersions] = Field(None, description="版本信息")
    sysinfo: Optional[SysInfo] = Field(None, description="设备系统信息")
    motor_info: Optional[MotorInfo] = Field(None, description="电机系统信息")
    organisation_id: Optional[PydanticObjectId] = Field(None, description="所属客户id")
    organisation_name: Optional[str] = Field(None, description="所属客户名称")
    device_status: Optional[DeviceStatus] = Field(None, description="设备状态")
    device_state: Optional[DeviceState] = Field(None, description="任务状态")
    device_detail: Optional[str] = Field(None, description="设备状态详情")
    diagnosis_results: Optional[list[DiagnosisResult]] = Field(
        None, description="自检数据"
    )


# 返回给前端mqtt凭证
class DeviceMqttCredentials(BaseModel):
    mqtt_username: Optional[str] = Field(None, description="mqtt账号")
    mqtt_password: Optional[str] = Field(None, description="mqtt密码")


class DeviceTinyOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(..., description="id")
    sn: str = Field(..., description="设备SN", example="nix_111")
    name: Optional[str] = Field(None, description="设备昵称", example="小鹿")
