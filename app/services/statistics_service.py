from typing import List, Optional
from app.models.data import (
    Data,
)
from app.models.task import Task
from app.schemas.statistics_schema import (
    StatisticsInfo,
    DailyStatisticsInfo,
    TaskProgressInfo,
)
from datetime import datetime, date, timezone, timedelta
from beanie import PydanticObjectId


class StatisticsService:
    @staticmethod
    async def get_statistics_by_date(
        target_date: Optional[date] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> StatisticsInfo:
        filter_conditions = {}
        filter_conditions["status"] = {"$ne": "DELETE"}
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        if target_date is not None:
            start_of_day = datetime.combine(
                target_date, datetime.min.time().replace(tzinfo=timezone.utc)
            )
            next_day_start = datetime.combine(
                target_date + timedelta(days=1),
                datetime.min.time().replace(tzinfo=timezone.utc),
            )
            filter_conditions["created_at"] = {
                "$gte": start_of_day,
                "$lt": next_day_start,
            }
        elif start_date is not None or end_date is not None:
            date_range_filter = {}
            if start_date is not None:
                start_datetime = datetime.combine(
                    start_date, datetime.min.time().replace(tzinfo=timezone.utc)
                )
                date_range_filter["$gte"] = start_datetime
            if end_date is not None:
                end_datetime = datetime.combine(
                    end_date, datetime.min.time().replace(tzinfo=timezone.utc)
                )
                date_range_filter["$lt"] = end_datetime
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
        start_date: date, end_date: date, tenant_id: PydanticObjectId = None
    ) -> List[DailyStatisticsInfo]:
        start_datetime = datetime.combine(
            start_date, datetime.min.time().replace(tzinfo=timezone.utc)
        )
        end_datetime = datetime.combine(
            end_date + timedelta(days=1),
            datetime.min.time().replace(tzinfo=timezone.utc),
        )

        filter_conditions = {
            "created_at": {"$gte": start_datetime, "$lt": end_datetime},
            "status": {"$ne": "DELETE"},
        }
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": {
                        "$dateToString": {
                            "format": "%Y-%m-%d",
                            "date": "$created_at",
                            "timezone": "UTC",
                        }
                    },
                    "total_data_count": {"$sum": 1},
                    "total_passed_data_count": {
                        "$sum": {"$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]}
                    },
                    "total_data_duration": {"$sum": "$duration"},
                    "total_passed_data_duration": {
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
            {
                "$addFields": {
                    "statistic_date": {
                        "$dateFromString": {
                            "dateString": "$_id",
                            "format": "%Y-%m-%d",
                            "timezone": "UTC",
                        }
                    }
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "statistic_date": 1,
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
        filter_conditions = {"status": "NORMAL"}
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id
        total = await Task.find(filter_conditions).count()
        filter_conditions["$expr"] = {
            "$gte": ["$current_pass_data_count", "$data_count"]
        }
        completed = await Task.find(filter_conditions).count()
        return TaskProgressInfo.model_validate({"total": total, "completed": completed})
