from beanie import PydanticObjectId
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query

from app.core.dal import get_tenant_id
from app.core.permissions import require_permissions
from app.schemas.response import ResponseModel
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
    description="按组织新增TOS配置。权限要求：`tos-config:add`",
    response_model=ResponseModel[TOSConfigRead],
)
async def create_tos_config(
    data: TOSConfigCreate,
    user=Depends(require_permissions("tos-config:add")),
):
    try:
        result = await TOSConfigService.create_config(
            data,
            created_by=getattr(user, "email", None),
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/tenant/{tenant_id}/list",
    summary="按组织查看上传配置列表",
    description="按组织查看上传配置列表。权限要求：`tos-config:read`",
    response_model=ResponseModel[list[TOSConfigRead]],
    dependencies=[Depends(require_permissions("tos-config:read"))],
)
async def list_tos_configs_by_tenant(
    tenant_id: PydanticObjectId = Path(..., description="组织ID"),
):
    try:
        result = await TOSConfigService.list_configs_by_tenant(tenant_id)
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/tenant/{tenant_id}",
    summary="按组织查看TOS配置",
    description="按组织查看默认上传配置。权限要求：`tos-config:read`",
    response_model=ResponseModel[TOSConfigRead],
    dependencies=[Depends(require_permissions("tos-config:read"))],
)
async def get_tos_config_by_tenant(
    tenant_id: PydanticObjectId = Path(..., description="组织ID"),
):
    try:
        result = await TOSConfigService.get_config_by_tenant(tenant_id)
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
    summary="删除上传配置",
    description="逻辑删除指定上传配置。权限要求：`tos-config:update`",
    response_model=ResponseModel[bool],
    dependencies=[Depends(require_permissions("tos-config:update"))],
)
async def delete_tos_config(
    config_id: PydanticObjectId = Path(..., description="配置ID"),
):
    try:
        await TOSConfigService.delete_config(config_id)
        return ResponseModel.ok(True)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/collector/temporary_credentials",
    summary="获取采集端上传临时凭证",
    description="返回采集端上传所需的源桶配置和临时 STS 凭证。权限要求：`data:add`",
    response_model=ResponseModel[TOSCollectorUploadCredentialRead],
)
async def get_collector_temporary_credentials(
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("data:add")),
):
    try:
        result = await TOSConfigService.issue_collector_upload_credentials(
            tenant_id=tenant_id,
            principal_name=getattr(user, "email", None),
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/collector/temporary_credentials_public",
    summary="获取采集端上传临时凭证（公开）",
    description="返回采集端上传所需的源桶配置和临时 STS 凭证。无需登录，但必须显式传 tenant_id。",
    response_model=ResponseModel[TOSCollectorUploadCredentialRead],
)
async def get_collector_temporary_credentials_public(
    tenant_id: PydanticObjectId = Query(..., description="组织ID"),
):
    try:
        result = await TOSConfigService.issue_collector_upload_credentials(
            tenant_id=tenant_id,
            principal_name=None,
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/collector/task_temporary_credentials",
    summary="按任务获取采集端上传临时凭证列表",
    description="按任务 out_task_id 返回该任务绑定的上传配置凭证列表；未绑定时回退租户默认配置。权限要求：`data:add`",
    response_model=ResponseModel[list[TOSCollectorUploadCredentialRead]],
)
async def get_task_collector_temporary_credentials(
    out_task_id: str = Query(..., description="任务外部ID"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("data:add")),
):
    try:
        result = await TOSConfigService.issue_task_upload_credentials_by_out_task_id(
            tenant_id=tenant_id,
            out_task_id=out_task_id,
            principal_name=getattr(user, "email", None),
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/collector/task_temporary_credentials_public",
    summary="按任务获取采集端上传临时凭证列表（公开）",
    description="按任务 out_task_id 返回该任务绑定的上传配置凭证列表；未绑定时回退租户默认配置。无需登录，但必须显式传 tenant_id。",
    response_model=ResponseModel[list[TOSCollectorUploadCredentialRead]],
)
async def get_task_collector_temporary_credentials_public(
    tenant_id: PydanticObjectId = Query(..., description="组织ID"),
    out_task_id: str = Query(..., description="任务外部ID"),
):
    try:
        result = await TOSConfigService.issue_task_upload_credentials_by_out_task_id(
            tenant_id=tenant_id,
            out_task_id=out_task_id,
            principal_name=None,
        )
        return ResponseModel.ok(result)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail), code=e.status_code)
    except Exception as e:
        return ResponseModel.err(str(e))
