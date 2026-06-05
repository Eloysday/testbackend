from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from typing import Any, Optional
from urllib.parse import parse_qs

import jwt
from beanie import PydanticObjectId
from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.logging_config import logger
from app.models.audit_log import AuditLog
from app.models.delivery import Delivery
from app.models.diagnostic import DiagnosticCategory, DiagnosticProblem
from app.models.project import Project
from app.models.role import Role
from app.models.task import Task
from app.models.team import Team
from app.models.ticket import Ticket
from app.models.user import User
from app.schemas.audit_log_schema import AuditLogRead
from app.schemas.response import PaginationModel


AUDIT_ACTUAL_MODULES = {
    "user": {"label": "用户", "path_prefixes": ["/api/v1/admin/user", "/api/v1/user"]},
    "role": {"label": "角色", "path_prefixes": ["/api/v1/role"]},
    "permission": {"label": "权限", "path_prefixes": ["/api/v1/permission"]},
    "team": {"label": "小组", "path_prefixes": ["/api/v1/team"]},
    "company": {"label": "外包公司", "path_prefixes": ["/api/v1/company"]},
    "project": {"label": "项目", "path_prefixes": ["/api/v1/project"]},
    "task": {"label": "任务", "path_prefixes": ["/api/v1/task"]},
    "subtask": {
        "label": "排期",
        "path_prefixes": ["/api/v1/sub_task", "/api/v1/subtask"],
    },
    "workstation": {"label": "工位", "path_prefixes": ["/api/v1/workstation"]},
    "scene": {"label": "场景", "path_prefixes": ["/api/v1/scene"]},
    "tag": {"label": "标签", "path_prefixes": ["/api/v1/tag"]},
    "tos_config": {"label": "上传配置", "path_prefixes": ["/api/v1/tos_config"]},
    "delivery": {"label": "交付", "path_prefixes": ["/api/v1/delivery"]},
    "offline_delivery": {
        "label": "线下交付",
        "path_prefixes": ["/api/v1/offline_delivery"],
    },
    "ticket": {"label": "工单", "path_prefixes": ["/api/v1/ticket"]},
    "diagnostic": {"label": "智能诊断库", "path_prefixes": ["/api/v1/diagnostic"]},
    "auth": {"label": "登录", "path_prefixes": ["/api/v1/auth"]},
    "tenant": {"label": "租户", "path_prefixes": ["/api/v1/tenant"]},
    "statistics": {"label": "统计", "path_prefixes": ["/api/v1/statistics"]},
    "download": {"label": "下载", "path_prefixes": ["/api/v1/download"]},
    "data": {"label": "数据", "path_prefixes": ["/api/v1/data"]},
}

AUDIT_MODULES = {
    "user_management": {
        "label": "用户管理",
        "actual_modules": ["user", "team", "company"],
    },
    "project_management": {
        "label": "项目管理",
        "actual_modules": ["project"],
    },
    "task_management": {
        "label": "任务管理",
        "actual_modules": ["task"],
    },
    "schedule_management": {
        "label": "排期管理",
        "actual_modules": ["subtask", "workstation"],
    },
    "permission_config": {
        "label": "权限配置",
        "actual_modules": ["role", "permission"],
    },
    "system": {
        "label": "系统",
        "actual_modules": ["auth", "tenant", "statistics", "scene", "tos_config"],
    },
    "delivery": {
        "label": "交付管理",
        "actual_modules": ["delivery", "offline_delivery"],
    },
    "ticket": {
        "label": "工单管理",
        "actual_modules": ["ticket", "diagnostic"],
    },
}

AUDIT_MODULE_LABELS = {key: value["label"] for key, value in AUDIT_MODULES.items()}
AUDIT_HIDDEN_MODULES = {"permission_config"}
AUDIT_HIDDEN_ACTUAL_MODULES = {
    actual_module
    for module, config in AUDIT_MODULES.items()
    if module in AUDIT_HIDDEN_MODULES
    for actual_module in config["actual_modules"]
}

AUDIT_USER_PERMISSION_MODULES = {"user", "role", "permission", "team", "company"}
AUDIT_PROJECT_TASK_MODULES = {"project", "task"}
AUDIT_SCHEDULE_CONFIG_MODULES = {
    "subtask",
    "workstation",
    "scene",
    "tag",
    "tos_config",
}
AUDIT_DELIVERY_MODULES = {"delivery", "offline_delivery"}
AUDIT_TICKET_MODULES = {"ticket", "diagnostic"}

AUDIT_DISPLAY_EXCLUDED_PATH_KEYWORDS = {
    "/api/v1/delivery/preview",
    "/api/v1/task/unlisted",
    "/api/v1/task/translate",
    "prepare_direct_video_upload",
    "confirm_direct_video_upload",
}

