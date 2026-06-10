from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


# ============================================================================
# 配件信息（支持 0～2 个）
# 字段完全按你要求：返回全部配件展示字段
# ============================================================================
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


# ============================================================================
# URDF 偏移配置（支持 0～4 个）- 出参
# ============================================================================
class UrdfOffsetInfo(BaseModel):
    robot_type: str = Field(description="机器人类型")
    axis: str = Field(description="轴")
    offset_value: float = Field(description="偏移值")

    model_config = ConfigDict(populate_by_name=True)


# ============================================================================
# URDF 偏移配置 - 入参（新增/修改时使用）
# ============================================================================
class UrdfOffsetInput(BaseModel):
    robot_type: str = Field(..., description="机器人类型")
    axis: str = Field(..., description="轴")
    offset_value: float = Field(..., description="偏移值")

    model_config = ConfigDict(populate_by_name=True)


# ============================================================================
# 关联设备信息（固定最多 3 个）
# ============================================================================
class DeviceInfo(BaseModel):
    sn: str = Field(description="设备序列号")
    device_name: Optional[str] = Field(None, description="设备名称")
    status: str = Field(description="设备状态(NORMAL=使用中, SCRAP=报废)")
    pc_software_version: Optional[str] = Field(None, description="PC 软件版本")

    model_config = ConfigDict(populate_by_name=True)


# ============================================================================
# 创建（DeviceModel 存储多个配件 ID：0～2 个）
# ============================================================================
class DeviceModelCreate(BaseModel):
    model_name: str
    type_name: str
    accessory_ids: Optional[List[PydanticObjectId]] = Field(None, description="配件ID 0～2 个")
    urdf_offsets: Optional[List[UrdfOffsetInput]] = Field(None, description="URDF 偏移配置 0～4 个")

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


# ============================================================================
# 更新（DeviceModel）
# ============================================================================
class DeviceModelUpdate(BaseModel):
    model_name: Optional[str] = None
    type_name: Optional[str] = None
    accessory_ids: Optional[List[PydanticObjectId]] = Field(None, description="配件ID 0～2 个")
    urdf_offsets: Optional[List[UrdfOffsetInput]] = Field(None, description="URDF 偏移配置 0～4 个")

    ram_spec: Optional[str] = None
    cpu_spec: Optional[str] = None
    disk_spec: Optional[str] = None
    mainboard_info: Optional[str] = None
    remark: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


# ============================================================================
# ===================== 【最终出参】超长完整版 ==============================
# 一次返回给前端所有数据：
# ✅ 0～2 个配件
# ✅ 0～4 个 URDF
# ✅ 总数 + 最多 3 台设备
# ============================================================================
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

    # ------------------------------
    # 配件信息：0～2 个
    # ------------------------------
    accessories: List[AccessoryInfo] = Field(
        default_factory=list,
        description="配件列表 0～2 个"
    )

    # ------------------------------
    # URDF 配置：0～4 个
    # ------------------------------
    urdf_offsets: List[UrdfOffsetInfo] = Field(
        default_factory=list,
        description="URDF 偏移配置 0～4 个"
    )

    # ------------------------------
    # 设备信息：总数 + 最多 3 条
    # ------------------------------
    device_count: int = Field(default=0, description="关联设备总数")
    device_top3: List[DeviceInfo] = Field(
        default_factory=list,
        description="最近设备 最多 3 条"
    )

    model_config = ConfigDict(populate_by_name=True)