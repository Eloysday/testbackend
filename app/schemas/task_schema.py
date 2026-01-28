from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId


# 任务分配
class SubTaskCreate(BaseModel):
    remark: Optional[str] = Field(None, description="擦杯子")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    count: int = Field(..., description="需要采集的数据条数", example="1000")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")


class SubTaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="子任务id", example="64b2f9a8d65f9a0012345678"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    count: int = Field(..., description="需要采集的数据条数", example="1000")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")


class SubTaskUpdate(BaseModel):
    remark: Optional[str] = Field(None, description="擦杯子")
    count: Optional[int] = Field(None, description="需要采集的数据条数", example="1000")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")


class TaskCreate(BaseModel):
    name: str = Field(..., description="任务名称", example="擦杯子")
    remark: Optional[str] = Field(None, description="擦杯子")
    project_id: PydanticObjectId = Field(..., description="所属项目")
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    count: int = Field(..., description="需要采集的数据条数", example="1000")


class TaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="项目id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="任务名称", example="擦杯子")
    remark: Optional[str] = Field(None, description="擦杯子")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    project_id: PydanticObjectId = Field(..., description="所属项目id")
    project_name: str = Field(..., description="所属项目名称")
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    count: int = Field(..., description="需要采集的数据条数", example="1000")
    sub_tasks: list[SubTaskRead] = Field([], description="分配信息")


class TaskUpdate(BaseModel):
    name: Optional[str] = Field(None, description="任务名称", example="擦杯子")
    remark: Optional[str] = Field(None, description="擦杯子")
    project_id: Optional[PydanticObjectId] = Field(None, description="所属项目")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
    count: Optional[int] = Field(None, description="需要采集的数据条数", example="1000")
