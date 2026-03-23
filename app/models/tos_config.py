from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import Field


class TOSConfig(Document):
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    task_type: str = Field(..., description="任务类型(PRO/GO)", example="PRO")
    tos_ak: str = Field(..., description="TOS Access Key")
    tos_sk: str = Field(..., description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: str = Field(
        ..., description="TOS 源桶统一目录前缀", example="all_raw_data"
    )
    tos_dis_bucket_prefix: str = Field(
        ..., description="TOS 交付桶统一目录前缀", example="delivery"
    )
    tos_src_bucket: str = Field(..., description="TOS 源桶")
    tos_dis_bucket: str = Field(..., description="TOS 目标桶")
    tos_cdn: str = Field(..., description="TOS CDN 域名")
    tos_region: str = Field(..., description="TOS 区域")
    tos_endpoint: str = Field(..., description="TOS 内网 Endpoint")
    tos_endpoint_public: str = Field(..., description="TOS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = Field(
        default="NORMAL", description="状态(NORMAL, DELETE)", example="NORMAL"
    )

    class Settings:
        name = "tos_config"
        indexes = [
            [("tenant_id", 1), ("task_type", 1)],
            [("tenant_id", 1), ("task_type", 1), ("status", 1)],
        ]
