from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict, field_validator
from beanie import PydanticObjectId
from app.models.sub_task import Bg
from app.models.task import DeviceType


class SubTaskCreate(BaseModel):
    remark: Optional[str] = Field(None, description="问题记录")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    data_count: int = Field(..., description="需要采集的数据条数", example=1000)
    user: Optional[str] = Field(None, description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: str = Field(..., description="主机号", example="s01")
    start_date: date = Field(..., description="开始时间", example="2026-01-27")
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class SubTaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="子任务id", example="64b2f9a8d65f9a0012345678"
    )
    remark: Optional[str] = Field(None, description="问题记录")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    user: Optional[str] = Field(None, description="数采员邮箱", example="xxx@qq.com")
    user_name: Optional[str] = Field(None, description="数采员名字", example="张三")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(..., description="开始时间", example="2026-01-27")
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    status: Optional[str] = Field(None, description="状态")
    close_reason: Optional[str] = Field(None, description="关闭原因")
    current_data_count: int = Field(..., description="已采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="即时评估通过的数据条数", example="1000"
    )
    current_unevaluated_data_count: int = Field(
        default=0, description="未评估的数据条数（baseline1为空）", example="200"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="即时评估通过的数据时长(秒)", example="1000"
    )
    current_offline_pass_data_count: int = Field(
        default=0, description="离线评估通过的数据条数", example="1000"
    )
    current_offline_pass_data_duration: int = Field(
        default=0, description="离线评估通过的数据时长(秒)", example="1000"
    )
    current_evaluate_pass_data_count: int = Field(
        default=0, description="最终评估通过的数据条数", example="1000"
    )
    current_evaluate_pass_data_duration: int = Field(
        default=0, description="最终评估通过的数据时长(秒)", example="1000"
    )
    current_urdf_acone_pass_data_count: int = Field(
        default=0, description="URDF Acone通过的数据条数", example="1000"
    )
    current_urdf_realman_pass_data_count: int = Field(
        default=0, description="URDF Realman通过的数据条数", example="1000"
    )
    current_urdf_galaxea_pass_data_count: int = Field(
        default=0, description="URDF Galaxea通过的数据条数", example="1000"
    )
    current_urdf_franka_pass_data_count: int = Field(
        default=0, description="URDF Franka通过的数据条数", example="1000"
    )
    current_urdf_x5a_parallel_pass_data_count: int = Field(
        default=0, description="URDF X5A Parallel通过的数据条数", example="1000"
    )
    current_urdf_xarm6_pass_data_count: int = Field(
        default=0, description="URDF XArm6通过的数据条数", example="1000"
    )
    current_upload_tos_count: int = Field(
        default=0, description="已上传TOS的数据条数", example="1000"
    )
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    image_ids: Optional[List[str]] = Field(None, description="采集上传的图")
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")


