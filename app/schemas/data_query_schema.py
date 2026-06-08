from datetime import datetime
from typing import ClassVar, Dict, List, Optional, Union
from pydantic import AliasChoices, BaseModel, Field, field_validator


class UrdfEvaluationQuery(BaseModel):
    ALLOWED_URDF_TYPES: ClassVar[set[str]] = {
        "acone",
        "realman",
        "galaxea",
        "franka",
        "x5a_parallel",
        "xarm6",
    }

    urdf_type_query: List[str] = Field(
        ...,
        description="URDF类型列表，可选：acone、realman、galaxea、franka、x5a_parallel、xarm6",
        example=["acone", "xarm6"],
    )
    passed: bool = Field(
        ...,
        description="是否通过。true=对应URDF字段必须为PASS，false=对应URDF字段非PASS",
        example=True,
    )

    @field_validator("urdf_type_query")
    @classmethod
    def validate_urdf_type_query(cls, value: List[str]) -> List[str]:
        invalid = [item for item in value if item not in cls.ALLOWED_URDF_TYPES]
        if invalid:
            allowed = ", ".join(sorted(cls.ALLOWED_URDF_TYPES))
            raise ValueError(
                f"urdf_type_query 存在不支持的值: {invalid}，可选值仅支持: {allowed}"
            )
        return value


