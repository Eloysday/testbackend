from datetime import datetime, timezone
from typing import Optional, Literal, List
from beanie import Document, ObjectId
from pydantic import Field
from beanie import PydanticObjectId



class Accessory(Document):
    """配件表，存储相机和夹爪配件信息，通过类型字段区分"""
    #id: int = Field(description="主键ID")使用_id
    accessory_name: str = Field(description="配件名称")
    accessory_type: Literal["camera", "gripper"] = Field(description="配件类型")
    # 相机专用字段
    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="帧率")
    fov_d: Optional[float] = Field(None, description="对角视场角")
    fov_v: Optional[float] = Field(None, description="垂直视场角")
    fov_h: Optional[float] = Field(None, description="水平视场角")
    
    # 夹爪专用字段（gripper_type改为字符串，前端硬编码传入）
    gripper_type: Optional[str] = Field(None, description="夹爪类型")
    gripper_length: Optional[float] = Field(None, description="夹爪长度")
    open_min: Optional[float] = Field(None, description="最小开合度")
    open_max: Optional[float] = Field(None, description="最大开合度")
    visual_sample_freq: Optional[int] = Field(None, description="视觉采样频率")
    visual_resolution: Optional[int] = Field(None, description="视觉分辨率")
    visual_precision: Optional[float] = Field(None, description="视觉精度")
    pressure_sample_freq: Optional[int] = Field(None, description="压力采样频率")
    pressure_array_row: Optional[int] = Field(None, description="压力阵列行数")
    pressure_array_col: Optional[int] = Field(None, description="压力阵列列数")
    
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "accessory"


class DeviceModel(Document):
    model_name: str = Field(description="手动输入型号名称")
    type_name: str = Field(description="设备类型前端选择传入")
    #夹爪
    gripper_id: Optional[PydanticObjectId] = Field(None, description="关联夹爪配件ID")
    urdf_id: Optional[PydanticObjectId] = Field(None, description="URDF模型ID单独存urdf连表，选择含有夹爪配件的必选项")
    #相机
    camera_id: Optional[PydanticObjectId] = Field(None, description="关联相机配件ID")
    #pc go
    ram_spec: Optional[str] = Field(None, description="内存规格")
    cpu_spec: Optional[str] = Field(None, description="CPU规格")
    disk_spec: Optional[str] = Field(None, description="存储规格")
    mainboard_info: Optional[str] = Field(None, description="主板信息")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    update_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "device_model"


class UrdfOffsetConfig(Document):
    model_id: PydanticObjectId = Field(description="设备型号ID")
    robot_type: str = Field(description="机器人类型,前端限制为ac-one realman franka galxea")
    axis: str = Field(description="坐标轴")
    offset_value: float = Field(description="偏移值")

    class Settings:
        name = "urdf_offset_config"


class Device(Document):
    sn: str = Field(description="设备序列号")
    device_name: Optional[str] = Field(None, description="设备名称")

    model_id: PydanticObjectId = Field(description="关联的设备型号ID")

    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    status: str = Field(default="使用中", description="设备状态")
    scrap_reason: Optional[str] = Field(None, description="报废原因")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    update_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "device"
