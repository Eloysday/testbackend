from typing import Any, Dict, Iterable

from beanie import PydanticObjectId

from app.models.data import Data


EMPTY_STATS: Dict[str, int] = {
    "current_data_count": 0,
    "current_pass_data_count": 0,
    "current_unevaluated_data_count": 0,
    "current_data_duration": 0,
    "current_pass_data_duration": 0,
    "current_offline_pass_data_count": 0,
    "current_offline_pass_data_duration": 0,
    "current_evaluate_pass_data_count": 0,
    "current_evaluate_pass_data_duration": 0,
    "current_urdf_acone_pass_data_count": 0,
    "current_urdf_realman_pass_data_count": 0,
    "current_urdf_galaxea_pass_data_count": 0,
    "current_urdf_franka_pass_data_count": 0,
    "current_urdf_x5a_parallel_pass_data_count": 0,
    "current_urdf_xarm6_pass_data_count": 0,
    "current_upload_tos_count": 0,
}


class DataStatsService:
    @staticmethod
    def get_collection_completed_count(
        stats: Dict[str, int], instant_evaluation_enabled: bool | None = True
    ) -> int:
        """采集侧完成数：开启即时评估按即时通过数，关闭时按已采集数。"""
        if instant_evaluation_enabled is False:
            return int(stats.get("current_data_count", 0) or 0)
        return int(stats.get("current_pass_data_count", 0) or 0)

    @staticmethod
    async def aggregate_task_stats(
        tenant_id: PydanticObjectId,
        task_ids: Iterable[PydanticObjectId],
    ) -> dict[PydanticObjectId, Dict[str, int]]:
        task_ids = [task_id for task_id in task_ids if task_id is not None]
        if not task_ids:
            return {}
        pipeline = [
            {
                "$match": {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "task_id": {"$in": task_ids},
                }
            },
            {
                "$group": {
                    "_id": "$task_id",
                    "current_data_count": {"$sum": 1},
                    "current_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline0", "PASS"]}, 1, 0]}
                    },
                    "current_unevaluated_data_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$or": [
                                        {"$eq": ["$baseline1", None]},
                                        {"$eq": ["$baseline1", ""]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "current_data_duration": {"$sum": {"$ifNull": ["$duration", 0]}},
                    "current_pass_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline0", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "current_offline_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline1", "PASS"]}, 1, 0]}
                    },
                    "current_offline_pass_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline1", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "current_evaluate_pass_data_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$eq": ["$baseline1", "PASS"]},
                                        {"$eq": ["$evaluate_status", "PASS"]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "current_evaluate_pass_data_duration": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$eq": ["$baseline1", "PASS"]},
                                        {"$eq": ["$evaluate_status", "PASS"]},
                                    ]
                                },
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "current_urdf_acone_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_acone", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_realman_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_realman", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_galaxea_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_galaxea", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_franka_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_franka", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_x5a_parallel_pass_data_count": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$urdf_x5a_parallel", "PASS"]},
                                1,
                                0,
                            ]
                        }
                    },
                    "current_urdf_xarm6_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_xarm6", "PASS"]}, 1, 0]}
                    },
                    "current_upload_tos_count": {
                        "$sum": {"$cond": [{"$eq": ["$upload_tos", True]}, 1, 0]}
                    },
                }
            },
        ]
        docs = await Data.aggregate(pipeline).to_list()
        return {doc["_id"]: {**EMPTY_STATS, **doc} for doc in docs}

    @staticmethod
    async def aggregate_subtask_stats(
        tenant_id: PydanticObjectId,
        sub_task_ids: Iterable[PydanticObjectId],
    ) -> dict[PydanticObjectId, Dict[str, int]]:
        sub_task_ids = [
            sub_task_id for sub_task_id in sub_task_ids if sub_task_id is not None
        ]
        if not sub_task_ids:
            return {}
        pipeline = [
            {
                "$match": {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "sub_task_id": {"$in": sub_task_ids},
                }
            },
            {
                "$group": {
                    "_id": "$sub_task_id",
                    "current_data_count": {"$sum": 1},
                    "current_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline0", "PASS"]}, 1, 0]}
                    },
                    "current_unevaluated_data_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$or": [
                                        {"$eq": ["$baseline1", None]},
                                        {"$eq": ["$baseline1", ""]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "current_data_duration": {"$sum": {"$ifNull": ["$duration", 0]}},
                    "current_pass_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline0", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "current_offline_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline1", "PASS"]}, 1, 0]}
                    },
                    "current_offline_pass_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline1", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "current_evaluate_pass_data_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$eq": ["$baseline1", "PASS"]},
                                        {"$eq": ["$evaluate_status", "PASS"]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "current_evaluate_pass_data_duration": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$eq": ["$baseline1", "PASS"]},
                                        {"$eq": ["$evaluate_status", "PASS"]},
                                    ]
                                },
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "current_urdf_acone_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_acone", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_realman_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_realman", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_galaxea_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_galaxea", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_franka_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_franka", "PASS"]}, 1, 0]}
                    },
                    "current_urdf_x5a_parallel_pass_data_count": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$urdf_x5a_parallel", "PASS"]},
                                1,
                                0,
                            ]
                        }
                    },
                    "current_urdf_xarm6_pass_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$urdf_xarm6", "PASS"]}, 1, 0]}
                    },
                    "current_upload_tos_count": {
                        "$sum": {"$cond": [{"$eq": ["$upload_tos", True]}, 1, 0]}
                    },
                }
            },
        ]
        docs = await Data.aggregate(pipeline).to_list()
        return {doc["_id"]: {**EMPTY_STATS, **doc} for doc in docs}

    @staticmethod
    def with_defaults(stats: Dict[str, Any] | None) -> Dict[str, int]:
        if not stats:
            return dict(EMPTY_STATS)
        return {**EMPTY_STATS, **stats}
