from datetime import datetime
from typing import Optional, List, Dict
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


class AccessoryInfo(BaseModel):
    accessory_name: str = Field(description="配件名称")
    accessory_type: str = Field(description="配件类型 camera/gripper")
    gripper_type: Optional[str] = Field(None, description="夹爪类型")
    gripper_length: Optional[float] = Field(None, description="夹爪长度")
    sample_freq: Optional[int] = Field(None, description="采样频率")
    open_min: Optional[float] = Field(None, description="最小开合度")
    open_max: Optional[float] = Field(None, description="最大开合度")
    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="相机帧率")

    model_config = ConfigDict(populate_by_name=True)


class RobotOffset(BaseModel):
    """单个机器人的 URDF offset 值(mm)，全部可选，Touch 传空对象 {}"""
    x: Optional[float] = Field(None, description="X 轴偏移(mm)")
    y: Optional[float] = Field(None, description="Y 轴偏移(mm)")
    z: Optional[float] = Field(None, description="Z 轴偏移(mm)")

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
        None, description="配件ID 0～N 个"
    )
    urdf: Optional[Dict[str, Dict[str, RobotOffset]]] = Field(
        None,
        description="URDF配置: {gripper_id: {robot_type: {x,y,z}}}",
    )

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)

    def model_post_init(self, __context):
        if self.urdf is not None:
            if len(self.urdf) > 10:
                raise ValueError("URDF配置中夹爪数量不能超过10个")
            for gripper_id, robots in self.urdf.items():
                if not isinstance(robots, dict) or len(robots) == 0:
                    raise ValueError(f"夹爪 '{gripper_id}' 下至少需要一个机器人类型")
                if len(robots) > 10:
                    raise ValueError(f"夹爪 '{gripper_id}' 下机器人类型不能超过10个")


class DeviceModelUpdate(BaseModel):
    type_name: Optional[str] = None
    accessory_ids: Optional[List[PydanticObjectId]] = Field(
        None, description="配件ID 0～N 个"
    )
    urdf: Optional[Dict[str, Dict[str, RobotOffset]]] = Field(
        None,
        description="URDF配置: {gripper_id: {robot_type: {x,y,z}}}",
    )

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)

    def model_post_init(self, __context):
        if self.urdf is not None:
            if len(self.urdf) > 10:
                raise ValueError("URDF配置中夹爪数量不能超过10个")
            for gripper_id, robots in self.urdf.items():
                if not isinstance(robots, dict) or len(robots) == 0:
                    raise ValueError(f"夹爪 '{gripper_id}' 下至少需要一个机器人类型")
                if len(robots) > 10:
                    raise ValueError(f"夹爪 '{gripper_id}' 下机器人类型不能超过10个")


class DeviceModelResponse(BaseModel):
    id: PydanticObjectId = Field(alias="_id")
    model_name: str
    type_name: str
    accessory_ids: List[PydanticObjectId] = Field(default_factory=list, description="配件ID列表")

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    create_time: datetime
    update_time: datetime

    accessories: List[AccessoryInfo] = Field(default_factory=list, description="配件列表")
    urdf: Optional[Dict[str, Dict[str, RobotOffset]]] = Field(
        None, description="URDF配置: {gripper_id: {robot_type: {x,y,z}}}"
    )
    device_count: int = Field(default=0, description="关联设备总数")
    device_top3: List[DeviceInfo] = Field(default_factory=list, description="最近设备")

    model_config = ConfigDict(populate_by_name=True)
