from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class PersonalStatisticsUserInfo(BaseModel):
    email: str = Field(..., description="采集员邮箱")
    nickname: Optional[str] = Field(None, description="采集员姓名")
    phone: Optional[str] = Field(None, description="手机号")


class PersonalStatisticsPeakInfo(BaseModel):
    output_count: int = Field(..., description="产出量")
    slot_start: str = Field(..., description="时间段开始")
    slot_end: str = Field(..., description="时间段结束")
    label: str = Field(..., description="时间段标签")


class PersonalStatisticsDailyDetail(BaseModel):
    statistic_date: date = Field(..., description="日期")
    effective_duration_seconds: int = Field(..., description="有效时长(秒)")
    effective_duration_minutes: float = Field(..., description="有效时长(分)")
    target_count: int = Field(..., description="目标数")
    output_count: int = Field(..., description="日产出量")
    instant_pass_count: int = Field(..., description="通过数(即时)")
    collected_count: int = Field(..., description="已采集")
    instant_pass_rate: float = Field(..., description="即时评估合格率(0-1)")
    offline_pass_rate: float = Field(..., description="离线评估合格率(0-1)")


class PersonalStatisticsSummaryInfo(BaseModel):
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    users: list[PersonalStatisticsUserInfo] = Field(default_factory=list, description="命中的采集员")
    total_effective_duration_seconds: int = Field(..., description="总有效采集时长(秒)")
    total_effective_duration_minutes: float = Field(..., description="总有效采集时长(分)")
    total_output_count: int = Field(..., description="总产出量")
    total_target_count: int = Field(..., description="总目标数")
    total_instant_pass_count: int = Field(..., description="总通过数(即时)")
    total_collected_count: int = Field(..., description="总已采集")
    instant_pass_rate: float = Field(..., description="即时评估合格率(0-1)")
    offline_pass_rate: float = Field(..., description="离线评估合格率(0-1)")
    daily_details: list[PersonalStatisticsDailyDetail] = Field(default_factory=list, description="每日工作明细")


class PersonalStatisticsDistributionPoint(BaseModel):
    slot_start: str = Field(..., description="时间段开始")
    slot_end: str = Field(..., description="时间段结束")
    label: str = Field(..., description="时间段标签")
    output_count: int = Field(..., description="产出量")
    instant_pass_count: int = Field(..., description="即时通过数")
    effective_duration_seconds: int = Field(..., description="有效时长(秒)")
    is_lunch_break: bool = Field(..., description="是否午休时间段")


class PersonalStatisticsDistributionInfo(BaseModel):
    statistic_date: date = Field(..., description="统计日期")
    mode: str = Field(..., description="personal/all")
    users: list[PersonalStatisticsUserInfo] = Field(default_factory=list, description="命中的采集员")
    hourly_average_output: Optional[float] = Field(None, description="每小时平均产出")
    peak: Optional[PersonalStatisticsPeakInfo] = Field(None, description="峰值分布")
    valley: Optional[PersonalStatisticsPeakInfo] = Field(None, description="底值分布")
    total_output_count: int = Field(..., description="总产出量")
    total_effective_duration_seconds: int = Field(..., description="总有效时长(秒)")
    suggested_daily_target: Optional[int] = Field(None, description="建议重新定量")
    average_target_count: Optional[float] = Field(None, description="当前日目标")
    target_deviation_rate: Optional[float] = Field(None, description="建议定量与当前目标偏差率(0-1)")
    points: list[PersonalStatisticsDistributionPoint] = Field(..., description="半小时提交时间分布")


class PersonalStatisticsBatchReportItem(BaseModel):
    email: str = Field(..., description="采集员邮箱")
    user_name: Optional[str] = Field(None, description="采集员姓名")
    date_range: str = Field(..., description="日期区间")
    total_effective_duration_seconds: int = Field(..., description="总有效时长(秒)")
    total_effective_duration_minutes: float = Field(..., description="总有效时长(分)")
    total_output_count: int = Field(..., description="总产出量")
    total_instant_pass_count: int = Field(..., description="总通过数(即时)")
    total_collected_count: int = Field(..., description="总已采集")
    instant_pass_rate: float = Field(..., description="即时评估合格率(0-1)")
    offline_pass_rate: float = Field(..., description="离线评估合格率(0-1)")
