from datetime import datetime
from typing import Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, Field


class TOSConfigCreate(BaseModel):
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    name: Optional[str] = Field(None, description="配置名称(租户内唯一)")
    is_default: Optional[bool] = Field(
        None, description="是否设为默认配置；租户仅一套配置时自动为默认"
    )
    storage_type: str = Field(default="TOS", description="存储类型(TOS/OSS)")
    tos_ak: Optional[str] = Field(None, description="TOS Access Key")
    tos_sk: Optional[str] = Field(None, description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: Optional[str] = Field(
        None, description="TOS 源桶统一目录前缀"
    )
    tos_dis_bucket_prefix: Optional[str] = Field(
        None, description="TOS 交付桶统一目录前缀"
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
        None, description="OSS 源桶统一目录前缀"
    )
    oss_dis_bucket_prefix: Optional[str] = Field(
        None, description="OSS 交付桶统一目录前缀"
    )
    oss_src_bucket: Optional[str] = Field(None, description="OSS 源桶")
    oss_dis_bucket: Optional[str] = Field(None, description="OSS 目标桶")
    oss_cdn: Optional[str] = Field(None, description="OSS CDN 域名")
    oss_region: Optional[str] = Field(None, description="OSS 区域")
    oss_endpoint: Optional[str] = Field(None, description="OSS 内网 Endpoint")
    oss_endpoint_public: Optional[str] = Field(None, description="OSS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")


class TOSConfigUpdate(BaseModel):
    name: Optional[str] = Field(None, description="配置名称(租户内唯一)")
    is_default: Optional[bool] = Field(
        None, description="是否设为默认配置；租户仅一套配置时自动为默认"
    )
    storage_type: Optional[str] = Field(None, description="存储类型(TOS/OSS)")
    tos_ak: Optional[str] = Field(None, description="TOS Access Key")
    tos_sk: Optional[str] = Field(None, description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: Optional[str] = Field(
        None, description="TOS 源桶统一目录前缀"
    )
    tos_dis_bucket_prefix: Optional[str] = Field(
        None, description="TOS 交付桶统一目录前缀"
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
        None, description="OSS 源桶统一目录前缀"
    )
    oss_dis_bucket_prefix: Optional[str] = Field(
        None, description="OSS 交付桶统一目录前缀"
    )
    oss_src_bucket: Optional[str] = Field(None, description="OSS 源桶")
    oss_dis_bucket: Optional[str] = Field(None, description="OSS 目标桶")
    oss_cdn: Optional[str] = Field(None, description="OSS CDN 域名")
    oss_region: Optional[str] = Field(None, description="OSS 区域")
    oss_endpoint: Optional[str] = Field(None, description="OSS 内网 Endpoint")
    oss_endpoint_public: Optional[str] = Field(None, description="OSS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")


class TOSConfigRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="配置ID")
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    name: str = Field(..., description="配置名称(租户内唯一)")
    is_default: bool = Field(..., description="是否为默认配置")
    storage_type: str = Field(..., description="存储类型(TOS/OSS)")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: Optional[str] = Field(
        None, description="TOS 源桶统一目录前缀"
    )
    tos_dis_bucket_prefix: Optional[str] = Field(
        None, description="TOS 交付桶统一目录前缀"
    )
    tos_src_bucket: Optional[str] = Field(None, description="TOS 源桶")
    tos_dis_bucket: Optional[str] = Field(None, description="TOS 目标桶")
    tos_cdn: Optional[str] = Field(None, description="TOS CDN 域名")
    tos_region: Optional[str] = Field(None, description="TOS 区域")
    tos_endpoint: Optional[str] = Field(None, description="TOS 内网 Endpoint")
    tos_endpoint_public: Optional[str] = Field(None, description="TOS 公网 Endpoint")
    oss_role_arn: Optional[str] = Field(
        None, description="用于申请临时凭证的 OSS 角色 ARN"
    )
    oss_src_bucket_prefix: Optional[str] = Field(
        None, description="OSS 源桶统一目录前缀"
    )
    oss_dis_bucket_prefix: Optional[str] = Field(
        None, description="OSS 交付桶统一目录前缀"
    )
    oss_src_bucket: Optional[str] = Field(None, description="OSS 源桶")
    oss_dis_bucket: Optional[str] = Field(None, description="OSS 目标桶")
    oss_cdn: Optional[str] = Field(None, description="OSS CDN 域名")
    oss_region: Optional[str] = Field(None, description="OSS 区域")
    oss_endpoint: Optional[str] = Field(None, description="OSS 内网 Endpoint")
    oss_endpoint_public: Optional[str] = Field(None, description="OSS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")
    has_ak: bool = Field(..., description="是否已配置 Access Key")
    has_sk: bool = Field(..., description="是否已配置 Secret Key")
    has_oss_ak: bool = Field(..., description="是否已配置 OSS Access Key")
    has_oss_sk: bool = Field(..., description="是否已配置 OSS Secret Key")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    created_by: Optional[str] = Field(None, description="创建人邮箱")


class TOSConfigSecretResolved(BaseModel):
    config_id: Optional[PydanticObjectId] = Field(None, description="配置ID")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    config_name: Optional[str] = Field(None, description="配置名称")
    is_default: bool = Field(default=False, description="是否为默认配置")
    storage_type: str = Field(..., description="存储类型(TOS/OSS)")
    tos_ak: Optional[str] = Field(None, description="TOS Access Key")
    tos_sk: Optional[str] = Field(None, description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: Optional[str] = Field(
        None, description="TOS 源桶统一目录前缀"
    )
    tos_dis_bucket_prefix: Optional[str] = Field(
        None, description="TOS 交付桶统一目录前缀"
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
        None, description="OSS 源桶统一目录前缀"
    )
    oss_dis_bucket_prefix: Optional[str] = Field(
        None, description="OSS 交付桶统一目录前缀"
    )
    oss_src_bucket: Optional[str] = Field(None, description="OSS 源桶")
    oss_dis_bucket: Optional[str] = Field(None, description="OSS 目标桶")
    oss_cdn: Optional[str] = Field(None, description="OSS CDN 域名")
    oss_region: Optional[str] = Field(None, description="OSS 区域")
    oss_endpoint: Optional[str] = Field(None, description="OSS 内网 Endpoint")
    oss_endpoint_public: Optional[str] = Field(None, description="OSS 公网 Endpoint")
    source: str = Field(..., description="配置来源(db/env)")


class STSTemporaryCredential(BaseModel):
    access_key_id: str = Field(..., description="临时 AccessKeyId")
    secret_access_key: str = Field(..., description="临时 SecretAccessKey")
    session_token: str = Field(..., description="临时 SessionToken")
    current_time: str = Field(..., description="当前凭证时间")
    expired_time: str = Field(..., description="过期时间")


class TOSCollectorUploadCredentialRead(BaseModel):
    config_id: Optional[PydanticObjectId] = Field(None, description="配置ID")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    config_name: Optional[str] = Field(None, description="配置名称")
    is_default: bool = Field(default=False, description="是否为默认配置")
    storage_type: str = Field(..., description="存储类型(TOS/OSS)")
    tos_src_bucket: str = Field(..., description="TOS 源桶")
    tos_src_bucket_prefix: str = Field(..., description="TOS 源桶统一目录前缀")
    tos_region: str = Field(..., description="TOS 区域")
    tos_endpoint_public: str = Field(..., description="TOS 公网 Endpoint")
    role_trn: str = Field(..., description="扮演角色标识(TOS TRN / OSS ARN)")
    source: str = Field(..., description="配置来源(db/env)")
    credentials: STSTemporaryCredential = Field(..., description="临时凭证")
