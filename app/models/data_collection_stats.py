from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel


class DataCollectionStatsBase(BaseModel):
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    task_id: Optional[PydanticObjectId] = Field(None, description="归属任务id")
    out_task_id: Optional[str] = Field(None, description="外部任务id")

    current_data_count: int = Field(default=0, description="已采集的数据条数")
    current_pass_data_count: int = Field(
        default=0, description="即时评估通过的数据条数"
    )
    current_unevaluated_data_count: int = Field(
        default=0, description="未评估的数据条数"
    )
    current_data_duration: int = Field(default=0, description="已采集的数据时长")
    current_pass_data_duration: int = Field(
        default=0, description="即时评估通过的数据时长"
    )
    current_offline_pass_data_count: int = Field(
        default=0, description="离线评估通过的数据条数"
    )
    current_offline_pass_data_duration: int = Field(
        default=0, description="离线评估通过的数据时长"
    )
    current_evaluate_pass_data_count: int = Field(
        default=0, description="最终评估通过的数据条数"
    )
    current_evaluate_pass_data_duration: int = Field(
        default=0, description="最终评估通过的数据时长"
    )
    current_urdf_acone_pass_data_count: int = Field(
        default=0, description="URDF Acone通过的数据条数"
    )
    current_urdf_realman_pass_data_count: int = Field(
        default=0, description="URDF Realman通过的数据条数"
    )
    current_urdf_galaxea_pass_data_count: int = Field(
        default=0, description="URDF Galaxea通过的数据条数"
    )
    current_urdf_franka_pass_data_count: int = Field(
        default=0, description="URDF Franka通过的数据条数"
    )
    current_urdf_x5a_parallel_pass_data_count: int = Field(
        default=0, description="URDF X5A Parallel通过的数据条数"
    )
    current_urdf_xarm6_pass_data_count: int = Field(
        default=0, description="URDF XArm6通过的数据条数"
    )
    current_upload_tos_count: int = Field(default=0, description="已上传TOS的数据条数")
    pipeline_total_count: int = Field(
        default=0, description="可参与Pipeline统计的数据条数，口径为最终评估PASS"
    )
    pipeline_unlabeled_count: int = Field(
        default=0, description="Pipeline未批跑/待批跑的数据条数"
    )
    pipeline_claimed_count: int = Field(default=0, description="Pipeline已领取数据条数")
    pipeline_auto_count: int = Field(default=0, description="Pipeline自动切分成功条数")
    pipeline_failed_count: int = Field(default=0, description="Pipeline切分失败条数")
    pipeline_dead_letter_count: int = Field(
        default=0, description="Pipeline失败超限/死信条数"
    )
    pipeline_unverified_count: int = Field(
        default=0, description="Pipeline结果待人工核验条数"
    )
    pipeline_pass_count: int = Field(default=0, description="Pipeline人工核验通过条数")
    pipeline_reject_count: int = Field(
        default=0, description="Pipeline人工核验驳回条数"
    )
    pipeline_stale_count: int = Field(
        default=0, description="Pipeline结果基于旧GT、需要重跑的数据条数"
    )

    last_recomputed_at: Optional[datetime] = Field(None, description="最近纠偏时间")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TaskStats(DataCollectionStatsBase, Document):
    task_id: PydanticObjectId = Field(..., description="归属任务id")

    class Settings:
        name = "task_stats"
        indexes = [
            IndexModel(
                [("task_id", ASCENDING)],
                unique=True,
                name="uniq_task_stats_task_id",
            ),
            IndexModel(
                [("out_task_id", ASCENDING)],
                unique=True,
                name="uniq_task_stats_out_task_id",
                partialFilterExpression={"out_task_id": {"$type": "string"}},
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("task_id", ASCENDING)],
                name="idx_task_stats_tenant_task",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("out_task_id", ASCENDING)],
                name="idx_task_stats_tenant_out_task_id",
                partialFilterExpression={"out_task_id": {"$type": "string"}},
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("current_evaluate_pass_data_count", DESCENDING),
                ],
                name="idx_task_stats_tenant_evaluate_pass_count",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("current_evaluate_pass_data_count", DESCENDING),
                    ("task_id", ASCENDING),
                ],
                name="idx_task_stats_tenant_evaluate_pass_task",
            ),
        ]


class SubTaskStats(DataCollectionStatsBase, Document):
    sub_task_id: PydanticObjectId = Field(..., description="归属排期id")

    class Settings:
        name = "sub_task_stats"
        indexes = [
            IndexModel(
                [("sub_task_id", ASCENDING)],
                unique=True,
                name="uniq_sub_task_stats_sub_task_id",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("sub_task_id", ASCENDING)],
                name="idx_sub_task_stats_tenant_sub_task",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("task_id", ASCENDING)],
                name="idx_sub_task_stats_tenant_task",
            ),
            IndexModel(
                [("tenant_id", ASCENDING), ("out_task_id", ASCENDING)],
                name="idx_sub_task_stats_tenant_out_task_id",
                partialFilterExpression={"out_task_id": {"$type": "string"}},
            ),
        ]
