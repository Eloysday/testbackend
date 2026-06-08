from datetime import datetime, date, timezone
from typing import Literal, Optional, List
from beanie import Document, PydanticObjectId
from pydantic import Field, field_validator
from enum import Enum
from pydantic.json_schema import GenerateJsonSchema
from pymongo import ASCENDING, IndexModel

GTStatus = Literal["no_gt", "has_gt", "gt_updated"]


class DeviceType(str, Enum):
    NON_TRANSLATION_PORTABLE = "Portable"
    NON_TRANSLATION_FULL_FUNCTION = "FullFunction"
    TRANSLATION_PORTABLE = "PortableTranslation"
    TRANSLATION_FULL_FUNCTION = "FullFunctionTranslation"
    ONLY_EGO = "OnlyEgo"
    TOUCH = "TOUCH"
    MOS = "MOS"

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
                "OnlyEgo(仅Ego)",
                "TOUCH(TOUCH版)",
                "MOS(MOS版)",
            ],
        )
        return json_schema


def normalize_task_usage_type(value):
    if value is None:
        return "PROD"
    normalized = str(value).strip()
    return normalized or "PROD"


class Task(Document):
    project_id: PydanticObjectId = Field(..., description="归属项目id")
    scene_type: str = Field(..., description="场景代号")
    task_type: str = Field(default="PRO", description="任务类型(PRO/GO/TOUCH/MOS/Ego)")
    task_usage_type: str = Field(
        default="PROD",
        description="任务用途类型(PROD/TEST)",
    )
    instant_evaluation_enabled: bool = Field(
        default=True, description="是否开启即时评估"
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    device_type: Optional[DeviceType] = Field(None, description="设备类型")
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
    remark: Optional[str] = Field(None, description="备注", example="擦杯子")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    time_limit: Optional[int] = Field(
        None, description="任务数据采集时长(秒)", example="40"
    )
    data_count: int = Field(..., description="需要采集的数据条数", example=1000)
    priority: int = Field(..., description="优先级", example="0")
    expected_day_count: int = Field(..., description="预期每日采集数", example="200")
    status: str = Field(
        default="NORMAL",
        description="状态(NORMAL, UNCOMPLETE, COMPLETE, CANCEL, CLOSE, DELETE)",
    )
    close_reason: Optional[str] = Field(None, description="关闭原因")
    video_id: Optional[str] = Field(None, description="示例视频", example="a_xx.mp4")
    arm_count: Optional[int] = Field(None, description="手臂数量", example=1)
    tag_ids: Optional[List[PydanticObjectId]] = Field(None, description="标签ID列表")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    assigned_supervisor_emails: Optional[List[str]] = Field(
        None, description="指派督导员邮箱列表"
    )
    deadline: Optional[date] = Field(None, description="截止日期(年月日)")
    upload_config_ids: Optional[List[PydanticObjectId]] = Field(
        None, description="上传配置ID列表；为空时使用租户默认配置"
    )
    is_overdue: bool = Field(default=False, description="是否曾逾期")
    overdue_at: Optional[datetime] = Field(None, description="首次逾期时间")
    dispatch_status: str = Field(
        default="not_dispatched", description="任务下发状态(not_dispatched/dispatched)"
    )
    material_confirmer_id: Optional[PydanticObjectId] = Field(
        None, description="物料确认人id"
    )
    material_confirm_time: Optional[datetime] = Field(None, description="物料确认时间")
    gt_id: Optional[PydanticObjectId] = Field(
        None,
        description=(
            "当前生效真值记录ID，指向task_gt；为空表示GT未建立。"
            "Task级GT状态通过gt_status字段维护，列表接口直接读取。"
        ),
    )
    gt_status: GTStatus = Field(
        default="no_gt",
        description=(
            "Task级GT状态：no_gt=未建立GT，has_gt=已建立且无需重跑，"
            "gt_updated=GT已更新或存在待批跑/过期批跑结果"
        ),
    )
    pipeline_priority: int = Field(
        default=0,
        ge=0,
        description="Pipeline批跑调度优先级；设置GT时写入，数值越大越优先领取",
    )
    pipeline_last_batch_id: int = Field(
        default=-1,
        ge=-1,
        description="任务维度最近一次分配的Pipeline批次号；未分配过时为-1",
    )

    @field_validator("task_type", mode="before")
    @classmethod
    def normalize_task_type(cls, value):
        return value or "PRO"

    @field_validator("task_usage_type", mode="before")
    @classmethod
    def normalize_task_usage_type_value(cls, value):
        return normalize_task_usage_type(value)

    class Settings:
        name = "task"
        indexes = [
            "project_id",
            "created_at",
            "priority",
            "tag_ids",
            IndexModel(
                [("out_task_id", ASCENDING)],
                name="uniq_task_out_task_id",
                unique=True,
                partialFilterExpression={"out_task_id": {"$type": "string"}},
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("status", ASCENDING),
                    ("assigned_supervisor_emails", ASCENDING),
                ],
                name="idx_task_tenant_status_assigned_supervisor",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("status", ASCENDING), ("created_at", -1)],
                name="idx_task_tenant_status_created",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("project_id", ASCENDING)],
                name="idx_task_tenant_project",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("out_task_id", ASCENDING)],
                name="idx_task_tenant_out_task_id",
                partialFilterExpression={"out_task_id": {"$type": "string"}},
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("status", ASCENDING),
                    ("project_id", ASCENDING),
                    ("created_at", -1),
                ],
                name="idx_task_tenant_status_project_created",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("status", ASCENDING),
                    ("task_type", ASCENDING),
                    ("created_at", -1),
                ],
                name="idx_task_tenant_status_type_created",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("status", ASCENDING),
                    ("dispatch_status", ASCENDING),
                    ("created_at", -1),
                ],
                name="idx_task_tenant_status_dispatch_created",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("status", ASCENDING),
                    ("assigned_supervisor_emails", ASCENDING),
                    ("dispatch_status", ASCENDING),
                    ("created_at", -1),
                ],
                name="idx_task_tenant_status_supervisor_dispatch_created",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("gt_id", ASCENDING)],
                name="idx_task_tenant_gt_id",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("gt_status", ASCENDING)],
                name="idx_task_tenant_gt_status",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("status", ASCENDING),
                    ("gt_status", ASCENDING),
                    ("gt_id", ASCENDING),
                    ("pipeline_priority", -1),
                    ("created_at", -1),
                ],
                name="idx_task_tenant_gt_pipeline_priority",
            ),
        ]
