from datetime import datetime, date
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from beanie import PydanticObjectId
from app.models.task import DeviceType
from app.schemas.user_schema import UserRead
from app.schemas.sub_task_schema import SubTaskRead


class TaskCreate(BaseModel):
    name: str = Field(..., description="任务名称", example="擦杯子")
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    project_id: PydanticObjectId = Field(..., description="所属项目")
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    priority: int = Field(..., description="优先级", example="0")
    expected_day_count: int = Field(..., description="预期每日采集数", example="200")
    scene_type: str = Field(description="场景类型", example="O")
    device_type: DeviceType = Field(description="设备类型", example="Portable")
    arm_count: Optional[int] = Field(default=2, description="手臂数量", example=2)
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO)")
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    team_leader: Optional[PydanticObjectId] = Field(None, description="指派督导员")
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")


class TaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="任务id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="任务名称", example="擦杯子")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    group_id: Optional[str] = Field(
        None, description="外部任务组id", example="20251221W001"
    )
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001"
    )
    status: Optional[str] = Field(None, description="状态")
    close_reason: Optional[str] = Field(None, description="关闭原因")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    project_id: PydanticObjectId = Field(..., description="所属项目id")
    project_name: Optional[str] = Field(None, description="所属项目名称")
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    sub_tasks: Optional[list[SubTaskRead]] = Field(None, description="分配信息")
    priority: int = Field(..., description="优先级", example=0)
    scene_type: str = Field(..., description="场景类型", example="W")
    scene_name: Optional[str] = Field(
        None, description="场景类型", example="办公室场景"
    )
    device_type: Optional[DeviceType] = Field(
        None, description="设备类型", example="Portable"
    )
    expected_day_count: int = Field(..., description="预期每日采集数", example="200")
    unscheduled_count: int = Field(
        default=0,
        description="未排期数量=任务总目标-排期目标总和",
        example="120",
    )
    current_data_count: int = Field(..., description="已采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="即时评估通过的数据条数", example="1000"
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
    current_upload_tos_count: int = Field(
        default=0, description="已上传TOS的数据条数", example="1000"
    )
    video_id: Optional[str] = Field(
        None,
        description="示例视频, 最终访问地址：http://<ip:port>/videos/<video_id>",
        example="video_d1fb8529-b138-4335-b5ad-7b68d872fe88.mp4",
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO)")
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    team_leader: Optional[str] = Field(None, description="督导员邮箱")
    team_leader_name: Optional[str] = Field(None, description="督导员昵称")
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")
    dispatch_status: str = Field(
        default="not_dispatched", description="任务下发状态(not_dispatched/dispatched)"
    )
    material_confirmer_id: Optional[PydanticObjectId] = Field(
        None, description="物料确认人id"
    )
    material_confirm_time: Optional[datetime] = Field(None, description="物料确认时间")


class TaskTinyOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(..., description="id")
    name: Optional[str] = Field(None, description="任务名称", example="擦杯子")
    en_name: Optional[str] = Field(
        None, description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    group_id: Optional[str] = Field(
        None, description="外部任务组id", example="20251221W001"
    )
    status: Optional[str] = Field(None, description="状态")
    close_reason: Optional[str] = Field(None, description="关闭原因")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="即时评估通过的数据条数", example="1000"
    )
    current_offline_pass_data_count: int = Field(
        default=0, description="离线评估通过的数据条数", example="1000"
    )
    current_evaluate_pass_data_count: int = Field(
        default=0, description="最终评估通过的数据条数", example="1000"
    )
    current_upload_tos_count: int = Field(
        default=0, description="已上传TOS的数据条数", example="1000"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO)")
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )


class TaskUpdate(BaseModel):
    name: Optional[str] = Field(None, description="任务名称", example="擦杯子")
    en_name: Optional[str] = Field(
        None, description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    project_id: Optional[PydanticObjectId] = Field(None, description="所属项目")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
    data_count: Optional[int] = Field(
        None, description="需要采集的数据条数", example="1000"
    )
    priority: Optional[int] = Field(None, description="优先级", example="0")
    scene_type: Optional[str] = Field(None, description="场景类型")
    device_type: Optional[DeviceType] = Field(
        None, description="设备类型", example="Portable"
    )
    expected_day_count: Optional[int] = Field(
        None, description="预期每日采集数", example="200"
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    task_type: Optional[str] = Field(None, description="任务类型(PRO/GO)")
    data_source: Optional[str] = Field(
        None, description="数据来源(data_factory/in_the_wild)"
    )
    assigned_supervisor_id: Optional[PydanticObjectId] = Field(
        None, description="指派督导员id"
    )
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")


class AssignTeamLeaderRequest(BaseModel):
    team_leader: EmailStr = Field(..., description="督导员邮箱")


class TaskCloseRequest(BaseModel):
    close_reason: Optional[str] = Field(None, description="关闭原因")


class SubTaskWithDetails(BaseModel):
    task: TaskRead
    subtask: SubTaskRead
    user: Optional[UserRead] = Field(None)
