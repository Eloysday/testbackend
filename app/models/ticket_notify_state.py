from datetime import datetime, timezone
from beanie import Document, PydanticObjectId
from pymongo import IndexModel, ASCENDING
from pydantic import Field
from typing import Optional


class TicketNotifyState(Document):
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    user_id: PydanticObjectId = Field(..., description="用户id")
    last_read_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="最近一次读取新工单提醒时间",
    )
    pending_notify_last_sent: Optional[datetime] = Field(
        default=None,
        description="最近一次发送待处理工单提醒时间"
    )
    pending_notify_count: int = Field(
        default=0,
        description="待处理工单提醒数量"
    )
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "ticket_notify_state"
        indexes = [
            IndexModel(
                [("tenant_id", ASCENDING), ("user_id", ASCENDING)], unique=True
            ),
            "tenant_id",
            "user_id",
        ]