class SubTaskUpdate(BaseModel):
    task_id: Optional[PydanticObjectId] = Field(None, description="归属任务id")
    remark: Optional[str] = Field(None, description="问题记录")
    data_count: Optional[int] = Field(
        None, description="需要采集的数据条数", example="1000"
    )
    user: Optional[str] = Field(None, description="数采员邮箱", example="xxx@qq.com")
    workstation: Optional[str] = Field(None, description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: Optional[date] = Field(
        None, description="开始时间", example="2026-01-27"
    )
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")


class SubTaskCloseRequest(BaseModel):
    close_reason: Optional[str] = Field(None, description="关闭原因")


# 采集员当日任务
class TaskWithDetails(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    task_id: PydanticObjectId = Field(
        ..., description="任务id", example="64b2f9a8d65f9a0012345678"
    )
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    group_id: Optional[str] = Field(
        None, description="外部任务组id", example="20251221W001"
    )
    name: str = Field(..., description="任务名称", example="擦杯子")
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
    priority: Optional[int] = Field(None, description="优先级", example="0")
    scene_type: Optional[str] = Field(None, description="场景类型")
    scene_name: Optional[str] = Field(None, description="场景名字")
    device_type: Optional[DeviceType] = Field(
        None, description="设备类型", example="Portable"
    )
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    instant_evaluation_enabled: bool = Field(
        default=True, description="是否开启即时评估"
    )
    data_source: Optional[str] = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    upload_config_ids: Optional[List[PydanticObjectId]] = Field(
        None,
        description="上传配置ID列表；为空时使用租户默认配置",
    )
    task_status: Optional[str] = Field(None, description="任务状态")
    expected_day_count: Optional[int] = Field(
        None, description="预期每日采集数", example="200"
    )
    sub_task_id: PydanticObjectId = Field(
        ..., description="子任务id", example="64b2f9a8d65f9a0012345678"
    )
    subtask_status: Optional[str] = Field(None, description="排期状态")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(..., description="开始时间", example="2026-01-27")
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    current_data_count: int = Field(..., description="已采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="即时评估通过的数据条数", example="1000"
    )
    current_unevaluated_data_count: int = Field(
        default=0, description="未评估的数据条数（baseline1为空）", example="200"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="即时评估通过的数据时长(秒)", example="1000"
    )
    current_offline_pass_data_count: int = Field(
        default=0, description="离线评估通过的数据条数", example="1000"
    )
    current_offline_pass_data_duration: int = Field(
        default=0, description="离线评估通过的数据时长(秒)", example="1000"
    )
    current_evaluate_pass_data_count: int = Field(
        default=0, description="最终评估通过的数据条数", example="1000"
    )
    current_evaluate_pass_data_duration: int = Field(
        default=0, description="最终评估通过的数据时长(秒)", example="1000"
    )
    current_urdf_acone_pass_data_count: int = Field(
        default=0, description="URDF Acone通过的数据条数", example="1000"
    )
    current_urdf_realman_pass_data_count: int = Field(
        default=0, description="URDF Realman通过的数据条数", example="1000"
    )
    current_urdf_galaxea_pass_data_count: int = Field(
        default=0, description="URDF Galaxea通过的数据条数", example="1000"
    )
    current_urdf_franka_pass_data_count: int = Field(
        default=0, description="URDF Franka通过的数据条数", example="1000"
    )
    current_urdf_x5a_parallel_pass_data_count: int = Field(
        default=0, description="URDF X5A Parallel通过的数据条数", example="1000"
    )
    current_urdf_xarm6_pass_data_count: int = Field(
        default=0, description="URDF XArm6通过的数据条数", example="1000"
    )
    current_upload_tos_count: int = Field(
        default=0, description="已上传TOS的数据条数", example="1000"
    )
    video_id: Optional[str] = Field(None, description="示例视频", example="a_xx.mp4")
    video_url: Optional[str] = Field(
        None,
        description="示例视频完整访问地址",
        example="https://delivery.lumosbot.tech/task_videos/69bc05640a6204eec4cd2178.mp4",
    )
    image_ids: Optional[List[str]] = Field(None, description="采集上传的图")
    task_data_count: int = Field(
        ..., description="对应任务需要采集的数据条数", example="1000"
    )
    task_current_data_count: int = Field(
        ..., description="对应任务已采集的数据条数", example="1000"
    )
    task_current_pass_data_count: int = Field(
        ..., description="对应任务即时评估通过的数据条数", example="1000"
    )
    task_current_unevaluated_data_count: int = Field(
        default=0,
        description="对应任务未评估的数据条数（baseline1为空）",
        example="200",
    )
    task_current_offline_pass_data_count: int = Field(
        default=0, description="对应任务离线评估通过的数据条数", example="1000"
    )
    task_current_evaluate_pass_data_count: int = Field(
        default=0, description="对应任务最终评估通过的数据条数", example="1000"
    )
    task_current_urdf_acone_pass_data_count: int = Field(
        default=0, description="对应任务URDF Acone通过的数据条数", example="1000"
    )
    task_current_urdf_realman_pass_data_count: int = Field(
        default=0, description="对应任务URDF Realman通过的数据条数", example="1000"
    )
    task_current_urdf_galaxea_pass_data_count: int = Field(
        default=0, description="对应任务URDF Galaxea通过的数据条数", example="1000"
    )
    task_current_urdf_franka_pass_data_count: int = Field(
        default=0, description="对应任务URDF Franka通过的数据条数", example="1000"
    )
    task_current_urdf_x5a_parallel_pass_data_count: int = Field(
        default=0,
        description="对应任务URDF X5A Parallel通过的数据条数",
        example="1000",
    )
    task_current_urdf_xarm6_pass_data_count: int = Field(
        default=0, description="对应任务URDF XArm6通过的数据条数", example="1000"
    )
    task_current_upload_tos_count: int = Field(
        default=0, description="对应任务已上传TOS的数据条数", example="1000"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")

    @field_validator("task_type", mode="before")
    @classmethod
    def normalize_task_type(cls, value):
        return value or "PRO"


class SubTaskTinyOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(..., description="id")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    user: Optional[str] = Field(None, description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(default_factory=date.today)
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    status: Optional[str] = Field(None, description="状态")
    close_reason: Optional[str] = Field(None, description="关闭原因")
    current_pass_data_count: int = Field(
        ..., description="即时评估通过的数据条数", example="1000"
    )
    current_unevaluated_data_count: int = Field(
        default=0, description="未评估的数据条数（baseline1为空）", example="200"
    )
    current_offline_pass_data_count: int = Field(
        default=0, description="离线评估通过的数据条数", example="1000"
    )
    current_evaluate_pass_data_count: int = Field(
        default=0, description="最终评估通过的数据条数", example="1000"
    )
    current_urdf_acone_pass_data_count: int = Field(
        default=0, description="URDF Acone通过的数据条数", example="1000"
    )
    current_urdf_realman_pass_data_count: int = Field(
        default=0, description="URDF Realman通过的数据条数", example="1000"
    )
    current_urdf_galaxea_pass_data_count: int = Field(
        default=0, description="URDF Galaxea通过的数据条数", example="1000"
    )
    current_urdf_franka_pass_data_count: int = Field(
        default=0, description="URDF Franka通过的数据条数", example="1000"
    )
    current_urdf_x5a_parallel_pass_data_count: int = Field(
        default=0, description="URDF X5A Parallel通过的数据条数", example="1000"
    )
    current_urdf_xarm6_pass_data_count: int = Field(
        default=0, description="URDF XArm6通过的数据条数", example="1000"
    )
    current_upload_tos_count: int = Field(
        default=0, description="已上传TOS的数据条数", example="1000"
    )
    instant_evaluation_enabled: bool = Field(
        default=True, description="是否开启即时评估"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")


class CopyDateRangeRequest(BaseModel):
    from_date: date = Field(..., description="拷贝原日期", example="2026-01-27")
    to_date: date = Field(..., description="拷贝目标日期", example="2026-01-28")
