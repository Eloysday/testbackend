from beanie import PydanticObjectId
from fastapi import APIRouter, Body, Depends, HTTPException

from app.core.dal import get_tenant_id
from app.schemas.image_schema import (
    GenericImageDirectUploadPrepareRead,
    GenericImageDirectUploadPrepareRequest,
)
from app.schemas.response import ResponseModel
from app.services.image_service import ImageService

router = APIRouter(prefix="/image", tags=["通用图片上传"])


@router.post(
    "/prepare_direct_upload",
    summary="准备通用图片直传",
    description=(
        "生成通用图片直传对象存储所需的最终对象 key 和预签名上传地址。"
        "图片不需要二次确认，不写业务数据库。"
    ),
    response_model=ResponseModel[GenericImageDirectUploadPrepareRead],
)
async def prepare_direct_upload(
    data: GenericImageDirectUploadPrepareRequest = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await ImageService.prepare_direct_upload(
            tenant_id=tenant_id,
            directory_prefix=data.directory_prefix,
            filename=data.filename,
            content_type=data.content_type,
            size_bytes=data.size_bytes,
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))
