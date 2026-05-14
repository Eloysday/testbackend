from datetime import datetime, timezone
from typing import Optional, Literal, Any

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import IndexModel


class PublicQueryExportRecord(Document):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="租户ID")
    query_params: dict[str, Any] = Field(
        default_factory=dict, description="本次查询导出的请求参数"
    )
    status: Literal["PENDING", "RUNNING", "SUCCESS", "FAILED"] = Field(
        default="PENDING", description="导出任务状态"
    )
    bucket: str = Field(..., description="结果文件所在桶名")
    object_key: str = Field(..., description="结果文件对象路径")
    tos_uri: str = Field(..., description="结果文件 TOS URI")
    download_url: Optional[str] = Field(None, description="结果文件下载地址")
    file_format: str = Field(default="jsonl", description="导出文件格式")
    message: Optional[str] = Field(None, description="任务提示信息")
    total_records: Optional[int] = Field(None, description="匹配总记录数")
    exported_count: Optional[int] = Field(None, description="已导出记录数")
    export_elapsed_seconds: Optional[float] = Field(None, description="导出耗时")
    upload_elapsed_seconds: Optional[float] = Field(None, description="上传耗时")
    total_elapsed_seconds: Optional[float] = Field(None, description="总耗时")
    error: Optional[str] = Field(None, description="失败原因")
    started_at: Optional[datetime] = Field(None, description="开始执行时间")
    finished_at: Optional[datetime] = Field(None, description="结束时间")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "public_query_export_record"
        indexes = [
            IndexModel(
                [("tenant_id", 1), ("created_at", -1)],
                name="idx_tenant_created_at",
            ),
            [("status", 1), ("created_at", -1)],
        ]
