import re
from datetime import datetime, timezone
from typing import Optional
from beanie import PydanticObjectId
from app.models.device_model import DeviceModel, UrdfOffsetConfig
from app.models.accessory import Accessory
from app.models.device import Device
from app.schemas.device_model_schema import (
    DeviceModelCreate,
    DeviceModelUpdate,
    DeviceModelResponse,
    AccessoryInfo,
    UrdfOffsetInfo,
    DeviceInfo,
)
from app.schemas.response import PaginationModel


class DeviceModelService:

    @staticmethod
    async def create_device_model(data: DeviceModelCreate) -> DeviceModelResponse:
        from fastapi import HTTPException, status
        from pymongo.errors import DuplicateKeyError

        # 1. 快速查重（仅查未删除的记录）
        existing = await DeviceModel.find_one({"model_name": data.model_name, "status": "NORMAL"})
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"型号名称 '{data.model_name}' 已存在"
            )

        # 2. 校验 accessory_ids 存在性
        if data.accessory_ids:
            for acc_id in data.accessory_ids:
                acc = await Accessory.find_one({"_id": acc_id, "status": "NORMAL"})
                if not acc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"配件ID '{acc_id}' 不存在或已删除"
                    )

        # 3. 创建 DeviceModel 主表记录
        device_model = DeviceModel(
            model_name=data.model_name,
            type_name=data.type_name,
            accessory_ids=data.accessory_ids or [],
            ram_spec=data.ram_spec,
            cpu_spec=data.cpu_spec,
            disk_spec=data.disk_spec,
            mainboard_info=data.mainboard_info,
            remark=data.remark,
        )
        try:
            await device_model.save()
        except DuplicateKeyError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"型号名称 '{data.model_name}' 已存在（并发冲突）"
            )

        # 3. 创建关联的 URDF 配置
        if data.urdf_offsets:
            for offset in data.urdf_offsets:
                urdf_config = UrdfOffsetConfig(
                    model_name=device_model.model_name,
                    robot_type=offset.robot_type,
                    axis=offset.axis,
                    offset_value=offset.offset_value,
                )
                await urdf_config.save()

        # 4. 返回完整信息
        return await DeviceModelService._build_response(device_model)

    @staticmethod
    async def list_device_models(
        size: int,
        current: int,
        kw: str = "",
        type_name: Optional[str] = None,
    ) -> PaginationModel[DeviceModelResponse]:
        query = {"status": "NORMAL"}
        if kw:
            safe_kw = re.escape(kw)
            query["$or"] = [
                {"model_name": {"$regex": safe_kw, "$options": "i"}},
                {"type_name": {"$regex": safe_kw, "$options": "i"}},
                {"remark": {"$regex": safe_kw, "$options": "i"}},
            ]
        if type_name:
            query["type_name"] = type_name

        skip = size * (current - 1)
        total = await DeviceModel.find(query).count()

        device_models = (
            await DeviceModel.find(query)
            .sort([("create_time", -1)])
            .skip(skip)
            .limit(size)
            .to_list()
        )

        items = [await DeviceModelService._build_response(dm) for dm in device_models]

        return PaginationModel(
            total=total,
            current=current,
            size=size,
            items=items,
        )

    @staticmethod
    async def update_device_model(
        device_model_id: PydanticObjectId,
        data: DeviceModelUpdate,
    ) -> Optional[DeviceModelResponse]:
        from fastapi import HTTPException, status
        from pymongo.errors import DuplicateKeyError

        device_model = await DeviceModel.get(device_model_id)
        if not device_model:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # 1. 检测 model_name 是否变更
        old_model_name = device_model.model_name
        new_model_name = update_data.get("model_name", old_model_name)
        name_changed = new_model_name != old_model_name

        # 2. 检查新的 model_name 是否被其他型号占用
        if name_changed:
            existing = await DeviceModel.find_one({
                "model_name": new_model_name,
                "_id": {"$ne": device_model_id},
                "status": "NORMAL",
            })
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"型号名称 '{new_model_name}' 已存在"
                )

        # 3. 校验 accessory_ids 存在性
        if "accessory_ids" in update_data and update_data["accessory_ids"]:
            for acc_id in update_data["accessory_ids"]:
                acc = await Accessory.find_one({"_id": acc_id, "status": "NORMAL"})
                if not acc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"配件ID '{acc_id}' 不存在或已删除"
                    )

        # 4. 处理 urdf_offsets
        urdf_offsets = update_data.pop("urdf_offsets", None)

        # 5. 先应用字段变更到内存
        for key, value in update_data.items():
            setattr(device_model, key, value)

        # 6. 如果 model_name 变更，同步更新 URDF 和 Device
        if name_changed:
            await UrdfOffsetConfig.find({"model_name": old_model_name}).update_many(
                {"$set": {"model_name": new_model_name}}
            )
            await Device.find({"model_name": old_model_name}).update_many(
                {"$set": {"model_name": new_model_name}}
            )

        # 7. 处理 URDF 偏移配置（先删后增）
        if urdf_offsets is not None:
            await UrdfOffsetConfig.find({"model_name": device_model.model_name}).delete()
            for offset in urdf_offsets:
                urdf_config = UrdfOffsetConfig(
                    model_name=device_model.model_name,
                    robot_type=offset.robot_type,
                    axis=offset.axis,
                    offset_value=offset.offset_value,
                )
                await urdf_config.save()

        # 8. 更新时间
        device_model.update_time = datetime.now(timezone.utc)

        try:
            await device_model.save()
        except DuplicateKeyError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"型号名称 '{device_model.model_name}' 已存在（并发冲突）"
            )
        return await DeviceModelService._build_response(device_model)

    @staticmethod
    async def delete_device_model(device_model_id: PydanticObjectId) -> dict:
        device_model = await DeviceModel.get(device_model_id)
        if not device_model:
            return {"success": False, "detail": "设备型号不存在"}

        if device_model.status == "DELETE":
            return {"success": False, "detail": "设备型号已被删除"}

        # 检查是否有设备引用该型号
        device_count = await Device.find({"model_name": device_model.model_name, "status": "NORMAL"}).count()
        if device_count > 0:
            return {
                "success": False,
                "detail": f"该设备型号已被 {device_count} 台设备引用，无法删除",
                "related_count": device_count
            }

        # 软删除：设置状态为 DELETE
        device_model.status = "DELETE"
        device_model.update_time = datetime.now(timezone.utc)
        await device_model.save()
        return {"success": True, "detail": "删除成功"}

    @staticmethod
    async def _build_response(device_model: DeviceModel) -> DeviceModelResponse:
        # 1. 查询关联配件详情
        accessories = []
        if device_model.accessory_ids:
            accessory_docs = await Accessory.find(
                {"_id": {"$in": device_model.accessory_ids}, "status": "NORMAL"}
            ).to_list()
            accessories = [
                AccessoryInfo(
                    accessory_name=acc.accessory_name,
                    accessory_type=acc.accessory_type,
                    gripper_type=acc.gripper_type,
                    gripper_length=acc.gripper_length,
                    open_min=acc.open_min,
                    open_max=acc.open_max,
                    res_horizontal=acc.res_horizontal,
                    res_vertical=acc.res_vertical,
                    frame_rate=acc.frame_rate,
                )
                for acc in accessory_docs
            ]

        # 2. 查询 URDF 配置
        urdf_configs = await UrdfOffsetConfig.find(
            {"model_name": device_model.model_name}
        ).to_list()
        urdf_offsets = [
            UrdfOffsetInfo(
                robot_type=cfg.robot_type,
                axis=cfg.axis,
                offset_value=cfg.offset_value,
            )
            for cfg in urdf_configs
        ]

        # 3. 查询关联设备信息（合并查询优化）
        device_query = Device.find({"model_name": device_model.model_name, "status": "NORMAL"}).sort([("create_time", -1)])
        recent_devices_docs = await device_query.limit(3).to_list()
        device_count = await device_query.count()

        device_top3 = [
            DeviceInfo(
                sn=dev.sn,
                device_name=dev.device_name,
                status=dev.status,
                pc_software_version=dev.pc_software_version,
            )
            for dev in recent_devices_docs
        ]

        # 4. 构建返回结果
        return DeviceModelResponse(
            _id=device_model.id,
            model_name=device_model.model_name,
            type_name=device_model.type_name,
            accessory_ids=device_model.accessory_ids,
            ram_spec=device_model.ram_spec,
            cpu_spec=device_model.cpu_spec,
            disk_spec=device_model.disk_spec,
            mainboard_info=device_model.mainboard_info,
            remark=device_model.remark,
            create_time=device_model.create_time,
            update_time=device_model.update_time,
            accessories=accessories,
            urdf_offsets=urdf_offsets,
            device_count=device_count,
            device_top3=device_top3,
        )
