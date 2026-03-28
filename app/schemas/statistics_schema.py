from datetime import date, datetime
from pydantic import BaseModel, Field
from typing import Optional


class StatisticsInfo(BaseModel):
    total_data_count: int = Field(..., description="已采集的数据条数", example=1000)
    total_passed_data_count: int = Field(
        ..., description="已评估通过的数据条数", example=1000
    )
    total_data_duration: int = Field(
        ..., description="已采集的数据总时长(秒)", example=1000
    )
    total_passed_data_duration: int = Field(
        ..., description="已评估通过的数据总时长(秒)", example=1000
    )


class StatisticsOverviewInfo(BaseModel):
    total_data_count: int = Field(..., description="总数据量", example=1000)
    total_instant_passed_data_count: int = Field(
        ..., description="即时评估通过总量", example=800
    )
    instant_pass_rate: float = Field(
        ..., description="即时评估通过率(0-1)", example=0.8
    )
    total_offline_passed_data_count: int = Field(
        ..., description="离线评估通过总量", example=750
    )
    offline_pass_rate: float = Field(
        ..., description="离线评估通过率(0-1)", example=0.75
    )
    total_evaluate_passed_data_count: int = Field(
        ..., description="最终评估通过总量", example=700
    )
    evaluate_pass_rate: float = Field(
        ..., description="最终评估通过率(0-1)", example=0.7
    )
    total_data_duration: int = Field(..., description="总时长(秒)", example=1000)
    total_instant_passed_data_duration: int = Field(
        ..., description="即时评估通过总时长(秒)", example=800
    )
    total_offline_passed_data_duration: int = Field(
        ..., description="离线评估通过总时长(秒)", example=750
    )
    total_evaluate_passed_data_duration: int = Field(
        ..., description="最终评估通过总时长(秒)", example=700
    )


class DailyStatisticsInfo(StatisticsInfo):
    statistic_date: date = Field(..., description="日期")


class TaskProgressInfo(BaseModel):
    total_target: int = Field(..., description="任务总目标条数", example=10000)
    total_passed: int = Field(..., description="任务已合格条数", example=8000)
    pass_rate: float = Field(..., description="任务合格率(0-1)", example=0.8)


class DateProgressInfo(BaseModel):
    statistic_date: Optional[date] = Field(None, description="指定日期")
    start_date: Optional[date] = Field(None, description="起始日期")
    end_date: Optional[date] = Field(None, description="截止日期")
    task: TaskProgressInfo


class TodayAvgDurationInfo(BaseModel):
    statistic_date: date = Field(..., description="日期")
    total_duration: int = Field(..., description="总采集时长(秒)", example=3600)
    user_count: int = Field(..., description="采集人数", example=12)
    avg_duration: float = Field(..., description="人均采集时长(秒)", example=300.5)


class PassRateInfo(BaseModel):
    total_count: int = Field(..., description="总数据条数", example=1000)
    passed_count: int = Field(..., description="合格数据条数", example=800)
    pass_rate: float = Field(..., description="合格率(0-1)", example=0.8)


class PassRateSummaryInfo(BaseModel):
    total: PassRateInfo
    today: PassRateInfo


class ProjectDataCountInfo(BaseModel):
    project_id: str = Field(..., description="项目ID")
    project_name: Optional[str] = Field(None, description="项目名称")
    total_count: int = Field(..., description="采集总数", example=1000)


class TaskUploadSummaryInfo(BaseModel):
    out_task_id: str = Field(..., description="任务外部ID")
    total_data_count: int = Field(..., description="任务当前总数据量", example=1000)
    total_upload_size_bytes: int = Field(
        ..., description="所有数据上传总大小(字节)", example=104857600
    )
    upload_started_at: Optional[datetime] = Field(None, description="最早开始上传时间")
    upload_finished_at: Optional[datetime] = Field(None, description="最晚完成上传时间")
    total_upload_duration_seconds: float = Field(
        ..., description="所有数据上传耗时累计(秒)", example=1234.5
    )
    upload_window_duration_seconds: float = Field(
        ..., description="上传窗口耗时(秒)", example=1567.8
    )
