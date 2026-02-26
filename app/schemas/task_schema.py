from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId
from app.models.task import Bg, DeviceType
from app.schemas.user_schema import UserRead


# 任务分配
class SubTaskCreate(BaseModel):
    remark: Optional[str] = Field(None, description="问题记录")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: str = Field(..., description="主机号", example="s01")
    start_date: date = Field(..., description="开始时间", example="2026-01-27")
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    performance_base: Optional[int] = Field(
        None, description="绩效基数0-100", example=70
    )


class SubTaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="子任务id", example="64b2f9a8d65f9a0012345678"
    )
    remark: Optional[str] = Field(None, description="问题记录")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    user_name: Optional[str] = Field(None, description="数采员名字", example="张三")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(..., description="开始时间", example="2026-01-27")
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    current_data_count: int = Field(..., description="已采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="已评估通过的数据条数", example="1000"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="已评估通过的数据时长(秒)", example="1000"
    )
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    performance_base: Optional[int] = Field(
        None, description="绩效基数0-100", example=70
    )


class SubTaskUpdate(BaseModel):
    remark: Optional[str] = Field(None, description="问题记录")
    data_count: Optional[int] = Field(
        None, description="需要采集的数据条数", example="1000"
    )
    user: Optional[str] = Field(None, description="数采员邮箱", example="xxx@qq.com")
    workstation: Optional[str] = Field(None, description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: Optional[date] = Field(
        None, description="开始时间", example="2026-01-27"
    )
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    manual_performance_level: Optional[str] = Field(
        None, description="手动评级", example="B"
    )
    performance_base: Optional[int] = Field(
        None, description="绩效基数0-100", example=70
    )


class TaskCreate(BaseModel):
    name: str = Field(..., description="任务名称", example="擦杯子")
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    project_id: PydanticObjectId = Field(..., description="所属项目")
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    priority: int = Field(..., description="优先级", example="0")
    expected_day_count: int = Field(..., description="预期每日采集数", example="200")
    scene_type: str = Field(description="场景类型", example="O")
    device_type: DeviceType = Field(description="设备类型", example="Portable")
    arm_count: Optional[int] = Field(default=2, description="手臂数量", example=2)
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001"
    )


class TaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="任务id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="任务名称", example="擦杯子")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    group_id: Optional[str] = Field(
        None, description="外部任务组id", example="20251221W001"
    )
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    project_id: PydanticObjectId = Field(..., description="所属项目id")
    project_name: Optional[str] = Field(None, description="所属项目名称")
    time_limit: int = Field(..., description="任务限时(秒)", example="40")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    sub_tasks: Optional[list[SubTaskRead]] = Field(None, description="分配信息")
    priority: int = Field(..., description="优先级", example=0)
    scene_type: str = Field(..., description="场景类型", example="W")
    scene_name: Optional[str] = Field(
        None, description="场景类型", example="办公室场景"
    )
    device_type: Optional[DeviceType] = Field(
        None, description="设备类型", example="Portable"
    )
    expected_day_count: int = Field(..., description="预期每日采集数", example="200")
    current_data_count: int = Field(..., description="已采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="已评估通过的数据条数", example="1000"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="已评估通过的数据时长(秒)", example="1000"
    )
    video_id: Optional[str] = Field(
        None,
        description="示例视频, 最终访问地址：http://<ip:port>/videos/<video_id>",
        example="video_d1fb8529-b138-4335-b5ad-7b68d872fe88.mp4",
    )


class TaskTinyOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(..., description="id")
    name: Optional[str] = Field(None, description="任务名称", example="擦杯子")
    en_name: Optional[str] = Field(
        None, description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    group_id: Optional[str] = Field(
        None, description="外部任务组id", example="20251221W001"
    )
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="已评估通过的数据条数", example="1000"
    )


class TaskUpdate(BaseModel):
    name: Optional[str] = Field(None, description="任务名称", example="擦杯子")
    en_name: Optional[str] = Field(
        None, description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    project_id: Optional[PydanticObjectId] = Field(None, description="所属项目")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
    data_count: Optional[int] = Field(
        None, description="需要采集的数据条数", example="1000"
    )
    priority: Optional[int] = Field(None, description="优先级", example="0")
    scene_type: Optional[str] = Field(None, description="场景类型")
    device_type: Optional[DeviceType] = Field(
        None, description="设备类型", example="Portable"
    )
    expected_day_count: Optional[int] = Field(
        None, description="预期每日采集数", example="200"
    )


# 排期
class SubTaskWithDetails(BaseModel):
    task: TaskRead
    subtask: SubTaskRead
    user: UserRead


# 采集员当日任务
class TaskWithDetails(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    task_id: PydanticObjectId = Field(
        ..., description="任务id", example="64b2f9a8d65f9a0012345678"
    )
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001A"
    )
    group_id: Optional[str] = Field(
        None, description="外部任务组id", example="20251221W001"
    )
    name: str = Field(..., description="任务名称", example="擦杯子")
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="擦杯子")
    arm_count: Optional[int] = Field(None, description="手臂数量")
    time_limit: Optional[int] = Field(None, description="任务限时(秒)", example="40")
    priority: Optional[int] = Field(None, description="优先级", example="0")
    scene_type: Optional[str] = Field(None, description="场景类型")
    device_type: Optional[DeviceType] = Field(
        None, description="设备类型", example="Portable"
    )
    expected_day_count: Optional[int] = Field(
        None, description="预期每日采集数", example="200"
    )
    sub_task_id: PydanticObjectId = Field(
        ..., description="子任务id", example="64b2f9a8d65f9a0012345678"
    )
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(..., description="开始时间", example="2026-01-27")
    bgs: Optional[list[Bg]] = Field(None, description="背景列表")
    current_data_count: int = Field(..., description="已采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="已评估通过的数据条数", example="1000"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="已评估通过的数据时长(秒)", example="1000"
    )
    video_id: Optional[str] = Field(None, description="示例视频", example="a_xx.mp4")


class SubTaskTinyOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )
    id: PydanticObjectId = Field(..., description="id")
    task_id: PydanticObjectId = Field(..., description="归属任务id")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(default_factory=date.today)
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    current_pass_data_count: int = Field(
        ..., description="已评估通过的数据条数", example="1000"
    )


class CopyDateRangeRequest(BaseModel):
    from_date: date = Field(..., description="拷贝原日期", example="2026-01-27")
    to_date: date = Field(..., description="拷贝目标日期", example="2026-01-28")
