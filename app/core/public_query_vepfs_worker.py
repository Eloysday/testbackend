import asyncio
import fcntl
from contextlib import suppress
from pathlib import Path
from typing import Optional

from app.core.config import settings
from app.core.logging_config import logger
from app.services.data_service import DataService


_public_query_vepfs_worker_task: Optional[asyncio.Task] = None
_public_query_vepfs_worker_lock_file = None


def _acquire_worker_process_lock() -> bool:
    global _public_query_vepfs_worker_lock_file
    lock_path = Path(settings.public_query_vepfs_worker_lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = lock_path.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        logger.info(
            "query_public vePFS 下载 worker 已由当前容器内其他进程持有: lock_path={}",
            lock_path,
        )
        return False

    _public_query_vepfs_worker_lock_file = lock_file
    return True


def _release_worker_process_lock() -> None:
    global _public_query_vepfs_worker_lock_file
    if not _public_query_vepfs_worker_lock_file:
        return
    with suppress(Exception):
        fcntl.flock(_public_query_vepfs_worker_lock_file.fileno(), fcntl.LOCK_UN)
    with suppress(Exception):
        _public_query_vepfs_worker_lock_file.close()
    _public_query_vepfs_worker_lock_file = None


def start_public_query_vepfs_worker() -> None:
    global _public_query_vepfs_worker_task
    if not settings.enable_public_query_vepfs_worker:
        logger.info("query_public vePFS 下载 worker 未启用")
        return
    if _public_query_vepfs_worker_task and not _public_query_vepfs_worker_task.done():
        return
    if not _acquire_worker_process_lock():
        return

    _public_query_vepfs_worker_task = asyncio.create_task(
        DataService.run_public_query_vepfs_download_worker_loop()
    )


async def shutdown_public_query_vepfs_worker() -> None:
    global _public_query_vepfs_worker_task
    if not _public_query_vepfs_worker_task:
        return

    _public_query_vepfs_worker_task.cancel()
    with suppress(asyncio.CancelledError):
        await _public_query_vepfs_worker_task
    _public_query_vepfs_worker_task = None
    _release_worker_process_lock()
