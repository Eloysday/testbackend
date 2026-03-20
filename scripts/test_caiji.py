#!/usr/bin/env python3
import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import requests


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="按采集链路测试接口：登录 -> 查询今日排期 -> 接排期 -> 上传数据 -> TOS回传"
    )
    parser.add_argument(
        "--base-url",
        default="https://dataplatform.lumosbot.tech/api/v1",
        help="API 基础地址，默认 https://dataplatform.lumosbot.tech/api/v1",
    )
    parser.add_argument("--username", required=True, help="登录邮箱")
    parser.add_argument("--password", required=True, help="登录密码")
    parser.add_argument("--workstation", required=True, help="查询今日排期用的工位号")
    parser.add_argument(
        "--task-type",
        default=None,
        help="查询今日排期时附带的任务类型，默认不传",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=30,
        help="上传测试数据的 duration，默认 30 秒",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只跑到查询今日排期，不执行接排期/上传数据/回传",
    )
    return parser.parse_args()


def now_iso() -> str:
    return (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )


def ensure_ok(resp: requests.Response, step: str) -> Dict[str, Any]:
    try:
        payload = resp.json()
    except Exception as exc:
        raise RuntimeError(
            f"{step} 返回非 JSON，status={resp.status_code} body={resp.text}"
        ) from exc

    if resp.status_code >= 400:
        raise RuntimeError(
            f"{step} HTTP失败，status={resp.status_code} body={json.dumps(payload, ensure_ascii=False)}"
        )
    if payload.get("code") != 0:
        raise RuntimeError(
            f"{step} 业务失败，code={payload.get('code')} msg={payload.get('msg')}"
        )
    return payload


def print_payload(title: str, payload: Dict[str, Any]) -> None:
    print(f"{title} 返回:")
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def login(base_url: str, username: str, password: str) -> Dict[str, Any]:
    resp = requests.post(
        f"{base_url}/auth/login",
        data={"username": username, "password": password},
        timeout=30,
    )
    payload = ensure_ok(resp, "登录")
    return payload["data"]


def make_authenticated_request(
    method: str,
    url: str,
    token: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    json_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if json_data is not None:
        headers["Content-Type"] = "application/json"

    resp = requests.request(
        method=method.upper(),
        url=url,
        headers=headers,
        params=params,
        json=json_data,
        timeout=30,
    )
    return ensure_ok(resp, f"{method.upper()} {url}")


def list_today_tasks(
    base_url: str, token: str, workstation: str, task_type: Optional[str]
) -> list[Dict[str, Any]]:
    params: Dict[str, Any] = {"workstation": workstation}
    if task_type:
        params["task_type"] = task_type
    payload = make_authenticated_request(
        "GET",
        f"{base_url}/subtask/today_tasks",
        token,
        params=params,
    )
    tasks = payload.get("data") or []
    if not tasks:
        print_payload("查询今日排期(空结果)", payload)
        raise RuntimeError("查询今日排期成功，但没有可用排期")
    return tasks


def accept_subtask(
    base_url: str, token: str, subtask_id: str, workstation: Optional[str]
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}
    if workstation:
        params["workstation"] = workstation
    payload = make_authenticated_request(
        "PUT",
        f"{base_url}/subtask/accept/{subtask_id}",
        token,
        params=params,
    )
    return payload["data"]


def create_data(
    base_url: str,
    token: str,
    task: Dict[str, Any],
    duration: int,
) -> Dict[str, Any]:
    created_at = datetime.now(timezone.utc)
    date_str = created_at.strftime("%Y%m%d")
    time_str = created_at.strftime("%H%M%S")
    unique_suffix = uuid.uuid4().hex[:8]
    session_path = (
        f"all_raw_data/{date_str}/"
        f"task_{task.get('out_task_id') or task['task_id']}_api_test/"
        f"background_01/multi_sessions_{date_str}_{time_str}/session_{unique_suffix}"
    )
    payload = {
        "task_id": task["task_id"],
        "sub_task_id": task["sub_task_id"],
        "session_path": session_path,
        "duration": duration,
        "workstation": task.get("workstation"),
        "computer_sn": task.get("computer_sn"),
        "bg": "default",
        "collect_at": now_iso(),
        "arms": [
            {
                "arm": "single",
                "merged_status": "PASS",
                "data_status": "PASS",
                "overall_status": "PASS",
                "evaluate_status": "FAIL",
                "skipped_count": 0,
            }
        ],
    }
    body = make_authenticated_request(
        "POST",
        f"{base_url}/data/",
        token,
        json_data=payload,
    )
    return body["data"]


def callback_upload_tos(base_url: str, token: str, session_path: str) -> Dict[str, Any]:
    payload = {
        "session_path": session_path,
        "upload_tos": False,
        "upload_size_bytes": 123456,
        "upload_started_at": now_iso(),
        "upload_finished_at": now_iso(),
        "upload_duration_seconds": 1.23,
    }
    body = make_authenticated_request(
        "PUT",
        f"{base_url}/data/",
        token,
        json_data=payload,
    )
    return body["data"]


def main() -> int:
    args = parse_args()
    base_url = args.base_url.rstrip("/")

    print(f"[1/5] 登录: {args.username}")
    profile = login(base_url, args.username, args.password)
    token = profile["accessToken"]
    print(
        f"  登录成功: nickname={profile.get('nickname')} tenant_id={profile.get('tenant_id')}"
    )

    print(
        f"[2/5] 查询今日排期: workstation={args.workstation} task_type={args.task_type}"
    )
    tasks = list_today_tasks(base_url, token, args.workstation, args.task_type)
    task = tasks[0]
    print(
        "  命中排期:"
        f" sub_task_id={task.get('sub_task_id')}"
        f" task_id={task.get('task_id')}"
        f" out_task_id={task.get('out_task_id')}"
        f" name={task.get('name')}"
    )

    if args.dry_run:
        print("dry-run 模式结束，未执行接排期/上传数据/回传。")
        return 0

    print(f"[3/5] 接排期: sub_task_id={task.get('sub_task_id')}")
    accepted = accept_subtask(
        base_url,
        token,
        task["sub_task_id"],
        args.workstation,
    )
    print(
        f"  接排期成功: user={accepted.get('user')} workstation={accepted.get('workstation')}"
    )

    print("[4/5] 上传数据")
    created = create_data(base_url, token, task, args.duration)
    print(
        f"  上传成功: data_id={created.get('id')} session_path={created.get('session_path')}"
    )

    time.sleep(0.2)

    print("[5/5] 数据上传TOS后结果回传")
    updated = callback_upload_tos(base_url, token, created["session_path"])
    print(
        "  回传成功:"
        f" upload_tos={updated.get('upload_tos')}"
        f" upload_size_bytes={updated.get('upload_size_bytes')}"
    )

    print("采集链路测试完成。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("用户中断", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"执行失败: {exc}", file=sys.stderr)
        raise SystemExit(1)
