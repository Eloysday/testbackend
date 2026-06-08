from datetime import datetime
from typing import Literal, Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.task_gt import PipelineLabelSegment

PipelineReviewVerdict = Literal["pass", "reject"]


class PipelineDispatchPullRequest(BaseModel):
    machine_id: str = Field(
        ..., description="Pipeline批跑机器唯一标识", example="pipeline-node-01"
    )
    limit: int = Field(
        default=500, ge=1, le=500, description="单次领取数量上限", example=500
    )


class PipelineOverviewResponse(BaseModel):
    task_total_count: int = Field(default=0, description="Task总数")
    task_no_gt_count: int = Field(default=0, description="未建立GT的任务数")
    running_task_count: int = Field(default=0, description="运行中的任务数")
    queued_task_count: int = Field(default=0, description="排队中的任务数")
    failed_task_count: int = Field(default=0, description="有失败待处理的任务数")
    gt_updated_task_count: int = Field(default=0, description="GT已更新待重跑的任务数")


class PipelineDispatchPullItem(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="数据ID")
    session_path: str = Field(..., description="数据路径")
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶名")
    created_at: datetime = Field(..., description="创建时间（UTC）")
    collect_at: Optional[datetime] = Field(None, description="采集时间（UTC）")


class PipelineDispatchPullResponse(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    items: list[PipelineDispatchPullItem] = Field(default_factory=list)
    count: int = Field(default=0, description="本次实际领取数量")
    task_id: Optional[PydanticObjectId] = Field(None, description="本次领取的任务ID")
    out_task_id: Optional[str] = Field(None, description="本次领取的外部任务ID")
    gt_id: Optional[PydanticObjectId] = Field(
        None, description="本次批跑使用的GT记录ID"
    )
    gt_label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list,
        description="本次批跑使用的GT标注快照；同一批次只对应一个任务和一个GT",
    )
    pipeline_batch_id: Optional[int] = Field(
        None, ge=0, description="本次领取分配到的任务级批次号"
    )
    lease_expire_at: Optional[datetime] = Field(
        None, description="本批任务租约过期时间（UTC）"
    )


class PipelineResultCallbackRequest(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    machine_id: str = Field(..., description="Pipeline批跑机器唯一标识")
    data_id: Optional[PydanticObjectId] = Field(None, description="数据ID")
    session_path: Optional[str] = Field(None, description="数据路径；data_id为空时使用")
    success: bool = Field(..., description="本次批跑是否成功")
    label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list,
        description="批跑成功时回传的切分/label结果",
    )
    confidence_score: Optional[float] = Field(
        None, ge=0, le=1, description="算法切分置信度，范围0-1"
    )
    error_reason: Optional[str] = Field(None, description="批跑失败原因")

    @field_validator("session_path", mode="before")
    @classmethod
    def normalize_session_path(cls, value):
        return value.strip() if isinstance(value, str) else value


class PipelineReviewRequest(BaseModel):
    data_id: Optional[PydanticObjectId] = Field(None, description="数据ID")
    session_path: Optional[str] = Field(None, description="数据路径；data_id为空时使用")
    verdict: PipelineReviewVerdict = Field(..., description="人工核验结论：pass/reject")
    reject_reason: Optional[str] = Field(
        None, description="人工核验驳回原因；verdict=reject时建议填写"
    )

    @field_validator("session_path", mode="before")
    @classmethod
    def normalize_session_path(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("verdict", mode="before")
    @classmethod
    def normalize_verdict(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class PipelineHistoryItem(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    id: PydanticObjectId = Field(..., description="批跑历史记录ID")
    task_id: Optional[PydanticObjectId] = Field(None, description="任务ID")
    out_task_id: Optional[str] = Field(None, description="任务外部ID快照")
    data_id: PydanticObjectId = Field(..., description="数据ID")
    session_path: str = Field(..., description="数据路径快照")
    tos_bucket: Optional[str] = Field(None, description="源数据所在桶快照")
    pipeline_batch_id: int = Field(..., ge=0, description="任务级批次号")
    gt_id: Optional[PydanticObjectId] = Field(None, description="领取时使用的GT记录ID")
    attempt_no: int = Field(..., ge=0, description="领取时的重试次数快照")
    pipeline_stage: str = Field(..., description="本次批跑阶段")
    pipeline_verdict: str = Field(..., description="本次批跑核验结论")
    pipeline_gt_id: Optional[PydanticObjectId] = Field(
        None, description="本次批跑结果关联的GT记录ID"
    )
    pipeline_confidence_score: Optional[float] = Field(
        None, ge=0, le=1, description="算法切分置信度"
    )
    pipeline_error_reason: Optional[str] = Field(None, description="失败/关闭原因")
    pipeline_dispatch_status: str = Field(..., description="历史记录分发状态")
    pipeline_dispatch_machine_id: Optional[str] = Field(
        None, description="领取机器标识"
    )
    pipeline_dispatch_claimed_at: Optional[datetime] = Field(
        None, description="领取时间（UTC）"
    )
    pipeline_dispatch_lease_expire_at: Optional[datetime] = Field(
        None, description="租约过期时间（UTC）"
    )
    pipeline_checked_by: Optional[str] = Field(None, description="人工核验人邮箱")
    pipeline_checked_at: Optional[datetime] = Field(
        None, description="人工核验时间（UTC）"
    )
    pipeline_reject_reason: Optional[str] = Field(None, description="人工核验驳回原因")
    pipeline_updated_at: Optional[datetime] = Field(
        None, description="最近一次状态更新时间（UTC）"
    )
    created_at: datetime = Field(..., description="创建时间（UTC）")
    updated_at: datetime = Field(..., description="更新时间（UTC）")
