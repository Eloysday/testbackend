import asyncio
import random
import shutil
import string
from datetime import datetime, timezone
from typing import Any, Optional

from beanie import PydanticObjectId
from fastapi import BackgroundTasks, HTTPException, status
from pymongo import ReturnDocument

from app.models.data_collection_stats import TaskStats
from app.models.data import Data
from app.models.delivery import (
    DeliveryFailedZipResult,
    DeliveryResult,
    DeliveryZipResult,
)
from app.models.offline_delivery import (
    OfflineDelivery,
    OfflineDeliveryRecord,
    OfflineDeliveryTaskPlan,
)
from app.models.scene import Scene
from app.models.task import Task
from app.models.user import User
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
        out_task_id: Optional[str] = None,
        name: Optional[str] = None,
        scene_name: Optional[str] = None,
    ) -> PaginationModel[OfflineDeliveryTaskListItem]:
        stats_match_stage: dict[str, Any] = {
            "tenant_id": tenant_id,
            "current_evaluate_pass_data_count": {"$gt": 0},
        }
        out_task_keyword = (out_task_id or "").strip()
        name_keyword = (name or "").strip()
        scene_name_keyword = (scene_name or "").strip()

        pipeline = [
            {"$match": stats_match_stage},
            {
                "$lookup": {
                    "from": Task.Settings.name,
                    "let": {
                        "stats_task_id": "$task_id",
                        "stats_tenant_id": "$tenant_id",
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$eq": ["$_id", "$$stats_task_id"]},
                                        {"$eq": ["$tenant_id", "$$stats_tenant_id"]},
                                        {"$ne": ["$status", "DELETE"]},
                                    ]
                                },
                            }
                        },
                        *(
                            [
                                {
                                    "$match": {
                                        "out_task_id": {
                                            "$regex": out_task_keyword,
                                            "$options": "i",
                                        }
                                    }
                                }
                            ]
                            if out_task_keyword
                            else []
                        ),
                        *(
                            [
                                {
                                    "$match": {
                                        "name": {
                                            "$regex": name_keyword,
                                            "$options": "i",
                                        }
                                    }
                                }
                            ]
                            if name_keyword
                            else []
                        ),
                    ],
                    "as": "task_docs",
                }
            },
            {"$unwind": "$task_docs"},
            {
                "$lookup": {
                    "from": Scene.Settings.name,
                    "let": {
                        "scene_code": "$task_docs.scene_type",
                        "current_tenant_id": "$task_docs.tenant_id",
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$eq": ["$code", "$$scene_code"]},
                                        {
                                            "$eq": [
                                                "$tenant_id",
                                                "$$current_tenant_id",
                                            ]
                                        },
                                        {"$ne": ["$status", "DELETE"]},
                                    ]
                                }
                            }
                        }
                    ],
                    "as": "scene_docs",
                }
            },
            {
                "$addFields": {
                    "scene_name": {
                        "$ifNull": [{"$arrayElemAt": ["$scene_docs.name", 0]}, None]
                    },
                }
            },
            *(
                [
                    {
                        "$match": {
                            "scene_name": {
                                "$regex": scene_name_keyword,
                                "$options": "i",
                            }
                        }
                    }
                ]
                if scene_name_keyword
                else []
            ),
            {
                "$project": {
                    "_id": 0,
                    "task_id": 1,
                    "out_task_id": "$task_docs.out_task_id",
                    "name": "$task_docs.name",
                    "scene_name": 1,
                    "current_evaluate_pass_data_count": 1,
                    "created_at": "$task_docs.created_at",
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

        aggregation_result = await TaskStats.aggregate(pipeline).to_list(length=1)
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
        created_by_keyword = (created_by or "").strip()
        search_conditions = []
        if company and company.strip():
            search_conditions.append({"company": company.strip()})
        if mobile and mobile.strip():
            search_conditions.append({"mobile": mobile.strip()})
        if default_company and default_company.strip():
            search_conditions.append({"company": default_company.strip()})
        if default_mobile and default_mobile.strip():
            search_conditions.append({"mobile": default_mobile.strip()})
        if search_conditions:
            match_stage["$or"] = search_conditions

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
                "$lookup": {
                    "from": User.Settings.name,
                    "localField": "created_by",
                    "foreignField": "email",
                    "as": "creator_docs",
                }
            },
            {
                "$addFields": {
                    "id": "$_id",
                    "creator_nickname": {
                        "$ifNull": [
                            {"$arrayElemAt": ["$creator_docs.nickname", 0]},
                            None,
                        ]
                    },
                    "created_by": {
                        "$ifNull": [
                            {"$arrayElemAt": ["$creator_docs.nickname", 0]},
                            "$created_by",
                        ]
                    },
                }
            },
            *(
                [
                    {
                        "$match": {
                            "$or": [
                                {
                                    "creator_nickname": {
                                        "$regex": created_by_keyword,
                                        "$options": "i",
                                    }
                                },
                                {
                                    "created_by": {
                                        "$regex": created_by_keyword,
                                        "$options": "i",
                                    }
                                },
                            ]
                        }
                    }
                ]
                if created_by_keyword
                else []
            ),
            {
                "$project": {
                    "_id": 0,
                    "id": "$_id",
                    "order_id": 1,
                    "company": 1,
                    "mobile": 1,
                    "task_names": 1,
                    "valid_total_count": 1,
                    "estimated_total_amount": 1,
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
    async def _build_pricing_stats(
        tenant_id: PydanticObjectId,
        selected_session_paths_by_task: dict[str, list[str]],
    ) -> dict[str, float | int]:
        if not selected_session_paths_by_task:
            return {
                "valid_total_count": 0,
                "estimated_total_amount": 0.0,
            }

        selected_session_paths: list[str] = []
        for paths in selected_session_paths_by_task.values():
            selected_session_paths.extend(paths)
        normalized_session_paths = list(dict.fromkeys(selected_session_paths))

        if not normalized_session_paths:
            return {
                "valid_total_count": 0,
                "estimated_total_amount": 0.0,
            }

        pipeline = [
            {
                "$match": {
                    "tenant_id": tenant_id,
                    "status": "NORMAL",
                    "session_path": {"$in": normalized_session_paths},
                }
            },
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_docs",
                }
            },
            {
                "$addFields": {
                    "duration_value": {"$ifNull": ["$duration", 0]},
                    "arm_count_value": {
                        "$ifNull": [{"$arrayElemAt": ["$task_docs.arm_count", 0]}, 1]
                    },
                }
            },
            {
                "$addFields": {
                    "base_price": {
                        "$switch": {
                            "branches": [
                                {
                                    "case": {"$lte": ["$duration_value", 10]},
                                    "then": 0.66,
                                },
                                {
                                    "case": {"$lte": ["$duration_value", 30]},
                                    "then": 0.78,
                                },
                                {
                                    "case": {"$lte": ["$duration_value", 50]},
                                    "then": 0.99,
                                },
                            ],
                            "default": {
                                "$add": [
                                    0.99,
                                    {
                                        "$multiply": [
                                            {
                                                "$ceil": {
                                                    "$divide": [
                                                        {
                                                            "$max": [
                                                                0,
                                                                {
                                                                    "$subtract": [
                                                                        "$duration_value",
                                                                        50,
                                                                    ]
                                                                },
                                                            ]
                                                        },
                                                        20,
                                                    ]
                                                }
                                            },
                                            0.21,
                                        ]
                                    },
                                ]
                            },
                        }
                    },
                    "arm_factor": {"$cond": [{"$eq": ["$arm_count_value", 2]}, 1.8, 1]},
                }
            },
            {
                "$addFields": {
                    "item_amount": {"$multiply": ["$base_price", "$arm_factor"]}
                }
            },
            {
                "$group": {
                    "_id": None,
                    "valid_total_count": {"$sum": 1},
                    "data_total_amount": {"$sum": "$item_amount"},
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "valid_total_count": 1,
                    "data_total_amount": {"$round": ["$data_total_amount", 2]},
                }
            },
        ]

        result = await Data.aggregate(pipeline).to_list(length=1)
        row = result[0] if result else {}
        valid_total_count = int(row.get("valid_total_count", 0) or 0)
        traffic_fee_value = round(valid_total_count * 0.1, 2)
        data_total_amount = round(float(row.get("data_total_amount", 0) or 0), 2)
        estimated_total_amount = round(data_total_amount + traffic_fee_value, 2)
        return {
            "valid_total_count": valid_total_count,
            "estimated_total_amount": estimated_total_amount,
        }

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

        pricing_stats = await OfflineDeliveryService._build_pricing_stats(
            tenant_id=tenant_id,
            selected_session_paths_by_task=selected_session_paths_by_task,
        )

        preview = OfflineDeliveryPreviewRead(
            company=request.company,
            mobile=request.mobile,
            email=request.email,
            estimated_total_amount=float(pricing_stats["estimated_total_amount"]),
            history_order_ids=request.history_order_ids,
            planned_total_count=planned_total_count,
            filtered_count=filtered_count,
            valid_total_count=int(pricing_stats["valid_total_count"]),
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
            session_taskid_map = {
                record.session_path.rstrip("/"): record.out_task_id
                for record in records
            }

            tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
                delivery_doc.tenant_id,
                [item["out_task_id"] for item in task_info_list],
            )
            loop = asyncio.get_running_loop()

            def task_result_callback(task_result: dict[str, Any]) -> None:
                future = asyncio.run_coroutine_threadsafe(
                    OfflineDeliveryService._persist_zip_task_result(
                        delivery_id, task_result
                    ),
                    loop,
                )
                future.result()

            tos_result = await asyncio.to_thread(
                tos_delivery2,
                delivery_doc.order_id,
                final_session_paths,
                tos_config,
                task_info_list,
                True,
                task_result_callback,
                session_taskid_map,
            )
            if not tos_result.get("success"):
                raise RuntimeError(
                    f"线下交付打包失败: {tos_result.get('msg', '未知错误')}"
                )

            delivery_result: DeliveryResult = (
                DeliveryService._build_delivery_result_from_zip(tos_result)
            )
            failed_task_errors = DeliveryService._get_failed_package_errors(tos_result)

            finished_at = datetime.now(timezone.utc)
            latest_doc = await OfflineDelivery.get(delivery_id)
            if latest_doc:
                delivery_doc = latest_doc
            delivery_doc.delivery_result = delivery_result
            if failed_task_errors:
                delivery_doc.delivery_status = OfflineDeliveryService.STATUS_FAILED
                delivery_doc.delivery_message = (
                    f"交付部分成功，失败任务数={len(failed_task_errors)}"
                )
            else:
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
    def _get_offline_delivery_task_name(
        delivery: OfflineDelivery, out_task_id: str
    ) -> str:
        for task_plan in delivery.task_plans or []:
            if task_plan.out_task_id == out_task_id:
                return task_plan.task_name
        return out_task_id

    @staticmethod
    async def _persist_zip_task_result(
        delivery_id: PydanticObjectId,
        task_result: dict[str, Any],
    ) -> None:
        """持久化线下交付单个任务包结果，和线上打包交付保持同一回写节奏。"""
        taskid = task_result.get("taskid")
        if not taskid:
            return

        delivery = await OfflineDelivery.get(delivery_id)
        if not delivery:
            return

        now = datetime.now(timezone.utc)
        record_filter = {
            "offline_delivery_id": delivery_id,
            "out_task_id": taskid,
            "status": "NORMAL",
        }
        result = DeliveryService._normalize_delivery_result(delivery.delivery_result)
        result.zip_packages = [
            item for item in (result.zip_packages or []) if item.out_task_id != taskid
        ]
        result.failed_packages = [
            item
            for item in (result.failed_packages or [])
            if item.out_task_id != taskid
        ]

        if task_result.get("success"):
            await OfflineDeliveryRecord.find(record_filter).update_many(
                {
                    "$set": {
                        "delivery_status": "published",
                        "published_at": now,
                        "tos_error": None,
                    }
                }
            )
            result.zip_packages.append(
                DeliveryZipResult(
                    out_task_id=taskid,
                    filename=task_result.get("filename") or f"{taskid}.zip",
                    name=task_result.get("name")
                    or OfflineDeliveryService._get_offline_delivery_task_name(
                        delivery, taskid
                    ),
                    cdn_url=task_result.get("cdn_url") or "",
                    size_mb=round((task_result.get("size") or 0) / 1024 / 1024, 2),
                    session_count=task_result.get("session_count") or 0,
                    file_count=task_result.get("file_count") or 0,
                )
            )
        else:
            error = task_result.get("error") or "任务包交付失败"
            await OfflineDeliveryRecord.find(record_filter).update_many(
                {
                    "$set": {
                        "delivery_status": "tos_failed",
                        "tos_error": error,
                        "failed_at": now,
                    }
                }
            )
            result.failed_packages.append(
                DeliveryFailedZipResult(
                    out_task_id=taskid,
                    filename=task_result.get("filename") or f"{taskid}.zip",
                    name=task_result.get("name")
                    or OfflineDeliveryService._get_offline_delivery_task_name(
                        delivery, taskid
                    ),
                    size_mb=round((task_result.get("size") or 0) / 1024 / 1024, 2),
                    error=error,
                )
            )

        DeliveryService._refresh_delivery_result_summary(result)
        delivery.delivery_result = result
        delivery.updated_at = now
        await delivery.save()

    @staticmethod
    async def create(
        tenant_id: PydanticObjectId,
        request: OfflineDeliveryCreateRequest,
        created_by: Optional[str],
        background_tasks: BackgroundTasks,
    ) -> OfflineDeliveryRead:
        (
            preview,
            task_plans,
            selected_session_paths_by_task,
            final_session_paths,
        ) = await OfflineDeliveryService._build_preview_payload(tenant_id, request)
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
            estimated_total_amount=preview.estimated_total_amount,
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

        return await OfflineDeliveryService._build_offline_delivery_read(delivery_doc)

    @staticmethod
    async def _build_offline_delivery_read(
        doc: OfflineDelivery,
    ) -> OfflineDeliveryRead:
        payload = doc.model_dump()
        payload["id"] = doc.id

        created_by = (doc.created_by or "").strip()
        if created_by:
            creator = await User.find_one({"email": created_by})
            if creator and creator.nickname:
                payload["created_by"] = creator.nickname

        return OfflineDeliveryRead.model_validate(payload)

    @staticmethod
    async def get_by_id(
        delivery_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> OfflineDeliveryRead:
        doc = await OfflineDelivery.find_one(
            {"_id": delivery_id, "tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        )
        if not doc:
            raise HTTPException(status_code=404, detail="线下交付订单不存在")
        return await OfflineDeliveryService._build_offline_delivery_read(doc)

    @staticmethod
    async def get_by_order_id(
        order_id: str, tenant_id: PydanticObjectId
    ) -> OfflineDeliveryRead:
        doc = await OfflineDelivery.find_one(
            {"order_id": order_id, "tenant_id": tenant_id, "status": {"$ne": "DELETE"}}
        )
        if not doc:
            raise HTTPException(status_code=404, detail="线下交付订单不存在")
        return await OfflineDeliveryService._build_offline_delivery_read(doc)

    @staticmethod
    async def list_deliveries(
        tenant_id: PydanticObjectId,
        *,
        current: int = 1,
        size: int = 20,
        company: Optional[str] = None,
        mobile: Optional[str] = None,
        order_id: Optional[str] = None,
        email: Optional[str] = None,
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
        if email and email.strip():
            filter_dict["email"] = {
                "$regex": email.strip(),
                "$options": "i",
            }
        created_by_keyword = (created_by or "").strip()

        pipeline = [
            {"$match": filter_dict},
            {
                "$lookup": {
                    "from": User.Settings.name,
                    "localField": "created_by",
                    "foreignField": "email",
                    "as": "creator_docs",
                }
            },
            {
                "$addFields": {
                    "id": "$_id",
                    "creator_nickname": {
                        "$ifNull": [
                            {"$arrayElemAt": ["$creator_docs.nickname", 0]},
                            None,
                        ]
                    },
                    "created_by": {
                        "$ifNull": [
                            {"$arrayElemAt": ["$creator_docs.nickname", 0]},
                            "$created_by",
                        ]
                    },
                }
            },
            *(
                [
                    {
                        "$match": {
                            "$or": [
                                {
                                    "creator_nickname": {
                                        "$regex": created_by_keyword,
                                        "$options": "i",
                                    }
                                },
                                {
                                    "created_by": {
                                        "$regex": created_by_keyword,
                                        "$options": "i",
                                    }
                                },
                            ]
                        }
                    }
                ]
                if created_by_keyword
                else []
            ),
            {
                "$project": {
                    "_id": 0,
                    "id": 1,
                    "order_id": 1,
                    "tenant_id": 1,
                    "company": 1,
                    "mobile": 1,
                    "email": 1,
                    "task_plans": 1,
                    "planned_total_count": 1,
                    "filtered_count": 1,
                    "valid_total_count": 1,
                    "estimated_total_amount": 1,
                    "history_order_ids": 1,
                    "delivery_status": 1,
                    "delivery_message": 1,
                    "delivery_result": 1,
                    "task_started_at": 1,
                    "task_finished_at": 1,
                    "status": 1,
                    "created_by": 1,
                    "created_at": 1,
                    "updated_at": 1,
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
