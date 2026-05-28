from __future__ import annotations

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
from app.models.role import Role
from app.models.task import Task
from app.models.team import Team
from app.models.ticket import Ticket
from app.models.user import User
from app.schemas.audit_log_schema import AuditLogRead
from app.schemas.response import PaginationModel


AUDIT_MODULES = {
    "user_permission": {
        "label": "用户 & 权限",
        "path_prefixes": [
            "/api/v1/admin/user",
            "/api/v1/role",
            "/api/v1/permission",
            "/api/v1/team",
            "/api/v1/company",
        ],
    },
    "project_task": {
        "label": "项目 & 任务",
        "path_prefixes": [
            "/api/v1/project",
            "/api/v1/task",
        ],
    },
    "schedule_config": {
        "label": "排期 & 配置",
        "path_prefixes": [
            "/api/v1/sub_task",
            "/api/v1/workstation",
            "/api/v1/scene",
            "/api/v1/tag",
            "/api/v1/tos_config",
        ],
    },
    "delivery": {
        "label": "交付",
        "path_prefixes": [
            "/api/v1/delivery",
            "/api/v1/offline_delivery",
        ],
    },
    "ticket": {
        "label": "工单",
        "path_prefixes": [
            "/api/v1/ticket",
            "/api/v1/diagnostic",
        ],
    },
    "system": {
        "label": "系统",
        "path_prefixes": [
            "/api/v1/auth",
            "/api/v1/tenant",
            "/api/v1/statistics",
            "/api/v1/download",
        ],
    },
}

AUDIT_MODULE_LABELS = {key: value["label"] for key, value in AUDIT_MODULES.items()}

