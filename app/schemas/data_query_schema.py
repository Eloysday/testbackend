from datetime import datetime
from typing import List, Optional, Dict
from pydantic import BaseModel, Field


class UrdfEvaluationQuery(BaseModel):
    urdf_type_query: List[str] = Field(
        ..., description="URDF类型列表", example=["acone", "realman"]
    )
    passed: bool = Field(..., description="是否通过", example=True)


class DataQueryRequest(BaseModel):
    task_id_query: List[str] = Field(
        ...,
        description="任务ID列表(OR关系)",
        example=["20260303O043", "20260313O056Aa"],
    )
    time_range_query: Optional[List[str]] = Field(
        None, description="时间范围[开始,结束]，ISO或YYYY-MM-DD", example="2026-03-01"
    )
    urdf_evaluation: Optional[List[UrdfEvaluationQuery]] = Field(
        None, description="URDF筛选条件(OR关系)", example="2026-03-10"
    )
    arm_type_query: Optional[List[str]] = Field(
        None, description="臂类型筛选(single/dual)", example=["dual"]
    )
    scene_type_query: Optional[List[str]] = Field(
        None, description="场景筛选", example=["W"]
    )
    task_type_query: Optional[List[str]] = Field(
        None, description="任务类型筛选(PRO/GO)", example=["PRO"]
    )
    evaluate_status_query: Optional[List[str]] = Field(
        None, description="评估结果筛选(PASS/FAIL/UNKNOW)", example=["PASS"]
    )


class Metadata(BaseModel):
    generated_at: datetime
    query_params: dict
    api_version: Optional[str] = None


class Summary(BaseModel):
    total_records: int
    evaluate_distribution: Dict[str, int]
    urdf_distribution: Dict[str, int]
    arm_distribution: Optional[Dict[str, int]] = None
    time_range: Optional[List[str]] = None


class QualityInfo(BaseModel):
    evaluate_status: Optional[str] = None
    baseline1: Optional[str] = None
    baseline1_bad_reason: Optional[str] = None
    urdf_acone: Optional[str] = None
    urdf_realman: Optional[str] = None
    urdf_galaxea: Optional[str] = None
    urdf_franka: Optional[str] = None
    baseline0: Optional[str] = None
    merged_status: Optional[str] = None
    left_fusion: Optional[float] = None
    right_fusion: Optional[float] = None


class DataItem(BaseModel):
    data_id: str
    session_path: str
    created_at: datetime
    out_task_id: Optional[str] = None
    task_id: Optional[str] = None
    project_id: Optional[str] = None
    scene_type: Optional[str] = None
    task_type: Optional[str] = None
    user: Optional[str] = None
    data_type: Optional[str] = None
    workstation: Optional[str] = None
    computer_sn: Optional[str] = None
    bg: Optional[str] = None
    duration: Optional[int] = None
    upload_tos: Optional[bool] = None
    arm_type: Optional[str] = None
    quality_info: QualityInfo


class DataQueryResponse(BaseModel):
    metadata: Metadata
    summary: Summary
    data_items: List[DataItem]
