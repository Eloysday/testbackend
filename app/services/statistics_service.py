import asyncio
from typing import List, Optional
from app.models.data import (
    Data,
)
from app.models.task import Task
from app.models.sub_task import SubTask
from app.schemas.statistics_schema import (
    StatisticsInfo,
    StatisticsOverviewInfo,
    DailyStatisticsInfo,
    TaskProgressInfo,
    DateProgressInfo,
    TodayAvgDurationInfo,
    PassRateInfo,
    ProjectDataCountInfo,
    TaskUploadSummaryInfo,
)
from datetime import date
import pytz
from beanie import PydanticObjectId
from app.utils.utc_util import (
    date_to_utc_start,
    date_to_utc_end,
    date_to_utc_range,
    today_utc_range,
)


class StatisticsService:
    @staticmethod
    def _round_pass_rate(value: float) -> float:
        return round(value, 4)

    @staticmethod
    async def get_statistics_overview(
        target_date: Optional[date] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> StatisticsOverviewInfo:
        filter_conditions = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        time_filter = None
        if target_date is not None:
            start_of_day, next_day_start = date_to_utc_range(target_date)
            time_filter = {
                "$gte": start_of_day,
                "$lt": next_day_start,
            }
        elif start_date is not None or end_date is not None:
            date_range_filter = {}
            if start_date is not None:
                date_range_filter["$gte"] = date_to_utc_start(start_date)
            if end_date is not None:
                date_range_filter["$lt"] = date_to_utc_end(end_date)
            if date_range_filter:
                time_filter = date_range_filter

        if time_filter:
            filter_conditions["$and"] = filter_conditions.get("$and", []) + [
                {
                    "$or": [
                        {"collect_at": time_filter},
                        {
                            "$and": [
                                {
                                    "$or": [
                                        {"collect_at": {"$exists": False}},
                                        {"collect_at": None},
                                    ]
                                },
                                {"created_at": time_filter},
                            ]
                        },
                    ]
                }
            ]

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": None,
                    "total_data_count": {"$sum": 1},
                    "total_instant_passed_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline0", "PASS"]}, 1, 0]}
                    },
                    "total_offline_passed_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline1", "PASS"]}, 1, 0]}
                    },
                    "total_evaluate_passed_data_count": {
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
                    "total_data_duration": {"$sum": {"$ifNull": ["$duration", 0]}},
                    "total_instant_passed_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline0", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "total_offline_passed_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline1", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "total_evaluate_passed_data_duration": {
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
                }
            },
        ]

        result = await Data.aggregate(pipeline).to_list()
        doc = result[0] if result else {}

        total_data_count = int(doc.get("total_data_count", 0) or 0)
        total_instant_passed_data_count = int(
            doc.get("total_instant_passed_data_count", 0) or 0
        )
        total_offline_passed_data_count = int(
            doc.get("total_offline_passed_data_count", 0) or 0
        )
        total_evaluate_passed_data_count = int(
            doc.get("total_evaluate_passed_data_count", 0) or 0
        )

        return StatisticsOverviewInfo(
            total_data_count=total_data_count,
            total_instant_passed_data_count=total_instant_passed_data_count,
            instant_pass_rate=StatisticsService._round_pass_rate(
                total_instant_passed_data_count / total_data_count
                if total_data_count > 0
                else 0.0
            ),
            total_offline_passed_data_count=total_offline_passed_data_count,
            offline_pass_rate=StatisticsService._round_pass_rate(
                total_offline_passed_data_count / total_data_count
                if total_data_count > 0
                else 0.0
            ),
            total_evaluate_passed_data_count=total_evaluate_passed_data_count,
            evaluate_pass_rate=StatisticsService._round_pass_rate(
                total_evaluate_passed_data_count / total_data_count
                if total_data_count > 0
                else 0.0
            ),
            total_data_duration=int(doc.get("total_data_duration", 0) or 0),
            total_instant_passed_data_duration=int(
                doc.get("total_instant_passed_data_duration", 0) or 0
            ),
            total_offline_passed_data_duration=int(
                doc.get("total_offline_passed_data_duration", 0) or 0
            ),
            total_evaluate_passed_data_duration=int(
                doc.get("total_evaluate_passed_data_duration", 0) or 0
            ),
        )

    @staticmethod
    async def get_statistics_by_date(
        target_date: Optional[date] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        user_filter=None,
    ) -> StatisticsInfo:
        filter_conditions = {}
        filter_conditions["status"] = {"$ne": "DELETE"}
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id
        if user_filter is not None:
            filter_conditions["user"] = user_filter

        if target_date is not None:
            start_of_day, next_day_start = date_to_utc_range(target_date)
            filter_conditions["created_at"] = {
                "$gte": start_of_day,
                "$lt": next_day_start,
            }
        elif start_date is not None or end_date is not None:
            date_range_filter = {}
            if start_date is not None:
                date_range_filter["$gte"] = date_to_utc_start(start_date)
            if end_date is not None:
                date_range_filter["$lt"] = date_to_utc_end(end_date)
            if date_range_filter:
                filter_conditions["created_at"] = date_range_filter

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": None,
                    "total_count": {"$sum": 1},
                    "pass_count": {
                        "$sum": {"$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]}
                    },
                    "total_duration": {"$sum": "$duration"},
                    "total_pass_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$evaluate_status", "PASS"]},
                                "$duration",
                                0,
                            ]
                        }
                    },
                }
            },
        ]

        result = await Data.aggregate(pipeline).to_list()

        if result:
            doc = result[0]
            total_count = doc.get("total_count", 0)
            pass_count = doc.get("pass_count", 0)
            total_duration = doc.get("total_duration", 0)
            total_pass_duration = doc.get("total_pass_duration", 0)
        else:
            total_count = 0
            pass_count = 0
            total_duration = 0
            total_pass_duration = 0

        return StatisticsInfo(
            total_data_count=total_count,
            total_passed_data_count=pass_count,
            total_data_duration=total_duration,
            total_passed_data_duration=total_pass_duration,
        )

    @staticmethod
    async def get_daily_statistics(
        start_date: date,
        end_date: date,
        tenant_id: PydanticObjectId = None,
        user_filter=None,
    ) -> List[DailyStatisticsInfo]:
        start_datetime = date_to_utc_start(start_date)
        end_datetime = date_to_utc_end(end_date)

        filter_conditions = {
            "status": {"$ne": "DELETE"},
            "$or": [
                {"collect_at": {"$gte": start_datetime, "$lt": end_datetime}},
                {
                    "$and": [
                        {
                            "$or": [
                                {"collect_at": {"$exists": False}},
                                {"collect_at": None},
                            ]
                        },
                        {"created_at": {"$gte": start_datetime, "$lt": end_datetime}},
                    ]
                },
            ],
        }
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id
        if user_filter is not None:
            filter_conditions["user"] = user_filter

        pipeline = [
            {"$match": filter_conditions},
            {
                "$addFields": {
                    "statistic_time": {"$ifNull": ["$collect_at", "$created_at"]}
                }
            },
            {
                "$group": {
                    "_id": {
                        "$dateToString": {
                            "format": "%Y-%m-%d",
                            "date": "$statistic_time",
                            "timezone": "Asia/Shanghai",
                        }
                    },
                    "total_data_count": {"$sum": 1},
                    "total_passed_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$baseline0", "PASS"]}, 1, 0]}
                    },
                    "total_data_duration": {"$sum": "$duration"},
                    "total_passed_data_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$baseline0", "PASS"]},
                                "$duration",
                                0,
                            ]
                        }
                    },
                }
            },
            {
                "$addFields": {
                    "statistic_date": {
                        "$dateFromString": {
                            "dateString": "$_id",
                            "format": "%Y-%m-%d",
                            "timezone": "Asia/Shanghai",
                        }
                    }
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "statistic_date": "$_id",
                    "total_data_count": 1,
                    "total_passed_data_count": 1,
                    "total_data_duration": 1,
                    "total_passed_data_duration": 1,
                }
            },
            {"$sort": {"statistic_date": 1}},
        ]
        results = await Data.aggregate(pipeline).to_list()
        daily_stats_list = [DailyStatisticsInfo.model_validate(doc) for doc in results]
        return daily_stats_list

    @staticmethod
    async def get_task_progress(tenant_id: PydanticObjectId = None) -> TaskProgressInfo:
        task_filter_conditions = {"status": "NORMAL"}
        data_filter_conditions = {"status": {"$ne": "DELETE"}, "baseline0": "PASS"}
        if tenant_id:
            task_filter_conditions["tenant_id"] = tenant_id
            data_filter_conditions["tenant_id"] = tenant_id
        task_pipeline = [
            {"$match": task_filter_conditions},
            {
                "$group": {
                    "_id": None,
                    "total_target": {"$sum": "$data_count"},
                }
            },
        ]
        data_pipeline = [
            {"$match": data_filter_conditions},
            {"$count": "total_passed"},
        ]
        task_result, data_result = await asyncio.gather(
            Task.aggregate(task_pipeline).to_list(),
            Data.aggregate(data_pipeline).to_list(),
        )
        total_target = task_result[0].get("total_target", 0) if task_result else 0
        total_passed = data_result[0].get("total_passed", 0) if data_result else 0
        pass_rate = StatisticsService._round_pass_rate(
            total_passed / total_target if total_target > 0 else 0.0
        )
        return TaskProgressInfo.model_validate(
            {
                "total_target": int(total_target),
                "total_passed": int(total_passed),
                "pass_rate": float(pass_rate),
            }
        )

    @staticmethod
    async def get_progress_by_date(
        target_date: Optional[date] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        tenant_id: PydanticObjectId = None,
    ) -> DateProgressInfo:
        base_subtask_filter = {
            "status": {"$ne": "DELETE"},
            "user": {"$nin": [None, ""]},
        }
        if tenant_id:
            base_subtask_filter["tenant_id"] = tenant_id
        if target_date is not None:
            start_of_day, next_day_start = date_to_utc_range(target_date)
            base_subtask_filter["start_date"] = {
                "$gte": start_of_day,
                "$lt": next_day_start,
            }
        elif start_date is not None or end_date is not None:
            date_range_filter = {}
            if start_date is not None:
                date_range_filter["$gte"] = date_to_utc_start(start_date)
            if end_date is not None:
                date_range_filter["$lt"] = date_to_utc_end(end_date)
            if date_range_filter:
                base_subtask_filter["start_date"] = date_range_filter

        subtask_pipeline = [
            {"$match": base_subtask_filter},
            {
                "$group": {
                    "_id": None,
                    "total_target": {"$sum": "$data_count"},
                }
            },
        ]
        data_filter = {"status": {"$ne": "DELETE"}, "baseline0": "PASS"}
        if tenant_id:
            data_filter["tenant_id"] = tenant_id
        subtask_docs = await SubTask.find(base_subtask_filter).to_list()
        data_filter["sub_task_id"] = {"$in": [doc.id for doc in subtask_docs]}
        subtask_result = await SubTask.aggregate(subtask_pipeline).to_list()
        total_target = subtask_result[0].get("total_target", 0) if subtask_result else 0
        if data_filter.get("sub_task_id", {}).get("$in") == []:
            total_passed = 0
        else:
            data_result = await Data.aggregate(
                [{"$match": data_filter}, {"$count": "total_passed"}]
            ).to_list()
            total_passed = data_result[0].get("total_passed", 0) if data_result else 0
        pass_rate = StatisticsService._round_pass_rate(
            total_passed / total_target if total_target > 0 else 0.0
        )

        return DateProgressInfo(
            statistic_date=target_date,
            start_date=start_date,
            end_date=end_date,
            task=TaskProgressInfo(
                total_target=int(total_target),
                total_passed=int(total_passed),
                pass_rate=float(pass_rate),
            ),
        )

    @staticmethod
    async def get_today_avg_duration(
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> TodayAvgDurationInfo:
        start_dt, end_dt = today_utc_range()
        filter_conditions = {
            "status": {"$ne": "DELETE"},
            "duration": {"$ne": None},
            "$or": [
                {"collect_at": {"$gte": start_dt, "$lt": end_dt}},
                {
                    "$and": [
                        {
                            "$or": [
                                {"collect_at": {"$exists": False}},
                                {"collect_at": None},
                            ]
                        },
                        {"created_at": {"$gte": start_dt, "$lt": end_dt}},
                    ]
                },
            ],
        }
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        pipeline = [
            {"$match": filter_conditions},
            {"$group": {"_id": "$user", "total_duration": {"$sum": "$duration"}}},
            {
                "$group": {
                    "_id": None,
                    "total_duration": {"$sum": "$total_duration"},
                    "user_count": {"$sum": 1},
                }
            },
        ]
        result = await Data.aggregate(pipeline).to_list()
        if result:
            total_duration = result[0].get("total_duration", 0) or 0
            user_count = result[0].get("user_count", 0) or 0
        else:
            total_duration = 0
            user_count = 0

        avg_duration = total_duration / user_count if user_count > 0 else 0.0
        return TodayAvgDurationInfo(
            statistic_date=start_dt.astimezone(pytz.timezone("Asia/Shanghai")).date(),
            total_duration=int(total_duration),
            user_count=int(user_count),
            avg_duration=float(avg_duration),
        )

    @staticmethod
    async def get_total_pass_rate(
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> PassRateInfo:
        filter_conditions = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": None,
                    "total_count": {"$sum": 1},
                    "passed_count": {
                        "$sum": {"$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]}
                    },
                }
            },
        ]
        result = await Data.aggregate(pipeline).to_list()
        if result:
            total = result[0].get("total_count", 0) or 0
            passed = result[0].get("passed_count", 0) or 0
        else:
            total = 0
            passed = 0
        pass_rate = StatisticsService._round_pass_rate(
            passed / total if total > 0 else 0.0
        )
        return PassRateInfo(
            total_count=int(total), passed_count=int(passed), pass_rate=float(pass_rate)
        )

    @staticmethod
    async def get_today_pass_rate(
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> PassRateInfo:
        start_dt, end_dt = today_utc_range()
        filter_conditions = {
            "created_at": {"$gte": start_dt, "$lt": end_dt},
            "status": {"$ne": "DELETE"},
        }
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": None,
                    "total_count": {"$sum": 1},
                    "passed_count": {
                        "$sum": {"$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]}
                    },
                }
            },
        ]
        result = await Data.aggregate(pipeline).to_list()
        if result:
            total = result[0].get("total_count", 0) or 0
            passed = result[0].get("passed_count", 0) or 0
        else:
            total = 0
            passed = 0
        pass_rate = StatisticsService._round_pass_rate(
            passed / total if total > 0 else 0.0
        )
        return PassRateInfo(
            total_count=int(total), passed_count=int(passed), pass_rate=float(pass_rate)
        )

    @staticmethod
    async def get_project_total_counts(
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> List[ProjectDataCountInfo]:
        filter_conditions = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        pipeline = [
            {"$match": {**filter_conditions, "project_id": {"$ne": None}}},
            {"$group": {"_id": "$project_id", "total_count": {"$sum": 1}}},
            {
                "$lookup": {
                    "from": "project",
                    "localField": "_id",
                    "foreignField": "_id",
                    "as": "project_info",
                }
            },
            {"$match": {"project_info.0": {"$exists": True}}},
            {"$match": {"project_info.status": {"$ne": "DELETE"}}},
            {
                "$addFields": {
                    "project_name": {
                        "$ifNull": [
                            {"$arrayElemAt": ["$project_info.name", 0]},
                            None,
                        ]
                    }
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "project_id": {"$toString": "$_id"},
                    "project_name": 1,
                    "total_count": 1,
                }
            },
            {"$sort": {"total_count": -1}},
        ]
        results = await Data.aggregate(pipeline).to_list()
        return [ProjectDataCountInfo.model_validate(r) for r in results]

    @staticmethod
    async def get_task_upload_summary(
        out_task_id: str,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> TaskUploadSummaryInfo:
        match_stage = {
            "status": {"$ne": "DELETE"},
            "out_task_id": out_task_id,
        }
        if tenant_id:
            match_stage["tenant_id"] = tenant_id

        pipeline = [
            {"$match": match_stage},
            {
                "$group": {
                    "_id": "$out_task_id",
                    "total_data_count": {"$sum": 1},
                    "total_upload_size_bytes": {
                        "$sum": {"$ifNull": ["$upload_size_bytes", 0]}
                    },
                    "upload_started_at": {"$min": "$upload_started_at"},
                    "upload_finished_at": {"$max": "$upload_finished_at"},
                    "total_upload_duration_seconds": {
                        "$sum": {"$ifNull": ["$upload_duration_seconds", 0]}
                    },
                }
            },
        ]
        result = await Data.aggregate(pipeline).to_list()
        if not result:
            return TaskUploadSummaryInfo(
                out_task_id=out_task_id,
                total_data_count=0,
                total_upload_size_bytes=0,
                upload_started_at=None,
                upload_finished_at=None,
                total_upload_duration_seconds=0.0,
                upload_window_duration_seconds=0.0,
            )

        doc = result[0]
        started_at = doc.get("upload_started_at")
        finished_at = doc.get("upload_finished_at")
        window_seconds = 0.0
        if started_at and finished_at:
            window_seconds = max((finished_at - started_at).total_seconds(), 0.0)

        return TaskUploadSummaryInfo(
            out_task_id=out_task_id,
            total_data_count=doc.get("total_data_count", 0) or 0,
            total_upload_size_bytes=doc.get("total_upload_size_bytes", 0) or 0,
            upload_started_at=started_at,
            upload_finished_at=finished_at,
            total_upload_duration_seconds=float(
                doc.get("total_upload_duration_seconds", 0) or 0
            ),
            upload_window_duration_seconds=float(window_seconds),
        )
