from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import Field


class TOSConfig(Document):
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    name: Optional[str] = Field(None, description="配置名称(租户内唯一)")
    is_default: bool = Field(default=False, description="是否为默认配置")
    storage_type: str = Field(default="TOS", description="存储类型(TOS, OSS)")
    tos_ak: Optional[str] = Field(None, description="TOS Access Key")
    tos_sk: Optional[str] = Field(None, description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: Optional[str] = Field(
        None, description="TOS 源桶统一目录前缀", example="all_raw_data"
    )
    tos_dis_bucket_prefix: Optional[str] = Field(
        None, description="TOS 交付桶统一目录前缀", example="delivery"
    )
    tos_src_bucket: Optional[str] = Field(None, description="TOS 源桶")
    tos_dis_bucket: Optional[str] = Field(None, description="TOS 目标桶")
    tos_cdn: Optional[str] = Field(None, description="TOS CDN 域名")
    tos_region: Optional[str] = Field(None, description="TOS 区域")
    tos_endpoint: Optional[str] = Field(None, description="TOS 内网 Endpoint")
    tos_endpoint_public: Optional[str] = Field(None, description="TOS 公网 Endpoint")
    oss_ak: Optional[str] = Field(None, description="OSS Access Key")
    oss_sk: Optional[str] = Field(None, description="OSS Secret Key")
    oss_role_arn: Optional[str] = Field(
        None, description="用于申请临时凭证的 OSS 角色 ARN"
    )
    oss_src_bucket_prefix: Optional[str] = Field(
        None, description="OSS 源桶统一目录前缀", example="all_raw_data"
    )
    oss_dis_bucket_prefix: Optional[str] = Field(
        None, description="OSS 交付桶统一目录前缀", example="delivery"
    )
    oss_src_bucket: Optional[str] = Field(None, description="OSS 源桶")
    oss_dis_bucket: Optional[str] = Field(None, description="OSS 目标桶")
    oss_cdn: Optional[str] = Field(None, description="OSS CDN 域名")
    oss_region: Optional[str] = Field(None, description="OSS 区域")
    oss_endpoint: Optional[str] = Field(None, description="OSS 内网 Endpoint")
    oss_endpoint_public: Optional[str] = Field(None, description="OSS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    status: str = Field(
        default="NORMAL", description="状态(NORMAL, DELETE)", example="NORMAL"
    )

    class Settings:
        name = "tos_config"
        indexes = [
            [("tenant_id", 1)],
            [("tenant_id", 1), ("status", 1)],
            [("tenant_id", 1), ("name", 1), ("status", 1)],
        ]
