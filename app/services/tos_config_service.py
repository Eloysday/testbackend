from datetime import datetime
import re
from typing import List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.logging_config import logger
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
    DEFAULT_CONFIG_NAME = "default"

    @staticmethod
    def _normalize_config_name(name: Optional[str]) -> Optional[str]:
        normalized = (name or "").strip()
        return normalized or None

    @staticmethod
    def _fallback_config_name(config: TOSConfig) -> str:
        return (
            TOSConfigService._normalize_config_name(getattr(config, "name", None))
            or TOSConfigService.DEFAULT_CONFIG_NAME
        )

    @staticmethod
    def _select_default_config(configs: List[TOSConfig]) -> Optional[TOSConfig]:
        if not configs:
            return None
        if len(configs) == 1:
            return configs[0]
        explicit_default = next(
            (
                config
                for config in configs
                if bool(getattr(config, "is_default", False))
            ),
            None,
        )
        if explicit_default:
            return explicit_default
        return sorted(
            configs,
            key=lambda item: (
                getattr(item, "created_at", datetime.min),
                str(getattr(item, "id", "")),
            ),
        )[0]

    @staticmethod
    async def _list_active_configs(tenant_id: PydanticObjectId) -> List[TOSConfig]:
        return await TOSConfig.find(
            TOSConfig.tenant_id == tenant_id,
            TOSConfig.status != "DELETE",
        ).to_list()

    @staticmethod
    async def _ensure_unique_name(
        tenant_id: PydanticObjectId,
        name: str,
        exclude_config_id: Optional[PydanticObjectId] = None,
    ) -> None:
        query = [
            TOSConfig.tenant_id == tenant_id,
            TOSConfig.status != "DELETE",
            TOSConfig.name == name,
        ]
        if exclude_config_id is not None:
            query.append(TOSConfig.id != exclude_config_id)
        existing = await TOSConfig.find_one(*query)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"组织内已存在同名上传配置: {name}",
            )

    @staticmethod
    async def _set_default_for_others(
        tenant_id: PydanticObjectId, current_config_id: PydanticObjectId
    ) -> None:
        await TOSConfig.find(
            TOSConfig.tenant_id == tenant_id,
            TOSConfig.status != "DELETE",
            TOSConfig.id != current_config_id,
            {"is_default": True},
        ).update_many({"$set": {"is_default": False, "updated_at": datetime.utcnow()}})

    @staticmethod
    async def _ensure_default_exists_after_change(tenant_id: PydanticObjectId) -> None:
        configs = await TOSConfigService._list_active_configs(tenant_id)
        if not configs:
            return
        if len(configs) == 1:
            config = configs[0]
            if not bool(getattr(config, "is_default", False)):
                await config.set({"is_default": True, "updated_at": datetime.utcnow()})
            return
        if any(bool(getattr(config, "is_default", False)) for config in configs):
            return
        fallback = TOSConfigService._select_default_config(configs)
        if fallback:
            await fallback.set({"is_default": True, "updated_at": datetime.utcnow()})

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
    def _format_credential_error(exc: Exception) -> str:
        if isinstance(exc, HTTPException):
            return str(exc.detail)
        return str(exc)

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
    def _normalize_bucket_prefix(prefix: Optional[str]) -> Optional[str]:
        normalized = (prefix or "").strip().strip("/")
        return normalized or None

    @staticmethod
    def _get_source_prefix_from_payload(payload: dict) -> Optional[str]:
        storage_type = TOSConfigService._normalize_storage_type(
            payload.get("storage_type")
        )
        if storage_type == TOSConfigService.STORAGE_TYPE_OSS:
            return TOSConfigService._normalize_bucket_prefix(
                payload.get("oss_src_bucket_prefix")
            )
        return TOSConfigService._normalize_bucket_prefix(
            payload.get("tos_src_bucket_prefix")
        )

    @staticmethod
    def _get_source_prefix_from_config(config: TOSConfig) -> Optional[str]:
        storage_type = TOSConfigService._normalize_storage_type(
            getattr(config, "storage_type", None)
        )
        if storage_type == TOSConfigService.STORAGE_TYPE_OSS:
            return TOSConfigService._normalize_bucket_prefix(
                getattr(config, "oss_src_bucket_prefix", None)
            )
        return TOSConfigService._normalize_bucket_prefix(
            getattr(config, "tos_src_bucket_prefix", None)
        )

    @staticmethod
    async def _ensure_same_source_prefix(
        tenant_id: PydanticObjectId,
        source_prefix: Optional[str],
        exclude_config_id: Optional[PydanticObjectId] = None,
    ) -> None:
        if not source_prefix:
            return
        configs = await TOSConfigService._list_active_configs(tenant_id)
        for config in configs:
            if exclude_config_id is not None and str(config.id) == str(
                exclude_config_id
            ):
                continue
            existing_prefix = TOSConfigService._get_source_prefix_from_config(config)
            if existing_prefix and existing_prefix != source_prefix:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "同组织下所有上传配置的源桶前缀必须一致，"
                        f"当前前缀={source_prefix}，已存在前缀={existing_prefix}"
                    ),
                )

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
        payload["tos_src_bucket_prefix"] = TOSConfigService._normalize_bucket_prefix(
            payload.get("tos_src_bucket_prefix")
        )
        payload["tos_dis_bucket_prefix"] = TOSConfigService._normalize_bucket_prefix(
            payload.get("tos_dis_bucket_prefix")
        )
        payload["oss_src_bucket_prefix"] = TOSConfigService._normalize_bucket_prefix(
            payload.get("oss_src_bucket_prefix")
        )
        payload["oss_dis_bucket_prefix"] = TOSConfigService._normalize_bucket_prefix(
            payload.get("oss_dis_bucket_prefix")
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
            name=TOSConfigService._fallback_config_name(config),
            is_default=bool(getattr(config, "is_default", False)),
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
    def _to_secret_model(config: TOSConfig) -> TOSConfigSecretResolved:
        return TOSConfigSecretResolved(
            config_id=config.id,
            tenant_id=config.tenant_id,
            config_name=TOSConfigService._fallback_config_name(config),
            is_default=bool(getattr(config, "is_default", False)),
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

    @staticmethod
    async def list_configs_by_tenant(
        tenant_id: PydanticObjectId,
    ) -> List[TOSConfigRead]:
        configs = await TOSConfigService._list_active_configs(tenant_id)
        if not configs:
            return []
        default_config = TOSConfigService._select_default_config(configs)
        items: List[TOSConfigRead] = []
        for config in configs:
            item = TOSConfigService._to_read_model(config)
            item.is_default = bool(
                default_config and str(default_config.id) == str(config.id)
            )
            items.append(item)
        return items

    @staticmethod
    async def create_config(
        data: TOSConfigCreate,
        created_by: Optional[str] = None,
    ) -> TOSConfigRead:
        existing_configs = await TOSConfigService._list_active_configs(data.tenant_id)
        payload = TOSConfigService._validate_storage_payload(
            data.model_dump(exclude_none=True)
        )
        config_name = TOSConfigService._normalize_config_name(payload.get("name"))
        if not config_name:
            if existing_configs:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="多套上传配置场景下，name 不能为空",
                )
            config_name = TOSConfigService.DEFAULT_CONFIG_NAME
        await TOSConfigService._ensure_unique_name(data.tenant_id, config_name)
        payload["name"] = config_name
        await TOSConfigService._ensure_same_source_prefix(
            data.tenant_id,
            TOSConfigService._get_source_prefix_from_payload(payload),
        )
        should_be_default = (
            True if not existing_configs else bool(payload.get("is_default", False))
        )
        payload["is_default"] = should_be_default
        payload = TOSConfigService._encrypt_sensitive_fields(payload)
        payload["created_by"] = created_by
        config = TOSConfig(**payload)
        await config.insert()
        if should_be_default:
            await TOSConfigService._set_default_for_others(data.tenant_id, config.id)
        config = await TOSConfig.get(config.id)
        configs = await TOSConfigService.list_configs_by_tenant(data.tenant_id)
        return next(item for item in configs if str(item.id) == str(config.id))

    @staticmethod
    async def get_config_by_tenant(tenant_id: PydanticObjectId) -> TOSConfigRead:
        configs = await TOSConfigService.list_configs_by_tenant(tenant_id)
        config = next((item for item in configs if item.is_default), None)
        if not config:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        return config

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
        active_configs = await TOSConfigService._list_active_configs(config.tenant_id)
        if "name" in update_data:
            normalized_name = TOSConfigService._normalize_config_name(
                update_data["name"]
            )
            if not normalized_name:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="name 不能为空",
                )
            await TOSConfigService._ensure_unique_name(
                config.tenant_id, normalized_name, exclude_config_id=config.id
            )
            update_data["name"] = normalized_name
        merged = {
            **config.model_dump(exclude_none=True),
            **update_data,
        }
        merged = TOSConfigService._validate_storage_payload(merged)
        await TOSConfigService._ensure_same_source_prefix(
            config.tenant_id,
            TOSConfigService._get_source_prefix_from_payload(merged),
            exclude_config_id=config.id,
        )
        update_data = {
            key: value
            for key, value in merged.items()
            if key in TOSConfigUpdate.model_fields or key == "storage_type"
        }
        if len(active_configs) == 1:
            update_data["is_default"] = True
        update_data = TOSConfigService._encrypt_sensitive_fields(update_data)
        update_data["updated_at"] = datetime.utcnow()
        await config.set(update_data)
        if update_data.get("is_default"):
            await TOSConfigService._set_default_for_others(config.tenant_id, config.id)
        config = await TOSConfig.get(config.id)
        configs = await TOSConfigService.list_configs_by_tenant(config.tenant_id)
        return next(item for item in configs if str(item.id) == str(config.id))

    @staticmethod
    async def delete_config(config_id: PydanticObjectId) -> None:
        config = await TOSConfig.get(config_id)
        if not config or config.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="TOS配置未找到"
            )
        tenant_id = config.tenant_id
        active_configs = await TOSConfigService._list_active_configs(tenant_id)
        if len(active_configs) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="系统中至少需要保留一条上传配置",
            )
        if bool(getattr(config, "is_default", False)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="请先将其他配置设为默认后再删除",
            )
        await config.set(
            {
                "status": "DELETE",
                "is_default": False,
                "updated_at": datetime.utcnow(),
            }
        )
        await TOSConfigService._ensure_default_exists_after_change(tenant_id)

    @staticmethod
    async def resolve_secret_config(
        tenant_id: PydanticObjectId,
    ) -> TOSConfigSecretResolved:
        configs = await TOSConfigService._list_active_configs(tenant_id)
        config = TOSConfigService._select_default_config(configs)
        if config:
            resolved = TOSConfigService._to_secret_model(config)
            if len(configs) == 1:
                resolved.is_default = True
            return resolved
        return TOSConfigSecretResolved(
            config_name=TOSConfigService.DEFAULT_CONFIG_NAME,
            is_default=True,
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
    async def get_active_configs_by_ids(
        tenant_id: PydanticObjectId, config_ids: List[PydanticObjectId]
    ) -> List[TOSConfigSecretResolved]:
        if not config_ids:
            return []
        docs = await TOSConfig.find(
            {
                "tenant_id": tenant_id,
                "status": {"$ne": "DELETE"},
                "_id": {"$in": config_ids},
            }
        ).to_list()
        by_id = {str(doc.id): doc for doc in docs}
        results: List[TOSConfigSecretResolved] = []
        for config_id in config_ids:
            doc = by_id.get(str(config_id))
            if doc:
                results.append(TOSConfigService._to_secret_model(doc))
        return results

    @staticmethod
    async def _build_collector_upload_credential(
        config: TOSConfigSecretResolved,
        principal_name: Optional[str] = None,
    ) -> TOSCollectorUploadCredentialRead:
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
            config_id=config.config_id,
            tenant_id=config.tenant_id,
            config_name=config.config_name,
            is_default=config.is_default,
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
    async def issue_collector_upload_credentials(
        tenant_id: PydanticObjectId,
        principal_name: Optional[str] = None,
    ) -> TOSCollectorUploadCredentialRead:
        config = await TOSConfigService.resolve_secret_config(tenant_id)
        return await TOSConfigService._build_collector_upload_credential(
            config, principal_name
        )

    @staticmethod
    async def issue_task_upload_credentials_by_out_task_id(
        tenant_id: PydanticObjectId,
        out_task_id: str,
        principal_name: Optional[str] = None,
    ) -> List[TOSCollectorUploadCredentialRead]:
        from app.models.task import Task

        task = await Task.find_one(
            Task.tenant_id == tenant_id,
            Task.out_task_id == out_task_id,
            Task.status != "DELETE",
        )
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="任务不存在",
            )
        task_upload_config_ids = list(getattr(task, "upload_config_ids", None) or [])
        if not task_upload_config_ids:
            configs = [await TOSConfigService.resolve_secret_config(tenant_id)]
        else:
            config_docs = await TOSConfig.find(
                {
                    "tenant_id": tenant_id,
                    "_id": {"$in": task_upload_config_ids},
                }
            ).to_list()
            config_doc_map = {str(doc.id): doc for doc in config_docs}
            invalid_labels: List[str] = []
            configs = []
            for config_id in task_upload_config_ids:
                doc = config_doc_map.get(str(config_id))
                if not doc or getattr(doc, "status", None) == "DELETE":
                    invalid_labels.append(
                        TOSConfigService._fallback_config_name(doc)
                        if doc
                        else str(config_id)
                    )
                    continue
                configs.append(TOSConfigService._to_secret_model(doc))
            if invalid_labels:
                logger.error(
                    "任务关联的上传配置已失效，已跳过失效配置并继续下发其他凭证 | "
                    f"tenant_id={tenant_id} out_task_id={out_task_id} "
                    f"invalid_configs={invalid_labels}"
                )
            if not configs:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "任务关联的上传地址已全部失效，请先修改任务配置后重试: "
                        + "、".join(invalid_labels)
                    ),
                )
        credentials: List[TOSCollectorUploadCredentialRead] = []
        errors: List[str] = []
        for config in configs:
            try:
                credentials.append(
                    await TOSConfigService._build_collector_upload_credential(
                        config, principal_name
                    )
                )
            except Exception as exc:
                config_label = getattr(config, "config_name", None) or str(
                    getattr(config, "config_id", "unknown")
                )
                error_message = TOSConfigService._format_credential_error(exc)
                errors.append(f"{config_label}: {error_message}")
                logger.warning(
                    "下发任务上传临时凭证失败，已跳过该配置 | "
                    f"tenant_id={tenant_id} out_task_id={out_task_id} "
                    f"config={config_label} error={error_message}"
                )
        if credentials:
            return credentials
        detail = "；".join(errors) if errors else "未找到可用上传配置"
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"所有上传配置临时凭证下发失败: {detail}",
        )
