from datetime import datetime
from typing import Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, Field

from app.models.task_gt import PipelineLabelSegment


class TaskGTCreate(BaseModel):
    task_id: PydanticObjectId = Field(..., description="归属任务ID")
    data_id: PydanticObjectId = Field(..., description="作为真值来源的数据ID")
    label_segments: list[PipelineLabelSegment] = Field(
        ...,
        min_length=1,
        description="本次真值标注结果快照；每次修改都应创建新的真值记录",
    )
    remark: Optional[str] = Field(None, description="真值草稿/版本说明")


class TaskGTSetCurrent(BaseModel):
    gt_id: PydanticObjectId = Field(
        ..., description="要设置为当前生效真值的task_gt记录ID"
    )
    pipeline_priority: int = Field(
        default=0,
        ge=0,
        description="设置当前GT时写入任务的Pipeline批跑优先级；数值越大越优先领取",
    )
    rerun_pipeline: bool = Field(
        default=False,
        description="是否立即重跑Pipeline；为true时清空当前任务下PASS数据的旧批跑结果并重新入队",
    )


class TaskGTRerunPipelineRequest(BaseModel):
    pipeline_priority: Optional[int] = Field(
        None,
        ge=0,
        description="可选；触发重跑时同步更新任务的Pipeline批跑优先级，数值越大越优先领取",
    )


class TaskGTRerunPipelineResponse(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    task_id: PydanticObjectId = Field(..., description="任务ID")
    gt_id: PydanticObjectId = Field(..., description="当前生效GT记录ID")
    pipeline_priority: int = Field(..., description="当前任务Pipeline批跑优先级")
    matched_count: int = Field(..., description="符合重跑条件的数据条数")
    modified_count: int = Field(..., description="本次实际重置的数据条数")


class TaskGTRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="真值记录ID")
    tenant_id: PydanticObjectId = Field(..., description="归属组织ID")
    task_id: PydanticObjectId = Field(..., description="归属任务ID")
    out_task_id: Optional[str] = Field(None, description="创建真值时快照的外部任务ID")
    data_id: PydanticObjectId = Field(..., description="作为真值来源的数据ID")
    session_path: str = Field(..., description="创建真值时快照的数据存储路径")
    tos_bucket: Optional[str] = Field(None, description="创建真值时快照的对象存储桶")
    label_segments: list[PipelineLabelSegment] = Field(
        default_factory=list,
        description="真值标注结果快照；记录创建后不再修改",
    )
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    created_at: datetime = Field(..., description="创建时间")
    remark: Optional[str] = Field(None, description="真值草稿/版本说明")
    is_current: bool = Field(False, description="是否为任务当前生效真值")
