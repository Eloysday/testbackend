from datetime import date, datetime, timezone
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pydantic import Field, BaseModel
from pymongo import IndexModel


class Bg(BaseModel):
    bg: str = Field(..., description="背景", example="background_01")
    bg_count: int = Field(..., description="采集数", example=50)


class SubTask(Document):
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    remark: Optional[str] = Field(None, description="问题记录", example="问题记录")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    data_count: int = Field(..., description="需要采集的数据条数", example="400")
    user: Optional[str] = Field(None, description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(default_factory=date.today)
    bgs: list[Bg] = Field(
        default_factory=lambda: [Bg(bg="default", bg_count=50)], description="背景列表"
    )
    status: str = Field(
        default="NORMAL",
        description="状态(NORMAL, UNCOMPLETE, COMPLETE, CANCEL, CLOSE, DELETE)",
    )
    close_reason: Optional[str] = Field(None, description="关闭原因")
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    image_ids: Optional[List[str]] = Field(None, description="采集上传的图")
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")

    class Settings:
        name = "sub_task"
        indexes = [
            "task_id",
            "tag_ids",
            IndexModel(
                [
                    ("tenant_id", 1),
                    ("status", 1),
                    ("start_date", 1),
                    ("user", 1),
                    ("task_id", 1),
                ],
                name="idx_stats_tenant_status_start_user_task",
            ),
        ]
