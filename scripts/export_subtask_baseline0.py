#!/usr/bin/env python3
import argparse
from datetime import date
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import pandas as pd
from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

from app.core.config import settings
from app.utils.utc_util import date_to_utc_range


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="按 baseline0 口径导出排期数据（替代排期导出接口中的通过统计）"
    )
    parser.add_argument(
        "--target-date",
        required=True,
        type=date.fromisoformat,
        help="排期日期，格式如 2026-03-21",
    )
    parser.add_argument("--tenant-id", required=True, help="租户 ID")
    parser.add_argument(
        "--mongo-url",
        default=None,
        help="MongoDB 连接串；默认读取项目 .env 中的 mongo_url",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="导出文件路径；默认 scripts/subtask_export_baseline0_日期.xlsx",
    )
    return parser.parse_args()


def cacu_auto_performance_level(current_pass_data_count: int, data_count: int) -> str:
    if data_count == 0:
        return "E"
    delta_pecent = (current_pass_data_count - data_count) / data_count
    if delta_pecent >= 0:
        return "A"
    if delta_pecent >= -0.1:
        return "B"
    if delta_pecent >= -0.2:
        return "C"
    if delta_pecent >= -0.4:
        return "D"
    return "E"


def cacu_performance(current_pass_data_count: int, data_count: int) -> str:
    if data_count == 0:
        return "0.0%"
    performance = (current_pass_data_count / data_count) * 100
    return f"{performance:.2f}%"


def cacu_pass_percent(current_pass_data_count: int, current_data_count: int) -> str:
    if current_data_count == 0:
        return "0.0%"
    rate = (current_pass_data_count / current_data_count) * 100
    return f"{rate:.2f}%"


def resolve_db_name(mongo_url: str) -> str:
    parsed = urlparse(mongo_url)
    db_name = parsed.path.lstrip("/")
    if not db_name:
        raise ValueError("mongo_url 未包含数据库名，请显式传入带库名的连接串")
    return db_name


def build_row(
    subtask: Dict[str, Any],
    task: Dict[str, Any],
    user: Dict[str, Any] | None,
    scene_name: str,
    stats: Dict[str, int],
) -> Dict[str, Any]:
    pass_count = stats.get("pass_count", 0)
    pass_duration = stats.get("pass_duration", 0)
    current_data_count = subtask.get("current_data_count", 0) or 0
    target_data_count = subtask.get("data_count", 0) or 0
    priority = task.get("priority")
    return {
        "工位": subtask.get("workstation", ""),
        "采集员": (user or {}).get("nickname", ""),
        "主机": subtask.get("computer_sn", ""),
        "任务ID": task.get("out_task_id", ""),
        "场景": scene_name,
        "任务名": task.get("name", ""),
        "任务英文名": task.get("en_name", ""),
        "采集时长": task.get("time_limit"),
        "优先级": "" if priority is None else f"P{priority}",
        "目标采集数": target_data_count,
        "已采集": current_data_count,
        "已通过": pass_count,
        "已通过时长(秒)": pass_duration,
        "通过率": cacu_pass_percent(pass_count, current_data_count),
        "绩效": cacu_performance(pass_count, target_data_count),
        "自动评级": cacu_auto_performance_level(pass_count, target_data_count),
        "手动评级": subtask.get("manual_performance_level"),
    }


def main() -> int:
    load_dotenv()
    args = parse_args()
    mongo_url = args.mongo_url or settings.mongo_url
    db_name = resolve_db_name(mongo_url)
    client = MongoClient(mongo_url)
    db = client[db_name]

    tenant_id = ObjectId(args.tenant_id)
    start, end = date_to_utc_range(args.target_date)

    subtask_filter = {
        "tenant_id": tenant_id,
        "status": {"$ne": "DELETE"},
        "start_date": {"$gte": start, "$lt": end},
    }
    subtasks = list(db["sub_task"].find(subtask_filter))
    if not subtasks:
        print(f"未找到排期: tenant_id={args.tenant_id} target_date={args.target_date}")
        return 1

    task_ids = [doc["task_id"] for doc in subtasks if doc.get("task_id")]
    user_emails = [doc["user"] for doc in subtasks if doc.get("user")]

    tasks = {
        doc["_id"]: doc
        for doc in db["task"].find(
            {"_id": {"$in": task_ids}},
            {
                "out_task_id": 1,
                "scene_type": 1,
                "name": 1,
                "en_name": 1,
                "time_limit": 1,
                "priority": 1,
            },
        )
    }
    users = {
        doc["email"]: doc
        for doc in db["user"].find(
            {"email": {"$in": user_emails}},
            {"email": 1, "nickname": 1},
        )
    }

    scene_codes = [
        task.get("scene_type") for task in tasks.values() if task.get("scene_type")
    ]
    scenes = {
        doc["code"]: doc.get("name", "")
        for doc in db["scene"].find(
            {"tenant_id": tenant_id, "code": {"$in": scene_codes}},
            {"code": 1, "name": 1},
        )
    }

    stats_pipeline = [
        {
            "$match": {
                "tenant_id": tenant_id,
                "sub_task_id": {"$in": [doc["_id"] for doc in subtasks]},
                "status": {"$ne": "DELETE"},
                "baseline0": "PASS",
            }
        },
        {
            "$group": {
                "_id": "$sub_task_id",
                "pass_count": {"$sum": 1},
                "pass_duration": {"$sum": {"$ifNull": ["$duration", 0]}},
            }
        },
    ]
    stats_map = {
        doc["_id"]: {
            "pass_count": doc.get("pass_count", 0),
            "pass_duration": doc.get("pass_duration", 0),
        }
        for doc in db["data"].aggregate(stats_pipeline)
    }

    subtasks.sort(
        key=lambda doc: (
            str(doc.get("workstation", "")),
            str(doc.get("computer_sn", "")),
            str(doc.get("task_id", "")),
        )
    )

    rows = []
    for subtask in subtasks:
        task = tasks.get(subtask.get("task_id"), {})
        user = users.get(subtask.get("user"))
        scene_name = scenes.get(task.get("scene_type"), "")
        stats = stats_map.get(subtask["_id"], {"pass_count": 0, "pass_duration": 0})
        rows.append(build_row(subtask, task, user, scene_name, stats))

    output = (
        Path(args.output)
        if args.output
        else Path("scripts")
        / f"subtask_export_baseline0_{args.target_date.isoformat()}.xlsx"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_excel(output, index=False, sheet_name="subtask Export")

    print(f"导出完成: {output}")
    print(f"排期数: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
