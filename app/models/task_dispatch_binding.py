from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import IndexModel


class TaskDispatchBinding(Document):
    task_id: PydanticObjectId = Field(..., description="任务id")
    machine_id: str = Field(..., description="评估机唯一标识")
    lease_expire_at: datetime = Field(..., description="绑定租约过期时间")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")

    class Settings:
        name = "task_dispatch_binding"
        indexes = [
            "machine_id",
            "lease_expire_at",
            IndexModel(
                [("task_id", 1)], unique=True, name="uniq_task_dispatch_binding"
            ),
        ]
