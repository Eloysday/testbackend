from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId
from app.models.device import DeviceType, PublishVersions, CurrentVersions


class ReleaseCreate(BaseModel):
    device_type: DeviceType = Field(..., description="目标设备型号", example="NIX")
    remark: Optional[str] = Field(None, description="版本描述", example="修复闪退")
    versions: PublishVersions = Field(..., description="版本信息")


class ReleaseRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(
        ..., description="版本ID", example="64b2f9a8d65f9a0012345678"
    )
    device_type: DeviceType = Field(..., description="设备型号", example="NIX")
    created_at: datetime = Field(
        ..., description="创建时间", example="2025-12-17T12:00:00Z"
    )
    remark: Optional[str] = Field(None, description="版本描述")
    versions: Optional[PublishVersions] = Field(None, description="版本信息")
    sn_list: List[str] = Field(
        default_factory=list,
        description="已绑定的 SN 列表",
        example=["SN123456", "SN654321"],
    )


class ReleasePublish(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(
        ..., description="版本ID", example="64b2f9a8d65f9a0012345678"
    )
    created_at: datetime = Field(
        ..., description="创建时间", example="2025-12-17T12:00:00Z"
    )
    remark: Optional[str] = Field(None, description="版本描述")
    publish_version: str = Field(..., description="版本号")
    current_version: Optional[str] = Field(None, description="当前版本号")


class ReleaseBindSN(BaseModel):
    sn_list: List[str] = Field(
        ...,
        max_length=500,
        description="要绑定的 SN 列表（单次 ≤500）",
        example=["SN0001", "SN0002"],
    )


class ReleaseUpgradeMsg(BaseModel):
    sn: str = Field(..., description="设备sn")
    software_id: str = Field(..., description="软件名")
    version: str = Field(..., description="版本号")


class DeviceVersions(BaseModel):
    current: Optional[CurrentVersions] = Field(None, description="当前版本信息")
    publish: Optional[PublishVersions] = Field(None, description="发布的版本信息")