class DataQueryRequest(BaseModel):
    ALLOWED_ARM_TYPES: ClassVar[set[str]] = {"single", "dual"}
    ALLOWED_GRIPPER_TYPES: ClassVar[set[str]] = {
        "Portable",
        "FullFunction",
        "PortableTranslation",
        "FullFunctionTranslation",
        "OnlyEgo",
        "TOUCH",
        "MOS",
    }
    ALLOWED_DATA_SOURCES: ClassVar[set[str]] = {"data_factory", "in_the_wild"}
    ALLOWED_TASK_USAGE_TYPES: ClassVar[set[str]] = {"PROD", "TEST"}
    ALLOWED_EVALUATE_STATUSES: ClassVar[set[str]] = {"PASS", "FAIL", "UNKNOW"}

    keyword_query: Optional[Union[str, List[str]]] = Field(
        None,
        description="关键字或关键字列表，模糊匹配 task.name/task.en_name/data.task_prompt/data.description（仅task_id_query为空时生效；列表内为OR关系）",
        example=["Put_the_items", "pick"],
    )
    task_id_query: Optional[List[str]] = Field(
        None,
        description="任务外部ID列表（匹配data.out_task_id，OR关系，优先级高于keyword_query）",
        example=["20260303O043", "20260313O056Aa"],
    )
    time_range_query: Optional[List[Optional[str]]] = Field(
        None,
        description="时间范围[start, end]。若传此字段，必须同时传起始和结束两个非空值。传日期时间时必须使用带时区的 ISO 8601 格式，例如 2026-03-19T09:21:40.000Z 或 2026-03-19T17:21:40+08:00；传整天范围时可使用 YYYY-MM-DD（必须零补齐，如 2026-01-01）",
        example=["2026-03-19T09:21:40.000Z", "2026-03-19T10:21:40.000Z"],
    )
    urdf_evaluation: Optional[List[UrdfEvaluationQuery]] = Field(
        None,
        description="URDF组合筛选。外层数组OR，单项内urdf_type_query是AND",
        example=[{"urdf_type_query": ["acone", "realman"], "passed": True}],
    )
    arm_type_query: Optional[List[str]] = Field(
        None, description="臂类型筛选（single/dual）", example=["dual"]
    )
    gripper_query: Optional[List[str]] = Field(
        None,
        description="夹爪/设备类型筛选，底层匹配 task.device_type，可选值如 Portable、FullFunction、PortableTranslation、FullFunctionTranslation、OnlyEgo、TOUCH、MOS",
        example=["Portable", "MOS"],
        validation_alias=AliasChoices("gripper_query", "gripper_distribution"),
    )
    project_query: Optional[List[str]] = Field(
        None,
        description="项目筛选，支持项目名称列表，底层匹配 project.name 后再过滤 data.project_id / task.project_id",
        example=["FastUMI工厂项目A"],
        validation_alias=AliasChoices("project_query", "project_distribution"),
    )
    data_source_query: Optional[List[str]] = Field(
        None,
        description="数据来源筛选（data_factory/in_the_wild）。当包含data_factory时会兼容旧数据的空data_source",
        example=["data_factory"],
    )
    task_usage_type_query: Optional[List[str]] = Field(
        default_factory=lambda: ["PROD"],
        description="任务用途类型筛选（PROD/TEST）。不传则默认按PROD过滤",
        example=["PROD"],
    )
    data_type_query: Optional[List[str]] = Field(
        None,
        description="数据类型筛选，底层匹配 data.data_type，OR关系",
        example=["UMI", "MOS"],
    )
    scene_type_query: Optional[List[str]] = Field(
        None, description="场景类型筛选（OR关系）", example=["W"]
    )
    baseline0_query: Optional[List[str]] = Field(
        None, description="即时评估结果筛选（PASS/FAIL/UNKNOW）", example=["PASS"]
    )
    baseline1_query: Optional[List[str]] = Field(
        None, description="离线评估结果筛选（PASS/FAIL/UNKNOW）", example=["PASS"]
    )
    evaluate_status_query: Optional[List[str]] = Field(
        None, description="评估结果筛选（PASS/FAIL/UNKNOW）", example=["PASS"]
    )
    vePFS: bool = Field(
        False,
        description="是否将命中的 session 目录同步到 vePFS，并在结果文件中返回 vePFS 完整路径",
    )

    @staticmethod
    def _validate_choice_list(
        field_name: str, value: Optional[List[str]], allowed: set[str]
    ) -> Optional[List[str]]:
        if value is None:
            return value
        invalid = [item for item in value if item not in allowed]
        if invalid:
            allowed_text = ", ".join(sorted(allowed))
            raise ValueError(
                f"{field_name} 存在不支持的值: {invalid}，可选值仅支持: {allowed_text}"
            )
        return value

    @field_validator("arm_type_query")
    @classmethod
    def validate_arm_type_query(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return cls._validate_choice_list("arm_type_query", value, cls.ALLOWED_ARM_TYPES)

    @field_validator("gripper_query")
    @classmethod
    def validate_gripper_query(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return cls._validate_choice_list(
            "gripper_query", value, cls.ALLOWED_GRIPPER_TYPES
        )

    @field_validator("data_source_query")
    @classmethod
    def validate_data_source_query(
        cls, value: Optional[List[str]]
    ) -> Optional[List[str]]:
        return cls._validate_choice_list(
            "data_source_query", value, cls.ALLOWED_DATA_SOURCES
        )

    @field_validator("task_usage_type_query")
    @classmethod
    def validate_task_usage_type_query(
        cls, value: Optional[List[str]]
    ) -> Optional[List[str]]:
        return cls._validate_choice_list(
            "task_usage_type_query", value, cls.ALLOWED_TASK_USAGE_TYPES
        )

    @field_validator("baseline0_query", "baseline1_query", "evaluate_status_query")
    @classmethod
    def validate_status_queries(
        cls, value: Optional[List[str]], info
    ) -> Optional[List[str]]:
        return cls._validate_choice_list(
            info.field_name, value, cls.ALLOWED_EVALUATE_STATUSES
        )


class Metadata(BaseModel):
    generated_at: datetime = Field(..., description="服务端生成响应时间（UTC）")
    query_params: dict = Field(..., description="服务端实际生效的查询参数")
    api_version: Optional[str] = Field(None, description="接口版本号")


class Summary(BaseModel):
    total_records: int = Field(..., description="符合条件的总记录数（非当前页条数）")
    evaluate_distribution: Dict[str, int] = Field(
        ..., description="当前页数据的评估结果分布统计"
    )
    urdf_distribution: Dict[str, int] = Field(
        ..., description="当前页数据中各URDF为PASS的计数"
    )
    arm_distribution: Optional[Dict[str, int]] = Field(
        None, description="当前页数据的臂类型分布"
    )
    time_range: Optional[List[str]] = Field(
        None, description="当前页数据的created_at范围[start, end]（ISO字符串）"
    )


class QualityInfo(BaseModel):
    evaluate_status: Optional[str] = Field(None, description="总评估结果")
    baseline1: Optional[str] = Field(None, description="离线评估结果")
    baseline1_version: Optional[str] = Field(None, description="离线评估版本号")
    baseline1_bad_reason: Optional[str] = Field(None, description="离线评估失败原因")
    baseline1_bad_reasons: Optional[List[str]] = Field(
        None, description="离线评估失败原因列表"
    )
    urdf_acone: Optional[str] = Field(None, description="URDF Acone评估结果")
    urdf_acone_reason: Optional[str] = Field(None, description="URDF Acone失败原因")
    urdf_realman: Optional[str] = Field(None, description="URDF Realman评估结果")
    urdf_realman_reason: Optional[str] = Field(None, description="URDF Realman失败原因")
    urdf_galaxea: Optional[str] = Field(None, description="URDF Galaxea评估结果")
    urdf_galaxea_reason: Optional[str] = Field(None, description="URDF Galaxea失败原因")
    urdf_franka: Optional[str] = Field(None, description="URDF Franka评估结果")
    urdf_franka_reason: Optional[str] = Field(None, description="URDF Franka失败原因")
    urdf_x5a_parallel: Optional[str] = Field(
        None, description="URDF X5A Parallel评估结果"
    )
    urdf_x5a_parallel_reason: Optional[str] = Field(
        None, description="URDF X5A Parallel失败原因"
    )
    urdf_xarm6: Optional[str] = Field(None, description="URDF XArm6评估结果")
    urdf_xarm6_reason: Optional[str] = Field(None, description="URDF XArm6失败原因")
    baseline0: Optional[str] = Field(None, description="即时评估结果")
    baseline0_bad_reasons: Optional[List[str]] = Field(
        None, description="即时评估失败原因列表"
    )
    baseline0_version: Optional[str] = Field(None, description="即时评估版本号")
    merged_status: Optional[str] = Field(None, description="融合结果")
    left_fusion: Optional[float] = Field(None, description="左臂融合分数")
    right_fusion: Optional[float] = Field(None, description="右臂融合分数")


class DataItem(BaseModel):
    data_id: str = Field(..., description="数据ID")
    session_path: str = Field(..., description="数据会话目录路径")
    tos_bucket: Optional[str] = Field(None, description="数据所在桶名")
    collect_at: Optional[datetime] = Field(None, description="采集时间（UTC）")
    created_at: datetime = Field(..., description="数据创建时间（UTC）")
    out_task_id: Optional[str] = Field(None, description="任务外部ID")
    scene_type: Optional[str] = Field(None, description="场景类型")
    task_type: str = Field(
        default="PRO", description="任务类型（PRO/GO/TOUCH/MOS/Ego）"
    )
    data_source: str = Field(
        default="data_factory",
        description="数据来源(data_factory/in_the_wild)",
    )
    arm_type: Optional[str] = Field(None, description="臂类型（single/dual）")
    quality_info: QualityInfo = Field(..., description="质量评估信息")

    @field_validator("task_type", mode="before")
    @classmethod
    def normalize_task_type(cls, value):
        return value or "PRO"


class DataQueryResponse(BaseModel):
    metadata: Metadata = Field(..., description="元信息")
    summary: Summary = Field(..., description="汇总统计")
    data_items: List[DataItem] = Field(..., description="当前页数据列表")


class DataQueryExportTaskAcceptedResponse(BaseModel):
    record_id: str = Field(..., description="导出记录ID")
    status: str = Field(..., description="任务状态", example="PENDING")
    bucket: str = Field(..., description="结果文件所在桶名")
    object_key: str = Field(..., description="结果文件对象路径")
    tos_uri: str = Field(..., description="TOS URI")
    download_url: Optional[str] = Field(None, description="可访问下载地址")
    file_format: str = Field(..., description="结果文件格式", example="jsonl")
    message: Optional[str] = Field(
        None, description="提示信息，告知请求方稍后下载导出文件"
    )
