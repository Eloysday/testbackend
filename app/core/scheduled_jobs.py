from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from app.core.delivery_archive import delivery_archive_job
from app.core.logging_config import logger
from app.services.statistics_service import StatisticsService
from app.services.task_service import TaskService
from app.services.task_stats_service import TaskStatsService

scheduler = AsyncIOScheduler()


def start_scheduler():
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
        trigger=CronTrigger(minute=0, timezone="Asia/Shanghai"),
        id="task_overdue_mark",
        name="任务逾期标记任务",
        replace_existing=True,
        misfire_grace_time=3600,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        StatisticsService.refresh_home_statistics_cache,
        trigger=IntervalTrigger(minutes=5),
        id="home_statistics_cache_refresh",
        name="首页统计缓存刷新任务",
        replace_existing=True,
        next_run_time=datetime.now(timezone.utc),
        misfire_grace_time=300,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        TaskStatsService.refresh_all_tenant_stats,
        trigger=IntervalTrigger(minutes=10),
        id="task_stats_refresh",
        name="任务/排期统计纠偏任务",
        replace_existing=True,
        next_run_time=datetime.now(timezone.utc),
        misfire_grace_time=600,
        max_instances=1,
        coalesce=True,
    )

    scheduler.start()
    logger.info(
        "定时任务调度器已启动，已注册Delivery归档、任务逾期标记、首页统计缓存刷新和任务统计纠偏任务"
    )


def shutdown_scheduler():
    scheduler.shutdown()
