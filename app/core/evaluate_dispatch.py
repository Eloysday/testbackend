import asyncio
from datetime import datetime, timezone
from typing import Any, List

import httpx
from app.core.config import settings
from app.core.logging_config import logger
from app.models.data import Data


EVALUATE_DISPATCH_CUTOFF = datetime(2026, 3, 20, 0, 0, 0, tzinfo=timezone.utc)
MAX_GROUPS_PER_MACHINE = 3


def _extract_day_prefix(session_path: str) -> str:
    parts = (session_path or "").split("/")
    if len(parts) >= 3 and parts[0] == "all_raw_data":
        return "/".join(parts[:3])
    logger.warning(f"invalid session_path {session_path}")
    return "unknown"


def _split_largest_group(groups: List[dict[str, Any]]) -> bool:
    """Split the largest splittable group into two halves."""
    split_idx = -1
    split_len = 1
    for idx, group in enumerate(groups):
        group_len = len(group["session_paths"])
        if group_len > split_len:
            split_len = group_len
            split_idx = idx
    if split_idx < 0:
        return False

    group = groups[split_idx]
    paths = group["session_paths"]
    mid = len(paths) // 2
    if mid <= 0 or mid >= len(paths):
        return False

    groups[split_idx] = {
        "session_paths": paths[:mid],
        "tos_bucket": group.get("tos_bucket"),
    }
    groups.insert(
        split_idx + 1,
        {
            "session_paths": paths[mid:],
            "tos_bucket": group.get("tos_bucket"),
        },
    )
    return True


def _prepare_dispatch_groups(
    prefix_groups: List[dict[str, Any]], url_count: int
) -> tuple[List[dict[str, Any]], int]:
    """
    Dispatch rule:
    1) groups > urls: keep the largest `url_count` groups, smaller groups wait next run.
    2) groups < urls: split existing groups (same prefix within each group) to use more urls.
    """
    if url_count <= 0:
        return [], len(prefix_groups)
    if not prefix_groups:
        return [], 0

    groups = [
        {
            "session_paths": list(group["session_paths"]),
            "tos_bucket": group.get("tos_bucket"),
        }
        for group in prefix_groups
    ]
    dropped = 0

    if len(groups) > url_count:
        dropped = len(groups) - url_count
        groups = sorted(
            groups, key=lambda group: len(group["session_paths"]), reverse=True
        )[:url_count]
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


async def _load_grouped_session_paths() -> List[dict[str, Any]]:
    query = {
        "status": {"$ne": "DELETE"},
        "session_path": {"$regex": r"^all_raw_data/"},
        "upload_tos": True,
        "created_at": {"$gte": EVALUATE_DISPATCH_CUTOFF},
        "$or": [
            {"baseline1": {"$exists": False}},
            {"baseline1": None},
            {"baseline1": ""},
        ],
    }
    pipeline = [
        {"$match": query},
        {"$sort": {"created_at": 1}},
        {
            "$project": {
                "_id": 0,
                "session_path": 1,
                "tos_bucket": 1,
                "created_at": 1,
                "prefix": {
                    "$let": {
                        "vars": {"parts": {"$split": ["$session_path", "/"]}},
                        "in": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$gte": [{"$size": "$$parts"}, 3]},
                                        {
                                            "$eq": [
                                                {"$arrayElemAt": ["$$parts", 0]},
                                                "all_raw_data",
                                            ]
                                        },
                                    ]
                                },
                                {
                                    "$concat": [
                                        {"$arrayElemAt": ["$$parts", 0]},
                                        "/",
                                        {"$arrayElemAt": ["$$parts", 1]},
                                        "/",
                                        {"$arrayElemAt": ["$$parts", 2]},
                                    ]
                                },
                                "unknown",
                            ]
                        },
                    }
                },
            }
        },
        {
            "$group": {
                "_id": "$prefix",
                "session_paths": {"$push": "$session_path"},
                "tos_bucket_set": {"$addToSet": "$tos_bucket"},
                "count": {"$sum": 1},
                "first_created_at": {"$first": "$created_at"},
            }
        },
        {"$sort": {"count": -1, "first_created_at": 1}},
    ]
    grouped_docs = await Data.aggregate(pipeline).to_list()
    return [
        {
            "session_paths": doc["session_paths"],
            "tos_bucket": next(
                (
                    bucket
                    for bucket in (doc.get("tos_bucket_set") or [])
                    if bucket not in (None, "")
                ),
                None,
            ),
        }
        for doc in grouped_docs
        if doc.get("session_paths")
    ]


