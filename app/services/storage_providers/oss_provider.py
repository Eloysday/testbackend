from pathlib import Path

from app.schemas.tos_config_schema import TOSConfigSecretResolved


def _require_oss2():
    try:
        import oss2  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "未安装 oss2 依赖，无法使用 OSS 存储，请先安装 oss2"
        ) from exc
    return oss2


class OSSStorageProvider:
    @staticmethod
    def _build_auth(config: TOSConfigSecretResolved):
        oss2 = _require_oss2()
        return oss2.Auth(config.oss_ak, config.oss_sk)

    @staticmethod
    def _build_bucket(
        config: TOSConfigSecretResolved, bucket: str, public: bool = False
    ):
        oss2 = _require_oss2()
        auth = OSSStorageProvider._build_auth(config)
        endpoint = config.oss_endpoint_public if public else config.oss_endpoint
        return oss2.Bucket(auth, endpoint, bucket)

    @staticmethod
    def list_objects(
        config: TOSConfigSecretResolved,
        bucket: str,
        prefix: str,
    ) -> list[str]:
        oss2 = _require_oss2()
        bucket_client = OSSStorageProvider._build_bucket(config, bucket, public=False)
        normalized_prefix = prefix.rstrip("/") + "/"
        object_keys: list[str] = []
        for obj in oss2.ObjectIterator(bucket_client, prefix=normalized_prefix):
            key = getattr(obj, "key", None)
            if key and key != normalized_prefix:
                object_keys.append(key)
        return object_keys

    @staticmethod
    def generate_presigned_put_url(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> str:
        bucket_client = OSSStorageProvider._build_bucket(config, bucket, public=True)
        return bucket_client.sign_url(
            "PUT",
            object_key,
            expires_in_seconds,
            headers={"Content-Type": content_type},
            slash_safe=True,
        )

    @staticmethod
    def generate_presigned_get_url(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        expires_in_seconds: int,
    ) -> str:
        bucket_client = OSSStorageProvider._build_bucket(config, bucket, public=True)
        return bucket_client.sign_url(
            "GET",
            object_key,
            expires_in_seconds,
            slash_safe=True,
        )

    @staticmethod
    def object_exists(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
    ) -> bool:
        bucket_client = OSSStorageProvider._build_bucket(config, bucket, public=False)
        return bool(bucket_client.object_exists(object_key))

    @staticmethod
    def download_object_to_local(
        config: TOSConfigSecretResolved,
        bucket: str,
        object_key: str,
        output_path: Path,
    ) -> None:
        bucket_client = OSSStorageProvider._build_bucket(config, bucket, public=False)
        bucket_client.get_object_to_file(object_key, str(output_path))

    @staticmethod
    def upload_local_file(
        config: TOSConfigSecretResolved,
        local_path: str,
        bucket: str,
        object_key: str,
        content_type: str,
    ) -> None:
        bucket_client = OSSStorageProvider._build_bucket(config, bucket, public=False)
        bucket_client.put_object_from_file(
            object_key,
            local_path,
            headers={"Content-Type": content_type},
        )

    @staticmethod
    def build_public_url(config: TOSConfigSecretResolved, object_key: str) -> str:
        base = (config.oss_cdn or "").rstrip("/")
        return f"{base}/{object_key.lstrip('/')}" if base else object_key
