from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


# 新建工位
class WorkstationCreate(BaseModel):
    sn: str = Field(..., description="工位号", example="1")
    name: Optional[str] = Field(None, description="工位名称", example="数采1组1号工位")
    computer_sn: str = Field(..., description="主机号", example="s01")
    if_quality_check: bool = Field(default=True, description="是否开启在线及时评估")
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    collector_version: Optional[str] = Field(
        None, description="采集端版本号", example="v1.0.0"
    )
    remark: Optional[str] = Field(None, description="工位备注")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


# 更新工位信息
class WorkstationUpdate(BaseModel):
    name: Optional[str] = Field(None, description="工位名称", example="数采1组1号工位")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    if_quality_check: Optional[bool] = Field(None, description="是否开启在线及时评估")
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    collector_version: Optional[str] = Field(
        None, description="采集端版本号", example="v1.0.0"
    )
    remark: Optional[str] = Field(None, description="工位备注")


class WorkstationVersionReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workstation: str = Field(..., description="工位号", example="1")
    baseline0_version: Optional[str] = Field(
        None,
        description="即时评估版本号",
        example="v1.0.0",
    )
    collector_version: Optional[str] = Field(
        None,
        description="采集端版本号",
        example="v1.0.0",
    )


# 返回给前端
class WorkstationRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="id", example="64b2f9a8d65f9a0012345678"
    )
    sn: str = Field(..., description="工位SN", example="nix_111")
    name: Optional[str] = Field(None, description="工位名称", example="数采1组1号工位")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    if_quality_check: bool = Field(default=True, description="是否开启在线及时评估")
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    collector_version: Optional[str] = Field(
        None, description="采集端版本号", example="v1.0.0"
    )
    created_at: datetime = Field(..., description="创建时间")
    remark: Optional[str] = Field(None, description="工位备注")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class WorkstationTinyOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(..., description="id")
    sn: str = Field(..., description="工位SN", example="nix_111")
    name: Optional[str] = Field(None, description="工位名称", example="数采1组1号工位")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    if_quality_check: bool = Field(default=True, description="是否开启在线及时评估")
