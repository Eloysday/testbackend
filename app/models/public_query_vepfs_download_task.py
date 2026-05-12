from datetime import datetime, timezone
from typing import Literal, Optional

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import IndexModel


class PublicQueryVepfsDownloadTask(Document):
    export_record_id: PydanticObjectId = Field(
        ..., description="public_query 导出记录ID"
    )
    tenant_id: Optional[PydanticObjectId] = Field(None, description="租户ID")
    bucket: str = Field(..., description="源桶名")
    session_path: str = Field(..., description="对象存储中的 session 路径")
    local_path: Optional[str] = Field(None, description="下载到 vePFS 后的本地路径")
    status: Literal["PENDING", "CLAIMED", "DONE", "FAILED"] = Field(
        default="PENDING", description="下载任务状态"
    )
    worker_id: Optional[str] = Field(None, description="当前认领任务的 worker")
    lease_expire_at: Optional[datetime] = Field(None, description="认领租约过期时间")
    claimed_at: Optional[datetime] = Field(None, description="认领时间")
    finished_at: Optional[datetime] = Field(None, description="完成时间")
    retry_count: int = Field(default=0, description="已认领/重试次数")
    error: Optional[str] = Field(None, description="最近一次失败原因")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "public_query_vepfs_download_task"
        indexes = [
            IndexModel(
                [("export_record_id", 1), ("bucket", 1), ("session_path", 1)],
                name="uniq_export_bucket_session",
                unique=True,
            ),
            [("export_record_id", 1), ("status", 1)],
            [("status", 1), ("lease_expire_at", 1), ("created_at", 1)],
        ]
