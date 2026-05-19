from dataclasses import dataclass
from typing import Any, Awaitable, Callable, List, Optional, Tuple
from app.models.data import (
    Data,
)
from app.models.statistics_cache import StatisticsCache
from app.models.sub_task import SubTask
from app.models.tenant import Tenant
from app.schemas.statistics_schema import (
    StatisticsOverviewInfo,
    DailyStatisticsInfo,
    TaskProgressInfo,
    DateProgressInfo,
    TodayAvgDurationInfo,
    ProjectDataCountInfo,
    TaskUploadSummaryInfo,
)
from datetime import date, datetime, timedelta, timezone
import pytz
from beanie import PydanticObjectId
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError
from app.core.logging_config import logger
from app.utils.utc_util import (
    date_to_utc_start,
    date_to_utc_end,
    date_to_utc_range,
    today_utc_range,
)


@dataclass(frozen=True)
class StatisticsCacheSpec:
    endpoint: str
    cache_key: str
    params: dict[str, Any]
    builder: Callable[[Optional[PydanticObjectId]], Awaitable[Any]]
    parser: Callable[[Any], Any]


class StatisticsService:
    ACTIVE_PROD_DATA_FILTER = {
        "status": "NORMAL",
        "task_usage_type": "PROD",
    }
    HOME_STATISTICS_CACHE_MAX_AGE = timedelta(minutes=6)

    @staticmethod
    def _round_pass_rate(value: float) -> float:
        return round(value, 4)

    @staticmethod
    def _home_dates() -> tuple[date, date, date]:
        today = datetime.now(pytz.timezone("Asia/Shanghai")).date()
        return today, today - timedelta(days=1), today - timedelta(days=7)

    @staticmethod
    def home_statistics_cache_specs() -> list[StatisticsCacheSpec]:
        today, yesterday, start_date = StatisticsService._home_dates()
        return [
            StatisticsCacheSpec(
                endpoint="overview",
                cache_key="home_overview_total",
                params={"target_date": None, "start_date": None, "end_date": None},
                builder=lambda tenant_id: StatisticsService.get_statistics_overview(
                    tenant_id=tenant_id
                ),
                parser=StatisticsOverviewInfo.model_validate,
            ),
            StatisticsCacheSpec(
                endpoint="overview",
                cache_key="home_overview_today",
                params={
                    "target_date": today,
                    "start_date": None,
                    "end_date": None,
                },
                builder=lambda tenant_id: StatisticsService.get_statistics_overview(
                    target_date=today,
                    tenant_id=tenant_id,
                ),
                parser=StatisticsOverviewInfo.model_validate,
            ),
            StatisticsCacheSpec(
                endpoint="overview",
                cache_key="home_overview_yesterday",
                params={
                    "target_date": yesterday,
                    "start_date": None,
                    "end_date": None,
                },
                builder=lambda tenant_id: StatisticsService.get_statistics_overview(
                    target_date=yesterday,
                    tenant_id=tenant_id,
                ),
                parser=StatisticsOverviewInfo.model_validate,
            ),
            StatisticsCacheSpec(
                endpoint="today_avg_duration",
                cache_key="home_today_avg_duration",
                params={},
                builder=lambda tenant_id: StatisticsService.get_today_avg_duration(
                    tenant_id=tenant_id
                ),
                parser=TodayAvgDurationInfo.model_validate,
            ),
            StatisticsCacheSpec(
                endpoint="progress_by_date",
                cache_key="home_progress_today",
                params={
                    "target_date": today,
                    "start_date": None,
                    "end_date": None,
                },
                builder=lambda tenant_id: StatisticsService.get_progress_by_date(
                    target_date=today,
                    tenant_id=tenant_id,
                ),
                parser=DateProgressInfo.model_validate,
            ),
            StatisticsCacheSpec(
                endpoint="daily_total",
                cache_key="home_daily_7d_v2",
                params={"start_date": start_date, "end_date": today},
                builder=lambda tenant_id: StatisticsService.get_daily_statistics(
                    start_date=start_date,
                    end_date=today,
                    tenant_id=tenant_id,
                ),
                parser=lambda payload: [
                    DailyStatisticsInfo.model_validate(item) for item in payload
                ],
            ),
            StatisticsCacheSpec(
                endpoint="project_total_counts",
                cache_key="home_project_total_counts",
                params={},
                builder=lambda tenant_id: StatisticsService.get_project_total_counts(
                    tenant_id=tenant_id
                ),
                parser=lambda payload: [
                    ProjectDataCountInfo.model_validate(item) for item in payload
                ],
            ),
        ]

    @staticmethod
    def get_home_statistics_cache_spec(
        endpoint: str,
        **params: Any,
    ) -> Optional[StatisticsCacheSpec]:
        for spec in StatisticsService.home_statistics_cache_specs():
            if spec.endpoint != endpoint:
                continue
            if all(params.get(key) == value for key, value in spec.params.items()):
                return spec
        return None

    @staticmethod
    def _serialize_cache_payload(data: Any) -> Any:
        if isinstance(data, BaseModel):
            return data.model_dump(mode="json")
        if isinstance(data, list):
            return [StatisticsService._serialize_cache_payload(item) for item in data]
        return data

    @staticmethod
    async def _upsert_cache(
        cache_key: str,
        tenant_id: Optional[PydanticObjectId],
        data: Any,
    ) -> datetime:
        # 与现有 created_at/updated_at 展示链路保持一致：前端按 UTC 字符串转本地时间。
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        payload = StatisticsService._serialize_cache_payload(data)
        cache = await StatisticsCache.find_one(
            {"tenant_id": tenant_id, "cache_key": cache_key}
        )
        if cache:
            cache.payload = payload
            cache.generated_at = now
            cache.updated_at = now
            await cache.save()
            return now

        try:
            await StatisticsCache(
                tenant_id=tenant_id,
                cache_key=cache_key,
                payload=payload,
                generated_at=now,
                created_at=now,
                updated_at=now,
            ).insert()
        except DuplicateKeyError:
            cache = await StatisticsCache.find_one(
                {"tenant_id": tenant_id, "cache_key": cache_key}
            )
            if cache:
                cache.payload = payload
                cache.generated_at = now
                cache.updated_at = now
                await cache.save()
        return now

    @staticmethod
    async def _get_or_build_cached(
        cache_key: str,
        tenant_id: Optional[PydanticObjectId],
        builder: Callable[[], Awaitable[Any]],
        parser: Callable[[Any], Any],
    ) -> Tuple[Any, datetime]:
        cache = await StatisticsCache.find_one(
            {"tenant_id": tenant_id, "cache_key": cache_key}
        )
        if cache:
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            generated_at = cache.generated_at
            if generated_at.tzinfo is not None:
                generated_at = generated_at.astimezone(timezone.utc).replace(
                    tzinfo=None
                )
            if now - generated_at <= StatisticsService.HOME_STATISTICS_CACHE_MAX_AGE:
                return parser(cache.payload), cache.generated_at

            try:
                data = await builder()
                refreshed_at = await StatisticsService._upsert_cache(
                    cache_key=cache_key,
                    tenant_id=tenant_id,
                    data=data,
                )
                return data, refreshed_at
            except Exception:
                logger.exception(
                    "首页统计缓存过期重建失败，返回旧缓存: cache_key={} tenant_id={}",
                    cache_key,
                    tenant_id,
                )
                return parser(cache.payload), cache.generated_at

        data = await builder()
        generated_at = await StatisticsService._upsert_cache(
            cache_key=cache_key,
            tenant_id=tenant_id,
            data=data,
        )
        return data, generated_at

    @staticmethod
    async def get_cached_home_statistics(
        spec: StatisticsCacheSpec,
        tenant_id: Optional[PydanticObjectId],
    ) -> Tuple[Any, datetime]:
        return await StatisticsService._get_or_build_cached(
            cache_key=spec.cache_key,
            tenant_id=tenant_id,
            builder=lambda: spec.builder(tenant_id),
            parser=spec.parser,
        )

    @staticmethod
    async def get_home_cached_or_build(
        endpoint: str,
        tenant_id: Optional[PydanticObjectId],
        fallback_builder: Callable[[], Awaitable[Any]],
        **params: Any,
    ) -> Tuple[Any, Optional[datetime]]:
        spec = StatisticsService.get_home_statistics_cache_spec(endpoint, **params)
        if spec:
            return await StatisticsService.get_cached_home_statistics(spec, tenant_id)

        data = await fallback_builder()
        return data, None

    @staticmethod
    async def get_statistics_overview(
        target_date: Optional[date] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> StatisticsOverviewInfo:
        filter_conditions = {
            **StatisticsService.ACTIVE_PROD_DATA_FILTER,
        }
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
            filter_conditions["collect_at"] = time_filter

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": None,
                    "total_data_count": {"$sum": 1},
                    "total_unevaluated_data_count": {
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
        total_unevaluated_data_count = int(
            doc.get("total_unevaluated_data_count", 0) or 0
        )
        total_instant_passed_data_count = int(
            doc.get("total_instant_passed_data_count", 0) or 0
        )
        total_offline_passed_data_count = int(
            doc.get("total_offline_passed_data_count", 0) or 0
        )
        total_evaluate_passed_data_count = int(
            doc.get("total_evaluate_passed_data_count", 0) or 0
        )
        total_evaluated_data_count = max(
            total_data_count - total_unevaluated_data_count,
            0,
        )

        return StatisticsOverviewInfo(
            total_data_count=total_data_count,
            total_unevaluated_data_count=total_unevaluated_data_count,
            total_instant_passed_data_count=total_instant_passed_data_count,
            instant_pass_rate=StatisticsService._round_pass_rate(
                total_instant_passed_data_count / total_data_count
                if total_data_count > 0
                else 0.0
            ),
            total_offline_passed_data_count=total_offline_passed_data_count,
            offline_pass_rate=StatisticsService._round_pass_rate(
                total_offline_passed_data_count / total_evaluated_data_count
                if total_evaluated_data_count > 0
                else 0.0
            ),
            total_evaluate_passed_data_count=total_evaluate_passed_data_count,
            evaluate_pass_rate=StatisticsService._round_pass_rate(
                total_evaluate_passed_data_count / total_evaluated_data_count
                if total_evaluated_data_count > 0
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
    async def get_daily_statistics(
        start_date: date,
        end_date: date,
        tenant_id: PydanticObjectId = None,
        user_filter=None,
    ) -> List[DailyStatisticsInfo]:
        start_datetime = date_to_utc_start(start_date)
        end_datetime = date_to_utc_end(end_date)

        filter_conditions = {
            **StatisticsService.ACTIVE_PROD_DATA_FILTER,
            "collect_at": {"$gte": start_datetime, "$lt": end_datetime},
        }
        if tenant_id:
            filter_conditions["tenant_id"] = tenant_id
        if user_filter is not None:
            filter_conditions["user"] = user_filter

        pipeline = [
            {"$match": filter_conditions},
            {
                "$group": {
                    "_id": {
                        "$dateToString": {
                            "format": "%Y-%m-%d",
                            "date": "$collect_at",
                            "timezone": "Asia/Shanghai",
                        }
                    },
                    "total_data_count": {"$sum": 1},
                    "total_unevaluated_data_count": {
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
                    "total_unevaluated_data_count": 1,
                    "total_instant_passed_data_count": 1,
                    "total_offline_passed_data_count": 1,
                    "total_evaluate_passed_data_count": 1,
                    "total_data_duration": 1,
                    "total_instant_passed_data_duration": 1,
                    "total_offline_passed_data_duration": 1,
                    "total_evaluate_passed_data_duration": 1,
                }
            },
            {"$sort": {"statistic_date": 1}},
        ]
        results = await Data.aggregate(pipeline).to_list()
        daily_stats_list = [DailyStatisticsInfo.model_validate(doc) for doc in results]
        return daily_stats_list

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
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_info",
                }
            },
            {
                "$match": {
                    "$or": [
                        {"task_info": []},
                        {"task_info.0.task_usage_type": {"$exists": False}},
                        {"task_info.0.task_usage_type": None},
                        {"task_info.0.task_usage_type": {"$ne": "TEST"}},
                    ]
                }
            },
            {
                "$group": {
                    "_id": None,
                    "total_target": {"$sum": "$data_count"},
                }
            },
        ]
        data_filter = {
            "baseline0": "PASS",
            **StatisticsService.ACTIVE_PROD_DATA_FILTER,
        }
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
    async def get_task_upload_summary(
        out_task_id: str,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> TaskUploadSummaryInfo:
        if not out_task_id or not out_task_id.strip():
            raise ValueError("out_task_id 不能为空")

        match_conditions = {
            **StatisticsService.ACTIVE_PROD_DATA_FILTER,
            "out_task_id": out_task_id.strip(),
            "upload_tos": True,
        }
        if tenant_id:
            match_conditions["tenant_id"] = tenant_id

        pipeline = [
            {"$match": match_conditions},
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
        doc = result[0] if result else None
        if not doc:
            return TaskUploadSummaryInfo(
                out_task_id=out_task_id.strip(),
                total_data_count=0,
                total_upload_size_bytes=0,
                upload_started_at=None,
                upload_finished_at=None,
                total_upload_duration_seconds=0,
                upload_window_duration_seconds=0,
            )

        started_at = doc.get("upload_started_at")
        finished_at = doc.get("upload_finished_at")
        upload_window_duration_seconds = 0.0
        if started_at and finished_at:
            upload_window_duration_seconds = max(
                0.0, (finished_at - started_at).total_seconds()
            )

        return TaskUploadSummaryInfo(
            out_task_id=doc.get("_id") or out_task_id.strip(),
            total_data_count=int(doc.get("total_data_count", 0) or 0),
            total_upload_size_bytes=int(doc.get("total_upload_size_bytes", 0) or 0),
            upload_started_at=started_at,
            upload_finished_at=finished_at,
            total_upload_duration_seconds=float(
                doc.get("total_upload_duration_seconds", 0) or 0
            ),
            upload_window_duration_seconds=float(upload_window_duration_seconds),
        )

    @staticmethod
    async def get_today_avg_duration(
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> TodayAvgDurationInfo:
        start_dt, end_dt = today_utc_range()
        filter_conditions = {
            **StatisticsService.ACTIVE_PROD_DATA_FILTER,
            "duration": {"$ne": None},
            "collect_at": {"$gte": start_dt, "$lt": end_dt},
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
    async def get_project_total_counts(
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> List[ProjectDataCountInfo]:
        filter_conditions = {
            **StatisticsService.ACTIVE_PROD_DATA_FILTER,
        }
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
    async def refresh_home_statistics_cache_for_tenant(
        tenant_id: Optional[PydanticObjectId],
    ) -> None:
        prepared_payloads = []
        for spec in StatisticsService.home_statistics_cache_specs():
            prepared_payloads.append((spec, await spec.builder(tenant_id)))

        for spec, data in prepared_payloads:
            await StatisticsService._upsert_cache(
                spec.cache_key,
                tenant_id,
                data,
            )

    @staticmethod
    async def refresh_home_statistics_cache() -> None:
        tenants = await Tenant.find({"status": {"$ne": "DELETE"}}).to_list()
        logger.info(
            "首页统计缓存刷新开始: tenant_count={} include_global=1", len(tenants)
        )
        success_count = 0

        try:
            await StatisticsService.refresh_home_statistics_cache_for_tenant(None)
            success_count += 1
        except Exception:
            logger.exception("首页统计全局缓存刷新失败")

        for tenant in tenants:
            try:
                await StatisticsService.refresh_home_statistics_cache_for_tenant(
                    tenant.id
                )
                success_count += 1
            except Exception:
                logger.exception("首页统计缓存刷新失败: tenant_id={}", tenant.id)

        logger.info(
            "首页统计缓存刷新完成: success_count={} total_target_count={}",
            success_count,
            len(tenants) + 1,
        )
