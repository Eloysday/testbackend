from beanie import PydanticObjectId
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query

from app.core.dal import get_tenant_id
from app.core.permissions import require_permissions
from app.schemas.response import PaginationModel, ResponseModel
from app.schemas.tos_config_schema import (
    TOSCollectorUploadCredentialRead,
    TOSConfigCreate,
    TOSConfigRead,
    TOSConfigUpdate,
)
from app.services.tos_config_service import TOSConfigService

router = APIRouter(prefix="/tos_config", tags=["TOS配置"])


@router.post(
    "/",
    summary="新增TOS配置",
    description="按组织和任务类型新增TOS配置。权限要求：`tos-config:add`",
    response_model=ResponseModel[TOSConfigRead],
    dependencies=[Depends(require_permissions("tos-config:add"))],
)
async def create_tos_config(data: TOSConfigCreate):
    try:
        result = await TOSConfigService.create_config(data)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询TOS配置",
    description="分页查询TOS配置。权限要求：`tos-config:list`",
    response_model=ResponseModel[PaginationModel[TOSConfigRead]],
)
async def list_tos_configs(
    current: int = Query(1, ge=1, description="第几页，从1开始"),
    size: int = Query(20, ge=1, le=200, description="每页条数"),
    tenant_id: PydanticObjectId | None = Query(None, description="组织ID"),
    task_type: str | None = Query(None, description="任务类型(PRO/GO)"),
    user=Depends(require_permissions("tos-config:list")),
):
    try:
        result = await TOSConfigService.list_configs(
            size=size, current=current, tenant_id=tenant_id, task_type=task_type
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{config_id}",
    summary="TOS配置详情",
    description="根据配置ID查看TOS配置。权限要求：`tos-config:read`",
    response_model=ResponseModel[TOSConfigRead],
    dependencies=[Depends(require_permissions("tos-config:read"))],
)
async def get_tos_config(config_id: PydanticObjectId = Path(..., description="配置ID")):
    try:
        result = await TOSConfigService.get_config(config_id)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/tenant/{tenant_id}/{task_type}",
    summary="按组织和任务类型查看TOS配置",
    description="按组织和任务类型查看TOS配置。权限要求：`tos-config:read`",
    response_model=ResponseModel[TOSConfigRead],
    dependencies=[Depends(require_permissions("tos-config:read"))],
)
async def get_tos_config_by_tenant_task_type(
    tenant_id: PydanticObjectId = Path(..., description="组织ID"),
    task_type: str = Path(..., description="任务类型(PRO/GO)"),
):
    try:
        result = await TOSConfigService.get_config_by_tenant_task_type(
            tenant_id, task_type
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{config_id}",
    summary="修改TOS配置",
    description="修改指定TOS配置。权限要求：`tos-config:update`",
    response_model=ResponseModel[TOSConfigRead],
    dependencies=[Depends(require_permissions("tos-config:update"))],
)
async def update_tos_config(
    config_id: PydanticObjectId = Path(..., description="配置ID"),
    data: TOSConfigUpdate = Body(..., description="修改内容"),
):
    try:
        result = await TOSConfigService.update_config(config_id, data)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{config_id}",
    summary="删除TOS配置",
    description="删除指定TOS配置。权限要求：`tos-config:delete`",
    response_model=ResponseModel[str],
    dependencies=[Depends(require_permissions("tos-config:delete"))],
)
async def delete_tos_config(
    config_id: PydanticObjectId = Path(..., description="配置ID"),
):
    try:
        await TOSConfigService.delete_config(config_id)
        return ResponseModel.ok("success")
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/collector/{task_type}/temporary_credentials",
    summary="获取采集端上传临时凭证",
    description="返回采集端上传所需的源桶配置和临时 STS 凭证。权限要求：`data:add`",
    response_model=ResponseModel[TOSCollectorUploadCredentialRead],
)
async def get_collector_temporary_credentials(
    task_type: str = Path(..., description="任务类型(PRO/GO)"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("data:add")),
):
    try:
        result = await TOSConfigService.issue_collector_upload_credentials(
            tenant_id=tenant_id,
            task_type=task_type,
            principal_name=getattr(user, "email", None),
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))
