from datetime import datetime, timezone
from typing import Literal, Optional

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field, field_validator, model_validator
from pymongo import ASCENDING, DESCENDING, IndexModel


PipelineSegmentSource = Literal["ai_pre", "manual", "modified"]


class PipelineLabelSegment(BaseModel):
    start: float = Field(..., ge=0, description="分段起始时间，单位：秒")
    end: float = Field(..., gt=0, description="分段结束时间，单位：秒")
    label: str = Field(..., min_length=1, description="动作 label，自由文本")
    source: PipelineSegmentSource = Field(
        default="manual",
        description="分段来源：ai_pre=预切/mock预切，manual=人工新增，modified=人工调整",
    )

    @field_validator("label", mode="before")
    @classmethod
    def normalize_label(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.end <= self.start:
            raise ValueError("segment.end must be greater than segment.start")
        return self


class TaskGroundTruth(Document):
    tenant_id: PydanticObjectId = Field(..., description="归属组织ID，用于权限过滤")
    task_id: PydanticObjectId = Field(..., description="归属任务ID")
    out_task_id: Optional[str] = Field(
        None,
        description="创建真值记录时任务的外部任务ID快照，字段名与Task.out_task_id保持一致",
    )
    data_id: PydanticObjectId = Field(
        ..., description="真值标注所基于的Data/session ID"
    )
    session_path: str = Field(
        ...,
        description="创建真值记录时Data.session_path快照，用于历史追溯",
    )
    tos_bucket: Optional[str] = Field(
        None,
        description="创建真值记录时Data.tos_bucket快照，用于历史追溯",
    )
    label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list,
        description="不可变真值分段快照；记录创建后不原地修改，后续修改生成新记录",
    )
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    remark: Optional[str] = Field(None, description="真值记录备注")

    class Settings:
        name = "task_ground_truth"
        indexes = [
            "task_id",
            "data_id",
            "tenant_id",
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("task_id", ASCENDING),
                    ("created_at", DESCENDING),
                ],
                name="idx_gt_tenant_task_created",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("out_task_id", ASCENDING),
                    ("created_at", DESCENDING),
                ],
                name="idx_gt_tenant_out_task_created",
                partialFilterExpression={"out_task_id": {"$type": "string"}},
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("data_id", ASCENDING),
                    ("created_at", DESCENDING),
                ],
                name="idx_gt_tenant_data_created",
            ),
        ]
