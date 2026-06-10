import re
from datetime import datetime, timezone
from typing import Optional
from beanie import PydanticObjectId
from app.models.accessory import Accessory
from app.models.device_model import DeviceModel
from app.schemas.accessory_schema import AccessoryCreate, AccessoryUpdate, AccessoryResponse
from app.schemas.response import PaginationModel
from fastapi import HTTPException, status


class AccessoryService:
    @staticmethod
    async def create_accessory(data: AccessoryCreate) -> AccessoryResponse:
        accessory = Accessory(
            accessory_name=data.accessory_name,
            accessory_type=data.accessory_type,
            res_horizontal=data.res_horizontal,
            res_vertical=data.res_vertical,
            frame_rate=data.frame_rate,
            fov_d=data.fov_d,
            fov_v=data.fov_v,
            fov_h=data.fov_h,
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
        # 检查同类型下名称是否重复
        existing = await Accessory.find_one(
            {
                "accessory_name": data.accessory_name,
                "accessory_type": data.accessory_type,
                "status": "NORMAL",
            }
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"配件名称「{data.accessory_name}」已存在，请使用其他名称",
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
            query["$or"] = [
                {"accessory_name": {"$regex": safe_kw, "$options": "i"}},
                {"remark": {"$regex": safe_kw, "$options": "i"}},
            ]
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

        items = []
        for acc in accessories:
            items.append(AccessoryResponse(
                _id=acc["_id"],
                accessory_name=acc["accessory_name"],
                accessory_type=acc["accessory_type"],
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
            ))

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

        # 如果修改了名称，检查同类型下是否重名（排除自身）
        if "accessory_name" in update_data:
            existing = await Accessory.find_one(
                {
                    "accessory_name": update_data["accessory_name"],
                    "accessory_type": accessory.accessory_type,
                    "status": "NORMAL",
                    "_id": {"$ne": accessory.id},
                }
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"配件名称「{update_data['accessory_name']}」已存在，请使用其他名称",
                )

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

        # 检查是否有设备型号引用该配件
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

        # 软删除：设置状态为 DELETE
        accessory.status = "DELETE"
        await accessory.save()
        return {"success": True, "detail": "删除成功"}

    @staticmethod
    async def _build_response(accessory: Accessory) -> AccessoryResponse:
        related_models = await DeviceModel.find(
            {"accessory_ids": accessory.id, "status": "NORMAL"}
        ).to_list()

        type_names = list(set(model.type_name for model in related_models if model.type_name))

        return AccessoryResponse(
            _id=accessory.id,
            accessory_name=accessory.accessory_name,
            accessory_type=accessory.accessory_type,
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
