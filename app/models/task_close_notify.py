from datetime import datetime, timezone
from typing import Optional, Any

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import IndexModel, ASCENDING


class TaskCloseNotify(Document):
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    user_id: PydanticObjectId = Field(..., description="目标用户id")
    client_type: str = Field(..., description="目标端类型(backend/collector)")
    task_id: PydanticObjectId = Field(..., description="任务id")
    event: str = Field(default="task_updated", description="事件名")
    action: str = Field(default="close", description="动作名")
    task_closed: bool = Field(default=True, description="任务是否已关闭")
    message: dict[str, Any] = Field(..., description="待发送消息体快照")
    is_sent: bool = Field(default=False, description="是否已发送")
    sent_at: Optional[datetime] = Field(None, description="发送成功时间")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "task_close_notify"
        indexes = [
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("user_id", ASCENDING),
                    ("client_type", ASCENDING),
                    ("task_id", ASCENDING),
                    ("event", ASCENDING),
                    ("action", ASCENDING),
                    ("is_sent", ASCENDING),
                ],
                unique=True,
                partialFilterExpression={"is_sent": False},
                name="uniq_task_close_notify_pending",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("user_id", ASCENDING),
                    ("client_type", ASCENDING),
                    ("is_sent", ASCENDING),
                    ("created_at", ASCENDING),
                ],
                name="idx_task_close_notify_replay",
            ),
            "tenant_id",
            "user_id",
            "task_id",
            "client_type",
        ]
