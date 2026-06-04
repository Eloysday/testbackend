from typing import Any, Dict, Iterable

from beanie import PydanticObjectId

from app.services.task_stats_service import TaskStatsService


EMPTY_STATS: Dict[str, int] = TaskStatsService.empty_stats()


class DataStatsService:
    @staticmethod
    def get_collection_completed_count(
        stats: Dict[str, int], instant_evaluation_enabled: bool | None = True
    ) -> int:
        """采集侧完成数：开启即时评估按最终评估通过数，关闭时按已采集数。"""
        if instant_evaluation_enabled is False:
            return int(stats.get("current_data_count", 0) or 0)
        return int(stats.get("current_evaluate_pass_data_count", 0) or 0)

    @staticmethod
    async def aggregate_task_stats(
        tenant_id: PydanticObjectId,
        task_ids: Iterable[PydanticObjectId],
        allow_live_fallback: bool = True,
    ) -> dict[PydanticObjectId, Dict[str, int]]:
        return await TaskStatsService.aggregate_task_stats(
            tenant_id,
            task_ids,
            allow_live_fallback=allow_live_fallback,
        )

    @staticmethod
    async def aggregate_subtask_stats(
        tenant_id: PydanticObjectId,
        sub_task_ids: Iterable[PydanticObjectId],
    ) -> dict[PydanticObjectId, Dict[str, int]]:
        return await TaskStatsService.aggregate_subtask_stats(tenant_id, sub_task_ids)

    @staticmethod
    def with_defaults(stats: Dict[str, Any] | None) -> Dict[str, int]:
        return TaskStatsService.with_defaults(stats)
