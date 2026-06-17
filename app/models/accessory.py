from datetime import datetime, timezone
from typing import Optional, Literal, List
from beanie import Document
from pydantic import Field, BaseModel


class CameraInfo(BaseModel):
    """相机模组中的单个相机配置（嵌入文档）"""
    camera_name: Optional[str] = Field(None, description="相机名称")
    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="帧率")
    fov_d: Optional[float] = Field(None, description="对角视场角")
    fov_v: Optional[float] = Field(None, description="垂直视场角")
    fov_h: Optional[float] = Field(None, description="水平视场角")


class Accessory(Document):
    """配件表，存储相机模组和夹爪配件信息，通过类型字段区分"""
    accessory_name: str = Field(description="配件名称（相机模组名称或夹爪名称）")
    accessory_type: Literal["camera", "gripper"] = Field(description="配件类型")

    # 相机模组字段（保留扁平字段兼容旧数据，新数据通过 cameras 数组管理）
    res_horizontal: Optional[int] = Field(None, description="水平分辨率（兼容旧数据）")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率（兼容旧数据）")
    frame_rate: Optional[int] = Field(None, description="帧率（兼容旧数据）")
    fov_d: Optional[float] = Field(None, description="对角视场角（兼容旧数据）")
    fov_v: Optional[float] = Field(None, description="垂直视场角（兼容旧数据）")
    fov_h: Optional[float] = Field(None, description="水平视场角（兼容旧数据）")

    # 相机模组列表（新增，支持多相机）
    cameras: Optional[List[CameraInfo]] = Field(None, description="相机列表（仅 accessory_type=camera 时使用）")

    # 夹爪专用字段
    gripper_type: Optional[str] = Field(None, description="夹爪类型")
    gripper_length: Optional[float] = Field(None, description="夹爪长度")
    sample_freq: Optional[int] = Field(None, description="采样频率")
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
    status: str = Field(default="NORMAL", description="状态(NORMAL, DELETE)")

    class Settings:
        name = "accessory"
