import asyncio
from typing import List
from datetime import datetime, timedelta, timezone

import httpx
from app.core.config import settings
from app.core.logging_config import logger
from app.models.data import Data


def _split_paths(paths: List[str], group_count: int) -> List[List[str]]:
    groups = [[] for _ in range(group_count)]
    for idx, p in enumerate(paths):
        groups[idx % group_count].append(p)
    return groups


def _get_dispatch_urls() -> List[str]:
    if settings.evaluate_dispatch_urls:
        return [
            u.strip() for u in settings.evaluate_dispatch_urls.split(",") if u.strip()
        ]
    return []


async def _post_session_paths(url: str, session_paths: List[str]) -> None:
    if not session_paths:
        return
    if not url:
        logger.warning("evaluate_dispatch 请求地址为空，跳过调用")
        return
    logger.info(
        f"evaluate_dispatch 分发: url={url} count={len(session_paths)} "
        f"session_paths={session_paths}"
    )
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            url,
            json={"session_paths": session_paths},
        )
        if resp.status_code >= 400:
            logger.error(f"evaluate_dispatch 调用失败: {resp.status_code} {resp.text}")
        else:
            logger.info(f"evaluate_dispatch 调用成功: count={len(session_paths)}")


async def evaluate_dispatch_job():
    try:
        urls = _get_dispatch_urls()
        if not urls:
            logger.warning("evaluate_dispatch 请求地址未配置，跳过调用")
            return
        now = datetime.now(timezone.utc)
        start = datetime.combine(
            (now - timedelta(days=1)).date(), datetime.min.time(), tzinfo=timezone.utc
        )
        query = {
            "status": {"$ne": "DELETE"},
            "upload_tos": True,
            "created_at": {"$gte": start},
            "$or": [
                {"urdf_acone": {"$exists": False}},
                {"urdf_acone": None},
                {"urdf_acone": ""},
            ],
        }
        docs = (
            await Data.find(query, {"session_path": 1})
            .sort("created_at")
            .limit(settings.evaluate_per_machine_per_hour * len(urls))
            .to_list()
        )
        session_paths = [
            d.session_path for d in docs if getattr(d, "session_path", None)
        ]
        if not session_paths:
            logger.info("evaluate_dispatch 无待处理数据")
            return
        groups = _split_paths(session_paths, len(urls))
        for idx, group in enumerate(groups):
            await _post_session_paths(urls[idx], group)
            await asyncio.sleep(0)  # 让出事件循环
    except Exception as e:
        logger.error(f"evaluate_dispatch 任务执行失败: {e}")
