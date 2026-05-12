import asyncio
import random
import shutil
import string
import tempfile
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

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

    @staticmethod
    def _generate_order_id() -> str:
        beijing_now = datetime.now()
        random_suffix = "".join(
            random.choices(string.ascii_uppercase + string.digits, k=4)
        )
        return (
            f"{OfflineDeliveryService.ORDER_PREFIX}"
            f"{beijing_now.strftime('%Y%m%d%H%M%S')}{random_suffix}"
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
            {"tenant_id": tenant_id, "code": {"$in": codes}, "status": {"$ne": "DELETE"}}
        ).to_list()
        return {scene.code: scene.name for scene in scenes}

    @staticmethod
    async def _load_history_session_paths(
        tenant_id: PydanticObjectId, history_order_ids: list[str]
    ) -> set[str]:
        if not history_order_ids:
            return set()
        records = await OfflineDeliveryRecord.find(
            {
                "tenant_id": tenant_id,
                "order_id": {"$in": history_order_ids},
                "status": "NORMAL",
            }
        ).to_list()
        return {record.session_path for record in records}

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
                detail=f"以下任务不存在或不属于当前组织: {', '.join(missing_ids)}",
            )

        scene_name_map = await OfflineDeliveryService._load_scene_name_map(
            tenant_id,
            [
                getattr(task_map[item.task_id], "scene_type", None)
                for item in request.tasks
            ],
        )
        history_session_paths = await OfflineDeliveryService._load_history_session_paths(
            tenant_id, request.history_order_ids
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

            candidate_paths = await DataService.find_pass_data_by_out_task_id(
                out_task_id=out_task_id,
                tenant_id=tenant_id,
                limit=item.planned_count,
            )
            selected_paths = candidate_paths[: item.planned_count]

            # session_path去重过滤，过滤掉的有效数据存入deduped_paths准备交付
            deduped_paths = [
                path for path in selected_paths if path not in history_session_paths
            ]

            task_scene_name = scene_name_map.get(task.scene_type, None)
            per_task_filtered = len(selected_paths) - len(deduped_paths)
            task_results.append(
                OfflineDeliveryPreviewTaskResult(
                    task_id=task.id,
                    out_task_id=out_task_id,
                    task_name=task.name,
                    scene_name=task_scene_name,
                    planned_count=len(selected_paths),
                    filtered_count=per_task_filtered,
                    valid_count=len(deduped_paths),
                )
            )
            task_plans.append(
                OfflineDeliveryTaskPlan(
                    task_id=task.id,
                    out_task_id=out_task_id,
                    task_name=task.name,
                    scene_name=task_scene_name,
                    planned_count=len(selected_paths),
                )
            )
            selected_session_paths_by_task[out_task_id] = deduped_paths
            final_session_paths.extend(deduped_paths)
            planned_total_count += len(selected_paths)
            filtered_count += per_task_filtered
            valid_total_count += len(deduped_paths)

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
    async def _build_total_zip_and_upload(
        *,
        tenant_id: PydanticObjectId,
        order_id: str,
        zip_packages: list,
        tos_config,
    ) -> Optional[str]:
        if not zip_packages:
            return None
        work_dir = Path(tempfile.mkdtemp(prefix=f"offline_total_{order_id}_"))
        try:
            total_zip_path = work_dir / f"{order_id}.zip"
            with zipfile.ZipFile(total_zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                for package in zip_packages:
                    filename = package.filename or f"{package.out_task_id}.zip"
                    object_key = None
                    if tos_config.storage_type == TOSConfigService.STORAGE_TYPE_OSS:
                        base = (tos_config.oss_cdn or "").rstrip("/")
                        prefix = (tos_config.oss_dis_bucket_prefix or "").strip("/")
                        bucket = tos_config.oss_dis_bucket
                    else:
                        base = (tos_config.tos_cdn or "").rstrip("/")
                        prefix = (tos_config.tos_dis_bucket_prefix or "").strip("/")
                        bucket = tos_config.tos_dis_bucket
                    if base and package.cdn_url.startswith(base + "/"):
                        object_key = package.cdn_url[len(base) + 1 :]
                    if not object_key:
                        object_key = (
                            f"{prefix}/{order_id}/{filename}"
                            if prefix
                            else f"{order_id}/{filename}"
                        )

                    local_zip = work_dir / filename
                    await StorageService.download_object_to_local(
                        tenant_id=tenant_id,
                        bucket=bucket,
                        object_key=object_key,
                        output_path=local_zip,
                    )
                    zipf.write(local_zip, arcname=filename)

            if tos_config.storage_type == TOSConfigService.STORAGE_TYPE_OSS:
                bucket = tos_config.oss_dis_bucket
                prefix = (tos_config.oss_dis_bucket_prefix or "").strip("/")
            else:
                bucket = tos_config.tos_dis_bucket
                prefix = (tos_config.tos_dis_bucket_prefix or "").strip("/")
            object_key = f"{prefix}/{order_id}/{order_id}.zip" if prefix else f"{order_id}/{order_id}.zip"
            await StorageService.upload_local_file(
                tenant_id=tenant_id,
                local_path=str(total_zip_path),
                bucket=bucket,
                object_key=object_key,
                content_type="application/zip",
            )
            return OfflineDeliveryService._build_public_download_url(
                tos_config, object_key
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @staticmethod
    async def create(
        tenant_id: PydanticObjectId,
        request: OfflineDeliveryCreateRequest,
        created_by: Optional[str],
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

                tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
                    tenant_id,
                    [plan.out_task_id for plan in task_plans],
                )
                task_info_list = [
                    {"out_task_id": plan.out_task_id, "name": plan.task_name}
                    for plan in task_plans
                ]
                tos_result = await asyncio.to_thread(
                    tos_delivery2,
                    order_id,
                    final_session_paths,
                    tos_config,
                    task_info_list,
                    False,
                )
                if not tos_result.get("success"):
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail=f"线下交付打包失败: {tos_result.get('msg', '未知错误')}",
                    )

                delivery_result: DeliveryResult = (
                    DeliveryService._build_delivery_result_from_zip(tos_result)
                )
                download_url = await OfflineDeliveryService._build_total_zip_and_upload(
                    tenant_id=tenant_id,
                    order_id=order_id,
                    zip_packages=delivery_result.zip_packages or [],
                    tos_config=tos_config,
                )
                if not download_url and delivery_result.zip_packages:
                    download_url = delivery_result.zip_packages[0].cdn_url

                delivery_doc.delivery_result = delivery_result
                delivery_doc.download_url = download_url
                delivery_doc.updated_at = datetime.now(timezone.utc)
                await delivery_doc.save()

                shutil.rmtree(LOCAL_WORK_DIR / order_id, ignore_errors=True)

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
