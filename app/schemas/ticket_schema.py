from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


# ── 状态枚举常量 ──

TICKET_STATUSES = {
    "sh_processing",
    "sh_resolved",
    "pending",
    "assigned",
    "in_progress",
    "completed",
    "returned",
    "cancelled",
}

TERMINAL_STATUSES = {"sh_resolved", "completed", "cancelled"}


# ── TicketLog ──

class TicketLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: str
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    operator_id: PydanticObjectId
    operated_at: datetime
    remark: Optional[str] = None
    assignee_id: Optional[PydanticObjectId] = None
    processing_code: Optional[str] = None


# ── Ticket Create ──

class TicketCreateSelfHandling(BaseModel):
    """采集员发起自行处理"""
    task_id: Optional[PydanticObjectId] = Field(None, description="关联采集任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="关联子任务id")
    workstation_sn: Optional[str] = Field(None, description="工位号")
    category_id: Optional[PydanticObjectId] = Field(None, description="问题分类id")
    description: Optional[str] = Field(None, description="问题描述")


class TicketCreateOnlineHelp(BaseModel):
    """采集员直接发起在线求助（跳过自行处理）"""
    task_id: Optional[PydanticObjectId] = Field(None, description="关联采集任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="关联子任务id")
    workstation_sn: Optional[str] = Field(None, description="工位号")
    category_id: Optional[PydanticObjectId] = Field(None, description="问题分类id")
    description: Optional[str] = Field(None, description="问题描述")


# ── Ticket Actions ──

class TicketAssignRequest(BaseModel):
    assignee_id: PydanticObjectId = Field(..., description="被分配督导员id")
    remark: Optional[str] = Field(None, description="分配备注")


class TicketResolveRequest(BaseModel):
    resolution: Optional[str] = Field(None, description="自行处理结果")


class TicketCompleteRequest(BaseModel):
    resolution: Optional[str] = Field(None, description="处理结果")


class TicketReturnRequest(BaseModel):
    remark: str = Field(..., description="退回原因")


class TicketRemarkRequest(BaseModel):
    remark: str = Field(..., description="备注内容")


class TicketEscalateRequest(BaseModel):
    """自行处理 → 转在线求助"""
    description: Optional[str] = Field(None, description="补充问题描述")


class TicketCancelRequest(BaseModel):
    remark: Optional[str] = Field(None, description="取消原因")


# ── Ticket Read ──

class TicketRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="工单id")
    ticket_no: str
    reporter_id: PydanticObjectId
    task_id: Optional[PydanticObjectId] = None
    out_task_id: Optional[str] = None
    sub_task_id: Optional[PydanticObjectId] = None
    workstation_sn: Optional[str] = None
    category_id: Optional[PydanticObjectId] = None
    description: Optional[str] = None
    status: str
    resolution: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    stages: List[TicketLogRead] = Field(default_factory=list)
    tenant_id: PydanticObjectId
