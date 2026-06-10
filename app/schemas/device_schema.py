from datetime import datetime
from typing import Optional, List
from beanie import PydanticObjectId
from pydantic import BaseModel, Field


class DeviceCreate(BaseModel):
    """创建设备入参"""
    tenant_id: Optional[str] = Field(None, description="租户ID，不传则使用当前用户绑定的租户")
    sn: str = Field(description="设备序列号，需要全局唯一")
    device_name: Optional[str] = Field(None, description="设备名称")
    model_name: str = Field(description="关联的设备型号名称，通过下拉列表选择")
    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    device_status: str = Field(default="使用中", description="设备状态，默认使用中")
    scrap_reason: Optional[str] = Field(None, description="报废原因")
    remark: Optional[str] = Field(None, description="备注")


class DeviceUpdate(BaseModel):
    """更新设备入参"""
    # 不可修改：tenant_id, sn, create_time, update_time
    device_name: Optional[str] = Field(None, description="设备名称")
    model_name: Optional[str] = Field(None, description="关联的设备型号名称，通过下拉列表选择")
    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    device_status: Optional[str] = Field(None, description="设备状态")
    scrap_reason: Optional[str] = Field(None, description="报废原因")
    remark: Optional[str] = Field(None, description="备注")


class DeviceResponse(BaseModel):
    """设备出参（含关联查询）"""
    id: PydanticObjectId = Field(alias="_id")
    tenant_id: str = Field(description="租户ID")
    sn: str = Field(description="设备序列号")
    device_name: Optional[str] = Field(None, description="设备名称")
    model_name: Optional[str] = Field(None, description="关联的设备型号名称")
    type_name: Optional[str] = Field(None, description="设备类型名称（从DeviceModel关联查询）")
    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    device_status: str = Field(description="设备状态")
    scrap_reason: Optional[str] = Field(None, description="报废原因")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(description="创建时间")
    update_time: datetime = Field(description="更新时间")
    status: str = Field(description="状态(NORMAL, DELETE)")

    model_config = {"populate_by_name": True}


class DeviceModelStats(BaseModel):
    """设备型号统计信息"""
    model_name: str = Field(description="型号名称")
    type_name: Optional[str] = Field(None, description="设备类型名称")
    total: int = Field(description="设备总数")
    in_use: int = Field(description="使用中数量")
    scrapped: int = Field(description="报废数量")


class DeviceStatsResponse(BaseModel):
    """设备统计响应"""
    total_count: int = Field(description="全部设备数量")
    in_use_count: int = Field(description="使用中总数")
    scrapped_count: int = Field(description="报废总数")
    model_stats: List[DeviceModelStats] = Field(description="各型号统计列表")
