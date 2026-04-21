from typing import Optional, List
from datetime import datetime, date
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from beanie import PydanticObjectId


class ProjectCreate(BaseModel):
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    demander: str = Field(..., description="需求方")
    delivery_date: date = Field(..., description="交付日期")
    expected_delivery_date: Optional[date] = Field(None, description="期望交付日期")
    production_owner: List[EmailStr] = Field(..., description="项目生产主管邮箱列表")
    delivery_owner: List[EmailStr] = Field(..., description="项目交付主管邮箱列表")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class ProjectRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="项目id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    demander: Optional[str] = Field(None, description="需求方")
    delivery_date: Optional[date] = Field(None, description="交付日期")
    expected_delivery_date: Optional[date] = Field(None, description="期望交付日期")
    status: Optional[str] = Field(None, description="状态")
    close_reason: Optional[str] = Field(None, description="关闭原因")
    production_owner: List[EmailStr] = Field(
        default_factory=list, description="项目生产主管邮箱列表"
    )
    production_owner_names: List[str] = Field(
        default_factory=list, description="项目生产主管昵称列表"
    )
    delivery_owner: List[EmailStr] = Field(
        default_factory=list, description="项目交付主管邮箱列表"
    )
    delivery_owner_names: List[str] = Field(
        default_factory=list, description="项目交付主管昵称列表"
    )
    task_target_total: int = Field(
        default=0, description="项目下所有任务目标总和", example=1000
    )
    current_pass_data_count: int = Field(
        default=0, description="项目数据最终通过数", example=600
    )
    completion_progress: float = Field(
        default=0, description="项目完成进度百分比", example=60.0
    )
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    demander: Optional[str] = Field(None, description="需求方")
    delivery_date: Optional[date] = Field(None, description="交付日期")
    expected_delivery_date: Optional[date] = Field(None, description="期望交付日期")
    production_owner: Optional[List[EmailStr]] = Field(
        None, description="项目生产主管邮箱列表"
    )
    delivery_owner: Optional[List[EmailStr]] = Field(
        None, description="项目交付主管邮箱列表"
    )


class ProjectCloseRequest(BaseModel):
    close_reason: Optional[str] = Field(None, description="关闭原因")
