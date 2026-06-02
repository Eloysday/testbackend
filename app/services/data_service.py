import re
from typing import List, Optional, Dict, Any
import json
import os
import shutil
import socket
import tempfile
import time
from pathlib import Path
from beanie import PydanticObjectId
from app.models.data import (
    Data,
    DataUploadResult,
)
from app.models.task import Task
from app.models.task_gt import TaskGT
from app.models.sub_task import SubTask
from app.models.tos_config import TOSConfig
from app.models.user import User
from app.models.project import Project
from app.models.workstation import Workstation
from app.schemas.response import PaginationModel
from app.schemas.data_schema import (
    DataCreate,
    DataDirectCreate,
    DataRead,
    DataUpdate,
    DataUploadResultUpdate,
    DataEvaluateUpdate,
)
from app.schemas.data_query_schema import (
    DataQueryRequest,
    DataQueryExportTaskAcceptedResponse,
)
from app.schemas.public_query_export_record_schema import PublicQueryExportRecordRead
from app.services.data_scope_service import DataScopeService
from app.services.task_service import TaskService
from app.services.storage_service import StorageService
from app.services.tos_config_service import TOSConfigService
from app.services.task_stats_service import TaskStatsService
from app.models.public_query_export_record import PublicQueryExportRecord
from app.models.public_query_vepfs_download_task import PublicQueryVepfsDownloadTask
from datetime import datetime, date, timezone, timedelta
from app.core.config import settings
from app.core.logging_config import logger
import asyncio
from fastapi import HTTPException, status, BackgroundTasks
from app.utils.tos_util2 import (
    build_public_query_export_target,
    upload_local_file_to_tos,
)
from app.utils.utc_util import date_to_utc_range, parse_datetime_to_utc
from pymongo.errors import DuplicateKeyError


