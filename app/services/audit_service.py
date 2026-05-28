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
    "system": {
        "label": "系统",
        "path_prefixes": [
            "/api/v1/auth",
            "/api/v1/tenant",
            "/api/v1/statistics",
            "/api/v1/download",
            "/api/v1/diagnostic",
            "/api/v1/ticket",
        ],
    },
}

AUDIT_MODULE_LABELS = {key: value["label"] for key, value in AUDIT_MODULES.items()}

AUDIT_DISPLAY_EXCLUDED_PATH_KEYWORDS = {
    "/api/v1/auth/login",
    "/api/v1/auth/bearer/login",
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
        doc: AuditLog, operator_names: Optional[dict[str, str]] = None
    ) -> AuditLogRead:
        module, module_label = AuditService.resolve_module(doc.path)
        operator_name = None
        if operator_names and doc.operator_id:
            operator_name = operator_names.get(str(doc.operator_id))
        return AuditLogRead(
            id=doc.id,
            created_at=doc.created_at,
            tenant_id=doc.tenant_id,
            operator_id=doc.operator_id,
            operator_name=operator_name,
            operator_email=doc.operator_email,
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
            filtered_items = [
                AuditService._to_read(doc, operator_names)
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
            return PaginationModel(
                total=len(filtered_items),
                current=current,
                size=size,
                items=filtered_items[skip : skip + size],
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
        items = [AuditService._to_read(doc, operator_names) for doc in docs]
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
