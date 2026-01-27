import hashlib
import secrets
from typing import List, Optional, Dict
from beanie import PydanticObjectId
from app.models.device import (
    Device,
    CurrentVersions,
    DeviceStatus,
    SysInfo,
    DeviceState,
    MotorInfo,
    DiagnosisResult,
)
from app.models.organisation import Organisation
from app.schemas.device_schema import (
    DeviceCreate,
    DeviceUpdate,
    DeviceRead,
    DeviceTinyOut,
)
from datetime import datetime, timedelta, timezone
from app.core.logging_config import logger
import json
from app.services.organisation_service import OrganisationService
from beanie.operators import In
from pydantic import ValidationError
from bson import ObjectId


def hash_password_sha256_suffix(plain: str, salt: str) -> str:
    return hashlib.sha256((plain + salt).encode("utf‑8")).hexdigest()


class DeviceService:
    @staticmethod
    async def create_device(device_data: DeviceCreate) -> Device:
        exist = await Device.find_one(Device.sn == device_data.sn)
        if exist:
            raise ValueError("SN already exists")

        username = f"{device_data.sn}"
        plain_password = secrets.token_urlsafe(8)
        salt = secrets.token_urlsafe(8)
        password_hash = hash_password_sha256_suffix(plain_password, salt)
        device = Device(**device_data.model_dump(exclude_none=True))
        device.mqtt_username = username
        device.mqtt_password = plain_password
        device.mqtt_salt = salt
        device.mqtt_password_hash = password_hash

        await device.insert()
        logger.info(f"Created device {device_data.sn} with mqtt username {username}")
        return device

    @staticmethod
    async def get_device(device_id: PydanticObjectId) -> Optional[DeviceRead]:
        device = await Device.get(device_id)
        if not device:
            return None

        organisation = await Organisation.get(device.organisation_id)

        return DeviceRead(
            **device.model_dump(exclude_none=True),
            organisation_name=organisation.name if organisation else None,
        )

    @staticmethod
    async def get_device_mqtt_credential(
        device_id: PydanticObjectId,
    ) -> Optional[Device]:
        return await Device.get(device_id)

    @staticmethod
    async def get_device_by_sn(sn: str) -> Optional[Device]:
        return await Device.find_one(Device.sn == sn)

    @staticmethod
    async def list_devices(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        device_type: Optional[str] = None,
        device_status: Optional[str] = None,
        online: Optional[bool] = None,
        org_id: PydanticObjectId = None,
        offline_threshold_minutes=3,
    ) -> dict:
        filter_dict: dict = {}
        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"sn": {"$regex": kw.strip(), "$options": "i"}},
            ]

        if device_type:
            filter_dict["device_type"] = device_type
        if device_status:
            filter_dict["device_status"] = device_status

        threshold_time = datetime.utcnow() - timedelta(
            minutes=offline_threshold_minutes
        )
        if online is True:
            filter_dict["heartbeat"] = {"$gte": threshold_time}
        elif online is False:
            filter_dict["$or"] = [
                {"heartbeat": {"$lt": threshold_time}},
                {"heartbeat": None},
            ]

        org_id_raw = org_id
        if org_id_raw:
            # 允许 str / ObjectId / PydanticObjectId
            if isinstance(org_id_raw, str):
                org_id_raw = ObjectId(org_id_raw)
            allowed_org_ids = await OrganisationService.get_sub_org_ids(org_id_raw)
            filter_dict["organisation_id"] = {"$in": allowed_org_ids}

        total = await Device.find(filter_dict).count()
        docs = (
            await Device.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        org_ids = {
            doc.organisation_id for doc in docs if doc.organisation_id is not None
        }
        orgs = {}
        if org_ids:
            org_list = await Organisation.find(
                In(Organisation.id, list(org_ids))
            ).to_list()
            for o in org_list:
                orgs[o.id] = o.name

        items: List[DeviceRead] = []
        for doc in docs:
            read = DeviceRead.from_orm(doc)
            oid = doc.organisation_id
            read.organisation_name = orgs.get(oid) if oid else None
            items.append(read)
        return {"total": total, "current": current, "size": size, "items": items}

    @staticmethod
    async def filter_devices(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        device_type: Optional[str] = None,
        organisation_id: Optional[PydanticObjectId] = None,
        org_id: Optional[PydanticObjectId] = None,
    ) -> dict:
        filter_dict: dict = {}

        if kw.strip():
            filter_dict["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"sn": {"$regex": kw.strip(), "$options": "i"}},
            ]

        if device_type:
            filter_dict["device_type"] = device_type

        org_id_raw = organisation_id or org_id
        if org_id_raw:
            if isinstance(org_id_raw, str):
                org_id_raw = ObjectId(org_id_raw)
            allowed_org_ids = await OrganisationService.get_sub_org_ids(org_id_raw)
            filter_dict["organisation_id"] = {"$in": allowed_org_ids}

        total = await Device.find(filter_dict).count()
        docs = (
            await Device.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        items: List[DeviceTinyOut] = [DeviceTinyOut.from_orm(doc) for doc in docs]
        return {
            "total": total,
            "current": current,
            "size": size,
            "items": items,
        }

    @staticmethod
    async def update_device(
        device_id: PydanticObjectId, data: DeviceUpdate
    ) -> Optional[Device]:
        device = await Device.get(device_id)
        if not device:
            return None
        update_data = data.dict(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        await device.set(update_data)
        device = await Device.get(device.id)
        return device

    @staticmethod
    async def delete_device(device_id: PydanticObjectId) -> bool:
        device = await Device.get(device_id)
        if not device:
            return False
        await device.delete()
        return True

    @staticmethod
    async def update_device_heartbeat(sn: str):
        device = await Device.find_one(Device.sn == sn)
        if device:
            await device.set({"heartbeat": datetime.now(timezone.utc)})
            # logger.info(f"Device {sn} heartbeat updated")
        else:
            logger.warning(f"Device {sn} not found in DB")

    @staticmethod
    async def stats_devices(
        offline_threshold_minutes: int = 3, org_id: PydanticObjectId = None
    ) -> Dict[str, int]:
        """
        返回设备总数、在线数、离线数
        offline_threshold_minutes: 距离心跳多少分钟以上视为离线
        """
        filter_dict: dict = {}

        if org_id:
            allowed_org_ids = await OrganisationService.get_sub_org_ids(org_id)
            filter_dict["organisation_id"] = {"$in": allowed_org_ids}

        total = await Device.find(filter_dict).count()

        threshold_time = datetime.utcnow() - timedelta(
            minutes=offline_threshold_minutes
        )
        filter_dict["heartbeat"] = {"$gte": threshold_time}

        online = await Device.find(filter_dict).count()
        offline = total - online

        return {"total": total, "online": online, "offline": offline}

    @staticmethod
    async def update_device_versions(sn: str, data: str):
        try:
            raw = json.loads(data)
        except ValueError:
            logger.warning("Received invalid JSON")
            return
        try:
            versions_dict = {item["software_id"]: item["version"] for item in raw}
            versions_dict["sync_time"] = datetime.now(timezone.utc)
            versions = CurrentVersions(**versions_dict)
        except ValidationError as e:
            logger.warning("version schema invalid: %s", e)
            return
        device = await Device.find_one(Device.sn == sn)
        update_data = device.versions.model_dump() if device.versions else {}
        update_data.update(versions.model_dump(exclude_none=True))
        if device:
            await device.set({"versions": update_data})
        else:
            logger.warning(f"Device {sn} not found in DB")

    @staticmethod
    async def update_device_status(sn: str, data: str):
        try:
            d = json.loads(data)
        except ValueError:
            logger.warning("Received invalid JSON")
            return
        try:
            state = DeviceState(int(d["state"]))
            status = DeviceStatus(d["status"].strip().upper())
            detail = d.get("detail", "")
        except Exception as e:
            logger.warning("schema invalid: %s", e)
            return
        device = await Device.find_one(Device.sn == sn)
        if device:
            await device.set(
                {
                    "device_state": state,
                    "device_status": status,
                    "device_detail": detail,
                }
            )
        else:
            logger.warning(f"Device {sn} not found in DB")

    @staticmethod
    async def update_device_sys_info(sn: str, raw: dict):
        raw["sync_time"] = datetime.now(timezone.utc)
        try:
            sysinfo = SysInfo(**raw)
        except ValidationError as e:
            logger.warning(f"sysinfo schema invalid: {e}")
            return
        device = await Device.find_one(Device.sn == sn)
        update_data = device.sysinfo.model_dump() if device.sysinfo else {}
        update_data.update(sysinfo.model_dump(exclude_none=True))
        if device:
            await device.set({"sysinfo": update_data})
        else:
            logger.warning(f"Device {sn} not found in DB")

    @staticmethod
    async def update_device_motor_info(sn: str, raw: dict):
        raw["sync_time"] = datetime.now(timezone.utc)
        try:
            motor_info = MotorInfo(**raw)
        except ValidationError as e:
            logger.warning(f"MotorInfo schema invalid: {e}")
            return
        device = await Device.find_one(Device.sn == sn)
        update_data = device.motor_info.model_dump() if device.motor_info else {}
        update_data.update(motor_info.model_dump(exclude_none=True))
        if device:
            await device.set({"motor_info": update_data})
        else:
            logger.warning(f"Device {sn} not found in DB")

    @staticmethod
    async def update_device_diagnosis(sn: str, raw: str):
        try:
            d = json.loads(raw)
        except ValueError:
            logger.warning("Received invalid JSON")
            return
        try:
            diagnosis_results = []
            for item in d:
                item["timestamp"] = datetime.fromtimestamp(item["timestamp"] / 1000)
                diagnosis = DiagnosisResult(**item)
                diagnosis_results.append(diagnosis)
        except ValidationError as e:
            logger.warning(f"MotorInfo schema invalid: {e}")
            return
        device = await Device.find_one(Device.sn == sn)
        if device:
            await device.set({"diagnosis_results": diagnosis_results})
        else:
            logger.warning(f"Device {sn} not found in DB")
