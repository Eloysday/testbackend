import asyncio
import random
import shutil
import string
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from beanie import PydanticObjectId
from fastapi import BackgroundTasks, HTTPException, status
from pymongo import ReturnDocument

from app.models.delivery import DeliveryResult
from app.models.offline_delivery import (
    OfflineDelivery,
    OfflineDeliveryRecord,
    OfflineDeliveryTaskPlan,
)
from app.models.scene import Scene
from app.models.task import Task
from app.schemas.offline_delivery_schema import (
    OfflineDeliveryCreateRequest,
    OfflineDeliveryHistoryItem,
    OfflineDeliveryPreviewRead,
    OfflineDeliveryPreviewTaskResult,
    OfflineDeliveryRead,
    OfflineDeliveryRecordRead,
    OfflineDeliveryTaskListItem,
)
from app.schemas.response import PaginationModel
from app.services.data_service import DataService
from app.services.delivery_service import DeliveryService
from app.services.storage_service import StorageService
from app.services.tos_config_service import TOSConfigService
from app.utils.tos_util2 import LOCAL_WORK_DIR, tos_delivery2


class OfflineDeliveryService:
    ORDER_PREFIX = "FD"
    STATUS_PENDING = "PENDING"
    STATUS_PROCESSING = "PROCESSING"
    STATUS_SUCCESS = "SUCCESS"
    STATUS_FAILED = "FAILED"
    DEDUP_QUERY_BUFFER = 100

    @staticmethod
    def _generate_order_id() -> str:
        now = datetime.now()
        random_suffix = "".join(
            random.choices(string.ascii_uppercase + string.digits, k=4)
        )
        return (
            f"{OfflineDeliveryService.ORDER_PREFIX}"
            f"{now.strftime('%Y%m%d%H%M%S')}{random_suffix}"
        )

    @staticmethod
    async def list_available_tasks(
        tenant_id: PydanticObjectId,
        *,
        current: int = 1,
        size: int = 10,
        kw: str = "",
    ) -> PaginationModel[OfflineDeliveryTaskListItem]:
        keyword = kw.strip()
        match_stage: dict[str, Any] = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        if keyword:
            match_stage["$or"] = [
                {"out_task_id": {"$regex": keyword, "$options": "i"}},
                {"name": {"$regex": keyword, "$options": "i"}},
                {"scene_type": {"$regex": keyword, "$options": "i"}},
            ]

        pipeline = [
            {"$match": match_stage},
            {
                "$lookup": {
                    "from": "data",
                    "let": {"task_id": "$_id", "tenant_id": "$tenant_id"},
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$eq": ["$task_id", "$$task_id"]},
                                        {"$eq": ["$tenant_id", "$$tenant_id"]},
                                        {"$eq": ["$status", "NORMAL"]},
                                        {"$eq": ["$baseline1", "PASS"]},
                                        {"$eq": ["$evaluate_status", "PASS"]},
                                    ]
                                },
                                "session_path": {"$regex": "^all_raw_data"},
                            }
                        },
                        {"$group": {"_id": "$session_path"}},
                        {"$count": "count"},
                    ],
                    "as": "pass_stats",
                }
            },
            {
                "$lookup": {
                    "from": "scene",
                    "localField": "scene_type",
                    "foreignField": "code",
                    "as": "scene_docs",
                }
            },
            {
                "$addFields": {
                    "task_id": "$_id",
                    "current_evaluate_pass_data_count": {
                        "$ifNull": [{"$arrayElemAt": ["$pass_stats.count", 0]}, 0]
                    },
                    "scene_name": {
                        "$ifNull": [{"$arrayElemAt": ["$scene_docs.name", 0]}, None]
                    },
                }
            },
            {"$match": {"current_evaluate_pass_data_count": {"$gt": 0}}},
            {
                "$project": {
                    "_id": 0,
                    "task_id": 1,
                    "out_task_id": 1,
                    "name": 1,
                    "scene_name": 1,
                    "current_evaluate_pass_data_count": 1,
                    "created_at": 1,
                }
            },
            {
                "$facet": {
                    "paginated_results": [
                        {"$sort": {"created_at": -1}},
                        {"$skip": size * (current - 1)},
                        {"$limit": size},
                    ],
                    "total_count": [{"$count": "count"}],
                }
            },
        ]

        aggregation_result = await Task.aggregate(pipeline).to_list(length=1)
        result = aggregation_result[0] if aggregation_result else {}
        docs = result.get("paginated_results", [])
        total_count_list = result.get("total_count", [])
        total = total_count_list[0]["count"] if total_count_list else 0
        items = [OfflineDeliveryTaskListItem.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def list_history_orders(
        tenant_id: PydanticObjectId,
        *,
        current: int = 1,
        size: int = 10,
        company: Optional[str] = None,
        mobile: Optional[str] = None,
        order_id: Optional[str] = None,
        created_by: Optional[str] = None,
        default_company: Optional[str] = None,
        default_mobile: Optional[str] = None,
    ) -> PaginationModel[OfflineDeliveryHistoryItem]:
        match_stage: dict[str, Any] = {
            "tenant_id": tenant_id,
            "status": "NORMAL",
        }
        if order_id and order_id.strip():
            match_stage["order_id"] = {
                "$regex": order_id.strip(),
                "$options": "i",
            }
        if company and company.strip():
            match_stage["company"] = company.strip()
        if mobile and mobile.strip():
            match_stage["mobile"] = mobile.strip()
        if created_by and created_by.strip():
            match_stage["created_by"] = created_by.strip()
        if not company and not mobile:
            default_conditions = []
            if default_company and default_company.strip():
                default_conditions.append({"company": default_company.strip()})
            if default_mobile and default_mobile.strip():
                default_conditions.append({"mobile": default_mobile.strip()})
            if default_conditions:
                match_stage["$or"] = default_conditions

        pipeline = [
            {"$match": match_stage},
            {
                "$addFields": {
                    "task_names": {
                        "$map": {
                            "input": {"$ifNull": ["$task_plans", []]},
                            "as": "task_plan",
                            "in": "$$task_plan.task_name",
                        }
                    }
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "id": "$_id",
                    "order_id": 1,
                    "company": 1,
                    "mobile": 1,
                    "task_names": 1,
                    "valid_total_count": 1,
                    "delivery_status": 1,
                    "created_by": 1,
                    "created_at": 1,
                }
            },
            {
                "$facet": {
                    "paginated_results": [
                        {"$sort": {"created_at": -1}},
                        {"$skip": size * (current - 1)},
                        {"$limit": size},
                    ],
                    "total_count": [{"$count": "count"}],
                }
            },
        ]

        aggregation_result = await OfflineDelivery.aggregate(pipeline).to_list(length=1)
        result = aggregation_result[0] if aggregation_result else {}
        docs = result.get("paginated_results", [])
        total_count_list = result.get("total_count", [])
        total = total_count_list[0]["count"] if total_count_list else 0
        items = [OfflineDeliveryHistoryItem.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def _load_task_map(
        tenant_id: PydanticObjectId, task_ids: list[PydanticObjectId]
    ) -> dict[PydanticObjectId, Task]:
        task_ids = list(dict.fromkeys(task_ids))
        tasks = await Task.find(
            {
                "_id": {"$in": task_ids},
                "tenant_id": tenant_id,
                "status": {"$ne": "DELETE"},
            }
        ).to_list()
        return {task.id: task for task in tasks}

    @staticmethod
    async def _load_scene_name_map(
        tenant_id: PydanticObjectId, scene_codes: list[str]
    ) -> dict[str, str]:
        codes = [code for code in list(dict.fromkeys(scene_codes)) if code]
        if not codes:
            return {}
        scenes = await Scene.find(
            {
                "tenant_id": tenant_id,
                "code": {"$in": codes},
                "status": {"$ne": "DELETE"},
            }
        ).to_list()
        return {scene.code: scene.name for scene in scenes}

    @staticmethod
    async def _load_history_session_paths_by_out_task_id(
        tenant_id: PydanticObjectId, history_order_ids: list[str]
    ) -> dict[str, set[str]]:
        if not history_order_ids:
            return {}
        records = await OfflineDeliveryRecord.find(
            {
                "tenant_id": tenant_id,
                "order_id": {"$in": history_order_ids},
                "status": "NORMAL",
            }
        ).to_list()
        history_session_paths_by_out_task_id: dict[str, set[str]] = {}
        for record in records:
            history_session_paths_by_out_task_id.setdefault(
                record.out_task_id, set()
            ).add(record.session_path)
        return history_session_paths_by_out_task_id

    @staticmethod
    def _select_valid_session_paths(
        candidate_paths: list[str],
        excluded_session_paths: set[str],
        planned_count: int,
    ) -> tuple[list[str], int]:
        if planned_count <= 0:
            return [], 0

        selected_paths: list[str] = []
        filtered_count = 0
        for path in candidate_paths:
            if path in excluded_session_paths:
                filtered_count += 1
                continue
            selected_paths.append(path)
            if len(selected_paths) >= planned_count:
                break

        return selected_paths, filtered_count

    @staticmethod
    async def _build_preview_payload(
        tenant_id: PydanticObjectId,
        request: OfflineDeliveryCreateRequest,
    ) -> tuple[
        OfflineDeliveryPreviewRead,
        list[OfflineDeliveryTaskPlan],
        dict[str, list[str]],
        list[str],
    ]:
        task_ids = [item.task_id for item in request.tasks]
        task_map = await OfflineDeliveryService._load_task_map(tenant_id, task_ids)
        if len(task_map) != len(set(task_ids)):
            missing_ids = [
                str(task_id) for task_id in task_ids if task_id not in task_map
            ]
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="以下任务不存在或不属于当前组织: " + ", ".join(missing_ids),
            )

        scene_name_map = await OfflineDeliveryService._load_scene_name_map(
            tenant_id,
            [
                getattr(task_map[item.task_id], "scene_type", None)
                for item in request.tasks
            ],
        )
        history_session_paths_by_out_task_id = (
            await OfflineDeliveryService._load_history_session_paths_by_out_task_id(
                tenant_id, request.history_order_ids
            )
        )

        task_results: list[OfflineDeliveryPreviewTaskResult] = []
        task_plans: list[OfflineDeliveryTaskPlan] = []
        selected_session_paths_by_task: dict[str, list[str]] = {}
        final_session_paths: list[str] = []
        planned_total_count = 0
        filtered_count = 0
        valid_total_count = 0

        for item in request.tasks:
            task = task_map[item.task_id]
            out_task_id = (task.out_task_id or "").strip()
            if not out_task_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"任务 {task.name} 缺少 out_task_id，无法交付",
                )

            available_count = await DataService.count_pass_data_by_out_task_id(
                out_task_id=out_task_id,
                tenant_id=tenant_id,
            )
            if item.planned_count > available_count:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"任务 {task.name} 本次交付数量 {item.planned_count} "
                        f"超过库存 {available_count}"
                    ),
                )

            task_history_session_paths = history_session_paths_by_out_task_id.get(
                out_task_id, set()
            )
            need_to_query = (
                item.planned_count
                + len(task_history_session_paths)
                + OfflineDeliveryService.DEDUP_QUERY_BUFFER
            )
            candidate_paths = await DataService.find_pass_data_by_out_task_id(
                out_task_id=out_task_id,
                tenant_id=tenant_id,
                limit=need_to_query,
            )
            selected_paths, per_task_filtered = (
                OfflineDeliveryService._select_valid_session_paths(
                    candidate_paths=candidate_paths,
                    excluded_session_paths=task_history_session_paths,
                    planned_count=item.planned_count,
                )
            )

            task_scene_name = scene_name_map.get(task.scene_type)
            task_results.append(
                OfflineDeliveryPreviewTaskResult(
                    task_id=task.id,
                    out_task_id=out_task_id,
                    task_name=task.name,
                    scene_name=task_scene_name,
                    planned_count=item.planned_count,
                    filtered_count=per_task_filtered,
                    valid_count=len(selected_paths),
                )
            )
            task_plans.append(
                OfflineDeliveryTaskPlan(
                    task_id=task.id,
                    out_task_id=out_task_id,
                    task_name=task.name,
                    scene_name=task_scene_name,
                    planned_count=item.planned_count,
                )
            )
            selected_session_paths_by_task[out_task_id] = selected_paths
            final_session_paths.extend(selected_paths)
            planned_total_count += item.planned_count
            filtered_count += per_task_filtered
            valid_total_count += len(selected_paths)

        preview = OfflineDeliveryPreviewRead(
            company=request.company,
            mobile=request.mobile,
            email=request.email,
            history_order_ids=request.history_order_ids,
            planned_total_count=planned_total_count,
            filtered_count=filtered_count,
            valid_total_count=valid_total_count,
            selected_history_order_count=len(request.history_order_ids),
            task_results=task_results,
        )
        return (
            preview,
            task_plans,
            selected_session_paths_by_task,
            final_session_paths,
        )

    @staticmethod
    async def preview(
        tenant_id: PydanticObjectId,
        request: OfflineDeliveryCreateRequest,
    ) -> OfflineDeliveryPreviewRead:
        preview, _, _, _ = await OfflineDeliveryService._build_preview_payload(
            tenant_id, request
        )
        return preview

    @staticmethod
    def _build_public_download_url(config, object_key: str) -> str:
        return StorageService.build_public_url(config, object_key)

    @staticmethod
    def _resolve_distribution_target(tos_config) -> tuple[str, str, str]:
        if tos_config.storage_type == TOSConfigService.STORAGE_TYPE_OSS:
            return (
                tos_config.oss_dis_bucket,
                (tos_config.oss_dis_bucket_prefix or "").strip("/"),
                (tos_config.oss_cdn or "").rstrip("/"),
            )
        return (
            tos_config.tos_dis_bucket,
            (tos_config.tos_dis_bucket_prefix or "").strip("/"),
            (tos_config.tos_cdn or "").rstrip("/"),
        )

    @staticmethod
    def _collect_local_task_zip_paths(
        local_delivery_dir: Optional[str],
        zip_packages: list,
    ) -> Optional[list[Path]]:
        if not local_delivery_dir:
            return None

        delivery_dir = Path(local_delivery_dir)
        if not delivery_dir.exists() or not delivery_dir.is_dir():
            return None

        local_zip_paths: list[Path] = []
        for package in zip_packages:
            filename = Path(
                package.filename or f"{package.out_task_id}.zip"
            ).name.strip()
            if not filename:
                return None
            local_zip_path = delivery_dir / filename
            if not local_zip_path.is_file():
                return None
            local_zip_paths.append(local_zip_path)
        return local_zip_paths

    @staticmethod
    def _download_task_zip_packages_to_local(
        *,
        order_id: str,
        zip_packages: list,
        tos_config,
        work_dir: Path,
    ) -> list[Path]:
        bucket, prefix, cdn_base = OfflineDeliveryService._resolve_distribution_target(
            tos_config
        )
        provider = StorageService._get_provider(tos_config.storage_type)
        local_zip_paths: list[Path] = []

        for package in zip_packages:
            filename = Path(package.filename or f"{package.out_task_id}.zip").name
            if not filename:
                raise RuntimeError("任务压缩包文件名为空，无法生成总包")

            object_key = None
            if cdn_base and package.cdn_url.startswith(cdn_base + "/"):
                object_key = package.cdn_url[len(cdn_base) + 1 :]
            if not object_key:
                object_key = (
                    f"{prefix}/{order_id}/{filename}" if prefix else f"{order_id}/{filename}"
                )

            local_zip_path = work_dir / filename
            provider.download_object_to_local(
                config=tos_config,
                bucket=bucket,
                object_key=object_key,
                output_path=local_zip_path,
            )
            local_zip_paths.append(local_zip_path)

        return local_zip_paths

    @staticmethod
    def _build_total_zip_from_local_packages(
        *,
        order_id: str,
        local_zip_paths: list[Path],
        tos_config,
        work_dir: Path,
    ) -> Optional[str]:
        if not local_zip_paths:
            return None

        total_zip_path = work_dir / f"{order_id}.zip"
        with zipfile.ZipFile(total_zip_path, "w", zipfile.ZIP_STORED) as zipf:
            for local_zip_path in local_zip_paths:
                zipf.write(local_zip_path, arcname=local_zip_path.name)

        bucket, prefix, _ = OfflineDeliveryService._resolve_distribution_target(
            tos_config
        )
        object_key = (
            f"{prefix}/{order_id}/{order_id}.zip"
            if prefix
            else f"{order_id}/{order_id}.zip"
        )
        provider = StorageService._get_provider(tos_config.storage_type)
        provider.upload_local_file(
            config=tos_config,
            local_path=str(total_zip_path),
            bucket=bucket,
            object_key=object_key,
            content_type="application/zip",
        )
        return OfflineDeliveryService._build_public_download_url(tos_config, object_key)

    @staticmethod
    def _build_total_zip_and_upload_sync(
        *,
        order_id: str,
        zip_packages: list,
        tos_config,
        local_delivery_dir: Optional[str] = None,
    ) -> Optional[str]:
        if not zip_packages:
            return None

        work_dir = Path(tempfile.mkdtemp(prefix=f"offline_total_{order_id}_"))
        try:
            local_zip_paths = OfflineDeliveryService._collect_local_task_zip_paths(
                local_delivery_dir=local_delivery_dir,
                zip_packages=zip_packages,
            )
            if local_zip_paths is None:
                local_zip_paths = (
                    OfflineDeliveryService._download_task_zip_packages_to_local(
                        order_id=order_id,
                        zip_packages=zip_packages,
                        tos_config=tos_config,
                        work_dir=work_dir,
                    )
                )

            return OfflineDeliveryService._build_total_zip_from_local_packages(
                order_id=order_id,
                local_zip_paths=local_zip_paths,
                tos_config=tos_config,
                work_dir=work_dir,
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @staticmethod
    async def _build_total_zip_and_upload(
        *,
        order_id: str,
        zip_packages: list,
        tos_config,
        local_delivery_dir: Optional[str] = None,
    ) -> Optional[str]:
        return await asyncio.to_thread(
            OfflineDeliveryService._build_total_zip_and_upload_sync,
            order_id=order_id,
            zip_packages=zip_packages,
            tos_config=tos_config,
            local_delivery_dir=local_delivery_dir,
        )

    @staticmethod
    async def _mark_processing(
        delivery_id: PydanticObjectId,
    ) -> Optional[OfflineDelivery]:
        now = datetime.now(timezone.utc)
        collection = OfflineDelivery.get_motor_collection()
        updated = await collection.find_one_and_update(
            {
                "_id": delivery_id,
                "status": "NORMAL",
                "delivery_status": {
                    "$in": [
                        OfflineDeliveryService.STATUS_PENDING,
                        OfflineDeliveryService.STATUS_FAILED,
                    ]
                },
            },
            {
                "$set": {
                    "delivery_status": OfflineDeliveryService.STATUS_PROCESSING,
                    "delivery_message": "后台正在打包",
                    "task_started_at": now,
                    "task_finished_at": None,
                    "updated_at": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            return None
        return OfflineDelivery.model_validate(updated)

    @staticmethod
    async def _run_delivery_job(delivery_id: PydanticObjectId) -> None:
        delivery_doc = await OfflineDeliveryService._mark_processing(delivery_id)
        if not delivery_doc:
            return

        try:
            records = await OfflineDeliveryRecord.find(
                {
                    "offline_delivery_id": delivery_id,
                    "tenant_id": delivery_doc.tenant_id,
                    "status": "NORMAL",
                }
            ).to_list()
            final_session_paths = [record.session_path for record in records]
            if not final_session_paths:
                finished_at = datetime.now(timezone.utc)
                delivery_doc.delivery_status = OfflineDeliveryService.STATUS_SUCCESS
                delivery_doc.delivery_message = "无可交付数据"
                delivery_doc.task_finished_at = finished_at
                delivery_doc.updated_at = finished_at
                await delivery_doc.save()
                return

            task_info_map: dict[str, dict[str, str]] = {}
            for record in records:
                if record.out_task_id not in task_info_map:
                    task_info_map[record.out_task_id] = {
                        "out_task_id": record.out_task_id,
                        "name": record.task_name,
                    }
            task_info_list = list(task_info_map.values())

            tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
                delivery_doc.tenant_id,
                [item["out_task_id"] for item in task_info_list],
            )
            tos_result = await asyncio.to_thread(
                tos_delivery2,
                delivery_doc.order_id,
                final_session_paths,
                tos_config,
                task_info_list,
                False,
            )
            if not tos_result.get("success"):
                raise RuntimeError(
                    f"线下交付打包失败: {tos_result.get('msg', '未知错误')}"
                )

            delivery_result: DeliveryResult = (
                DeliveryService._build_delivery_result_from_zip(tos_result)
            )
            download_url = await OfflineDeliveryService._build_total_zip_and_upload(
                order_id=delivery_doc.order_id,
                zip_packages=delivery_result.zip_packages or [],
                tos_config=tos_config,
                local_delivery_dir=tos_result.get("local_path"),
            )
            if not download_url and delivery_result.zip_packages:
                download_url = delivery_result.zip_packages[0].cdn_url

            finished_at = datetime.now(timezone.utc)
            delivery_doc.delivery_result = delivery_result
            delivery_doc.download_url = download_url
            delivery_doc.delivery_status = OfflineDeliveryService.STATUS_SUCCESS
            delivery_doc.delivery_message = "交付包已生成"
            delivery_doc.task_finished_at = finished_at
            delivery_doc.updated_at = finished_at
            await delivery_doc.save()
        except Exception as e:
            failed_doc = await OfflineDelivery.get(delivery_id)
            if failed_doc:
                finished_at = datetime.now(timezone.utc)
                failed_doc.delivery_status = OfflineDeliveryService.STATUS_FAILED
                failed_doc.delivery_message = str(e)
                failed_doc.task_finished_at = finished_at
                failed_doc.updated_at = finished_at
                await failed_doc.save()
        finally:
            shutil.rmtree(LOCAL_WORK_DIR / delivery_doc.order_id, ignore_errors=True)

    @staticmethod
    async def create(
        tenant_id: PydanticObjectId,
        request: OfflineDeliveryCreateRequest,
        created_by: Optional[str],
        background_tasks: BackgroundTasks,
    ) -> OfflineDeliveryRead:
        preview, task_plans, selected_session_paths_by_task, final_session_paths = (
            await OfflineDeliveryService._build_preview_payload(tenant_id, request)
        )
        order_id = OfflineDeliveryService._generate_order_id()

        delivery_doc = OfflineDelivery(
            order_id=order_id,
            tenant_id=tenant_id,
            company=request.company,
            mobile=request.mobile,
            email=request.email,
            task_plans=task_plans,
            planned_total_count=preview.planned_total_count,
            filtered_count=preview.filtered_count,
            valid_total_count=preview.valid_total_count,
            history_order_ids=request.history_order_ids,
            delivery_status=OfflineDeliveryService.STATUS_PENDING,
            delivery_message="订单已创建，等待后台处理",
            status="NORMAL",
            created_by=created_by,
        )
        await delivery_doc.insert()

        if final_session_paths:
            task_plan_by_out_task_id = {plan.out_task_id: plan for plan in task_plans}
            records = []
            for out_task_id, paths in selected_session_paths_by_task.items():
                plan = task_plan_by_out_task_id[out_task_id]
                for session_path in paths:
                    records.append(
                        OfflineDeliveryRecord(
                            offline_delivery_id=delivery_doc.id,
                            order_id=order_id,
                            tenant_id=tenant_id,
                            task_id=plan.task_id,
                            out_task_id=plan.out_task_id,
                            task_name=plan.task_name,
                            scene_name=plan.scene_name,
                            session_path=session_path,
                            status="NORMAL",
                        )
                    )
            if records:
                await OfflineDeliveryRecord.insert_many(records)
                background_tasks.add_task(
                    OfflineDeliveryService._run_delivery_job, delivery_doc.id
                )
        else:
            finished_at = datetime.now(timezone.utc)
            delivery_doc.delivery_status = OfflineDeliveryService.STATUS_SUCCESS
            delivery_doc.delivery_message = "去重后无可交付数据"
            delivery_doc.task_finished_at = finished_at
            delivery_doc.updated_at = finished_at
            await delivery_doc.save()

        return OfflineDeliveryRead.model_validate(delivery_doc)

    @staticmethod
    async def get_by_id(
        delivery_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> OfflineDeliveryRead:
        doc = await OfflineDelivery.find_one(
            {"_id": delivery_id, "tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        )
        if not doc:
            raise HTTPException(status_code=404, detail="线下交付订单不存在")
        return OfflineDeliveryRead.model_validate(doc)

    @staticmethod
    async def get_by_order_id(
        order_id: str, tenant_id: PydanticObjectId
    ) -> OfflineDeliveryRead:
        doc = await OfflineDelivery.find_one(
            {"order_id": order_id, "tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        )
        if not doc:
            raise HTTPException(status_code=404, detail="线下交付订单不存在")
        return OfflineDeliveryRead.model_validate(doc)

    @staticmethod
    async def list_deliveries(
        tenant_id: PydanticObjectId,
        *,
        current: int = 1,
        size: int = 20,
        company: Optional[str] = None,
        mobile: Optional[str] = None,
        order_id: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> PaginationModel[OfflineDeliveryRead]:
        filter_dict: dict[str, Any] = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        if company and company.strip():
            filter_dict["company"] = {
                "$regex": company.strip(),
                "$options": "i",
            }
        if mobile and mobile.strip():
            filter_dict["mobile"] = mobile.strip()
        if order_id and order_id.strip():
            filter_dict["order_id"] = {
                "$regex": order_id.strip(),
                "$options": "i",
            }
        if created_by and created_by.strip():
            filter_dict["created_by"] = created_by.strip()

        total = await OfflineDelivery.find(filter_dict).count()
        docs = (
            await OfflineDelivery.find(filter_dict)
            .sort(-OfflineDelivery.created_at)
            .skip(size * (current - 1))
            .limit(size)
            .to_list()
        )
        items = [OfflineDeliveryRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def list_records(
        delivery_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        *,
        current: int = 1,
        size: int = 50,
        out_task_id: Optional[str] = None,
    ) -> PaginationModel[OfflineDeliveryRecordRead]:
        base_delivery = await OfflineDelivery.find_one(
            {"_id": delivery_id, "tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        )
        if not base_delivery:
            raise HTTPException(status_code=404, detail="线下交付订单不存在")

        filter_dict: dict[str, Any] = {
            "offline_delivery_id": delivery_id,
            "tenant_id": tenant_id,
            "status": "NORMAL",
        }
        if out_task_id and out_task_id.strip():
            filter_dict["out_task_id"] = out_task_id.strip()
        total = await OfflineDeliveryRecord.find(filter_dict).count()
        docs = (
            await OfflineDeliveryRecord.find(filter_dict)
            .sort(-OfflineDeliveryRecord.created_at)
            .skip(size * (current - 1))
            .limit(size)
            .to_list()
        )
        items = [OfflineDeliveryRecordRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)
