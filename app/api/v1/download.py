from fastapi import APIRouter, Depends, Query
from typing import Optional
import tos
from tos.enum import HttpMethodType
from tos.exceptions import TosClientError
from beanie import PydanticObjectId

from app.schemas.response import ResponseModel
from app.core.logging_config import logger
from app.core.dal import get_tenant_id
from app.services.tos_config_service import TOSConfigService

router = APIRouter(prefix="/download", tags=["下载管理"])

BUCKET = "collector-version"
VERSION_PREFIX = "lumos/"
FILENAME = "FastUMI_Data_Platform_Web.zip"


def _version_key(v: str):
    """将版本号字符串转为可比较的元组，如 '1.2.6' -> (1, 2, 6)"""
    try:
        return tuple(int(x) for x in v.split("."))
    except Exception:
        return (0,)


def _get_latest_version(client: tos.TosClientV2) -> Optional[str]:
    """查询 lumos/ 下的版本文件夹，排序取最大版本号"""
    result = client.list_objects_type2(
        BUCKET,
        prefix=VERSION_PREFIX,
        delimiter="/",
    )
    versions = []
    for prefix_item in result.common_prefixes:
        folder = prefix_item.prefix.rstrip("/").split("/")[-1]
        versions.append(folder)

    if not versions:
        return None

    return sorted(versions, key=_version_key, reverse=True)[0]


@router.get(
    "/update-package",
    summary="生成采集端最新版安装包临时下载链接",
    description="通过 STS 临时凭证查询 TOS 上最新版本，生成安装包的临时下载链接",
    response_model=ResponseModel[dict],
)
async def generate_update_package_download_url(
    expire: Optional[int] = Query(3600, description="链接有效期（秒），默认3600秒"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        config = await TOSConfigService.resolve_secret_config(tenant_id)

        if not config.tos_ak or not config.tos_sk:
            return ResponseModel.err("TOS配置未完成，请先在系统设置中配置TOS凭证")

        client = tos.TosClientV2(
            ak=config.tos_ak,
            sk=config.tos_sk,
            region=config.tos_region,
            endpoint=config.tos_endpoint_public,
        )

        latest_version = _get_latest_version(client)
        if not latest_version:
            return ResponseModel.err("未找到任何版本")

        # 列出该版本下所有文件
        version_prefix = f"{VERSION_PREFIX}{latest_version}/"
        version_files = client.list_objects_type2(BUCKET, prefix=version_prefix)
        file_keys = [item.key for item in version_files.contents]
        logger.info(f"[download] 版本 {latest_version} 下的文件列表: {file_keys}")

        key = f"{VERSION_PREFIX}{latest_version}/{FILENAME}"

        # 检查文件是否存在
        try:
            client.head_object(BUCKET, key)
        except tos.exceptions.TosServerError:
            return ResponseModel.err(
                f"版本 {latest_version} 下未找到 {FILENAME}，当前文件: {file_keys}"
            )

        url = client.pre_signed_url(
            HttpMethodType.Http_Method_Get,
            bucket=BUCKET,
            key=key,
            expires=expire,
        )

        return ResponseModel.ok({
            "url": url.signed_url,
            "expire": expire,
            "version": latest_version,
            "filename": FILENAME,
        })

    except TosClientError as e:
        logger.error(f"[download] TOS客户端异常: {e}")
        return ResponseModel.err(f"TOS客户端异常: {str(e)}")
    except Exception as e:
        logger.error(f"[download] 生成临时链接失败: {e}")
        return ResponseModel.err(f"生成临时链接失败: {str(e)}")
