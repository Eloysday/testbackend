from typing import List, Optional, Dict, Any
import json
import os
import shutil
import tempfile
from pathlib import Path
from beanie import PydanticObjectId
from app.models.data import (
    Data,
    DataUploadResult,
)
from app.models.task import Task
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
from app.services.task_service import TaskService
from app.services.storage_service import StorageService
from app.services.tos_config_service import TOSConfigService
from app.models.public_query_export_record import PublicQueryExportRecord
from app.models.task_dispatch_binding import TaskDispatchBinding
from datetime import datetime, date, timezone, timedelta
from app.core.config import settings
from app.core.logging_config import logger
import asyncio
from fastapi import HTTPException, status, BackgroundTasks
import re
from app.utils.tos_util2 import (
    build_public_query_export_target,
    upload_local_file_to_tos,
)
from app.utils.utc_util import date_to_utc_range, parse_datetime_to_utc
from pymongo.errors import DuplicateKeyError


class DataService:
    OFFLINE_EVALUATE_DISPATCH_MAX_LIMIT = 500
    OFFLINE_EVALUATE_DISPATCH_LEASE_HOURS = 2
    OFFLINE_EVALUATE_TASK_BINDING_LEASE_HOURS = 6
    OFFLINE_EVALUATE_DISPATCH_MAX_RETRY_COUNT = 3
    OFFLINE_EVALUATE_DISPATCH_CANDIDATE_WINDOW = 2000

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
    def _check_user_access(data_user: Optional[str], user_filter) -> None:
        """检查当前用户是否有权访问该数据，无权时抛出 403"""
        if user_filter is None:
            return
        if isinstance(user_filter, dict) and "$in" in user_filter:
            if data_user not in user_filter["$in"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="无权访问该数据",
                )
        elif isinstance(user_filter, str):
            if data_user != user_filter:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="无权访问该数据",
                )

    def _extract_session_path_date(session_path: Optional[str]) -> Optional[str]:
        if not session_path:
            return None
        parts = session_path.split("/")
        if len(parts) < 2:
            return None
        session_date = parts[1].strip()
        if re.fullmatch(r"\d{8}", session_date):
            return session_date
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
    async def _build_public_query_filter(
        tenant_id: Optional[PydanticObjectId], params: DataQueryRequest
    ) -> Dict[str, Any]:
        query: Dict[str, Any] = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            query["tenant_id"] = tenant_id

        task_ids = params.task_id_query or []
        if task_ids:
            query["out_task_id"] = {"$in": task_ids}
        else:
            keyword = (getattr(params, "keyword_query", None) or "").strip()
            if keyword:
                if len(keyword) < 2:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="keyword_query 至少需要 2 个字符",
                    )
                task_query: Dict[str, Any] = {
                    "status": {"$ne": "DELETE"},
                    "$or": [
                        {"name": {"$regex": keyword, "$options": "i"}},
                        {"en_name": {"$regex": keyword, "$options": "i"}},
                    ],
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
            start = parse_datetime_to_utc(params.time_range_query[0])
            end = parse_datetime_to_utc(params.time_range_query[1])
            if start or end:
                time_filter: Dict[str, Any] = {}
                if start:
                    time_filter["$gte"] = start
                if end:
                    time_filter["$lte"] = end
                query["$and"] = query.get("$and", []) + [
                    {
                        "$or": [
                            {"collect_at": time_filter},
                            {
                                "$and": [
                                    {
                                        "$or": [
                                            {"collect_at": {"$exists": False}},
                                            {"collect_at": None},
                                        ]
                                    },
                                    {"created_at": time_filter},
                                ]
                            },
                        ]
                    }
                ]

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
                query["$and"] = query.get("$and", []) + [{"$or": or_conditions}]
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
                query["$and"] = query.get("$and", []) + [{"$or": or_conditions}]
        if params.data_source_query:
            data_source_values = params.data_source_query
            if "data_factory" in data_source_values:
                query["$and"] = query.get("$and", []) + [
                    {
                        "$or": [
                            {"data_source": {"$in": data_source_values}},
                            {"data_source": {"$exists": False}},
                            {"data_source": None},
                            {"data_source": ""},
                        ]
                    }
                ]
            else:
                query["data_source"] = {"$in": data_source_values}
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
                query["$and"] = query.get("$and", []) + [{"$or": or_conditions}]

        return query

    @staticmethod
    def _build_public_query_item(d: Data) -> Dict[str, Any]:
        return {
            "data_id": str(d.id),
            "session_path": d.session_path,
            "tos_bucket": getattr(d, "tos_bucket", None),
            "collect_at": getattr(d, "collect_at", None),
            "created_at": d.created_at,
            "out_task_id": getattr(d, "out_task_id", None),
            "scene_type": getattr(d, "scene_type", None),
            "task_type": getattr(d, "task_type", None),
            "data_source": getattr(d, "data_source", "data_factory") or "data_factory",
            "arm_type": getattr(d, "layout", None),
            "quality_info": {
                "evaluate_status": getattr(d, "evaluate_status", None),
                "baseline1": getattr(d, "baseline1", None),
                "baseline1_version": getattr(d, "baseline1_version", None),
                "baseline1_bad_reason": getattr(d, "baseline1_bad_reason", None),
                "baseline1_bad_reasons": getattr(d, "baseline1_bad_reasons", None),
                "urdf_acone": getattr(d, "urdf_acone", None),
                "urdf_acone_reason": getattr(d, "urdf_acone_reason", None),
                "urdf_realman": getattr(d, "urdf_realman", None),
                "urdf_realman_reason": getattr(d, "urdf_realman_reason", None),
                "urdf_galaxea": getattr(d, "urdf_galaxea", None),
                "urdf_galaxea_reason": getattr(d, "urdf_galaxea_reason", None),
                "urdf_franka": getattr(d, "urdf_franka", None),
                "urdf_franka_reason": getattr(d, "urdf_franka_reason", None),
                "baseline0": getattr(d, "baseline0", None),
                "baseline0_bad_reason_detail": getattr(
                    d, "baseline0_bad_reason_detail", None
                ),
                "baseline0_bad_reasons": getattr(d, "baseline0_bad_reasons", None),
                "baseline0_version": getattr(d, "baseline0_version", None),
                "merged_status": getattr(d, "merged_status", None),
                "left_fusion": getattr(d, "left_fusion", None),
                "right_fusion": getattr(d, "right_fusion", None),
            },
        }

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
            storage_config = await TOSConfigService.resolve_secret_config(tenant_id)
            default_source_bucket = DataService._get_source_bucket_from_config(
                storage_config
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

                batch_size = 1000
                current = 1
                while True:
                    docs = (
                        await Data.find(query)
                        .sort("-created_at")
                        .skip(batch_size * (current - 1))
                        .limit(batch_size)
                        .to_list()
                    )
                    if not docs:
                        break

                    items_with_meta: list[
                        tuple[dict, int, Any, Optional[datetime]]
                    ] = []
                    for d in docs:
                        processed_count += 1
                        created_at = getattr(d, "created_at", None)
                        if created_at:
                            min_time = (
                                created_at
                                if min_time is None
                                else min(min_time, created_at)
                            )
                            max_time = (
                                created_at
                                if max_time is None
                                else max(max_time, created_at)
                            )

                        for k, field in {
                            "acone": "urdf_acone",
                            "realman": "urdf_realman",
                            "galaxea": "urdf_galaxea",
                            "franka": "urdf_franka",
                        }.items():
                            if getattr(d, field, None) == "PASS":
                                urdf_distribution[k] += 1

                        at = getattr(d, "layout", None)
                        if at:
                            arm_distribution[at] = arm_distribution.get(at, 0) + 1
                        es = getattr(d, "evaluate_status", None)
                        if es in evaluate_distribution:
                            evaluate_distribution[es] += 1

                        item = DataService._build_public_query_item(d)
                        items_with_meta.append((item, processed_count, d, created_at))

                    if params.vePFS and items_with_meta:
                        session_concurrency = max(
                            1, int(settings.vepfs_session_concurrency or 1)
                        )
                        semaphore = asyncio.Semaphore(session_concurrency)

                        async def _resolve_vepfs_item(
                            item: dict, current_session_index: int
                        ) -> tuple[bool, dict | None, dict | None]:
                            logger.info(
                                "query_public vePFS session进度: "
                                f"{current_session_index}/{total_records} "
                                f"session_path={item['session_path']}"
                            )
                            try:
                                source_bucket = (
                                    item.get("tos_bucket") or default_source_bucket
                                )
                                if not source_bucket:
                                    raise RuntimeError(
                                        f"数据缺少源桶信息，无法同步到 vePFS: session_path={item['session_path']}"
                                    )
                                async with semaphore:
                                    resolved_path = await DataService._ensure_session_downloaded_to_vepfs(
                                        storage_config,
                                        source_bucket,
                                        item["session_path"],
                                    )
                                updated_item = dict(item)
                                updated_item["session_path"] = resolved_path
                                return True, updated_item, None
                            except Exception as ve:
                                return (
                                    False,
                                    None,
                                    {
                                        "session_path": item.get("session_path", ""),
                                        "bucket": item.get("tos_bucket")
                                        or default_source_bucket
                                        or "",
                                        "error": str(ve),
                                    },
                                )

                        resolved_results = await asyncio.gather(
                            *(
                                _resolve_vepfs_item(item, current_session_index)
                                for item, current_session_index, _, _ in items_with_meta
                            )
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
                    current += 1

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
        - all_raw_data/YYYYMMDD -> 当天 00:00:00（北京时间）转 UTC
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

        date_match = re.search(r"all_raw_data/(\d{8})", session_path, re.IGNORECASE)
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
    async def _resolve_tos_bucket(tenant_id: Optional[PydanticObjectId]) -> str:
        if tenant_id:
            try:
                config = await TOSConfigService.resolve_secret_config(tenant_id)
                if config.tos_src_bucket:
                    return config.tos_src_bucket
            except Exception as exc:
                logger.warning(f"Resolve tos bucket failed: {exc}")
        return settings.tos_src_bucket

    @staticmethod
    async def create_data(data: DataCreate, email: str) -> DataRead:
        d = data.model_dump(exclude_none=True)
        d["baseline0"] = DataService.check_evaluate_status(d["arms"])
        d["user"] = email
        if not d["session_path"].startswith("all_raw_data"):
            pattern = r"multi_session_(\d{8})"
            match = re.search(pattern, d["session_path"])
            if match:
                datestr = match.group(1)
                d["session_path"] = "all_raw_data/" + datestr + "/" + d["session_path"]
            else:
                logger.error(
                    f"Date not found in the expected format. {d['session_path']}"
                )
        if "collect_at" not in d:
            dt_utc, _ = DataService._parse_datetime_from_path(d["session_path"])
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
            ],
        )
        if t:
            d["project_id"] = t.get("project_id")
            d["out_task_id"] = t.get("out_task_id")
            d["scene_type"] = t.get("scene_type")
            d["task_type"] = t.get("task_type")
            d["task_usage_type"] = t.get("task_usage_type") or "PROD"
            d["data_source"] = t.get("data_source") or "data_factory"
        d = await DataService._fill_computer_sn_from_workstation(d)
        if "tos_bucket" not in d:
            d["tos_bucket"] = await DataService._resolve_tos_bucket(d.get("tenant_id"))
        datadoc = Data(**d)
        try:
            await datadoc.insert()
            return DataRead.model_validate(datadoc)
        except DuplicateKeyError:
            existing = await Data.find_one(
                Data.tenant_id == d["tenant_id"],
                Data.session_path == d["session_path"],
                Data.status == "NORMAL",
            )
            if existing:
                logger.warning(
                    f"create_data duplicate session_path detected, "
                    f"tenant_id={d['tenant_id']} session_path={d['session_path']}"
                )
                return DataRead.model_validate(existing)
            raise

    @staticmethod
    async def insert_data(data: DataCreate) -> DataRead:
        d = data.model_dump(exclude_none=True)
        session_path = d.pop("session_path")
        if not session_path.startswith("all_raw_data"):
            pattern = r"multi_session_(\d{8})"
            match = re.search(pattern, session_path)
            if match:
                datestr = match.group(1)
                session_path = "all_raw_data/" + datestr + "/" + session_path
            else:
                logger.error("Date not found in the expected format.")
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
            d["tos_bucket"] = await DataService._resolve_tos_bucket(d.get("tenant_id"))
        existing = await Data.find_one(
            Data.tenant_id == d["tenant_id"], Data.session_path == session_path
        )
        if existing:
            for key, value in d.items():
                setattr(existing, key, value)
            await existing.save()
            return DataRead.model_validate(existing)
        else:
            d["session_path"] = session_path
            datadoc = Data(**d)
            try:
                await datadoc.insert()
                return DataRead.model_validate(datadoc)
            except DuplicateKeyError:
                existing = await Data.find_one(
                    Data.tenant_id == d["tenant_id"],
                    Data.session_path == session_path,
                    Data.status == "NORMAL",
                )
                if not existing:
                    raise
                for key, value in d.items():
                    setattr(existing, key, value)
                await existing.save()
                logger.warning(
                    "insert_data duplicate session_path detected, "
                    f"tenant_id={d['tenant_id']} merged into existing: {session_path}"
                )
                return DataRead.model_validate(existing)

    @staticmethod
    async def create_direct_data(data: DataDirectCreate) -> DataRead:
        d = data.model_dump(exclude_none=True)
        datadoc = Data(**d)
        try:
            await datadoc.insert()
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
        task_count = await Data.find(
            {
                "tenant_id": tenant_id,
                "status": {"$ne": "DELETE"},
                "task_id": {"$ne": None},
            }
        ).count()
        subtask_count = 0
        if include_subtask:
            subtask_count = await Data.find(
                {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "sub_task_id": {"$ne": None},
                }
            ).count()
        logger.info(
            "recompute_stats 已切换为按 data 实时统计，不再回写 task/sub_task 统计字段"
        )
        return {"task_updated": task_count, "subtask_updated": subtask_count}

    @staticmethod
    async def update_data(d: DataUpdate) -> DataRead:
        update_data = d.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        existing = await Data.find_one({"session_path": d.session_path})
        if existing:
            await existing.set(update_data)
            return DataRead(**existing.model_dump(exclude_none=True))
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
        if bool(config.is_default):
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

        await existing.set(update_data)
        refreshed = await Data.get(existing.id)
        return DataRead.model_validate(refreshed)

    @staticmethod
    async def delete_data(
        data_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId] = None,
        user_filter=None,
    ) -> bool:
        query: Dict[str, Any] = {"_id": data_id, "status": {"$ne": "DELETE"}}
        if tenant_id:
            query["tenant_id"] = tenant_id
        if user_filter is not None:
            query["user"] = user_filter

        existing = await Data.find_one(query)
        if not existing:
            return False

        await existing.set({"status": "DELETE", "updated_at": datetime.utcnow()})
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
        update_data["offline_dispatch_status"] = "DONE"
        update_data["offline_dispatch_machine_id"] = None
        update_data["offline_dispatch_claimed_at"] = None
        update_data["offline_dispatch_lease_expire_at"] = None
        existing = await Data.find_one({"session_path": d.session_path})
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )

        await existing.set(update_data)
        return DataRead(**existing.model_dump(exclude_none=True))

    @staticmethod
    def _build_offline_dispatch_available_query(now: datetime) -> Dict[str, Any]:
        return {
            "status": {"$ne": "DELETE"},
            "session_path": {"$regex": r"^all_raw_data/"},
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
            "created_at": {"$gte": datetime(2026, 3, 20, 0, 0, 0, tzinfo=timezone.utc)},
            "$or": [
                {"baseline1": {"$exists": False}},
                {"baseline1": None},
                {"baseline1": ""},
            ],
        }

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
        binding_lease_expire_at: Optional[datetime] = None
        claimed_task_ids: set[PydanticObjectId] = set()
        selected_session_date: Optional[str] = None

        logger.info(
            "evaluate_dispatch_pull 收到请求: "
            f"machine_id={machine_id} requested_limit={target_limit}"
        )

        for _ in range(5):
            remaining = target_limit - len(claimed_docs)
            if remaining <= 0:
                break

            now = datetime.now(timezone.utc)
            lease_expire_at = now + timedelta(
                hours=DataService.OFFLINE_EVALUATE_DISPATCH_LEASE_HOURS
            )
            binding_lease_expire_at = now + timedelta(
                hours=DataService.OFFLINE_EVALUATE_TASK_BINDING_LEASE_HOURS
            )
            available_query = DataService._build_offline_dispatch_available_query(now)
            selected_candidates: list[Data] = []
            scan_offset = 0
            while len(selected_candidates) < remaining:
                candidates = (
                    await Data.find(available_query)
                    .sort([("offline_dispatch_retry_count", 1), ("created_at", 1)])
                    .skip(scan_offset)
                    .limit(DataService.OFFLINE_EVALUATE_DISPATCH_CANDIDATE_WINDOW)
                    .to_list()
                )
                if not candidates:
                    break

                affinity_candidates = (
                    await DataService._select_candidates_with_task_affinity(
                        machine_id=machine_id,
                        candidates=candidates,
                        limit=remaining - len(selected_candidates),
                        now=now,
                    )
                )
                if affinity_candidates:
                    seen_ids = {item.id for item in selected_candidates}
                    for item in affinity_candidates:
                        item_session_date = DataService._extract_session_path_date(
                            item.session_path
                        )
                        if item_session_date is None:
                            continue
                        if selected_session_date is None:
                            selected_session_date = item_session_date
                        if item_session_date != selected_session_date:
                            continue
                        if item.id in seen_ids:
                            continue
                        selected_candidates.append(item)
                        seen_ids.add(item.id)
                        if len(selected_candidates) >= remaining:
                            break

                if (
                    len(candidates)
                    < DataService.OFFLINE_EVALUATE_DISPATCH_CANDIDATE_WINDOW
                ):
                    break
                scan_offset += DataService.OFFLINE_EVALUATE_DISPATCH_CANDIDATE_WINDOW

            if not selected_candidates:
                break

            candidate_ids = [item.id for item in selected_candidates]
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
                        "offline_dispatch_claimed_at": now,
                    }
                )
                .sort([("offline_dispatch_retry_count", 1), ("created_at", 1)])
                .to_list()
            )
            if claimed_batch:
                claimed_docs.extend(claimed_batch)
                claimed_task_ids.update(
                    item.task_id
                    for item in claimed_batch
                    if getattr(item, "task_id", None)
                )

            if len(selected_candidates) < remaining:
                break

        if claimed_task_ids and binding_lease_expire_at:
            await DataService._refresh_task_dispatch_bindings(
                task_ids=list(claimed_task_ids),
                machine_id=machine_id,
                lease_expire_at=binding_lease_expire_at,
                claimed_docs=claimed_docs,
            )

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
    async def _select_candidates_with_task_affinity(
        machine_id: str,
        candidates: list[Data],
        limit: int,
        now: datetime,
    ) -> list[Data]:
        if not candidates or limit <= 0:
            return []

        task_ids = list(
            {
                item.task_id
                for item in candidates
                if getattr(item, "task_id", None) is not None
            }
        )
        active_bindings = {}
        if task_ids:
            bindings = await TaskDispatchBinding.find(
                {
                    "task_id": {"$in": task_ids},
                    "lease_expire_at": {"$gt": now},
                }
            ).to_list()
            active_bindings = {binding.task_id: binding for binding in bindings}

        preferred: list[Data] = []
        fallback: list[Data] = []
        for item in candidates:
            task_id = getattr(item, "task_id", None)
            if not task_id:
                fallback.append(item)
                continue

            binding = active_bindings.get(task_id)
            if not binding:
                fallback.append(item)
                continue

            if binding.machine_id == machine_id:
                preferred.append(item)

        selected: list[Data] = []
        seen_ids: set[PydanticObjectId] = set()
        for bucket in (preferred, fallback):
            for item in bucket:
                if item.id in seen_ids:
                    continue
                selected.append(item)
                seen_ids.add(item.id)
                if len(selected) >= limit:
                    return selected
        return selected

    @staticmethod
    async def _refresh_task_dispatch_bindings(
        task_ids: list[PydanticObjectId],
        machine_id: str,
        lease_expire_at: datetime,
        claimed_docs: list[Data],
    ) -> None:
        task_tenant_map = {}
        for item in claimed_docs:
            task_id = getattr(item, "task_id", None)
            if task_id and task_id not in task_tenant_map:
                task_tenant_map[task_id] = getattr(item, "tenant_id", None)

        for task_id in task_ids:
            binding_data = {
                "machine_id": machine_id,
                "lease_expire_at": lease_expire_at,
                "updated_at": datetime.now(timezone.utc),
                "tenant_id": task_tenant_map.get(task_id),
            }
            await TaskDispatchBinding.get_motor_collection().update_one(
                {"task_id": task_id},
                {
                    "$set": binding_data,
                    "$setOnInsert": {
                        "task_id": task_id,
                        "created_at": datetime.now(timezone.utc),
                    },
                },
                upsert=True,
            )

    @staticmethod
    async def query_public_data(
        tenant_id: PydanticObjectId,
        params: DataQueryRequest,
        background_tasks: BackgroundTasks,
    ) -> DataQueryExportTaskAcceptedResponse:
        tos_config = await TOSConfigService.resolve_secret_config(tenant_id)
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
    async def get_data(data_id: PydanticObjectId, user_filter=None) -> DataRead:
        d = await Data.get(data_id)
        if not d:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        DataService._check_user_access(d.user, user_filter)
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
        email: str = None,
        scene_type: Optional[str] = None,
        task_type: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        out_task_id: Optional[str] = None,
        user_filter=None,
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
        if scene_type:
            filter_dict["scene_type"] = scene_type
        if task_type:
            filter_dict["task_type"] = task_type
        if start_date:
            start_of_day, next_day_start = date_to_utc_range(start_date)
            filter_dict["collect_at"] = {"$gte": start_of_day, "$lt": next_day_start}
        if email:
            filter_dict["user"] = email
        elif user_filter is not None:
            filter_dict["user"] = user_filter

        total = await Data.find(filter_dict).count()

        try:
            paginated_docs = (
                await Data.find(filter_dict)
                .sort([("collect_at", -1), ("created_at", -1)])
                .skip(size * (current - 1))
                .limit(size)
                .to_list()
            )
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
        user_filter=None,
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
        elif user_filter is not None:
            filter_dict["user"] = user_filter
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
        user_filter=None,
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
        if user_filter is not None:
            filter_dict["user"] = user_filter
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
            pipeline = [
                {
                    "$match": {
                        "tenant_id": tenant_id,
                        "out_task_id": out_task_id.strip(),
                        "evaluate_status": "PASS",
                        "baseline1": "PASS",
                        "session_path": {"$regex": "^all_raw_data"},
                        "status": "NORMAL",
                    }
                },
                {"$count": "total"},
            ]
            result = await Data.aggregate(pipeline).to_list(length=1)
            return result[0]["total"] if result else 0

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
                "session_path": {"$regex": "^all_raw_data"},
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
        data_id: PydanticObjectId, user_filter=None
    ) -> Dict:
        """
        根据数据ID查找session_path并执行视频转码

        Args:
            data_id: 数据ID（MongoDB的_id或业务ID，根据实际存储调整）
            user_filter: 用户过滤条件，用于数据隔离

        Returns:
            转码结果字典，包含签名URL等信息

        Raises:
            ValueError: 参数无效或数据不存在
            RuntimeError: 转码过程异常
        """
        work_dir = None
        try:
            data_doc = await Data.get(data_id)
            if not data_doc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
                )
            DataService._check_user_access(data_doc.user, user_filter)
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