AUDIT_DISPLAY_EXCLUDED_PATH_KEYWORDS = {
    "/api/v1/delivery/preview",
    "/api/v1/task/translate",
    "prepare_direct_video_upload",
    "confirm_direct_video_upload",
}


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
        config = AUDIT_MODULES.get(module)
        if not config:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"未知日志模块: {module}",
            )
        return {
            "path": {"$regex": AuditService._path_prefix_regex(config["path_prefixes"])}
        }

    @staticmethod
    def resolve_module(path: str) -> tuple[str, str]:
        for module, config in AUDIT_MODULES.items():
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
        team_name_map: Optional[dict[str, str]] = None,
        delivery_order_map: Optional[dict[str, str]] = None,
    ) -> AuditLogRead:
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
        target_user_name = None
        target_user_email = None
        target_user_id = AuditService._target_user_id_from_path(doc.path)
        if target_user_id and target_user_map:
            target_user = target_user_map.get(target_user_id) or {}
            target_user_name = target_user.get("name")
            target_user_email = target_user.get("email")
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
            team_name=team_name,
            task_name=task_name,
            out_task_id=out_task_id,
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
            r"^/api/v1/task/(?:close|dispatch|assign_team_leader)/([a-f0-9]{24})(?:/|$)",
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
    async def _operator_name_map(docs: list[AuditLog]) -> dict[str, str]:
        operator_ids = list(
            {doc.operator_id for doc in docs if doc.operator_id is not None}
        )
        if not operator_ids:
            return {}

        users = await User.find({"_id": {"$in": operator_ids}}).to_list()
        return {
            str(user.id): (getattr(user, "nickname", None) or user.email)
            for user in users
        }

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

        tickets = await Ticket.find({"_id": {"$in": list(set(ticket_ids))}}).to_list()
        return {str(ticket.id): ticket.ticket_no for ticket in tickets}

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
            categories = await DiagnosticCategory.find(
                {"_id": {"$in": list(set(category_ids))}}
            ).to_list()
            result.update({str(category.id): category.name for category in categories})
        if problem_ids:
            problems = await DiagnosticProblem.find(
                {"_id": {"$in": list(set(problem_ids))}}
            ).to_list()
            result.update({str(problem.id): problem.title for problem in problems})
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

        tasks = await Task.find({"_id": {"$in": list(set(task_ids))}}).to_list()
        return {
            str(task.id): {"name": task.name, "out_task_id": task.out_task_id}
            for task in tasks
        }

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

        users = await User.find({"_id": {"$in": list(set(user_ids))}}).to_list()
        return {
            str(user.id): {
                "name": getattr(user, "nickname", None) or user.email,
                "email": user.email,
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

        teams = await Team.find({"_id": {"$in": list(set(team_ids))}}).to_list()
        return {str(team.id): team.name for team in teams}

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

        deliveries = await Delivery.find(
            {"_id": {"$in": list(set(delivery_ids))}}
        ).to_list()
        return {str(delivery.id): delivery.order_id for delivery in deliveries}

    @staticmethod
    def _emails_from_values(*values: Any) -> set[str]:
        emails: set[str] = set()

        def collect(value: Any) -> None:
            if isinstance(value, dict):
                for item in value.values():
                    collect(item)
                return
            if isinstance(value, list):
                for item in value:
                    collect(item)
                return
            if isinstance(value, str) and re.match(
                r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value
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

        users = await User.find({"email": {"$in": list(emails)}}).to_list()
        return {
            user.email: (getattr(user, "nickname", None) or user.email)
            for user in users
            if user.email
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
                if key in {"roles", "role_codes"}:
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

        roles = await Role.find({"code": {"$in": list(codes)}}).to_list()
        return {role.code: role.name for role in roles}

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
        filter_dict["path"] = {
            "$not": {
                "$regex": "|".join(
                    re.escape(keyword)
                    for keyword in AUDIT_DISPLAY_EXCLUDED_PATH_KEYWORDS
                )
            }
        }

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

        and_conditions: list[dict] = [filter_dict]
        module_filter = AuditService._module_path_filter(module)
        if module_filter:
            and_conditions.append(module_filter)

        query = (
            and_conditions[0] if len(and_conditions) == 1 else {"$and": and_conditions}
        )
        skip = (current - 1) * size
        keyword = kw.strip()

        if keyword:
            docs = await AuditLog.find(query).sort(-AuditLog.created_at).to_list()
            operator_names = await AuditService._operator_name_map(docs)
            filtered_docs = [
                doc
                for doc in docs
                if (
                    keyword.lower()
                    in operator_names.get(str(doc.operator_id), "").lower()
                    or keyword.lower() in (doc.operator_email or "").lower()
                    or keyword.lower() in doc.path.lower()
                    or keyword.lower() in doc.method.lower()
                    or AuditService._contains_kw(doc.query_params, keyword)
                    or AuditService._contains_kw(doc.request_body, keyword)
                )
            ]
            page_docs = filtered_docs[skip : skip + size]
            ticket_no_map = await AuditService._ticket_no_map(page_docs)
            user_name_map = await AuditService._user_name_by_email_map(page_docs)
            diagnostic_name_map = await AuditService._diagnostic_name_map(page_docs)
            task_info_map = await AuditService._task_info_map(page_docs)
            role_name_map = await AuditService._role_name_map(page_docs)
            target_user_map = await AuditService._target_user_map(page_docs)
            team_name_map = await AuditService._team_name_map(page_docs)
            delivery_order_map = await AuditService._delivery_order_map(page_docs)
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

        total = await AuditLog.find(query).count()
        docs = (
            await AuditLog.find(query)
            .sort(-AuditLog.created_at)
            .skip(skip)
            .limit(size)
            .to_list()
        )

        operator_names = await AuditService._operator_name_map(docs)
        ticket_no_map = await AuditService._ticket_no_map(docs)
        user_name_map = await AuditService._user_name_by_email_map(docs)
        diagnostic_name_map = await AuditService._diagnostic_name_map(docs)
        task_info_map = await AuditService._task_info_map(docs)
        role_name_map = await AuditService._role_name_map(docs)
        target_user_map = await AuditService._target_user_map(docs)
        team_name_map = await AuditService._team_name_map(docs)
        delivery_order_map = await AuditService._delivery_order_map(docs)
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
