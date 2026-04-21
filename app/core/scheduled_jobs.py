from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from app.core.delivery_archive import delivery_archive_job
from app.core.logging_config import logger
from app.services.task_service import TaskService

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
        TaskService.mark_overdue_tasks,
        trigger=IntervalTrigger(minutes=60),
        id="task_overdue_mark",
        name="任务逾期标记任务",
        replace_existing=True,
        misfire_grace_time=3600,
        max_instances=1,
        coalesce=True,
    )

    # 现有离线评估定时推送任务已停用，改由评估端通过主动拉取接口领取数据。
    # scheduler.add_job(
    #     evaluate_dispatch_job,
    #     trigger=CronTrigger(minute="0,30"),
    #     id="evaluate_dispatch",
    #     name="Evaluate任务",
    #     replace_existing=True,
    #     misfire_grace_time=3600,
    #     max_instances=1,
    #     coalesce=True,
    # )

    scheduler.start()
    logger.info("定时任务调度器已启动，已注册Delivery归档和任务逾期标记任务")


def shutdown_scheduler():
    scheduler.shutdown()
