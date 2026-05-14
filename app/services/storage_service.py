import asyncio
from pathlib import Path

from beanie import PydanticObjectId

from app.schemas.tos_config_schema import TOSConfigSecretResolved
from app.services.storage_providers.oss_provider import OSSStorageProvider
from app.services.storage_providers.tos_provider import TOSStorageProvider
from app.services.tos_config_service import TOSConfigService


class StorageService:
    @staticmethod
    def _get_provider(storage_type: str):
        normalized = (storage_type or "TOS").upper()
        if normalized == "OSS":
            return OSSStorageProvider
        return TOSStorageProvider

    @staticmethod
    async def resolve_config(tenant_id: PydanticObjectId) -> TOSConfigSecretResolved:
        return await TOSConfigService.resolve_secret_config(tenant_id)

    @staticmethod
    async def generate_presigned_put_url(
        tenant_id: PydanticObjectId,
        bucket: str,
        object_key: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> tuple[TOSConfigSecretResolved, str]:
        config = await StorageService.resolve_config(tenant_id)
        provider = StorageService._get_provider(config.storage_type)
        url = provider.generate_presigned_put_url(
            config=config,
            bucket=bucket,
            object_key=object_key,
            content_type=content_type,
            expires_in_seconds=expires_in_seconds,
        )
        return config, url

    @staticmethod
    def object_exists(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
    ) -> bool:
        provider = StorageService._get_provider(config.storage_type)
        return provider.object_exists(
            config=config,
            bucket=bucket,
            object_key=object_key,
        )

    @staticmethod
    def generate_presigned_get_url(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        expires_in_seconds: int,
    ) -> str:
        provider = StorageService._get_provider(config.storage_type)
        return provider.generate_presigned_get_url(
            config=config,
            bucket=bucket,
            object_key=object_key,
            expires_in_seconds=expires_in_seconds,
        )

    @staticmethod
    async def list_objects(
        tenant_id: PydanticObjectId,
        bucket: str,
        prefix: str,
    ) -> list[str]:
        config = await StorageService.resolve_config(tenant_id)
        provider = StorageService._get_provider(config.storage_type)
        return provider.list_objects(
            config=config,
            bucket=bucket,
            prefix=prefix,
        )

    @staticmethod
    async def download_object_to_local(
        tenant_id: PydanticObjectId,
        bucket: str,
        object_key: str,
        output_path: Path,
    ) -> None:
        config = await StorageService.resolve_config(tenant_id)
        provider = StorageService._get_provider(config.storage_type)
        await asyncio.to_thread(
            provider.download_object_to_local,
            config=config,
            bucket=bucket,
            object_key=object_key,
            output_path=output_path,
        )

    @staticmethod
    async def upload_local_file(
        tenant_id: PydanticObjectId,
        local_path: str,
        bucket: str,
        object_key: str,
        content_type: str,
    ) -> None:
        config = await StorageService.resolve_config(tenant_id)
        provider = StorageService._get_provider(config.storage_type)
        await asyncio.to_thread(
            provider.upload_local_file,
            config=config,
            local_path=local_path,
            bucket=bucket,
            object_key=object_key,
            content_type=content_type,
        )

    @staticmethod
    def build_public_url(
        config: TOSConfigSecretResolved,
        object_key: str,
    ) -> str:
        provider = StorageService._get_provider(config.storage_type)
        return provider.build_public_url(config=config, object_key=object_key)
