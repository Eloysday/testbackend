from datetime import datetime, date
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict, EmailStr, field_validator
from beanie import PydanticObjectId
from app.models.task import DeviceType, GTStatus, normalize_task_usage_type
from app.schemas.task_gt_schema import TaskGTRead
from app.schemas.user_schema import UserRead
from app.schemas.sub_task_schema import SubTaskRead


class TaskCreate(BaseModel):
    name: str = Field(..., description="任务名称", example="擦杯子")
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    project_id: PydanticObjectId = Field(..., description="所属项目")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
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
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: str = Field(
        default="PROD",
        description="任务用途类型(PROD/TEST)",
    )
    instant_evaluation_enabled: bool = Field(
        default=True, description="是否开启即时评估"
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    assigned_supervisor_emails: Optional[List[str]] = Field(
        None, description="督导员邮箱列表"
    )
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")
    upload_config_ids: Optional[List[PydanticObjectId]] = Field(
        None,
        description="上传配置ID列表；为空时使用租户默认配置",
    )

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)


class AssignedSupervisorRead(BaseModel):
    email: str = Field(..., description="督导员邮箱")
    name: str = Field(..., description="督导员昵称")


class UploadConfigTinyRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="配置ID")
    name: str = Field(..., description="配置名称")
    storage_type: str = Field(..., description="存储类型(TOS/OSS)")
    is_default: bool = Field(default=False, description="是否为默认配置")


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
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    project_id: PydanticObjectId = Field(..., description="所属项目id")
    project_name: Optional[str] = Field(None, description="所属项目名称")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    sub_tasks: Optional[list[SubTaskRead]] = Field(None, description="分配信息")
    priority: int = Field(..., description="优先级", example=0)
    gt_id: Optional[PydanticObjectId] = Field(None, description="当前生效GT记录ID")
    gt_status: GTStatus = Field(
        default="no_gt",
        description="Task级GT状态：no_gt/has_gt/gt_updated",
        example="no_gt",
    )
    current_gt: Optional[TaskGTRead] = Field(None, description="当前生效GT完整信息")
    pipeline_status: Optional[str] = Field(
        None,
        description="任务批跑状态: not_started/queued/running/failed/completed; 无GT时为空",
    )
    pipeline_priority: int = Field(
        default=0,
        description="Pipeline批跑调度优先级；数值越大越优先领取",
        example=0,
    )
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
    pipeline_total_count: int = Field(
        default=0, description="可参与Pipeline统计的数据条数，口径为最终评估PASS"
    )
    pipeline_unlabeled_count: int = Field(
        default=0, description="Pipeline未批跑/待批跑的数据条数"
    )
    pipeline_claimed_count: int = Field(default=0, description="Pipeline已领取数据条数")
    pipeline_auto_count: int = Field(default=0, description="Pipeline自动切分成功条数")
    pipeline_failed_count: int = Field(default=0, description="Pipeline切分失败条数")
    pipeline_dead_letter_count: int = Field(
        default=0, description="Pipeline失败超限/死信条数"
    )
    pipeline_unverified_count: int = Field(
        default=0, description="Pipeline结果待人工核验条数"
    )
    pipeline_pass_count: int = Field(default=0, description="Pipeline人工核验通过条数")
    pipeline_reject_count: int = Field(
        default=0, description="Pipeline人工核验驳回条数"
    )
    pipeline_stale_count: int = Field(
        default=0, description="Pipeline结果基于旧GT、需要重跑的数据条数"
    )
    video_id: Optional[str] = Field(
        None,
        description="示例视频, 最终访问地址：http://<ip:port>/videos/<video_id>",
        example="video_d1fb8529-b138-4335-b5ad-7b68d872fe88.mp4",
    )
    video_url: Optional[str] = Field(
        None,
        description="示例视频完整访问地址",
        example="https://delivery.lumosbot.tech/task_videos/69bc05640a6204eec4cd2178.mp4",
    )
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: str = Field(
        default="PROD",
        description="任务用途类型(PROD/TEST)",
    )
    instant_evaluation_enabled: bool = Field(
        default=True, description="是否开启即时评估"
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    assigned_supervisor_emails: Optional[List[str]] = Field(
        None, description="督导员邮箱列表"
    )
    assigned_supervisor_names: Optional[List[str]] = Field(
        None, description="督导员昵称列表"
    )
    assigned_supervisors: Optional[List[AssignedSupervisorRead]] = Field(
        None, description="督导员信息列表"
    )
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")
    upload_config_ids: Optional[List[PydanticObjectId]] = Field(
        None,
        description="上传配置ID列表；为空时使用租户默认配置",
    )
    upload_config_names: Optional[List[str]] = Field(
        None, description="上传配置名称列表"
    )
    upload_configs: Optional[List[UploadConfigTinyRead]] = Field(
        None, description="上传配置简要信息列表"
    )
    scheduled_target_count: int = Field(default=0, description="已排期目标总量")
    display_status: Optional[str] = Field(
        None,
        description=(
            "任务展示状态枚举: "
            "not_dispatched(未下发)/"
            "unscheduled(未排期)/"
            "scheduling(排期中)/"
            "pending(待执行)/"
            "in_progress(进行中)/"
            "complete(已完成)/"
            "uncomplete(未完成)/"
            "closed(已关闭)"
        ),
    )
    is_overdue: bool = Field(default=False, description="是否曾逾期(历史标记)")
    overdue_at: Optional[datetime] = Field(None, description="首次逾期时间")
    dispatch_status: str = Field(
        default="not_dispatched", description="任务下发状态(not_dispatched/dispatched)"
    )
    material_confirmer_id: Optional[PydanticObjectId] = Field(
        None, description="物料确认人id"
    )
    material_confirm_time: Optional[datetime] = Field(None, description="物料确认时间")

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)


