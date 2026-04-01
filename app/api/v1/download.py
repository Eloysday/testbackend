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
TOS_KEY = "lumos/FastUMI_Data_Platform_Web.zip"
FILENAME = "FastUMI_Data_Platform_Web.zip"


@router.get(
    "/update-package",
    summary="生成采集端最新版安装包临时下载链接",
    description="生成 TOS 上安装包的临时下载链接",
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

        # 检查文件是否存在
        try:
            client.head_object(BUCKET, TOS_KEY)
        except tos.exceptions.TosServerError:
            return ResponseModel.err(f"未找到安装包 {TOS_KEY}")

        url = client.pre_signed_url(
            HttpMethodType.Http_Method_Get,
            bucket=BUCKET,
            key=TOS_KEY,
            expires=expire,
        )

        return ResponseModel.ok({
            "url": url.signed_url,
            "expire": expire,
            "filename": FILENAME,
        })

    except TosClientError as e:
        logger.error(f"[download] TOS客户端异常: {e}")
        return ResponseModel.err(f"TOS客户端异常: {str(e)}")
    except Exception as e:
        logger.error(f"[download] 生成临时链接失败: {e}")
        return ResponseModel.err(f"生成临时链接失败: {str(e)}")
