from datetime import datetime
from typing import Optional, List, Literal
from pydantic import BaseModel, Field
from beanie import PydanticObjectId
from app.models.accessory import CameraInfo


class CameraInfoInput(CameraInfo):
    """相机配置入参（继承 CameraInfo 字段定义）"""
    pass


class AccessoryCreate(BaseModel):
    accessory_name: str = Field(..., description="配件名称")
    accessory_type: Literal["camera", "gripper"] = Field(
        ..., description="配件类型：camera=相机，gripper=夹爪"
    )

    # 相机模组列表（新增）
    cameras: Optional[List[CameraInfoInput]] = Field(None, description="相机列表（仅 accessory_type=camera）")

    # 相机专用字段（兼容旧数据）
    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="相机帧率")
    fov_d: Optional[float] = Field(None, description="对角视场角")
    fov_v: Optional[float] = Field(None, description="垂直视场角")
    fov_h: Optional[float] = Field(None, description="水平视场角")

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


class AccessoryUpdate(BaseModel):
    accessory_name: Optional[str] = Field(None, description="配件名称")
    accessory_type: Optional[Literal["camera", "gripper"]] = Field(
        None, description="配件类型"
    )

    cameras: Optional[List[CameraInfoInput]] = Field(None, description="相机列表")

    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="相机帧率")
    fov_d: Optional[float] = Field(None, description="对角视场角")
    fov_v: Optional[float] = Field(None, description="垂直视场角")
    fov_h: Optional[float] = Field(None, description="水平视场角")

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


class AccessoryResponse(BaseModel):
    id: PydanticObjectId = Field(alias="_id", description="配件ID")
    accessory_name: str = Field(description="配件名称")
    accessory_type: Literal["camera", "gripper"] = Field(description="配件类型")

    # 相机模组列表
    cameras: Optional[List[CameraInfo]] = Field(None, description="相机列表")

    # 相机字段（兼容旧数据）
    res_horizontal: Optional[int] = Field(None, description="水平分辨率")
    res_vertical: Optional[int] = Field(None, description="垂直分辨率")
    frame_rate: Optional[int] = Field(None, description="相机帧率")
    fov_d: Optional[float] = Field(None, description="对角视场角")
    fov_v: Optional[float] = Field(None, description="垂直视场角")
    fov_h: Optional[float] = Field(None, description="水平视场角")

    # 夹爪字段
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
    create_time: datetime = Field(description="创建时间")
    related_type_names: List[str] = Field(
        default_factory=list,
        description="关联的设备类型名称列表"
    )