AUDIT_DISPLAY_FORMATTER_KEYS = {
    "POST /api/v1/auth/login",
    "POST /api/v1/auth/bearer/login",
    "POST /api/v1/admin/user",
    "POST /api/v1/admin/user/reset_password",
    "POST /api/v1/admin/user/:id/assign",
    "PUT /api/v1/admin/user/:id",
    "PATCH /api/v1/admin/user/:id",
    "POST /api/v1/team",
    "PUT /api/v1/team/:id",
    "PATCH /api/v1/team/:id",
    "PUT /api/v1/team/:id/leader",
    "PATCH /api/v1/team/:id/leader",
    "POST /api/v1/team/:id/leader",
    "PUT /api/v1/tos_config/:id",
    "PATCH /api/v1/tos_config/:id",
    "POST /api/v1/workstation",
    "PUT /api/v1/workstation/:id",
    "PATCH /api/v1/workstation/:id",
    "POST /api/v1/ticket/diagnostic-used",
    "POST /api/v1/ticket/:id/return",
    "POST /api/v1/ticket/:id/assign",
    "POST /api/v1/ticket/:id/cancel",
    "POST /api/v1/ticket/online-help",
    "POST /api/v1/ticket/self-handling",
    "DELETE /api/v1/diagnostic/category/:id",
    "PUT /api/v1/diagnostic/category/:id",
    "PATCH /api/v1/diagnostic/category/:id",
    "POST /api/v1/diagnostic/category",
    "POST /api/v1/diagnostic/problem",
    "DELETE /api/v1/diagnostic/problem/:id",
    "POST /api/v1/delivery",
    "POST /api/v1/delivery/:id/retry-tos",
    "POST /api/v1/delivery/:id/execute",
    "POST /api/v1/project",
    "PUT /api/v1/project/:id",
    "PATCH /api/v1/project/:id",
    "DELETE /api/v1/project/:id",
    "PUT /api/v1/project/close/:id",
    "PUT /api/v1/project/reopen/:id",
    "POST /api/v1/task",
    "PUT /api/v1/task/:id",
    "PATCH /api/v1/task/:id",
    "PUT /api/v1/task/close/:id",
    "PUT /api/v1/task/reopen/:id",
    "PUT /api/v1/task/dispatch/:id",
    "PUT /api/v1/task/assign_team_leader/:id",
    "POST /api/v1/subtask",
    "PUT /api/v1/subtask/:id",
    "DELETE /api/v1/subtask/:id",
    "PUT /api/v1/subtask/close/:id",
    "PUT /api/v1/subtask/reopen/:id",
    "PUT /api/v1/subtask/accept/:id",
    "POST /api/v1/data",
    "PUT /api/v1/data",
}

AUDIT_SEARCH_FIELD_LABELS = {
    "email": "邮箱",
    "mobile": "手机号",
    "phone": "手机号",
    "roles": "角色",
    "role": "角色",
    "role_code": "角色",
    "is_active": "启用状态 启用 停用",
    "status": "状态",
    "name": "名称",
    "nickname": "姓名",
    "member_emails": "成员",
    "group_leader_email": "组长",
    "team_leader_email": "组长",
    "assignee_email": "处理人",
    "operator_email": "操作人",
    "ticket_no": "工单号",
    "out_task_id": "任务ID ID",
    "order_id": "订单号",
    "demander": "需求方",
    "delivery_date": "交付日期",
    "expected_delivery_date": "期望交付日期",
    "production_owner": "生产主管",
    "delivery_owner": "交付主管",
    "close_reason": "关闭原因",
    "auto_closed_subtask_count": "同时关闭旗下排期",
    "company": "公司",
    "products": "商品",
    "deduplication_field": "去重字段",
    "deduplication_value": "去重值",
    "session_path": "数据路径",
    "upload_tos": "上传结果 成功 失败",
    "upload_duration_seconds": "耗时",
}

AUDIT_SEARCH_VALUE_LABELS = {
    True: "是 启用 开启 成功",
    False: "否 停用 关闭 失败",
    "true": "是 启用 开启 成功",
    "false": "否 停用 关闭 失败",
    "NORMAL": "正常 开启",
    "CLOSE": "关闭 已关闭",
    "DELETE": "删除 已删除",
}

AUDIT_KEYWORD_SCAN_LIMIT = 1000


