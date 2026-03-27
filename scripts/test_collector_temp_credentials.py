#!/usr/bin/env python3
import argparse
import json
import sys
from typing import Any, Dict, Optional

import requests
import urllib3


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "测试组织级唯一 TOS 配置的采集端临时凭证接口，并验证签发的临时凭证是否具备 ListBucket/ListObjects 权限"
        )
    )
    parser.add_argument(
        "--base-url",
        default="https://dataplatform.lumosbot.tech/api/v1",
        help="API 基础地址，默认 https://dataplatform.lumosbot.tech/api/v1",
    )
    parser.add_argument("--username", required=True, help="登录邮箱")
    parser.add_argument("--password", required=True, help="登录密码")
    parser.add_argument(
        "--tenant-id",
        default="",
        help="可选，超管场景下显式指定 tenant_id；普通租户用户默认使用自己的组织配置",
    )
    parser.add_argument(
        "--prefix",
        default="",
        help="可选，覆盖接口返回的 tos_src_bucket_prefix 作为 list 前缀",
    )
    parser.add_argument(
        "--max-keys",
        type=int,
        default=5,
        help="list 时最多读取多少条，默认 5",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="跳过 HTTPS 证书校验，适用于测试环境",
    )
    return parser.parse_args()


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


def login(
    base_url: str, username: str, password: str, verify: bool = True
) -> Dict[str, Any]:
    resp = requests.post(
        f"{base_url}/auth/login",
        data={"username": username, "password": password},
        timeout=30,
        verify=verify,
    )
    payload = ensure_ok(resp, "登录")
    return payload["data"]


def get_temp_credentials(
    base_url: str, token: str, tenant_id: str, verify: bool = True
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}
    if tenant_id:
        params["tenant_id"] = tenant_id

    resp = requests.get(
        f"{base_url}/tos_config/collector/temporary_credentials",
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=30,
        verify=verify,
    )
    payload = ensure_ok(resp, "获取临时凭证")
    return payload["data"]


def build_tos_client(cred: Dict[str, Any]):
    try:
        import tos
    except Exception as exc:
        raise RuntimeError(
            "未安装 tos SDK，无法验证 List 权限。请先在后端环境安装 requirements.txt"
        ) from exc

    access_key = cred["credentials"]["access_key_id"]
    secret_key = cred["credentials"]["secret_access_key"]
    session_token = cred["credentials"]["session_token"]
    endpoint_public = cred["tos_endpoint_public"]
    region = cred["tos_region"]

    token_kwargs_candidates = [
        {"security_token": session_token},
        {"session_token": session_token},
        {"sts_token": session_token},
        {"securityToken": session_token},
        {"sessionToken": session_token},
        {},
    ]

    last_error: Optional[Exception] = None
    for extra_kwargs in token_kwargs_candidates:
        try:
            client = tos.TosClientV2(
                access_key,
                secret_key,
                endpoint_public,
                region,
                **extra_kwargs,
            )
            return client, tos, extra_kwargs
        except TypeError as exc:
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            if extra_kwargs:
                continue
            raise

    raise RuntimeError(
        f"创建 TosClientV2 失败，无法识别 session token 参数: {last_error}"
    )


def test_list_permission(cred: Dict[str, Any], prefix: str, max_keys: int) -> None:
    client, tos, used_kwargs = build_tos_client(cred)

    bucket = cred["tos_src_bucket"]
    list_prefix = prefix or cred["tos_src_bucket_prefix"]
    print(
        "开始验证 List 权限:"
        f" bucket={bucket}"
        f" prefix={list_prefix}"
        f" endpoint_public={cred['tos_endpoint_public']}"
    )
    print(f"  TosClientV2 token 参数兼容命中: {used_kwargs or '{}'}")

    try:
        result = client.list_objects(
            bucket=bucket,
            prefix=list_prefix,
            max_keys=max_keys,
            delimiter="",
        )
    except getattr(tos, "exceptions").TosServerError as exc:
        raise RuntimeError(
            "临时凭证 list 失败（服务端拒绝）:"
            f" code={getattr(exc, 'code', '')}"
            f" status={getattr(exc, 'status_code', '')}"
            f" message={getattr(exc, 'message', str(exc))}"
            f" request_id={getattr(exc, 'request_id', '')}"
        ) from exc
    except getattr(tos, "exceptions").TosClientError as exc:
        raise RuntimeError(
            f"临时凭证 list 失败（客户端异常）: {getattr(exc, 'message', str(exc))}"
        ) from exc

    contents = getattr(result, "contents", None) or []
    print("List 权限验证成功。")
    print(f"  返回对象数(当前页): {len(contents)}")
    print(f"  is_truncated: {getattr(result, 'is_truncated', False)}")
    for item in contents[:max_keys]:
        print(f"  - {getattr(item, 'key', '')}")


def main() -> int:
    args = parse_args()
    base_url = args.base_url.rstrip("/")
    verify = not args.insecure
    if args.insecure:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    print(f"[1/3] 登录: {args.username}")
    profile = login(base_url, args.username, args.password, verify=verify)
    token = profile["accessToken"]
    tenant_id = args.tenant_id or profile.get("tenant_id") or ""
    if not tenant_id:
        raise RuntimeError(
            "未能确定 tenant_id。当前接口按组织唯一配置签发临时凭证，请显式传入 --tenant-id。"
        )
    print(
        f"  登录成功: nickname={profile.get('nickname')} tenant_id={tenant_id or '-'}"
    )

    print("[2/3] 获取当前组织的临时凭证")
    cred = get_temp_credentials(base_url, token, tenant_id, verify=verify)
    print(
        "  凭证获取成功:"
        f" bucket={cred.get('tos_src_bucket')}"
        f" prefix={cred.get('tos_src_bucket_prefix')}"
        f" expired_time={cred.get('credentials', {}).get('expired_time')}"
    )

    print("[3/3] 验证临时凭证 List 权限")
    test_list_permission(cred, args.prefix, args.max_keys)
    print("临时凭证测试完成。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"测试失败: {exc}", file=sys.stderr)
        raise SystemExit(1)
