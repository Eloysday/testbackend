from typing import List, Optional
from beanie import PydanticObjectId
from app.models.device import Device
from app.models.release import Release
from app.schemas.release_schema import ReleaseCreate, ReleaseRead, ReleasePublish
from fastapi import HTTPException


class ReleaseService:
    @staticmethod
    async def create_release(data: ReleaseCreate) -> ReleaseRead:
        doc = Release(**data.model_dump())
        await doc.insert()
        return ReleaseRead.model_validate(doc.model_dump())

    @staticmethod
    async def bind_sn(release_id: PydanticObjectId, sn_list: List[str]) -> ReleaseRead:
        rel = await Release.get(release_id)
        if not rel:
            raise HTTPException(404, "release not found")
        rel.sn_list = sn_list
        await rel.save()
        return ReleaseRead.model_validate(rel.model_dump())

    @staticmethod
    async def get_release(vid: PydanticObjectId) -> Optional[Release]:
        return await Release.get(vid)

    @staticmethod
    async def list_release(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        device_type: Optional[str] = None,
    ) -> dict:
        filter_dict: dict = {}

        if kw.strip():
            filter_dict["$or"] = [
                {"remark": {"$regex": kw.strip(), "$options": "i"}},
            ]

        if device_type:
            filter_dict["device_type"] = device_type

        total = await Release.find(filter_dict).count()
        docs = (
            await Release.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )

        items: List[ReleaseRead] = [ReleaseRead.from_orm(doc) for doc in docs]
        return {
            "total": total,
            "current": current,
            "size": size,
            "items": items,
        }

    @staticmethod
    async def get_current_release_by_sn(
        sn: str, software_id: str
    ) -> Optional[ReleasePublish]:
        device = await Device.find_one(Device.sn == sn)
        if device is None:
            raise HTTPException(status_code=404, detail="设备不存在")

        dev_type = device.device_type
        versions_field = f"versions.{software_id}"
        filter_dict = {
            "device_type": dev_type,
            "sn_list": {"$in": [sn]},
            versions_field: {"$exists": True, "$nin": [None, ""]},
        }
        release = await Release.find_one(filter_dict, sort=[("created_at", -1)])
        if release:
            return ReleasePublish(
                id=PydanticObjectId(release.id),
                created_at=release.created_at,
                remark=release.remark,
                publish_version=release.versions.get(software_id),
            )
        else:
            return None

    @staticmethod
    async def delete_release(vid: PydanticObjectId) -> bool:
        release = await Release.get(vid)
        if not release:
            return False
        await release.delete()
        return True
