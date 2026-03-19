import asyncio
import re
from typing import Dict, List

import httpx
from pydantic import BaseModel
from app.core.config import settings
from app.core.logging_config import logger
from app.models.data import Data
from app.utils.utc_util import today_utc_range


class DataSessionPathProjection(BaseModel):
    session_path: str


def _extract_day_prefix(session_path: str) -> str:
    match = re.match(r"^(all_raw_data/\d{8}/[^/]+)/", session_path)
    if match:
        return match.group(1)
    return "unknown"


def _group_paths_by_day_prefix(paths: List[str]) -> List[List[str]]:
    buckets: Dict[str, List[str]] = {}
    ordered_prefixes: List[str] = []
    for path in paths:
        prefix = _extract_day_prefix(path)
        if prefix not in buckets:
            buckets[prefix] = []
            ordered_prefixes.append(prefix)
        buckets[prefix].append(path)
    return [buckets[prefix] for prefix in ordered_prefixes]


def _split_largest_group(groups: List[List[str]]) -> bool:
    """Split the largest splittable group into two halves."""
    split_idx = -1
    split_len = 1
    for idx, g in enumerate(groups):
        if len(g) > split_len:
            split_len = len(g)
            split_idx = idx
    if split_idx < 0:
        return False

    group = groups[split_idx]
    mid = len(group) // 2
    if mid <= 0 or mid >= len(group):
        return False

    left = group[:mid]
    right = group[mid:]
    groups[split_idx] = left
    groups.insert(split_idx + 1, right)
    return True


def _prepare_dispatch_groups(
    prefix_groups: List[List[str]], url_count: int
) -> tuple[List[List[str]], int]:
    """
    Dispatch rule:
    1) groups > urls: keep the largest `url_count` groups, smaller groups wait next run.
    2) groups < urls: split existing groups (same prefix within each group) to use more urls.
    """
    if url_count <= 0:
        return [], len(prefix_groups)
    if not prefix_groups:
        return [], 0

    groups = [list(g) for g in prefix_groups]
    dropped = 0

    if len(groups) > url_count:
        dropped = len(groups) - url_count
        groups = sorted(groups, key=len, reverse=True)[:url_count]
        return groups, dropped

    while len(groups) < url_count:
        changed = _split_largest_group(groups)
        if not changed:
            break
    return groups, dropped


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
    group_prefix = _extract_day_prefix(session_paths[0])
    logger.info(
        f"evaluate_dispatch 分发: url={url} prefix={group_prefix} count={len(session_paths)}"
    )
    max_attempts = 4
    for attempt in range(1, max_attempts + 1):
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    url,
                    json={"session_paths": session_paths},
                )
            resp_text = (resp.text or "").replace("\n", " ").strip()
            if len(resp_text) > 1000:
                resp_text = resp_text[:1000] + "...(truncated)"
            if resp.status_code < 400:
                logger.info(
                    f"evaluate_dispatch 调用成功: url={url} count={len(session_paths)} "
                    f"attempt={attempt} status_code={resp.status_code} body={resp_text}"
                )
                return
            logger.error(
                f"evaluate_dispatch 调用失败: url={url} attempt={attempt} "
                f"status_code={resp.status_code} body={resp_text}"
            )
        except Exception as e:
            logger.error(
                f"evaluate_dispatch 请求异常: url={url} attempt={attempt} error={e}"
            )

        if attempt < max_attempts:
            await asyncio.sleep(attempt)

    logger.error(
        f"evaluate_dispatch 最终失败: url={url} count={len(session_paths)} after_retries=3"
    )


async def evaluate_dispatch_job():
    try:
        urls = _get_dispatch_urls()
        if not urls:
            logger.warning("evaluate_dispatch 请求地址未配置，跳过调用")
            return
        start, _ = today_utc_range()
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
            await Data.find(query)
            .sort("created_at")
            .project(DataSessionPathProjection)
            .limit(settings.evaluate_per_machine_per_hour * len(urls))
            .to_list()
        )
        session_paths = [
            d.session_path for d in docs if getattr(d, "session_path", None)
        ]
        if not session_paths:
            logger.info("evaluate_dispatch 无待处理数据")
            return
        prefix_groups = _group_paths_by_day_prefix(session_paths)
        groups, dropped_groups = _prepare_dispatch_groups(prefix_groups, len(urls))
        if dropped_groups > 0:
            logger.info(
                f"evaluate_dispatch 分组超限，已忽略 {dropped_groups} 组，等待下次任务"
            )

        for idx, group in enumerate(groups):
            url = urls[idx]
            await _post_session_paths(url, group)
            await asyncio.sleep(0)  # 让出事件循环
    except Exception as e:
        logger.error(f"evaluate_dispatch 任务执行失败: {e}")
