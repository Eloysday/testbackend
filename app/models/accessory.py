from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document
from pydantic import Field


class GripperType(Document):
    id: int = Field(description="主键ID")
    type_name: str = Field(description="类型名称")

    class Settings:
        name = "gripper_type"


class DeviceModelType(Document):
    id: int = Field(description="主键ID")
    type_name: str = Field(description="类型名称")

    class Settings:
        name = "device_model_type"


class CameraAccessory(Document):
    id: int = Field(description="主键ID")
    accessory_name: str = Field(description="配件名称")
    res_horizontal: int = Field(description="水平分辨率")
    res_vertical: int = Field(description="垂直分辨率")
    frame_rate: int = Field(description="帧率")
    fov_d: float = Field(description="对角视场角")
    fov_v: float = Field(description="垂直视场角")
    fov_h: float = Field(description="水平视场角")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "camera_accessory"


class GripperAccessory(Document):
    id: int = Field(description="主键ID")
    accessory_name: str = Field(description="配件名称")
    gripper_type: int = Field(description="夹爪类型ID")
    gripper_length: float = Field(description="夹爪长度")
    open_min: float = Field(description="最小开合度")
    open_max: float = Field(description="最大开合度")
    visual_sample_freq: Optional[int] = Field(None, description="视觉采样频率")
    visual_resolution: Optional[int] = Field(None, description="视觉分辨率")
    visual_precision: Optional[float] = Field(None, description="视觉精度")
    pressure_sample_freq: Optional[int] = Field(None, description="压力采样频率")
    pressure_array_row: Optional[int] = Field(None, description="压力阵列行数")
    pressure_array_col: Optional[int] = Field(None, description="压力阵列列数")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "gripper_accessory"


class ScrapReasonDict(Document):
    id: int = Field(description="主键ID")
    reason_name: str = Field(description="报废原因名称")

    class Settings:
        name = "scrap_reason_dict"


class DeviceModel(Document):
    id: int = Field(description="主键ID")
    model_name: str = Field(description="型号名称")
    type_name: str = Field(description="设备类型ID")
    gripper_id: Optional[int] = Field(None, description="夹爪配件ID")
    camera_id: Optional[int] = Field(None, description="相机配件ID")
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
    model_id: int = Field(description="设备型号ID")
    robot_type: str = Field(description="机器人类型")
    axis: str = Field(description="坐标轴")
    offset_value: float = Field(description="偏移值")

    class Settings:
        name = "urdf_offset_config"


class Device(Document):
    id: int = Field(description="主键ID")
    model_id: int = Field(description="设备型号ID")
    sn: str = Field(description="设备序列号")
    device_name: Optional[str] = Field(None, description="设备名称")
    camera_sdk_version: Optional[str] = Field(None, description="相机SDK版本")
    pc_software_version: Optional[str] = Field(None, description="PC软件版本")
    status: str = Field(default="使用中", description="设备状态")
    scrap_reason_id: Optional[int] = Field(None, description="报废原因ID")
    remark: Optional[str] = Field(None, description="备注")
    create_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    update_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "device"
