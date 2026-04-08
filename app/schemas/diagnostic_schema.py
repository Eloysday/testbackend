from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


# ── DiagnosticCategory ──

class CategoryCreate(BaseModel):
    name: str = Field(..., description="分类名称")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父分类id，根分类留空")
    sort_order: int = Field(0, description="同级排序序号")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, description="分类名称")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父分类id")
    sort_order: Optional[int] = Field(None, description="同级排序序号")


class CategoryRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="分类id")
    name: str = Field(..., description="分类名称")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父分类id")
    sort_order: int = Field(0, description="同级排序序号")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class CategoryTreeNode(CategoryRead):
    children: List["CategoryTreeNode"] = Field(default_factory=list, description="子分类")


# ── DiagnosticProblem ──

class SolutionStepSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sort_order: int = Field(..., description="步骤序号")
    content: str = Field(..., description="步骤内容")


class SolutionSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    description: str = Field(..., description="方案描述")
    steps: List[SolutionStepSchema] = Field(default_factory=list, description="有序步骤列表")


class ProblemCreate(BaseModel):
    error_code: str = Field(..., description="报错代码，如 Error_Log:1")
    title: str = Field(..., description="问题描述")
    category_id: PydanticObjectId = Field(..., description="所属分类id")
    causes: List[str] = Field(default_factory=list, description="原因列表")
    solutions: List[SolutionSchema] = Field(default_factory=list, description="解决方案列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class ProblemUpdate(BaseModel):
    error_code: Optional[str] = Field(None, description="报错代码")
    title: Optional[str] = Field(None, description="问题描述")
    category_id: Optional[PydanticObjectId] = Field(None, description="所属分类id")
    causes: Optional[List[str]] = Field(None, description="原因列表")
    solutions: Optional[List[SolutionSchema]] = Field(None, description="解决方案列表")


class ProblemRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="问题id")
    error_code: str = Field(..., description="报错代码")
    title: str = Field(..., description="问题描述")
    category_id: PydanticObjectId = Field(..., description="所属分类id")
    causes: List[str] = Field(default_factory=list, description="原因列表")
    solutions: List[SolutionSchema] = Field(default_factory=list, description="解决方案列表")
    cause_count: int = Field(0, description="原因数量")
    solution_count: int = Field(0, description="方案数量")
    status: str = Field("active", description="状态")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
