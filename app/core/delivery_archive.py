from datetime import datetime, timedelta
from typing import Dict, Any
from beanie.operators import Eq, And, Set
import asyncio
from app.core.logging_config import logger
from app.models.delivery import Delivery
from app.services.tos_config_service import TOSConfigService
from app.utils.tos_util2 import tos_rename_delivery, tos_delete_delivery


class DeliveryArchiver:
    async def process_normal_to_backup(self) -> Dict[str, Any]:
        """阶段1: NORMAL -> BACKUP (7天)"""
        cutoff_date = datetime.utcnow() - timedelta(days=7)

        # Beanie 查询语法
        query = And(
            Delivery.finish_time < cutoff_date,
            Eq(Delivery.delivery_result_stage, "NORMAL"),
        )

        processed = 0
        errors = []

        # 批量获取（避免内存问题）
        async for delivery in Delivery.find(query).limit(500):
            try:
                # 功能1：执行你的业务操作
                ok = await self._perform_backup_operation(delivery)
                if not ok:
                    errors.append(
                        {"id": str(delivery.id), "error": "备份操作失败，未更新状态"}
                    )
                    continue

                # 原子更新（推荐，并发安全）
                # 使用 update_one 配合条件，防止并发修改
                update_result = await Delivery.find_one(
                    And(
                        Eq(Delivery.id, delivery.id),
                        Eq(Delivery.delivery_result_stage, "NORMAL"),
                    )
                ).update(
                    Set(
                        {
                            Delivery.delivery_result_stage: "BACKUP",
                            Delivery.backup_at: datetime.utcnow(),
                        }
                    )
                )

                if update_result.modified_count > 0:
                    processed += 1
                    logger.info(f"Delivery {delivery.id} 已归档到 BACKUP")
                else:
                    logger.warning(f"Delivery {delivery.id} 并发冲突，跳过")

            except Exception as e:
                logger.error(f"处理 Delivery {delivery.id} 失败: {e}")
                errors.append({"id": str(delivery.id), "error": str(e)})

        return {"success": processed, "errors": errors}

    async def process_backup_to_close(self) -> Dict[str, Any]:
        """阶段2: BACKUP -> CLOSE (14天)"""
        cutoff_date = datetime.utcnow() - timedelta(days=14)

        query = And(
            Delivery.finish_time < cutoff_date,
            Eq(Delivery.delivery_result_stage, "BACKUP"),
        )

        processed = 0
        errors = []

        async for delivery in Delivery.find(query).limit(500):
            try:
                # 功能2：执行清理操作
                ok = await self._perform_close_operation(delivery)
                if not ok:
                    errors.append(
                        {"id": str(delivery.id), "error": "清理操作失败，未更新状态"}
                    )
                    continue

                # 原子更新
                update_result = await Delivery.find_one(
                    And(
                        Eq(Delivery.id, delivery.id),
                        Eq(Delivery.delivery_result_stage, "BACKUP"),
                    )
                ).update(
                    Set(
                        {
                            Delivery.delivery_result_stage: "CLOSE",
                            Delivery.closed_at: datetime.utcnow(),
                        }
                    )
                )

                if update_result.modified_count > 0:
                    processed += 1
                    logger.info(f"Delivery {delivery.id} 已关闭")

            except Exception as e:
                logger.error(f"关闭 Delivery {delivery.id} 失败: {e}")
                errors.append({"id": str(delivery.id), "error": str(e)})

        return {"success": processed, "errors": errors}

    async def _perform_backup_operation(self, delivery: Delivery) -> bool:
        """功能1：在这里实现你的备份逻辑"""
        logger.info(f"备份 {delivery.id}")
        tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
            delivery.tenant_id, [product.out_task_id for product in delivery.products]
        )
        r = await asyncio.to_thread(tos_rename_delivery, str(delivery.id), tos_config)
        if r.get("success"):
            logger.success(f"备份成功 {r}")
            return True
        else:
            logger.error(f"备份失败 {r}")
            return False

    async def _perform_close_operation(self, delivery: Delivery) -> bool:
        """功能2：在这里实现你的清理逻辑"""
        tos_config = await TOSConfigService.resolve_secret_config_for_out_task_ids(
            delivery.tenant_id, [product.out_task_id for product in delivery.products]
        )
        r = await asyncio.to_thread(tos_delete_delivery, str(delivery.id), tos_config)
        if r.get("success"):
            logger.success(f"删除 {delivery.id}")
            return True
        else:
            logger.error(f"删除失败 {r['msg']}")
            return False
        await asyncio.sleep(0.05)

    async def run(self):
        """执行完整归档流程"""
        start_time = datetime.utcnow()
        logger.info("开始归档任务")
        try:
            # 阶段1
            result1 = await self.process_normal_to_backup()
            logger.info(
                f"阶段1完成: 归档 {result1['success']} 条, 失败 {len(result1['errors'])} 条"
            )

            # 间隔5秒，减轻DB压力
            await asyncio.sleep(5)

            # 阶段2
            result2 = await self.process_backup_to_close()
            logger.info(
                f"阶段2完成: 关闭 {result2['success']} 条, 失败 {len(result2['errors'])} 条"
            )

            duration = (datetime.utcnow() - start_time).total_seconds()

            all_result = {"backup": result1, "close": result2, "duration": duration}
            logger.info(f"归档任务结束: {all_result}")

        except Exception as e:
            logger.error(f"归档任务异常: {e}")
            raise


# 定时任务入口
async def delivery_archive_job():
    """每小时执行的归档任务"""
    archiver = DeliveryArchiver()
    return await archiver.run()
