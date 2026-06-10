from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class AccessoryInfo(BaseModel):
    accessory_name: str = Field(description="配件名称")
    accessory_type: str = Field(description="配件类型 camera/gripper")
    gripper_type: Optional[str] = Field(None, description="夹爪类型")
    gripper_length: Optional[float] = Field(None, description="夹爪长度")
    open_min: Optional[float] = Field(None, description="最小开合度")
    open_max: Optional[float] = Field(None, description="最大开合度")
    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="相机帧率")

    model_config = ConfigDict(populate_by_name=True)


class UrdfOffsetInfo(BaseModel):
    robot_type: str = Field(description="机器人类型")
    axis: str = Field(description="轴")
    offset_value: float = Field(description="偏移值")

    model_config = ConfigDict(populate_by_name=True)


class UrdfOffsetInput(BaseModel):
    robot_type: str = Field(..., description="机器人类型")
    axis: str = Field(..., description="轴")
    offset_value: float = Field(..., description="偏移值")

    model_config = ConfigDict(populate_by_name=True)


class DeviceInfo(BaseModel):
    sn: str = Field(description="设备序列号")
    device_name: Optional[str] = Field(None, description="设备名称")
    status: str = Field(description="设备状态(NORMAL=使用中, SCRAP=报废)")
    pc_software_version: Optional[str] = Field(None, description="PC 软件版本")

    model_config = ConfigDict(populate_by_name=True)


class DeviceModelCreate(BaseModel):
    model_name: str
    type_name: str
    accessory_ids: Optional[List[PydanticObjectId]] = Field(
        None, description="配件ID 0～2 个"
    )
    urdf_offsets: Optional[List[UrdfOffsetInput]] = Field(
        None, description="URDF 偏移配置 0～10 个"
    )

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)

    def model_post_init(self, __context):
        if self.accessory_ids is not None and len(self.accessory_ids) > 2:
            raise ValueError("配件ID数量不能超过2个")
        if self.urdf_offsets is not None and len(self.urdf_offsets) > 10:
            raise ValueError("URDF偏移配置数量不能超过10个")


class DeviceModelUpdate(BaseModel):
    model_name: Optional[str] = None
    type_name: Optional[str] = None
    accessory_ids: Optional[List[PydanticObjectId]] = Field(
        None, description="配件ID 0～2 个"
    )
    urdf_offsets: Optional[List[UrdfOffsetInput]] = Field(
        None, description="URDF 偏移配置 0～10 个"
    )

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)

    def model_post_init(self, __context):
        if self.accessory_ids is not None and len(self.accessory_ids) > 2:
            raise ValueError("配件ID数量不能超过2个")
        if self.urdf_offsets is not None and len(self.urdf_offsets) > 10:
            raise ValueError("URDF偏移配置数量不能超过10个")


class DeviceModelResponse(BaseModel):
    id: PydanticObjectId = Field(alias="_id")
    model_name: str
    type_name: str
    accessory_ids: List[PydanticObjectId] = Field(default_factory=list, description="0～2 个配件ID")

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    create_time: datetime
    update_time: datetime

    accessories: List[AccessoryInfo] = Field(default_factory=list, description="配件列表")
    urdf_offsets: List[UrdfOffsetInfo] = Field(default_factory=list, description="URDF 偏移配置")
    device_count: int = Field(default=0, description="关联设备总数")
    device_top3: List[DeviceInfo] = Field(default_factory=list, description="最近设备")

    model_config = ConfigDict(populate_by_name=True)
