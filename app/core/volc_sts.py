import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any, Dict
from urllib.parse import quote

import requests
from fastapi import HTTPException, status

from app.core.config import settings


def _sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _hmac_sha256(key: bytes, content: str) -> bytes:
    return hmac.new(key, content.encode("utf-8"), hashlib.sha256).digest()


def _canonical_query(params: Dict[str, Any]) -> str:
    pairs = []
    for key in sorted(params.keys()):
        value = params[key]
        if value is None:
            continue
        pairs.append(f"{quote(str(key), safe='-_.~')}={quote(str(value), safe='-_.~')}")
    return "&".join(pairs)


def assume_role(
    access_key: str,
    secret_key: str,
    role_trn: str,
    region: str,
    role_session_name: str,
    duration_seconds: int | None = None,
) -> Dict[str, Any]:
    if not access_key or not secret_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未配置可用于申请临时凭证的长期 AK/SK",
        )
    if not role_trn:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未配置 tos_role_trn，无法申请临时凭证",
        )

    now = datetime.now(timezone.utc)
    x_date = now.strftime("%Y%m%dT%H%M%SZ")
    short_date = now.strftime("%Y%m%d")
    service = "sts"
    host = f"sts.{region}.volcengineapi.com"
    endpoint = f"https://{host}/"
    duration = duration_seconds or settings.volc_sts_duration_seconds

    query = {
        "Action": "AssumeRole",
        "Version": "2018-01-01",
        "RoleTrn": role_trn,
        "RoleSessionName": role_session_name,
        "DurationSeconds": max(900, min(int(duration), 43200)),
    }
    canonical_query = _canonical_query(query)
    payload_hash = _sha256_hex(b"")
    canonical_headers = (
        f"accept:application/json\n"
        f"content-type:application/x-www-form-urlencoded\n"
        f"host:{host}\n"
        f"x-content-sha256:{payload_hash}\n"
        f"x-date:{x_date}\n"
    )
    signed_headers = "accept;content-type;host;x-content-sha256;x-date"
    canonical_request = "\n".join(
        [
            "GET",
            "/",
            canonical_query,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{short_date}/{region}/{service}/request"
    string_to_sign = "\n".join(
        [
            "HMAC-SHA256",
            x_date,
            credential_scope,
            _sha256_hex(canonical_request.encode("utf-8")),
        ]
    )

    k_date = _hmac_sha256(secret_key.encode("utf-8"), short_date)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "request")
    signature = hmac.new(
        k_signing, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Host": host,
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
        "Authorization": (
            f"HMAC-SHA256 Credential={access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
    }

    response = requests.get(
        endpoint,
        params=query,
        headers=headers,
        timeout=settings.volc_sts_http_timeout_seconds,
    )
    try:
        payload = response.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"STS 返回非 JSON 响应: {response.text[:200]}",
        ) from exc

    if response.status_code >= 400:
        message = (
            payload.get("ResponseMetadata", {}).get("Error", {}).get("Message")
            or payload.get("ResponseMetadata", {}).get("Error", {}).get("Code")
            or response.text
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"申请临时凭证失败: {message}",
        )

    credentials = payload.get("Result", {}).get("Credentials") or {}
    if not credentials.get("AccessKeyId") or not credentials.get("SessionToken"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="STS 返回缺少临时凭证字段",
        )
    return payload
