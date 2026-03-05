from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field


class ArmData(BaseModel):
    arm: str = Field(..., description="手臂: single, left, right")
    merged_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )
    data_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )
    overall_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )
    skipped_count: int = Field(default=0, description="PASS, FAIL, UNKNOW", example=0)
    merged_file: Optional[str] = Field(
        None, description="merged_file", example="Merged_Trajectory/merge_stats.txt"
    )
    evaluate_status: str = Field(
        default="UNKNOW", description="PASS, FAIL, UNKNOW", example="PASS"
    )


class Data(Document):
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    sub_task_id: PydanticObjectId = Field(..., description="归属子任务id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    user: str = Field(..., description="采集员邮箱")
    data_type: str = Field(
        default="UMI", description="数据类型(UMI,...)", example="UMI"
    )
    workstation: str = Field(..., description="工位号")
    computer_sn: Optional[str] = Field(None, description="")

    session_path: str = Field(
        ...,
        description="存储路径",
        example="Data/xxx/background_01/multi_sessions_20260123_090850/session_001",
    )
    bg: str = Field(default="default", description="背景", example="background_01")
    duration: int = Field(..., description="数据时长(秒)", example=30)
    arms: list[ArmData] = Field(..., description="手臂数据")
    evaluate_status: str = Field(
        default="UNKNOW",
        description="多臂合并总结果：PASS, FAIL, UNKNOW",
        example="PASS",
    )
    project_id: Optional[PydanticObjectId] = Field(None, description="归属项目id")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    status: Optional[str] = Field(default="NORMAL", description="状态(NORMAL, DELETE)")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )

    class Settings:
        name = "data"
        indexes = ["task_id", "sub_task_id", "user", "created_at", "bg"]
