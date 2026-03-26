from datetime import datetime
import re
from typing import List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.secret_crypto import decrypt_secret, encrypt_secret
from app.core.volc_sts import assume_role
from app.models.tos_config import TOSConfig
from app.schemas.response import PaginationModel
from app.schemas.tos_config_schema import (
    STSTemporaryCredential,
    TOSCollectorUploadCredentialRead,
    TOSConfigCreate,
    TOSConfigRead,
    TOSConfigSecretResolved,
    TOSConfigUpdate,
)


class TOSConfigService:
    @staticmethod
    def _build_role_session_name(name: Optional[str]) -> str:
        raw = (name or "").strip() or "collector"
        raw = raw.split("@")[0]
        sanitized = re.sub(r"[^A-Za-z0-9._@-]", "-", raw)
        sanitized = sanitized.strip(".-_@") or "collector"
        session_name = (
            f"{settings.volc_sts_session_name_prefix}-{sanitized}"
            if settings.volc_sts_session_name_prefix
            else sanitized
        )
        return session_name[:64]

    @staticmethod
    def _encrypt_sensitive_fields(data: dict) -> dict:
        encrypted = dict(data)
        if "tos_ak" in encrypted and encrypted["tos_ak"] is not None:
            encrypted["tos_ak"] = encrypt_secret(encrypted["tos_ak"])
        if "tos_sk" in encrypted and encrypted["tos_sk"] is not None:
            encrypted["tos_sk"] = encrypt_secret(encrypted["tos_sk"])
        return encrypted

    @staticmethod
    def _to_read_model(config: TOSConfig) -> TOSConfigRead:
        return TOSConfigRead(
            id=config.id,
            tenant_id=config.tenant_id,
            tos_role_trn=config.tos_role_trn,
            tos_src_bucket_prefix=config.tos_src_bucket_prefix,
            tos_dis_bucket_prefix=config.tos_dis_bucket_prefix,
            tos_src_bucket=config.tos_src_bucket,
            tos_dis_bucket=config.tos_dis_bucket,
            tos_cdn=config.tos_cdn,
            tos_region=config.tos_region,
            tos_endpoint=config.tos_endpoint,
            tos_endpoint_public=config.tos_endpoint_public,
            remark=config.remark,
            has_ak=bool(config.tos_ak),
            has_sk=bool(config.tos_sk),
            created_at=config.created_at,
            updated_at=config.updated_at,
        )

    @staticmethod
    async def create_config(data: TOSConfigCreate) -> TOSConfigRead:
        existing = await TOSConfig.find_one(
            TOSConfig.tenant_id == data.tenant_id,
            TOSConfig.status != "DELETE",
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"组织 {data.tenant_id} 的 TOS配置已存在",
            )
        config = TOSConfig(
            **TOSConfigService._encrypt_sensitive_fields(
                data.model_dump(exclude_none=True)
            )
        )
        await config.insert()
        return TOSConfigService._to_read_model(config)

    @staticmethod
    async def get_config(config_id: PydanticObjectId) -> TOSConfigRead:
        config = await TOSConfig.get(config_id)
        if not config or config.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        return TOSConfigService._to_read_model(config)

    @staticmethod
    async def get_config_by_tenant(tenant_id: PydanticObjectId) -> TOSConfigRead:
        config = await TOSConfig.find_one(
            TOSConfig.tenant_id == tenant_id,
            TOSConfig.status != "DELETE",
        )
        if not config:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        return TOSConfigService._to_read_model(config)

    @staticmethod
    async def list_configs(
        size: int = 20,
        current: int = 1,
        tenant_id: PydanticObjectId | None = None,
    ) -> PaginationModel[TOSConfigRead]:
        filter_dict: dict = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        total = await TOSConfig.find(filter_dict).count()
        docs = (
            await TOSConfig.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("tenant_id", 1), ("created_at", -1)])
            .to_list()
        )
        items: List[TOSConfigRead] = [
            TOSConfigService._to_read_model(doc) for doc in docs
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_config(
        config_id: PydanticObjectId, data: TOSConfigUpdate
    ) -> TOSConfigRead:
        config = await TOSConfig.get(config_id)
        if not config or config.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        update_data = TOSConfigService._encrypt_sensitive_fields(update_data)
        update_data["updated_at"] = datetime.utcnow()
        await config.set(update_data)
        config = await TOSConfig.get(config.id)
        return TOSConfigService._to_read_model(config)

    @staticmethod
    async def delete_config(config_id: PydanticObjectId) -> bool:
        config = await TOSConfig.get(config_id)
        if not config or config.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        await config.set({"status": "DELETE", "updated_at": datetime.utcnow()})
        return True

    @staticmethod
    async def resolve_secret_config(
        tenant_id: PydanticObjectId,
    ) -> TOSConfigSecretResolved:
        config = await TOSConfig.find_one(
            TOSConfig.tenant_id == tenant_id,
            TOSConfig.status != "DELETE",
        )
        if config:
            return TOSConfigSecretResolved(
                tenant_id=tenant_id,
                tos_ak=decrypt_secret(config.tos_ak),
                tos_sk=decrypt_secret(config.tos_sk),
                tos_role_trn=config.tos_role_trn,
                tos_src_bucket_prefix=config.tos_src_bucket_prefix,
                tos_dis_bucket_prefix=config.tos_dis_bucket_prefix,
                tos_src_bucket=config.tos_src_bucket,
                tos_dis_bucket=config.tos_dis_bucket,
                tos_cdn=config.tos_cdn,
                tos_region=config.tos_region,
                tos_endpoint=config.tos_endpoint,
                tos_endpoint_public=config.tos_endpoint_public,
                source="db",
            )
        return TOSConfigSecretResolved(
            tenant_id=tenant_id,
            tos_ak=settings.tos_ak,
            tos_sk=settings.tos_sk,
            tos_role_trn=settings.tos_role_trn,
            tos_src_bucket_prefix=settings.tos_src_bucket_prefix,
            tos_dis_bucket_prefix=settings.tos_dis_bucket_prefix,
            tos_src_bucket=settings.tos_src_bucket,
            tos_dis_bucket=settings.tos_dis_bucket,
            tos_cdn=settings.tos_cdn,
            tos_region=settings.tos_region,
            tos_endpoint=settings.tos_endpoint,
            tos_endpoint_public=settings.tos_endpoint_public,
            source="env",
        )

    @staticmethod
    async def resolve_secret_config_for_out_task_ids(
        tenant_id: PydanticObjectId, out_task_ids: List[str]
    ) -> TOSConfigSecretResolved:
        return await TOSConfigService.resolve_secret_config(tenant_id)

    @staticmethod
    async def issue_collector_upload_credentials(
        tenant_id: PydanticObjectId,
        principal_name: Optional[str] = None,
    ) -> TOSCollectorUploadCredentialRead:
        config = await TOSConfigService.resolve_secret_config(tenant_id)
        if not config.tos_role_trn:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前 TOS 配置缺少 tos_role_trn，无法下发临时凭证",
            )

        sts_result = assume_role(
            access_key=config.tos_ak,
            secret_key=config.tos_sk,
            role_trn=config.tos_role_trn,
            region=config.tos_region,
            role_session_name=TOSConfigService._build_role_session_name(principal_name),
            duration_seconds=settings.volc_sts_duration_seconds,
        )
        credentials = sts_result.get("Result", {}).get("Credentials") or {}
        return TOSCollectorUploadCredentialRead(
            tenant_id=tenant_id,
            tos_src_bucket=config.tos_src_bucket,
            tos_src_bucket_prefix=config.tos_src_bucket_prefix,
            tos_region=config.tos_region,
            tos_endpoint_public=config.tos_endpoint_public,
            role_trn=config.tos_role_trn,
            source=config.source,
            credentials=STSTemporaryCredential(
                access_key_id=credentials.get("AccessKeyId", ""),
                secret_access_key=credentials.get("SecretAccessKey", ""),
                session_token=credentials.get("SessionToken", ""),
                current_time=credentials.get("CurrentTime", ""),
                expired_time=credentials.get("ExpiredTime", ""),
            ),
        )
