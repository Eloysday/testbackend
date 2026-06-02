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
