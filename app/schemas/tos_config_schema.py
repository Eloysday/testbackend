from datetime import datetime
from typing import Literal, Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, Field


TaskTypeLiteral = Literal["PRO", "GO"]


class TOSConfigCreate(BaseModel):
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    task_type: TaskTypeLiteral = Field(..., description="任务类型(PRO/GO)")
    tos_ak: str = Field(..., description="TOS Access Key")
    tos_sk: str = Field(..., description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: str = Field(..., description="TOS 源桶统一目录前缀")
    tos_dis_bucket_prefix: str = Field(..., description="TOS 交付桶统一目录前缀")
    tos_src_bucket: str = Field(..., description="TOS 源桶")
    tos_dis_bucket: str = Field(..., description="TOS 目标桶")
    tos_cdn: str = Field(..., description="TOS CDN 域名")
    tos_region: str = Field(..., description="TOS 区域")
    tos_endpoint: str = Field(..., description="TOS 内网 Endpoint")
    tos_endpoint_public: str = Field(..., description="TOS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")


class TOSConfigUpdate(BaseModel):
    task_type: Optional[TaskTypeLiteral] = Field(None, description="任务类型(PRO/GO)")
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
    remark: Optional[str] = Field(None, description="备注")


class TOSConfigRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="配置ID")
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    task_type: TaskTypeLiteral = Field(..., description="任务类型(PRO/GO)")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: str = Field(..., description="TOS 源桶统一目录前缀")
    tos_dis_bucket_prefix: str = Field(..., description="TOS 交付桶统一目录前缀")
    tos_src_bucket: str = Field(..., description="TOS 源桶")
    tos_dis_bucket: str = Field(..., description="TOS 目标桶")
    tos_cdn: str = Field(..., description="TOS CDN 域名")
    tos_region: str = Field(..., description="TOS 区域")
    tos_endpoint: str = Field(..., description="TOS 内网 Endpoint")
    tos_endpoint_public: str = Field(..., description="TOS 公网 Endpoint")
    remark: Optional[str] = Field(None, description="备注")
    has_ak: bool = Field(..., description="是否已配置 Access Key")
    has_sk: bool = Field(..., description="是否已配置 Secret Key")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")


class TOSConfigSecretResolved(BaseModel):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    task_type: TaskTypeLiteral = Field(..., description="任务类型(PRO/GO)")
    tos_ak: str = Field(..., description="TOS Access Key")
    tos_sk: str = Field(..., description="TOS Secret Key")
    tos_role_trn: Optional[str] = Field(None, description="用于申请临时凭证的角色TRN")
    tos_src_bucket_prefix: str = Field(..., description="TOS 源桶统一目录前缀")
    tos_dis_bucket_prefix: str = Field(..., description="TOS 交付桶统一目录前缀")
    tos_src_bucket: str = Field(..., description="TOS 源桶")
    tos_dis_bucket: str = Field(..., description="TOS 目标桶")
    tos_cdn: str = Field(..., description="TOS CDN 域名")
    tos_region: str = Field(..., description="TOS 区域")
    tos_endpoint: str = Field(..., description="TOS 内网 Endpoint")
    tos_endpoint_public: str = Field(..., description="TOS 公网 Endpoint")
    source: str = Field(..., description="配置来源(db/env)")


class STSTemporaryCredential(BaseModel):
    access_key_id: str = Field(..., description="临时 AccessKeyId")
    secret_access_key: str = Field(..., description="临时 SecretAccessKey")
    session_token: str = Field(..., description="临时 SessionToken")
    current_time: str = Field(..., description="当前凭证时间")
    expired_time: str = Field(..., description="过期时间")


class TOSCollectorUploadCredentialRead(BaseModel):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    task_type: TaskTypeLiteral = Field(..., description="任务类型(PRO/GO)")
    tos_src_bucket: str = Field(..., description="TOS 源桶")
    tos_src_bucket_prefix: str = Field(..., description="TOS 源桶统一目录前缀")
    tos_region: str = Field(..., description="TOS 区域")
    tos_endpoint_public: str = Field(..., description="TOS 公网 Endpoint")
    role_trn: str = Field(..., description="扮演角色TRN")
    source: str = Field(..., description="配置来源(db/env)")
    credentials: STSTemporaryCredential = Field(..., description="临时凭证")
