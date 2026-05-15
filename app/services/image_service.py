import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.logging_config import logger
from app.schemas.image_schema import GenericImageDirectUploadPrepareRead
from app.services.storage_service import StorageService
from app.services.tos_config_service import TOSConfigService
from app.services.video_service import VideoService


class ImageService:
    DIRECT_UPLOAD_MAX_SIZE = 20 * 1024 * 1024
    ALLOWED_CONTENT_TYPES = {
        "image/bmp",
        "image/gif",
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/webp",
    }
    CONTENT_TYPE_BY_EXTENSION = {
        ".bmp": "image/bmp",
        ".gif": "image/gif",
        ".jpeg": "image/jpeg",
        ".jpg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }

    @staticmethod
    def _sanitize_image_filename(filename: str) -> str:
        raw_name = Path(filename or "").name.strip()
        if not raw_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="文件名不能为空",
            )

        ext = Path(raw_name).suffix.lower()
        if ext not in ImageService.CONTENT_TYPE_BY_EXTENSION:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="仅支持 jpg、jpeg、png、webp、gif、bmp 图片上传",
            )

        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(raw_name).stem).strip("._-")
        return f"{safe_stem[:80] or 'image'}{ext}"

    @staticmethod
    def _validate_image_upload(
        filename: str,
        content_type: str | None,
        size_bytes: int | None,
    ) -> tuple[str, str]:
        safe_filename = ImageService._sanitize_image_filename(filename)
        ext = Path(safe_filename).suffix.lower()
        normalized_content_type = (
            content_type.split(";", 1)[0].strip().lower() if content_type else None
        )
        if (
            normalized_content_type
            and normalized_content_type not in ImageService.ALLOWED_CONTENT_TYPES
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="仅支持 jpg、jpeg、png、webp、gif、bmp 图片上传",
            )
        if size_bytes is not None:
            if size_bytes < 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="文件大小不能为负数",
                )
            if size_bytes > ImageService.DIRECT_UPLOAD_MAX_SIZE:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=(
                        "文件大小超过直传上限 "
                        f"{ImageService.DIRECT_UPLOAD_MAX_SIZE} bytes"
                    ),
                )
        upload_content_type = (
            "image/jpeg"
            if normalized_content_type == "image/jpg"
            else normalized_content_type or ImageService.CONTENT_TYPE_BY_EXTENSION[ext]
        )
        return safe_filename, upload_content_type

    @staticmethod
    def _build_object_key(directory_prefix: str, filename: str) -> str:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return f"{directory_prefix}/{timestamp}_{uuid4().hex}_{filename}"

    @staticmethod
    async def prepare_direct_upload(
        tenant_id: PydanticObjectId,
        directory_prefix: str,
        filename: str,
        content_type: str | None,
        size_bytes: int | None,
    ) -> GenericImageDirectUploadPrepareRead:
        normalized_prefix = VideoService._normalize_directory_prefix(directory_prefix)
        safe_filename, upload_content_type = ImageService._validate_image_upload(
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
        )
        object_key = ImageService._build_object_key(normalized_prefix, safe_filename)
        config = await StorageService.resolve_config(tenant_id)
        bucket = VideoService._get_distribute_bucket(config)
        logger.info(
            "generic_image prepare_direct_upload: "
            "tenant_id={} storage_type={} bucket={} object_key={} "
            "filename={} size_bytes={} content_type={}",
            tenant_id,
            config.storage_type,
            bucket,
            object_key,
            safe_filename,
            size_bytes,
            upload_content_type,
        )
        _, upload_url = await StorageService.generate_presigned_put_url(
            tenant_id=tenant_id,
            bucket=bucket,
            object_key=object_key,
            content_type=upload_content_type,
            expires_in_seconds=TOSConfigService.PRESIGNED_UPLOAD_EXPIRES_SECONDS,
        )
        return GenericImageDirectUploadPrepareRead(
            tenant_id=tenant_id,
            bucket=bucket,
            directory_prefix=normalized_prefix,
            object_key=object_key,
            image_url=object_key,
            upload_url=upload_url,
            method="PUT",
            content_type=upload_content_type,
            expires_in_seconds=TOSConfigService.PRESIGNED_UPLOAD_EXPIRES_SECONDS,
            max_file_size_bytes=ImageService.DIRECT_UPLOAD_MAX_SIZE,
        )
