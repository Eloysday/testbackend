from datetime import datetime, timezone
from typing import Literal, Optional
from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field, field_validator, ConfigDict
from pymongo import IndexModel
from app.models.task import normalize_task_usage_type
from app.models.task_gt import PipelineLabelSegment


PipelineStage = Literal["unlabeled", "auto", "failed", "dead_letter"]
PipelineVerdict = Literal["na", "unverified", "pass", "reject"]
PipelineDispatchStatus = Literal["PENDING", "CLAIMED", "DONE"]


MANUAL_INDEXES = {
    "uniq_normal_tenant_session_path": IndexModel(
        [("tenant_id", 1), ("session_path", 1)],
        unique=True,
        name="uniq_normal_tenant_session_path",
        partialFilterExpression={"status": "NORMAL"},
    ),
    "idx_normal_tenant_collect_created_at": IndexModel(
        [("tenant_id", 1), ("collect_at", -1), ("created_at", -1)],
        name="idx_normal_tenant_collect_created_at",
        partialFilterExpression={"status": "NORMAL"},
    ),
    "idx_normal_tenant_collect_id": IndexModel(
        [("tenant_id", 1), ("collect_at", -1), ("_id", -1)],
        name="idx_normal_tenant_collect_id",
        partialFilterExpression={"status": "NORMAL"},
    ),
}


class ArmData(BaseModel):
    arm: str = Field(..., description="手臂: single, left, right")
    merged_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )
    data_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )
    overall_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )
    skipped_count: int = Field(default=0, description="PASS, FAIL, UNKNOW", example=0)
    merged_file: Optional[str] = Field(
        None, description="merged_file", example="Merged_Trajectory/merge_stats.txt"
    )
    evaluate_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )


