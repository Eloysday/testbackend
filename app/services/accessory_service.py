import re
from datetime import datetime, timezone
from typing import Optional
from beanie import PydanticObjectId
from app.models.accessory import Accessory, CameraInfo
from app.models.device_model import DeviceModel
from app.schemas.accessory_schema import AccessoryCreate, AccessoryUpdate, AccessoryResponse
from app.schemas.response import PaginationModel
from fastapi import HTTPException, status


class AccessoryService:
    @staticmethod
    async def create_accessory(data: AccessoryCreate) -> AccessoryResponse:
        # 同步 cameras 首相机到扁平字段
        res_h = data.res_horizontal
        res_v = data.res_vertical
        fps = data.frame_rate
        fd = data.fov_d
        fv = data.fov_v
        fh = data.fov_h
        cameras = None
        if data.cameras:
            cameras = [CameraInfo(**c.model_dump()) for c in data.cameras]
            first = data.cameras[0]
            res_h = res_h or first.res_horizontal
            res_v = res_v or first.res_vertical
            fps = fps or first.frame_rate
            fd = fd or first.fov_d
            fv = fv or first.fov_v
            fh = fh or first.fov_h

        accessory = Accessory(
            accessory_name=data.accessory_name,
            accessory_type=data.accessory_type,
            cameras=cameras,
            res_horizontal=res_h,
            res_vertical=res_v,
            frame_rate=fps,
            fov_d=fd,
            fov_v=fv,
            fov_h=fh,
            gripper_type=data.gripper_type,
            gripper_length=data.gripper_length,
            open_min=data.open_min,
            open_max=data.open_max,
            visual_sample_freq=data.visual_sample_freq,
            visual_resolution=data.visual_resolution,
            visual_precision=data.visual_precision,
            pressure_sample_freq=data.pressure_sample_freq,
            pressure_array_row=data.pressure_array_row,
            pressure_array_col=data.pressure_array_col,
            remark=data.remark,
        )
        await accessory.save()
        return await AccessoryService._build_response(accessory)

    @staticmethod
    async def list_accessories(
        size: int,
        current: int,
        kw: str = "",
        accessory_type: Optional[str] = None,
    ) -> PaginationModel[AccessoryResponse]:
        query = {"status": "NORMAL"}
        if kw:
            safe_kw = re.escape(kw)
            query["accessory_name"] = {"$regex": safe_kw, "$options": "i"}
        if accessory_type:
            query["accessory_type"] = accessory_type

        skip = size * (current - 1)

        pipeline = [
            {"$match": query},
            {"$lookup": {"from": "device_model", "localField": "_id", "foreignField": "accessory_ids", "as": "accessories"}},
            {
                "$addFields": {
                    "related_type_names": {
                        "$setUnion": [
                            {"$map": {"input": "$accessories", "in": "$$this.type_name"}}
                        ]
                    }
                }
            },
            {"$project": {"accessories": 0}},
            {"$sort": {"create_time": -1}},
            {"$skip": skip},
            {"$limit": size}
        ]

        accessories = await Accessory.aggregate(pipeline).to_list()

        total_pipeline = [{"$match": query}, {"$count": "total"}]
        total_result = await Accessory.aggregate(total_pipeline).to_list()
        total = total_result[0]["total"] if total_result else 0

        items = [AccessoryService._serialize(acc) for acc in accessories]

        return PaginationModel(
            total=total,
            current=current,
            size=size,
            items=items,
        )

    @staticmethod
    async def update_accessory(
        accessory_id: PydanticObjectId,
        data: AccessoryUpdate,
    ) -> Optional[AccessoryResponse]:
        accessory = await Accessory.get(accessory_id)
        if not accessory:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # 处理 cameras 更新
        if "cameras" in update_data:
            cameras_raw = update_data.pop("cameras")
            if cameras_raw is not None:
                accessory.cameras = [CameraInfo(**c) if isinstance(c, dict) else c for c in cameras_raw]
                # 同步首相机到扁平字段
                first = cameras_raw[0]
                accessory.res_horizontal = first.res_horizontal
                accessory.res_vertical = first.res_vertical
                accessory.frame_rate = first.frame_rate
                accessory.fov_d = first.fov_d
                accessory.fov_v = first.fov_v
                accessory.fov_h = first.fov_h
            else:
                accessory.cameras = None

        for key, value in update_data.items():
            setattr(accessory, key, value)

        await accessory.save()
        return await AccessoryService._build_response(accessory)

    @staticmethod
    async def delete_accessory(accessory_id: PydanticObjectId) -> dict:
        accessory = await Accessory.get(accessory_id)
        if not accessory:
            return {"success": False, "detail": "配件不存在"}

        if accessory.status == "DELETE":
            return {"success": False, "detail": "配件已被删除"}

        related_models = await DeviceModel.find(
            {"accessory_ids": accessory_id, "status": "NORMAL"}
        ).to_list()

        if related_models:
            type_names = [model.type_name for model in related_models]
            return {
                "success": False,
                "detail": f"该配件已被 {len(related_models)} 个设备型号引用，无法删除",
                "related_count": len(related_models),
                "related_type_names": type_names
            }

        accessory.status = "DELETE"
        await accessory.save()
        return {"success": True, "detail": "删除成功"}

    @staticmethod
    def _serialize(acc: dict) -> AccessoryResponse:
        """从聚合管道结果构造 AccessoryResponse"""
        cameras = None
        if acc.get("cameras"):
            cameras = [
                CameraInfo(
                    camera_name=c.get("camera_name"),
                    res_horizontal=c.get("res_horizontal"),
                    res_vertical=c.get("res_vertical"),
                    frame_rate=c.get("frame_rate"),
                    fov_d=c.get("fov_d"),
                    fov_v=c.get("fov_v"),
                    fov_h=c.get("fov_h"),
                )
                for c in acc["cameras"]
            ]

        return AccessoryResponse(
            _id=acc["_id"],
            accessory_name=acc["accessory_name"],
            accessory_type=acc["accessory_type"],
            cameras=cameras,
            res_horizontal=acc.get("res_horizontal"),
            res_vertical=acc.get("res_vertical"),
            frame_rate=acc.get("frame_rate"),
            fov_d=acc.get("fov_d"),
            fov_v=acc.get("fov_v"),
            fov_h=acc.get("fov_h"),
            gripper_type=acc.get("gripper_type"),
            gripper_length=acc.get("gripper_length"),
            open_min=acc.get("open_min"),
            open_max=acc.get("open_max"),
            visual_sample_freq=acc.get("visual_sample_freq"),
            visual_resolution=acc.get("visual_resolution"),
            visual_precision=acc.get("visual_precision"),
            pressure_sample_freq=acc.get("pressure_sample_freq"),
            pressure_array_row=acc.get("pressure_array_row"),
            pressure_array_col=acc.get("pressure_array_col"),
            remark=acc.get("remark"),
            create_time=acc["create_time"],
            related_type_names=acc.get("related_type_names", []),
        )

    @staticmethod
    async def _build_response(accessory: Accessory) -> AccessoryResponse:
        """从 Accessory 对象构造 AccessoryResponse"""
        related_models = await DeviceModel.find(
            {"accessory_ids": accessory.id, "status": "NORMAL"}
        ).to_list()
        type_names = list(set(model.type_name for model in related_models if model.type_name))

        cameras_inline = None
        if accessory.cameras:
            cameras_inline = [
                CameraInfo(
                    camera_name=c.camera_name,
                    res_horizontal=c.res_horizontal,
                    res_vertical=c.res_vertical,
                    frame_rate=c.frame_rate,
                    fov_d=c.fov_d,
                    fov_v=c.fov_v,
                    fov_h=c.fov_h,
                )
                for c in accessory.cameras
            ]

        return AccessoryResponse(
            _id=accessory.id,
            accessory_name=accessory.accessory_name,
            accessory_type=accessory.accessory_type,
            cameras=cameras_inline,
            res_horizontal=accessory.res_horizontal,
            res_vertical=accessory.res_vertical,
            frame_rate=accessory.frame_rate,
            fov_d=accessory.fov_d,
            fov_v=accessory.fov_v,
            fov_h=accessory.fov_h,
            gripper_type=accessory.gripper_type,
            gripper_length=accessory.gripper_length,
            open_min=accessory.open_min,
            open_max=accessory.open_max,
            visual_sample_freq=accessory.visual_sample_freq,
            visual_resolution=accessory.visual_resolution,
            visual_precision=accessory.visual_precision,
            pressure_sample_freq=accessory.pressure_sample_freq,
            pressure_array_row=accessory.pressure_array_row,
            pressure_array_col=accessory.pressure_array_col,
            remark=accessory.remark,
            create_time=accessory.create_time,
            related_type_names=type_names,
        )
