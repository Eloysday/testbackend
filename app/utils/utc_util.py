from datetime import date, datetime, time, timedelta, timezone
from typing import Tuple
import pytz


def today_local_date(timezone_name: str = "Asia/Shanghai") -> date:
    """
    获取业务时区下的"今天"日期对象。
    """
    tz = pytz.timezone(timezone_name)
    return datetime.now(tz).date()


def today_utc_range(timezone_name: str = "Asia/Shanghai") -> Tuple[datetime, datetime]:
    """
    获取"今天"的UTC时间范围（用于查询今日数据）

    Args:
        timezone_name: 业务时区，默认'Asia/Shanghai'（北京时间）
                      可选：'Asia/Shanghai', 'America/New_York', 'UTC'等

    Returns:
        Tuple[datetime, datetime]: (utc_start, utc_end)
        - utc_start: 今天00:00:00对应的UTC时间
        - utc_end: 明天00:00:00对应的UTC时间（不包含，半开区间）

    Example:
        >>> start, end = get_today_utc_range()
        >>> print(f"今天UTC范围: {start} ~ {end}")
        今天UTC范围: 2026-03-12 16:00:00+00:00 ~ 2026-03-13 16:00:00+00:00
    """
    # 获取业务时区对象
    tz = pytz.timezone(timezone_name)

    # 获取业务时区的"今天"（关键：用datetime.now(tz)获取业务时区当前时间）
    today = datetime.now(tz).date()

    # 构造今天00:00:00（使用localize避免历史时区偏移问题）
    naive_start = datetime.combine(today, time(0, 0))
    local_start = tz.localize(naive_start)

    # 转换为UTC
    utc_start = local_start.astimezone(timezone.utc)
    utc_end = utc_start + timedelta(days=1)
    return utc_start, utc_end


def date_to_utc_range(
    target_date: date, timezone_name: str = "Asia/Shanghai"
) -> Tuple[datetime, datetime]:
    """
    将业务日期转换为 UTC 时间范围（用于数据库查询）

    Args:
        target_date: 业务日期（如北京时间 2026-03-09）
        timezone_name: 业务时区，默认 'Asia/Shanghai'（北京时间）
                      其他示例：'America/New_York', 'Europe/London'

    Returns:
        Tuple[datetime, datetime]: (utc_start, utc_end)
        - utc_start: 业务日期 00:00:00 对应的 UTC 时间
        - utc_end: 业务日期次日 00:00:00 对应的 UTC 时间（不包含）

    Example:
        >>> date_to_utc_range(date(2026, 3, 9))
        (datetime(2026, 3, 8, 16, 0, tzinfo=timezone.utc),
         datetime(2026, 3, 9, 16, 0, tzinfo=timezone.utc))
    """
    # 获取业务时区对象
    tz = pytz.timezone(timezone_name)

    # 构造业务日期的开始时间（00:00:00）
    # 使用 localize 避免历史时区偏移问题（如北京的 +8:06）
    naive_start = datetime.combine(target_date, time(0, 0))
    local_start = tz.localize(naive_start)

    # 业务日期的结束时间（次日 00:00:00）
    local_end = local_start + timedelta(days=1)

    # 转换为 UTC
    utc_start = local_start.astimezone(timezone.utc)
    utc_end = local_end.astimezone(timezone.utc)

    return utc_start, utc_end


def date_to_utc_start(
    target_date: date, timezone_name: str = "Asia/Shanghai"
) -> datetime:
    """
    业务日期 00:00:00 转 UTC（用于 $gte）
    """
    tz = pytz.timezone(timezone_name)
    local_dt = tz.localize(datetime.combine(target_date, time(0, 0)))
    return local_dt.astimezone(timezone.utc)


def date_to_utc_end(
    target_date: date, timezone_name: str = "Asia/Shanghai"
) -> datetime:
    """
    业务日期次日 00:00:00 转 UTC（用于 $lt，不包含）
    """
    tz = pytz.timezone(timezone_name)
    local_dt = tz.localize(datetime.combine(target_date, time(0, 0)))
    next_day = local_dt + timedelta(days=1)
    return next_day.astimezone(timezone.utc)


def parse_datetime_to_utc(
    value: str, timezone_name: str = "Asia/Shanghai"
) -> datetime | None:
    """
    解析日期/时间字符串并转换为UTC。
    支持 ISO 格式 或 YYYY-MM-DD。
    """
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except Exception:
        try:
            d = datetime.strptime(value, "%Y-%m-%d").date()
            dt = datetime.combine(d, time(0, 0))
        except Exception:
            return None
    if dt.tzinfo is None:
        tz = pytz.timezone(timezone_name)
        dt = tz.localize(dt)
    return dt.astimezone(timezone.utc)
