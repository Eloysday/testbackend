from typing import Any, Dict

from fastapi import HTTPException, status


def build_sts_endpoint(region: str, use_vpc_endpoint: bool) -> str:
    prefix = "sts-vpc" if use_vpc_endpoint else "sts"
    return f"{prefix}.{region}.aliyuncs.com"


def assume_role(
    access_key: str,
    secret_key: str,
    role_arn: str,
    region: str,
    role_session_name: str,
    duration_seconds: int,
) -> Dict[str, Any]:
    if not access_key or not secret_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未配置可用于申请 OSS 临时凭证的长期 AK/SK",
        )
    if not role_arn:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未配置 oss_role_arn，无法申请临时凭证",
        )

    try:
        from aliyunsdkcore.client import AcsClient  # type: ignore
        from aliyunsdksts.request.v20150401.AssumeRoleRequest import (  # type: ignore
            AssumeRoleRequest,
        )
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="缺少阿里云 STS 依赖，请安装 aliyun-python-sdk-core 和 aliyun-python-sdk-sts",
        ) from exc

    endpoint = build_sts_endpoint(region, True)
    client = AcsClient(access_key, secret_key, region)
    client.add_endpoint(region, "Sts", endpoint)
    request = AssumeRoleRequest()
    request.set_accept_format("json")
    request.set_RoleArn(role_arn)
    request.set_RoleSessionName(role_session_name)
    request.set_DurationSeconds(max(900, min(int(duration_seconds), 3600)))
    if hasattr(request, "set_endpoint"):
        request.set_endpoint(endpoint)

    try:
        response = client.do_action_with_exception(request)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"申请 OSS 临时凭证失败: {exc}",
        ) from exc

    import json

    payload = json.loads(response)
    credentials = payload.get("Credentials") or {}
    if not credentials.get("AccessKeyId") or not credentials.get("SecurityToken"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="阿里云 STS 返回缺少临时凭证字段",
        )
    return payload
