from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import DESCENDING, IndexModel

from app.models.data import PipelineDispatchStatus, PipelineStage, PipelineVerdict
from app.models.task_gt import PipelineLabelSegment


class PipelineRunHistory(Document):
    tenant_id: PydanticObjectId = Field(..., description="归属组织ID")
    task_id: Optional[PydanticObjectId] = Field(None, description="归属任务ID")
    out_task_id: Optional[str] = Field(None, description="领取时任务外部ID快照")
    data_id: PydanticObjectId = Field(..., description="Data ID")
    session_path: str = Field(..., description="Data路径快照")
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶快照")
    pipeline_batch_id: int = Field(
        ...,
        ge=0,
        description="任务维度批次号；同一任务首次领取为0，之后按领取顺序递增",
    )
    gt_id: Optional[PydanticObjectId] = Field(
        None, description="本次批跑领取时使用的GT记录ID"
    )
    attempt_no: int = Field(
        default=0,
        ge=0,
        description="领取时Data.pipeline_retry_count快照",
    )

    pipeline_stage: PipelineStage = Field(
        default="unlabeled",
        description="本次批跑记录的阶段快照",
    )
    pipeline_verdict: PipelineVerdict = Field(
        default="na",
        description="本次批跑记录的核验结论快照",
    )
    pipeline_gt_id: Optional[PydanticObjectId] = Field(
        None, description="本次批跑结果关联的GT记录ID"
    )
    pipeline_label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list,
        description="本次批跑结果分段快照",
    )
    pipeline_confidence_score: Optional[float] = Field(
        None, ge=0, le=1, description="本次批跑置信度"
    )
    pipeline_error_reason: Optional[str] = Field(
        None, description="本次批跑失败/超时/关闭原因"
    )
    pipeline_dispatch_status: PipelineDispatchStatus = Field(
        default="CLAIMED",
        description="本次批跑记录生命周期状态；CLAIMED进行中，DONE已结束",
    )
    pipeline_dispatch_machine_id: Optional[str] = Field(
        None, description="领取机器标识"
    )
    pipeline_dispatch_claimed_at: Optional[datetime] = Field(
        None, description="领取时间"
    )
    pipeline_dispatch_lease_expire_at: Optional[datetime] = Field(
        None, description="租约过期时间"
    )
    pipeline_checked_by: Optional[str] = Field(None, description="人工核验人邮箱")
    pipeline_checked_at: Optional[datetime] = Field(None, description="人工核验时间")
    pipeline_reject_reason: Optional[str] = Field(None, description="人工核验驳回原因")
    pipeline_updated_at: Optional[datetime] = Field(
        None, description="最近一次批跑状态更新时间"
    )

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "pipeline_run_history"
        indexes = [
            "tenant_id",
            "task_id",
            "data_id",
            "pipeline_batch_id",
            "gt_id",
            IndexModel(
                [("tenant_id", 1), ("data_id", 1), ("created_at", DESCENDING)],
                name="idx_pipeline_history_tenant_data_created",
            ),
            IndexModel(
                [("tenant_id", 1), ("task_id", 1), ("created_at", DESCENDING)],
                name="idx_pipeline_history_tenant_task_created",
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("task_id", 1),
                    ("pipeline_batch_id", -1),
                    ("created_at", DESCENDING),
                ],
                name="idx_pipeline_history_tenant_task_pipeline_batch_created",
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("data_id", 1),
                    ("pipeline_dispatch_status", 1),
                    ("created_at", DESCENDING),
                ],
                name="idx_pipeline_history_tenant_data_status_created",
            ),
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("task_id", 1),
                    ("data_id", 1),
                    ("pipeline_batch_id", 1),
                ],
                name="uniq_pipeline_history_tenant_task_data_pipeline_batch",
                unique=True,
            ),
        ]
