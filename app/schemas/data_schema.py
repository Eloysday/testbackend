from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict, field_validator
from beanie import PydanticObjectId
from app.models.data import (
    ArmData,
    DataUploadResult,
    PipelineDispatchStatus,
    PipelineStage,
    PipelineVerdict,
)
from app.models.task_gt import PipelineLabelSegment
from app.models.task import normalize_task_usage_type


class DataCreate(BaseModel):
    task_id: Optional[PydanticObjectId] = Field(None, description="归属任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="归属排期id")
    session_path: str = Field(
        ...,
        description="存储路径",
        example="Data/xxx/background_01/multi_sessions_20260123_090850/session_001",
    )
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    duration: Optional[int] = Field(None, description="数据时长(秒)", example=30)
    arms: list[ArmData] = Field([], description="手臂数据")
    workstation: Optional[str] = Field(None, description="工位号")
    computer_sn: Optional[str] = Field(None, description="主机号")
    bg: str = Field(default="default", description="背景")
    data_type: str = Field(
        default="UMI", description="数据类型(UMI,MOS,...)", example="UMI"
    )
    mode: Optional[str] = Field(None, description="模式")
    evaluate_status: str = Field(
        default="UNKNOW",
        description="多臂合并总结果：PASS, FAIL, UNKNOW",
        example="PASS",
    )
    status: Optional[str] = Field(default="NORMAL", description="状态(NORMAL, DELETE)")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    collect_at: Optional[datetime] = Field(
        None,
        description="采集时间。若传日期时间，必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:40.000Z 或 2026-03-19T17:21:40+08:00",
        example="2026-03-19T09:21:40.000Z",
    )
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    scene_type: Optional[str] = Field(None, description="场景代号")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: str = Field(
        default="PROD",
        description="任务用途类型(PROD/TEST)",
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    baseline1: Optional[str] = Field(
        None, description="离线评估 PASS, FAIL, UNKNOW", example="PASS"
    )
    baseline1_version: Optional[str] = Field(
        None, description="离线评估版本号", example="v1.0.0"
    )
    baseline1_bad_reason: Optional[str] = Field(
        None,
        description="离线评估没过的原因",
        example="VideoQuality-video_path:,Frequency_Consistency,FilterBadData_IntraArmPair",
    )
    baseline1_bad_reasons: Optional[list[str]] = Field(
        None, description="离线评估没过的原因列表"
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")
    urdf_acone: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_realman: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_galaxea: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_franka: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_x5a_parallel: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_xarm6: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    layout: Optional[str] = Field(
        None, description="单双臂：dual/single", example="dual"
    )
    baseline0: Optional[str] = Field(
        None, description="即时评估：PASS, FAIL, UNKNOW", example="PASS"
    )
    baseline0_bad_reasons: Optional[list[str]] = Field(
        None, description="即时评估没过的原因列表"
    )
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    merged_status: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    left_fusion: Optional[float] = Field(None, description="", example=100.0)
    right_fusion: Optional[float] = Field(None, description="", example=100.0)

    @field_validator("task_type", mode="before")
    @classmethod
    def normalize_task_type(cls, value):
        return value or "PRO"

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)


class DataDirectCreate(BaseModel):
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    session_path: str = Field(
        ...,
        description="存储路径",
        example="all_raw_data/20260409/task_xxx/background_00/session_001",
    )
    task_prompt: Optional[str] = Field(
        None,
        description="对应任务的英文描述",
        example="Pick up the cup and place it on the tray.",
    )
    description: Optional[str] = Field(
        None,
        description="对应任务的中文描述",
        example="拿起杯子并放到托盘上。",
    )
    data_type: str = Field(
        ...,
        description="数据类型(UMI,MOS,...)",
        example="UMI",
    )
    collect_at: datetime = Field(
        ...,
        description="采集时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:40.000Z 或 2026-03-19T17:21:40+08:00",
        example="2026-03-19T09:21:40.000Z",
    )
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    duration: Optional[int] = Field(None, description="数据时长(秒)", example=30)
    computer_sn: Optional[str] = Field(None, description="主机号")
    upload_tos: Optional[bool] = Field(
        None, description="是否已上传对象存储", example=True
    )
    upload_size_bytes: Optional[int] = Field(
        None, description="上传大小(字节)", example=10485760
    )
    upload_started_at: Optional[datetime] = Field(
        None,
        description="开始上传时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:40.000Z 或 2026-03-19T17:21:40+08:00",
        example="2026-03-19T09:21:40.000Z",
    )
    upload_finished_at: Optional[datetime] = Field(
        None,
        description="完成上传时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:41.000Z 或 2026-03-19T17:21:41+08:00",
        example="2026-03-19T09:21:41.000Z",
    )
    upload_duration_seconds: Optional[float] = Field(
        None, description="上传总耗时(秒)", example=12.34
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")

    @field_validator("task_prompt", "description", mode="before")
    @classmethod
    def normalize_optional_text(cls, value):
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None


class DataUpdate(BaseModel):
    session_path: str = Field(
        ...,
        description="tos存储路径",
        example="all_raw_data/20260303/task_20260302H047B_Take_down_the_dustproof_curtain_and_wipe_the_appliance__background2_microwave_oven/background_01/multi_sessions_20260303_174658/session_010",
    )
    upload_tos: Optional[bool] = Field(
        None, description="是否已上传火山云tos", example=True
    )
    upload_size_bytes: Optional[int] = Field(
        None, description="上传大小(字节)", example=10485760
    )
    upload_started_at: Optional[datetime] = Field(
        None,
        description="开始上传时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:40.000Z 或 2026-03-19T17:21:40+08:00",
        example="2026-03-19T09:21:40.000Z",
    )
    upload_finished_at: Optional[datetime] = Field(
        None,
        description="完成上传时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:41.000Z 或 2026-03-19T17:21:41+08:00",
        example="2026-03-19T09:21:41.000Z",
    )
    upload_duration_seconds: Optional[float] = Field(
        None, description="上传总耗时(秒)", example=12.34
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")


class DataUploadResultUpdate(BaseModel):
    session_path: str = Field(
        ...,
        description="存储路径",
        example="all_raw_data/20260303/task_xxx/background_01/session_010",
    )
    tenant_id: Optional[PydanticObjectId] = Field(
        None, description="归属组织id；不传时按 session_path 查询"
    )
    config_id: Optional[PydanticObjectId] = Field(
        None, description="上传配置ID；不传时按默认配置处理"
    )
    config_name: Optional[str] = Field(None, description="上传配置名称")
    storage_type: Optional[str] = Field(None, description="存储类型(TOS/OSS)")
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    upload_tos: Optional[bool] = Field(
        None, description="是否已上传对象存储", example=True
    )
    upload_size_bytes: Optional[int] = Field(
        None, description="上传大小(字节)", example=10485760
    )
    upload_started_at: Optional[datetime] = Field(
        None,
        description="开始上传时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:40.000Z 或 2026-03-19T17:21:40+08:00",
        example="2026-03-19T09:21:40.000Z",
    )
    upload_finished_at: Optional[datetime] = Field(
        None,
        description="完成上传时间。必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:41.000Z 或 2026-03-19T17:21:41+08:00",
        example="2026-03-19T09:21:41.000Z",
    )
    upload_duration_seconds: Optional[float] = Field(
        None, description="上传总耗时(秒)", example=12.34
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")


class DataEvaluateUpdate(BaseModel):
    session_path: str = Field(
        ...,
        description="tos存储路径",
        example="all_raw_data/20260303/task_20260302H047B_Take_down_the_dustproof_curtain_and_wipe_the_appliance__background2_microwave_oven/background_01/multi_sessions_20260303_174658/session_010",
    )
    baseline0: Optional[str] = Field(
        None, description="即时评估 PASS, FAIL, UNKNOW", example="PASS"
    )
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    evaluate_status: str = Field(
        default="UNKNOW",
        description="评估总结果：PASS, FAIL, UNKNOW",
        example="PASS",
    )
    baseline1: Optional[str] = Field(
        None, description="离线评估 PASS, FAIL, UNKNOW", example="PASS"
    )
    baseline1_version: Optional[str] = Field(
        None, description="离线评估版本号", example="v1.0.0"
    )
    baseline1_bad_reason: Optional[str] = Field(
        None,
        description="离线评估没过的原因",
        example="VideoQuality-video_path:,Frequency_Consistency,FilterBadData_IntraArmPair",
    )
    baseline1_bad_reasons: Optional[list[str]] = Field(
        None, description="离线评估没过的原因列表"
    )
    urdf_acone: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_acone_reason: Optional[str] = Field(None, description="acone urdf失败原因")
    urdf_realman: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_realman_reason: Optional[str] = Field(None, description="realman urdf失败原因")
    urdf_galaxea: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_galaxea_reason: Optional[str] = Field(None, description="galaxea urdf失败原因")
    urdf_franka: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_franka_reason: Optional[str] = Field(None, description="franka urdf失败原因")
    urdf_x5a_parallel: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_x5a_parallel_reason: Optional[str] = Field(
        None, description="x5a parallel urdf失败原因"
    )
    urdf_xarm6: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_xarm6_reason: Optional[str] = Field(None, description="xarm6 urdf失败原因")
    layout: Optional[str] = Field(
        None, description="单双臂：dual/single", example="dual"
    )
    merged_status: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    left_fusion: Optional[float] = Field(None, description="", example=100.0)
    right_fusion: Optional[float] = Field(None, description="", example=100.0)
    failure_reason: Optional[str] = Field(
        None, description="即时评估失败细节，对应baseline0_bad_reason_detail"
    )
    failure_base_codes: Optional[str] = Field(
        None, description="即时评估失败基础编码，使用|分隔，对应baseline0_bad_reasons"
    )


class EvaluateDispatchPullRequest(BaseModel):
    machine_id: str = Field(
        ..., description="评估机唯一标识", example="evaluate-node-01"
    )
    limit: int = Field(
        default=500, ge=1, le=500, description="单次领取数量上限", example=500
    )


class EvaluateDispatchPullItem(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="数据id")
    session_path: str = Field(..., description="数据路径")
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    device_type: Optional[str] = Field(None, description="设备类型/夹爪类型")
    created_at: datetime = Field(..., description="创建时间（UTC）")
    collect_at: Optional[datetime] = Field(None, description="采集时间（UTC）")


class EvaluateDispatchPullResponse(BaseModel):
    items: list[EvaluateDispatchPullItem] = Field(default_factory=list)
    count: int = Field(default=0, description="本次实际领取数量")
    lease_expire_at: Optional[datetime] = Field(
        None, description="本批任务租约过期时间（UTC）"
    )


class DataRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="数据id", example="64b2f9a8d65f9a0012345678"
    )
    task_id: Optional[PydanticObjectId] = Field(
        None, description="所属任务id", example="64b2f9a8d65f9a0012345678"
    )
    task_name: Optional[str] = Field(None, description="任务名字")
    sub_task_id: Optional[PydanticObjectId] = Field(
        None, description="所属排期id", example="64b2f9a8d65f9a0012345678"
    )
    project_id: Optional[PydanticObjectId] = Field(
        None, description="所属项目id", example="64b2f9a8d65f9a0012345678"
    )
    project_name: Optional[str] = Field(
        None, description="所属项目名称", example="电信"
    )
    workstation: Optional[str] = Field(None, description="工位号")
    computer_sn: Optional[str] = Field(None, description="主机号")
    user: Optional[str] = Field(None, description="采集员邮箱")
    user_name: Optional[str] = Field(None, description="采集员名字")
    collect_at: Optional[datetime] = Field(None, description="采集时间（UTC）")
    created_at: datetime = Field(..., description="创建时间（UTC）")
    bg: Optional[str] = Field(default="default", description="背景")
    session_path: str = Field(
        ...,
        description="存储路径",
        example="Data/xxx/background_01/multi_sessions_20260123_090850/session_001",
    )
    task_prompt: Optional[str] = Field(
        None,
        description="对应任务的英文描述",
        example="Pick up the cup and place it on the tray.",
    )
    description: Optional[str] = Field(
        None,
        description="对应任务的中文描述",
        example="拿起杯子并放到托盘上。",
    )
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    duration: Optional[int] = Field(None, description="数据时长(秒)", example=30)
    arms: list[ArmData] = Field([], description="手臂数据")
    evaluate_status: str = Field(
        default="UNKNOW",
        description="多臂合并总结果：PASS, FAIL, UNKNOW",
        example="PASS",
    )
    data_type: Optional[str] = Field(
        default="UMI", description="数据类型(UMI,...)", example="UMI"
    )
    mode: Optional[str] = Field(None, description="模式")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")
    status: Optional[str] = Field(default="NORMAL", description="状态(NORMAL, DELETE)")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    scene_type: Optional[str] = Field(None, description="场景代号")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: str = Field(
        default="PROD",
        description="任务用途类型(PROD/TEST)",
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    urdf_acone: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_acone_reason: Optional[str] = Field(None, description="acone urdf失败原因")
    urdf_realman: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_realman_reason: Optional[str] = Field(None, description="realman urdf失败原因")
    urdf_galaxea: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_galaxea_reason: Optional[str] = Field(None, description="galaxea urdf失败原因")
    urdf_franka: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_franka_reason: Optional[str] = Field(None, description="franka urdf失败原因")
    urdf_x5a_parallel: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_x5a_parallel_reason: Optional[str] = Field(
        None, description="x5a parallel urdf失败原因"
    )
    urdf_xarm6: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    urdf_xarm6_reason: Optional[str] = Field(None, description="xarm6 urdf失败原因")
    upload_tos: Optional[bool] = Field(
        None, description="是否已上传火山云tos", example="true/false"
    )
    upload_size_bytes: Optional[int] = Field(
        None, description="上传大小(字节)", example=10485760
    )
    upload_started_at: Optional[datetime] = Field(
        None, description="开始上传时间（UTC）"
    )
    upload_finished_at: Optional[datetime] = Field(
        None, description="完成上传时间（UTC）"
    )
    upload_duration_seconds: Optional[float] = Field(
        None, description="上传总耗时(秒)", example=12.34
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")
    upload_results: list[DataUploadResult] = Field(
        default_factory=list,
        description="按上传配置维度记录的上传结果，包含默认配置",
    )
    is_lumos: bool = Field(default=False, description="是否属于鹿明上传配置数据")
    baseline1: Optional[str] = Field(
        None, description="离线评估 PASS, FAIL, UNKNOW", example="PASS"
    )
    baseline1_version: Optional[str] = Field(
        None, description="离线评估版本号", example="v1.0.0"
    )
    baseline1_bad_reason: Optional[str] = Field(
        None,
        description="离线评估没过的原因",
        example="VideoQuality-video_path:,Frequency_Consistency,FilterBadData_IntraArmPair",
    )
    baseline1_bad_reasons: Optional[list[str]] = Field(
        None, description="离线评估没过的原因列表"
    )
    offline_evaluated_at: Optional[datetime] = Field(
        None, description="离线评估结果回写时间（UTC）"
    )
    baseline0: Optional[str] = Field(
        None, description="即时评估：PASS, FAIL, UNKNOW", example="PASS"
    )
    baseline0_bad_reason_detail: Optional[str] = Field(
        None, description="即时评估没过的详细原因"
    )
    baseline0_bad_reasons: Optional[list[str]] = Field(
        None, description="即时评估没过的原因列表"
    )
    baseline0_version: Optional[str] = Field(
        None, description="即时评估版本号", example="v1.0.0"
    )
    merged_status: Optional[str] = Field(
        None, description="PASS, FAIL, UNKNOW", example="PASS"
    )
    left_fusion: Optional[float] = Field(None, description="", example=100.0)
    right_fusion: Optional[float] = Field(None, description="", example=100.0)
    pipeline_stage: PipelineStage = Field(
        default="unlabeled",
        description="标注Pipeline处理阶段：unlabeled/auto/failed/dead_letter",
    )
    pipeline_verdict: PipelineVerdict = Field(
        default="na",
        description="标注Pipeline质量结论：na/unverified/pass/reject",
    )
    pipeline_gt_id: Optional[PydanticObjectId] = Field(
        None, description="当前Data上的Pipeline结果基于的GT记录ID"
    )
    pipeline_label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list, description="当前最新Pipeline切分结果"
    )
    pipeline_batch_id: Optional[int] = Field(
        None, ge=0, description="当前Pipeline结果所属任务级批次号"
    )
    pipeline_confidence_score: Optional[float] = Field(
        None, ge=0, le=1, description="算法切分置信度，范围0-1"
    )
    pipeline_error_reason: Optional[str] = Field(
        None, description="Pipeline失败原因或死信说明"
    )
    pipeline_dispatch_status: PipelineDispatchStatus = Field(
        default="PENDING",
        description="Pipeline批跑领取状态：PENDING/CLAIMED/DONE",
    )
    pipeline_dispatch_machine_id: Optional[str] = Field(
        None, description="领取Pipeline任务的机器标识"
    )
    pipeline_dispatch_claimed_at: Optional[datetime] = Field(
        None, description="Pipeline任务领取时间（UTC）"
    )
    pipeline_dispatch_lease_expire_at: Optional[datetime] = Field(
        None, description="Pipeline任务领取租约过期时间（UTC）"
    )
    pipeline_retry_count: int = Field(default=0, ge=0, description="Pipeline重试次数")
    pipeline_checked_by: Optional[str] = Field(None, description="人工核验人邮箱")
    pipeline_checked_at: Optional[datetime] = Field(
        None, description="人工核验时间（UTC）"
    )
    pipeline_reject_reason: Optional[str] = Field(None, description="人工核验驳回原因")
    pipeline_updated_at: Optional[datetime] = Field(
        None, description="Pipeline结果最近更新时间（UTC）"
    )

    @field_validator("task_type", mode="before")
    @classmethod
    def normalize_task_type(cls, value):
        return value or "PRO"

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)