class DataService:
    OFFLINE_EVALUATE_DISPATCH_MAX_LIMIT = 100
    OFFLINE_EVALUATE_DISPATCH_LEASE_HOURS = 2
    OFFLINE_EVALUATE_TASK_BINDING_LEASE_HOURS = 6
    OFFLINE_EVALUATE_DISPATCH_MAX_RETRY_COUNT = 3
    OFFLINE_EVALUATE_DISPATCH_CANDIDATE_WINDOW = 2000
    PIPELINE_DISPATCH_MAX_LIMIT = 500
    PIPELINE_DISPATCH_LEASE_HOURS = 2
    PIPELINE_DISPATCH_MAX_RETRY_COUNT = 3
    PUBLIC_QUERY_EXPORT_BATCH_SIZE = 5000
    PUBLIC_QUERY_EXPORT_PROJECTION = {
        "_id": 1,
        "session_path": 1,
        "tos_bucket": 1,
        "collect_at": 1,
        "created_at": 1,
        "out_task_id": 1,
        "scene_type": 1,
        "task_type": 1,
        "data_source": 1,
        "layout": 1,
        "evaluate_status": 1,
        "baseline1": 1,
        "baseline1_version": 1,
        "baseline1_bad_reason": 1,
        "baseline1_bad_reasons": 1,
        "urdf_acone": 1,
        "urdf_acone_reason": 1,
        "urdf_realman": 1,
        "urdf_realman_reason": 1,
        "urdf_galaxea": 1,
        "urdf_galaxea_reason": 1,
        "urdf_franka": 1,
        "urdf_franka_reason": 1,
        "urdf_x5a_parallel": 1,
        "urdf_x5a_parallel_reason": 1,
        "urdf_xarm6": 1,
        "urdf_xarm6_reason": 1,
        "baseline0": 1,
        "baseline0_bad_reason_detail": 1,
        "baseline0_bad_reasons": 1,
        "baseline0_version": 1,
        "merged_status": 1,
        "left_fusion": 1,
        "right_fusion": 1,
    }

    @staticmethod
    async def _sync_stats_for_data_change(
        old_doc: Optional[Data], new_doc: Optional[Data]
    ) -> None:
        try:
            await TaskStatsService.sync_for_data_change(old_doc, new_doc)
        except Exception:
            logger.exception(
                "同步任务/排期统计失败: old_id={} new_id={}",
                getattr(old_doc, "id", None),
                getattr(new_doc, "id", None),
            )

    LIST_DATA_PROJECTION = {
        "_id": 1,
        "task_id": 1,
        "sub_task_id": 1,
        "project_id": 1,
        "workstation": 1,
        "computer_sn": 1,
        "user": 1,
        "collect_at": 1,
        "created_at": 1,
        "bg": 1,
        "session_path": 1,
        "tos_bucket": 1,
        "duration": 1,
        "evaluate_status": 1,
        "data_type": 1,
        "mode": 1,
        "tenant_id": 1,
        "status": 1,
        "out_task_id": 1,
        "scene_type": 1,
        "task_type": 1,
        "task_usage_type": 1,
        "data_source": 1,
        "baseline0": 1,
        "baseline1": 1,
    }
    LIST_DATA_SORT = [("collect_at", -1), ("_id", -1)]
    LIST_DATA_INDEX_NAME = "idx_normal_tenant_collect_id"

    @staticmethod
    def _is_missing_hint_index_error(exc: Exception) -> bool:
        message = str(exc)
        return (
            DataService.LIST_DATA_INDEX_NAME in message
            or "hint provided does not correspond to an existing index" in message
        )

    @staticmethod
    async def _fill_computer_sn_from_workstation(
        data: Dict[str, Any],
    ) -> Dict[str, Any]:
        if (
            data.get("computer_sn")
            or not data.get("workstation")
            or not data.get("tenant_id")
        ):
            return data

        workstation = await Workstation.find_one(
            Workstation.sn == data["workstation"],
            Workstation.tenant_id == data["tenant_id"],
        )
        if workstation and workstation.computer_sn:
            data["computer_sn"] = workstation.computer_sn
        return data

    @staticmethod
    def _merge_scope_filter(
        business_filter: dict[str, Any],
        scope_filter: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        return DataScopeService.and_filters(business_filter, scope_filter)

    def _extract_session_path_date(session_path: Optional[str]) -> Optional[str]:
        if not session_path:
            return None
        parts = session_path.split("/")
        if len(parts) < 2:
            return None
        session_date = parts[1].strip()
        exact_match = re.fullmatch(r"\d{8}", session_date)
        if exact_match:
            return session_date
        prefix_match = re.match(r"(\d{8})($|[_-])", session_date)
        if prefix_match:
            return prefix_match.group(1)
        return None

    @staticmethod
    def _get_source_bucket_from_config(config) -> str:
        storage_type = (getattr(config, "storage_type", "TOS") or "TOS").upper()
        if storage_type == "OSS":
            return config.oss_src_bucket
        return config.tos_src_bucket

    @staticmethod
    def _get_distribute_bucket_from_config(config) -> str:
        storage_type = (getattr(config, "storage_type", "TOS") or "TOS").upper()
        if storage_type == "OSS":
            return config.oss_dis_bucket
        return config.tos_dis_bucket

    @staticmethod
    def _find_preview_videos_from_object_keys(
        object_keys: List[str], session_path: str
    ) -> Dict[str, str]:
        videos: Dict[str, str] = {}
        normalized_session_path = session_path.strip().lstrip("/")
        session_prefix = normalized_session_path.rstrip("/") + "/"

        for object_key in object_keys:
            normalized_key = object_key.lower()
            if not normalized_key.endswith(".mp4"):
                continue
            if "rgb_images/" not in normalized_key:
                continue

            if not object_key.startswith(session_prefix):
                continue

            if "/left_hand_" in object_key:
                videos.setdefault("left", object_key)
            elif "/right_hand_" in object_key:
                videos.setdefault("right", object_key)

            if "left" in videos and "right" in videos:
                return videos

        if videos:
            return videos

        single_prefix = f"{session_prefix}RGB_Images/"
        for object_key in object_keys:
            normalized_key = object_key.lower()
            if not normalized_key.endswith(".mp4"):
                continue
            if not object_key.startswith(single_prefix):
                continue

            filename_lower = Path(object_key).name.lower()
            if "right" in filename_lower:
                videos["right"] = object_key
            elif "left" in filename_lower:
                videos["left"] = object_key
            elif "left" not in videos:
                # 单手历史数据通常只有一个视频，默认映射到 left。
                videos["left"] = object_key

            if "left" in videos and "right" in videos:
                break

        return videos

    @staticmethod
    async def _transcode_preview_video(input_path: Path, output_path: Path) -> bool:
        cmd = [
            "ffmpeg",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-y",
            str(output_path),
            "-loglevel",
            "error",
        ]

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()

        if process.returncode != 0:
            logger.error(f"FFmpeg 预览转码失败: {stderr.decode()}")
            return False

        return True

    @staticmethod
    async def _ensure_session_downloaded_to_vepfs(
        config,
        bucket: str,
        session_path: str,
    ) -> str:
        base_path = (settings.vepfs_base_path or "").strip()
        if not base_path:
            raise RuntimeError("vepfs_base_path 未配置，无法启用 vePFS 导出")

        session_dir = Path(base_path) / bucket / session_path
        marker_path = (
            Path(base_path)
            / bucket
            / ".vepfs_download_markers"
            / f"{session_path}.done"
        )
        if marker_path.exists():
            resolved_path = str(session_dir)
            logger.info(
                "query_public vePFS 复用已完成目录: "
                f"bucket={bucket} session_path={session_path} local_path={resolved_path} "
                f"marker_path={marker_path}"
            )
            return resolved_path

        provider = StorageService._get_provider(config.storage_type)
        object_keys = await asyncio.to_thread(
            provider.list_objects,
            config,
            bucket,
            session_path,
        )
        if not object_keys:
            raise RuntimeError(
                f"未在对象存储中找到 session_path 对应目录: bucket={bucket}, session_path={session_path}"
            )

        logger.info(
            "query_public 开始同步 session 到 vePFS: "
            f"bucket={bucket} session_path={session_path} file_count={len(object_keys)} "
            f"local_path={session_dir}"
        )
        for object_key in object_keys:
            target_path = Path(base_path) / bucket / object_key
            target_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(
                provider.download_object_to_local,
                config,
                bucket,
                object_key,
                target_path,
            )

        marker_path.parent.mkdir(parents=True, exist_ok=True)
        marker_path.write_text(
            json.dumps(
                {
                    "bucket": bucket,
                    "session_path": session_path,
                    "file_count": len(object_keys),
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        resolved_path = str(session_dir)
        logger.info(
            "query_public session 已同步到 vePFS: "
            f"bucket={bucket} session_path={session_path} local_path={resolved_path} "
            f"marker_path={marker_path}"
        )
        return resolved_path

    @staticmethod
    def _get_public_query_vepfs_worker_id(prefix: str = "worker") -> str:
        return f"{prefix}-{socket.gethostname()}-{os.getpid()}"

    @staticmethod
    def _get_vepfs_marker_path(bucket: str, session_path: str) -> Path:
        return (
            Path(settings.vepfs_base_path)
            / bucket
            / ".vepfs_download_markers"
            / f"{session_path}.done"
        )

    @staticmethod
    async def _create_or_get_public_query_vepfs_download_task(
        record_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId],
        bucket: str,
        session_path: str,
    ) -> PublicQueryVepfsDownloadTask:
        now = datetime.now(timezone.utc)
        marker_path = DataService._get_vepfs_marker_path(bucket, session_path)
        local_path = str(Path(settings.vepfs_base_path) / bucket / session_path)
        task = PublicQueryVepfsDownloadTask(
            export_record_id=record_id,
            tenant_id=tenant_id,
            bucket=bucket,
            session_path=session_path,
            local_path=local_path if marker_path.exists() else None,
            status="DONE" if marker_path.exists() else "PENDING",
            finished_at=now if marker_path.exists() else None,
            created_at=now,
            updated_at=now,
        )
        try:
            return await task.insert()
        except DuplicateKeyError:
            existing = await PublicQueryVepfsDownloadTask.find_one(
                PublicQueryVepfsDownloadTask.export_record_id == record_id,
                PublicQueryVepfsDownloadTask.bucket == bucket,
                PublicQueryVepfsDownloadTask.session_path == session_path,
            )
            if not existing:
                raise
            if marker_path.exists() and existing.status != "DONE":
                await PublicQueryVepfsDownloadTask.find_one(
                    PublicQueryVepfsDownloadTask.id == existing.id
                ).update(
                    {
                        "$set": {
                            "status": "DONE",
                            "local_path": local_path,
                            "worker_id": None,
                            "lease_expire_at": None,
                            "finished_at": now,
                            "updated_at": now,
                            "error": None,
                        }
                    }
                )
                refreshed = await PublicQueryVepfsDownloadTask.get(existing.id)
                return refreshed or existing
            return existing

    @staticmethod
    async def _claim_public_query_vepfs_download_task(
        worker_id: str,
        export_record_id: Optional[PydanticObjectId] = None,
    ) -> Optional[PublicQueryVepfsDownloadTask]:
        now = datetime.now(timezone.utc)
        max_retries = max(1, int(settings.public_query_vepfs_download_max_retries or 1))
        claim_filter: Dict[str, Any] = {
            "retry_count": {"$lt": max_retries},
            "$or": [
                {"status": "PENDING"},
                {"status": "CLAIMED", "lease_expire_at": {"$lte": now}},
            ],
        }
        if export_record_id is not None:
            claim_filter["export_record_id"] = export_record_id

        candidates = (
            await PublicQueryVepfsDownloadTask.find(claim_filter)
            .sort([("created_at", 1)])
            .limit(1)
            .to_list()
        )
        if not candidates:
            return None

        candidate = candidates[0]
        lease_seconds = max(
            60, int(settings.public_query_vepfs_download_lease_seconds or 1800)
        )
        lease_expire_at = now + timedelta(seconds=lease_seconds)
        update_filter = dict(claim_filter)
        update_filter["_id"] = candidate.id
        await PublicQueryVepfsDownloadTask.find_one(update_filter).update(
            {
                "$set": {
                    "status": "CLAIMED",
                    "worker_id": worker_id,
                    "claimed_at": now,
                    "lease_expire_at": lease_expire_at,
                    "updated_at": now,
                },
                "$inc": {"retry_count": 1},
            }
        )
        claimed = await PublicQueryVepfsDownloadTask.get(candidate.id)
        if claimed and claimed.status == "CLAIMED" and claimed.worker_id == worker_id:
            return claimed
        return None

    @staticmethod
    async def _process_public_query_vepfs_download_task(
        task: PublicQueryVepfsDownloadTask,
        worker_id: str,
    ) -> None:
        try:
            storage_config = await TOSConfigService.resolve_public_query_secret_config(
                task.tenant_id
            )
            resolved_path = await DataService._ensure_session_downloaded_to_vepfs(
                storage_config,
                task.bucket,
                task.session_path,
            )
            now = datetime.now(timezone.utc)
            await PublicQueryVepfsDownloadTask.find_one(
                PublicQueryVepfsDownloadTask.id == task.id
            ).update(
                {
                    "$set": {
                        "status": "DONE",
                        "local_path": resolved_path,
                        "worker_id": worker_id,
                        "lease_expire_at": None,
                        "finished_at": now,
                        "updated_at": now,
                        "error": None,
                    }
                }
            )
            logger.info(
                "query_public vePFS 下载任务完成: "
                f"worker_id={worker_id} task_id={task.id} bucket={task.bucket} "
                f"session_path={task.session_path} local_path={resolved_path}"
            )
        except Exception as exc:
            now = datetime.now(timezone.utc)
            refreshed = await PublicQueryVepfsDownloadTask.get(task.id)
            retry_count = refreshed.retry_count if refreshed else task.retry_count
            max_retries = max(
                1, int(settings.public_query_vepfs_download_max_retries or 1)
            )
            next_status = "FAILED" if retry_count >= max_retries else "PENDING"
            await PublicQueryVepfsDownloadTask.find_one(
                PublicQueryVepfsDownloadTask.id == task.id
            ).update(
                {
                    "$set": {
                        "status": next_status,
                        "worker_id": None,
                        "lease_expire_at": None,
                        "updated_at": now,
                        "finished_at": now if next_status == "FAILED" else None,
                        "error": str(exc),
                    }
                }
            )
            logger.warning(
                "query_public vePFS 下载任务失败: "
                f"worker_id={worker_id} task_id={task.id} bucket={task.bucket} "
                f"session_path={task.session_path} retry_count={retry_count}/{max_retries} "
                f"next_status={next_status} error={exc}"
            )

    @staticmethod
    async def process_public_query_vepfs_download_tasks_once(
        worker_id: Optional[str] = None,
        limit: Optional[int] = None,
        export_record_id: Optional[PydanticObjectId] = None,
    ) -> int:
        worker_id = worker_id or DataService._get_public_query_vepfs_worker_id()
        limit = max(1, int(limit or settings.vepfs_session_concurrency or 1))
        claimed_tasks: list[PublicQueryVepfsDownloadTask] = []
        for _ in range(limit):
            task = await DataService._claim_public_query_vepfs_download_task(
                worker_id,
                export_record_id=export_record_id,
            )
            if not task:
                break
            claimed_tasks.append(task)

        if not claimed_tasks:
            return 0

        await asyncio.gather(
            *(
                DataService._process_public_query_vepfs_download_task(task, worker_id)
                for task in claimed_tasks
            )
        )
        return len(claimed_tasks)

    @staticmethod
    async def run_public_query_vepfs_download_worker_loop() -> None:
        worker_id = DataService._get_public_query_vepfs_worker_id()
        poll_interval = max(
            0.5, float(settings.public_query_vepfs_worker_poll_interval_seconds or 2.0)
        )
        logger.info(
            "query_public vePFS 下载 worker 已启动: "
            f"worker_id={worker_id} concurrency={settings.vepfs_session_concurrency}"
        )
        while True:
            try:
                processed = (
                    await DataService.process_public_query_vepfs_download_tasks_once(
                        worker_id=worker_id
                    )
                )
                if processed == 0:
                    await asyncio.sleep(poll_interval)
            except asyncio.CancelledError:
                logger.info(
                    "query_public vePFS 下载 worker 已停止: worker_id={}", worker_id
                )
                raise
            except Exception as exc:
                logger.exception(
                    "query_public vePFS 下载 worker 异常: worker_id={} error={}",
                    worker_id,
                    exc,
                )
                await asyncio.sleep(poll_interval)

    @staticmethod
    async def _resolve_public_query_vepfs_items_with_queue(
        record_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId],
        items_with_meta: list[tuple[dict, int, Any, Optional[datetime]]],
        default_source_bucket: Optional[str],
        total_records: int,
    ) -> list[tuple[bool, dict | None, dict | None]]:
        task_id_by_index: dict[int, PydanticObjectId] = {}
        initial_failures: dict[int, dict[str, str]] = {}
        unique_task_ids: set[PydanticObjectId] = set()

        for index, (item, current_session_index, _, _) in enumerate(items_with_meta):
            logger.info(
                "query_public vePFS session进度: "
                f"{current_session_index}/{total_records} session_path={item['session_path']}"
            )
            source_bucket = item.get("tos_bucket") or default_source_bucket
            if not source_bucket:
                initial_failures[index] = {
                    "session_path": item.get("session_path", ""),
                    "bucket": "",
                    "error": (
                        "数据缺少源桶信息，无法同步到 vePFS: "
                        f"session_path={item.get('session_path', '')}"
                    ),
                }
                continue

            task = await DataService._create_or_get_public_query_vepfs_download_task(
                record_id,
                tenant_id,
                source_bucket,
                item["session_path"],
            )
            task_id_by_index[index] = task.id
            unique_task_ids.add(task.id)

        if not unique_task_ids:
            return [
                (False, None, initial_failures[index])
                for index in range(len(items_with_meta))
            ]

        worker_id = DataService._get_public_query_vepfs_worker_id(f"export-{record_id}")
        timeout_seconds = max(
            60, int(settings.public_query_vepfs_download_wait_timeout_seconds or 86400)
        )
        deadline = datetime.now(timezone.utc) + timedelta(seconds=timeout_seconds)
        poll_interval = max(
            0.5, float(settings.public_query_vepfs_worker_poll_interval_seconds or 2.0)
        )
        last_progress_log_at: Optional[datetime] = None

        while True:
            if not settings.enable_public_query_vepfs_worker:
                await DataService.process_public_query_vepfs_download_tasks_once(
                    worker_id=worker_id,
                    limit=settings.vepfs_session_concurrency,
                    export_record_id=record_id,
                )
            tasks = await PublicQueryVepfsDownloadTask.find(
                {"_id": {"$in": list(unique_task_ids)}}
            ).to_list()
            terminal_count = sum(
                1 for task in tasks if task.status in {"DONE", "FAILED"}
            )
            now = datetime.now(timezone.utc)
            should_log_progress = (
                last_progress_log_at is None
                or (now - last_progress_log_at).total_seconds() >= 10
            )
            if should_log_progress:
                logger.info(
                    "query_public vePFS 下载队列进度: "
                    f"record_id={record_id} finished={terminal_count}/{len(unique_task_ids)}"
                )
                await PublicQueryExportRecord.find_one(
                    PublicQueryExportRecord.id == record_id
                ).update(
                    {
                        "$set": {
                            "status": "RUNNING",
                            "message": (
                                "正在同步 vePFS: "
                                f"{terminal_count}/{len(unique_task_ids)} session"
                            ),
                            "updated_at": now,
                        }
                    }
                )
                last_progress_log_at = now

            if terminal_count >= len(unique_task_ids):
                break
            if now >= deadline:
                logger.warning(
                    "query_public vePFS 下载队列等待超时: "
                    f"record_id={record_id} finished={terminal_count}/{len(unique_task_ids)} "
                    f"timeout_seconds={timeout_seconds}"
                )
                break
            await asyncio.sleep(poll_interval)

        tasks = await PublicQueryVepfsDownloadTask.find(
            {"_id": {"$in": list(unique_task_ids)}}
        ).to_list()
        task_by_id = {task.id: task for task in tasks}
        resolved_results: list[tuple[bool, dict | None, dict | None]] = []
        for index, (item, _, _, _) in enumerate(items_with_meta):
            if index in initial_failures:
                resolved_results.append((False, None, initial_failures[index]))
                continue

            task = task_by_id.get(task_id_by_index[index])
            if task and task.status == "DONE" and task.local_path:
                updated_item = dict(item)
                updated_item["session_path"] = task.local_path
                resolved_results.append((True, updated_item, None))
                continue

            resolved_results.append(
                (
                    False,
                    None,
                    {
                        "session_path": item.get("session_path", ""),
                        "bucket": task.bucket if task else item.get("tos_bucket", ""),
                        "error": (
                            task.error
                            if task and task.error
                            else "vePFS 下载任务未完成或已超时"
                        ),
                    },
                )
            )

        return resolved_results

    @staticmethod
    async def get_public_query_export_record(
        record_id: PydanticObjectId,
    ) -> PublicQueryExportRecordRead:
        record = await PublicQueryExportRecord.get(record_id)
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="导出记录未找到"
            )
        return PublicQueryExportRecordRead.model_validate(record)

    @staticmethod
    def check_evaluate_status(data_list):
        if not data_list:
            return "UNKNOW"
        status_set = {item.get("evaluate_status") for item in data_list}
        all_pass_set = {"PASS"}
        all_unknow_or_absent_set = {"UNKNOW", None}
        if status_set.issubset(all_pass_set):
            return "PASS"
        elif status_set.issubset(all_unknow_or_absent_set):
            return "UNKNOW"
        else:
            return "FAIL"

    @staticmethod
    def _drop_empty_string_fields(
        data: Dict[str, Any], fields: List[str]
    ) -> Dict[str, Any]:
        cleaned = dict(data)
        for field in fields:
            if cleaned.get(field) == "":
                cleaned.pop(field, None)
        return cleaned

    @staticmethod
    def _split_bad_reasons(value: Optional[str]) -> Optional[List[str]]:
        if value is None:
            return None
        parts = [item.strip() for item in value.split(",")]
        parts = [item for item in parts if item]
        return parts or None

    @staticmethod
    def _split_pipe_bad_reasons(value: Optional[str]) -> Optional[List[str]]:
        if value is None:
            return None
        parts = [item.strip() for item in value.split("|")]
        parts = [item for item in parts if item]
        return parts or None

    @staticmethod
    def _normalize_keyword_query(value: Optional[Any]) -> List[str]:
        if value is None:
            return []
        values = value if isinstance(value, list) else [value]
        return [
            keyword
            for keyword in (str(item).strip() for item in values if item is not None)
            if keyword
        ]

    @staticmethod
    def _append_and_or_condition(
        query: Dict[str, Any], or_conditions: List[Dict[str, Any]]
    ) -> None:
        if not or_conditions:
            return
        query.setdefault("$and", []).append({"$or": or_conditions})

    @staticmethod
    def _parse_public_query_time_range_value(
        value: Optional[str], index: int
    ) -> Optional[datetime]:
        if value is None or not str(value).strip():
            return None
        parsed = parse_datetime_to_utc(str(value).strip())
        if parsed is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"time_range_query[{index}] 日期格式不合法",
            )
        return parsed

    @staticmethod
    def _parse_list_data_time_bound(
        value: Optional[str], field_name: str, is_end: bool = False
    ) -> Optional[datetime]:
        if value is None or not str(value).strip():
            return None
        text = str(value).strip()
        if is_end and re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            _, end = date_to_utc_range(datetime.strptime(text, "%Y-%m-%d").date())
            return end
        parsed = parse_datetime_to_utc(text)
        if parsed is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{field_name} 日期格式不合法",
            )
        return parsed

    @staticmethod
    async def _build_public_query_filter(
        tenant_id: Optional[PydanticObjectId], params: DataQueryRequest
    ) -> Dict[str, Any]:
        query: Dict[str, Any] = {
            "status": {"$ne": "DELETE"},
            "is_lumos": True,
        }
        if tenant_id:
            query["tenant_id"] = tenant_id

        task_ids = params.task_id_query or []
        if task_ids:
            query["out_task_id"] = {"$in": task_ids}
        else:
            keywords = DataService._normalize_keyword_query(
                getattr(params, "keyword_query", None)
            )
            if keywords:
                keyword_conditions = []
                for keyword in keywords:
                    safe_keyword = re.escape(keyword)
                    keyword_conditions.extend(
                        [
                            {"name": {"$regex": safe_keyword, "$options": "i"}},
                            {"en_name": {"$regex": safe_keyword, "$options": "i"}},
                        ]
                    )
                task_query: Dict[str, Any] = {
                    "status": {"$ne": "DELETE"},
                    "$or": keyword_conditions,
                }
                if tenant_id:
                    task_query["tenant_id"] = tenant_id
                matched_tasks = await Task.find(task_query).limit(2000).to_list()
                matched_out_task_ids = list(
                    {
                        t.out_task_id
                        for t in matched_tasks
                        if getattr(t, "out_task_id", None)
                    }
                )
                if not matched_out_task_ids:
                    query["out_task_id"] = {"$in": ["__NO_MATCH__"]}
                else:
                    query["out_task_id"] = {"$in": matched_out_task_ids}

        if params.time_range_query and len(params.time_range_query) == 2:
            start = DataService._parse_public_query_time_range_value(
                params.time_range_query[0], 0
            )
            end = DataService._parse_public_query_time_range_value(
                params.time_range_query[1], 1
            )
            if start or end:
                time_filter: Dict[str, Any] = {}
                if start:
                    time_filter["$gte"] = start
                if end:
                    time_filter["$lte"] = end
                query["collect_at"] = time_filter

        if params.arm_type_query:
            query["layout"] = {"$in": params.arm_type_query}
        if params.gripper_query:
            task_query: Dict[str, Any] = {
                "status": {"$ne": "DELETE"},
                "device_type": {"$in": params.gripper_query},
            }
            if tenant_id:
                task_query["tenant_id"] = tenant_id
            matched_tasks = await Task.find(task_query).limit(5000).to_list()
            matched_task_ids = [t.id for t in matched_tasks if getattr(t, "id", None)]
            matched_out_task_ids = [
                t.out_task_id for t in matched_tasks if getattr(t, "out_task_id", None)
            ]
            if not matched_task_ids and not matched_out_task_ids:
                query["out_task_id"] = {"$in": ["__NO_MATCH__"]}
            else:
                or_conditions = []
                if matched_task_ids:
                    or_conditions.append({"task_id": {"$in": matched_task_ids}})
                if matched_out_task_ids:
                    or_conditions.append({"out_task_id": {"$in": matched_out_task_ids}})
                DataService._append_and_or_condition(query, or_conditions)
        if params.project_query:
            project_names = [
                item.strip() for item in params.project_query if item and item.strip()
            ]
            project_ids = []
            if project_names:
                project_query: Dict[str, Any] = {
                    "name": {"$in": project_names},
                }
                if tenant_id:
                    project_query["tenant_id"] = tenant_id
                matched_projects = (
                    await Project.find(project_query).limit(5000).to_list()
                )
                project_ids = [p.id for p in matched_projects if getattr(p, "id", None)]
            if not project_ids:
                query["out_task_id"] = {"$in": ["__NO_MATCH__"]}
            else:
                task_query: Dict[str, Any] = {
                    "status": {"$ne": "DELETE"},
                    "project_id": {"$in": project_ids},
                }
                if tenant_id:
                    task_query["tenant_id"] = tenant_id
                matched_tasks = await Task.find(task_query).limit(5000).to_list()
                matched_task_ids = [
                    t.id for t in matched_tasks if getattr(t, "id", None)
                ]
                matched_out_task_ids = [
                    t.out_task_id
                    for t in matched_tasks
                    if getattr(t, "out_task_id", None)
                ]
                or_conditions = [{"project_id": {"$in": project_ids}}]
                if matched_task_ids:
                    or_conditions.append({"task_id": {"$in": matched_task_ids}})
                if matched_out_task_ids:
                    or_conditions.append({"out_task_id": {"$in": matched_out_task_ids}})
                DataService._append_and_or_condition(query, or_conditions)
        if params.data_source_query:
            data_source_values = params.data_source_query
            if "data_factory" in data_source_values:
                DataService._append_and_or_condition(
                    query,
                    [
                        {"data_source": {"$in": data_source_values}},
                        {"data_source": {"$exists": False}},
                        {"data_source": None},
                        {"data_source": ""},
                    ],
                )
            else:
                query["data_source"] = {"$in": data_source_values}
        task_usage_type_query = params.task_usage_type_query or ["PROD"]
        query["task_usage_type"] = {"$in": task_usage_type_query}
        if params.scene_type_query:
            query["scene_type"] = {"$in": params.scene_type_query}
        if params.baseline0_query:
            query["baseline0"] = {"$in": params.baseline0_query}
        if params.baseline1_query:
            query["baseline1"] = {"$in": params.baseline1_query}
        if params.evaluate_status_query:
            query["evaluate_status"] = {"$in": params.evaluate_status_query}

        if params.urdf_evaluation:
            or_conditions = []
            field_map = {
                "acone": "urdf_acone",
                "realman": "urdf_realman",
                "galaxea": "urdf_galaxea",
                "franka": "urdf_franka",
                "x5a_parallel": "urdf_x5a_parallel",
                "xarm6": "urdf_xarm6",
            }
            for cond in params.urdf_evaluation:
                and_conditions = []
                for t in cond.urdf_type_query:
                    field = field_map.get(t.strip().lower())
                    if not field:
                        continue
                    if cond.passed:
                        and_conditions.append({field: "PASS"})
                    else:
                        and_conditions.append({field: {"$ne": "PASS"}})
                if and_conditions:
                    or_conditions.append({"$and": and_conditions})
            if or_conditions:
                DataService._append_and_or_condition(query, or_conditions)

        return query

    @staticmethod
    def _doc_get(d: Any, field: str, default: Any = None) -> Any:
        if isinstance(d, dict):
            return d.get(field, default)
        return getattr(d, field, default)

    @staticmethod
    def _doc_id(d: Any) -> Any:
        if isinstance(d, dict):
            return d.get("_id")
        return getattr(d, "id", None)

    @staticmethod
    def _build_public_query_item(d: Any) -> Dict[str, Any]:
        return {
            "data_id": str(DataService._doc_id(d)),
            "session_path": DataService._doc_get(d, "session_path"),
            "tos_bucket": DataService._doc_get(d, "tos_bucket"),
            "collect_at": DataService._doc_get(d, "collect_at"),
            "created_at": DataService._doc_get(d, "created_at"),
            "out_task_id": DataService._doc_get(d, "out_task_id"),
            "scene_type": DataService._doc_get(d, "scene_type"),
            "task_type": DataService._doc_get(d, "task_type"),
            "data_source": DataService._doc_get(d, "data_source", "data_factory")
            or "data_factory",
            "arm_type": DataService._doc_get(d, "layout"),
            "quality_info": {
                "evaluate_status": DataService._doc_get(d, "evaluate_status"),
                "baseline1": DataService._doc_get(d, "baseline1"),
                "baseline1_version": DataService._doc_get(d, "baseline1_version"),
                "baseline1_bad_reason": DataService._doc_get(d, "baseline1_bad_reason"),
                "baseline1_bad_reasons": DataService._doc_get(
                    d, "baseline1_bad_reasons"
                ),
                "urdf_acone": DataService._doc_get(d, "urdf_acone"),
                "urdf_acone_reason": DataService._doc_get(d, "urdf_acone_reason"),
                "urdf_realman": DataService._doc_get(d, "urdf_realman"),
                "urdf_realman_reason": DataService._doc_get(d, "urdf_realman_reason"),
                "urdf_galaxea": DataService._doc_get(d, "urdf_galaxea"),
                "urdf_galaxea_reason": DataService._doc_get(d, "urdf_galaxea_reason"),
                "urdf_franka": DataService._doc_get(d, "urdf_franka"),
                "urdf_franka_reason": DataService._doc_get(d, "urdf_franka_reason"),
                "urdf_x5a_parallel": DataService._doc_get(d, "urdf_x5a_parallel"),
                "urdf_x5a_parallel_reason": DataService._doc_get(
                    d, "urdf_x5a_parallel_reason"
                ),
                "urdf_xarm6": DataService._doc_get(d, "urdf_xarm6"),
                "urdf_xarm6_reason": DataService._doc_get(d, "urdf_xarm6_reason"),
                "baseline0": DataService._doc_get(d, "baseline0"),
                "baseline0_bad_reason_detail": DataService._doc_get(
                    d, "baseline0_bad_reason_detail"
                ),
                "baseline0_bad_reasons": DataService._doc_get(
                    d, "baseline0_bad_reasons"
                ),
                "baseline0_version": DataService._doc_get(d, "baseline0_version"),
                "merged_status": DataService._doc_get(d, "merged_status"),
                "left_fusion": DataService._doc_get(d, "left_fusion"),
                "right_fusion": DataService._doc_get(d, "right_fusion"),
            },
        }

    @staticmethod
    def _build_public_query_page_filter(
        query: Dict[str, Any],
        sort_field: str,
        last_sort_value: Optional[datetime],
        last_id: Optional[Any],
    ) -> Dict[str, Any]:
        if last_sort_value is None or last_id is None:
            return query

        page_query = dict(query)
        page_conditions = list(page_query.get("$and", []))
        page_conditions.append(
            {
                "$or": [
                    {sort_field: {"$lt": last_sort_value}},
                    {sort_field: last_sort_value, "_id": {"$lt": last_id}},
                ]
            }
        )
        page_query["$and"] = page_conditions
        return page_query

    @staticmethod
    async def _run_public_query_export_job(
        record_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId],
        params: DataQueryRequest,
        bucket: str,
        object_key: str,
    ) -> None:
        temp_path = None
        started_at = datetime.now(timezone.utc)
        next_progress_log_threshold = 10000
        export_finished_at = None
        upload_started_at = None
        upload_finished_at = None
        try:
            query = await DataService._build_public_query_filter(tenant_id, params)
            total_records = await Data.find(query).count()
            storage_config = await TOSConfigService.resolve_public_query_secret_config(
                tenant_id
            )
            default_source_bucket = (
                DataService._get_source_bucket_from_config(storage_config)
                if tenant_id is not None
                else None
            )
            await PublicQueryExportRecord.find_one(
                PublicQueryExportRecord.id == record_id
            ).update(
                {
                    "$set": {
                        "status": "RUNNING",
                        "message": "导出任务执行中",
                        "total_records": total_records,
                        "started_at": started_at,
                        "updated_at": datetime.now(timezone.utc),
                    }
                }
            )
            logger.info(
                "query_public 导出任务开始: "
                f"tenant_id={tenant_id} bucket={bucket} object_key={object_key} total_records={total_records}"
            )
            urdf_distribution: Dict[str, int] = {
                "acone": 0,
                "realman": 0,
                "galaxea": 0,
                "franka": 0,
                "x5a_parallel": 0,
                "xarm6": 0,
            }
            evaluate_distribution: Dict[str, int] = {
                "PASS": 0,
                "FAIL": 0,
                "UNKNOW": 0,
            }
            arm_distribution: Dict[str, int] = {}
            min_time = None
            max_time = None
            exported_count = 0
            processed_count = 0
            skipped_count = 0
            skipped_sessions: list[dict[str, str]] = []

            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".jsonl", delete=False, encoding="utf-8"
            ) as temp_file:
                temp_path = temp_file.name
                logger.info(
                    "query_public 开始写入临时文件: "
                    f"temp_path={temp_path} object_key={object_key}"
                )
                temp_file.write(
                    json.dumps(
                        {
                            "record_type": "metadata",
                            "generated_at": datetime.now(timezone.utc).isoformat(),
                            "query_params": params.model_dump(),
                            "api_version": "3.0.0",
                            "export_mode": "async_jsonl",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

                collection = Data.get_motor_collection()
                batch_size = DataService.PUBLIC_QUERY_EXPORT_BATCH_SIZE
                sort_field = "collect_at" if "collect_at" in query else "created_at"
                sort_spec = [(sort_field, -1), ("_id", -1)]
                last_sort_value: Optional[datetime] = None
                last_id: Optional[Any] = None
                while True:
                    page_query = DataService._build_public_query_page_filter(
                        query=query,
                        sort_field=sort_field,
                        last_sort_value=last_sort_value,
                        last_id=last_id,
                    )
                    cursor = (
                        collection.find(
                            page_query,
                            DataService.PUBLIC_QUERY_EXPORT_PROJECTION,
                        )
                        .sort(sort_spec)
                        .limit(batch_size)
                    )
                    docs = await cursor.to_list(length=batch_size)
                    if not docs:
                        break

                    items_with_meta: list[
                        tuple[dict, int, Any, Optional[datetime]]
                    ] = []
                    for d in docs:
                        processed_count += 1
                        statistic_time = DataService._doc_get(
                            d, "collect_at"
                        ) or DataService._doc_get(d, "created_at")
                        if statistic_time:
                            min_time = (
                                statistic_time
                                if min_time is None
                                else min(min_time, statistic_time)
                            )
                            max_time = (
                                statistic_time
                                if max_time is None
                                else max(max_time, statistic_time)
                            )

                        for k, field in {
                            "acone": "urdf_acone",
                            "realman": "urdf_realman",
                            "galaxea": "urdf_galaxea",
                            "franka": "urdf_franka",
                            "x5a_parallel": "urdf_x5a_parallel",
                            "xarm6": "urdf_xarm6",
                        }.items():
                            if DataService._doc_get(d, field) == "PASS":
                                urdf_distribution[k] += 1

                        at = DataService._doc_get(d, "layout")
                        if at:
                            arm_distribution[at] = arm_distribution.get(at, 0) + 1
                        es = DataService._doc_get(d, "evaluate_status")
                        if es in evaluate_distribution:
                            evaluate_distribution[es] += 1

                        item = DataService._build_public_query_item(d)
                        items_with_meta.append(
                            (item, processed_count, d, statistic_time)
                        )

                    if params.vePFS and items_with_meta:
                        resolved_results = await DataService._resolve_public_query_vepfs_items_with_queue(
                            record_id=record_id,
                            tenant_id=tenant_id,
                            items_with_meta=items_with_meta,
                            default_source_bucket=default_source_bucket,
                            total_records=total_records,
                        )
                    else:
                        resolved_results = [
                            (True, item, None) for item, _, _, _ in items_with_meta
                        ]

                    for (original_item, _, _, _), (
                        ok,
                        resolved_item,
                        skipped_info,
                    ) in zip(items_with_meta, resolved_results):
                        if not ok:
                            skipped_count += 1
                            skipped_sessions.append(skipped_info)
                            logger.warning(
                                "query_public 跳过无法同步到 vePFS 的数据: "
                                f"session_path={skipped_info['session_path']} "
                                f"bucket={skipped_info['bucket']} "
                                f"reason={skipped_info['error']}"
                            )
                            continue

                        item = resolved_item or original_item
                        temp_file.write(
                            json.dumps(
                                {
                                    "record_type": "data_item",
                                    **item,
                                },
                                ensure_ascii=False,
                                default=str,
                            )
                            + "\n"
                        )
                        exported_count += 1
                        if exported_count >= next_progress_log_threshold:
                            logger.info(
                                "query_public 写入进度: "
                                f"object_key={object_key} exported_count={exported_count}/{total_records}"
                            )
                            await PublicQueryExportRecord.find_one(
                                PublicQueryExportRecord.id == record_id
                            ).update(
                                {
                                    "$set": {
                                        "status": "RUNNING",
                                        "message": "正在导出查询结果",
                                        "exported_count": exported_count,
                                        "total_records": total_records,
                                        "updated_at": datetime.now(timezone.utc),
                                    }
                                }
                            )
                            next_progress_log_threshold += 10000
                    last_doc = docs[-1]
                    last_sort_value = DataService._doc_get(last_doc, sort_field)
                    last_id = DataService._doc_id(last_doc)

                time_range = None
                if min_time and max_time:
                    time_range = [
                        min_time.isoformat(timespec="seconds"),
                        max_time.isoformat(timespec="seconds"),
                    ]
                temp_file.write(
                    json.dumps(
                        {
                            "record_type": "summary",
                            "total_records": total_records,
                            "exported_count": exported_count,
                            "skipped_count": skipped_count,
                            "skipped_sessions": skipped_sessions or None,
                            "evaluate_distribution": evaluate_distribution,
                            "urdf_distribution": urdf_distribution,
                            "arm_distribution": arm_distribution or None,
                            "time_range": time_range,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                    + "\n"
                )
                logger.info(
                    "query_public 临时文件写入完成: "
                    f"temp_path={temp_path} exported_count={exported_count} object_key={object_key}"
                )
            export_finished_at = datetime.now(timezone.utc)

            upload_started_at = datetime.now(timezone.utc)
            await PublicQueryExportRecord.find_one(
                PublicQueryExportRecord.id == record_id
            ).update(
                {
                    "$set": {
                        "status": "RUNNING",
                        "message": (
                            f"查询结果导出完成，正在上传文件（已跳过 {skipped_count} 条）"
                            if skipped_count > 0
                            else "查询结果导出完成，正在上传文件"
                        ),
                        "exported_count": exported_count,
                        "total_records": total_records,
                        "export_elapsed_seconds": (
                            (export_finished_at - started_at).total_seconds()
                            if export_finished_at
                            else None
                        ),
                        "updated_at": datetime.now(timezone.utc),
                    }
                }
            )
            logger.info(
                "query_public 开始上传TOS: "
                f"temp_path={temp_path} bucket={bucket} object_key={object_key}"
            )
            await asyncio.to_thread(
                upload_local_file_to_tos,
                temp_path,
                bucket,
                object_key,
                storage_config,
                "application/x-ndjson; charset=utf-8",
            )
            upload_finished_at = datetime.now(timezone.utc)
            export_elapsed = (
                (export_finished_at - started_at).total_seconds()
                if export_finished_at
                else None
            )
            upload_elapsed = (
                (upload_finished_at - upload_started_at).total_seconds()
                if upload_started_at and upload_finished_at
                else None
            )
            total_elapsed = (upload_finished_at - started_at).total_seconds()
            logger.info(
                "query_public 导出完成: "
                f"bucket={bucket} object_key={object_key} exported_count={exported_count} "
                f"export_elapsed_seconds={export_elapsed:.2f} "
                f"upload_elapsed_seconds={upload_elapsed:.2f} "
                f"total_elapsed_seconds={total_elapsed:.2f}"
            )
            await PublicQueryExportRecord.find_one(
                PublicQueryExportRecord.id == record_id
            ).update(
                {
                    "$set": {
                        "status": "SUCCESS",
                        "message": (
                            f"导出任务已完成，可下载结果文件（已跳过 {skipped_count} 条）"
                            if skipped_count > 0
                            else "导出任务已完成，可下载结果文件"
                        ),
                        "exported_count": exported_count,
                        "total_records": total_records,
                        "export_elapsed_seconds": export_elapsed,
                        "upload_elapsed_seconds": upload_elapsed,
                        "total_elapsed_seconds": total_elapsed,
                        "finished_at": upload_finished_at,
                        "updated_at": datetime.now(timezone.utc),
                    }
                }
            )
        except Exception as exc:
            export_elapsed = (
                (export_finished_at - started_at).total_seconds()
                if export_finished_at
                else None
            )
            upload_elapsed = (
                (datetime.now(timezone.utc) - upload_started_at).total_seconds()
                if upload_started_at
                else None
            )
            logger.error(
                "query_public 导出任务失败: "
                f"bucket={bucket} object_key={object_key} error={exc} "
                f"export_elapsed_seconds={f'{export_elapsed:.2f}' if export_elapsed is not None else 'N/A'} "
                f"upload_elapsed_seconds={f'{upload_elapsed:.2f}' if upload_elapsed is not None else 'N/A'} "
                f"total_elapsed_seconds={(datetime.now(timezone.utc) - started_at).total_seconds():.2f}"
            )
            await PublicQueryExportRecord.find_one(
                PublicQueryExportRecord.id == record_id
            ).update(
                {
                    "$set": {
                        "status": "FAILED",
                        "message": "导出任务执行失败",
                        "export_elapsed_seconds": export_elapsed,
                        "upload_elapsed_seconds": upload_elapsed,
                        "total_elapsed_seconds": (
                            datetime.now(timezone.utc) - started_at
                        ).total_seconds(),
                        "error": str(exc),
                        "finished_at": datetime.now(timezone.utc),
                        "updated_at": datetime.now(timezone.utc),
                    }
                }
            )
        finally:
            if temp_path:
                try:
                    await asyncio.to_thread(os.remove, temp_path)
                except Exception:
                    pass

    @staticmethod
    def _parse_datetime_from_path(session_path: str) -> tuple[Optional[datetime], str]:
        """
        从 session_path 中尽量解析采集时间，返回 UTC 时间和命中的原始片段。
        优先匹配:
        - multi_session_YYYYMMDD_HHMMSS
        - multi_sessions_YYYYMMDD_HHMMSS
        其次退化为:
        - <源桶前缀>/YYYYMMDD -> 当天 00:00:00（北京时间）转 UTC
        """
        if not session_path:
            return None, ""

        dt_match = re.search(
            r"multi_sessions?_(\d{8})_(\d{6})", session_path, re.IGNORECASE
        )
        if dt_match:
            raw_value = dt_match.group(0)
            try:
                local_dt_str = (
                    f"{dt_match.group(1)[:4]}-{dt_match.group(1)[4:6]}-{dt_match.group(1)[6:8]}"
                    f"T{dt_match.group(2)[:2]}:{dt_match.group(2)[2:4]}:{dt_match.group(2)[4:6]}"
                )
                dt = parse_datetime_to_utc(local_dt_str)
                return dt, raw_value
            except Exception:
                pass

        date_match = re.search(r"(?:^|/)(\d{8})(?:$|/)", session_path)
        if date_match:
            raw_value = date_match.group(0)
            try:
                local_date_str = f"{date_match.group(1)[:4]}-{date_match.group(1)[4:6]}-{date_match.group(1)[6:8]}"
                dt = parse_datetime_to_utc(local_date_str)
                return dt, raw_value
            except Exception:
                pass

        return None, ""

    @staticmethod
    def _normalize_session_path(
        session_path: str, source_bucket_prefix: Optional[str]
    ) -> str:
        normalized_path = (session_path or "").strip().lstrip("/")
        normalized_prefix = (source_bucket_prefix or "").strip().strip("/")
        if not normalized_prefix:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前组织默认上传配置缺少源桶前缀",
            )

        if normalized_path == normalized_prefix or normalized_path.startswith(
            normalized_prefix + "/"
        ):
            return normalized_path

        pattern = r"multi_sessions?_(\d{8})"
        match = re.search(pattern, session_path)
        if match:
            datestr = match.group(1)
            return f"{normalized_prefix}/{datestr}/{normalized_path}"

        logger.error("Date not found in the expected format.")
        return normalized_path

    @staticmethod
    async def _resolve_default_upload_config(tenant_id: Optional[PydanticObjectId]):
        if not tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id 不能为空，无法确定上传配置",
            )
        return await TOSConfigService.resolve_secret_config(tenant_id)

    @staticmethod
    def _get_upload_prefix_from_config(config) -> Optional[str]:
        if config.storage_type == TOSConfigService.STORAGE_TYPE_OSS:
            return getattr(config, "oss_src_bucket_prefix", None)
        return getattr(config, "tos_src_bucket_prefix", None)

    @staticmethod
    async def _resolve_tos_bucket(tenant_id: Optional[PydanticObjectId]) -> str:
        config = await DataService._resolve_default_upload_config(tenant_id)
        bucket = DataService._get_upload_bucket_from_config(config)
        if bucket:
            return bucket
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前组织默认上传配置缺少源桶",
        )

    @staticmethod
    async def create_data(data: DataCreate, email: str) -> DataRead:
        d = data.model_dump(exclude_none=True)
        d["user"] = email
        upload_config = await DataService._resolve_default_upload_config(
            d.get("tenant_id")
        )
        session_path = DataService._normalize_session_path(
            d["session_path"],
            DataService._get_upload_prefix_from_config(upload_config),
        )
        d["session_path"] = session_path
        if "collect_at" not in d:
            dt_utc, _ = DataService._parse_datetime_from_path(session_path)
            if dt_utc:
                d["collect_at"] = dt_utc

        t = await TaskService.get_task_ks(
            d["task_id"],
            [
                "project_id",
                "out_task_id",
                "scene_type",
                "task_type",
                "task_usage_type",
                "data_source",
                "instant_evaluation_enabled",
            ],
        )
        instant_evaluation_enabled = True
        if t:
            instant_evaluation_enabled = (
                t.get("instant_evaluation_enabled", True) is not False
            )
            d["project_id"] = t.get("project_id")
            d["out_task_id"] = t.get("out_task_id")
            d["scene_type"] = t.get("scene_type")
            d["task_type"] = t.get("task_type")
            d["task_usage_type"] = t.get("task_usage_type") or "PROD"
            d["data_source"] = t.get("data_source") or "data_factory"
        if instant_evaluation_enabled and "baseline0" not in d:
            d["baseline0"] = DataService.check_evaluate_status(d["arms"])
        d = await DataService._fill_computer_sn_from_workstation(d)
        if "tos_bucket" not in d:
            bucket = DataService._get_upload_bucket_from_config(upload_config)
            if not bucket:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="当前组织默认上传配置缺少源桶",
                )
            d["tos_bucket"] = bucket
        existing = await Data.find_one(
            Data.tenant_id == d["tenant_id"], Data.session_path == session_path
        )
        if existing:
            old_existing = existing.model_copy(deep=True)
            for key, value in d.items():
                setattr(existing, key, value)
            await existing.save()
            await DataService._sync_stats_for_data_change(old_existing, existing)
            logger.info(
                "create_data idempotent upsert merged into existing, "
                f"tenant_id={d['tenant_id']} session_path={session_path}"
            )
            return DataRead.model_validate(existing)
        datadoc = Data(**d)
        try:
            await datadoc.insert()
            await DataService._sync_stats_for_data_change(None, datadoc)
            return DataRead.model_validate(datadoc)
        except DuplicateKeyError:
            existing = await Data.find_one(
                Data.tenant_id == d["tenant_id"],
                Data.session_path == session_path,
                Data.status == "NORMAL",
            )
            if existing:
                old_existing = existing.model_copy(deep=True)
                for key, value in d.items():
                    setattr(existing, key, value)
                await existing.save()
                await DataService._sync_stats_for_data_change(old_existing, existing)
                logger.warning(
                    "create_data duplicate session_path detected, merged into existing, "
                    f"tenant_id={d['tenant_id']} session_path={session_path}"
                )
                return DataRead.model_validate(existing)
            raise

    @staticmethod
    async def insert_data(data: DataCreate) -> DataRead:
        d = data.model_dump(exclude_none=True)
        upload_config = await DataService._resolve_default_upload_config(
            d.get("tenant_id")
        )
        session_path = DataService._normalize_session_path(
            d.pop("session_path"),
            DataService._get_upload_prefix_from_config(upload_config),
        )
        # 补齐 task_id / out_task_id / project_id / scene_type / task_type / task_usage_type
        task = None
        if "task_id" not in d and d.get("out_task_id") and d.get("tenant_id"):
            task = await Task.find_one(
                Task.out_task_id == d["out_task_id"], Task.tenant_id == d["tenant_id"]
            )
            if task:
                d["task_id"] = task.id
                d["project_id"] = task.project_id
                d["scene_type"] = task.scene_type
                d["task_type"] = task.task_type
                d["task_usage_type"] = task.task_usage_type
                d["data_source"] = task.data_source or "data_factory"
        elif d.get("task_id"):
            task = await Task.get(d["task_id"])
            if task:
                if "project_id" not in d:
                    d["project_id"] = task.project_id
                if "out_task_id" not in d:
                    d["out_task_id"] = task.out_task_id
                if "scene_type" not in d:
                    d["scene_type"] = task.scene_type
                if "task_type" not in d:
                    d["task_type"] = task.task_type
                if "task_usage_type" not in d:
                    d["task_usage_type"] = task.task_usage_type
                if "data_source" not in d:
                    d["data_source"] = task.data_source or "data_factory"
        # 缺少 duration 时，使用任务 time_limit 作为兜底
        if "duration" not in d and task and task.time_limit is not None:
            d["duration"] = task.time_limit
        # 导入数据默认视为已上传
        if "upload_tos" not in d:
            d["upload_tos"] = True
        # 如果已有 sub_task_id 且缺少工位信息，补齐 workstation / computer_sn
        if (d.get("sub_task_id") is not None) and (
            "workstation" not in d or "computer_sn" not in d
        ):
            subtask = await SubTask.get(d["sub_task_id"])
            if subtask:
                if "workstation" not in d:
                    d["workstation"] = subtask.workstation
                if "computer_sn" not in d:
                    d["computer_sn"] = subtask.computer_sn
        d = await DataService._fill_computer_sn_from_workstation(d)
        # 缺少 collect_at 时，尽量从路径推断采集时间
        if "collect_at" not in d:
            dt_utc, _ = DataService._parse_datetime_from_path(session_path)
            if dt_utc:
                d["collect_at"] = dt_utc
        if "tos_bucket" not in d:
            bucket = DataService._get_upload_bucket_from_config(upload_config)
            if not bucket:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="当前组织默认上传配置缺少源桶",
                )
            d["tos_bucket"] = bucket
        existing = await Data.find_one(
            Data.tenant_id == d["tenant_id"], Data.session_path == session_path
        )
        if existing:
            old_existing = existing.model_copy(deep=True)
            for key, value in d.items():
                setattr(existing, key, value)
            await existing.save()
            await DataService._sync_stats_for_data_change(old_existing, existing)
            return DataRead.model_validate(existing)
        else:
            d["session_path"] = session_path
            datadoc = Data(**d)
            try:
                await datadoc.insert()
                await DataService._sync_stats_for_data_change(None, datadoc)
                return DataRead.model_validate(datadoc)
            except DuplicateKeyError:
                existing = await Data.find_one(
                    Data.tenant_id == d["tenant_id"],
                    Data.session_path == session_path,
                    Data.status == "NORMAL",
                )
                if not existing:
                    raise
                old_existing = existing.model_copy(deep=True)
                for key, value in d.items():
                    setattr(existing, key, value)
                await existing.save()
                await DataService._sync_stats_for_data_change(old_existing, existing)
                logger.warning(
                    "insert_data duplicate session_path detected, "
                    f"tenant_id={d['tenant_id']} merged into existing: {session_path}"
                )
                return DataRead.model_validate(existing)

    @staticmethod
    async def create_direct_data(data: DataDirectCreate) -> DataRead:
        d = data.model_dump(exclude_none=True)
        d["is_lumos"] = True
        datadoc = Data(**d)
        try:
            await datadoc.insert()
            await DataService._sync_stats_for_data_change(None, datadoc)
            return DataRead.model_validate(datadoc)
        except DuplicateKeyError:
            existing = await Data.find_one(
                Data.tenant_id == d["tenant_id"],
                Data.session_path == d["session_path"],
                Data.status == "NORMAL",
            )
            if existing:
                logger.warning(
                    f"create_direct_data duplicate session_path detected, "
                    f"tenant_id={d['tenant_id']} session_path={d['session_path']}"
                )
                return DataRead.model_validate(existing)
            raise

    @staticmethod
    async def recompute_task_stats(
        tenant_id: PydanticObjectId, include_subtask: bool = False
    ) -> Dict[str, int]:
        result = await TaskStatsService.recompute_tenant_stats(tenant_id)
        logger.info(
            "任务/排期统计已重算: tenant_id={} result={}",
            tenant_id,
            result,
        )
        return result

    @staticmethod
    async def update_data(d: DataUpdate) -> DataRead:
        update_data = d.model_dump(exclude_unset=True)
        update_data["is_lumos"] = True
        update_data["updated_at"] = datetime.utcnow()
        existing = await Data.find_one({"session_path": d.session_path})
        if existing:
            old_existing = existing.model_copy(deep=True)
            await existing.set(update_data)
            refreshed = await Data.get(existing.id)
            await DataService._sync_stats_for_data_change(old_existing, refreshed)
            return DataRead.model_validate(refreshed)
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )

    @staticmethod
    def _get_upload_bucket_from_config(config) -> Optional[str]:
        if config.storage_type == TOSConfigService.STORAGE_TYPE_OSS:
            return config.oss_src_bucket
        return config.tos_src_bucket

    @staticmethod
    def _is_lumos_upload_config(config_name: Optional[str]) -> bool:
        return "鹿明" in (config_name or "")

    @staticmethod
    async def _resolve_upload_result_config(
        tenant_id: PydanticObjectId,
        config_id: Optional[PydanticObjectId],
        config_name: Optional[str],
    ):
        async def mark_effective_default(config):
            active_configs = await TOSConfigService._list_active_configs(tenant_id)
            default_config = TOSConfigService._select_default_config(active_configs)
            if default_config and config.config_id == default_config.id:
                config.is_default = True
            return config

        if config_id:
            configs = await TOSConfigService.get_active_configs_by_ids(
                tenant_id, [config_id]
            )
            if not configs:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="上传配置不存在或不属于当前组织",
                )
            return await mark_effective_default(configs[0])
        normalized_name = (config_name or "").strip()
        if normalized_name:
            config_doc = await TOSConfig.find_one(
                {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "name": normalized_name,
                }
            )
            if not config_doc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"上传配置不存在: {normalized_name}",
                )
            return await mark_effective_default(
                TOSConfigService._to_secret_model(config_doc)
            )
        return await TOSConfigService.resolve_secret_config(tenant_id)

    @staticmethod
    def _upload_result_key(result: Dict[str, Any]) -> str:
        config_id = result.get("config_id")
        if config_id:
            return f"id:{config_id}"
        if result.get("is_default"):
            return "default"
        return (
            f"name:{result.get('storage_type') or ''}:{result.get('config_name') or ''}"
        )

    @staticmethod
    def _normalize_upload_result_item(item) -> Dict[str, Any]:
        if isinstance(item, DataUploadResult):
            return item.model_dump(exclude_none=True)
        if isinstance(item, dict):
            return {key: value for key, value in item.items() if value is not None}
        return {}

    @staticmethod
    async def update_upload_result(d: DataUploadResultUpdate) -> DataRead:
        query: Dict[str, Any] = {"session_path": d.session_path}
        if d.tenant_id:
            query["tenant_id"] = d.tenant_id
        existing = await Data.find_one(query)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )

        config = await DataService._resolve_upload_result_config(
            tenant_id=existing.tenant_id,
            config_id=d.config_id,
            config_name=d.config_name,
        )
        upload_payload = d.model_dump(
            exclude_unset=True,
            exclude={"session_path", "tenant_id"},
        )
        upload_payload.update(
            {
                "config_id": config.config_id,
                "config_name": config.config_name
                or TOSConfigService.DEFAULT_CONFIG_NAME,
                "is_default": bool(config.is_default),
                "storage_type": config.storage_type,
                "updated_at": datetime.now(timezone.utc),
            }
        )
        if not upload_payload.get("tos_bucket"):
            upload_payload["tos_bucket"] = DataService._get_upload_bucket_from_config(
                config
            )
        is_lumos_config = DataService._is_lumos_upload_config(
            upload_payload.get("config_name")
        )

        current_results = [
            DataService._normalize_upload_result_item(item)
            for item in (getattr(existing, "upload_results", None) or [])
        ]
        new_key = DataService._upload_result_key(upload_payload)
        merged_results: List[Dict[str, Any]] = []
        replaced = False
        for item in current_results:
            if DataService._upload_result_key(item) == new_key:
                merged = {**item, **upload_payload}
                merged_results.append(merged)
                replaced = True
            else:
                merged_results.append(item)
        if not replaced:
            merged_results.append(upload_payload)

        update_data: Dict[str, Any] = {
            "upload_results": [
                DataUploadResult(**item).model_dump() for item in merged_results
            ],
            "updated_at": datetime.utcnow(),
        }
        if is_lumos_config:
            update_data["is_lumos"] = True
        should_sync_legacy_upload_fields = bool(config.is_default) or (
            upload_payload.get("upload_tos") is True
            and getattr(existing, "upload_tos", None) is not True
        )
        if should_sync_legacy_upload_fields:
            for key in [
                "tos_bucket",
                "upload_tos",
                "upload_size_bytes",
                "upload_started_at",
                "upload_finished_at",
                "upload_duration_seconds",
                "upload_faild_reason",
            ]:
                if key in upload_payload:
                    update_data[key] = upload_payload[key]

        old_existing = existing.model_copy(deep=True)
        await existing.set(update_data)
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        return DataRead.model_validate(refreshed)

    @staticmethod
    async def delete_data(
        data_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId] = None,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> bool:
        query: Dict[str, Any] = {"_id": data_id, "status": {"$ne": "DELETE"}}
        if tenant_id:
            query["tenant_id"] = tenant_id
        existing = await Data.find_one(
            DataService._merge_scope_filter(query, scope_filter)
        )
        if not existing:
            return False

        old_existing = existing.model_copy(deep=True)
        await existing.set({"status": "DELETE", "updated_at": datetime.utcnow()})
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        return True

    @staticmethod
    async def update_evaluate_data(d: DataEvaluateUpdate) -> DataRead:
        update_data = d.model_dump(exclude_unset=True)
        update_data = DataService._drop_empty_string_fields(
            update_data,
            [
                "baseline0",
                "baseline0_version",
                "baseline1",
                "baseline1_version",
                "baseline1_bad_reason",
                "urdf_acone",
                "urdf_acone_reason",
                "urdf_realman",
                "urdf_realman_reason",
                "urdf_galaxea",
                "urdf_galaxea_reason",
                "urdf_franka",
                "urdf_franka_reason",
                "urdf_x5a_parallel",
                "urdf_x5a_parallel_reason",
                "urdf_xarm6",
                "urdf_xarm6_reason",
                "layout",
                "merged_status",
                "failure_reason",
                "failure_base_codes",
            ],
        )
        update_data["updated_at"] = datetime.utcnow()
        if "baseline1_bad_reason" in update_data:
            update_data["baseline1_bad_reasons"] = DataService._split_bad_reasons(
                update_data.get("baseline1_bad_reason")
            )
        if "failure_reason" in update_data:
            update_data["baseline0_bad_reason_detail"] = update_data.pop(
                "failure_reason", None
            )
        if "failure_base_codes" in update_data:
            update_data["baseline0_bad_reasons"] = DataService._split_pipe_bad_reasons(
                update_data.pop("failure_base_codes", None)
            )
        update_data["offline_evaluated_at"] = datetime.now(timezone.utc)
        update_data["offline_dispatch_status"] = "DONE"
        update_data["offline_dispatch_machine_id"] = None
        update_data["offline_dispatch_claimed_at"] = None
        update_data["offline_dispatch_lease_expire_at"] = None
        existing = await Data.find_one({"session_path": d.session_path})
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )

        old_existing = existing.model_copy(deep=True)
        await existing.set(update_data)
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        return DataRead.model_validate(refreshed)

    @staticmethod
    def _build_offline_dispatch_available_query(now: datetime) -> Dict[str, Any]:
        return {
            "status": {"$ne": "DELETE"},
            "is_lumos": True,
            "upload_tos": True,
            "$and": [
                {
                    "$or": [
                        {"offline_dispatch_retry_count": {"$exists": False}},
                        {
                            "offline_dispatch_retry_count": {
                                "$lt": DataService.OFFLINE_EVALUATE_DISPATCH_MAX_RETRY_COUNT
                            }
                        },
                    ]
                },
                {
                    "$or": [
                        {"offline_dispatch_status": {"$exists": False}},
                        {"offline_dispatch_status": None},
                        {"offline_dispatch_status": "PENDING"},
                        {
                            "$and": [
                                {"offline_dispatch_status": "CLAIMED"},
                                {"offline_dispatch_lease_expire_at": {"$lte": now}},
                            ]
                        },
                    ]
                },
            ],
            "$or": [
                {"baseline1": {"$exists": False}},
                {"baseline1": None},
                {"baseline1": ""},
            ],
        }

    @staticmethod
    def _build_offline_dispatch_instant_enabled_task_stages() -> list[Dict[str, Any]]:
        return [
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "_dispatch_task",
                }
            },
            {"$unwind": "$_dispatch_task"},
            {"$match": {"_dispatch_task.instant_evaluation_enabled": {"$ne": False}}},
        ]

    @staticmethod
    async def pull_evaluate_dispatch_data(
        machine_id: str, limit: int = OFFLINE_EVALUATE_DISPATCH_MAX_LIMIT
    ) -> Dict[str, Any]:
        machine_id = (machine_id or "").strip()
        if not machine_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="machine_id不能为空"
            )

        target_limit = max(
            1, min(limit, DataService.OFFLINE_EVALUATE_DISPATCH_MAX_LIMIT)
        )
        claimed_docs: list[Data] = []
        lease_expire_at: Optional[datetime] = None

        logger.info(
            "evaluate_dispatch_pull 收到请求: "
            f"machine_id={machine_id} requested_limit={target_limit}"
        )

        for _ in range(5):
            if claimed_docs:
                break

            now = datetime.now(timezone.utc)
            lease_expire_at = now + timedelta(
                hours=DataService.OFFLINE_EVALUATE_DISPATCH_LEASE_HOURS
            )
            available_query = DataService._build_offline_dispatch_available_query(now)
            earliest_task_docs = await Data.aggregate(
                [
                    {"$match": available_query},
                    *DataService._build_offline_dispatch_instant_enabled_task_stages(),
                    {
                        "$addFields": {
                            "sort_time": {"$ifNull": ["$collect_at", "$created_at"]}
                        }
                    },
                    {"$sort": {"sort_time": 1, "created_at": 1}},
                    {
                        "$group": {
                            "_id": "$task_id",
                            "task_id": {"$first": "$task_id"},
                            "out_task_id": {"$first": "$out_task_id"},
                            "sort_time": {"$first": "$sort_time"},
                            "created_at": {"$first": "$created_at"},
                        }
                    },
                    {"$sort": {"sort_time": 1, "created_at": 1}},
                    {"$limit": 10},
                    {"$project": {"task_id": 1, "out_task_id": 1, "sort_time": 1}},
                ]
            ).to_list()
            if not earliest_task_docs:
                break
            selected_any_task = False
            for selected_task in earliest_task_docs:
                selected_task_id = selected_task.get("task_id")
                selected_out_task_id = selected_task.get("out_task_id")
                if not selected_task_id:
                    logger.warning(
                        "evaluate_dispatch_pull 找到待评估数据但缺少 task_id，已跳过 | "
                        f"machine_id={machine_id}"
                    )
                    continue
                selected_any_task = True

                candidate_docs = await Data.aggregate(
                    [
                        {
                            "$match": {
                                **available_query,
                                "task_id": selected_task_id,
                            }
                        },
                        *DataService._build_offline_dispatch_instant_enabled_task_stages(),
                        {
                            "$addFields": {
                                "sort_time": {"$ifNull": ["$collect_at", "$created_at"]}
                            }
                        },
                        {"$sort": {"sort_time": 1, "created_at": 1}},
                        {"$limit": target_limit},
                        {"$project": {"_id": 1}},
                    ]
                ).to_list()
                candidate_ids = [
                    item["_id"] for item in candidate_docs if item.get("_id")
                ]
                if not candidate_ids:
                    continue
                claim_filter = {
                    "_id": {"$in": candidate_ids},
                    **DataService._build_offline_dispatch_available_query(now),
                }
                await Data.find(claim_filter).update_many(
                    {
                        "$set": {
                            "offline_dispatch_status": "CLAIMED",
                            "offline_dispatch_machine_id": machine_id,
                            "offline_dispatch_claimed_at": now,
                            "offline_dispatch_lease_expire_at": lease_expire_at,
                            "updated_at": datetime.utcnow(),
                        },
                        "$inc": {"offline_dispatch_retry_count": 1},
                    }
                )

                claimed_batch = (
                    await Data.find(
                        {
                            "_id": {"$in": candidate_ids},
                            "offline_dispatch_machine_id": machine_id,
                            "offline_dispatch_status": "CLAIMED",
                        }
                    )
                    .sort([("collect_at", 1), ("created_at", 1)])
                    .to_list()
                )
                if claimed_batch:
                    claimed_docs.extend(claimed_batch)
                    logger.info(
                        "evaluate_dispatch_pull 本次选择单任务分发: "
                        f"machine_id={machine_id} task_id={selected_task_id} "
                        f"out_task_id={selected_out_task_id or '-'} "
                        f"requested_limit={target_limit} claimed_count={len(claimed_batch)}"
                    )
                    break
                logger.info(
                    "evaluate_dispatch_pull 当前任务未成功领取，继续尝试下一个任务: "
                    f"machine_id={machine_id} task_id={selected_task_id} "
                    f"out_task_id={selected_out_task_id or '-'}"
                )

            if selected_any_task and not claimed_docs:
                logger.info(
                    "evaluate_dispatch_pull 本轮候选任务均未成功领取: "
                    f"machine_id={machine_id} candidate_task_count={len(earliest_task_docs)}"
                )

        task_ids = {
            item.task_id for item in claimed_docs if getattr(item, "task_id", None)
        }
        task_device_type_map: Dict[PydanticObjectId, Optional[str]] = {}
        if task_ids:
            task_docs = await Task.find({"_id": {"$in": list(task_ids)}}).to_list()
            task_device_type_map = {
                task.id: getattr(task, "device_type", None) for task in task_docs
            }

        items = []
        for item in claimed_docs:
            task_id = getattr(item, "task_id", None)
            items.append(
                {
                    "id": item.id,
                    "session_path": item.session_path,
                    "tos_bucket": getattr(item, "tos_bucket", None),
                    "device_type": task_device_type_map.get(task_id),
                    "created_at": item.created_at,
                    "collect_at": getattr(item, "collect_at", None),
                }
            )
        returned_session_dates = sorted(
            {
                session_date
                for session_date in (
                    DataService._extract_session_path_date(item.session_path)
                    for item in claimed_docs
                )
                if session_date
            }
        )
        returned_out_task_ids = sorted(
            {
                str(item.out_task_id)
                for item in claimed_docs
                if getattr(item, "out_task_id", None)
            }
        )
        logger.info(
            "evaluate_dispatch_pull 领取完成: "
            f"machine_id={machine_id} count={len(items)} "
            f"session_dates={returned_session_dates or ['-']} "
            f"out_task_count={len(returned_out_task_ids)} "
            f"out_task_ids_sample={returned_out_task_ids[:10]} "
            f"lease_expire_at={lease_expire_at.isoformat() if lease_expire_at else '-'}"
        )
        return {
            "items": items,
            "count": len(items),
            "lease_expire_at": lease_expire_at if items else None,
        }

    @staticmethod
    def _build_pipeline_dispatch_available_query(now: datetime) -> Dict[str, Any]:
        return {
            "status": {"$ne": "DELETE"},
            "evaluate_status": "PASS",
            "pipeline_stage": "unlabeled",
            "$and": [
                {
                    "$or": [
                        {"pipeline_retry_count": {"$exists": False}},
                        {
                            "pipeline_retry_count": {
                                "$lt": DataService.PIPELINE_DISPATCH_MAX_RETRY_COUNT
                            }
                        },
                    ]
                },
                {
                    "$or": [
                        {"pipeline_dispatch_status": {"$exists": False}},
                        {"pipeline_dispatch_status": None},
                        {"pipeline_dispatch_status": "PENDING"},
                        {
                            "$and": [
                                {"pipeline_dispatch_status": "CLAIMED"},
                                {"pipeline_dispatch_lease_expire_at": {"$lte": now}},
                            ]
                        },
                    ]
                },
            ],
        }

    @staticmethod
    def _build_pipeline_dispatch_task_gt_stages() -> list[Dict[str, Any]]:
        return [
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "_pipeline_task",
                }
            },
            {"$unwind": "$_pipeline_task"},
            {
                "$match": {
                    "_pipeline_task.status": {"$ne": "DELETE"},
                    "_pipeline_task.gt_id": {"$exists": True, "$ne": None},
                }
            },
        ]

    @staticmethod
    async def _mark_pipeline_dispatch_expired_dead_letters(now: datetime) -> None:
        await Data.get_motor_collection().update_many(
            {
                "status": {"$ne": "DELETE"},
                "pipeline_stage": "unlabeled",
                "pipeline_dispatch_status": "CLAIMED",
                "pipeline_dispatch_lease_expire_at": {"$lte": now},
                "pipeline_retry_count": {
                    "$gte": DataService.PIPELINE_DISPATCH_MAX_RETRY_COUNT
                },
            },
            {
                "$set": {
                    "pipeline_stage": "dead_letter",
                    "pipeline_verdict": "na",
                    "pipeline_error_reason": "Pipeline批跑领取超限且租约过期",
                    "pipeline_dispatch_status": "DONE",
                    "pipeline_dispatch_machine_id": None,
                    "pipeline_dispatch_claimed_at": None,
                    "pipeline_dispatch_lease_expire_at": None,
                    "pipeline_updated_at": now,
                }
            },
        )

    @staticmethod
    async def pull_pipeline_dispatch_data(
        machine_id: str, limit: int = PIPELINE_DISPATCH_MAX_LIMIT
    ) -> Dict[str, Any]:
        machine_id = (machine_id or "").strip()
        if not machine_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="machine_id不能为空"
            )

        target_limit = max(1, min(limit, DataService.PIPELINE_DISPATCH_MAX_LIMIT))
        claimed_docs: list[Data] = []
        selected_task: Optional[Task] = None
        selected_gt: Optional[TaskGT] = None
        lease_expire_at: Optional[datetime] = None

        logger.info(
            "pipeline_dispatch_pull 收到请求: "
            f"machine_id={machine_id} requested_limit={target_limit}"
        )

        for _ in range(5):
            if claimed_docs:
                break

            now = datetime.now(timezone.utc)
            await DataService._mark_pipeline_dispatch_expired_dead_letters(now)
            lease_expire_at = now + timedelta(
                hours=DataService.PIPELINE_DISPATCH_LEASE_HOURS
            )
            available_query = DataService._build_pipeline_dispatch_available_query(now)
            candidate_tasks = await Data.aggregate(
                [
                    {"$match": available_query},
                    *DataService._build_pipeline_dispatch_task_gt_stages(),
                    {
                        "$addFields": {
                            "sort_time": {"$ifNull": ["$collect_at", "$created_at"]}
                        }
                    },
                    {"$sort": {"sort_time": 1, "created_at": 1}},
                    {
                        "$group": {
                            "_id": "$task_id",
                            "task_id": {"$first": "$task_id"},
                            "out_task_id": {"$first": "$out_task_id"},
                            "gt_id": {"$first": "$_pipeline_task.gt_id"},
                            "sort_time": {"$first": "$sort_time"},
                            "created_at": {"$first": "$created_at"},
                        }
                    },
                    {"$sort": {"sort_time": 1, "created_at": 1}},
                    {"$limit": 10},
                ]
            ).to_list()
            if not candidate_tasks:
                break

            for candidate_task in candidate_tasks:
                selected_task_id = candidate_task.get("task_id")
                selected_gt_id = candidate_task.get("gt_id")
                if not selected_task_id or not selected_gt_id:
                    continue

                task = await Task.find_one(
                    Task.id == selected_task_id,
                    Task.status != "DELETE",
                    Task.gt_id == selected_gt_id,
                )
                gt = await TaskGT.find_one(
                    TaskGT.id == selected_gt_id,
                    TaskGT.task_id == selected_task_id,
                )
                if not task or not gt:
                    continue

                candidate_docs = await Data.aggregate(
                    [
                        {
                            "$match": {
                                **available_query,
                                "task_id": selected_task_id,
                            }
                        },
                        {
                            "$addFields": {
                                "sort_time": {"$ifNull": ["$collect_at", "$created_at"]}
                            }
                        },
                        {"$sort": {"sort_time": 1, "created_at": 1}},
                        {"$limit": target_limit},
                        {"$project": {"_id": 1}},
                    ]
                ).to_list()
                candidate_ids = [
                    item["_id"] for item in candidate_docs if item.get("_id")
                ]
                if not candidate_ids:
                    continue

                claim_filter = {
                    "_id": {"$in": candidate_ids},
                    **DataService._build_pipeline_dispatch_available_query(now),
                    "task_id": selected_task_id,
                }
                await Data.find(claim_filter).update_many(
                    {
                        "$set": {
                            "pipeline_dispatch_status": "CLAIMED",
                            "pipeline_dispatch_machine_id": machine_id,
                            "pipeline_dispatch_claimed_at": now,
                            "pipeline_dispatch_lease_expire_at": lease_expire_at,
                            "pipeline_updated_at": now,
                        },
                        "$inc": {"pipeline_retry_count": 1},
                    }
                )

                claimed_batch = (
                    await Data.find(
                        {
                            "_id": {"$in": candidate_ids},
                            "pipeline_dispatch_machine_id": machine_id,
                            "pipeline_dispatch_status": "CLAIMED",
                            "task_id": selected_task_id,
                        }
                    )
                    .sort([("collect_at", 1), ("created_at", 1)])
                    .to_list()
                )
                if claimed_batch:
                    claimed_docs.extend(claimed_batch)
                    selected_task = task
                    selected_gt = gt
                    logger.info(
                        "pipeline_dispatch_pull 本次选择单任务分发: "
                        f"machine_id={machine_id} task_id={selected_task_id} "
                        f"out_task_id={getattr(task, 'out_task_id', None) or '-'} "
                        f"gt_id={selected_gt_id} claimed_count={len(claimed_batch)}"
                    )
                    break

        items = [
            {
                "id": item.id,
                "session_path": item.session_path,
                "tos_bucket": getattr(item, "tos_bucket", None),
                "created_at": item.created_at,
                "collect_at": getattr(item, "collect_at", None),
            }
            for item in claimed_docs
        ]
        return {
            "items": items,
            "count": len(items),
            "task_id": selected_task.id if selected_task else None,
            "out_task_id": getattr(selected_task, "out_task_id", None),
            "gt_id": selected_gt.id if selected_gt else None,
            "gt_label_segments": selected_gt.label_segments if selected_gt else [],
            "lease_expire_at": lease_expire_at if items else None,
        }

    @staticmethod
    async def update_pipeline_result(data) -> DataRead:
        machine_id = (data.machine_id or "").strip()
        if not machine_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="machine_id不能为空"
            )
        if not data.data_id and not data.session_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="data_id和session_path至少需要一个",
            )

        query: Dict[str, Any] = {"_id": data.data_id} if data.data_id else {}
        if not data.data_id and data.session_path:
            query = {"session_path": data.session_path}
        existing = await Data.find_one(query)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        if existing.pipeline_dispatch_status != "CLAIMED":
            raise HTTPException(status_code=400, detail="数据未处于Pipeline领取状态")
        if existing.pipeline_dispatch_machine_id != machine_id:
            raise HTTPException(status_code=403, detail="数据不属于当前批跑机器")

        task = None
        if existing.task_id:
            task = await Task.find_one(Task.id == existing.task_id)
        now = datetime.now(timezone.utc)
        base_update = {
            "pipeline_job_id": data.job_id,
            "pipeline_confidence_score": data.confidence_score,
            "pipeline_dispatch_machine_id": None,
            "pipeline_dispatch_claimed_at": None,
            "pipeline_dispatch_lease_expire_at": None,
            "pipeline_updated_at": now,
        }

        if data.success:
            update_data = {
                **base_update,
                "pipeline_stage": "auto",
                "pipeline_verdict": "unverified",
                "pipeline_gt_id": task.gt_id if task else None,
                "pipeline_label_segments": data.label_segments,
                "pipeline_error_reason": None,
                "pipeline_dispatch_status": "DONE",
            }
        else:
            retry_count = existing.pipeline_retry_count or 0
            is_dead_letter = (
                retry_count >= DataService.PIPELINE_DISPATCH_MAX_RETRY_COUNT
            )
            update_data = {
                **base_update,
                "pipeline_stage": "dead_letter" if is_dead_letter else "unlabeled",
                "pipeline_verdict": "na",
                "pipeline_gt_id": None,
                "pipeline_label_segments": [],
                "pipeline_error_reason": data.error_reason,
                "pipeline_dispatch_status": "DONE" if is_dead_letter else "PENDING",
            }

        old_existing = existing.model_copy(deep=True)
        await existing.set(update_data)
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        return DataRead.model_validate(refreshed)

    @staticmethod
    async def query_public_data(
        tenant_id: Optional[PydanticObjectId],
        params: DataQueryRequest,
        background_tasks: BackgroundTasks,
    ) -> DataQueryExportTaskAcceptedResponse:
        tos_config = await TOSConfigService.resolve_public_query_secret_config(
            tenant_id
        )
        export_target = build_public_query_export_target(tos_config)
        record = PublicQueryExportRecord(
            tenant_id=tenant_id,
            query_params=params.model_dump(exclude_none=True),
            status="PENDING",
            bucket=export_target.bucket,
            object_key=export_target.object_key,
            tos_uri=export_target.tos_uri,
            download_url=export_target.download_url,
            file_format=export_target.file_format,
            message="导出任务已受理，等待后台执行",
        )
        await record.insert()
        export_target.record_id = str(record.id)
        background_tasks.add_task(
            DataService._run_public_query_export_job,
            record.id,
            tenant_id,
            params,
            export_target.bucket,
            export_target.object_key,
        )
        return export_target

    @staticmethod
    async def get_data(
        data_id: PydanticObjectId,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> DataRead:
        d = await Data.find_one(
            DataService._merge_scope_filter({"_id": data_id}, scope_filter)
        )
        if not d:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        try:
            project_future = Project.get(d.project_id)
            task_future = Task.get(d.task_id)
            user_future = User.find_one({"email": d.user})
            task_doc, user_doc, project_doc = await asyncio.gather(
                task_future, user_future, project_future, return_exceptions=True
            )
            if isinstance(task_doc, Exception):
                logger.warning(f"Error fetching task {d.task_id}: {task_doc}")
                task_name = None
            else:
                task_name = getattr(task_doc, "name", None)
            if isinstance(user_doc, Exception):
                logger.warning(f"Error fetching user {d.user}: {user_doc}")
                user_name = None
            else:
                user_name = getattr(user_doc, "nickname", None)
            if isinstance(project_doc, Exception):
                logger.warning(f"Error fetching user {d.project_id}: {project_doc}")
                project_name = None
            else:
                project_name = getattr(project_doc, "name", None)
        except Exception as e:
            logger.warning(f"Error during concurrent fetch for task/user: {e}")
            task_name = None
            user_name = None
            project_name = None

        return DataRead(
            **d.model_dump(),
            task_name=task_name,
            user_name=user_name,
            project_name=project_name,
        )

    @staticmethod
    async def list_data(
        size: int = 20,
        current: int = 1,
        task_id: PydanticObjectId = None,
        sub_task_id: PydanticObjectId = None,
        project_id: PydanticObjectId = None,
        start_date: date = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        email: str = None,
        workstation: Optional[str] = None,
        scene_type: Optional[str] = None,
        task_type: Optional[str] = None,
        task_usage_type: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        out_task_id: Optional[str] = None,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> PaginationModel[DataRead]:
        filter_dict: dict = {"status": "NORMAL"}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if out_task_id:
            filter_dict["out_task_id"] = out_task_id
        if task_id:
            filter_dict["task_id"] = task_id
        if sub_task_id:
            filter_dict["sub_task_id"] = sub_task_id
        if project_id:
            filter_dict["project_id"] = project_id
        if workstation:
            filter_dict["workstation"] = workstation
        if scene_type:
            filter_dict["scene_type"] = scene_type
        if task_type:
            filter_dict["task_type"] = task_type
        if task_usage_type:
            filter_dict["task_usage_type"] = task_usage_type
        if start_time or end_time:
            start_at = DataService._parse_list_data_time_bound(start_time, "start_time")
            end_at = DataService._parse_list_data_time_bound(
                end_time, "end_time", is_end=True
            )
            if start_at and end_at and start_at > end_at:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="start_time 不能晚于 end_time",
                )
            collect_at_filter: Dict[str, Any] = {}
            if start_at:
                collect_at_filter["$gte"] = start_at
            if end_at:
                collect_at_filter["$lt"] = end_at
            filter_dict["collect_at"] = collect_at_filter
        elif start_date:
            start_of_day, next_day_start = date_to_utc_range(start_date)
            filter_dict["collect_at"] = {"$gte": start_of_day, "$lt": next_day_start}
        if email:
            filter_dict["user"] = email
        filter_dict = DataService._merge_scope_filter(filter_dict, scope_filter)

        try:
            collection = Data.get_motor_collection()
            skip_count = size * (current - 1)
            started_at = time.perf_counter()

            async def count_total() -> tuple[int, float]:
                count_started_at = time.perf_counter()
                count = await collection.count_documents(filter_dict)
                return count, time.perf_counter() - count_started_at

            async def fetch_page() -> tuple[list[dict], float]:
                find_started_at = time.perf_counter()
                cursor = (
                    collection.find(filter_dict, DataService.LIST_DATA_PROJECTION)
                    .sort(DataService.LIST_DATA_SORT)
                    .skip(skip_count)
                    .limit(size)
                )
                if filter_dict.get("status") == "NORMAL" and filter_dict.get(
                    "tenant_id"
                ):
                    cursor = cursor.hint(DataService.LIST_DATA_INDEX_NAME)
                docs = await cursor.to_list(length=size)
                return docs, time.perf_counter() - find_started_at

            try:
                (
                    (total, count_elapsed),
                    (paginated_docs, find_elapsed),
                ) = await asyncio.gather(
                    count_total(),
                    fetch_page(),
                )
            except Exception as exc:
                if not DataService._is_missing_hint_index_error(exc):
                    raise
                logger.warning(
                    "data list index hint unavailable, fallback without hint: {}",
                    exc,
                )

                async def fetch_page_without_hint() -> tuple[list[dict], float]:
                    find_started_at = time.perf_counter()
                    cursor = (
                        collection.find(filter_dict, DataService.LIST_DATA_PROJECTION)
                        .sort(DataService.LIST_DATA_SORT)
                        .skip(skip_count)
                        .limit(size)
                    )
                    docs = await cursor.to_list(length=size)
                    return docs, time.perf_counter() - find_started_at

                (
                    (total, count_elapsed),
                    (paginated_docs, find_elapsed),
                ) = await asyncio.gather(
                    count_total(),
                    fetch_page_without_hint(),
                )
            total_elapsed = time.perf_counter() - started_at
            if total_elapsed >= 1:
                logger.info(
                    "data list query slow: current={} size={} total={} "
                    "count_elapsed={:.3f}s find_elapsed={:.3f}s total_elapsed={:.3f}s "
                    "filter_keys={}",
                    current,
                    size,
                    total,
                    count_elapsed,
                    find_elapsed,
                    total_elapsed,
                    sorted(filter_dict.keys()),
                )
            for doc in paginated_docs:
                doc["id"] = doc.pop("_id")
            items: List[DataRead] = [
                DataRead.model_validate(doc) for doc in paginated_docs
            ]
            return PaginationModel(total=total, current=current, size=size, items=items)
        except Exception:
            import traceback

            logger.error(traceback.format_exc())

    @staticmethod
    async def list_data_detail(
        size: int = 20,
        current: int = 1,
        task_id: PydanticObjectId = None,
        sub_task_id: PydanticObjectId = None,
        project_id: PydanticObjectId = None,
        start_date: date = None,
        email: str = None,
        scene_type: Optional[str] = None,
        task_type: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        out_task_id: Optional[str] = None,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> PaginationModel[DataRead]:
        filter_dict: dict = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if out_task_id:
            filter_dict["out_task_id"] = out_task_id
        if task_id:
            filter_dict["task_id"] = task_id
        if sub_task_id:
            filter_dict["sub_task_id"] = sub_task_id
        if project_id:
            filter_dict["project_id"] = project_id
        if scene_type:
            filter_dict["scene_type"] = scene_type
        if task_type:
            filter_dict["task_type"] = task_type
        if start_date:
            start_of_day, next_day_start = date_to_utc_range(start_date)
            filter_dict["$or"] = [
                {"collect_at": {"$gte": start_of_day, "$lt": next_day_start}},
                {
                    "$and": [
                        {
                            "$or": [
                                {"collect_at": {"$exists": False}},
                                {"collect_at": None},
                            ]
                        },
                        {"created_at": {"$gte": start_of_day, "$lt": next_day_start}},
                    ]
                },
            ]
        if email:
            filter_dict["user"] = email
        filter_dict = DataService._merge_scope_filter(filter_dict, scope_filter)
        pipeline = [
            {"$match": filter_dict},
            {"$addFields": {"sort_time": {"$ifNull": ["$collect_at", "$created_at"]}}},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_info",
                }
            },
            {
                "$lookup": {
                    "from": "user",
                    "localField": "user",
                    "foreignField": "email",
                    "as": "user_info",
                }
            },
            {"$unwind": {"path": "$task_info", "preserveNullAndEmptyArrays": True}},
            {"$unwind": {"path": "$user_info", "preserveNullAndEmptyArrays": True}},
            *(
                [{"$match": {"task_info.scene_type": scene_type.value}}]
                if scene_type is not None
                else []
            ),
            {
                "$project": {
                    "id": "$_id",
                    "task_id": 1,
                    "project_id": 1,
                    "task_name": "$task_info.name",
                    "sub_task_id": 1,
                    "workstation": 1,
                    "computer_sn": 1,
                    "user": 1,
                    "user_name": "$user_info.nickname",
                    "collect_at": 1,
                    "created_at": 1,
                    "session_path": 1,
                    "arms": 1,
                    "bg": 1,
                    "duration": 1,
                    "evaluate_status": 1,
                    "upload_faild_reason": 1,
                    "task_type": 1,
                    "_id": 0,
                }
            },
            {
                "$facet": {
                    "paginated_results": [
                        {"$sort": {"sort_time": -1, "created_at": -1}},
                        {"$skip": size * (current - 1)},
                        {"$limit": size},
                    ],
                    "total_count": [{"$count": "count"}],
                }
            },
        ]

        aggregation_result = await Data.aggregate(pipeline).to_list()

        paginated_docs = aggregation_result[0]["paginated_results"]
        total_count_list = aggregation_result[0]["total_count"]
        total = total_count_list[0]["count"] if total_count_list else 0

        items: List[DataRead] = [DataRead.model_validate(doc) for doc in paginated_docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def export(
        target_date: date,
        workstation: str,
        tenant_id: PydanticObjectId,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> dict:
        start_of_day, next_day_start = date_to_utc_range(target_date)
        filter_dict: dict = {
            "$or": [
                {"collect_at": {"$gte": start_of_day, "$lt": next_day_start}},
                {
                    "$and": [
                        {
                            "$or": [
                                {"collect_at": {"$exists": False}},
                                {"collect_at": None},
                            ]
                        },
                        {"created_at": {"$gte": start_of_day, "$lt": next_day_start}},
                    ]
                },
            ],
            "workstation": workstation,
        }
        logger.info(filter_dict)
        filter_dict["tenant_id"] = tenant_id
        filter_dict = DataService._merge_scope_filter(filter_dict, scope_filter)
        pipeline = [
            {"$match": filter_dict},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_info",
                }
            },
            {
                "$lookup": {
                    "from": "user",
                    "localField": "user",
                    "foreignField": "email",
                    "as": "user_info",
                }
            },
            {"$unwind": "$task_info"},
            {"$unwind": "$user_info"},
            {
                "$project": {
                    "id": "$_id",
                    "task_id": 1,
                    "task_name": "$task_info.name",
                    "workstation": 1,
                    "computer_sn": 1,
                    "user_name": "$user_info.nickname",
                    "collect_at": 1,
                    "created_at": 1,
                    "session_path": 1,
                    "arms": 1,
                    "bg": 1,
                    "duration": 1,
                    "evaluate_status": 1,
                    "_id": 0,
                }
            },
        ]

        documents = await Data.aggregate(pipeline).to_list()
        rows = []
        for doc in documents:
            base_row = {
                "task_id": str(doc["task_id"]),
                "collect_at": doc.get("collect_at"),
                "created_at": doc["created_at"],
                "task_name": doc["task_name"],
                "user_name": doc["user_name"],
                "workstation": doc["workstation"],
                "computer_sn": doc["computer_sn"],
                "session_path": doc["session_path"],
                "bg": doc.get("bg", "default"),
                "duration": doc["duration"],
            }

            if not doc["arms"]:
                row = base_row.copy()
                row.update(
                    {
                        "arm": None,
                        "merged_status": None,
                        "data_status": None,
                        "overall_status": None,
                        "skipped_count": None,
                        "merged_file": None,
                        "evaluate_status": None,
                    }
                )
                rows.append(row)
            else:
                for arm_data in doc["arms"]:
                    row = base_row.copy()
                    row.update(
                        {
                            "arm": arm_data["arm"],
                            "merged_status": arm_data["merged_status"],
                            "data_status": arm_data["data_status"],
                            "overall_status": arm_data["overall_status"],
                            "skipped_count": arm_data["skipped_count"],
                            "merged_file": arm_data["merged_file"],
                            "evaluate_status": arm_data["evaluate_status"],
                        }
                    )
                    rows.append(row)
        return rows

    @staticmethod
    async def count_pass_data_by_out_task_id(
        out_task_id: str, tenant_id: PydanticObjectId
    ) -> int:
        """
        统计OutTask下合格数据的数量（仅计数，不查询具体路径）
        性能比 find_pass_data_by_out_task_id 高100倍+
        """
        if not out_task_id or not out_task_id.strip():
            raise ValueError("外部任务ID不能为空")

        try:
            from app.models.data_collection_stats import TaskStats

            stats = await TaskStats.find_one(
                {"tenant_id": tenant_id, "out_task_id": out_task_id.strip()}
            )
            if stats is None:
                pipeline = [
                    {
                        "$match": {
                            "tenant_id": tenant_id,
                            "out_task_id": out_task_id.strip(),
                            "evaluate_status": "PASS",
                            "baseline1": "PASS",
                            "status": "NORMAL",
                        }
                    },
                    {"$count": "total"},
                ]
                result = await Data.aggregate(pipeline).to_list(length=1)
                return result[0]["total"] if result else 0
            return int(getattr(stats, "current_evaluate_pass_data_count", 0) or 0)

        except Exception as e:
            logger.error(f"统计数据数量失败 | out_task_id={out_task_id}: {e}")
            return 0

    @staticmethod
    async def find_pass_data_by_out_task_id(
        out_task_id: str, tenant_id: PydanticObjectId, limit: int
    ) -> List[str]:
        """
        根据外部任务ID查询符合条件的session_path列表
        """
        if not out_task_id or not out_task_id.strip():
            raise ValueError("外部任务ID（out_task_id）不能为空或仅包含空白字符")

        try:
            query_dict = {
                "tenant_id": tenant_id,
                "out_task_id": out_task_id.strip(),
                "evaluate_status": "PASS",
                "baseline1": "PASS",
                "status": "NORMAL",
            }

            cursor = Data.find(query_dict).limit(limit)

            session_paths = []
            async for doc in cursor:
                session_paths.append(doc.session_path)

            return list(set(session_paths))  # 去重

        except Exception as e:
            raise RuntimeError(
                f"查询合格数据失败 | out_task_id={out_task_id} | 错误：{str(e)}"
            ) from e

    @staticmethod
    async def transcode_video_by_data_id(
        data_id: PydanticObjectId,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> Dict:
        """
        根据数据ID查找session_path并执行视频转码

        Args:
            data_id: 数据ID（MongoDB的_id或业务ID，根据实际存储调整）
            scope_filter: 数据范围过滤条件

        Returns:
            转码结果字典，包含签名URL等信息

        Raises:
            ValueError: 参数无效或数据不存在
            RuntimeError: 转码过程异常
        """
        work_dir = None
        try:
            data_doc = await Data.find_one(
                DataService._merge_scope_filter({"_id": data_id}, scope_filter)
            )
            if not data_doc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
                )
            session_path = data_doc.session_path
            logger.info(f"✅ 已找到 data_id={data_id} | session_path={session_path}")
            normalized_session_path = session_path.strip().lstrip("/")

            storage_config = await StorageService.resolve_config(data_doc.tenant_id)
            source_bucket = getattr(
                data_doc, "tos_bucket", None
            ) or DataService._get_source_bucket_from_config(storage_config)
            distribute_bucket = DataService._get_distribute_bucket_from_config(
                storage_config
            )
            work_dir = Path(tempfile.mkdtemp(prefix=f"transcode_{data_id}_"))

            existing_videos = []
            hands_to_process = []
            for hand in ["left", "right"]:
                dst_key = f"video/{data_id}_{hand}.mp4"
                if StorageService.object_exists(
                    storage_config, distribute_bucket, dst_key
                ):
                    existing_videos.append(
                        {
                            "hand": hand,
                            "filename": f"{data_id}_{hand}.mp4",
                            "presigned_url": StorageService.generate_presigned_get_url(
                                storage_config,
                                distribute_bucket,
                                dst_key,
                                600,
                            ),
                            "cached": True,
                        }
                    )
                else:
                    hands_to_process.append(hand)

            if not hands_to_process:
                return {
                    "success": True,
                    "videos": existing_videos,
                    "total_count": len(existing_videos),
                    "processed_count": 0,
                    "cached_count": len(existing_videos),
                }

            provider = StorageService._get_provider(storage_config.storage_type)
            object_keys = provider.list_objects(
                config=storage_config,
                bucket=source_bucket,
                prefix=normalized_session_path,
            )
            logger.info(
                "预览视频对象扫描完成: "
                f"bucket={source_bucket} session_path={normalized_session_path} object_count={len(object_keys)}"
            )
            videos = DataService._find_preview_videos_from_object_keys(
                object_keys, normalized_session_path
            )
            if not videos:
                logger.warning(
                    f"⚠️ 未找到任何原视频 | session_path={normalized_session_path}"
                )
                if existing_videos:
                    return {
                        "success": True,
                        "videos": existing_videos,
                        "total_count": len(existing_videos),
                        "processed_count": 0,
                        "cached_count": len(existing_videos),
                        "msg": "未找到源视频，返回已缓存视频",
                    }
                return {
                    "success": False,
                    "session_path": normalized_session_path,
                    "videos": [],
                    "total_count": 0,
                    "processed_count": 0,
                    "cached_count": 0,
                    "msg": f"未找到视频文件 | 路径: {normalized_session_path}",
                }

            videos_to_process = {
                hand: object_key
                for hand, object_key in videos.items()
                if hand in hands_to_process
            }
            processed_videos = []
            for hand, source_key in videos_to_process.items():
                temp_input = work_dir / f"original_{hand}.mp4"
                temp_output = work_dir / f"{data_id}_{hand}.mp4"
                dst_key = f"video/{data_id}_{hand}.mp4"

                provider.download_object_to_local(
                    config=storage_config,
                    bucket=source_bucket,
                    object_key=source_key,
                    output_path=temp_input,
                )

                success = await DataService._transcode_preview_video(
                    temp_input, temp_output
                )
                if not success:
                    continue

                provider.upload_local_file(
                    config=storage_config,
                    local_path=str(temp_output),
                    bucket=distribute_bucket,
                    object_key=dst_key,
                    content_type="video/mp4",
                )
                processed_videos.append(
                    {
                        "hand": hand,
                        "filename": f"{data_id}_{hand}.mp4",
                        "presigned_url": StorageService.generate_presigned_get_url(
                            storage_config,
                            distribute_bucket,
                            dst_key,
                            600,
                        ),
                        "cached": False,
                    }
                )

            all_videos = existing_videos + processed_videos
            return {
                "success": len(all_videos) > 0,
                "videos": all_videos,
                "total_count": len(all_videos),
                "processed_count": len(processed_videos),
                "cached_count": len(existing_videos),
            }

        except Exception as e:
            logger.exception(f"视频转码服务异常 | data_id={data_id}")
            raise RuntimeError(
                f"视频转码服务执行失败 | data_id={data_id} | 错误：{str(e)}"
            ) from e
        finally:
            if work_dir and work_dir.exists():
                shutil.rmtree(work_dir, ignore_errors=True)