class TaskUnlistedPageItem(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")
    name: str = Field(..., description="任务名称")
    en_name: str = Field(..., description="任务英文名称")
    scene_type: Optional[str] = Field(None, description="场景代号")
    scene_name: Optional[str] = Field(None, description="场景名称")
    device_type: Optional[DeviceType] = Field(None, description="夹爪类型")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    current_evaluate_pass_data_count: int = Field(
        default=0, description="最终评估通过的数据条数"
    )
    video_id: Optional[str] = Field(None, description="示例视频")
    video_url: Optional[str] = Field(None, description="示例视频完整访问地址")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)")
    created_at: datetime = Field(..., description="创建时间")


class TaskUnlistedPageRequest(BaseModel):
    current: int = Field(default=1, ge=1, description="第几页，从 1 开始")
    size: int = Field(default=20, ge=1, le=200, description="每页条数")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    kw: str = Field(default="", description="关键字，模糊匹配任务ID/中英文名称")
    out_task_id: Optional[str] = Field(None, description="任务ID，精确匹配")
    device_types: Optional[List[str]] = Field(
        None, description="夹爪类型列表，支持多值"
    )
    arm_count: Optional[int] = Field(None, description="手臂数量，1=单臂，2=双臂")
    out_task_ids: Optional[List[str]] = Field(
        None, description="已上架任务 out_task_id 列表，返回时会排除这些任务"
    )
    current_evaluate_pass_data_count_min: Optional[int] = Field(
        None, ge=0, description="最终通过量最小值"
    )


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
    scheduled_target_count: int = Field(default=0, description="已排期目标总量")
    display_status: Optional[str] = Field(
        None,
        description=(
            "任务展示状态枚举: "
            "not_dispatched(未下发)/"
            "unscheduled(未排期)/"
            "scheduling(排期中)/"
            "pending(待执行)/"
            "in_progress(进行中)/"
            "complete(已完成)/"
            "uncomplete(未完成)/"
            "closed(已关闭)"
        ),
    )
    is_overdue: bool = Field(default=False, description="是否曾逾期(历史标记)")
    overdue_at: Optional[datetime] = Field(None, description="首次逾期时间")
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tag_names: Optional[List[str]] = Field(None, description="标签名称列表")
    tag_paths: Optional[List[str]] = Field(None, description="标签完整路径列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: str = Field(
        default="PROD",
        description="任务用途类型(PROD/TEST)",
    )
    instant_evaluation_enabled: bool = Field(
        default=True, description="是否开启即时评估"
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)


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
    task_type: Optional[str] = Field(None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: Optional[str] = Field(None, description="任务用途类型(PROD/TEST)")
    instant_evaluation_enabled: Optional[bool] = Field(
        None, description="是否开启即时评估"
    )
    data_source: Optional[str] = Field(
        None, description="数据来源(data_factory/in_the_wild)"
    )
    assigned_supervisor_emails: Optional[List[str]] = Field(
        None, description="督导员邮箱列表"
    )
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")
    upload_config_ids: Optional[List[PydanticObjectId]] = Field(
        None,
        description="上传配置ID列表；为空时使用租户默认配置",
    )

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)


class AssignTeamLeaderRequest(BaseModel):
    assigned_supervisor_emails: List[EmailStr] = Field(
        ..., description="督导员邮箱列表"
    )


class TaskCloseRequest(BaseModel):
    close_reason: Optional[str] = Field(None, description="关闭原因")


class TaskVideoDirectUploadPrepareRequest(BaseModel):
    filename: str = Field(..., description="原始文件名", example="demo_video.mov")
    content_type: Optional[str] = Field(
        None, description="文件类型", example="video/quicktime"
    )
    size_bytes: Optional[int] = Field(
        None, description="文件大小(字节)", example=314572800
    )


class TaskVideoDirectUploadPrepareRead(BaseModel):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    task_id: PydanticObjectId = Field(..., description="任务ID")
    bucket: str = Field(..., description="上传目标桶")
    object_key: str = Field(..., description="原始视频上传对象 key")
    upload_url: str = Field(..., description="预签名上传地址")
    method: str = Field(default="PUT", description="上传方法")
    content_type: str = Field(..., description="要求上传的文件类型")
    expires_in_seconds: int = Field(..., description="上传地址有效期(秒)")
    max_file_size_bytes: int = Field(..., description="允许上传的最大文件大小")


class TaskVideoDirectUploadConfirmRequest(BaseModel):
    object_key: Optional[str] = Field(
        None, description="已上传的原始视频对象 key，不传则按任务默认原始 key 处理"
    )


class SubTaskWithDetails(BaseModel):
    task: TaskRead
    subtask: SubTaskRead
    user: Optional[UserRead] = Field(None)
