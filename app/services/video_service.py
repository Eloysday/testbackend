import asyncio
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.logging_config import logger
from app.schemas.video_schema import (
    GenericVideoDirectUploadConfirmRead,
    GenericVideoDirectUploadPrepareRead,
)
from app.services.storage_service import StorageService
from app.services.task_service import TaskService
from app.services.tos_config_service import TOSConfigService


class VideoService:
    DIRECT_UPLOAD_MAX_SIZE = TaskService.TASK_VIDEO_DIRECT_UPLOAD_MAX_SIZE
    FINAL_VIDEO_CONTENT_TYPE = TaskService.TASK_VIDEO_DIRECT_UPLOAD_CONTENT_TYPE
    UPLOAD_STAGING_DIR = "_uploads"

    @staticmethod
    def _normalize_directory_prefix(directory_prefix: str) -> str:
        prefix = (directory_prefix or "").strip().strip("/")
        if not prefix:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目录前缀不能为空",
            )
        if "\\" in prefix:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目录前缀不能包含反斜杠",
            )
        parts = [part for part in prefix.split("/") if part]
        if any(part in {".", ".."} for part in parts):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目录前缀不能包含相对路径",
            )
        normalized_parts = [
            re.sub(r"[^A-Za-z0-9._-]+", "_", part).strip("._-") for part in parts
        ]
        normalized_parts = [part for part in normalized_parts if part]
        if not normalized_parts:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目录前缀格式不合法",
            )
        return "/".join(normalized_parts)

    @staticmethod
    def _sanitize_filename(filename: str) -> str:
        name = Path(filename or "").name.strip()
        if not name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="文件名不能为空",
            )
        sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
        return sanitized or "video"

    @staticmethod
    def _get_distribute_bucket(config) -> str:
        return (
            config.oss_dis_bucket
            if config.storage_type == TOSConfigService.STORAGE_TYPE_OSS
            else config.tos_dis_bucket
        )

    @staticmethod
    def _build_source_object_key(directory_prefix: str, filename: str) -> str:
        return (
            f"{directory_prefix}/{VideoService.UPLOAD_STAGING_DIR}/"
            f"{uuid4().hex}_{filename}"
        )

    @staticmethod
    def _derive_directory_prefix_from_source(source_object_key: str) -> str:
        marker = f"/{VideoService.UPLOAD_STAGING_DIR}/"
        if marker not in source_object_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_object_key 无法推导目录前缀，请显式传 directory_prefix",
            )
        return source_object_key.split(marker, 1)[0].strip("/")

    @staticmethod
    def _extract_final_filename_stem(source_object_key: str) -> str:
        raw_name = Path(source_object_key or "").name
        if "_" in raw_name:
            maybe_uuid, original_name = raw_name.split("_", 1)
            if len(maybe_uuid) == 32:
                raw_name = original_name
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(raw_name).stem).strip("._-")
        return stem[:80] or "video"

    @staticmethod
    def _build_final_object_key(directory_prefix: str, source_object_key: str) -> str:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        filename_stem = VideoService._extract_final_filename_stem(source_object_key)
        return f"{directory_prefix}/{timestamp}_{uuid4().hex}_{filename_stem}.mp4"

    @staticmethod
    def _validate_video_upload(
        filename: str,
        content_type: str | None,
        size_bytes: int | None,
    ) -> str:
        safe_filename = VideoService._sanitize_filename(filename)
        if content_type and not content_type.startswith("video/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="仅支持视频文件上传",
            )
        if size_bytes is not None and size_bytes > VideoService.DIRECT_UPLOAD_MAX_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"文件大小超过直传上限 {VideoService.DIRECT_UPLOAD_MAX_SIZE} bytes"
                ),
            )
        return safe_filename

    @staticmethod
    async def prepare_direct_upload(
        tenant_id: PydanticObjectId,
        directory_prefix: str,
        filename: str,
        content_type: str | None,
        size_bytes: int | None,
    ) -> GenericVideoDirectUploadPrepareRead:
        normalized_prefix = VideoService._normalize_directory_prefix(directory_prefix)
        safe_filename = VideoService._validate_video_upload(
            filename, content_type, size_bytes
        )
        upload_content_type = content_type or "application/octet-stream"
        source_object_key = VideoService._build_source_object_key(
            normalized_prefix,
            safe_filename,
        )
        config = await StorageService.resolve_config(tenant_id)
        bucket = VideoService._get_distribute_bucket(config)
        logger.info(
            "generic_video prepare_direct_upload: "
            "tenant_id={} storage_type={} bucket={} source_object_key={} "
            "filename={} size_bytes={} content_type={}",
            tenant_id,
            config.storage_type,
            bucket,
            source_object_key,
            safe_filename,
            size_bytes,
            upload_content_type,
        )
        _, upload_url = await StorageService.generate_presigned_put_url(
            tenant_id=tenant_id,
            bucket=bucket,
            object_key=source_object_key,
            content_type=upload_content_type,
            expires_in_seconds=TOSConfigService.PRESIGNED_UPLOAD_EXPIRES_SECONDS,
        )
        return GenericVideoDirectUploadPrepareRead(
            tenant_id=tenant_id,
            bucket=bucket,
            directory_prefix=normalized_prefix,
            source_object_key=source_object_key,
            upload_url=upload_url,
            method="PUT",
            content_type=upload_content_type,
            expires_in_seconds=TOSConfigService.PRESIGNED_UPLOAD_EXPIRES_SECONDS,
            max_file_size_bytes=VideoService.DIRECT_UPLOAD_MAX_SIZE,
        )

    @staticmethod
    async def confirm_direct_upload(
        tenant_id: PydanticObjectId,
        source_object_key: str,
        directory_prefix: str | None = None,
    ) -> GenericVideoDirectUploadConfirmRead:
        source_key = (source_object_key or "").strip().lstrip("/")
        if not source_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_object_key 不能为空",
            )
        normalized_prefix = (
            VideoService._normalize_directory_prefix(directory_prefix)
            if directory_prefix
            else VideoService._derive_directory_prefix_from_source(source_key)
        )
        final_object_key = VideoService._build_final_object_key(
            normalized_prefix,
            source_key,
        )
        config = await StorageService.resolve_config(tenant_id)
        bucket = VideoService._get_distribute_bucket(config)
        logger.info(
            "generic_video confirm_direct_upload: "
            "tenant_id={} storage_type={} bucket={} source_object_key={} "
            "final_object_key={}",
            tenant_id,
            config.storage_type,
            bucket,
            source_key,
            final_object_key,
        )
        VideoService._schedule_transcode_and_upload(
            tenant_id=tenant_id,
            bucket=bucket,
            source_object_key=source_key,
            final_object_key=final_object_key,
        )
        return GenericVideoDirectUploadConfirmRead(
            tenant_id=tenant_id,
            bucket=bucket,
            source_object_key=source_key,
            final_object_key=final_object_key,
            video_url=final_object_key,
            transcode_status="processing",
        )

    @staticmethod
    def _schedule_transcode_and_upload(
        tenant_id: PydanticObjectId,
        bucket: str,
        source_object_key: str,
        final_object_key: str,
    ) -> None:
        task = asyncio.create_task(
            VideoService._transcode_and_upload(
                tenant_id=tenant_id,
                bucket=bucket,
                source_object_key=source_object_key,
                final_object_key=final_object_key,
            )
        )
        task.add_done_callback(VideoService._log_background_task_result)

    @staticmethod
    def _log_background_task_result(task: asyncio.Task) -> None:
        try:
            task.result()
        except Exception as exc:
            logger.exception("generic_video background transcode failed: {}", exc)

    @staticmethod
    async def _transcode_and_upload(
        tenant_id: PydanticObjectId,
        bucket: str,
        source_object_key: str,
        final_object_key: str,
    ) -> None:
        logger.info(
            "generic_video background transcode started: "
            "tenant_id={} bucket={} source_object_key={} final_object_key={}",
            tenant_id,
            bucket,
            source_object_key,
            final_object_key,
        )
        with tempfile.TemporaryDirectory(prefix="generic_video_") as tmp_dir:
            temp_dir = Path(tmp_dir)
            raw_input_path = temp_dir / "source.upload"
            output_mp4_path = temp_dir / "output.mp4"
            await TaskService._download_object_to_local(
                tenant_id=tenant_id,
                bucket=bucket,
                object_key=source_object_key,
                output_path=raw_input_path,
            )
            probe_result = await TaskService._probe_local_video(raw_input_path)
            can_direct_use = TaskService._can_play_video_without_transcode(probe_result)
            upload_source_path = raw_input_path
            if not can_direct_use:
                await TaskService._transcode_local_video_to_mp4(
                    input_path=raw_input_path,
                    output_path=output_mp4_path,
                )
                upload_source_path = output_mp4_path
            await StorageService.upload_local_file(
                tenant_id=tenant_id,
                local_path=str(upload_source_path),
                bucket=bucket,
                object_key=final_object_key,
                content_type=VideoService.FINAL_VIDEO_CONTENT_TYPE,
            )
        logger.info(
            "generic_video background transcode completed: "
            "tenant_id={} bucket={} final_object_key={}",
            tenant_id,
            bucket,
            final_object_key,
        )
