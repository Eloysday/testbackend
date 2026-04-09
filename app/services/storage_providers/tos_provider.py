from pathlib import Path
from urllib.parse import urlparse

import tos
from tos.enum import HttpMethodType

from app.schemas.tos_config_schema import TOSConfigSecretResolved
from app.utils.tos_util2 import upload_local_file_to_tos


class TOSStorageProvider:
    @staticmethod
    def _normalize_endpoint(endpoint: str | None) -> str:
        value = (endpoint or "").strip()
        if not value:
            return value
        if value.startswith("http://") or value.startswith("https://"):
            parsed = urlparse(value)
            return parsed.netloc or parsed.path
        return value

    @staticmethod
    def list_objects(
        config: TOSConfigSecretResolved,
        bucket: str,
        prefix: str,
    ) -> list[str]:
        client = tos.TosClientV2(
            ak=config.tos_ak,
            sk=config.tos_sk,
            region=config.tos_region,
            endpoint=TOSStorageProvider._normalize_endpoint(config.tos_endpoint),
        )
        normalized_prefix = prefix.rstrip("/") + "/"
        marker = ""
        object_keys: list[str] = []
        while True:
            response = client.list_objects(
                bucket=bucket,
                prefix=normalized_prefix,
                marker=marker,
                max_keys=1000,
                delimiter="",
            )
            contents = getattr(response, "contents", None) or []
            for obj in contents:
                key = getattr(obj, "key", None)
                if key and key != normalized_prefix:
                    object_keys.append(key)
            if not getattr(response, "is_truncated", False):
                break
            marker = getattr(response, "next_marker", "")
        return object_keys

    @staticmethod
    def generate_presigned_put_url(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> str:
        client = tos.TosClientV2(
            ak=config.tos_ak,
            sk=config.tos_sk,
            region=config.tos_region,
            endpoint=TOSStorageProvider._normalize_endpoint(
                config.tos_endpoint_public or config.tos_endpoint
            ),
        )
        signed = client.pre_signed_url(
            HttpMethodType.Http_Method_Put,
            bucket=bucket,
            key=object_key,
            expires=expires_in_seconds,
            header={"Content-Type": content_type},
        )
        return signed.signed_url

    @staticmethod
    def generate_presigned_get_url(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        expires_in_seconds: int,
    ) -> str:
        client = tos.TosClientV2(
            ak=config.tos_ak,
            sk=config.tos_sk,
            region=config.tos_region,
            endpoint=TOSStorageProvider._normalize_endpoint(
                config.tos_endpoint_public or config.tos_endpoint
            ),
        )
        signed = client.pre_signed_url(
            HttpMethodType.Http_Method_Get,
            bucket=bucket,
            key=object_key,
            expires=expires_in_seconds,
        )
        return signed.signed_url

    @staticmethod
    def object_exists(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
    ) -> bool:
        client = tos.TosClientV2(
            ak=config.tos_ak,
            sk=config.tos_sk,
            region=config.tos_region,
            endpoint=TOSStorageProvider._normalize_endpoint(config.tos_endpoint),
        )
        try:
            client.head_object(bucket, object_key)
            return True
        except Exception:
            return False

    @staticmethod
    def download_object_to_local(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        output_path: Path,
    ) -> None:
        client = tos.TosClientV2(
            ak=config.tos_ak,
            sk=config.tos_sk,
            region=config.tos_region,
            endpoint=TOSStorageProvider._normalize_endpoint(config.tos_endpoint),
        )
        response = client.get_object(bucket, object_key)
        with output_path.open("wb") as fp:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                fp.write(chunk)

    @staticmethod
    def upload_local_file(
        config: TOSConfigSecretResolved,
        local_path: str,
        bucket: str,
        object_key: str,
        content_type: str,
    ) -> None:
        upload_local_file_to_tos(
            local_path,
            bucket,
            object_key,
            config,
            content_type,
        )

    @staticmethod
    def build_public_url(config: TOSConfigSecretResolved, object_key: str) -> str:
        base = (config.tos_cdn or "").rstrip("/")
        return f"{base}/{object_key.lstrip('/')}" if base else object_key
