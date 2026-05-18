from typing import List, Optional, Dict
from beanie import PydanticObjectId
from datetime import datetime, date, timezone, timedelta
from fastapi import HTTPException, status, BackgroundTasks
from pymongo.errors import BulkWriteError
import asyncio
import traceback
import re

from app.models.delivery import (
    Delivery,
    DeliveryRecord,
    DeliveryProduct,
    DeliveryResult,
    DeliveryZipResult,
    DeliveryFailedZipResult,
)
from app.schemas.delivery_schema import (
    DeliveryCreate,
    DeliveryRead,
    DeliveryUpdate,
    DeliveryRecordRead,
    DeliveryPreview,
    ProductPreview,
    DeliveryPreviewRequest,
)
from app.schemas.response import PaginationModel
from app.services.data_service import DataService
from app.services.tos_config_service import TOSConfigService
from app.core.logging_config import logger
from concurrent.futures import ThreadPoolExecutor
from app.utils.tos_util import tos_delivery
from app.utils.tos_util2 import tos_delivery2
from app.utils.utc_util import date_to_utc_start, date_to_utc_end

# TOS发布线程池
TOS_THREAD_POOL = ThreadPoolExecutor(max_workers=20)
MAX_DELIVERY_REMARK_READ_LENGTH = 5000
INTERRUPTED_DELIVERY_RETRY_ERROR = "交付任务异常中断，等待重试"


