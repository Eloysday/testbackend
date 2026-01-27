from app.models.device import SimpleSysInfo, SimpleMotorInfo
from app.models.metrics import Metrics
from app.schemas.metrics_schema import MetricsRead
from datetime import datetime
from app.core.logging_config import logger
from pydantic import ValidationError


class MetricsService:
    @staticmethod
    async def insert_metrics(sn: str, metrics_data: dict):
        try:
            sysinfo = SimpleSysInfo(**metrics_data["sys_info"])
            motor_info = SimpleMotorInfo(**metrics_data["motor_info"])
        except ValidationError as e:
            logger.warning("sysinfo schema invalid: %s", e)
            return

        metrics = Metrics(sn=sn, sysinfo=sysinfo, motor_info=motor_info)
        await metrics.insert()
        return metrics

    @staticmethod
    async def list_metrics(
        sn: str, start: datetime, end: datetime, limit: int = 1000
    ) -> dict:
        filter_dict = {"sn": sn, "created_at": {"$gte": start, "$lte": end}}
        query = Metrics.find(filter_dict).sort(+Metrics.created_at)
        total = await query.count()
        docs = await query.limit(limit).to_list()
        items = [MetricsRead.model_validate(doc) for doc in docs]
        return {"total": total, "items": items}
