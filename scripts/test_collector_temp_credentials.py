#!/usr/bin/env python3
import argparse
import json
import mimetypes
from pathlib import Path
import sys
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import requests
import urllib3


DEFAULT_BASE_URL = "http://localhost:8001/api/v1"
# DEFAULT_BASE_URL = "https://dataplatform-qa.lumosbot.tech/api/v1"
DEFAULT_BASE_URL = "http://39.108.210.215/api/v1"
DEFAULT_USERNAME = "manager@lumosbot.tech"
DEFAULT_USERNAME = "caiji1@lumosbot.tech"
DEFAULT_PASSWORD = "lumos123"
DEFAULT_TENANT_ID = ""
DEFAULT_FILE = "/Users/chen/Downloads/test.mp4"
DEFAULT_OBJECT_KEY = ""
MULTIPART_UPLOAD_THRESHOLD = 100 * 1024 * 1024
MULTIPART_UPLOAD_PART_SIZE = 32 * 1024 * 1024
MULTIPART_UPLOAD_TASK_NUM = 3


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "测试组织级唯一上传配置的采集端临时凭证接口，并验证签发的临时凭证是否具备上传源桶的权限"
        )
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"API 基础地址，默认 {DEFAULT_BASE_URL}",
    )
    parser.add_argument(
        "--username",
        default=DEFAULT_USERNAME,
        help=f"登录邮箱，默认 {DEFAULT_USERNAME}",
    )
    parser.add_argument(
        "--password",
        default=DEFAULT_PASSWORD,
        help="登录密码，默认使用脚本内置值",
    )
    parser.add_argument(
        "--tenant-id",
        default=DEFAULT_TENANT_ID,
        help="可选，超管场景下显式指定 tenant_id；普通租户用户默认使用自己的组织配置",
    )
    parser.add_argument(
        "--file",
        default=DEFAULT_FILE,
        help=f"要上传的本地文件路径，默认 {DEFAULT_FILE}",
    )
    parser.add_argument(
        "--object-key",
        default=DEFAULT_OBJECT_KEY,
        help="可选，覆盖默认对象 key；默认 <src_bucket_prefix>/test_upload/<文件名>",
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
    if endpoint_public.startswith("http://") or endpoint_public.startswith("https://"):
        parsed = urlparse(endpoint_public)
        endpoint_public = parsed.netloc or parsed.path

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
                ak=access_key,
                sk=secret_key,
                region=region,
                endpoint=endpoint_public,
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


def build_oss_bucket(cred: Dict[str, Any]):
    try:
        import oss2
    except Exception as exc:
        raise RuntimeError(
            "未安装 oss2 SDK，无法验证 OSS 上传。请先在后端环境安装 requirements.txt"
        ) from exc

    access_key = cred["credentials"]["access_key_id"]
    secret_key = cred["credentials"]["secret_access_key"]
    session_token = cred["credentials"]["session_token"]
    endpoint_public = cred["tos_endpoint_public"]
    bucket = cred["tos_src_bucket"]
    auth = oss2.StsAuth(access_key, secret_key, session_token)
    return oss2.Bucket(auth, endpoint_public, bucket), oss2


def resolve_content_type(file_path: Path) -> str:
    content_type, _ = mimetypes.guess_type(str(file_path))
    return content_type or "application/octet-stream"


def upload_with_tos(cred: Dict[str, Any], file_path: Path, object_key: str) -> None:
    client, tos, used_kwargs = build_tos_client(cred)

    bucket = cred["tos_src_bucket"]
    content_type = resolve_content_type(file_path)
    file_size = file_path.stat().st_size
    print(
        "开始验证 TOS 上传权限:"
        f" bucket={bucket}"
        f" object_key={object_key}"
        f" endpoint_public={cred['tos_endpoint_public']}"
        f" size_bytes={file_size}"
    )
    print(f"  TosClientV2 token 参数兼容命中: {used_kwargs or '{}'}")

    try:
        if file_size >= MULTIPART_UPLOAD_THRESHOLD:
            print(
                "  文件较大，按正式逻辑走 TOS 分片上传:"
                f" part_size={MULTIPART_UPLOAD_PART_SIZE}"
                f" task_num={MULTIPART_UPLOAD_TASK_NUM}"
            )
            client.upload_file(
                bucket,
                object_key,
                str(file_path),
                task_num=MULTIPART_UPLOAD_TASK_NUM,
                part_size=MULTIPART_UPLOAD_PART_SIZE,
                enable_checkpoint=True,
            )
        else:
            with file_path.open("rb") as fp:
                client.put_object(
                    bucket,
                    object_key,
                    content=fp,
                    content_type=content_type,
                )
    except getattr(tos, "exceptions").TosServerError as exc:
        raise RuntimeError(
            "临时凭证上传失败（服务端拒绝）:"
            f" code={getattr(exc, 'code', '')}"
            f" status={getattr(exc, 'status_code', '')}"
            f" message={getattr(exc, 'message', str(exc))}"
            f" request_id={getattr(exc, 'request_id', '')}"
        ) from exc
    except getattr(tos, "exceptions").TosClientError as exc:
        raise RuntimeError(
            f"临时凭证上传失败（客户端异常）: {getattr(exc, 'message', str(exc))}"
        ) from exc

    print("TOS 上传验证成功。")


def upload_with_oss(cred: Dict[str, Any], file_path: Path, object_key: str) -> None:
    bucket_client, oss2 = build_oss_bucket(cred)
    bucket = cred["tos_src_bucket"]
    content_type = resolve_content_type(file_path)
    print(
        "开始验证 OSS 上传权限:"
        f" bucket={bucket}"
        f" object_key={object_key}"
        f" endpoint_public={cred['tos_endpoint_public']}"
    )
    try:
        result = bucket_client.put_object_from_file(
            object_key,
            str(file_path),
            headers={"Content-Type": content_type},
        )
    except oss2.exceptions.OssError as exc:
        raise RuntimeError(
            "临时凭证上传失败（OSS拒绝）:"
            f" status={getattr(exc, 'status', '')}"
            f" code={getattr(exc, 'code', '')}"
            f" message={getattr(exc, 'message', str(exc))}"
            f" request_id={getattr(exc, 'request_id', '')}"
        ) from exc
    print("OSS 上传验证成功。")
    etag = getattr(result, "etag", None)
    if etag:
        print(f"  ETag: {etag}")


def test_upload_permission(
    cred: Dict[str, Any], file_path: Path, object_key: str
) -> None:
    storage_type = str(cred.get("storage_type") or "TOS").upper()
    if storage_type == "OSS":
        upload_with_oss(cred, file_path, object_key)
        return
    upload_with_tos(cred, file_path, object_key)


def main() -> int:
    args = parse_args()
    base_url = args.base_url.rstrip("/")
    verify = not args.insecure
    file_path = Path(args.file).expanduser().resolve()
    if not file_path.is_file():
        raise RuntimeError(f"待上传文件不存在: {file_path}")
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
        f" storage_type={cred.get('storage_type')}"
        f" bucket={cred.get('tos_src_bucket')}"
        f" prefix={cred.get('tos_src_bucket_prefix')}"
        f" expired_time={cred.get('credentials', {}).get('expired_time')}"
    )

    object_key = args.object_key or (
        f"{cred.get('tos_src_bucket_prefix', '').strip().strip('/')}/"
        f"test_upload/{file_path.name}"
    ).lstrip("/")

    print("[3/3] 验证临时凭证上传权限")
    print(f"  本地文件: {file_path}")
    print(f"  上传对象: {object_key}")
    test_upload_permission(cred, file_path, object_key)
    print("临时凭证测试完成。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"测试失败: {exc}", file=sys.stderr)
        raise SystemExit(1)