class DataUploadResult(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    config_id: Optional[PydanticObjectId] = Field(None, description="上传配置ID")
    config_name: Optional[str] = Field(None, description="上传配置名称")
    is_default: bool = Field(default=False, description="是否默认上传配置")
    storage_type: Optional[str] = Field(None, description="存储类型(TOS/OSS)")
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    upload_tos: Optional[bool] = Field(
        None, description="是否已上传对象存储", example=True
    )
    upload_size_bytes: Optional[int] = Field(
        None, description="上传大小(字节)", example=10485760
    )
    upload_started_at: Optional[datetime] = Field(None, description="开始上传时间")
    upload_finished_at: Optional[datetime] = Field(None, description="完成上传时间")
    upload_duration_seconds: Optional[float] = Field(
        None, description="上传总耗时(秒)", example=12.34
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Data(Document):
    task_id: Optional[PydanticObjectId] = Field(None, description="归属任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="归属排期id")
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
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    collect_at: Optional[datetime] = Field(None, description="采集时间")
    user: Optional[str] = Field(None, description="采集员邮箱")
    data_type: str = Field(
        default="UMI", description="数据类型(UMI,...)", example="UMI"
    )
    mode: Optional[str] = Field(None, description="模式")
    workstation: Optional[str] = Field(None, description="工位号")
    computer_sn: Optional[str] = Field(None, description="主机号")

    session_path: str = Field(
        ...,
        description="存储路径",
        example="all_raw_data/20260202/task_20260202W001_cup/background_01/multi_sessions_20260123_090850/session_001",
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
    bg: str = Field(default="default", description="背景", example="background_01")
    duration: Optional[int] = Field(None, description="数据时长(秒)", example=30)
    arms: list[ArmData] = Field([], description="手臂数据")
    project_id: Optional[PydanticObjectId] = Field(None, description="归属项目id")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    status: Optional[str] = Field(default="NORMAL", description="状态(NORMAL, DELETE)")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    upload_tos: Optional[bool] = Field(
        None, description="是否已上传火山云tos", example="true/false"
    )
    upload_size_bytes: Optional[int] = Field(
        None, description="上传大小(字节)", example=10485760
    )
    upload_started_at: Optional[datetime] = Field(None, description="开始上传时间")
    upload_finished_at: Optional[datetime] = Field(None, description="完成上传时间")
    upload_duration_seconds: Optional[float] = Field(
        None, description="上传总耗时(秒)", example=12.34
    )
    upload_faild_reason: Optional[str] = Field(None, description="上传失败原因")
    upload_results: list[DataUploadResult] = Field(
        default_factory=list,
        description="按上传配置维度记录的上传结果，包含默认配置",
    )
    is_lumos: bool = Field(default=False, description="是否属于鹿明上传配置数据")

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
    offline_evaluated_at: Optional[datetime] = Field(
        None, description="离线评估结果回写时间"
    )
    offline_dispatch_status: str = Field(
        default="PENDING",
        description="离线评估分发状态：PENDING, CLAIMED, DONE",
        example="PENDING",
    )
    offline_dispatch_machine_id: Optional[str] = Field(
        None, description="领取离线评估任务的机器标识"
    )
    offline_dispatch_claimed_at: Optional[datetime] = Field(
        None, description="离线评估任务领取时间"
    )
    offline_dispatch_lease_expire_at: Optional[datetime] = Field(
        None, description="离线评估任务租约过期时间"
    )
    offline_dispatch_retry_count: int = Field(
        default=0, description="离线评估任务自动领取次数", example=0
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
        description=(
            "标注Pipeline处理阶段：unlabeled=未处理，auto=算法已切分成功，"
            "failed=切分失败，dead_letter=失败超限/死信。"
            "当前Data是否为GT不由该字段表示，而由Task.gt_id关联的真值记录动态判断。"
        ),
    )
    pipeline_verdict: PipelineVerdict = Field(
        default="na",
        description=(
            "标注Pipeline质量结论：na=不适用/未进入Pipeline，"
            "unverified=已有结果但未人工核验，pass=人工核验通过，reject=人工核验不通过。"
        ),
    )
    pipeline_gt_id: Optional[PydanticObjectId] = Field(
        None,
        description=(
            "当前Data上的Pipeline结果基于的真值记录ID。"
            "若该值与Task.gt_id不一致，则接口层应视为过期结果。"
        ),
    )
    pipeline_label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list,
        description=(
            "当前最新Pipeline切分/label结果；重跑成功时覆盖。"
            "完整批跑历史单独保存在pipeline_run_history表。"
        ),
    )
    pipeline_batch_id: Optional[int] = Field(
        None,
        ge=0,
        description=(
            "当前Data上的Pipeline结果所属任务级批次号；"
            "任务首次被领取批跑时为0，后续同任务按领取顺序递增。"
        ),
    )
    pipeline_confidence_score: Optional[float] = Field(
        None,
        ge=0,
        le=1,
        description="算法切分置信度，范围0-1；人工创建或本期无算法时可为空",
    )
    pipeline_error_reason: Optional[str] = Field(
        None,
        description="Pipeline失败原因或死信说明；仅failed/dead_letter阶段使用",
    )
    pipeline_dispatch_status: PipelineDispatchStatus = Field(
        default="PENDING",
        description=(
            "Pipeline批跑领取状态：PENDING=待领取，CLAIMED=已被批跑机器领取，"
            "DONE=本轮批跑已完成/无需继续领取。"
            "批跑筛选需同时满足evaluate_status=PASS、pipeline_stage=unlabeled、"
            "pipeline_dispatch_status=PENDING。"
        ),
    )
    pipeline_dispatch_machine_id: Optional[str] = Field(
        None,
        description="领取Pipeline批跑任务的机器标识；CLAIMED状态下记录",
    )
    pipeline_dispatch_claimed_at: Optional[datetime] = Field(
        None,
        description="Pipeline批跑任务领取时间；CLAIMED状态下记录",
    )
    pipeline_dispatch_lease_expire_at: Optional[datetime] = Field(
        None,
        description="Pipeline批跑领取租约过期时间，用于机器异常后的重新领取",
    )
    pipeline_retry_count: int = Field(
        default=0,
        ge=0,
        description="Pipeline批跑重试次数；本期不接算法时默认0",
    )
    pipeline_checked_by: Optional[str] = Field(
        None,
        description="人工核验人邮箱；pipeline_verdict为pass/reject时记录",
    )
    pipeline_checked_at: Optional[datetime] = Field(
        None,
        description="人工核验时间；pipeline_verdict为pass/reject时记录",
    )
    pipeline_reject_reason: Optional[str] = Field(
        None,
        description="人工核验驳回原因；pipeline_verdict为reject时记录",
    )
    pipeline_updated_at: Optional[datetime] = Field(
        None,
        description="Pipeline结果最近更新时间",
    )

    @field_validator("task_type", mode="before")
    @classmethod
    def normalize_task_type(cls, value):
        return value or "PRO"

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)

    class Settings:
        name = "data"
        indexes = [
            "task_id",
            "sub_task_id",
            "user",
            "tenant_id",
            "created_at",
            "out_task_id",
            "task_type",
            "task_usage_type",
            "is_lumos",
            IndexModel(
                [("tenant_id", 1), ("created_at", -1)],
                name="idx_tenant_created_at",
            ),
            IndexModel(
                [("tenant_id", 1), ("user", 1)],
                name="idx_data_tenant_user",
            ),
            IndexModel(
                [("tenant_id", 1), ("project_id", 1)],
                name="idx_data_tenant_project",
            ),
            [("tenant_id", 1), ("collect_at", -1)],
            IndexModel(
                [("tenant_id", 1), ("out_task_id", 1)],
                name="idx_data_tenant_out_task_id",
            ),
            [("out_task_id", 1), ("tenant_id", 1)],
            IndexModel(
                [("tenant_id", 1), ("task_id", 1)],
                name="idx_data_tenant_task",
            ),
            [("task_id", 1), ("tenant_id", 1)],
            [("sub_task_id", 1), ("tenant_id", 1)],
            [("evaluate_status", 1), ("created_at", -1)],
            [("urdf_acone", 1), ("created_at", -1)],
            IndexModel(
                [
                    ("is_lumos", 1),
                    ("upload_tos", 1),
                    ("offline_dispatch_status", 1),
                    ("offline_dispatch_retry_count", 1),
                    ("offline_dispatch_lease_expire_at", 1),
                    ("created_at", 1),
                ],
                name="idx_lumos_offline_dispatch",
            ),
            [
                ("upload_tos", 1),
                ("offline_dispatch_status", 1),
                ("offline_dispatch_retry_count", 1),
                ("offline_dispatch_lease_expire_at", 1),
                ("created_at", 1),
            ],
            IndexModel(
                [
                    ("is_lumos", 1),
                    ("task_usage_type", 1),
                    ("baseline0", 1),
                    ("baseline1", 1),
                    ("collect_at", -1),
                    ("_id", -1),
                ],
                name="idx_public_query_lumos_usage_baseline_collect_id",
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("status", 1),
                    ("task_usage_type", 1),
                    ("collect_at", -1),
                    ("created_at", -1),
                ],
                name="idx_stats_tenant_status_usage_collect_created",
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("status", 1),
                    ("task_usage_type", 1),
                    ("project_id", 1),
                ],
                name="idx_stats_tenant_status_usage_project",
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("status", 1),
                    ("task_usage_type", 1),
                    ("sub_task_id", 1),
                    ("baseline0", 1),
                ],
                name="idx_stats_tenant_status_usage_subtask_baseline0",
            ),
            IndexModel(
                [("tenant_id", 1), ("collect_at", -1), ("created_at", -1)],
                name="idx_normal_tenant_collect_created_at",
                partialFilterExpression={"status": "NORMAL"},
            ),
            IndexModel(
                [("tenant_id", 1), ("collect_at", -1), ("_id", -1)],
                name="idx_normal_tenant_collect_id",
                partialFilterExpression={"status": "NORMAL"},
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("task_id", 1),
                    ("evaluate_status", 1),
                    ("pipeline_stage", 1),
                    ("pipeline_dispatch_status", 1),
                ],
                name="idx_data_pipeline_task_claim",
            ),
            IndexModel(
                [("tenant_id", 1), ("task_id", 1), ("pipeline_gt_id", 1)],
                name="idx_data_pipeline_task_gt",
            ),
        ]
