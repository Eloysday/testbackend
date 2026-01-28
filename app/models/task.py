from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Task(Document):
    project_id: PydanticObjectId = Field(description="归属项目id")
    name: str = Field(..., description="任务名称", example="擦杯子")
    remark: Optional[str] = Field(None, description="备注", example="擦杯子")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    count: int = Field(..., description="需要采集的数据条数", example="1000")

    class Settings:
        name = "task"
        indexes = [
            "project_id",
        ]


class SubTask(Document):
    task_id: PydanticObjectId = Field(description="归属任务id")
    remark: Optional[str] = Field(None, description="备注", example="擦杯子")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    count: int = Field(..., description="需要采集的数据条数", example="400")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")

    class Settings:
        name = "sub_task"
        indexes = [
            "task_id",
        ]