class AuditService:
    AUDIT_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
    AUDIT_GET_PATHS = {"/api/v1/data/export"}
    SENSITIVE_KEYS = {
        "password",
        "old_password",
        "new_password",
        "hashed_password",
        "access_token",
        "refresh_token",
        "authorization",
        "token",
        "secret",
        "secret_access_key",
        "session_token",
        "tos_ak",
        "tos_sk",
    }

    @staticmethod
    def _path_prefix_regex(prefixes: list[str]) -> str:
        escaped_prefixes = [re.escape(prefix.rstrip("/")) for prefix in prefixes]
        return rf"^({'|'.join(escaped_prefixes)})(/|$)"

    @staticmethod
    def _module_path_filter(module: str) -> Optional[dict]:
        if not module or module == "all":
            return None
        if module in AUDIT_ACTUAL_MODULES:
            return {"module": module}
        config = AUDIT_MODULES.get(module)
        if not config:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"未知日志模块: {module}",
            )
        return {"module": {"$in": config["actual_modules"]}}

    @staticmethod
    def resolve_module(path: str) -> tuple[str, str]:
        for module, config in AUDIT_ACTUAL_MODULES.items():
            for prefix in config["path_prefixes"]:
                normalized_prefix = prefix.rstrip("/")
                if path == normalized_prefix or path.startswith(
                    f"{normalized_prefix}/"
                ):
                    return module, config["label"]
        return "uncategorized", "未分类"

    @staticmethod
    def _to_read(
        doc: AuditLog,
        operator_names: Optional[dict[str, str]] = None,
        ticket_no_map: Optional[dict[str, str]] = None,
        user_name_map: Optional[dict[str, str]] = None,
        diagnostic_name_map: Optional[dict[str, str]] = None,
        task_info_map: Optional[dict[str, dict[str, Optional[str]]]] = None,
        role_name_map: Optional[dict[str, str]] = None,
        target_user_map: Optional[dict[str, dict[str, Optional[str]]]] = None,
        project_name_map: Optional[dict[str, str]] = None,
        team_name_map: Optional[dict[str, str]] = None,
        delivery_order_map: Optional[dict[str, str]] = None,
    ) -> AuditLogRead:
        module = doc.module
        if module in AUDIT_ACTUAL_MODULES:
            module_label = AUDIT_ACTUAL_MODULES[module]["label"]
        else:
            module, module_label = AuditService.resolve_module(doc.path)
        operator_name = None
        if operator_names and doc.operator_id:
            operator_name = operator_names.get(str(doc.operator_id))
        ticket_no = None
        ticket_id = AuditService._ticket_id_from_path(doc.path)
        if ticket_id and ticket_no_map:
            ticket_no = ticket_no_map.get(ticket_id)
        diagnostic_resource_name = None
        diagnostic_id = AuditService._diagnostic_id_from_path(doc.path)
        if diagnostic_id and diagnostic_name_map:
            diagnostic_resource_name = diagnostic_name_map.get(diagnostic_id)
        task_name = None
        out_task_id = None
        task_id = AuditService._task_id_from_path(doc.path)
        if task_id and task_info_map:
            task_info = task_info_map.get(task_id) or {}
            task_name = task_info.get("name")
            out_task_id = task_info.get("out_task_id")
        auto_closed_subtask_count = AuditService._auto_closed_subtask_count_from_body(
            doc.request_body
        )
        target_user_name = None
        target_user_email = None
        target_user_id = AuditService._target_user_id_from_path(doc.path)
        if target_user_id and target_user_map:
            target_user = target_user_map.get(target_user_id) or {}
            target_user_name = target_user.get("name")
            target_user_email = target_user.get("email")
        project_name = None
        project_id = AuditService._project_id_from_path(doc.path)
        if project_id and project_name_map:
            project_name = project_name_map.get(project_id)
        team_name = None
        team_id = AuditService._team_id_from_path(doc.path)
        if team_id and team_name_map:
            team_name = team_name_map.get(team_id)
        delivery_order_id = None
        delivery_id = AuditService._delivery_id_from_path(doc.path)
        if delivery_id and delivery_order_map:
            delivery_order_id = delivery_order_map.get(delivery_id)
        related_user_names = {}
        if user_name_map:
            related_user_names = {
                email: user_name_map[email]
                for email in AuditService._emails_from_values(
                    doc.query_params, doc.request_body
                )
                if email in user_name_map
            }
        return AuditLogRead(
            id=doc.id,
            created_at=doc.created_at,
            tenant_id=doc.tenant_id,
            operator_id=doc.operator_id,
            operator_name=operator_name,
            operator_email=doc.operator_email,
            ticket_no=ticket_no,
            target_user_name=target_user_name,
            target_user_email=target_user_email,
            project_name=project_name,
            team_name=team_name,
            task_name=task_name,
            out_task_id=out_task_id,
            auto_closed_subtask_count=auto_closed_subtask_count,
            delivery_order_id=delivery_order_id,
            diagnostic_resource_name=diagnostic_resource_name,
            related_user_names=related_user_names,
            role_names=role_name_map or {},
            method=doc.method,
            path=doc.path,
            module=module,
            module_label=module_label,
            query_params=doc.query_params,
            request_body=doc.request_body,
            status_code=doc.status_code,
            success=doc.success,
            duration_ms=doc.duration_ms,
            client_ip=doc.client_ip,
            user_agent=doc.user_agent,
            content_type=doc.content_type,
        )

    @staticmethod
    def _ticket_id_from_path(path: str) -> Optional[str]:
        match = re.match(r"^/api/v1/ticket/([a-f0-9]{24})(?:/|$)", path)
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _diagnostic_id_from_path(path: str) -> Optional[str]:
        match = re.match(
            r"^/api/v1/diagnostic/(?:category|problem)/([a-f0-9]{24})(?:/|$)",
            path,
        )
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _task_id_from_path(path: str) -> Optional[str]:
        match = re.match(
            r"^/api/v1/task/(?:close|reopen|dispatch|assign_team_leader)/([a-f0-9]{24})(?:/|$)",
            path,
        )
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _auto_closed_subtask_count_from_body(request_body: Any) -> Optional[int]:
        if not isinstance(request_body, dict):
            return None

        value = request_body.get("auto_closed_subtask_count")
        if value in (None, ""):
            value = request_body.get("autoClosedSubtaskCount")
        if value in (None, ""):
            return None

        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _project_id_from_path(path: str) -> Optional[str]:
        match = re.match(
            r"^/api/v1/project/(?:(?:close|reopen)/)?([a-f0-9]{24})(?:/|$)",
            path,
        )
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _target_user_id_from_path(path: str) -> Optional[str]:
        match = re.match(r"^/api/v1/admin/user/([a-f0-9]{24})(?:/|$)", path)
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _team_id_from_path(path: str) -> Optional[str]:
        match = re.match(r"^/api/v1/team/([a-f0-9]{24})(?:/|$)", path)
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _delivery_id_from_path(path: str) -> Optional[str]:
        match = re.match(r"^/api/v1/delivery/([a-f0-9]{24})(?:/|$)", path)
        if not match:
            return None
        return match.group(1)

    @staticmethod
    def _is_display_excluded_path(path: str) -> bool:
        lowered_path = path.lower()
        return any(
            keyword.lower() in lowered_path
            for keyword in AUDIT_DISPLAY_EXCLUDED_PATH_KEYWORDS
        )

    @staticmethod
    def _normalized_path(path: str) -> str:
        clean_path = path.split("?")[0].rstrip("/") or "/"
        return "/".join(
            ":id" if re.match(r"^[a-f0-9]{24}$", part) or part.isdigit() else part
            for part in clean_path.split("/")
        )

    @staticmethod
    def _has_display_formatter(method: str, path: str) -> bool:
        key = f"{method.upper()} {AuditService._normalized_path(path)}"
        return key in AUDIT_DISPLAY_FORMATTER_KEYS

    @staticmethod
    def _is_displayable_log(doc: AuditLog) -> bool:
        return not AuditService._is_display_excluded_path(
            doc.path
        ) and AuditService._has_display_formatter(doc.method, doc.path)

    @staticmethod
    def _action_keywords(method: str, path: str, success: bool) -> list[str]:
        key = f"{method.upper()} {AuditService._normalized_path(path)}"
        action_map = {
            "POST /api/v1/auth/login": "登录",
            "POST /api/v1/auth/bearer/login": "登录",
            "POST /api/v1/admin/user": "新增用户",
            "POST /api/v1/admin/user/": "新增用户",
            "POST /api/v1/admin/user/reset_password": "重置用户密码",
            "POST /api/v1/admin/user/reset_password/": "重置用户密码",
            "POST /api/v1/admin/user/:id/assign": "分配角色",
            "PUT /api/v1/admin/user/:id": "修改用户",
            "PUT /api/v1/admin/user/:id/": "修改用户",
            "PATCH /api/v1/admin/user/:id": "修改用户",
            "PATCH /api/v1/admin/user/:id/": "修改用户",
            "POST /api/v1/team": "新增小组",
            "POST /api/v1/team/": "新增小组",
            "PUT /api/v1/team/:id": "修改小组",
            "PUT /api/v1/team/:id/": "修改小组",
            "PATCH /api/v1/team/:id": "修改小组",
            "PATCH /api/v1/team/:id/": "修改小组",
            "PUT /api/v1/team/:id/leader": "设置小组组长",
            "POST /api/v1/delivery": "新增线上交付",
            "POST /api/v1/delivery/": "新增线上交付",
            "POST /api/v1/delivery/:id/retry-tos": "重试线上交付",
            "POST /api/v1/delivery/:id/execute": "发起线上交付",
            "POST /api/v1/project": "新增项目",
            "PUT /api/v1/project/:id": "修改项目",
            "PATCH /api/v1/project/:id": "修改项目",
            "DELETE /api/v1/project/:id": "删除项目",
            "PUT /api/v1/project/close/:id": "关闭项目",
            "PUT /api/v1/project/reopen/:id": "重新打开项目",
            "POST /api/v1/task": "新增任务",
            "POST /api/v1/task/": "新增任务",
            "PUT /api/v1/task/:id": "修改任务",
            "PATCH /api/v1/task/:id": "修改任务",
            "PUT /api/v1/task/close/:id": "关闭任务",
            "PUT /api/v1/task/reopen/:id": "重新打开任务",
            "PUT /api/v1/task/dispatch/:id": "下发任务",
            "PUT /api/v1/task/assign_team_leader/:id": "指派督导",
            "POST /api/v1/subtask": "新增排期",
            "PUT /api/v1/subtask/:id": "修改排期",
            "DELETE /api/v1/subtask/:id": "删除排期",
            "PUT /api/v1/subtask/close/:id": "关闭排期",
            "PUT /api/v1/subtask/reopen/:id": "重新打开排期",
            "PUT /api/v1/subtask/accept/:id": "领取排期",
            "POST /api/v1/data": "采集数据",
            "POST /api/v1/data/": "采集数据",
            "PUT /api/v1/data": "上传数据结果",
            "PUT /api/v1/data/": "上传数据结果",
            "POST /api/v1/ticket/:id/return": "退回工单",
            "POST /api/v1/ticket/:id/assign": "指派工单",
            "POST /api/v1/ticket/:id/cancel": "取消工单",
            "POST /api/v1/ticket/online-help": "发起在线帮助",
            "POST /api/v1/ticket/self-handling": "自行处理工单",
            "POST /api/v1/ticket/diagnostic-used": "使用智能诊断",
            "POST /api/v1/diagnostic/category": "新增诊断分类",
            "PUT /api/v1/diagnostic/category/:id": "修改诊断分类",
            "DELETE /api/v1/diagnostic/category/:id": "删除诊断分类",
            "POST /api/v1/diagnostic/problem": "新增诊断问题",
            "DELETE /api/v1/diagnostic/problem/:id": "删除诊断问题",
        }
        status_text = "成功" if success else "失败"
        return [action_map.get(key, ""), status_text]

    @staticmethod
    async def _operator_name_map(docs: list[AuditLog]) -> dict[str, str]:
        operator_ids = list(
            {doc.operator_id for doc in docs if doc.operator_id is not None}
        )
        if not operator_ids:
            return {}

        users = (
            await User.get_motor_collection()
            .find(
                {"_id": {"$in": operator_ids}},
                {"_id": 1, "nickname": 1, "email": 1},
            )
            .to_list(length=None)
        )
        return {
            str(user["_id"]): (user.get("nickname") or user.get("email") or "")
            for user in users
        }

    @staticmethod
    async def _user_identity_maps(
        docs: list[AuditLog],
    ) -> tuple[dict[str, str], dict[str, str]]:
        operator_ids = list(
            {doc.operator_id for doc in docs if doc.operator_id is not None}
        )
        related_emails: set[str] = set()
        for doc in docs:
            related_emails.update(
                AuditService._emails_from_values(doc.query_params, doc.request_body)
            )

        filters = []
        if operator_ids:
            filters.append({"_id": {"$in": operator_ids}})
        if related_emails:
            filters.append({"email": {"$in": list(related_emails)}})
        if not filters:
            return {}, {}

        query = filters[0] if len(filters) == 1 else {"$or": filters}
        users = (
            await User.get_motor_collection()
            .find(
                query,
                {"_id": 1, "nickname": 1, "email": 1},
            )
            .to_list(length=None)
        )

        operator_names = {
            str(user["_id"]): (user.get("nickname") or user.get("email") or "")
            for user in users
            if user.get("_id") in operator_ids
        }
        related_user_names = {
            user["email"]: (user.get("nickname") or user["email"])
            for user in users
            if user.get("email") in related_emails
        }
        return operator_names, related_user_names

    @staticmethod
    async def _ticket_no_map(docs: list[AuditLog]) -> dict[str, str]:
        ticket_ids: list[PydanticObjectId] = []
        for doc in docs:
            ticket_id = AuditService._ticket_id_from_path(doc.path)
            if not ticket_id:
                continue
            try:
                ticket_ids.append(PydanticObjectId(ticket_id))
            except Exception:
                continue
        if not ticket_ids:
            return {}

        tickets = (
            await Ticket.get_motor_collection()
            .find(
                {"_id": {"$in": list(set(ticket_ids))}},
                {"_id": 1, "ticket_no": 1},
            )
            .to_list(length=None)
        )
        return {str(ticket["_id"]): ticket.get("ticket_no", "") for ticket in tickets}

    @staticmethod
    async def _diagnostic_name_map(docs: list[AuditLog]) -> dict[str, str]:
        category_ids: list[PydanticObjectId] = []
        problem_ids: list[PydanticObjectId] = []
        for doc in docs:
            match = re.match(
                r"^/api/v1/diagnostic/(category|problem)/([a-f0-9]{24})(?:/|$)",
                doc.path,
            )
            if not match:
                continue
            try:
                object_id = PydanticObjectId(match.group(2))
            except Exception:
                continue
            if match.group(1) == "category":
                category_ids.append(object_id)
            else:
                problem_ids.append(object_id)

        result: dict[str, str] = {}
        if category_ids:
            categories = (
                await DiagnosticCategory.get_motor_collection()
                .find(
                    {"_id": {"$in": list(set(category_ids))}},
                    {"_id": 1, "name": 1},
                )
                .to_list(length=None)
            )
            result.update(
                {
                    str(category["_id"]): category.get("name", "")
                    for category in categories
                }
            )
        if problem_ids:
            problems = (
                await DiagnosticProblem.get_motor_collection()
                .find(
                    {"_id": {"$in": list(set(problem_ids))}},
                    {"_id": 1, "title": 1},
                )
                .to_list(length=None)
            )
            result.update(
                {str(problem["_id"]): problem.get("title", "") for problem in problems}
            )
        return result

    @staticmethod
    async def _task_info_map(
        docs: list[AuditLog],
    ) -> dict[str, dict[str, Optional[str]]]:
        task_ids: list[PydanticObjectId] = []
        for doc in docs:
            task_id = AuditService._task_id_from_path(doc.path)
            if not task_id:
                continue
            try:
                task_ids.append(PydanticObjectId(task_id))
            except Exception:
                continue
        if not task_ids:
            return {}

        tasks = (
            await Task.get_motor_collection()
            .find(
                {"_id": {"$in": list(set(task_ids))}},
                {"_id": 1, "name": 1, "out_task_id": 1},
            )
            .to_list(length=None)
        )
        return {
            str(task["_id"]): {
                "name": task.get("name"),
                "out_task_id": task.get("out_task_id"),
            }
            for task in tasks
        }

    @staticmethod
    async def _project_name_map(docs: list[AuditLog]) -> dict[str, str]:
        project_ids: list[PydanticObjectId] = []
        for doc in docs:
            project_id = AuditService._project_id_from_path(doc.path)
            if not project_id:
                continue
            try:
                project_ids.append(PydanticObjectId(project_id))
            except Exception:
                continue
        if not project_ids:
            return {}

        projects = (
            await Project.get_motor_collection()
            .find(
                {"_id": {"$in": list(set(project_ids))}},
                {"_id": 1, "name": 1},
            )
            .to_list(length=None)
        )
        return {str(project["_id"]): project.get("name", "") for project in projects}

    @staticmethod
    async def _target_user_map(
        docs: list[AuditLog],
    ) -> dict[str, dict[str, Optional[str]]]:
        user_ids: list[PydanticObjectId] = []
        for doc in docs:
            user_id = AuditService._target_user_id_from_path(doc.path)
            if not user_id:
                continue
            try:
                user_ids.append(PydanticObjectId(user_id))
            except Exception:
                continue
        if not user_ids:
            return {}

        users = (
            await User.get_motor_collection()
            .find(
                {"_id": {"$in": list(set(user_ids))}},
                {"_id": 1, "nickname": 1, "email": 1},
            )
            .to_list(length=None)
        )
        return {
            str(user["_id"]): {
                "name": user.get("nickname") or user.get("email"),
                "email": user.get("email"),
            }
            for user in users
        }

    @staticmethod
    async def _team_name_map(docs: list[AuditLog]) -> dict[str, str]:
        team_ids: list[PydanticObjectId] = []
        for doc in docs:
            team_id = AuditService._team_id_from_path(doc.path)
            if not team_id:
                continue
            try:
                team_ids.append(PydanticObjectId(team_id))
            except Exception:
                continue
        if not team_ids:
            return {}

        teams = (
            await Team.get_motor_collection()
            .find(
                {"_id": {"$in": list(set(team_ids))}},
                {"_id": 1, "name": 1},
            )
            .to_list(length=None)
        )
        return {str(team["_id"]): team.get("name", "") for team in teams}

    @staticmethod
    async def _delivery_order_map(docs: list[AuditLog]) -> dict[str, str]:
        delivery_ids: list[PydanticObjectId] = []
        for doc in docs:
            delivery_id = AuditService._delivery_id_from_path(doc.path)
            if not delivery_id:
                continue
            try:
                delivery_ids.append(PydanticObjectId(delivery_id))
            except Exception:
                continue
        if not delivery_ids:
            return {}

        deliveries = (
            await Delivery.get_motor_collection()
            .find(
                {"_id": {"$in": list(set(delivery_ids))}},
                {"_id": 1, "order_id": 1},
            )
            .to_list(length=None)
        )
        return {
            str(delivery["_id"]): delivery.get("order_id", "")
            for delivery in deliveries
        }

    @staticmethod
    def _emails_from_values(*values: Any) -> set[str]:
        emails: set[str] = set()
        user_name_keys = {
            "member_emails",
            "group_leader_email",
            "team_leader_email",
            "assignee_email",
            "operator_email",
            "production_owner",
            "delivery_owner",
        }

        def collect(value: Any, key: str = "") -> None:
            if isinstance(value, dict):
                for item_key, item in value.items():
                    collect(item, item_key)
                return
            if isinstance(value, list):
                for item in value:
                    collect(item, key)
                return
            if (
                key in user_name_keys
                and isinstance(value, str)
                and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value)
            ):
                emails.add(value)

        for value in values:
            collect(value)
        return emails

    @staticmethod
    async def _user_name_by_email_map(docs: list[AuditLog]) -> dict[str, str]:
        emails: set[str] = set()
        for doc in docs:
            emails.update(
                AuditService._emails_from_values(doc.query_params, doc.request_body)
            )
        if not emails:
            return {}

        users = (
            await User.get_motor_collection()
            .find(
                {"email": {"$in": list(emails)}},
                {"_id": 0, "email": 1, "nickname": 1},
            )
            .to_list(length=None)
        )
        return {
            user["email"]: (user.get("nickname") or user["email"])
            for user in users
            if user.get("email")
        }

    @staticmethod
    def _role_codes_from_values(*values: Any) -> set[str]:
        codes: set[str] = set()

        def collect(key: str, value: Any) -> None:
            if isinstance(value, dict):
                for child_key, child_value in value.items():
                    collect(child_key, child_value)
                return
            if isinstance(value, list):
                if key in {"roles", "role_codes"} or (
                    key == "" and all(isinstance(item, str) for item in value)
                ):
                    for item in value:
                        if isinstance(item, str):
                            codes.add(item)
                    return
                for item in value:
                    collect(key, item)
                return
            if key in {"role", "role_code"} and isinstance(value, str):
                codes.add(value)

        for value in values:
            collect("", value)
        return codes

    @staticmethod
    async def _role_name_map(docs: list[AuditLog]) -> dict[str, str]:
        codes: set[str] = set()
        for doc in docs:
            codes.update(
                AuditService._role_codes_from_values(doc.query_params, doc.request_body)
            )
        if not codes:
            return {}

        roles = (
            await Role.get_motor_collection()
            .find(
                {"code": {"$in": list(codes)}},
                {"_id": 0, "code": 1, "name": 1},
            )
            .to_list(length=None)
        )
        return {role["code"]: role.get("name", role["code"]) for role in roles}

    @staticmethod
    async def _safe_enrichment_maps(
        docs: list[AuditLog], module: str = "all"
    ) -> tuple[
        dict[str, str],
        dict[str, str],
        dict[str, str],
        dict[str, dict[str, Optional[str]]],
        dict[str, str],
        dict[str, dict[str, Optional[str]]],
        dict[str, str],
        dict[str, str],
        dict[str, str],
    ]:
        async def safe_load(label: str, coro):
            try:
                return await coro
            except Exception as exc:
                logger.warning(f"加载审计日志{label}补全失败: {exc}")
                return {}

        module_enabled = {
            "ticket": module == "all" or module in AUDIT_TICKET_MODULES,
            "delivery": module == "all" or module in AUDIT_DELIVERY_MODULES,
            "project_task": module == "all"
            or module in AUDIT_PROJECT_TASK_MODULES
            or module in {"project_management", "task_management"},
            "user_permission": module == "all"
            or module in AUDIT_USER_PERMISSION_MODULES,
            "schedule_config": module == "all"
            or module in AUDIT_SCHEDULE_CONFIG_MODULES,
        }

        def has_path(pattern: str) -> bool:
            return any(re.match(pattern, doc.path) for doc in docs)

        def has_role_codes() -> bool:
            return any(
                AuditService._role_codes_from_values(doc.query_params, doc.request_body)
                for doc in docs
            )

        async def empty_map():
            return {}

        (
            ticket_no_map,
            user_name_map,
            diagnostic_name_map,
            task_info_map,
            role_name_map,
            target_user_map,
            project_name_map,
            team_name_map,
            delivery_order_map,
        ) = await asyncio.gather(
            safe_load("工单号", AuditService._ticket_no_map(docs))
            if module_enabled["ticket"]
            and has_path(r"^/api/v1/ticket/[a-f0-9]{24}(?:/|$)")
            else empty_map(),
            empty_map(),
            safe_load("诊断名称", AuditService._diagnostic_name_map(docs))
            if module_enabled["ticket"]
            and has_path(
                r"^/api/v1/diagnostic/(?:category|problem)/[a-f0-9]{24}(?:/|$)"
            )
            else empty_map(),
            safe_load("任务信息", AuditService._task_info_map(docs))
            if module_enabled["project_task"]
            and has_path(
                r"^/api/v1/task/(?:close|reopen|dispatch|assign_team_leader)/[a-f0-9]{24}(?:/|$)"
            )
            else empty_map(),
            safe_load("角色名称", AuditService._role_name_map(docs))
            if module_enabled["user_permission"] and has_role_codes()
            else empty_map(),
            safe_load("目标用户", AuditService._target_user_map(docs))
            if module_enabled["user_permission"]
            and has_path(r"^/api/v1/admin/user/[a-f0-9]{24}(?:/|$)")
            else empty_map(),
            safe_load("项目名称", AuditService._project_name_map(docs))
            if module_enabled["project_task"]
            and has_path(r"^/api/v1/project/(?:(?:close|reopen)/)?[a-f0-9]{24}(?:/|$)")
            else empty_map(),
            safe_load("小组名称", AuditService._team_name_map(docs))
            if module_enabled["user_permission"]
            and has_path(r"^/api/v1/team/[a-f0-9]{24}(?:/|$)")
            else empty_map(),
            safe_load("交付订单", AuditService._delivery_order_map(docs))
            if module_enabled["delivery"]
            and has_path(r"^/api/v1/delivery/[a-f0-9]{24}(?:/|$)")
            else empty_map(),
        )

        return (
            ticket_no_map,
            user_name_map,
            diagnostic_name_map,
            task_info_map,
            role_name_map,
            target_user_map,
            project_name_map,
            team_name_map,
            delivery_order_map,
        )

    @staticmethod
    def _contains_kw(value: Any, keyword: str) -> bool:
        if value is None:
            return False
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except TypeError:
            text = str(value)
        return keyword.lower() in text.lower()

    @staticmethod
    def _flatten_search_parts(value: Any, parts: list[str]) -> None:
        if value is None:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                parts.append(str(key))
                label = AUDIT_SEARCH_FIELD_LABELS.get(str(key))
                if label:
                    parts.append(label)
                AuditService._flatten_search_parts(item, parts)
            return
        if isinstance(value, list):
            for item in value:
                AuditService._flatten_search_parts(item, parts)
            return

        parts.append(str(value))
        value_label = AUDIT_SEARCH_VALUE_LABELS.get(value)
        if value_label:
            parts.append(value_label)

    @staticmethod
    def _search_text(
        doc: AuditLog,
        *,
        operator_names: dict[str, str],
        ticket_no_map: dict[str, str],
        user_name_map: dict[str, str],
        diagnostic_name_map: dict[str, str],
        task_info_map: dict[str, dict[str, Optional[str]]],
        role_name_map: dict[str, str],
        target_user_map: dict[str, dict[str, Optional[str]]],
        project_name_map: dict[str, str],
        team_name_map: dict[str, str],
        delivery_order_map: dict[str, str],
    ) -> str:
        module, module_label = AuditService.resolve_module(doc.path)
        parts = [
            doc.path,
            doc.method,
            module,
            module_label,
            doc.operator_email or "",
            operator_names.get(str(doc.operator_id), "") if doc.operator_id else "",
            "成功" if doc.success else "失败",
            "失败" if doc.status_code != 200 else "",
            str(doc.status_code),
            *AuditService._action_keywords(doc.method, doc.path, doc.success),
        ]

        ticket_id = AuditService._ticket_id_from_path(doc.path)
        if ticket_id:
            parts.append(ticket_no_map.get(ticket_id, ""))

        diagnostic_id = AuditService._diagnostic_id_from_path(doc.path)
        if diagnostic_id:
            parts.append(diagnostic_name_map.get(diagnostic_id, ""))

        task_id = AuditService._task_id_from_path(doc.path)
        if task_id:
            task_info = task_info_map.get(task_id) or {}
            parts.extend(
                [task_info.get("name") or "", task_info.get("out_task_id") or ""]
            )

        target_user_id = AuditService._target_user_id_from_path(doc.path)
        if target_user_id:
            target_user = target_user_map.get(target_user_id) or {}
            parts.extend(
                [target_user.get("name") or "", target_user.get("email") or ""]
            )

        project_id = AuditService._project_id_from_path(doc.path)
        if project_id:
            parts.append(project_name_map.get(project_id, ""))

        team_id = AuditService._team_id_from_path(doc.path)
        if team_id:
            parts.append(team_name_map.get(team_id, ""))

        delivery_id = AuditService._delivery_id_from_path(doc.path)
        if delivery_id:
            parts.append(delivery_order_map.get(delivery_id, ""))

        parts.extend(user_name_map.values())
        parts.extend(role_name_map.values())
        AuditService._flatten_search_parts(doc.query_params, parts)
        AuditService._flatten_search_parts(doc.request_body, parts)
        return " ".join(str(part) for part in parts if part)

    @staticmethod
    async def _visible_page_docs(
        query: dict,
        *,
        skip: int,
        size: int,
    ) -> tuple[list[AuditLog], int, bool]:
        visible_docs: list[AuditLog] = []
        raw_skip = 0
        batch_size = max(size * 3, 100)
        target_count = skip + size + 1

        while len(visible_docs) < target_count:
            batch = (
                await AuditLog.find(query)
                .sort(-AuditLog.created_at)
                .skip(raw_skip)
                .limit(batch_size)
                .to_list()
            )
            if not batch:
                break
            raw_skip += len(batch)
            visible_docs.extend(
                doc for doc in batch if AuditService._is_displayable_log(doc)
            )
            if len(batch) < batch_size:
                break

        page_docs = visible_docs[skip : skip + size]
        has_more = len(visible_docs) > skip + size
        return page_docs, len(visible_docs), has_more

    @staticmethod
    async def list_logs(
        *,
        size: int = 20,
        current: int = 1,
        tenant_id: PydanticObjectId,
        kw: str = "",
        operator_email: Optional[str] = None,
        module: str = "all",
        method: Optional[str] = None,
        start_at: Optional[datetime] = None,
        end_at: Optional[datetime] = None,
    ) -> PaginationModel[AuditLogRead]:
        filter_dict: dict[str, Any] = {"tenant_id": tenant_id}

        if operator_email and operator_email.strip():
            filter_dict["operator_email"] = operator_email.strip()

        if method and method.strip():
            filter_dict["method"] = method.strip().upper()

        if start_at or end_at:
            created_at_filter: dict[str, datetime] = {}
            if start_at:
                created_at_filter["$gte"] = start_at
            if end_at:
                created_at_filter["$lte"] = end_at
            filter_dict["created_at"] = created_at_filter

        keyword = kw.strip()
        and_conditions: list[dict] = [filter_dict]
        module_filter = AuditService._module_path_filter(module)
        if module_filter:
            and_conditions.append(module_filter)
        elif module == "all" and AUDIT_HIDDEN_ACTUAL_MODULES:
            and_conditions.append(
                {"module": {"$nin": sorted(AUDIT_HIDDEN_ACTUAL_MODULES)}}
            )

        query = (
            and_conditions[0] if len(and_conditions) == 1 else {"$and": and_conditions}
        )
        skip = (current - 1) * size

        if keyword:
            docs = (
                await AuditLog.find(query)
                .sort(-AuditLog.created_at)
                .limit(AUDIT_KEYWORD_SCAN_LIMIT)
                .to_list()
            )
            docs = [doc for doc in docs if AuditService._is_displayable_log(doc)]
            (
                (operator_names, user_name_map),
                enrichment_maps,
            ) = await asyncio.gather(
                AuditService._user_identity_maps(docs),
                AuditService._safe_enrichment_maps(docs, module),
            )
            (
                ticket_no_map,
                _unused_user_name_map,
                diagnostic_name_map,
                task_info_map,
                role_name_map,
                target_user_map,
                project_name_map,
                team_name_map,
                delivery_order_map,
            ) = enrichment_maps
            normalized_keyword = keyword.lower()
            filtered_docs = [
                doc
                for doc in docs
                if normalized_keyword
                in AuditService._search_text(
                    doc,
                    operator_names=operator_names,
                    ticket_no_map=ticket_no_map,
                    user_name_map=user_name_map,
                    diagnostic_name_map=diagnostic_name_map,
                    task_info_map=task_info_map,
                    role_name_map=role_name_map,
                    target_user_map=target_user_map,
                    project_name_map=project_name_map,
                    team_name_map=team_name_map,
                    delivery_order_map=delivery_order_map,
                ).lower()
            ]
            page_docs = filtered_docs[skip : skip + size]
            filtered_items = [
                AuditService._to_read(
                    doc,
                    operator_names,
                    ticket_no_map,
                    user_name_map,
                    diagnostic_name_map,
                    task_info_map,
                    role_name_map,
                    target_user_map,
                    project_name_map,
                    team_name_map,
                    delivery_order_map,
                )
                for doc in page_docs
            ]
            return PaginationModel(
                total=len(filtered_docs),
                current=current,
                size=size,
                items=filtered_items,
            )

        docs, scanned_visible_count, has_more = await AuditService._visible_page_docs(
            query,
            skip=skip,
            size=size,
        )
        total = skip + len(docs) + 1 if has_more else scanned_visible_count

        (
            (operator_names, user_name_map),
            enrichment_maps,
        ) = await asyncio.gather(
            AuditService._user_identity_maps(docs),
            AuditService._safe_enrichment_maps(docs, module),
        )
        (
            ticket_no_map,
            _unused_user_name_map,
            diagnostic_name_map,
            task_info_map,
            role_name_map,
            target_user_map,
            project_name_map,
            team_name_map,
            delivery_order_map,
        ) = enrichment_maps
        items = [
            AuditService._to_read(
                doc,
                operator_names,
                ticket_no_map,
                user_name_map,
                diagnostic_name_map,
                task_info_map,
                role_name_map,
                target_user_map,
                project_name_map,
                team_name_map,
                delivery_order_map,
            )
            for doc in docs
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    def should_audit(request: Request) -> bool:
        path = request.url.path
        method = request.method.upper()

        if not path.startswith("/api/v1/"):
            return False

        if method in AuditService.AUDIT_METHODS:
            return True

        return method == "GET" and path in AuditService.AUDIT_GET_PATHS

    @staticmethod
    def _mask_value(value: Any) -> str:
        if value is None:
            return "******"
        return "******"

    @staticmethod
    def _sanitize_data(data: Any) -> Any:
        if isinstance(data, dict):
            result = {}
            for key, value in data.items():
                if key.lower() in AuditService.SENSITIVE_KEYS:
                    result[key] = AuditService._mask_value(value)
                else:
                    result[key] = AuditService._sanitize_data(value)
            return result
        if isinstance(data, list):
            return [AuditService._sanitize_data(item) for item in data]
        return data

    @staticmethod
    async def _extract_request_body(request: Request) -> Optional[Any]:
        content_type = (request.headers.get("content-type") or "").lower()
        content_length = request.headers.get("content-length")

        if "multipart/form-data" in content_type:
            return {
                "_body_type": "multipart/form-data",
                "_content_length": int(content_length) if content_length else None,
            }

        if "application/octet-stream" in content_type:
            return {
                "_body_type": "binary",
                "_content_length": int(content_length) if content_length else None,
            }

        body = await request.body()
        request._body = body

        if not body:
            return None

        if "application/json" in content_type:
            try:
                return AuditService._sanitize_data(json.loads(body.decode("utf-8")))
            except Exception:
                return {"_body_parse_error": "invalid_json"}

        if "application/x-www-form-urlencoded" in content_type:
            parsed = {
                key: value[0] if len(value) == 1 else value
                for key, value in parse_qs(body.decode("utf-8")).items()
            }
            return AuditService._sanitize_data(parsed)

        return {
            "_body_type": content_type or "unknown",
            "_content_length": int(content_length) if content_length else len(body),
        }

    @staticmethod
    async def _resolve_user_from_request(request: Request) -> Optional[User]:
        auth_header = request.headers.get("authorization") or ""
        if not auth_header.lower().startswith("bearer "):
            return None
        token = auth_header.split(" ", 1)[1].strip()
        if not token:
            return None
        try:
            payload = jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
                options={"verify_aud": False},
            )
            user_id = payload.get("sub")
            if not user_id:
                return None
            return await User.get(PydanticObjectId(user_id))
        except Exception:
            return None

    @staticmethod
    async def create_request_audit_log(
        request: Request,
        status_code: int,
        duration_ms: int,
    ) -> None:
        if not AuditService.should_audit(request):
            return

        try:
            user = await AuditService._resolve_user_from_request(request)
            request_body = getattr(request.state, "audit_request_body", None)
            query_params = AuditService._sanitize_data(dict(request.query_params))
            forwarded_for = request.headers.get("x-forwarded-for")
            client_ip = (
                forwarded_for.split(",")[0].strip()
                if forwarded_for
                else (request.client.host if request.client else None)
            )
            await AuditLog(
                tenant_id=getattr(user, "tenant_id", None),
                operator_id=getattr(user, "id", None),
                operator_email=getattr(user, "email", None),
                method=request.method.upper(),
                path=request.url.path,
                module=AuditService.resolve_module(request.url.path)[0],
                query_params=query_params,
                request_body=request_body,
                status_code=status_code,
                success=status_code < 400,
                duration_ms=duration_ms,
                client_ip=client_ip,
                user_agent=request.headers.get("user-agent"),
                content_type=request.headers.get("content-type"),
            ).insert()
        except Exception as e:
            logger.error("create_request_audit_log failed: {}", e)
