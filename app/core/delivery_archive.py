from datetime import datetime, timedelta
from typing import Dict, Any
from beanie.operators import Eq, And, Set
import asyncio
from app.core.logging_config import logger
from app.models.delivery import Delivery
from app.utils.tos_util2 import tos_rename_delivery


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
                await self._perform_backup_operation(delivery)

                # Beanie 方式1：先查后改（简单但非原子）
                # delivery.delivery_result_stage = "BACKUP"
                # delivery.backup_at = datetime.utcnow()
                # await delivery.save()

                # Beanie 方式2：原子更新（推荐，并发安全）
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
                await self._perform_close_operation(delivery)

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

    async def _perform_backup_operation(self, delivery: Delivery):
        """功能1：在这里实现你的备份逻辑"""
        logger.info(f"备份 {delivery.id}")
        r = await asyncio.to_thread(tos_rename_delivery, delivery.id)
        if r["success"]:
            logger.success(f"备份 {delivery.id}")
        else:
            logger.error(f"备份失败 {r['msg']}")
        # 示例：发送通知
        # await notify_tenant(delivery.tenant_id, f"订单 {delivery.order_id} 已归档")

        logger.debug(f"执行备份: {delivery.id}")
        await asyncio.sleep(0.05)  # 模拟耗时

    async def _perform_close_operation(self, delivery: Delivery):
        """功能2：在这里实现你的清理逻辑"""
        # 示例：删除关联文件
        # await file_service.delete_by_delivery(delivery.id)

        logger.debug(f"执行关闭: {delivery.id}")
        await asyncio.sleep(0.05)

    async def run(self):
        """执行完整归档流程"""
        start_time = datetime.utcnow()
        logger.info(f"开始归档任务: {start_time}")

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

            return {"backup": result1, "close": result2, "duration": duration}

        except Exception as e:
            logger.error(f"归档任务异常: {e}")
            raise


# 定时任务入口
async def delivery_archive_job():
    """每小时执行的归档任务"""
    archiver = DeliveryArchiver()
    return await archiver.run()