def _enforce_group_limit(
    groups: List[dict[str, Any]], per_group_limit: int
) -> tuple[List[dict[str, Any]], int]:
    if per_group_limit <= 0:
        dropped = sum(len(group["session_paths"]) for group in groups)
        return [
            {"session_paths": [], "tos_bucket": group.get("tos_bucket")}
            for group in groups
        ], dropped

    trimmed_groups: List[dict[str, Any]] = []
    dropped_count = 0
    for group in groups:
        paths = group["session_paths"]
        trimmed_groups.append(
            {
                "session_paths": paths[:per_group_limit],
                "tos_bucket": group.get("tos_bucket"),
            }
        )
        dropped_count += max(0, len(paths) - per_group_limit)
    return trimmed_groups, dropped_count


def _assign_groups_to_urls(
    groups: List[dict[str, Any]],
    urls: List[str],
    per_machine_limit: int,
    max_groups_per_machine: int,
) -> tuple[List[dict[str, Any]], int]:
    assignments = [{"url": url, "groups": [], "total": 0} for url in urls]
    if not assignments:
        return [], sum(len(group["session_paths"]) for group in groups)

    dropped_paths = 0
    machine_count = len(assignments)

    for idx, group in enumerate(groups):
        machine_idx = idx % machine_count
        assignment = assignments[machine_idx]
        if len(assignment["groups"]) >= max_groups_per_machine:
            dropped_paths += len(group["session_paths"])
            continue

        remaining = per_machine_limit - assignment["total"]
        if remaining <= 0:
            dropped_paths += len(group["session_paths"])
            continue

        paths = group["session_paths"]
        accepted_paths = paths[:remaining]
        dropped_paths += max(0, len(paths) - len(accepted_paths))
        if not accepted_paths:
            continue

        assignment["groups"].append(
            {
                "session_paths": accepted_paths,
                "tos_bucket": group.get("tos_bucket"),
            }
        )
        assignment["total"] += len(accepted_paths)

    return assignments, dropped_paths


async def _post_session_paths(
    url: str, session_paths: List[str], tos_bucket: str | None = None
) -> None:
    if not session_paths:
        return
    if not url:
        logger.warning("evaluate_dispatch 请求地址为空，跳过调用")
        return
    group_prefix = _extract_day_prefix(session_paths[0])
    logger.info(
        f"evaluate_dispatch 分发: url={url} prefix={group_prefix} "
        f"count={len(session_paths)} tos_bucket={tos_bucket or '-'}"
    )
    max_attempts = 4
    for attempt in range(1, max_attempts + 1):
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    url,
                    json={
                        "session_paths": session_paths,
                        "tos_bucket": tos_bucket,
                    },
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
        prefix_groups = await _load_grouped_session_paths()
        if not prefix_groups:
            logger.info("evaluate_dispatch 无待处理数据")
            return
        groups, dropped_groups = _prepare_dispatch_groups(
            prefix_groups, len(urls) * MAX_GROUPS_PER_MACHINE
        )
        if dropped_groups > 0:
            logger.info(
                f"evaluate_dispatch 分组超限，已忽略 {dropped_groups} 组，等待下次任务"
            )
        assignments, dropped_paths = _assign_groups_to_urls(
            groups,
            urls,
            settings.evaluate_per_machine_per_hour,
            MAX_GROUPS_PER_MACHINE,
        )
        if dropped_paths > 0:
            logger.info(
                f"evaluate_dispatch 单机上限 {settings.evaluate_per_machine_per_hour} 条，"
                f"已延后 {dropped_paths} 条到下次任务"
            )

        for assignment in assignments:
            url = assignment["url"]
            for group in assignment["groups"]:
                session_paths = group["session_paths"]
                if not session_paths:
                    continue
                await _post_session_paths(url, session_paths, group.get("tos_bucket"))
                await asyncio.sleep(0)  # 让出事件循环
    except Exception as e:
        logger.error(f"evaluate_dispatch 任务执行失败: {e}")
