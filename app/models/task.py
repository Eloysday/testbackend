from datetime import date, datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field, BaseModel
from enum import Enum
from pydantic.json_schema import GenerateJsonSchema


class SceneType(str, Enum):
    OFFICE = "O"
    HOUSEKEEPING = "H"
    LABORATORY = "L"
    FACTORY = "F"
    WBCD = "W"
    KITCHEN = "K"

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: dict, handler: GenerateJsonSchema
    ) -> dict:
        json_schema = handler(schema)
        json_schema.update(
            description="场景类型",
            examples=[
                "O(办公室场景)",
                "H(家政场景)",
                "L(实验室场景)",
                "F(工业场景)",
                "W(WBCD)",
                "K(厨房)",
            ],
        )
        return json_schema


class DeviceType(str, Enum):
    NON_TRANSLATION_PORTABLE = "Portable"
    NON_TRANSLATION_FULL_FUNCTION = "FullFunction"
    TRANSLATION_PORTABLE = "PortableTranslation"
    TRANSLATION_FULL_FUNCTION = "FullFunctionTranslation"

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: dict, handler: GenerateJsonSchema
    ) -> dict:
        json_schema = handler(schema)
        json_schema.update(
            description="设备类型",
            examples=[
                "Portable(非平动便携版)",
                "FullFunction(非平动全功能版)",
                "PortableTranslation(平动便携版)",
                "FullFunctionTranslation(平动全功能版)",
            ],
        )
        return json_schema


class Task(Document):
    project_id: PydanticObjectId = Field(description="归属项目id")
    scene_type: SceneType = Field(description="场景类型")
    device_type: Optional[DeviceType] = Field(None, description="设备类型")
    out_task_id: Optional[str] = Field(
        None, description="外部任务id", example="20251221W001"
    )
    name: str = Field(..., description="任务名称", example="擦杯子")
    en_name: str = Field(
        ..., description="任务英文名称", example="Cabinet_Door_Storage_Calculator"
    )
    remark: Optional[str] = Field(None, description="备注", example="擦杯子")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    time_limit: int = Field(..., description="任务数据采集时长(秒)", example="40")
    data_count: int = Field(..., description="需要采集的数据条数", example="1000")
    priority: int = Field(..., description="优先级", example="0")
    expected_day_count: int = Field(..., description="预期每日采集数", example="200")
    status: str = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    current_data_count: int = Field(
        default=0, description="已采集的数据条数", example="1000"
    )
    current_pass_data_count: int = Field(
        default=0, description="已评估通过的数据条数", example="1000"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="已评估通过的数据时长(秒)", example="1000"
    )
    video_id: Optional[str] = Field(None, description="示例视频", example="a_xx.mp4")

    class Settings:
        name = "task"
        indexes = ["project_id", "created_at", "priority"]


class Bg(BaseModel):
    bg: str = Field(..., description="背景", example="background_01")
    bg_count: int = Field(..., description="采集数", example=50)


class SubTask(Document):
    task_id: PydanticObjectId = Field(description="归属任务id")
    remark: Optional[str] = Field(None, description="问题记录", example="问题记录")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    data_count: int = Field(..., description="需要采集的数据条数", example="400")
    user: str = Field(..., description="数采员邮箱", example="xxx@qq.com")
    workstation: str = Field(..., description="工位号", example="1")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    start_date: date = Field(default_factory=date.today)
    bgs: list[Bg] = Field(
        default_factory=lambda: [Bg(bg="default", bg_count=50)], description="背景列表"
    )
    status: str = Field(default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL)")
    current_data_count: int = Field(
        default=0, description="已采集的数据条数", example="1000"
    )
    current_pass_data_count: int = Field(
        default=0, description="已评估通过的数据条数", example="1000"
    )
    current_data_duration: int = Field(
        default=0, description="已采集的数据时长(秒)", example="1000"
    )
    current_pass_data_duration: int = Field(
        default=0, description="已评估通过的数据时长(秒)", example="1000"
    )

    class Settings:
        name = "sub_task"
        indexes = [
            "task_id",
        ]
