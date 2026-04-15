from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pymongo import IndexModel, ASCENDING, DESCENDING
from pydantic import BaseModel, Field


class DiagnosticCategory(Document):
    name: str = Field(..., description="分类名称")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父分类id，根分类为None")
    sort_order: int = Field(0, description="同级排序序号")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "diagnostic_category"
        indexes = ["tenant_id", "parent_id"]


class SolutionStep(BaseModel):
    sort_order: int = Field(..., description="步骤序号")
    content: str = Field(..., description="步骤内容")


class Solution(BaseModel):
    description: str = Field(..., description="方案描述")
    steps: List[SolutionStep] = Field(default_factory=list, description="有序步骤列表")


class DiagnosticProblem(Document):
    error_code: str = Field(..., description="报错代码，如 Error_Log:1")
    title: str = Field(..., description="问题描述")
    category_id: PydanticObjectId = Field(..., description="所属分类id")
    causes: List[str] = Field(default_factory=list, description="原因列表")
    solutions: List[Solution] = Field(default_factory=list, description="解决方案列表")
    status: str = Field("active", description="状态: active(使用中) / archived(已归档)")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")

    class Settings:
        name = "diagnostic_problem"
        indexes = ["tenant_id", "category_id"]


class DiagnosticUsageCheck(BaseModel):
    key: str = Field(..., description="检查项键")
    label: str = Field(..., description="检查项名称")
    passed: bool = Field(..., description="检查是否通过")
    detail: Optional[str] = Field(None, description="检查详情")


class DiagnosticUsageRecord(Document):
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    user_id: PydanticObjectId = Field(..., description="使用人id")
    workstation_on: Optional[str] = Field(None, description="工位")
    used_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="使用时间")
    checks: List[DiagnosticUsageCheck] = Field(default_factory=list, description="诊断检查结果")

    class Settings:
        name = "diagnostic_usage_record"
        indexes = [
            "tenant_id",
            "user_id",
            IndexModel([("tenant_id", ASCENDING), ("used_at", DESCENDING)]),
            IndexModel([("tenant_id", ASCENDING), ("user_id", ASCENDING), ("used_at", DESCENDING)]),
        ]
