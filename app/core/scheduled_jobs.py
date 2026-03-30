from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
from app.core.delivery_archive import delivery_archive_job
from app.core.evaluate_dispatch import evaluate_dispatch_job
from app.core.logging_config import logger

scheduler = AsyncIOScheduler()


def start_scheduler():
    # 每90分钟执行一次
    scheduler.add_job(
        delivery_archive_job,
        trigger=IntervalTrigger(minutes=90),
        id="delivery_archive",
        name="Delivery归档任务",
        replace_existing=True,
        misfire_grace_time=5400,
        max_instances=1,  # 关键：防止任务重叠执行
        coalesce=True,  # 如果错过执行时间，只执行一次
    )
    scheduler.add_job(
        evaluate_dispatch_job,
        trigger=CronTrigger(minute="0,30"),
        id="evaluate_dispatch",
        name="Evaluate任务",
        replace_existing=True,
        misfire_grace_time=3600,
        max_instances=1,
        coalesce=True,
    )

    scheduler.start()
    logger.info("定时任务调度器已启动，已注册Delivery归档任务与离线评估分发任务")


def shutdown_scheduler():
    scheduler.shutdown()
