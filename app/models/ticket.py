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
    problem_id: Optional[PydanticObjectId] = Field(None, description="问题条目id（智能诊断库）")
    description: Optional[str] = Field(None, description="问题描述")
    use_solutions_title: List[str] = Field(default_factory=list, description="采取的解决方案标题列表")
    status: str = Field(..., description="当前状态")
    ticket_type: str = Field("self_handling", description="工单类型: self_handling(自行处理) / online_help(在线求助)")
    category_id_main: Optional[PydanticObjectId] = Field(None, description="问题大类id")
    category_id_sub: Optional[PydanticObjectId] = Field(None, description="问题小类id")
    solution: Optional[str] = Field(None, description="处理结果（操作员完成工单时填写）")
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
