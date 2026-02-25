from datetime import date
from pydantic import BaseModel, Field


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


class DailyStatisticsInfo(StatisticsInfo):
    statistic_date: date = Field(..., description="日期")


class TaskProgressInfo(BaseModel):
    total: int = Field(..., description="总任务数", example=100)
    completed: int = Field(..., description="已完成任务数", example=10)
