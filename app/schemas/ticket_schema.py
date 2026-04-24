from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from beanie import PydanticObjectId


# ── 状态枚举常量 ──

TICKET_STATUSES = {
    "sh_processing",
    "sh_resolved",
    "pending",
    "assigned",
    "accepted",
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
    operator_nickname: Optional[str] = None
    operated_at: datetime
    remark: Optional[str] = None
    assignee_id: Optional[PydanticObjectId] = None
    assignee_nickname: Optional[str] = None
    assignee_email: Optional[str] = None
    processing_code: Optional[str] = None
    category_id_main: Optional[PydanticObjectId] = None
    category_id_sub: Optional[PydanticObjectId] = None
    category_name_main: Optional[str] = None
    category_name_sub: Optional[str] = None
    solution_result: Optional[str] = None
    problem_id: Optional[PydanticObjectId] = None
    problem_title: Optional[str] = None
    problem_error_code: Optional[str] = None
    description: Optional[str] = None
    use_solutions_title: List[str] = Field(default_factory=list)


# ── Ticket Create ──

class TicketCreateSelfHandling(BaseModel):
    """采集员发起自行处理"""
    task_id: Optional[PydanticObjectId] = Field(None, description="关联采集任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="关联子任务id")
    workstation_sn: Optional[str] = Field(None, description="工位号")


class TicketCreateOnlineHelp(BaseModel):
    """采集员直接发起在线求助（跳过自行处理）"""
    task_id: Optional[PydanticObjectId] = Field(None, description="关联采集任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")
    sub_task_id: Optional[PydanticObjectId] = Field(None, description="关联子任务id")
    workstation_sn: Optional[str] = Field(None, description="工位号")
    description: Optional[str] = Field(None, description="问题描述")


# ── Ticket Actions ──
class TicketAssignRequest(BaseModel):
    assignee_email: EmailStr = Field(..., description="被分配督导员邮箱")
    remark: Optional[str] = Field(None, description="分配备注")


class TicketResolveRequest(BaseModel):
    category_id_main: Optional[PydanticObjectId] = Field(None, description="问题大类id")
    category_id_sub: Optional[PydanticObjectId] = Field(None, description="问题小类id")
    problem_id: Optional[PydanticObjectId] = Field(None, description="问题条目id（智能诊断库）")
    description: Optional[str] = Field(None, description="问题描述")
    use_solutions_title: List[str] = Field(..., description="采取的解决方案标题列表")
    remark: Optional[str] = Field(None, description="备注")


class TicketCompleteRequest(BaseModel):
    category_id_main: Optional[PydanticObjectId] = Field(None, description="问题大类id")
    category_id_sub: Optional[PydanticObjectId] = Field(None, description="问题小类id")
    remark: Optional[str] = Field(None, description="备注")
    solution_result: Optional[str] = Field(None, description="处理结果")


class TicketVerifyCodeRequest(BaseModel):
    processing_code: str = Field(..., description="4位数字处理码")


class TicketReturnRequest(BaseModel):
    remark: str = Field(..., description="退回原因")


class TicketRemarkRequest(BaseModel):
    remark: str = Field(..., description="备注内容")


class TicketEscalateRequest(BaseModel):
    """自行处理 → 转在线求助"""
    category_id_main: Optional[PydanticObjectId] = Field(None, description="问题大类id")
    category_id_sub: Optional[PydanticObjectId] = Field(None, description="问题小类id")
    problem_id: Optional[PydanticObjectId] = Field(None, description="问题条目id（智能诊断库）")
    description: Optional[str] = Field(None, description="问题描述")
    use_solutions_title: List[str] = Field(..., description="采取的解决方案标题列表")
    remark: Optional[str] = Field(None, description="备注")


class TicketCancelRequest(BaseModel):
    remark: Optional[str] = Field(None, description="取消原因")


class DiagnosticUsageCheckItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    key: str = Field(..., description="检查项键")
    label: str = Field(..., description="检查项名称")
    passed: bool = Field(..., alias="pass", description="检查是否通过")
    detail: Optional[str] = Field(None, description="检查详情")


class DiagnosticUsageRequest(BaseModel):
    workstation_on: Optional[str] = Field(None, description="工位")
    checks: List[DiagnosticUsageCheckItem] = Field(default_factory=list, description="诊断检查结果")


# ── Ticket Read ──

class TicketListResponse(BaseModel):
    total: int = Field(..., description="总条数")
    current: int = Field(..., description="当前页")
    size: int = Field(..., description="每页条数")
    items: List["TicketRead"] = Field(default_factory=list, description="工单列表")
    queue_count: int = Field(0, description="当前排队人数（pending状态工单数）")
    waiting_time: int = Field(0, description="预计等待时间（分钟），每人5分钟")


class TicketPeriodStats(BaseModel):
    total: int = Field(0, description="总工单数")
    total_processing_hours: float = Field(0, description="总处理时长（小时）")
    avg_processing_hours: float = Field(0, description="兼容字段（同 total_processing_hours）")
    pending_count: int = Field(0, description="未处理数")
    returned_count: int = Field(0, description="已退回数")
    return_rate: float = Field(0, description="退回率")
    assigned_count: int = Field(0, description="已分配数")
    in_progress_count: int = Field(0, description="处理中数")
    completed_count: int = Field(0, description="已完成数")
    completion_rate: float = Field(0, description="完成率 = 已完成/(总数-已取消)")
    cancelled_count: int = Field(0, description="已取消数")


class TicketDashboardStats(BaseModel):
    cumulative: TicketPeriodStats = Field(default_factory=TicketPeriodStats, description="累积统计")
    today: TicketPeriodStats = Field(default_factory=TicketPeriodStats, description="当日统计")


class TicketTodayStats(BaseModel):
    total_processing_seconds: int = Field(0, description="累计处理时间（秒）")
    self_handling_count: int = Field(0, description="自行处理数")
    diagnostic_used_count: int = Field(0, description="智能诊断使用数")
    online_help_count: int = Field(0, description="在线求助总数")
    escalated_count: int = Field(0, description="自行处理转求助数")
    direct_help_count: int = Field(0, description="直接求助数")


class TopHelperCategoryCount(BaseModel):
    category_name: str = Field(..., description="父级分类名称")
    count: int = Field(0, description="工单数")


class TopHelperItem(BaseModel):
    reporter_id: PydanticObjectId = Field(..., description="求助人id")
    reporter_nickname: Optional[str] = Field(None, description="求助人昵称")
    total: int = Field(0, description="总工单数")
    categories: List[TopHelperCategoryCount] = Field(default_factory=list, description="按分类统计")


class TopHelpersResponse(BaseModel):
    items: List[TopHelperItem] = Field(default_factory=list, description="Top求助人列表")


class CategoryDistributionChildItem(BaseModel):
    category_id: PydanticObjectId = Field(..., description="分类id")
    category_name: str = Field(..., description="分类名称")
    count: int = Field(0, description="工单数")
    percentage: float = Field(0, description="占比(%)")


class CategoryDistributionItem(BaseModel):
    category_id: PydanticObjectId = Field(..., description="父分类id")
    category_name: str = Field(..., description="父分类名称")
    count: int = Field(0, description="工单数")
    percentage: float = Field(0, description="占比(%)")
    children: List[CategoryDistributionChildItem] = Field(default_factory=list, description="子分类列表")


class CategoryDistributionResponse(BaseModel):
    main_categories: List[CategoryDistributionItem] = Field(default_factory=list, description="主分类占比")


class TicketTrendSeries(BaseModel):
    name: str = Field(..., description="系列名称")
    values: List[int] = Field(default_factory=list, description="每日数值")


class TicketTrendResponse(BaseModel):
    dates: List[str] = Field(default_factory=list, description="日期列表，格式 M/D")
    series: List[TicketTrendSeries] = Field(default_factory=list, description="数据系列")


class TicketRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="工单id")
    ticket_no: str
    reporter_id: PydanticObjectId
    reporter_nickname: Optional[str] = None
    task_id: Optional[PydanticObjectId] = None
    out_task_id: Optional[str] = None
    sub_task_id: Optional[PydanticObjectId] = None
    workstation_sn: Optional[str] = None
    status: str
    ticket_type: str = "self_handling"
    created_at: datetime
    completed_at: Optional[datetime] = None
    stages: List[TicketLogRead] = Field(default_factory=list)
    tenant_id: PydanticObjectId
