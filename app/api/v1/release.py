from typing import Any, Optional
from fastapi import APIRouter, Depends, Query, Path, Body
from app.schemas.release_schema import (
    ReleaseCreate,
    ReleaseRead,
    ReleaseBindSN,
    ReleasePublish,
    ReleaseUpgradeMsg,
    DeviceVersions,
)
from app.services.release_service import ReleaseService
from app.services.device_service import DeviceService
from app.models.device import SOFTWARES
from beanie import PydanticObjectId
from app.schemas.response import ResponseModel
from app.core.permissions import require_permissions
from app.core.mqtt_client import mqtt_manager
import json
import asyncio

router = APIRouter(prefix="/release", tags=["版本管理"])


@router.post(
    "/",
    summary="创建版本",
    description="创建新版本。权限要求：`release:add`",
    response_model=ResponseModel[ReleaseRead],
)
async def create_release(
    data: ReleaseCreate, user=Depends(require_permissions("release:add"))
):
    try:
        release = await ReleaseService.create_release(data)
        return ResponseModel.ok(release)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询版本列表",
    description="支持关键字、设备型号筛选，返回分页结构。权限要求：`release:list`",
    response_model=ResponseModel[Any],
)
async def list_release(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配版本描述", example="2.1.0"),
    device_type: Optional[str] = Query(
        None, description="设备型号，精确匹配；不传则查询全部"
    ),
    user=Depends(require_permissions("release:list")),
):
    try:
        data = await ReleaseService.list_release(
            size=size, current=current, kw=kw, device_type=device_type
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{release_id}",
    summary="查询指定版本信息",
    description="根据版本 ID 返回单条版本详情（含已绑定 SN 列表）。权限要求：`release:read`",
    response_model=ResponseModel[ReleaseRead],
)
async def get_release(
    release_id: PydanticObjectId = Path(
        ...,
        description="版本记录ID",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("release:read")),
):
    try:
        release = await ReleaseService.get_release(release_id)
        if not release:
            return ResponseModel.err("release not found")
        return ResponseModel.ok(release)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/current/{sn}/{software_id}",
    summary="查询指定sn和软件名查询最新发布的版本信息",
    description="根据sn和软件名返回最新版本详情。",
    response_model=ResponseModel[ReleasePublish],
)
async def get_current_release(
    sn: str = Path(
        ...,
        description="设备sn",
        example="nix_111",
    ),
    software_id: str = Path(
        ...,
        description="软件名称",
        example="lumos-nix-controller",
    ),
):
    try:
        device = await DeviceService.get_device_by_sn(sn)
        if not device:
            return ResponseModel.err("Device not found")
        data = await ReleaseService.get_current_release_by_sn(sn, software_id)
        if data and device.versions:
            data.current_version = getattr(
                device.versions, software_id.replace("-", "_")
            )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/current/{sn}",
    summary="查询指定sn最新发布的所有版本和当前版本",
    description="根据sn返回最新版本号和当前版本。",
    response_model=ResponseModel[DeviceVersions],
)
async def get_current_releases(
    sn: str = Path(
        ...,
        description="设备sn",
        example="nix_111",
    ),
):
    try:
        device = await DeviceService.get_device_by_sn(sn)
        if not device:
            return ResponseModel.err("Device not found")
        softwares = SOFTWARES[device.device_type]
        tasks = [
            ReleaseService.get_current_release_by_sn(sn, software["software_id"])
            for software in softwares
        ]
        # 并发执行所有查询
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 处理结果，过滤异常
        data = {}
        for software, result in zip(softwares, results):
            if result:
                data[software["software_id"]] = result.publish_version
        device_versions = DeviceVersions(current=device.versions, publish=data)
        return ResponseModel.ok(device_versions)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/bind/{vid}",
    summary="发布版本",
    description="将指定版本绑定到一批 SN 设备上，完成发布。权限要求：`release:publish`",
    response_model=ResponseModel[ReleaseRead],
)
async def bind_release(
    vid: PydanticObjectId = Path(
        ...,
        description="版本记录ID",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: ReleaseBindSN = Body(
        ..., description="设备sn列表", example='{"sn_list": ["nix_1", "nix_2"]}'
    ),
    user=Depends(require_permissions("release:publish")),
):
    try:
        release = await ReleaseService.bind_sn(vid, data.sn_list)
        return ResponseModel.ok(release)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/upgrade",
    summary="指定机器升级指定软件版本",
    description="指定机器升级指定软件版本。权限要求：`release:upgrade`",
    response_model=ResponseModel[str],
)
async def upgrade(
    data: ReleaseUpgradeMsg,
    user=Depends(require_permissions("release:upgrade")),
):
    try:
        device = await DeviceService.get_device_by_sn(data.sn)
        if not device:
            return ResponseModel.err("Device not found")
        topic = f"devices/{device.device_type}/{data.sn}/upgrade"
        payload = json.dumps(
            {"sn": data.sn, "software_id": data.software_id, "version": data.version}
        )
        await mqtt_manager.publish(topic, payload, qos=2)
        return ResponseModel.ok("")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{vid}",
    summary="删除发版",
    description="删除。权限要求：`release:delete`",
    response_model=ResponseModel[str],
)
async def delete_release(
    vid: PydanticObjectId = Path(
        ...,
        description="发布id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("release:delete")),
):
    try:
        r = await ReleaseService.delete_release(vid)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("Device not found")
    except Exception as e:
        return ResponseModel.err(str(e))
