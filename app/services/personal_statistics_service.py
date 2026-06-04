import io
import re
from datetime import date
from typing import Any, Optional

from beanie import PydanticObjectId
import pandas as pd
from fastapi.responses import StreamingResponse

from app.models.data import Data
from app.models.sub_task import SubTask
from app.models.user import User
from app.schemas.personal_statistics_schema import (
    PersonalStatisticsBatchReportItem,
    PersonalStatisticsDailyDetail,
    PersonalStatisticsDistributionInfo,
    PersonalStatisticsDistributionPoint,
    PersonalStatisticsPeakInfo,
    PersonalStatisticsSummaryInfo,
    PersonalStatisticsUserInfo,
)
from app.services.data_scope_service import DataScopeService, ScopeContext
from app.utils.utc_util import date_to_utc_end, date_to_utc_start, today_local_date


class PersonalStatisticsService:
    TIMEZONE = "Asia/Shanghai"
    PASS_STATUS = "PASS"
    DELETE_STATUS = "DELETE"
    PROD_TASK_USAGE_TYPE = "PROD"
    SUMMARY_DAILY_DETAILS_LIMIT = 7
    WORKDAY_HOURS = 8
    SLOT_START_HOUR = 9
    SLOT_END_HOUR = 18
    SLOT_MINUTES = 30
    LUNCH_START_MINUTE = 12 * 60
    LUNCH_END_MINUTE = 13 * 60
    RATE_PRECISION = 4
    VALUE_PRECISION = 2

    @staticmethod
    def _ensure_valid_date_range(
        start_date: Optional[date],
        end_date: Optional[date],
    ) -> None:
        if start_date is not None and end_date is not None and start_date > end_date:
            raise ValueError("开始日期不能晚于结束日期")

    @staticmethod
    def build_xlsx_response(
        rows: list[dict],
        filename: str,
        sheet_name: str,
    ) -> StreamingResponse:
        output = io.BytesIO()
        df = pd.DataFrame(rows)
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name=sheet_name)
        return StreamingResponse(
            io.BytesIO(output.getvalue()),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )

    @staticmethod
    def _round_rate(value: float) -> float:
        return round(value, PersonalStatisticsService.RATE_PRECISION)

    @staticmethod
    def _round_value(value: float) -> float:
        return round(value, PersonalStatisticsService.VALUE_PRECISION)

    @staticmethod
    def _calc_rate(numerator: int, denominator: int) -> float:
        if denominator <= 0:
            return 0.0
        return PersonalStatisticsService._round_rate(numerator / denominator)

    @staticmethod
    def _duration_minutes(seconds: int) -> float:
        return PersonalStatisticsService._round_value(seconds / 60)

    @staticmethod
    def _date_range_filter(
        start_date: Optional[date],
        end_date: Optional[date],
    ) -> dict[str, Any]:
        if start_date is None and end_date is None:
            return {}
        date_filter: dict[str, Any] = {}
        if start_date is not None:
            date_filter["$gte"] = date_to_utc_start(start_date)
        if end_date is not None:
            date_filter["$lt"] = date_to_utc_end(end_date)
        return date_filter

    @staticmethod
    def _date_range_label(
        start_date: Optional[date],
        end_date: Optional[date],
    ) -> str:
        start_label = start_date.isoformat() if start_date else ""
        end_label = end_date.isoformat() if end_date else ""
        return f"{start_label}~{end_label}"

    @staticmethod
    def _distribution_task_usage_filter() -> dict[str, Any]:
        return {
            "$or": [
                {"task_usage_type": PersonalStatisticsService.PROD_TASK_USAGE_TYPE},
                {"task_usage_type": None},
                {"task_usage_type": {"$exists": False}},
            ]
        }

    @staticmethod
    def _data_time_filter(
        start_date: Optional[date],
        end_date: Optional[date],
    ) -> dict[str, Any]:
        date_filter = PersonalStatisticsService._date_range_filter(
            start_date, end_date
        )
        if not date_filter:
            return {}
        return {
            "$or": [
                {"collect_at": date_filter},
                {
                    "$and": [
                        {
                            "$or": [
                                {"collect_at": {"$exists": False}},
                                {"collect_at": None},
                            ]
                        },
                        {"created_at": date_filter},
                    ]
                },
            ]
        }

    @staticmethod
    def _subtask_date_filter(
        start_date: Optional[date],
        end_date: Optional[date],
    ) -> dict[str, Any]:
        date_filter = PersonalStatisticsService._date_range_filter(
            start_date, end_date
        )
        if not date_filter:
            return {}
        return {"start_date": date_filter}

    @staticmethod
    def _distribution_time_filter(statistic_date: date) -> dict[str, Any]:
        return PersonalStatisticsService._data_time_filter(
            statistic_date, statistic_date
        )

    @staticmethod
    def _build_data_match(
        tenant_id: Optional[PydanticObjectId],
        start_date: Optional[date],
        end_date: Optional[date],
        emails: Optional[list[str]],
        scope_filter: Optional[dict[str, Any]],
        require_user: bool = False,
    ) -> dict[str, Any]:
        match_conditions: dict[str, Any] = {
            "status": {"$ne": PersonalStatisticsService.DELETE_STATUS},
        }
        if tenant_id:
            match_conditions["tenant_id"] = tenant_id
        if emails is not None:
            match_conditions["user"] = {"$in": emails}
        match_conditions = DataScopeService.and_filters(
            match_conditions,
            PersonalStatisticsService._distribution_task_usage_filter(),
            PersonalStatisticsService._data_time_filter(start_date, end_date),
            scope_filter,
        )
        if require_user:
            match_conditions = DataScopeService.and_filters(
                match_conditions,
                {"user": {"$nin": [None, ""]}},
            )
        return match_conditions

    @staticmethod
    def _build_subtask_match(
        tenant_id: Optional[PydanticObjectId],
        start_date: Optional[date],
        end_date: Optional[date],
        emails: Optional[list[str]],
        scope_filter: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        match_conditions: dict[str, Any] = {
            "status": {"$ne": PersonalStatisticsService.DELETE_STATUS},
            "user": {"$nin": [None, ""]},
        }
        if tenant_id:
            match_conditions["tenant_id"] = tenant_id
        if emails is not None:
            match_conditions["user"] = {"$in": emails}
        return DataScopeService.and_filters(
            match_conditions,
            PersonalStatisticsService._subtask_date_filter(start_date, end_date),
            scope_filter,
        )

    @staticmethod
    async def _resolve_emails(
        tenant_id: Optional[PydanticObjectId],
        email: Optional[str] = None,
        kw: Optional[str] = None,
        require_single: bool = False,
    ) -> Optional[list[str]]:
        normalized_email = (email or "").strip()
        if normalized_email:
            filter_dict: dict[str, Any] = {"email": normalized_email}
            if tenant_id:
                filter_dict["tenant_id"] = tenant_id
            matched_user = await User.find_one(filter_dict)
            if matched_user and matched_user.email:
                return [matched_user.email]
            if require_single:
                raise ValueError("采集员不存在或不属于当前组织")
            return []

        keyword = (kw or "").strip()
        if not keyword:
            if require_single:
                raise ValueError("请选择采集员")
            return None

        filter_dict: dict[str, Any] = {}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        pattern = re.escape(keyword)
        filter_dict["$or"] = [
            {"email": {"$regex": pattern, "$options": "i"}},
            {"nickname": {"$regex": pattern, "$options": "i"}},
            {"phone": {"$regex": pattern, "$options": "i"}},
        ]
        users = await User.find(filter_dict).to_list()
        emails = list(dict.fromkeys(user.email for user in users if user.email))

        if require_single and len(emails) != 1:
            raise ValueError("采集员匹配结果不唯一")
        return emails

    @staticmethod
    async def _get_user_info_map(
        tenant_id: Optional[PydanticObjectId],
        emails: list[str],
    ) -> dict[str, PersonalStatisticsUserInfo]:
        emails = list(dict.fromkeys(email for email in emails if email))
        if not emails:
            return {}
        filter_dict: dict[str, Any] = {"email": {"$in": emails}}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        users = await User.find(filter_dict).to_list()
        result = {
            user.email: PersonalStatisticsUserInfo(
                email=user.email,
                nickname=user.nickname,
                phone=user.phone,
            )
            for user in users
            if user.email
        }
        for email in emails:
            result.setdefault(
                email,
                PersonalStatisticsUserInfo(email=email, nickname=None, phone=None),
            )
        return result

    @staticmethod
    def _build_daily_detail(doc: dict[str, Any]) -> PersonalStatisticsDailyDetail:
        collected_count = int(doc.get("collected_count", 0) or 0)
        instant_pass_count = int(doc.get("instant_pass_count", 0) or 0)
        unevaluated_count = int(doc.get("unevaluated_count", 0) or 0)
        offline_pass_count = int(doc.get("offline_pass_count", 0) or 0)
        evaluated_count = max(collected_count - unevaluated_count, 0)
        effective_seconds = int(doc.get("effective_duration_seconds", 0) or 0)
        return PersonalStatisticsDailyDetail(
            statistic_date=doc["statistic_date"],
            effective_duration_seconds=effective_seconds,
            effective_duration_minutes=PersonalStatisticsService._duration_minutes(
                effective_seconds
            ),
            target_count=int(doc.get("target_count", 0) or 0),
            output_count=int(doc.get("output_count", 0) or 0),
            instant_pass_count=instant_pass_count,
            collected_count=collected_count,
            instant_pass_rate=PersonalStatisticsService._calc_rate(
                instant_pass_count, collected_count
            ),
            offline_pass_rate=PersonalStatisticsService._calc_rate(
                offline_pass_count, evaluated_count
            ),
        )

    async def get_personal_summary(
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        email: Optional[str] = None,
        kw: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        scope_filter: Optional[dict[str, Any]] = None,
        subtask_scope_filter: Optional[dict[str, Any]] = None,
    ) -> PersonalStatisticsSummaryInfo:
        PersonalStatisticsService._ensure_valid_date_range(start_date, end_date)
        return await PersonalStatisticsService._get_personal_summary(
            start_date=start_date,
            end_date=end_date,
            email=email,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            subtask_scope_filter=subtask_scope_filter,
            daily_details_limit=PersonalStatisticsService.SUMMARY_DAILY_DETAILS_LIMIT,
        )

    @staticmethod
    async def _get_personal_summary(
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        email: Optional[str] = None,
        kw: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        scope_filter: Optional[dict[str, Any]] = None,
        subtask_scope_filter: Optional[dict[str, Any]] = None,
        daily_details_limit: Optional[int] = None,
    ) -> PersonalStatisticsSummaryInfo:
        emails = await PersonalStatisticsService._resolve_emails(
            tenant_id=tenant_id,
            email=email,
            kw=kw,
            require_single=bool((email or "").strip() or (kw or "").strip()),
        )
        if emails == []:
            return PersonalStatisticsService._empty_summary(start_date, end_date)

        target_match_conditions = PersonalStatisticsService._build_subtask_match(
            tenant_id=tenant_id,
            start_date=start_date,
            end_date=end_date,
            emails=emails,
            scope_filter=subtask_scope_filter,
        )
        target_result = await SubTask.aggregate(
            [
                {"$match": target_match_conditions},
                {
                    "$addFields": {
                        "statistic_date": {
                            "$dateToString": {
                                "format": "%Y-%m-%d",
                                "date": "$start_date",
                                "timezone": PersonalStatisticsService.TIMEZONE,
                            }
                        }
                    }
                },
                {
                    "$facet": {
                        "summary_targets": [
                            {
                                "$group": {
                                    "_id": None,
                                    "total_target_count": {
                                        "$sum": {"$ifNull": ["$data_count", 0]}
                                    },
                                }
                            }
                        ],
                        "daily_targets": [
                            {
                                "$group": {
                                    "_id": "$statistic_date",
                                    "target_count": {
                                        "$sum": {"$ifNull": ["$data_count", 0]}
                                    },
                                }
                            },
                            {
                                "$project": {
                                    "_id": 0,
                                    "statistic_date": "$_id",
                                    "target_count": 1,
                                }
                            },
                            {"$sort": {"statistic_date": 1}},
                        ],
                        "selected_subtasks": [
                            {
                                "$project": {
                                    "_id": 1,
                                }
                            }
                        ],
                    }
                },
            ]
        ).to_list()
        target_doc = target_result[0] if target_result else {}
        summary_target_doc = (
            (target_doc.get("summary_targets") or [{}])[0]
            if target_doc.get("summary_targets")
            else {}
        )
        selected_subtask_ids = [
            item["_id"]
            for item in target_doc.get("selected_subtasks", [])
            if item.get("_id")
        ]

        match_conditions = PersonalStatisticsService._build_data_match(
            tenant_id=tenant_id,
            start_date=None,
            end_date=None,
            emails=emails,
            scope_filter=scope_filter,
        )
        match_conditions = DataScopeService.and_filters(
            match_conditions,
            {"sub_task_id": {"$in": selected_subtask_ids}},
        )
        pipeline = [
            {"$match": match_conditions},
            {
                "$group": {
                    "_id": "$sub_task_id",
                    "output_count": {"$sum": 1},
                    "instant_pass_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline0",
                                        PersonalStatisticsService.PASS_STATUS,
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "collected_count": {"$sum": 1},
                    "unevaluated_count": {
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
                    "offline_pass_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline1",
                                        PersonalStatisticsService.PASS_STATUS,
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "effective_duration_seconds": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline0",
                                        PersonalStatisticsService.PASS_STATUS,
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
                "$lookup": {
                    "from": "sub_task",
                    "localField": "_id",
                    "foreignField": "_id",
                    "as": "subtask_doc",
                }
            },
            {"$set": {"subtask_doc": {"$arrayElemAt": ["$subtask_doc", 0]}}},
            {
                "$addFields": {
                    "statistic_date": {
                        "$dateToString": {
                            "format": "%Y-%m-%d",
                            "date": "$subtask_doc.start_date",
                            "timezone": PersonalStatisticsService.TIMEZONE,
                        }
                    }
                }
            },
            {
                "$facet": {
                    "summary_counts": [
                        {
                            "$group": {
                                "_id": None,
                                "total_output_count": {"$sum": "$output_count"},
                                "total_instant_pass_count": {
                                    "$sum": "$instant_pass_count"
                                },
                                "total_collected_count": {"$sum": "$collected_count"},
                                "total_unevaluated_count": {
                                    "$sum": "$unevaluated_count"
                                },
                                "total_offline_pass_count": {
                                    "$sum": "$offline_pass_count"
                                },
                                "total_effective_duration_seconds": {
                                    "$sum": "$effective_duration_seconds"
                                },
                            }
                        }
                    ],
                    "daily_counts": [
                        {
                            "$group": {
                                "_id": "$statistic_date",
                                "output_count": {"$sum": "$output_count"},
                                "instant_pass_count": {
                                    "$sum": "$instant_pass_count"
                                },
                                "collected_count": {"$sum": "$collected_count"},
                                "unevaluated_count": {
                                    "$sum": "$unevaluated_count"
                                },
                                "offline_pass_count": {
                                    "$sum": "$offline_pass_count"
                                },
                                "effective_duration_seconds": {
                                    "$sum": "$effective_duration_seconds"
                                },
                            }
                        },
                        {
                            "$project": {
                                "_id": 0,
                                "statistic_date": "$_id",
                                "output_count": 1,
                                "instant_pass_count": 1,
                                "collected_count": 1,
                                "unevaluated_count": 1,
                                "offline_pass_count": 1,
                                "effective_duration_seconds": 1,
                            }
                        },
                        {"$sort": {"statistic_date": 1}},
                    ],
                }
            },
        ]
        result = await Data.aggregate(pipeline).to_list()
        doc = result[0] if result else {}
        summary_doc = (
            (doc.get("summary_counts") or [{}])[0]
            if doc.get("summary_counts")
            else {}
        )
        daily_doc_map = {
            item["statistic_date"]: item for item in doc.get("daily_counts", [])
        }
        for item in target_doc.get("daily_targets", []):
            statistic_date = item["statistic_date"]
            merged_doc = daily_doc_map.setdefault(
                statistic_date,
                {
                    "statistic_date": statistic_date,
                    "output_count": 0,
                    "instant_pass_count": 0,
                    "collected_count": 0,
                    "unevaluated_count": 0,
                    "offline_pass_count": 0,
                    "effective_duration_seconds": 0,
                },
            )
            merged_doc["target_count"] = int(item.get("target_count", 0) or 0)
        daily_docs = []
        for statistic_date in sorted(daily_doc_map):
            daily_doc = daily_doc_map[statistic_date]
            daily_doc.setdefault("target_count", 0)
            daily_docs.append(daily_doc)
        if daily_details_limit is not None:
            daily_docs = daily_docs[-daily_details_limit:]
        daily_details = [
            PersonalStatisticsService._build_daily_detail(item) for item in daily_docs
        ]

        total_collected_count = int(summary_doc.get("total_collected_count", 0) or 0)
        total_instant_pass_count = int(
            summary_doc.get("total_instant_pass_count", 0) or 0
        )
        total_unevaluated_count = int(
            summary_doc.get("total_unevaluated_count", 0) or 0
        )
        total_offline_pass_count = int(
            summary_doc.get("total_offline_pass_count", 0) or 0
        )
        total_effective_seconds = int(
            summary_doc.get("total_effective_duration_seconds", 0) or 0
        )
        total_target_count = int(
            summary_target_doc.get("total_target_count", 0) or 0
        )
        total_output_count = int(summary_doc.get("total_output_count", 0) or 0)
        total_evaluated_count = max(total_collected_count - total_unevaluated_count, 0)
        users = await PersonalStatisticsService._selected_user_infos(
            tenant_id, emails
        )
        return PersonalStatisticsSummaryInfo(
            start_date=start_date,
            end_date=end_date,
            users=users,
            total_effective_duration_seconds=total_effective_seconds,
            total_effective_duration_minutes=PersonalStatisticsService._duration_minutes(
                total_effective_seconds
            ),
            total_output_count=total_output_count,
            total_target_count=total_target_count,
            total_instant_pass_count=total_instant_pass_count,
            total_collected_count=total_collected_count,
            instant_pass_rate=PersonalStatisticsService._calc_rate(
                total_instant_pass_count, total_collected_count
            ),
            offline_pass_rate=PersonalStatisticsService._calc_rate(
                total_offline_pass_count, total_evaluated_count
            ),
            daily_details=daily_details,
        )

    @staticmethod
    async def _selected_user_infos(
        tenant_id: Optional[PydanticObjectId],
        emails: Optional[list[str]],
    ) -> list[PersonalStatisticsUserInfo]:
        if not emails:
            return []
        info_map = await PersonalStatisticsService._get_user_info_map(
            tenant_id, emails
        )
        return [info_map[email] for email in emails if email in info_map]

    @staticmethod
    async def _resolve_visible_user_emails(
        tenant_id: Optional[PydanticObjectId],
        scope_filter: Optional[dict[str, Any]],
        scope_context: Optional[ScopeContext],
    ) -> list[str]:
        if scope_context is not None:
            if scope_context.is_superuser:
                user_filter: dict[str, Any] = {}
                if tenant_id is not None:
                    user_filter["tenant_id"] = tenant_id
            elif tenant_id is not None and DataScopeService.is_tenant_only_scope_filter(
                scope_filter, tenant_id
            ):
                user_filter = {"tenant_id": tenant_id}
            else:
                emails: list[str] = []
                if scope_context.user_email:
                    emails.append(scope_context.user_email)
                emails.extend(scope_context.team_member_emails)
                if scope_context.supervised_task_ids or scope_context.project_task_ids:
                    task_ids = list(
                        dict.fromkeys(
                            [
                                *scope_context.supervised_task_ids,
                                *scope_context.project_task_ids,
                            ]
                        )
                    )
                    if task_ids:
                        subtask_emails = await SubTask.aggregate(
                            [
                                {
                                    "$match": {
                                        "status": {
                                            "$ne": PersonalStatisticsService.DELETE_STATUS
                                        },
                                        "task_id": {"$in": task_ids},
                                        "user": {"$nin": [None, ""]},
                                        **(
                                            {"tenant_id": tenant_id}
                                            if tenant_id is not None
                                            else {}
                                        ),
                                    }
                                },
                                {"$group": {"_id": "$user"}},
                                {"$sort": {"_id": 1}},
                            ]
                        ).to_list()
                        emails.extend(
                            item["_id"] for item in subtask_emails if item.get("_id")
                        )
                candidate_emails = list(dict.fromkeys(email for email in emails if email))
                if not candidate_emails:
                    return []
                user_filter = {
                    "email": {"$in": candidate_emails},
                    **(
                        {"tenant_id": tenant_id}
                        if tenant_id is not None
                        else {}
                    ),
                }
                users = await User.find(user_filter).to_list()
                return list(dict.fromkeys(user.email for user in users if user.email))

            users = await User.find(user_filter).to_list()
            return list(dict.fromkeys(user.email for user in users if user.email))

        data_match = PersonalStatisticsService._build_data_match(
            tenant_id=tenant_id,
            start_date=None,
            end_date=None,
            emails=None,
            scope_filter=scope_filter,
            require_user=True,
        )
        docs = await Data.aggregate(
            [
                {"$match": data_match},
                {"$group": {"_id": "$user"}},
                {"$sort": {"_id": 1}},
            ]
        ).to_list()
        return [doc["_id"] for doc in docs if doc.get("_id")]

    @staticmethod
    def _build_batch_report_item(
        doc: dict[str, Any],
        date_range: str,
        user_info: Optional[PersonalStatisticsUserInfo],
    ) -> PersonalStatisticsBatchReportItem:
        email = doc.get("_id") or ""
        collected_count = int(doc.get("total_collected_count", 0) or 0)
        instant_pass_count = int(doc.get("total_instant_pass_count", 0) or 0)
        unevaluated_count = int(doc.get("total_unevaluated_count", 0) or 0)
        offline_pass_count = int(doc.get("total_offline_pass_count", 0) or 0)
        evaluated_count = max(collected_count - unevaluated_count, 0)
        effective_seconds = int(doc.get("total_effective_duration_seconds", 0) or 0)
        return PersonalStatisticsBatchReportItem(
            email=email,
            user_name=user_info.nickname if user_info else None,
            date_range=date_range,
            total_effective_duration_seconds=effective_seconds,
            total_effective_duration_minutes=PersonalStatisticsService._duration_minutes(
                effective_seconds
            ),
            total_output_count=int(doc.get("total_output_count", 0) or 0),
            total_instant_pass_count=instant_pass_count,
            total_collected_count=collected_count,
            instant_pass_rate=PersonalStatisticsService._calc_rate(
                instant_pass_count, collected_count
            ),
            offline_pass_rate=PersonalStatisticsService._calc_rate(
                offline_pass_count, evaluated_count
            ),
        )

    @staticmethod
    def _empty_summary(
        start_date: Optional[date],
        end_date: Optional[date],
    ) -> PersonalStatisticsSummaryInfo:
        return PersonalStatisticsSummaryInfo(
            start_date=start_date,
            end_date=end_date,
            users=[],
            total_effective_duration_seconds=0,
            total_effective_duration_minutes=0,
            total_output_count=0,
            total_target_count=0,
            total_instant_pass_count=0,
            total_collected_count=0,
            instant_pass_rate=0,
            offline_pass_rate=0,
            daily_details=[],
        )

    @staticmethod
    def _slot_bounds(slot_index: int) -> tuple[int, int, str, str, str]:
        start_minute = (
            PersonalStatisticsService.SLOT_START_HOUR * 60
            + slot_index * PersonalStatisticsService.SLOT_MINUTES
        )
        end_minute = start_minute + PersonalStatisticsService.SLOT_MINUTES
        slot_start = f"{start_minute // 60:02d}:{start_minute % 60:02d}"
        slot_end = f"{end_minute // 60:02d}:{end_minute % 60:02d}"
        return start_minute, end_minute, slot_start, slot_end, f"{slot_start}-{slot_end}"

    @staticmethod
    def _is_lunch_slot(start_minute: int, end_minute: int) -> bool:
        return (
            start_minute >= PersonalStatisticsService.LUNCH_START_MINUTE
            and end_minute <= PersonalStatisticsService.LUNCH_END_MINUTE
        )

    @staticmethod
    def _peak_from_point(
        point: PersonalStatisticsDistributionPoint,
    ) -> PersonalStatisticsPeakInfo:
        return PersonalStatisticsPeakInfo(
            output_count=point.output_count,
            slot_start=point.slot_start,
            slot_end=point.slot_end,
            label=point.label,
        )

    @staticmethod
    async def get_distribution(
        target_date: Optional[date] = None,
        email: Optional[str] = None,
        kw: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> PersonalStatisticsDistributionInfo:
        statistic_date = target_date or today_local_date(PersonalStatisticsService.TIMEZONE)
        emails = await PersonalStatisticsService._resolve_emails(
            tenant_id=tenant_id,
            email=email,
            kw=kw,
            require_single=bool((email or "").strip() or (kw or "").strip()),
        )
        users = await PersonalStatisticsService._selected_user_infos(
            tenant_id, emails
        )
        if emails == []:
            return PersonalStatisticsService._empty_distribution(
                statistic_date=statistic_date,
                is_personal=bool(email or kw),
                users=users,
            )

        match_conditions: dict[str, Any] = {
            "status": {"$ne": PersonalStatisticsService.DELETE_STATUS},
        }
        if tenant_id:
            match_conditions["tenant_id"] = tenant_id
        if emails is not None:
            match_conditions["user"] = {"$in": emails}
        match_conditions = DataScopeService.and_filters(
            match_conditions,
            PersonalStatisticsService._distribution_task_usage_filter(),
            PersonalStatisticsService._distribution_time_filter(statistic_date),
            scope_filter,
        )
        pipeline = [
            {"$match": match_conditions},
            {"$addFields": {"statistic_time": {"$ifNull": ["$collect_at", "$created_at"]}}},
            {
                "$addFields": {
                    "local_parts": {
                        "$dateToParts": {
                            "date": "$statistic_time",
                            "timezone": PersonalStatisticsService.TIMEZONE,
                        }
                    }
                }
            },
            {
                "$addFields": {
                    "slot_index": {
                        "$add": [
                            {
                                "$multiply": [
                                    {
                                        "$subtract": [
                                            "$local_parts.hour",
                                            PersonalStatisticsService.SLOT_START_HOUR,
                                        ]
                                    },
                                    2,
                                ]
                            },
                            {"$cond": [{"$gte": ["$local_parts.minute", 30]}, 1, 0]},
                        ]
                    }
                }
            },
            {
                "$match": {
                    "slot_index": {
                        "$gte": 0,
                        "$lt": (
                            PersonalStatisticsService.SLOT_END_HOUR
                            - PersonalStatisticsService.SLOT_START_HOUR
                        )
                        * 2,
                    }
                }
            },
            {
                "$group": {
                    "_id": "$slot_index",
                    "output_count": {"$sum": 1},
                    "instant_pass_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline0",
                                        PersonalStatisticsService.PASS_STATUS,
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "effective_duration_seconds": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline0",
                                        PersonalStatisticsService.PASS_STATUS,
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
        docs = await Data.aggregate(pipeline).to_list()
        by_slot = {int(doc["_id"]): doc for doc in docs}
        points = []
        slot_count = (
            PersonalStatisticsService.SLOT_END_HOUR
            - PersonalStatisticsService.SLOT_START_HOUR
        ) * 2
        for slot_index in range(slot_count):
            start_minute, end_minute, slot_start, slot_end, label = (
                PersonalStatisticsService._slot_bounds(slot_index)
            )
            is_lunch_break = PersonalStatisticsService._is_lunch_slot(
                start_minute, end_minute
            )
            doc = by_slot.get(slot_index, {})
            points.append(
                PersonalStatisticsDistributionPoint(
                    slot_start=slot_start,
                    slot_end=slot_end,
                    label=label,
                    output_count=0
                    if is_lunch_break
                    else int(doc.get("output_count", 0) or 0),
                    instant_pass_count=0
                    if is_lunch_break
                    else int(doc.get("instant_pass_count", 0) or 0),
                    effective_duration_seconds=0
                    if is_lunch_break
                    else int(doc.get("effective_duration_seconds", 0) or 0),
                    is_lunch_break=is_lunch_break,
                )
            )
        return PersonalStatisticsService._build_distribution(
            statistic_date=statistic_date,
            is_personal=bool(email or kw),
            users=users,
            points=points,
            average_target_count=await PersonalStatisticsService._distribution_average_target_count(
                statistic_date=statistic_date,
                tenant_id=tenant_id,
                emails=emails,
                scope_filter=scope_filter,
            ) if emails is not None else None,
        )

    @staticmethod
    def _empty_distribution(
        statistic_date: date,
        is_personal: bool,
        users: list[PersonalStatisticsUserInfo],
    ) -> PersonalStatisticsDistributionInfo:
        points = []
        slot_count = (
            PersonalStatisticsService.SLOT_END_HOUR
            - PersonalStatisticsService.SLOT_START_HOUR
        ) * 2
        for slot_index in range(slot_count):
            start_minute, end_minute, slot_start, slot_end, label = (
                PersonalStatisticsService._slot_bounds(slot_index)
            )
            points.append(
                PersonalStatisticsDistributionPoint(
                    slot_start=slot_start,
                    slot_end=slot_end,
                    label=label,
                    output_count=0,
                    instant_pass_count=0,
                    effective_duration_seconds=0,
                    is_lunch_break=PersonalStatisticsService._is_lunch_slot(
                        start_minute, end_minute
                    ),
                )
            )
        return PersonalStatisticsService._build_distribution(
            statistic_date=statistic_date,
            is_personal=is_personal,
            users=users,
            points=points,
            average_target_count=None,
        )

    @staticmethod
    async def _distribution_average_target_count(
        statistic_date: date,
        tenant_id: Optional[PydanticObjectId],
        emails: Optional[list[str]],
        scope_filter: Optional[dict[str, Any]],
    ) -> Optional[float]:
        if not emails:
            return None
        match_conditions = PersonalStatisticsService._build_data_match(
            tenant_id=tenant_id,
            start_date=statistic_date,
            end_date=statistic_date,
            emails=emails,
            scope_filter=scope_filter,
        )
        docs = await Data.aggregate(
            [
                {"$match": match_conditions},
                {"$group": {"_id": "$sub_task_id"}},
                {
                    "$lookup": {
                        "from": "sub_task",
                        "localField": "_id",
                        "foreignField": "_id",
                        "as": "subtask_doc",
                    }
                },
                {"$set": {"subtask_doc": {"$arrayElemAt": ["$subtask_doc", 0]}}},
                {
                    "$group": {
                        "_id": None,
                        "total_target_count": {
                            "$sum": {"$ifNull": ["$subtask_doc.data_count", 0]}
                        },
                    }
                },
            ]
        ).to_list()
        total_target_count = int((docs[0] if docs else {}).get("total_target_count", 0) or 0)
        return PersonalStatisticsService._round_value(total_target_count)

    @staticmethod
    def _build_distribution(
        statistic_date: date,
        is_personal: bool,
        users: list[PersonalStatisticsUserInfo],
        points: list[PersonalStatisticsDistributionPoint],
        average_target_count: Optional[float],
    ) -> PersonalStatisticsDistributionInfo:
        candidates = [point for point in points if not point.is_lunch_break]
        peak_point = max(candidates, key=lambda point: point.output_count)
        valley_point = min(candidates, key=lambda point: point.output_count)
        total_output_count = sum(point.output_count for point in candidates)
        total_effective_duration_seconds = sum(
            point.effective_duration_seconds for point in candidates
        )
        effective_hours = total_effective_duration_seconds / 3600
        hourly_average_output = (
            total_output_count / effective_hours if effective_hours > 0 else 0.0
        )
        suggested_daily_target = round(
            hourly_average_output * PersonalStatisticsService.WORKDAY_HOURS
        )
        if is_personal:
            normalized_hourly_average_output = PersonalStatisticsService._round_value(
                hourly_average_output
            )
            normalized_suggested_daily_target = int(suggested_daily_target)
            normalized_average_target_count = (
                PersonalStatisticsService._round_value(average_target_count)
                if average_target_count is not None
                else 0.0
            )
            target_deviation_rate = (
                PersonalStatisticsService._round_rate(
                    (normalized_suggested_daily_target - normalized_average_target_count)
                    / normalized_average_target_count
                )
                if normalized_average_target_count > 0
                else 0.0
            )
        else:
            normalized_hourly_average_output = None
            normalized_suggested_daily_target = None
            normalized_average_target_count = None
            target_deviation_rate = None
        return PersonalStatisticsDistributionInfo(
            statistic_date=statistic_date,
            mode="personal" if is_personal else "all",
            users=users,
            hourly_average_output=normalized_hourly_average_output,
            peak=PersonalStatisticsService._peak_from_point(peak_point),
            valley=PersonalStatisticsService._peak_from_point(valley_point),
            total_output_count=total_output_count,
            total_effective_duration_seconds=total_effective_duration_seconds,
            suggested_daily_target=normalized_suggested_daily_target,
            average_target_count=normalized_average_target_count,
            target_deviation_rate=target_deviation_rate,
            points=points,
        )

    @staticmethod
    async def export_personal_detail_rows(
        start_date: Optional[date],
        end_date: Optional[date],
        email: Optional[str],
        kw: Optional[str],
        tenant_id: Optional[PydanticObjectId],
        scope_filter: Optional[dict[str, Any]],
        subtask_scope_filter: Optional[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        PersonalStatisticsService._ensure_valid_date_range(start_date, end_date)
        emails = await PersonalStatisticsService._resolve_emails(
            tenant_id=tenant_id,
            email=email,
            kw=kw,
            require_single=True,
        )
        summary = await PersonalStatisticsService._get_personal_summary(
            start_date=start_date,
            end_date=end_date,
            email=emails[0],
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            subtask_scope_filter=subtask_scope_filter,
            daily_details_limit=None,
        )
        return [
            {
                "日期": item.statistic_date.isoformat(),
                "有效时长(分)": item.effective_duration_minutes,
                "目标数": item.target_count,
                "日产出量": item.output_count,
                "通过数(即时)": item.instant_pass_count,
                "已采集": item.collected_count,
                "即时评估合格率": PersonalStatisticsService._format_rate(
                    item.instant_pass_rate
                ),
                "离线评估合格率": PersonalStatisticsService._format_rate(
                    item.offline_pass_rate
                ),
            }
            for item in summary.daily_details
        ]

    @staticmethod
    async def get_batch_report(
        start_date: Optional[date],
        end_date: Optional[date],
        email: Optional[str],
        kw: Optional[str],
        tenant_id: Optional[PydanticObjectId],
        scope_filter: Optional[dict[str, Any]],
        scope_context: Optional[ScopeContext] = None,
    ) -> list[PersonalStatisticsBatchReportItem]:
        PersonalStatisticsService._ensure_valid_date_range(start_date, end_date)
        return await PersonalStatisticsService._get_batch_report(
            start_date=start_date,
            end_date=end_date,
            email=email,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            scope_context=scope_context,
        )

    @staticmethod
    async def _get_batch_report(
        start_date: Optional[date],
        end_date: Optional[date],
        email: Optional[str],
        kw: Optional[str],
        tenant_id: Optional[PydanticObjectId],
        scope_filter: Optional[dict[str, Any]],
        scope_context: Optional[ScopeContext] = None,
    ) -> list[PersonalStatisticsBatchReportItem]:
        emails = await PersonalStatisticsService._resolve_emails(
            tenant_id=tenant_id,
            email=email,
            kw=kw,
            require_single=bool((email or "").strip() or (kw or "").strip()),
        )
        if emails == []:
            return []
        match_conditions = PersonalStatisticsService._build_data_match(
            tenant_id=tenant_id,
            start_date=start_date,
            end_date=end_date,
            emails=emails,
            scope_filter=scope_filter,
            require_user=True,
        )
        pipeline = [
            {"$match": match_conditions},
            {
                "$group": {
                    "_id": "$user",
                    "total_effective_duration_seconds": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline0",
                                        PersonalStatisticsService.PASS_STATUS,
                                    ]
                                },
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                    "total_output_count": {"$sum": 1},
                    "total_instant_pass_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline0",
                                        PersonalStatisticsService.PASS_STATUS,
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "total_collected_count": {"$sum": 1},
                    "total_unevaluated_count": {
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
                    "total_offline_pass_count": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$eq": [
                                        "$baseline1",
                                        PersonalStatisticsService.PASS_STATUS,
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                }
            },
            {"$sort": {"_id": 1}},
        ]
        docs = await Data.aggregate(pipeline).to_list()
        doc_map = {doc["_id"]: doc for doc in docs if doc.get("_id")}

        if emails is None:
            visible_emails = await PersonalStatisticsService._resolve_visible_user_emails(
                tenant_id=tenant_id,
                scope_filter=scope_filter,
                scope_context=scope_context,
            )
        else:
            visible_emails = emails

        ordered_emails = list(
            dict.fromkeys(
                [*visible_emails, *[doc["_id"] for doc in docs if doc.get("_id")]]
            )
        )
        if not ordered_emails:
            return []

        user_info_map = await PersonalStatisticsService._get_user_info_map(
            tenant_id, ordered_emails
        )
        date_range = PersonalStatisticsService._date_range_label(start_date, end_date)
        items = []
        for selected_email in ordered_emails:
            doc = doc_map.get(
                selected_email,
                {
                    "_id": selected_email,
                    "total_effective_duration_seconds": 0,
                    "total_output_count": 0,
                    "total_instant_pass_count": 0,
                    "total_collected_count": 0,
                    "total_unevaluated_count": 0,
                    "total_offline_pass_count": 0,
                },
            )
            items.append(
                PersonalStatisticsService._build_batch_report_item(
                    doc=doc,
                    date_range=date_range,
                    user_info=user_info_map.get(selected_email),
                )
            )
        return items

    @staticmethod
    async def export_batch_report_rows(
        start_date: Optional[date],
        end_date: Optional[date],
        tenant_id: Optional[PydanticObjectId],
        scope_filter: Optional[dict[str, Any]],
        scope_context: Optional[ScopeContext] = None,
    ) -> list[dict[str, Any]]:
        PersonalStatisticsService._ensure_valid_date_range(start_date, end_date)
        items = await PersonalStatisticsService._get_batch_report(
            start_date=start_date,
            end_date=end_date,
            email=None,
            kw=None,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            scope_context=scope_context,
        )
        return [
            {
                "采集员": item.user_name or item.email,
                "日期区间": item.date_range,
                "总有效时长(分)": item.total_effective_duration_minutes,
                "总产出量": item.total_output_count,
                "总通过数(即时)": item.total_instant_pass_count,
                "总已采集": item.total_collected_count,
                "即时评估合格率": PersonalStatisticsService._format_rate(
                    item.instant_pass_rate
                ),
                "离线评估合格率": PersonalStatisticsService._format_rate(
                    item.offline_pass_rate
                ),
            }
            for item in items
        ]

    @staticmethod
    def _format_rate(value: float) -> str:
        return f"{value * 100:.2f}%"
