from datetime import datetime
import re
from typing import List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.aliyun_sts import assume_role as assume_role_aliyun
from app.core.secret_crypto import decrypt_secret, encrypt_secret
from app.core.volc_sts import assume_role
from app.models.tos_config import TOSConfig
from app.schemas.tos_config_schema import (
    STSTemporaryCredential,
    TOSCollectorUploadCredentialRead,
    TOSConfigCreate,
    TOSConfigRead,
    TOSConfigSecretResolved,
    TOSConfigUpdate,
)


class TOSConfigService:
    PRESIGNED_UPLOAD_EXPIRES_SECONDS = 900
    STORAGE_TYPE_TOS = "TOS"
    STORAGE_TYPE_OSS = "OSS"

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
        if "oss_ak" in encrypted and encrypted["oss_ak"] is not None:
            encrypted["oss_ak"] = encrypt_secret(encrypted["oss_ak"])
        if "oss_sk" in encrypted and encrypted["oss_sk"] is not None:
            encrypted["oss_sk"] = encrypt_secret(encrypted["oss_sk"])
        return encrypted

    @staticmethod
    def _normalize_storage_type(storage_type: Optional[str]) -> str:
        normalized = (storage_type or TOSConfigService.STORAGE_TYPE_TOS).strip().upper()
        if normalized not in {
            TOSConfigService.STORAGE_TYPE_TOS,
            TOSConfigService.STORAGE_TYPE_OSS,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的 storage_type: {storage_type}",
            )
        return normalized

    @staticmethod
    def get_public_base_url(config: TOSConfigSecretResolved) -> str:
        if config.storage_type == TOSConfigService.STORAGE_TYPE_OSS:
            return (config.oss_cdn or "").rstrip("/")
        return (config.tos_cdn or "").rstrip("/")

    @staticmethod
    def _validate_storage_payload(data: dict) -> dict:
        payload = dict(data)
        payload["storage_type"] = TOSConfigService._normalize_storage_type(
            payload.get("storage_type")
        )

        if payload["storage_type"] == TOSConfigService.STORAGE_TYPE_TOS:
            required_fields = [
                "tos_ak",
                "tos_sk",
                "tos_src_bucket_prefix",
                "tos_dis_bucket_prefix",
                "tos_src_bucket",
                "tos_dis_bucket",
                "tos_cdn",
                "tos_region",
                "tos_endpoint",
                "tos_endpoint_public",
            ]
        else:
            required_fields = [
                "oss_ak",
                "oss_sk",
                "oss_src_bucket_prefix",
                "oss_dis_bucket_prefix",
                "oss_src_bucket",
                "oss_dis_bucket",
                "oss_cdn",
                "oss_region",
                "oss_endpoint",
                "oss_endpoint_public",
            ]

        missing = [field for field in required_fields if not payload.get(field)]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{payload['storage_type']} 配置缺少字段: {', '.join(missing)}",
            )
        return payload

    @staticmethod
    def _to_read_model(config: TOSConfig) -> TOSConfigRead:
        return TOSConfigRead(
            id=config.id,
            tenant_id=config.tenant_id,
            storage_type=TOSConfigService._normalize_storage_type(
                getattr(config, "storage_type", None)
            ),
            tos_role_trn=config.tos_role_trn,
            tos_src_bucket_prefix=config.tos_src_bucket_prefix,
            tos_dis_bucket_prefix=config.tos_dis_bucket_prefix,
            tos_src_bucket=config.tos_src_bucket,
            tos_dis_bucket=config.tos_dis_bucket,
            tos_cdn=config.tos_cdn,
            tos_region=config.tos_region,
            tos_endpoint=config.tos_endpoint,
            tos_endpoint_public=config.tos_endpoint_public,
            oss_role_arn=getattr(config, "oss_role_arn", None),
            oss_src_bucket_prefix=getattr(config, "oss_src_bucket_prefix", None),
            oss_dis_bucket_prefix=getattr(config, "oss_dis_bucket_prefix", None),
            oss_src_bucket=getattr(config, "oss_src_bucket", None),
            oss_dis_bucket=getattr(config, "oss_dis_bucket", None),
            oss_cdn=getattr(config, "oss_cdn", None),
            oss_region=getattr(config, "oss_region", None),
            oss_endpoint=getattr(config, "oss_endpoint", None),
            oss_endpoint_public=getattr(config, "oss_endpoint_public", None),
            remark=config.remark,
            has_ak=bool(config.tos_ak),
            has_sk=bool(config.tos_sk),
            has_oss_ak=bool(getattr(config, "oss_ak", None)),
            has_oss_sk=bool(getattr(config, "oss_sk", None)),
            created_at=config.created_at,
            updated_at=config.updated_at,
            created_by=getattr(config, "created_by", None),
        )

    @staticmethod
    async def create_config(
        data: TOSConfigCreate,
        created_by: Optional[str] = None,
    ) -> TOSConfigRead:
        existing = await TOSConfig.find_one(
            TOSConfig.tenant_id == data.tenant_id,
            TOSConfig.status != "DELETE",
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"组织 {data.tenant_id} 的 TOS配置已存在",
            )
        payload = TOSConfigService._validate_storage_payload(
            data.model_dump(exclude_none=True)
        )
        payload = TOSConfigService._encrypt_sensitive_fields(payload)
        payload["created_by"] = created_by
        config = TOSConfig(**payload)
        await config.insert()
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
    async def update_config(
        config_id: PydanticObjectId, data: TOSConfigUpdate
    ) -> TOSConfigRead:
        config = await TOSConfig.get(config_id)
        if not config or config.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        update_data = data.model_dump(exclude_unset=True)
        if "storage_type" in update_data:
            update_data["storage_type"] = TOSConfigService._normalize_storage_type(
                update_data.get("storage_type")
            )
        merged = {
            **config.model_dump(exclude_none=True),
            **update_data,
        }
        merged = TOSConfigService._validate_storage_payload(merged)
        update_data = {
            key: value
            for key, value in merged.items()
            if key in TOSConfigUpdate.model_fields or key == "storage_type"
        }
        update_data = TOSConfigService._encrypt_sensitive_fields(update_data)
        update_data["updated_at"] = datetime.utcnow()
        await config.set(update_data)
        config = await TOSConfig.get(config.id)
        return TOSConfigService._to_read_model(config)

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
                storage_type=TOSConfigService._normalize_storage_type(
                    getattr(config, "storage_type", None)
                ),
                tos_ak=decrypt_secret(config.tos_ak) if config.tos_ak else None,
                tos_sk=decrypt_secret(config.tos_sk) if config.tos_sk else None,
                tos_role_trn=config.tos_role_trn,
                tos_src_bucket_prefix=config.tos_src_bucket_prefix,
                tos_dis_bucket_prefix=config.tos_dis_bucket_prefix,
                tos_src_bucket=config.tos_src_bucket,
                tos_dis_bucket=config.tos_dis_bucket,
                tos_cdn=config.tos_cdn,
                tos_region=config.tos_region,
                tos_endpoint=config.tos_endpoint,
                tos_endpoint_public=config.tos_endpoint_public,
                oss_ak=decrypt_secret(config.oss_ak)
                if getattr(config, "oss_ak", None)
                else None,
                oss_sk=decrypt_secret(config.oss_sk)
                if getattr(config, "oss_sk", None)
                else None,
                oss_role_arn=getattr(config, "oss_role_arn", None),
                oss_src_bucket_prefix=getattr(config, "oss_src_bucket_prefix", None),
                oss_dis_bucket_prefix=getattr(config, "oss_dis_bucket_prefix", None),
                oss_src_bucket=getattr(config, "oss_src_bucket", None),
                oss_dis_bucket=getattr(config, "oss_dis_bucket", None),
                oss_cdn=getattr(config, "oss_cdn", None),
                oss_region=getattr(config, "oss_region", None),
                oss_endpoint=getattr(config, "oss_endpoint", None),
                oss_endpoint_public=getattr(config, "oss_endpoint_public", None),
                source="db",
            )
        return TOSConfigSecretResolved(
            tenant_id=tenant_id,
            storage_type=TOSConfigService._normalize_storage_type(
                settings.storage_type
            ),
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
            oss_ak=settings.oss_ak or None,
            oss_sk=settings.oss_sk or None,
            oss_role_arn=settings.oss_role_arn or None,
            oss_src_bucket_prefix=settings.oss_src_bucket_prefix or None,
            oss_dis_bucket_prefix=settings.oss_dis_bucket_prefix or None,
            oss_src_bucket=settings.oss_src_bucket or None,
            oss_dis_bucket=settings.oss_dis_bucket or None,
            oss_cdn=settings.oss_cdn or None,
            oss_region=settings.oss_region or None,
            oss_endpoint=settings.oss_endpoint or None,
            oss_endpoint_public=settings.oss_endpoint_public or None,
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
        if config.storage_type == TOSConfigService.STORAGE_TYPE_TOS:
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
                role_session_name=TOSConfigService._build_role_session_name(
                    principal_name
                ),
                duration_seconds=settings.volc_sts_duration_seconds,
            )
            credentials = sts_result.get("Result", {}).get("Credentials") or {}
            access_key_id = credentials.get("AccessKeyId", "")
            secret_access_key = credentials.get("SecretAccessKey", "")
            session_token = credentials.get("SessionToken", "")
            current_time = credentials.get("CurrentTime", "")
            expired_time = credentials.get("ExpiredTime", "")
            bucket = config.tos_src_bucket or ""
            bucket_prefix = config.tos_src_bucket_prefix or ""
            region = config.tos_region or ""
            endpoint_public = config.tos_endpoint_public or ""
            role_identifier = config.tos_role_trn or ""
        else:
            if not config.oss_role_arn:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="当前 OSS 配置缺少 oss_role_arn，无法下发临时凭证",
                )
            sts_result = assume_role_aliyun(
                access_key=config.oss_ak or "",
                secret_key=config.oss_sk or "",
                role_arn=config.oss_role_arn,
                region=config.oss_region or "",
                role_session_name=TOSConfigService._build_role_session_name(
                    principal_name
                ),
                duration_seconds=settings.volc_sts_duration_seconds,
            )
            credentials = sts_result.get("Credentials") or {}
            access_key_id = credentials.get("AccessKeyId", "")
            secret_access_key = credentials.get("AccessKeySecret", "")
            session_token = credentials.get("SecurityToken", "")
            current_time = sts_result.get("RequestId", "")
            expired_time = credentials.get("Expiration", "")
            bucket = config.oss_src_bucket or ""
            bucket_prefix = config.oss_src_bucket_prefix or ""
            region = config.oss_region or ""
            endpoint_public = config.oss_endpoint_public or ""
            role_identifier = config.oss_role_arn or ""
        return TOSCollectorUploadCredentialRead(
            tenant_id=tenant_id,
            storage_type=config.storage_type,
            tos_src_bucket=bucket,
            tos_src_bucket_prefix=bucket_prefix,
            tos_region=region,
            tos_endpoint_public=endpoint_public,
            role_trn=role_identifier,
            source=config.source,
            credentials=STSTemporaryCredential(
                access_key_id=access_key_id,
                secret_access_key=secret_access_key,
                session_token=session_token,
                current_time=current_time,
                expired_time=expired_time,
            ),
        )

    @staticmethod
    async def issue_upload_credentials(
        tenant_id: PydanticObjectId,
        principal_name: Optional[str] = None,
    ) -> tuple[TOSConfigSecretResolved, STSTemporaryCredential]:
        config = await TOSConfigService.resolve_secret_config(tenant_id)
        if config.storage_type == TOSConfigService.STORAGE_TYPE_TOS:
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
                role_session_name=TOSConfigService._build_role_session_name(
                    principal_name
                ),
                duration_seconds=settings.volc_sts_duration_seconds,
            )
            credentials = sts_result.get("Result", {}).get("Credentials") or {}
            return config, STSTemporaryCredential(
                access_key_id=credentials.get("AccessKeyId", ""),
                secret_access_key=credentials.get("SecretAccessKey", ""),
                session_token=credentials.get("SessionToken", ""),
                current_time=credentials.get("CurrentTime", ""),
                expired_time=credentials.get("ExpiredTime", ""),
            )

        if not config.oss_role_arn:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前 OSS 配置缺少 oss_role_arn，无法下发临时凭证",
            )

        sts_result = assume_role_aliyun(
            access_key=config.oss_ak or "",
            secret_key=config.oss_sk or "",
            role_arn=config.oss_role_arn,
            region=config.oss_region or "",
            role_session_name=TOSConfigService._build_role_session_name(principal_name),
            duration_seconds=settings.volc_sts_duration_seconds,
        )
        credentials = sts_result.get("Credentials") or {}
        return config, STSTemporaryCredential(
            access_key_id=credentials.get("AccessKeyId", ""),
            secret_access_key=credentials.get("AccessKeySecret", ""),
            session_token=credentials.get("SecurityToken", ""),
            current_time=sts_result.get("RequestId", ""),
            expired_time=credentials.get("Expiration", ""),
        )

    @staticmethod
    async def generate_presigned_put_url(
        tenant_id: PydanticObjectId,
        bucket: str,
        object_key: str,
        content_type: str = "video/mp4",
        expires_in_seconds: int = 900,
    ) -> tuple[TOSConfigSecretResolved, str]:
        from app.services.storage_service import StorageService

        return await StorageService.generate_presigned_put_url(
            tenant_id=tenant_id,
            bucket=bucket,
            object_key=object_key,
            content_type=content_type,
            expires_in_seconds=expires_in_seconds,
        )
