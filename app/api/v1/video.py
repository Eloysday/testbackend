from fastapi import APIRouter, Body, Depends, HTTPException

from beanie import PydanticObjectId

from app.core.dal import get_tenant_id
from app.schemas.response import ResponseModel
from app.schemas.video_schema import (
    GenericVideoDirectUploadConfirmRead,
    GenericVideoDirectUploadConfirmRequest,
    GenericVideoDirectUploadPrepareRead,
    GenericVideoDirectUploadPrepareRequest,
)
from app.services.video_service import VideoService

router = APIRouter(prefix="/video", tags=["通用视频上传"])


@router.post(
    "/prepare_direct_upload",
    summary="准备通用视频直传",
    description=(
        "生成通用视频直传对象存储所需的对象 key 和预签名上传地址。"
        "该接口只准备上传，不写业务数据库。"
    ),
    response_model=ResponseModel[GenericVideoDirectUploadPrepareRead],
)
async def prepare_direct_upload(
    data: GenericVideoDirectUploadPrepareRequest = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await VideoService.prepare_direct_upload(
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


@router.post(
    "/confirm_direct_upload",
    summary="确认通用视频直传完成",
    description=(
        "前端直传成功后调用。接口会立即返回最终 CDN 地址，"
        "后台继续转码并上传到该最终对象 key；不写业务数据库。"
    ),
    response_model=ResponseModel[GenericVideoDirectUploadConfirmRead],
)
async def confirm_direct_upload(
    data: GenericVideoDirectUploadConfirmRequest = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await VideoService.confirm_direct_upload(
            tenant_id=tenant_id,
            source_object_key=data.source_object_key,
            directory_prefix=data.directory_prefix,
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))
