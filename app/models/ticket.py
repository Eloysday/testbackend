from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pymongo import IndexModel, ASCENDING, DESCENDING
from pydantic import BaseModel, Field


class TicketLog(BaseModel):
    action: str = Field(..., description="操作类型: status_change / remark")
    from_status: Optional[str] = Field(None, description="变更前状态")
    to_status: Optional[str] = Field(None, description="变更后状态")
    operator_id: PydanticObjectId = Field(..., description="操作人id")
    operated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="操作时间"
    )
    remark: Optional[str] = Field(None, description="备注内容")
    assignee_id: Optional[PydanticObjectId] = Field(None, description="被分配人id")
    processing_code: Optional[str] = Field(None, description="随机4位数字处理码")


class Ticket(Document):
    ticket_no: str = Field(..., description="工单号，唯一，格式 TK+时间戳")
    reporter_id: PydanticObjectId = Field(..., description="上报人id")
    task_id: Optional[PydanticObjectId] = Field(None, description="关联采集任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="关联子任务id")
    workstation_sn: Optional[str] = Field(None, description="工位号")
    category_id: Optional[PydanticObjectId] = Field(None, description="问题分类id")
    description: Optional[str] = Field(None, description="问题描述")
    status: str = Field(..., description="当前状态")
    resolution: Optional[str] = Field(None, description="最终处理结果")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = Field(None, description="完成时间")
    stages: List[TicketLog] = Field(default_factory=list, description="操作日志")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")

    class Settings:
        name = "ticket"
        indexes = [
            "tenant_id",
            IndexModel([("ticket_no", ASCENDING)], unique=True),
            "reporter_id",
            "status",
            "stages.assignee_id",
            IndexModel(
                [("tenant_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)]
            ),
        ]
