from __future__ import annotations

import json
from typing import Any, Optional
from urllib.parse import parse_qs

import jwt
from beanie import PydanticObjectId
from fastapi import Request

from app.core.config import settings
from app.core.logging_config import logger
from app.models.audit_log import AuditLog
from app.models.user import User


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
