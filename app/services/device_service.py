import re
from typing import Optional
from datetime import datetime, timezone
from beanie import PydanticObjectId
from app.models.device import Device
from app.models.device_model import DeviceModel
from app.schemas.device_schema import DeviceCreate, DeviceUpdate, DeviceResponse
from app.schemas.response import PaginationModel


class DeviceService:

    @staticmethod
    async def create_device(data: DeviceCreate) -> DeviceResponse:
        from fastapi import HTTPException, status
        from pymongo.errors import DuplicateKeyError

        # 检查设备序列号是否已存在
        existing = await Device.find_one({"sn": data.sn})
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"设备序列号 '{data.sn}' 已存在"
            )

        # 检查设备型号是否存在
        device_model = await DeviceModel.find_one({"model_name": data.model_name, "status": "NORMAL"})
        if not device_model:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"设备型号 '{data.model_name}' 不存在"
            )

        # 创建设备
        device = Device(
            tenant_id=data.tenant_id,
            sn=data.sn,
            device_name=data.device_name,
            model_name=data.model_name,
            camera_sdk_version=data.camera_sdk_version,
            pc_software_version=data.pc_software_version,
            status=data.status,
            scrap_reason=data.scrap_reason,
            remark=data.remark,
        )
        try:
            await device.save()
        except DuplicateKeyError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"设备序列号 '{data.sn}' 已存在（并发冲突）"
            )

        return await DeviceService._build_response(device)

    @staticmethod
    async def list_devices(
        size: int,
        current: int,
        tenant_id: Optional[str] = None,
        kw: str = "",
        model_name: Optional[str] = None,
        status: Optional[str] = None,
    ) -> PaginationModel[DeviceResponse]:
        query = {"status": {"$ne": "DELETE"}}

        # 租户过滤
        if tenant_id:
            query["tenant_id"] = tenant_id

        # 关键字搜索（sn 和 device_name 模糊匹配）
        if kw:
            safe_kw = re.escape(kw)
            query["$or"] = [
                {"sn": {"$regex": safe_kw, "$options": "i"}},
                {"device_name": {"$regex": safe_kw, "$options": "i"}},
            ]

        # 型号筛选
        if model_name:
            query["model_name"] = model_name

        # 状态筛选
        if status:
            query["status"] = status

        skip = size * (current - 1)
        total = await Device.find(query).count()

        devices = (
            await Device.find(query)
            .sort([("create_time", -1)])
            .skip(skip)
            .limit(size)
            .to_list()
        )

        items = [await DeviceService._build_response(device) for device in devices]

        return PaginationModel(
            total=total,
            current=current,
            size=size,
            items=items,
        )

    @staticmethod
    async def update_device(
        device_id: PydanticObjectId,
        data: DeviceUpdate,
        tenant_id: Optional[str] = None,
    ) -> Optional[DeviceResponse]:
        from fastapi import HTTPException, status

        device = await Device.get(device_id)
        if not device:
            return None

        # 租户校验：非超管只能操作自己租户的设备
        if tenant_id and device.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权操作其他租户的设备"
            )

        # 更新数据
        update_data = data.model_dump(exclude_unset=True)

        # 检查 SN 是否重复（如果修改了）
        if "sn" in update_data and update_data["sn"] != device.sn:
            existing = await Device.find_one({"sn": update_data["sn"], "_id": {"$ne": device_id}})
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"设备序列号 '{update_data['sn']}' 已被其他设备使用"
                )

        # 检查新的 model_name 是否存在（如果修改了）
        if "model_name" in update_data:
            model_name = update_data["model_name"]
            device_model = await DeviceModel.find_one({"model_name": model_name, "status": "NORMAL"})
            if not device_model:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"设备型号 '{model_name}' 不存在"
                )

        # 更新字段（tenant_id 不可修改）
        for key, value in update_data.items():
            if key not in ["tenant_id"]:
                setattr(device, key, value)

        # 更新时间
        device.update_time = datetime.now(timezone.utc)
        await device.save()

        return await DeviceService._build_response(device)

    @staticmethod
    async def delete_device(
        device_id: PydanticObjectId,
        tenant_id: Optional[str] = None,
    ) -> bool:
        from fastapi import HTTPException, status

        device = await Device.get(device_id)
        if not device:
            return False

        # 租户校验：非超管只能操作自己租户的设备
        if tenant_id and device.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权操作其他租户的设备"
            )

        if device.status == "DELETE":
            return False

        # 软删除：设置状态为 DELETE
        device.status = "DELETE"
        await device.save()
        return True

    @staticmethod
    async def _build_response(device: Device) -> DeviceResponse:
        # 关联查询设备类型名称
        type_name = None
        if device.model_name:
            device_model = await DeviceModel.find_one({"model_name": device.model_name, "status": "NORMAL"})
            if device_model:
                type_name = device_model.type_name

        return DeviceResponse(
            id=device.id,
            tenant_id=device.tenant_id,
            sn=device.sn,
            device_name=device.device_name,
            model_name=device.model_name,
            type_name=type_name,
            camera_sdk_version=device.camera_sdk_version,
            pc_software_version=device.pc_software_version,
            status=device.status,
            scrap_reason=device.scrap_reason,
            remark=device.remark,
            create_time=device.create_time,
            update_time=device.update_time,
        )

    @staticmethod
    async def get_device_stats(tenant_id: Optional[str] = None) -> dict:
        """获取设备统计信息（聚合管道查询）"""
        match_query = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            match_query["tenant_id"] = tenant_id

        # 聚合管道：按型号分组统计
        pipeline = [
            {"$match": match_query},
            {
                "$group": {
                    "_id": "$model_name",
                    "total": {"$sum": 1},
                    "in_use": {"$sum": {"$cond": [{"$eq": ["$status", "NORMAL"]}, 1, 0]}},
                    "scrapped": {"$sum": {"$cond": [{"$eq": ["$status", "SCRAP"]}, 1, 0]}}
                }
            },
            {
                "$lookup": {
                    "from": "device_model",
                    "localField": "_id",
                    "foreignField": "model_name",
                    "as": "model_info"
                }
            },
            {
                "$addFields": {
                    "type_name": {"$arrayElemAt": ["$model_info.type_name", 0]}
                }
            },
            {
                "$project": {
                    "model_name": "$_id",
                    "_id": 0,
                    "total": 1,
                    "in_use": 1,
                    "scrapped": 1,
                    "type_name": 1
                }
            },
            {"$sort": {"total": -1}}
        ]

        # 执行聚合查询
        model_stats = await Device.aggregate(pipeline).to_list()

        # 计算总数
        total_count = sum(stat["total"] for stat in model_stats)
        in_use_count = sum(stat["in_use"] for stat in model_stats)
        scrapped_count = sum(stat["scrapped"] for stat in model_stats)

        return {
            "total_count": total_count,
            "in_use_count": in_use_count,
            "scrapped_count": scrapped_count,
            "model_stats": model_stats
        }