class DeliveryService:
    @staticmethod
    async def create_delivery(create_data: DeliveryCreate) -> DeliveryRead:
        """创建交付订单（仅保存元数据，状态：pending）"""
        existing = await Delivery.find_one(
            Delivery.order_id == create_data.order_id,
            Delivery.tenant_id == create_data.tenant_id,
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"订单 {create_data.order_id} 已存在",
            )

        delivery_doc = Delivery(**create_data.model_dump(exclude_none=True))
        await delivery_doc.insert()

        logger.info(
            f"创建交付订单 {delivery_doc.id} (order_id={create_data.order_id}), "
            f"理论数据量: {sum(p.count for p in create_data.products)}"
        )

        return DeliveryRead.model_validate(delivery_doc)

    @staticmethod
    async def execute_delivery(
        delivery_id: PydanticObjectId,
        background_tasks: BackgroundTasks,
        email: str,
        is_zip: bool = False,
    ) -> DeliveryRead:
        """触发交付执行（后台任务）"""
        delivery = await Delivery.get(delivery_id)
        if not delivery:
            raise HTTPException(404, "交付订单不存在")

        if delivery.delivery_status not in ["pending", "failed"]:
            raise HTTPException(400, f"当前状态 {delivery.delivery_status} 不允许执行")

        # 检查是否正在执行（防并发）
        if delivery.delivery_status == "running":
            if delivery.start_time and (
                datetime.now(timezone.utc) - delivery.start_time < timedelta(minutes=30)
            ):
                raise HTTPException(409, "该订单正在执行中，请勿重复操作")

        delivery.delivery_status = "running"
        delivery.start_time = datetime.now(timezone.utc)
        delivery.executed_by = email
        await delivery.save()

        logger.info(f"交付订单 {delivery_id} 开始后台执行，操作人: {email}")

        background_tasks.add_task(
            DeliveryService._background_execute, delivery_id, email, is_zip
        )

        return DeliveryRead.model_validate(delivery)

    @staticmethod
    async def _background_execute(
        delivery_id: PydanticObjectId, email: str, is_zip: bool = False
    ):
        """
        后台执行实际交付逻辑（状态机模式）
        1. 写入 DeliveryRecord（状态：pending）
        2. 执行 TOS 发布
        3. 根据 TOS 结果更新状态（published/tos_failed）
        """
        try:
            delivery = await Delivery.get(delivery_id)
            if not delivery:
                logger.error(f"后台任务找不到订单 {delivery_id}")
                return

            # 检查去重字段
            dedup_field = delivery.deduplication_field
            dedup_value = delivery.deduplication_value

            all_record_ids = []  # 记录所有写入的Record ID
            total_delivered = 0
            product_results = []

            # 阶段1：写入所有记录（状态：pending）
            logger.info(f"订单 {delivery_id} 阶段1：写入 DeliveryRecord（pending）")

            for product in delivery.products:
                try:
                    # 关键修复1：先查询该客户已交付数量（用于计算需要查多少）
                    if dedup_field and dedup_value:
                        match_conditions = {
                            "tenant_id": delivery.tenant_id,
                            "out_task_id": product.out_task_id,
                            dedup_field: {"$in": dedup_value},
                        }
                        existing_delivered = await DeliveryRecord.find(
                            match_conditions
                        ).count()
                    else:
                        existing_delivered = 0
                    # 关键修复2：查询足够多的数据：需要的数量 + 已交付数量 + 缓冲
                    need_to_query = product.count + existing_delivered + 100
                    # 获取候选数据
                    candidate_paths = await DataService.find_pass_data_by_out_task_id(
                        out_task_id=product.out_task_id,
                        tenant_id=delivery.tenant_id,
                        limit=need_to_query,
                    )
                    if not candidate_paths:
                        product_results.append(
                            {
                                "out_task_id": product.out_task_id,
                                "name": product.name,
                                "requested": product.count,
                                "delivered": 0,
                                "skipped": 0,
                                "message": "无可用数据",
                            }
                        )
                        continue

                    # logger.info(f"{product.out_task_id} candidate_paths {len(candidate_paths)}")

                    # 去重写入（TOS发布状态为 pending）
                    stats = await DeliveryService._deliver_paths_with_dedup(
                        delivery=delivery,
                        product=product,
                        dedup_field=dedup_field,
                        dedup_value=dedup_value,
                        candidate_paths=candidate_paths,
                        initial_status="pending",  # 初始TOS发布状态
                        max_deliver=product.count,
                    )

                    if stats.get("record_ids"):
                        all_record_ids.extend(stats["record_ids"])
                        total_delivered += stats["delivered"]

                    logger.info(
                        f"{product.out_task_id} candidate_paths {len(stats.get('record_ids'))}"
                    )

                    product_results.append(
                        {
                            "out_task_id": product.out_task_id,
                            "name": product.name,
                            "requested": product.count,
                            **stats,
                        }
                    )

                except Exception as e:
                    logger.error(
                        f"产品 {product.out_task_id} 处理失败: {e}\n{traceback.format_exc()}"
                    )
                    product_results.append(
                        {
                            "out_task_id": product.out_task_id,
                            "name": product.name,
                            "error": str(e),
                        }
                    )

            # 如果没有写入任何记录，直接标记失败
            if not all_record_ids:
                delivery.delivery_status = "failed"
                delivery.finish_time = datetime.now(timezone.utc)
                delivery.remark = (
                    "无数据可交付: "
                    f"{DeliveryService._summarize_product_results(product_results)}"
                )
                await delivery.save()
                logger.warning(f"订单 {delivery_id} 无数据可交付")
                return

            # 阶段2：执行 TOS 发布（同步等待结果）
            logger.info(
                f"订单 {delivery_id} 阶段2：执行 TOS 发布（共 {len(all_record_ids)} 条）"
            )

            all_items = await DeliveryService._get_delivery_items_by_record_ids(
                all_record_ids
            )
            all_paths = [item["session_path"] for item in all_items]
            session_taskid_map = {
                item["session_path"].rstrip("/"): item["out_task_id"]
                for item in all_items
            }
            tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
                delivery.tenant_id,
                [product.out_task_id for product in delivery.products],
            )

            tos_success = False
            tos_error_msg = ""
            tos_success_msg = ""
            try:
                # 在线程池中执行并等待结果
                loop = asyncio.get_running_loop()
                if is_zip:
                    task_info_list = [
                        {"out_task_id": p.out_task_id, "name": p.name}
                        for p in delivery.products
                    ]

                    def task_result_callback(task_result: Dict):
                        future = asyncio.run_coroutine_threadsafe(
                            DeliveryService._persist_zip_task_result(
                                delivery_id, all_record_ids, task_result
                            ),
                            loop,
                        )
                        future.result()

                    tos_result = await loop.run_in_executor(
                        TOS_THREAD_POOL,
                        DeliveryService._sync_tos_delivery_zip,
                        str(delivery_id),
                        all_paths,
                        tos_config,
                        task_info_list,
                        task_result_callback,
                        session_taskid_map,
                    )
                else:
                    tos_result = await loop.run_in_executor(
                        TOS_THREAD_POOL,
                        DeliveryService._sync_tos_delivery,
                        str(delivery_id),
                        all_paths,
                        tos_config,
                    )

                if tos_result.get("success"):
                    tos_success = True
                    if is_zip:
                        tos_success_msg = f"cost_time {tos_result.get('total_time_sec')} complete_file_count {tos_result.get('success_files')} unexist_data_count {tos_result.get('failed_count')}"
                    else:
                        tos_success_msg = f"cost_time {tos_result.get('cost_time')} complete_file_count {tos_result.get('complete_count')} unexist_data_count {tos_result.get('unexist_data_count')}"
                    logger.success(f"订单 {delivery_id} TOS 发布成功")
                else:
                    tos_error_msg = tos_result.get("msg", "TOS返回失败")
                    logger.error(f"订单 {delivery_id} TOS 发布失败: {tos_error_msg}")

            except Exception as e:
                tos_error_msg = str(e)
                logger.error(f"订单 {delivery_id} TOS 执行异常: {e}")

            # 阶段3：根据 TOS 结果更新状态
            logger.info(f"订单 {delivery_id} 阶段3：更新状态（TOS结果: {tos_success}）")

            if tos_success:
                delivery.total_count = total_delivered
                if is_zip:
                    delivery.delivery_result = (
                        DeliveryService._build_delivery_result_from_zip(tos_result)
                    )
                    delivery.delivery_result_stage = "NORMAL"
                    failed_task_errors = DeliveryService._get_failed_package_errors(
                        tos_result
                    )
                    success_task_ids = {
                        item.get("taskid")
                        for item in tos_result.get("zip_packages", [])
                        if item.get("taskid")
                    }
                    if failed_task_errors:
                        await DeliveryService._mark_zip_delivery_records(
                            all_record_ids, success_task_ids, failed_task_errors
                        )
                        delivery.delivery_status = "failed"
                        delivery.remark = (
                            f"交付部分成功: {tos_success_msg}, "
                            f"失败商品数={len(failed_task_errors)}"
                        )
                    else:
                        await DeliveryRecord.find(
                            {"_id": {"$in": all_record_ids}}
                        ).update_many(
                            {
                                "$set": {
                                    "delivery_status": "published",
                                    "published_at": datetime.now(timezone.utc),
                                    "tos_error": None,
                                }
                            }
                        )
                        delivery.delivery_status = "success"
                        delivery.remark = f"交付成功: {tos_success_msg}"
                else:
                    await DeliveryRecord.find(
                        {"_id": {"$in": all_record_ids}}
                    ).update_many(
                        {
                            "$set": {
                                "delivery_status": "published",
                                "published_at": datetime.now(timezone.utc),
                                "tos_error": None,
                            }
                        }
                    )
                    delivery.delivery_status = "success"
                    delivery.remark = f"交付成功: {tos_success_msg}"

            else:
                # TOS 失败：更新所有记录为 tos_failed（可重试）
                latest_delivery = await Delivery.get(delivery_id)
                if latest_delivery:
                    delivery = latest_delivery
                await DeliveryRecord.find(
                    {
                        "_id": {"$in": all_record_ids},
                        "delivery_status": {"$ne": "published"},
                    }
                ).update_many(
                    {
                        "$set": {
                            "delivery_status": "tos_failed",
                            "tos_error": tos_error_msg,
                            "failed_at": datetime.now(timezone.utc),
                        }
                    }
                )

                delivery.delivery_status = "failed"
                delivery.total_count = total_delivered
                delivery.remark = (
                    f"TOS发布失败（可重试）: {tos_error_msg}, 详情: "
                    f"{DeliveryService._summarize_product_results(product_results)}"
                )

            delivery.finish_time = datetime.now(timezone.utc)
            await delivery.save()

            logger.info(
                f"订单 {delivery_id} 完成: 状态={delivery.delivery_status}, "
                f"数据量={total_delivered}, TOS={'成功' if tos_success else '失败'}"
            )

        except Exception as e:
            logger.error(f"后台交付异常 {delivery_id}: {e} {traceback.format_exc()}")
            delivery = await Delivery.get(delivery_id)
            if delivery:
                await DeliveryService._mark_pending_records_as_tos_failed(
                    delivery_id, INTERRUPTED_DELIVERY_RETRY_ERROR
                )
                delivery.delivery_status = "failed"
                delivery.finish_time = datetime.now(timezone.utc)
                delivery.remark = f"执行异常: {str(e)[:200]}"
                await delivery.save()

    @staticmethod
    async def _deliver_paths_with_dedup(
        delivery: Delivery,
        product: DeliveryProduct,
        dedup_field: Optional[str],
        dedup_value: Optional[List[str]],
        candidate_paths: List[str],
        initial_status: str = "pending",
        max_deliver: Optional[int] = None,
        batch_size: int = 500,
    ) -> Dict:
        """
        核心去重逻辑：写入 DeliveryRecord（带初始状态）
        返回包含 record_ids 用于后续状态更新
        """
        if not candidate_paths:
            return {
                "delivered": 0,
                "skipped": 0,
                "delivered_paths": [],
                "record_ids": [],
            }

        delivered_paths = []
        delivered_count = 0
        skipped_count = 0
        record_ids = []

        remaining_to_deliver = max_deliver or len(candidate_paths)

        for i in range(0, len(candidate_paths), batch_size):
            if remaining_to_deliver <= 0:
                break
            batch = candidate_paths[i : i + batch_size]

            # 查询已存在的记录
            if dedup_field and dedup_value:
                query_filter = {
                    "tenant_id": delivery.tenant_id,
                    "out_task_id": product.out_task_id,
                    "session_path": {"$in": batch},
                    dedup_field: {"$in": dedup_value},
                }

                existing_records = await DeliveryRecord.find(query_filter).to_list()
                existing_set = {r.session_path for r in existing_records}
            else:
                existing_set = set()
            # 过滤未交付的
            to_deliver = [p for p in batch if p not in existing_set]
            skipped_count += len(batch) - len(to_deliver)

            if not to_deliver:
                continue

            if len(to_deliver) > remaining_to_deliver:
                to_deliver = to_deliver[:remaining_to_deliver]

            # 构建记录（带初始TOS发布状态）
            records = [
                DeliveryRecord(
                    order_id=delivery.order_id,
                    delivery_id=delivery.id,
                    company=delivery.company,
                    mobile=delivery.mobile,
                    email=delivery.email,
                    session_path=path,
                    out_task_id=product.out_task_id,
                    tenant_id=delivery.tenant_id,
                    status="NORMAL",
                    delivery_status=initial_status,
                    created_at=datetime.now(timezone.utc),
                )
                for path in to_deliver
            ]

            try:
                result = await DeliveryRecord.insert_many(records, ordered=False)
                actual_inserted = len(result.inserted_ids)
                delivered_count += actual_inserted
                delivered_paths.extend(to_deliver[:actual_inserted])
                record_ids.extend(result.inserted_ids)  # 记录ID用于后续更新
                remaining_to_deliver -= actual_inserted

            except BulkWriteError as e:
                write_errors = e.details.get("writeErrors", [])
                actual_inserted = len(to_deliver) - len(write_errors)
                delivered_count += actual_inserted
                skipped_count += len(write_errors)

                # 获取成功插入的ID（从result中获取）
                # 注意：ordered=False时，成功的会返回inserted_ids，失败的不在列表中
                if "writeErrors" in e.details:
                    error_indices = {err["index"] for err in write_errors}
                    for idx, record_id in enumerate(result.inserted_ids):
                        if idx not in error_indices:
                            record_ids.append(record_id)

        return {
            "delivered": delivered_count,
            "skipped": skipped_count,
            "delivered_paths": delivered_paths,
            "record_ids": record_ids,
        }

    @staticmethod
    async def _get_paths_by_record_ids(record_ids: List[PydanticObjectId]) -> List[str]:
        """根据Record ID查询对应的session_paths（用于TOS发布）"""
        records = await DeliveryRecord.find({"_id": {"$in": record_ids}}).to_list()

        return [r.session_path for r in records]

    @staticmethod
    async def _get_delivery_items_by_record_ids(
        record_ids: List[PydanticObjectId],
    ) -> List[Dict[str, str]]:
        """根据Record ID查询交付数据路径及任务ID，打包时优先使用库里的out_task_id。"""
        records = await DeliveryRecord.find({"_id": {"$in": record_ids}}).to_list()
        return [
            {"session_path": r.session_path, "out_task_id": r.out_task_id}
            for r in records
        ]

    @staticmethod
    def _sync_tos_delivery(
        delivery_id: str, session_paths: List[str], tos_config
    ) -> Dict:
        """
        同步TOS发布（在线程池中执行）
        返回: {"success": bool, "msg": str, "total_count": int}
        """
        try:
            result = tos_delivery(delivery_id, session_paths, tos_config)
            return result
        except Exception as e:
            return {"success": False, "msg": str(e), "total_count": 0}

    @staticmethod
    def _sync_tos_delivery_zip(
        delivery_id: str,
        session_paths: List[str],
        tos_config,
        task_info_list: Optional[List[Dict]] = None,
        task_result_callback=None,
        session_taskid_map: Optional[Dict[str, str]] = None,
    ) -> Dict:
        """
        同步TOS发布（打包模式，在线程池中执行）
        返回: {"success": bool, "msg": str, ...}
        """
        try:
            result = tos_delivery2(
                delivery_id,
                session_paths,
                tos_config,
                task_info_list,
                True,
                task_result_callback,
                session_taskid_map,
            )
            return result
        except Exception as e:
            return {"success": False, "msg": str(e)}

    @staticmethod
    def _build_delivery_result_from_zip(tos_result: Dict) -> DeliveryResult:
        zip_packages = []
        for item in tos_result.get("zip_packages", []):
            zip_packages.append(
                DeliveryZipResult(
                    out_task_id=item.get("taskid", ""),
                    filename=item.get("filename", ""),
                    name=item.get("name", ""),
                    cdn_url=item.get("cdn_url", ""),
                    size_mb=item.get("size_mb", 0),
                    session_count=item.get("session_count", 0),
                    file_count=item.get("file_count", 0),
                )
            )
        failed_packages = []
        for item in tos_result.get("failed_packages", []):
            failed_packages.append(
                DeliveryFailedZipResult(
                    out_task_id=item.get("taskid", ""),
                    filename=item.get("filename", ""),
                    name=item.get("name", ""),
                    size_mb=item.get("size_mb", 0),
                    error=item.get("error", ""),
                )
            )

        return DeliveryResult(
            total_time_sec=tos_result.get("total_time_sec", 0),
            total_files=tos_result.get("total_files", 0),
            failed_count=tos_result.get("failed_count", 0),
            success_files=tos_result.get("success_files", 0),
            zip_packages=zip_packages,
            failed_packages=failed_packages,
            package_total_size_mb=tos_result.get("package_total_size_mb", 0),
        )

    @staticmethod
    def _empty_delivery_result() -> DeliveryResult:
        return DeliveryResult(
            total_time_sec=0,
            total_files=0,
            failed_count=0,
            success_files=0,
            zip_packages=[],
            failed_packages=[],
            package_total_size_mb=0,
        )

    @staticmethod
    def _normalize_delivery_result(
        delivery_result: Optional[DeliveryResult],
    ) -> DeliveryResult:
        if not delivery_result:
            return DeliveryService._empty_delivery_result()
        if isinstance(delivery_result, dict):
            return DeliveryResult.model_validate(delivery_result)
        return delivery_result

    @staticmethod
    def _refresh_delivery_result_summary(result: DeliveryResult) -> None:
        result.zip_packages = result.zip_packages or []
        result.failed_packages = result.failed_packages or []
        result.success_files = sum(item.file_count for item in result.zip_packages)
        result.total_files = result.success_files
        result.failed_count = len(result.failed_packages)
        result.package_total_size_mb = round(
            sum(item.size_mb for item in result.zip_packages), 2
        )

    @staticmethod
    def _get_delivery_product_name(delivery: Delivery, out_task_id: str) -> str:
        for product in delivery.products or []:
            if product.out_task_id == out_task_id:
                return product.name
        return out_task_id

    @staticmethod
    async def _persist_zip_task_result(
        delivery_id: PydanticObjectId,
        record_ids: List[PydanticObjectId],
        task_result: Dict,
    ) -> None:
        """持久化单个任务包结果，用于支持打包过程中断后的恢复。"""
        taskid = task_result.get("taskid")
        if not taskid:
            return

        delivery = await Delivery.get(delivery_id)
        if not delivery:
            logger.warning(f"交付任务结果回调找不到订单: delivery_id={delivery_id}")
            return

        now = datetime.now(timezone.utc)
        record_filter = {"_id": {"$in": record_ids}, "out_task_id": taskid}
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
            await DeliveryRecord.find(record_filter).update_many(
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
                    or DeliveryService._get_delivery_product_name(delivery, taskid),
                    cdn_url=task_result.get("cdn_url") or "",
                    size_mb=round((task_result.get("size") or 0) / 1024 / 1024, 2),
                    session_count=task_result.get("session_count") or 0,
                    file_count=task_result.get("file_count") or 0,
                )
            )
            logger.info(
                f"交付任务包已落库: delivery_id={delivery_id} taskid={taskid} success=True"
            )
        else:
            error = task_result.get("error") or "任务包交付失败"
            await DeliveryRecord.find(record_filter).update_many(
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
                    or DeliveryService._get_delivery_product_name(delivery, taskid),
                    size_mb=round((task_result.get("size") or 0) / 1024 / 1024, 2),
                    error=error,
                )
            )
            logger.info(
                f"交付任务包已落库: delivery_id={delivery_id} taskid={taskid} success=False"
            )

        DeliveryService._refresh_delivery_result_summary(result)
        delivery.delivery_result = result
        delivery.delivery_result_stage = "NORMAL"
        delivery.total_count = max(
            delivery.total_count or 0,
            sum(item.session_count for item in result.zip_packages),
        )
        delivery.updated_at = now
        await delivery.save()

    @staticmethod
    def _merge_delivery_result_from_zip(
        current_result: Optional[DeliveryResult], tos_result: Dict
    ) -> DeliveryResult:
        new_result = DeliveryService._build_delivery_result_from_zip(tos_result)
        if not current_result:
            return new_result
        if isinstance(current_result, dict):
            current_result = DeliveryResult.model_validate(current_result)

        success_map = {
            item.out_task_id: item for item in (current_result.zip_packages or [])
        }
        failed_map = {
            item.out_task_id: item for item in (current_result.failed_packages or [])
        }

        for item in new_result.zip_packages:
            success_map[item.out_task_id] = item
            failed_map.pop(item.out_task_id, None)

        for item in new_result.failed_packages:
            failed_map[item.out_task_id] = item
            success_map.pop(item.out_task_id, None)

        zip_packages = list(success_map.values())
        failed_packages = list(failed_map.values())
        package_total_size_mb = round(sum(item.size_mb for item in zip_packages), 2)

        return DeliveryResult(
            total_time_sec=new_result.total_time_sec,
            total_files=sum(item.file_count for item in zip_packages),
            failed_count=len(failed_packages),
            success_files=sum(item.file_count for item in zip_packages),
            zip_packages=zip_packages,
            failed_packages=failed_packages,
            package_total_size_mb=package_total_size_mb,
        )

    @staticmethod
    def _get_failed_package_errors(tos_result: Dict) -> Dict[str, str]:
        errors = {}
        for item in tos_result.get("failed_packages", []):
            taskid = item.get("taskid")
            if taskid:
                errors[taskid] = item.get("error") or "商品包上传失败"
        return errors

    @staticmethod
    async def _mark_zip_delivery_records(
        record_ids: List[PydanticObjectId],
        success_task_ids: set[str],
        failed_task_errors: Dict[str, str],
    ) -> None:
        now = datetime.now(timezone.utc)
        if success_task_ids:
            await DeliveryRecord.find(
                {
                    "_id": {"$in": record_ids},
                    "out_task_id": {"$in": list(success_task_ids)},
                }
            ).update_many(
                {
                    "$set": {
                        "delivery_status": "published",
                        "published_at": now,
                        "tos_error": None,
                    }
                }
            )

        for taskid, error in failed_task_errors.items():
            await DeliveryRecord.find(
                {
                    "_id": {"$in": record_ids},
                    "out_task_id": taskid,
                }
            ).update_many(
                {
                    "$set": {
                        "delivery_status": "tos_failed",
                        "tos_error": error,
                        "failed_at": now,
                    }
                }
            )

    @staticmethod
    async def _mark_pending_records_as_tos_failed(
        delivery_id: PydanticObjectId,
        error: str,
        out_task_id: Optional[str] = None,
    ) -> int:
        filter_dict = {"delivery_id": delivery_id, "delivery_status": "pending"}
        if out_task_id:
            filter_dict["out_task_id"] = out_task_id

        pending_count = await DeliveryRecord.find(filter_dict).count()
        if pending_count <= 0:
            return 0

        await DeliveryRecord.find(filter_dict).update_many(
            {
                "$set": {
                    "delivery_status": "tos_failed",
                    "tos_error": error,
                    "failed_at": datetime.now(timezone.utc),
                }
            }
        )
        logger.warning(
            f"交付 pending 记录已转为可重试失败: delivery_id={delivery_id} "
            f"out_task_id={out_task_id or 'ALL'} count={pending_count}"
        )
        return pending_count

    @staticmethod
    def _summarize_product_results(product_results: List[Dict]) -> List[Dict]:
        summary = []
        for item in product_results:
            copied = {
                key: value
                for key, value in item.items()
                if key not in {"delivered_paths", "record_ids"}
            }
            if "delivered_paths" in item:
                copied["delivered_path_count"] = len(item.get("delivered_paths") or [])
            if "record_ids" in item:
                copied["record_count"] = len(item.get("record_ids") or [])
            summary.append(copied)
        return summary

    @staticmethod
    def _to_delivery_read(delivery: Delivery) -> DeliveryRead:
        data = DeliveryRead.model_validate(delivery)
        if data.remark and len(data.remark) > MAX_DELIVERY_REMARK_READ_LENGTH:
            data.remark = (
                data.remark[:MAX_DELIVERY_REMARK_READ_LENGTH]
                + "...(备注过长，已截断展示)"
            )
        return data

    # ==================== TOS 失败重试接口 ====================

    @staticmethod
    async def retry_tos_delivery(
        delivery_id: PydanticObjectId,
        background_tasks: BackgroundTasks,
        email: str,
        is_zip: bool = True,
        out_task_id: Optional[str] = None,
    ) -> DeliveryRead:
        """
        重试 TOS 发布。
        支持重试 tos_failed，也支持接管异常中断遗留的 pending 记录。
        """
        delivery = await Delivery.get(delivery_id)
        if not delivery:
            raise HTTPException(404, "交付订单不存在")

        if delivery.delivery_status == "running":
            await DeliveryService._mark_pending_records_as_tos_failed(
                delivery_id, INTERRUPTED_DELIVERY_RETRY_ERROR, out_task_id
            )

        retry_filter = {
            "delivery_id": delivery_id,
            "delivery_status": {"$in": ["tos_failed", "pending"]},
        }
        if out_task_id:
            retry_filter["out_task_id"] = out_task_id
        failed_records = await DeliveryRecord.find(retry_filter).to_list()

        if not failed_records:
            raise HTTPException(400, "没有匹配的TOS失败或中断待重试记录")

        # 更新状态为 running
        delivery.delivery_status = "running"
        delivery.remark = f"用户 {email} 发起 TOS 重试" + (
            f"，指定商品ID={out_task_id}" if out_task_id else ""
        )
        await delivery.save()

        # 后台执行重试
        background_tasks.add_task(
            DeliveryService._background_retry_tos,
            delivery_id,
            failed_records,
            email,
            is_zip,
            out_task_id,
        )

        return DeliveryRead.model_validate(delivery)

    @staticmethod
    async def _background_retry_tos(
        delivery_id: PydanticObjectId,
        failed_records: List[DeliveryRecord],
        email: str,
        is_zip: bool = True,
        out_task_id: Optional[str] = None,
    ):
        """后台执行 TOS 重试"""
        try:
            delivery = await Delivery.get(delivery_id)
            if not delivery:
                return

            paths = [r.session_path for r in failed_records]
            record_ids = [r.id for r in failed_records]
            session_taskid_map = {
                r.session_path.rstrip("/"): r.out_task_id for r in failed_records
            }

            logger.info(
                f"订单 {delivery_id} TOS 重试：共 {len(paths)} 条，"
                f"is_zip={is_zip} out_task_id={out_task_id or 'ALL'}"
            )
            tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
                delivery.tenant_id,
                [product.out_task_id for product in delivery.products],
            )

            # 执行 TOS
            loop = asyncio.get_running_loop()
            if is_zip:
                task_info_list = [
                    {"out_task_id": p.out_task_id, "name": p.name}
                    for p in delivery.products
                ]

                def task_result_callback(task_result: Dict):
                    future = asyncio.run_coroutine_threadsafe(
                        DeliveryService._persist_zip_task_result(
                            delivery_id, record_ids, task_result
                        ),
                        loop,
                    )
                    future.result()

                tos_result = await loop.run_in_executor(
                    TOS_THREAD_POOL,
                    DeliveryService._sync_tos_delivery_zip,
                    str(delivery_id),
                    paths,
                    tos_config,
                    task_info_list,
                    task_result_callback,
                    session_taskid_map,
                )
            else:
                tos_result = await loop.run_in_executor(
                    TOS_THREAD_POOL,
                    DeliveryService._sync_tos_delivery,
                    str(delivery_id),
                    paths,
                    tos_config,
                )

            if tos_result.get("success"):
                failed_task_errors = (
                    DeliveryService._get_failed_package_errors(tos_result)
                    if is_zip
                    else {}
                )
                success_task_ids = (
                    {
                        item.get("taskid")
                        for item in tos_result.get("zip_packages", [])
                        if item.get("taskid")
                    }
                    if is_zip
                    else set()
                )
                if is_zip and failed_task_errors:
                    await DeliveryService._mark_zip_delivery_records(
                        record_ids, success_task_ids, failed_task_errors
                    )
                    await DeliveryRecord.find({"_id": {"$in": record_ids}}).update_many(
                        {"$inc": {"retry_count": 1}}
                    )
                else:
                    # 更新为 published
                    await DeliveryRecord.find({"_id": {"$in": record_ids}}).update_many(
                        {
                            "$set": {
                                "delivery_status": "published",
                                "published_at": datetime.now(timezone.utc),
                                "tos_error": None,
                            },
                            "$inc": {"retry_count": 1},
                        }
                    )

                # 检查是否还有失败的记录
                remaining_failed = await DeliveryRecord.find(
                    {
                        "delivery_id": delivery_id,
                        "delivery_status": {"$in": ["tos_failed", "pending"]},
                    }
                ).count()

                if is_zip:
                    delivery.delivery_result = (
                        DeliveryService._merge_delivery_result_from_zip(
                            delivery.delivery_result, tos_result
                        )
                    )
                    delivery.delivery_result_stage = "NORMAL"

                if remaining_failed == 0:
                    delivery.delivery_status = "success"
                    delivery.remark = f"TOS重试成功（{email}）"
                else:
                    delivery.delivery_status = "failed"
                    delivery.remark = f"TOS部分重试成功，剩余 {remaining_failed} 条失败"

                logger.success(f"订单 {delivery_id} TOS 重试成功")

            else:
                # 仍然失败，统一置为 tos_failed，记录重试次数
                latest_delivery = await Delivery.get(delivery_id)
                if latest_delivery:
                    delivery = latest_delivery
                await DeliveryRecord.find(
                    {
                        "_id": {"$in": record_ids},
                        "delivery_status": {"$ne": "published"},
                    }
                ).update_many(
                    {
                        "$set": {
                            "delivery_status": "tos_failed",
                            "tos_error": tos_result.get("msg") or "TOS重试失败",
                            "failed_at": datetime.now(timezone.utc),
                        },
                        "$inc": {"retry_count": 1},
                    }
                )

                delivery.delivery_status = "failed"
                delivery.remark = f"TOS重试仍失败: {tos_result.get('msg')}"
                logger.error(
                    f"订单 {delivery_id} TOS 重试失败: {tos_result.get('msg')}"
                )

            delivery.finish_time = datetime.now(timezone.utc)
            await delivery.save()

        except Exception as e:
            logger.error(f"TOS重试异常 {delivery_id}: {e}")
            delivery = await Delivery.get(delivery_id)
            if delivery:
                await DeliveryService._mark_pending_records_as_tos_failed(
                    delivery_id, INTERRUPTED_DELIVERY_RETRY_ERROR, out_task_id
                )
                delivery.delivery_status = "failed"
                delivery.remark = f"TOS重试异常: {str(e)[:200]}"
                await delivery.save()

    # ==================== 查询与辅助方法 ====================

    @staticmethod
    async def preview_delivery(data: DeliveryPreviewRequest) -> DeliveryPreview:
        """
        预览交付内容：根据前端实时指定的去重字段和值计算
        """

        product_previews = []
        total_available = 0
        total_already_delivered = 0

        for product in data.products:
            try:
                candidate_count = await DataService.count_pass_data_by_out_task_id(
                    out_task_id=product.out_task_id, tenant_id=data.tenant_id
                )

                if data.deduplication_field and data.deduplication_value:
                    delivered_query = {
                        "tenant_id": data.tenant_id,
                        "out_task_id": product.out_task_id,
                        data.deduplication_field: {"$in": data.deduplication_value},
                    }
                    delivered_count = await DeliveryRecord.find(delivered_query).count()
                else:
                    delivered_count = 0
                remaining = max(0, candidate_count - delivered_count)
                will_deliver = min(product.count, remaining)

                product_previews.append(
                    ProductPreview(
                        out_task_id=product.out_task_id,
                        name=product.name,
                        requested=product.count,
                        available=candidate_count,
                        already_delivered=delivered_count,
                        remaining=remaining,
                        will_deliver=will_deliver,
                    )
                )

                total_available += will_deliver
                total_already_delivered += delivered_count

            except Exception as e:
                logger.error(f"预览产品 {product.out_task_id} 失败: {e}")
                product_previews.append(
                    ProductPreview(
                        out_task_id=product.out_task_id,
                        name=product.name,
                        requested=product.count,
                        available=0,
                        already_delivered=0,
                        remaining=0,
                        will_deliver=0,
                        error=str(e),
                    )
                )

        return DeliveryPreview(
            order_id=data.order_id,
            deduplication_field=data.deduplication_field,
            deduplication_value=data.deduplication_value,
            products=product_previews,
            total_requested=sum(p.count for p in data.products),
            total_available=total_available,
            already_delivered_total=total_already_delivered,
            estimated_completion=f"按 {data.deduplication_field}='{data.deduplication_value}' 去重，预计新增交付 {total_available} 条",
        )

    @staticmethod
    async def get_delivery(delivery_id: PydanticObjectId) -> DeliveryRead:
        delivery = await Delivery.get(delivery_id)
        if not delivery:
            raise HTTPException(404, "交付记录未找到")
        return DeliveryService._to_delivery_read(delivery)

    @staticmethod
    async def get_delivery_by_order_id(
        order_id: str, tenant_id: PydanticObjectId
    ) -> DeliveryRead:
        delivery = await Delivery.find_one(
            Delivery.order_id == order_id, Delivery.tenant_id == tenant_id
        )
        if not delivery:
            raise HTTPException(404, "订单不存在")
        return DeliveryService._to_delivery_read(delivery)

    @staticmethod
    async def list_deliveries(
        size: int = 20,
        current: int = 1,
        company: Optional[str] = None,
        mobile: Optional[str] = None,
        email: Optional[str] = None,
        delivery_status: Optional[str] = None,
        status: Optional[str] = "NORMAL",
        tenant_id: Optional[PydanticObjectId] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> PaginationModel[DeliveryRead]:
        """分页查询交付列表"""
        filter_dict = {}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if company:
            filter_dict["company"] = {
                "$regex": re.escape(company),
                "$options": "i",
            }
        if mobile:
            filter_dict["mobile"] = mobile
        if email:
            filter_dict["email"] = email
        if delivery_status:
            filter_dict["delivery_status"] = delivery_status
        if status:
            filter_dict["status"] = status

        if start_date or end_date:
            date_filter = {}
            if start_date:
                date_filter["$gte"] = date_to_utc_start(start_date)
            if end_date:
                date_filter["$lt"] = date_to_utc_end(end_date)
            filter_dict["create_at"] = date_filter

        total = await Delivery.find(filter_dict).count()
        docs = await (
            Delivery.find(filter_dict)
            .sort("-create_at")
            .skip(size * (current - 1))
            .limit(size)
            .to_list()
        )
        items = [DeliveryRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_delivery(
        delivery_id: PydanticObjectId, update_data: DeliveryUpdate, email: str
    ) -> DeliveryRead:
        """更新交付信息"""
        delivery = await Delivery.get(delivery_id)
        if not delivery:
            raise HTTPException(404, "交付记录未找到")

        if delivery.delivery_status == "success":
            allowed_fields = ["remark", "status"]
            update_dict = update_data.model_dump(exclude_unset=True)
            invalid_fields = set(update_dict.keys()) - set(allowed_fields)
            if invalid_fields:
                raise HTTPException(400, f"已成功的订单不允许修改: {invalid_fields}")

        update_dict = update_data.model_dump(exclude_unset=True, exclude_none=True)
        for field, value in update_dict.items():
            setattr(delivery, field, value)

        delivery.updated_at = datetime.now(timezone.utc)
        await delivery.save()
        logger.info(f"用户 {email} 更新了订单 {delivery_id}")
        return DeliveryRead.model_validate(delivery)

    @staticmethod
    async def _cancel_delivery_records(delivery_id: PydanticObjectId):
        """软删除关联的DeliveryRecord"""
        await DeliveryRecord.find(
            DeliveryRecord.delivery_id == delivery_id
        ).update_many({"$set": {"status": "CANCEL"}})

    @staticmethod
    async def delete_delivery(
        delivery_id: PydanticObjectId, hard_delete: bool = False
    ) -> bool:
        """删除交付记录"""
        delivery = await Delivery.get(delivery_id)
        if not delivery:
            raise HTTPException(404, "交付记录未找到")

        if hard_delete:
            deleted_count = await DeliveryRecord.find(
                DeliveryRecord.delivery_id == delivery_id
            ).delete_many()
            await delivery.delete()
            logger.warning(f"物理删除订单 {delivery_id}, 关联 {deleted_count} 条明细")
        else:
            delivery.status = "DELETE"
            delivery.updated_at = datetime.now(timezone.utc)
            await delivery.save()
            logger.info(f"软删除订单 {delivery_id}")

        return True

    @staticmethod
    async def get_delivery_records(
        delivery_id: PydanticObjectId,
        size: int = 50,
        current: int = 1,
        out_task_id: Optional[str] = None,
        status: Optional[str] = None,  # 新增：按状态筛选
    ) -> PaginationModel[DeliveryRecordRead]:
        """查询交付明细"""
        filter_dict = {"delivery_id": delivery_id}
        if out_task_id:
            filter_dict["out_task_id"] = out_task_id
        if status:
            filter_dict["status"] = status

        total = await DeliveryRecord.find(filter_dict).count()
        docs = await (
            DeliveryRecord.find(filter_dict)
            .sort("-created_at")
            .skip(size * (current - 1))
            .limit(size)
            .to_list()
        )
        items = [DeliveryRecordRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def get_companies(
        tenant_id: Optional[PydanticObjectId] = None,
        keyword: Optional[str] = None,
        limit: int = 20,
    ) -> List[str]:
        """数据库层去重并限制数量（高性能）"""
        pipeline = []

        # 1. 匹配阶段
        match_stage = {}
        if tenant_id:
            match_stage["tenant_id"] = tenant_id
        if keyword:
            match_stage["company"] = {
                "$regex": re.escape(keyword),
                "$options": "i",
            }
        if match_stage:
            pipeline.append({"$match": match_stage})

        # 2. 去重（将company作为分组键）
        pipeline.append({"$group": {"_id": "$company"}})

        # 3. 过滤空值（null或空字符串）
        pipeline.append(
            {"$match": {"$and": [{"_id": {"$ne": None}}, {"_id": {"$ne": ""}}]}}
        )

        # 4. 排序（确保结果稳定，可选但建议）
        pipeline.append({"$sort": {"_id": 1}})

        # 5. 限制数量（在数据库层完成，只传输limit条）
        pipeline.append({"$limit": limit})

        results = await Delivery.aggregate(pipeline).to_list()
        return [doc["_id"] for doc in results]

    @staticmethod
    async def get_order_ids(
        tenant_id: Optional[PydanticObjectId] = None,
        keyword: Optional[str] = None,
        limit: int = 20,
    ) -> List[str]:
        pipeline = []
        match_stage = {}
        if tenant_id:
            match_stage["tenant_id"] = tenant_id
        if keyword:
            match_stage["order_id"] = {
                "$regex": re.escape(keyword),
                "$options": "i",
            }
        if match_stage:
            pipeline.append({"$match": match_stage})

        pipeline.extend(
            [
                {"$group": {"_id": "$order_id"}},
                {"$match": {"$and": [{"_id": {"$ne": None}}, {"_id": {"$ne": ""}}]}},
                {"$sort": {"_id": 1}},
                {"$limit": limit},
            ]
        )

        results = await Delivery.aggregate(pipeline).to_list()
        return [doc["_id"] for doc in results]

    @staticmethod
    async def get_mobiles(
        tenant_id: Optional[PydanticObjectId] = None,
        keyword: Optional[str] = None,
        limit: int = 20,
    ) -> List[str]:
        pipeline = []
        match_stage = {}
        if tenant_id:
            match_stage["tenant_id"] = tenant_id
        if keyword:
            match_stage["mobile"] = {
                "$regex": re.escape(keyword),
                "$options": "i",
            }
        if match_stage:
            pipeline.append({"$match": match_stage})

        pipeline.extend(
            [
                {"$group": {"_id": "$mobile"}},
                {"$match": {"$and": [{"_id": {"$ne": None}}, {"_id": {"$ne": ""}}]}},
                {"$sort": {"_id": 1}},
                {"$limit": limit},
            ]
        )

        results = await Delivery.aggregate(pipeline).to_list()
        return [doc["_id"] for doc in results]
